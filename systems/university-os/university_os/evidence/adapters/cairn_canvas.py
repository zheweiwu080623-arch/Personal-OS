"""Cairn Canvas connector -> University OS evidence.

This adapter deliberately reuses Cairn's already-authorized Canvas connector.
It reads only the connector rows for explicitly registered Canvas instances and
never calls Canvas directly or stores the connector token.

The stable Canvas assignment key is ``<course_id>-<assignment_id>``.  It is used
as the canonical attention key, while the full submission state is kept as
evidence so a submitted/graded state can resolve attention without changing a
task's completion authority.
"""
from __future__ import annotations

import hashlib
import datetime as dt
import json
import os
import pathlib
import re
import time
import uuid

from ...store import now_iso
from ..model import Evidence
from .base import AdapterUnavailable, SourceAdapter

_CANVAS_ID = re.compile(r"^\d+-\d+$")
_CONNECTOR_ID = re.compile(r"^canvas(?:#\d+)?$")


class CairnCanvasAdapter(SourceAdapter):
    source_type = "EXTERNAL_API"
    name = "cairn-canvas"

    def _connectors(self) -> list[str]:
        configured = self.scope.get("connectors") or []
        out = []
        for raw in configured:
            value = str(raw or "").strip()
            if not _CONNECTOR_ID.fullmatch(value):
                raise AdapterUnavailable(
                    f"Canvas connector id 不合法：{value!r}；必须显式写成 canvas 或 canvas#N")
            out.append(value)
        if not out:
            raise AdapterUnavailable(
                "scope.connectors 为空；必须显式列出要复用的 Canvas connector 实例")
        return out

    def discover(self) -> dict:
        try:
            connectors = self._connectors()
        except AdapterUnavailable as exc:
            return {"available": False, "detail": str(exc)}
        cairn = (self.context or {}).get("cairn")
        if cairn is None:
            return {"available": False, "detail": "Cairn 只读适配器未配置"}
        health = cairn.health()
        if not health.get("ok"):
            return {"available": False,
                    "detail": str(health.get("error") or "Cairn 不可用")}
        return {"available": True,
                "detail": "复用 Canvas connector: " + ", ".join(connectors)}

    def _snapshot_path(self) -> pathlib.Path:
        data_dir = pathlib.Path((self.context or {}).get("data_dir") or ".")
        key = hashlib.sha256(
            json.dumps({"id": self.source_id, "scope": self.scope},
                       ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:20]
        return data_dir / "store" / "cairn_canvas_snapshots" / f"{key}.json"

    def _load_snapshot(self) -> dict[str, dict]:
        try:
            raw = json.loads(self._snapshot_path().read_text(encoding="utf-8"))
            rows = raw.get("assignments") if isinstance(raw, dict) else raw
            return {str(r["canonical_item_id"]): r for r in (rows or [])
                    if isinstance(r, dict) and r.get("canonical_item_id")}
        except (FileNotFoundError, OSError, ValueError, TypeError):
            return {}

    def _save_snapshot(self, rows: dict[str, dict]) -> None:
        path = self._snapshot_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps({
            "schema": "uos.cairn_canvas_snapshot.v1",
            "source": self.source_id,
            "saved_at": now_iso(),
            "assignments": sorted(rows.values(), key=lambda r: r["canonical_item_id"]),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        last_error = None
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError as exc:
                last_error = exc
                if attempt < 5:
                    time.sleep(0.05 * (attempt + 1))
        try:
            tmp.unlink()
        except OSError:
            pass
        raise last_error

    def after_commit(self, committed: list[dict]) -> dict:
        pending = getattr(self, "_pending_snapshot", None)
        if pending is None:
            return {"consumed": {}}
        self._save_snapshot(pending)
        self._pending_snapshot = None
        return {"consumed": {"cairn_canvas_snapshot": len(pending)}}

    @staticmethod
    def _payload(row: dict) -> dict:
        payload = row.get("payload")
        if isinstance(payload, dict):
            return payload
        if isinstance(payload, str) and payload.strip():
            try:
                parsed = json.loads(payload)
                return parsed if isinstance(parsed, dict) else {}
            except ValueError:
                return {}
        return {}

    def pull(self) -> list[dict]:
        cairn = (self.context or {}).get("cairn")
        reader = getattr(cairn, "connector_rows", None) if cairn is not None else None
        if not callable(reader):
            reader = getattr(cairn, "connector_data", None) if cairn is not None else None
        if not callable(reader):
            raise AdapterUnavailable("Cairn 只读适配器缺少 connector_data")
        connectors = self._connectors()
        max_assignments = max(1, min(int(self.scope.get("max_assignments") or 200), 500))
        task_index: dict[tuple[str, str], str] = {}
        tasks = cairn.tasks_full(limit=500)
        if tasks.get("ok"):
            for task in (tasks.get("data") or {}).get("tasks") or []:
                title = " ".join(str(task.get("title") or "").split())
                source = str(task.get("source") or "")
                if task.get("id") and title and source:
                    task_index[(source, title)] = str(task["id"])

        snapshot = self._load_snapshot()
        baseline = not bool(snapshot)
        next_snapshot: dict[str, dict] = {}
        facts: list[dict] = []
        count = 0
        for connector in connectors:
            result = reader(connector)
            if not result.get("ok"):
                raise AdapterUnavailable(
                    f"{connector}: {result.get('error') or 'connector_data 不可用'}")
            for row in result.get("data") or []:
                if count >= max_assignments:
                    raise AdapterUnavailable(
                        f"Canvas 作业达到 max_assignments={max_assignments}；"
                        "保留旧快照，请缩小 connector 范围或提高明确配置的上限")
                if str(row.get("kind") or "") != "task":
                    continue
                if int(row.get("is_deleted") or 0):
                    continue
                external_id = str(row.get("external_id") or "")
                if not _CANVAS_ID.fullmatch(external_id):
                    continue
                count += 1
                payload = self._payload(row)
                course_id, assignment_id = external_id.split("-", 1)
                submit_state = str(payload.get("submit_state") or "").strip()
                title = " ".join(str(row.get("title") or "").split())
                due_at = row.get("due_at") or ""
                canonical = f"canvas:{external_id}"
                record = {
                    "canonical_item_id": canonical,
                    "connector": connector,
                    "external_id": external_id,
                    "course_id": course_id,
                    "assignment_id": assignment_id,
                    "title": title,
                    "due_at": due_at,
                    "submit_state": submit_state,
                }
                next_snapshot[canonical] = record
                old = snapshot.get(canonical)
                if not old:
                    change_kind = "created"
                    event = "canvas_assignment_seen"
                    previous_state = ""
                elif old.get("submit_state") != submit_state:
                    change_kind = "status_changed"
                    event = "canvas_submission_changed"
                    previous_state = str(old.get("submit_state") or "")
                elif (old.get("title") != title or old.get("due_at") != due_at):
                    change_kind = "modified"
                    event = "canvas_assignment_changed"
                    previous_state = str(old.get("submit_state") or "")
                else:
                    continue
                related = str(row.get("linked_task_id") or "")
                if not related:
                    related = task_index.get((f"connector:{connector}", title), "")
                facts.append({
                    "subject": f"canvas:{connector}:{external_id}",
                    "event": event,
                    "data": {
                        **record,
                        "previous_state": previous_state,
                        "change_kind": change_kind,
                        "url": row.get("url") or "",
                        "course": payload.get("course") or "",
                    },
                    "timestamp": _millis_iso(row.get("imported_at")) or now_iso(),
                    "token": f"{event}:{external_id}:{submit_state}:{due_at}:{title}",
                    "task": (f"ext:cairn:task:{related}" if related else ""),
                })
        self._pending_snapshot = next_snapshot
        return facts

    def normalize(self, raw: dict) -> Evidence:
        data = dict(raw.get("data") or {})
        return Evidence(
            source=self.source_id, source_type=self.source_type,
            subject=raw["subject"], event=raw["event"], data=data,
            timestamp=raw.get("timestamp") or now_iso(),
            provenance={
                "adapter": self.name,
                "token": raw.get("token"),
                "connector": data.get("connector"),
                "external_id": data.get("external_id"),
                "canonical_item_id": data.get("canonical_item_id"),
            },
            **self.default_links(raw),
        )


def _millis_iso(value) -> str:
    try:
        number = float(value)
        if number <= 0:
            return ""
        return dt.datetime.fromtimestamp(number / 1000.0, dt.timezone.utc).replace(
            microsecond=0).isoformat()
    except (TypeError, ValueError, OSError):
        return ""
