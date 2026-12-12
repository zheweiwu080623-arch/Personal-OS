"""Persistent ownership, retry governance and receipts for managed workflows.

The existing ``WorkflowRunStore`` remains the append-only job ledger.  This
module adds the missing control-plane facts around one long-running workflow:
an atomic active claim, one session reference per logical instance, attempt
receipts, bounded retry scheduling, a three-failure circuit breaker and an
explicit manual-recovery generation.

Only the world-observation workflow uses the retry/circuit policy.  The file is
still workflow-scoped by name so no universal scheduler or database is added.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import time

from . import config
from .store import JsonlLog, LOCAL_TZ, now_iso, uid
from .workflow_process import process_alive

SCHEMA = "uos.workflow_runtime.v1"
RECEIPT_SCHEMA = "uos.workflow_attempt_receipt.v1"
ACTIVE_STATES = ("ACCEPTED", "RUNNING")
TERMINAL_STATES = ("SUCCEEDED", "FAILED", "TIMED_OUT", "INTERRUPTED",
                   "CIRCUIT_OPEN", "TERMINATION_UNCONFIRMED")
BACKOFF_INITIAL_SEC = 30
BACKOFF_MAX_SEC = 300
FAILURE_THRESHOLD = 3


def _parse_iso(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        moment = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return moment if moment.tzinfo else moment.replace(tzinfo=LOCAL_TZ)
    except ValueError:
        return None


def _safe_text(value, limit: int = 300) -> str:
    text = " ".join(str(value or "").replace("\x00", " ").split())
    text = re.sub(r"[A-Za-z]:\\[^\s\"'<>]+", "<本机路径>", text)
    text = re.sub(r"/(?:[^/\s]+/){2,}[^/\s]+", "<本机路径>", text)
    text = re.sub(r"(?i)(api[_ -]?key|token|password|secret)\s*[:=]\s*\S+",
                  r"\1=<已隐藏>", text)
    return text if len(text) <= limit else text[:limit] + "…"


class _RuntimeLock:
    """Cross-process advisory lock around the small runtime state file."""

    def __init__(self, path: pathlib.Path):
        self.path = path
        self.fh = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+b")
        self.fh.seek(0, os.SEEK_END)
        if self.fh.tell() == 0:
            self.fh.write(b"\0")
            self.fh.flush()
        self.fh.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(self.fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc, tb):
        if not self.fh:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            self.fh.close()
            self.fh = None


class WorkflowRuntimeStore:
    def __init__(self, data_dir=None):
        self.base = pathlib.Path(data_dir or config.data_dir())
        self.store_dir = self.base / "store"
        self.state_path = self.store_dir / "workflow_runtime.json"
        self.lock_path = self.store_dir / "workflow_runtime.lock"
        self.log_dir = self.store_dir / "workflow_logs"
        self.receipts = JsonlLog(self.store_dir / "workflow_attempt_receipts.jsonl")

    def _default(self) -> dict:
        return {
            "schema": SCHEMA,
            "updated_at": now_iso(),
            "workflows": {},
        }

    def _load(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("workflows"), dict):
                return self._default()
            return data
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return self._default()

    def _save(self, state: dict) -> None:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        state["schema"] = SCHEMA
        state["updated_at"] = now_iso()
        tmp = self.state_path.with_name(
            f"{self.state_path.name}.{os.getpid()}.{time.time_ns()}.tmp"
        )
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(6):
            try:
                os.replace(tmp, self.state_path)
                return
            except PermissionError:
                if attempt >= 5:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _workflow(self, state: dict, name: str) -> dict:
        wf = state["workflows"].setdefault(name, {})
        wf.setdefault("workflow_ref", name)
        wf.setdefault("active", None)
        wf.setdefault("consecutive_failures", 0)
        wf.setdefault("circuit_state", "CLOSED")
        wf.setdefault("next_retry_at", "")
        wf.setdefault("attempt_seq", 0)
        wf.setdefault("recovery_generation", 0)
        wf.setdefault("manual_recovery_required", False)
        wf.setdefault("last_receipt", None)
        wf.setdefault("last_failure", None)
        wf.setdefault("last_termination_state", "")
        return wf

    def _receipt(self, *, workflow_ref: str, session_ref: str, attempt_ref: str,
                 trigger_ref: str, attempt_number: int, status: str,
                 started_at: str, completed_at: str, elapsed_ms: int,
                 failure_code: str = "", failure_stage: str = "",
                 retryable: bool = False, exit_code=None,
                 termination_state: str = "", next_retry_at: str = "",
                 circuit_state: str = "CLOSED", bounded_log_reference: str = "",
                 error_summary: str = "", recovery: dict | None = None) -> dict:
        rec = {
            "schema": RECEIPT_SCHEMA,
            "receipt_ref": uid("wfrcpt"),
            "workflow_ref": workflow_ref,
            "session_ref": session_ref,
            "attempt_ref": attempt_ref,
            "trigger_ref": trigger_ref,
            "attempt_number": int(attempt_number),
            "status": status,
            "started_at": started_at,
            "completed_at": completed_at,
            "elapsed_ms": max(0, int(elapsed_ms)),
            "failure_code": failure_code or "",
            "failure_stage": failure_stage or "",
            "retryable": bool(retryable),
            "exit_code": exit_code,
            "termination_state": termination_state or "not_applicable",
            "next_retry_at": next_retry_at or "",
            "circuit_state": circuit_state,
            "bounded_log_reference": bounded_log_reference or "",
            "error_summary": _safe_text(error_summary),
            "recovery": recovery or None,
        }
        self.receipts.append(rec)
        return rec

    def _interrupt_locked(self, state: dict, name: str, wf: dict, reason: str) -> dict | None:
        active = wf.get("active")
        if not active:
            return None
        completed = now_iso()
        receipt = self._receipt(
            workflow_ref=name,
            session_ref=active.get("session_ref") or "",
            attempt_ref=active.get("attempt_ref") or "",
            trigger_ref=active.get("trigger_ref") or "",
            attempt_number=int(active.get("attempt_number") or 0),
            status="INTERRUPTED",
            started_at=active.get("started_at") or completed,
            completed_at=completed,
            elapsed_ms=0,
            failure_code="BACKEND_INTERRUPTION",
            failure_stage="OWNERSHIP_RECOVERY",
            retryable=False,
            exit_code=None,
            termination_state="termination_unconfirmed",
            circuit_state="OPEN" if int(wf.get("consecutive_failures") or 0) + 1 >= FAILURE_THRESHOLD else "CLOSED",
            error_summary=reason,
        )
        wf["active"] = None
        wf["consecutive_failures"] = int(wf.get("consecutive_failures") or 0) + 1
        wf["last_failure"] = {
            "code": "BACKEND_INTERRUPTION",
            "stage": "OWNERSHIP_RECOVERY",
            "summary": _safe_text(reason),
            "at": completed,
            "retryable": False,
        }
        wf["last_receipt"] = receipt
        wf["last_termination_state"] = "termination_unconfirmed"
        wf["permanent_failure"] = False
        wf["manual_recovery_required"] = True
        wf["next_retry_at"] = ""
        if wf["consecutive_failures"] >= FAILURE_THRESHOLD:
            wf["circuit_state"] = "OPEN"
            wf["circuit_opened_at"] = completed
        self._save(state)
        return receipt

    def _active_is_alive(self, active: dict | None) -> bool:
        if not active:
            return False
        owner_pid = int(active.get("owner_pid") or 0)
        if owner_pid and owner_pid != os.getpid() and not process_alive(owner_pid):
            return False
        pid = int(active.get("pid") or 0)
        if pid:
            return process_alive(pid, active.get("creation_time"))
        heartbeat = _parse_iso(active.get("heartbeat_at"))
        age = (dt.datetime.now(LOCAL_TZ) - heartbeat).total_seconds() if heartbeat else 9999
        return age < 30

    def attach_process(self, name: str, attempt_ref: str, process: dict) -> dict | None:
        with _RuntimeLock(self.lock_path):
            state = self._load()
            wf = self._workflow(state, name)
            active = wf.get("active") or {}
            if active.get("attempt_ref") != attempt_ref:
                return None
            active.update({
                "pid": int(process.get("pid") or 0),
                "parent_pid": int(process.get("parent_pid") or 0),
                "creation_time": process.get("creation_time"),
                "containment": process.get("containment") or "",
                "deadline_at": process.get("deadline_at") or active.get("deadline_at"),
                "heartbeat_at": now_iso(),
            })
            wf["active"] = active
            self._save(state)
            return active

    def heartbeat(self, name: str, attempt_ref: str) -> None:
        with _RuntimeLock(self.lock_path):
            state = self._load()
            wf = self._workflow(state, name)
            active = wf.get("active") or {}
            if active.get("attempt_ref") == attempt_ref:
                active["heartbeat_at"] = now_iso()
                wf["active"] = active
                self._save(state)

    def claim(self, name: str, *, scheduled_at: str, trigger: str = "manual",
              timeout_sec: int = 900, source_ids=None, manual_recovery: bool = False,
              principal: str = "user", recovery_reason: str = "") -> dict:
        with _RuntimeLock(self.lock_path):
            state = self._load()
            wf = self._workflow(state, name)
            active = wf.get("active")
            if active:
                if self._active_is_alive(active):
                    return {
                        "ok": False, "reason": "ALREADY_RUNNING",
                        "active": dict(active), "projection": self._project(wf),
                    }
                receipt = self._interrupt_locked(
                    state, name, wf,
                    "上一次执行没有可验证的活动进程；已标记为中断，未自动重跑。",
                )
                return {
                    "ok": False, "reason": "INTERRUPTED",
                    "active": None, "receipt": receipt, "projection": self._project(wf),
                }
            if wf.get("circuit_state") == "OPEN" and not manual_recovery:
                return {
                    "ok": False, "reason": "CIRCUIT_OPEN",
                    "projection": self._project(wf),
                }
            if wf.get("manual_recovery_required") and not manual_recovery:
                return {
                    "ok": False, "reason": "MANUAL_RECOVERY_REQUIRED",
                    "projection": self._project(wf),
                }
            next_retry = _parse_iso(wf.get("next_retry_at"))
            now = dt.datetime.now(LOCAL_TZ)
            if trigger in ("schedule", "retry") and next_retry and next_retry > now:
                return {
                    "ok": False, "reason": "RETRY_WAIT",
                    "projection": self._project(wf),
                }
            if manual_recovery and wf.get("last_termination_state") == "termination_unconfirmed":
                return {
                    "ok": False, "reason": "TERMINATION_UNCONFIRMED",
                    "projection": self._project(wf),
                }
            recovery = None
            if manual_recovery:
                prior = wf.get("circuit_state") or "CLOSED"
                wf["recovery_generation"] = int(wf.get("recovery_generation") or 0) + 1
                recovery = {
                    "principal": _safe_text(principal, 80) or "user",
                    "requested_at": now_iso(),
                    "prior_circuit_state": prior,
                    "reason": _safe_text(recovery_reason, 240),
                    "generation": wf["recovery_generation"],
                }
                wf["last_recovery_request"] = recovery
                wf["circuit_state"] = "CLOSED"
                wf["manual_recovery_required"] = False
                wf["permanent_failure"] = False
                wf["next_retry_at"] = ""
                wf["session_closed"] = True
            attempt_seq = int(wf.get("attempt_seq") or 0) + 1
            wf["attempt_seq"] = attempt_seq
            started = now_iso()
            reuse_session = (
                not manual_recovery
                and wf.get("logical_session_ref")
                and not wf.get("session_closed")
            )
            active = {
                "workflow_ref": name,
                "session_ref": wf.get("logical_session_ref") if reuse_session else uid("sess"),
                "attempt_ref": uid("attempt"),
                "job_id": uid("wfrun"),
                "trigger_ref": uid("trig"),
                "attempt_number": attempt_seq,
                "trigger": trigger,
                "scheduled_at": scheduled_at,
                "started_at": started,
                "heartbeat_at": started,
                "deadline_at": (now + dt.timedelta(seconds=max(1, int(timeout_sec)))).isoformat(),
                "timeout_sec": max(1, int(timeout_sec)),
                "source_ids": list(source_ids or []),
                "owner_pid": os.getpid(),
                "status": "RUNNING",
                "recovery": recovery,
            }
            wf["active"] = active
            self._save(state)
            return {"ok": True, "active": active, "projection": self._project(wf)}

    def finish_attempt(self, name: str, claim: dict, *, status: str,
                       error: str = "", failure_code: str = "",
                       failure_stage: str = "", retryable: bool | None = None,
                       exit_code=None, termination_state: str = "",
                       process: dict | None = None, log_text: str = "") -> dict:
        process = process or {}
        active = claim.get("active") or {}
        terminal = status in ("done", "succeeded", "SUCCEEDED")
        if retryable is None:
            retryable = failure_code in ("TRANSIENT", "TIMEOUT", "PROCESS_CRASH")
        completed = now_iso()
        started = _parse_iso(active.get("started_at")) or dt.datetime.now(LOCAL_TZ)
        elapsed_ms = int((dt.datetime.now(LOCAL_TZ) - started).total_seconds() * 1000)
        log_ref = self.write_bounded_log(active.get("attempt_ref") or "attempt", log_text)
        with _RuntimeLock(self.lock_path):
            state = self._load()
            wf = self._workflow(state, name)
            current = wf.get("active") or {}
            if current.get("attempt_ref") != active.get("attempt_ref"):
                return {"ok": False, "reason": "CLAIM_MISMATCH"}
            failures = 0 if terminal else int(wf.get("consecutive_failures") or 0) + 1
            next_retry = ""
            circuit = "CLOSED"
            if not terminal and retryable and failures < FAILURE_THRESHOLD:
                jitter = int(hashlib.sha256(active["attempt_ref"].encode()).hexdigest()[:2], 16) % 5
                delay = min(BACKOFF_MAX_SEC, BACKOFF_INITIAL_SEC * (2 ** (failures - 1))) + jitter
                next_retry = (dt.datetime.now(LOCAL_TZ) + dt.timedelta(seconds=delay)).isoformat()
            elif not terminal and failures >= FAILURE_THRESHOLD:
                circuit = "OPEN"
            receipt = self._receipt(
                workflow_ref=name,
                session_ref=active.get("session_ref") or "",
                attempt_ref=active.get("attempt_ref") or "",
                trigger_ref=active.get("trigger_ref") or "",
                attempt_number=int(active.get("attempt_number") or 0),
                status="SUCCEEDED" if terminal else (
                    "TIMED_OUT" if process.get("timed_out") else "FAILED"
                ),
                started_at=active.get("started_at") or completed,
                completed_at=completed,
                elapsed_ms=elapsed_ms,
                failure_code="" if terminal else (failure_code or "UNKNOWN"),
                failure_stage="" if terminal else failure_stage,
                retryable=bool(retryable and not terminal),
                exit_code=exit_code if exit_code is not None else process.get("exit_code"),
                termination_state=termination_state or process.get("termination_state") or "not_applicable",
                next_retry_at=next_retry,
                circuit_state=circuit,
                bounded_log_reference=log_ref,
                error_summary=error,
                recovery=active.get("recovery"),
            )
            wf["active"] = None
            wf["logical_session_ref"] = active.get("session_ref") or ""
            wf["consecutive_failures"] = failures
            wf["last_source_ids"] = list(active.get("source_ids") or [])
            wf["circuit_state"] = circuit
            wf["next_retry_at"] = next_retry
            wf["last_receipt"] = receipt
            wf["last_termination_state"] = receipt["termination_state"]
            wf["permanent_failure"] = bool(not terminal and not retryable)
            wf["manual_recovery_required"] = bool(
                circuit == "OPEN"
                or receipt["termination_state"] == "termination_unconfirmed"
                or wf["permanent_failure"]
            )
            wf["session_closed"] = bool(terminal or circuit == "OPEN" or wf["permanent_failure"])
            if terminal:
                wf.pop("last_failure", None)
                wf.pop("circuit_opened_at", None)
                wf["last_success_at"] = completed
            else:
                wf["last_failure"] = {
                    "code": receipt["failure_code"],
                    "stage": receipt["failure_stage"],
                    "summary": receipt["error_summary"],
                    "at": completed,
                    "retryable": receipt["retryable"],
                }
                if circuit == "OPEN":
                    wf["circuit_opened_at"] = completed
            self._save(state)
            return {"ok": True, "receipt": receipt, "projection": self._project(wf)}

    def write_bounded_log(self, attempt_ref: str, text: str, limit: int = 64 * 1024) -> str:
        raw = str(text or "")
        redacted = re.sub(r"[A-Za-z]:\\[^\r\n\t\"']+", "<本机路径>", raw)
        redacted = re.sub(r"/(?:[^/\s]+/){2,}[^\s\"']+", "<本机路径>", redacted)
        payload = redacted[:limit]
        if len(redacted) > limit:
            payload += "\n[TRUNCATED]\n"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / f"{attempt_ref}.log"
        path.write_text(payload, encoding="utf-8")
        return path.relative_to(self.store_dir).as_posix()

    def retry_due(self, name: str, now: dt.datetime | None = None) -> dict:
        with _RuntimeLock(self.lock_path):
            state = self._load()
            wf = self._workflow(state, name)
        projection = self._project(wf)
        due_at = _parse_iso(wf.get("next_retry_at"))
        current = now or dt.datetime.now(LOCAL_TZ)
        return {
            "due": bool(
                projection["status"] == "RETRY_WAIT"
                and due_at
                and due_at <= current
            ),
            "next_retry_at": wf.get("next_retry_at") or "",
            "source_ids": list(wf.get("last_source_ids") or []),
            "projection": projection,
        }

    def _project(self, wf: dict) -> dict:
        active = wf.get("active") or None
        receipt = wf.get("last_receipt") or None
        circuit = wf.get("circuit_state") or "CLOSED"
        next_retry = wf.get("next_retry_at") or ""
        status = "IDLE"
        if active:
            if self._active_is_alive(active):
                status = "RUNNING"
            elif wf.get("last_termination_state") == "termination_unconfirmed":
                status = "TERMINATION_UNCONFIRMED"
            else:
                status = "STALE"
        elif (
            wf.get("last_termination_state") == "termination_unconfirmed"
            and (wf.get("last_failure") or {}).get("code") != "BACKEND_INTERRUPTION"
        ):
            status = "TERMINATION_UNCONFIRMED"
        elif circuit == "OPEN":
            status = "CIRCUIT_OPEN"
        elif next_retry:
            status = "RETRY_WAIT"
        elif wf.get("permanent_failure") and wf.get("last_failure"):
            status = "FAILED"
        elif wf.get("manual_recovery_required"):
            status = "INTERRUPTED"
        elif wf.get("last_failure"):
            status = "FAILED"
        elif wf.get("last_success_at"):
            status = "SUCCEEDED"
        failure = wf.get("last_failure") or {}
        termination = wf.get("last_termination_state") or (
            "running" if active else "not_applicable"
        )
        summary = failure.get("summary") or ""
        if status == "CIRCUIT_OPEN":
            summary = (
                f"连续失败 {wf.get('consecutive_failures', 0)} 次，自动重试已暂停。"
                + (f" 上一次错误：{summary}" if summary else "")
            )
        elif status == "RETRY_WAIT":
            summary = summary or "失败后可重试，正在等待下一次有界退避。"
        elif status == "INTERRUPTED":
            summary = summary or "上一次执行中断；系统不会自动重跑。"
        return {
            "schema": SCHEMA,
            "workflow_ref": wf.get("workflow_ref") or "",
            "status": status,
            "active": {
                "session_ref": active.get("session_ref"),
                "attempt_ref": active.get("attempt_ref"),
                "job_id": active.get("job_id"),
                "attempt_number": active.get("attempt_number"),
                "started_at": active.get("started_at"),
                "heartbeat_at": active.get("heartbeat_at"),
                "deadline_at": active.get("deadline_at"),
                "pid": active.get("pid"),
                "containment": active.get("containment"),
            } if active else None,
            "last_receipt": receipt,
            "last_failure_code": failure.get("code") or "",
            "failure_summary": _safe_text(summary),
            "retryable": bool(failure.get("retryable")),
            "next_retry_at": next_retry,
            "circuit_state": circuit,
            "consecutive_failures": int(wf.get("consecutive_failures") or 0),
            "process_termination": termination,
            "manual_recovery_available": bool(
                not active
                and termination != "termination_unconfirmed"
                and (circuit == "OPEN" or wf.get("manual_recovery_required"))
            ),
            "recovery_generation": int(wf.get("recovery_generation") or 0),
            "last_recovery_request": wf.get("last_recovery_request"),
            "logical_session_ref": wf.get("logical_session_ref") or "",
        }

    def projection(self, name: str, *, read_only: bool = False) -> dict:
        if read_only:
            state = self._load()
            wf = self._workflow(state, name)
            return self._project(wf)
        with _RuntimeLock(self.lock_path):
            state = self._load()
            wf = self._workflow(state, name)
            # Recover a dead active owner once, without rerunning it.
            if wf.get("active") and not self._active_is_alive(wf["active"]):
                self._interrupt_locked(
                    state, name, wf,
                    "检测到上次运行没有可验证的活动进程；已标记为中断，未自动重跑。",
                )
            return self._project(wf)

    def receipts_tail(self, name: str = "", limit: int = 50) -> list[dict]:
        rows = self.receipts.tail(10 ** 6)
        if name:
            rows = [r for r in rows if r.get("workflow_ref") == name]
        return rows[-max(1, min(int(limit or 50), 200)):]
