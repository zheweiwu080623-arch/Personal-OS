"""Stable mail failure taxonomy and bounded, append-only transport receipts."""
from __future__ import annotations

import datetime as dt
import hashlib
import imaplib
import json
import socket
import sqlite3
import ssl
import smtplib
import uuid
from pathlib import Path

from .redaction import redact_exception, redact_text

FAILURE_CODES = (
    "AUTHENTICATION_FAILED", "AUTHORIZATION_FAILED", "CONNECTION_REFUSED",
    "NETWORK_TIMEOUT", "DNS_FAILURE", "TLS_FAILURE", "RATE_LIMITED",
    "PROVIDER_UNAVAILABLE", "INVALID_CONFIGURATION", "INVALID_RECIPIENT",
    "MESSAGE_REJECTED", "DELIVERY_UNKNOWN", "UNKNOWN",
)
RETRYABLE_CODES = {
    "CONNECTION_REFUSED", "NETWORK_TIMEOUT", "DNS_FAILURE", "TLS_FAILURE",
    "RATE_LIMITED", "PROVIDER_UNAVAILABLE",
}
RETRY_INITIAL_SEC = 30
RETRY_MAX_SEC = 300
RETRY_MAX_ATTEMPTS = 3


def _response_code(exc: BaseException) -> int | None:
    code = getattr(exc, "smtp_code", None)
    if code is None:
        code = getattr(exc, "status", None)
    try:
        return int(code) if code is not None else None
    except (TypeError, ValueError):
        return None


def classify_mail_error(exc: BaseException, *, operation: str = "smtp") -> dict:
    message = str(exc).lower()
    if isinstance(exc, (smtplib.SMTPAuthenticationError, PermissionError)):
        code = "AUTHENTICATION_FAILED" if isinstance(exc, smtplib.SMTPAuthenticationError) else "AUTHORIZATION_FAILED"
    elif isinstance(exc, smtplib.SMTPRecipientsRefused):
        code = "INVALID_RECIPIENT"
    elif isinstance(exc, smtplib.SMTPSenderRefused):
        code = "AUTHORIZATION_FAILED"
    elif operation == "imap" and any(word in message for word in (
        "authentication", "login failed", "invalid credentials", "auth failed",
    )):
        code = "AUTHENTICATION_FAILED"
    elif isinstance(exc, imaplib.IMAP4.abort):
        code = "PROVIDER_UNAVAILABLE"
    elif isinstance(exc, TypeError):
        code = "INVALID_CONFIGURATION"
    elif isinstance(exc, ssl.SSLError):
        code = "TLS_FAILURE"
    elif isinstance(exc, socket.gaierror):
        code = "DNS_FAILURE"
    elif isinstance(exc, (TimeoutError, socket.timeout)):
        code = "NETWORK_TIMEOUT"
    elif isinstance(exc, ConnectionRefusedError):
        code = "CONNECTION_REFUSED"
    elif isinstance(exc, smtplib.SMTPResponseException):
        status = _response_code(exc)
        if status == 429:
            code = "RATE_LIMITED"
        elif status in (421, 451):
            code = "PROVIDER_UNAVAILABLE"
        elif status in (450, 452):
            code = "PROVIDER_UNAVAILABLE"
        elif status in (550, 551):
            code = "INVALID_RECIPIENT"
        elif status and 500 <= status < 600:
            code = "MESSAGE_REJECTED"
        else:
            code = "UNKNOWN"
    elif exc.__class__.__name__ == "DeliveryUnknownError":
        code = "DELIVERY_UNKNOWN"
    elif getattr(exc, "errno", None) in (111, 10061):
        code = "CONNECTION_REFUSED"
    else:
        code = "UNKNOWN"
    retryable = code in RETRYABLE_CODES
    return {
        "code": code,
        "phase": operation,
        "retryable": retryable,
        "summary": redact_exception(exc),
        "operation": operation,
    }


def next_retry_at(*, failures: int, now: dt.datetime | None = None) -> str:
    moment = now or dt.datetime.now(dt.timezone.utc)
    delay = min(RETRY_MAX_SEC, RETRY_INITIAL_SEC * (2 ** max(0, int(failures) - 1)))
    return (moment + dt.timedelta(seconds=delay)).isoformat()


def safe_account_ref(user: str | None) -> str:
    digest = hashlib.sha256(str(user or "").encode("utf-8")).hexdigest()[:12]
    return f"account_{digest}"


def message_ref(recipients, subject, message_id="") -> str:
    raw = "|".join([
        ",".join(str(x) for x in (recipients or [])),
        str(subject or ""), str(message_id or ""),
    ])
    return "msg_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class MailReceiptStore:
    """One append-only table in Pigeon's existing state SQLite database."""

    def __init__(self, state_path: str | Path):
        self.path = Path(state_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=20)
        self.conn.execute("""
          CREATE TABLE IF NOT EXISTS mail_receipts (
            receipt_ref TEXT PRIMARY KEY,
            account_ref TEXT,
            operation TEXT,
            message_ref TEXT,
            attempt_ref TEXT,
            started_at TEXT,
            completed_at TEXT,
            outcome TEXT,
            failure_code TEXT,
            retryable INTEGER,
            next_retry_at TEXT,
            provider_ack_state TEXT,
            diagnostic_ref TEXT,
            error_summary TEXT
          )
        """)
        self.conn.commit()

    def record(self, receipt: dict) -> dict:
        safe = {
            key: redact_text(value) if isinstance(value, str) else value
            for key, value in receipt.items()
        }
        self.conn.execute(
            """INSERT OR REPLACE INTO mail_receipts
               (receipt_ref,account_ref,operation,message_ref,attempt_ref,
                started_at,completed_at,outcome,failure_code,retryable,
                next_retry_at,provider_ack_state,diagnostic_ref,error_summary)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                safe.get("receipt_ref"), safe.get("account_ref"), safe.get("operation"),
                safe.get("message_ref"), safe.get("attempt_ref"), safe.get("started_at"),
                safe.get("completed_at"), safe.get("outcome"), safe.get("failure_code"),
                int(bool(safe.get("retryable"))), safe.get("next_retry_at"),
                safe.get("provider_ack_state"), safe.get("diagnostic_ref"),
                safe.get("error_summary"),
            ),
        )
        self.conn.commit()
        return safe

    def close(self):
        self.conn.close()

    def latest(self, limit: int = 20) -> list[dict]:
        self.conn.row_factory = sqlite3.Row
        rows = self.conn.execute(
            "SELECT * FROM mail_receipts ORDER BY completed_at DESC LIMIT ?",
            (max(1, min(int(limit or 20), 100)),),
        ).fetchall()
        return [dict(row) for row in rows]


def state_path_from_cfg(cfg: dict, fallback_dir: Path | None = None) -> Path:
    raw = (cfg.get("paths") or {}).get("state")
    if raw:
        path = Path(str(raw))
        return path if path.is_absolute() else (fallback_dir or Path.cwd()) / path
    base = Path(fallback_dir or Path.cwd())
    return base / "pigeon-state.sqlite3"
