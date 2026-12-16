"""Mini Collaboration Loop runner.

Consumes intake JSONL lines (with an offset cursor for crash-safe, idempotent
replays), applies the Ingest -> Planner -> Validator -> HITL policy pipeline,
and consumes human decisions from the decision inbox. Offline mode uses the
deterministic fallbacks; live mode calls the configured model providers.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
UOS_PATH = REPO_ROOT / "systems" / "university-os"
if str(UOS_PATH) not in sys.path:
    sys.path.insert(0, str(UOS_PATH))

from university_os.schedule_loop import projection as projection_mod
from university_os.schedule_loop import store as store_mod
from university_os.schedule_loop import writeback as writeback_mod

from .completion import (
    complete_task,
    consume_completions,
    intents_from_uos_planning,
    postpone_task,
)
from .collab_config import ConfigWatcher, build_router
from .envelope import TaskEnvelope
from .handlers import TaskDispatcher, TaskHandlerRegistry
from .handlers.learning import LearningTaskHandler
from .handlers.research import ResearchTaskHandler
from .handlers.research_decision import ResearchDecisionHandler
from .handlers.schedule import ScheduleTaskHandler
from .ids import deterministic_changeset_id, deterministic_task_id
from .providers import ProviderRouter
from .research_experiments import ExperimentWorker
from .research_loop import ResearchLoopEffectuator
from .learning_loop import LearningLoopEffectuator
from .trace import TraceRecorder
from .triggers import is_trigger_line, tick as triggers_tick, trigger_enabled
from .uos_research_reader import read_literature_inbox
from .workflow import ScheduleLoopWorkflow
from .workspace_commands import WORKSPACE_COMMAND_SCHEMAS, consume_workspace_commands


def write_supervision_cache(writeback_dir, *, timeout=25) -> pathlib.Path | None:
    """Best-effort UOS task-supervision snapshot for fast Cairn reads.

    Runs ``run.py supervise --json`` in the background runner (never on the UI
    request path) and writes ``supervision_cache.json`` next to the loop
    projections.  A valid-but-unavailable envelope is written on failure so the
    reader never hangs.
    """
    if not writeback_dir:
        return None
    target = pathlib.Path(writeback_dir) / "schedule_loop" / "supervision_cache.json"
    try:
        proc = subprocess.run(
            [
                sys.executable, "-X", "utf8", str(UOS_PATH / "run.py"),
                "supervise", "--limit", "60", "--days", "7", "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        text = (proc.stdout or "").strip()
        payload = json.loads(text) if text else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        payload = None
    if not payload or not isinstance(payload, dict):
        payload = {
            "schema": "uos.task_supervision.v1",
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
            "unavailable": True,
            "data": {"rows": []},
            "unknowns": ["supervision snapshot not computed"],
        }
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target


def read_cursor(path: pathlib.Path) -> int:
    if not path.exists():
        return 0
    try:
        return int(path.read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        return 0


def write_cursor(path: pathlib.Path, offset: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(str(offset), encoding="utf-8")
    tmp.replace(path)


def write_relay_heartbeat(
    writeback_dir,
    *,
    mode: str,
    pid: int | None = None,
    started_at: str | None = None,
    ledger_revision: int | None = None,
    now: str | None = None,
) -> pathlib.Path | None:
    """Publish a small liveness file for Cairn's file-only Runtime Health view.

    The heartbeat is advisory and best-effort: a filesystem error must never stop
    the resident collaboration loop.  No user content or credentials are stored.
    """
    if not writeback_dir:
        return None
    target = pathlib.Path(writeback_dir) / "schedule_loop" / "relay_runtime.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        stamp = now or time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        payload = {
            "schema": "personal-os.relay-runtime.v1",
            "pid": int(pid if pid is not None else os.getpid()),
            "mode": mode,
            "started_at": started_at or stamp,
            "last_heartbeat_at": stamp,
            "ledger_revision": ledger_revision,
        }
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(target)
        return target
    except OSError:
        return None


def read_lines(path: pathlib.Path, offset: int) -> tuple[list[tuple[int, dict]], int]:
    if not path.exists():
        return [], offset
    lines = []
    with path.open("r", encoding="utf-8") as handle:
        handle.seek(offset)
        position = offset
        for raw in handle:
            next_position = position + len(raw.encode("utf-8"))
            text = raw.strip()
            position = next_position
            if not text:
                continue
            try:
                lines.append((position, json.loads(text)))
            except json.JSONDecodeError:
                continue
    return lines, position


def process_line(store, router, line, *, offline: bool, now=None, tz: str = "+08:00") -> dict:
    """Thin IO adapter: delegate orchestration to ScheduleLoopWorkflow."""
    workflow = ScheduleLoopWorkflow(store, router)
    return workflow.process_intake_line(line, offline=offline, now=now, tz=tz)


def consume_decisions(
    store,
    inbox: pathlib.Path,
    *,
    workflow=None,
    trace=None,
    trace_path=None,
    receipt_roots=None,
) -> int:
    wf = workflow or ScheduleLoopWorkflow(store, ProviderRouter.from_config({}))
    if not inbox.exists():
        return 0
    consume_workspace_commands(store, inbox, receipt_roots=receipt_roots)
    applied = 0
    for file in sorted(inbox.glob("*.json")):
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("schema") in WORKSPACE_COMMAND_SCHEMAS:
            continue
        result = wf.apply_decision(payload)
        if result.get("ok"):
            applied += 1
            if trace is not None:
                changeset_id = payload.get("changeset_id") or result.get("changeset_id")
                if changeset_id:
                    record = store.get_changeset(changeset_id)
                    if trace.update_decision(
                        changeset_id,
                        payload.get("decision", "approve"),
                        (record or {}).get("status"),
                    ) and trace_path is not None:
                        try:
                            trace.write(trace_path)
                        except OSError:
                            pass
            try:
                file.unlink()
            except OSError:
                pass
    return applied


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="schedule-loop-runner")
    parser.add_argument("--data-dir", default=os.environ.get("SCHEDULE_LOOP_DATA_DIR"))
    parser.add_argument("--intake", default=os.environ.get("SCHEDULE_LOOP_INTAKE_PATH"))
    parser.add_argument("--cursor", default=None)
    parser.add_argument("--decision-inbox", default=os.environ.get("SCHEDULE_LOOP_INBOX_DIR"))
    parser.add_argument("--projection", default=None)
    parser.add_argument(
        "--writeback-dir",
        default=os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR") or "",
        help="UOS data dir the loop projections are written back to (optional)",
    )
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args(argv)
    if not args.data_dir:
        raise SystemExit("--data-dir or SCHEDULE_LOOP_DATA_DIR is required")
    data_dir = pathlib.Path(args.data_dir)
    intake = pathlib.Path(args.intake) if args.intake else data_dir / "intake.jsonl"
    cursor = pathlib.Path(args.cursor) if args.cursor else data_dir / "intake.cursor"
    inbox = pathlib.Path(args.decision_inbox) if args.decision_inbox else data_dir / "decision-inbox"
    projection = pathlib.Path(args.projection) if args.projection else data_dir / "proposal_view.json"
    store = store_mod.ScheduleLoopStore(data_dir)
    config_path = os.environ.get("COLLAB_CONFIG_PATH") or (
        REPO_ROOT / "apps" / "cairn" / "data" / "collab-config.json"
    )
    watcher = ConfigWatcher(config_path)
    router = build_router(watcher.get())
    workflow = ScheduleLoopWorkflow(store, router)
    registry = TaskHandlerRegistry()
    registry.register(ScheduleTaskHandler(), ["schedule"])
    registry.register(ResearchTaskHandler(), ["research"])
    registry.register(ResearchDecisionHandler(), ["research_decision"])
    registry.register(LearningTaskHandler(), ["learning"])
    dispatcher = TaskDispatcher(registry)
    trace_file = None
    if args.writeback_dir:
        trace_file = pathlib.Path(args.writeback_dir) / "schedule_loop" / "runs_trace.json"
    trace_max = int(os.environ.get("SCHEDULE_LOOP_TRACE_MAX", "50") or 50)
    trace = TraceRecorder.load(trace_file, max_runs=trace_max) if trace_file else TraceRecorder(max_runs=trace_max)
    experiment_worker = None
    research_effectuator = None
    learning_effectuator = None
    if args.writeback_dir:
        try:
            experiment_worker = ExperimentWorker(
                writeback_dir=args.writeback_dir,
                uos_data_dir=os.environ.get("UNIVERSITY_OS_DATA")
                or os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR")
                or args.writeback_dir,
                max_parallel=int(os.environ.get("COLLAB_MAX_PARALLEL_RUNS", "2") or 2),
            )
        except Exception:
            experiment_worker = None
        try:
            research_effectuator = ResearchLoopEffectuator(
                store,
                writeback_dir=args.writeback_dir,
                uos_data_dir=os.environ.get("UNIVERSITY_OS_DATA")
                or os.environ.get("UOS_DATA_DIR")
                or os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR")
                or args.writeback_dir,
            )
        except Exception:
            research_effectuator = None
        try:
            learning_effectuator = LearningLoopEffectuator(
                store,
                writeback_dir=args.writeback_dir,
            )
        except Exception:
            learning_effectuator = None
    processed = 0
    last_supervision = 0.0
    relay_started_at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    if args.writeback_dir:
        write_relay_heartbeat(
            args.writeback_dir,
            mode=args.mode,
            started_at=relay_started_at,
            ledger_revision=store.revision(),
        )
    while True:
        config = watcher.get()
        if experiment_worker is not None:
            try:
                experiment_worker.tick()
            except Exception:
                pass
        if args.writeback_dir:
            try:
                uos_data_dir = os.environ.get("UNIVERSITY_OS_DATA") or args.writeback_dir
                triggers_tick(
                    store=store,
                    config=config,
                    writeback_dir=args.writeback_dir,
                    intake_path=intake,
                    uos_reader=lambda limit: read_literature_inbox(
                        uos_data_dir=uos_data_dir, limit=limit
                    ),
                )
            except Exception:
                pass
        router = build_router(config)
        workflow = ScheduleLoopWorkflow(store, router)
        offset = read_cursor(cursor)
        entries, next_offset = read_lines(intake, offset)
        for position, line in entries:
            start_ms = time.time()
            started_at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
            task_type = str(line.get("task_type") or "schedule").strip() or "schedule"
            handlers_enabled = config.get("handlers") or {}
            if is_trigger_line(line) and not trigger_enabled(config, line.get("trigger")):
                result = {
                    "task_id": None,
                    "changeset_id": None,
                    "duplicate": False,
                    "reason": "trigger-disabled",
                    "unsupported": True,
                    "held": False,
                    "detail": {"status": "skipped"},
                }
            elif task_type == "schedule" and not is_trigger_line(line):
                result = workflow.process_intake_line(line, offline=args.mode == "offline")
            elif handlers_enabled.get(task_type, True) is False:
                result = {
                    "task_id": None,
                    "changeset_id": None,
                    "duplicate": False,
                    "reason": f"handler-disabled:{task_type}",
                    "unsupported": True,
                    "held": False,
                }
            else:
                try:
                    envelope = TaskEnvelope.from_intake_line(line)
                except ValueError as exc:
                    envelope = None
                    result = {
                        "task_id": None,
                        "changeset_id": None,
                        "duplicate": False,
                        "reason": f"unsupported-task-type: {exc}",
                        "unsupported": True,
                        "held": False,
                    }
                if envelope is not None:
                    dispatched = dispatcher.dispatch(
                        envelope,
                        {
                            "store": store,
                            "router": router,
                            "offline": args.mode == "offline",
                            "ts": line.get("ts", ""),
                            "tz": "+08:00",
                            "writeback_dir": args.writeback_dir or None,
                        },
                    )
                    result = {
                        "task_id": dispatched.task_id,
                        "changeset_id": dispatched.changeset_ids[0] if dispatched.changeset_ids else None,
                        "duplicate": dispatched.reason == "already-processed",
                        "reason": dispatched.reason,
                        "unsupported": dispatched.unsupported,
                        "held": dispatched.held,
                        "detail": dispatched.detail or {},
                    }
            total_ms = int((time.time() - start_ms) * 1000)
            risk_level = None
            if result.get("changeset_id"):
                risk_level = (store.get_changeset(result["changeset_id"]) or {}).get("risk_level")
            if args.writeback_dir:
                trace.record(
                    line.get("id") or f"run_{int(time.time())}",
                    result,
                    line,
                    risk_level=risk_level,
                    total_ms=total_ms,
                    detail=result.get("detail") or {},
                    started_at=started_at,
                )
                if trace_file is not None:
                    try:
                        trace.write(trace_file)
                    except OSError:
                        pass
            if not result.get("duplicate") and result.get("task_id"):
                processed += 1
            write_cursor(cursor, position)
        write_cursor(cursor, next_offset)
        receipt_roots = [
            root for root in (
                pathlib.Path(args.writeback_dir) if args.writeback_dir else None,
                data_dir,
                pathlib.Path(os.environ["UNIVERSITY_OS_DATA"]) if os.environ.get("UNIVERSITY_OS_DATA") else None,
            )
            if root is not None
        ]
        consume_decisions(
            store,
            inbox,
            workflow=workflow,
            trace=trace,
            trace_path=trace_file,
            receipt_roots=receipt_roots,
        )
        consume_completions(store, router, inbox, offline=args.mode == "offline")
        if research_effectuator is not None:
            try:
                research_effectuator.tick()
            except Exception:
                pass
        if learning_effectuator is not None:
            try:
                learning_effectuator.tick()
            except Exception:
                pass
        if args.writeback_dir:
            for intent in intents_from_uos_planning(store, args.writeback_dir):
                if intent["action"] == "complete":
                    complete_task(store, router, intent, offline=args.mode == "offline")
                elif intent["action"] == "postpone":
                    postpone_task(store, intent)
        projection_mod.write_view(store, projection)
        if args.writeback_dir:
            writeback_mod.sync(store, args.writeback_dir)
            if trace_file is not None:
                trace.write(trace_file)
            write_relay_heartbeat(
                args.writeback_dir,
                mode=args.mode,
                started_at=relay_started_at,
                ledger_revision=store.revision(),
            )
            now_epoch = time.time()
            if now_epoch - last_supervision >= 60:
                last_supervision = now_epoch
                write_supervision_cache(args.writeback_dir)
        if not args.watch:
            break
        time.sleep(5)
    final_revision = store.revision()
    if trace_file is not None:
        try:
            trace.write(trace_file)
        except OSError:
            pass
    store.close()
    print(json.dumps({"ok": True, "processed": processed, "revision": final_revision}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
