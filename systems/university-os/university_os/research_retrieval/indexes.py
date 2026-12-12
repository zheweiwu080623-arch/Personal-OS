"""Deterministic retrieval methods for the G2-R2 pilot."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass

from .config import EXPERIMENT_CONFIG
from .dataset import QueryRecord, SessionTurn
from .tokenization import normalize_text, tokenize, token_count


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "had",
    "has", "have", "he", "her", "hers", "him", "his", "i", "in", "is", "it",
    "its", "me", "my", "of", "on", "or", "our", "ours", "she", "that", "the",
    "their", "theirs", "them", "they", "this", "to", "was", "we", "were",
    "what", "when", "where", "which", "who", "why", "with", "you", "your",
}

TEMPORAL_PATTERN = re.compile(
    r"\b(?:19|20)\d{2}\b|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|"
    r"apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b|"
    r"\b(?:today|tomorrow|yesterday|now|currently|previously|earlier|later|"
    r"before|after|last|next|ago|first|then|finally|recently|still)\b",
    re.I,
)
ENTITY_PATTERN = re.compile(r"\b(?:[A-Z][A-Za-z0-9'-]+(?:\s+|$)){1,5}")


@dataclass(frozen=True)
class RankedSpan:
    span_id: str
    session_id: str
    turn_index: int
    speaker: str
    timestamp: str
    text: str
    score: float
    rank: int
    method: str


@dataclass(frozen=True)
class EvidenceItem:
    session_id: str
    span_id: str
    turn_index: int
    speaker: str
    timestamp: str
    text: str
    block: str
    token_count: int
    session_rank: int

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RetrievalOutput:
    method: str
    ranked_spans: list[RankedSpan]
    evidence: list[EvidenceItem]
    retrieved_session_ids: list[str]
    retrieved_evidence_tokens: int
    index_build_time_ms: float
    index_storage_size_bytes: int
    truncated_at_rank: int | None


class BM25:
    def __init__(self, documents: list[list[str]], *, k1: float, b: float):
        self.documents = documents
        self.k1 = k1
        self.b = b
        self.doc_freqs = [Counter(doc) for doc in documents]
        self.doc_lengths = [len(doc) for doc in documents]
        self.avgdl = sum(self.doc_lengths) / max(1, len(self.doc_lengths))
        self.df = Counter()
        self.length = len(documents)
        for freq in self.doc_freqs:
            self.df.update(freq.keys())

    def scores(self, query_tokens: list[str]) -> list[float]:
        query = Counter(query_tokens)
        scores = []
        for freq, doc_len in zip(self.doc_freqs, self.doc_lengths):
            score = 0.0
            norm = 1.0 - self.b + self.b * (doc_len / self.avgdl if self.avgdl else 0.0)
            for term, query_tf in query.items():
                tf = freq.get(term, 0)
                if not tf:
                    continue
                df = self.df.get(term, 0)
                idf = math.log(1.0 + (self.length - df + 0.5) / (df + 0.5))
                score += query_tf * idf * (
                    tf * (self.k1 + 1.0) / (tf + self.k1 * norm)
                )
            scores.append(score)
        return scores


def _rank_by_scores(
    turns: tuple[SessionTurn, ...],
    scores: list[float],
    method: str,
) -> list[RankedSpan]:
    rows = []
    for turn, score in zip(turns, scores):
        rows.append(RankedSpan(
            span_id=turn.turn_id,
            session_id=turn.session_id,
            turn_index=turn.turn_index,
            speaker=turn.speaker,
            timestamp=turn.timestamp,
            text=turn.text,
            score=round(float(score), 12),
            rank=0,
            method=method,
        ))
    rows.sort(key=lambda row: (-row.score, row.session_id, row.turn_index, row.span_id))
    return [
        RankedSpan(**{**asdict(row), "rank": index})
        for index, row in enumerate(rows, start=1)
    ]


class BM25Retriever:
    name = "bm25_lossless_history"
    version = "bm25-turn-v1"

    def __init__(self):
        self._query_terms: list[str] = []
        self._turns: tuple[SessionTurn, ...] = ()
        self._bm25: BM25 | None = None
        self.index_build_time_ms = 0.0
        self.index_storage_size_bytes = 0

    def build(self, query: QueryRecord) -> None:
        import time

        started = time.perf_counter()
        self._turns = query.turns
        docs = [[token for token in tokenize(turn.text) if token not in STOPWORDS] for turn in query.turns]
        self._bm25 = BM25(
            docs,
            k1=EXPERIMENT_CONFIG.bm25_k1,
            b=EXPERIMENT_CONFIG.bm25_b,
        )
        self.index_storage_size_bytes = len(json.dumps(
            [
                {
                    "turn_id": turn.turn_id,
                    "session_id": turn.session_id,
                    "tokens": doc,
                }
                for turn, doc in zip(query.turns, docs)
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8"))
        self.index_build_time_ms = (time.perf_counter() - started) * 1000.0

    def retrieve(self, question: str, budget: int = EXPERIMENT_CONFIG.evidence_token_budget) -> RetrievalOutput:
        if self._bm25 is None:
            raise RuntimeError("BM25 retriever is not built")
        query_terms = [token for token in tokenize(question) if token not in STOPWORDS]
        ranked = _rank_by_scores(self._turns, self._bm25.scores(query_terms), self.name)
        return enforce_token_budget(
            ranked,
            method=self.name,
            budget=budget,
            index_build_time_ms=self.index_build_time_ms,
            index_storage_size_bytes=self.index_storage_size_bytes,
        )


class StructureEventRetriever:
    name = "structure_event_entity_index"
    version = "deterministic-events-v1"

    def __init__(self):
        self._turns: tuple[SessionTurn, ...] = ()
        self._bm25: BM25 | None = None
        self._records: list[dict] = []
        self.index_build_time_ms = 0.0
        self.index_storage_size_bytes = 0

    @staticmethod
    def extract_record(turn: SessionTurn) -> dict:
        normalized = normalize_text(turn.text)
        entities = []
        for match in ENTITY_PATTERN.finditer(normalized):
            value = match.group(0).strip()
            if value and value.lower() not in STOPWORDS and value not in entities:
                entities.append(value)
        temporal_anchors = [
            match.group(0).lower()
            for match in TEMPORAL_PATTERN.finditer(normalized)
        ]
        event_terms = [token for token in tokenize(normalized) if token not in STOPWORDS]
        record = {
            "event_id": turn.turn_id,
            "source_session_id": turn.session_id,
            "exact_source_text": turn.text,
            "timestamp": turn.timestamp,
            "speaker": turn.speaker,
            "entity_refs": entities,
            "temporal_anchors": temporal_anchors,
            "event_terms": event_terms,
            "extraction_method": "deterministic-regex-v1",
            "source_span": {
                "turn_index": turn.turn_index,
                "span_sha256": turn.turn_id.rsplit(":", 1)[-1],
            },
        }
        weighted = (
            event_terms
            + entities * 2
            + temporal_anchors * 2
            + tokenize(turn.speaker) * 2
        )
        record["_weighted_tokens"] = weighted
        return record

    def build(self, query: QueryRecord) -> None:
        import time

        started = time.perf_counter()
        self._turns = query.turns
        self._records = [self.extract_record(turn) for turn in query.turns]
        self._bm25 = BM25(
            [record["_weighted_tokens"] for record in self._records],
            k1=EXPERIMENT_CONFIG.bm25_k1,
            b=EXPERIMENT_CONFIG.bm25_b,
        )
        public_records = [
            {key: value for key, value in record.items() if not key.startswith("_")}
            for record in self._records
        ]
        self.index_storage_size_bytes = len(json.dumps(
            public_records,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8"))
        self.index_build_time_ms = (time.perf_counter() - started) * 1000.0

    def retrieve(self, question: str, budget: int = EXPERIMENT_CONFIG.evidence_token_budget) -> RetrievalOutput:
        if self._bm25 is None:
            raise RuntimeError("Structure retriever is not built")
        normalized_query = normalize_text(question)
        query_entities = [
            match.group(0).strip().lower()
            for match in ENTITY_PATTERN.finditer(normalized_query)
            if match.group(0).strip()
        ]
        query_temporal = [
            match.group(0).lower() for match in TEMPORAL_PATTERN.finditer(normalized_query)
        ]
        query_terms = [
            token for token in tokenize(normalized_query) if token not in STOPWORDS
        ]
        weighted_query = query_terms + query_entities * 2 + query_temporal * 2
        ranked = _rank_by_scores(self._turns, self._bm25.scores(weighted_query), self.name)
        return enforce_token_budget(
            ranked,
            method=self.name,
            budget=budget,
            index_build_time_ms=self.index_build_time_ms,
            index_storage_size_bytes=self.index_storage_size_bytes,
        )


class FixedHybridRetriever:
    name = "fixed_hybrid_rrf"
    version = "rrf-equal-weight-v1"

    def __init__(self):
        self._bm25 = BM25Retriever()
        self._structure = StructureEventRetriever()

    def build(self, query: QueryRecord) -> None:
        self._bm25.build(query)
        self._structure.build(query)

    def retrieve(self, question: str, budget: int = EXPERIMENT_CONFIG.evidence_token_budget) -> RetrievalOutput:
        bm25 = self._bm25.retrieve(question, budget=budget)
        structure = self._structure.retrieve(question, budget=budget)
        fused: dict[str, dict] = {}
        for source, weight in (
            (bm25, EXPERIMENT_CONFIG.hybrid_bm25_weight),
            (structure, EXPERIMENT_CONFIG.hybrid_structure_weight),
        ):
            for row in source.ranked_spans:
                entry = fused.setdefault(row.span_id, {
                    "row": row,
                    "score": 0.0,
                })
                entry["score"] += weight / (EXPERIMENT_CONFIG.hybrid_rrf_k + row.rank)
        merged = sorted(
            fused.values(),
            key=lambda entry: (
                -entry["score"],
                entry["row"].session_id,
                entry["row"].turn_index,
                entry["row"].span_id,
            ),
        )
        ranked = [
            RankedSpan(**{
                **asdict(entry["row"]),
                "score": round(entry["score"], 12),
                "rank": index,
                "method": self.name,
            })
            for index, entry in enumerate(merged, start=1)
        ]
        return enforce_token_budget(
            ranked,
            method=self.name,
            budget=budget,
            index_build_time_ms=(
                self._bm25.index_build_time_ms + self._structure.index_build_time_ms
            ),
            index_storage_size_bytes=(
                self._bm25.index_storage_size_bytes
                + self._structure.index_storage_size_bytes
            ),
        )


def make_evidence_block(row: RankedSpan) -> str:
    return (
        f"[SESSION {row.session_id}]\n"
        f"date: {row.timestamp or 'UNKNOWN'}\n"
        f"speaker: {row.speaker or 'unknown'}\n"
        f"source_turn: {row.turn_index}\n"
        f"text: {row.text}"
    )


def enforce_token_budget(
    ranked: list[RankedSpan],
    *,
    method: str,
    budget: int,
    index_build_time_ms: float,
    index_storage_size_bytes: int,
) -> RetrievalOutput:
    if budget < 0:
        raise ValueError("token budget must be non-negative")
    selected: list[EvidenceItem] = []
    seen_sessions: set[str] = set()
    total_tokens = 0
    truncated_at = None
    for row in ranked:
        if row.session_id in seen_sessions:
            continue
        block = make_evidence_block(row)
        block_tokens = token_count(block)
        if total_tokens + block_tokens > budget:
            truncated_at = row.rank
            break
        selected.append(EvidenceItem(
            session_id=row.session_id,
            span_id=row.span_id,
            turn_index=row.turn_index,
            speaker=row.speaker,
            timestamp=row.timestamp,
            text=row.text,
            block=block,
            token_count=block_tokens,
            session_rank=len(selected) + 1,
        ))
        seen_sessions.add(row.session_id)
        total_tokens += block_tokens
    return RetrievalOutput(
        method=method,
        ranked_spans=ranked,
        evidence=selected,
        retrieved_session_ids=[item.session_id for item in selected],
        retrieved_evidence_tokens=total_tokens,
        index_build_time_ms=index_build_time_ms,
        index_storage_size_bytes=index_storage_size_bytes,
        truncated_at_rank=truncated_at,
    )
