"""工具清单 + 入参校验 —— 适配器的「说明书」那一半。

为什么要单独一层：外部 Agent 需要**自己发现**能用什么（名字 / 说明 / schema / 权限档），
而不是靠读我们的源码。但清单只有一份真相 —— 就是 `protocol.tools`。
所以这里是**生成**，不是重写：`tool_specs()` 里已经有 `input_schema` 与 `permission`。

校验也只做协议层的事（字段名、类型、必填、enum），**不碰业务规则**：
业务规则（例如「不能直接改 task.status」）仍然由 tool registry 拒绝。

只读模式：`READ_ONLY_TOOL_ALLOWLIST` 是一份人工审计的显式白名单；
`build_read_only()` 与 `read_only_denial()` 供 MCP 服务端在 list/call 两侧共用。
"""
from __future__ import annotations

from ...protocol import tools as tool_registry

SERVER_NAME = "university-os"
SERVER_VERSION = "1.0.0"

# MCP 的 stdio 传输 = 换行分隔的 JSON-RPC 2.0。这里是我们认识的协议版本，
# initialize 时优先回客户端要的那个（在支持列表里的话），否则回我们的默认值。
PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

# 会碰到外部世界的工具（其它都是本地读写）。显式写出来，避免靠猜。
OPEN_WORLD = frozenset({"uos.sync.run"})

# 只读 MCP 模式的**显式**白名单。
#
# 这不是从 `writes=false` 自动推导出来的：每个条目都在下面写明了为什么它
# 可以被只读客户端调用。`read_only_allowed()` 还会再次核对 registry 元数据，
# 所以将来有人把某个工具改成 `writes=true`、删掉 `writes` 字段、或改成
# 非 green 权限，它会自动从只读白名单里掉出去（fail closed）。
#
# `uos.agent_context` 的实现有一个条件分支：`allow_sync=true` 会真的同步来源
# 并写证据。因此它虽然有 `writes=false`，只读模式仍额外禁止 `allow_sync=true`
# （见 `read_only_argument_error`）。默认/显式 false 的调用是只读的。
READ_ONLY_TOOL_ALLOWLIST = {
    "uos.agent_context": "读取最小上下文；只允许 allow_sync=false，禁止隐式同步",
    "uos.session.get": "回放已有会话，只读；不创建/结束会话",
    "uos.context.query": "按域/类型/新鲜度选择上下文，只读",
    "uos.state.get": "读取当前状态；缺失时可能重建派生状态，不改源数据",
    "uos.memory.search": "检索长期记忆，只读",
    "uos.task.list": "读取本地任务清单，只读",
    "uos.task.evaluate": "按证据 + 判据评估，只读、不改任务状态",
    "uos.task.why": "评估并渲染原因，只读",
    "uos.task.completion": "只读完成接口：证据、新鲜度、状态历史，不改任务",
    "uos.project.get": "读取项目与关联任务，只读",
    "uos.opportunity.list": "读取机会清单与估计排序，只读",
    "uos.evidence.search": "检索证据，只读",
    "uos.evidence.why": "读取某任务/主题的证据链，只读",
    "uos.sync.check": "只做同步决定，不执行同步",
    "uos.sources.coverage": "读取已注册来源覆盖与新鲜度，只读",
    "uos.timeline": "由证据与会话拼时间线，只读",
    "uos.observation.list": "读取规范化观察与推断候选，只读",
    "uos.observation.summary": "读取观察层计数，只读",
    "uos.observation.runs": "读取观察运行账本与调度状态，只读",
    "uos.briefing.get": "读取已生成的简报及其引用，只读",
    "uos.schedule.list": "读取排期提议与权威标签，只读",
    "uos.cairn.tasks": "Cairn 任务的只读快照，不复制、不改写",
    "cairn.health": "Cairn 健康检查，HTTP GET",
    "cairn.today": "Cairn 今日视图，HTTP GET",
    "cairn.tasks.list": "Cairn 任务只读清单，HTTP GET",
    "cairn.sources.status": "Cairn 数据源状态，HTTP GET",
    "cairn.profile": "Cairn 个人画像，HTTP GET",
    "pigeon.status": "Pigeon 只读 status 命令",
    "pigeon.budget": "Pigeon 只读 budget 命令",
    "uos.gateway.snapshot": "三系统只读聚合，不写任何来源",
    "pigeon.result.get": "读取 Pigeon outbox 里的执行回执，只读",
}

# 权限档对调用方的**行为承诺**（会写进工具描述，Agent 不用猜）
PERMISSION_NOTES = {
    "green": "可直接调用（只读，或只写本系统自己的数据）",
    "yellow": "需要人工放行：带 approval_id 才执行，否则返回 blocked",
    "red": "适配器不执行：只回报「需要人走 CLI 放行」，绝不代做",
}

_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: (isinstance(v, int) and not isinstance(v, bool)),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "number": lambda v: (isinstance(v, (int, float)) and not isinstance(v, bool)),
}


def describe(spec: dict) -> dict:
    """一个 tool spec → MCP 形状的工具定义。"""
    name = spec["name"]
    annotation = {"readOnlyHint": not spec.get("writes"),
                  "destructiveHint": False,
                  "idempotentHint": not spec.get("writes"),
                  "openWorldHint": name in OPEN_WORLD}
    return {
        "name": name,
        "description": f"{spec['description']}｜权限：{spec['permission']}"
                       f" —— {PERMISSION_NOTES.get(spec['permission'], '未标注')}",
        "inputSchema": spec["input_schema"],
        "annotations": annotation,
        "_meta": {"uos.permission": spec["permission"], "uos.writes": bool(spec.get("writes"))},
    }


def build(specs: list[dict] | None = None) -> list[dict]:
    return [describe(s) for s in (specs if specs is not None else tool_registry.tool_specs())]


def _spec_map(specs: list[dict] | None = None) -> dict[str, dict]:
    return {s["name"]: s for s in (specs if specs is not None else tool_registry.tool_specs())}


def read_only_allowed(name: str, specs: dict[str, dict] | None = None) -> bool:
    """只读模式是否允许这个工具。

    三重 fail-closed：必须在显式白名单里、registry 元数据必须明确是
    `writes=false` + `green`、并且确实有 handler。缺任何一项都不放行。
    """
    if name not in READ_ONLY_TOOL_ALLOWLIST:
        return False
    spec = (specs if specs is not None else _spec_map()).get(name)
    if not spec:
        return False
    if spec.get("writes") is not False:
        return False
    if spec.get("permission") != "green":
        return False
    return name in tool_registry.HANDLERS


def read_only_tool_names() -> list[str]:
    """当前元数据下真正可用的只读工具（保持白名单声明顺序）。"""
    specs = _spec_map()
    return [name for name in READ_ONLY_TOOL_ALLOWLIST if read_only_allowed(name, specs)]


def build_read_only() -> list[dict]:
    """只读模式的 tools/list：只返回通过白名单与元数据核对后的工具。"""
    specs = tool_registry.tool_specs()
    by_name = _spec_map(specs)
    allowed = {name for name in READ_ONLY_TOOL_ALLOWLIST
               if read_only_allowed(name, by_name)}
    return [describe(s) for s in specs if s["name"] in allowed]


def read_only_denial(name: str) -> dict | None:
    """只读模式拒绝原因；允许时返回 None。"""
    if not isinstance(name, str) or not name:
        return {"kind": "permission_denied", "mode": "read-only",
                "reason": "invalid_tool_name",
                "message": "tools/call 需要非空的工具名"}
    if name in READ_ONLY_TOOL_ALLOWLIST:
        if read_only_allowed(name):
            return None
        return {"kind": "permission_denied", "mode": "read-only",
                "reason": "unsafe_or_missing_metadata",
                "message": ("该工具在白名单里，但当前 registry 元数据不是明确的 "
                            "writes=false + green，或缺少 handler；只读模式按 fail-closed 拒绝")}
    known = name in _spec_map()
    return {"kind": "permission_denied", "mode": "read-only",
            "reason": "not_allowlisted" if known else "unknown_tool",
            "message": ("该工具不在只读白名单里；即使它标了 writes=false，"
                        "未审计的工具也不能在只读模式暴露" if known
                        else "没有这个工具")}


def read_only_argument_error(name: str, arguments: dict) -> dict | None:
    """只读模式下少数工具的参数级护栏。

    目前只有 `uos.agent_context`：它的 `allow_sync=true` 会写证据。
    只读连接必须在进入 handler 之前拒绝这种调用，而不是悄悄改参数。
    """
    if name == "uos.agent_context" and arguments.get("allow_sync") not in (None, False):
        return {"kind": "permission_denied", "mode": "read-only",
                "reason": "argument_not_read_only", "argument": "allow_sync",
                "message": "只读模式不允许 allow_sync=true（它会同步来源并写证据）"}
    return None


def permissions() -> dict[str, str]:
    """工具 → 权限档（测试与文档都用这一份）。"""
    return {s["name"]: s["permission"] for s in tool_registry.tool_specs()}


def instructions(read_only: bool = False) -> str:
    base = (
        "你是外部 Agent，University OS 是你的外部个人上下文工具（它本身不是 Agent）。\n"
        "开始任何实质工作前先调 uos.agent_context 取上下文（它只给最小必要的一包，"
        "不是你的全部个人数据）。\n"
        "不要试图直接改任务状态：完成与否由证据 + 完成判据推出，"
        "用 uos.task.evaluate / uos.task.why 去问。\n"
        "写「必须是人的东西」（事实 / 偏好 / 目标 / 约束 / 决定 / 长期记忆）请用 uos.memory.propose "
        "产出候选，等人确认；不要自己升级成事实。\n"
        "green 工具可直接调用；yellow 需要用户先批准并把 approval_id 带上；"
        "red 本适配器不会执行。\n"
        "如果信息不足，请如实说「不知道」——返回里的 unknowns / conflicts 就是这些缺口。"
    )
    if read_only:
        base += (
            "\n当前连接是**只读模式**：服务端只暴露已审计的只读工具；"
            "写工具不会出现在 tools/list，直接 tools/call 也会在 handler 之前被拒绝。"
            "Codex 的 -s read-only sandbox 不能替代这条服务端边界。"
        )
    return base


# ---------------------------------------------------------------- 入参校验
def validate_arguments(schema: dict, arguments) -> tuple[list[str], dict]:
    """按 schema 校验并轻度规整入参。返回 (问题列表, 规整后的参数)。

    "轻度规整"只做一件事：整数位置上写了等值的浮点（JSON 里 `12.0`）→ 收成 `12`，
    这样审计里记的是干净的整数。**不做隐式类型转换**（不会把 "12" 当 12）。
    """
    problems: list[str] = []
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return [f"arguments 必须是对象，收到 {type(arguments).__name__}"], {}

    properties = schema.get("properties") or {}
    cleaned = dict(arguments)

    for key in schema.get("required") or []:
        if key not in arguments:
            problems.append(f"缺少必填参数：{key}")

    for group in schema.get("anyOf") or []:
        need = group.get("required") or []
        if need and not any(k in arguments for k in need):
            problems.append("至少要给其中一个：" + " / ".join(need))

    for key, value in arguments.items():
        rule = properties.get(key)
        if rule is None:
            if schema.get("additionalProperties") is False:
                problems.append(f"不认识的参数：{key}"
                                f"（可用：{', '.join(properties) or '无'}）")
            continue
        want = rule.get("type")
        check = _TYPE_CHECKS.get(want)
        if want == "integer" and isinstance(value, float) and value.is_integer():
            cleaned[key] = int(value)
            value = cleaned[key]
        if check and not check(value):
            problems.append(f"参数 {key} 应该是 {want}，收到 {type(value).__name__}")
            continue
        allowed = rule.get("enum")
        if allowed and value not in allowed:
            problems.append(f"参数 {key} 只能是 {' / '.join(map(str, allowed))}，收到 {value!r}")
    return problems, cleaned


def schema_of(name: str, *, read_only: bool = False) -> dict:
    if read_only and not read_only_allowed(name):
        raise KeyError(name)
    for spec in build():
        if spec["name"] == name:
            return spec["inputSchema"]
    raise KeyError(name)
