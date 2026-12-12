"""Metric definitions and group-aware statistical reporting."""
from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict


def unique_in_order(values: list[str]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def evidence_recall_at_k(
    retrieved_session_ids: list[str],
    relevant_session_ids: tuple[str, ...] | list[str],
    k: int,
) -> float:
    relevant = set(relevant_session_ids)
    if not relevant:
        raise ValueError("recall@k is undefined without relevant sessions")
    retrieved = set(unique_in_order(retrieved_session_ids)[:k])
    return len(retrieved & relevant) / len(relevant)


def binary_ndcg_at_k(
    retrieved_session_ids: list[str],
    relevant_session_ids: tuple[str, ...] | list[str],
    k: int = 10,
) -> float:
    relevant = set(relevant_session_ids)
    if not relevant:
        raise ValueError("NDCG@k is undefined without relevant sessions")
    ranked = unique_in_order(retrieved_session_ids)[:k]
    dcg = sum(
        1.0 / math.log2(index + 1)
        for index, session_id in enumerate(ranked, start=1)
        if session_id in relevant
    )
    ideal_count = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(index + 1) for index in range(1, ideal_count + 1))
    return dcg / idcg if idcg else 0.0


def mean(values: list[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def percentile(values: list[float], quantile: float) -> float:
    if not values:
        raise ValueError("percentile requires values")
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def cluster_bootstrap_mean_ci(
    values_by_group: dict[str, list[float]],
    *,
    replicates: int,
    seed: int,
    alpha: float = 0.05,
) -> dict:
    groups = sorted(values_by_group)
    if not groups:
        raise ValueError("bootstrap requires at least one group")
    rng = random.Random(seed)
    samples = []
    for _ in range(replicates):
        selected = [rng.choice(groups) for _ in groups]
        flattened = [
            value
            for group in selected
            for value in values_by_group[group]
        ]
        samples.append(statistics.fmean(flattened))
    observed = statistics.fmean(
        value for group in groups for value in values_by_group[group]
    )
    return {
        "estimate": observed,
        "ci_low": percentile(samples, alpha / 2.0),
        "ci_high": percentile(samples, 1.0 - alpha / 2.0),
        "replicates": replicates,
        "seed": seed,
        "resampling_unit": "history_group_id",
    }


def grouped_values(rows: list[dict], key: str, group_key: str = "history_group_id") -> dict[str, list[float]]:
    result: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        result[str(row[group_key])].append(float(row[key]))
    return dict(result)
