from __future__ import annotations

import json
import importlib.util
import imaplib
import smtplib
import socket
import ssl
import tempfile
import unittest
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

from pigeon.adapters.smtp_mailbox import DeliveryUnknownError
from pigeon.services import mail_service
from pigeon.services.mail_reliability import (
    MailReceiptStore, classify_mail_error, next_retry_at, state_path_from_cfg,
)
from pigeon.services.redaction import LOCAL_PATH_REDACTED, redact_object, redact_text

ROOT = Path(__file__).resolve().parents[1]


def load_legacy_module():
    spec = importlib.util.spec_from_file_location("pigeon_day4_legacy", ROOT / "pigeon.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Day4PrivacyAndMailTests(unittest.TestCase):
    def test_redaction_covers_urls_headers_paths_and_nested_objects(self):
        text = redact_text(
            "Authorization: Bearer abc123 api_key=sk-test token=top-secret&ok=1 "
            "https://user:password@example.com/api?token=secret "
            "D:\\Users\\alice\\project\\mail.json /home/alice/private.txt"
        )
        self.assertNotIn("abc123", text)
        self.assertNotIn("sk-test", text)
        self.assertNotIn("password", text)
        self.assertNotIn("secret", text)
        self.assertNotIn("top-secret", text)
        self.assertNotIn("alice", text)
        self.assertIn("[LOCAL_PATH_REDACTED]", text)
        self.assertIn("ok=1", text)
        nested = redact_object({
            "password": "nope", "nested": {"path": "D:\\Users\\alice\\x"},
            "items": [{"access_token": "token-value"}],
        })
        blob = json.dumps(nested)
        self.assertNotIn("nope", blob)
        self.assertNotIn("token-value", blob)
        self.assertNotIn("alice", blob)

    def test_failure_taxonomy_is_stable_and_retryability_is_explicit(self):
        cases = [
            (smtplib.SMTPAuthenticationError(535, b"bad auth"), "AUTHENTICATION_FAILED", False),
            (PermissionError("permission denied"), "AUTHORIZATION_FAILED", False),
            (ConnectionRefusedError(111, "refused"), "CONNECTION_REFUSED", True),
            (socket.gaierror(-2, "name not known"), "DNS_FAILURE", True),
            (TimeoutError("timed out"), "NETWORK_TIMEOUT", True),
            (ssl.SSLError("certificate verify failed"), "TLS_FAILURE", True),
            (smtplib.SMTPResponseException(421, b"try later"), "PROVIDER_UNAVAILABLE", True),
            (smtplib.SMTPResponseException(429, b"slow down"), "RATE_LIMITED", True),
            (smtplib.SMTPRecipientsRefused({"bad": (550, b"bad recipient")}), "INVALID_RECIPIENT", False),
            (smtplib.SMTPResponseException(554, b"rejected"), "MESSAGE_REJECTED", False),
            (DeliveryUnknownError("dropped after DATA"), "DELIVERY_UNKNOWN", False),
            (ValueError("unknown"), "UNKNOWN", False),
        ]
        for exc, expected, retryable in cases:
            info = classify_mail_error(exc)
            self.assertEqual(info["code"], expected)
            self.assertEqual(info["retryable"], retryable)
            self.assertNotIn("password", info["summary"].lower())

    def test_retry_backoff_is_bounded(self):
        now = datetime(2026, 11, 18, tzinfo=timezone.utc)
        delays = []
        for failures in range(1, 7):
            when = datetime.fromisoformat(next_retry_at(failures=failures, now=now))
            delays.append(int((when - now).total_seconds()))
        self.assertEqual(delays[:5], [30, 60, 120, 240, 300])
        self.assertTrue(all(30 <= seconds <= 300 for seconds in delays))

    def test_transient_failure_reaches_fallback_with_retry_metadata(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(mail_service.smtp_mailbox, "send",
                                  side_effect=ConnectionRefusedError(111, "refused")) as send, \
                mock.patch.object(mail_service.local_drop, "deliver",
                                  return_value={"ok": True, "notification_id": "local"}) as deliver:
            root = Path(tmp)
            cfg = {
                "smtp": {"host": "smtp.example", "port": 465, "user": "bot@example.com",
                         "password": "do-not-print", "use_ssl": True},
                "paths": {"state": str(root / "state.sqlite3"), "outbox": str(root / "outbox")},
            }
            result = mail_service.send_mail(cfg, {
                "to": ["user@example.com"], "subject": "test", "text": "body",
                "dry_run": False,
            })
            self.assertEqual(send.call_count, 1)
            self.assertTrue(result["retryable"])
            self.assertTrue(result["next_retry_at"])
            delivered = deliver.call_args.kwargs
            self.assertEqual(delivered["error_code"], "CONNECTION_REFUSED")
            self.assertEqual(delivered["next_retry_at"], result["next_retry_at"])
            store = MailReceiptStore(state_path_from_cfg(cfg, root))
            receipts = store.latest(5)
            store.close()
            self.assertEqual(receipts[0]["failure_code"], "CONNECTION_REFUSED")
            self.assertEqual(receipts[0]["next_retry_at"], result["next_retry_at"])

    def test_ambiguous_smtp_result_is_not_retryable(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(mail_service.smtp_mailbox, "send",
                                  side_effect=DeliveryUnknownError("connection dropped after DATA")) as send, \
                mock.patch.object(mail_service.local_drop, "deliver",
                                  return_value={"ok": True, "notification_id": "local"}) as deliver:
            root = Path(tmp)
            cfg = {
                "smtp": {"host": "smtp.example", "port": 465, "user": "bot@example.com",
                         "password": "do-not-print", "use_ssl": True},
                "paths": {"state": str(root / "state.sqlite3"), "outbox": str(root / "outbox")},
            }
            request = {"to": ["user@example.com"], "subject": "test", "text": "body",
                       "dry_run": False}
            result = mail_service.send_mail(cfg, request)
            self.assertEqual(result["delivery_status"], "delivery_unknown")
            self.assertEqual(send.call_count, 1)
            self.assertEqual(result["failure_code"], "DELIVERY_UNKNOWN")
            self.assertFalse(result["retryable"])
            self.assertFalse(result["delivery_unknown"] is None)
            self.assertNotIn("do-not-print", json.dumps(result))
            self.assertTrue(list((root / "outbox").glob("*.eml")))
            store = MailReceiptStore(state_path_from_cfg(cfg, root))
            receipts = store.latest(5)
            store.close()
            self.assertEqual(len(receipts), 1)
            self.assertEqual(receipts[0]["outcome"], "delivery_unknown")
            self.assertNotIn("do-not-print", json.dumps(receipts))
            self.assertEqual(deliver.call_args.kwargs["delivery_state"], "DELIVERY_UNKNOWN")

    def test_success_receipt_uses_safe_account_alias(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(mail_service.smtp_mailbox, "send", return_value=None):
            root = Path(tmp)
            cfg = {
                "smtp": {"host": "smtp.example", "port": 465, "user": "person@example.com",
                         "password": "synthetic-secret", "use_ssl": True},
                "paths": {"state": str(root / "state.sqlite3"), "outbox": str(root / "outbox")},
            }
            result = mail_service.send_mail(cfg, {
                "to": ["user@example.com"], "subject": "test", "text": "body",
                "dry_run": False,
            })
            self.assertEqual(result["delivery_status"], "submitted")
            self.assertEqual(result["provider_ack_state"], "accepted")
            self.assertTrue(result["receipt_ref"].startswith("mailrcpt_"))
            store = MailReceiptStore(state_path_from_cfg(cfg, root))
            rows = store.latest(5)
            store.close()
            self.assertEqual(len(rows), 1)
            self.assertNotIn("person@example.com", json.dumps(rows))
            self.assertNotIn("synthetic-secret", json.dumps(rows))

    def test_imap_failure_records_receipt_and_does_not_advance_cursor(self):
        legacy = load_legacy_module()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = legacy.Store(root / "state.sqlite3")
            cfg = {
                "imap": {"host": "imap.example", "port": 993, "user": "imap@example.com",
                         "password": "synthetic-password", "mailbox": "INBOX"},
                "smtp": {"user": "imap@example.com", "host": "smtp.example"},
                "paths": {"state": str(root / "state.sqlite3"), "outbox": str(root / "outbox")},
                "allow_senders": [], "max_tasks_per_run": 1,
            }
            with mock.patch.object(legacy.MAIL_SESSION, "client",
                                   side_effect=TimeoutError("socket timeout")), \
                    mock.patch.object(legacy.MAIL_SESSION, "drop", lambda: None):
                with self.assertRaises(TimeoutError):
                    legacy.poll_once(cfg, store)
            try:
                store.conn.row_factory = __import__("sqlite3").Row
                receipt = store.conn.execute(
                    "SELECT outcome,failure_code,retryable,error_summary FROM mail_receipts ORDER BY completed_at DESC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(receipt)
                self.assertEqual(receipt["outcome"], "failed")
                self.assertEqual(receipt["failure_code"], "NETWORK_TIMEOUT")
                self.assertTrue(receipt["retryable"])
                self.assertNotIn("synthetic-password", receipt["error_summary"])
                self.assertEqual(store.get_kv("last_uid"), None)
            finally:
                store.conn.close()

    def test_partial_imap_fetch_fails_closed_and_keeps_cursor(self):
        legacy = load_legacy_module()

        class PartialClient:
            def uid(self, *_args):
                return "NO", []

            def logout(self):
                return None

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = legacy.Store(root / "state.sqlite3")
            store.set_kv("last_uid", "41")
            cfg = {
                "imap": {"host": "imap.example", "port": 993, "user": "imap@example.com",
                         "password": "synthetic-password", "mailbox": "INBOX"},
                "smtp": {"user": "imap@example.com", "host": "smtp.example"},
                "paths": {"state": str(root / "state.sqlite3"), "outbox": str(root / "outbox")},
                "allow_senders": [], "max_tasks_per_run": 1,
            }
            try:
                with mock.patch.object(legacy.MAIL_SESSION, "client", return_value=PartialClient()), \
                        mock.patch.object(legacy.MAIL_SESSION, "drop", lambda: None), \
                        mock.patch.object(legacy, "imap_recent_uids", return_value=([42], 42)):
                    with self.assertRaises(imaplib.IMAP4.abort):
                        legacy.poll_once(cfg, store)
                self.assertEqual(store.get_kv("last_uid"), "41")
                self.assertEqual(store.get_kv("imap_last_failure_code"), "PROVIDER_UNAVAILABLE")
                receipt = store.conn.execute(
                    "SELECT outcome,failure_code FROM mail_receipts ORDER BY completed_at DESC LIMIT 1"
                ).fetchone()
                self.assertIsNotNone(receipt)
                self.assertEqual(tuple(receipt), ("failed", "PROVIDER_UNAVAILABLE"))
            finally:
                store.conn.close()

    def test_imap_success_resets_retry_state(self):
        legacy = load_legacy_module()

        class EmptyClient:
            def logout(self):
                return None

        with tempfile.TemporaryDirectory() as tmp:
            store = legacy.Store(Path(tmp) / "state.sqlite3")
            cfg = {
                "imap": {"host": "imap.example", "port": 993, "user": "imap@example.com",
                         "password": "synthetic-password", "mailbox": "INBOX"},
                "smtp": {"user": "imap@example.com", "host": "smtp.example"},
                "paths": {"state": str(Path(tmp) / "state.sqlite3"), "outbox": str(Path(tmp) / "outbox")},
                "allow_senders": [], "max_tasks_per_run": 1,
            }
            store.set_kv("imap_consecutive_failures", "2")
            store.set_kv("imap_retry_state", "SCHEDULED")
            store.set_kv("imap_next_retry_at", "")
            try:
                with mock.patch.object(legacy.MAIL_SESSION, "client", return_value=EmptyClient()), \
                        mock.patch.object(legacy.MAIL_SESSION, "drop", lambda: None), \
                        mock.patch.object(legacy, "imap_recent_uids", return_value=([], 0)):
                    legacy.poll_once(cfg, store)
                self.assertEqual(store.get_kv("imap_consecutive_failures"), "0")
                self.assertEqual(store.get_kv("imap_retry_state"), "")
                self.assertEqual(store.get_kv("imap_next_retry_at"), "")
            finally:
                store.conn.close()

    def test_outbox_retry_never_resends_delivery_unknown(self):
        legacy = load_legacy_module()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outbox = root / "outbox"
            outbox.mkdir()
            path = outbox / "reply-20261118-test.eml"
            message = EmailMessage()
            message["To"] = "user@example.com"
            message["Subject"] = "ambiguous result"
            message.set_content("body")
            path.write_bytes(message.as_bytes())

            store = legacy.Store(root / "state.sqlite3")
            store.add_message("msg-unknown", "1", "user@example.com", "ambiguous result", "")
            store.set_delivery("msg-unknown", "delivery_unknown", outbox=path)
            cfg = {
                "smtp": {"host": "smtp.example", "port": 465, "user": "bot@example.com",
                         "password": "do-not-print", "use_ssl": True},
                "paths": {"state": str(root / "state.sqlite3"), "outbox": str(outbox)},
            }
            try:
                with mock.patch.object(legacy, "smtp_send",
                                       side_effect=AssertionError("blind resend attempted")):
                    sent = legacy.retry_outbox(cfg, store, force=True)
                self.assertEqual(sent, 0)
                self.assertTrue(path.exists())
                row = store.conn.execute(
                    "SELECT delivery_status FROM messages WHERE msgid = 'msg-unknown'"
                ).fetchone()
                self.assertEqual(row["delivery_status"], "delivery_unknown")
            finally:
                store.conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
