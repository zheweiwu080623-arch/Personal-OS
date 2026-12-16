"""ResearchTaskHandler: research-domain handler for the collab framework.

Input: a research topic / literature / reading request carried by a
``TaskEnvelope(task_type="research")``.

Output:

1. a structured, sanitized research draft written to the loop-owned file
   ``<writeback>/research_drafts/<idempotency_key>.json`` (never Cairn's
   ``codex-planner.db``);
2. an explicit user task validated before ledger insertion, or an
   agent-authored task proposal held for Validator + HITL;
3. linked schedule block suggestions committed through the same single
   mandatory gate.  Agent task creation always reaches human review.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
import re
import time

from ..envelope import TaskEnvelope
from ..ids import deterministic_changeset_id, deterministic_task_id
from ..roles import CriticAgent, ResearcherAgent, research_offline, review_research_offline
from . import HandlerResult, commit_draft

DRAFT_SCHEMA = "personal-os.research-loop.draft.v1"
_SAFE_KEY_RE = re.compile(r"[^A-Za-z0-9._-]+")
_RESEARCH_TASK_KINDS = {"literature", "question", "protocol", "experiment", "memo"}


def safe_key(value: str, *, fallback_seed: str = "") -> str:
    """File-name-safe idempotency key (no path traversal, bounded length)."""
    raw = str(value or "").strip()
    cleaned = _SAFE_KEY_RE.sub("_", raw).strip("._")[:80]
    if cleaned:
        return cleaned
    seed = fallback_seed or raw or "research"
    return "research_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _read_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def _research_project_id(envelope: TaskEnvelope) -> str:
    payload = envelope.payload if isinstance(envelope.payload, dict) else {}
    direct = str(payload.get("project_id") or "").strip()
    if direct:
        return direct[:100]
    for ref in list(envelope.context_refs or []):
        text = str(ref or "").strip()
        for prefix in ("research_project:", "project:"):
            if text.startswith(prefix):
                return text[len(prefix):].strip()[:100]
    return ""


def _research_target(payload: dict, task_kind: str) -> dict | None:
    direct = payload.get("target_ref")
    if isinstance(direct, dict):
        kind = str(direct.get("kind") or "").strip().lower().replace("research_", "")
        ref_id = str(direct.get("id") or "").strip()
        if kind in _RESEARCH_TASK_KINDS and ref_id and len(ref_id) <= 160:
            return {"kind": kind, "id": ref_id}
    named_id = str(payload.get(f"{task_kind}_id") or "").strip()
    if task_kind in _RESEARCH_TASK_KINDS and named_id and len(named_id) <= 160:
        return {"kind": task_kind, "id": named_id}
    return None


def _parse_iso(value):
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def linked_blocks(
    subtasks: list[dict],
    *,
    task_id: str,
    blocks: list[dict],
    now_text: str,
    max_blocks: int = 5,
) -> list[dict]:
    """First-fit linked schedule suggestions that never perturb existing blocks."""
    now_dt = _parse_iso(now_text) or dt.datetime.now(dt.timezone.utc)
    occupied_end = None
    for block in blocks:
        end = _parse_iso(block.get("end_time"))
        if end and (occupied_end is None or end > occupied_end):
            occupied_end = end
    cursor = (
        occupied_end + dt.timedelta(minutes=10)
        if occupied_end
        else now_dt + dt.timedelta(hours=1)
    )
    added: list[dict] = []
    for index, sub in enumerate(list(subtasks)[:max_blocks]):
        try:
            minutes = max(int(sub.get("estimated_minutes") or 30), 15)
        except (TypeError, ValueError):
            minutes = 30
        start = cursor
        if start.minute or start.second:
            start = (start + dt.timedelta(hours=1)).replace(
                minute=0, second=0, microsecond=0
            )
        start = start.replace(second=0, microsecond=0)
        end = start + dt.timedelta(minutes=minutes)
        digest = hashlib.sha256(f"{task_id}:{index}".encode("utf-8")).hexdigest()[:10]
        added.append(
            {
                "block_id": f"blk_research_{digest}",
                "task_id": task_id,
                "start_time": start.isoformat(timespec="seconds"),
                "end_time": end.isoformat(timespec="seconds"),
                "is_human_locked": False,
                "source": "agent",
                "status": "Planned",
            }
        )
        cursor = end + dt.timedelta(minutes=10)
    return added


class ResearchTaskHandler:
    name = "research"

    def supports(self, task_type: str) -> bool:
        return task_type == self.name

    def handle(self, envelope: TaskEnvelope, ctx: dict) -> HandlerResult:
        started = time.time()
        timings = {"decompose_ms": 0, "critic_ms": 0, "validate_ms": 0, "apply_ms": 0}
        store = ctx.get("store")
        router = ctx.get("router")
        if store is None or router is None:
            return HandlerResult(
                ok=False, task_type=self.name, reason="store and router are required"
            )
        writeback = ctx.get("writeback_dir")
        if not writeback:
            return HandlerResult(
                ok=False,
                task_type=self.name,
                reason="writeback_dir is required for research drafts",
            )
        writeback = pathlib.Path(writeback)
        key = safe_key(envelope.idempotency_key, fallback_seed=envelope.objective)
        project_id = _research_project_id(envelope)
        draft_path = writeback / "research_drafts" / f"{key}.json"
        existing = _read_json(draft_path) if draft_path.exists() else None
        if isinstance(existing, dict):
            task_id = existing.get("task_id")
            live_changeset = (
                store.get_changeset(existing["changeset_id"])
                if existing.get("changeset_id")
                else None
            )
            live_status = (live_changeset or {}).get("status")
            task_persisted = bool(task_id and store.get_task(task_id))
            return HandlerResult(
                ok=True,
                task_type=self.name,
                task_id=task_id,
                changeset_ids=(
                    [existing["changeset_id"]] if existing.get("changeset_id") else []
                ),
                held=(live_status or existing.get("changeset_status") or "") != "Applied",
                reason="already-processed",
                detail={
                    "proposed_by": "researcher-agent",
                    "decomposer_agent": "researcher-agent",
                    "subtasks": existing.get("subtasks") or [],
                    "draft_text": existing.get("draft_text") or "",
                    "critic_review": existing.get("critic_review") or {},
                    "diff": existing.get("diff_preview") or {},
                    "reasons": existing.get("reasons") or [],
                    "risk_level": existing.get("risk_level"),
                    "snapshot_id": existing.get("snapshot_id"),
                    "status": existing.get("changeset_status"),
                    "task_persisted": task_persisted,
                    "project_id": existing.get("project_id") or project_id,
                    "timings": timings,
                },
            )

        offline = bool(ctx.get("offline", False))
        now_text = ctx.get("ts") or dt.datetime.now(dt.timezone.utc).isoformat(
            timespec="seconds"
        )
        tz = ctx.get("tz", "+08:00")
        now_fn = ctx.get("now") or (lambda: now_text)

        if offline:
            research = research_offline(envelope.objective)
            fallback_used = True
        else:
            agent = ResearcherAgent(router.for_role("researcher"), now=now_fn, tz=tz)
            research = agent.research(
                envelope.objective,
                context_refs=envelope.context_refs,
                constraints=envelope.constraints,
            )
            fallback_used = not research.get("ok")
            if not research.get("ok"):
                research = research_offline(envelope.objective)
        timings["decompose_ms"] = int((time.time() - started) * 1000)
        subtasks = research.get("subtasks") or research_offline(envelope.objective)[
            "subtasks"
        ]
        title = (
            str(research.get("title") or "").strip()[:120]
            or envelope.objective[:80]
            or "untitled research"
        )
        critic_input = {
            "title": title,
            "subtasks": subtasks,
            "draft_text": research.get("draft_text", ""),
        }
        critic_started = time.time()
        if offline:
            critic_review = review_research_offline(critic_input)
        else:
            critic_review = CriticAgent(router.for_role("critic")).review_research(
                critic_input
            )
            if not critic_review.get("ok"):
                critic_review = review_research_offline(critic_input)
        timings["critic_ms"] = int((time.time() - critic_started) * 1000)

        task_id = deterministic_task_id(f"research:{key}")
        payload = envelope.payload if isinstance(envelope.payload, dict) else {}
        explicit_user_task = payload.get("creation_mode") == "user_explicit"
        task_kind = str(payload.get("task_kind") or "research").strip().lower()
        if task_kind not in _RESEARCH_TASK_KINDS:
            task_kind = "research"
        target_ref = _research_target(payload, task_kind)
        evidence_refs = (
            list(payload.get("evidence_refs") or [])[:50]
            if isinstance(payload.get("evidence_refs"), list)
            else []
        )
        artifact_refs = (
            list(payload.get("artifact_refs") or [])[:50]
            if isinstance(payload.get("artifact_refs"), list)
            else []
        )
        project_ref = (
            {"kind": "research_project", "id": project_id}
            if project_id
            else None
        )
        estimated_minutes = max(int(research.get("estimated_minutes") or 45), 15)
        raw_criteria = payload.get("acceptance_criteria")
        criteria = (
            [str(item)[:300] for item in raw_criteria if str(item).strip()][:20]
            if isinstance(raw_criteria, list)
            else []
        ) or ["Research draft and cited evidence are recorded for review."]
        task_record = {
            "schema": "personal-os.task.v1",
            "task_id": task_id,
            "title": title,
            "domain": "research",
            "objective": envelope.objective[:4000],
            "task_kind": task_kind,
            "project_ref": project_ref,
            "source_ref": {
                "source_id": f"research:{key}",
                "raw_excerpt": envelope.objective[:300],
                "captured_at": now_text,
            },
            "task_status": "planned",
            "execution_status": "Pending",
            "verification_status": "unverified",
            "acceptance_status": "pending",
            "deadline": payload.get("deadline"),
            "estimated_minutes": estimated_minutes,
            "priority": "MEDIUM",
            "dependencies": [],
            "acceptance_criteria": criteria,
            "artifact_refs": artifact_refs,
            "evidence_refs": evidence_refs,
            "proposed_by": "research-handler",
            "metadata": {
                "creation_mode": "user_explicit" if explicit_user_task else "agent_proposal",
                **({"target_ref": target_ref} if target_ref else {}),
            },
        }
        task = store.get_task(task_id)
        task_persisted = task is not None
        if task is None and explicit_user_task:
            try:
                task = store.create_task(task_record)
            except ValueError as exc:
                return HandlerResult(
                    ok=False,
                    task_type=self.name,
                    reason=str(exc),
                )
            task_persisted = True

        blocks = linked_blocks(
            subtasks,
            task_id=task_id,
            blocks=store.list_blocks(),
            now_text=now_text,
        )
        changeset_id = None
        status = None
        held = False
        commit_started = time.time()
        diff_for_detail = {"added": [], "moved": [], "removed": []}
        if blocks or not task_persisted:
            diff = {"added": blocks, "moved": [], "removed": []}
            if not task_persisted:
                diff["task_changes"] = {
                    "added": [task_record],
                    "updated": [],
                    "removed": [],
                }
            diff_for_detail = diff
            changeset_id = deterministic_changeset_id(store.revision(), diff)
            existing_record = store.get_changeset(changeset_id)
            if existing_record is not None:
                status = existing_record.get("status")
                held = status != "Applied"
                diff_for_detail = existing_record.get("diff") or diff
            else:
                draft = {
                    "changeset_id": changeset_id,
                    "diff": diff,
                    "reasons": [
                        {
                            "title": "research subtask schedule suggestion",
                            "evidence_refs": [f"research_draft:{key}"],
                        }
                    ],
                }
                record = commit_draft(store, draft, actor="research-handler")
                changeset_id = record.get("changeset_id") or changeset_id
                status = record.get("status")
                held = status != "Applied"
                diff_for_detail = record.get("diff") or diff
        timings["validate_ms"] = int((time.time() - commit_started) * 1000)
        record_after = store.get_changeset(changeset_id) if changeset_id else None
        reasons_for_detail = (record_after or {}).get("reasons") or []
        snapshot_id = (record_after or {}).get("snapshot_id")
        risk_level = (record_after or {}).get("risk_level")
        validation_detail = (
            {
                "ok": status == "Applied",
                "risk_level": risk_level,
                "errors": [] if status == "Applied" else [{"kind": "held_for_approval"}],
                "warnings": [],
            }
            if changeset_id
            else None
        )

        _write_json(
            draft_path,
            {
                "schema": DRAFT_SCHEMA,
                "idempotency_key": envelope.idempotency_key,
                "task_type": "research",
                "source": envelope.source,
                "project_id": project_id,
                "objective": envelope.objective,
                "context_refs": list(envelope.context_refs),
                "constraints": list(envelope.constraints),
                "title": title,
                "subtasks": subtasks,
                "draft_text": research.get("draft_text", ""),
                "critic_review": critic_review,
                "estimated_minutes": int(research.get("estimated_minutes") or 45),
                "task_id": task_id,
                "task_persisted": task_persisted,
                "changeset_id": changeset_id,
                "changeset_status": status,
                "held": held,
                "fallback_used": fallback_used,
                "generated_at": now_text,
                "diff_preview": diff_for_detail,
                "reasons": reasons_for_detail,
                "risk_level": risk_level,
                "snapshot_id": snapshot_id,
            },
        )

        return HandlerResult(
            ok=True,
            task_type=self.name,
            task_id=task_id,
            changeset_ids=[changeset_id] if changeset_id else [],
            held=held,
            reason="ok",
            detail={
                "proposed_by": "researcher-agent",
                "decomposer_agent": "researcher-agent",
                "subtasks": subtasks,
                "draft_text": research.get("draft_text", ""),
                "critic_review": critic_review,
                "diff": diff_for_detail,
                "reasons": reasons_for_detail,
                "validation": validation_detail,
                "risk_level": risk_level,
                "snapshot_id": snapshot_id,
                "status": status,
                "project_id": project_id,
                "task_persisted": task_persisted,
                "timings": timings,
            },
        )
