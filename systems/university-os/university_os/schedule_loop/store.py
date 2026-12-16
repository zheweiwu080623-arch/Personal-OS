"""SQLite + JSON checkpoint ledger for the Mini Collaboration Loop.

Every schedule-changing proposal must carry base_revision; apply is
compare-and-swap so two agents cannot silently overwrite each other.
Every state-changing operation appends a LedgerEvent.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
from typing import Any

from . import models
from . import validator as validator_mod


class RevisionConflict(RuntimeError):
    pass


class InvalidTransition(RuntimeError):
    pass


class ScheduleLoopStore:
    def __init__(
        self,
        data_dir: str | pathlib.Path,
        *,
        uid_factory=None,
        now=None,
    ):
        self.data_dir = pathlib.Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._uid = uid_factory or models.uid
        self._now = now or models.utc_now_iso
        self._db = self.data_dir / "schedule_loop.sqlite3"
        self._conn = sqlite3.connect(str(self._db), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS blocks (
                    block_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS research_records (
                    record_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS changesets (
                    changeset_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    snapshot_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    full_state_sha256 TEXT NOT NULL,
                    taken_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    ts TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    refs_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    prev_event_id TEXT
                );
                """
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('ledger_revision', '0')"
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('last_event_id', '')"
            )

    def close(self) -> None:
        self._conn.close()

    # ---- helpers -----------------------------------------------------
    def revision(self) -> int:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key='ledger_revision'"
        ).fetchone()
        return int(row["value"])

    def get_meta(self, key: str) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key=?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def _bump_revision(self, cursor: sqlite3.Cursor, *, by: int = 1) -> int:
        next_revision = self.revision() + by
        cursor.execute(
            "UPDATE meta SET value=? WHERE key='ledger_revision'",
            (str(next_revision),),
        )
        return next_revision

    def append_event(
        self,
        kind: str,
        actor: str,
        *,
        refs: dict | None = None,
        payload: dict | None = None,
    ) -> dict:
        event = models.LedgerEvent(
            event_id=self._uid("evt"),
            ts=self._now(),
            kind=kind,
            actor=actor,
            refs=refs or {},
            payload=payload or {},
        )
        with self._conn:
            row = self._conn.execute(
                "SELECT value FROM meta WHERE key='last_event_id'"
            ).fetchone()
            prev = row["value"] or None
            self._conn.execute(
                "INSERT INTO events(event_id, ts, kind, actor, refs_json, payload_json, prev_event_id) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    event.event_id,
                    event.ts,
                    event.kind,
                    event.actor,
                    json.dumps(event.refs, ensure_ascii=False),
                    json.dumps(event.payload, ensure_ascii=False),
                    prev,
                ),
            )
            self._conn.execute(
                "UPDATE meta SET value=? WHERE key='last_event_id'",
                (event.event_id,),
            )
        return event.to_dict()

    def list_events(self, limit: int = 100) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM events ORDER BY seq DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            {
                "event_id": r["event_id"],
                "ts": r["ts"],
                "kind": r["kind"],
                "actor": r["actor"],
                "refs": json.loads(r["refs_json"]),
                "payload": json.loads(r["payload_json"]),
                "prev_event_id": r["prev_event_id"],
            }
            for r in rows
        ]

    # ---- tasks -------------------------------------------------------
    def create_task(self, task: dict) -> dict:
        if task.get("schema") == "personal-os.task.v1":
            from . import validator as validator_mod

            validation = validator_mod.validate_new_task(task, self.list_tasks())
            if not validation["ok"]:
                kinds = ", ".join(item.get("kind", "invalid") for item in validation["errors"])
                raise ValueError(f"task validation failed: {kinds}")
        record = models.Task.from_dict(task)
        with self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO tasks(task_id, payload, updated_at) VALUES(?,?,?)",
                (record.task_id, json.dumps(record.to_dict(), ensure_ascii=False), record.updated_at),
            )
        self.append_event(
            "task_created",
            actor=record.proposed_by,
            refs={"task_id": record.task_id},
            payload={"title": record.title},
        )
        return record.to_dict()

    def get_task(self, task_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT payload FROM tasks WHERE task_id=?", (task_id,)
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    def update_task(self, task_id: str, patch: dict) -> dict:
        record = self.get_task(task_id)
        if not record:
            raise KeyError(f"unknown task: {task_id}")
        record.update(patch)
        record["updated_at"] = self._now()
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO tasks(task_id, payload, updated_at) VALUES(?,?,?)",
                (record["task_id"], json.dumps(record, ensure_ascii=False), record["updated_at"]),
            )
        return record

    def apply_task_command(
        self,
        task_id: str,
        command: str,
        *,
        expected_revision: int,
        command_id: str = "",
        actor: str = "user",
        note: str = "",
    ) -> dict:
        """Apply an explicit TaskStatus command with CAS, checkpoint and audit."""
        record = self.get_task(task_id)
        if not record:
            raise KeyError(f"unknown task: {task_id}")
        metadata = dict(record.get("metadata") or {})
        applied_commands = list(metadata.get("applied_commands") or [])
        if command_id and command_id in applied_commands:
            return {
                "ok": True,
                "idempotent": True,
                "revision": self.revision(),
                "task": record,
            }
        if int(expected_revision) != self.revision():
            raise RevisionConflict(
                f"stale task command {command_id or command}: "
                f"expected_revision={expected_revision} != current_revision={self.revision()}"
            )
        validation = validator_mod.validate_task_command(record, command)
        if not validation["ok"]:
            raise InvalidTransition(
                f"invalid task command {command}: {validation['from']} -> {validation['to']}"
            )
        snapshot = self.checkpoint(
            f"task command {command} for {task_id}",
            actor=actor,
        )
        execution = {
            "start": "InProgress",
            "block": "Blocked",
            "unblock": "Pending",
            "request_review": "Completed",
            "complete": "Completed",
        }.get(command, record.get("execution_status", "Pending"))
        record["task_status"] = validation["to"]
        record["execution_status"] = execution
        if command == "cancel":
            record["cancelled_at"] = self._now()
        metadata.update({
            "last_command_id": command_id or None,
            "last_command": command,
            "last_command_note": str(note or "")[:2000],
            "last_command_by": actor,
            "applied_commands": list(dict.fromkeys(applied_commands + [command_id]))[-50:]
            if command_id else applied_commands[-50:],
        })
        record["metadata"] = metadata
        record["updated_at"] = self._now()
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO tasks(task_id, payload, updated_at) VALUES(?,?,?)",
                (
                    record["task_id"],
                    json.dumps(record, ensure_ascii=False),
                    record["updated_at"],
                ),
            )
            next_revision = self._bump_revision(self._conn)
        refs = {"task_id": task_id}
        if command_id:
            refs["command_id"] = command_id
        self.append_event(
            "task_status_changed",
            actor=actor,
            refs=refs,
            payload={
                "command": command,
                "from": validation["from"],
                "to": validation["to"],
                "note": str(note or "")[:500],
                "snapshot_id": snapshot["snapshot_id"],
            },
        )
        return {
            "ok": True,
            "idempotent": False,
            "revision": next_revision,
            "snapshot_id": snapshot["snapshot_id"],
            "task": record,
        }

    def list_tasks(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT payload FROM tasks ORDER BY updated_at ASC"
        ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    # ---- blocks ------------------------------------------------------
    def put_block(self, block: dict) -> dict:
        record = models.ScheduleBlock.from_dict(block)
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO blocks(block_id, payload, updated_at) VALUES(?,?,?)",
                (record.block_id, json.dumps(record.to_dict(), ensure_ascii=False), self._now()),
            )
        return record.to_dict()

    def list_blocks(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT payload FROM blocks ORDER BY json_extract(payload,'$.start_time') ASC"
        ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def get_block(self, block_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT payload FROM blocks WHERE block_id=?", (block_id,)
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    # ---- research records (ledger-owned, synced to UOS after approval) --
    def put_research_record(self, kind: str, record: dict) -> dict:
        kind = str(kind or "").strip().lower()
        if kind not in {"decision", "memo"}:
            raise ValueError(f"invalid research record kind: {kind}")
        record_id = str(
            record.get("decision_id" if kind == "decision" else "memo_id")
            or record.get("record_id")
            or ""
        ).strip()
        if not record_id:
            raise ValueError("research record id is required")
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO research_records"
                "(record_id, kind, project_id, payload, updated_at) VALUES(?,?,?,?,?)",
                (
                    record_id,
                    kind,
                    str(record.get("project_id") or ""),
                    json.dumps(record, ensure_ascii=False),
                    self._now(),
                ),
            )
        return record

    def delete_research_record(self, kind: str, record_id: str) -> None:
        with self._conn:
            self._conn.execute(
                "DELETE FROM research_records WHERE kind=? AND record_id=?",
                (str(kind), str(record_id)),
            )

    def list_research_records(self, kind: str = "") -> list[dict]:
        if kind:
            rows = self._conn.execute(
                "SELECT payload FROM research_records WHERE kind=? ORDER BY updated_at ASC",
                (str(kind),),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT payload FROM research_records ORDER BY updated_at ASC"
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    # ---- checkpoint / rollback --------------------------------------
    def _full_state(self) -> dict:
        research_rows = self._conn.execute(
            "SELECT record_id, kind, project_id, payload FROM research_records ORDER BY record_id ASC"
        ).fetchall()
        return {
            "revision": self.revision(),
            "tasks": self.list_tasks(),
            "blocks": self.list_blocks(),
            "research_records": [
                {
                    "record_id": row["record_id"],
                    "kind": row["kind"],
                    "project_id": row["project_id"],
                    "payload": json.loads(row["payload"]),
                }
                for row in research_rows
            ],
        }

    def checkpoint(self, reason: str, *, actor: str = "system") -> dict:
        snapshot = models.Checkpoint.build(
            full_state=self._full_state(),
            reason=reason,
            revision=self.revision(),
            created_by=actor,
        )
        with self._conn:
            self._conn.execute(
                "INSERT INTO checkpoints(snapshot_id, payload, full_state_sha256, taken_at) "
                "VALUES(?,?,?,?)",
                (
                    snapshot.snapshot_id,
                    json.dumps(snapshot.to_dict(), ensure_ascii=False),
                    snapshot.full_state_sha256,
                    snapshot.taken_at,
                ),
            )
        self.append_event(
            "checkpoint_taken",
            actor=actor,
            refs={"snapshot_id": snapshot.snapshot_id},
            payload={"reason": reason, "full_state_sha256": snapshot.full_state_sha256},
        )
        return snapshot.to_dict()

    def rollback(self, snapshot_id: str, *, actor: str = "human") -> dict:
        row = self._conn.execute(
            "SELECT payload FROM checkpoints WHERE snapshot_id=?", (snapshot_id,)
        ).fetchone()
        if not row:
            raise KeyError(f"unknown snapshot: {snapshot_id}")
        snapshot = json.loads(row["payload"])
        state = snapshot["full_state"]
        with self._conn:
            self._conn.execute("DELETE FROM tasks")
            self._conn.execute("DELETE FROM blocks")
            self._conn.execute("DELETE FROM research_records")
            for task in state["tasks"]:
                self._conn.execute(
                    "INSERT INTO tasks(task_id, payload, updated_at) VALUES(?,?,?)",
                    (
                        task["task_id"],
                        json.dumps(task, ensure_ascii=False),
                        task.get("updated_at", self._now()),
                    ),
                )
            for block in state["blocks"]:
                self._conn.execute(
                    "INSERT INTO blocks(block_id, payload, updated_at) VALUES(?,?,?)",
                    (
                        block["block_id"],
                        json.dumps(block, ensure_ascii=False),
                        self._now(),
                    ),
                )
            for item in state.get("research_records", []):
                self._conn.execute(
                    "INSERT INTO research_records"
                    "(record_id, kind, project_id, payload, updated_at) VALUES(?,?,?,?,?)",
                    (
                        item["record_id"],
                        item["kind"],
                        item.get("project_id", ""),
                        json.dumps(item["payload"], ensure_ascii=False),
                        self._now(),
                    ),
                )
            self._conn.execute(
                "UPDATE meta SET value=? WHERE key='ledger_revision'",
                (str(state["revision"]),),
            )
        self.append_event(
            "rolled_back",
            actor=actor,
            refs={"snapshot_id": snapshot_id},
            payload={"revision": state["revision"]},
        )
        return {"snapshot_id": snapshot_id, "revision": state["revision"]}

    def list_checkpoints(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT payload FROM checkpoints ORDER BY taken_at ASC"
        ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    # ---- changesets --------------------------------------------------
    def propose_changeset(self, changeset: dict, *, actor: str = "planner-agent") -> dict:
        record = models.ChangeSet.from_dict(changeset)
        with self._conn:
            current = self.revision()
            if record.base_revision != current:
                raise RevisionConflict(
                    f"base_revision {record.base_revision} != ledger revision {current}"
                )
            self._conn.execute(
                "INSERT INTO changesets(changeset_id, payload) VALUES(?,?)",
                (record.changeset_id, json.dumps(record.to_dict(), ensure_ascii=False)),
            )
        self.append_event(
            "changeset_proposed",
            actor=actor,
            refs={"changeset_id": record.changeset_id},
            payload={"base_revision": record.base_revision, "risk_level": record.risk_level},
        )
        return record.to_dict()

    def get_changeset(self, changeset_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT payload FROM changesets WHERE changeset_id=?", (changeset_id,)
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    def list_changesets(self, status: str | None = None) -> list[dict]:
        rows = self._conn.execute(
            "SELECT payload FROM changesets ORDER BY json_extract(payload,'$.created_at') ASC"
        ).fetchall()
        records = [json.loads(row["payload"]) for row in rows]
        if status:
            records = [record for record in records if record.get("status") == status]
        return records

    def update_changeset(self, changeset_id: str, patch: dict) -> dict:
        record = self.get_changeset(changeset_id)
        if not record:
            raise KeyError(f"unknown changeset: {changeset_id}")
        record.update(patch)
        with self._conn:
            self._conn.execute(
                "UPDATE changesets SET payload=? WHERE changeset_id=?",
                (json.dumps(record, ensure_ascii=False), changeset_id),
            )
        return record

    def apply_changeset(
        self,
        changeset_id: str,
        *,
        decided_by: str,
        decision_note: str = "",
    ) -> dict:
        record = self.get_changeset(changeset_id)
        if not record:
            raise KeyError(f"unknown changeset: {changeset_id}")
        if record["status"] not in ("Draft", "Validated", "Approved", "AwaitingApproval"):
            raise InvalidTransition(
                f"cannot apply changeset in status {record['status']}"
            )
        if record["base_revision"] != self.revision():
            raise RevisionConflict(
                f"stale changeset {changeset_id}: "
                f"base_revision={record['base_revision']} "
                f"!= current_revision={self.revision()}"
            )
        diff = record["diff"]
        with self._conn:
            task_changes = (
                diff.get("task_changes")
                if isinstance(diff.get("task_changes"), dict)
                else {}
            )
            for task_id in task_changes.get("removed", []) or []:
                self._conn.execute(
                    "DELETE FROM tasks WHERE task_id=?", (str(task_id),)
                )
            for item in list(task_changes.get("updated", []) or []) + list(
                task_changes.get("added", []) or []
            ):
                if not isinstance(item, dict):
                    raise ValueError("task_changes entries must be objects")
                task_record = models.Task.from_dict(item).to_dict()
                self._conn.execute(
                    "INSERT OR REPLACE INTO tasks(task_id, payload, updated_at) VALUES(?,?,?)",
                    (
                        task_record["task_id"],
                        json.dumps(task_record, ensure_ascii=False),
                        task_record.get("updated_at") or self._now(),
                    ),
                )
            learning_changed = 0
            learning_section = (
                diff.get("learning_tasks")
                if isinstance(diff.get("learning_tasks"), dict)
                else {}
            )
            for task_id in learning_section.get("removed", []) or []:
                self._conn.execute(
                    "DELETE FROM tasks WHERE task_id=?", (str(task_id),)
                )
                learning_changed += 1
            for item in list(learning_section.get("updated", []) or []) + list(
                learning_section.get("added", []) or []
            ):
                if not isinstance(item, dict):
                    raise ValueError("learning_tasks entries must be objects")
                learning_task = models.Task.from_dict(item).to_dict()
                self._conn.execute(
                    "INSERT OR REPLACE INTO tasks(task_id, payload, updated_at) VALUES(?,?,?)",
                    (
                        learning_task["task_id"],
                        json.dumps(learning_task, ensure_ascii=False),
                        learning_task.get("updated_at") or self._now(),
                    ),
                )
                learning_changed += 1
            for namespace, kind, id_key in (
                ("research_decisions", "decision", "decision_id"),
                ("research_memos", "memo", "memo_id"),
            ):
                section = diff.get(namespace) if isinstance(diff.get(namespace), dict) else {}
                for item in section.get("removed", []) or []:
                    record_id = item.get(id_key) if isinstance(item, dict) else item
                    if record_id:
                        self._conn.execute(
                            "DELETE FROM research_records WHERE kind=? AND record_id=?",
                            (kind, str(record_id)),
                        )
                for item in list(section.get("updated", []) or []) + list(section.get("added", []) or []):
                    if not isinstance(item, dict):
                        continue
                    record_id = str(item.get(id_key) or item.get("record_id") or "").strip()
                    if not record_id:
                        raise ValueError(f"{kind} record id is required")
                    self._conn.execute(
                        "INSERT OR REPLACE INTO research_records"
                        "(record_id, kind, project_id, payload, updated_at) VALUES(?,?,?,?,?)",
                        (
                            record_id,
                            kind,
                            str(item.get("project_id") or ""),
                            json.dumps(item, ensure_ascii=False),
                            self._now(),
                        ),
                    )
            for block_id in diff.get("removed", []):
                self._conn.execute("DELETE FROM blocks WHERE block_id=?", (block_id,))
            for move in diff.get("moved", []):
                existing = self.get_block(move["block_id"])
                if not existing:
                    raise KeyError(f"moved block not found: {move['block_id']}")
                existing["start_time"] = move["to"]["start_time"]
                existing["end_time"] = move["to"]["end_time"]
                self.put_block(existing)
            for block in diff.get("added", []):
                self.put_block(block)
            next_revision = self._bump_revision(self._conn)
            record["status"] = "Applied"
            record["decided_at"] = self._now()
            record["decided_by"] = decided_by
            record["decision_note"] = decision_note
            self._conn.execute(
                "UPDATE changesets SET payload=? WHERE changeset_id=?",
                (json.dumps(record, ensure_ascii=False), changeset_id),
            )
        self.append_event(
            "applied",
            actor=decided_by,
            refs={"changeset_id": changeset_id},
            payload={
                "revision": next_revision,
                "learning_tasks_changed": learning_changed,
                "task_changes": len(
                    (diff.get("task_changes") or {}).get("added", [])
                    if isinstance(diff.get("task_changes"), dict)
                    else []
                ),
            },
        )
        return record

    def apply_edited_changeset(
        self,
        changeset_id: str,
        edited_diff: dict,
        *,
        decided_by: str,
        decision_note: str = "",
    ) -> dict:
        """Apply a human-edited diff after re-validating it against the CURRENT ledger.

        Returns ``{"ok": True, ...}`` on success, or ``{"ok": False, "errors": [...]}``
        without mutating ledger state when the edited diff fails deterministic validation.
        """
        record = self.get_changeset(changeset_id)
        if not record:
            raise KeyError(f"unknown changeset: {changeset_id}")
        candidate = {**record, "diff": edited_diff}
        validation = validator_mod.validate_changeset(
            candidate, self.list_tasks(), self.list_blocks()
        )
        if not validation["ok"]:
            return {
                "ok": False,
                "changeset_id": changeset_id,
                "errors": validation["errors"],
                "warnings": validation["warnings"],
            }
        self.update_changeset(
            changeset_id,
            {"diff": edited_diff, "risk_level": validation["risk_level"]},
        )
        self.apply_changeset(
            changeset_id,
            decided_by=decided_by,
            decision_note=decision_note,
        )
        self.append_event(
            "edited_approved",
            actor=decided_by,
            refs={"changeset_id": changeset_id},
        )
        return {"ok": True, "changeset_id": changeset_id}
