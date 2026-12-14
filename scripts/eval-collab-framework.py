#!/usr/bin/env python3
"""Dual-scenario evaluation for the Phase C collaboration framework.

Covers:

* Today scenarios: intake -> multi-task decomposition -> time-anchor
  validation -> conflict hold -> human approval write-back -> projection sync;
* Research scenarios: objective decomposition -> role dispatch (researcher +
  critic) -> structured draft generation -> linked schedule block proposal
  through the mandatory ``propose -> validate -> apply_or_hold`` gate.

``--mode offline`` (default, CI) uses an in-process scripted provider so the
run is deterministic and never touches the network.  ``--mode live`` uses the
configured provider router and refuses to fabricate a live run when no
provider command is configured.  Outputs are sanitized: no environment values
or credentials are ever written to ``metrics.json`` or ``report.md``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys
import tempfile
import time
from itertools import count

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
RELAY_PATH = REPO_ROOT / "services" / "agent-relay"
for _path in (UOS_PATH, RELAY_PATH):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from schedule_agents.collab_config import build_router, load_config  # noqa: E402
from schedule_agents.envelope import TaskEnvelope  # noqa: E402
from schedule_agents.handlers.research import ResearchTaskHandler  # noqa: E402
from schedule_agents.providers import FakeProvider, ProviderRouter  # noqa: E402
from schedule_agents.roles import parse_iso  # noqa: E402
from schedule_agents.workflow import ScheduleLoopWorkflow  # noqa: E402
from university_os.schedule_loop import store as store_mod  # noqa: E402
from university_os.schedule_loop import writeback as writeback_mod  # noqa: E402

METRICS_SCHEMA = "personal-os.collab-framework.eval.metrics.v1"
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}|\b[A-Za-z0-9_\-]{40,}\b)"
)


def redact(text: str) -> str:
    return SECRET_RE.sub("<redacted>", str(text or ""))


def provider_configured() -> bool:
    return bool(os.environ.get("SCHEDULE_LOOP_LLM_CMD") or os.environ.get("UNIVERSITY_OS_LLM_CMD"))


def scripted_router(script: dict) -> ProviderRouter:
    return ProviderRouter(
        {"fake": FakeProvider(script)},
        {"ingest": "fake", "planner": "fake", "critic": "fake", "researcher": "fake"},
    )


def live_router() -> ProviderRouter:
    config_path = os.environ.get("COLLAB_CONFIG_PATH") or str(
        REPO_ROOT / "apps" / "cairn" / "data" / "collab-config.json"
    )
    return build_router(load_config(config_path))


def check(name: str, ok: bool, detail=None) -> dict:
    item = {"name": name, "ok": bool(ok)}
    if detail is not None:
        item["detail"] = detail
    return item


def run_today(scenario: dict, *, mode: str) -> dict:
    started = time.perf_counter()
    now_text = scenario["now"]
    now_dt = parse_iso(now_text)
    checks: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="collab-eval-today-") as tmp:
        root = pathlib.Path(tmp)
        counter = count()
        store = store_mod.ScheduleLoopStore(
            root / "ledger",
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: now_text,
        )
        try:
            for block in scenario.get("pre_blocks") or []:
                store.put_block(block)
            if mode == "offline":
                script = {
                    "Extract standardized": json.dumps(
                        scenario.get("scripted_tasks") or [], ensure_ascii=False
                    )
                }
                router = scripted_router(script)
            else:
                router = live_router()
            workflow = ScheduleLoopWorkflow(store, router)
            line = {
                "schema": "personal-os.schedule-loop.intake.v1",
                "id": scenario["id"],
                "ts": now_text,
                "source": "eval-collab",
                "text": scenario["text"],
            }
            try:
                result = workflow.process_intake_line(
                    line, offline=False, now=lambda: now_text, tz="+08:00"
                )
            except Exception as exc:  # evaluation must never crash on one fixture
                result = {"task_id": None, "reason": redact(str(exc))[:200]}

            checks.append(check("intake", bool(result.get("task_id"))))
            tasks = store.list_tasks()
            expected_tasks = int(scenario["expected_tasks"])
            checks.append(
                check(
                    "decompose",
                    len(tasks) == expected_tasks,
                    {"expected": expected_tasks, "actual": len(tasks)},
                )
            )

            changeset_id = result.get("changeset_id")
            record = store.get_changeset(changeset_id) if changeset_id else None
            added_blocks = list((record or {}).get("diff", {}).get("added") or [])
            anchor_ok = True
            for expected in scenario.get("expected_deadlines") or []:
                anchor_ok = anchor_ok and any(
                    str(task.get("deadline") or "") == expected for task in tasks
                )
            for block in added_blocks:
                start = parse_iso(block.get("start_time"))
                end = parse_iso(block.get("end_time"))
                anchor_ok = anchor_ok and bool(
                    start and end and end > start and (now_dt is None or start >= now_dt)
                )
            checks.append(check("time_anchor", anchor_ok))

            expect_held = bool(scenario.get("expect_held"))
            held_actual = bool(record and record.get("status") == "AwaitingApproval")
            hold_ok = record is not None and held_actual == expect_held
            if expect_held:
                hold_ok = hold_ok and record.get("risk_level") == "HIGH"
            checks.append(
                check(
                    "conflict_hold",
                    hold_ok,
                    {
                        "held": held_actual,
                        "risk_level": (record or {}).get("risk_level"),
                    },
                )
            )

            if held_actual:
                decision = workflow.apply_decision(
                    {
                        "decision": "approve",
                        "changeset_id": changeset_id,
                        "note": "eval approval",
                    }
                )
                approval_ok = bool(decision.get("ok"))
            else:
                approval_ok = bool(record and record.get("status") == "Applied")
            checks.append(check("approval_writeback", approval_ok))

            locked_ok = True
            if scenario.get("expect_locked_block_unchanged"):
                original = (scenario.get("pre_blocks") or [None])[0]
                current = (
                    store.get_block(original["block_id"]) if original else None
                )
                locked_ok = bool(
                    original
                    and current
                    and current.get("is_human_locked") is True
                    and current.get("start_time") == original.get("start_time")
                    and current.get("end_time") == original.get("end_time")
                )

            target = root / "writeback"
            sync = writeback_mod.sync(store, target)
            blocks_payload = json.loads(
                (target / "schedule_loop" / "schedule_loop_blocks.json").read_text(
                    encoding="utf-8"
                )
            )
            tasks_payload = json.loads(
                (target / "store" / "tasks.json").read_text(encoding="utf-8")
            )
            loop_tasks = [
                item for item in tasks_payload if item.get("source") == "schedule_loop"
            ]
            projection_ok = (
                bool(sync.get("ok"))
                and len(loop_tasks) == expected_tasks
                and len(blocks_payload.get("blocks") or []) >= len(added_blocks)
                and locked_ok
            )
            checks.append(check("projection_sync", projection_ok))

            passed = all(item["ok"] for item in checks)
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "id": scenario["id"],
                "kind": scenario.get("kind"),
                "expect_held": expect_held,
                "passed": passed,
                "checks": checks,
                "latency_ms": latency_ms,
                "held": held_actual,
                "risk_level": (record or {}).get("risk_level"),
                "tasks": len(tasks),
                "blocks_added": len(added_blocks),
                "fallback_used": bool(result.get("fallback_used")),
            }
        finally:
            store.close()


def run_research(scenario: dict, *, mode: str) -> dict:
    started = time.perf_counter()
    now_text = scenario["now"]
    checks: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="collab-eval-research-") as tmp:
        root = pathlib.Path(tmp)
        counter = count()
        store = store_mod.ScheduleLoopStore(
            root / "ledger",
            uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
            now=lambda: now_text,
        )
        try:
            writeback = root / "writeback"
            if mode == "offline":
                script: dict[str, str] = {}
                if scenario.get("scripted_research") is not None:
                    script["research planning agent"] = json.dumps(
                        scenario["scripted_research"], ensure_ascii=False
                    )
                if scenario.get("scripted_critic") is not None:
                    script["Review the structured research draft"] = json.dumps(
                        scenario["scripted_critic"], ensure_ascii=False
                    )
                router = scripted_router(script)
            else:
                router = live_router()
            envelope = TaskEnvelope(
                task_type="research",
                source="eval-collab",
                objective=scenario["objective"],
                idempotency_key=scenario["id"],
                context_refs=list(scenario.get("context_refs") or []),
                constraints=list(scenario.get("constraints") or []),
                payload=dict(scenario.get("payload") or {}),
            )
            try:
                result = ResearchTaskHandler().handle(
                    envelope,
                    {
                        "store": store,
                        "router": router,
                        "offline": False,
                        "ts": now_text,
                        "tz": "+08:00",
                        "writeback_dir": str(writeback),
                    },
                )
            except Exception as exc:  # evaluation must never crash on one fixture
                result = None
                failure = redact(str(exc))[:200]
            else:
                failure = ""

            draft_path = writeback / "research_drafts" / f"{scenario['id']}.json"
            draft = (
                json.loads(draft_path.read_text(encoding="utf-8"))
                if draft_path.exists()
                else {}
            )
            checks.append(
                check(
                    "intake",
                    bool(result and result.ok and draft_path.exists()),
                    failure or None,
                )
            )
            subtasks = list(draft.get("subtasks") or [])
            expected_subtasks = int(scenario["expected_subtasks"])
            checks.append(
                check(
                    "decompose",
                    len(subtasks) == expected_subtasks,
                    {"expected": expected_subtasks, "actual": len(subtasks)},
                )
            )
            critic = draft.get("critic_review") or {}
            role_ok = bool(
                draft
                and draft.get("fallback_used") is False
                and critic.get("ok") is True
                and critic.get("fallback_used") is False
            )
            checks.append(check("role_dispatch", role_ok))
            checks.append(
                check(
                    "draft_generated",
                    bool(draft.get("title") and draft.get("draft_text") and subtasks),
                )
            )
            scripted_verdict = (scenario.get("scripted_critic") or {}).get("verdict")
            critic_ok = critic.get("ok") is True and (
                scripted_verdict is None
                or mode != "offline"
                or critic.get("verdict") == scripted_verdict
            )
            checks.append(
                check("critic_review", critic_ok, {"verdict": critic.get("verdict")})
            )

            changeset_id = result.changeset_ids[0] if result and result.changeset_ids else None
            record = store.get_changeset(changeset_id) if changeset_id else None
            expect_held = bool(scenario.get("expect_held"))
            held_actual = bool(record and record.get("status") == "AwaitingApproval")
            blocks_proposed = len((record or {}).get("diff", {}).get("added") or [])
            proposal_ok = (
                record is not None
                and held_actual == expect_held
                and blocks_proposed == int(scenario["expected_blocks"])
            )
            checks.append(
                check(
                    "linked_schedule_proposal",
                    proposal_ok,
                    {
                        "held": held_actual,
                        "risk_level": (record or {}).get("risk_level"),
                        "blocks": blocks_proposed,
                    },
                )
            )

            if held_actual:
                approved = store.apply_changeset(
                    changeset_id, decided_by="human", decision_note="eval approval"
                )
                writeback_ok = approved.get("status") == "Applied"
            else:
                writeback_ok = bool(record and record.get("status") == "Applied")

            sync = writeback_mod.sync(store, writeback)
            blocks_payload = json.loads(
                (writeback / "schedule_loop" / "schedule_loop_blocks.json").read_text(
                    encoding="utf-8"
                )
            )
            tasks_payload = json.loads(
                (writeback / "store" / "tasks.json").read_text(encoding="utf-8")
            )
            projection_ok = (
                writeback_ok
                and bool(sync.get("ok"))
                and len(tasks_payload) == 1
                and len(blocks_payload.get("blocks") or [])
                == int(scenario["expected_blocks"])
            )
            checks.append(check("projection_sync", projection_ok))

            passed = all(item["ok"] for item in checks)
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {
                "id": scenario["id"],
                "kind": scenario.get("kind"),
                "expect_held": expect_held,
                "passed": passed,
                "checks": checks,
                "latency_ms": latency_ms,
                "held": held_actual,
                "risk_level": (record or {}).get("risk_level"),
                "subtasks": len(subtasks),
                "blocks_proposed": blocks_proposed,
                "critic_verdict": critic.get("verdict"),
                "fallback_used": bool(draft.get("fallback_used")),
            }
        finally:
            store.close()


def summarize(today: list[dict], research: list[dict]) -> dict:
    everything = today + research
    checks_total = sum(len(item["checks"]) for item in everything)
    checks_passed = sum(
        1 for item in everything for entry in item["checks"] if entry["ok"]
    )
    conflict_scenarios = [item for item in everything if item["expect_held"]]
    conflicts_intercepted = sum(1 for item in conflict_scenarios if item["held"])
    latencies = [item["latency_ms"] for item in everything]
    return {
        "scenarios_total": len(everything),
        "scenarios_passed": sum(1 for item in everything if item["passed"]),
        "pass_rate": round(
            sum(1 for item in everything if item["passed"]) / len(everything), 4
        )
        if everything
        else 0.0,
        "today_scenarios": len(today),
        "today_passed": sum(1 for item in today if item["passed"]),
        "research_scenarios": len(research),
        "research_passed": sum(1 for item in research if item["passed"]),
        "checks_total": checks_total,
        "checks_passed": checks_passed,
        "checks_pass_rate": round(checks_passed / checks_total, 4)
        if checks_total
        else 0.0,
        "conflict_scenarios": len(conflict_scenarios),
        "conflicts_intercepted": conflicts_intercepted,
        "fallback_count": sum(1 for item in everything if item["fallback_used"]),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1)
        if latencies
        else 0.0,
        "total_latency_ms": sum(latencies),
    }


def write_report(path: pathlib.Path, metrics: dict) -> None:
    summary = metrics["summary"]
    mode_label = "offline（脚本化确定性 provider）" if metrics["mode"] == "offline" else "live（真实模型）"
    lines = [
        "# Multi-Agent 协同框架双场景评测报告",
        "",
        f"- 生成时间：{metrics['generated_at']}",
        f"- 模式：{mode_label}",
        f"- 状态：{metrics['status']}",
        f"- 脱敏：是（仅合成输入；不含密钥或环境变量值）",
        f"- 场景通过率：{summary['scenarios_passed']}/{summary['scenarios_total']} ({summary['pass_rate'] * 100:.1f}%)",
        f"- 检查项通过率：{summary['checks_passed']}/{summary['checks_total']} ({summary['checks_pass_rate'] * 100:.1f}%)",
        f"- 冲突拦截：{summary['conflicts_intercepted']}/{summary['conflict_scenarios']}",
        f"- 兜底触发：{summary['fallback_count']}",
        f"- 平均延迟：{summary['avg_latency_ms']} ms（总 {summary['total_latency_ms']} ms）",
        "",
        "## Today 场景",
        "",
        "| 场景 | 类型 | 结果 | 挂起 | 风险 | 任务数 | 新增块 | 延迟(ms) |",
        "| --- | --- | --- | --- | --- | ---: | ---: | ---: |",
    ]
    for row in metrics["today"]:
        lines.append(
            f"| {row['id']} | {row['kind']} | {'PASS' if row['passed'] else 'FAIL'} | "
            f"{'是' if row['held'] else '否'} | {row['risk_level'] or '-'} | "
            f"{row['tasks']} | {row['blocks_added']} | {row['latency_ms']} |"
        )
    lines += [
        "",
        "## Research 场景",
        "",
        "| 场景 | 类型 | 结果 | 子任务 | 联动块 | Critic | 挂起 | 风险 | 延迟(ms) |",
        "| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: |",
    ]
    for row in metrics["research"]:
        lines.append(
            f"| {row['id']} | {row['kind']} | {'PASS' if row['passed'] else 'FAIL'} | "
            f"{row['subtasks']} | {row['blocks_proposed']} | {row['critic_verdict'] or '-'} | "
            f"{'是' if row['held'] else '否'} | {row['risk_level'] or '-'} | {row['latency_ms']} |"
        )
    lines += [
        "",
        "## 检查项明细",
        "",
        "| 场景 | 检查项 | 结果 |",
        "| --- | --- | --- |",
    ]
    for row in metrics["today"] + metrics["research"]:
        for entry in row["checks"]:
            lines.append(
                f"| {row['id']} | {entry['name']} | {'PASS' if entry['ok'] else 'FAIL'} |"
            )
    lines += [
        "",
        "## 说明",
        "",
        "- 输入来自 `scripts/eval-fixtures/collab-today-and-research.json`，均为脱敏合成文本。",
        "- Today 场景经由 `ScheduleLoopWorkflow.process_intake_line` 与 `apply_decision`；Research 场景经由 `ResearchTaskHandler`。",
        "- 所有日程联动块都经过 `propose_changeset -> validate_changeset -> apply_or_hold`，高风险变更挂起等待人工批准。",
        "- 报告与指标中不含任何密钥、环境变量值或机器绝对路径。",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="eval-collab-framework")
    parser.add_argument(
        "--fixtures",
        default=str(REPO_ROOT / "scripts" / "eval-fixtures" / "collab-today-and-research.json"),
    )
    parser.add_argument(
        "--out", default=str(REPO_ROOT / "artifacts" / "eval-collab-framework")
    )
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    args = parser.parse_args(argv)

    fixtures = json.loads(pathlib.Path(args.fixtures).read_text(encoding="utf-8"))
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.mode == "live" and not provider_configured():
        metrics = {
            "schema": METRICS_SCHEMA,
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "mode": "live",
            "provider_configured": False,
            "status": "LIVE_RUN_NOT_POSSIBLE_NO_PROVIDER",
            "note": "SCHEDULE_LOOP_LLM_CMD / UNIVERSITY_OS_LLM_CMD 未配置，拒绝伪造 live 结果；CI 请使用 --mode offline。",
            "summary": {
                "scenarios_total": 0,
                "scenarios_passed": 0,
                "pass_rate": 0.0,
                "checks_total": 0,
                "checks_passed": 0,
                "conflict_scenarios": 0,
                "conflicts_intercepted": 0,
                "fallback_count": 0,
                "avg_latency_ms": 0.0,
                "total_latency_ms": 0,
            },
            "today": [],
            "research": [],
        }
        (out / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        write_report(out / "report.md", metrics)
        print(json.dumps({"ok": True, **metrics["summary"], "status": metrics["status"]}, ensure_ascii=False))
        return 0

    today = [run_today(item, mode=args.mode) for item in fixtures.get("today") or []]
    research = [
        run_research(item, mode=args.mode) for item in fixtures.get("research") or []
    ]
    summary = summarize(today, research)
    metrics = {
        "schema": METRICS_SCHEMA,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "mode": "offline" if args.mode == "offline" else "live",
        "provider_configured": True if args.mode == "offline" else provider_configured(),
        "status": "OK",
        "sanitized": True,
        "summary": summary,
        "today": today,
        "research": research,
    }
    (out / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_report(out / "report.md", metrics)
    print(json.dumps({"ok": summary["scenarios_passed"] == summary["scenarios_total"], **summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
