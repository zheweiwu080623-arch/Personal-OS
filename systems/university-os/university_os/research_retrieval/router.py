"""Deterministic query-text router with no benchmark-label access."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .config import EXPERIMENT_CONFIG
from .indexes import BM25Retriever, RetrievalOutput, StructureEventRetriever


UPDATE_PATTERN = re.compile(
    r"\b(?:change[ds]?|update[ds]?|correct(?:ed|ion)?|switch(?:ed)?|"
    r"moved|now|currently|previously|used to|no longer|latest|recent|"
    r"still|instead|replace[ds]?)\b",
    re.I,
)
RELATIONSHIP_PATTERN = re.compile(
    r"\b(?:who|whose|related|relationship|manager|reports? to|works? with|"
    r"friend|family|sibling|parent|child|team|member)\b",
    re.I,
)
SEQUENCE_PATTERN = re.compile(
    r"\b(?:first|then|next|before|after|finally|sequence|order|followed by)\b",
    re.I,
)
QUOTED_PATTERN = re.compile(r'"[^"]+"|\'[^\']+\'', re.I)
IDENTIFIER_PATTERN = re.compile(r"\b(?:[A-Z]{2,}[A-Z0-9_-]*|\w*[0-9]\w*)\b")


@dataclass(frozen=True)
class RouterFeatures:
    quoted_anchor_count: int
    identifier_anchor_count: int
    temporal_cue: bool
    update_cue: bool
    relationship_cue: bool
    sequence_cue: bool


@dataclass(frozen=True)
class RouterTrace:
    router_version: str
    features: RouterFeatures
    selected_strategy: str
    reason: str
    allowed_inputs: tuple[str, ...]
    forbidden_inputs_used: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "router_version": self.router_version,
            "features": asdict(self.features),
            "selected_strategy": self.selected_strategy,
            "reason": self.reason,
            "allowed_inputs": list(self.allowed_inputs),
            "forbidden_inputs_used": list(self.forbidden_inputs_used),
        }


def extract_query_features(question: str) -> RouterFeatures:
    text = str(question or "")
    return RouterFeatures(
        quoted_anchor_count=len(QUOTED_PATTERN.findall(text)),
        identifier_anchor_count=len(IDENTIFIER_PATTERN.findall(text)),
        temporal_cue=bool(re.search(
            r"\b(?:before|after|previous(?:ly)?|current(?:ly)?|when|"
            r"earlier|later|last|first|next|ago|then|finally)\b|"
            r"\b(?:19|20)\d{2}\b",
            text,
            re.I,
        )),
        update_cue=bool(UPDATE_PATTERN.search(text)),
        relationship_cue=bool(RELATIONSHIP_PATTERN.search(text)),
        sequence_cue=bool(SEQUENCE_PATTERN.search(text)),
    )


def choose_strategy(features: RouterFeatures) -> tuple[str, str]:
    has_exact_anchor = (
        features.quoted_anchor_count > 0 or features.identifier_anchor_count > 0
    )
    if features.update_cue and (features.temporal_cue or features.relationship_cue):
        return "structure", "update cue co-occurs with temporal or relationship cue"
    if features.relationship_cue and not has_exact_anchor:
        return "structure", "relationship query without a quoted or identifier anchor"
    if features.sequence_cue and features.temporal_cue and not features.quoted_anchor_count:
        return "structure", "sequence and temporal cues without a quoted anchor"
    return "bm25", "default to lossless lexical retrieval"


class DeterministicQueryRouter:
    name = "deterministic_query_feature_router"
    version = EXPERIMENT_CONFIG.router_version

    def __init__(self):
        self._bm25 = BM25Retriever()
        self._structure = StructureEventRetriever()

    def build(self, query) -> None:
        self._bm25.build(query)
        self._structure.build(query)

    def route(
        self,
        question: str,
        budget: int = EXPERIMENT_CONFIG.evidence_token_budget,
    ) -> tuple[RetrievalOutput, RouterTrace]:
        features = extract_query_features(question)
        selected, reason = choose_strategy(features)
        output = (
            self._structure.retrieve(question, budget=budget)
            if selected == "structure"
            else self._bm25.retrieve(question, budget=budget)
        )
        trace = RouterTrace(
            router_version=self.version,
            features=features,
            selected_strategy=selected,
            reason=reason,
            allowed_inputs=(
                "question_text",
                "question_date_optional_not_used",
                "corpus_text_statistics_not_used",
            ),
        )
        return output, trace
