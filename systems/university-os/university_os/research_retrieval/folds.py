"""Group-aware, label-independent five-fold manifest construction."""
from __future__ import annotations

from collections import Counter, defaultdict

from .dataset import QueryRecord


def build_fold_manifest(
    queries: list[QueryRecord],
    *,
    fold_count: int = 5,
) -> dict:
    if fold_count < 2:
        raise ValueError("fold_count must be at least 2")
    groups: dict[str, list[QueryRecord]] = defaultdict(list)
    for query in queries:
        groups[query.history_group_id].append(query)
    if not groups:
        raise ValueError("at least one history group is required")
    fold_count = min(fold_count, len(groups))

    group_rows = []
    strata_totals = Counter()
    for group_id, rows in groups.items():
        strata = Counter(row.stratum for row in rows)
        strata_totals.update(strata)
        group_rows.append({
            "group_id": group_id,
            "rows": rows,
            "strata": strata,
            "size": len(rows),
        })
    targets = {
        stratum: count / fold_count
        for stratum, count in strata_totals.items()
    }
    fold_counts = [Counter() for _ in range(fold_count)]
    fold_totals = [0] * fold_count
    assignment: dict[str, int] = {}

    for group in sorted(
        group_rows,
        key=lambda row: (-row["size"], row["group_id"]),
    ):
        best_fold = 0
        best_score = None
        for fold_index in range(fold_count):
            proposed = Counter(fold_counts[fold_index])
            proposed.update(group["strata"])
            score = sum(
                (proposed.get(stratum, 0) - target) ** 2
                for stratum, target in targets.items()
            )
            score += 0.001 * (fold_totals[fold_index] + group["size"])
            if best_score is None or score < best_score:
                best_score = score
                best_fold = fold_index
        assignment[group["group_id"]] = best_fold + 1
        fold_counts[best_fold].update(group["strata"])
        fold_totals[best_fold] += group["size"]

    records = []
    for query in queries:
        records.append({
            "question_id": query.question_id,
            "history_group_id": query.history_group_id,
            "stratum": query.stratum,
            "question_type": query.question_type,
            "is_abstention": query.is_abstention,
            "scoreable": not query.is_abstention,
            "fold_id": assignment[query.history_group_id],
        })
    records.sort(key=lambda row: row["question_id"])
    return {
        "schema": "uos.research.retrieval-fold-manifest.v1",
        "fold_count": fold_count,
        "group_count": len(groups),
        "records": records,
        "folds": [
            {
                "fold_id": index + 1,
                "question_count": fold_totals[index],
                "strata": dict(sorted(fold_counts[index].items())),
            }
            for index in range(fold_count)
        ],
        "grouping_key": "sha256(sorted(session_id, content_hash))",
        "stratification_key": "abstention or official question_type",
        "label_leakage": False,
    }
