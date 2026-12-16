"""Research evidence proposals for the unified collaboration ledger.

The handler never writes University OS.  It turns a selected set of completed
experiment runs into a cross-entity ChangeSet (``research_decisions`` or
``research_memos``) and sends it through the mandatory deterministic validator
and approval policy.  Research records are always at least MEDIUM risk.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time

from ..envelope import TaskEnvelope
from ..ids import deterministic_task_id
from . import HandlerResult, commit_draft
from .research import safe_key

HANDLER_NAME = "research-decision-handler"
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,100}$")
RUN_ID_RE = re.compile(r"^rrun_[A-Za-z0-9_]+$")
TASK_ID_RE = re.compile(r"^task_[A-Za-z0-9_]{6,96}$")


def _clean_refs(value) -> list:
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:30]:
        if isinstance(item, (str, int, float, bool)) or isinstance(item, dict):
            out.append(item)
    return out


def _fingerprint(payload: dict, kind: str, key: str) -> str:
    raw = json.dumps(
        {"kind": kind, "key": key, "payload": payload},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class ResearchDecisionHandler:
    name = "research_decision"

    def supports(self, task_type: str) -> bool:
        return task_type == self.name

    def handle(self, envelope: TaskEnvelope, ctx: dict) -> HandlerResult:
        store = ctx.get("store")
        if store is None:
            return HandlerResult(
                ok=False, task_type=self.name, reason="store is required"
            )
        payload = envelope.payload if isinstance(envelope.payload, dict) else {}
        kind = str(payload.get("kind") or "decision").strip().lower()
        if kind not in {"decision", "memo"}:
            return HandlerResult(
                ok=False, task_type=self.name, reason="kind must be decision or memo"
            )
        project_id = str(payload.get("project_id") or "").strip()
        if not PROJECT_ID_RE.fullmatch(project_id):
            return HandlerResult(
                ok=False, task_type=self.name, reason="valid project_id is required"
            )
        bound_task_id = str(payload.get("task_id") or "").strip() or None
        if bound_task_id:
            task = store.get_task(bound_task_id) if TASK_ID_RE.fullmatch(bound_task_id) else None
            task_project = task.get("project_ref") if isinstance(task, dict) else None
            if not isinstance(task_project, dict) or (
                task_project.get("kind") != "research_project"
                or str(task_project.get("id") or "") != project_id
            ):
                return HandlerResult(
                    ok=False,
                    task_type=self.name,
                    reason="bound task_id must reference a Research Task in this project",
                )
        run_ids = [
            str(item).strip()
            for item in (payload.get("evidence_run_ids") or [])
            if str(item).strip()
        ]
        run_ids = list(dict.fromkeys(run_ids))
        if not run_ids or len(run_ids) > 10:
            return HandlerResult(
                ok=False,
                task_type=self.name,
                reason="1-10 evidence_run_ids are required",
            )
        if any(not RUN_ID_RE.fullmatch(item) for item in run_ids):
            return HandlerResult(
                ok=False,
                task_type=self.name,
                reason="evidence_run_ids must contain University OS run ids",
            )
        reason = str(payload.get("reason") or "").strip()
        if not reason or len(reason) > 4000:
            return HandlerResult(
                ok=False,
                task_type=self.name,
                reason="a bounded human rationale is required",
            )
        scope = str(
            payload.get("evidence_scope") or "HUMAN_REVIEW_REQUIRED"
        ).strip()[:120]
        evidence_refs = _clean_refs(payload.get("evidence_refs"))
        key = safe_key(envelope.idempotency_key, fallback_seed=envelope.objective)
        fingerprint = _fingerprint(payload, kind, key)
        changeset_id = f"cs_research_{kind}_{fingerprint}"
        task_id = deterministic_task_id(f"research-decision:{key}")
        started = time.time()

        existing = store.get_changeset(changeset_id)
        if existing is None:
            if kind == "decision":
                record = {
                    "decision_id": f"rdec_plan_{fingerprint[:12]}",
                    "project_id": project_id,
                    "task_id": bound_task_id,
                    "task_ref": (
                        {"kind": "task", "id": bound_task_id}
                        if bound_task_id
                        else None
                    ),
                    "target_type": str(
                        payload.get("target_type") or "RESEARCH_DECISION"
                    ).upper(),
                    "target_id": str(payload.get("target_id") or project_id),
                    "decision": str(payload.get("decision") or "ACCEPTED").upper(),
                    "reason": reason,
                    "decision_maker": "USER",
                    "evidence_refs": evidence_refs,
                    "evidence_run_ids": run_ids,
                    "evidence_scope": scope,
                    "idempotency_key": f"ledger:{changeset_id}:{fingerprint[:12]}",
                }
                diff = {
                    "added": [],
                    "moved": [],
                    "removed": [],
                    "research_decisions": {
                        "added": [record],
                        "updated": [],
                        "removed": [],
                    },
                }
                title = str(payload.get("title") or "Research decision").strip()[:160]
            else:
                memo_type = str(
                    payload.get("memo_type") or "RESEARCH_DECISION_BRIEF"
                ).upper()
                record = {
                    "memo_id": f"rmemo_plan_{fingerprint[:12]}",
                    "project_id": project_id,
                    "task_id": bound_task_id,
                    "task_ref": (
                        {"kind": "task", "id": bound_task_id}
                        if bound_task_id
                        else None
                    ),
                    "title": str(
                        payload.get("title") or envelope.objective or "Research Memo"
                    ).strip()[:240],
                    "memo_type": memo_type,
                    "decision_brief": (
                        payload.get("decision_brief")
                        if isinstance(payload.get("decision_brief"), dict)
                        else {"recommendation": reason}
                    ),
                    "evidence_refs": evidence_refs,
                    "evidence_run_ids": run_ids,
                    "evidence_scope": scope,
                    "idempotency_key": f"ledger:{changeset_id}:{fingerprint[:12]}",
                }
                diff = {
                    "added": [],
                    "moved": [],
                    "removed": [],
                    "research_memos": {
                        "added": [record],
                        "updated": [],
                        "removed": [],
                    },
                }
                title = record["title"]
            findings = [
                {
                    "issue": "Research decision/memo requires explicit human approval",
                    "severity": "MEDIUM",
                }
            ]
            if "TEST_ONLY" in scope:
                findings.append(
                    {
                        "issue": "Selected evidence is TEST_ONLY synthetic fixture data; not a real benchmark claim",
                        "severity": "MEDIUM",
                    }
                )
            draft = {
                "changeset_id": changeset_id,
                "diff": diff,
                "reasons": [
                    {
                        "title": f"{title}: {reason}"[:500],
                        "evidence_refs": run_ids,
                    }
                ],
            }
            existing = commit_draft(store, draft, actor=HANDLER_NAME)
        status = existing.get("status")
        risk_level = existing.get("risk_level")
        held = status == "AwaitingApproval"
        elapsed_ms = int((time.time() - started) * 1000)
        critic_review = {
            "verdict": "HumanReviewRequired",
            "fallback_used": True,
            "findings": [
                {
                    "issue": "Evidence scope and selected run references are shown for human review",
                    "severity": "MEDIUM",
                }
            ]
            + (
                [
                    {
                        "issue": "TEST_ONLY synthetic fixture evidence is non-production and cannot establish a real benchmark claim",
                        "severity": "MEDIUM",
                    }
                ]
                if "TEST_ONLY" in scope
                else []
            ),
        }
        return HandlerResult(
            ok=True,
            task_type=self.name,
            task_id=bound_task_id or task_id,
            changeset_ids=[changeset_id],
            held=held,
            reason="ok",
            detail={
                "proposed_by": HANDLER_NAME,
                "project_id": project_id,
                "task_persisted": bool(bound_task_id),
                "evidence_scope": scope,
                "diff": existing.get("diff") or {},
                "reasons": existing.get("reasons") or [],
                "critic_review": critic_review,
                "validation": {
                    "ok": status == "Applied",
                    "risk_level": risk_level,
                    "errors": []
                    if status == "Applied"
                    else [{"kind": "held_for_approval"}],
                    "warnings": [],
                },
                "risk_level": risk_level,
                "snapshot_id": existing.get("snapshot_id"),
                "status": status,
                "timings": {
                    "decompose_ms": 0,
                    "solver_ms": elapsed_ms,
                    "critic_ms": 0,
                    "validate_ms": 0,
                    "apply_ms": 0,
                },
            },
        )

