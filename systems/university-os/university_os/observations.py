"""Generic world-observation pipeline.

This is deliberately a thin layer **on top of** the existing source adapters,
evidence store, deduplication and event log:

    registered source -> adapter -> evidence -> normalized observation
                     -> relevance / candidates -> proposal or archive

It does not create a second task database and it never changes task completion
state.  ``possible_task`` and ``possible_deadline`` are inferences.  They stay
explicitly marked as such until a user confirms them.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re

from . import config
from .store import Collection, JsonlLog, LOCAL_TZ, now_iso, uid

ACTIVE = "ACTIVE"
ACKNOWLEDGED = "ACKNOWLEDGED"
ACTIONABLE = "ACTIONABLE"
SCHEDULED = "SCHEDULED"
RESOLVED = "RESOLVED"
ARCHIVED = "ARCHIVED"
EXPIRED = "EXPIRED"
DISMISSED = "DISMISSED"

LIFECYCLE = (
    ACTIVE, ACKNOWLEDGED, ACTIONABLE, SCHEDULED,
    RESOLVED, ARCHIVED, EXPIRED, DISMISSED,
)
OPEN_STATES = frozenset({ACTIVE, ACKNOWLEDGED, ACTIONABLE, SCHEDULED})
TERMINAL_STATES = frozenset({RESOLVED, ARCHIVED, EXPIRED, DISMISSED})

SYSTEM_PROPOSED = "SYSTEM_PROPOSED"
INFERRED = "INFERRED"
SOURCE_DERIVED = "SOURCE_DERIVED"
USER_CONFIRMED = "USER_CONFIRMED"
MAPPED = "MAPPED"

CALENDAR_EVENT_GRACE_HOURS = 24

_CHANGE_TYPES = {
    "file_exists": "created",
    "file_moved": "moved",
    "file_modified": "modified",
    "file_missing": "removed",
    "document_modified": "modified",
    "artifact_imported": "version_created",
    "note_created": "created",
    "commit_created": "created",
    "commit_reverted": "reversed",
    "task_checked": "status_changed",
    "task_unchecked": "status_changed",
    "task_state": "status_changed",
    "email_received": "received",
    "message_received": "received",
    "deadline_changed": "deadline_changed",
    "event_created": "created",
    "calendar_event": "schedule_changed",
    "application_accepted": "status_changed",
    "permission_denied": "access_denied",
    "source_unavailable": "source_unavailable",
    "canvas_assignment_seen": "created",
    "canvas_assignment_changed": "modified",
    "canvas_submission_changed": "status_changed",
}

_ACTION_WORDS = (
    "提交", "交作业", "报名", "完成", "阅读", "读", "复习", "准备", "参加",
    "上传", "确认", "联系", "整理", "写", "修改", "更新", "提醒",
    "submit", "finish", "complete", "read", "review", "prepare", "register",
    "upload", "send", "reply", "update",
)

_DEADLINE_WORDS = (
    "截止", "due", "deadline", "之前", "前提交", "前完成", "今晚", "今晚前",
    "明天", "后天", "本周", "周五", "周一", "周二", "周三", "周四", "周六",
    "周日", "星期",
)

_WEEKDAYS = {
    "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
}

_SAFE_DATA_KEYS = {
    "title", "subject", "course", "course_code", "channel", "device", "path",
    "repo", "sha", "branch", "message_id", "device_event_id", "event_id",
    "date", "time", "deadline", "due_at", "start", "status", "state", "mtime",
    "mtime_iso", "size", "sender", "from", "app", "calendar", "text_excerpt",
    "canonical_item_id", "external_id", "course_id", "assignment_id",
    "submit_state", "previous_state", "change_kind", "previous_fingerprint",
    "fingerprint", "from_path", "course", "url",
    "artifact_id", "version_id", "source_id", "source_run_id",
    "source_snapshot_id", "previous_snapshot_id", "previous_version_id",
    "old_artifact_id", "old_version_id", "device_alias",
    "content_hash", "transfer_status", "verification_method",
    "content_extraction_status",
    "task_candidate", "requires_confirmation",
    "events_total", "events_registered", "semester_week", "kind", "attendance",
    "previous_due_at",
}


class ObservationRunStore:
    """Append-only reconciliation ledger; observation rows stay separate."""

    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.log = JsonlLog(base / "store" / "observation_runs.jsonl")

    def append(self, record: dict) -> dict:
        return self.log.append(record)

    def tail(self, n: int = 20) -> list[dict]:
        merged: dict[str, dict] = {}
        for record in self.log.tail(10 ** 6):
            run_id = str(record.get("run_id") or "")
            if not run_id:
                continue
            if record.get("kind") == "start":
                current = merged.setdefault(run_id, {})
                current.update({k: v for k, v in record.items() if k != "kind"})
                current.setdefault("status", "RUNNING")
            elif record.get("kind") == "finish":
                current = merged.setdefault(run_id, {"run_id": run_id})
                current.update({k: v for k, v in record.items() if k != "kind"})
            else:
                current = dict(record)
                current.setdefault(
                    "status", "SUCCESS" if current.get("ok") else "FAILED")
                current.setdefault("trigger_type", "legacy_unknown")
                current.setdefault("source_id", "*")
                current.setdefault("items_seen",
                                   sum(int(row.get("pulled") or 0)
                                       for row in current.get("source_results") or []))
                current.setdefault("items_changed", int(current.get("new_count") or 0))
                current.setdefault("items_deduplicated",
                                   int(current.get("dedup_count") or 0))
                current.setdefault("candidates_created",
                                   int(current.get("candidate_count") or 0))
                current.setdefault("actions_proposed", 0)
                current.setdefault("actions_executed", 0)
                current.setdefault("actions_requiring_approval", 0)
                current.setdefault("last_success_at", "")
                current.setdefault("next_run_at", "")
                merged[run_id] = current
        rows = list(merged.values())
        rows.sort(key=lambda row: str(row.get("started_at") or ""), reverse=True)
        return rows[:max(1, int(n))]

    def annotate(self, run_id: str, **fields) -> dict:
        """Append a correction without rewriting the historical run record."""
        return self.append({"kind": "finish", "run_id": run_id, **fields})


class ObservationStore:
    def __init__(self, data_dir=None):
        base = data_dir or config.data_dir()
        self.col = Collection(base / "store" / "observations.json")

    def all(self) -> list[dict]:
        return sorted(self.col.all(), key=lambda r: str(r.get("observed_at") or ""),
                      reverse=True)

    def get(self, observation_id: str) -> dict | None:
        return self.col.get(observation_id)

    def by_dedup_key(self, key: str) -> dict | None:
        return next((r for r in self.col.all() if r.get("dedup_key") == key), None)

    def by_canonical(self, key: str) -> dict | None:
        return next((r for r in self.col.all()
                     if r.get("canonical_item_id") == key), None) if key else None

    def open(self) -> list[dict]:
        return [r for r in self.all() if r.get("status") in OPEN_STATES]

    def summary(self) -> dict:
        rows = self.col.all()
        by_status: dict[str, int] = {}
        by_source: dict[str, int] = {}
        by_change: dict[str, int] = {}
        for row in rows:
            status = str(row.get("status") or "")
            source = str(row.get("source") or "")
            change = str(row.get("change_type") or "")
            by_status[status] = by_status.get(status, 0) + 1
            by_source[source] = by_source.get(source, 0) + 1
            by_change[change] = by_change.get(change, 0) + 1
        return {
            "schema": "uos.observation_summary.v1",
            "total": len(rows),
            "open": sum(1 for r in rows if r.get("status") in OPEN_STATES),
            "needs_review": sum(1 for r in rows
                                if r.get("processing_status") == "needs_review"
                                and r.get("status") in OPEN_STATES),
            "with_possible_task": sum(1 for r in rows
                                      if r.get("status") in OPEN_STATES
                                      and r.get("possible_task")),
            "with_possible_deadline": sum(1 for r in rows
                                          if r.get("status") in OPEN_STATES
                                          and r.get("possible_deadline")),
            "by_status": by_status,
            "by_source": by_source,
            "by_change_type": by_change,
        }

    def ingest_evidence(
        self,
        evidence: dict,
        *,
        relevance_context: dict | None = None,
        _records: list[dict] | None = None,
        _canonical: dict[str, dict] | None = None,
        _dedup: dict[str, dict] | None = None,
        _persist: bool = True,
    ) -> dict:
        """Normalize one stored evidence row into one deduplicated observation."""
        evidence_id = str(evidence.get("id") or "")
        if not evidence_id:
            raise ValueError("evidence 缺少 id，不能建立可追溯观察")
        canonical = _canonical_item_id(evidence)
        dedup = "obs:" + hashlib.sha256(
            str(canonical or evidence.get("dedup_key") or evidence_id).encode("utf-8")
        ).hexdigest()[:24]
        records = self.col.all() if _records is None else _records
        canonical_index = _canonical if _canonical is not None else {
            str(row.get("canonical_item_id")): row
            for row in records if row.get("canonical_item_id")
        }
        dedup_index = _dedup if _dedup is not None else {
            str(row.get("dedup_key")): row
            for row in records if row.get("dedup_key")
        }
        existing = canonical_index.get(canonical) if canonical else None
        existing = existing or dedup_index.get(dedup)
        if existing:
            if evidence_id in (existing.get("evidence_refs") or []):
                return {
                    **existing,
                    "duplicate": True,
                    "observation_changed": False,
                    "duplicate_scope": (
                        "cross_source"
                        if str(existing.get("source") or "")
                        != str(evidence.get("source") or "")
                        else "same_source"
                    ),
                    "duplicate_source": str(existing.get("source") or ""),
                }
            before = _observation_signature(existing)
            merged = self._merge_evidence(existing, evidence, persist=_persist)
            return {
                **merged,
                "duplicate": True,
                "observation_changed": _observation_signature(merged) != before,
                "duplicate_scope": (
                    "cross_source"
                    if str(merged.get("source") or "") != str(evidence.get("source") or "")
                    else "same_source"
                ),
                "duplicate_source": str(merged.get("source") or ""),
            }

        data = _safe_data(evidence.get("data") or {})
        text = _join_unique(
            evidence.get("subject"), data.get("title"), data.get("text_excerpt")
        )
        observed = evidence.get("timestamp") or evidence.get("created_at") or now_iso()
        inference_now = _parse_datetime(observed) or dt.datetime.now(LOCAL_TZ)
        event_name = str(evidence.get("event") or "")
        calendar_event = event_name in ("calendar_event", "event_created")
        # A calendar date/time is a schedule fact, not a deadline.  Calendar
        # entries still flow through the observation layer, but do not become
        # task/deadline candidates unless the text itself says so.
        mapped_ref = str(evidence.get("related_task") or "").strip()
        mapped_project = str(evidence.get("related_project") or "").strip()
        configured_candidate = data.get("task_candidate")
        if mapped_ref and isinstance(configured_candidate, dict):
            candidate_task = {
                "title": _bounded(text or evidence.get("subject") or "", 120),
                "confidence": float(configured_candidate.get("confidence") or 0.0),
                "authority": MAPPED,
                "reason": str(configured_candidate.get("reason")
                              or "explicit path mapping; candidate only"),
                "requires_confirmation": True,
            }
        else:
            candidate_task = _mapped_candidate(mapped_ref, mapped_project) \
                or (None if calendar_event else infer_task(text))
        data_deadline = _deadline_from_data(data)
        if data_deadline:
            candidate_deadline = data_deadline
        elif calendar_event and _has_deadline_marker(text):
            candidate_deadline = infer_deadline(text, now=inference_now)
        elif calendar_event:
            candidate_deadline = None
        else:
            candidate_deadline = infer_deadline(text, now=inference_now)
        relevance = judge_relevance(
            text, source_type=evidence.get("source_type") or "",
            candidate_task=candidate_task, candidate_deadline=candidate_deadline,
            context=relevance_context or {},
        )
        if mapped_ref:
            relevance = {
                "score": max(0.85, float(relevance.get("score") or 0)),
                "label": "high",
                "reasons": list(dict.fromkeys(
                    ["explicit path/task mapping"] + list(relevance.get("reasons") or []))),
            }
        needs_review = bool(candidate_task or candidate_deadline)
        submit_state = str(data.get("submit_state") or "").lower()
        source_resolved = submit_state in ("submitted", "graded", "pending_review")
        if source_resolved:
            status = RESOLVED
        elif (calendar_event and str(data.get("kind") or "") == "day_snapshot"
              and str(data.get("events_total") or "0").isdigit()
              and int(data.get("events_total") or 0) == 0):
            # A verified empty calendar snapshot carries no pending information;
            # this is a source-semantic resolution, not a relevance veto.
            status = ARCHIVED
        elif submit_state == "unsubmitted":
            status = ACTIONABLE
        else:
            # UOS relevance is advisory. A low local score must not make the
            # observation permanently invisible before Cairn's cognitive pass.
            status = ACTIVE
        processing = ("needs_review" if needs_review else
                      ("classified" if status == ACTIVE else "suppressed"))
        if status == RESOLVED:
            processing = "resolved_by_source"
        if status == ACTIVE and not needs_review:
            processing = "advisory_pending_cairn_assessment"
        row = {
            "id": uid("obs"),
            "schema": "uos.observation.v1",
            "source": evidence.get("source") or "",
            "source_type": evidence.get("source_type") or "",
            "observed_at": observed,
            "recorded_at": evidence.get("created_at") or now_iso(),
            "source_item_id": _source_item_id(evidence),
            "canonical_item_id": canonical,
            "content_ref": f"evidence:{evidence_id}",
            "summary": _bounded(text or evidence.get("subject") or "", 280),
            "change_type": (data.get("change_kind") if data.get("change_kind")
                            else _CHANGE_TYPES.get(
                                str(evidence.get("event") or ""),
                                str(evidence.get("event") or "changed"))),
            "confidence": evidence.get("confidence") or "LOW",
            "relevance": relevance,
            "relevance_role": "advisory",
            "relevance_owner": "University OS",
            "cognitive_assessment_owner": "Cairn",
            "cairn_review_status": (
                "PENDING" if status in OPEN_STATES
                else ("RESOLVED_BY_SOURCE" if status == RESOLVED else "NOT_APPLICABLE")),
            "visibility": "CANONICAL_TO_CAIRN",
            "possible_task": candidate_task,
            "possible_deadline": candidate_deadline,
            "related_task_ref": mapped_ref,
            "artifact_ref": str(data.get("artifact_id") or ""),
            "version_ref": str(data.get("version_id") or ""),
            "source_run_ref": str(data.get("source_run_id") or ""),
            "source_snapshot_ref": str(data.get("source_snapshot_id") or ""),
            "task_candidate": data.get("task_candidate") or None,
            "action_required": status in OPEN_STATES and bool(candidate_task or candidate_deadline),
            "decision_kind": "source_status" if submit_state else "observation",
            "last_changed_at": observed,
            "evidence_refs": [evidence_id],
            "dedup_key": dedup,
            "processing_status": processing,
            "status": status,
            "status_history": [{
                "at": now_iso(), "from": "", "to": status,
                "by": "system", "reason": "initial classification",
            }],
            "first_seen_at": now_iso(),
            "last_seen_at": now_iso(),
            "seen_count": 1,
            "submit_state": submit_state,
            "previous_state": str(data.get("previous_state") or ""),
            "source_event": event_name,
            "title": str(data.get("title") or evidence.get("subject") or ""),
            "date": str(data.get("date") or ""),
            "start": str(data.get("start") or ""),
            "due_at": str(data.get("due_at") or ""),
            "events_total": data.get("events_total"),
            "events_registered": data.get("events_registered"),
            "semester_week": data.get("semester_week"),
            "event_kind": str(data.get("kind") or ""),
        }
        if _persist:
            row = self.col.put(row)
        return {**row, "duplicate": False}

    def ingest_many(self, evidence_rows: list[dict], *,
                    relevance_context: dict | None = None) -> list[dict]:
        """Normalize a batch with one collection read and at most one write."""
        records = self.col.all()
        canonical_index = {
            str(row.get("canonical_item_id")): row
            for row in records if row.get("canonical_item_id")
        }
        dedup_index = {
            str(row.get("dedup_key")): row
            for row in records if row.get("dedup_key")
        }
        changed = False
        out: list[dict] = []
        for evidence in evidence_rows:
            canonical = _canonical_item_id(evidence)
            dedup = "obs:" + hashlib.sha256(
                str(canonical or evidence.get("dedup_key")
                    or evidence.get("id") or "").encode("utf-8")
            ).hexdigest()[:24]
            existing = (canonical_index.get(canonical) if canonical else None) \
                or dedup_index.get(dedup)
            new_ref = bool(
                evidence.get("id")
                and evidence.get("id") not in (
                    (existing or {}).get("evidence_refs") or [])
            )
            result = self.ingest_evidence(
                evidence,
                relevance_context=relevance_context,
                _records=records,
                _canonical=canonical_index,
                _dedup=dedup_index,
                _persist=False,
            )
            if existing is None:
                records.append(result)
                canonical_index[canonical] = result if canonical else None
                canonical_index.pop("", None)
                dedup_index[result["dedup_key"]] = result
                changed = True
            elif new_ref:
                changed = True
            out.append(result)
        if changed:
            self.col.replace_all(records)
        return out

    def _merge_evidence(self, row: dict, evidence: dict, *, persist: bool = True) -> dict:
        """Append source evidence while preserving the canonical item's history."""
        evidence_id = str(evidence.get("id") or "")
        refs = row.setdefault("evidence_refs", [])
        if evidence_id and evidence_id not in refs:
            refs.append(evidence_id)
        data = _safe_data(evidence.get("data") or {})
        previous = str(row.get("status") or ACTIVE)
        submit_state = str(data.get("submit_state") or "").lower()
        if submit_state in ("submitted", "graded", "pending_review"):
            new_status = RESOLVED
            processing = "resolved_by_source"
            action_required = False
        elif submit_state == "unsubmitted":
            new_status = ACTIONABLE
            processing = "needs_review" if row.get("possible_task") else "classified"
            action_required = True
        else:
            new_status = previous
            processing = str(row.get("processing_status") or "classified")
            action_required = bool(row.get("action_required"))
        if new_status != previous:
            row.setdefault("status_history", []).append({
                "at": now_iso(), "from": previous, "to": new_status,
                "by": "system",
                "reason": f"source evidence changed: {submit_state or evidence.get('event')}",
            })
        observed = evidence.get("timestamp") or evidence.get("created_at") or now_iso()
        due_at_value = (
            str(data.get("due_at") or "")
            if "due_at" in data
            else str(row.get("due_at") or "")
        )
        row.update({
            "last_seen_at": now_iso(),
            "last_changed_at": observed,
            "observed_at": observed,
            "seen_count": int(row.get("seen_count") or 1) + 1,
            "change_type": (data.get("change_kind") if data.get("change_kind")
                            else _CHANGE_TYPES.get(
                                str(evidence.get("event") or ""),
                                str(evidence.get("event") or "changed"))),
            "status": new_status,
            "processing_status": processing,
            "action_required": action_required,
            "submit_state": submit_state or row.get("submit_state") or "",
            "previous_state": str(data.get("previous_state") or row.get("submit_state") or ""),
            "artifact_ref": str(data.get("artifact_id") or row.get("artifact_ref") or ""),
            "version_ref": str(data.get("version_id") or row.get("version_ref") or ""),
            "source_run_ref": str(data.get("source_run_id") or row.get("source_run_ref") or ""),
            "source_snapshot_ref": str(data.get("source_snapshot_id")
                                        or row.get("source_snapshot_ref") or ""),
            "task_candidate": data.get("task_candidate") or row.get("task_candidate"),
            "source_event": str(evidence.get("event") or row.get("source_event") or ""),
            "title": str(data.get("title") or evidence.get("subject") or row.get("title") or ""),
            "date": str(data.get("date") or row.get("date") or ""),
            "start": str(data.get("start") or row.get("start") or ""),
            "due_at": due_at_value,
            "events_total": data.get("events_total", row.get("events_total")),
            "events_registered": data.get("events_registered",
                                          row.get("events_registered")),
            "semester_week": data.get("semester_week", row.get("semester_week")),
            "event_kind": str(data.get("kind") or row.get("event_kind") or ""),
        })
        data_deadline = _deadline_from_data(data)
        if data_deadline:
            row["possible_deadline"] = data_deadline
        elif "due_at" in data or "deadline" in data:
            row["possible_deadline"] = None
        if evidence.get("related_task"):
            row["related_task_ref"] = str(evidence["related_task"])
        if data.get("title") or evidence.get("subject"):
            row["summary"] = _bounded(
                data.get("title") or data.get("path") or evidence.get("subject"), 280)
        return self.col.put(row) if persist else row

    def transition(self, observation_id: str, status: str, *, by: str = "user",
                   reason: str = "") -> dict:
        status = str(status or "").upper()
        if status not in LIFECYCLE:
            raise ValueError(f"未知观察状态：{status}（允许：{', '.join(LIFECYCLE)}）")
        row = self.col.get(observation_id)
        if not row:
            raise KeyError(observation_id)
        current = str(row.get("status") or ACTIVE)
        if current == status:
            return row
        if by != "user" and status not in (ARCHIVED, EXPIRED):
            raise PermissionError("自动流程只能归档或过期观察；其余状态需要用户操作")
        row["status"] = status
        row.setdefault("status_history", []).append({
            "at": now_iso(), "from": current, "to": status,
            "by": str(by or "system"), "reason": str(reason or ""),
        })
        row["updated_at"] = now_iso()
        return self.col.put(row)

    def expire_stale(self, *, hours: int = 168,
                     calendar_grace_hours: int = CALENDAR_EVENT_GRACE_HOURS,
                     now: dt.datetime | None = None) -> dict:
        """Expire old open observations while retaining every historical row."""
        moment = now or dt.datetime.now(dt.timezone.utc)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=dt.timezone.utc)
        cutoff_moment = moment - dt.timedelta(hours=max(1, int(hours)))
        cutoff = cutoff_moment.isoformat()
        expired = []
        records = self.col.all()
        changed = False
        for row in records:
            if row.get("status") not in OPEN_STATES:
                continue
            observed = _parse_datetime(str(row.get("observed_at") or ""))
            old_enough = bool(observed and observed <= cutoff_moment)
            calendar_expired = False
            is_calendar_event = (
                str(row.get("source_type") or "").upper() == "CALENDAR"
                and str(row.get("event_kind") or "") == "event"
            )
            if is_calendar_event:
                event_at = _calendar_event_time(row)
                if event_at is not None:
                    grace_end = event_at + dt.timedelta(
                        hours=max(0, int(calendar_grace_hours)))
                    calendar_expired = moment > grace_end
                    should_expire = calendar_expired
                else:
                    should_expire = old_enough
            else:
                should_expire = old_enough
            if not should_expire:
                continue
            deadline = (row.get("possible_deadline") or {}).get("date") or ""
            if deadline and deadline >= moment.astimezone(LOCAL_TZ).date().isoformat():
                continue
            previous = str(row.get("status") or ACTIVE)
            row["status"] = EXPIRED
            row.setdefault("status_history", []).append({
                "at": now_iso(), "from": previous, "to": EXPIRED,
                "by": "system",
                "reason": (
                    f"calendar event passed its {calendar_grace_hours}h grace period"
                    if calendar_expired
                    else f"older than {hours}h without a future deadline"
                ),
            })
            row["updated_at"] = now_iso()
            changed = True
            expired.append(row["id"])
        if changed:
            self.col.replace_all(records)
        return {"schema": "uos.observation_expire.v1", "expired": expired,
                "count": len(expired), "cutoff": cutoff}


def observe(svc, *, source_ids: list[str] | None = None, expire_hours: int = 168) -> dict:
    """Run the existing sync engine, then normalize all returned evidence rows."""
    started_at = now_iso()
    run_id = uid("obsrun")
    run_store = ObservationRunStore(getattr(svc, "data_dir", None))
    context = getattr(svc, "_workflow_context", {}) or {}
    trigger_type = str(context.get("trigger") or "manual")
    next_run_at = str(
        getattr(svc, "_observation_next_run_at", "")
        or context.get("next_run_at")
        or ""
    )
    run_store.append({
        "kind": "start",
        "schema": "uos.observe_run.v1",
        "run_id": run_id,
        "source_id": "*",
        "source_ids": list(source_ids or []),
        "trigger_type": trigger_type,
        "started_at": started_at,
        "status": "RUNNING",
        "errors": [],
    })
    registry = getattr(svc, "sources", None)
    known_records = registry.all() if registry is not None else []
    diagnostic_sources = [
        str(rec.get("id") or "")
        for rec in known_records
        if str(rec.get("source_type") or "").upper() == "AGENT"
    ] if source_ids is None else []
    selected_sources = (
        [sid for sid in source_ids if sid]
        if source_ids is not None
        else [str(rec.get("id") or "") for rec in known_records
              if str(rec.get("source_type") or "").upper() != "AGENT"]
    )
    try:
        sync = svc.sync.sync(selected_sources)
    except Exception as exc:
        failure = {
            "kind": "finish",
            "schema": "uos.observe_run.v1",
            "run_id": run_id,
            "source_id": "*",
            "source_ids": list(source_ids or []),
            "trigger_type": trigger_type,
            "started_at": started_at,
            "finished_at": now_iso(),
            "status": "FAILED",
            "ok": False,
            "errors": [f"{type(exc).__name__}: {exc}"],
            "items_seen": 0,
            "items_changed": 0,
            "items_deduplicated": 0,
            "candidates_created": 0,
            "actions_proposed": 0,
            "actions_executed": 0,
            "actions_requiring_approval": 0,
            "last_success_at": "",
            "next_run_at": next_run_at,
        }
        run_store.append(failure)
        raise
    evidence_occurrences: list[tuple[str, str]] = []
    for source in sync.get("sources") or []:
        for evidence_id in source.get("evidence_ids") or []:
            evidence_occurrences.append((str(evidence_id), str(source.get("source_id") or "")))
    evidence_ids = list(dict.fromkeys(item[0] for item in evidence_occurrences))
    global_evidence_id_replays = len(evidence_occurrences) - len(evidence_ids)
    first_occurrence_source: dict[str, str] = {}
    global_replay_by_source: dict[str, int] = {}
    seen_evidence_ids: set[str] = set()
    for evidence_id, source_id in evidence_occurrences:
        if evidence_id in seen_evidence_ids:
            global_replay_by_source[source_id] = (
                global_replay_by_source.get(source_id, 0) + 1
            )
        else:
            first_occurrence_source[evidence_id] = source_id
            seen_evidence_ids.add(evidence_id)
    store = ObservationStore(getattr(svc, "data_dir", None))
    context = _relevance_context(svc)
    created, updated, duplicates, missing = [], [], [], []
    evidence_by_id = {
        str(row.get("id")): row for row in svc.evidence.get_many(evidence_ids)
    }
    evidence_rows = [evidence_by_id[item] for item in evidence_ids
                     if item in evidence_by_id]
    missing = [item for item in evidence_ids if item not in evidence_by_id]
    ingested = store.ingest_many(evidence_rows, relevance_context=context)
    duplicate_by_source: dict[str, int] = {}
    out_id_by_evidence: dict[str, str] = {}
    for evidence, out in zip(evidence_rows, ingested):
        evidence_id = str(evidence.get("id") or "")
        out_id_by_evidence[evidence_id] = str(out.get("id") or "")
        if out.get("duplicate") and out.get("observation_changed"):
            updated.append(out["id"])
        elif out.get("duplicate"):
            duplicates.append(out["id"])
            source_key = first_occurrence_source.get(evidence_id, "")
            duplicate_by_source[source_key] = duplicate_by_source.get(source_key, 0) + 1
        else:
            created.append(out["id"])
    expiry = store.expire_stale(hours=expire_hours)
    created_rows = [store.get(x) for x in created if store.get(x)]
    updated_rows = [store.get(x) for x in updated if store.get(x)]
    changed_rows = created_rows + updated_rows
    changed_ids = set(created + updated)
    archived_new = [x for x in created_rows if x.get("status") == ARCHIVED]
    source_results = []
    for row in sync.get("sources") or []:
        source_id = str(row.get("source_id") or "")
        reg = registry.get(source_id) if registry is not None else {}
        status = str(row.get("status") or "")
        source_key = str(row.get("source_id") or "")
        source_observation_ids = {
            out_id_by_evidence[eid]
            for eid in (row.get("evidence_ids") or [])
            if eid in out_id_by_evidence
        }
        source_changed = [
            r for r in changed_rows if r.get("id") in source_observation_ids
        ]
        source_created = [
            r for r in created_rows if r.get("id") in source_observation_ids
        ]
        source_candidates = [
            r for r in source_changed if r.get("possible_task") or r.get("possible_deadline")
        ]
        run_status = _source_run_status(status)
        source_results.append({
            **row,
            "ok": status in ("ok", "empty"),
            "run_id": run_id,
            "source_id": source_key,
            "trigger_type": trigger_type,
            "started_at": sync.get("started_at") or started_at,
            "finished_at": sync.get("finished_at") or now_iso(),
            "status": run_status,
            "errors": ([] if status in ("ok", "empty")
                       else [str(row.get("detail") or status)]),
            "items_seen": int(row.get("pulled") or 0),
            "items_changed": len(source_changed),
            "items_deduplicated": int(row.get("duplicates") or 0),
            "candidates_created": len(source_candidates),
            "actions_proposed": 0,
            "actions_executed": 0,
            "actions_requiring_approval": 0,
            "last_success_at": str((reg or {}).get("last_success_at") or ""),
            "next_run_at": next_run_at,
            "error": "" if status in ("ok", "empty") else str(row.get("detail") or ""),
            "cursor": str((reg or {}).get("last_success_at") or ""),
        })
        if source_results[-1]["last_success_at"]:
            source_results[-1]["cursor"] = source_results[-1]["last_success_at"]
    errors = [f"{r.get('source_id')}: {r.get('error')}" for r in source_results
              if not r.get("ok")]
    status = _run_status(source_results)
    last_success_at = max(
        (str(row.get("last_success_at") or "") for row in source_results), default="")
    result = {
        "kind": "finish",
        "schema": "uos.observe_run.v1",
        "run_id": run_id,
        "source_id": "*",
        "source_ids": list(source_ids or []),
        "trigger_type": trigger_type,
        "started_at": started_at,
        "finished_at": now_iso(),
        "status": status,
        "ok": status in ("SUCCESS", "PARTIAL"),
        "sync": sync,
        "source_results": source_results,
        "observations_created": created,
        "observations_updated": updated,
        "observations_duplicate": duplicates,
        "new_count": len(created),
        "updated_count": len(updated),
        "dedup_count": len(duplicates),
        "candidate_count": sum(1 for row in changed_rows
                               if row.get("possible_task") or row.get("possible_deadline")),
        "items_seen": int((sync.get("totals") or {}).get("pulled") or 0),
        "items_changed": len(changed_ids),
        "items_deduplicated": len(duplicates),
        "candidates_created": sum(1 for row in changed_rows
                                  if row.get("possible_task") or row.get("possible_deadline")),
        "actions_proposed": 0,
        "actions_executed": 0,
        "actions_requiring_approval": 0,
        "last_success_at": last_success_at,
        "next_run_at": next_run_at,
        "stages": {
            "OBSERVED": int((sync.get("totals") or {}).get("pulled") or 0),
            "DEDUPLICATED": len(duplicates),
            "PROPOSED": 0,
            "WAITING_APPROVAL": 0,
            "EXECUTED": 0,
            "VERIFIED": 0,
        },
        "archived_count": len(expiry["expired"]) + len(archived_new),
        "errors": errors,
        "missing_evidence": missing,
        "expired": expiry["expired"],
        "summary": store.summary(),
        "unknowns": _sync_unknowns(sync),
        "diagnostic_sources_excluded": diagnostic_sources,
        "duplicate_attribution": {
            "observation_duplicates": len(duplicates),
            "by_source": duplicate_by_source,
            "global_replay_by_source": global_replay_by_source,
            "global_evidence_id_replays": global_evidence_id_replays,
            "fully_attributed": (
                sum(duplicate_by_source.values()) == len(duplicates)
                and sum(global_replay_by_source.values()) == global_evidence_id_replays
                and all(source and source in {
                    str(row.get("source_id") or "") for row in source_results
                } for source in duplicate_by_source)
                and all(source and source in {
                    str(row.get("source_id") or "") for row in source_results
                } for source in global_replay_by_source)
            ),
        },
    }
    run_store.append(result)
    return result


def observe_device_triggers(svc) -> dict:
    """Check configured ADB sources only when their explicitly named device is present."""
    from .device_adb import configured_adb_sources, detect_devices

    configured = configured_adb_sources(svc)
    if not configured:
        return {"schema": "uos.device_trigger.v1", "ok": False, "blocked": True,
                "reason": "没有注册 adb-starnote 来源；不会猜测设备路径",
                "connected": [], "results": []}
    detected: dict[str, list[dict]] = {}
    errors = {}
    for adb_path in sorted({row["adb"] for row in configured if row.get("adb")}):
        probe = detect_devices(adb_path)
        if probe.get("ok"):
            for row in probe.get("devices") or []:
                if row.get("state") == "device":
                    detected.setdefault(str(row.get("serial") or ""), []).append(row)
        else:
            errors[adb_path] = probe.get("reason")
    selected = []
    blocked = []
    for source in configured:
        serial = str(source.get("serial") or "")
        if serial and serial not in detected:
            blocked.append({"source": source.get("id"), "serial": serial,
                            "reason": "设备未连接或未授权"})
        elif serial:
            selected.append(str(source.get("id")))
    if not selected:
        return {"schema": "uos.device_trigger.v1", "ok": False, "blocked": True,
                "reason": "没有已连接、已授权的目标设备",
                "connected": sorted(detected), "results": blocked, "errors": errors}
    result = observe(svc, source_ids=selected)
    for source in configured:
        if str(source.get("id")) in selected:
            svc.devices.heartbeat(str(source.get("device") or f"device:{source.get('serial')}"))
    return {"schema": "uos.device_trigger.v1", "ok": bool(result.get("ok")),
            "blocked": False, "connected": sorted(detected),
            "results": blocked + [result], "observe": result, "errors": errors}


def infer_task(text: str) -> dict | None:
    """Infer a *candidate* task; never create or complete a real task."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return None
    low = clean.lower()
    hits = [w for w in _ACTION_WORDS if w.lower() in low]
    deadline = infer_deadline(clean, now=dt.datetime.now(LOCAL_TZ))
    course = _course_codes(clean)
    confidence = 0.0
    if hits:
        confidence += 0.25
    if deadline:
        confidence += 0.35
    if course:
        confidence += 0.2
    if "作业" in clean or "assignment" in low or "老师" in clean:
        confidence += 0.2
    # One imperative verb in ordinary conversation is not enough.
    if confidence < 0.45:
        return None
    return {
        "title": _bounded(clean, 120),
        "confidence": round(min(confidence, 0.9), 2),
        "authority": INFERRED,
        "reason": "action/deadline/context signals; candidate only",
    }


def infer_deadline(text: str, *, now: dt.datetime | None = None) -> dict | None:
    clean = " ".join(str(text or "").split())
    if not clean:
        return None
    moment = now or dt.datetime.now(LOCAL_TZ)
    today = moment.date()
    found = re.search(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})日?", clean)
    date_value = ""
    phrase = ""
    confidence = "LOW"
    relative = False
    if found:
        year, month, day = map(int, found.groups())
        try:
            date_value = dt.date(year, month, day).isoformat()
            phrase, confidence = found.group(0), "HIGH"
        except ValueError:
            date_value = ""
    if not date_value:
        found = re.search(r"(\d{1,2})月(\d{1,2})日", clean)
        if found:
            month, day = map(int, found.groups())
            try:
                date_value = dt.date(today.year, month, day).isoformat()
                phrase, confidence = found.group(0), "MEDIUM"
            except ValueError:
                pass
    if not date_value:
        found = re.search(r"(今天|今晚|明天|后天|本周[一二三四五六日天]|周[一二三四五六日天]"
                          r"|星期[一二三四五六日天])", clean)
        if found:
            token = found.group(1)
            phrase = token
            relative = True
            if token in ("今天", "今晚"):
                day = today
            elif token == "明天":
                day = today + dt.timedelta(days=1)
            elif token == "后天":
                day = today + dt.timedelta(days=2)
            else:
                key = token[-1]
                target = _WEEKDAYS[key]
                delta = (target - today.weekday()) % 7
                if delta == 0 and moment.hour >= 18:
                    delta = 7
                day = today + dt.timedelta(days=delta)
            date_value = day.isoformat()
            confidence = "MEDIUM"
    if not date_value:
        found = re.search(r"\b(?:mon|tue|wed|thu|fri|sat|sun)(?:day|sday|nesday|rsday|urday)?\b",
                          clean, flags=re.I)
        if found:
            names = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
            key = found.group(0).lower()[:3]
            delta = (names[key] - today.weekday()) % 7
            date_value = (today + dt.timedelta(days=delta)).isoformat()
            phrase, confidence = found.group(0), "MEDIUM"
            relative = True
    if relative and not re.search(
            r"截止|due|deadline|之前|前提交|前完成|作业|提交|完成|报名|考试|交",
            clean, flags=re.I):
        return None
    if not date_value and not any(w.lower() in clean.lower() for w in _DEADLINE_WORDS):
        return None
    clock = re.search(r"(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)(?!\d)", clean)
    time_value = ""
    if clock:
        hour, minute = map(int, clock.groups())
        time_value = f"{hour:02d}:{minute:02d}"
        phrase = (phrase + " " + clock.group(0)).strip()
        if confidence == "MEDIUM":
            confidence = "HIGH"
    return {
        "text": phrase or _bounded(clean, 80),
        "date": date_value,
        "time": time_value,
        "confidence": confidence,
        "authority": INFERRED,
        "reason": "deadline language inferred from observation; not a user commitment",
    }


def judge_relevance(text: str, *, source_type: str = "", candidate_task=None,
                    candidate_deadline=None, context=None) -> dict:
    context = context or {}
    reasons = []
    score = 0.1
    codes = _course_codes(text)
    known_codes = set(context.get("course_codes") or [])
    if codes and (not known_codes or codes.intersection(known_codes)):
        score += 0.4
        reasons.append("mentions a known course code")
    terms = [str(t) for t in context.get("terms") or [] if len(str(t)) >= 2]
    hits = [term for term in terms if term.lower() in str(text).lower()]
    if hits:
        score += min(0.25, 0.1 + 0.05 * len(hits))
        reasons.append("matches personal project/context: " + ", ".join(hits[:3]))
    if candidate_task:
        score += 0.2
        reasons.append("contains an inferred task signal")
    if candidate_deadline:
        score += 0.2
        reasons.append("contains explicit or relative deadline language")
    if not reasons:
        reasons.append("no personal or action signal")
    label = "high" if score >= 0.75 else ("medium" if score >= 0.45 else "low")
    return {"score": round(min(score, 0.98), 2), "label": label, "reasons": reasons}


def brief(svc, *, since: str = "", limit: int = 12) -> dict:
    store = ObservationStore(getattr(svc, "data_dir", None))
    rows = store.all()
    if since:
        rows = [r for r in rows if str(r.get("first_seen_at") or "") >= since]
    actionable = [r for r in rows if r.get("status") in OPEN_STATES]
    candidates = [r for r in actionable if r.get("possible_task")
                  or r.get("possible_deadline")]
    lines = ["# 世界观察摘要", ""]
    if not rows:
        lines.append("- 这一窗口没有新的规范化观察。")
    else:
        lines.append(f"- 窗口内观察 {len(rows)} 条；仍在关注面 {len(actionable)} 条；"
                     f"候选任务/截止 {len(candidates)} 条。")
        for row in candidates[:limit]:
            bits = []
            if row.get("possible_task"):
                bits.append("可能有任务")
            deadline = row.get("possible_deadline") or {}
            if deadline:
                bits.append("可能截止 " + " ".join(
                    x for x in (deadline.get("date"), deadline.get("time")) if x))
            lines.append(f"- [{row.get('source')}] {row.get('summary')}"
                         f"（{row.get('relevance', {}).get('label')}；"
                         + "；".join(bits) + "）")
    lines += ["", "这些候选仍是 **INFERRED**，不是你的承诺，也没有写回任务状态。"]
    return {"schema": "uos.observation_brief.v1", "markdown": "\n".join(lines),
            "rows": rows[:limit], "summary": store.summary()}


def render(result: dict) -> str:
    if "sync" not in result:
        return "\n".join([
            f"# 观察运行：{'完成' if result.get('ok') else '未完成'}",
            f"- 新观察 {len(result.get('observations_created') or [])}",
            f"- 重复观察 {len(result.get('observations_duplicate') or [])}",
            f"- 过期归档 {len(result.get('expired') or [])}",
        ] + ([f"- ⚠️ {u}" for u in result.get("unknowns") or []]))
    sync = result.get("sync") or {}
    return "\n".join([
        f"# 观察运行：{sync.get('overall')}",
        f"- 来源 {len(sync.get('sources') or [])}；新增观察 "
        f"{len(result.get('observations_created') or [])}；重复 "
        f"{len(result.get('observations_duplicate') or [])}；过期 "
        f"{len(result.get('expired') or [])}",
        f"- 当前开放 {result.get('summary', {}).get('open', 0)}；"
        f"待判断 {result.get('summary', {}).get('needs_review', 0)}",
    ] + [f"- ⚠️ {u}" for u in result.get("unknowns") or []])


def _source_item_id(evidence: dict) -> str:
    data = evidence.get("data") or {}
    prov = evidence.get("provenance") or {}
    for value in (
        prov.get("device_event_id"), data.get("device_event_id"), data.get("message_id"),
        data.get("external_id"), data.get("canonical_item_id"),
        data.get("sha"), data.get("event_id"), data.get("path"), data.get("id"),
        evidence.get("subject"),
    ):
        if value:
            return str(value)
    return str(evidence.get("id") or "")


def _canonical_item_id(evidence: dict) -> str:
    data = evidence.get("data") or {}
    explicit = str(data.get("canonical_item_id") or "").strip()
    if explicit:
        return explicit
    source = str(evidence.get("source") or "").lower()
    external = str(data.get("external_id") or "").strip()
    if "canvas" in source and re.fullmatch(r"\d+-\d+", external):
        return f"canvas:{external}"
    if str(evidence.get("source_type") or "").upper() == "FILESYSTEM":
        path = str(data.get("path") or evidence.get("subject") or "").strip().lower()
        if path:
            return f"filesystem:{path}"
    return ""


def _mapped_candidate(task_ref: str, project_ref: str) -> dict | None:
    if not task_ref and not project_ref:
        return None
    return {
        "title": "Explicitly mapped progress",
        "confidence": 0.95,
        "authority": MAPPED,
        "reason": "explicit scope mapping, candidate only; task completion unchanged",
        "related_task_ref": task_ref,
        "related_project_ref": project_ref,
    }


def _safe_data(data: dict) -> dict:
    out = {}
    for key, value in (data or {}).items():
        if key not in _SAFE_DATA_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = _bounded(value, 280) if isinstance(value, str) else value
        elif key == "task_candidate" and isinstance(value, dict):
            out[key] = {
                "task_ref": str(value.get("task_ref") or ""),
                "confidence": float(value.get("confidence") or 0.0),
                "authority": str(value.get("authority") or MAPPED),
                "reason": _bounded(str(value.get("reason") or ""), 280),
                "requires_confirmation": True,
            }
    return out


def _relevance_context(svc) -> dict:
    terms = []
    codes = set()
    try:
        for item in svc.plan.col("projects").all():
            terms.append(str(item.get("title") or ""))
        for item in svc.ctx.all():
            text = str(item.get("content") or "")
            if item.get("type") in ("GOAL", "CONSTRAINT", "FACT"):
                terms.append(text)
            codes.update(_course_codes(text))
        profile = getattr(svc, "cairn", None)
        if profile is not None and callable(getattr(profile, "profile", None)):
            result = profile.profile()
            if result.get("ok"):
                payload = result.get("data") or {}
                terms.extend(str(x) for x in payload.get("keywords") or [])
                codes.update(str(x) for x in payload.get("course_codes") or []
                             if _course_codes(str(x)))
    except Exception:  # noqa: BLE001
        pass
    clean_terms = []
    for term in terms:
        text = " ".join(term.split())
        if 2 <= len(text) <= 40:
            clean_terms.append(text)
    return {"terms": list(dict.fromkeys(clean_terms))[:30],
            "course_codes": sorted(codes)}


def _sync_unknowns(sync: dict) -> list[str]:
    unknown = []
    for row in sync.get("sources") or []:
        if row.get("status") in ("unavailable", "denied", "offline", "error"):
            unknown.append(f"{row.get('source_id')}: {row.get('detail')}")
    return unknown


def _source_run_status(status: str) -> str:
    value = str(status or "").lower()
    if value in ("ok", "empty"):
        return "SUCCESS"
    if value in ("unavailable", "denied", "offline"):
        return "BLOCKED"
    if value in ("partial",):
        return "PARTIAL"
    return "FAILED"


def _run_status(source_rows: list[dict]) -> str:
    if not source_rows:
        return "SUCCESS"
    statuses = [str(row.get("status") or "") for row in source_rows]
    if all(status == "SUCCESS" for status in statuses):
        return "SUCCESS"
    if any(status in ("SUCCESS", "PARTIAL") for status in statuses):
        return "PARTIAL"
    if all(status == "BLOCKED" for status in statuses):
        return "BLOCKED"
    return "FAILED"


def _has_deadline_marker(text: str) -> bool:
    return bool(re.search(
        r"截止|due|deadline|作业|提交|考试|报名截止|之前完成|前提交",
        str(text or ""), flags=re.I))


def _observation_signature(row: dict) -> tuple:
    deadline = row.get("possible_deadline") or {}
    return (
        str(row.get("status") or ""),
        str(row.get("processing_status") or ""),
        bool(row.get("action_required")),
        str(row.get("submit_state") or ""),
        str(row.get("change_type") or ""),
        str(row.get("title") or ""),
        str(row.get("due_at") or ""),
        str(deadline.get("date") or ""),
        str(deadline.get("time") or ""),
    )


def _deadline_from_data(data: dict) -> dict | None:
    """Preserve a source-supplied due timestamp as a non-commitment candidate."""
    raw = str(data.get("due_at") or data.get("deadline") or "").strip()
    if not raw:
        return None
    parsed = _parse_datetime(raw)
    if parsed is None:
        try:
            day = dt.date.fromisoformat(raw[:10])
        except ValueError:
            return None
        return {
            "text": raw,
            "date": day.isoformat(),
            "time": "",
            "confidence": "HIGH",
            "authority": SOURCE_DERIVED,
            "reason": "due date supplied by the registered source; not a user commitment",
        }
    local = parsed.astimezone(LOCAL_TZ)
    return {
        "text": raw,
        "date": local.date().isoformat(),
        "time": local.strftime("%H:%M"),
        "confidence": "HIGH",
        "authority": SOURCE_DERIVED,
        "reason": "due timestamp supplied by the registered source; not a user commitment",
    }


def _calendar_event_time(row: dict) -> dt.datetime | None:
    raw = str(row.get("start") or "").strip()
    observed_day = str(row.get("observed_at") or "")
    date_text = ""
    if raw:
        parsed = _parse_datetime(raw)
        if parsed is not None:
            return parsed.astimezone(dt.timezone.utc)
        match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", raw)
        if match:
            date_text = observed_day[:10]
            try:
                day = dt.date.fromisoformat(date_text)
                return dt.datetime.combine(
                    day,
                    dt.time(int(match.group(1)), int(match.group(2))),
                    tzinfo=LOCAL_TZ,
                ).astimezone(dt.timezone.utc)
            except ValueError:
                return None
    date_text = str(row.get("date") or observed_day[:10])
    try:
        day = dt.date.fromisoformat(date_text[:10])
    except (TypeError, ValueError):
        return None
    return dt.datetime.combine(
        day, dt.time(23, 59), tzinfo=LOCAL_TZ
    ).astimezone(dt.timezone.utc)


def _parse_datetime(value: str) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LOCAL_TZ)
    return parsed


def _join_unique(*values) -> str:
    parts = []
    for value in values:
        text = " ".join(str(value or "").split())
        if text and text not in parts:
            parts.append(text)
    return " ".join(parts)


def _course_codes(text: str) -> set[str]:
    return {m.group(0).upper() for m in
            re.finditer(r"(?<![A-Z0-9])[A-Z]{2,8}\d{3,5}[A-Z]?(?![A-Z0-9])",
                        str(text or ""), flags=re.I)}


def _bounded(value, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"
