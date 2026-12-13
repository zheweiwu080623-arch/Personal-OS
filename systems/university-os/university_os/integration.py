"""Integration Surface —— 给**显示层**（Cairn）用的只读输出面（Phase 10A）。

为什么单独做一层，而不是让 Cairn 直接解析现有的 CLI 输出：

* 现有 CLI 的输出是给**终端里的人**看的，字段会随实现变化；让 Cairn 解析它，
  等于把 Cairn 钉死在 University OS 的内部实现上；
* 显示层需要的是"折过一次的东西"：今天最值得看的三件事、每条的依据、来源与更新时间。

所以这里定一批**固定形状、带版本**的只读视图。三条纪律：

1. **只读**：这一层不写任何数据（没有 add / update / sync / propose）；
2. **有上限**：每个视图都截断（摘最多 3 条、证据最多 50 条…），不把整库倒出去；
3. **来源可见 + 不知道就说不知道**：每条都带 `source` 与依据；缺口进 `unknowns`，
   **不把"查不到"说成"没有"**。

契约见 `CAIRN_UOS_DATA_CONTRACT.md`；适配器（Cairn 侧）见 `cairn_integration/`。
"""
from __future__ import annotations

import datetime as dt
import json
import re

from . import config
from .protocol import external_tasks
from .protocol import freshness as fr

SCHEMA_PREFIX = "uos.integration"
SOURCE = "University OS"

# 被允许的视图（**白名单**：适配器与 CLI 都只认这几个名字）
VIEWS = (
    "today_summary",
    "status_snapshot",
    "projects_overview",
    "evidence_list",
    "evidence_detail",
    "sessions_summary",
    "health_snapshot",
    "attention_inputs",
    "schedule_loop",
)

EVIDENCE_ID_RE = re.compile(r"^ev_[A-Za-z0-9]{4,32}$")
TASK_ID_RE = re.compile(r"^task_[A-Za-z0-9]{4,32}$")

FOCUS_LIMIT = 3
DEADLINE_LIMIT = 8
RISK_LIMIT = 3
EVIDENCE_LIMIT = 50
SESSION_LIMIT = 20
SOON_DAYS = 7


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _iso(moment: dt.datetime | None = None) -> str:
    return (moment or _now()).isoformat()


def _parse_day(value) -> dt.date | None:
    """把 `2026-10-08` / `2026-10-08T23:59` / ISO 带时区 都解析成日期。解析不了就 None。"""
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return dt.datetime.fromisoformat(text).date()
    except ValueError:
        pass
    try:
        return dt.date.fromisoformat(text[:10])
    except ValueError:
        return None


def _days_left(value) -> int | None:
    day = _parse_day(value)
    if day is None:
        return None
    return (day - _now().astimezone(dt.timezone(dt.timedelta(hours=8))).date()).days


def _envelope(view: str, data: dict, *, unknowns=None, conflicts=None, notes=None,
              freshness=None) -> dict:
    return {
        "schema": f"{SCHEMA_PREFIX}.{view}.v1",
        "view": view,
        "source": SOURCE,
        "generated_at": _iso(),
        "os_available": True,
        "data": data,
        "freshness": freshness,
        "unknowns": list(unknowns or []),
        "conflicts": list(conflicts or []),
        "notes": list(notes or []),
    }


# ---------------------------------------------------------------- 小工具
def _brief(text, limit: int = 160) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[:limit] + "…"


def _conflicts(svc) -> list[dict]:
    out = [{"kind": "context", "id": c["id"], "text": _brief(c.get("content"))}
           for c in svc.ctx.unresolved_conflicts()]
    out += [{"kind": "memory", "id": m["id"], "text": _brief(m.get("content"))}
            for m in svc.mem.conflicts()]
    out += [{"kind": "evidence", "id": e["id"],
             "text": f"{e.get('subject')} / {e.get('event')}"}
            for e in svc.evidence.conflicts()]
    return out


def _unknowns(svc, *, external: dict | None = None, extra: list[str] | None = None) -> list[str]:
    """「我们不知道什么」—— 这一节比「我们知道了什么」更重要。"""
    state = svc.state.get()
    out: list[str] = list(extra or [])
    if not (state.get("active_goals") or []):
        out.append("没有任何 active 目标：规划缺参照系")
    awaiting = state.get("tasks_awaiting_evidence") or []
    if awaiting:
        out.append(f"{len(awaiting)} 个任务没有完成判据 —— 它们只能得到 UNKNOWN")
    if (state.get("semester") or "").startswith("(未设定"):
        out.append("学期未设定")
    if external is not None and not external.get("available") and external.get("asked"):
        out.append(str(external.get("unknown") or "外部任务查询失败：待办情况未知（不等于没有任务）"))
    return out


def _freshness(svc) -> dict:
    full = fr.state_freshness(svc)
    return {
        "state": full.get("state"),
        "last_rebuilt": full.get("last_rebuilt"),
        "stale_sources": full.get("stale_sources") or [],
        "unavailable_sources": full.get("unavailable_sources") or [],
        "sources": [{"source": r.get("source"), "freshness": r.get("freshness"),
                     "phrase": r.get("phrase")} for r in (full.get("source_freshness") or [])],
    }


# ---------------------------------------------------------------- ① 今日摘要
def _focus_from_external(external: dict, *, limit: int) -> list[dict]:
    """从（只读的）Cairn 任务快照里挑"最值得先看"的几条，并给出**理由**。"""
    items = []
    for task in external.get("items") or []:
        left = _days_left(task.get("due_at"))
        if left is None:
            continue
        overdue = left < 0
        items.append({
            "days_left": left, "overdue": overdue, "task": task,
        })
    # 先逾期（越久越前），再按到期临近
    items.sort(key=lambda x: (0 if x["overdue"] else 1, x["days_left"]))
    out = []
    for row in items[:limit]:
        task = row["task"]
        left = row["days_left"]
        why = (f"Cairn 里已逾期 {abs(left)} 天" if left < 0 else
               ("Cairn 里今天到期" if left == 0 else f"Cairn 里 {left} 天内到期"))
        out.append({
            "title": _brief(task.get("title"), 90),
            "why": why,
            "kind": "task_due",
            "source": "Cairn",
            "source_type": "EXTERNAL_TASK",
            "external_id": task.get("id"),
            "due_at": task.get("due_at"),
            "days_left": left,
            "confidence": "MEDIUM",
            "basis": [f"来自 Cairn 的只读快照（查询于 {external.get('queried_at')}）"],
            "read_only": True,
        })
    return out


def _focus_from_local(svc, *, limit: int) -> list[dict]:
    out = []
    for task in svc.plan.open_tasks():
        left = _days_left(task.get("due_at"))
        if left is None:
            continue
        out.append({"task": task, "days_left": left})
    out.sort(key=lambda x: x["days_left"])
    result = []
    for row in out[:limit]:
        task, left = row["task"], row["days_left"]
        why = (f"本系统任务已逾期 {abs(left)} 天" if left < 0 else
               ("本系统任务今天到期" if left == 0 else f"本系统任务 {left} 天内到期"))
        result.append({
            "title": _brief(task.get("title"), 90), "why": why, "kind": "task_due",
            "source": "University OS", "source_type": "LOCAL_TASK",
            "external_id": task["id"], "due_at": task.get("due_at"), "days_left": left,
            "confidence": "MEDIUM",
            "basis": ["来自 University OS 自己的任务存储"], "read_only": True,
        })
    return result


def _focus_from_opportunity(svc, *, limit: int) -> list[dict]:
    out = []
    for opp in svc.opp.col.all():
        if opp.get("status") not in ("open", "active", None):
            continue
        left = _days_left(opp.get("deadline"))
        if left is None or left > SOON_DAYS:
            continue
        score = svc.opp.score(opp)
        why = (f"机会截止还有 {left} 天（{opp.get('deadline')}）"
               if left >= 0 else f"机会已过期 {-left} 天")
        out.append({
            "title": _brief(opp.get("title"), 90), "why": why, "kind": "opportunity_deadline",
            "source": "University OS", "source_type": "OPPORTUNITY",
            "external_id": opp["id"], "due_at": opp.get("deadline"), "days_left": left,
            "confidence": "MEDIUM",
            "basis": [f"机会估计 net={score.get('net')}（**估计**，不是客观事实）",
                      _brief(opp.get("basis") or "机会依据栏为空", 120)],
            "read_only": True,
        })
    out.sort(key=lambda x: x["days_left"])
    return out[:limit]


def today_summary(svc, *, limit: int = FOCUS_LIMIT) -> dict:
    """今天最值得关注的 ≤3 项 + 截止 + 风险 + 依据 + 来源 + 缺口。"""
    external = external_tasks.cairn_tasks(svc, status="open", limit=30)
    external["asked"] = True     # 我们确实问过 —— 这样"问不到"才会进 unknowns（而不是被当成"没有"）

    focus: list[dict] = []
    focus += _focus_from_external(external, limit=limit)
    if len(focus) < limit:
        focus += _focus_from_local(svc, limit=limit - len(focus))
    if len(focus) < limit:
        focus += _focus_from_opportunity(svc, limit=limit - len(focus))
    focus = focus[:limit]

    deadlines = []
    for task in (external.get("items") or [])[:DEADLINE_LIMIT]:
        left = _days_left(task.get("due_at"))
        if left is None or left > SOON_DAYS:
            continue
        deadlines.append({
            "title": _brief(task.get("title"), 90), "due_at": task.get("due_at"),
            "days_left": left, "bucket": "overdue" if left < 0 else ("today" if left == 0 else "soon"),
            "source": "Cairn", "external_id": task.get("id"), "status": task.get("status"),
        })
    for task in svc.plan.open_tasks():
        left = _days_left(task.get("due_at"))
        if left is None or left > SOON_DAYS:
            continue
        deadlines.append({
            "title": _brief(task.get("title"), 90), "due_at": task.get("due_at"),
            "days_left": left, "bucket": "overdue" if left < 0 else ("today" if left == 0 else "soon"),
            "source": "University OS", "external_id": task["id"], "status": task.get("status"),
        })
    deadlines.sort(key=lambda x: x["days_left"])
    deadlines = deadlines[:DEADLINE_LIMIT]

    state = svc.state.get()
    risks = [{"title": _brief(r.get("title") or r.get("content"), 90),
              "detail": _brief(r.get("detail") or "", 160),
              "severity": r.get("severity") or r.get("level") or "unknown",
              "source": "University OS"}
             for r in (state.get("current_risks") or [])[:RISK_LIMIT]]

    conflicts = _conflicts(svc)
    data = {
        "date": _now().astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat(),
        "semester": state.get("semester"),
        "focus": focus,
        "deadlines": deadlines,
        "risks": risks,
        "task_sources": {
            "local": {"label": "University OS 本地任务", "count": len(svc.plan.open_tasks())},
            "external": {"label": "Cairn 任务（只读）", "available": bool(external.get("available")),
                         "count": external.get("count"),
                         "total_count": external.get("total_count"),
                         "returned_count": external.get("returned_count"),
                         "page_size": external.get("page_size"),
                         "truncated": bool(external.get("truncated")),
                         "queried_at": external.get("queried_at"),
                         "freshness": external.get("freshness"),
                         "reason": external.get("reason")},
        },
        "conflicts": conflicts,
    }
    notes = ["每条建议都是**可追溯的**：`why` 说理由，`source` 说谁说的，`basis` 是依据。",
             "focus 最多 3 条 —— 这是刻意的：摘要不是待办清单。",
             "Cairn 任务只读：本系统**不复制、不修改**它们。"]
    return _envelope("today_summary", data,
                     unknowns=_unknowns(svc, external=external), conflicts=conflicts,
                     notes=notes, freshness=_freshness(svc))


# ---------------------------------------------------------------- ② 状态快照
def status_snapshot(svc) -> dict:
    state = svc.state.get()
    goals = [{"title": _brief(g.get("title"), 120), "id": g.get("id"),
              "source": g.get("source") or "user"} for g in (state.get("active_goals") or [])]
    projects = [{"title": _brief(p.get("title"), 120), "id": p.get("id"),
                 "domain": p.get("domain")} for p in (state.get("active_projects") or [])]
    risks = [{"title": _brief(r.get("title") or r.get("content"), 90),
              "detail": _brief(r.get("detail") or "", 160)} for r in (state.get("current_risks") or [])]
    constraints = [{"text": _brief(c.get("content"), 120)} for c in (state.get("current_constraints") or [])]
    data = {
        "semester": state.get("semester"),
        "long_term_goals": goals,
        "active_projects": projects,
        "constraints": constraints,
        "risks": risks,
        "counts": {"goals": len(goals), "projects": len(projects),
                   "open_tasks": len(svc.plan.open_tasks()),
                   "opportunities": len(svc.opp.col.all()),
                   "evidence": len(svc.evidence.all()),
                   "sessions": len(svc.sessions.all())},
        "state_ownership": {
            "goals": "University OS / User",
            "projects": "University OS / User",
            "operational_tasks": "Cairn",
            "local_task_records": "University OS",
            "note": "Cairn tasks are read-only projections here; array lengths are not merged totals.",
        },
        "last_state_build": state.get("updated_at"),
    }
    return _envelope("status_snapshot", data, unknowns=_unknowns(svc),
                     conflicts=_conflicts(svc), freshness=_freshness(svc),
                     notes=["这是 University OS 对「此刻处境」的理解；它**不替代** Cairn 自己的视图。"])


# ---------------------------------------------------------------- ③ 项目与机会
def projects_overview(svc) -> dict:
    external = external_tasks.cairn_tasks(svc, status="open", limit=50)
    external_hint = {}
    for task in external.get("items") or []:
        external_hint[task.get("id")] = _brief(task.get("title"), 60)

    projects = []
    tasks = svc.plan.col("tasks").all()
    for proj in svc.plan.col("projects").all():
        own = [t for t in tasks if t.get("project_id") == proj["id"]]
        updates = (proj.get("updates") or [])
        projects.append({
            "id": proj["id"], "title": _brief(proj.get("title"), 120),
            "domain": proj.get("domain"), "status": proj.get("status"),
            "goal_id": proj.get("goal_id") or "",
            "tasks": {"open": len([t for t in own if t.get("status") == "open"]),
                      "done": len([t for t in own if t.get("status") == "done"])},
            "last_update": _brief((updates[-1] or {}).get("text") if updates else "", 120),
            "last_update_at": (updates[-1] or {}).get("at") if updates else None,
        })

    opportunities = []
    for opp in svc.opp.col.all():
        score = svc.opp.score(opp)
        opportunities.append({
            "id": opp["id"], "title": _brief(opp.get("title"), 120),
            "status": opp.get("status"), "deadline": opp.get("deadline"),
            "net_estimate": score.get("net"), "formula": score.get("formula"),
            "basis": _brief(opp.get("basis"), 160),
        })
    opportunities.sort(key=lambda o: -(o.get("net_estimate") or 0))

    data = {
        "projects": projects,
        "opportunities": opportunities,
        "task_sources": {
            "local": {"label": "University OS 本地任务", "count": len(svc.plan.col("tasks").all())},
            "external": {"label": "Cairn 任务（只读）", "available": bool(external.get("available")),
                         "count": external.get("count"),
                         "total_count": external.get("total_count"),
                         "returned_count": external.get("returned_count"),
                         "page_size": external.get("page_size"),
                         "truncated": bool(external.get("truncated")),
                         "queried_at": external.get("queried_at")},
        },
        "external_task_index": external_hint,
    }
    return _envelope("projects_overview", data, unknowns=_unknowns(svc, external=external),
                     freshness=_freshness(svc),
                     notes=["项目与机会的**权威来源是 University OS**；Cairn 任务只用来做只读关联，",
                            "同一件事不会在这里变成两条独立记录（每条都带 source 与 id）。"])


# ---------------------------------------------------------------- ④ 证据
def _evidence_row(rec: dict) -> dict:
    return {
        "id": rec.get("id"),
        "source": rec.get("source"),
        "source_type": rec.get("source_type"),
        "event": rec.get("event"),
        "subject": _brief(rec.get("subject"), 140),
        "timestamp": rec.get("timestamp"),
        "confidence": rec.get("confidence"),
        "status": rec.get("status"),
        "related_task": rec.get("related_task") or "",
        "related_project": rec.get("related_project") or "",
        "detail": _brief((rec.get("data") or {}).get("subject")
                        or (rec.get("data") or {}).get("path") or "", 160),
        "trace": {"tool": "uos.evidence.search", "id": rec.get("id")},
    }


def evidence_list(svc, *, task: str = "", subject: str = "", limit: int = EVIDENCE_LIMIT) -> dict:
    if task and not TASK_ID_RE.match(task):
        raise ValueError(f"task 参数形状不对：{task!r}（应该形如 task_xxxxxxxx）")
    recs = svc.evidence.query(task=task, subject=subject, include_inactive=True)
    recs = sorted(recs, key=lambda r: str(r.get("timestamp") or ""), reverse=True)
    # 上限是**这一层**定的：调用方只能要得更少，不能要得更多（显示层不该被整库倾倒）
    cap = max(1, min(int(limit or EVIDENCE_LIMIT), EVIDENCE_LIMIT))
    items = [_evidence_row(r) for r in recs[:cap]]
    evaluations = []
    for row in svc.evaluator.evaluate_all()[:10]:
        evaluations.append({"task_id": row.get("task_id"), "task_title": _brief(row.get("task_title"), 100),
                            "verdict": row.get("verdict"), "why": _brief(row.get("why"), 200),
                            "evidence_count": len(row.get("evidence") or []),
                            "sources": row.get("sources") or []})
    data = {"count": len(recs), "shown": len(items), "items": items,
            "evaluations": evaluations,
            "filter": {"task": task, "subject": subject}}
    notes = ["证据的**权威来源是 University OS**（Cairn 只显示，不修改）。",
             "`evaluations` 是「证据 + 完成判据」推出的**评估**，不是 Cairn 任务的真实状态。",
             "这里只给元数据与短说明；**不包含邮件正文**等原始内容。"]
    return _envelope("evidence_list", data, conflicts=_conflicts(svc), notes=notes,
                     freshness=_freshness(svc))


def evidence_detail(svc, *, evidence_id: str = "", task: str = "") -> dict:
    """一个证据 id 或一个任务 id 的"为什么"。id 走白名单正则，不接受任意字符串。"""
    if evidence_id:
        if not EVIDENCE_ID_RE.match(evidence_id):
            raise ValueError(f"evidence_id 形状不对：{evidence_id!r}（应该形如 ev_xxxxxxxx）")
        rec = svc.evidence.col.get(evidence_id)
        if not rec:
            raise KeyError(evidence_id)
        related = [r for r in svc.evidence.all()
                   if r.get("subject") == rec.get("subject") and r.get("id") != rec.get("id")][:10]
        data = {"evidence": _evidence_row(rec), "same_subject": [_evidence_row(r) for r in related],
                "trace": {"tool": "uos.evidence.search", "query": {"subject": rec.get("subject")}}}
        return _envelope("evidence_detail", data, freshness=_freshness(svc),
                         notes=["这是「这条证据是谁在什么时候观察到的」；它不代表结论。"])
    if task:
        if not TASK_ID_RE.match(task):
            raise ValueError(f"task_id 形状不对：{task!r}")
        res = svc.evaluator.evaluate(task)
        data = {"task_id": task, "task_title": _brief(res.get("task_title"), 120),
                "verdict": res.get("verdict"), "why": res.get("why"),
                "criteria": res.get("criteria") or [], "evidence": res.get("evidence") or [],
                "sources": res.get("sources") or [],
                "trace": {"tool": "uos.task.why", "task_id": task}}
        return _envelope("evidence_detail", data, conflicts=res.get("conflicts") or [],
                         freshness=_freshness(svc),
                         notes=["结论由**证据 + 完成判据**推出；它不改变任何任务的状态。"])
    raise ValueError("evidence_detail 需要 evidence_id 或 task（二选一）")


# ---------------------------------------------------------------- ⑤ 会话
def sessions_summary(svc, *, limit: int = SESSION_LIMIT) -> dict:
    sessions = sorted(svc.sessions.all(), key=lambda s: str(s.get("started_at") or ""), reverse=True)
    items = []
    for s in sessions[:max(1, min(int(limit or SESSION_LIMIT), 100))]:
        items.append({
            "id": s.get("id"), "agent": s.get("agent"), "request": _brief(s.get("request"), 120),
            "intent": s.get("intent"), "status": s.get("status"),
            "started_at": s.get("started_at"), "finished_at": s.get("finished_at"),
            "tools_used": len(s.get("tools_used") or []),
            "context_used": (s.get("context_used") or {}).get("count", 0),
            "evidence_created": len(s.get("evidence_created") or []),
            "unresolved": [_brief(u, 140) for u in (s.get("unresolved") or [])],
            "result": _brief(s.get("result"), 200),
            "trace": {"tool": "uos.session.get", "id": s.get("id")},
        })
    data = {"count": len(sessions), "shown": len(items), "items": items,
            "latest": items[0] if items else None}
    return _envelope("sessions_summary", data, freshness=_freshness(svc),
                     notes=["会话记的是**可核查的事实**（用了什么工具、看了哪些上下文、产生了什么证据），",
                            "不包含模型的私有推理过程。"])


# ---------------------------------------------------------------- ⑥ 健康
def health_snapshot(svc) -> dict:
    from .workflow_runtime import WorkflowRuntimeStore

    status = svc.sync.status()
    sources = []
    for row in status.get("sources") or []:
        sources.append({"id": row.get("source"), "source_type": row.get("source_type"),
                        "enabled": row.get("enabled"), "status": row.get("status"),
                        "available": row.get("available"), "device": row.get("device") or "",
                        "detail": _brief(row.get("detail"), 140)})
    fresh = fr.source_freshness(svc)
    fresh_by_id = {r.get("source"): r for r in (fresh.get("sources") or [])}
    for row in sources:
        fr_row = fresh_by_id.get(row["id"]) or {}
        row["freshness"] = fr_row.get("freshness")
        row["phrase"] = fr_row.get("phrase")
        row["last_pull"] = fr_by_id_lastpull(svc, row["id"])

    pending = [{"id": r.get("id"), "level": r.get("level"), "tool": r.get("tool"),
                "action": _brief(r.get("action"), 80), "created_at": r.get("created_at"),
                "target": r.get("target") or ""} for r in svc.gate.pending()]

    sessions = sorted(svc.sessions.all(), key=lambda s: str(s.get("started_at") or ""), reverse=True)
    failed_sessions = [{"id": s.get("id"), "status": s.get("status"),
                        "request": _brief(s.get("request"), 100)} for s in sessions
                       if s.get("status") not in ("done", "open", None)][:10]
    open_sessions = [{"id": s.get("id"), "request": _brief(s.get("request"), 100),
                      "started_at": s.get("started_at")} for s in sessions
                     if s.get("status") == "open"][:10]

    data = {
        "sources": sources,
        "events": status.get("events") or {},
        "evidence": status.get("evidence") or {},
        "freshness": _freshness(svc),
        "pending_permissions": pending,
        "recent_sessions": [{"id": s.get("id"), "agent": s.get("agent"),
                             "request": _brief(s.get("request"), 100), "status": s.get("status"),
                             "started_at": s.get("started_at"),
                             "unresolved": len(s.get("unresolved") or [])}
                            for s in sessions[:5]],
        "failed_sessions": failed_sessions,
        "open_sessions": open_sessions,
        "unresolved_conflicts": _conflicts(svc),
        "workflow_runtime": WorkflowRuntimeStore(
            getattr(svc, "data_dir", None)
        ).projection("world_observation_loop", read_only=True),
    }
    notes = ["「不可用」和「过期」是**两种不同的状态**：前者是拿不到，后者是拿得到但旧了。",
             "待审批列表只做显示：**批准动作只能走原来的权限入口**，这里不提供按钮。"]
    return _envelope("health_snapshot", data, unknowns=_unknowns(svc), notes=notes,
                     freshness=_freshness(svc))


def attention_inputs(svc, *, limit: int = 80) -> dict:
    """Bounded observation projection consumed by Cairn's read-only attention view."""
    from .observations import ObservationStore, OPEN_STATES

    store = ObservationStore(getattr(svc, "data_dir", None))
    cap = max(1, min(int(limit or 80), 200))
    cutoff = (_now() - dt.timedelta(days=7)).isoformat()
    primary_rows = []
    legacy_advisory_rows = []
    for row in store.all():
        status = str(row.get("status") or "")
        source = str(row.get("source") or "")
        is_resolution = status == "RESOLVED" and "canvas" in source.lower()
        legacy_advisory_archived = (
            status == "ARCHIVED"
            and str(row.get("relevance_role") or "advisory") == "advisory"
            and str(row.get("observed_at") or "") >= cutoff
            and not any(
                str(item.get("by") or "").lower() == "user"
                for item in (row.get("status_history") or [])
                if isinstance(item, dict)
            )
        )
        if status not in OPEN_STATES and not legacy_advisory_archived and not (
                is_resolution and str(row.get("observed_at") or "") >= cutoff):
            continue
        projected = {
            "id": row.get("id"),
            "canonical_item_id": row.get("canonical_item_id") or "",
            "summary": _brief(row.get("summary"), 240),
            "change_type": row.get("change_type") or "",
            "source": source,
            "source_type": row.get("source_type") or "",
            "observed_at": row.get("observed_at"),
            "last_changed_at": row.get("last_changed_at") or row.get("observed_at"),
            "status": status,
            "processing_status": row.get("processing_status") or "",
            "submit_state": row.get("submit_state") or "",
            "previous_state": row.get("previous_state") or "",
            "action_required": bool(row.get("action_required")),
            "decision_kind": row.get("decision_kind") or "observation",
            "related_task_ref": row.get("related_task_ref") or "",
            "evidence_refs": list(row.get("evidence_refs") or [])[:8],
            "possible_task": row.get("possible_task") or None,
            "possible_deadline": row.get("possible_deadline") or None,
            "confidence": row.get("confidence"),
            "relevance": row.get("relevance") or {},
            "relevance_role": row.get("relevance_role") or "advisory",
            "cognitive_assessment_owner": row.get("cognitive_assessment_owner") or "Cairn",
            "cairn_review_status": row.get("cairn_review_status") or (
                "PENDING" if status in OPEN_STATES else "LEGACY_ADVISORY_ARCHIVED"),
            "visibility": "CANONICAL_TO_CAIRN",
        }
        if legacy_advisory_archived:
            legacy_advisory_rows.append(projected)
        else:
            primary_rows.append(projected)
        if len(primary_rows) >= cap and legacy_advisory_rows:
            # Keep current/open observations ahead of legacy advisory rows.
            continue
    rows = (primary_rows + legacy_advisory_rows)[:cap]
    data = {
        "count": len(rows),
        "items": rows,
        "observation_summary": store.summary(),
    }
    return _envelope(
        "attention_inputs", data, freshness=_freshness(svc),
        notes=[
            "This is a bounded read-only projection; Evidence remains the source of truth.",
            "Canvas submitted/graded can resolve attention but never completes a task.",
            "Local relevance is advisory; Cairn owns the final cognitive/action assessment.",
        ],
    )


# ---------------------------------------------------------------- ⑨ 协作日程投影
def schedule_loop_view(svc, *, limit: int = 80) -> dict:
    """Mini Collaboration Loop 的只读投影（回写文件，非演示占位）。"""
    path = config.data_dir() / "schedule_loop" / "schedule_loop_blocks.json"
    notes = [
        "This is the MINI_COLLABORATION_LOOP experimental projection; "
        "the CWP / Collaboration Kernel and the sealed F1 implementation are NOT implemented.",
        "Loop-owned Planning tasks and blocks are written back by the relay runner; "
        "this view never writes anything.",
    ]
    if not path.exists():
        return _envelope(
            "schedule_loop",
            {"revision": 0, "blocks": [], "tasks": [], "available": False},
            unknowns=["协作日程投影尚未生成（schedule loop runner / writeback 未运行）"],
            notes=notes,
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _envelope(
            "schedule_loop",
            {"revision": 0, "blocks": [], "tasks": [], "available": False},
            unknowns=["协作日程投影文件损坏，无法读取"],
            notes=notes,
        )
    if not isinstance(payload, dict):
        return _envelope(
            "schedule_loop",
            {"revision": 0, "blocks": [], "tasks": [], "available": False},
            unknowns=["协作日程投影结构不符，无法读取"],
            notes=notes,
        )
    data = {
        "revision": int(payload.get("revision") or 0),
        "generated_at": payload.get("generated_at") or "",
        "blocks": list(payload.get("blocks") or [])[:limit],
        "tasks": list(payload.get("tasks") or [])[:limit],
        "available": True,
    }
    return _envelope("schedule_loop", data, notes=notes)


def fr_by_id_lastpull(svc, source_id: str) -> str:
    rec = svc.sources.get(source_id) if hasattr(svc.sources, "get") else None
    return str((rec or {}).get("last_pull") or "")


# ---------------------------------------------------------------- 统一入口
HANDLERS = {
    "today_summary": today_summary,
    "status_snapshot": status_snapshot,
    "projects_overview": projects_overview,
    "evidence_list": evidence_list,
    "evidence_detail": evidence_detail,
    "sessions_summary": sessions_summary,
    "health_snapshot": health_snapshot,
    "attention_inputs": attention_inputs,
    "schedule_loop": schedule_loop_view,
}


def build(svc, view: str, *, evidence_id: str = "", task: str = "", subject: str = "",
          limit: int | None = None) -> dict:
    """跑一个视图。**view 是白名单**，不在表里直接报错（不猜、不兜底）。"""
    name = str(view or "").strip()
    if name not in HANDLERS:
        raise ValueError(f"未知视图：{view!r}（允许：{', '.join(VIEWS)}）")
    kwargs: dict = {}
    if name == "evidence_detail":
        kwargs = {"evidence_id": evidence_id, "task": task}
    elif name == "evidence_list":
        kwargs = {"task": task, "subject": subject}
        if limit:
            kwargs["limit"] = int(limit)
    elif name in ("sessions_summary", "attention_inputs") and limit:
        kwargs = {"limit": int(limit)}
    elif name == "schedule_loop" and limit:
        kwargs = {"limit": int(limit)}
    return HANDLERS[name](svc, **kwargs)


def render(payload: dict) -> str:
    """给人看的一行摘要（CLI 用；机器接口请用 JSON）。"""
    data = payload.get("data") or {}
    lines = [f"# {payload.get('schema')}",
             f"（{payload.get('source')} · 生成于 {payload.get('generated_at')}）"]
    if payload.get("view") == "today_summary":
        lines += ["", "## 今天最值得关注"]
        for item in data.get("focus") or []:
            lines.append(f"- {item['title']}　—— {item['why']}（{item['source']}）")
        if not data.get("focus"):
            lines.append("- （没有可判断的条目 —— 见下面的「不知道的事」）")
        lines += ["", f"## 近期截止（{len(data.get('deadlines') or [])}）"]
        for row in data.get("deadlines") or []:
            lines.append(f"- {row['title']}　{row['due_at']}（{row['days_left']} 天，{row['source']}）")
        lines += ["", f"## 风险（{len(data.get('risks') or [])}）"]
        for row in data.get("risks") or []:
            lines.append(f"- {row['title']}：{row['detail']}")
    else:
        import json
        lines += ["", "```json", json.dumps(data, ensure_ascii=False, indent=2)[:4000], "```"]
    for label, key in (("不知道的事", "unknowns"), ("冲突", "conflicts"), ("说明", "notes")):
        items = payload.get(key) or []
        if items:
            lines += ["", f"## {label}"]
            lines += [f"- {i if isinstance(i, str) else i.get('text')}" for i in items]
    return "\n".join(lines)
