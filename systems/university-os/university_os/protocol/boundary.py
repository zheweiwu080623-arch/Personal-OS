"""Agent 读写边界 + 提议（proposal）+ 记忆候选策略。

构建指令 §6 把 Agent 能做的事分成三类：

  **可以读**   Context / State / Tasks / Projects / Opportunities / Evidence / Events
  **可以提议** Event / Evidence / provisional observation / task progress / agent execution result
  **必须等人** CONFIRMED personal fact / permanent preference / major goal / important constraint / final decision

§7 再加一条：Agent **不能直接写记忆**，只能产出 `MEMORY_CANDIDATE`。

实现方式：所有写请求都要过 `classify_write()`；
`propose_*` 只写"临时/推断"性质的东西；`request_confirmation()` 落一条 pending proposal 等人点头。
"""
from __future__ import annotations

from .. import config
from ..context import ContextItem
from ..store import Collection, now_iso, uid

READ = "read"
PROPOSE = "propose"
NEEDS_CONFIRMATION = "needs_confirmation"

WRITE_KINDS = {
    # 可以提议（写成 provisional / inferred，绝不冒充事实）
    "event": PROPOSE,
    "evidence": PROPOSE,
    "observation": PROPOSE,
    "task_progress": PROPOSE,
    "agent_result": PROPOSE,
    # 必须等人确认
    "fact": NEEDS_CONFIRMATION,
    "preference": NEEDS_CONFIRMATION,
    "goal": NEEDS_CONFIRMATION,
    "constraint": NEEDS_CONFIRMATION,
    "decision": NEEDS_CONFIRMATION,
    "memory": NEEDS_CONFIRMATION,
}

# 边界种类 ←→ Context 类型
KIND_TO_CONTEXT_TYPE = {
    "fact": "FACT",
    "preference": "PREFERENCE",
    "goal": "GOAL",
    "constraint": "CONSTRAINT",
    "decision": "DECISION",
    "observation": "OBSERVATION",
}


def classify_write(kind: str) -> str:
    key = str(kind or "").strip().lower()
    if key in WRITE_KINDS:
        return WRITE_KINDS[key]
    return NEEDS_CONFIRMATION          # 不认识的写请求 → 最保守


class BoundaryViolation(RuntimeError):
    pass


class ProposalStore:
    """待确认的提议。**不写进正式数据**，直到人来点确认。"""

    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "proposals.json")

    def add(self, *, kind: str, payload: dict, proposed_by: str = "agent",
            reason: str = "", checks: list[dict] | None = None,
            related: dict | None = None) -> dict:
        rec = {
            "id": uid("prop"),
            "kind": str(kind).lower(),
            "level": classify_write(kind),
            "payload": dict(payload or {}),
            "proposed_by": proposed_by,
            "reason": reason,
            "checks": list(checks or []),
            "related": dict(related or {}),
            "status": "pending",
            "created_at": now_iso(),
            "decided_at": None,
            "decided_by": None,
            "applied_id": None,
        }
        return self.col.put(rec)

    def get(self, proposal_id: str) -> dict | None:
        return self.col.get(proposal_id)

    def all(self) -> list[dict]:
        return self.col.all()

    def pending(self) -> list[dict]:
        return [r for r in self.col.all() if r.get("status") == "pending"]

    def set_status(self, proposal_id: str, status: str, *, by: str = "user",
                   applied_id: str = "") -> dict | None:
        rec = self.col.get(proposal_id)
        if not rec:
            return None
        rec["status"] = status
        rec["decided_at"] = now_iso()
        rec["decided_by"] = by
        if applied_id:
            rec["applied_id"] = applied_id
        return self.col.put(rec)


class WriteBoundary:
    """把"Agent 想写什么"变成"到底允许写到哪一步"。"""

    def __init__(self, svc):
        self.svc = svc
        self.proposals = ProposalStore(getattr(svc, "data_dir", None))

    # ---------------------------------------------------------- 可以提议的
    def propose_observation(self, content: str, *, domain: str = "general",
                            tags: list[str] | None = None, by: str = "agent") -> dict:
        """一条**观察**（provisional）：明确标成推断，不冒充事实。"""
        rec = self.svc.ctx.add(ContextItem(
            type="OBSERVATION", content=content, domain=domain, source="agent-inference",
            tags=list(tags or []), note=f"由 {by} 提议（provisional）"), by=by)
        return {"written": rec, "level": PROPOSE,
                "note": "已记为 OBSERVATION / INFERRED —— 它不是事实，也不参与 CONFIRMED 的判断。"}

    def propose_task_progress(self, task_id: str, note: str, *, by: str = "agent") -> dict:
        """任务进展：只写进展记录，**不碰 status**。"""
        task = self.svc.plan.col("tasks").get(task_id)
        if not task:
            raise KeyError(task_id)
        task.setdefault("progress", []).append({"at": now_iso(), "note": note, "by": by})
        task["updated_at"] = now_iso()
        self.svc.plan.col("tasks").put(task)
        return {"task_id": task_id, "level": PROPOSE,
                "note": "进展已记录；任务状态没有被改动（改状态只能走证据 + 判据）。"}

    def propose_agent_result(self, *, action: str, target: str, result: str,
                             agent: str = "agent", session_id: str = "",
                             related: dict | None = None) -> dict:
        """Agent 执行结果 → 一条 AgentAction 证据（构建指令 §8）。"""
        rec = self.svc.evidence.add_agent_action(
            action=action, target=target, result=result, agent=agent, session_id=session_id,
            related=related or {})
        return {"evidence": rec, "level": PROPOSE,
                "note": "已记成 AGENT 证据（置信度 LOW）—— 能不能算完成，要看任务的 completion criteria。"}

    # ---------------------------------------------------------- 必须等人确认
    def request_confirmation(self, kind: str, payload: dict, *, reason: str = "",
                             by: str = "agent", checks: list[dict] | None = None,
                             related: dict | None = None) -> dict:
        prop = self.proposals.add(kind=kind, payload=payload, proposed_by=by, reason=reason,
                                  checks=checks, related=related)
        return {"proposal": prop, "level": NEEDS_CONFIRMATION,
                "needs_user_confirmation": True,
                "note": (f"「{kind}」属于必须人工确认的类别 —— 已落成待确认提议 {prop['id']}；"
                         f"确认：python run.py propose confirm {prop['id']}")}

    # ---------------------------------------------------------- 确认 → 落地
    def confirm(self, proposal_id: str, *, by: str = "user") -> dict:
        prop = self.proposals.get(proposal_id)
        if not prop:
            raise KeyError(proposal_id)
        if prop.get("status") != "pending":
            return {"proposal": prop, "applied": None,
                    "note": f"这条提议已经是 {prop.get('status')}，不重复应用。"}
        kind = prop.get("kind")
        payload = prop.get("payload") or {}
        applied = None
        if kind in KIND_TO_CONTEXT_TYPE:
            item = ContextItem(
                type=KIND_TO_CONTEXT_TYPE[kind], content=payload.get("content", ""),
                key=payload.get("key", ""), domain=payload.get("domain", "general"),
                source="user",                     # 人确认过 → 信誉归到用户
                tags=payload.get("tags") or [],
                note=f"经用户确认（提议 {proposal_id}）")
            applied = self.svc.ctx.add(item, by=by)
        elif kind == "memory":
            applied = self.svc.mem.create(
                payload.get("tier", "semantic"), payload.get("content", ""),
                mtype=payload.get("type", "note"), source="user",
                relevance=float(payload.get("relevance", 0.6)),
                key=payload.get("key", ""), tags=payload.get("tags") or [])
            applied = self.svc.mem.confirm(applied["id"]) or applied
        rec = self.proposals.set_status(proposal_id, "confirmed", by=by,
                                        applied_id=(applied or {}).get("id", ""))
        state_note = self.svc.state.consider(applied or {}) if applied else {"state_changed": False}
        return {"proposal": rec, "applied": applied, "state": state_note}

    def reject(self, proposal_id: str, *, by: str = "user", reason: str = "") -> dict:
        prop = self.proposals.get(proposal_id)
        if not prop:
            raise KeyError(proposal_id)
        rec = self.proposals.set_status(proposal_id, "rejected", by=by)
        return {"proposal": rec, "note": reason or "已拒绝（不会写入任何正式数据）。"}

    # ---------------------------------------------------------- 记忆候选（§7）
    def propose_memory(self, content: str, *, tier: str = "semantic", tags: list[str] | None = None,
                       key: str = "", by: str = "agent") -> dict:
        """记忆不是"想写就写"：先过重要性 / 未来相关性 / 冲突三道检查，产出候选。"""
        importance, imp_why = _importance(self.svc, content)
        relevance, rel_why = _future_relevance(self.svc, content, tags)
        conflict = _conflict(self.svc, content, key)
        if conflict:
            decision = "needs_confirmation"
        elif importance >= 0.5 and relevance >= 0.4:
            decision = "worthy"
        elif importance < 0.4 and relevance < 0.4:
            decision = "weak"
        else:
            decision = "borderline"
        checks = [
            {"name": "importance", "score": round(importance, 2), "why": imp_why},
            {"name": "future_relevance", "score": round(relevance, 2), "why": rel_why},
            {"name": "conflict", "hit": bool(conflict), "why": conflict or "没发现冲突"},
        ]
        prop = self.proposals.add(
            kind="memory",
            payload={"content": content, "tier": tier, "tags": list(tags or []),
                     "key": key, "type": "note", "relevance": round(relevance, 2),
                     "decision": decision},
            proposed_by=by, reason=f"记忆候选（{decision}）", checks=checks)
        return {
            "candidate": {"id": prop["id"], "content": content, "tier": tier,
                          "decision": decision, "checks": checks},
            "needs_user_confirmation": True,
            "note": ("这只是**候选** —— 记忆不会被直接写入。"
                     + ("（与已有记忆冲突，必须人来裁决）" if conflict else "")
                     + f" 提交：python run.py propose confirm {prop['id']}"),
        }


# ---------------------------------------------------------------- 启发式（写明是启发式）
DECISION_WORDS = ("决定", "选择", "放弃", "确定", "改主意", "定下来", "不做了", "以后不")
FUTURE_WORDS = ("以后", "下次", "长期", "每周", "每天", "习惯", "一直", "未来", "计划")


def _importance(svc, content: str) -> tuple[float, str]:
    score, why = 0.0, []
    text = content or ""
    if len(text) >= 40:
        score += 0.15
        why.append("内容足够具体（>=40 字）")
    if any(w in text for w in DECISION_WORDS):
        score += 0.2
        why.append("含决定类措辞")
    if any(ch.isdigit() for ch in text):
        score += 0.15
        why.append("含数字/日期")
    if _mentions_known(svc, text):
        score += 0.3
        why.append("与已有目标/项目/任务有关")
    if any(w in text for w in ("我", "我的", "偏好", "不喜欢", "更愿意")):
        score += 0.2
        why.append("涉及本人偏好")
    return min(score, 1.0), "；".join(why) or "没有明显的重要性信号"


def _future_relevance(svc, content: str, tags: list[str] | None) -> tuple[float, str]:
    score, why = 0.0, []
    text = content or ""
    if any(w in text for w in FUTURE_WORDS):
        score += 0.3
        why.append("含长期/反复出现的措辞")
    if _mentions_known(svc, text):
        score += 0.4
        why.append("与现有目标/项目相关（将来还会用到）")
    tag_set = {str(t).lower() for t in (tags or [])}
    if tag_set:
        known = {str(t).lower() for m in svc.mem.all() for t in (m.get("tags") or [])}
        if tag_set & known:
            score += 0.2
            why.append("标签与已有记忆重合")
    if len(text) >= 60:
        score += 0.1
        why.append("包含足够细节，便于将来复述")
    return min(score, 1.0), "；".join(why) or "看不出将来会用到的理由"


def _mentions_known(svc, text: str) -> bool:
    from ..memory import _tokens
    tokens = _tokens(text)
    if not tokens:
        return False
    pool = []
    for col in ("goals", "projects", "tasks"):
        pool.extend(str(r.get("title") or "") for r in svc.plan.col(col).all())
    pool.extend(str(rec.get("content") or "") for rec in svc.mem.all())
    for item in pool:
        if len(tokens & _tokens(item)) >= 3:
            return True
    return False


def _conflict(svc, content: str, key: str) -> str:
    if not key:
        return ""
    for rec in svc.mem.all():
        if rec.get("key") == key and rec.get("content", "").strip() != (content or "").strip():
            return f"与已有记忆 {rec['id']} 同 key 但内容不同"
    return ""

