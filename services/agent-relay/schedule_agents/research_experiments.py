"""Parallel TEST_ONLY synthetic-fixture experiment worker (Phase C3).

Cairn writes job requests to ``<writeback>/research_experiments/jobs/``.  The
resident loop calls :meth:`ExperimentWorker.tick` on each cycle; the worker
runs at most ``max_parallel`` bounded subprocesses of the deterministic
University OS retrieval fixture runner, each in its own directory, and records
the final outcome into University OS through its Research API
(``record_parallel_experiment_result``).

Only ``TEST_ONLY_SYNTHETIC_FIXTURE`` is allowed here.  Real benchmark runs stay
``WAITING_FOR_APPROVAL`` and can only be executed through the existing UOS CLI
with the exact approval token.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys
import time

JOB_SCHEMA = "personal-os.research.experiment-job.v1"
ALLOWED_STATUSES = {"QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"}
ALLOWED_BUDGETS = {2048, 4096, 8192, 16384}
ALLOWED_FOLD_COUNTS = {3, 5, 10}
DEFAULT_MAX_PARALLEL = 2
MAX_PARALLEL_CAP = 4
DEFAULT_TIMEOUT_S = 120


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _clean_env(extra: dict | None = None) -> dict:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_CONFIG_")
    }
    if extra:
        env.update(extra)
    return env


def _write_json(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def _read_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def experiments_root(writeback_dir) -> pathlib.Path:
    return pathlib.Path(writeback_dir) / "research_experiments"


def jobs_dir(writeback_dir) -> pathlib.Path:
    return experiments_root(writeback_dir) / "jobs"


def runs_root(writeback_dir) -> pathlib.Path:
    return experiments_root(writeback_dir) / "runs"


def validate_experiment_config(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("experiment config must be an object")
    project_id = str(payload.get("project_id") or "").strip()
    if not re.match(r"^[A-Za-z0-9_-]{3,80}$", project_id):
        raise ValueError("invalid project_id")
    label = str(payload.get("label") or "experiment").strip()[:60] or "experiment"
    try:
        budget = int(payload.get("budget", 8192))
    except (TypeError, ValueError) as exc:
        raise ValueError("budget must be one of 2048/4096/8192/16384") from exc
    if budget not in ALLOWED_BUDGETS:
        raise ValueError("budget must be one of 2048/4096/8192/16384")
    fold_raw = payload.get("fold_count", payload.get("folds", 5))
    try:
        fold_count = int(fold_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("fold_count must be one of 3/5/10") from exc
    if fold_count not in ALLOWED_FOLD_COUNTS:
        raise ValueError("fold_count must be one of 3/5/10")
    mode = str(payload.get("mode") or "TEST_ONLY_SYNTHETIC_FIXTURE").strip()
    if mode != "TEST_ONLY_SYNTHETIC_FIXTURE":
        raise ValueError("only TEST_ONLY_SYNTHETIC_FIXTURE parallel runs are allowed")
    return {
        "project_id": project_id,
        "label": label,
        "budget": budget,
        "fold_count": fold_count,
        "mode": mode,
    }


class ExperimentWorker:
    def __init__(
        self,
        *,
        writeback_dir,
        python: str | None = None,
        run_py: str | None = None,
        uos_data_dir: str | None = None,
        fixture_path: str | None = None,
        max_parallel: int = DEFAULT_MAX_PARALLEL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        spawn=None,
        record=None,
    ) -> None:
        repo_root = pathlib.Path(__file__).resolve().parents[3]
        self.writeback_dir = pathlib.Path(writeback_dir)
        self.python = python or sys.executable
        self.run_py = run_py or str(repo_root / "systems" / "university-os" / "run.py")
        self.uos_data_dir = str(
            uos_data_dir
            or os.environ.get("UNIVERSITY_OS_DATA")
            or os.environ.get("SCHEDULE_LOOP_WRITEBACK_DIR")
            or self.writeback_dir
        )
        self.fixture_path = str(
            fixture_path
            or repo_root
            / "systems"
            / "university-os"
            / "tests"
            / "fixtures"
            / "research_retrieval"
            / "test_only_synthetic_longmemeval_s.json"
        )
        try:
            self.max_parallel = max(1, min(MAX_PARALLEL_CAP, int(max_parallel or DEFAULT_MAX_PARALLEL)))
        except (TypeError, ValueError):
            self.max_parallel = DEFAULT_MAX_PARALLEL
        self.timeout_s = float(timeout_s or DEFAULT_TIMEOUT_S)
        self._procs: dict[str, tuple[object, float]] = {}
        self._spawn_fn = spawn or self._default_spawn
        self._record_fn = record or self._default_record

    # ---- filesystem helpers ------------------------------------------
    def job_files(self) -> list[pathlib.Path]:
        directory = jobs_dir(self.writeback_dir)
        if not directory.exists():
            return []
        return sorted(
            [path for path in directory.glob("*.json") if not path.name.endswith(".tmp")],
            key=lambda path: path.name,
        )

    def _save(self, job: dict) -> None:
        path = jobs_dir(self.writeback_dir) / f"{job['job_id']}.json"
        _write_json(path, job)

    def _run_dir(self, job: dict) -> pathlib.Path:
        return runs_root(self.writeback_dir) / str(job.get("project_id") or "unknown") / str(job["job_id"])

    # ---- default subprocess + record ---------------------------------
    def build_command(self, job: dict, run_dir: pathlib.Path) -> list[str]:
        config = job.get("config") or {}
        return [
            self.python,
            "-X",
            "utf8",
            self.run_py,
            "research",
            "retrieval",
            "test-fixtures",
            "--fixture",
            self.fixture_path,
            "--output",
            str(run_dir),
            "--budget",
            str(int(config.get("budget") or 8192)),
            "--folds",
            str(int(config.get("fold_count") or 5)),
        ]

    def _default_spawn(self, job: dict, run_dir: pathlib.Path):
        run_dir.mkdir(parents=True, exist_ok=True)
        log_path = run_dir / "runner.log"
        log_handle = log_path.open("ab")
        kwargs = {
            "cwd": str(pathlib.Path(self.run_py).parent),
            "env": _clean_env({"UNIVERSITY_OS_DATA": self.uos_data_dir}),
            "stdin": subprocess.DEVNULL,
            "stdout": log_handle,
            "stderr": subprocess.STDOUT,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        return subprocess.Popen(self.build_command(job, run_dir), **kwargs)

    def _default_record(self, job: dict) -> dict:
        config = job.get("config") or {}
        payload = {
            "action": "record_parallel_experiment_result",
            "payload": {
                "project_id": job.get("project_id"),
                "job_id": job.get("job_id"),
                "label": config.get("label") or job.get("label") or "experiment",
                "status": job.get("status"),
                "configuration": {
                    "evidence_token_budget": config.get("budget"),
                    "fold_count": config.get("fold_count"),
                    "fixture_mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
                    "job_id": job.get("job_id"),
                },
                "metrics": job.get("metrics") or {},
                "result_status": job.get("result_status") or "",
                "artifact_refs": job.get("artifact_refs") or [],
                "log_ref": job.get("log_ref") or "runner.log",
                "started_at": job.get("started_at") or "",
                "ended_at": job.get("finished_at") or "",
                "command": "research retrieval test-fixtures (TEST_ONLY synthetic fixture)",
                "exit_status": job.get("exit_status") or job.get("status"),
            },
        }
        try:
            proc = subprocess.run(
                [
                    self.python, "-X", "utf8", self.run_py,
                    "--data-dir", self.uos_data_dir, "research", "api", "--stdin",
                ],
                input=json.dumps(payload, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                env=_clean_env(),
            )
            envelope = json.loads((proc.stdout or "").strip() or "{}")
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return {"ok": False, "error": f"uos record failed: {exc}"}
        if not isinstance(envelope, dict) or envelope.get("ok") is not True:
            return {"ok": False, "error": str((envelope or {}).get("error") or "uos record rejected")}
        return {"ok": True, "data": envelope.get("data")}

    # ---- job lifecycle ------------------------------------------------
    def _finish(self, job: dict, returncode: int) -> None:
        job["finished_at"] = now_iso()
        job["exit_status"] = "COMPLETED" if returncode == 0 else "FAILED"
        run_dir = self._run_dir(job)
        error = ""
        if returncode == 0:
            results = sorted(run_dir.glob("*/RUN_RESULT.json"))
            if not results:
                returncode = 1
                error = "RUN_RESULT.json missing"
            else:
                result_path = results[-1]
                summary = _read_json(result_path) or {}
                subdir = result_path.parent.name
                job["metrics"] = summary.get("metrics_by_method") or {}
                job["result_status"] = summary.get("result_status") or ""
                job["evidence_token_budget"] = summary.get("evidence_token_budget")
                job["artifact_refs"] = [
                    f"{subdir}/{name}"
                    for name in ("RUN_RESULT.json", "RUN_MANIFEST.json", "per_question.jsonl", "FOLD_MANIFEST.json")
                    if (result_path.parent / name).exists()
                ]
                job["log_ref"] = "runner.log"
        if returncode != 0:
            job["status"] = "FAILED"
            job["error"] = error or f"runner exited with code {returncode}"
            job["log_ref"] = "runner.log"
        else:
            job["status"] = "COMPLETED"
            job["error"] = None
        try:
            recorded = self._record_fn(job)
            job["uos_recorded"] = bool(recorded and recorded.get("ok"))
            if recorded and not recorded.get("ok"):
                job["uos_record_error"] = str(recorded.get("error") or "")[:240]
            elif recorded and recorded.get("ok"):
                data = recorded.get("data") or {}
                if isinstance(data, dict) and data.get("id"):
                    job["uos_run_id"] = data["id"]
        except Exception as exc:  # noqa: BLE001 - recording failure must not crash the loop
            job["uos_recorded"] = False
            job["uos_record_error"] = str(exc)[:240]
        self._save(job)

    def _cancel(self, job: dict) -> None:
        job["finished_at"] = now_iso()
        job["status"] = "CANCELLED"
        job["error"] = "cancelled by user"
        job["exit_status"] = "CANCELLED"
        self._save(job)

    def _kill(self, proc) -> None:
        try:
            if os.name == "nt" and getattr(proc, "pid", None):
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=10,
                )
            else:
                proc.kill()
        except Exception:
            pass

    def tick(self, *, max_runs_per_tick: int = 5) -> dict:
        """Advance running jobs and start queued ones; returns counters."""
        started_count = 0
        finished_count = 0
        for path in self.job_files():
            job = _read_json(path)
            if not isinstance(job, dict) or not job.get("job_id"):
                continue
            job_id = str(job["job_id"])
            status = job.get("status") or "QUEUED"
            if job.get("cancel_requested") and status in {"QUEUED", "RUNNING"}:
                proc_info = self._procs.pop(job_id, None)
                if proc_info:
                    self._kill(proc_info[0])
                self._cancel(job)
                finished_count += 1
                continue
            if status == "RUNNING":
                proc_info = self._procs.get(job_id)
                if not proc_info:
                    # A previous worker process died; never guess success.
                    job["status"] = "FAILED"
                    job["error"] = "worker restarted while run was in progress"
                    job["finished_at"] = now_iso()
                    job["exit_status"] = "FAILED"
                    job["log_ref"] = "runner.log"
                    try:
                        self._record_fn(job)
                    except Exception:
                        pass
                    self._save(job)
                    finished_count += 1
                    continue
                proc, started_epoch = proc_info
                rc = proc.poll()
                if rc is None and time.time() - started_epoch > self.timeout_s:
                    self._kill(proc)
                    job["status"] = "FAILED"
                    job["error"] = f"timeout after {int(self.timeout_s)}s"
                    job["finished_at"] = now_iso()
                    job["exit_status"] = "FAILED"
                    job["log_ref"] = "runner.log"
                    self._procs.pop(job_id, None)
                    try:
                        self._record_fn(job)
                    except Exception:
                        pass
                    self._save(job)
                    finished_count += 1
                    continue
                if rc is not None:
                    self._procs.pop(job_id, None)
                    self._finish(job, int(rc))
                    finished_count += 1
        # Start queued jobs up to the concurrency cap.
        for path in self.job_files():
            if len(self._procs) >= self.max_parallel or started_count >= max_runs_per_tick:
                break
            job = _read_json(path)
            if not isinstance(job, dict) or job.get("status") != "QUEUED" or job.get("cancel_requested"):
                continue
            job_id = str(job["job_id"])
            if job_id in self._procs:
                continue
            try:
                validate_experiment_config(
                    {
                        "project_id": job.get("project_id"),
                        "label": (job.get("config") or {}).get("label"),
                        "budget": (job.get("config") or {}).get("budget"),
                        "fold_count": (job.get("config") or {}).get("fold_count"),
                    }
                )
                run_dir = self._run_dir(job)
                run_dir.mkdir(parents=True, exist_ok=True)
                proc = self._spawn_fn(job, run_dir)
            except Exception as exc:  # noqa: BLE001
                job["status"] = "FAILED"
                job["error"] = str(exc)[:240]
                job["finished_at"] = now_iso()
                job["exit_status"] = "FAILED"
                job["log_ref"] = "runner.log"
                self._save(job)
                continue
            job["status"] = "RUNNING"
            job["pid"] = getattr(proc, "pid", None)
            job["started_at"] = now_iso()
            self._procs[job_id] = (proc, time.time())
            self._save(job)
            started_count += 1
        return {
            "started": started_count,
            "finished": finished_count,
            "running": len(self._procs),
        }
