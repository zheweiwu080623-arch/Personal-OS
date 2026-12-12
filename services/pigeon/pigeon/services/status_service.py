"""app-status.v1：机器可读的健康状态（P1-8）。

为什么要有它：`windows\\status.ps1` 现在靠**解析日志文本**判断 Pigeon 是否健康，
日志一改格式就失灵。改成读这份契约后，判断只依赖结构化字段。

契约见 contracts/app-status.v1.schema.json。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from pathlib import Path

from ..adapters.codex_state import sync_thread_line
from ..adapters.config_store import resolve_path
from .redaction import redact_object

APP_NAME = "Pigeon"
APP_VERSION = "0.1.0"
MAIL_HEALTH_KEY = "mail_health_v1"
MAIL_HEALTH_STALE_SEC = 900


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _heartbeat_age_sec(root: Path) -> float | None:
    stamp = None
    try:
        stamp = (root / "pigeon.heartbeat").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    for parser in (dt.datetime.fromisoformat,):
        try:
            moment = parser(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if moment.tzinfo is None:
            return (dt.datetime.now() - moment).total_seconds()
        return (dt.datetime.now().astimezone() - moment).total_seconds()
    return None


def _parse_moment(value: object) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.astimezone()


def _age_sec(moment: dt.datetime, now: dt.datetime) -> float:
    if now.tzinfo is None:
        now = now.astimezone()
    return (now - moment).total_seconds()


def classify_mail_error(exc: BaseException, phase: str) -> str:
    """Return a stable, credential-free category for a failed mail probe."""
    import socket
    import ssl

    if isinstance(exc, (TimeoutError, socket.timeout)):
        category = "timeout"
    elif isinstance(exc, ssl.SSLError):
        category = "tls"
    elif isinstance(exc, (ConnectionError, OSError)):
        category = "connection"
    else:
        message = str(exc).lower()
        if any(word in message for word in ("auth", "login", "credential", "password")):
            category = "auth"
        else:
            category = "protocol"
    return f"{phase}:{category}"


def _read_mail_health_record(cfg: dict, root: Path) -> dict:
    state_path = resolve_path(cfg["paths"]["state"], Path(root))
    if not state_path.is_file():
        return {}
    try:
        con = sqlite3.connect(f"file:{state_path.as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            row = con.execute(
                "SELECT value FROM kv WHERE key = ?", (MAIL_HEALTH_KEY,)
            ).fetchone()
        finally:
            con.close()
    except (OSError, sqlite3.Error):
        return {}
    if not row:
        return {}
    try:
        value = json.loads(row[0])
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def record_mail_probe(cfg: dict, root: Path, *, ok: bool,
                      error_category: str | None = None, source: str = "doctor",
                      components: dict | None = None,
                      now: dt.datetime | None = None) -> dict:
    """Persist a real doctor result in Pigeon's existing SQLite kv store."""
    root = Path(root)
    moment = now or dt.datetime.now().astimezone()
    if moment.tzinfo is None:
        moment = moment.astimezone()
    checked_at = moment.isoformat(timespec="seconds")
    previous = _read_mail_health_record(cfg, root)
    result = "ok" if ok else "error"
    last_success_at = previous.get("last_success_at")
    if ok:
        last_success_at = checked_at
    elif not last_success_at and previous.get("result") == "ok":
        last_success_at = previous.get("timestamp") or previous.get("checked_at")
    record = {
        "schema": "mail-health.v1",
        "timestamp": checked_at,
        "checked_at": checked_at,
        "result": result,
        "error_category": None if ok else (error_category or "doctor:unknown"),
        "source": source,
        "freshness": "fresh",
        "last_success_at": last_success_at,
        "components": components or {},
    }
    state_path = resolve_path(cfg["paths"]["state"], root)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(state_path, timeout=30)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        con.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (MAIL_HEALTH_KEY, json.dumps(record, ensure_ascii=False, separators=(",", ":"))),
        )
        con.commit()
    finally:
        con.close()
    return record


def read_mail_health(cfg: dict, root: Path, *, now: dt.datetime | None = None,
                     stale_after_sec: int = MAIL_HEALTH_STALE_SEC) -> dict:
    """Read and age the persisted probe without performing any network I/O."""
    raw = _read_mail_health_record(cfg, root)
    moment = now or dt.datetime.now().astimezone()
    checked_at = raw.get("timestamp") or raw.get("checked_at")
    probed = _parse_moment(checked_at)
    last_result = raw.get("result")
    if last_result not in {"ok", "error", "unknown"}:
        last_result = "unknown"
    if probed is None:
        freshness = "unknown"
        age = None
        result = "unknown"
    else:
        age = max(0, int(_age_sec(probed, moment)))
        freshness = "stale" if age > max(1, int(stale_after_sec)) else "fresh"
        result = last_result if freshness == "fresh" else "unknown"
    last_success_at = raw.get("last_success_at")
    if not last_success_at and last_result == "ok":
        last_success_at = checked_at
    return {
        "timestamp": checked_at,
        "checked_at": checked_at,
        "result": result,
        "last_result": last_result,
        "error_category": raw.get("error_category"),
        "source": raw.get("source") or "unknown",
        "freshness": freshness,
        "age_sec": age,
        "last_success_at": last_success_at,
        "components": raw.get("components") if isinstance(raw.get("components"), dict) else {},
    }


def process_alive(pid: int | None) -> bool | None:
    """进程是否活着。返回 True / False / None（无法判断）。

    ⚠️ 绝不能用 `os.kill(pid, 0)`：在 Windows 上它不是"探测"，而是
    TerminateProcess —— 权限足够时会**真的把进程杀掉**。这里用
    OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION) + GetExitCodeProcess，
    只查询、不操作。
    """
    if not pid:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                # 打不开通常是"进程已退出"或"权限不足"，两者都算无法确认
                return None
            try:
                code = wintypes.DWORD()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return code.value == STILL_ACTIVE
                return None
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return None
    try:
        os.kill(int(pid), 0)      # POSIX 上 signal 0 就是纯探测
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def build_app_status(cfg: dict, root: Path, *, stale_after_sec: int = 180,
                     mail_stale_after_sec: int = MAIL_HEALTH_STALE_SEC,
                     now: dt.datetime | None = None) -> dict:
    root = Path(root)
    moment = now or dt.datetime.now()
    pid_info = _read_json(root / "pigeon.pid")
    pid = pid_info.get("pid")
    alive = process_alive(pid)

    age = _heartbeat_age_sec(root)
    core_state = "ok"
    core_detail = f"pid {pid}"
    if alive is False:
        core_state, core_detail = "down", "进程不在（看 pid 文件与看护脚本）"
    elif age is None:
        core_state, core_detail = "warn", "读不到心跳文件"
    elif age > stale_after_sec:
        core_state, core_detail = "warn", f"心跳已停 {int(age)} 秒"
    elif alive is None:
        # 权限不够无法确认进程，但心跳是新鲜的 —— 按心跳判断，并说明依据
        core_state, core_detail = "ok", f"心跳 {int(age)} 秒前（进程状态无法确认，按心跳判断）"
    else:
        core_detail = f"pid {pid}，心跳 {int(age)} 秒前"

    imap = (cfg.get("imap") or {})
    smtp = (cfg.get("smtp") or {})
    mail_configured = bool(imap.get("host") and smtp.get("host"))
    mail_health = read_mail_health(
        cfg, root, now=moment, stale_after_sec=mail_stale_after_sec)
    if not mail_configured:
        mail_state = "down"
    elif mail_health["result"] == "error":
        mail_state = "error"
    elif mail_health["result"] == "ok" and mail_health["freshness"] == "fresh":
        mail_state = "ok"
    else:
        mail_state = "warn"
    jobs = [j for j in (cfg.get("jobs") or []) if j]
    enabled_jobs = [j for j in jobs if j.get("enabled", True)]

    metrics = {
        "poll_interval_sec": cfg.get("poll_interval_sec"),
        "heartbeat_sec": cfg.get("heartbeat_sec"),
        "max_tasks_per_run": cfg.get("max_tasks_per_run"),
        "jobs": len(jobs),
        "jobs_enabled": len(enabled_jobs),
        "heartbeat_age_sec": None if age is None else int(age),
        "mail_health": mail_health,
        # 契约要求 running 是布尔值；进程查询不了时按心跳推断，并标明依据
        "running_basis": "process" if alive is not None
        else ("heartbeat" if age is not None else "unknown"),
    }

    last_delivery = None
    last_mail_receipt = None
    pending_outbox = None
    last_sent_file = None
    # 顺带把"最近任务数"带上（只读，失败不影响状态输出）
    try:
        state_path = resolve_path(cfg["paths"]["state"], root)
        con = sqlite3.connect(f"file:{state_path.as_posix()}?mode=ro", uri=True)
        try:
            columns = {row[1] for row in con.execute("PRAGMA table_info(messages)")}
            metrics["messages_total"] = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            metrics["messages_failed"] = con.execute(
                "SELECT COUNT(*) FROM messages WHERE status='failed' OR execution_status='failed'"
            ).fetchone()[0] if "execution_status" in columns else con.execute(
                "SELECT COUNT(*) FROM messages WHERE status='failed'").fetchone()[0]
            if "delivery_status" in columns:
                metrics["delivery_failed"] = con.execute(
                    "SELECT COUNT(*) FROM messages WHERE delivery_status='failed'").fetchone()[0]
                row = con.execute(
                    "SELECT delivery_status, delivery_updated_at, delivery_detail "
                    "FROM messages WHERE delivery_status IN "
                    "('submitted','confirmed_external','fallback_local','failed') "
                    "ORDER BY delivery_updated_at DESC LIMIT 1"
                ).fetchone()
                if row:
                    last_delivery = {
                        "status": row[0], "at": row[1], "detail": row[2] or "",
                    }
                    if "external_confirmation" in columns:
                        extra = con.execute(
                            "SELECT external_confirmation FROM messages "
                            "WHERE delivery_status IN "
                            "('submitted','confirmed_external','fallback_local','failed') "
                            "ORDER BY delivery_updated_at DESC LIMIT 1"
                        ).fetchone()
                        if extra:
                            last_delivery["external_confirmation"] = extra[0]
            if "mail_receipts" in {
                row[0] for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }:
                rr = con.execute(
                    "SELECT receipt_ref,account_ref,operation,message_ref,attempt_ref,"
                    "completed_at,outcome,failure_code,retryable,next_retry_at,"
                    "provider_ack_state,diagnostic_ref,error_summary "
                    "FROM mail_receipts ORDER BY completed_at DESC LIMIT 1"
                ).fetchone()
                if rr:
                    last_mail_receipt = redact_object(dict(rr))
        finally:
            con.close()
    except Exception:  # noqa: BLE001 - 状态输出不能因为统计失败而挂掉
        pass
    try:
        outbox = resolve_path(cfg["paths"]["outbox"], root)
        pending_outbox = len(list(outbox.glob("*.eml"))) if outbox.is_dir() else None
        sent_files = list(outbox.glob("*.eml.sent")) if outbox.is_dir() else []
        if sent_files:
            newest = max(sent_files, key=lambda p: p.stat().st_mtime)
            last_sent_file = {
                "name": newest.name,
                "at": dt.datetime.fromtimestamp(
                    newest.stat().st_mtime, tz=dt.timezone.utc).isoformat(),
            }
    except OSError:
        pass
    metrics["pending_outbox"] = pending_outbox
    metrics["last_delivery_status"] = last_delivery.get("status") if last_delivery else None
    metrics["last_delivery_at"] = last_delivery.get("at") if last_delivery else None
    metrics["last_external_confirmation"] = (
        (last_delivery or {}).get("external_confirmation"))
    metrics["last_external_evidence_at"] = (
        (last_delivery or {}).get("at") or (last_sent_file or {}).get("at"))
    metrics["last_mail_receipt"] = last_mail_receipt

    sections = [
        {"id": "core", "label": "轮询进程", "state": core_state, "detail": core_detail,
         "last_run": None, "next_run": None},
        {"id": "mail", "label": "邮箱收发", "state": mail_state,
         "detail": (
             f"{imap.get('host', '?')} / {smtp.get('host', '?')}；"
             + f"探测={mail_health['result']}（{mail_health['freshness']}）"
             + f"，source={mail_health['source']}"
             + (f"，时间={mail_health['timestamp']}" if mail_health["timestamp"] else "，尚无持久化探测")
             + (f"，上次成功={mail_health['last_success_at']}"
                if mail_health["last_success_at"] else "，没有成功探测记录")
             + (f"，错误类别={mail_health['error_category']}"
                if mail_health["error_category"] else "")
             + (f"；最近投递={last_delivery.get('status')} @ {last_delivery.get('at')}"
                if last_delivery else "；没有结构化投递记录")
             + (f"；待补发 {pending_outbox} 封" if pending_outbox else ""))},
        {"id": "jobs", "label": "定时作业", "state": "idle",
         "detail": "、".join(j.get("name", "?") for j in jobs) or "（未配置）"},
    ]
    sync = sync_thread_line(cfg)
    if sync and not sync.startswith("同步会话：关"):
        sections.append({"id": "sync", "label": "同步会话", "state": "ok",
                         "detail": sync.replace("同步会话：", "")})

    overall = "ok"
    if any(s["state"] in {"error", "down"} for s in sections):
        overall = "error"
    elif any(s["state"] == "warn" for s in sections):
        overall = "warn"

    return {
        "schema": "app-status.v1",
        "app": "pigeon",
        "version": APP_VERSION,
        "running": bool(alive) if alive is not None else bool(age is not None and age <= stale_after_sec),
        "pid": int(pid) if pid else None,
        "started_at": pid_info.get("started_at"),
        "heartbeat_at": (root / "pigeon.heartbeat").read_text(encoding="utf-8").strip()
        if (root / "pigeon.heartbeat").is_file() else None,
        "state": overall,
        "sections": sections,
        "metrics": metrics,
    }
