"""Personal Orchestrator —— 系统的中枢。

它做的事，按构建指令 §十 的 15 步走：
   1 Understand request        9  Generate options
   2 Determine required ctx   10  Decide / recommend
   3 Retrieve relevant ctx    11  Request permission
   4 Check current state      12  Execute
   5 Identify missing info    13  Record result
   6 External info needed?    14  Update State
   7 Tools needed?            15  Update Memory if appropriate
   8 Analyze

两条纪律：
  * **Context Selection**：绝不把全部 Personal Context 丢给 LLM，只取与当前请求相关的少数几条；
  * **没有 LLM 也能跑**：所有步骤都有确定性实现；LLM 只是可选的"理解/润色"增强。
"""
from __future__ import annotations

import datetime as dt
import pathlib
from dataclasses import dataclass, field

from . import config, cost, llm
from .audit import Audit
from .context import ContextModel
from .evidence.completion import CriteriaStore, TaskEvaluator
from .evidence.devices import DeviceRegistry
from .evidence.events import EventLog
from .evidence.registry import SourceRegistry
from .evidence.queue import DeviceQueue
from .protocol.remote import RemoteExecutor
from .resources.bridge import LocalBridge
from .resources.provider import ProviderRegistry
from .resources.providers import LocalLibraryProvider, SJTUGrapeProvider
from .learning import LearningWorkspace
from .evidence.store import EvidenceStore
from .evidence.sync import SyncEngine
from .memory import MemoryStore
from .protocol.sessions import SessionStore
from .opportunities import OpportunityEngine
from .permissions import PermissionGate
from .planning import Planning
from .registry import ToolDescriptor, ToolRegistry
from .state import CurrentState
from .tools import CairnAdapter, PigeonAdapter


@dataclass
class Services:
    ctx: ContextModel
    mem: MemoryStore
    plan: Planning
    opp: OpportunityEngine
    state: CurrentState
    gate: PermissionGate
    audit: Audit
    registry: ToolRegistry
    cairn: CairnAdapter | None = None
    pigeon: PigeonAdapter | None = None
    outbox: object = None
    cost_limit_cny: float = 50.0
    data_dir: object = None
    # Phase 16：证据与同步层
    events: EventLog | None = None
    evidence: EvidenceStore | None = None
    sources: SourceRegistry | None = None
    devices: DeviceRegistry | None = None
    sync: SyncEngine | None = None
    criteria: CriteriaStore | None = None
    evaluator: TaskEvaluator | None = None
    # Phase 17：Agent ↔ University OS 协议层
    sessions: SessionStore | None = None
    # Phase 6：多设备
    device_queue: DeviceQueue | None = None
    remote: RemoteExecutor | None = None
    # Phase 7：资源层
    resources: ProviderRegistry | None = None
    resource_bridge: LocalBridge | None = None
    learning: LearningWorkspace | None = None


def build_services(data_dir=None, *, with_adapters: bool = True, cairn_url: str | None = None,
                   pigeon_dir=None) -> Services:
    base = pathlib.Path(data_dir).expanduser() if data_dir else config.data_dir()
    base.mkdir(parents=True, exist_ok=True)
    ctx = ContextModel(base)
    mem = MemoryStore(base)
    plan = Planning(base)
    opp = OpportunityEngine(base)
    events = EventLog(base)
    evidence = EvidenceStore(base, events=events)
    devices = DeviceRegistry(base)
    sources = SourceRegistry(base)
    state = CurrentState(ctx, mem, plan, base, evidence=evidence, events=events, devices=devices)
    audit = Audit(base)
    gate = PermissionGate(base, audit=audit)   # 批准闸门把"非法状态迁移"也写进审计
    registry = ToolRegistry(gate=gate, audit=audit)
    svc = Services(ctx=ctx, mem=mem, plan=plan, opp=opp, state=state, gate=gate, audit=audit,
                   registry=registry, outbox=(base / "outbox"), data_dir=base,
                   events=events, evidence=evidence, sources=sources, devices=devices)
    svc.criteria = CriteriaStore(plan)
    svc.cost_provider = None      # 可注入的成本来源；None = 用默认的会话日志提供者
    svc.evaluator = TaskEvaluator(evidence, plan, svc.criteria)
    svc.sessions = SessionStore(base)
    svc.device_queue = DeviceQueue(base)
    svc.sync = SyncEngine(registry=sources, evidence=evidence, events=events, devices=devices,
                          state=state, data_dir=base)
    svc.remote = RemoteExecutor(svc)
    # ---- Phase 7：资源层（Provider 只查询；凭据永不进这一层）----
    svc.resource_bridge = LocalBridge(base)
    svc.resources = ProviderRegistry()
    svc.resources.register(SJTUGrapeProvider(svc.resource_bridge))
    svc.resources.register(LocalLibraryProvider(_library_dirs(base)))
    svc.learning = LearningWorkspace(base)
    svc.outbox.mkdir(parents=True, exist_ok=True)
    if with_adapters:
        svc.cairn = CairnAdapter(cairn_url)
        svc.pigeon = PigeonAdapter(pigeon_dir)
        svc.sync.cairn = svc.cairn          # 日历适配器复用同一个只读通道
    # 工具面与适配器无关（cairn/pigeon 那几条在内部自己判断有没有），所以总是注册
    register_default_tools(svc)
    return svc


def register_default_tools(svc: Services) -> None:
    """把两个适配器登记进 Tool Registry（这是唯一入口）。"""
    # ---- Phase 16：证据层工具（全部只读/自有数据，因此是 GREEN） ----
    svc.registry.register(ToolDescriptor(
        name="evidence.list", purpose="按条件看证据（谁在什么时候观察到什么）",
        input_schema={"task": "任务 id", "subject": "主题", "source_type": "来源类型",
                      "min_confidence": "最低置信度"},
        output="证据列表", risk_level="GREEN", permission_required=False,
        reversible=True, source="local"),
        lambda **kw: {"count": len(svc.evidence.query(**{k: v for k, v in kw.items() if v})),
                      "items": svc.evidence.query(**{k: v for k, v in kw.items() if v})})
    svc.registry.register(ToolDescriptor(
        name="evidence.why", purpose="回答「为什么这个任务是这个状态」——证据 + 判据",
        input_schema={"task_id": "任务 id"}, output="评估结论", risk_level="GREEN",
        permission_required=False, reversible=True, source="local"),
        lambda task_id: svc.evaluator.evaluate(task_id))
    svc.registry.register(ToolDescriptor(
        name="evidence.sync", purpose="从注册过的来源拉一次证据（只读来源）",
        input_schema={"source_ids": "来源 id 列表（空=全部启用的）", "dry_run": "只演练"},
        output="同步结果", risk_level="GREEN", permission_required=False,
        reversible=True, source="local"),
        lambda source_ids=None, dry_run=False: svc.sync.sync(source_ids, dry_run=dry_run))
    svc.registry.register(ToolDescriptor(
        name="sources.status", purpose="看注册过的来源现在可不可用",
        input_schema={}, output="来源体检", risk_level="GREEN", permission_required=False,
        reversible=True, source="local"),
        lambda: svc.sync.status())
    svc.registry.register(ToolDescriptor(
        name="state.verify", purpose="自检：状态文件与重新推导的结果是否一致",
        input_schema={}, output="自检结果", risk_level="GREEN", permission_required=False,
        reversible=True, source="local"),
        lambda: svc.state.verify())
    if svc.cairn:
        svc.registry.register(ToolDescriptor(
            name="cairn.health", purpose="看 Cairn 是否在跑（进程/版本/计数）",
            input_schema={}, output="健康信息", risk_level="GREEN",
            permission_required=False, reversible=True, source="cairn"), svc.cairn.health)
        svc.registry.register(ToolDescriptor(
            name="cairn.today", purpose="看 Cairn 里今天有什么（日程 / 到期任务）",
            input_schema={}, output="today 视图", risk_level="GREEN",
            permission_required=False, reversible=True, source="cairn"), svc.cairn.today)
        svc.registry.register(ToolDescriptor(
            name="cairn.tasks", purpose="读 Cairn 的任务清单",
            input_schema={"status": "open|done|all", "q": "关键词", "limit": "条数"},
            output="任务列表", risk_level="GREEN", permission_required=False,
            reversible=True, source="cairn"), svc.cairn.tasks)
        svc.registry.register(ToolDescriptor(
            name="cairn.priority", purpose="读 Cairn 的优先级建议",
            input_schema={"top": "条数"}, output="优先级列表", risk_level="GREEN",
            permission_required=False, reversible=True, source="cairn"), svc.cairn.priority)
        svc.registry.register(ToolDescriptor(
            name="cairn.capabilities", purpose="列出 Cairn 暴露给 agent 的能力表",
            input_schema={}, output="能力清单", risk_level="GREEN",
            permission_required=False, reversible=True, source="cairn"), svc.cairn.capabilities)
    if svc.pigeon:
        svc.registry.register(ToolDescriptor(
            name="pigeon.status", purpose="看 Pigeon 邮件桥状态与最近任务",
            input_schema={}, output="状态视图", risk_level="GREEN",
            permission_required=False, reversible=True, source="pigeon"), svc.pigeon.status)
        svc.registry.register(ToolDescriptor(
            name="pigeon.budget", purpose="看 Pigeon 记录的用量与预算",
            input_schema={}, output="预算视图", risk_level="GREEN",
            permission_required=False, reversible=True, source="pigeon"), svc.pigeon.budget)
        svc.registry.register(ToolDescriptor(
            name="pigeon.send", purpose="给某台设备发一封邮件（跨设备通信）",
            input_schema={"to": "收件人", "subject": "标题", "body": "正文"},
            output="发送结果", risk_level="RED", permission_required=True,
            reversible=False, source="pigeon"), svc.pigeon.send_plan)

    # ---- Phase 7：资源层工具（全部只读：只查询、只返回选项，绝不下载）----
    if svc.resources:
        svc.registry.register(ToolDescriptor(
            name="uos.resource.providers", purpose="看有哪些资源来源、现在能不能用",
            input_schema={}, output="provider 体检表", risk_level="GREEN",
            permission_required=False, reversible=True, source="local"),
            lambda: {"providers": svc.resources.health_all()})
        svc.registry.register(ToolDescriptor(
            name="uos.resource.search", purpose="跨来源查资源（站内 tracker / 本地媒体库…）",
            input_schema={"q": "关键词", "providers": "list[str]", "limit": "int",
                          "filters": "dict"},
            output="Resource 列表 + 每个来源的失败原因", risk_level="GREEN",
            permission_required=False, reversible=True, source="local"),
            lambda q="", providers=None, limit=20, filters=None: _resource_search(
                svc, q, providers, limit, filters))
        svc.registry.register(ToolDescriptor(
            name="uos.resource.get", purpose="取一条资源的详情与元数据",
            input_schema={"provider": "str", "resource_id": "str"},
            output="Resource + metadata", risk_level="GREEN", permission_required=False,
            reversible=True, source="local"),
            lambda provider, resource_id: _resource_get(svc, provider, resource_id))
        svc.registry.register(ToolDescriptor(
            name="uos.resource.account", purpose="看某个来源上的账号/库状态（如适用）",
            input_schema={"provider": "str"}, output="账号或库状态", risk_level="GREEN",
            permission_required=False, reversible=True, source="local"),
            lambda provider="": {p.id: p.get_account_status()
                                 for p in svc.resources.all()
                                 if not provider or p.id == provider})
        svc.registry.register(ToolDescriptor(
            name="uos.resource.download_options",
            purpose="看一条资源有哪些获取方式与门槛（**不执行下载**）",
            input_schema={"provider": "str", "resource_id": "str"},
            output="选项 + 门槛 + 授权/版权状态", risk_level="GREEN",
            permission_required=False, reversible=True, source="local"),
            lambda provider, resource_id: svc.resources.get(provider)
            .get_download_options(resource_id))


def _library_dirs(base) -> list[str]:
    """本地媒体库目录：只有**显式配置**过才扫（环境变量优先，其次个人数据目录里的
    integrations.json）。没配就空着 —— Provider 会如实说"没有可用的媒体库目录"。"""
    import json
    import os
    raw = os.environ.get("UNIVERSITY_OS_LIBRARY_DIRS", "")
    if raw.strip():
        return [p for p in raw.split(os.pathsep) if p.strip()]
    try:
        data = json.loads((base / "integrations.json").read_text(encoding="utf-8"))
        dirs = data.get("library_dirs") or []
        return [str(d) for d in dirs]
    except (OSError, ValueError, AttributeError):
        return []


def _resource_search(svc, q, providers, limit, filters) -> dict:
    from .resources.provider import ProviderUnavailable
    out = svc.resources.search(q, providers=list(providers or []) or None,
                               filters=filters, limit=int(limit or 20))
    return {"query": q, "count": out["count"],
            "resources": [r.to_dict() for r in out["resources"]],
            "errors": out["errors"],
            "note": "结果默认 authorization_status=unknown；任何下载都要你确认（本调用不会下载）"}


def _resource_get(svc, provider: str, resource_id: str) -> dict:
    p = svc.resources.get(provider)
    resource = p.get_resource(resource_id)
    meta = None
    try:
        meta = p.get_metadata(resource_id)
    except Exception as exc:                                       # noqa: BLE001
        meta = {"ok": False, "detail": str(exc)}
    return {"provider": provider, "resource_id": resource_id,
            "resource": resource.to_dict() if resource else None, "metadata": meta}


# ---------------------------------------------------------------- 意图识别
INTENTS = [
    ("morning", ["morning", "晨间", "早间", "早上", "今天该", "今日优先", "today"]),
    ("evening", ["evening", "晚间", "晚上", "日回顾", "今天做了", "今天完成"]),
    ("weekly", ["weekly", "本周", "这周", "一周", "周回顾", "周报"]),
    ("plan", ["plan", "计划", "规划", "怎么安排", "排一下"]),
    ("review", ["review", "回顾", "复盘", "进展怎么样"]),
    ("decision", ["decision", "决定", "要不要", "该不该", "取舍", "选择"]),
    ("opportunity", ["opportunity", "机会", "实习", "比赛", "竞赛", "报名", "交流项目"]),
    ("evidence", ["为什么", "凭什么", "证据", "完成了吗", "完成了没", "算完成", "done yet"]),
    ("timeline", ["最近发生了什么", "最近有什么变化", "最近发生了什么变化", "发生了什么",
                  "最近进展", "最近在做什么", "timeline", "what happened"]),
]


def classify_request(request: str) -> dict:
    text = (request or "").lower()
    scores = {}
    for intent, keys in INTENTS:
        hit = [k for k in keys if k in text]
        if hit:
            scores[intent] = hit
    if not scores:
        return {"intent": "unknown", "hits": [], "confidence": 0.0}
    best = max(scores, key=lambda k: len(scores[k]))
    return {"intent": best, "hits": scores[best],
            "confidence": min(0.9, 0.4 + 0.15 * len(scores[best])),
            "alternatives": {k: v for k, v in scores.items() if k != best}}


CONTEXT_BUDGET = 12          # 每次最多带多少条上下文进推理


@dataclass
class OrchestrationResult:
    request: str
    intent: str
    steps: list[dict] = field(default_factory=list)
    context_selected: list[dict] = field(default_factory=list)
    missing_info: list[str] = field(default_factory=list)
    options: list[str] = field(default_factory=list)
    recommendation: str = ""
    permission: dict | None = None
    executed: dict | None = None
    state_changed: list[str] = field(default_factory=list)
    memory_written: list[str] = field(default_factory=list)
    report: str = ""

    def trace(self) -> str:
        lines = []
        for s in self.steps:
            mark = "✓" if s.get("ok", True) else "·"
            lines.append(f"{mark} [{s['step']:>2}] {s['name']}：{s['detail']}")
        return "\n".join(lines)


class Orchestrator:
    def __init__(self, svc: Services):
        self.svc = svc

    # ---- 主入口 ----
    def handle(self, request: str, *, execute: bool = False, approval_id: str | None = None,
               write_memory: bool = False) -> OrchestrationResult:
        svc = self.svc
        res = OrchestrationResult(request=request, intent="unknown")
        add = lambda step, name, detail, ok=True: res.steps.append(
            {"step": step, "name": name, "detail": detail, "ok": ok})      # noqa: E731

        # 1 Understand request
        cls = classify_request(request)
        res.intent = cls["intent"]
        add(1, "Understand request",
            f"意图={cls['intent']}（命中 {cls['hits'] or '无'}，置信度 {cls['confidence']}）")

        # 2 Determine required context
        need = self._required_context(cls["intent"])
        add(2, "Determine required context", "需要：" + "、".join(need))

        # 3 Retrieve relevant context（Context Selection）
        selected = self._select_context(request, need)
        res.context_selected = selected
        add(3, "Retrieve relevant context",
            f"从 {len(svc.ctx.all())} 条 context + {len(svc.mem.all())} 条记忆里选了 "
            f"{len(selected)} 条（预算 {CONTEXT_BUDGET}）—— 不是全量发送")

        # 4 Check current state
        state = svc.state.get()
        add(4, "Check current state",
            f"目标 {len(state.get('active_goals') or [])} · 项目 {len(state.get('active_projects') or [])} · "
            f"待办 {len(state.get('pending_tasks') or [])} · 风险 {len(state.get('current_risks') or [])}")

        # 5 Identify missing information
        res.missing_info = self._missing(cls["intent"], state, selected)
        add(5, "Identify missing information",
            "；".join(res.missing_info) if res.missing_info else "没有关键缺口")

        # 6 External info needed?
        external = cls["intent"] in ("morning", "weekly")
        add(6, "External info required?", "是 —— 需要 Cairn 的日程/任务" if external else "否")

        # 7 Tools needed?
        wanted = ["cairn.today"] if cls["intent"] == "morning" else []
        tools_needed = [t for t in wanted if t in svc.registry.names()]
        add(7, "Tools required?", "、".join(tools_needed) if tools_needed else "不需要外部工具")

        # 8 Analyze + 9 Generate options + 10 Decide
        if cls["intent"] == "evidence":
            analysis = self._evidence_analysis(request)
        else:
            analysis = self._analyze(cls["intent"], selected, state)
        res.options = analysis["options"]
        res.recommendation = analysis["recommendation"]
        add(8, "Analyze", analysis["summary"])
        add(9, "Generate options", f"{len(res.options)} 个选项：" + "；".join(res.options[:3]))
        add(10, "Decide / recommend", res.recommendation)

        # 成本闸门（用户要求：花费超过上限就停手并报告位置；Phase 9 起三态可核验）
        decision = cost.gate(getattr(svc, "cost_provider", None), limit_cny=svc.cost_limit_cny)
        res.cost = decision
        if decision["status"] == "over_limit":
            res.permission = {"decision": "halt", "level": "RED",
                              "reason": decision["reason"], "cost": decision}
            add(11, "Request permission", "**到达成本上限，停止执行**")
            res.report = self._compose(res, state, extra=f"⚠️ 因成本上限停止，未执行任何写操作。{decision['note']}")
            svc.audit.record(agent="orchestrator", request=request, decision="halted-cost-limit",
                             context_used=f"{len(selected)} 条", result=res.recommendation)
            return res
        if decision["status"] == "unavailable" and execute and tools_needed:
            # 预算核验不了 → 保守拒绝执行（建议照常给，但说清原因）
            res.permission = {"decision": "blocked-cost-unverified", "level": "RED",
                              "reason": decision["reason"], "cost": decision}
            add(11, "Request permission", f"**成本无法核验，保守拒绝执行**：{decision['reason']}")
            res.report = self._compose(
                res, state, extra=f"⚠️ 成本未能核验，按要求保守拒绝执行任何写操作。{decision['note']}")
            svc.audit.record(agent="orchestrator", request=request,
                             decision="blocked-cost-unverified",
                             context_used=f"{len(selected)} 条", result=decision["reason"])
            return res
        add(11, "Request permission",
            ("默认只产出建议（GREEN）；写操作要显式 --execute 且过权限层。"
             if decision["status"] == "ok" else f"（{decision['reason']}）"))

        # 12 Execute
        if execute and tools_needed:
            executed = []
            for t in tools_needed:
                executed.append(svc.registry.invoke(t, {}, request=request, approval_id=approval_id))
            res.executed = {"tools": executed}
            add(12, "Execute", f"执行 {len(executed)} 个工具（过权限层 + 审计）")
        else:
            add(12, "Execute", "未执行写操作（未传 --execute）")

        # 13 Record result
        rec = svc.audit.record(
            agent="orchestrator", request=request,
            context_used={"selected": [c["id"] for c in selected], "count": len(selected)},
            decision=res.recommendation or "advisory-only",
            tool="orchestrator.analyze", tool_input={"intent": cls["intent"]},
            tool_output={"options": len(res.options)}, permission="GREEN",
            result=(res.executed and "executed") or "advisory")
        add(13, "Record result", f"审计 id={rec['id']}")

        # 14 Update State
        consideration = {"type": "DECISION" if cls["intent"] == "decision" else "OBSERVATION"}
        upd = svc.state.consider(consideration)
        res.state_changed = upd["changed_fields"]
        add(14, "Update State", ("状态已更新：" + "、".join(upd["changed_fields"]))
            if upd["state_changed"] else "状态无变化")

        # 15 Update Memory if appropriate
        if write_memory:
            m = svc.mem.create("episodic", f"请求：{request}\n建议：{res.recommendation}",
                               mtype="orchestration", source="agent-inference",
                               relevance=0.4, key=f"orch:{res.intent}:{dt.date.today().isoformat()}")
            res.memory_written = [m["id"]]
            add(15, "Update Memory", f"写入 1 条（{m['id']}，标记为 inferred）")
        else:
            add(15, "Update Memory", "没有值得长期保存的新信息 —— 不写（避免记忆污染）")

        res.report = self._compose(res, state)
        return res

    # ---- 内部步骤 ----
    def _required_context(self, intent: str) -> list[str]:
        return {
            "morning": ["current_state", "tasks", "opportunities", "constraints"],
            "evening": ["current_state", "tasks", "recent_memory"],
            "weekly": ["current_state", "goals", "projects", "tasks", "opportunities", "constraints"],
            "plan": ["goals", "projects", "constraints", "preferences", "recent_memory"],
            "review": ["goals", "projects", "evidence", "recent_memory"],
            "decision": ["goals", "constraints", "state", "recent_memory", "opportunities"],
            "opportunity": ["goals", "constraints", "state", "projects"],
        }.get(intent, ["current_state", "recent_memory"])

    def _select_context(self, request: str, need: list[str]) -> list[dict]:
        """相关性打分 + 预算截断。这是 Context Selection 的全部实现（刻意简单）。"""
        svc = self.svc
        pool: list[dict] = []
        for c in svc.ctx.all():
            pool.append({"id": c["id"], "kind": "context", "type": c.get("type"),
                         "domain": c.get("domain"), "content": c["content"],
                         "status": c.get("status"), "confidence": c.get("confidence")})
        for m in svc.mem.all():
            pool.append({"id": m["id"], "kind": "memory", "tier": m.get("tier"),
                         "content": m["content"], "status": m.get("status"),
                         "confidence": m.get("confidence"), "relevance": m.get("relevance")})
        want = set(need)
        for item in pool:
            score = 0.0
            if item["kind"] == "context":
                if item["type"] in ("GOAL", "CONSTRAINT") and ({"goals", "constraints"} & want):
                    score += 0.6
                if item["type"] == "FACT" and "current_state" in want:
                    score += 0.3
                if item["domain"] and item["domain"] in want:
                    score += 0.3
            else:
                if "recent_memory" in want:
                    score += 0.4
                score += 0.3 * float(item.get("relevance") or 0.5)
            if _overlap(request, item["content"]):
                score += 0.5
            item["score"] = round(score + (0.2 if item.get("status") == "CONFLICTED" else 0.0), 3)
        pool.sort(key=lambda i: -i["score"])
        chosen = [i for i in pool if i["score"] > 0][:CONTEXT_BUDGET]
        if not chosen:
            chosen = pool[:3]
        return chosen

    def _missing(self, intent: str, state: dict, selected: list[dict]) -> list[str]:
        missing = []
        if not state.get("active_goals"):
            missing.append("没有任何 active 目标 —— 决策与规划缺参照系")
        if not state.get("current_constraints"):
            missing.append("没有约束信息 —— 容易给出不现实的建议")
        if intent == "decision" and not any(s["kind"] == "memory" for s in selected):
            missing.append("这个决策没有相关历史记忆支撑")
        conflicts = self.svc.ctx.unresolved_conflicts()
        if conflicts:
            missing.append(f"有 {len(conflicts)} 条冲突信息未裁决，判断会受影响")
        sem = self.svc.state.get().get("semester")
        if sem and sem.startswith("(未设定"):
            missing.append("学期未设定（等 Personal Context 注入）")
        return missing

    def _analyze(self, intent: str, selected: list[dict], state: dict) -> dict:
        goals = [s["content"] for s in selected if s.get("type") == "GOAL"]
        cons = [s["content"] for s in selected if s.get("type") == "CONSTRAINT"]
        options = ["按现有状态推进主线（保持连续性）"]
        if intent in ("decision", "opportunity"):
            options += ["先补信息再决定（限时试探）", "明确放弃，把注意力还给主线"]
        else:
            options += ["压缩范围，先拿到一个可验证的小结果", "暂缓，先消除约束/缺口"]
        if cons:
            recommendation = (f"先满足约束「{cons[0][:40]}」，再谈推进 —— "
                              f"否则计划会在现实里直接失效。")
        elif goals:
            recommendation = f"把动作挂到目标「{goals[0][:40]}」上，只保留一个下一步动作。"
        else:
            recommendation = ("信息不足：建议先注入目标与约束（Personal Context），"
                              "当前只能给出结构化的建议，不能给出有依据的判断。")
        summary = (f"选中上下文 {len(selected)} 条（目标 {len(goals)} / 约束 {len(cons)}）；"
                   f"待办 {len(state.get('pending_tasks') or [])} 条")
        return {"options": options, "recommendation": recommendation, "summary": summary}

    def _evidence_analysis(self, request: str) -> dict:
        """"为什么你认为这个任务完成了？"—— 用证据 + 判据回答，而不是翻数据库里的状态。"""
        svc = self.svc
        try:
            evaluations = svc.evaluator.evaluate_all()
        except Exception as exc:                                       # noqa: BLE001
            return {"options": [], "recommendation": f"证据评估不可用：{exc}",
                    "summary": "无法评估"}
        if not evaluations:
            return {"options": ["先建一个任务并给它写完成判据"],
                    "recommendation": "还没有任何任务，无法回答完成情况。",
                    "summary": "没有任务"}
        scored = sorted(evaluations, key=lambda r: _match_score(request, r.get("task_title") or ""),
                        reverse=True)
        best = scored[0]
        lines = [f"任务「{best['task_title']}」→ **{best['verdict']}**：{best['why']}"]
        for c in best["criteria"]:
            lines.append(f"  · {c['description']}：{c['verdict']}（{c['reason']}）")
        if best["evidence"]:
            lines.append("  证据：")
            for e in best["evidence"]:
                lines.append(f"    - [{e['timestamp']}] {e['source_type']}/{e['source']} · "
                             f"{e['event']}（{e['confidence']}）")
        options = [f"{scored[i]['task_title']} → {scored[i]['verdict']}"
                   for i in range(min(3, len(scored)))]
        summary = (f"评估了 {len(evaluations)} 个任务；最相关的是「{best['task_title']}」"
                   f"（{best['verdict']}），用到 {len(best['evidence'])} 条证据")
        return {"options": options, "recommendation": "\n".join(lines), "summary": summary}

    def _compose(self, res: OrchestrationResult, state: dict, extra: str = "") -> str:
        lines = [f"# 编排报告：{res.request}", "",
                 f"- 识别意图：**{res.intent}**",
                 f"- 选中的上下文：{len(res.context_selected)} 条（不是全量）",
                 f"- 缺失信息：{'；'.join(res.missing_info) if res.missing_info else '无'}",
                 f"- 推荐：{res.recommendation}"]
        if extra:
            lines.append(f"- {extra}")
        lines += ["", "## 选项"]
        lines += [f"- {o}" for o in res.options]
        lines += ["", "## 执行轨迹（15 步）", "```", res.trace(), "```"]
        return "\n".join(lines)


def _overlap(query: str, content: str) -> bool:
    from .memory import _tokens
    q = _tokens(query)
    if not q:
        return False
    c = _tokens(content)
    return len(q & c) >= 2


def _match_score(request: str, title: str) -> int:
    """请求与任务标题的文字重合度（用来判断用户问的是哪个任务）。"""
    from .memory import _tokens
    return len(_tokens(request) & _tokens(title))

