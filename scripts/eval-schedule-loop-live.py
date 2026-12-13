"""Live / offline end-to-end probe for the Mini Collaboration Loop.

Runs the 8 masked real-format inputs through the real pipeline
(``schedule_agents.run_loop.process_line``):

* ``--mode offline`` uses the deterministic fallbacks (CI baseline);
* ``--mode live`` calls the configured provider command
  (``SCHEDULE_LOOP_LLM_CMD`` / ``UNIVERSITY_OS_LLM_CMD``).  When no provider
  command is configured the probe refuses to fabricate model output and
  records ``provider_configured: false`` instead.

Outputs (all sanitized; no environment variable values are ever printed):
``metrics.json`` + ``transcript.md`` under ``artifacts/eval-schedule-loop-live/``.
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
from itertools import count

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
RELAY_PATH = REPO_ROOT / "services" / "agent-relay"
for path in (UOS_PATH, RELAY_PATH):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from schedule_agents.providers import ProviderRouter
from schedule_agents.run_loop import process_line
from university_os.schedule_loop import store as store_mod


METRICS_SCHEMA = "personal-os.eval-schedule-loop-live.metrics.v1"
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}|\b[A-Za-z0-9_\-]{40,}\b)"
)


def redact(text: str) -> str:
    return SECRET_RE.sub("<redacted>", str(text or ""))


def build_store(root: pathlib.Path):
    counter = count()
    return store_mod.ScheduleLoopStore(
        root,
        uid_factory=lambda prefix: f"{prefix}_{next(counter)}",
    )


def parse_iso(value):
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def normalize_title(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "").lower())


def provider_configured() -> bool:
    return bool(os.environ.get("SCHEDULE_LOOP_LLM_CMD") or os.environ.get("UNIVERSITY_OS_LLM_CMD"))


def run_fixture(fixture: dict, *, offline: bool) -> dict:
    started = dt.datetime.now(dt.timezone.utc)
    with tempfile.TemporaryDirectory(prefix="sl-eval-") as tmp:
        store = build_store(pathlib.Path(tmp))
        router = ProviderRouter.from_config({})
        line = {
            "schema": "personal-os.schedule-loop.intake.v1",
            "id": fixture["id"],
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "source": "eval-live" if not offline else "eval-offline",
            "text": fixture["text"],
        }
        try:
            result = process_line(store, router, line, offline=offline)
            status = "ok" if result.get("task_id") else result.get("reason", "no-task")
        except Exception as exc:  # probe must never crash on one bad input
            status = f"error:{redact(str(exc))[:120]}"
            result = {"task_id": None}
        tasks = store.list_tasks()
        blocks = store.list_blocks()
        changeset = store.get_changeset(result.get("changeset_id") or "")
        expected_titles = [normalize_title(t) for t in fixture.get("expected_titles", [])]
        extracted_titles = [normalize_title(t.get("title")) for t in tasks]
        extraction_hits = sum(1 for title in expected_titles if title in extracted_titles)
        deadline_hit = False
        if fixture.get("expected_deadline"):
            deadline_hit = any(
                parse_iso(t.get("deadline")) == parse_iso(fixture["expected_deadline"])
                for t in tasks
            )
        elapsed_ms = int(
            (dt.datetime.now(dt.timezone.utc) - started).total_seconds() * 1000
        )
        store.close()
        return {
            "id": fixture["id"],
            "kind": fixture.get("kind"),
            "status": status,
            "expected_tasks": len(fixture.get("expected_titles", [])),
            "tasks_extracted": len(tasks),
            "extraction_hits": extraction_hits,
            "extraction_accuracy": round(
                extraction_hits / len(expected_titles), 3
            ) if expected_titles else 1.0,
            "deadline_match": deadline_hit,
            "fallback_used": bool(result.get("fallback_used")) or offline,
            "held_for_approval": bool(result.get("held")),
            "risk_level": (changeset or {}).get("risk_level"),
            "blocks_planned": len(blocks),
            "latency_ms": elapsed_ms,
            "extracted_titles": [t.get("title") for t in tasks],
            "extracted_deadlines": [t.get("deadline") for t in tasks if t.get("deadline")],
        }


def write_transcript(out: pathlib.Path, metrics: dict) -> None:
    lines = [
        "# Schedule Loop 真实输入验证记录",
        "",
        f"- 生成时间：{metrics['generated_at']}",
        f"- 模式：{metrics['mode']}",
        f"- Provider 已配置：{'是' if metrics['provider_configured'] else '否'}",
        "",
        "| 场景 | 类型 | 期望任务 | 提取任务 | 命中 | DDL 匹配 | 兜底 | 待审批 | 风险 | 延迟(ms) |",
        "| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- | ---: |",
    ]
    for row in metrics["per_input"]:
        lines.append(
            f"| {row['id']} | {row['kind']} | {row['expected_tasks']} | "
            f"{row['tasks_extracted']} | {row['extraction_hits']} | "
            f"{'是' if row['deadline_match'] else '否'} | "
            f"{'是' if row['fallback_used'] else '否'} | "
            f"{'是' if row['held_for_approval'] else '否'} | "
            f"{row['risk_level'] or '-'} | {row['latency_ms']} |"
        )
    lines += [
        "",
        "## 说明",
        "",
        "- 输入为 8 条脱敏合成文本（`scripts/eval-fixtures/schedule-loop-real-inputs.json`），不含个人数据。",
        "- 本记录不包含任何环境变量值、密钥或凭据；Provider 错误文本已做脱敏。",
        "- `held_for_approval` 表示该场景触发了风险分级人工审批（MEDIUM / HIGH）。",
        "- `fallback_used` 表示模型不可用/输出不可解析时确定性兜底被触发。",
        "",
    ]
    (out / "transcript.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="eval-schedule-loop-live")
    parser.add_argument(
        "--fixtures",
        default=str(REPO_ROOT / "scripts" / "eval-fixtures" / "schedule-loop-real-inputs.json"),
    )
    parser.add_argument(
        "--out", default=str(REPO_ROOT / "artifacts" / "eval-schedule-loop-live")
    )
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    args = parser.parse_args(argv)

    fixtures = json.loads(pathlib.Path(args.fixtures).read_text(encoding="utf-8"))
    inputs = fixtures["inputs"]
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    offline = args.mode == "offline"
    configured = provider_configured()
    if not offline and not configured:
        metrics = {
            "schema": METRICS_SCHEMA,
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "mode": "live",
            "provider_configured": False,
            "status": "LIVE_RUN_NOT_POSSIBLE_NO_PROVIDER",
            "note": "SCHEDULE_LOOP_LLM_CMD / UNIVERSITY_OS_LLM_CMD 未配置，拒绝伪造模型输出；"
                    "请配置后重跑 --mode live。",
            "inputs": len(inputs),
            "per_input": [],
            "aggregates": {},
        }
        (out / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        write_transcript(out, metrics)
        print(json.dumps({"ok": True, **metrics}, ensure_ascii=False))
        return 0

    per_input = [
        run_fixture(fixture, offline=offline) for fixture in inputs
    ]
    accuracy_values = [row["extraction_accuracy"] for row in per_input]
    held_count = sum(1 for row in per_input if row["held_for_approval"])
    fallback_count = sum(1 for row in per_input if row["fallback_used"])
    latency_values = [row["latency_ms"] for row in per_input]
    aggregates = {
        "extraction_accuracy_avg": round(
            sum(accuracy_values) / len(accuracy_values), 3
        ) if accuracy_values else 0.0,
        "deadline_match_count": sum(1 for row in per_input if row["deadline_match"]),
        "approval_requests": held_count,
        "fallback_rate": round(fallback_count / len(per_input), 3),
        "avg_latency_ms": round(
            sum(latency_values) / len(latency_values), 0
        ) if latency_values else 0.0,
        "total_latency_ms": sum(latency_values),
    }
    metrics = {
        "schema": METRICS_SCHEMA,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "mode": args.mode,
        "provider_configured": configured,
        "status": "OK",
        "inputs": len(inputs),
        "per_input": per_input,
        "aggregates": aggregates,
    }
    (out / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_transcript(out, metrics)
    print(json.dumps(metrics, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
