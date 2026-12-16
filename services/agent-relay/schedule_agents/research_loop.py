"""Post-approval Research effectuator.

The ledger owns the approved cross-entity proposal and its checkpoint.  This
module is the only bridge that turns an ``Applied`` research decision/memo into
University OS state, using University OS's idempotent research API and leaving
an ExecutionReceipt beside the Research loop projections.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def _clean_env() -> dict:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_CONFIG_")
    }


def _canonical_hash(value) -> str:
    raw = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().upper()


class ResearchLoopEffectuator:
    def __init__(
        self,
        store,
        *,
        writeback_dir,
        uos_data_dir: str | None = None,
        runner=None,
        timeout: float = 30.0,
    ) -> None:
        self.store = store
        self.writeback_dir = pathlib.Path(writeback_dir)
        self.uos_data_dir = str(
            uos_data_dir
            or os.environ.get("UNIVERSITY_OS_DATA")
            or os.environ.get("UOS_DATA_DIR")
            or writeback_dir
        )
        self.timeout = float(timeout or 30.0)
        self._runner = runner or self._run_uos

    def receipts_dir(self) -> pathlib.Path:
        return pathlib.Path(self.uos_data_dir) / "research_loop" / "receipts"

    def _run_uos(self, action: str, payload: dict) -> dict:
        repo_root = pathlib.Path(__file__).resolve().parents[3]
        python = os.environ.get("UOS_PYTHON") or sys.executable
        run_py = os.environ.get("UOS_RUN_PY") or str(
            repo_root / "systems" / "university-os" / "run.py"
        )
        env = _clean_env()
        env["UNIVERSITY_OS_DATA"] = self.uos_data_dir
        try:
            proc = subprocess.run(
                [
                    python, "-X", "utf8", run_py,
                    "--data-dir", self.uos_data_dir,
                    "research", "api", "--stdin",
                ],
                input=json.dumps(
                    {"action": action, "payload": payload}, ensure_ascii=False
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout,
                env=env,
            )
            envelope = json.loads((proc.stdout or "").strip() or "{}")
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return {"ok": False, "error": str(exc)[:240]}
        if not isinstance(envelope, dict) or envelope.get("ok") is not True:
            return {
                "ok": False,
                "error": str(
                    (envelope or {}).get("error") or "UOS research action failed"
                )[:240],
            }
        return {"ok": True, "data": envelope.get("data")}

    def _write_receipt(self, receipt_id: str, payload: dict) -> pathlib.Path:
        directory = self.receipts_dir()
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{receipt_id}.json"
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(target)
        return target

    def _read_receipt(self, receipt_id: str):
        try:
            return json.loads(
                (self.receipts_dir() / f"{receipt_id}.json").read_text(
                    encoding="utf-8"
                )
            )
        except (OSError, ValueError):
            return None

    def _process_record(self, changeset: dict, kind: str, record: dict) -> dict:
        changeset_id = str(changeset.get("changeset_id") or "")
        ledger_id = str(
            record.get("decision_id" if kind == "decision" else "memo_id") or ""
        )
        stable = f"{changeset_id}:{kind}:{ledger_id}"
        receipt_id = "rcpt_research_" + hashlib.sha256(
            stable.encode("utf-8")
        ).hexdigest()[:16]
        idempotency_key = str(
            record.get("idempotency_key") or f"ledger:{stable}"
        )
        idem_hash = _canonical_hash(
            {"changeset_id": changeset_id, "kind": kind, "record": record}
        )
        previous = self._read_receipt(receipt_id)
        if (
            isinstance(previous, dict)
            and previous.get("execution_status") == "Succeeded"
            and previous.get("idempotency_hash") == idem_hash
        ):
            return previous

        project_id = str(record.get("project_id") or "")
        bound_task_id = str(record.get("task_id") or "").strip() or None
        if bound_task_id and self.store.get_task(bound_task_id) is None:
            bound_task_id = None
        task_ref = (
            {"kind": "task", "id": bound_task_id}
            if bound_task_id
            else None
        )
        seen_at = _now_iso()
        base_checks = [
            {
                "name": "human_approval",
                "status": "pass"
                if changeset.get("decided_by") == "human"
                else "fail",
                "detail": f"decided_by={changeset.get('decided_by') or 'unknown'}",
            },
            {
                "name": "evidence_scope",
                "status": "pass"
                if str(record.get("evidence_scope") or "").strip()
                else "fail",
                "detail": str(record.get("evidence_scope") or ""),
            },
        ]
        if changeset.get("decided_by") != "human":
            receipt = self._failure_receipt(
                receipt_id,
                changeset,
                kind,
                ledger_id,
                project_id,
                idempotency_key,
                idem_hash,
                base_checks,
                "Blocked",
                "applied research change lacks human approval",
                seen_at,
                task_id=bound_task_id,
            )
            self._write_receipt(receipt_id, receipt)
            return receipt

        if kind == "decision":
            action = "record_research_decision"
            payload = {
                "project_id": project_id,
                "target_type": "RESEARCH_DECISION",
                "target_id": record.get("target_id") or project_id,
                "decision": record.get("decision") or "ACCEPTED",
                "reason": record.get("reason") or "",
                "decision_maker": "USER",
                "evidence_refs": record.get("evidence_refs") or [],
                "evidence_run_ids": record.get("evidence_run_ids") or [],
                "evidence_scope": record.get("evidence_scope") or "",
                "idempotency_key": idempotency_key,
            }
            artifact_kind = "research_decision"
        else:
            action = "generate_research_memo"
            payload = {
                "project_id": project_id,
                "title": record.get("title") or "Research Memo",
                "memo_type": record.get("memo_type") or "RESEARCH_DECISION_BRIEF",
                "decision_brief": record.get("decision_brief") or {},
                "evidence_refs": record.get("evidence_refs") or [],
                "evidence_run_ids": record.get("evidence_run_ids") or [],
                "evidence_scope": record.get("evidence_scope") or "",
                "idempotency_key": idempotency_key,
            }
            artifact_kind = "research_memo"
        try:
            result = self._runner(action, payload)
        except Exception as exc:  # noqa: BLE001 - recorded as a failed receipt
            result = {"ok": False, "error": str(exc)[:240]}
        if not isinstance(result, dict) or result.get("ok") is not True:
            receipt = self._failure_receipt(
                receipt_id,
                changeset,
                kind,
                ledger_id,
                project_id,
                idempotency_key,
                idem_hash,
                base_checks,
                "Failed",
                str((result or {}).get("error") or "UOS rejected the research record"),
                seen_at,
                task_id=bound_task_id,
            )
            self._write_receipt(receipt_id, receipt)
            return receipt
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        artifact_id = str(data.get("id") or data.get("memo_id") or ledger_id)
        checks = base_checks + [
            {
                "name": "uos_idempotent_write",
                "status": "pass",
                "detail": f"artifact={artifact_id}",
            },
            {
                "name": "ledger_evidence_link",
                "status": "pass"
                if record.get("evidence_run_ids")
                else "fail",
                "detail": ",".join(record.get("evidence_run_ids") or []),
            },
        ]
        verified = all(check["status"] == "pass" for check in checks)
        receipt = {
            "schema": "personal-os.execution-receipt.v1",
            "receipt_id": receipt_id,
            "changeset_id": changeset_id,
            "run_id": changeset.get("run_id"),
            "task_id": bound_task_id,
            "task_ref": task_ref,
            "project_ref": {"kind": "research_project", "id": project_id},
            "domain": "research",
            "action": action,
            "applied_revision": self.store.revision(),
            "decided_by": changeset.get("decided_by") or "human",
            "policy": "human_approval_required",
            "issued_at": seen_at,
            "artifact_refs": [
                {
                    "kind": artifact_kind,
                    "id": artifact_id,
                    "ledger_record_id": ledger_id,
                }
            ],
            "checks": checks,
            "execution_status": "Succeeded",
            "verification_status": "Verified" if verified else "Partial",
            "accepted_status": "Pending",
            "idempotency_hash": idem_hash,
            "evidence_scope": record.get("evidence_scope") or "",
            "evidence_run_ids": record.get("evidence_run_ids") or [],
        }
        self._write_receipt(receipt_id, receipt)
        return receipt

    def _failure_receipt(
        self,
        receipt_id: str,
        changeset: dict,
        kind: str,
        ledger_id: str,
        project_id: str,
        idempotency_key: str,
        idem_hash: str,
        checks: list,
        status_value: str,
        error: str,
        issued_at: str,
        *,
        task_id: str | None = None,
    ) -> dict:
        return {
            "schema": "personal-os.execution-receipt.v1",
            "receipt_id": receipt_id,
            "changeset_id": changeset.get("changeset_id"),
            "run_id": changeset.get("run_id"),
            "task_id": task_id,
            "task_ref": {"kind": "task", "id": task_id} if task_id else None,
            "project_ref": {"kind": "research_project", "id": project_id},
            "domain": "research",
            "action": (
                "record_research_decision" if kind == "decision" else "generate_research_memo"
            ),
            "applied_revision": self.store.revision(),
            "decided_by": changeset.get("decided_by") or "unknown",
            "policy": "human_approval_required",
            "issued_at": issued_at,
            "artifact_refs": [],
            "checks": checks
            + [{"name": "uos_write", "status": "fail", "detail": error}],
            "execution_status": (
                "Blocked" if status_value == "Blocked" else "Failed"
            ),
            "verification_status": "Unverified",
            "accepted_status": "Pending",
            "idempotency_hash": idem_hash,
            "error": error,
            "retryable": status_value != "Blocked",
            "ledger_record_id": ledger_id,
            "idempotency_key": idempotency_key,
        }

    def tick(self) -> dict:
        processed = 0
        failed = 0
        for changeset in self.store.list_changesets(status="Applied"):
            diff = changeset.get("diff") if isinstance(changeset.get("diff"), dict) else {}
            for namespace, kind in (
                ("research_decisions", "decision"),
                ("research_memos", "memo"),
            ):
                section = diff.get(namespace) if isinstance(diff.get(namespace), dict) else {}
                for record in list(section.get("added") or []) + list(section.get("updated") or []):
                    if not isinstance(record, dict):
                        continue
                    receipt = self._process_record(changeset, kind, record)
                    if receipt.get("execution_status") == "Succeeded":
                        processed += 1
                    else:
                        failed += 1
        return {"ok": failed == 0, "processed": processed, "failed": failed}

