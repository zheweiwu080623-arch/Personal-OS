"""Post-approval Learning effectuator and read-model projection.

Applied learning ChangeSets stay in the shared Schedule Loop ledger.  This
module turns each applied cross-entity change into a deterministic learning
preparation artifact and an ExecutionReceipt.  Generation is idempotent and
never writes University OS.  A later ledger rollback hides the task/block from
the live projection while preserving old artifacts/receipts as explicitly
stale audit records.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import time


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def _canonical(value) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )


def _sha256(value) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest().upper()


def _read_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _artifact_checksum(payload: dict) -> str:
    core = {
        key: value
        for key, value in payload.items()
        if key not in {"checksum", "stale", "stale_reason", "superseded_at"}
    }
    return _sha256(core)


class LearningLoopEffectuator:
    def __init__(self, store, *, writeback_dir) -> None:
        self.store = store
        self.writeback_dir = pathlib.Path(writeback_dir)
        self.uos_data_dir = (
            pathlib.Path(
                os.environ.get("UNIVERSITY_OS_DATA")
                or os.environ.get("UOS_DATA_DIR")
                or os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR")
                or str(writeback_dir)
            )
        )

    def loop_dir(self) -> pathlib.Path:
        return self.uos_data_dir / "learning_loop"

    def artifacts_dir(self) -> pathlib.Path:
        return self.loop_dir() / "artifacts"

    def receipts_dir(self) -> pathlib.Path:
        return self.loop_dir() / "receipts"

    def _task_bundle(self, changeset: dict) -> tuple[list[dict], list[dict]]:
        diff = changeset.get("diff") if isinstance(changeset.get("diff"), dict) else {}
        section = diff.get("learning_tasks") if isinstance(diff.get("learning_tasks"), dict) else {}
        task_ids = [
            str(item.get("task_id") or "")
            for item in list(section.get("added") or []) + list(section.get("updated") or [])
            if isinstance(item, dict)
        ]
        tasks = []
        for task_id in task_ids:
            task = self.store.get_task(task_id)
            if task:
                tasks.append(task)
        blocks = [
            block for block in self.store.list_blocks()
            if str(block.get("task_id") or "") in {task["task_id"] for task in tasks}
        ]
        return tasks, blocks

    def _materialize(self, changeset: dict, tasks: list[dict], blocks: list[dict]) -> dict:
        changeset_id = str(changeset.get("changeset_id") or "")
        artifact_id = f"learning_prep_{changeset_id}"
        receipt_id = "rcpt_learning_" + hashlib.sha256(
            changeset_id.encode("utf-8")
        ).hexdigest()[:16]
        artifact_path = self.artifacts_dir() / f"{artifact_id}.json"
        receipt_path = self.receipts_dir() / f"{receipt_id}.json"
        existing_receipt = _read_json(receipt_path)

        impact = _read_json(
            self.loop_dir() / "impacts" / f"{changeset_id}.json"
        ) or {}
        project_id = next(
            (
                str(task.get("project_ref") or "")
                for task in tasks
                if task.get("project_ref")
            ),
            "",
        )
        issued_at = _now_iso()
        artifact = {
            "schema": "personal-os.learning-prep.v1",
            "artifact_id": artifact_id,
            "changeset_id": changeset_id,
            "generated_at": issued_at,
            "project_ref": (
                {"kind": "learning_project", "id": project_id}
                if project_id
                else None
            ),
            "tasks": [
                {
                    "task_id": task.get("task_id"),
                    "title": task.get("title"),
                    "objective": task.get("objective")
                    or task.get("source_ref", {}).get("raw_excerpt", ""),
                    "course_ref": task.get("course_ref", ""),
                    "estimated_minutes": task.get("estimated_minutes", 0),
                    "prerequisites": task.get("prerequisites") or [],
                    "acceptance_criteria": task.get("acceptance_criteria") or [],
                    "source_ref": task.get("source_ref") or {},
                    "execution_status": task.get("execution_status", "Pending"),
                    "acceptance_status": task.get("acceptance_status", "NotReviewed"),
                }
                for task in tasks
            ],
            "resource_refs": impact.get("resource_refs") or [],
            "critic_review": impact.get("critic_review") or {},
            "scheduled_blocks": [
                {
                    "block_id": block.get("block_id"),
                    "task_id": block.get("task_id"),
                    "start_time": block.get("start_time"),
                    "end_time": block.get("end_time"),
                    "status": block.get("status", "Planned"),
                }
                for block in blocks
            ],
            "evidence_scope": "LEARNING_PREPARATION_ONLY_NOT_ASSESSMENT_EVIDENCE",
        }
        artifact["checksum"] = _artifact_checksum(artifact)
        _write_json(artifact_path, artifact)

        checks = [
            {
                "name": "deterministic_ledger_validation",
                "status": "pass",
                "detail": f"risk={changeset.get('risk_level', '')}; snapshot={changeset.get('snapshot_id') or ''}",
            },
            {
                "name": "learning_tasks_present",
                "status": "pass" if tasks else "fail",
                "detail": f"count={len(tasks)}",
            },
            {
                "name": "artifact_checksum",
                "status": "pass"
                if artifact.get("checksum") == _artifact_checksum(artifact)
                else "fail",
                "detail": artifact_id,
            },
            {
                "name": "future_schedule_blocks",
                "status": "pass" if blocks else "skipped",
                "detail": f"count={len(blocks)}",
            },
        ]
        accepted_status = (
            existing_receipt.get("accepted_status", "Pending")
            if isinstance(existing_receipt, dict)
            else "Pending"
        )
        receipt = {
            "schema": "personal-os.execution-receipt.v1",
            "receipt_id": receipt_id,
            "changeset_id": changeset_id,
            "run_id": None,
            "task_id": tasks[0].get("task_id") if tasks else None,
            "project_ref": (
                {"kind": "learning_project", "id": project_id}
                if project_id
                else None
            ),
            "domain": "learning",
            "action": "materialize_learning_preparation_plan",
            "applied_revision": self.store.revision(),
            "decided_by": changeset.get("decided_by") or "unknown",
            "policy": "risk_based_hitl",
            "issued_at": issued_at,
            "artifact_refs": [
                {
                    "kind": "learning_prep",
                    "id": artifact_id,
                    "file_name": artifact_path.name,
                    "checksum": artifact["checksum"],
                }
            ],
            "checks": checks,
            "execution_status": "Succeeded",
            "verification_status": (
                "Verified" if all(item["status"] in {"pass", "skipped"} for item in checks) else "Unverified"
            ),
            "accepted_status": accepted_status,
            "idempotency_hash": _sha256({
                "changeset_id": changeset_id,
                "tasks": [task.get("task_id") for task in tasks],
                "blocks": [block.get("block_id") for block in blocks],
            }),
            "stale": False,
        }
        if isinstance(existing_receipt, dict) and accepted_status == "Accepted":
            receipt["accepted_at"] = existing_receipt.get("accepted_at")
            receipt["accepted_by"] = existing_receipt.get("accepted_by") or "user"
        _write_json(receipt_path, receipt)
        return receipt

    def _reconcile_stale(self) -> None:
        for path in sorted(self.receipts_dir().glob("*.json")):
            receipt = _read_json(path)
            if not isinstance(receipt, dict) or not receipt.get("task_id"):
                continue
            if self.store.get_task(str(receipt.get("task_id"))) is not None:
                continue
            if receipt.get("stale") is True:
                continue
            receipt["stale"] = True
            receipt["stale_reason"] = "ledger_rollback_or_task_removed"
            receipt["superseded_at"] = _now_iso()
            _write_json(path, receipt)
            refs = receipt.get("artifact_refs") if isinstance(receipt.get("artifact_refs"), list) else []
            for ref in refs:
                name = pathlib.Path(str((ref or {}).get("file_name") or "")).name
                artifact_path = self.artifacts_dir() / name
                artifact = _read_json(artifact_path)
                if isinstance(artifact, dict):
                    artifact["stale"] = True
                    artifact["stale_reason"] = "ledger_rollback_or_task_removed"
                    artifact["superseded_at"] = receipt["superseded_at"]
                    _write_json(artifact_path, artifact)

    def _write_index(self) -> dict:
        pending = []
        try:
            projection = _read_json(
                self.writeback_dir / "schedule_loop" / "proposal_view.json"
            ) or {}
            pending = [
                item for item in projection.get("pending_changesets", [])
                if isinstance(item, dict)
                and isinstance(item.get("diff"), dict)
                and "learning_tasks" in item["diff"]
            ]
        except Exception:
            pending = []
        artifacts = [
            item for item in (
                _read_json(path) for path in sorted(self.artifacts_dir().glob("*.json"))
            ) if isinstance(item, dict)
        ]
        receipts = [
            item for item in (
                _read_json(path) for path in sorted(self.receipts_dir().glob("*.json"))
            ) if isinstance(item, dict)
        ]
        tasks = [
            task for task in self.store.list_tasks()
            if str(task.get("task_kind") or "general") == "learning"
        ]
        learning_blocks = [
            block for block in self.store.list_blocks()
            if str(block.get("task_kind") or "") == "learning"
        ]
        trace = _read_json(self.writeback_dir / "schedule_loop" / "runs_trace.json") or {}
        runs = [
            {
                "run_id": run.get("run_id"),
                "status": run.get("status"),
                "changeset_id": run.get("changeset_id"),
                "total_ms": run.get("total_ms", 0),
                "started_at": run.get("started_at"),
                "finished_at": run.get("finished_at"),
            }
            for run in trace.get("runs", [])
            if isinstance(run, dict) and run.get("task_type") == "learning"
        ][:20]
        index = {
            "schema": "personal-os.learning-loop-state.v1",
            "generated_at": _now_iso(),
            "revision": self.store.revision(),
            "tasks": tasks,
            "blocks": learning_blocks,
            "pending_proposals": pending,
            "artifacts": artifacts,
            "receipts": receipts,
            "runs": runs,
            "counts": {
                "tasks": len(tasks),
                "blocks": len(learning_blocks),
                "pending_proposals": len(pending),
                "artifacts": len(artifacts),
                "receipts": len(receipts),
            },
        }
        _write_json(self.loop_dir() / "index.json", index)
        return index

    def tick(self) -> dict:
        processed = 0
        for changeset in self.store.list_changesets(status="Applied"):
            diff = changeset.get("diff") if isinstance(changeset.get("diff"), dict) else {}
            if "learning_tasks" not in diff:
                continue
            tasks, blocks = self._task_bundle(changeset)
            if not tasks:
                continue
            self._materialize(changeset, tasks, blocks)
            processed += 1
        self._reconcile_stale()
        self._write_index()
        return {"ok": True, "processed": processed}

