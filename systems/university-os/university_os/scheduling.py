"""Scheduling proposals for tasks that have no date.

The scheduler only writes UOS-owned proposals.  It never writes ``due_at`` into
Cairn and it never upgrades an inference to a user commitment by itself.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re

from . import config
from .observations import USER_CONFIRMED
from .store import Collection, LOCAL_TZ, now_iso, uid

PENDING = "PROPOSED"
CONFIRMED = "CONFIRMED"
REJECTED = "REJECTED"
EXPIRED = "EXPIRED"
INVALIDATED = "INVALIDATED"


class ScheduleProposalStore:
    def __init__(self, data_dir=None, *, now: dt.datetime | None = None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "schedule_proposals.json")
        self._now_override = now

    def all(self) -> list[dict]:
        return sorted((self._refresh_expiry(row) for row in self.col.all()),
                      key=lambda r: str(r.get("created_at") or ""),
                      reverse=True)

    def get(self, proposal_id: str) -> dict | None:
        row = self.col.get(proposal_id)
        return self._refresh_expiry(row) if row else None

    def put(self, record: dict) -> dict:
        return self.col.put(record)

    def current_for_task(self, task_ref: str) -> dict | None:
        for row in self.all():
            if row.get("task_ref") == task_ref and row.get("status") in (
                    PENDING, CONFIRMED, REJECTED, INVALIDATED):
                return row
        return None

    def confirm(self, proposal_id: str, *, by: str = "user",
                note: str = "") -> dict:
        if by != "user":
            raise PermissionError("排期提议只能由用户确认")
        row = self.get(proposal_id)
        if not row:
            raise KeyError(proposal_id)
        if row.get("status") == EXPIRED:
            raise ValueError("排期提议已过期，请重新生成")
        row["status"] = CONFIRMED
        row["authority"] = USER_CONFIRMED
        row["confirmed_at"] = now_iso()
        row["confirmed_by"] = by
        row["approval_required"] = False
        if note:
            row["confirmation_note"] = note
        row.setdefault("history", []).append({
            "at": now_iso(), "event": "confirmed", "by": by, "note": note,
        })
        return self.col.put(row)

    def reject(self, proposal_id: str, *, by: str = "user",
               reason: str = "") -> dict:
        if by != "user":
            raise PermissionError("排期提议只能由用户拒绝")
        row = self.get(proposal_id)
        if not row:
            raise KeyError(proposal_id)
        row["status"] = REJECTED
        row["rejected_at"] = now_iso()
        row["rejection_reason"] = reason
        row.setdefault("history", []).append({
            "at": now_iso(), "event": "rejected", "by": by, "reason": reason,
        })
        return self.col.put(row)

    def invalidate(self, proposal_id: str, *, reason: str) -> dict:
        """Invalidate a system proposal that failed a later quality filter.

        This is not a user rejection and cannot touch USER_CONFIRMED proposals.
        """
        row = self.get(proposal_id)
        if not row:
            raise KeyError(proposal_id)
        if row.get("authority") == USER_CONFIRMED:
            raise PermissionError("不能自动作废用户已确认的排期")
        row["status"] = INVALIDATED
        row["invalidated_at"] = now_iso()
        row["invalidation_reason"] = reason
        row.setdefault("history", []).append({
            "at": now_iso(), "event": "invalidated", "by": "system",
            "reason": reason,
        })
        return self.col.put(row)

    def summary(self) -> dict:
        rows = self.all()
        by_status: dict[str, int] = {}
        by_authority: dict[str, int] = {}
        for row in rows:
            status = str(row.get("status") or "")
            authority = str(row.get("authority") or "")
            by_status[status] = by_status.get(status, 0) + 1
            by_authority[authority] = by_authority.get(authority, 0) + 1
        return {"schema": "uos.schedule_summary.v1", "total": len(rows),
                "pending": sum(1 for r in rows if r.get("status") == PENDING),
                "confirmed": sum(1 for r in rows if r.get("status") == CONFIRMED),
                "expired": sum(1 for r in rows if r.get("status") == EXPIRED),
                "by_status": by_status, "by_authority": by_authority}

    def _refresh_expiry(self, row: dict) -> dict:
        """Expire a pending proposal once its proposed day has ended."""
        if str(row.get("status") or "") != PENDING:
            return row
        expires = str(row.get("expires_at") or "")
        if not expires:
            day = str(row.get("proposed_date") or "")
            try:
                d = dt.date.fromisoformat(day)
                expires = dt.datetime.combine(
                    d, dt.time(23, 59, 59), tzinfo=LOCAL_TZ).isoformat()
            except ValueError:
                expires = ""
        if not expires:
            return row
        row["expires_at"] = expires
        try:
            deadline = dt.datetime.fromisoformat(expires.replace("Z", "+00:00"))
        except ValueError:
            return row
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=LOCAL_TZ)
        now = self._now_override or dt.datetime.now(LOCAL_TZ)
        if now.tzinfo is None:
            now = now.replace(tzinfo=LOCAL_TZ)
        if now <= deadline:
            return row
        row["status"] = EXPIRED
        row["expired_at"] = now_iso()
        row["expiration_reason"] = f"validity ended at {deadline.isoformat()}"
        row.setdefault("history", []).append({
            "at": row["expired_at"], "event": "expired", "by": "system",
            "reason": row["expiration_reason"],
        })
        return self.col.put(row)


def propose_undated(svc, *, now: dt.datetime | None = None,
                    horizon_days: int = 7, limit: int = 20) -> dict:
    """Create an explicit proposal for every open undated task, up to ``limit``."""
    moment = now or dt.datetime.now(LOCAL_TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=LOCAL_TZ)
    tasks, unavailable, filtered = _undated_tasks(svc)
    store = ScheduleProposalStore(getattr(svc, "data_dir", None), now=moment)
    load = _load_context(svc, moment)
    created, existing, skipped = [], [], []
    for task in tasks:
        if len(created) + len(existing) >= limit:
            break
        current = store.current_for_task(task["ref"])
        if current:
            existing.append(current["id"])
            continue
        proposal = build_proposal(task, now=moment, horizon_days=horizon_days,
                                  load=load)
        if not proposal:
            skipped.append({"task": task["ref"], "reason": "outside proposal horizon"})
            continue
        store.put(proposal)
        created.append(proposal["id"])
    return {
        "schema": "uos.schedule_propose.v1",
        "ok": not unavailable,
        "created": created,
        "existing": existing,
        "skipped": skipped,
        "summary": store.summary(),
        "unknowns": unavailable,
        "filtered_non_actionable": filtered,
        "load": load,
    }


def build_proposal(task: dict, *, now: dt.datetime,
                   horizon_days: int = 7, load: dict | None = None) -> dict | None:
    priority = _priority(task.get("priority"))
    age_days = _age_days(task.get("created_at"), now)
    lead = {1: 1, 2: 2, 3: 3, 4: 4}.get(priority, 3)
    if age_days >= 14 and priority <= 3:
        lead = max(1, lead - 1)
    lead = min(max(1, lead), max(1, int(horizon_days)))
    target = now.date() + dt.timedelta(days=lead)
    while target.weekday() >= 5 and lead < horizon_days:
        target += dt.timedelta(days=1)
        lead += 1
    if lead > horizon_days:
        return None
    minutes = _estimate_minutes(task)
    window = _window_for(target, minutes)
    contract = task.get("contract") or {}
    project = task.get("project_title") or ""
    blocks_required = max(1, (minutes + 44) // 45)
    confidence = "MEDIUM" if contract.get("estimated_effort_hours") or project else "LOW"
    reasons = [
        f"priority P{priority}; task age {age_days} day(s)",
        f"estimated {minutes} minutes from title"
        + (" and the user-confirmed task contract" if contract.get("estimated_effort_hours")
           else " (fallback estimate)"),
    ]
    if project:
        reasons.append(f"linked project: {project}")
    if load.get("open_tasks") is not None:
        reasons.append(f"current open task load: {load['open_tasks']}")
    constraints = [
        "This is SYSTEM_PROPOSED, not a user commitment.",
        "No calendar event or task deadline was modified.",
    ]
    if load.get("schedule_scope") != "full-week":
        constraints.append(
            "Full-week calendar availability is not available; the proposed window "
            "must be checked by the user.")
    if target.weekday() >= 5:
        constraints.append("The target falls on a weekend.")
    if blocks_required > 1:
        constraints.append(
            f"The estimate needs {blocks_required} focus blocks; only the first block is proposed.")
    proposal_id = "sch_" + hashlib.sha256(
        f"{task['ref']}|{target.isoformat()}|{window}".encode("utf-8")
    ).hexdigest()[:16]
    expires_at = dt.datetime.combine(
        target, dt.time(23, 59, 59), tzinfo=LOCAL_TZ).isoformat()
    return {
        "id": proposal_id,
        "schema": "uos.schedule_proposal.v1",
        "task_ref": task["ref"],
        "task_source": task.get("source") or "",
        "title": task.get("title") or "",
        "authority": "SYSTEM_PROPOSED",
        "proposed_date": target.isoformat(),
        "proposed_window": window,
        "estimated_minutes": minutes,
        "focus_block_minutes": 45,
        "blocks_required": blocks_required,
        "confidence": confidence,
        "reasoning": reasons,
        "constraints": constraints,
        "approval_required": True,
        "status": PENDING,
        "expires_at": expires_at,
        "validity": "one proposed day; expires at local end-of-day",
        "created_at": now_iso(),
        "history": [{"at": now_iso(), "event": "proposed",
                     "by": "system", "date": target.isoformat()}],
        "evidence_refs": task.get("evidence_refs") or [],
    }


def list_proposals(data_dir=None, *, status: str = "") -> dict:
    store = ScheduleProposalStore(data_dir)
    rows = store.all()
    if status:
        rows = [r for r in rows if r.get("status") == status.upper()]
    return {"schema": "uos.schedule_list.v1", "items": rows,
            "count": len(rows), "summary": store.summary()}


def render(result: dict) -> str:
    rows = result.get("items") or []
    if not rows:
        return "# 排期提议\n- 没有符合条件的无日期任务或提议。"
    lines = ["# 排期提议", "",
             "这些是 **SYSTEM_PROPOSED**；确认前不是承诺，也不会改 Cairn。", ""]
    for row in rows:
        lines.append(
            f"- {row.get('proposed_date')} {row.get('proposed_window')} "
            f"{row.get('title')} [{row.get('status')}, {row.get('confidence')}]")
        lines.append("  理由：" + "；".join(row.get("reasoning") or []))
    return "\n".join(lines)


def _undated_tasks(svc) -> tuple[list[dict], list[str], list[dict]]:
    tasks, unknown = [], []
    filtered = []
    from .task_contracts import TaskContractStore
    from .protocol import external_tasks
    contracts = TaskContractStore(getattr(svc, "data_dir", None))
    external = external_tasks.cairn_tasks(svc, status="open", limit=300)
    if not external.get("available"):
        unknown.append("Cairn tasks unavailable: " + str(external.get("reason")))
    else:
        for row in external.get("items") or []:
            if row.get("due_at"):
                continue
            ext_id = str(row.get("external_id") or "")
            if not ext_id:
                continue
            if not actionable_title(row.get("title") or ""):
                filtered.append({"ref": f"ext:cairn:task:{ext_id}",
                                 "title": row.get("title") or "",
                                 "reason": "informational/notification-like title"})
                continue
            tasks.append({
                "ref": f"ext:cairn:task:{ext_id}", "id": ext_id,
                "title": row.get("title") or "", "priority": row.get("priority"),
                "created_at": row.get("created_at") or "", "source": "Cairn",
                "project_title": "",
                "contract": contracts.get(f"ext:cairn:task:{ext_id}") or {},
            })
    for row in svc.plan.open_tasks():
        if row.get("due_at"):
            continue
        project = svc.plan.col("projects").get(row.get("project_id") or "") or {}
        tasks.append({
            "ref": f"uos:task:{row.get('id')}", "id": row.get("id"),
            "title": row.get("title") or "", "priority": row.get("priority"),
            "created_at": row.get("created_at") or "", "source": "University OS",
            "project_title": project.get("title") or "",
            "contract": contracts.get(f"uos:task:{row.get('id')}") or {},
        })
    return tasks, unknown, filtered


def actionable_title(title: str) -> bool:
    """Conservative distinction between actionable tasks and notification copies."""
    text = " ".join(str(title or "").split())
    if not text:
        return False
    low = text.lower()
    if text.startswith("["):
        return True
    notification_markers = (
        " daily digest ", "daily digest for", "submission posted", "grades published",
        "grades released", "grade released", "registration confirmed", "报名成功",
        "最新学术活动合集", "document updated", "info session", "information session",
        "class arrangements", "exam schedule and updates", "通知", "公告",
    )
    if any(marker in low for marker in notification_markers):
        return False
    if re.match(r"^(提交|完成|阅读|复习|准备|报名|确认|联系|整理|写|修改|更新|查看)", text):
        return True
    return bool(re.match(
        r"^(submit|finish|complete|review|write|prepare|register|upload|"
        r"contact|update|read|build|fix)\b", low, flags=re.I))


def _load_context(svc, now: dt.datetime) -> dict:
    open_local = len(svc.plan.open_tasks())
    external = None
    calendar = {"available": False, "events_today": 0}
    try:
        from .protocol import external_tasks
        view = external_tasks.cairn_tasks(svc, status="open", limit=300)
        external = view.get("count") if view.get("available") else None
    except Exception:  # noqa: BLE001
        external = None
    cairn = getattr(svc, "cairn", None)
    if cairn is not None and callable(getattr(cairn, "today", None)):
        result = cairn.today()
        if result.get("ok"):
            calendar = {"available": True, "events_today": len(result.get("events") or []),
                        "date": result.get("date") or now.date().isoformat()}
    return {
        "open_tasks": (open_local + external) if external is not None else None,
        "local_open_tasks": open_local,
        "external_open_tasks": external,
        "calendar": calendar,
        "schedule_scope": "today-only" if calendar.get("available") else "none",
    }


def _priority(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 3
    return min(4, max(1, number))


def _age_days(value, now: dt.datetime) -> int:
    text = str(value or "").replace("Z", "+00:00")
    if not text:
        return 0
    if text.isdigit():
        stamp = int(text)
        if stamp > 10 ** 11:
            stamp = stamp / 1000.0
        created = dt.datetime.fromtimestamp(stamp, dt.timezone.utc)
        return max(0, (now.astimezone(dt.timezone.utc).date()
                       - created.date()).days)
    try:
        created = dt.datetime.fromisoformat(text)
    except ValueError:
        return 0
    if created.tzinfo is None:
        created = created.replace(tzinfo=LOCAL_TZ)
    return max(0, (now.astimezone(LOCAL_TZ).date() - created.astimezone(LOCAL_TZ).date()).days)


def _estimate_minutes(task: dict) -> int:
    contract = task.get("contract") or {}
    try:
        hours = float(contract.get("estimated_effort_hours") or 0)
        if hours > 0:
            return max(15, min(480, int(round(hours * 60))))
    except (TypeError, ValueError):
        pass
    text = str(task.get("title") or "").lower()
    if re.search(r"论文|paper|reading|阅读", text):
        return 90
    if re.search(r"写|报告|essay|report|project|项目", text):
        return 120
    if re.search(r"复习|review|练习|exercise|习题", text):
        return 60
    if re.search(r"提交|报名|upload|submit|register", text):
        return 30
    return 60


def _window_for(day: dt.date, minutes: int) -> str:
    # The OS does not have a complete future-course calendar.  A 45-minute
    # morning block is the smallest common free window in the user's routine;
    # longer tasks need multiple blocks rather than a speculative 2-hour block.
    return "09:00-09:30" if minutes <= 30 else "09:00-09:45"
