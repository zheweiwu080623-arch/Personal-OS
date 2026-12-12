"""Frozen G2-R2 protocol constants."""
from __future__ import annotations

from dataclasses import asdict, dataclass


EXPERIMENT_VERSION = "g2r2-rq3-v3"


@dataclass(frozen=True)
class RetrievalExperimentConfig:
    experiment_version: str = EXPERIMENT_VERSION
    protocol_version: int = 3
    protocol_status: str = "DRAFT"
    tokenizer: str = "unicode-lexical-v1"
    evidence_token_budget: int = 8192
    sensitivity_token_budgets: tuple[int, ...] = (4096, 16384)
    bm25_k1: float = 1.2
    bm25_b: float = 0.75
    bm25_stemming: str = "none"
    bm25_normalization: str = "NFKC + lowercase + alphanumeric tokens"
    hybrid_fusion: str = "reciprocal-rank-fusion"
    hybrid_rrf_k: int = 60
    hybrid_bm25_weight: float = 1.0
    hybrid_structure_weight: float = 1.0
    router_version: str = "deterministic-query-features-v1"
    fold_count: int = 5
    bootstrap_replicates: int = 2000
    bootstrap_seed: int = 20261122
    recall20_noninferiority_margin: float = -0.02
    primary_metric: str = "evidence_session_ndcg@10"
    secondary_metrics: tuple[str, ...] = (
        "evidence_session_recall@5",
        "evidence_session_recall@20",
    )
    operational_metrics: tuple[str, ...] = (
        "retrieved_evidence_tokens",
        "retrieval_latency_ms",
        "index_build_time_ms",
        "index_storage_size_bytes",
    )
    dataset_name: str = "xiaowu0162/longmemeval-cleaned"
    dataset_snapshot: str = "98d7416c24c778c2fee6e6f3006e7a073259d48f"
    dataset_file: str = "longmemeval_s_cleaned.json"
    dataset_bytes: int = 277383467
    dataset_sha256: str = "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442"
    dataset_license: str = "MIT"

    def to_dict(self) -> dict:
        row = asdict(self)
        row["sensitivity_token_budgets"] = list(self.sensitivity_token_budgets)
        row["secondary_metrics"] = list(self.secondary_metrics)
        row["operational_metrics"] = list(self.operational_metrics)
        return row


EXPERIMENT_CONFIG = RetrievalExperimentConfig()


ALLOWED_ROUTER_FEATURES = (
    "quoted_anchor_count",
    "identifier_anchor_count",
    "temporal_cue",
    "update_cue",
    "relationship_cue",
    "sequence_cue",
)

FORBIDDEN_ROUTER_INPUTS = (
    "answer",
    "evidence_session_ids",
    "answer_session_ids",
    "question_type",
    "question_id",
    "fold_id",
)
