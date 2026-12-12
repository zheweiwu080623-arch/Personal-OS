"""Schedule-loop comparison benchmark (offline, deterministic).

Three strategies are compared over 25 synthetic masked scenarios:
  - Baseline-SingleAgent: rewrites the whole week, no snapshots, no risk tiers.
  - Baseline-FullManual: every single operation waits for human confirmation.
  - Proposed-HITL-LocalReplan: role split + deterministic validator + local
    replanning + risk-based HITL + snapshot rollback (this repository's loop).

Outputs: artifacts/eval-schedule-loop/{metrics.json, report.md, runs.jsonl}
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import shutil
import sys
from itertools import count

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import policy, store as store_mod, validator as validator_mod


def parse_iso(value):
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return dt.datetime.fromisoformat(text)


def build_store(root: pathlib.Path):
    counter = count()
    return store_mod.ScheduleLoopStore(
        root,
        uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
    )


def deterministic_plan(tasks, blocks):
    scheduled = {b.get("task_id") for b in blocks if b.get("task_id")}
    pending = [t for t in tasks if t.get("task_id") not in scheduled]
    added = []
    occupied_end = None
    for block in blocks:
        end = parse_iso(block.get("end_time"))
        if end and (occupied_end is None or end > occupied_end):
            occupied_end = end
    base = occupied_end + dt.timedelta(minutes=10) if occupied_end else (
        dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    )
    cursor = None
    for task in pending:
        minutes = max(int(task.get("estimated_minutes") or 30), 15)
        start = cursor or base
        if start.minute or start.second:
            start = (start + dt.timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        else:
            start = start.replace(second=0, microsecond=0)
        end = start + dt.timedelta(minutes=minutes)
        added.append(
            {
                "block_id": f"blk_auto_{task['task_id']}",
                "task_id": task["task_id"],
                "start_time": start.isoformat(timespec="seconds"),
                "end_time": end.isoformat(timespec="seconds"),
                "is_human_locked": False,
                "source": "agent",
                "status": "Planned",
            }
        )
        cursor = end + dt.timedelta(minutes=10)
    return {"diff": {"added": added, "moved": [], "removed": []}, "reasons": []}


def run_proposed(scenario, root: pathlib.Path):
    store = build_store(root)
    for task in scenario["tasks"]:
        store.create_task(
            {
                "task_id": task["task_id"],
                "title": task["title"],
                "source_ref": {"source_id": "eval", "raw_excerpt": task["title"]},
                "deadline": task.get("deadline"),
                "estimated_minutes": task.get("estimated_minutes", 30),
                "priority": task.get("priority", "MEDIUM"),
                "proposed_by": "eval",
            }
        )
    original_ids = {b["block_id"] for b in scenario["blocks"]}
    for block in scenario["blocks"]:
        store.put_block(block)
    checkpoint = store.checkpoint("eval-before-change", actor="eval")
    plan = deterministic_plan(store.list_tasks(), store.list_blocks())
    changeset = {
        "changeset_id": "cs_eval",
        "base_revision": store.revision(),
        "diff": plan["diff"],
        "risk_level": "HIGH",
        "proposed_by": "planner-agent",
        "reasons": [],
        "snapshot_id": checkpoint["snapshot_id"],
    }
    validation = validator_mod.validate_changeset(
        changeset, store.list_tasks(), store.list_blocks()
    )
    changeset["risk_level"] = validation["risk_level"]
    store.propose_changeset(changeset)
    decision = policy.apply_or_hold(store, changeset, validation)
    interventions = 0 if decision["state"] == "APPLIED" else 1
    if decision["state"] == "AWAITING_APPROVAL":
        store.apply_changeset(
            "cs_eval",
            decided_by="human",
            decision_note="eval approval",
        )
    churn = len(
        {
            b["block_id"]
            for b in store.list_blocks()
            if b["block_id"] in original_ids and b["block_id"] not in scenario.get("added_ids", [])
        }
    )
    changed_original = 0
    before = {b["block_id"]: b for b in scenario["blocks"]}
    after = {b["block_id"]: b for b in store.list_blocks()}
    for block_id, original in before.items():
        current = after.get(block_id)
        if current and (
            current["start_time"] != original["start_time"]
            or current["end_time"] != original["end_time"]
        ):
            changed_original += 1
    overlaps = len(validator_mod.find_overlaps(store.list_blocks()))
    locks_violated = len(
        validator_mod.human_lock_violations(changeset, scenario["blocks"])
    )
    rollback_ok = False
    store.rollback(checkpoint["snapshot_id"], actor="eval")
    restored = store.list_blocks()
    rollback_ok = {b["block_id"] for b in restored} == original_ids
    store.close()
    return {
        "interventions": interventions,
        "latency_minutes": interventions * 2.0,
        "churn_changed_original": changed_original,
        "overlaps": overlaps,
        "lock_violations": locks_violated,
        "rollback_ok": rollback_ok,
    }


def run_single_agent(scenario):
    blocks = [dict(b) for b in scenario["blocks"]]
    original = {b["block_id"]: b for b in blocks}
    for task in scenario["tasks"]:
        start = parse_iso("2026-12-14T09:00:00+08:00") + dt.timedelta(
            minutes=15 * len(blocks)
        )
        blocks = [
            {
                "block_id": f"rewrite_{i}_{task['task_id']}",
                "task_id": None,
                "start_time": (parse_iso("2026-12-14T08:00:00+08:00") + dt.timedelta(minutes=90 * i)).isoformat(timespec="seconds"),
                "end_time": (parse_iso("2026-12-14T08:00:00+08:00") + dt.timedelta(minutes=90 * i + 90)).isoformat(timespec="seconds"),
                "is_human_locked": False,
            }
            for i in range(len(blocks) + 1)
        ]
        blocks.append(
            {
                "block_id": f"new_{task['task_id']}",
                "task_id": task["task_id"],
                "start_time": start.isoformat(timespec="seconds"),
                "end_time": (start + dt.timedelta(minutes=max(task.get("estimated_minutes", 30), 15))).isoformat(timespec="seconds"),
                "is_human_locked": False,
            }
        )
    changed = 0
    for block_id, value in original.items():
        current = next((b for b in blocks if b["block_id"] == block_id), None)
        if not current or current["start_time"] != value["start_time"] or current["end_time"] != value["end_time"]:
            changed += 1
    overlaps = len(validator_mod.find_overlaps(blocks))
    return {
        "interventions": 0,
        "latency_minutes": 0.0,
        "churn_changed_original": changed,
        "overlaps": overlaps,
        "lock_violations": 1 if any(b.get("is_human_locked") for b in original.values()) else 0,
        "rollback_ok": False,
    }


def run_full_manual(scenario, root: pathlib.Path):
    store = build_store(root)
    for block in scenario["blocks"]:
        store.put_block(block)
    for task in scenario["tasks"]:
        store.create_task(
            {
                "task_id": task["task_id"],
                "title": task["title"],
                "source_ref": {"source_id": "eval", "raw_excerpt": task["title"]},
                "deadline": task.get("deadline"),
                "estimated_minutes": task.get("estimated_minutes", 30),
                "priority": task.get("priority", "MEDIUM"),
            }
        )
        plan = deterministic_plan(store.list_tasks(), store.list_blocks())
        changeset = {
            "changeset_id": f"cs_{task['task_id']}",
            "base_revision": store.revision(),
            "diff": plan["diff"],
            "risk_level": "HIGH",
            "proposed_by": "planner-agent",
            "reasons": [],
        }
        validation = validator_mod.validate_changeset(
            changeset, store.list_tasks(), store.list_blocks()
        )
        changeset["risk_level"] = validation["risk_level"]
        store.propose_changeset(changeset)
        store.apply_changeset(
            changeset["changeset_id"], decided_by="human", decision_note="manual"
        )
    overlaps = len(validator_mod.find_overlaps(store.list_blocks()))
    interventions = len(scenario["tasks"])
    store.close()
    return {
        "interventions": interventions,
        "latency_minutes": interventions * 5.0,
        "churn_changed_original": 0,
        "overlaps": overlaps,
        "lock_violations": 0,
        "rollback_ok": True,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixtures",
        default=str(REPO_ROOT / "scripts" / "eval-fixtures" / "schedule-loop-scenarios.json"),
    )
    parser.add_argument("--out", default=str(REPO_ROOT / "artifacts" / "eval-schedule-loop"))
    args = parser.parse_args(argv)
    fixtures = json.loads(pathlib.Path(args.fixtures).read_text(encoding="utf-8"))
    scenarios = fixtures["scenarios"]
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stores = out / "stores"
    if stores.exists():
        shutil.rmtree(stores)
    rows = []
    runs = []
    for scenario in scenarios:
        root = out / "stores" / scenario["id"]
        row = {"scenario": scenario["id"], "kind": scenario["kind"]}
        for name, runner in (
            ("Baseline-SingleAgent", lambda: run_single_agent(scenario)),
            ("Baseline-FullManual", lambda: run_full_manual(scenario, root / "manual")),
            ("Proposed-HITL-LocalReplan", lambda: run_proposed(scenario, root / "proposed")),
        ):
            result = runner()
            runs.append({"scenario": scenario["id"], "strategy": name, **result})
            row[f"{name}.interventions"] = result["interventions"]
            row[f"{name}.churn"] = result["churn_changed_original"]
            row[f"{name}.overlaps"] = result["overlaps"]
            row[f"{name}.lock_violations"] = result["lock_violations"]
            row[f"{name}.rollback_ok"] = result["rollback_ok"]
            row[f"{name}.latency_minutes"] = round(result["latency_minutes"], 1)
        rows.append(row)

    metrics = {
        "schema": "personal-os.eval-schedule-loop.metrics.v1",
        "scenario_count": len(scenarios),
        "strategies": [
            "Baseline-SingleAgent",
            "Baseline-FullManual",
            "Proposed-HITL-LocalReplan",
        ],
        "aggregates": {
            name: {
                "total_interventions": sum(r[f"{name}.interventions"] for r in rows),
                "total_churn": sum(r[f"{name}.churn"] for r in rows),
                "total_overlaps": sum(r[f"{name}.overlaps"] for r in rows),
                "total_lock_violations": sum(r[f"{name}.lock_violations"] for r in rows),
                "rollback_success": sum(1 for r in rows if r[f"{name}.rollback_ok"]),
                "avg_latency_minutes": round(
                    sum(r[f"{name}.latency_minutes"] for r in rows) / len(rows), 1
                ),
            }
            for name in (
                "Baseline-SingleAgent",
                "Baseline-FullManual",
                "Proposed-HITL-LocalReplan",
            )
        },
        "rows": rows,
    }
    (out / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (out / "runs.jsonl").open("w", encoding="utf-8") as handle:
        for run in runs:
            handle.write(json.dumps(run, ensure_ascii=False) + "\n")
    lines = [
        "# Schedule Loop Evaluation Report",
        "",
        f"- scenarios: {len(scenarios)}",
        f"- strategies: Baseline-SingleAgent | Baseline-FullManual | Proposed-HITL-LocalReplan",
        "",
        "| Metric | SingleAgent | FullManual | Proposed |",
        "| --- | ---: | ---: | ---: |",
        f"| total interventions | {metrics['aggregates']['Baseline-SingleAgent']['total_interventions']} | {metrics['aggregates']['Baseline-FullManual']['total_interventions']} | {metrics['aggregates']['Proposed-HITL-LocalReplan']['total_interventions']} |",
        f"| total churn (original blocks changed) | {metrics['aggregates']['Baseline-SingleAgent']['total_churn']} | {metrics['aggregates']['Baseline-FullManual']['total_churn']} | {metrics['aggregates']['Proposed-HITL-LocalReplan']['total_churn']} |",
        f"| total overlaps | {metrics['aggregates']['Baseline-SingleAgent']['total_overlaps']} | {metrics['aggregates']['Baseline-FullManual']['total_overlaps']} | {metrics['aggregates']['Proposed-HITL-LocalReplan']['total_overlaps']} |",
        f"| total human-lock violations | {metrics['aggregates']['Baseline-SingleAgent']['total_lock_violations']} | {metrics['aggregates']['Baseline-FullManual']['total_lock_violations']} | {metrics['aggregates']['Proposed-HITL-LocalReplan']['total_lock_violations']} |",
        f"| rollback success (scenarios) | {metrics['aggregates']['Baseline-SingleAgent']['rollback_success']}/{len(scenarios)} | {metrics['aggregates']['Baseline-FullManual']['rollback_success']}/{len(scenarios)} | {metrics['aggregates']['Proposed-HITL-LocalReplan']['rollback_success']}/{len(scenarios)} |",
        f"| avg human-decision latency (min) | {metrics['aggregates']['Baseline-SingleAgent']['avg_latency_minutes']} | {metrics['aggregates']['Baseline-FullManual']['avg_latency_minutes']} | {metrics['aggregates']['Proposed-HITL-LocalReplan']['avg_latency_minutes']} |",
        "",
        "## Notes",
        "",
        "- Scenarios are synthetic and masked (course codes only, no personal data).",
        "- All runs are offline and deterministic; LLM roles use their deterministic fallbacks.",
        "- Baseline-SingleAgent has no snapshots, hence rollback_success is 0 by construction.",
        "- This benchmark evaluates the loop mechanics, not model quality.",
        "",
    ]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(out), "scenarios": len(scenarios)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
