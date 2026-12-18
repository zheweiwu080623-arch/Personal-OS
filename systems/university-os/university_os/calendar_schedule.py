"""University OS Calendar/Schedule owner for internal Task 2 events.

The service extends the existing schedule-loop SQLite file with calendar-owned
tables. Relay and Transaction code must use this typed API; raw SQL access is
not part of the owner contract.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
from datetime import datetime, timezone

from .store import now_iso, uid
from .task2_contracts import (
    IdempotencyConflict,
    RevisionConflict,
    Task2Error,
    deterministic_id,
    owner_command_fingerprint,
    require_owner_command,
)


OWNER = "uos.calendar"
CALENDAR_EVENT_SCHEMA = "uos.calendar.event.v1"
EXTERNAL_KINDS = {"calendar_event", "examination"}
STATUSES = {"SCHEDULED", "ACTIVE", "CANCELLED", "NO_DEADLINE", "COMPLETED"}


def _parse_time(value: str | None):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


class CalendarScheduleOwner:
    def __init__(self, data_dir):
        self.data_dir = pathlib.Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "schedule_loop.sqlite3"
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        with self.conn:
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS task2_calendar_events (
                  event_id TEXT PRIMARY KEY,
                  schema TEXT NOT NULL,
                  kind TEXT NOT NULL,
                  title TEXT NOT NULL,
                  start_at TEXT,
                  end_at TEXT,
                  status TEXT NOT NULL,
                  is_locked INTEGER NOT NULL DEFAULT 0,
                  read_only INTEGER NOT NULL DEFAULT 0,
                  source_system TEXT,
                  external_id TEXT,
                  learning_exam_id TEXT,
                  projection_of TEXT,
                  projection_source_revision INTEGER,
                  revision INTEGER NOT NULL,
                  metadata_json TEXT NOT NULL DEFAULT '{}',
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_task2_calendar_external
                  ON task2_calendar_events(source_system, external_id, kind)
                  WHERE source_system IS NOT NULL AND external_id IS NOT NULL;
                CREATE UNIQUE INDEX IF NOT EXISTS idx_task2_calendar_projection
                  ON task2_calendar_events(projection_of)
                  WHERE projection_of IS NOT NULL;
                CREATE TABLE IF NOT EXISTS task2_calendar_commands (
                  idempotency_key TEXT PRIMARY KEY,
                  command_hash TEXT NOT NULL,
                  result_json TEXT NOT NULL,
                  recorded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS task2_calendar_history (
                  history_id TEXT PRIMARY KEY,
                  event_id TEXT NOT NULL,
                  command_id TEXT,
                  action TEXT NOT NULL,
                  before_json TEXT,
                  after_json TEXT NOT NULL,
                  recorded_at TEXT NOT NULL
                );
                """
            )

    @staticmethod
    def _row(row) -> dict | None:
        if row is None:
            return None
        return {
            "schema": row["schema"],
            "event_id": row["event_id"],
            "kind": row["kind"],
            "title": row["title"],
            "start_at": row["start_at"],
            "end_at": row["end_at"],
            "status": row["status"],
            "is_locked": bool(row["is_locked"]),
            "read_only": bool(row["read_only"]),
            "source_system": row["source_system"],
            "external_id": row["external_id"],
            "learning_exam_id": row["learning_exam_id"],
            "projection_of": row["projection_of"],
            "projection_source_revision": row["projection_source_revision"],
            "revision": int(row["revision"]),
            "metadata": json.loads(row["metadata_json"] or "{}"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_event(self, event_id: str) -> dict | None:
        return self._row(
            self.conn.execute(
                "SELECT * FROM task2_calendar_events WHERE event_id=?", (event_id,)
            ).fetchone()
        )

    def find_external_event(self, source_system: str, external_id: str, kind: str = "examination") -> dict | None:
        return self._row(
            self.conn.execute(
                "SELECT * FROM task2_calendar_events "
                "WHERE source_system=? AND external_id=? AND kind=?",
                (source_system, external_id, kind),
            ).fetchone()
        )

    def list_events(self, *, include_cancelled: bool = True) -> list[dict]:
        sql = "SELECT * FROM task2_calendar_events"
        if not include_cancelled:
            sql += " WHERE status <> 'CANCELLED'"
        sql += " ORDER BY COALESCE(start_at,''), event_id"
        return [self._row(row) for row in self.conn.execute(sql).fetchall()]

    def find_conflicts(self, start_at: str, end_at: str | None, *, exclude_event_id: str = "") -> list[dict]:
        if not start_at:
            return []
        conflicts = []
        start_dt = _parse_time(start_at)
        end_dt = _parse_time(end_at) or start_dt
        if start_dt is None:
            return []
        for row in self.list_events(include_cancelled=False):
            if row["event_id"] == exclude_event_id:
                continue
            if row["kind"] == "assignment_deadline":
                continue
            if not (row["is_locked"] or row["kind"] == "examination"):
                continue
            other_start = _parse_time(row.get("start_at"))
            if other_start is None:
                continue
            other_end = _parse_time(row.get("end_at")) or other_start
            if start_dt < other_end and other_start < end_dt:
                conflicts.append(row)
        return conflicts

    def _replay(self, key: str, fingerprint: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM task2_calendar_commands WHERE idempotency_key=?", (key,)
        ).fetchone()
        if row is None:
            return None
        if row["command_hash"] != fingerprint:
            raise IdempotencyConflict(
                f"idempotency key already used with a different command: {key}"
            )
        result = json.loads(row["result_json"])
        result["idempotent"] = True
        return result

    def _record_history(
        self, event: dict, command: dict, action: str, before: dict | None
    ) -> None:
        self.conn.execute(
            "INSERT INTO task2_calendar_history "
            "(history_id,event_id,command_id,action,before_json,after_json,recorded_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                uid("calhist"),
                event["event_id"],
                command.get("command_id"),
                action,
                json.dumps(before, ensure_ascii=False) if before is not None else None,
                json.dumps(event, ensure_ascii=False),
                now_iso(),
            ),
        )

    def _save_result(self, key: str, fingerprint: str, result: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO task2_calendar_commands "
            "(idempotency_key,command_hash,result_json,recorded_at) VALUES (?,?,?,?)",
            (
                key,
                fingerprint,
                json.dumps(result, ensure_ascii=False),
                now_iso(),
            ),
        )

    def apply_command(self, command: dict) -> dict:
        key, action, expected = require_owner_command(command, OWNER)
        fingerprint = owner_command_fingerprint(command)
        replay = self._replay(key, fingerprint)
        if replay is not None:
            return replay
        if action not in {
            "upsert_external_event",
            "cancel_external_event",
            "sync_assignment_deadline_projection",
        }:
            raise Task2Error(f"unsupported Calendar action: {action}", code="UNSUPPORTED_ACTION")
        payload = dict(command.get("payload") or {})
        target = dict(command.get("target_ref") or {})
        with self.conn:
            if action == "upsert_external_event":
                result = self._upsert_external(command, payload, target, expected)
            elif action == "cancel_external_event":
                result = self._cancel_external(command, payload, target, expected)
            else:
                result = self._sync_assignment_projection(command, payload, target, expected)
            result.update({
                "ok": True,
                "schema": "personal-os.owner-command-result.v1",
                "owner": OWNER,
                "command_id": command["command_id"],
                "action": action,
                "idempotency_key": key,
                "idempotent": False,
            })
            self._save_result(key, fingerprint, result)
        return result

    def _upsert_external(
        self, command: dict, payload: dict, target: dict, expected: int
    ) -> dict:
        kind = str(payload.get("kind") or "calendar_event").strip()
        if kind not in EXTERNAL_KINDS:
            raise Task2Error(
                "external Calendar command only accepts calendar_event or examination",
                code="INVALID_EVENT_KIND",
            )
        source_system = str(payload.get("source_system") or "").strip()
        external_id = str(payload.get("external_id") or "").strip()
        title = str(payload.get("title") or "").strip()
        start_at = payload.get("start_at")
        if not source_system or not external_id or not title or not start_at:
            raise Task2Error(
                "source_system, external_id, title and start_at are required",
                code="MISSING_REQUIRED_FIELD",
            )
        existing = self.find_external_event(source_system, external_id, kind)
        requested_id = str(target.get("id") or "").strip()
        if existing and requested_id and requested_id != existing["event_id"]:
            raise Task2Error(
                "explicit external identity conflicts with the requested Calendar event",
                code="MAPPING_CONFLICT",
            )
        if existing is None and requested_id:
            existing = self.get_event(requested_id)
            if existing is not None and (
                existing.get("source_system") != source_system
                or existing.get("external_id") != external_id
                or existing.get("kind") != kind
            ):
                raise Task2Error(
                    "target event already belongs to a different external identity",
                    code="MAPPING_CONFLICT",
                )
        status = str(payload.get("status") or "SCHEDULED").upper()
        if status not in STATUSES:
            raise Task2Error("invalid Calendar event status", code="INVALID_STATUS")
        timestamp = now_iso()
        before = None
        if existing is None:
            if expected != 0:
                raise RevisionConflict("create requires expected_revision=0")
            event_id = requested_id or deterministic_id(
                "cal", {"source_system": source_system, "external_id": external_id, "kind": kind}
            )
            row = {
                "schema": CALENDAR_EVENT_SCHEMA,
                "event_id": event_id,
                "kind": kind,
                "title": title[:240],
                "start_at": start_at,
                "end_at": payload.get("end_at"),
                "status": status,
                "is_locked": bool(payload.get("is_locked", kind == "examination")),
                "read_only": False,
                "source_system": source_system,
                "external_id": external_id,
                "learning_exam_id": payload.get("learning_exam_id"),
                "projection_of": None,
                "projection_source_revision": None,
                "revision": 1,
                "metadata": dict(payload.get("metadata") or {}),
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            self._insert(row)
            classification = "create"
        else:
            if existing["revision"] != expected:
                raise RevisionConflict(
                    f"calendar revision mismatch: expected {expected}, current {existing['revision']}"
                )
            before = existing
            row = dict(existing)
            row.update({
                "title": title[:240],
                "start_at": start_at,
                "end_at": payload.get("end_at"),
                "status": status,
                "is_locked": bool(payload.get("is_locked", existing["is_locked"])),
                "learning_exam_id": payload.get("learning_exam_id", existing.get("learning_exam_id")),
                "metadata": dict(payload.get("metadata") or existing.get("metadata") or {}),
                "revision": existing["revision"] + 1,
                "updated_at": timestamp,
            })
            self._update(row)
            classification = "update"
        saved = self.get_event(row["event_id"])
        self._record_history(saved, command, "upsert_external_event", before)
        return {
            "target_ref": {"kind": "calendar_event", "id": saved["event_id"]},
            "before": before,
            "after": saved,
            "applied_revision": saved["revision"],
            "classification": classification,
        }

    def _cancel_external(
        self, command: dict, payload: dict, target: dict, expected: int
    ) -> dict:
        event_id = str(target.get("id") or "").strip()
        if not event_id:
            raise Task2Error("cancel requires target event_id", code="INVALID_TARGET")
        existing = self.get_event(event_id)
        if existing is None:
            raise RevisionConflict(f"calendar event does not exist: {event_id}")
        if existing.get("read_only"):
            raise Task2Error(
                "assignment deadline projection is derived and read-only",
                code="READ_ONLY_PROJECTION",
            )
        if existing["revision"] != expected:
            raise RevisionConflict(
                f"calendar revision mismatch: expected {expected}, current {existing['revision']}"
            )
        before = existing
        if existing["status"] == "CANCELLED":
            saved = existing
        else:
            saved = dict(existing)
            saved["status"] = "CANCELLED"
            saved["revision"] += 1
            saved["updated_at"] = now_iso()
            self._update(saved)
            saved = self.get_event(event_id)
        self._record_history(saved, command, "cancel_external_event", before)
        return {
            "target_ref": {"kind": "calendar_event", "id": event_id},
            "before": before,
            "after": saved,
            "applied_revision": saved["revision"],
            "classification": "cancel",
        }

    def _sync_assignment_projection(
        self, command: dict, payload: dict, target: dict, expected: int
    ) -> dict:
        assignment_id = str(payload.get("assignment_id") or "").strip()
        if not assignment_id:
            raise Task2Error("assignment_id is required", code="MISSING_ASSIGNMENT_ID")
        source_revision = payload.get("assignment_revision")
        if not isinstance(source_revision, int) or source_revision < 1:
            raise RevisionConflict("assignment_revision must be a positive integer")
        projection_of = f"learning_assignment:{assignment_id}"
        existing = self._row(
            self.conn.execute(
                "SELECT * FROM task2_calendar_events WHERE projection_of=?", (projection_of,)
            ).fetchone()
        )
        event_id = deterministic_id("caldeadline", {"projection_of": projection_of})
        due_at = payload.get("due_at")
        assignment_status = str(payload.get("assignment_status") or "OPEN").upper()
        status = "CANCELLED" if assignment_status == "CANCELLED" else (
            "ACTIVE" if due_at else "NO_DEADLINE"
        )
        title = f"{str(payload.get('title') or 'Assignment')[:220]} · Deadline"
        timestamp = now_iso()
        before = existing
        if existing is None:
            if expected != 0:
                raise RevisionConflict("projection create requires expected_revision=0")
            row = {
                "schema": CALENDAR_EVENT_SCHEMA,
                "event_id": event_id,
                "kind": "assignment_deadline",
                "title": title,
                "start_at": due_at,
                "end_at": None,
                "status": status,
                "is_locked": False,
                "read_only": True,
                "source_system": "uos.learning",
                "external_id": assignment_id,
                "learning_exam_id": None,
                "projection_of": projection_of,
                "projection_source_revision": source_revision,
                "revision": 1,
                "metadata": {
                    "derived": True,
                    "editable_time": False,
                    "deadline_owner": "uos.learning",
                    "assignment_id": assignment_id,
                },
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            self._insert(row)
            classification = "create"
        else:
            if existing["revision"] != expected:
                raise RevisionConflict(
                    f"projection revision mismatch: expected {expected}, current {existing['revision']}"
                )
            row = dict(existing)
            same = (
                row["start_at"] == due_at
                and row["status"] == status
                and row["projection_source_revision"] == source_revision
                and row["title"] == title
            )
            if same:
                classification = "no-op"
            else:
                row.update({
                    "title": title,
                    "start_at": due_at,
                    "status": status,
                    "projection_source_revision": source_revision,
                    "revision": existing["revision"] + 1,
                    "updated_at": timestamp,
                })
                self._update(row)
                classification = "update"
        saved = self.get_event(row["event_id"])
        self._record_history(saved, command, "sync_assignment_deadline_projection", before)
        return {
            "target_ref": {"kind": "calendar_event", "id": saved["event_id"]},
            "before": before,
            "after": saved,
            "applied_revision": saved["revision"],
            "classification": classification,
        }

    def _insert(self, row: dict) -> None:
        self.conn.execute(
            """
            INSERT INTO task2_calendar_events
            (event_id,schema,kind,title,start_at,end_at,status,is_locked,read_only,
             source_system,external_id,learning_exam_id,projection_of,
             projection_source_revision,revision,metadata_json,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                row["event_id"], row["schema"], row["kind"], row["title"], row["start_at"],
                row["end_at"], row["status"], int(row["is_locked"]), int(row["read_only"]),
                row["source_system"], row["external_id"], row["learning_exam_id"],
                row["projection_of"], row["projection_source_revision"], row["revision"],
                json.dumps(row.get("metadata") or {}, ensure_ascii=False),
                row["created_at"], row["updated_at"],
            ),
        )

    def _update(self, row: dict) -> None:
        self.conn.execute(
            """
            UPDATE task2_calendar_events SET
              title=?,start_at=?,end_at=?,status=?,is_locked=?,learning_exam_id=?,
              projection_source_revision=?,revision=?,metadata_json=?,updated_at=?
            WHERE event_id=?
            """,
            (
                row["title"], row["start_at"], row["end_at"], row["status"],
                int(row["is_locked"]), row.get("learning_exam_id"),
                row.get("projection_source_revision"), row["revision"],
                json.dumps(row.get("metadata") or {}, ensure_ascii=False),
                row["updated_at"], row["event_id"],
            ),
        )
