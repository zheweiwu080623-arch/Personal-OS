"""标准 Agent Tool Surface —— `uos.*` 工具（构建指令 §11 / §12）。

输出形状固定（§12）：**JSON 是机器接口**，Markdown 只是给人看的渲染。

    {"ok", "schema", "tool", "as_of", "data", "freshness", "unknowns", "conflicts", "notes"}

CLI 只是其中一种实现：`python run.py api uos.state.get`。
任何 Agent 运行时都能用两种方式调用它：
  * 一次调用：`run.py api <tool> --payload '<json>'`
  * 子进程协议：`run.py api --batch`（stdin 一行一个 JSON 请求，stdout 一行一个结果）

工具的**机器可读描述**（名字 / 说明 / 入参 schema / 权限档）由 `adapters/agent/manifest.py`
从下面这份清单直接生成 —— MCP 那一侧不再另写一份工具定义。

权限（沿用 Phase 11 的三档）：
  * 只读工具 → GREEN，直接跑；
  * `uos.task.update` → **YELLOW**，需要 `approval_id`；
  * 没有任何工具能直接设 `task.status`（§9）—— 那必须走证据 + 判据。
"""
from __future__ import annotations

import datetime as dt

from . import boundary, freshness as fr

READ = "green"
CONFIRM = "yellow"

# ---------------------------------------------------------------- 工具清单
TOOL_SPECS = [
    {"name": "uos.agent_context", "permission": READ, "writes": False,
     "description": "Agent 进门的唯一入口：一次拿到处理这个请求所需的**最小**上下文"
                    "（state/goals/constraints/projects/tasks/memory/evidence/freshness/"
                    "unknowns/conflicts）",
     "input": {"request": "str", "domains": "list[str]", "types": "list[str]",
               "freshness": "any|recent|confirmed", "limit": "int", "allow_sync": "bool"}},
    {"name": "uos.session.start", "permission": READ, "writes": True,
     "description": "开一次 Agent Session（回答「刚才做了什么」的账本）；"
                    "标准 MCP 客户端按 tools/list 就能发现它，不必依赖扩展方法",
     "input": {"request": "str", "agent": "str", "intent": "str"}},
    {"name": "uos.session.finish", "permission": READ, "writes": True,
     "description": "结束一次会话并写下结论（done / failed / aborted）",
     "input": {"session_id": "str", "result": "str", "status": "done|failed|aborted"}},
    {"name": "uos.session.get", "permission": READ, "writes": False,
     "description": "回放一次会话：用了哪些工具、选了什么上下文、产生了什么证据、"
                    "动作与未解决的问题分别是什么",
     "input": {"session_id": "str"}},
    {"name": "uos.context.query", "permission": READ, "writes": False,
     "description": "按 domains/types/freshness/limit 取相关上下文（§3 的 Context Selection）",
     "input": {"domains": "list[str]", "types": "list[str]", "freshness": "any|recent|confirmed",
               "limit": "int", "q": "检索词（默认用 request）"}},
    {"name": "uos.state.get", "permission": READ, "writes": False,
     "description": "当前状态 + 新鲜度", "input": {}},
    {"name": "uos.memory.search", "permission": READ, "writes": False,
     "description": "检索长期记忆（确定性打分，不含向量）",
     "input": {"q": "str", "limit": "int", "tier": "working|episodic|semantic"}},
    {"name": "uos.task.list", "permission": READ, "writes": False,
     "description": "任务清单（默认只给未完成）",
     "input": {"status": "open|done|all", "limit": "int"}},
    {"name": "uos.task.evaluate", "permission": READ, "writes": False,
     "description": "用证据 + 完成判据评估一个任务（DONE/PARTIAL/BLOCKED/UNKNOWN）",
     "input": {"task_id": "str"}},
    {"name": "uos.task.why", "permission": READ, "writes": False,
     "description": "同上，并给出人类可读的「为什么」", "input": {"task_id": "str"}},
    {"name": "uos.task.completion", "permission": READ, "writes": False,
     "description": "只读任务完成接口：DONE/PARTIAL/BLOCKED/UNKNOWN、证据、来源新鲜度与状态历史",
     "input": {"task_id": "str"}},
    {"name": "uos.project.get", "permission": READ, "writes": False,
     "description": "取一个项目（含它的任务与最近更新）",
     "input": {"project_id": "str", "q": "按标题关键词找"}},
    {"name": "uos.opportunity.list", "permission": READ, "writes": False,
     "description": "机会清单（附可解释的估计排序，不是客观评分）",
     "input": {"limit": "int"}},
    {"name": "uos.evidence.search", "permission": READ, "writes": False,
     "description": "检索证据（按任务/主题/来源类型/事件/置信度）",
     "input": {"task": "str", "subject": "str", "source_type": "str", "event": "str",
               "min_confidence": "str", "include_inactive": "bool"}},
    {"name": "uos.evidence.why", "permission": READ, "writes": False,
     "description": "某任务/某主题的证据链", "input": {"task_id": "str", "subject": "str"}},
    {"name": "uos.sync.check", "permission": READ, "writes": False,
     "description": "看新鲜度 + 四种同步策略各自会做什么（只做决定，不执行）", "input": {}},
    {"name": "uos.sources.coverage", "permission": READ, "writes": False,
     "description": "已注册来源的覆盖、传输状态、内容新鲜度与完整性", "input": {}},
    {"name": "uos.sync.run", "permission": READ, "writes": True,
     "description": "按策略同步（只读来源 + 写自己的证据）",
     "input": {"policy": "SYNC_NEVER|SYNC_IF_STALE|SYNC_REQUIRED|SYNC_AFTER_ACTION",
               "sources": "list[str]", "dry_run": "bool"}},
    {"name": "uos.event.append", "permission": READ, "writes": True,
     "description": "往只追加的事件日志里写一条（§6 允许：客观事实）",
     "input": {"source": "str", "event_type": "str", "payload": "dict"}},
    {"name": "uos.memory.propose", "permission": READ, "writes": True,
     "description": "产出**记忆候选**（不会写进记忆，等人提交）",
     "input": {"content": "str", "tier": "str", "tags": "list[str]", "key": "str"}},
    {"name": "uos.task.update", "permission": CONFIRM, "writes": True,
     "description": "改任务的可编辑字段（标题/截止/优先级/标签）——**不能改 status**",
     "input": {"task_id": "str", "fields": "dict", "approval_id": "str"}},
    {"name": "uos.timeline", "permission": READ, "writes": False,
     "description": "「X 最近发生了什么？」——只由证据 + Agent 会话拼出来的时间线",
     "input": {"q": "关键词（空=全部）", "days": "int（默认 30）", "limit": "int"}},
    {"name": "uos.observation.list", "permission": READ, "writes": False,
     "description": "统一世界观察（来源 / 变化 / 相关性 / 候选任务 / 生命周期）",
     "input": {"status": "str", "limit": "int"}},
    {"name": "uos.observation.summary", "permission": READ, "writes": False,
     "description": "观察层计数与当前关注面摘要", "input": {}},
    {"name": "uos.observation.run", "permission": READ, "writes": True,
     "description": "同步已注册来源并生成规范化观察（只读来源，写 UOS 自己的观察）",
     "input": {"sources": "list[str]", "expire_hours": "int"}},
    {"name": "uos.observation.runs", "permission": READ, "writes": False,
     "description": "观察运行账本：状态、触发方式、来源、变化/去重/候选、last_success 与 next_run",
     "input": {"limit": "int"}},
    {"name": "uos.briefing.get", "permission": READ, "writes": False,
     "description": "按日期和 MORNING/EVENING 查询真实简报、状态、引用与 generation_run_id",
     "input": {"kind": "MORNING|EVENING", "target_date": "YYYY-MM-DD"}},
    {"name": "uos.briefing.generate", "permission": READ, "writes": True,
     "description": "手动按日期生成一次早报或晚报（调试入口；同日同类型幂等）",
     "input": {"kind": "MORNING|EVENING", "target_date": "YYYY-MM-DD"}},
    {"name": "uos.schedule.list", "permission": READ, "writes": False,
     "description": "无日期任务的排期提议，明确区分 SYSTEM_PROPOSED / USER_CONFIRMED",
     "input": {"status": "str"}},
    {"name": "uos.schedule.propose", "permission": READ, "writes": True,
     "description": "为无日期任务生成排期提议；不改 Cairn 任务或日历",
     "input": {"horizon_days": "int", "limit": "int"}},
    {"name": "uos.schedule.confirm", "permission": CONFIRM, "writes": True,
     "description": "用户确认一个排期提议（仍然不改 Cairn，只记录 USER_CONFIRMED）",
     "input": {"proposal_id": "str", "note": "str", "approval_id": "str"}},
    {"name": "uos.cairn.tasks", "permission": READ, "writes": False,
     "description": "外部任务（Cairn）的**只读**快照：source=Cairn、带查询时间与新鲜度；"
                    "不会被复制成本地任务。不可用时返回明确状态，而不是「没有任务」",
     "input": {"status": "open|done|all", "q": "关键词", "limit": "int"}},
    # ---- 三个 namespace 里的 cairn.* / pigeon.* 只读契约（M1）----
    # 与 uos.* 同处一个工具面，这样 run.py api / MCP tools/list 一次就能列全。
    {"name": "cairn.health", "permission": READ, "writes": False,
     "description": "Cairn 是否在跑（进程/版本/计数）——只读契约", "input": {}},
    {"name": "cairn.today", "permission": READ, "writes": False,
     "description": "Cairn 里今天有什么（日程 / 到期任务）——只读契约", "input": {}},
    {"name": "cairn.tasks.list", "permission": READ, "writes": False,
     "description": "Cairn 的任务清单（外部任务权威；只读快照，不复制成 UOS 本地任务）",
     "input": {"status": "open|done|all", "q": "关键词", "limit": "int"}},
    {"name": "cairn.sources.status", "permission": READ, "writes": False,
     "description": "Cairn 的数据源状态（连接器 + Canvas 巡检）——只读契约", "input": {}},
    {"name": "cairn.profile", "permission": READ, "writes": False,
     "description": "Cairn 里的个人画像（关键词/课程代码）——只读契约", "input": {}},
    {"name": "pigeon.status", "permission": READ, "writes": False,
     "description": "Pigeon 邮件桥状态与最近任务——只读契约", "input": {}},
    {"name": "pigeon.budget", "permission": READ, "writes": False,
     "description": "Pigeon 记录的用量与预算——只读契约", "input": {}},
    # ---- M2：只读 Agent Gateway —— 一次调用聚合三系统 ----
    {"name": "uos.gateway.snapshot", "permission": READ, "writes": False,
     "description": "一次读三个系统的只读状态（cairn / uos / pigeon），每一块都带 available；"
                    "某个来源不可用时，其余照常返回", "input": {}},
    # ---- M4：行动链的最后一环 —— 执行回执 ----
    {"name": "pigeon.result.get", "permission": READ, "writes": False,
     "description": "执行回执（ExecutionReceipt）：读 Pigeon outbox 里真实发出的 `.eml.sent`——只读",
     "input": {"limit": "int"}},
    {"name": "uos.receipt.append", "permission": CONFIRM, "writes": True,
     "description": "把一条执行回执落成证据（执行方 + action_ref + 结果 + provenance），供评估引用",
     "input": {"executor": "str", "action_ref": "str", "result": "str", "status": "str",
               "raw_ref": "str", "approval_id": "str"}},
]

TOOL_NAMES = [t["name"] for t in TOOL_SPECS]
EDITABLE_TASK_FIELDS = ("title", "due_at", "priority", "tags", "notes", "project_id")
FORBIDDEN_TASK_FIELDS = ("status", "status_source", "status_evidence", "completion_criteria")

# 入参的 **JSON Schema**（每个工具一张）。单独放一张表，是为了让"给人看的 `input` 简写"
# 与"给机器用的 schema"都在同一处维护，且 MCP 清单可以原样导出。
_OBJ = "object"
_STR = {"type": "string"}
_INT = {"type": "integer"}
_BOOL = {"type": "boolean"}
_STR_LIST = {"type": "array", "items": {"type": "string"}}
_DICT = {"type": "object"}


def _schema(properties: dict, required: list[str] | None = None, **extra) -> dict:
    out = {"type": _OBJ, "properties": properties, "additionalProperties": False}
    if required:
        out["required"] = required
    out.update(extra)
    return out


INPUT_SCHEMAS = {
    "uos.agent_context": _schema({
        "request": dict(_STR, description="用户请求原文（用来做 Context Selection）"),
        "domains": _STR_LIST, "types": _STR_LIST,
        "freshness": dict(_STR, enum=["any", "recent", "confirmed"]),
        "limit": _INT, "allow_sync": _BOOL}),
    "uos.session.start": _schema({
        "request": _STR, "agent": _STR, "intent": _STR}),
    "uos.session.finish": _schema({
        "session_id": _STR, "result": _STR,
        "status": dict(_STR, enum=["done", "failed", "aborted"])}, ["session_id"]),
    "uos.session.get": _schema({"session_id": _STR}),
    "uos.context.query": _schema({
        "domains": _STR_LIST, "types": _STR_LIST,
        "freshness": dict(_STR, enum=["any", "recent", "confirmed"]),
        "limit": _INT, "q": _STR}),
    "uos.state.get": _schema({}),
    "uos.memory.search": _schema({
        "q": _STR, "limit": _INT,
        "tier": dict(_STR, enum=["working", "episodic", "semantic"])}),
    "uos.task.list": _schema({
        "status": dict(_STR, enum=["open", "done", "all"]), "limit": _INT}),
    "uos.task.evaluate": _schema({"task_id": _STR}, ["task_id"]),
    "uos.task.why": _schema({"task_id": _STR}, ["task_id"]),
    "uos.task.completion": _schema({"task_id": _STR}, ["task_id"]),
    "uos.project.get": _schema(
        {"project_id": _STR, "q": _STR},
        anyOf=[{"required": ["project_id"]}, {"required": ["q"]}]),
    "uos.opportunity.list": _schema({"limit": _INT}),
    "uos.evidence.search": _schema({
        "task": _STR, "subject": _STR, "source_type": _STR, "event": _STR,
        "min_confidence": dict(_STR, enum=["CONFIRMED", "HIGH", "MEDIUM", "LOW", "CONFLICTED"]),
        "include_inactive": _BOOL}),
    "uos.evidence.why": _schema({"task_id": _STR, "subject": _STR}),
    "uos.sync.check": _schema({}),
    "uos.sources.coverage": _schema({}),
    "uos.sync.run": _schema({
        "policy": dict(_STR, enum=["SYNC_NEVER", "SYNC_IF_STALE", "SYNC_REQUIRED",
                                   "SYNC_AFTER_ACTION"]),
        "sources": _STR_LIST, "dry_run": _BOOL}),
    "uos.event.append": _schema({"source": _STR, "event_type": _STR, "payload": _DICT},
                                ["event_type"]),
    "uos.memory.propose": _schema({
        "content": _STR, "tier": dict(_STR, enum=["working", "episodic", "semantic"]),
        "tags": _STR_LIST, "key": _STR}, ["content"]),
    "uos.task.update": _schema({
        "task_id": _STR, "fields": _DICT, "approval_id": _STR}, ["task_id", "fields"]),
    "uos.timeline": _schema({"q": _STR, "days": _INT, "limit": _INT}),
    "uos.observation.list": _schema({
        "status": _STR, "limit": _INT}),
    "uos.observation.summary": _schema({}),
    "uos.observation.run": _schema({
        "sources": _STR_LIST, "expire_hours": _INT}),
    "uos.observation.runs": _schema({"limit": _INT}),
    "uos.briefing.get": _schema({
        "kind": dict(_STR, enum=["MORNING", "EVENING"]),
        "target_date": _STR}),
    "uos.briefing.generate": _schema({
        "kind": dict(_STR, enum=["MORNING", "EVENING"]),
        "target_date": _STR}),
    "uos.schedule.list": _schema({"status": _STR}),
    "uos.schedule.propose": _schema({
        "horizon_days": _INT, "limit": _INT}),
    "uos.schedule.confirm": _schema({
        "proposal_id": _STR, "note": _STR, "approval_id": _STR}, ["proposal_id"]),
    "uos.cairn.tasks": _schema({
        "status": dict(_STR, enum=["open", "done", "all"]),
        "q": _STR, "limit": _INT}),
    "cairn.health": _schema({}),
    "cairn.today": _schema({}),
    "cairn.tasks.list": _schema({
        "status": dict(_STR, enum=["open", "done", "all"]), "q": _STR, "limit": _INT}),
    "cairn.sources.status": _schema({}),
    "cairn.profile": _schema({}),
    "pigeon.status": _schema({}),
    "pigeon.budget": _schema({}),
    "uos.gateway.snapshot": _schema({}),
    "pigeon.result.get": _schema({"limit": _INT}),
    "uos.receipt.append": _schema({
        "executor": _STR, "action_ref": _STR, "result": _STR, "status": _STR,
        "raw_ref": _STR, "approval_id": _STR}, ["executor", "action_ref"]),
}


def tool_specs() -> list[dict]:
    """给机器看的清单：原始字段 + `input_schema`（JSON Schema）。"""
    out = []
    for s in TOOL_SPECS:
        spec = dict(s)
        spec["input_schema"] = INPUT_SCHEMAS.get(s["name"]) or _schema({})
        out.append(spec)
    return out


class ToolError(RuntimeError):
    pass


def compact_freshness(svc) -> dict:
    full = fr.state_freshness(svc)
    return {"state": full["state"], "last_rebuilt": full["last_rebuilt"],
            "stale_sources": full["stale_sources"],
            "sources": [{"source": r["source"], "freshness": r["freshness"],
                         "phrase": r["phrase"]} for r in full["source_freshness"]]}


def _envelope(svc, tool: str, data, *, unknowns=None, conflicts=None, notes=None,
              freshness=None) -> dict:
    return {
        "ok": True, "schema": "uos.tool_result.v1", "tool": tool,
        "as_of": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "data": data,
        "freshness": freshness if freshness is not None else compact_freshness(svc),
        "unknowns": list(unknowns or []),
        "conflicts": list(conflicts or []),
        "notes": list(notes or []),
    }


def _unresolved(svc) -> list[dict]:
    out = [{"kind": "context", "id": c["id"], "content": c["content"]}
           for c in svc.ctx.unresolved_conflicts()]
    out += [{"kind": "memory", "id": m["id"], "content": m["content"]}
            for m in svc.mem.conflicts()]
    out += [{"kind": "evidence", "id": e["id"],
             "content": f"{e.get('subject')} / {e.get('event')}"}
            for e in svc.evidence.conflicts()]
    return out


# ---------------------------------------------------------------- 各工具实现
def _session_start(svc, p, ctx):
    """开一次会话。**标准工具路径** —— 普通 MCP 客户端也能发现并调用它。"""
    rec = svc.sessions.start(p.get("request") or ctx.get("request") or "",
                            agent=p.get("agent") or ctx.get("agent") or "agent",
                            intent=p.get("intent") or "")
    return _envelope(svc, "uos.session.start",
                     {"session_id": rec["id"], "session": rec},
                     notes=["会话记的是**可核查的事实**（用了什么工具、选了哪些上下文、"
                            "产生了什么证据、给了什么结论），不是模型的私有思考过程",
                            "后续工具调用带上 session_id（或 MCP 的 session 参数）"
                            "就会自动归到这次会话"])


def _session_require(svc, sid: str) -> dict:
    rec = svc.sessions.get(sid) if sid else None
    if not rec:
        raise ToolError(f"没有这个会话：{sid or '（空）'}（先用 uos.session.start 开一个）")
    return rec


def _session_finish(svc, p, ctx):
    sid = p.get("session_id") or ctx.get("session_id") or ""
    _session_require(svc, sid)
    status = (p.get("status") or "done").lower()
    if status not in ("done", "failed", "aborted"):
        raise ToolError(f"会话结束状态只能是 done / failed / aborted，收到 {status}")
    rec = svc.sessions.finish(sid, p.get("result") or "", status=status)
    return _envelope(svc, "uos.session.finish",
                     {"session_id": sid, "status": rec["status"],
                      "finished_at": rec["finished_at"],
                      "tools_used": len(rec.get("tools_used") or []),
                      "evidence_created": len(rec.get("evidence_created") or []),
                      "unresolved": list(rec.get("unresolved") or [])},
                     notes=["会话只追加不改写：结束之后再问，答案和当时一致"])


def _session_get(svc, p, ctx):
    sid = p.get("session_id") or ctx.get("session_id") or ""
    rec = _session_require(svc, sid)
    open_note = ("这个会话还没结束（status=open）—— 它记到一半，别当作已完成的记账"
                 if rec.get("status") == "open" else
                 f"会话状态：{rec.get('status')}")
    return _envelope(svc, "uos.session.get",
                     {"session_id": sid, "session": rec,
                      "markdown": svc.sessions.render(sid),
                      "summary": {"tools_used": len(rec.get("tools_used") or []),
                                  "context_used": (rec.get("context_used") or {}).get("count", 0),
                                  "sources_synced": len(rec.get("sources_synced") or []),
                                  "actions": len(rec.get("actions") or []),
                                  "evidence_created": len(rec.get("evidence_created") or []),
                                  "decisions": len(rec.get("decisions") or []),
                                  "memory_candidates": len(rec.get("memory_candidates") or [])},
                      "unresolved": list(rec.get("unresolved") or [])},
                     notes=[open_note])


def _agent_context(svc, p, ctx):
    """§13 的桥：一次给出"处理这个请求最少需要知道什么"。

    默认 `allow_sync=False`：**工具调用不偷偷去同步**。要不要碰来源，
    由调用方显式决定（`uos.sync.check` 看该不该、`uos.sync.run` 去执行），
    这样"读一次上下文"不会变成有副作用的操作。
    """
    from .context_packet import build as build_packet
    request = p.get("request") or ctx.get("request") or ""
    limit = int(p.get("limit") or 12)
    allow_sync = bool(p.get("allow_sync"))
    packet = build_packet(svc, request, domains=p.get("domains"), types=p.get("types"),
                          freshness_filter=p.get("freshness") or "any", limit=limit,
                          allow_sync=allow_sync, session_id=ctx.get("session_id") or "",
                          agent=ctx.get("agent") or "agent")
    return _envelope(svc, "uos.agent_context", packet, freshness=packet["freshness"],
                     unknowns=packet["unknowns"],
                     conflicts=[c["id"] for c in packet["conflicts"]],
                     notes=[f"这是**最小必要**上下文（预算 {limit} 条），不是全量 Personal Context",
                            f"allow_sync={allow_sync}"
                            + ("：本次按策略同步了来源" if packet["sync"]["synced"]
                               else "：没有碰任何来源")])


def _context_query(svc, p, ctx):
    from .context_packet import select_context
    q = p.get("q") or ctx.get("request") or ""
    items = select_context(svc, q, domains=p.get("domains"), types=p.get("types"),
                           freshness=p.get("freshness", "any"),
                           limit=int(p.get("limit") or 12))
    return _envelope(svc, "uos.context.query",
                     {"count": len(items), "items": items},
                     notes=[f"选择规则：domains={p.get('domains') or '全部'}，"
                            f"types={p.get('types') or '全部'}，freshness={p.get('freshness', 'any')}，"
                            f"limit={p.get('limit') or 12}（**不是全量**）"])


def _state_get(svc, p, ctx):
    return _envelope(svc, "uos.state.get", svc.state.get(), freshness=fr.state_freshness(svc))


def _memory_search(svc, p, ctx):
    q = p.get("q") or ctx.get("request") or ""
    hits = svc.mem.retrieve(q, tier=p.get("tier") or None, limit=int(p.get("limit") or 8))
    return _envelope(svc, "uos.memory.search", {"count": len(hits), "items": hits},
                     notes=["确定性关键词/标签打分；不含向量检索"])


def _task_list(svc, p, ctx):
    status = (p.get("status") or "open").lower()
    tasks = svc.plan.col("tasks").all()
    if status != "all":
        tasks = [t for t in tasks if t.get("status") == status]
    limit = int(p.get("limit") or 30)
    return _envelope(svc, "uos.task.list",
                     {"count": len(tasks), "items": [
                         {"id": t["id"], "title": t.get("title"), "status": t.get("status"),
                          "due_at": t.get("due_at"), "priority": t.get("priority"),
                          "criteria_count": len(t.get("completion_criteria") or []),
                          "status_source": t.get("status_source")} for t in tasks[:limit]]},
                     unknowns=[f"{len([t for t in tasks if not (t.get('completion_criteria') or [])])}"
                               " 个任务没有完成判据" ]
                     if any(not (t.get("completion_criteria") or []) for t in tasks) else [])


def _task_evaluate(svc, p, ctx):
    task_id = p.get("task_id")
    if not task_id:
        raise ToolError("uos.task.evaluate 需要 task_id")
    res = svc.evaluator.evaluate(task_id)
    return _envelope(svc, "uos.task.evaluate", res, conflicts=res.get("conflicts") or [],
                     notes=["结论由证据 + 判据得出；本调用**不会**改动任务状态"])


def _task_why(svc, p, ctx):
    task_id = p.get("task_id")
    if not task_id:
        raise ToolError("uos.task.why 需要 task_id")
    res = svc.evaluator.evaluate(task_id)
    out = dict(res)
    out["markdown"] = svc.evaluator.render(res)
    return _envelope(svc, "uos.task.why", out, conflicts=res.get("conflicts") or [])


def _task_completion(svc, p, ctx):
    task_id = p.get("task_id")
    if not task_id:
        raise ToolError("uos.task.completion 需要 task_id")
    from ..evidence.completion import completion_interface
    res = completion_interface(svc, task_id)
    return _envelope(
        svc, "uos.task.completion", res,
        unknowns=[row.get("reason") or "" for row in
                  res["uncertainty"].get("missing_evidence") or []],
        conflicts=res["uncertainty"].get("conflicts") or [],
        notes=["只读结果；不会修改任务状态",
               "DONE 仅来自满足全部必需判据的直接证据；缺失证据保持 UNKNOWN"],
    )


def _project_get(svc, p, ctx):
    pid = p.get("project_id")
    rec = svc.plan.col("projects").get(pid) if pid else None
    if rec is None and p.get("q"):
        from ..memory import _tokens
        q = _tokens(p["q"])
        best = max(svc.plan.col("projects").all(),
                   key=lambda r: len(q & _tokens(r.get("title") or "")), default=None)
        rec = best if best and len(q & _tokens(best.get("title") or "")) else None
    if rec is None:
        raise ToolError("找不到这个项目（给 project_id 或 q）")
    tasks = [t for t in svc.plan.col("tasks").all() if t.get("project_id") == rec["id"]]
    return _envelope(svc, "uos.project.get",
                     {"project": rec, "tasks": tasks,
                      "updates": (rec.get("updates") or [])[-5:]})


def _opportunity_list(svc, p, ctx):
    opps = svc.opp.col.all()
    ranked = sorted(opps, key=lambda o: -svc.opp.score(o)["net"])[: int(p.get("limit") or 10)]
    items = [{"id": o["id"], "title": o["title"], "deadline": o.get("deadline"),
              "status": o.get("status"), "net": svc.opp.score(o)["net"],
              "basis": o.get("basis") or ""} for o in ranked]
    return _envelope(svc, "uos.opportunity.list", {"count": len(items), "items": items},
                     notes=["net 是**估计**，不是客观事实；依据栏为空时先补依据"])


def _evidence_search(svc, p, ctx):
    recs = svc.evidence.query(task=p.get("task") or "", subject=p.get("subject") or "",
                              source_type=p.get("source_type") or "",
                              event=p.get("event") or "",
                              min_confidence=p.get("min_confidence") or "",
                              include_inactive=bool(p.get("include_inactive")))
    return _envelope(svc, "uos.evidence.search", {"count": len(recs), "items": recs},
                     conflicts=[r["id"] for r in recs if r.get("confidence") == "CONFLICTED"])


def _evidence_why(svc, p, ctx):
    task_id = p.get("task_id") or ""
    subject = p.get("subject") or ""
    if task_id and svc.plan.col("tasks").get(task_id):
        res = svc.evaluator.evaluate(task_id)
        return _envelope(svc, "uos.evidence.why", res, conflicts=res.get("conflicts") or [])
    recs = svc.evidence.query(subject=subject, include_inactive=True) if subject else []
    if not recs:
        raise ToolError("给 task_id 或 subject，且要有对应证据")
    return _envelope(svc, "uos.evidence.why", {"subject": subject, "count": len(recs),
                                               "items": recs})


def _sync_check(svc, p, ctx):
    plans = {policy: fr.decide_sync(svc, policy) for policy in fr.POLICIES}
    return _envelope(svc, "uos.sync.check",
                     {"freshness": fr.state_freshness(svc), "plans": plans},
                     notes=["本调用只做决定，不会同步"])


def _sources_coverage(svc, p, ctx):
    out = fr.source_coverage(svc)
    unknowns = [
        f"{row.get('category')}: {row.get('completeness')}"
        for row in out.get("categories") or []
        if row.get("completeness") == "UNKNOWN"
    ]
    return _envelope(svc, "uos.sources.coverage", out, unknowns=unknowns,
                     notes=["UNREGISTERED 不等于零内容；只代表没有已登记来源"])


def _sync_run(svc, p, ctx):
    policy = (p.get("policy") or fr.SYNC_IF_STALE).upper()
    decision = fr.decide_sync(svc, policy, sources=p.get("sources"))
    if not decision["will_sync"]:
        return _envelope(svc, "uos.sync.run",
                         {"policy": policy, "synced": [], "result": None,
                          "decision": decision},
                         notes=[decision["reason"]])
    result = svc.sync.sync(decision["will_sync"], dry_run=bool(p.get("dry_run")))
    return _envelope(svc, "uos.sync.run",
                     {"policy": policy, "synced": decision["will_sync"], "result": result,
                      "decision": decision},
                     notes=[decision["reason"]])


def _event_append(svc, p, ctx):
    """Agent 只能写**自己名下**的事件。

    §四（Phase 9）：外部 Agent 不能通过参数把自己伪装成用户确认、Git 提交、正式邮件
    或设备事件，也不能用"追加一条事实"的方式绕过证据评估与完成判据。
    真正的创建者来自**调用上下文**，不是调用方自报的 `source`。
    """
    from ..evidence import events as ev
    claimed = str(p.get("source") or "").strip()
    etype = str(p.get("event_type") or "").strip()
    if not etype:
        raise ToolError("uos.event.append 需要 event_type")
    if ev.is_reserved_source(claimed):
        raise ToolError(
            f"不能把事件记在「{ev.base_source(claimed)}」名下：那是用户 / 外部来源的通道。"
            f"Agent 只能写自己名下的事件（会记成 {ev.agent_source(ctx.get('agent'))}）。"
            "要反映外部事实，请去同步对应来源（uos.sync.run），而不是自己写一条。")
    if ev.is_fact_event(etype):
        raise ToolError(
            f"「{etype}」是**事实类**事件（能直接支撑完成判据），Agent 不能自己断言它 —— "
            "它只能由对应适配器（Git / 邮箱 / 文件 / 日历）同步得到，或由用户本人确认。"
            "如果你确实执行了动作，请让写边界记录成 AgentAction 证据"
            "（它自带创建者与 LOW 置信度），再用 uos.task.evaluate 看结论。")
    agent = ctx.get("agent") or "agent"
    payload = dict(p.get("payload") or {})
    if claimed:                       # 保留自报标签，但它不是权威来源
        payload.setdefault("claimed_label", claimed)
    rec = svc.events.append(source=ev.agent_source(agent), event_type=etype, payload=payload,
                            actor="agent", agent=agent)
    return _envelope(svc, "uos.event.append", rec,
                     notes=["事件日志只追加：写进去就不能改，也不能删",
                            f"来源由调用上下文决定：{rec['source']}（不是调用方自报的字段）",
                            "这条属于 **Agent 自述**（actor=agent）：它能当线索，"
                            "但不能替代外部核实，也不构成完成判据的依据"])


def _memory_propose(svc, p, ctx):
    content = p.get("content")
    if not content:
        raise ToolError("uos.memory.propose 需要 content")
    out = boundary.WriteBoundary(svc).propose_memory(
        content, tier=p.get("tier") or "semantic", tags=p.get("tags"),
        key=p.get("key") or "", by=ctx.get("agent", "agent"))
    sid = ctx.get("session_id") or ""
    cand_id = (out.get("candidate") or {}).get("id")
    if sid and cand_id:            # 候选也算这次会话的产出（回放时看得到）
        svc.sessions.record_memory_candidates(sid, [cand_id])
    return _envelope(svc, "uos.memory.propose", out,
                     notes=["这是**候选**；记忆不会被直接写入（§7）"])


def _task_update(svc, p, ctx):
    from .. import permissions as perm
    task_id = p.get("task_id")
    fields = dict(p.get("fields") or {})
    if not task_id:
        raise ToolError("uos.task.update 需要 task_id")
    bad = [f for f in fields if f in FORBIDDEN_TASK_FIELDS]
    if bad:
        raise ToolError(
            f"不能直接改 {', '.join(bad)}（§9）：任务状态要由证据 + 完成判据得出。"
            "请用 uos.event.append / AgentAction 证据 + uos.task.evaluate。")
    unknown = [f for f in fields if f not in EDITABLE_TASK_FIELDS]
    if unknown:
        raise ToolError(f"这些字段不允许改：{', '.join(unknown)}"
                        f"（可改：{', '.join(EDITABLE_TASK_FIELDS)}）")
    # YELLOW：需要人批准 —— 而且批准**绑定到这一个动作**（工具 + 任务 + 具体字段与值）
    fingerprint = perm.action_fingerprint(tool="uos.task.update", target=task_id,
                                          params={"task_id": task_id, "fields": fields})
    approval_id = p.get("approval_id") or ctx.get("approval_id")
    check = svc.gate.check(approval_id, fingerprint) if approval_id \
        else {"ok": False, "reason": "没有提供 approval_id"}
    if not check["ok"]:
        # 只在"根本没给批准"时登记新的待批准；给了不可用/不匹配的批准则只拒绝，
        # 避免重放旧批准刷出一串无意义的 pending（§三.6）。
        if approval_id:
            permission = {"decision": "rejected", "level": "YELLOW",
                          "reason": check["reason"], "request_id": None}
        else:
            permission = svc.gate.request("update task fields", tool="uos.task.update",
                                          detail={"task_id": task_id,
                                                  "fields": perm.normalize_params(fields)},
                                          level="YELLOW", fingerprint=fingerprint,
                                          target=task_id)
        notes = [f"需要用户确认（{permission['level']}）：{check['reason']}。"]
        if permission.get("request_id"):
            notes += [f"批准命令：python run.py perm approve {permission['request_id']}",
                      "这条批准只对**这一次动作**有效（工具 + 任务 + 字段值都绑定），"
                      "换个参数就是另一个动作。"]
        else:
            notes += ["这条批准要么已用过，要么绑定的不是这个动作：请重新发起一次，"
                      "为新动作单独申请批准。"]
        return {"ok": False, "schema": "uos.tool_result.v1", "tool": "uos.task.update",
                "blocked": True, "permission": permission, "reason": check["reason"],
                "data": {"task_id": task_id, "fields": sorted(fields)},
                "freshness": compact_freshness(svc), "unknowns": [], "conflicts": [],
                "notes": notes}
    svc.gate.consume(approval_id, fingerprint)      # 先消费：一次一用
    task = svc.plan.col("tasks").get(task_id)
    if not task:
        raise ToolError(f"没有这个任务：{task_id}")
    for k, v in fields.items():
        task[k] = v
    task["updated_at"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    svc.plan.col("tasks").put(task)
    return _envelope(svc, "uos.task.update",
                     {"task_id": task_id, "updated": sorted(fields), "status": task.get("status")},
                     notes=["状态没有被改动（如果传了 status 会直接被拒绝）"])


def _timeline(svc, p, ctx):
    from . import timeline as tl
    res = tl.build(svc, p.get("q") or ctx.get("request") or "",
                   days=int(p.get("days") or 30), limit=int(p.get("limit") or 40))
    return _envelope(svc, "uos.timeline", res,
                     notes=res["notes"] + ([f"（{res['count']} 条，显示 {res['shown']} 条）"]))


def _observation_list(svc, p, ctx):
    from ..observations import ObservationStore
    rows = ObservationStore(getattr(svc, "data_dir", None)).all()
    status = str(p.get("status") or "").upper()
    if status:
        rows = [r for r in rows if r.get("status") == status]
    rows = rows[:max(1, int(p.get("limit") or 50))]
    return _envelope(svc, "uos.observation.list",
                     {"items": rows, "count": len(rows)},
                     notes=["possible_task / possible_deadline 是 INFERRED 候选，不是承诺"])


def _observation_summary(svc, p, ctx):
    from ..observations import ObservationStore
    from ..observation_daemon import status
    data = ObservationStore(getattr(svc, "data_dir", None)).summary()
    data["daemon"] = status(getattr(svc, "data_dir", None))
    data["trigger_mode"] = data["daemon"].get("trigger_mode") or "manual"
    return _envelope(
        svc, "uos.observation.summary", data,
        notes=["当前实现是定时 polling，不是常驻文件事件 watcher；"
               "实际 interval / last_success / next_run 以 daemon 字段为准"])


def _observation_run(svc, p, ctx):
    from ..observations import observe
    result = observe(svc, source_ids=p.get("sources") or None,
                     expire_hours=int(p.get("expire_hours") or 168))
    return _envelope(svc, "uos.observation.run", result,
                     unknowns=result.get("unknowns") or [],
                     notes=["只同步已注册来源；观察不直接修改任务完成状态"])


def _observation_runs(svc, p, ctx):
    from ..observations import ObservationRunStore
    rows = ObservationRunStore(getattr(svc, "data_dir", None)).tail(
        int(p.get("limit") or 20))
    return _envelope(
        svc, "uos.observation.runs",
        {"items": rows, "count": len(rows)},
        unknowns=[text for row in rows
                  if row.get("status") in ("FAILED", "BLOCKED")
                  for text in (row.get("errors") or [])],
        notes=["RUNNING/SUCCESS/PARTIAL/FAILED/BLOCKED 是运行状态；"
               "OBSERVED/PROPOSED/EXECUTED/VERIFIED 是不同阶段"])


def _briefing_get(svc, p, ctx):
    from .. import briefings

    kind = str(p.get("kind") or briefings.MORNING)
    target_date = str(p.get("target_date") or dt.datetime.now(
        dt.timezone(dt.timedelta(hours=8))).date().isoformat())
    result = briefings.BriefingStore(getattr(svc, "data_dir", None)).query(
        briefings.normalize_kind(kind), target_date)
    return _envelope(
        svc, "uos.briefing.get", result,
        unknowns=result.get("unknowns") or [],
        notes=[f"status={result.get('status')}；旧简报不会在失败后静默冒充新结果"])


def _briefing_generate(svc, p, ctx):
    from .. import briefings

    kind = briefings.normalize_kind(str(p.get("kind") or briefings.MORNING))
    rec = briefings.generate_now(
        svc, kind, target_date=str(p.get("target_date") or ""))
    briefing_id = str(rec.get("briefing_id") or "")
    target_date = str(p.get("target_date") or dt.datetime.now(
        dt.timezone(dt.timedelta(hours=8))).date().isoformat())
    if not briefing_id:
        latest = briefings.BriefingStore(
            getattr(svc, "data_dir", None)).latest(kind, target_date)
        briefing_id = str((latest or {}).get("briefing_id") or "")
    data = briefings.BriefingStore(getattr(svc, "data_dir", None)).get(briefing_id) \
        if briefing_id else {}
    return _envelope(
        svc, "uos.briefing.generate",
        {"run": rec, "briefing": data or None},
        unknowns=list((data or {}).get("unknowns") or []),
        notes=["这是本地派生产物的手动调试入口；不会发送消息、提交作业或修改外部日历"])


def _schedule_list(svc, p, ctx):
    from ..scheduling import list_proposals
    result = list_proposals(getattr(svc, "data_dir", None), status=p.get("status") or "")
    return _envelope(svc, "uos.schedule.list", result,
                     notes=["PENDING 且 authority=SYSTEM_PROPOSED 的条目不是用户承诺"])


def _schedule_propose(svc, p, ctx):
    from ..scheduling import propose_undated
    result = propose_undated(svc, horizon_days=int(p.get("horizon_days") or 7),
                             limit=int(p.get("limit") or 20))
    return _envelope(svc, "uos.schedule.propose", result,
                     unknowns=result.get("unknowns") or [],
                     notes=["只写排期提议；Cairn 任务与日历一个字都没有改"])


def _schedule_confirm(svc, p, ctx):
    from .. import permissions as perm
    from ..scheduling import ScheduleProposalStore
    proposal_id = str(p.get("proposal_id") or "").strip()
    if not proposal_id:
        raise ToolError("uos.schedule.confirm 需要 proposal_id")
    store = ScheduleProposalStore(getattr(svc, "data_dir", None))
    row = store.get(proposal_id)
    if not row:
        raise ToolError(f"没有这个排期提议：{proposal_id}")
    fingerprint = perm.action_fingerprint(
        tool="uos.schedule.confirm", target=proposal_id,
        params={"proposal_id": proposal_id, "note": str(p.get("note") or "")})
    approval_id = p.get("approval_id") or ctx.get("approval_id")
    check = svc.gate.check(approval_id, fingerprint) if approval_id \
        else {"ok": False, "reason": "没有提供 approval_id"}
    if not check["ok"]:
        if approval_id:
            permission = {"decision": "rejected", "level": "YELLOW",
                          "reason": check["reason"], "request_id": None}
        else:
            permission = svc.gate.request(
                "确认排期提议", tool="uos.schedule.confirm",
                detail={"proposal_id": proposal_id, "title": row.get("title"),
                        "proposed_date": row.get("proposed_date")},
                level="YELLOW", fingerprint=fingerprint, target=proposal_id)
        return {"ok": False, "schema": "uos.tool_result.v1",
                "tool": "uos.schedule.confirm", "blocked": True,
                "permission": permission, "reason": check["reason"],
                "data": {"proposal_id": proposal_id}, "freshness": compact_freshness(svc),
                "unknowns": [], "conflicts": [], "notes": ["需要用户确认排期提议"]}
    svc.gate.consume(approval_id, fingerprint)
    confirmed = store.confirm(proposal_id, by="user", note=str(p.get("note") or ""))
    return _envelope(svc, "uos.schedule.confirm", confirmed,
                     notes=["已记录 USER_CONFIRMED；Cairn 任务和日历仍未修改"])


def _cairn_tasks(svc, p, ctx):
    """外部任务只读快照 —— 查不到就说查不到，绝不报"没有任务"。"""
    from . import external_tasks
    view = external_tasks.cairn_tasks(svc, status=p.get("status") or "open",
                                      q=p.get("q") or "", limit=int(p.get("limit") or 30))
    unknowns = [view["unknown"]] if view.get("unknown") else []
    notes = [view["note"], f"外部标识依据：{view['id_basis']}"]
    if view.get("available"):
        notes.append("这是上一次查询时的快照；要看最新请再调一次或用 uos.sync.check")
    return _envelope(svc, "uos.cairn.tasks", view, unknowns=unknowns, notes=notes)


def _adapter_missing(which: str) -> dict:
    """跨系统读不到时统一的三态之一：明确的「不可用」，绝不冒充「没有」。"""
    return {"available": False, "source": which,
            "reason": f"本进程没有接 {which} 适配器（离线运行或未配置）",
            "unknown": f"{which} 没接上：无法确认 —— 这**不等于**「没有」"}


def _external_read(svc, tool: str, attr: str, method: str) -> dict:
    """`cairn.*` / `pigeon.*` 只读契约的公共实现。

    永不抛异常：适配器缺失、方法缺失、网络失败、返回形状异常，全部折成
    `available: False` + 可读 `reason`，并带 `unknown` 说明「查不到 ≠ 没有」。
    """
    label = attr.capitalize()
    adapter = getattr(svc, attr, None)
    if adapter is None:
        missing = _adapter_missing(label)
        return _envelope(svc, tool, missing, unknowns=[missing["unknown"]])
    fn = getattr(adapter, method, None)
    if not callable(fn):
        return _envelope(svc, tool, {"available": False, "source": label,
                                     "reason": f"适配器没有 {method}() 方法"})
    try:
        res = fn() or {}
    except Exception as exc:  # noqa: BLE001 - 契约面兜底
        res = {"ok": False, "error": str(exc)}
    if not isinstance(res, dict) or res.get("ok") is False:
        return _envelope(svc, tool,
                         {"available": False, "source": label,
                          "error": (res or {}).get("error") or "适配器返回异常"},
                         notes=[f"{label} 不可用：这是明确的不可用，不是「没有数据」"])
    if isinstance(res.get("data"), dict):
        payload = res["data"]
    else:
        payload = {k: v for k, v in res.items() if k != "ok"}
    return _envelope(svc, tool, {"available": True, "source": label, **payload})


def _cairn_health(svc, p, ctx):
    return _external_read(svc, "cairn.health", "cairn", "health")


def _cairn_today(svc, p, ctx):
    return _external_read(svc, "cairn.today", "cairn", "today")


def _cairn_tasks_list(svc, p, ctx):
    """`cairn.tasks.list` 与 `uos.cairn.tasks` 走同一条只读逻辑；这是规范名。"""
    from . import external_tasks
    view = external_tasks.cairn_tasks(svc, status=p.get("status") or "open",
                                      q=p.get("q") or "", limit=int(p.get("limit") or 30))
    unknowns = [view["unknown"]] if view.get("unknown") else []
    notes = [view["note"], f"外部标识依据：{view['id_basis']}"]
    return _envelope(svc, "cairn.tasks.list", view, unknowns=unknowns, notes=notes)


def _cairn_sources_status(svc, p, ctx):
    return _external_read(svc, "cairn.sources.status", "cairn", "sources")


def _cairn_profile(svc, p, ctx):
    return _external_read(svc, "cairn.profile", "cairn", "profile")


def _pigeon_status(svc, p, ctx):
    return _external_read(svc, "pigeon.status", "pigeon", "status")


def _pigeon_budget(svc, p, ctx):
    return _external_read(svc, "pigeon.budget", "pigeon", "budget")


def _read_block(svc, attr: str, calls) -> dict:
    """聚合一块外部来源：每个子项都带 available，某个挂了不影响其它。"""
    adapter = getattr(svc, attr, None)
    label = attr.capitalize()
    if adapter is None:
        return {"available": False, "source": label,
                "reason": f"没有接 {label} 适配器（离线运行）"}
    block = {"available": True, "source": label}
    for key, method, args in calls:
        fn = getattr(adapter, method, None)
        if not callable(fn):
            block[key] = {"available": False, "reason": f"适配器没有 {method}()"}
            continue
        try:
            res = fn(*args) or {}
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "error": str(exc)}
        if not isinstance(res, dict) or res.get("ok") is False:
            block[key] = {"available": False,
                          "reason": (res or {}).get("error") or "调用失败"}
            continue
        if isinstance(res.get("data"), dict):
            payload = res["data"]
        else:
            payload = {k: v for k, v in res.items() if k != "ok"}
        block[key] = {"available": True, **payload}
    return block


def _gateway_snapshot(svc, p, ctx):
    out = {
        "cairn": _read_block(svc, "cairn", [("health", "health", ()),
                                            ("today", "today", ())]),
        "pigeon": _read_block(svc, "pigeon", [("status", "status", ()),
                                              ("budget", "budget", ())]),
    }
    try:
        out["uos"] = {"available": True, "source": "University OS",
                      "state": svc.state.get(), "freshness": fr.state_freshness(svc)}
    except Exception as exc:  # noqa: BLE001
        out["uos"] = {"available": False, "source": "University OS", "reason": str(exc)}
    degraded = [k for k, v in out.items() if not v.get("available")]
    notes = ["这是**只读聚合**：Agent 不拥有这些数据，也不改任何状态。"]
    if degraded:
        notes.append("不可用（已如实标注，不等于「没有」）：" + "、".join(degraded))
    return _envelope(svc, "uos.gateway.snapshot", out, notes=notes)


def _pigeon_results(svc, p, ctx):
    if getattr(svc, "pigeon", None) is None:
        missing = _adapter_missing("Pigeon")
        return _envelope(svc, "pigeon.result.get", missing, unknowns=[missing["unknown"]])
    try:
        res = svc.pigeon.results(limit=int(p.get("limit") or 20)) or {}
    except Exception as exc:  # noqa: BLE001
        res = {"ok": False, "error": str(exc)}
    if not isinstance(res, dict) or res.get("ok") is False:
        return _envelope(svc, "pigeon.result.get",
                         {"available": False,
                          "error": (res or {}).get("error") or "读取失败"})
    return _envelope(svc, "pigeon.result.get",
                     {"available": True, **res.get("data", {})})


def _receipt_append(svc, p, ctx):
    """把执行回执落成证据（YELLOW：一次一用的人批准）。"""
    from .. import permissions as perm
    from ..evidence.model import Evidence, LOW
    executor = str(p.get("executor") or "").strip()
    action_ref = str(p.get("action_ref") or "").strip()
    if not executor or not action_ref:
        raise ToolError("uos.receipt.append 需要 executor 与 action_ref")
    status = str(p.get("status") or "completed")
    result = p.get("result") or ""
    raw_ref = p.get("raw_ref") or ""
    fingerprint = perm.action_fingerprint(tool="uos.receipt.append", target=action_ref,
                                          params={"executor": executor,
                                                  "action_ref": action_ref})
    approval_id = p.get("approval_id") or ctx.get("approval_id")
    check = svc.gate.check(approval_id, fingerprint) if approval_id \
        else {"ok": False, "reason": "没有提供 approval_id"}
    if not check["ok"]:
        if approval_id:
            permission = {"decision": "rejected", "level": "YELLOW",
                          "reason": check["reason"], "request_id": None}
        else:
            permission = svc.gate.request(
                "记录执行回执", tool="uos.receipt.append",
                detail={"executor": executor, "action_ref": action_ref, "status": status},
                level="YELLOW", fingerprint=fingerprint, target=action_ref)
        notes = [f"需要用户确认（{permission['level']}）：{check['reason']}。"]
        if permission.get("request_id"):
            notes += [f"批准命令：python run.py perm approve {permission['request_id']}",
                      "这条批准只对**这一次动作**有效（工具 + 动作引用都绑定）。"]
        return {"ok": False, "schema": "uos.tool_result.v1", "tool": "uos.receipt.append",
                "blocked": True, "permission": permission, "reason": check["reason"],
                "data": {"action_ref": action_ref}, "freshness": compact_freshness(svc),
                "unknowns": [], "conflicts": [], "notes": notes}
    svc.gate.consume(approval_id, fingerprint)
    ev = Evidence(
        source=f"pigeon:{executor}", source_type="EXTERNAL_API",
        subject=action_ref, event="execution_receipt",
        data={"executor": executor, "action_ref": action_ref,
              "result": result, "status": status, "raw_ref": raw_ref},
        confidence=LOW,
        provenance={"executor": executor, "action_ref": action_ref, "raw_ref": raw_ref})
    rec = svc.evidence.add(ev)
    return _envelope(svc, "uos.receipt.append",
                     {"evidence_id": rec.get("id"), "status": status,
                      "action_ref": action_ref, "duplicate": bool(rec.get("duplicate"))},
                     notes=["回执已落成证据（LOW 置信度、provenance 指向执行方）。"
                            "它能不能让任务算完成，由完成判据决定，不是回执自己说了算。"])

HANDLERS = {
    "uos.agent_context": _agent_context,
    "uos.session.start": _session_start,
    "uos.session.finish": _session_finish,
    "uos.session.get": _session_get,
    "uos.context.query": _context_query,
    "uos.state.get": _state_get,
    "uos.memory.search": _memory_search,
    "uos.task.list": _task_list,
    "uos.task.evaluate": _task_evaluate,
    "uos.task.why": _task_why,
    "uos.task.completion": _task_completion,
    "uos.project.get": _project_get,
    "uos.opportunity.list": _opportunity_list,
    "uos.evidence.search": _evidence_search,
    "uos.evidence.why": _evidence_why,
    "uos.sync.check": _sync_check,
    "uos.sources.coverage": _sources_coverage,
    "uos.sync.run": _sync_run,
    "uos.event.append": _event_append,
    "uos.memory.propose": _memory_propose,
    "uos.task.update": _task_update,
    "uos.timeline": _timeline,
    "uos.observation.list": _observation_list,
    "uos.observation.summary": _observation_summary,
    "uos.observation.run": _observation_run,
    "uos.observation.runs": _observation_runs,
    "uos.briefing.get": _briefing_get,
    "uos.briefing.generate": _briefing_generate,
    "uos.schedule.list": _schedule_list,
    "uos.schedule.propose": _schedule_propose,
    "uos.schedule.confirm": _schedule_confirm,
    "uos.cairn.tasks": _cairn_tasks,
    "cairn.health": _cairn_health,
    "cairn.today": _cairn_today,
    "cairn.tasks.list": _cairn_tasks_list,
    "cairn.sources.status": _cairn_sources_status,
    "cairn.profile": _cairn_profile,
    "pigeon.status": _pigeon_status,
    "pigeon.budget": _pigeon_budget,
    "uos.gateway.snapshot": _gateway_snapshot,
    "pigeon.result.get": _pigeon_results,
    "uos.receipt.append": _receipt_append,
}


def call(svc, name: str, payload: dict | None = None, *, session_id: str = "",
         agent: str = "agent", request: str = "", approval_id: str | None = None) -> dict:
    """统一的工具入口：**每一次调用都进审计**。"""
    spec = next((s for s in TOOL_SPECS if s["name"] == name), None)
    if not spec:
        raise ToolError(f"没有这个工具：{name}（可用：{', '.join(TOOL_NAMES)}）")
    ctx = {"session_id": session_id, "agent": agent, "request": request,
           "approval_id": approval_id}
    payload = dict(payload or {})
    try:
        result = HANDLERS[name](svc, payload, ctx)
        ok = True
    except ToolError as exc:
        result = {"ok": False, "schema": "uos.tool_result.v1", "tool": name,
                  "error": str(exc), "freshness": compact_freshness(svc),
                  "unknowns": [], "conflicts": [], "notes": []}
        ok = False
    except KeyError as exc:
        result = {"ok": False, "schema": "uos.tool_result.v1", "tool": name,
                  "error": f"找不到对象：{exc}", "freshness": compact_freshness(svc),
                  "unknowns": [], "conflicts": [], "notes": []}
        ok = False
    blocked = bool(result.get("blocked"))
    svc.audit.record(agent=f"protocol:{agent}", request=request or f"tool:{name}",
                     decision="executed" if ok and not blocked else ("blocked-permission"
                                                                    if blocked else "tool-error"),
                     tool=name, tool_input=payload,
                     tool_output={"ok": ok, "blocked": blocked},
                     permission=spec["permission"], result="ok" if ok and not blocked else "blocked")
    if session_id:
        svc.sessions.record_tool(session_id, name, ok=ok and not blocked,
                                 summary=(result.get("notes") or [""])[0][:80])
    return result


def render(result: dict) -> str:
    """给终端/人看的渲染。**机器请用 JSON。**"""
    lines = [f"# {result.get('tool')}  {'✅' if result.get('ok') else '❌'}",
             f"（as of {result.get('as_of')}）"]
    if result.get("error"):
        lines.append(f"错误：{result['error']}")
    if result.get("blocked"):
        lines.append("⛔ 被权限层拦下：" + "；".join(result.get("notes") or []))
    fr_sum = result.get("freshness") or {}
    if fr_sum:
        lines.append(f"新鲜度：{fr_sum.get('state')}"
                     + (f"（stale: {', '.join(fr_sum.get('stale_sources') or [])}）"
                        if fr_sum.get("stale_sources") else ""))
    data = result.get("data")
    if data is not None:
        import json
        blob = json.dumps(data, ensure_ascii=False, indent=2)
        lines += ["", "```json", blob[:4000] + ("…" if len(blob) > 4000 else ""), "```"]
    for label, key in (("不知道的事", "unknowns"), ("冲突", "conflicts"), ("说明", "notes")):
        items = result.get(key) or []
        if items:
            lines += ["", f"## {label}"]
            for it in items:
                lines.append(f"- {it}")
    return "\n".join(lines)

