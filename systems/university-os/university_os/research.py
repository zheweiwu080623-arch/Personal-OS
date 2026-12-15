"""Persistent Research Workspace for University OS.

The Research domain is separate from Learning. It reuses the same JSON
Collection and append-only JSONL conventions, but owns research projects,
literature notes, claims, questions, protocols, datasets, runs and memos.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .store import Collection, JsonlLog, now_iso, uid


SCHEMA = "uos.research.workspace.v1"
SCHEMA_VERSION = 1
PROJECT_STAGES = {
    "EXPLORATION",
    "LITERATURE_REVIEW",
    "QUESTION_FORMULATION",
    "METHOD_DESIGN",
    "PILOT",
    "EXPERIMENT",
    "ANALYSIS",
    "WRITING",
    "PAUSED",
    "COMPLETED",
}
SOURCE_STATES = {
    "DISCOVERED",
    "METADATA_RETRIEVED",
    "FULL_TEXT_RETRIEVED",
    "PARSED",
    "INSPECTED",
    "NOTES_CREATED",
}
GAP_STATUSES = {
    "CANDIDATE_GAP",
    "LITERATURE_SUPPORTED_GAP",
    "CONTRADICTED",
    "INSUFFICIENT_EVIDENCE",
    "USER_REJECTED",
}
QUESTION_STATUSES = {
    "CANDIDATE",
    "LITERATURE_SUPPORTED",
    "USER_APPROVED",
    "USER_REJECTED",
    "SUPERSEDED",
}
HYPOTHESIS_STATUSES = {
    "DRAFT",
    "LITERATURE_SUPPORTED",
    "USER_APPROVED",
    "USER_REJECTED",
    "CONTRADICTED",
}
PROTOCOL_STATUSES = {
    "DRAFT",
    "WAITING_FOR_REVIEW",
    "USER_APPROVED",
    "BLOCKED",
    "READY",
    "SUPERSEDED",
    "COMPLETED",
}
RUN_STATUSES = {
    "PLANNED",
    "WAITING_FOR_APPROVAL",
    "QUEUED",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "REPRODUCED",
    "BLOCKED",
}
IDEA_STATUSES = {
    "IDEA",
    "LITERATURE_EXPLORATION",
    "QUESTION_CANDIDATE",
    "READY_FOR_USER_DECISION",
    "PROMOTED",
    "REJECTED",
}
READING_STATUSES = {
    "TO_READ",
    "READING",
    "READ",
    "NOTES_COMPLETED",
    "CLOSE_READ_COMPLETED",
}
CANDIDATE_STATUSES = {"DISCOVERED", "IDENTITY_VERIFIED", "IMPORTED", "DISMISSED"}
BENCHMARK_ROLES = {
    "DIAGNOSTIC_ORACLE",
    "PRIMARY",
    "SECONDARY",
    "STRESS_TEST",
    "FUTURE_EXTENSION",
    "NOT_FEASIBLE_CURRENTLY",
    "NOT_APPLICABLE",
    "UNKNOWN",
}
MATURITY_LABELS = {
    "IDEA_ONLY",
    "LITERATURE_SUPPORTED",
    "PROTOCOL_REVIEWED",
    "PILOT_RESULT",
    "REPRODUCED",
    "EXPERIMENTALLY_SUPPORTED",
    "INCONCLUSIVE",
    "CONTRADICTED",
}
DATASET_APPROVAL_TOKEN = (
    "APPROVE_G2R2_LONGMEMEVAL_S_"
    "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442"
)
RUN_APPROVAL_TOKEN = (
    "APPROVE_G2R2_RQ3_"
    "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442_CPU_ONLY"
)
DATASET_VERIFIED_GATES = {"HASH_VERIFIED", "SCHEMA_VERIFIED", "READY"}


class ResearchError(Exception):
    """Base class for user-facing Research errors."""


class ResearchValidationError(ResearchError):
    pass


class ResearchNotFound(ResearchError):
    pass


class ResearchPersistenceError(ResearchError):
    pass


def _text(value, field: str, *, required: bool = False, max_length: int = 20000) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise ResearchValidationError(f"{field} is required")
    if len(text) > max_length:
        raise ResearchValidationError(f"{field} is too long")
    return text


def _strings(value, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ResearchValidationError(f"{field} must be a list")
    result = []
    for item in value:
        text = _text(item, field, max_length=2000)
        if text and text not in result:
            result.append(text)
    return result


def _topic_tags(value) -> list[str]:
    """Normalize research topic tags: unique, <=8 items, each <=32 chars."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [
            part.strip()
            for part in value.replace("，", ",").replace(";", ",").replace("\n", ",").split(",")
            if part.strip()
        ]
    if not isinstance(value, (list, tuple)):
        raise ResearchValidationError("tags must be a list of strings")
    out: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            raise ResearchValidationError("tags must be a list of strings")
        tag = item.strip()
        if not tag:
            continue
        if len(tag) > 32:
            raise ResearchValidationError("each tag must be at most 32 characters")
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(tag)
        if len(out) > 8:
            raise ResearchValidationError("at most 8 tags are allowed")
    return out


def _enum(value, allowed: set[str], field: str, default: str = "") -> str:
    text = str(value or default).strip().upper()
    if text not in allowed:
        raise ResearchValidationError(f"{field} is invalid")
    return text


def _normalize_title(value: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(value or "").lower())


def _normalize_doi(value: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text)
    return text


def _normalize_arxiv(value: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^arxiv:", "", text)
    text = re.sub(r"v\d+$", "", text)
    return text


def _hash_json(value) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().upper()


def _literature_summary(row: dict) -> dict:
    return {
        "id": row.get("id", ""),
        "title": row.get("title", ""),
        "authors": (row.get("authors") or [])[:6],
        "publication_date": row.get("publication_date", ""),
        "arxiv_id": row.get("arxiv_id", ""),
        "arxiv_version": row.get("arxiv_version", ""),
        "doi": row.get("doi", ""),
        "source_state": row.get("source_state", "DISCOVERED"),
        "publication_status": row.get("publication_status", ""),
        "venue": row.get("venue", ""),
        "has_pdf": bool(row.get("pdf_ref")),
        "extraction_limitations": row.get("extraction_limitations") or [],
        "url": row.get("url", ""),
        "updated_at": row.get("updated_at", ""),
    }


QUESTION_COPY = {
    "rq_bf5ebb3ccb9f": {
        "short_title": "混合记忆",
        "chinese_explanation": (
            "在相同 token 预算下，把可搜索的完整历史与结构化的时间/实体索引结合，"
            "是否优于只用长文本搜索或只用压缩结构？"
        ),
    },
    "rq_e2aba70f102f": {
        "short_title": "事实替换与来源",
        "chinese_explanation": (
            "当用户事实发生变化时，系统能否保留来源、标明旧事实已被替换，并优先找回"
            "当前有效证据？"
        ),
    },
    "rq_5c979f027f95": {
        "short_title": "查询特征路由",
        "chinese_explanation": (
            "能否只根据问题文本中的时间、更新、关系或精确锚点线索，在词法搜索与结构检索"
            "之间自动选择，而不是永远使用同一种方法？"
        ),
    },
    "rq_35180579e948": {
        "short_title": "工作流状态记忆",
        "chinese_explanation": (
            "长时间任务中，系统如何区分持久事实、临时状态、工具结果与被取代的步骤，"
            "并找回真正有用的工作流证据？"
        ),
    },
}


def _run_is_current_v3(row: dict, protocol: dict | None = None) -> bool:
    if int(row.get("protocol_version") or 0) != 3:
        return False
    if protocol:
        if row.get("protocol_id") != protocol.get("id"):
            return False
        config = row.get("configuration") or {}
        expected = str(protocol.get("protocol_hash") or "").upper()
        actual = str(config.get("protocol_hash") or "").upper()
        if expected and actual != expected:
            return False
    return str(row.get("plan_class") or (row.get("configuration") or {}).get("plan_class") or "") == (
        "CURRENT_V3"
    )


def _same_literature(a: dict, b: dict) -> bool:
    doi_a = _normalize_doi(a.get("doi", ""))
    doi_b = _normalize_doi(b.get("doi", ""))
    arxiv_a = _normalize_arxiv(a.get("arxiv_id", ""))
    arxiv_b = _normalize_arxiv(b.get("arxiv_id", ""))
    title_a = _normalize_title(a.get("title", ""))
    title_b = _normalize_title(b.get("title", ""))
    return bool(
        (doi_a and doi_a == doi_b)
        or (arxiv_a and arxiv_a == arxiv_b)
        or (title_a and title_a == title_b)
    )


def _link_imported_candidates(state: dict, literature: dict, timestamp: str) -> None:
    for candidate in state.get("literature_candidates", []):
        if candidate.get("project_id") != literature.get("project_id"):
            continue
        if _same_literature(candidate, literature):
            candidate["status"] = "IMPORTED"
            candidate["imported_literature_id"] = literature["id"]
            candidate["last_seen_at"] = timestamp
            candidate["updated_at"] = timestamp


def _decision_summary(row: dict) -> dict:
    return {
        "id": row.get("id", ""),
        "schema": row.get("schema", ""),
        "text": row.get("text") or row.get("statement") or "",
        "candidate_gap": row.get("candidate_gap", ""),
        "falsification_condition": row.get("falsification_condition", ""),
        "status": row.get("status", ""),
        "updated_at": row.get("updated_at", ""),
    }


@contextmanager
def _file_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")
    try:
        handle.seek(0)
        if handle.read(1) == b"":
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


class ResearchStorage:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.collection = Collection(self.data_dir / "store" / "research_workspace.json")
        self.events = JsonlLog(self.data_dir / "events" / "research_workspace.jsonl")
        self.lock_path = self.data_dir / "store" / "research_workspace.lock"
        self.thread_lock = threading.RLock()

    def empty_state(self) -> dict:
        timestamp = now_iso()
        return {
            "id": "current",
            "schema": SCHEMA,
            "schema_version": SCHEMA_VERSION,
            "projects": [],
            "literature": [],
            "literature_candidates": [],
            "claims": [],
            "questions": [],
            "gaps": [],
            "hypotheses": [],
            "research_ideas": [],
            "decisions": [],
            "datasets": [],
            "protocols": [],
            "runs": [],
            "memos": [],
            "publications": [],
            "created_at": timestamp,
            "updated_at": timestamp,
        }

    def load(self) -> dict:
        state = self.collection.get("current")
        if state is None:
            return self.empty_state()
        if not isinstance(state, dict) or state.get("schema") != SCHEMA:
            raise ResearchPersistenceError("Research state schema is not recognized")
        if state.get("schema_version") != SCHEMA_VERSION:
            raise ResearchPersistenceError("Research state requires a migration")
        for key in self.empty_state():
            if key not in {"id", "schema", "schema_version", "created_at", "updated_at"}:
                state.setdefault(key, [])
        return state

    def initialize(self) -> dict:
        with self.thread_lock, _file_lock(self.lock_path):
            existing = self.collection.get("current")
            if existing is not None:
                return self.load()
            state = self.empty_state()
            self.collection.put(state)
            self.events.append({
                "event_id": uid("revt"),
                "event_type": "research.schema.initialized",
                "occurred_at": now_iso(),
                "schema_version": SCHEMA_VERSION,
            })
            return state

    def mutate(self, callback, event_factory):
        with self.thread_lock, _file_lock(self.lock_path):
            previous = self.load()
            state = copy.deepcopy(previous)
            result = callback(state)
            _validate_state(state)
            state["updated_at"] = now_iso()
            self.collection.put(state)
            event = event_factory(result, state)
            if event:
                event["event_id"] = event.get("event_id") or uid("revt")
                event["occurred_at"] = event.get("occurred_at") or now_iso()
                try:
                    self.events.append(event)
                except Exception as exc:  # noqa: BLE001
                    try:
                        self.collection.put(previous)
                    except Exception as rollback_exc:  # noqa: BLE001
                        raise ResearchPersistenceError(
                            f"event append and rollback both failed: {type(rollback_exc).__name__}"
                        ) from rollback_exc
                    raise ResearchPersistenceError(
                        f"event append failed; state rolled back: {type(exc).__name__}"
                    ) from exc
            return result, state


def _find(rows: list[dict], item_id: str) -> dict | None:
    return next((row for row in rows if row.get("id") == item_id), None)


def _validate_state(state: dict) -> None:
    if state.get("schema") != SCHEMA or state.get("schema_version") != SCHEMA_VERSION:
        raise ResearchValidationError("invalid Research state schema")
    project_ids = {row.get("id") for row in state.get("projects", [])}
    for collection_name in (
        "literature",
        "literature_candidates",
        "claims",
        "questions",
        "gaps",
        "hypotheses",
        "research_ideas",
        "decisions",
        "datasets",
        "protocols",
        "runs",
        "memos",
        "publications",
    ):
        for row in state.get(collection_name, []):
            project_id = row.get("project_id")
            if project_id and project_id not in project_ids:
                raise ResearchValidationError(
                    f"{collection_name} record refers to an unknown project"
                )
    for project in state.get("projects", []):
        if project.get("stage") not in PROJECT_STAGES:
            raise ResearchValidationError("project stage is invalid")
        tags = project.get("tags")
        if tags is not None:
            if not isinstance(tags, list) or len(tags) > 8:
                raise ResearchValidationError("project tags are invalid")
            for tag in tags:
                if not isinstance(tag, str) or not tag.strip() or len(tag) > 32:
                    raise ResearchValidationError("project tags are invalid")
    for record in state.get("literature", []):
        if record.get("source_state") not in SOURCE_STATES:
            raise ResearchValidationError("literature source_state is invalid")
    for record in state.get("literature_candidates", []):
        if record.get("status") not in CANDIDATE_STATUSES:
            raise ResearchValidationError("literature candidate status is invalid")
    for record in state.get("research_ideas", []):
        if record.get("status") not in IDEA_STATUSES:
            raise ResearchValidationError("research idea status is invalid")
    for record in state.get("datasets", []):
        if record.get("benchmark_role") and record["benchmark_role"] not in BENCHMARK_ROLES:
            raise ResearchValidationError("dataset benchmark_role is invalid")


class ResearchWorkspace:
    def __init__(self, data_dir):
        self.storage = ResearchStorage(data_dir)
        self.data_dir = self.storage.data_dir

    def initialize(self) -> dict:
        return self.storage.initialize()

    def state(self) -> dict:
        return self.storage.load()

    def _project(self, state: dict, project_id: str) -> dict:
        project = _find(state["projects"], project_id)
        if not project:
            raise ResearchNotFound("Research project not found")
        return project

    def _question_portfolio(self, state: dict, project_id: str) -> list[dict]:
        questions = [
            row for row in state["questions"] if row.get("project_id") == project_id
        ]
        decisions = state.get("decisions", [])
        protocols = state.get("protocols", [])
        datasets = state.get("datasets", [])
        result = []
        for question in questions:
            hypothesis = next(
                (
                    row
                    for row in reversed(state["hypotheses"])
                    if row.get("question_id") == question["id"]
                ),
                None,
            )
            protocol = next(
                (
                    row
                    for row in reversed(protocols)
                    if row.get("question_id") == question["id"]
                ),
                None,
            )
            dataset = _find(datasets, (protocol or {}).get("dataset_ref", ""))
            q_approved = bool(
                question.get("status") == "USER_APPROVED"
                or any(
                    row.get("target_type") == "QUESTION"
                    and row.get("target_id") == question["id"]
                    and row.get("decision") == "ACCEPTED"
                    for row in decisions
                )
            )
            h_approved = bool(
                hypothesis
                and (
                    hypothesis.get("status") == "USER_APPROVED"
                    or any(
                        row.get("target_type") == "HYPOTHESIS"
                        and row.get("target_id") == hypothesis["id"]
                        and row.get("decision") == "ACCEPTED"
                        for row in decisions
                    )
                )
            )
            p_approved = bool(
                protocol
                and (
                    protocol.get("status") in {"USER_APPROVED", "READY", "COMPLETED"}
                    or any(
                        row.get("target_type") == "PROTOCOL"
                        and row.get("target_id") == protocol["id"]
                        and row.get("decision") == "ACCEPTED"
                        for row in decisions
                    )
                )
            )
            dataset_approved = bool(
                dataset
                and dataset.get("download_gate")
                in {
                    "DOWNLOAD_APPROVED",
                    "DOWNLOAD_PENDING",
                    "DOWNLOADING",
                    "DOWNLOADED",
                    "HASH_VERIFIED",
                    "SCHEMA_VERIFIED",
                    "READY",
                }
            )
            dataset_verified = bool(
                dataset
                and dataset.get("download_gate")
                in {"HASH_VERIFIED", "SCHEMA_VERIFIED", "READY"}
            )
            run_approved = any(
                row.get("target_type") == "RUN"
                and row.get("decision") == "ACCEPTED"
                and row.get("target_id")
                in {
                    run.get("id")
                    for run in state.get("runs", [])
                    if protocol
                    and _run_is_current_v3(run, protocol)
                }
                for row in decisions
            )
            if not q_approved:
                next_decision = "批准或拒绝研究问题"
            elif not h_approved:
                next_decision = "审阅并批准假设"
            elif not p_approved:
                next_decision = "审阅并批准实验协议"
            elif not dataset_approved:
                next_decision = "批准数据集下载"
            elif not dataset_verified:
                next_decision = "下载并验证数据集"
            elif not run_approved:
                next_decision = "批准 CPU-only 实验执行"
            else:
                next_decision = "启动或查看当前 Run"
            copy_row = QUESTION_COPY.get(question["id"], {})
            result.append(
                {
                    "id": question["id"],
                    "short_title": copy_row.get(
                        "short_title", question.get("text", "研究问题")
                    ),
                    "chinese_explanation": copy_row.get(
                        "chinese_explanation",
                        "该问题需要结合文献证据和可执行实验进一步澄清。",
                    ),
                    "text": question.get("text", ""),
                    "status": question.get("status", "CANDIDATE"),
                    "version": int(question.get("version") or 1),
                    "recommended": bool(question.get("recommended")),
                    "supporting_literature_count": len(
                        question.get("supporting_literature_refs") or []
                    ),
                    "contradictory_evidence_count": len(
                        question.get("contradicting_literature_refs") or []
                    ),
                    "hypothesis": copy.deepcopy(hypothesis),
                    "protocol": copy.deepcopy(protocol),
                    "next_required_decision": next_decision,
                    "approval_state": {
                        "question": q_approved,
                        "hypothesis": h_approved,
                        "protocol": p_approved,
                        "dataset_acquisition": dataset_approved,
                        "dataset_verified": dataset_verified,
                        "experiment_run": run_approved,
                    },
                }
            )
        return result

    def _research_startup(self, state: dict, project_id: str) -> dict:
        portfolio = self._question_portfolio(state, project_id)
        selected = next(
            (row for row in portfolio if row.get("recommended")),
            portfolio[0] if portfolio else None,
        )
        if not selected:
            return {
                "schema": "uos.research.startup.v1",
                "status": "NO_QUESTION",
                "selected_question": None,
                "steps": [],
                "current_step": 1,
            }
        hypothesis = selected.get("hypothesis") or {}
        protocol = selected.get("protocol") or {}
        dataset = _find(state.get("datasets", []), protocol.get("dataset_ref", ""))
        current_runs = [
            row for row in state.get("runs", []) if _run_is_current_v3(row, protocol)
        ]
        run = current_runs[-1] if current_runs else None
        run_approved = selected["approval_state"]["experiment_run"]
        common = {
            "project_ref": project_id,
            "question_ref": selected["id"],
            "hypothesis_ref": hypothesis.get("id", ""),
            "protocol_ref": protocol.get("id", ""),
            "dataset_ref": dataset.get("id", "") if dataset else "",
            "run_ref": run.get("id", "") if run else "",
        }
        raw_steps = [
            ("选择研究项目", True, "已有 Research Project。"),
            ("选择研究问题", bool(selected), "当前推荐 RQ3。"),
            (
                "审阅支持与反证文献",
                selected["supporting_literature_count"] > 0
                and selected["contradictory_evidence_count"] > 0,
                "复用现有 Literature / Claim–Evidence 记录。",
            ),
            ("审阅假设", bool(hypothesis), "假设版本与可证伪条件已保存。"),
            ("审阅实验协议", bool(protocol), "只读取 v3 Protocol 的冻结配置。"),
            (
                "审阅数据集与许可",
                bool(dataset and dataset.get("license")),
                "核对来源、license、size、snapshot 与 hash。",
            ),
            (
                "审阅计算资源",
                bool(protocol.get("resource_estimate")),
                "本地 CPU、无 reader model、无外部 GPU。",
            ),
            (
                "批准研究问题",
                selected["approval_state"]["question"],
                "用户决定；Candidate 不会自动升级。",
            ),
            (
                "批准实验协议",
                selected["approval_state"]["protocol"],
                "记录 USER decision 后才允许进入 READY。",
            ),
            (
                "批准数据集获取",
                selected["approval_state"]["dataset_acquisition"],
                "需要精确 SHA-256 授权 token。",
            ),
            (
                "验证数据集",
                selected["approval_state"]["dataset_verified"],
                "大小、SHA-256 与 schema 必须全部通过。",
            ),
            (
                "批准实验执行",
                run_approved,
                "数据验证后还需独立的 CPU-only token。",
            ),
            (
                "启动 Run",
                bool(run and run.get("status") in {"QUEUED", "RUNNING", "COMPLETED"}),
                "当前只创建 Run Plan，不自动执行。",
            ),
            (
                "打开 Run Monitor",
                bool(
                    run
                    and run.get("status")
                    in {"QUEUED", "RUNNING", "COMPLETED", "REPRODUCED"}
                ),
                "显示真实阶段，不显示伪造百分比。",
            ),
        ]
        current_found = False
        steps = []
        for number, (title, done, detail) in enumerate(raw_steps, start=1):
            state_name = "DONE" if done else ("CURRENT" if not current_found else "BLOCKED")
            if not done:
                current_found = True
            steps.append(
                {
                    "number": number,
                    "title": title,
                    "state": state_name,
                    "detail": detail,
                    **common,
                }
            )
        current_step = next(
            (row["number"] for row in steps if row["state"] == "CURRENT"), 0
        )
        return {
            "schema": "uos.research.startup.v1",
            "status": "READY_TO_START" if current_step == 0 else "AWAITING_USER",
            "selected_question": {
                key: value
                for key, value in selected.items()
                if key not in {"hypothesis", "protocol"}
            },
            "dataset": copy.deepcopy(dataset),
            "steps": steps,
            "current_step": current_step,
            "auto_download": False,
            "auto_run": False,
        }

    def _run_monitor(self, state: dict, protocol: dict) -> dict:
        runs = [row for row in state.get("runs", []) if _run_is_current_v3(row, protocol)]
        current = runs[-1] if runs else None
        phases = [
            "Preflight",
            "Dataset verification",
            "Dataset parsing",
            "Fold preparation",
            "BM25 evaluation",
            "Structure evaluation",
            "Hybrid evaluation",
            "Router evaluation",
            "Statistical comparison",
            "Artifact finalization",
        ]
        phase = str(
            (current or {}).get("monitor_phase")
            or (current or {}).get("configuration", {}).get("monitor_phase")
            or ""
        )
        current_index = phases.index(phase) if phase in phases else -1
        rows = []
        for index, name in enumerate(phases):
            if current and current.get("status") == "COMPLETED":
                state_name = "DONE"
            elif current and current_index >= index:
                state_name = "DONE"
            elif current and current_index + 1 == index:
                state_name = "CURRENT"
            else:
                state_name = "PENDING"
            rows.append({"number": index + 1, "title": name, "state": state_name})
        return {
            "schema": "uos.research.run-monitor.v1",
            "run": copy.deepcopy(current),
            "status": (current or {}).get("status", "NOT_CREATED"),
            "phases": rows,
            "current_phase": phase or "WAITING_FOR_APPROVAL",
            "current_fold": (current or {}).get("current_fold"),
            "completed_queries": (current or {}).get("completed_queries"),
            "started_at": (current or {}).get("started_at"),
            "last_updated_at": (current or {}).get("last_updated_at")
            or (current or {}).get("created_at"),
            "log_ref": (current or {}).get("log_ref"),
            "failure": (current or {}).get("deviations", []),
            "exact_query_progress_available": bool(
                current and current.get("completed_queries") is not None
            ),
        }

    def _results_viewer(self, state: dict, protocol: dict) -> dict:
        completed = [
            row
            for row in state.get("runs", [])
            if _run_is_current_v3(row, protocol)
            and row.get("status") in {"COMPLETED", "REPRODUCED"}
        ]
        return {
            "schema": "uos.research.results-viewer.v1",
            "has_results": bool(completed),
            "runs": copy.deepcopy(completed),
            "message": (
                "尚无真实结果。当前 RQ3 只有 Run Plan，未执行。"
                if not completed
                else "结果来自已完成的真实 Run；reader-free retrieval 仍不等于回答质量。"
            ),
            "metric_explanations_zh": {
                "evidence_session_ndcg@10": (
                    "前 10 条结果中，正确证据会话出现得越靠前，分数越高；只衡量检索，不衡量回答。"
                ),
                "evidence_session_recall@5": "前 5 条结果覆盖了多少应找出的证据会话。",
                "evidence_session_recall@20": "前 20 条结果覆盖了多少应找出的证据会话。",
                "retrieved_evidence_tokens": "实际送入后续读者的证据 token 数。",
                "retrieval_latency_ms": "单次检索耗时；不是端到端回答耗时。",
                "index_build_time_ms": "构建索引的耗时。",
                "index_storage_size_bytes": "索引在本地占用的空间。",
            },
            "does_not_establish": [
                "下游回答准确率",
                "真实个人历史上的泛化",
                "优于未比较方法的 novelty",
                "Agent 端到端执行质量",
            ],
        }

    def home(self) -> dict:
        state = self.storage.load()
        active = next(
            (row for row in state["projects"] if row.get("stage") not in {"PAUSED", "COMPLETED"}),
            None,
        )
        source_states = {}
        for row in state["literature"]:
            source_states[row["source_state"]] = source_states.get(row["source_state"], 0) + 1
        candidates = state.get("literature_candidates", [])
        directions = [
            {
                "id": row["id"],
                "kind": "RESEARCH_PROJECT",
                "title": row["title"],
                "status": row.get("stage", "EXPLORATION"),
                "maturity": row.get("maturity", "IDEA_ONLY"),
                "next_action": row.get("next_action", ""),
            }
            for row in state["projects"]
            if row.get("stage") not in {"PAUSED", "COMPLETED"}
        ]
        directions.extend(
            {
                "id": row["id"],
                "kind": "RESEARCH_IDEA",
                "title": row["title"],
                "status": row.get("status", "IDEA"),
                "maturity": "IDEA_ONLY",
                "next_action": row.get("next_action", "审阅候选方向"),
            }
            for row in state.get("research_ideas", [])
        )
        metadata_only_states = {"DISCOVERED", "METADATA_RETRIEVED"}
        full_text_states = {
            "FULL_TEXT_RETRIEVED",
            "PARSED",
            "INSPECTED",
            "NOTES_CREATED",
        }
        return {
            "schema": "uos.research.home.v1",
            "counts": {
                "projects": len(state["projects"]),
                "active_projects": sum(
                    row.get("stage") not in {"PAUSED", "COMPLETED"}
                    for row in state["projects"]
                ),
                "literature": len(state["literature"]),
                "literature_candidates": len(candidates),
                "literature_candidates_imported": sum(
                    row.get("status") == "IMPORTED" for row in candidates
                ),
                "inspected_literature": sum(
                    row.get("source_state") in {"INSPECTED", "NOTES_CREATED"}
                    for row in state["literature"]
                ),
                "notes_created_literature": sum(
                    row.get("source_state") == "NOTES_CREATED"
                    for row in state["literature"]
                ),
                "metadata_only_literature": sum(
                    row.get("source_state") in metadata_only_states
                    for row in state["literature"]
                ),
                "full_text_literature": sum(
                    row.get("source_state") in full_text_states
                    for row in state["literature"]
                ),
                "questions": len(state["questions"]),
                "hypotheses": len(state["hypotheses"]),
                "protocols": len(state["protocols"]),
                "runs": len(state["runs"]),
                "current_run_plans": sum(
                    _run_is_current_v3(row)
                    for row in state["runs"]
                ),
                "completed_real_runs": sum(
                    row.get("status") in {"COMPLETED", "REPRODUCED"}
                    and _run_is_current_v3(row)
                    for row in state["runs"]
                ),
                "research_ideas": len(state.get("research_ideas", [])),
                "memos": len(state["memos"]),
            },
            "active_project": copy.deepcopy(active),
            "active_project_id": active.get("id") if active else None,
            "projects": [
                {
                    "id": project.get("id"),
                    "title": project.get("title", ""),
                    "research_area": project.get("research_area", ""),
                    "tags": list(project.get("tags") or []),
                    "stage": project.get("stage"),
                    "maturity": project.get("maturity"),
                    "next_action": project.get("next_action", ""),
                    "updated_at": project.get("updated_at", ""),
                    "counts": {
                        "literature": sum(1 for row in state["literature"] if row.get("project_id") == project.get("id")),
                        "questions": sum(1 for row in state["questions"] if row.get("project_id") == project.get("id")),
                        "protocols": sum(1 for row in state["protocols"] if row.get("project_id") == project.get("id")),
                        "runs": sum(1 for row in state["runs"] if row.get("project_id") == project.get("id")),
                    },
                }
                for project in state["projects"]
            ],
            "directions": directions,
            "recent_literature": [
                _literature_summary(row)
                for row in sorted(
                    state["literature"],
                    key=lambda item: item.get("updated_at", ""),
                    reverse=True,
                )[:6]
            ],
            "pending_decisions": [
                _decision_summary(row)
                for row in state["questions"] + state["hypotheses"]
                if row.get("status") in {"CANDIDATE", "DRAFT", "LITERATURE_SUPPORTED"}
            ][:8],
            "source_states": source_states,
            "maturity_policy": {
                "labels": sorted(MATURITY_LABELS),
                "run_success_is_not_scientific_support": True,
            },
            "workflow_guide": {
                "object_order": [
                    "Research Project",
                    "Research Question",
                    "Literature",
                    "Claim-Evidence",
                    "Research Gap",
                    "Hypothesis",
                    "Experiment Protocol",
                    "Dataset",
                    "Approval",
                    "Run",
                    "Results",
                    "Research Memo",
                ],
                "stage_vs_maturity": (
                    "Stage 表示项目走到哪一步；Maturity 表示证据支持有多强。"
                    "METHOD_DESIGN + LITERATURE_SUPPORTED 不等于已有实验结果。"
                ),
            },
        }

    def project_detail(self, project_id: str) -> dict:
        state = self.storage.load()
        project = self._project(state, project_id)

        def related(name: str) -> list[dict]:
            return [
                copy.deepcopy(row)
                for row in state.get(name, [])
                if row.get("project_id") == project_id
            ]

        portfolio = self._question_portfolio(state, project_id)
        recommended = next(
            (row for row in portfolio if row.get("recommended")),
            portfolio[0] if portfolio else None,
        )
        protocol = (recommended or {}).get("protocol") or (
            state["protocols"][-1] if state.get("protocols") else {}
        )
        return {
            "schema": "uos.research.project-detail.v1",
            "project": copy.deepcopy(project),
            "literature": related("literature"),
            "literature_candidates": related("literature_candidates"),
            "claims": related("claims"),
            "questions": related("questions"),
            "gaps": related("gaps"),
            "hypotheses": related("hypotheses"),
            "research_ideas": copy.deepcopy(state.get("research_ideas", [])),
            "decisions": related("decisions"),
            "datasets": related("datasets"),
            "protocols": related("protocols"),
            "runs": related("runs"),
            "memos": related("memos"),
            "publications": related("publications"),
            "portfolio": portfolio,
            "startup": self._research_startup(state, project_id),
            "run_monitor": self._run_monitor(state, protocol),
            "results_viewer": self._results_viewer(state, protocol),
        }

    def create_project(self, payload: dict) -> dict:
        def mutate(state):
            timestamp = now_iso()
            row = {
                "id": uid("rproj"),
                "schema": "uos.research.project.v1",
                "title": _text(payload.get("title"), "title", required=True, max_length=240),
                "research_area": _text(
                    payload.get("research_area"), "research_area", required=True, max_length=300
                ),
                "tags": _topic_tags(payload.get("tags")),
                "motivation": _text(payload.get("motivation"), "motivation"),
                "question_origin": _text(payload.get("question_origin"), "question_origin"),
                "long_term_goal_refs": _strings(
                    payload.get("long_term_goal_refs"), "long_term_goal_refs"
                ),
                "learning_refs": _strings(payload.get("learning_refs"), "learning_refs"),
                "engineering_refs": _strings(
                    payload.get("engineering_refs"), "engineering_refs"
                ),
                "stage": _enum(
                    payload.get("stage"),
                    PROJECT_STAGES,
                    "stage",
                    "EXPLORATION",
                ),
                "open_questions": _strings(
                    payload.get("open_questions"), "open_questions"
                ),
                "next_action": _text(payload.get("next_action"), "next_action"),
                "maturity": _enum(
                    payload.get("maturity"),
                    MATURITY_LABELS,
                    "maturity",
                    "IDEA_ONLY",
                ),
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["projects"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.project.created",
                "project_id": row["id"],
                "payload": {"stage": row["stage"], "maturity": row["maturity"]},
            },
        )
        return result

    def create_topic(self, payload: dict) -> dict:
        """Create an independent Research Topic (project + question + seed literature).

        University OS stays the only writer for research state.  Seed literature
        is recorded as metadata-only (``METADATA_RETRIEVED``) and never claims
        full-text inspection.
        """
        if not isinstance(payload, dict):
            raise ResearchValidationError("research topic payload must be an object")
        title = _text(payload.get("title"), "title", required=True, max_length=240)
        research_area = _text(
            payload.get("research_area") or "未分类",
            "research_area",
            required=True,
            max_length=300,
        )
        tags = _topic_tags(payload.get("tags"))
        seeds = payload.get("seed_literature") or []
        if not isinstance(seeds, list):
            raise ResearchValidationError("seed_literature must be a list")
        if len(seeds) > 20:
            raise ResearchValidationError("at most 20 seed literature items are allowed")

        project = self.create_project(
            {
                "title": title,
                "research_area": research_area,
                "tags": tags,
                "motivation": payload.get("motivation") or "",
                "question_origin": payload.get("question_origin") or "",
                "stage": payload.get("stage") or "EXPLORATION",
                "maturity": payload.get("maturity") or "IDEA_ONLY",
                "next_action": payload.get("next_action") or "完成有界文献检索",
            }
        )
        question = None
        question_text = _text(
            payload.get("research_question") or payload.get("question") or "",
            "research_question",
            max_length=4000,
        )
        if question_text:
            question = self.create_question(
                {
                    "project_id": project["id"],
                    "text": question_text,
                    "candidate_gap": payload.get("candidate_gap") or "",
                }
            )
        literature: list[dict] = []
        seed_errors: list[dict] = []
        for index, seed in enumerate(seeds):
            if isinstance(seed, str):
                seed = {"title": seed}
            if not isinstance(seed, dict) or not str(seed.get("title") or "").strip():
                seed_errors.append({"index": index, "error": "seed title is required"})
                continue
            try:
                row = self.add_literature(
                    {
                        "project_id": project["id"],
                        "title": seed.get("title"),
                        "url": seed.get("url") or "",
                        "arxiv_id": seed.get("arxiv_id") or "",
                        "doi": seed.get("doi") or "",
                        "authors": seed.get("authors") or [],
                        "year": seed.get("year"),
                        "source_state": "METADATA_RETRIEVED",
                        "publication_status": seed.get("publication_status") or "UNKNOWN",
                    }
                )
                literature.append(row)
            except Exception as error:  # noqa: BLE001 - report per-seed failure instead of losing the topic
                seed_errors.append({"index": index, "error": str(error)})
        return {
            "project": project,
            "question": question,
            "literature": literature,
            "seed_errors": seed_errors,
        }

    def literature_inbox(self, *, limit: int = 10) -> dict:
        """Read-only list of unprocessed literature across topics (for triggers)."""
        try:
            cap = max(1, min(50, int(limit)))
        except (TypeError, ValueError):
            cap = 10
        state = self.storage.load()
        project_titles = {
            row.get("id"): row.get("title", "") for row in state.get("projects", [])
        }
        rows = []
        for row in state.get("literature", []):
            reading = row.get("reading") if isinstance(row.get("reading"), dict) else {}
            reading_status = reading.get("status")
            notes = row.get("notes") if isinstance(row.get("notes"), dict) else {}
            processed = reading_status in {"READ", "NOTES_COMPLETED", "CLOSE_READ_COMPLETED"} or bool(
                notes.get("problem") or notes.get("main_contribution")
            )
            if processed:
                continue
            unread = reading_status in {"TO_READ", "READING"} or row.get("source_state") in {
                "DISCOVERED",
                "METADATA_RETRIEVED",
                "FULL_TEXT_RETRIEVED",
                "PARSED",
                "INSPECTED",
            }
            if not unread:
                continue
            rows.append(
                {
                    "id": row.get("id"),
                    "project_id": row.get("project_id"),
                    "project_title": project_titles.get(row.get("project_id"), ""),
                    "title": row.get("title", ""),
                    "source_state": row.get("source_state", ""),
                    "reading_status": reading_status or "UNREAD",
                    "url": row.get("url") or "",
                    "updated_at": row.get("updated_at") or row.get("created_at") or "",
                }
            )
        rows.sort(key=lambda item: str(item.get("updated_at") or ""))
        return {
            "schema": "uos.research.literature-inbox.v1",
            "total": len(rows),
            "items": rows[:cap],
        }

    def update_project(self, project_id: str, patch: dict) -> dict:
        allowed = {
            "title",
            "research_area",
            "motivation",
            "question_origin",
            "long_term_goal_refs",
            "learning_refs",
            "engineering_refs",
            "stage",
            "open_questions",
            "next_action",
            "maturity",
            "tags",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown project fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = self._project(state, project_id)
            for key, value in patch.items():
                if key in {"long_term_goal_refs", "learning_refs", "engineering_refs", "open_questions"}:
                    row[key] = _strings(value, key)
                elif key == "stage":
                    row[key] = _enum(value, PROJECT_STAGES, key)
                elif key == "maturity":
                    row[key] = _enum(value, MATURITY_LABELS, key)
                elif key == "tags":
                    row[key] = _topic_tags(value)
                else:
                    row[key] = _text(value, key, required=key in {"title", "research_area"})
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.project.updated",
                "project_id": project_id,
                "payload": {"fields": sorted(patch), "stage": row["stage"]},
            },
        )
        return result

    def create_research_idea(self, payload: dict) -> dict:
        title = _text(payload.get("title"), "title", required=True, max_length=300)
        normalized = _normalize_title(title)

        def mutate(state):
            existing = next(
                (
                    row
                    for row in state.get("research_ideas", [])
                    if _normalize_title(row.get("title", "")) == normalized
                ),
                None,
            )
            if existing:
                return copy.deepcopy(existing)
            timestamp = now_iso()
            row = {
                "id": uid("ridea"),
                "schema": "uos.research.idea.v1",
                "title": title,
                "summary": _text(payload.get("summary"), "summary", max_length=20000),
                "background": _text(
                    payload.get("background"), "background", max_length=30000
                ),
                "candidate_question": _text(
                    payload.get("candidate_question"),
                    "candidate_question",
                    max_length=10000,
                ),
                "status": _enum(
                    payload.get("status"),
                    IDEA_STATUSES,
                    "status",
                    "IDEA",
                ),
                "next_action": _text(
                    payload.get("next_action"), "next_action", max_length=2000
                ),
                "literature_leads": _strings(
                    payload.get("literature_leads"), "literature_leads"
                ),
                "candidate_hypotheses": _strings(
                    payload.get("candidate_hypotheses"), "candidate_hypotheses"
                ),
                "benchmarks": _strings(payload.get("benchmarks"), "benchmarks"),
                "risks": _strings(payload.get("risks"), "risks"),
                "resource_requirements": _strings(
                    payload.get("resource_requirements"), "resource_requirements"
                ),
                "recommendation": _text(
                    payload.get("recommendation"), "recommendation", max_length=12000
                ),
                "brief_path": _text(payload.get("brief_path"), "brief_path"),
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state.setdefault("research_ideas", []).append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.idea.created",
                "payload": {
                    "idea_id": row["id"],
                    "title": row["title"],
                    "status": row["status"],
                },
            },
        )
        return result

    def update_research_idea(self, idea_id: str, patch: dict) -> dict:
        allowed = {
            "title",
            "summary",
            "background",
            "candidate_question",
            "status",
            "next_action",
            "literature_leads",
            "candidate_hypotheses",
            "benchmarks",
            "risks",
            "resource_requirements",
            "recommendation",
            "brief_path",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown research idea fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = _find(state.get("research_ideas", []), idea_id)
            if not row:
                raise ResearchNotFound("Research idea not found")
            row.setdefault("version_history", []).append(
                {
                    "version": int(row.get("version") or 1),
                    "snapshot": copy.deepcopy(
                        {key: row.get(key) for key in allowed}
                    ),
                    "replaced_at": now_iso(),
                }
            )
            for key, value in patch.items():
                if key in {
                    "literature_leads",
                    "candidate_hypotheses",
                    "benchmarks",
                    "risks",
                    "resource_requirements",
                }:
                    row[key] = _strings(value, key)
                elif key == "status":
                    row[key] = _enum(value, IDEA_STATUSES, key)
                else:
                    row[key] = _text(value, key, required=key == "title")
            row["version"] = int(row.get("version") or 1) + 1
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.idea.updated",
                "payload": {
                    "idea_id": row["id"],
                    "status": row["status"],
                    "version": row["version"],
                },
            },
        )
        return result

    def add_literature_candidates(self, payload: dict) -> list[dict]:
        project_id = str(payload.get("project_id") or "")
        rows = payload.get("candidates")
        if not isinstance(rows, list):
            raise ResearchValidationError("candidates must be a list")
        source_trace = payload.get("source_trace")
        if source_trace is not None and not isinstance(source_trace, dict):
            raise ResearchValidationError("source_trace must be an object")

        def mutate(state):
            self._project(state, project_id)
            timestamp = now_iso()
            saved = []
            existing_literature = [
                row for row in state["literature"] if row.get("project_id") == project_id
            ]
            for raw in rows[:50]:
                if not isinstance(raw, dict):
                    raise ResearchValidationError("candidate must be an object")
                title = _text(raw.get("title"), "title", required=True, max_length=500)
                doi = _normalize_doi(raw.get("doi", ""))
                arxiv_id = _normalize_arxiv(raw.get("arxiv_id", ""))
                match = next(
                    (
                        row
                        for row in state.get("literature_candidates", [])
                        if row.get("project_id") == project_id
                        and _same_literature(row, {
                            "title": title,
                            "doi": doi,
                            "arxiv_id": arxiv_id,
                        })
                    ),
                    None,
                )
                imported = next(
                    (row for row in existing_literature if _same_literature(row, {
                        "title": title,
                        "doi": doi,
                        "arxiv_id": arxiv_id,
                    })),
                    None,
                )
                if match:
                    match["title"] = title
                    match["authors"] = _strings(raw.get("authors"), "authors") or match.get("authors", [])
                    match["publication_date"] = _text(raw.get("publication_date"), "publication_date") or match.get("publication_date", "")
                    match["arxiv_id"] = arxiv_id or match.get("arxiv_id", "")
                    match["arxiv_version"] = _text(raw.get("arxiv_version"), "arxiv_version") or match.get("arxiv_version", "")
                    match["doi"] = doi or match.get("doi", "")
                    match["url"] = _text(raw.get("url"), "url") or match.get("url", "")
                    match["abstract"] = _text(raw.get("abstract"), "abstract", max_length=20000) or match.get("abstract", "")
                    match["source"] = _text(raw.get("source"), "source") or match.get("source", "")
                    match["last_seen_at"] = timestamp
                    match["updated_at"] = timestamp
                    match.setdefault("observations", []).append({
                        "source_trace": copy.deepcopy(source_trace or {}),
                        "observed_at": timestamp,
                    })
                    if imported:
                        match["status"] = "IMPORTED"
                        match["imported_literature_id"] = imported["id"]
                    saved.append(copy.deepcopy(match))
                    continue

                candidate = {
                    "id": uid("rcand"),
                    "schema": "uos.research.literature-candidate.v1",
                    "project_id": project_id,
                    "title": title,
                    "authors": _strings(raw.get("authors"), "authors"),
                    "publication_date": _text(raw.get("publication_date"), "publication_date"),
                    "arxiv_id": arxiv_id,
                    "arxiv_version": _text(raw.get("arxiv_version"), "arxiv_version"),
                    "doi": doi,
                    "url": _text(raw.get("url"), "url"),
                    "abstract": _text(raw.get("abstract"), "abstract", max_length=20000),
                    "source": _text(raw.get("source"), "source"),
                    "status": "IMPORTED" if imported else "DISCOVERED",
                    "imported_literature_id": imported["id"] if imported else "",
                    "source_trace": copy.deepcopy(source_trace or {}),
                    "observations": [{
                        "source_trace": copy.deepcopy(source_trace or {}),
                        "observed_at": timestamp,
                    }],
                    "first_seen_at": timestamp,
                    "last_seen_at": timestamp,
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
                state.setdefault("literature_candidates", []).append(candidate)
                saved.append(copy.deepcopy(candidate))
            return saved

        result, _ = self.storage.mutate(
            mutate,
            lambda saved, _state: {
                "event_type": "research.literature_candidates.recorded",
                "project_id": project_id,
                "payload": {
                    "count": len(saved),
                    "candidate_ids": [row["id"] for row in saved],
                },
            },
        )
        return result

    def add_literature(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            title = _text(payload.get("title"), "title", required=True, max_length=500)
            doi = _normalize_doi(payload.get("doi", ""))
            arxiv_id = _normalize_arxiv(payload.get("arxiv_id", ""))
            title_key = _normalize_title(title)
            existing = next(
                (
                    row
                    for row in state["literature"]
                    if row.get("project_id") == project_id
                    and (
                        (doi and _normalize_doi(row.get("doi", "")) == doi)
                        or (arxiv_id and _normalize_arxiv(row.get("arxiv_id", "")) == arxiv_id)
                        or (title_key and _normalize_title(row.get("title", "")) == title_key)
                    )
                ),
                None,
            )
            timestamp = now_iso()
            if existing:
                version = {
                    "arxiv_version": _text(payload.get("arxiv_version"), "arxiv_version"),
                    "title": title,
                    "url": _text(payload.get("url"), "url"),
                    "source_state": _enum(
                        payload.get("source_state"),
                        SOURCE_STATES,
                        "source_state",
                        existing.get("source_state", "DISCOVERED"),
                    ),
                    "observed_at": timestamp,
                }
                if version["arxiv_version"] not in {
                    row.get("arxiv_version") for row in existing.get("versions", [])
                }:
                    existing.setdefault("versions", []).append(version)
                for key in (
                    "venue",
                    "url",
                    "cairn_ref",
                    "pdf_ref",
                    "license_or_access",
                    "abstract",
                    "publication_status",
                    "status_evidence_url",
                    "extraction_limitations",
                ):
                    if key in payload:
                        existing[key] = (
                            _strings(payload.get(key), key)
                            if key == "extraction_limitations"
                            else _text(payload.get(key), key)
                        )
                if payload.get("publication_status"):
                    existing["publication_status"] = _enum(
                        payload.get("publication_status"),
                        {
                            "UNKNOWN",
                            "PREPRINT",
                            "UNDER_REVIEW",
                            "ACCEPTED_CONFERENCE",
                            "PEER_REVIEWED_PUBLISHED",
                        },
                        "publication_status",
                    )
                _link_imported_candidates(state, existing, timestamp)
                existing["updated_at"] = timestamp
                return copy.deepcopy(existing)
            source_state = _enum(
                payload.get("source_state"),
                SOURCE_STATES,
                "source_state",
                "DISCOVERED",
            )
            row = {
                "id": uid("rlit"),
                "schema": "uos.research.literature.v1",
                "project_id": project_id,
                "title": title,
                "authors": _strings(payload.get("authors"), "authors"),
                "publication_date": _text(payload.get("publication_date"), "publication_date"),
                "year": int(payload.get("year") or 0),
                "venue": _text(payload.get("venue"), "venue", max_length=500),
                "publication_status": _enum(
                    payload.get("publication_status"),
                    {
                        "UNKNOWN",
                        "PREPRINT",
                        "UNDER_REVIEW",
                        "ACCEPTED_CONFERENCE",
                        "PEER_REVIEWED_PUBLISHED",
                    },
                    "publication_status",
                    "UNKNOWN",
                ),
                "status_evidence_url": _text(
                    payload.get("status_evidence_url"), "status_evidence_url"
                ),
                "doi": doi,
                "arxiv_id": arxiv_id,
                "arxiv_version": _text(payload.get("arxiv_version"), "arxiv_version"),
                "url": _text(payload.get("url"), "url"),
                "cairn_ref": _text(payload.get("cairn_ref"), "cairn_ref"),
                "pdf_ref": _text(payload.get("pdf_ref"), "pdf_ref"),
                "source_state": source_state,
                "license_or_access": _text(
                    payload.get("license_or_access"), "license_or_access"
                ),
                "abstract": _text(payload.get("abstract"), "abstract", max_length=20000),
                "extraction_limitations": _strings(
                    payload.get("extraction_limitations"), "extraction_limitations"
                ),
                "date_inspected": "",
                "notes": {},
                "notes_history": [],
                "versions": [{
                    "arxiv_version": _text(payload.get("arxiv_version"), "arxiv_version"),
                    "title": title,
                    "url": _text(payload.get("url"), "url"),
                    "source_state": source_state,
                    "observed_at": timestamp,
                }],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["literature"].append(row)
            _link_imported_candidates(state, row, timestamp)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.literature.upserted",
                "project_id": row["project_id"],
                "payload": {
                    "literature_id": row["id"],
                    "source_state": row["source_state"],
                    "arxiv_id": row.get("arxiv_id", ""),
                    "doi": row.get("doi", ""),
                },
            },
        )
        return result

    def record_literature_notes(self, literature_id: str, payload: dict) -> dict:
        notes = payload.get("notes") if isinstance(payload.get("notes"), dict) else {}
        required_refs = notes.get("page_section_refs")
        if not isinstance(required_refs, list) or not required_refs:
            raise ResearchValidationError(
                "at least one page/section reference is required for inspected notes"
            )

        def mutate(state):
            row = _find(state["literature"], literature_id)
            if not row:
                raise ResearchNotFound("Literature record not found")
            timestamp = now_iso()
            if row.get("notes"):
                row.setdefault("notes_history", []).append(copy.deepcopy(row["notes"]))
            row["notes"] = copy.deepcopy(notes)
            row["source_state"] = "NOTES_CREATED"
            row["date_inspected"] = timestamp
            row["updated_at"] = timestamp
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.literature.notes_recorded",
                "project_id": row["project_id"],
                "payload": {
                    "literature_id": row["id"],
                    "reference_count": len(required_refs),
                },
            },
        )
        return result

    def update_literature_reading(self, literature_id: str, payload: dict) -> dict:
        allowed = {
            "status",
            "priority",
            "chinese_summary",
            "motivation",
            "baselines",
            "metrics",
            "relevance_summary",
            "reading_sections",
            "user_notes",
            "user_questions",
            "affected_question_refs",
        }
        unknown = set(payload) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown literature reading fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = _find(state["literature"], literature_id)
            if not row:
                raise ResearchNotFound("Literature record not found")
            if row.get("reading"):
                row.setdefault("reading_history", []).append(
                    copy.deepcopy(row["reading"])
                )
            reading = copy.deepcopy(row.get("reading") or {})
            if "status" in payload:
                reading["status"] = _enum(
                    payload.get("status"),
                    READING_STATUSES,
                    "status",
                    "TO_READ",
                )
            if "priority" in payload:
                reading["priority"] = _enum(
                    payload.get("priority"),
                    {"TIER_A", "TIER_B", "TIER_C", "UNRANKED"},
                    "priority",
                    "UNRANKED",
                )
            for key in ("chinese_summary", "motivation", "relevance_summary", "user_notes"):
                if key in payload:
                    reading[key] = _text(
                        payload.get(key),
                        key,
                        max_length=30000,
                    )
            for key in ("baselines", "metrics", "user_questions", "affected_question_refs"):
                if key in payload:
                    reading[key] = _strings(payload.get(key), key)
            if "reading_sections" in payload:
                sections = payload.get("reading_sections")
                if not isinstance(sections, list):
                    raise ResearchValidationError("reading_sections must be a list")
                known_locations = {
                    str(item.get("location") or "")
                    for item in (row.get("notes") or {}).get("page_section_refs", [])
                }
                cleaned = []
                for item in sections:
                    if not isinstance(item, dict):
                        raise ResearchValidationError(
                            "each reading section must be an object"
                        )
                    location = _text(item.get("location"), "location", required=True)
                    if known_locations and not any(
                        location == stored
                        or location.startswith(f"{stored}: ")
                        for stored in known_locations
                    ):
                        raise ResearchValidationError(
                            f"reading section location is not in stored paper notes: {location}"
                        )
                    cleaned.append(
                        {
                            "location": location,
                            "why_it_matters": _text(
                                item.get("why_it_matters"), "why_it_matters"
                            ),
                            "main_claim": _text(
                                item.get("main_claim"), "main_claim"
                            ),
                            "figure_or_table": _text(
                                item.get("figure_or_table"), "figure_or_table"
                            ),
                            "questions": _strings(
                                item.get("questions"), "questions"
                            ),
                            "affects_question_refs": _strings(
                                item.get("affects_question_refs"),
                                "affects_question_refs",
                            ),
                            "counterarguments": _strings(
                                item.get("counterarguments"), "counterarguments"
                            ),
                            "required_output": _text(
                                item.get("required_output"), "required_output"
                            ),
                        }
                    )
                reading["reading_sections"] = cleaned
            reading["updated_at"] = now_iso()
            reading.setdefault("status", "TO_READ")
            reading.setdefault("priority", "UNRANKED")
            row["reading"] = reading
            row["updated_at"] = reading["updated_at"]
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.literature.reading_updated",
                "project_id": row["project_id"],
                "payload": {
                    "literature_id": row["id"],
                    "reading_status": row["reading"]["status"],
                    "priority": row["reading"]["priority"],
                },
            },
        )
        return result

    def create_claim(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            timestamp = now_iso()
            row = {
                "id": uid("rclaim"),
                "schema": "uos.research.claim.v1",
                "project_id": project_id,
                "text": _text(payload.get("text"), "text", required=True),
                "supporting_literature_refs": _strings(
                    payload.get("supporting_literature_refs"),
                    "supporting_literature_refs",
                ),
                "contradicting_literature_refs": _strings(
                    payload.get("contradicting_literature_refs"),
                    "contradicting_literature_refs",
                ),
                "supporting_page_refs": _strings(
                    payload.get("supporting_page_refs"), "supporting_page_refs"
                ),
                "contradicting_page_refs": _strings(
                    payload.get("contradicting_page_refs"), "contradicting_page_refs"
                ),
                "experiment_run_refs": _strings(
                    payload.get("experiment_run_refs"), "experiment_run_refs"
                ),
                "evidence_quality": _enum(
                    payload.get("evidence_quality"),
                    {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                    "evidence_quality",
                    "UNKNOWN",
                ),
                "confidence": _enum(
                    payload.get("confidence"),
                    {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                    "confidence",
                    "UNKNOWN",
                ),
                "uncertainty": _text(payload.get("uncertainty"), "uncertainty"),
                "synthesis_origin": _enum(
                    payload.get("synthesis_origin"),
                    {"USER", "AGENT", "MIXED"},
                    "synthesis_origin",
                    "USER",
                ),
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["claims"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.claim.created",
                "project_id": row["project_id"],
                "payload": {"claim_id": row["id"]},
            },
        )
        return result

    def create_question(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            timestamp = now_iso()
            row = {
                "id": uid("rq"),
                "schema": "uos.research.question.v1",
                "project_id": project_id,
                "text": _text(payload.get("text"), "text", required=True, max_length=4000),
                "background": _text(payload.get("background"), "background"),
                "motivation": _text(payload.get("motivation"), "motivation"),
                "related_literature_refs": _strings(
                    payload.get("related_literature_refs"), "related_literature_refs"
                ),
                "supporting_literature_refs": _strings(
                    payload.get("supporting_literature_refs"),
                    "supporting_literature_refs",
                ),
                "contradicting_literature_refs": _strings(
                    payload.get("contradicting_literature_refs"),
                    "contradicting_literature_refs",
                ),
                "existing_approaches": _strings(
                    payload.get("existing_approaches"), "existing_approaches"
                ),
                "candidate_gap": _text(payload.get("candidate_gap"), "candidate_gap"),
                "importance": _enum(
                    payload.get("importance"),
                    {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                    "importance",
                    "UNKNOWN",
                ),
                "feasibility": _enum(
                    payload.get("feasibility"),
                    {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                    "feasibility",
                    "UNKNOWN",
                ),
                "required_resources": _strings(
                    payload.get("required_resources"), "required_resources"
                ),
                "expected_contribution": _text(
                    payload.get("expected_contribution"), "expected_contribution"
                ),
                "alternative_explanations": _strings(
                    payload.get("alternative_explanations"), "alternative_explanations"
                ),
                "scorecard": copy.deepcopy(
                    payload.get("scorecard")
                    if isinstance(payload.get("scorecard"), dict)
                    else {}
                ),
                "score_rationale": _text(
                    payload.get("score_rationale"), "score_rationale"
                ),
                "prior_work_overlap": _text(
                    payload.get("prior_work_overlap"), "prior_work_overlap"
                ),
                "dataset_fit": _text(payload.get("dataset_fit"), "dataset_fit"),
                "baseline_fit": _text(
                    payload.get("baseline_fit"), "baseline_fit"
                ),
                "recommended": bool(payload.get("recommended")),
                "status": _enum(
                    payload.get("status"),
                    QUESTION_STATUSES,
                    "status",
                    "CANDIDATE",
                ),
                "version": 1,
                "version_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["questions"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.question.created",
                "project_id": row["project_id"],
                "payload": {"question_id": row["id"], "version": row["version"]},
            },
        )
        return result

    def update_question(self, question_id: str, patch: dict) -> dict:
        allowed = {
            "text",
            "background",
            "motivation",
            "related_literature_refs",
            "supporting_literature_refs",
            "contradicting_literature_refs",
            "existing_approaches",
            "candidate_gap",
            "importance",
            "feasibility",
            "required_resources",
            "expected_contribution",
            "alternative_explanations",
            "scorecard",
            "score_rationale",
            "prior_work_overlap",
            "dataset_fit",
            "baseline_fit",
            "recommended",
            "status",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown question fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = _find(state["questions"], question_id)
            if not row:
                raise ResearchNotFound("Research question not found")
            row.setdefault("version_history", []).append({
                "version": row.get("version", 1),
                "snapshot": copy.deepcopy({
                    key: row.get(key)
                    for key in allowed
                }),
                "replaced_at": now_iso(),
            })
            for key, value in patch.items():
                if key in {
                    "related_literature_refs",
                    "supporting_literature_refs",
                    "contradicting_literature_refs",
                    "existing_approaches",
                    "required_resources",
                    "alternative_explanations",
                }:
                    row[key] = _strings(value, key)
                elif key in {"score_rationale", "dataset_fit", "baseline_fit"}:
                    row[key] = _text(value, key)
                elif key == "scorecard":
                    if value is not None and not isinstance(value, dict):
                        raise ResearchValidationError("scorecard must be an object")
                    row[key] = copy.deepcopy(value or {})
                elif key == "recommended":
                    row[key] = bool(value)
                elif key in {"importance", "feasibility"}:
                    row[key] = _enum(
                        value,
                        {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                        key,
                    )
                elif key == "status":
                    row[key] = _enum(value, QUESTION_STATUSES, key)
                else:
                    row[key] = _text(value, key, required=key == "text")
            row["version"] = int(row.get("version") or 1) + 1
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.question.updated",
                "project_id": row["project_id"],
                "payload": {
                    "question_id": row["id"],
                    "version": row["version"],
                    "fields": sorted(patch),
                },
            },
        )
        return result

    def create_gap(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            timestamp = now_iso()
            row = {
                "id": uid("rgap"),
                "schema": "uos.research.gap.v1",
                "project_id": project_id,
                "question_id": _text(payload.get("question_id"), "question_id"),
                "statement": _text(payload.get("statement"), "statement", required=True),
                "inspected_literature_refs": _strings(
                    payload.get("inspected_literature_refs"),
                    "inspected_literature_refs",
                ),
                "what_papers_accomplished": _text(
                    payload.get("what_papers_accomplished"),
                    "what_papers_accomplished",
                    required=True,
                ),
                "observed_limitation": _text(
                    payload.get("observed_limitation"),
                    "observed_limitation",
                    required=True,
                ),
                "supporting_evidence": _strings(
                    payload.get("supporting_evidence"), "supporting_evidence"
                ),
                "contradicting_evidence": _strings(
                    payload.get("contradicting_evidence"), "contradicting_evidence"
                ),
                "additional_searches_needed": _strings(
                    payload.get("additional_searches_needed"),
                    "additional_searches_needed",
                ),
                "why_worth_pursuing": _text(
                    payload.get("why_worth_pursuing"), "why_worth_pursuing"
                ),
                "status": _enum(
                    payload.get("status"),
                    GAP_STATUSES,
                    "status",
                    "CANDIDATE_GAP",
                ),
                "version": 1,
                "version_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["gaps"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.gap.created",
                "project_id": row["project_id"],
                "payload": {"gap_id": row["id"], "status": row["status"]},
            },
        )
        return result

    def update_gap(self, gap_id: str, patch: dict) -> dict:
        allowed = {
            "question_id",
            "statement",
            "inspected_literature_refs",
            "what_papers_accomplished",
            "observed_limitation",
            "supporting_evidence",
            "contradicting_evidence",
            "additional_searches_needed",
            "why_worth_pursuing",
            "status",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown gap fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = _find(state["gaps"], gap_id)
            if not row:
                raise ResearchNotFound("Research gap not found")
            row.setdefault("version_history", []).append({
                "version": int(row.get("version") or 1),
                "snapshot": copy.deepcopy({key: row.get(key) for key in allowed}),
                "replaced_at": now_iso(),
            })
            for key, value in patch.items():
                if key in {
                    "inspected_literature_refs",
                    "supporting_evidence",
                    "contradicting_evidence",
                    "additional_searches_needed",
                }:
                    row[key] = _strings(value, key)
                elif key == "status":
                    row[key] = _enum(value, GAP_STATUSES, key)
                else:
                    row[key] = _text(
                        value,
                        key,
                        required=key in {"statement", "observed_limitation"},
                    )
            row["version"] = int(row.get("version") or 1) + 1
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.gap.updated",
                "project_id": row["project_id"],
                "payload": {
                    "gap_id": row["id"],
                    "status": row["status"],
                    "version": row["version"],
                },
            },
        )
        return result

    def create_hypothesis(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            timestamp = now_iso()
            row = {
                "id": uid("rhyp"),
                "schema": "uos.research.hypothesis.v1",
                "project_id": project_id,
                "question_id": _text(payload.get("question_id"), "question_id"),
                "statement": _text(payload.get("statement"), "statement", required=True),
                "expected_outcome": _text(
                    payload.get("expected_outcome"), "expected_outcome", required=True
                ),
                "independent_variables": _strings(
                    payload.get("independent_variables"), "independent_variables"
                ),
                "dependent_variables": _strings(
                    payload.get("dependent_variables"), "dependent_variables"
                ),
                "proposed_comparison": _text(
                    payload.get("proposed_comparison"), "proposed_comparison"
                ),
                "falsification_condition": _text(
                    payload.get("falsification_condition"),
                    "falsification_condition",
                    required=True,
                ),
                "alternative_explanations": _strings(
                    payload.get("alternative_explanations"), "alternative_explanations"
                ),
                "required_measurements": _strings(
                    payload.get("required_measurements"), "required_measurements"
                ),
                "resource_feasibility": _enum(
                    payload.get("resource_feasibility"),
                    {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                    "resource_feasibility",
                    "UNKNOWN",
                ),
                "status": _enum(
                    payload.get("status"),
                    HYPOTHESIS_STATUSES,
                    "status",
                    "DRAFT",
                ),
                "version": 1,
                "version_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["hypotheses"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.hypothesis.created",
                "project_id": row["project_id"],
                "payload": {"hypothesis_id": row["id"], "status": row["status"]},
            },
        )
        return result

    def update_hypothesis(self, hypothesis_id: str, patch: dict) -> dict:
        allowed = {
            "question_id",
            "statement",
            "expected_outcome",
            "independent_variables",
            "dependent_variables",
            "proposed_comparison",
            "falsification_condition",
            "alternative_explanations",
            "required_measurements",
            "resource_feasibility",
            "status",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown hypothesis fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = _find(state["hypotheses"], hypothesis_id)
            if not row:
                raise ResearchNotFound("Research hypothesis not found")
            row.setdefault("version_history", []).append({
                "version": int(row.get("version") or 1),
                "snapshot": copy.deepcopy({key: row.get(key) for key in allowed}),
                "replaced_at": now_iso(),
            })
            for key, value in patch.items():
                if key in {
                    "independent_variables",
                    "dependent_variables",
                    "alternative_explanations",
                    "required_measurements",
                }:
                    row[key] = _strings(value, key)
                elif key == "resource_feasibility":
                    row[key] = _enum(
                        value,
                        {"UNKNOWN", "LOW", "MEDIUM", "HIGH"},
                        key,
                    )
                elif key == "status":
                    row[key] = _enum(value, HYPOTHESIS_STATUSES, key)
                else:
                    row[key] = _text(
                        value,
                        key,
                        required=key in {
                            "statement",
                            "expected_outcome",
                            "falsification_condition",
                        },
                    )
            row["version"] = int(row.get("version") or 1) + 1
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.hypothesis.updated",
                "project_id": row["project_id"],
                "payload": {
                    "hypothesis_id": row["id"],
                    "status": row["status"],
                    "version": row["version"],
                },
            },
        )
        return result

    def decide(self, payload: dict) -> dict:
        target_type = str(payload.get("target_type") or "").upper()
        if target_type not in {
            "QUESTION",
            "HYPOTHESIS",
            "PROTOCOL",
            "GAP",
            "DATASET",
            "RUN",
            "RESEARCH_DECISION",
        }:
            raise ResearchValidationError("unsupported decision target")
        target_id = _text(payload.get("target_id"), "target_id", required=target_type != "RESEARCH_DECISION")
        decision = _enum(
            payload.get("decision"),
            {"ACCEPTED", "REJECTED", "SUPERSEDED"},
            "decision",
        )
        reason = _text(payload.get("reason"), "reason", required=True, max_length=4000)
        evidence_refs = copy.deepcopy(payload.get("evidence_refs") or [])
        if not isinstance(evidence_refs, list) or len(evidence_refs) > 50:
            raise ResearchValidationError("evidence_refs must be a bounded list")
        evidence_run_ids = _strings(
            payload.get("evidence_run_ids"), "evidence_run_ids"
        )
        evidence_scope = _text(
            payload.get("evidence_scope"), "evidence_scope", max_length=120
        )
        idempotency_key = _text(
            payload.get("idempotency_key"), "idempotency_key", max_length=180
        )

        def mutate(state):
            if idempotency_key:
                existing = next(
                    (
                        row
                        for row in state.get("decisions", [])
                        if row.get("idempotency_key") == idempotency_key
                    ),
                    None,
                )
                if existing is not None:
                    return copy.deepcopy(existing)
            if target_type == "RESEARCH_DECISION":
                project_id = _text(
                    payload.get("project_id"), "project_id", required=True
                )
                self._project(state, project_id)
                row = {
                    "id": uid("rdec"),
                    "schema": "uos.research.decision.v1",
                    "project_id": project_id,
                    "target_type": target_type,
                    "target_id": target_id or uid("rdec_target"),
                    "decision": decision,
                    "reason": reason,
                    "evidence_refs": evidence_refs,
                    "evidence_run_ids": evidence_run_ids,
                    "evidence_scope": evidence_scope,
                    "idempotency_key": idempotency_key,
                    "decision_maker": _enum(
                        payload.get("decision_maker"),
                        {"USER", "AGENT"},
                        "decision_maker",
                        "USER",
                    ),
                    "created_at": now_iso(),
                }
                state["decisions"].append(row)
                return copy.deepcopy(row)
            mapping = {
                "QUESTION": ("questions", QUESTION_STATUSES),
                "HYPOTHESIS": ("hypotheses", HYPOTHESIS_STATUSES),
                "PROTOCOL": ("protocols", PROTOCOL_STATUSES),
                "GAP": ("gaps", GAP_STATUSES),
                "DATASET": ("datasets", set()),
                "RUN": ("runs", RUN_STATUSES),
            }
            collection_name, _allowed = mapping[target_type]
            target = _find(state[collection_name], target_id)
            if not target:
                raise ResearchNotFound("Research decision target not found")
            if target_type == "DATASET":
                if decision == "ACCEPTED":
                    if str(payload.get("approval_token") or "") != DATASET_APPROVAL_TOKEN:
                        raise ResearchValidationError(
                            "dataset approval token does not match the frozen SHA-256"
                        )
                    target["download_gate"] = "DOWNLOAD_APPROVED"
                    target["approval_state"] = "DOWNLOAD_APPROVED"
                elif decision == "REJECTED":
                    target["download_gate"] = "WAITING_FOR_DATASET_APPROVAL"
                    target["approval_state"] = "REJECTED"
                else:
                    raise ResearchValidationError(
                        "dataset decision supports ACCEPTED or REJECTED"
                    )
            elif target_type == "RUN":
                if decision != "ACCEPTED":
                    target["execution_approval"] = "REJECTED"
                else:
                    if str(payload.get("approval_token") or "") != RUN_APPROVAL_TOKEN:
                        raise ResearchValidationError(
                            "experiment approval token does not match the frozen protocol"
                        )
                    protocol = _find(state["protocols"], target.get("protocol_id", ""))
                    if not protocol:
                        raise ResearchNotFound("Run protocol not found")
                    dataset = _find(
                        state["datasets"], protocol.get("dataset_ref", "")
                    )
                    if not dataset or dataset.get("download_gate") not in DATASET_VERIFIED_GATES:
                        raise ResearchValidationError(
                            "experiment approval requires a hash/schema-verified dataset"
                        )
                    if protocol.get("status") not in {"USER_APPROVED", "READY"}:
                        raise ResearchValidationError(
                            "experiment approval requires an approved protocol"
                        )
                    target["execution_approval"] = "APPROVED"
            else:
                if decision == "ACCEPTED":
                    target["status"] = (
                        "USER_APPROVED"
                        if target_type != "GAP"
                        else "LITERATURE_SUPPORTED_GAP"
                    )
                elif decision == "REJECTED":
                    target["status"] = "USER_REJECTED"
                else:
                    target["status"] = (
                        "SUPERSEDED"
                        if target_type == "QUESTION"
                        else "USER_REJECTED"
                    )
            target["updated_at"] = now_iso()
            row = {
                "id": uid("rdec"),
                "schema": "uos.research.decision.v1",
                "project_id": target.get("project_id", ""),
                "target_type": target_type,
                "target_id": target_id,
                "decision": decision,
                "reason": reason,
                "decision_maker": _enum(
                    payload.get("decision_maker"),
                    {"USER", "AGENT"},
                    "decision_maker",
                    "USER",
                ),
                "created_at": now_iso(),
                "evidence_refs": evidence_refs,
                "evidence_run_ids": evidence_run_ids,
                "evidence_scope": evidence_scope,
                "idempotency_key": idempotency_key,
            }
            if payload.get("approval_token"):
                row["approval_token_kind"] = (
                    "DATASET_SHA256" if target_type == "DATASET" else "RUN_CPU_ONLY"
                )
            state["decisions"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.decision.recorded",
                "project_id": row["project_id"],
                "payload": {
                    "target_type": row["target_type"],
                    "target_id": row["target_id"],
                    "decision": row["decision"],
                },
            },
        )
        return result

    def create_dataset(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            timestamp = now_iso()
            row = {
                "id": uid("rdata"),
                "schema": "uos.research.dataset.v1",
                "project_id": project_id,
                "title": _text(payload.get("title"), "title", required=True, max_length=500),
                "source_url": _text(payload.get("source_url"), "source_url"),
                "license": _text(payload.get("license"), "license", max_length=1000),
                "version": _text(payload.get("version"), "version"),
                "snapshot_date": _text(payload.get("snapshot_date"), "snapshot_date"),
                "sha256": _text(payload.get("sha256"), "sha256").upper(),
                "schema_definition": _text(
                    payload.get("schema_definition"), "schema_definition"
                ),
                "split_definition": _text(
                    payload.get("split_definition"), "split_definition"
                ),
                "preprocessing": _strings(
                    payload.get("preprocessing"), "preprocessing"
                ),
                "exclusions": _strings(payload.get("exclusions"), "exclusions"),
                "privacy_classification": _enum(
                    payload.get("privacy_classification"),
                    {"PUBLIC", "PERSONAL", "SENSITIVE", "UNKNOWN"},
                    "privacy_classification",
                    "UNKNOWN",
                ),
                "source_state": _enum(
                    payload.get("source_state"),
                    SOURCE_STATES,
                    "source_state",
                    "DISCOVERED",
                ),
                "benchmark_role": _enum(
                    payload.get("benchmark_role"),
                    BENCHMARK_ROLES,
                    "benchmark_role",
                    "UNKNOWN",
                ),
                "assessment_status": _enum(
                    payload.get("assessment_status"),
                    {
                        "UNKNOWN",
                        "SUITABLE_PRIMARY",
                        "SUITABLE_LIMITED_PILOT",
                        "SUITABLE_SECONDARY",
                        "FUTURE_EXTENSION",
                        "NOT_FEASIBLE_CURRENTLY",
                    },
                    "assessment_status",
                    "UNKNOWN",
                ),
                "assessment_reason": _text(
                    payload.get("assessment_reason"), "assessment_reason"
                ),
                "record_count": max(0, int(payload.get("record_count") or 0)),
                "size_bytes": max(0, int(payload.get("size_bytes") or 0)),
                "question_type_distribution": copy.deepcopy(
                    payload.get("question_type_distribution")
                    if isinstance(payload.get("question_type_distribution"), dict)
                    else {}
                ),
                "limitations": _strings(payload.get("limitations"), "limitations"),
                "record_version": 1,
                "version_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            state["datasets"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.dataset.created",
                "project_id": row["project_id"],
                "payload": {"dataset_id": row["id"], "source_state": row["source_state"]},
            },
        )
        return result

    def update_dataset(self, dataset_id: str, patch: dict) -> dict:
        allowed = {
            "title",
            "source_url",
            "license",
            "version",
            "snapshot_date",
            "sha256",
            "schema_definition",
            "split_definition",
            "preprocessing",
            "exclusions",
            "privacy_classification",
            "source_state",
            "benchmark_role",
            "assessment_status",
            "assessment_reason",
            "record_count",
            "size_bytes",
            "question_type_distribution",
            "limitations",
            "download_gate",
            "expected_snapshot",
            "download_preflight_status",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown dataset fields: {', '.join(sorted(unknown))}"
            )

        def mutate(state):
            row = _find(state["datasets"], dataset_id)
            if not row:
                raise ResearchNotFound("Research dataset not found")
            row.setdefault("version_history", []).append({
                "record_version": int(row.get("record_version") or 1),
                "snapshot": copy.deepcopy({key: row.get(key) for key in allowed}),
                "replaced_at": now_iso(),
            })
            for key, value in patch.items():
                if key in {"preprocessing", "exclusions", "limitations"}:
                    row[key] = _strings(value, key)
                elif key == "privacy_classification":
                    row[key] = _enum(
                        value,
                        {"PUBLIC", "PERSONAL", "SENSITIVE", "UNKNOWN"},
                        key,
                    )
                elif key == "source_state":
                    row[key] = _enum(value, SOURCE_STATES, key)
                elif key == "benchmark_role":
                    row[key] = _enum(value, BENCHMARK_ROLES, key)
                elif key == "assessment_status":
                    row[key] = _enum(
                        value,
                        {
                            "UNKNOWN",
                            "SUITABLE_PRIMARY",
                            "SUITABLE_LIMITED_PILOT",
                            "SUITABLE_SECONDARY",
                            "FUTURE_EXTENSION",
                            "NOT_FEASIBLE_CURRENTLY",
                        },
                        key,
                    )
                elif key in {"record_count", "size_bytes"}:
                    row[key] = max(0, int(value or 0))
                elif key == "question_type_distribution":
                    if value is not None and not isinstance(value, dict):
                        raise ResearchValidationError(
                            "question_type_distribution must be an object"
                        )
                    row[key] = copy.deepcopy(value or {})
                elif key in {
                    "download_gate",
                    "expected_snapshot",
                    "download_preflight_status",
                }:
                    row[key] = _text(value, key)
                elif key == "sha256":
                    row[key] = _text(value, key).upper()
                else:
                    row[key] = _text(value, key, required=key == "title")
            row["record_version"] = int(row.get("record_version") or 1) + 1
            row["updated_at"] = now_iso()
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.dataset.updated",
                "project_id": row["project_id"],
                "payload": {
                    "dataset_id": row["id"],
                    "benchmark_role": row["benchmark_role"],
                    "assessment_status": row["assessment_status"],
                    "record_version": row["record_version"],
                },
            },
        )
        return result

    def create_protocol(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            timestamp = now_iso()
            row = {
                "id": uid("rprot"),
                "schema": "uos.research.protocol.v1",
                "project_id": project_id,
                "question_id": _text(payload.get("question_id"), "question_id"),
                "hypothesis_id": _text(payload.get("hypothesis_id"), "hypothesis_id"),
                "objective": _text(payload.get("objective"), "objective", required=True),
                "dataset_ref": _text(payload.get("dataset_ref"), "dataset_ref"),
                "dataset_version": _text(
                    payload.get("dataset_version"), "dataset_version"
                ),
                "dataset_license": _text(
                    payload.get("dataset_license"), "dataset_license"
                ),
                "split": _text(payload.get("split"), "split"),
                "baselines": _strings(payload.get("baselines"), "baselines"),
                "proposed_methods": _strings(
                    payload.get("proposed_methods"), "proposed_methods"
                ),
                "control_variables": _strings(
                    payload.get("control_variables"), "control_variables"
                ),
                "independent_variables": _strings(
                    payload.get("independent_variables"), "independent_variables"
                ),
                "dependent_variables": _strings(
                    payload.get("dependent_variables"), "dependent_variables"
                ),
                "metrics": _strings(payload.get("metrics"), "metrics"),
                "random_seeds": [
                    int(seed) for seed in (payload.get("random_seeds") or [])
                ],
                "repetition_count": max(1, int(payload.get("repetition_count") or 1)),
                "expected_result": _text(
                    payload.get("expected_result"), "expected_result"
                ),
                "stopping_conditions": _strings(
                    payload.get("stopping_conditions"), "stopping_conditions"
                ),
                "resource_estimate": _text(
                    payload.get("resource_estimate"), "resource_estimate"
                ),
                "reader_requirement": _text(
                    payload.get("reader_requirement"), "reader_requirement"
                ),
                "estimated_cost": _text(
                    payload.get("estimated_cost"), "estimated_cost"
                ),
                "execution_prerequisites": _strings(
                    payload.get("execution_prerequisites"), "execution_prerequisites"
                ),
                "sample_plan": _text(payload.get("sample_plan"), "sample_plan"),
                "limitations": _strings(payload.get("limitations"), "limitations"),
                "validity_risks": _strings(
                    payload.get("validity_risks"), "validity_risks"
                ),
                "mandatory_validity_checks": _strings(
                    payload.get("mandatory_validity_checks"),
                    "mandatory_validity_checks",
                ),
                "implementation_status": _text(
                    payload.get("implementation_status"), "implementation_status"
                ),
                "preflight_status": _text(
                    payload.get("preflight_status"), "preflight_status"
                ),
                "dataset_gate": _text(
                    payload.get("dataset_gate"), "dataset_gate"
                ),
                "approval_gate": _text(
                    payload.get("approval_gate"), "approval_gate"
                ),
                "retrieval_methods": _strings(
                    payload.get("retrieval_methods"), "retrieval_methods"
                ),
                "implementation_metadata": copy.deepcopy(
                    payload.get("implementation_metadata") or {}
                ),
                "protocol_hash": _text(
                    payload.get("protocol_hash"), "protocol_hash"
                ).upper(),
                "status": _enum(
                    payload.get("status"),
                    PROTOCOL_STATUSES,
                    "status",
                    "DRAFT",
                ),
                "version": 1,
                "version_history": [],
                "created_at": timestamp,
                "updated_at": timestamp,
            }
            if row["status"] not in {"DRAFT", "BLOCKED"}:
                raise ResearchValidationError(
                    "a protocol must be created as DRAFT or BLOCKED and approved by a user decision"
                )
            if row["status"] == "READY" and not row["dataset_ref"]:
                raise ResearchValidationError(
                    "a READY protocol requires a real dataset reference"
                )
            state["protocols"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.protocol.created",
                "project_id": row["project_id"],
                "payload": {
                    "protocol_id": row["id"],
                    "status": row["status"],
                    "version": row["version"],
                },
            },
        )
        return result

    def update_protocol(self, protocol_id: str, patch: dict) -> dict:
        allowed = {
            "status",
            "question_id",
            "hypothesis_id",
            "objective",
            "dataset_ref",
            "dataset_version",
            "dataset_license",
            "split",
            "baselines",
            "proposed_methods",
            "control_variables",
            "independent_variables",
            "dependent_variables",
            "metrics",
            "random_seeds",
            "repetition_count",
            "expected_result",
            "stopping_conditions",
            "resource_estimate",
            "reader_requirement",
            "estimated_cost",
            "execution_prerequisites",
            "sample_plan",
            "limitations",
            "validity_risks",
            "mandatory_validity_checks",
            "implementation_status",
            "preflight_status",
            "approval_gate",
            "retrieval_methods",
            "implementation_metadata",
            "protocol_hash",
            "dataset_gate",
        }
        unknown = set(patch) - allowed
        if unknown:
            raise ResearchValidationError(
                f"unknown protocol fields: {', '.join(sorted(unknown))}"
            )
        has_status = "status" in patch
        status = (
            _enum(patch.get("status"), PROTOCOL_STATUSES, "status")
            if has_status
            else ""
        )
        if has_status and status not in {"DRAFT", "READY"}:
            raise ResearchValidationError(
                "protocol update supports DRAFT or READY; approvals use a USER decision"
            )

        def mutate(state):
            protocol = _find(state["protocols"], protocol_id)
            if not protocol:
                raise ResearchNotFound("Experiment protocol not found")
            if has_status and status == "READY":
                approved = any(
                    row.get("target_type") == "PROTOCOL"
                    and row.get("target_id") == protocol_id
                    and row.get("decision") == "ACCEPTED"
                    and row.get("decision_maker") == "USER"
                    for row in state.get("decisions", [])
                )
                if not approved:
                    raise ResearchValidationError(
                        "a READY protocol requires an accepted USER decision"
                    )
                if not protocol.get("dataset_ref"):
                    raise ResearchValidationError(
                        "a READY protocol requires a real dataset reference"
                    )
            protocol.setdefault("version_history", []).append({
                "version": int(protocol.get("version") or 1),
                "status": protocol.get("status"),
                "replaced_at": now_iso(),
            })
            for key, value in patch.items():
                if key == "status":
                    protocol[key] = status
                elif key in {
                    "baselines",
                    "proposed_methods",
                    "control_variables",
                    "independent_variables",
                    "dependent_variables",
                    "metrics",
                    "stopping_conditions",
                    "execution_prerequisites",
                    "limitations",
                    "validity_risks",
                    "mandatory_validity_checks",
                }:
                    protocol[key] = _strings(value, key)
                elif key == "random_seeds":
                    protocol[key] = [int(seed) for seed in (value or [])]
                elif key == "repetition_count":
                    protocol[key] = max(1, int(value or 1))
                elif key == "retrieval_methods":
                    protocol[key] = _strings(value, key)
                elif key == "implementation_metadata":
                    if value is not None and not isinstance(value, dict):
                        raise ResearchValidationError(
                            "implementation_metadata must be an object"
                        )
                    protocol[key] = copy.deepcopy(value or {})
                else:
                    protocol[key] = _text(
                        value,
                        key,
                        required=key in {"objective", "expected_result"},
                    )
            protocol["version"] = int(protocol.get("version") or 1) + 1
            protocol["updated_at"] = now_iso()
            return copy.deepcopy(protocol)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.protocol.updated",
                "project_id": row["project_id"],
                "payload": {
                    "protocol_id": row["id"],
                    "status": row["status"],
                    "version": row["version"],
                },
            },
        )
        return result

    def record_run(self, payload: dict) -> dict:
        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            protocol_id = _text(payload.get("protocol_id"), "protocol_id", required=True)
            protocol = _find(state["protocols"], protocol_id)
            if not protocol:
                raise ResearchNotFound("Experiment protocol not found")
            timestamp = now_iso()
            row = {
                "id": uid("rrun"),
                "schema": "uos.research.run.v1",
                "project_id": project_id,
                "protocol_id": protocol_id,
                "protocol_version": int(protocol.get("version") or 1),
                "protocol_hash": _text(
                    payload.get("protocol_hash") or protocol.get("protocol_hash"),
                    "protocol_hash",
                ).upper(),
                "plan_class": _text(
                    payload.get("plan_class")
                    or (payload.get("configuration") or {}).get("plan_class"),
                    "plan_class",
                ),
                "execution_approval": _text(
                    payload.get("execution_approval"),
                    "execution_approval",
                ),
                "monitor_phase": _text(
                    payload.get("monitor_phase")
                    or (payload.get("configuration") or {}).get("monitor_phase"),
                    "monitor_phase",
                ),
                "current_fold": payload.get("current_fold"),
                "completed_queries": payload.get("completed_queries"),
                "last_updated_at": _text(
                    payload.get("last_updated_at"), "last_updated_at"
                ),
                "code_repository": _text(
                    payload.get("code_repository"), "code_repository"
                ),
                "git_commit": _text(payload.get("git_commit"), "git_commit"),
                "dirty_diff_sha256": _text(
                    payload.get("dirty_diff_sha256"), "dirty_diff_sha256"
                ).upper(),
                "dataset_snapshot_sha256": _text(
                    payload.get("dataset_snapshot_sha256"),
                    "dataset_snapshot_sha256",
                ).upper(),
                "environment": _text(payload.get("environment"), "environment"),
                "hardware": _text(payload.get("hardware"), "hardware"),
                "configuration": copy.deepcopy(payload.get("configuration") or {}),
                "random_seeds": [
                    int(seed) for seed in (payload.get("random_seeds") or [])
                ],
                "command": _text(payload.get("command"), "command"),
                "started_at": _text(payload.get("started_at"), "started_at"),
                "ended_at": _text(payload.get("ended_at"), "ended_at"),
                "status": _enum(
                    payload.get("status"),
                    RUN_STATUSES,
                    "status",
                    "PLANNED",
                ),
                "exit_status": _text(payload.get("exit_status"), "exit_status"),
                "log_ref": _text(payload.get("log_ref"), "log_ref"),
                "artifact_refs": _strings(
                    payload.get("artifact_refs"), "artifact_refs"
                ),
                "artifact_hashes": copy.deepcopy(payload.get("artifact_hashes") or {}),
                "metrics": copy.deepcopy(payload.get("metrics") or {}),
                "deviations": _strings(payload.get("deviations"), "deviations"),
                "reproduction_of": _text(
                    payload.get("reproduction_of"), "reproduction_of"
                ),
                "reproduction_status": _enum(
                    payload.get("reproduction_status"),
                    {
                        "NOT_ATTEMPTED",
                        "MATCH_EXACT",
                        "MATCH_WITHIN_TOLERANCE",
                        "DIFFERS_MATERIALLY",
                        "COULD_NOT_REPRODUCE",
                    },
                    "reproduction_status",
                    "NOT_ATTEMPTED",
                ),
                "config_hash": _hash_json(payload.get("configuration") or {}),
                "created_at": timestamp,
            }
            if row["status"] in {"COMPLETED", "FAILED"} and not row["log_ref"]:
                raise ResearchValidationError(
                    "completed or failed runs require a log reference"
                )
            state["runs"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.run.recorded",
                "project_id": row["project_id"],
                "payload": {
                    "run_id": row["id"],
                    "protocol_id": row["protocol_id"],
                    "status": row["status"],
                },
            },
        )
        return result

    def record_parallel_experiment_result(self, payload: dict) -> dict:
        """Record the final outcome of a TEST_ONLY parallel fixture experiment.

        Idempotent by ``job_id`` within the project.  Only relative artifact
        references are accepted (no machine absolute paths).
        """
        if not isinstance(payload, dict):
            raise ResearchValidationError("parallel experiment payload must be an object")
        job_id = _text(payload.get("job_id"), "job_id", required=True, max_length=128)
        status = _enum(
            payload.get("status"),
            {"COMPLETED", "FAILED", "CANCELLED", "BLOCKED"},
            "status",
            "COMPLETED",
        )
        log_ref = _text(payload.get("log_ref"), "log_ref", max_length=500)
        if status in {"COMPLETED", "FAILED"} and not log_ref:
            raise ResearchValidationError(
                "completed or failed runs require a log reference"
            )
        artifact_refs = _strings(payload.get("artifact_refs"), "artifact_refs")
        for ref in artifact_refs:
            if ":" in ref or ref.startswith(("/", "\\")) or ".." in ref:
                raise ResearchValidationError("artifact_refs must be relative names")

        def mutate(state):
            project_id = str(payload.get("project_id") or "")
            self._project(state, project_id)
            for existing in state.get("runs", []):
                config = existing.get("configuration") or {}
                if (
                    existing.get("project_id") == project_id
                    and config.get("job_id") == job_id
                ):
                    return copy.deepcopy(existing)
            timestamp = now_iso()
            configuration = copy.deepcopy(payload.get("configuration") or {})
            if not isinstance(configuration, dict):
                raise ResearchValidationError("configuration must be an object")
            configuration["job_id"] = job_id
            configuration.setdefault("fixture_mode", "TEST_ONLY_SYNTHETIC_FIXTURE")
            row = {
                "id": uid("rrun"),
                "schema": "uos.research.run.v1",
                "project_id": project_id,
                "protocol_id": _text(payload.get("protocol_id"), "protocol_id"),
                "protocol_version": 0,
                "protocol_hash": _text(payload.get("protocol_hash"), "protocol_hash").upper(),
                "plan_class": "PARALLEL_FIXTURE",
                "execution_approval": "NOT_REQUIRED_TEST_ONLY_FIXTURE",
                "monitor_phase": status,
                "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
                "label": _text(payload.get("label"), "label", max_length=120),
                "configuration": configuration,
                "random_seeds": [],
                "command": _text(payload.get("command"), "command", max_length=1000),
                "started_at": _text(payload.get("started_at"), "started_at"),
                "ended_at": _text(payload.get("ended_at"), "ended_at"),
                "status": status,
                "exit_status": _text(payload.get("exit_status") or status, "exit_status"),
                "log_ref": log_ref,
                "artifact_refs": artifact_refs,
                "artifact_hashes": copy.deepcopy(payload.get("artifact_hashes") or {}),
                "metrics": copy.deepcopy(payload.get("metrics") or {}),
                "result_status": _text(payload.get("result_status"), "result_status"),
                "deviations": [],
                "reproduction_of": "",
                "reproduction_status": "NOT_ATTEMPTED",
                "config_hash": _hash_json(configuration),
                "created_at": timestamp,
            }
            state["runs"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.run.recorded",
                "project_id": row["project_id"],
                "payload": {
                    "run_id": row["id"],
                    "job_id": job_id,
                    "status": row["status"],
                    "plan_class": "PARALLEL_FIXTURE",
                },
            },
        )
        return result

    def prepare_retrieval_run_plan(self, protocol_id: str) -> dict:
        state = self.storage.load()
        protocol = _find(state["protocols"], protocol_id)
        if not protocol:
            raise ResearchNotFound("Experiment protocol not found")
        if int(protocol.get("version") or 1) != 3:
            raise ResearchValidationError(
                "the current RQ3 run plan must use Protocol v3"
            )
        existing = next(
            (
                row
                for row in reversed(state["runs"])
                if _run_is_current_v3(row, protocol)
            ),
            None,
        )
        if existing:
            return copy.deepcopy(existing)
        dataset = _find(state["datasets"], protocol.get("dataset_ref", ""))
        if not dataset:
            raise ResearchValidationError(
                "Protocol v3 must reference a persisted dataset record"
            )
        config = copy.deepcopy(
            (protocol.get("implementation_metadata") or {}).get("config") or {}
        )
        config.update(
            {
                "plan_class": "CURRENT_V3",
                "protocol_hash": protocol.get("protocol_hash", ""),
                "dataset_id": dataset["id"],
                "dataset_sha256": dataset.get("sha256", ""),
                "dataset_snapshot": dataset.get("expected_snapshot", ""),
                "monitor_phase": "WAITING_FOR_APPROVAL",
            }
        )
        return self.record_run(
            {
                "project_id": protocol["project_id"],
                "protocol_id": protocol["id"],
                "protocol_hash": protocol.get("protocol_hash", ""),
                "plan_class": "CURRENT_V3",
                "dataset_snapshot_sha256": dataset.get("sha256", ""),
                "environment": "LOCAL_CPU_READER_FREE",
                "hardware": "Local CPU only; external GPU not approved",
                "configuration": config,
                "random_seeds": protocol.get("random_seeds") or [],
                "command": (
                    "python run.py research retrieval run "
                    "--dataset <hash-verified-longmemeval-s> "
                    "--approve-token <CPU-only-token> --output <new-run-directory>"
                ),
                "status": "WAITING_FOR_APPROVAL",
                "execution_approval": "NOT_APPROVED",
                "monitor_phase": "WAITING_FOR_APPROVAL",
                "deviations": [
                    "Run plan only. Dataset is not downloaded or verified.",
                    "No execution is allowed without RQ, protocol, dataset and run approvals.",
                ],
            }
        )

    def generate_memo(self, project_id: str, payload: dict) -> dict:
        state = self.storage.load()
        project = self._project(state, project_id)
        detail = self.project_detail(project_id)
        memo_type = _enum(
            payload.get("memo_type"),
            {
                "RESEARCH_EXPLORATION",
                "LITERATURE_REVIEW",
                "EXPERIMENT_PROTOCOL",
                "EXPERIMENT_REPORT",
                "RESEARCH_PROGRESS",
                "RESEARCH_DECISION_BRIEF",
            },
            "memo_type",
            "RESEARCH_EXPLORATION",
        )
        title = _text(
            payload.get("title"),
            "title",
            max_length=240,
        ) or (
            f"{project['title']} · Research Decision Brief"
            if memo_type == "RESEARCH_DECISION_BRIEF"
            else f"{project['title']} · Research Memo"
        )
        decision_brief = payload.get("decision_brief")
        if decision_brief is not None and not isinstance(decision_brief, dict):
            raise ResearchValidationError("decision_brief must be an object")
        markdown = _memo_markdown(
            title,
            memo_type,
            detail,
            decision_brief=decision_brief,
        )
        evidence_refs = []
        for paper in detail["literature"]:
            evidence_refs.append(paper["id"])
        for run in detail["runs"]:
            evidence_refs.append(run["id"])
        extra_evidence_refs = copy.deepcopy(payload.get("evidence_refs") or [])
        if not isinstance(extra_evidence_refs, list) or len(extra_evidence_refs) > 50:
            raise ResearchValidationError("evidence_refs must be a bounded list")
        merged_evidence_refs = []
        seen_evidence_refs = set()
        for ref in evidence_refs + extra_evidence_refs:
            marker = (
                json.dumps(ref, sort_keys=True, ensure_ascii=False)
                if isinstance(ref, (dict, list))
                else str(ref)
            )
            if marker in seen_evidence_refs:
                continue
            seen_evidence_refs.add(marker)
            merged_evidence_refs.append(ref)
        evidence_run_ids = _strings(
            payload.get("evidence_run_ids"), "evidence_run_ids"
        )
        evidence_scope = _text(
            payload.get("evidence_scope"), "evidence_scope", max_length=120
        )
        idempotency_key = _text(
            payload.get("idempotency_key"), "idempotency_key", max_length=180
        )

        def mutate(current):
            if idempotency_key:
                existing = next(
                    (
                        row
                        for row in current.get("memos", [])
                        if row.get("project_id") == project_id
                        and row.get("idempotency_key") == idempotency_key
                    ),
                    None,
                )
                if existing is not None:
                    return copy.deepcopy(existing)
            family = f"research:{project_id}:{memo_type}"
            same = [
                row
                for row in current["memos"]
                if row.get("family_id") == family
            ]
            timestamp = now_iso()
            row = {
                "id": uid("rmemo"),
                "schema": "uos.research.memo.v1",
                "family_id": family,
                "project_id": project_id,
                "memo_type": memo_type,
                "title": title,
                "markdown": markdown,
                "decision_brief": copy.deepcopy(decision_brief or {}),
                "version": max([int(item.get("version") or 0) for item in same] or [0]) + 1,
                "evidence_refs": merged_evidence_refs,
                "evidence_run_ids": evidence_run_ids,
                "evidence_scope": evidence_scope,
                "idempotency_key": idempotency_key,
                "unknowns": _unknowns(detail),
                "limitations": _limitations(detail),
                "status": "DRAFT",
                "created_at": timestamp,
            }
            current["memos"].append(row)
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.memo.generated",
                "project_id": project_id,
                "payload": {
                    "memo_id": row["id"],
                    "memo_type": row["memo_type"],
                    "version": row["version"],
                },
            },
        )
        return result

    def get_memo(self, memo_id: str) -> dict:
        state = self.storage.load()
        memo = _find(state["memos"], memo_id)
        if not memo:
            raise ResearchNotFound("Research memo not found")
        return copy.deepcopy(memo)

    def record_publication(self, payload: dict) -> dict:
        def mutate(state):
            memo_id = _text(payload.get("memo_id"), "memo_id", required=True)
            memo = _find(state["memos"], memo_id)
            if not memo:
                raise ResearchNotFound("Research memo not found")
            row = {
                "id": uid("rpub"),
                "schema": "uos.research.publication.v1",
                "project_id": memo["project_id"],
                "memo_id": memo_id,
                "memo_version": memo["version"],
                "file_name": _text(payload.get("file_name"), "file_name", required=True),
                "file_sha256": _text(
                    payload.get("file_sha256"), "file_sha256", required=True
                ).upper(),
                "size_bytes": max(1, int(payload.get("size_bytes") or 1)),
                "published_at": _text(
                    payload.get("published_at"), "published_at"
                ) or now_iso(),
                "status": "PUBLISHED",
            }
            state["publications"].append(row)
            memo["status"] = "PUBLISHED"
            return copy.deepcopy(row)

        result, _ = self.storage.mutate(
            mutate,
            lambda row, _state: {
                "event_type": "research.memo.published",
                "project_id": row["project_id"],
                "payload": {
                    "publication_id": row["id"],
                    "memo_id": row["memo_id"],
                    "memo_version": row["memo_version"],
                },
            },
        )
        return result

    def events(self, *, project_id: str = "", limit: int = 50) -> list[dict]:
        rows = self.storage.events.tail(max(1, min(int(limit or 50), 200)))
        if project_id:
            rows = [row for row in rows if row.get("project_id") == project_id]
        return list(reversed(rows))


def _unknowns(detail: dict) -> list[str]:
    unknowns = []
    for question in detail["questions"]:
        if question.get("status") in {"CANDIDATE", "LITERATURE_SUPPORTED"}:
            unknowns.append(f"研究问题尚未获用户批准：{question.get('text', '')}")
    for protocol in detail["protocols"]:
        if protocol.get("status") == "BLOCKED":
            unknowns.append(f"实验协议阻塞：{protocol.get('objective', '')}")
    if not detail["runs"]:
        unknowns.append("当前还没有可复现实验 run。")
    return unknowns


def _limitations(detail: dict) -> list[str]:
    rows = []
    for paper in detail["literature"]:
        rows.extend(_strings(paper.get("notes", {}).get("limitations"), "limitations"))
    for protocol in detail["protocols"]:
        rows.extend(protocol.get("limitations") or [])
    return list(dict.fromkeys(rows))


def _memo_markdown(
    title: str,
    memo_type: str,
    detail: dict,
    *,
    decision_brief: dict | None = None,
) -> str:
    project = detail["project"]
    papers = detail["literature"]
    paper_labels = {
        row.get("id"): row.get("title", row.get("id", ""))
        for row in papers
    }
    questions = detail["questions"]
    hypotheses = detail["hypotheses"]
    claims = detail["claims"]
    protocols = detail["protocols"]
    datasets = detail["datasets"]
    runs = detail["runs"]
    lines = [
        f"# {title}",
        "",
        f"> Memo type: `{memo_type}`  ",
        f"> Project stage: `{project.get('stage')}`  ",
        f"> Maturity: `{project.get('maturity')}`  ",
        f"> Generated: {now_iso()}",
        "",
        "## Research question and motivation",
        "",
        project.get("motivation") or "Motivation remains UNKNOWN.",
        "",
        "### Candidate questions",
        "",
    ]
    if questions:
        for question in questions:
            lines.append(
                f"- **{question['status']}** · {question['text']} "
                f"（v{question.get('version', 1)}）"
            )
            lines.append(
                f"  - Supporting: {', '.join(paper_labels.get(ref, ref) for ref in (question.get('supporting_literature_refs') or [])) or 'NONE'}"
            )
            lines.append(
                f"  - Contradicting: {', '.join(paper_labels.get(ref, ref) for ref in (question.get('contradicting_literature_refs') or [])) or 'NONE'}"
            )
    else:
        lines.append("- No research question has been proposed.")
    if decision_brief:
        field_map = decision_brief.get("field_map") or {}
        lines += ["", "## Updated research field map", ""]
        if isinstance(field_map, dict) and field_map:
            for key, value in field_map.items():
                lines.append(f"- **{key}**: {value}")
        else:
            lines.append("- Field map not supplied.")
        recommendation = decision_brief.get("recommendation") or ""
        if recommendation:
            lines += ["", "## Recommended first pilot", "", recommendation]
        user_decision = decision_brief.get("user_decision") or []
        lines += ["", "## User decision required", ""]
        if isinstance(user_decision, list) and user_decision:
            for item in user_decision:
                lines.append(f"- {item}")
        else:
            lines.append("- Approve or reject the recommended question, benchmark, protocol, reader/model and resource budget.")
    if memo_type == "RESEARCH_DECISION_BRIEF" and questions:
        lines += [
            "",
            "### Candidate scorecard",
            "",
            "Scores are 1–5 decision aids, not objective scientific measurements.",
        ]
        score_keys = (
            "importance",
            "gap_support",
            "feasibility",
            "dataset",
            "baseline",
            "validity",
            "cost",
            "execution_risk",
        )
        for index, question in enumerate(questions, start=1):
            scores = question.get("scorecard") or {}
            score_text = "; ".join(
                f"{key.replace('_', ' ')} {scores.get(key, 'UNKNOWN')}"
                for key in score_keys
            )
            lines += [
                "",
                f"#### RQ{index}",
                "",
                question.get("text", ""),
                "",
                f"- Recommended: **{'YES' if question.get('recommended') else 'NO'}**",
                f"- Scores: {score_text}",
            ]
            if question.get("score_rationale"):
                lines.append(f"- Rationale: {question['score_rationale']}")
        lines += [
            "",
            "The selected recommendation remains a proposal until the user accepts a question, benchmark, protocol, reader/model, and resource budget.",
        ]
    lines += ["", "## Literature evidence", ""]
    if papers:
        lines += [
            "| Source | Identity | Review status |",
            "| --- | --- | --- |",
        ]
        for paper in papers:
            identity = paper.get("doi") or (
                f"arXiv:{paper.get('arxiv_id')} {paper.get('arxiv_version', '')}".strip()
            ) or paper.get("url", "")
            lines.append(
                f"| {paper.get('title', '').replace('|', '\\|')} | "
                f"{identity.replace('|', '\\|')} | "
                f"{paper.get('publication_status', 'UNKNOWN')} |"
            )
        lines += ["", "### Structured notes", ""]
        for paper in papers:
            notes = paper.get("notes") or {}
            if not notes:
                continue
            lines += [
                f"#### {paper.get('title')}",
                "",
                f"- Problem: {notes.get('problem', 'UNKNOWN')}",
                f"- Source: {paper.get('url', '') or 'UNKNOWN'}",
                f"- Contribution: {notes.get('main_contribution', 'UNKNOWN')}",
                f"- Method: {notes.get('method', 'UNKNOWN')}",
                f"- Findings: {notes.get('main_findings', 'UNKNOWN')}",
                f"- Limitations: {'; '.join(notes.get('limitations') or []) or 'UNKNOWN'}",
                "",
            ]
            refs = notes.get("page_section_refs") or []
            for ref in refs:
                lines.append(
                    f"- Evidence: `{ref.get('location', 'UNKNOWN')}` — "
                    f"{ref.get('note', '')}"
                )
            lines.append("")
    else:
        lines.append("No inspected literature is recorded.")
    lines += ["", "## Claim–evidence matrix", ""]
    if claims:
        for claim in claims:
            lines += [
                f"### {claim['text']}",
                "",
                f"- Evidence quality: `{claim['evidence_quality']}`",
                f"- Confidence: `{claim['confidence']}`",
                f"- Supporting refs: {', '.join(paper_labels.get(ref, ref) for ref in (claim.get('supporting_literature_refs') or [])) or 'NONE'}",
                f"- Contradicting refs: {', '.join(paper_labels.get(ref, ref) for ref in (claim.get('contradicting_literature_refs') or [])) or 'NONE'}",
                f"- Uncertainty: {claim.get('uncertainty') or 'UNKNOWN'}",
                "",
            ]
    else:
        lines.append("No claim is recorded.")
    lines += ["", "## Hypotheses", ""]
    if hypotheses:
        for hypothesis in hypotheses:
            lines += [
                f"- **{hypothesis['status']}** · {hypothesis['statement']}",
                f"  - Expected outcome: {hypothesis['expected_outcome']}",
                f"  - Falsification: {hypothesis['falsification_condition']}",
            ]
    else:
        lines.append("No testable hypothesis is recorded.")
    lines += ["", "## Datasets and protocol", ""]
    if datasets:
        for dataset in datasets:
            lines.append(
                f"- `{dataset['id']}` · {dataset['title']} · license "
                f"`{dataset.get('license') or 'UNKNOWN'}` · state "
                f"`{dataset.get('source_state')}` · role "
                f"`{dataset.get('benchmark_role') or 'UNKNOWN'}` · assessment "
                f"`{dataset.get('assessment_status') or 'UNKNOWN'}`"
            )
            if dataset.get("assessment_reason"):
                lines.append(f"  - Assessment: {dataset['assessment_reason']}")
            for limitation in dataset.get("limitations") or []:
                lines.append(f"  - Limitation: {limitation}")
    else:
        lines.append("No dataset is recorded.")
    if protocols:
        for protocol in protocols:
            lines += [
                "",
                f"### Protocol `{protocol['status']}`",
                "",
                protocol.get("objective", ""),
                "",
                f"- Implementation: `{protocol.get('implementation_status') or 'UNKNOWN'}`",
                f"- Preflight: `{protocol.get('preflight_status') or 'UNKNOWN'}`",
                f"- Dataset gate: `{protocol.get('dataset_gate') or 'UNKNOWN'}`",
                f"- Dataset: `{protocol.get('dataset_ref') or 'BLOCKED — none confirmed'}`",
                f"- Sample plan: {protocol.get('sample_plan') or 'UNKNOWN'}",
                f"- Baselines: {', '.join(protocol.get('baselines') or []) or 'UNKNOWN'}",
                f"- Metrics: {', '.join(protocol.get('metrics') or []) or 'UNKNOWN'}",
                f"- Retrieval methods: {', '.join(protocol.get('retrieval_methods') or []) or 'UNKNOWN'}",
                f"- Reader requirement: {protocol.get('reader_requirement') or 'UNKNOWN'}",
                f"- Estimated cost: {protocol.get('estimated_cost') or 'UNKNOWN'}",
                f"- Protocol hash: `{protocol.get('protocol_hash') or 'UNKNOWN'}`",
                f"- Approval gate: {protocol.get('approval_gate') or 'UNKNOWN'}",
            ]
    else:
        lines.append("No experiment protocol is recorded.")
    lines += ["", "## Runs and reproduction", ""]
    if runs:
        for run in runs:
            lines.append(
                f"- `{run['id']}` · `{run['status']}` · reproduction "
                f"`{run['reproduction_status']}` · metrics `{json.dumps(run.get('metrics') or {}, ensure_ascii=False)}`"
            )
    else:
        lines.append("No experiment run exists. Code execution has not been mistaken for research evidence.")
    lines += ["", "## Unknowns and limitations", ""]
    for item in _unknowns(detail) + _limitations(detail):
        lines.append(f"- {item}")
    if not _unknowns(detail) and not _limitations(detail):
        lines.append("- None recorded; this does not imply complete validity.")
    lines += [
        "",
        "## Next decision",
        "",
        project.get("next_action") or "No next action is recorded.",
    ]
    return "\n".join(lines)


def api_dispatch(workspace: ResearchWorkspace, action: str, payload: dict):
    actions = {
        "research_home": lambda: workspace.home(),
        "get_research_project": lambda: workspace.project_detail(
            str(payload.get("project_id") or "")
        ),
        "create_research_project": lambda: workspace.create_project(payload),
        "create_research_topic": lambda: workspace.create_topic(payload),
        "research_literature_inbox": lambda: workspace.literature_inbox(
            limit=payload.get("limit") or 10
        ),
        "update_research_project": lambda: workspace.update_project(
            str(payload.get("project_id") or ""),
            payload.get("patch") or {},
        ),
        "record_research_literature_candidates": lambda: workspace.add_literature_candidates(
            payload
        ),
        "add_research_literature": lambda: workspace.add_literature(payload),
        "record_research_notes": lambda: workspace.record_literature_notes(
            str(payload.get("literature_id") or ""),
            payload,
        ),
        "update_research_literature_reading": lambda: workspace.update_literature_reading(
            str(payload.get("literature_id") or ""),
            payload.get("patch") or {},
        ),
        "create_research_claim": lambda: workspace.create_claim(payload),
        "create_research_question": lambda: workspace.create_question(payload),
        "update_research_question": lambda: workspace.update_question(
            str(payload.get("question_id") or ""),
            payload.get("patch") or {},
        ),
        "create_research_gap": lambda: workspace.create_gap(payload),
        "update_research_gap": lambda: workspace.update_gap(
            str(payload.get("gap_id") or ""),
            payload.get("patch") or {},
        ),
        "create_research_hypothesis": lambda: workspace.create_hypothesis(payload),
        "update_research_hypothesis": lambda: workspace.update_hypothesis(
            str(payload.get("hypothesis_id") or ""),
            payload.get("patch") or {},
        ),
        "create_research_idea": lambda: workspace.create_research_idea(payload),
        "update_research_idea": lambda: workspace.update_research_idea(
            str(payload.get("idea_id") or ""),
            payload.get("patch") or {},
        ),
        "record_research_decision": lambda: workspace.decide(payload),
        "create_research_dataset": lambda: workspace.create_dataset(payload),
        "update_research_dataset": lambda: workspace.update_dataset(
            str(payload.get("dataset_id") or ""),
            payload.get("patch") or {},
        ),
        "create_research_protocol": lambda: workspace.create_protocol(payload),
        "update_research_protocol": lambda: workspace.update_protocol(
            str(payload.get("protocol_id") or ""),
            payload.get("patch") or {},
        ),
        "record_research_run": lambda: workspace.record_run(payload),
        "record_parallel_experiment_result": lambda: workspace.record_parallel_experiment_result(payload),
        "prepare_research_run_plan": lambda: workspace.prepare_retrieval_run_plan(
            str(payload.get("protocol_id") or "")
        ),
        "generate_research_memo": lambda: workspace.generate_memo(
            str(payload.get("project_id") or ""),
            payload,
        ),
        "get_research_memo": lambda: workspace.get_memo(
            str(payload.get("memo_id") or "")
        ),
        "record_research_publication": lambda: workspace.record_publication(payload),
        "list_research_events": lambda: workspace.events(
            project_id=str(payload.get("project_id") or ""),
            limit=int(payload.get("limit") or 50),
        ),
    }
    handler = actions.get(action)
    if not handler:
        raise ResearchValidationError(f"unknown research action: {action}")
    return handler()
