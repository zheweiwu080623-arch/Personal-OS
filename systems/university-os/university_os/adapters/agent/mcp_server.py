"""最小 MCP 兼容服务端（stdio，换行分隔的 JSON-RPC 2.0）。

它**只做协议转换**：`tools/call` 把请求转给 `protocol.tools.call`，
业务逻辑一行都不在这里。所以 CLI 与 MCP 的行为天然一致 —— 同一份 registry、
同一套权限、同一条审计。

标准方法：
    initialize / notifications/initialized / ping / tools/list / tools/call

会话**走标准工具**（Phase 9）：`uos.session.start` / `uos.session.finish` /
`uos.session.get` 会出现在 `tools/list` 里，所以普通 MCP 客户端不依赖任何扩展就能记账。
下面三个 `uos/session/*` JSON-RPC 方法**保留**（旧客户端与脚本还在用），
但它们只是同一份实现的另一条入口，不是唯一路径。

会话归属：`tools/call` 会按"显式 session → 本进程的活动会话"的顺序关联，
并在结果 `_meta` 里写清这条记录是靠什么关联上的（`explicit` / `active` / `none`）——
**没有会话时就如实说没有**，不假装全部记好了。

权限：green 直接过；yellow 没带可用 approval_id → 返回 blocked（不执行）；
red → 适配器直接拒绝执行（需要人走 CLI 放行）。

只读模式（`--read-only`）：服务端只列出/执行 `manifest.READ_ONLY_TOOL_ALLOWLIST`
里且元数据明确为 `writes=false` + green 的工具；直接 `tools/call` 写工具会在
handler 之前返回 -32001。它不依赖 Codex 的 `-s read-only` sandbox。
"""
from __future__ import annotations

import json
import sys

from ...protocol import tools as tool_registry
from . import manifest

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
READ_ONLY_DENIED = -32001


class ProtocolError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _text(value) -> str:
    """MCP 的 content 里放文本；结构化东西仍然原样 JSON 一份。"""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, indent=2)


class MCPServer:
    def __init__(self, svc, *, agent: str = "agent", default_request: str = "",
                 read_only: bool = False):
        self.svc = svc
        self.agent = agent
        self.default_request = default_request
        self.read_only = bool(read_only)
        self.initialized = False
        self.client = {}
        self.active_session = ""          # 本进程当前的活动会话（由 uos.session.start 设置）

    # ------------------------------------------------------------ 分发
    def handle(self, message) -> dict | None:
        """一条消息 → 一条应答（通知则返回 None）。"""
        if not isinstance(message, dict) or "method" not in message:
            return self._error(None, INVALID_REQUEST, "不是合法的 JSON-RPC 请求")
        mid = message.get("id")
        method = message.get("method") or ""
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return self._error(mid, INVALID_PARAMS, "params 必须是对象")
        handler = {
            "initialize": self._initialize,
            "ping": lambda p: {},
            "tools/list": self._tools_list,
            "tools/call": self._tools_call,
            "uos/session/start": self._session_start,
            "uos/session/finish": self._session_finish,
            "uos/session/get": self._session_get,
        }.get(method)
        if handler is None:
            if method.startswith("notifications/"):
                return None                    # 通知不需要应答
            return self._error(mid, METHOD_NOT_FOUND, f"不支持的方法：{method}")
        if self.read_only and method in ("uos/session/start", "uos/session/finish"):
            denial = {"kind": "permission_denied", "mode": "read-only",
                      "reason": "session_write_in_read_only",
                      "message": "只读模式不允许创建或结束会话"}
            self._audit_denied(method, params, denial)
            if mid is None:
                return None
            return self._error(mid, READ_ONLY_DENIED,
                               "只读模式拒绝：会话写操作", denial)
        try:
            result = handler(params)
        except ProtocolError as exc:
            return self._error(mid, exc.code, exc.message, exc.data)
        except Exception as exc:                                   # noqa: BLE001
            # 服务端不该因为一次调用就死掉：包成 internal error 返回，原因原样带上。
            return self._error(mid, INTERNAL_ERROR, f"{type(exc).__name__}: {exc}")
        if mid is None:
            return None                        # 请求没带 id → 视作通知
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    # ------------------------------------------------------------ 方法
    def _initialize(self, params: dict) -> dict:
        self.client = params.get("clientInfo") or {}
        wanted = params.get("protocolVersion")
        version = wanted if wanted in manifest.SUPPORTED_PROTOCOL_VERSIONS \
            else manifest.PROTOCOL_VERSION
        self.initialized = True
        return {"protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": manifest.SERVER_NAME,
                               "version": manifest.SERVER_VERSION,
                               "title": "Personal University OS"},
                "instructions": manifest.instructions(self.read_only),
                "_meta": {"uos.schema": "uos.tools.v1",
                          "uos.tools": len(self._tool_list()),
                          "uos.read_only": self.read_only}}

    def _tool_list(self) -> list[dict]:
        return manifest.build_read_only() if self.read_only else manifest.build()

    def _tools_list(self, params: dict) -> dict:
        return {"tools": self._tool_list(),
                "_meta": {"uos.read_only": self.read_only}}

    def _tools_call(self, params: dict) -> dict:
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise ProtocolError(INVALID_PARAMS, "tools/call 需要 name")
        if self.read_only:
            denial = manifest.read_only_denial(name)
            if denial:
                self._audit_denied(name, params, denial)
                raise ProtocolError(READ_ONLY_DENIED,
                                    "只读模式拒绝：" + denial["message"], denial)
        try:
            schema = manifest.schema_of(name, read_only=self.read_only)
        except KeyError:
            raise ProtocolError(INVALID_PARAMS, f"没有这个工具：{name}",
                                {"available": [t["name"] for t in self._tool_list()]})
        problems, arguments = manifest.validate_arguments(schema, params.get("arguments"))
        if problems:
            raise ProtocolError(INVALID_PARAMS, "入参不合法：" + "；".join(problems),
                                {"problems": problems, "schema": schema})
        if self.read_only:
            guard = manifest.read_only_argument_error(name, arguments)
            if guard:
                self._audit_denied(name, params, guard)
                raise ProtocolError(READ_ONLY_DENIED,
                                    "只读模式拒绝：" + guard["message"], guard)

        permission = manifest.permissions()[name]
        if self.read_only:
            # 只读连接不记账到 Agent Session（那会写 agent_sessions）。
            # 调用方的 session 参数仍可作为工具操作数（例如 uos.session.get）。
            session_id, created, how = "", False, "read-only"
        else:
            session_id, created, how = self._session_for(params, name)
        agent = params.get("agent") or self.agent
        request = params.get("request") or self.default_request or f"mcp:{name}"
        approval_id = params.get("approval_id")

        if permission == "red":
            # 适配器没有资格替人做不可逆的对外动作 —— 连"试一下"都不做。
            payload = {"ok": False, "schema": "uos.tool_result.v1", "tool": name,
                       "blocked": True, "permission": {"level": "red", "decision": "adapter-refuses"},
                       "notes": ["这是 RED 动作：本适配器不执行。要做得由人显式走 CLI 放行。"]}
        else:
            payload = tool_registry.call(self.svc, name, arguments, session_id=session_id,
                                         agent=agent, request=request, approval_id=approval_id)
        if not self.read_only:
            self._track_active(name, payload, session_id)
            if not session_id and name == "uos.session.start" and self.active_session:
                session_id, how = self.active_session, "created"     # 这次调用创建了会话
        if not session_id:
            payload.setdefault("notes", []).append(
                "本次调用没有关联任何会话（调用方没给 session，也没有活动会话）—— "
                "这条记录不会出现在某次会话的回放里。")
        result = {"content": [{"type": "text", "text": _text(payload)}],
                  "structuredContent": payload,
                  "isError": not payload.get("ok", False),
                  "_meta": {"uos.permission": permission,
                            "uos.blocked": bool(payload.get("blocked")),
                            "uos.session": session_id,
                            "uos.session_created": created,
                            "uos.session_source": how}}
        return result

    def _audit_denied(self, name: str, params: dict, denial: dict) -> None:
        """只读拒绝也要留下可审计记录；审计失败不能掩盖拒绝本身。"""
        agent = params.get("agent") or self.agent
        request = params.get("request") or self.default_request or f"mcp:{name}"
        arguments = params.get("arguments")
        try:
            # 拒绝记录只需要证明"谁试了什么工具"；不把可能含个人内容的
            # 完整参数写进审计，避免把一次未授权的写尝试变成数据副本。
            input_keys = sorted(arguments) if isinstance(arguments, dict) else None
            self.svc.audit.record(
                agent=f"protocol:{agent}", request=request,
                decision="blocked-read-only", tool=name,
                tool_input={"argument_keys": input_keys} if input_keys is not None else None,
                tool_output={"ok": False, "blocked": True, **denial},
                permission="read-only", result="blocked")
        except Exception:                                           # noqa: BLE001
            pass

    def _session_for(self, params: dict, tool: str) -> tuple[str, bool, str]:
        """定这次调用归哪个会话，并说明依据。

        优先级：显式传入的 session（字符串=接上已有；对象=新开）→ 本进程的活动会话 → 没有。
        `tools/call` 里带上 `session_id` 参数也算显式。
        """
        raw = params.get("session")
        if raw is None:
            raw = ((params.get("_meta") or {}).get("uos") or {}).get("session")
        if isinstance(raw, dict):
            rec = self.svc.sessions.start(raw.get("request") or self.default_request,
                                          agent=raw.get("agent") or self.agent)
            return rec["id"], True, "explicit"
        if isinstance(raw, str) and raw:
            if not self.svc.sessions.get(raw):
                raise ProtocolError(INVALID_PARAMS, f"没有这个会话：{raw}")
            return raw, False, "explicit"
        # 注意：**不**看 arguments 里的 session_id —— 那是"要操作哪个会话"（操作数），
        # 不是"这次调用属于哪个会话"。两者混在一起会让 uos.session.get 把调用记到被查的会话上。
        explicit_id = params.get("session_id")
        if isinstance(explicit_id, str) and explicit_id:
            if not self.svc.sessions.get(explicit_id):
                raise ProtocolError(INVALID_PARAMS, f"没有这个会话：{explicit_id}")
            return explicit_id, False, "explicit"
        if self.active_session and self.svc.sessions.get(self.active_session):
            return self.active_session, False, "active"
        return "", False, "none"

    def _track_active(self, tool: str, payload: dict, session_id: str) -> None:
        """让标准工具路径也能维持"活动会话"：start 之后自动关联，finish 之后清空。"""
        data = payload.get("data") or {}
        if tool == "uos.session.start" and payload.get("ok"):
            sid = data.get("session_id") or ""
            if sid:
                self.active_session = sid
                # 开启动作本身也算这次会话用过的一步（账本要完整）
                self.svc.sessions.record_tool(sid, tool, ok=True, summary="会话开始")
        elif tool == "uos.session.finish" and payload.get("ok"):
            if data.get("session_id") == self.active_session:
                self.active_session = ""

    def _session_start(self, params: dict) -> dict:
        """扩展方法的入口 —— 与标准工具 `uos.session.start` **共用同一份实现**。"""
        payload = tool_registry.call(
            self.svc, "uos.session.start",
            {"request": params.get("request") or self.default_request,
             "agent": params.get("agent") or self.agent,
             "intent": params.get("intent") or ""},
            agent=params.get("agent") or self.agent, request="mcp:uos/session/start")
        if not payload.get("ok"):
            raise ProtocolError(INTERNAL_ERROR, payload.get("error") or "会话开启失败")
        data = payload.get("data") or {}
        self.active_session = data.get("session_id") or ""
        return {"session_id": self.active_session, "session": data.get("session"),
                "note": "这是扩展方法；标准工具路径用 tools/call uos.session.start"}

    def _session_finish(self, params: dict) -> dict:
        sid = params.get("session_id") or self.active_session or ""
        payload = tool_registry.call(self.svc, "uos.session.finish",
                                     {"session_id": sid, "result": params.get("result") or "",
                                      "status": params.get("status") or "done"},
                                     agent=self.agent, request="mcp:uos/session/finish")
        if not payload.get("ok"):
            raise ProtocolError(INVALID_PARAMS, payload.get("error") or "会话结束失败")
        data = payload.get("data") or {}
        if data.get("session_id") == self.active_session:
            self.active_session = ""
        return {"session_id": data.get("session_id"), "status": data.get("status"),
                "finished_at": data.get("finished_at")}

    def _session_get(self, params: dict) -> dict:
        sid = params.get("session_id") or self.active_session or ""
        payload = tool_registry.call(self.svc, "uos.session.get", {"session_id": sid},
                                     agent=self.agent, request="mcp:uos/session/get")
        if not payload.get("ok"):
            raise ProtocolError(INVALID_PARAMS, payload.get("error") or "会话不存在")
        data = payload.get("data") or {}
        return {"session_id": data.get("session_id"), "session": data.get("session"),
                "markdown": data.get("markdown"), "summary": data.get("summary"),
                "unresolved": data.get("unresolved")}

    # ------------------------------------------------------------ 传输
    def handle_line(self, line: str) -> str | None:
        line = (line or "").strip()
        if not line:
            return None
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            return json.dumps(self._error(None, PARSE_ERROR, f"JSON 解析失败：{exc}"),
                              ensure_ascii=False)
        response = self.handle(message)
        if response is None:
            return None
        return json.dumps(response, ensure_ascii=False)

    def serve(self, stdin=None, stdout=None, stderr=None) -> int:
        """stdio 主循环：一行一条消息，一行一条应答。日志只走 stderr。"""
        stdin = stdin or sys.stdin
        stdout = stdout or sys.stdout
        stderr = stderr or sys.stderr
        for line in stdin:
            out = self.handle_line(line)
            if out is None:
                continue
            stdout.write(out + "\n")
            stdout.flush()
        return 0

    # ------------------------------------------------------------ 工具
    @staticmethod
    def _error(mid, code: int, message: str, data=None) -> dict:
        err = {"code": code, "message": message}
        if data is not None:
            err["data"] = data
        return {"jsonrpc": "2.0", "id": mid, "error": err}


def cli_serve(data_dir=None, *, agent: str = "agent", read_only: bool = False) -> int:
    """`python run.py mcp serve` 的实现：建服务 → 跑 stdio 循环。"""
    from ...orchestrator import build_services
    svc = build_services(data_dir)
    return MCPServer(svc, agent=agent, read_only=read_only).serve()
