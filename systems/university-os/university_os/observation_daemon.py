"""Single-instance scheduled runner for the world-observation workflow.

This is intentionally a small local process, not a new scheduler platform.  It
reuses ``workflow_runner`` and its append-only run ledger.  No worker is started
until the user explicitly invokes ``observe daemon start``.
"""
from __future__ import annotations

import datetime as dt
import ctypes
import json
import os
import pathlib
import subprocess
import sys
import time

from . import config
from .store import LOCAL_TZ, now_iso

_detached_processes: list[subprocess.Popen] = []


def _paths(data_dir=None) -> dict[str, pathlib.Path]:
    base = pathlib.Path(data_dir or config.data_dir())
    run_dir = base / "run"
    return {
        "pid": run_dir / "observation-daemon.pid",
        "stop": run_dir / "observation-daemon.stop",
        "state": base / "store" / "observation_daemon.json",
        "log": base / "logs" / "observation-daemon.log",
        "run_dir": run_dir,
    }


def _pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(pid, 0) raises WinError 87 for a live process on Windows.
        # Query the process handle directly instead of guessing from that error.
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _read_state(data_dir=None) -> dict:
    path = _paths(data_dir)["state"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, OSError, ValueError):
        return {}


def _write_state(data_dir, **fields) -> dict:
    path = _paths(data_dir)["state"]
    path.parent.mkdir(parents=True, exist_ok=True)
    current = _read_state(data_dir)
    current.update(fields)
    current["updated_at"] = now_iso()
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return current


def _running_pid(data_dir=None) -> int:
    paths = _paths(data_dir)
    pid_path = paths["pid"]
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, OSError, ValueError):
        try:
            pid = int((_read_state(data_dir).get("pid") or 0))
        except (TypeError, ValueError):
            pid = 0
    if _pid_alive(pid):
        try:
            pid_path.parent.mkdir(parents=True, exist_ok=True)
            pid_path.write_text(str(pid), encoding="utf-8")
        except OSError:
            pass
        return pid
    try:
        pid_path.unlink()
    except OSError:
        pass
    return 0


def status(data_dir=None) -> dict:
    from . import briefings

    pid = _running_pid(data_dir)
    paths = _paths(data_dir)
    state = _read_state(data_dir)
    next_run_at = state.get("next_run_at") or ""
    if not next_run_at and pid and state.get("interval_sec"):
        anchor = state.get("last_attempt_at") or state.get("started_at")
        try:
            moment = dt.datetime.fromisoformat(str(anchor))
            next_run_at = (moment + dt.timedelta(
                seconds=int(state.get("interval_sec") or 0))).isoformat()
        except (TypeError, ValueError):
            next_run_at = ""
    return {
        "schema": "uos.observation_daemon_status.v1",
        "running": bool(pid),
        "pid": pid or None,
        "interval_sec": state.get("interval_sec"),
        "started_at": state.get("started_at"),
        "last_attempt_at": state.get("last_attempt_at"),
        "last_success_at": state.get("last_success_at"),
        "last_job_id": state.get("last_job_id"),
        "last_status": state.get("last_status"),
        "last_error": state.get("last_error") or "",
        "trigger_mode": state.get("trigger_mode") or "polling",
        "next_run_at": next_run_at,
        "last_briefing_at": state.get("last_briefing_at") or "",
        "last_briefings": state.get("last_briefings") or [],
        "briefing_schedule": briefings.schedule_status(data_dir),
        "log_path": str(paths["log"]),
    }


def _acquire_lock(data_dir=None) -> pathlib.Path:
    paths = _paths(data_dir)
    paths["run_dir"].mkdir(parents=True, exist_ok=True)
    existing = _running_pid(data_dir)
    if existing and existing != os.getpid():
        raise RuntimeError(f"观察 daemon 已在运行（pid {existing}）")
    try:
        paths["pid"].write_text(str(os.getpid()), encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"写 daemon pid 失败：{exc}") from exc
    return paths["pid"]


def _release_lock(data_dir=None) -> None:
    paths = _paths(data_dir)
    for key in ("pid", "stop"):
        try:
            paths[key].unlink()
        except OSError:
            pass


def _slot(interval_sec: int) -> str:
    epoch = int(time.time() // max(60, int(interval_sec))) * max(60, int(interval_sec))
    return dt.datetime.fromtimestamp(epoch, LOCAL_TZ).replace(microsecond=0).isoformat()


def _floor_boundary(moment: dt.datetime, interval_sec: int) -> dt.datetime:
    step = max(60, int(interval_sec))
    epoch = int(moment.timestamp())
    return dt.datetime.fromtimestamp(
        epoch - (epoch % step), LOCAL_TZ
    ).replace(microsecond=0)


def _next_boundary(moment: dt.datetime, interval_sec: int, *,
                   strict: bool = True) -> dt.datetime:
    step = max(60, int(interval_sec))
    epoch = int(moment.timestamp())
    target = epoch - (epoch % step)
    if strict or target <= epoch:
        target += step
    return dt.datetime.fromtimestamp(target, LOCAL_TZ).replace(microsecond=0)


def run_once(svc, *, timeout_sec: int = 900, interval_sec: int = 900,
             scheduled_at: str = "", source_ids: list[str] | None = None,
             trigger: str = "schedule") -> dict:
    from . import workflow_runner
    from .workflow_runtime import WorkflowRuntimeStore

    scheduled_at = scheduled_at or _slot(interval_sec)
    slot_minute = dt.datetime.fromisoformat(scheduled_at).minute
    rec = workflow_runner.run(
        svc, "world_observation_loop", scheduled_at=scheduled_at,
        trigger=trigger, isolate=True, timeout_sec=timeout_sec,
        managed=True,
        slot_minute=slot_minute,
        next_run_at=str(getattr(svc, "_observation_next_run_at", "") or ""),
        source_ids=source_ids,
    )
    return {
        "job_id": rec.get("job_id") or "",
        "status": rec.get("status") or "unknown",
        "started_at": rec.get("started_at") or "",
        "finished_at": rec.get("finished_at") or "",
        "error": rec.get("error") or "",
        "report_path": rec.get("report_path") or "",
        "runtime": rec.get("runtime") or WorkflowRuntimeStore(
            getattr(svc, "data_dir", None)
        ).projection("world_observation_loop"),
    }


def _execute_tick(svc, *, attempt: dt.datetime, interval_sec: int,
                  timeout_sec: int) -> dict:
    """Observe due sources first, then generate any briefing due on this tick."""
    from . import briefings
    from .source_cadence import due_sources
    from .workflow_runtime import WorkflowRuntimeStore

    cadence = due_sources(svc, now=attempt.astimezone(dt.timezone.utc))
    due_ids = list(cadence.get("due_source_ids") or [])
    runtime_store = WorkflowRuntimeStore(getattr(svc, "data_dir", None))
    retry = runtime_store.retry_due("world_observation_loop", now=attempt)
    next_run = _next_boundary(dt.datetime.now(LOCAL_TZ), interval_sec).isoformat()
    previous_next = getattr(svc, "_observation_next_run_at", None)
    svc._observation_next_run_at = next_run
    try:
        if retry.get("due"):
            try:
                result = run_once(
                    svc, timeout_sec=timeout_sec, interval_sec=interval_sec,
                    scheduled_at=attempt.isoformat(),
                    source_ids=retry.get("source_ids") or None,
                    trigger="retry",
                )
            except Exception as exc:  # noqa: BLE001
                result = {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "report_path": "",
                    "job_id": "",
                }
        elif due_ids:
            try:
                result = run_once(
                    svc, timeout_sec=timeout_sec, interval_sec=interval_sec,
                    scheduled_at=attempt.isoformat(), source_ids=due_ids)
            except Exception as exc:  # noqa: BLE001
                result = {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "report_path": "",
                    "job_id": "",
                }
        else:
            result = {
                "status": "skipped",
                "error": "",
                "report_path": "",
                "job_id": "",
                "cadence": cadence,
            }
    finally:
        if previous_next is None:
            try:
                delattr(svc, "_observation_next_run_at")
            except AttributeError:
                pass
        else:
            svc._observation_next_run_at = previous_next
    briefing_results = briefings.run_due(
        svc, now=attempt, isolate=True,
        timeout_sec=min(int(timeout_sec), 600))
    final_next_run = _next_boundary(
        dt.datetime.now(LOCAL_TZ), interval_sec).isoformat()
    return {
        "cadence": cadence,
        "due_source_ids": due_ids,
        "retry_due": bool(retry.get("due")),
        "retry_at": retry.get("next_retry_at") or "",
        "next_run_at": final_next_run,
        "result": result,
        "briefing_results": briefing_results,
    }


def run_forever(svc, *, interval_sec: int = 900, timeout_sec: int = 900) -> int:
    interval = max(60, min(int(interval_sec), 7 * 86400))
    paths = _paths(getattr(svc, "data_dir", None))
    try:
        _acquire_lock(getattr(svc, "data_dir", None))
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    first_boundary = _next_boundary(dt.datetime.now(LOCAL_TZ), interval)
    _write_state(
        getattr(svc, "data_dir", None), running=True, pid=os.getpid(),
        interval_sec=interval, timeout_sec=int(timeout_sec), started_at=now_iso(),
        last_error="", trigger_mode="source_aware_polling",
        next_run_at=first_boundary.isoformat(),
    )
    next_attempt = first_boundary
    try:
        while True:
            if paths["stop"].exists():
                break
            _write_state(getattr(svc, "data_dir", None),
                         next_run_at=next_attempt.isoformat())
            while dt.datetime.now(LOCAL_TZ) < next_attempt:
                if paths["stop"].exists():
                    break
                remaining = (next_attempt - dt.datetime.now(LOCAL_TZ)).total_seconds()
                time.sleep(min(1.0, max(0.0, remaining)))
            if paths["stop"].exists():
                break
            attempt = next_attempt
            _write_state(
                getattr(svc, "data_dir", None), last_attempt_at=attempt.isoformat(),
                next_run_at=_next_boundary(
                    dt.datetime.now(LOCAL_TZ), interval).isoformat(),
            )
            try:
                tick = _execute_tick(
                    svc, attempt=attempt, interval_sec=interval,
                    timeout_sec=timeout_sec)
                cadence = tick["cadence"]
                next_run = tick["next_run_at"]
                retry_at = tick.get("retry_at") or ""
                result = tick["result"]
                briefing_results = tick["briefing_results"]
                briefing_summary = []
                for item in briefing_results:
                    run = item.get("run") or {}
                    briefing_summary.append({
                        "kind": item.get("kind"),
                        "status": run.get("status") or "failed",
                        "job_id": run.get("job_id") or "",
                        "briefing_id": run.get("briefing_id") or "",
                        "error": item.get("error") or run.get("error") or "",
                    })
                _write_state(
                    getattr(svc, "data_dir", None),
                    last_briefing_at=now_iso(),
                    last_briefings=briefing_summary,
                )
                ok = result.get("status") in ("done", "skipped")
                _write_state(
                    getattr(svc, "data_dir", None),
                    last_job_id=result.get("job_id") or "",
                    last_status=result.get("status") or "unknown",
                    last_success_at=now_iso() if ok else _read_state(
                        getattr(svc, "data_dir", None)).get("last_success_at"),
                    last_error="" if ok else (result.get("error") or result.get("status") or "failed"),
                    last_report=result.get("report_path") or "",
                    next_run_at=next_run,
                    last_cadence=cadence,
                    last_retry_at=retry_at,
                )
                print(json.dumps(result, ensure_ascii=False), flush=True)
            except Exception as exc:  # noqa: BLE001
                _write_state(
                    getattr(svc, "data_dir", None), last_status="failed",
                    last_error=f"{type(exc).__name__}: {exc}",
                )
                print(f"observation daemon run failed: {type(exc).__name__}: {exc}",
                      file=sys.stderr, flush=True)
            finally:
                try:
                    delattr(svc, "_observation_next_run_at")
                except AttributeError:
                    pass
                next_attempt = _next_boundary(
                    dt.datetime.now(LOCAL_TZ), interval)
                if "retry_at" in locals() and retry_at:
                    try:
                        retry_moment = dt.datetime.fromisoformat(retry_at)
                        if retry_moment.tzinfo is None:
                            retry_moment = retry_moment.replace(tzinfo=LOCAL_TZ)
                        next_attempt = min(
                            next_attempt, retry_moment.astimezone(LOCAL_TZ)
                        )
                    except ValueError:
                        pass
                _write_state(
                    getattr(svc, "data_dir", None),
                    next_run_at=next_attempt.isoformat(),
                )
                retry_at = ""
    finally:
        _write_state(getattr(svc, "data_dir", None), running=False, pid=None,
                     stopped_at=now_iso(), next_run_at="")
        _release_lock(getattr(svc, "data_dir", None))
    return 0


def start(*, data_dir=None, interval_sec: int = 900, timeout_sec: int = 900,
          python: str | None = None, run_py: str | None = None) -> dict:
    pid = _running_pid(data_dir)
    if pid:
        return {**status(data_dir), "started": False,
                "error": f"观察 daemon 已在运行（pid {pid}）"}
    paths = _paths(data_dir)
    paths["run_dir"].mkdir(parents=True, exist_ok=True)
    paths["log"].parent.mkdir(parents=True, exist_ok=True)
    try:
        paths["stop"].unlink()
    except OSError:
        pass
    command = [
        python or sys.executable, "-X", "utf8",
        str(run_py or (pathlib.Path(__file__).resolve().parent.parent / "run.py")),
        "--data-dir", str(pathlib.Path(data_dir or config.data_dir())),
        "observe", "daemon", "_run",
        "--interval", str(max(60, min(int(interval_sec), 7 * 86400))),
        "--timeout", str(max(30, min(int(timeout_sec), 3600))),
    ]
    log = open(paths["log"], "a", encoding="utf-8")
    try:
        kwargs = {
            "cwd": str(pathlib.Path(run_py or (pathlib.Path(__file__).resolve().parent.parent / "run.py")).parent),
            "stdin": subprocess.DEVNULL, "stdout": log, "stderr": log,
        }
        if os.name == "nt":
            kwargs["creationflags"] = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(command, **kwargs)
        _detached_processes.append(proc)
    finally:
        log.close()
    for _ in range(30):
        time.sleep(0.1)
        if status(data_dir).get("running"):
            return {**status(data_dir), "started": True}
        if proc.poll() is not None:
            break
    return {**status(data_dir), "started": False,
            "error": "daemon 没有成功进入 running 状态；请查看日志"}


def ensure(*, data_dir=None, interval_sec: int = 900, timeout_sec: int = 900,
           python: str | None = None, run_py: str | None = None) -> dict:
    """Idempotent entry used by the OS watchdog; never creates a second instance."""
    current = status(data_dir)
    if current.get("running"):
        return {**current, "ensured": True, "started": False, "already_running": True}
    result = start(
        data_dir=data_dir, interval_sec=interval_sec, timeout_sec=timeout_sec,
        python=python, run_py=run_py,
    )
    return {**result, "ensured": bool(result.get("running") or result.get("started")),
            "already_running": False}


def stop(*, data_dir=None, wait_sec: int = 8) -> dict:
    pid = _running_pid(data_dir)
    if not pid:
        _release_lock(data_dir)
        return {**status(data_dir), "stopped": True, "already_stopped": True}
    paths = _paths(data_dir)
    paths["stop"].parent.mkdir(parents=True, exist_ok=True)
    paths["stop"].write_text(now_iso(), encoding="utf-8")
    deadline = time.time() + max(1, int(wait_sec))
    while time.time() < deadline:
        if not _pid_alive(pid):
            break
        time.sleep(0.2)
    if _pid_alive(pid):
        try:
            os.kill(pid, 15)
        except OSError:
            pass
        for _ in range(15):
            if not _pid_alive(pid):
                break
            time.sleep(0.2)
    _release_lock(data_dir)
    return {**status(data_dir), "stopped": not bool(_running_pid(data_dir)),
            "forced": bool(_pid_alive(pid))}


def tail_log(data_dir=None, lines: int = 40) -> str:
    path = _paths(data_dir)["log"]
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return ""
    return "\n".join(content[-max(1, int(lines)):])
