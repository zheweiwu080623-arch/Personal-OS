"""Install the G2-R2 retrieval readiness state without downloading or running S."""
from __future__ import annotations

import hashlib
import json
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from university_os.research import ResearchWorkspace  # noqa: E402
from university_os.research_retrieval.config import EXPERIMENT_CONFIG  # noqa: E402


WORKSPACE = REPO.parent
DATA_DIR = REPO / "personal"
OUTPUT = WORKSPACE / "outputs" / "POS-RESEARCH-G2-R2-2026-11-22"
PROTOCOL = OUTPUT / "EXPERIMENT_PROTOCOL_G2R2_V3.md"
FIXTURE = REPO / "tests" / "fixtures" / "research_retrieval" / "test_only_synthetic_longmemeval_s.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def find_text(rows: list[dict], fragment: str) -> dict:
    needle = fragment.lower()
    return next(
        row for row in rows if needle in str(row.get("text") or "").lower()
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--output-dir", default=str(OUTPUT))
    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    output_dir = Path(args.output_dir)
    if not PROTOCOL.is_file():
        raise SystemExit("G2-R2 protocol v3 is missing")
    if not FIXTURE.is_file():
        raise SystemExit("TEST_ONLY fixture is missing")
    workspace = ResearchWorkspace(data_dir)
    workspace.initialize()
    state = workspace.state()
    project = next(
        row for row in state["projects"]
        if row["title"] == "Agent Memory & Context Continuity"
    )
    question = find_text(state["questions"], "query-feature router")
    hypothesis = next(
        row for row in state["hypotheses"]
        if row.get("question_id") == question["id"]
    )
    protocol = state["protocols"][0]
    dataset = next(
        row for row in state["datasets"]
        if row["title"] == "LongMemEval-S cleaned full-history"
    )
    protocol_hash = sha256(PROTOCOL)
    config = EXPERIMENT_CONFIG.to_dict()
    implementation_metadata = {
        "config": config,
        "protocol_file": PROTOCOL.name,
        "test_fixture": "university-os/tests/fixtures/research_retrieval/test_only_synthetic_longmemeval_s.json",
        "test_fixture_status": "TEST_ONLY_SYNTHETIC_FIXTURE",
        "implementation_status": "IMPLEMENTATION_READY",
        "preflight_status": "WAITING_FOR_DATASET_APPROVAL",
        "dataset_verified": False,
        "main_benchmark_executed": False,
        "dataset_acquisition_token": "APPROVE_G2R2_LONGMEMEVAL_S_D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442",
        "experiment_run_token": "APPROVE_G2R2_RQ3_D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442_CPU_ONLY",
        "primary_metric": config["primary_metric"],
        "secondary_metrics": config["secondary_metrics"],
        "operational_metrics": config["operational_metrics"],
        "offline_tests": {
            "status": "PASS",
            "total": 15,
            "scientific_result": False,
        },
    }
    workspace.update_project(project["id"], {
        "stage": "METHOD_DESIGN",
        "maturity": "LITERATURE_SUPPORTED",
        "next_action": (
            "Review the G2-R2 Run Readiness Memo. To proceed, explicitly approve RQ3, "
            "the 277,383,467-byte LongMemEval-S download and the CPU-only retrieval run."
        ),
    })
    workspace.update_hypothesis(hypothesis["id"], {
        "statement": (
            "At the frozen evidence-token budget, a deterministic query-text-feature router "
            "improves evidence-session NDCG@10 over the predeclared fixed retrieval baselines "
            "on held-out LongMemEval-S questions while maintaining acceptable Recall@20."
        ),
        "expected_outcome": (
            "A positive paired NDCG@10 difference versus the fold-selected fixed baseline, "
            "with the 95% group-aware bootstrap interval above zero and Recall@20 no worse "
            "than the frozen -0.02 non-inferiority margin."
        ),
        "proposed_comparison": (
            "Router versus fold-selected strongest fixed baseline among BM25, deterministic "
            "structure index and fixed RRF hybrid."
        ),
        "falsification_condition": (
            "The NDCG@10 interval includes or is below zero, Recall@20 violates the -0.02 "
            "margin, or forbidden labels enter routing."
        ),
        "alternative_explanations": [
            "Router cue rules may proxy for question type.",
            "The deterministic structure index may omit important named entities.",
            "BM25 may dominate and make routing unnecessary.",
            "Retrieval gains may not transfer to downstream answer generation.",
        ],
        "required_measurements": [
            "evidence-session NDCG@10",
            "evidence-session Recall@5",
            "evidence-session Recall@20",
            "retrieved evidence tokens",
            "retrieval latency",
            "index build time",
            "index storage size",
        ],
        "resource_feasibility": "HIGH",
        "status": "LITERATURE_SUPPORTED",
    })
    workspace.update_dataset(dataset["id"], {
        "source_url": (
            "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/"
            "resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/"
            "longmemeval_s_cleaned.json"
        ),
        "download_gate": "WAITING_FOR_DATASET_APPROVAL",
        "expected_snapshot": "98d7416c24c778c2fee6e6f3006e7a073259d48f",
        "download_preflight_status": "PASS_DISK_AND_INTEGRITY_POLICY_READY",
        "limitations": [
            "English only",
            "Synthetic or human-edited histories",
            "Retrieval-only metrics do not prove answer quality",
            "Dataset file has not been downloaded in G2-R2",
        ],
    })
    workspace.update_protocol(protocol["id"], {
        "question_id": question["id"],
        "hypothesis_id": hypothesis["id"],
        "objective": (
            "Run a reader-free, fixed-budget retrieval comparison on LongMemEval-S between "
            "BM25, deterministic structure-guided retrieval, fixed RRF hybrid and a "
            "deterministic query-text-feature router."
        ),
        "dataset_ref": dataset["id"],
        "dataset_version": "2025-09-cleaned / HF 98d7416c",
        "dataset_license": "MIT",
        "split": (
            "Five group-aware stratified folds by history hash; abstention questions excluded "
            "from answerable metrics and retained as a separate diagnostic."
        ),
        "baselines": [
            "BM25 lossless turn history",
            "deterministic structure event/entity index",
            "fixed reciprocal-rank-fusion hybrid",
        ],
        "proposed_methods": ["deterministic query-text-feature router"],
        "control_variables": [
            "same dataset snapshot",
            "same turn parsing",
            "same unicode-lexical-v1 tokenizer",
            "same 8192-token budget",
            "same scoring code",
        ],
        "independent_variables": ["retrieval strategy"],
        "dependent_variables": [
            "evidence-session NDCG@10",
            "evidence-session Recall@5",
            "evidence-session Recall@20",
            "retrieved evidence tokens",
            "retrieval latency",
            "index build time",
            "index storage size",
        ],
        "metrics": [
            "evidence-session NDCG@10",
            "evidence-session Recall@5",
            "evidence-session Recall@20",
            "retrieved evidence tokens",
            "retrieval latency",
            "index build time",
            "index storage size",
        ],
        "random_seeds": [11, 23, 37, 53, 71],
        "repetition_count": 5,
        "expected_result": (
            "Unknown. The implementation is ready, but no real benchmark may run until the "
            "user explicitly approves the dataset and experiment."
        ),
        "stopping_conditions": [
            "Stop without approval.",
            "Stop on dataset size or SHA-256 mismatch.",
            "Stop on schema, duplicate-history or evidence-label validation failure.",
            "Stop if router traces contain forbidden inputs.",
        ],
        "resource_estimate": (
            "Dataset: 277,383,467 bytes. Retrieval/indexing: local CPU, no reader model. "
            "Preflight reserve: 512 MiB beyond the dataset file."
        ),
        "reader_requirement": "NONE - reader-free retrieval only",
        "estimated_cost": "0 RMB; local CPU and disk only",
        "execution_prerequisites": [
            "Explicit approval of RQ3",
            "Explicit approval to download LongMemEval-S snapshot 98d7416c",
            "Dataset size and SHA-256 verification",
            "Offline unit tests pass",
            "No paid API/model, GPU or external compute",
        ],
        "sample_plan": (
            "470 answerable questions in five group-aware stratified folds; 30 abstentions "
            "reported separately; 2,000-replicate group bootstrap."
        ),
        "limitations": [
            "Reader-free retrieval does not establish answer quality.",
            "LongMemEval histories are simulated or human-edited.",
            "The result will be a limited extension/replication, not a novelty claim.",
            "The deterministic entity/temporal extractor may miss semantic structure.",
            "Single-benchmark results do not generalize to personal histories.",
        ],
        "validity_risks": [
            "Question-type proxy leakage through query cues",
            "Shared history dependence without grouping",
            "Token budget implementation drift",
            "Evidence-session label errors",
            "Post-test metric or threshold changes",
        ],
        "mandatory_validity_checks": [
            "group history fold integrity",
            "forbidden router input audit",
            "equal token budget enforcement",
            "duplicate session handling",
            "all predeclared metrics reported",
            "paired group bootstrap",
            "immutable artifact hashes",
        ],
        "implementation_status": "IMPLEMENTATION_READY",
        "preflight_status": "WAITING_FOR_DATASET_APPROVAL",
        "dataset_gate": "WAITING_FOR_DATASET_APPROVAL",
        "approval_gate": (
            "Runs: APPROVE_G2R2_RQ3_D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442_CPU_ONLY; "
            "Download: APPROVE_G2R2_LONGMEMEVAL_S_D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442"
        ),
        "retrieval_methods": [
            "bm25_lossless_history",
            "structure_event_entity_index",
            "fixed_hybrid_rrf",
            "deterministic_query_feature_router",
        ],
        "implementation_metadata": implementation_metadata,
        "protocol_hash": protocol_hash,
        "status": "DRAFT",
    })

    memo = workspace.generate_memo(project["id"], {
        "memo_type": "RESEARCH_DECISION_BRIEF",
        "title": "G2-R2 Run Readiness & Experiment Approval Memo",
        "decision_brief": {
            "field_map": {
                "Protocol": "v3 DRAFT; parameters frozen before any real dataset access.",
                "Implementation": "Four deterministic retrieval methods, unified evaluator, grouped folds, token budget and bootstrap are implemented.",
                "Dataset gate": "LongMemEval-S is not downloaded; exact snapshot, size and SHA-256 are frozen.",
                "Scientific status": "TEST_ONLY fixtures pass; no scientific result exists.",
                "Run status": "Existing run remains PLANNED; no new real run recorded.",
            },
            "recommendation": (
                "Do not run yet. The implementation is ready for explicit user approval of RQ3, "
                "the 277,383,467-byte LongMemEval-S download and a local CPU-only retrieval run. "
                "The exact required approval tokens are recorded in the protocol and memo metadata."
            ),
            "user_decision": [
                "Approve RQ3 as the selected research question.",
                "Approve or reject the LongMemEval-S download.",
                "Approve or revise the frozen v3 protocol.",
                "Confirm local CPU-only, reader-free, zero-paid-provider execution.",
            ],
        },
    })
    summary = {
        "schema": "uos.research.g2r2-install-summary.v1",
        "project_id": project["id"],
        "question_id": question["id"],
        "hypothesis_id": hypothesis["id"],
        "protocol_id": protocol["id"],
        "protocol_version": next(
            row["version"] for row in workspace.state()["protocols"] if row["id"] == protocol["id"]
        ),
        "protocol_hash": protocol_hash,
        "dataset_id": dataset["id"],
        "memo_id": memo["id"],
        "memo_version": memo["version"],
        "implementation_status": "IMPLEMENTATION_READY",
        "preflight_status": "WAITING_FOR_DATASET_APPROVAL",
        "main_benchmark_executed": False,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "INSTALL_SUMMARY.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
