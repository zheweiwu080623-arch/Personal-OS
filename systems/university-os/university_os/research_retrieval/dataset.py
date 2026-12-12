"""LongMemEval-S parsing, schema validation and fold grouping metadata."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class SessionTurn:
    turn_id: str
    session_id: str
    turn_index: int
    speaker: str
    text: str
    timestamp: str
    history_group_id: str


@dataclass(frozen=True)
class QueryRecord:
    question_id: str
    question_type: str
    stratum: str
    question: str
    question_date: str
    answer: str
    history_group_id: str
    evidence_session_ids: tuple[str, ...]
    haystack_session_ids: tuple[str, ...]
    turns: tuple[SessionTurn, ...]
    is_abstention: bool

    def public_projection(self) -> dict:
        return {
            "question_id": self.question_id,
            "question_type": self.question_type,
            "stratum": self.stratum,
            "question": self.question,
            "question_date": self.question_date,
            "history_group_id": self.history_group_id,
            "haystack_session_ids": list(self.haystack_session_ids),
            "turn_count": len(self.turns),
            "is_abstention": self.is_abstention,
        }


@dataclass
class LongMemEvalDataset:
    name: str
    source_path: str
    sha256: str
    size_bytes: int
    snapshot: str
    license: str
    fixture_status: str
    instances: list[QueryRecord] = field(default_factory=list)
    schema_report: dict = field(default_factory=dict)

    @property
    def answerable(self) -> list[QueryRecord]:
        return [row for row in self.instances if not row.is_abstention]

    @property
    def abstentions(self) -> list[QueryRecord]:
        return [row for row in self.instances if row.is_abstention]

    def metadata(self) -> dict:
        return {
            "name": self.name,
            "source_path": self.source_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "snapshot": self.snapshot,
            "license": self.license,
            "fixture_status": self.fixture_status,
            "records": len(self.instances),
            "answerable_records": len(self.answerable),
            "abstention_records": len(self.abstentions),
            "history_groups": len({row.history_group_id for row in self.instances}),
            "schema_report": self.schema_report,
        }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def _require(record: dict, key: str, expected_type):
    value = record.get(key)
    if not isinstance(value, expected_type):
        raise ValueError(f"{key} must be {expected_type.__name__}")
    return value


def _parse_turns(record: dict, *, history_group_id: str) -> tuple[SessionTurn, ...]:
    session_ids = record["haystack_session_ids"]
    sessions = record["haystack_sessions"]
    dates = record.get("haystack_dates") or []
    if len(sessions) != len(session_ids):
        raise ValueError("haystack_sessions and haystack_session_ids differ in length")
    if dates and len(dates) != len(sessions):
        raise ValueError("haystack_dates and haystack_sessions differ in length")
    if len(set(session_ids)) != len(session_ids):
        raise ValueError("duplicate haystack_session_id")
    turns: list[SessionTurn] = []
    for session_index, (session_id, session) in enumerate(zip(session_ids, sessions)):
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("session id must be a non-empty string")
        if not isinstance(session, list):
            raise ValueError("session must be a list of turns")
        for turn_index, turn in enumerate(session):
            if not isinstance(turn, dict):
                raise ValueError("turn must be an object")
            text = str(turn.get("content") or "")
            speaker = str(turn.get("role") or turn.get("speaker") or "unknown")
            turn_id = (
                f"{session_id}:{turn_index}:"
                f"{_hash_text(f'{speaker}\n{text}')[:16].lower()}"
            )
            turns.append(SessionTurn(
                turn_id=turn_id,
                session_id=session_id,
                turn_index=turn_index,
                speaker=speaker,
                text=text,
                timestamp=str(dates[session_index] if dates else ""),
                history_group_id=history_group_id,
            ))
    return tuple(turns)


def _history_group(session_ids: list[str], sessions: list[list[dict]]) -> str:
    payload = []
    for session_id, turns in sorted(zip(session_ids, sessions), key=lambda item: item[0]):
        turns_hash = _hash_text(json.dumps(turns, sort_keys=True, ensure_ascii=False))
        payload.append([session_id, turns_hash])
    return _hash_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def load_longmemeval(
    path: Path,
    *,
    expected_sha256: str | None = None,
    expected_size: int | None = None,
    snapshot: str = "",
    license_name: str = "",
) -> LongMemEvalDataset:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    actual_size = path.stat().st_size
    if expected_size is not None and actual_size != expected_size:
        raise ValueError(f"dataset size mismatch: expected {expected_size}, got {actual_size}")
    actual_hash = sha256_file(path)
    if expected_sha256 and actual_hash != expected_sha256.upper():
        raise ValueError("dataset SHA-256 mismatch")

    root = json.loads(path.read_text(encoding="utf-8"))
    fixture_status = ""
    if isinstance(root, dict):
        fixture_status = str(root.get("fixture_status") or "")
        raw_records = root.get("instances")
        if not isinstance(raw_records, list):
            raise ValueError("dataset object must contain an instances list")
    elif isinstance(root, list):
        raw_records = root
    else:
        raise ValueError("dataset root must be a list or fixture object")

    instances: list[QueryRecord] = []
    question_ids: set[str] = set()
    required = (
        "question_id",
        "question_type",
        "question",
        "answer",
        "question_date",
        "haystack_session_ids",
        "haystack_sessions",
        "answer_session_ids",
    )
    for record in raw_records:
        if not isinstance(record, dict):
            raise ValueError("instance must be an object")
        missing = [key for key in required if key not in record]
        if missing:
            raise ValueError(f"instance missing fields: {', '.join(missing)}")
        question_id = _require(record, "question_id", str)
        if question_id in question_ids:
            raise ValueError(f"duplicate question_id: {question_id}")
        question_ids.add(question_id)
        session_ids = _require(record, "haystack_session_ids", list)
        sessions = _require(record, "haystack_sessions", list)
        group_id = _history_group(session_ids, sessions)
        is_abstention = question_id.endswith("_abs")
        question_type = _require(record, "question_type", str)
        evidence_ids = tuple(str(value) for value in _require(record, "answer_session_ids", list))
        unknown_evidence = set(evidence_ids) - set(session_ids)
        if unknown_evidence:
            raise ValueError("answer_session_ids contains a session not in the haystack")
        instances.append(QueryRecord(
            question_id=question_id,
            question_type=question_type,
            stratum="abstention" if is_abstention else question_type,
            question=_require(record, "question", str),
            question_date=str(record.get("question_date") or ""),
            answer=str(record.get("answer") or ""),
            history_group_id=group_id,
            evidence_session_ids=evidence_ids,
            haystack_session_ids=tuple(str(value) for value in session_ids),
            turns=_parse_turns(record, history_group_id=group_id),
            is_abstention=is_abstention,
        ))

    group_sizes = Counter(row.history_group_id for row in instances)
    schema_report = {
        "root_type": "fixture" if fixture_status else "longmemeval",
        "records": len(instances),
        "unique_question_ids": len(question_ids),
        "answerable_records": sum(not row.is_abstention for row in instances),
        "abstention_records": sum(row.is_abstention for row in instances),
        "history_groups": len({row.history_group_id for row in instances}),
        "history_group_size_max": max(group_sizes.values(), default=0),
        "history_groups_with_multiple_questions": sum(
            size > 1 for size in group_sizes.values()
        ),
        "largest_history_groups": [
            {"history_group_id": group_id, "questions": size}
            for group_id, size in group_sizes.most_common(10)
        ],
        "required_fields_present": True,
        "evidence_ids_resolve": True,
    }
    return LongMemEvalDataset(
        name=path.name,
        source_path=path.name,
        sha256=actual_hash,
        size_bytes=actual_size,
        snapshot=snapshot,
        license=license_name,
        fixture_status=fixture_status,
        instances=instances,
        schema_report=schema_report,
    )
