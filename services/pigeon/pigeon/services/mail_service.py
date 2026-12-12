"""`send-mail` service — the Planner → Pigeon request/response pair.

Input : `pigeon-mail.v1`   (contracts/pigeon-mail.v1.schema.json)
Output: `pigeon-mail-result.v1`

`dry_run` writes the .eml into the outbox and reports success without opening
an SMTP connection, which is what makes this testable offline.
"""
from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..adapters import smtp_mailbox
from ..adapters.config_store import resolve_path
from ..adapters import local_drop
from .mail_reliability import (
    MailReceiptStore, classify_mail_error, message_ref, next_retry_at,
    safe_account_ref, state_path_from_cfg,
)
from .redaction import redact_exception, redact_object


def _plain_text(message) -> str:
    """取邮件的正文文本（备用通道只送文本，附件不进 Cairn 的通知里）。"""
    try:
        for part in message.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                return str(part.get_content())
    except Exception:                                          # noqa: BLE001
        pass
    try:
        return str(message.get_body(preferencelist=("plain",)).get_content())
    except Exception:                                          # noqa: BLE001
        return ""


def send_mail(cfg: dict, mail: dict, outbox_override: Path | None = None) -> dict:
    started = time.perf_counter()
    result = {
        "schema": "pigeon-mail-result.v1",
        "ok": False,
        "dry_run": bool(mail.get("dry_run")),
        "delivery_status": "not_attempted",
        "external_confirmation": "not_attempted",
        "bytes": None,
        "recipients": [],
        "attachments": [],
        "outbox": None,
        "outbox_ref": None,
        "error": None,
        "failure_code": "",
        "retryable": False,
        "next_retry_at": "",
        "provider_ack_state": "not_attempted",
        "receipt_ref": None,
        "delivery_unknown": False,
        "duration_ms": None,
    }
    attempt_ref = uuid.uuid4().hex
    receipt_ref = "mailrcpt_" + uuid.uuid4().hex[:16]
    started_at = datetime.now(timezone.utc).isoformat()
    receipt_store = None
    account_ref = safe_account_ref((cfg.get("smtp") or {}).get("user"))
    send_info = None
    raw_outbox = (cfg.get("paths") or {}).get("outbox")
    receipt_fallback_dir = (
        Path(outbox_override) if outbox_override is not None
        else (resolve_path(raw_outbox).parent if raw_outbox else Path.cwd())
    )

    def write_receipt(*, outcome: str, failure_code: str = "", retryable: bool = False,
                      next_at: str = "", provider_ack: str = "",
                      error_summary: str = "") -> None:
        nonlocal receipt_store
        try:
            if receipt_store is None:
                receipt_store = MailReceiptStore(state_path_from_cfg(cfg, receipt_fallback_dir))
            receipt_store.record({
                "receipt_ref": receipt_ref,
                "account_ref": account_ref,
                "operation": "send_mail",
                "message_ref": message_ref(result["recipients"], mail.get("subject")),
                "attempt_ref": attempt_ref,
                "started_at": started_at,
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "outcome": outcome,
                "failure_code": failure_code,
                "retryable": retryable,
                "next_retry_at": next_at,
                "provider_ack_state": provider_ack,
                "diagnostic_ref": "mail:redacted",
                "error_summary": error_summary,
            })
        except Exception:
            # A receipt failure must not turn a successful SMTP submission into
            # a resendable failure. The result remains visible to the caller.
            pass
    try:
        message, facts = smtp_mailbox.build_message(cfg, mail)
        blob = message.as_bytes()
        result["recipients"] = smtp_mailbox.recipients_of(mail)
        result["attachments"] = [
            {"name": f["name"], "bytes": f["bytes"], "sha256": f["sha256"]} for f in facts
        ]
        result["bytes"] = len(blob)

        outbox = outbox_override or resolve_path(cfg["paths"]["outbox"])
        outbox.mkdir(parents=True, exist_ok=True)
        safe_subject = "".join(c if c.isalnum() or c in "-_" else "-"
                               for c in str(mail.get("subject"))[:40]).strip("-") or "mail"
        target = outbox / f"sendmail-{time.strftime('%Y%m%d-%H%M%S')}-{safe_subject}.eml"
        target.write_bytes(blob)
        result["outbox"] = target.name
        result["outbox_ref"] = target.name

        # PIGEON_FORCE_FALLBACK=1：故意跳过 SMTP，只走备用通道（用来验证
        # "邮件发不出去时东西仍能到你面前"这条路径真的通 —— 不用等 163 真坏）。
        force_fallback = str(os.environ.get("PIGEON_FORCE_FALLBACK") or "").strip() == "1"
        if result["dry_run"]:
            result["ok"] = True
            result["delivery_status"] = "dry_run"
            result["external_confirmation"] = "not_attempted"
            result["provider_ack_state"] = "not_attempted"
            write_receipt(outcome="dry_run", provider_ack="not_attempted")
            return result
        if not force_fallback:
            try:
                smtp_mailbox.send(cfg, message)
                result["ok"] = True
                result["delivery_status"] = "submitted"
                # SMTP acceptance is not proof that the recipient's mailbox
                # received the message; there is no read receipt in this path.
                result["external_confirmation"] = "unknown"
                result["provider_ack_state"] = "accepted"
                # 发成功 → 改名成 .eml.sent（和回信那条路同一个约定）。
                # 2026-10-02 加：以前 sendmail-* 从不改名，outbox 只增不减、
                # 也分不清哪些是"发成功的留档"、哪些是"真失败等人管"。
                try:
                    sent_path = target.with_name(f"{target.name}.sent")
                    if sent_path.exists():
                        sent_path = target.with_name(f"{target.stem}-{int(time.time())}.eml.sent")
                    target.rename(sent_path)
                    result["outbox"] = sent_path.name          # 只回安全文件名
                    result["outbox_ref"] = sent_path.name
                    write_receipt(outcome="submitted", provider_ack="accepted")
                except OSError:
                    write_receipt(outcome="submitted", provider_ack="accepted")
                return result
            except Exception as exc:                           # noqa: BLE001
                send_info = classify_mail_error(exc, operation="smtp")
                send_error = send_info["summary"]
        else:
            send_error = "PIGEON_FORCE_FALLBACK=1（人工演练：不真的发信）"
        info = send_info or (classify_mail_error(Exception(send_error), operation="smtp") if not force_fallback else {
            "code": "CONNECTION_REFUSED", "retryable": True, "summary": send_error,
        })
        retry_at = next_retry_at(failures=1) if info["retryable"] else ""
        # 走到这里 = 邮件没发出去 → 备用通道（本机 Cairn）。原 .eml 仍然留在 outbox 里，
        # Cairn 那边会照旧重试（它只有发送成功才记"已发过"）。**不假装成功**。
        fb = local_drop.deliver(
            cfg, title=f"📮 邮件发不出去，先送到这里｜{mail.get('subject') or '(无主题)'}",
            body=_plain_text(message) or "(正文为空)",
            kind="sendmail", ref=target.name, reason=send_error,
            error_code=info["code"], retryable=info["retryable"],
            next_retry_at=retry_at,
            account_ref=account_ref, operation="send_mail",
            receipt_ref=receipt_ref,
            delivery_state=("DELIVERY_UNKNOWN" if info["code"] == "DELIVERY_UNKNOWN" else "FAILED"),
        )
        result["fallback"] = redact_object(fb)
        result["error"] = info["summary"]
        result["failure_code"] = info["code"]
        result["retryable"] = bool(info["retryable"])
        result["next_retry_at"] = retry_at
        result["provider_ack_state"] = "unknown" if info["code"] == "DELIVERY_UNKNOWN" else "rejected"
        result["delivery_unknown"] = info["code"] == "DELIVERY_UNKNOWN"
        result["via"] = "cairn-local" if fb.get("ok") else None
        result["delivery_status"] = (
            "delivery_unknown" if info["code"] == "DELIVERY_UNKNOWN"
            else ("fallback_local" if fb.get("ok") else "failed")
        )
        result["external_confirmation"] = "unknown"
        # Never report ok=true for a local fallback: the requested external
        # delivery did not happen. The caller must decide whether to retry.
        result["ok"] = False
        write_receipt(
            outcome=result["delivery_status"], failure_code=info["code"],
            retryable=info["retryable"], next_at=result["next_retry_at"],
            provider_ack=result["provider_ack_state"], error_summary=info["summary"],
        )
    except Exception as exc:  # noqa: BLE001 - the contract carries the reason back
        info = classify_mail_error(exc, operation="smtp")
        result["error"] = info["summary"]
        result["failure_code"] = info["code"]
        result["retryable"] = bool(info["retryable"])
        result["next_retry_at"] = next_retry_at(failures=1) if info["retryable"] else ""
        result["provider_ack_state"] = "unknown"
        result["delivery_status"] = "failed"
        result["external_confirmation"] = "unknown"
        write_receipt(
            outcome="failed", failure_code=info["code"], retryable=info["retryable"],
            next_at=result["next_retry_at"], provider_ack="unknown",
            error_summary=info["summary"],
        )
    finally:
        result["duration_ms"] = int((time.perf_counter() - started) * 1000)
        result["receipt_ref"] = receipt_ref
        if receipt_store is not None:
            receipt_store.close()
    return result
