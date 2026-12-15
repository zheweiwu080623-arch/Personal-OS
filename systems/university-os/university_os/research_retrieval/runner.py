"""Unified preflight and immutable experiment runner for RQ3."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .config import ALLOWED_ROUTER_FEATURES, EXPERIMENT_CONFIG, FORBIDDEN_ROUTER_INPUTS
from .dataset import LongMemEvalDataset, QueryRecord, load_longmemeval
from .folds import build_fold_manifest
from .indexes import (
    BM25Retriever,
    FixedHybridRetriever,
    RetrievalOutput,
    StructureEventRetriever,
)
from .metrics import (
    binary_ndcg_at_k,
    cluster_bootstrap_mean_ci,
    evidence_recall_at_k,
    grouped_values,
    mean,
)
from .router import DeterministicQueryRouter


FIXED_METHODS = (
    "bm25_lossless_history",
    "structure_event_entity_index",
    "fixed_hybrid_rrf",
)
ALL_METHODS = FIXED_METHODS + ("deterministic_query_feature_router",)
TIE_ORDER = {
    "fixed_hybrid_rrf": 0,
    "bm25_lossless_history": 1,
    "structure_event_entity_index": 2,
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def query_hash(query: QueryRecord) -> str:
    payload = {
        "question_id": query.question_id,
        "question": query.question,
        "history_group_id": query.history_group_id,
        "haystack_session_ids": list(query.haystack_session_ids),
        "turn_ids": [turn.turn_id for turn in query.turns],
    }
    return sha256_text(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def _git_info(repo: Path) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_CONFIG_")}
    try:
        commit = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout.strip()
        diff = subprocess.run(
            ["git", "-C", str(repo), "diff", "--binary", "--", "."],
            check=True,
            capture_output=True,
            env=env,
        ).stdout
        status = subprocess.run(
            ["git", "-C", str(repo), "status", "--short"],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        ).stdout
        return {
            "repository": repo.name,
            "commit": commit,
            "dirty": bool(status.strip()),
            "dirty_status_sha256": sha256_text(status),
            "dirty_diff_sha256": sha256_text(diff.decode("utf-8", errors="replace")),
        }
    except Exception as exc:  # noqa: BLE001
        return {"repository": repo.name, "error": f"{type(exc).__name__}: {exc}"}


def _method_for_name(name: str):
    if name == "bm25_lossless_history":
        return BM25Retriever()
    if name == "structure_event_entity_index":
        return StructureEventRetriever()
    if name == "fixed_hybrid_rrf":
        return FixedHybridRetriever()
    if name == "deterministic_query_feature_router":
        return DeterministicQueryRouter()
    raise ValueError(name)


def _run_method(name: str, query: QueryRecord, budget: int):
    retriever = _method_for_name(name)
    started = time.perf_counter()
    retriever.build(query)
    if name == "deterministic_query_feature_router":
        output, trace = retriever.route(query.question, budget=budget)
    else:
        output = retriever.retrieve(query.question, budget=budget)
        trace = None
    latency_ms = (time.perf_counter() - started) * 1000.0
    return output, trace, round(latency_ms, 6)


def _serialize_output(output: RetrievalOutput, latency_ms: float) -> dict:
    return {
        "method": output.method,
        "ranked_sessions": output.retrieved_session_ids,
        "evidence": [item.to_dict() for item in output.evidence],
        "retrieved_evidence_tokens": output.retrieved_evidence_tokens,
        "retrieval_latency_ms": latency_ms,
        "index_build_time_ms": round(output.index_build_time_ms, 6),
        "index_storage_size_bytes": output.index_storage_size_bytes,
        "truncated_at_rank": output.truncated_at_rank,
        "ranked_span_preview": [
            {
                "session_id": item.session_id,
                "turn_index": item.turn_index,
                "score": item.score,
                "rank": item.rank,
            }
            for item in output.ranked_spans[:50]
        ],
    }


def evaluate_dataset(
    dataset: LongMemEvalDataset,
    *,
    budget: int = EXPERIMENT_CONFIG.evidence_token_budget,
    fold_count: int = EXPERIMENT_CONFIG.fold_count,
) -> tuple[dict, list[dict], dict]:
    if dataset.fixture_status and dataset.fixture_status != "TEST_ONLY_SYNTHETIC_FIXTURE":
        raise ValueError("unknown fixture status")
    fold_manifest = build_fold_manifest(dataset.instances, fold_count=fold_count)
    fold_by_question = {
        row["question_id"]: row["fold_id"]
        for row in fold_manifest["records"]
    }
    per_question: list[dict] = []
    for query in dataset.instances:
        fold_id = fold_by_question[query.question_id]
        method_rows = []
        for method in ALL_METHODS:
            output, trace, latency_ms = _run_method(method, query, budget)
            row = {
                **_serialize_output(output, latency_ms),
                "question_id": query.question_id,
                "history_group_id": query.history_group_id,
                "question_type": query.question_type,
                "stratum": query.stratum,
                "fold_id": fold_id,
                "scoreable": not query.is_abstention,
                "method": method,
                "query_hash": query_hash(query),
            }
            if trace is not None:
                row["router_trace"] = trace.to_dict()
                forbidden = set(trace.forbidden_inputs_used)
                if forbidden:
                    raise ValueError(f"router used forbidden inputs: {sorted(forbidden)}")
            if query.is_abstention:
                row.update({
                    "scoring_status": "NOT_SCORED_ABSTENTION_NO_POSITIVE_EVIDENCE_TARGET",
                    "evidence_session_ndcg@10": None,
                    "evidence_session_recall@5": None,
                    "evidence_session_recall@20": None,
                })
            else:
                row.update({
                    "scoring_status": "SCORED",
                    "evidence_session_ndcg@10": binary_ndcg_at_k(
                        output.retrieved_session_ids,
                        query.evidence_session_ids,
                        10,
                    ),
                    "evidence_session_recall@5": evidence_recall_at_k(
                        output.retrieved_session_ids,
                        query.evidence_session_ids,
                        5,
                    ),
                    "evidence_session_recall@20": evidence_recall_at_k(
                        output.retrieved_session_ids,
                        query.evidence_session_ids,
                        20,
                    ),
                })
            per_question.append(row)
            method_rows.append(row)

    scoreable = [row for row in per_question if row["scoreable"]]
    folds = sorted({row["fold_id"] for row in scoreable})
    selection_by_fold = {}
    for held_out in folds:
        development = [row for row in scoreable if row["fold_id"] != held_out]
        candidates = {
            method: mean([
                row["evidence_session_ndcg@10"]
                for row in development
                if row["method"] == method
            ])
            for method in FIXED_METHODS
        }
        selected = sorted(
            candidates,
            key=lambda method: (-candidates[method], TIE_ORDER[method]),
        )[0]
        selection_by_fold[str(held_out)] = {
            "selected_fixed_baseline": selected,
            "selection_metric": "development_fold_mean_evidence_session_ndcg@10",
            "development_values": candidates,
            "tie_break": list(FIXED_METHODS),
        }

    metrics_by_method = {}
    per_fold = {}
    for method in ALL_METHODS:
        rows = [row for row in scoreable if row["method"] == method]
        metrics_by_method[method] = {
            "questions": len(rows),
            "evidence_session_ndcg@10": mean([row["evidence_session_ndcg@10"] for row in rows]),
            "evidence_session_recall@5": mean([row["evidence_session_recall@5"] for row in rows]),
            "evidence_session_recall@20": mean([row["evidence_session_recall@20"] for row in rows]),
            "retrieved_evidence_tokens": mean([row["retrieved_evidence_tokens"] for row in rows]),
            "retrieval_latency_ms": mean([row["retrieval_latency_ms"] for row in rows]),
            "index_build_time_ms": mean([row["index_build_time_ms"] for row in rows]),
            "index_storage_size_bytes": mean([row["index_storage_size_bytes"] for row in rows]),
        }
        for fold_id in folds:
            fold_rows = [row for row in rows if row["fold_id"] == fold_id]
            per_fold[f"{method}:fold-{fold_id}"] = {
                "questions": len(fold_rows),
                "evidence_session_ndcg@10": mean([row["evidence_session_ndcg@10"] for row in fold_rows]),
                "evidence_session_recall@5": mean([row["evidence_session_recall@5"] for row in fold_rows]),
                "evidence_session_recall@20": mean([row["evidence_session_recall@20"] for row in fold_rows]),
            }

    index = {
        (row["question_id"], row["method"]): row
        for row in per_question
        if row["scoreable"]
    }
    paired_rows = []
    for row in scoreable:
        if row["method"] != "deterministic_query_feature_router":
            continue
        baseline = selection_by_fold[str(row["fold_id"])]["selected_fixed_baseline"]
        baseline_row = index[(row["question_id"], baseline)]
        paired_rows.append({
            "question_id": row["question_id"],
            "history_group_id": row["history_group_id"],
            "fold_id": row["fold_id"],
            "selected_baseline": baseline,
            "delta_ndcg@10": row["evidence_session_ndcg@10"] - baseline_row["evidence_session_ndcg@10"],
            "delta_recall@20": row["evidence_session_recall@20"] - baseline_row["evidence_session_recall@20"],
        })
    primary_ci = cluster_bootstrap_mean_ci(
        grouped_values(paired_rows, "delta_ndcg@10"),
        replicates=EXPERIMENT_CONFIG.bootstrap_replicates,
        seed=EXPERIMENT_CONFIG.bootstrap_seed,
    )
    recall_ci = cluster_bootstrap_mean_ci(
        grouped_values(paired_rows, "delta_recall@20"),
        replicates=EXPERIMENT_CONFIG.bootstrap_replicates,
        seed=EXPERIMENT_CONFIG.bootstrap_seed + 1,
    )
    subgroup = {}
    for question_type in sorted({row["question_type"] for row in scoreable}):
        subgroup[question_type] = {}
        for method in ALL_METHODS:
            values = [
                row["evidence_session_ndcg@10"]
                for row in scoreable
                if row["question_type"] == question_type and row["method"] == method
            ]
            subgroup[question_type][method] = {
                "questions": len(values),
                "evidence_session_ndcg@10": mean(values),
            }
    abstentions = [
        row for row in per_question if not row["scoreable"]
    ]
    result_status = "INCONCLUSIVE"
    if primary_ci["ci_low"] > 0 and recall_ci["ci_low"] >= EXPERIMENT_CONFIG.recall20_noninferiority_margin:
        result_status = "SUPPORTED_FOR_THIS_BENCHMARK_ONLY"
    elif primary_ci["ci_high"] < 0:
        result_status = "CONTRADICTED"
    summary = {
        "schema": "uos.research.rq3-retrieval-result.v1",
        "experiment_version": EXPERIMENT_CONFIG.experiment_version,
        "fixture_status": dataset.fixture_status or "REAL_BENCHMARK",
        "dataset": dataset.metadata(),
        "evidence_token_budget": budget,
        "primary_outcome": EXPERIMENT_CONFIG.primary_metric,
        "secondary_outcomes": list(EXPERIMENT_CONFIG.secondary_metrics),
        "operational_outcomes": list(EXPERIMENT_CONFIG.operational_metrics),
        "noninferiority_margin_recall20": EXPERIMENT_CONFIG.recall20_noninferiority_margin,
        "fold_selections": selection_by_fold,
        "metrics_by_method": metrics_by_method,
        "per_fold": per_fold,
        "subgroup_by_question_type": subgroup,
        "paired_primary_ci": primary_ci,
        "paired_recall20_ci": recall_ci,
        "abstention_diagnostic": {
            "questions": len({row["question_id"] for row in abstentions}),
            "method_rows": len(abstentions),
            "status": "NOT_SCORED_NO_POSITIVE_EVIDENCE_TARGET",
        },
        "result_status": result_status,
        "reader_model_called": False,
        "limitations": [
            "Reader-free retrieval does not establish answer quality or Agent action quality.",
            "LongMemEval histories are simulated or human-edited.",
            "The test may generalize poorly to private personal histories.",
            "The recommended experiment is an extension/replication and not a novelty claim.",
        ],
        "forbidden_router_inputs": list(FORBIDDEN_ROUTER_INPUTS),
    }
    return summary, per_question, fold_manifest


def _run_directory(root: Path, prefix: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = root / f"{prefix}_{stamp}_{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def build_preflight(
    *,
    dataset_path: str | None,
    output_path: Path,
    protocol_path: Path | None = None,
) -> dict:
    free_bytes = shutil.disk_usage(WORK_ROOT).free if (WORK_ROOT := Path(__file__).resolve().parents[3]) else 0
    dataset_status = "WAITING_FOR_DATASET_APPROVAL"
    dataset_audit = {
        "name": EXPERIMENT_CONFIG.dataset_name,
        "snapshot": EXPERIMENT_CONFIG.dataset_snapshot,
        "file": EXPERIMENT_CONFIG.dataset_file,
        "expected_bytes": EXPERIMENT_CONFIG.dataset_bytes,
        "expected_sha256": EXPERIMENT_CONFIG.dataset_sha256,
        "license": EXPERIMENT_CONFIG.dataset_license,
        "downloaded": False,
        "verified": False,
    }
    schema_audit = None
    if dataset_path:
        loaded = load_longmemeval(
            Path(dataset_path),
            expected_sha256=EXPERIMENT_CONFIG.dataset_sha256,
            expected_size=EXPERIMENT_CONFIG.dataset_bytes,
            snapshot=EXPERIMENT_CONFIG.dataset_snapshot,
            license_name=EXPERIMENT_CONFIG.dataset_license,
        )
        if loaded.fixture_status:
            raise ValueError("real-dataset preflight cannot use a test fixture")
        dataset_status = "DATASET_VERIFIED"
        dataset_audit.update({
            "downloaded": True,
            "verified": True,
            **loaded.metadata(),
        })
        schema_audit = loaded.schema_report
    protocol_hash = ""
    if protocol_path and protocol_path.is_file():
        protocol_hash = sha256_file(protocol_path)
    result = {
        "schema": "uos.research.rq3-preflight.v1",
        "checked_at": utc_now(),
        "status": "IMPLEMENTATION_READY_WAITING_FOR_DATASET_APPROVAL"
        if dataset_status != "DATASET_VERIFIED"
        else "DATASET_VERIFIED_READY_FOR_USER_RUN_APPROVAL",
        "protocol_version": EXPERIMENT_CONFIG.protocol_version,
        "protocol_hash": protocol_hash,
        "implementation_status": "IMPLEMENTATION_READY",
        "dataset_gate": dataset_status,
        "dataset": dataset_audit,
        "schema_audit": schema_audit,
        "disk": {
            "free_bytes": free_bytes,
            "required_bytes": EXPERIMENT_CONFIG.dataset_bytes,
            "reserve_bytes": 512 * 1024 * 1024,
            "sufficient": free_bytes >= EXPERIMENT_CONFIG.dataset_bytes + 512 * 1024 * 1024,
        },
        "methods": list(ALL_METHODS),
        "router_features": list(ALLOWED_ROUTER_FEATURES),
        "forbidden_router_inputs": list(FORBIDDEN_ROUTER_INPUTS),
        "primary_metric": EXPERIMENT_CONFIG.primary_metric,
        "secondary_metrics": list(EXPERIMENT_CONFIG.secondary_metrics),
        "operational_metrics": list(EXPERIMENT_CONFIG.operational_metrics),
        "paid_api_calls": 0,
        "model_calls": 0,
        "external_gpu_calls": 0,
    }
    write_json(output_path, result)
    return result


def _run_manifest(
    *,
    dataset: LongMemEvalDataset,
    protocol_path: Path | None,
    command: str,
    fixture: bool,
) -> dict:
    repo = Path(__file__).resolve().parents[3]
    protocol_hash = sha256_file(protocol_path) if protocol_path and protocol_path.is_file() else ""
    return {
        "schema": "uos.research.rq3-run-manifest.v1",
        "run_id": uuid.uuid4().hex,
        "created_at": utc_now(),
        "experiment_version": EXPERIMENT_CONFIG.experiment_version,
        "protocol_version": EXPERIMENT_CONFIG.protocol_version,
        "protocol_hash": protocol_hash,
        "fixture_mode": fixture,
        "fixture_status": dataset.fixture_status,
        "dataset": dataset.metadata(),
        "config": EXPERIMENT_CONFIG.to_dict(),
        "preprocessing_version": "longmemeval-session-turn-v1",
        "retrieval_versions": {
            "bm25": BM25Retriever.version,
            "structure": StructureEventRetriever.version,
            "hybrid": FixedHybridRetriever.version,
            "router": EXPERIMENT_CONFIG.router_version,
        },
        "command": command,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "git": _git_info(repo),
        "reader_model": "NONE",
    }


def run_experiment(
    *,
    dataset_path: Path,
    output_root: Path,
    fixture: bool,
    approval_token: str = "",
    protocol_path: Path | None = None,
    command: str = "",
    budget: int | None = None,
    fold_count: int | None = None,
) -> dict:
    try:
        budget_value = int(
            EXPERIMENT_CONFIG.evidence_token_budget if budget is None else budget
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("budget must be an integer") from exc
    if not 512 <= budget_value <= 32768:
        raise ValueError("budget must be between 512 and 32768")
    try:
        fold_value = int(EXPERIMENT_CONFIG.fold_count if fold_count is None else fold_count)
    except (TypeError, ValueError) as exc:
        raise ValueError("fold_count must be an integer") from exc
    if not 2 <= fold_value <= 10:
        raise ValueError("fold_count must be between 2 and 10")
    if fixture:
        dataset = load_longmemeval(dataset_path)
        if dataset.fixture_status != "TEST_ONLY_SYNTHETIC_FIXTURE":
            raise ValueError("fixture mode requires TEST_ONLY_SYNTHETIC_FIXTURE")
        prefix = "TEST_ONLY_synthetic"
    else:
        required_token = f"APPROVE_G2R2_RQ3_{EXPERIMENT_CONFIG.dataset_sha256}_CPU_ONLY"
        if approval_token != required_token:
            raise PermissionError("exact user approval token is required for the real benchmark")
        dataset = load_longmemeval(
            dataset_path,
            expected_sha256=EXPERIMENT_CONFIG.dataset_sha256,
            expected_size=EXPERIMENT_CONFIG.dataset_bytes,
            snapshot=EXPERIMENT_CONFIG.dataset_snapshot,
            license_name=EXPERIMENT_CONFIG.dataset_license,
        )
        if dataset.fixture_status:
            raise ValueError("real benchmark path must not be a fixture")
        prefix = "RQ3_real"
    run_dir = _run_directory(output_root, prefix)
    manifest = _run_manifest(
        dataset=dataset,
        protocol_path=protocol_path,
        command=command,
        fixture=fixture,
    )
    manifest["config"]["evidence_token_budget"] = budget_value
    manifest["config"]["fold_count"] = fold_value
    write_json(run_dir / "RUN_MANIFEST.json", manifest)
    started = utc_now()
    try:
        summary, per_question, fold_manifest = evaluate_dataset(
            dataset, budget=budget_value, fold_count=fold_value
        )
        write_jsonl(run_dir / "per_question.jsonl", per_question)
        write_json(run_dir / "FOLD_MANIFEST.json", fold_manifest)
        write_json(run_dir / "RUN_RESULT.json", summary)
        artifacts = []
        for name in ("RUN_MANIFEST.json", "per_question.jsonl", "FOLD_MANIFEST.json", "RUN_RESULT.json"):
            path = run_dir / name
            artifacts.append({"name": name, "sha256": sha256_file(path), "bytes": path.stat().st_size})
        manifest.update({
            "started_at": started,
            "ended_at": utc_now(),
            "exit_status": "COMPLETED",
            "artifact_hashes": {row["name"]: row["sha256"] for row in artifacts},
            "result_status": summary["result_status"],
        })
        write_json(run_dir / "RUN_MANIFEST.json", manifest)
        summary["run_dir"] = str(run_dir)
        return summary
    except Exception as exc:
        failure = {
            "schema": "uos.research.rq3-run-failure.v1",
            "run_id": manifest["run_id"],
            "started_at": started,
            "ended_at": utc_now(),
            "status": "FAILED",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "fixture_mode": fixture,
        }
        write_json(run_dir / "RUN_FAILED.json", failure)
        manifest.update({
            "started_at": started,
            "ended_at": failure["ended_at"],
            "exit_status": "FAILED",
            "failure_file": "RUN_FAILED.json",
        })
        write_json(run_dir / "RUN_MANIFEST.json", manifest)
        raise


def run_fixture_experiment(
    *,
    dataset_path: Path,
    output_root: Path,
    protocol_path: Path | None = None,
    budget: int | None = None,
    fold_count: int | None = None,
) -> dict:
    return run_experiment(
        dataset_path=dataset_path,
        output_root=output_root,
        fixture=True,
        protocol_path=protocol_path,
        budget=budget,
        fold_count=fold_count,
        command="python -m university_os.research_retrieval.cli test-fixtures",
    )


def run_main_experiment(
    *,
    dataset_path: Path,
    output_root: Path,
    approval_token: str,
    protocol_path: Path,
) -> dict:
    return run_experiment(
        dataset_path=dataset_path,
        output_root=output_root,
        fixture=False,
        approval_token=approval_token,
        protocol_path=protocol_path,
        command="python -m university_os.research_retrieval.cli run",
    )


def record_completed_research_run(
    workspace,
    *,
    project_id: str,
    protocol_id: str,
    result: dict,
) -> dict:
    run_dir = Path(result["run_dir"])
    manifest = json.loads((run_dir / "RUN_MANIFEST.json").read_text(encoding="utf-8"))
    git = manifest.get("git") or {}
    return workspace.record_run({
        "project_id": project_id,
        "protocol_id": protocol_id,
        "code_repository": git.get("repository", "university-os"),
        "git_commit": git.get("commit", ""),
        "dirty_diff_sha256": git.get("dirty_diff_sha256", ""),
        "dataset_snapshot_sha256": manifest["dataset"]["sha256"],
        "environment": f"Python {manifest['python']} / {manifest['platform']}",
        "hardware": manifest["platform"],
        "configuration": manifest["config"],
        "random_seeds": [
            manifest["config"]["bootstrap_seed"],
            manifest["config"]["bootstrap_seed"] + 1,
        ],
        "command": manifest["command"],
        "started_at": manifest.get("started_at", ""),
        "ended_at": manifest.get("ended_at", ""),
        "status": "COMPLETED",
        "exit_status": manifest.get("exit_status", "COMPLETED"),
        "log_ref": "per_question.jsonl",
        "artifact_refs": [
            "RUN_MANIFEST.json",
            "RUN_RESULT.json",
            "per_question.jsonl",
            "FOLD_MANIFEST.json",
        ],
        "artifact_hashes": manifest.get("artifact_hashes", {}),
        "metrics": result.get("metrics_by_method", {}),
        "deviations": [],
        "reproduction_status": "NOT_ATTEMPTED",
    })
