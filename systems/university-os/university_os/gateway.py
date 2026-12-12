"""AgentGateway —— Cairn「助理对话」背后的最小后端契约。

一轮对话的请求/结果字段（与 Sprint 规格一致）：

    请求: conversation_id · turn_id · user_message · relevant_context_request
    结果: conversation_id · turn_id · status · answer · relevant_sources ·
          evidence_ids · agent_runtime · error

**status 三态，绝不互相冒充**：

    ok                    —— 真的调用了模型（Codex CLI 或配置的 LLM 命令），answer 是它的输出；
    deterministic         —— 明确由确定性规则生成（用户显式要求时才会走到这里）；
    runtime_unavailable   —— Runtime 不可用/调用失败：answer 为 None，error 说明原因；
                             另有 `fallback`（规则摘要，**单独一个字段**，不当成模型回答）。

纪律：只读（不改任务/日历/上下文/记忆）、上下文最小化、每条建议带来源 id、
数据过期或来源不可用必须显式写出。
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import shutil
import subprocess

from . import config
from .llm import available as llm_available, ask as llm_ask, provider_cmd
from .store import Collection, now_iso, uid

TZ = dt.timezone(dt.timedelta(hours=8))
STATUSES = ("ok", "deterministic", "runtime_unavailable")


def conversations_path(data_dir=None) -> pathlib.Path:
    base = pathlib.Path(data_dir) if data_dir else config.data_dir()
    return base / "store" / "conversations.json"


# ------------------------------------------------------------------ Runtime
def detect_runtime() -> dict:
    """本机能用的推理后端。**只探测，不调用，不打印任何凭据。**"""
    cmd = provider_cmd()
    if cmd:
        return {"kind": "llm-cmd", "detail": "已配置 UNIVERSITY_OS_LLM_CMD", "available": True}
    exe = _find_codex()
    if exe:
        return {"kind": "codex-cli", "detail": f"本机 Codex CLI：{pathlib.Path(exe).name}",
                "available": True, "exe": exe}
    return {"kind": "none", "available": False,
            "detail": "没有可用的 Agent Runtime（既没配 UNIVERSITY_OS_LLM_CMD，也没找到 codex CLI）"}


def _find_codex() -> str:
    """找 Codex CLI 可执行文件。

    为什么不能只靠 `shutil.which`（2026-10-13 实测踩到）：**Cairn 的 node 进程 PATH
    与用户交互 shell 不同** —— 从 Cairn 调过来时 `which("codex")` 返回空，
    于是明明有 Runtime 却报"不可用"。所以这里按优先级多找几处：
      1. 显式配置：环境变量 `UOS_CODEX_EXE` / `CODEX_EXE`，或 `integrations.json` 的 `codex_exe`；
      2. `shutil.which("codex")`；
      3. Windows 上的已知安装位置：`%LOCALAPPDATA%\\OpenAI\\Codex\\bin\\*\\codex.exe`、`~/.codex/bin/`。
    """
    import os
    for key in ("UOS_CODEX_EXE", "CODEX_EXE"):
        raw = os.environ.get(key)
        if raw and pathlib.Path(raw).is_file():
            return raw
    try:
        configured = config.path_setting("codex_exe")
        if configured and pathlib.Path(configured).is_file():
            return configured
    except Exception:                                               # noqa: BLE001
        pass
    found = shutil.which("codex")
    if found:
        return found
    candidates: list[pathlib.Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates += sorted(pathlib.Path(local, "OpenAI", "Codex", "bin").glob("*/codex.exe"),
                             reverse=True)
    candidates += sorted(pathlib.Path.home().joinpath(".codex", "bin").glob("codex*.exe"),
                         reverse=True)
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def _call_runtime(runtime: dict, prompt: str, *, timeout: float) -> dict:
    """真调一次模型。失败就**如实返回失败**，不伪造输出。"""
    if runtime["kind"] == "llm-cmd":
        out = llm_ask(prompt, context=[], timeout=timeout)
        return {"ok": bool(out.get("ok")), "text": out.get("text"),
                "error": out.get("error"), "runtime": "llm-cmd"}
    if runtime["kind"] == "codex-cli":
        argv = [runtime["exe"], "exec", "--skip-git-repo-check", "-s", "read-only",
                "--json", "-"]
        try:
            proc = subprocess.run(argv, input=prompt, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=timeout,
                                  cwd=str(config.data_dir()))
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Runtime 超过 {timeout:.0f}s 未返回（已放弃等待）",
                    "runtime": "codex-cli"}
        except OSError as exc:
            return {"ok": False, "error": f"Runtime 启动失败：{exc}", "runtime": "codex-cli"}
        text = _last_message((proc.stdout or ""))
        if text:
            return {"ok": True, "text": text, "runtime": "codex-cli"}
        return {"ok": False,
                "error": (f"Codex CLI 没有返回可解析的消息（退出码 {proc.returncode}）："
                          + ((proc.stderr or proc.stdout or "")[-300:] or "（无输出）")),
                "runtime": "codex-cli"}
    return {"ok": False, "error": runtime.get("detail") or "没有可用的 Runtime", "runtime": "none"}


def _last_message(stdout: str) -> str:
    """从 `codex exec --json` 的 JSONL 里取**最后一条助手消息**（取不到就是取不到）。"""
    best = ""
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        for key in ("text", "message", "content", "answer", "last_message"):
            value = row.get(key)
            if isinstance(value, str) and value.strip():
                best = value.strip()
        item = row.get("item") or {}
        if isinstance(item, dict) and item.get("type") == "agent_message":
            value = item.get("text")
            if isinstance(value, str) and value.strip():
                best = value.strip()
    return best


# ------------------------------------------------------------------ 上下文
def build_context(svc, *, limit_tasks: int = 8) -> dict:
    """**最小上下文**：最近要做的任务 + 目标/约束。每条都带来源 id 与新鲜度。"""
    from .protocol import external_tasks

    view = external_tasks.cairn_tasks(svc, status="open", limit=limit_tasks)
    tasks = []
    for row in (view.get("items") or [])[:limit_tasks]:
        tasks.append({"title": row.get("title"), "due": row.get("due_at"),
                      "status": row.get("status"), "priority": row.get("priority"),
                      "ref": row.get("external_id") or row.get("id")})
    tasks.sort(key=lambda r: (str(r.get("due") or "9999"), r.get("priority") or 9))

    def _ctx(kind: str, limit: int = 6) -> list[dict]:
        try:
            rows = svc.ctx.by_type(kind) or []
        except Exception:                                           # noqa: BLE001
            return []
        # 正文在 `content`（2026-10-13 实测：写 `text` 取到空串，模型因此抱怨
        # "goals/constraints 的 text 全为空" —— 它没错，是我取错字段）
        out = []
        for r in rows[:limit]:
            body = r.get("content") or r.get("text") or r.get("value") or r.get("statement") or ""
            out.append({"id": r.get("id"), "type": r.get("type"), "status": r.get("status"),
                        "key": r.get("key") or "", "text": str(body)[:200]})
        return out

    sources = ["cairn:tasks"] + (["uos:goal"] if _ctx("GOAL") else []) \
        + (["uos:constraint"] if _ctx("CONSTRAINT") else [])
    unknowns = []
    if not view.get("available"):
        unknowns.append("Cairn 任务读不到：" + str(view.get("reason") or "不可用")
                        + "（**这不等于你没有任务**）")
    freshness = {"cairn_tasks": view.get("freshness") or "unknown"}
    return {"tasks": tasks, "goals": _ctx("GOAL"), "constraints": _ctx("CONSTRAINT"),
            "sources": sources, "unknowns": unknowns, "freshness": freshness,
            "as_of": now_iso()}


# ------------------------------------------------------------------ 提问
def _prompt(user_message: str, ctx: dict) -> str:
    return "\n".join([
        "你是运行在用户本机的个人助理。下面给他/她的**已核实上下文**（JSON）。",
        "要求：",
        "1) 只依据给定上下文回答；缺数据就写 UNKNOWN，**不要编造**任务或日期；",
        "2) 回答里每条建议给一句理由，并标注来源 id（如 cairn:<task-id> / uos:<ctx-id>）；",
        "3) 用中文，简洁（先给结论，再给 2-4 条理由），不要输出 JSON；",
        "4) 不要修改任何任务、日历、记忆，也不要建议发邮件或做外部动作。",
        "",
        "上下文 JSON：",
        json.dumps(ctx, ensure_ascii=False, indent=1)[:6000],
        "",
        "用户问题：" + user_message,
    ])


def _deterministic_answer(ctx: dict, user_message: str) -> str:
    """规则摘要（**明确标 deterministic**，绝不冒充模型）。"""
    tasks = ctx.get("tasks") or []
    lines = ["（确定性摘要：当前没有可用的 Agent Runtime，下面是按规则从你的任务里挑的）"]
    if not tasks:
        lines.append("今天没有读到待办任务 —— 若 Cairn 不可用，这不代表你没有任务。")
    for row in tasks[:3]:
        lines.append(f"- {row.get('title')}（截止 {row.get('due') or '未定'}）"
                     f"　来源 {row.get('ref')}")
    if ctx.get("unknowns"):
        lines.append("未知：" + "；".join(ctx["unknowns"]))
    return "\n".join(lines)


def ask(svc, user_message: str, *, conversation_id: str = "", turn_id: str = "",
        relevant_context_request: str = "", allow_deterministic: bool = False,
        timeout: float = 180.0, compiled_prompt: str = "",
        explicit_context: dict | None = None, intent: str = "assistant_question") -> dict:
    """跑一轮对话。**只读**：不碰任务/日历/上下文，只写自己的会话与审计。

    `compiled_prompt` is used by the Learning Prompt Compiler. It replaces the
    default generic prompt while preserving the same single Runtime invocation,
    session, evidence and audit path.
    """
    message = str(user_message or "").strip()
    conv_id = conversation_id or uid("conv")
    turn = turn_id or uid("turn")
    if not message:
        return {"conversation_id": conv_id, "turn_id": turn, "status": "runtime_unavailable",
                "answer": None, "relevant_sources": [], "evidence_ids": [],
                "agent_runtime": detect_runtime()["kind"], "error": "空问题"}

    if explicit_context and isinstance(explicit_context, dict):
        ctx = dict(explicit_context)
        spec = ctx.get("learning_task_spec") or {}
        learning = ctx.get("learning_context") or {}
        sources = []
        if learning.get("project"):
            sources.append(learning["project"].get("ref"))
        if learning.get("unit"):
            sources.append(learning["unit"].get("ref"))
        sources += [
            row.get("ref") for row in (learning.get("evidence") or [])
            if isinstance(row, dict) and row.get("ref")
        ]
        sources += [
            row.get("ref") for row in (learning.get("preferences") or [])
            if isinstance(row, dict) and row.get("ref")
        ]
        ctx["sources"] = [value for value in sources if value]
        ctx["freshness"] = {"learning_workspace": "current"}
        ctx["unknowns"] = list(learning.get("unknowns") or [])
        ctx["learning_task_type"] = spec.get("task_type")
        ctx["learning_agent_role"] = spec.get("selected_agent_role")
    else:
        ctx = build_context(svc)
    runtime = detect_runtime()
    session = svc.sessions.start("gateway:ask", agent="agent-gateway", intent=intent)
    sid = session.get("id") if isinstance(session, dict) else ""
    result = {"conversation_id": conv_id, "turn_id": turn, "status": "", "answer": None,
              "relevant_sources": ctx["sources"], "evidence_ids": [],
              "agent_runtime": runtime["kind"], "error": "", "fallback": None,
              "context_freshness": ctx["freshness"], "unknowns": ctx["unknowns"],
              "compiled_prompt_used": bool(str(compiled_prompt or "").strip()),
              "learning_task_type": ctx.get("learning_task_type"),
              "learning_agent_role": ctx.get("learning_agent_role")}

    if runtime.get("available"):
        prompt = str(compiled_prompt or "").strip() or _prompt(message, ctx)
        call = _call_runtime(runtime, prompt, timeout=timeout)
        if call.get("ok"):
            result["status"], result["answer"] = "ok", call["text"]
        else:
            result["status"], result["error"] = "runtime_unavailable", call.get("error") or "调用失败"
    else:
        result["status"], result["error"] = "runtime_unavailable", runtime.get("detail") or "无 Runtime"

    if result["status"] != "ok":
        draft = _deterministic_answer(ctx, message)
        if allow_deterministic:
            result["status"], result["answer"] = "deterministic", draft
            result["error"] = result["error"] or "（按规则生成，非模型输出）"
        else:
            result["fallback"] = {"kind": "deterministic", "answer": draft}

    _record(svc, result, message, ctx, sid, compiled_prompt=compiled_prompt)
    return result


def _record(svc, result: dict, message: str, ctx: dict, session_id: str,
            *, compiled_prompt: str = "") -> None:
    """落库：会话（含来源）、证据（AGENT，LOW）、审计。**成不成都要留痕。**"""
    store = Collection(conversations_path(getattr(svc, "data_dir", None)))
    conv = store.get(result["conversation_id"])
    turn = {"turn_id": result["turn_id"], "at": now_iso(), "user_message": message,
            "status": result["status"], "answer": result["answer"],
            "error": result["error"], "agent_runtime": result["agent_runtime"],
            "relevant_sources": result["relevant_sources"],
            "context_task_refs": [t.get("ref") for t in ctx.get("tasks") or []],
            "compiled_prompt_used": result.get("compiled_prompt_used", False),
            "learning_task_type": result.get("learning_task_type"),
            "learning_agent_role": result.get("learning_agent_role")}
    if compiled_prompt:
        turn["compiled_prompt"] = compiled_prompt
    if conv:
        conv.setdefault("turns", []).append(turn)
        conv["updated_at"] = now_iso()
    else:
        conv = {"id": result["conversation_id"], "created_at": now_iso(),
                "updated_at": now_iso(), "turns": [turn], "source": "cairn:assistant"}
    store.put(conv)

    try:
        from .evidence.model import Evidence
        ev = svc.evidence.add(Evidence(
            source="agent-gateway", source_type="AGENT",
            subject=f"助理对话 {result['turn_id']}",
            event="assistant_answer" if result["status"] == "ok" else "assistant_answer_failed",
            data={"status": result["status"], "runtime": result["agent_runtime"],
                  "question": message[:200], "sources": result["relevant_sources"],
                  "learning_task_type": result.get("learning_task_type"),
                  "learning_agent_role": result.get("learning_agent_role")},
            confidence="LOW",
            provenance={"via": "gateway.ask", "session_id": session_id}))
        result["evidence_ids"] = [ev.get("id")] if isinstance(ev, dict) and ev.get("id") else []
    except Exception:                                               # noqa: BLE001
        pass
    try:
        svc.audit.record(agent="agent-gateway", request=f"ask:{result['turn_id']}",
                         decision="allow" if result["status"] == "ok" else "degrade",
                         tool="uos.gateway.ask",
                         tool_input={"question": message[:200]},
                         tool_output={"status": result["status"],
                                      "runtime": result["agent_runtime"]},
                         permission="green", result=result["status"])
    except Exception:                                               # noqa: BLE001
        pass
    if session_id:
        try:
            svc.sessions.record_tool(session_id, "uos.gateway.ask",
                                     ok=result["status"] == "ok",
                                     summary=f"{result['status']} via {result['agent_runtime']}")
            if result["evidence_ids"]:
                svc.sessions.record_evidence(session_id, result["evidence_ids"])
            svc.sessions.finish(session_id, f"gateway:{result['status']}",
                                status="done" if result["status"] == "ok" else "failed")
        except Exception:                                           # noqa: BLE001
            pass
