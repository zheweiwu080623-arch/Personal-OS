"""自适应请求流水线（构建指令 §2）。

    1 CLASSIFY INTENT              8  AGENT REASONING
    2 CHECK CURRENT STATE          9  PLAN / RECOMMENDATION
    3 CHECK CONTEXT REQUIREMENTS  10  PERMISSION CHECK
    4 CHECK SOURCE FRESHNESS      11  EXECUTION
    5 SYNC NECESSARY SOURCES      12  CAPTURE RESULT AS EVIDENCE
    6 RETRIEVE CONTEXT            13  UPDATE STATE
    7 RETRIEVE RELEVANT EVIDENCE  14  OPTIONALLY WRITE MEMORY

**关键点（指令原话）："不需要每次都走完全部步骤。"**

所以每一步都先判断"现在有必要吗"，没必要就**显式跳过**并把理由写进 trace：
解释类请求不会去碰任何来源；数据都新鲜时（SYNC_IF_STALE）第 5 步直接跳过；
只有真的执行了动作才有第 12 步的证据；只有明显值得保存时才产出记忆候选。
"""
from __future__ import annotations

from .. import cost as cost_mod
from . import boundary, context_packet, freshness as fr, tools

STEPS = [
    (1, "CLASSIFY INTENT"),
    (2, "CHECK CURRENT STATE"),
    (3, "CHECK CONTEXT REQUIREMENTS"),
    (4, "CHECK SOURCE FRESHNESS"),
    (5, "SYNC ONLY NECESSARY SOURCES"),
    (6, "RETRIEVE CONTEXT"),
    (7, "RETRIEVE RELEVANT EVIDENCE"),
    (8, "AGENT REASONING"),
    (9, "PLAN / RECOMMENDATION"),
    (10, "PERMISSION CHECK"),
    (11, "EXECUTION"),
    (12, "CAPTURE RESULT AS EVIDENCE"),
    (13, "UPDATE STATE"),
    (14, "OPTIONALLY WRITE MEMORY"),
]

# 哪些意图需要外部事实（其余意图不去碰来源）
NEEDS_EXTERNAL = {"morning", "weekly", "evidence", "timeline"}


class PipelineResult:
    def __init__(self, session_id: str, request: str):
        self.session_id = session_id
        self.request = request
        self.intent = ""
        self.steps: list[dict] = []
        self.packet: dict | None = None
        self.recommendation = ""
        self.options: list[str] = []
        self.executed: dict | None = None
        self.evidence_ids: list[str] = []
        self.memory_candidates: list[str] = []
        self.permission: dict | None = None
        self.state_changed: list[str] = []
        self.sync: dict | None = None
        self.cost: dict | None = None
        self.result = ""

    def add(self, step: int, name: str, detail: str, *, ok: bool = True,
            skipped: bool = False) -> None:
        self.steps.append({"step": step, "name": name, "detail": detail,
                           "ok": ok, "skipped": skipped})

    def trace(self) -> str:
        lines = []
        for s in self.steps:
            mark = "·" if s["skipped"] else ("✓" if s["ok"] else "✗")
            lines.append(f"{mark} [{s['step']:>2}] {s['name']}：{s['detail']}")
        return "\n".join(lines)

    def render(self) -> str:
        lines = [f"# Agent 流水线：{self.request}",
                 f"- Session：{self.session_id}",
                 f"- 意图：{self.intent}",
                 f"- 推荐：{self.recommendation or '（无）'}"]
        if self.options:
            lines += ["", "## 选项"] + [f"- {o}" for o in self.options]
        if self.evidence_ids:
            lines += ["", f"## 本次产生的证据：{', '.join(self.evidence_ids)}"]
        if self.memory_candidates:
            lines += ["", f"## 记忆候选（未写入）：{', '.join(self.memory_candidates)}"]
        if self.permission:
            lines += ["", f"## 权限：{self.permission.get('level')} —— "
                          f"{self.permission.get('decision')}"]
        lines += ["", "## 步骤", "```", self.trace(), "```"]
        return "\n".join(lines)


def _classify(svc, request: str) -> dict:
    from ..orchestrator import classify_request
    return classify_request(request)


def _reasoning(svc, request: str, intent: str, selected: list[dict], evidence: list[dict],
               state: dict, unknowns: list[str], conflicts: list[dict],
               tl_res: dict | None = None) -> tuple[str, list[str]]:
    """确定性的"推理"（LLM 可选，且不是必需 —— 系统不依赖它）。"""
    if intent == "timeline":
        from . import timeline as tl
        res = tl_res or tl.build(svc, request, days=30, limit=20)
        if not res["count"]:
            return ("没找到相关证据或动作 —— 要么这段时间真的什么都没发生，"
                    "要么相关来源还没注册/没同步（`sync status` 可查）。", ["看看来源体检", "同步一次"])
        head = res["items"][0]
        rec = (f"最近 {res['window_days']} 天有 {res['count']} 条相关记录，最新一条是 "
               f"{head['at']} 的 {head['source_type']}/{head['source']} · {head['event']}"
               f"（{head['subject']}）。来源分布："
               + "、".join(f"{k} {v}" for k, v in sorted(res["by_source"].items(),
                                                        key=lambda kv: -kv[1])[:4]))
        caveats = [n for n in res.get("notes", []) if "Git" in n or "git" in n]
        if caveats:
            rec += "　⚠️ " + "；".join(caveats)
        return rec, [f"{i['event']} — {i['subject']}" for i in res["items"][:5]]
    if intent == "evidence":
        evaluations = svc.evaluator.evaluate_all()
        if not evaluations:
            return "还没有任何任务可以评估。", []
        from ..memory import _tokens
        toks = _tokens(request)
        best = max(evaluations, key=lambda r: len(toks & _tokens(r.get("task_title") or "")))
        rec = (f"「{best['task_title']}」→ {best['verdict']}：{best['why']}"
               f"（用到 {len(best['evidence'])} 条证据，来源 "
               f"{', '.join(best['sources']) or '—'}）")
        opts = [f"{r['task_title']} → {r['verdict']}" for r in evaluations[:3]]
        return rec, opts
    if conflicts:
        return (f"先处理 {len(conflicts)} 条互相矛盾的信息，再谈结论。",
                ["先裁决冲突", "暂时按现有证据给保守建议"])
    if unknowns and intent in ("plan", "review", "decision"):
        return ("信息不足（" + "；".join(unknowns) + "）—— 建议先补目标与约束，再要结论。",
                ["按现有信息给一份保守建议", "先补缺失信息"])
    if evidence and selected:
        return (f"已有 {len(evidence)} 条相关证据与 {len(selected)} 条上下文，"
                f"可以据此给出有依据的建议。", ["推进主线", "先消除缺口"])
    return ("按现有状态给出建议（见 Context Packet）。", ["推进主线", "先消除缺口"])


def run(svc, request: str, *, agent: str = "codex", session_id: str = "",
        sync_policy: str | None = None, limit: int = 12, domains=None, types=None,
        execute: bool = False, actions: list[dict] | None = None,
        approval_id: str | None = None, propose_memory: bool = False,
        memory_text: str = "") -> PipelineResult:
    """跑一次自适应流水线，并把全过程记进一个 Agent Session。"""
    session = svc.sessions.get(session_id) if session_id else None
    if not session:
        session = svc.sessions.start(request, agent=agent)
    sid = session["id"]
    res = PipelineResult(sid, request)

    # 1 · CLASSIFY INTENT
    cls = _classify(svc, request)
    res.intent = cls["intent"]
    svc.sessions.set_intent(sid, cls["intent"])
    res.add(1, "CLASSIFY INTENT",
            f"意图={cls['intent']}（命中 {cls['hits'] or '无'}，置信度 {cls['confidence']}）")

    # 2 · CHECK CURRENT STATE
    state = svc.state.get()
    res.add(2, "CHECK CURRENT STATE",
            f"目标 {len(state.get('active_goals') or [])} · 项目 "
            f"{len(state.get('active_projects') or [])} · 待办 "
            f"{len(state.get('pending_tasks') or [])} · 风险 "
            f"{len(state.get('current_risks') or [])}")

    # 3 · CHECK CONTEXT REQUIREMENTS
    needs = ["state", "goals", "constraints", "tasks"]
    if cls["intent"] in ("decision", "opportunity"):
        needs += ["opportunities", "memory"]
    if cls["intent"] == "evidence":
        needs += ["evidence"]
    res.add(3, "CHECK CONTEXT REQUIREMENTS", "需要：" + "、".join(needs))

    # 4 · CHECK SOURCE FRESHNESS
    fresh = fr.state_freshness(svc)
    res.add(4, "CHECK SOURCE FRESHNESS",
            f"state={fresh['state']}；旧/从没拉过："
            f"{', '.join(fresh['stale_sources']) or '无'}；不可用/离线："
            f"{', '.join(fresh['unavailable_sources']) or '无'}")

    # 5 · SYNC ONLY NECESSARY SOURCES（按需 —— 这一步经常被跳过）
    policy = sync_policy
    if policy is None:
        policy = fr.SYNC_IF_STALE if cls["intent"] in NEEDS_EXTERNAL else fr.SYNC_NEVER
    decision = fr.decide_sync(svc, policy)
    sync_result = None
    if not decision["will_sync"]:
        res.add(5, "SYNC ONLY NECESSARY SOURCES",
                f"{decision['policy']}：{decision['reason']}", skipped=True)
    elif cls["intent"] not in NEEDS_EXTERNAL and decision["policy"] != fr.SYNC_REQUIRED:
        decision = {"policy": decision["policy"], "will_sync": [],
                    "reason": f"这个意图（{cls['intent']}）不需要外部事实 —— 跳过同步",
                    "skipped": decision["skipped"]}
        res.add(5, "SYNC ONLY NECESSARY SOURCES", decision["reason"], skipped=True)
    else:
        sync_result = svc.sync.sync(decision["will_sync"])
        svc.sessions.record_sync(sid, decision["will_sync"])
        res.add(5, "SYNC ONLY NECESSARY SOURCES",
                f"{decision['policy']} → 同步 {', '.join(decision['will_sync'])}："
                f"{sync_result.get('overall')}（新增 "
                f"{sync_result.get('totals', {}).get('added')} 条证据）")
    res.sync = {"policy": decision.get("policy"), "reason": decision.get("reason"),
                "synced": decision.get("will_sync") or [],
                "skipped": decision.get("skipped"), "result": sync_result}

    # 6 · RETRIEVE CONTEXT（§3 的 Context Selection）
    selected = context_packet.select_context(svc, request, domains=domains, types=types,
                                             limit=limit)
    svc.sessions.record_context(sid, [s["id"] for s in selected], budget=limit)
    res.add(6, "RETRIEVE CONTEXT",
            f"从 {len(svc.ctx.all())} 条 context + {len(svc.mem.all())} 条记忆里选了 "
            f"{len(selected)} 条（预算 {limit}）")

    # 7 · RETRIEVE RELEVANT EVIDENCE
    task_ids = [t["id"] for t in svc.plan.open_tasks()]
    tl_res = None
    if cls["intent"] == "timeline":
        from . import timeline as tl
        tl_res = tl.build(svc, request, days=30, limit=20)
        evidence = [{"id": i["id"], "subject": i["subject"], "event": i["event"],
                     "source": i["source"], "source_type": i["source_type"],
                     "timestamp": i["at"], "confidence": i.get("confidence")}
                    for i in tl_res["items"] if i["kind"] == "evidence"]
        res.add(7, "RETRIEVE RELEVANT EVIDENCE",
                f"时间线口径命中 {len(tl_res['items'])} 条（其中证据 {len(evidence)} 条）",
                skipped=not evidence)
    else:
        evidence = context_packet._relevant_evidence(svc, request, task_ids)   # noqa: SLF001
        res.add(7, "RETRIEVE RELEVANT EVIDENCE",
                f"命中 {len(evidence)} 条证据" + ("（没有相关证据）" if not evidence else ""),
                skipped=not evidence)

    # 8 · AGENT REASONING + 9 · PLAN / RECOMMENDATION
    unknowns = []
    if not (state.get("active_goals") or []):
        unknowns.append("没有 active 目标")
    if not (state.get("current_constraints") or []):
        unknowns.append("没有约束信息")
    conflicts = tools._unresolved(svc)                                    # noqa: SLF001
    res.add(8, "AGENT REASONING",
            f"选中 {len(selected)} 条上下文 / {len(evidence)} 条证据；"
            f"缺口 {len(unknowns)} 项；冲突 {len(conflicts)} 项")
    recommendation, options = _reasoning(svc, request, cls["intent"], selected, evidence,
                                        state, unknowns, conflicts, tl_res)
    res.recommendation, res.options = recommendation, options
    svc.sessions.record_decision(sid, recommendation)
    res.add(9, "PLAN / RECOMMENDATION", recommendation[:160])

    # 10 · PERMISSION CHECK
    planned = list(actions or [])
    needs_approval = [a for a in planned if a.get("permission") in ("yellow", "red")]
    # 成本闸门（Phase 9 §七）：三态 —— ok / over_limit / unavailable，规则只有一份（cost.gate）
    cost_decision = cost_mod.gate(getattr(svc, "cost_provider", None),
                                  limit_cny=svc.cost_limit_cny)
    res.cost = cost_decision
    cost_block = ""
    if planned and cost_decision["status"] == "over_limit":
        cost_block = cost_decision["reason"]
    elif planned and not cost_decision["allow_execute"]:
        cost_block = cost_decision["reason"]
    if cost_block:
        res.permission = {"level": "RED", "decision": "halted-cost-gate",
                          "reason": cost_block, "cost": cost_decision}
        res.add(10, "PERMISSION CHECK", f"成本闸门拦下（{cost_decision['status']}）：{cost_block}")
    elif not planned:
        res.add(10, "PERMISSION CHECK", "没有要执行的动作", skipped=True)
    elif not execute:
        res.permission = {"level": "green", "decision": "advisory-only",
                          "note": "只产出建议；要执行请传 execute=True"}
        res.add(10, "PERMISSION CHECK", "只产出建议 —— 不执行写操作", skipped=True)
    elif needs_approval and not approval_id:
        res.permission = {"level": needs_approval[0].get("permission"),
                          "decision": "needs-human",
                          "note": f"{len(needs_approval)} 个动作需要人工放行"}
        res.add(10, "PERMISSION CHECK", f"{len(needs_approval)} 个动作需要人在回路里放行")
    else:
        res.add(10, "PERMISSION CHECK", "动作属于 GREEN（只读或只写自己的数据）")

    # 11 · EXECUTION
    if execute and planned and not cost_block and (not needs_approval or approval_id):
        b = boundary.WriteBoundary(svc)
        performed = []
        for act in planned:
            kind = act.get("kind") or "agent_result"
            if kind == "task_progress":
                out = b.propose_task_progress(act["task_id"], act.get("note") or "", by=agent)
                performed.append({"kind": kind, "task_id": act["task_id"],
                                  "note": out["note"]})
                svc.sessions.record_action(sid, "task_progress", target=act["task_id"],
                                           result="recorded")
            else:
                out = b.propose_agent_result(
                    action=act.get("action") or "action", target=act.get("target") or "",
                    result=act.get("result") or "success", agent=agent, session_id=sid,
                    related=act.get("related") or {})
                ev_rec = out["evidence"]
                res.evidence_ids.append(ev_rec["id"])
                svc.sessions.record_action(sid, act.get("action") or "action",
                                           target=act.get("target") or "",
                                           result=act.get("result") or "success",
                                           evidence_id=ev_rec["id"])
                performed.append({"kind": kind, "evidence": ev_rec["id"]})
        res.executed = {"performed": performed}
        res.add(11, "EXECUTION", f"执行 {len(performed)} 个动作（经写边界）")
    else:
        if cost_block:
            why = f"成本闸门拦下（{cost_decision['status']}）"
        elif not planned:
            why = "没有要执行的动作"
        elif needs_approval and not approval_id:
            why = "需要人工确认"
        else:
            why = "没有传 execute"
        res.add(11, "EXECUTION", f"未执行：{why}", skipped=True)

    # 12 · CAPTURE RESULT AS EVIDENCE（§8）
    if res.evidence_ids:
        svc.sessions.record_evidence(sid, res.evidence_ids)
        res.add(12, "CAPTURE RESULT AS EVIDENCE",
                f"产生 {len(res.evidence_ids)} 条 AgentAction 证据（置信度 LOW）")
    else:
        res.add(12, "CAPTURE RESULT AS EVIDENCE",
                "没有执行动作 → 没有可捕获的结果（预期行为）", skipped=True)

    # 13 · UPDATE STATE
    considered = {"decision": {"type": "DECISION"}, "plan": {"type": "PLAN"}}.get(
        cls["intent"], {"type": "OBSERVATION", "domain": "general"})
    upd = svc.state.consider(considered)
    res.state_changed = upd.get("changed_fields") or []
    res.add(13, "UPDATE STATE",
            ("状态已更新：" + "、".join(res.state_changed)) if res.state_changed
            else "状态无变化（没有东西真的变了）", skipped=not res.state_changed)

    # 14 · OPTIONALLY WRITE MEMORY（只产出候选，永不直接写）
    if propose_memory or memory_text:
        out = boundary.WriteBoundary(svc).propose_memory(memory_text or request, by=agent)
        res.memory_candidates.append(out["candidate"]["id"])
        svc.sessions.record_memory_candidates(sid, res.memory_candidates)
        res.add(14, "OPTIONALLY WRITE MEMORY",
                f"产出记忆候选 {out['candidate']['id']}"
                f"（判定：{out['candidate']['decision']}）—— 未写入记忆")
    else:
        res.add(14, "OPTIONALLY WRITE MEMORY",
                "没有值得长期保存的内容 —— 不产出候选（避免记忆污染）", skipped=True)

    # Context Packet：Agent 真正拿去做推理的那一包（不再重复同步）
    packet = context_packet.build(svc, request, domains=domains, types=types, limit=limit,
                                  sync_policy=fr.SYNC_NEVER, allow_sync=False,
                                  session_id=sid, agent=agent, intent=cls["intent"])
    packet["sync"] = res.sync
    res.packet = packet
    # 这次没解决的问题（缺口 + 待裁的冲突）也记进会话 —— 回放时看得到"当时还缺什么"
    svc.sessions.record_unresolved(
        sid, list(packet.get("unknowns") or [])
        + [f"冲突待裁决：{c.get('content')}" for c in (packet.get("conflicts") or [])])
    res.result = recommendation
    for step in res.steps:                      # 把每一步写进会话（"刚才做了什么"要能查）
        svc.sessions.record_step(sid, step["step"], step["name"], step["detail"],
                                 ok=step["ok"], skipped=step["skipped"])
    svc.sessions.finish(sid, recommendation, status="done", state_changed=res.state_changed)
    return res

