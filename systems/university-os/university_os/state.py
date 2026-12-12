"""Current State —— "这个人现在处于什么状态？"

它**不等于**长期记忆：记忆是"关于我的事实"，状态是"此刻的处境"。
状态是**推导出来的**（从 context / 记忆 / 目标 / 任务 / 机会重建），不手写、不硬编码。
新信息进来后，Agent 要判断"它是否改变 Current State"，是则更新。
"""
from __future__ import annotations

import json

from . import config
from .store import Collection, now_iso, today_local

STATE_FIELDS = [
    "semester",
    "active_goals",
    "active_projects",
    "pending_tasks",
    "current_opportunities",
    "current_risks",
    "current_constraints",
    "recent_progress",
    "recent_changes",
]

# Phase 16 新增：证据 / 设备 / 同步相关的字段。它们**不参与**"状态是否变化"的判定
# （STATE_FIELDS 保持不变），否则每拉一次证据都会把状态标成"变了"。
EVIDENCE_STATE_FIELDS = [
    "evidence_summary",
    "devices",
    "tasks_awaiting_evidence",
    "conflicting_evidence",
    "last_sync",
]


def _label(rec: dict) -> str:
    return rec.get("title") or rec.get("content") or rec.get("id", "")


def _key(value) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except TypeError:
        return str(value)


class CurrentState:
    """一个 JSON 文件 + 一个"谁改了它"的流水。"""

    def __init__(self, ctx, mem, plan, data_dir=None, *, evidence=None, events=None,
                 devices=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "current_state.json")
        self.ctx = ctx
        self.mem = mem
        self.plan = plan
        self.evidence = evidence
        self.events = events
        self.devices = devices

    def get(self) -> dict:
        rec = self.col.get("current")
        return rec if rec else self.rebuild()

    def rebuild(self) -> dict:
        """全部来自真实数据，没有一个写死的个人事实。"""
        goals = [{"id": g["id"], "title": _label(g), "source": g.get("source", "user")}
                 for g in self.plan.col("goals").all() if g.get("status") == "active"]
        # Context 里声明为 GOAL 的条目也算"进行中的目标"（否则用户口述的目标会被漏掉）
        for c in self.ctx.by_type("GOAL"):
            if c.get("status") in ("CONFIRMED", "PROVISIONAL") and \
                    all(g["title"] != c["content"] for g in goals):
                goals.append({"id": c["id"], "title": c["content"], "source": c.get("source")})
        projects = [p for p in self.plan.col("projects").all() if p.get("status") == "active"]
        tasks = self.plan.open_tasks()
        opps = [o for o in self.plan.col("opportunities").all()
                if o.get("status") in ("new", "watching", "active")]
        constraints = self.ctx.by_type("CONSTRAINT")
        today = today_local()
        risks = []
        for t in tasks:
            due = t.get("due_at") or ""
            if due and due < today:
                risks.append({"kind": "overdue_task", "ref": t["id"], "detail": _label(t), "due_at": due})
        for o in opps:
            if o.get("deadline") and o["deadline"] < today:
                risks.append({"kind": "opportunity_deadline_passed", "ref": o["id"], "detail": _label(o)})
        progress = [c for c in self.ctx.list(type="OBSERVATION") if c.get("domain") == "progress"]
        recent = [r for r in self.ctx.all() if r.get("status") == "CONFLICTED"]
        state = {
            "id": "current",
            "schema": "university-os.state.v1",
            "semester": self._semester(),
            "active_goals": goals,
            "active_projects": [{"id": p["id"], "title": _label(p), "goal_id": p.get("goal_id")}
                                for p in projects],
            "pending_tasks": [{"id": t["id"], "title": _label(t), "due_at": t.get("due_at")} for t in tasks],
            "current_opportunities": [{"id": o["id"], "title": _label(o), "deadline": o.get("deadline")}
                                      for o in opps],
            "current_risks": risks,
            "current_constraints": [{"id": c["id"], "content": c["content"], "source": c["source"],
                                     "confidence": c["confidence"]} for c in constraints],
            "recent_progress": [{"id": p["id"], "content": p["content"]} for p in progress[-5:]],
            "recent_changes": [{"id": r["id"], "key": r.get("key"), "note": r.get("note", ""),
                                "content": r["content"]} for r in recent[-5:]],
            "updated_at": now_iso(),
            "built_from": {"goals": len(goals), "projects": len(projects), "tasks": len(tasks),
                           "opportunities": len(opps), "constraints": len(constraints)},
        }
        # Phase 16：把"证据层"的现状也放进状态 —— 这样"我现在知道什么"本身是可查的
        state.update(self._evidence_section(tasks))
        self.col.put(state)
        return state

    def _evidence_section(self, tasks: list[dict]) -> dict:
        section = {"evidence_summary": None, "devices": [],
                   "tasks_awaiting_evidence": [], "conflicting_evidence": [], "last_sync": None}
        if self.evidence is not None:
            section["evidence_summary"] = self.evidence.summary()
            section["conflicting_evidence"] = [r["id"] for r in self.evidence.conflicts()]
        if self.devices is not None:
            section["devices"] = [{"id": d["id"], "type": d.get("type"),
                                   "status": d.get("status"), "last_seen": d.get("last_seen")}
                                  for d in self.devices.all()]
        awaiting = [t["id"] for t in tasks
                    if not (t.get("completion_criteria") or [])
                    and t.get("status") in ("open", "unknown", "partial", "blocked")]
        section["tasks_awaiting_evidence"] = awaiting
        if self.events is not None:
            tail = self.events.tail(1)
            section["last_sync"] = tail[0]["timestamp"] if tail else None
        return section

    # ---- Phase 16：从事件重算 / 自检 / 修复（构建指令 §10） ----
    def rebuild_full(self) -> dict:
        """Events + Context + Tasks + Projects + Evidence → State。

        State 文件坏了就跑这个，而不是手改。
        """
        state = self.rebuild()
        if self.events is not None:
            state["event_replay"] = self.events.replay()
            self.col.put(state)
        return state

    def verify(self) -> dict:
        """自检：磁盘上的状态与"重新推导一遍"是否一致？"""
        stored = self.col.get("current")
        fresh = self.rebuild()
        if not stored:
            return {"ok": False, "reason": "还没有状态文件", "fresh": fresh}
        diffs = [f for f in STATE_FIELDS + EVIDENCE_STATE_FIELDS
                 if _key(stored.get(f)) != _key(fresh.get(f))]
        return {"ok": not diffs, "differs": diffs, "stored_at": stored.get("updated_at"),
                "fresh_at": fresh.get("updated_at")}

    def repair(self) -> dict:
        """按重新推导的结果覆盖状态文件（等价于"重建"）。"""
        before = self.col.get("current") or {}
        fresh = self.rebuild_full()
        return {"repaired": True, "was_updated_at": before.get("updated_at"),
                "now_updated_at": fresh.get("updated_at")}

    def _semester(self) -> str:
        for c in self.ctx.by_type("FACT"):
            if c.get("key") == "semester" or "semester" in (c.get("tags") or []):
                return c["content"]
        return "(未设定 —— 等 Personal Context 注入)"

    def consider(self, item: dict) -> dict:
        """新信息进来时问一句：它改变 Current State 吗？"""
        t = item.get("type")
        if t in ("GOAL", "CONSTRAINT", "DECISION", "PLAN") or item.get("domain") == "progress":
            before = self.get()
            after = self.rebuild()
            changed = [f for f in STATE_FIELDS if _key(before.get(f)) != _key(after.get(f))]
            return {"state_changed": bool(changed), "changed_fields": changed, "state": after}
        return {"state_changed": False, "changed_fields": [], "state": self.get()}

    def render(self) -> str:
        s = self.get()
        lines = ["# Current State", f"（更新于 {s.get('updated_at')}）", "",
                 f"学期：{s.get('semester')}", ""]
        for key, title in (("active_goals", "进行中的目标"), ("active_projects", "进行中的项目"),
                           ("pending_tasks", "待办任务"), ("current_opportunities", "待评估的机会"),
                           ("current_risks", "当前风险"), ("current_constraints", "约束")):
            items = s.get(key) or []
            lines.append(f"## {title}（{len(items)}）")
            if not items:
                lines.append("（空）")
            for it in items[:12]:
                text = it.get("title") or it.get("content") or it.get("detail") or ""
                extra = it.get("due_at") or it.get("deadline") or ""
                lines.append(f"- {text}" + (f"  · 截止 {extra}" if extra else ""))
            lines.append("")
        ev = s.get("evidence_summary")
        if ev:
            lines += ["## 证据层", f"- 证据 {ev['total']} 条（有效 {ev['active']}、"
                      f"被取代 {ev['superseded']}、过期 {ev['stale']}、冲突 {ev['conflicted']}）"]
            if ev.get("by_source_type"):
                lines.append("- 来源分布：" + "、".join(f"{k} {v}"
                                                       for k, v in ev["by_source_type"].items()))
            awaiting = s.get("tasks_awaiting_evidence") or []
            if awaiting:
                lines.append(f"- {len(awaiting)} 个任务的完成**没有判据** —— 系统不会替它们下结论")
            if s.get("conflicting_evidence"):
                lines.append(f"- ⚠️ 有 {len(s['conflicting_evidence'])} 条互相矛盾的证据待人裁决")
        devs = s.get("devices") or []
        if devs:
            lines += ["", "## 设备（只是信息来源）",
                      "、".join(f"{d['id']}({d['type']}/{d['status']})" for d in devs)]
        if s.get("last_sync"):
            lines += ["", f"最近一次事件：{s['last_sync']}"]
        return "\n".join(lines)

