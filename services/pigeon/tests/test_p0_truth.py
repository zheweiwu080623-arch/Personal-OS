from __future__ import annotations

import datetime as dt
import io
import importlib.util
import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pigeon.services import mail_service
from pigeon.services.status_service import (
    build_app_status,
    read_mail_health,
    record_mail_probe,
)
from pigeon.__main__ import doctor_checks


def load_legacy_module():
    spec = importlib.util.spec_from_file_location("pigeon_main_p0", ROOT / "pigeon.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class P0ExecutionTruthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.main = load_legacy_module()
        self._stores = []

    def tearDown(self):
        for store in self._stores:
            store.conn.close()
        self.tmp.cleanup()

    def _status_cfg(self, state: Path, *, health: dict | None = None) -> dict:
        (self.root / "outbox").mkdir(exist_ok=True)
        (self.root / "pigeon.pid").write_text(
            json.dumps({"pid": 999999, "started_at": "2026-11-03T01:00:00"}),
            encoding="utf-8")
        (self.root / "pigeon.heartbeat").write_text(
            dt.datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
        cfg = {
            "imap": {"host": "imap.example", "port": 993, "user": "u", "password": "p"},
            "smtp": {"host": "smtp.example", "port": 465, "user": "u", "password": "p"},
            "paths": {"state": str(state), "outbox": str(self.root / "outbox")},
            "jobs": [],
        }
        if health is not None:
            cfg["health"] = health
        return cfg

    def _retry_cfg(self) -> dict:
        return {
            "smtp": {"host": "smtp.example", "port": 465, "user": "bot@example.com",
                     "password": "not-used", "use_ssl": True},
            "paths": {"outbox": str(self.root / "outbox")},
            "outbox_retry_sec": 60,
        }

    def _queue_failed_reply(self, store, msgid="m1", subject="Re: hello"):
        outbox = self.root / "outbox"
        outbox.mkdir(exist_ok=True)
        path = outbox / f"reply-20261104-120000-{msgid}.eml"
        path.write_text(
            "From: bot@example.com\nTo: user@example.com\n"
            f"Subject: {subject}\nX-Pigeon: test\n\nbody\n",
            encoding="utf-8")
        store.add_message(msgid, "1", "user@example.com", subject, "hello")
        store.set_delivery(msgid, "failed", "initial SMTP failure",
                           outbox=path, external_confirmation="unknown")
        return path

    def test_thread_conflict_fallback_does_not_raise_nameerror(self):
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        store.add_message("m1", "1", "user@example.com", "hello", "run")
        task = store.pending(1)[0]
        cfg = {
            "agent": {"keep_session": True, "sync_thread": "sync-thread",
                      "timeout_sec": 1},
            "smtp": {"user": "bot@example.com"},
            "paths": {"outbox": str(self.root / "outbox")},
        }
        calls = []

        def fake_run_agent(_cfg, _prompt, thread_id, **kwargs):
            calls.append((thread_id, kwargs))
            if len(calls) == 1:
                return "thread-store conflict: already has an active writer", thread_id, 1, None
            return "fallback ok", "new-thread", 0, None

        with mock.patch.object(self.main, "route_of", return_value=({}, "hello")), \
                mock.patch.object(self.main, "budget_state",
                                  return_value={"blocked": False, "today": 0, "week": 0,
                                                "daily_limit": 0, "weekly_limit": 0}), \
                mock.patch.object(self.main, "run_agent", side_effect=fake_run_agent), \
                mock.patch.object(self.main, "build_reply",
                                  return_value=("Re: hello", "ok")):
            result = self.main.process_task(cfg, store, task)

        self.assertEqual(result["execution_status"], "done")
        self.assertEqual(result["status"], "execution_done")
        self.assertEqual(result["thread_id"], "new-thread")
        self.assertEqual(calls[1][0], None)
        self.assertTrue(calls[1][1]["ignore_sync"])

    def test_send_mail_fallback_is_not_reported_as_external_success(self):
        cfg = {
            "smtp": {"host": "smtp.example", "port": 465, "user": "bot@example.com",
                     "password": "not-used", "use_ssl": True},
            "paths": {"outbox": str(self.root / "outbox")},
            "fallback": {"enabled": True},
        }
        request = {"schema": "pigeon-mail.v1", "to": ["user@example.com"],
                   "subject": "test", "text": "body"}
        with mock.patch.dict("os.environ", {"PIGEON_FORCE_FALLBACK": "1"}), \
                mock.patch.object(mail_service.local_drop, "deliver",
                                  return_value={"ok": True, "notification_id": "local-1"}):
            result = mail_service.send_mail(cfg, request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["delivery_status"], "fallback_local")
        self.assertEqual(result["external_confirmation"], "unknown")
        self.assertTrue(result["error"])

    def test_app_status_does_not_claim_mail_health_from_configuration_alone(self):
        outbox = self.root / "outbox"
        outbox.mkdir()
        (outbox / "pending.eml").write_text("x", encoding="utf-8")
        (outbox / "sent.eml.sent").write_text("x", encoding="utf-8")
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        store.add_message("m1", "1", "user@example.com", "hello", "run")
        store.set_delivery("m1", "submitted", "SMTP accepted")
        (self.root / "pigeon.pid").write_text(
            json.dumps({"pid": 999999, "started_at": "2026-11-03T01:00:00"}),
            encoding="utf-8")
        (self.root / "pigeon.heartbeat").write_text(
            dt.datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
        cfg = self._status_cfg(state, health={"mail_probe_state": "ok"})
        status = build_app_status(cfg, self.root)
        mail = next(x for x in status["sections"] if x["id"] == "mail")
        self.assertEqual(mail["state"], "warn")
        self.assertIn("尚无持久化探测", mail["detail"])
        self.assertEqual(status["metrics"]["mail_health"]["result"], "unknown")
        self.assertEqual(status["metrics"]["mail_health"]["freshness"], "unknown")
        self.assertEqual(status["metrics"]["last_delivery_status"], "submitted")
        self.assertEqual(status["metrics"]["pending_outbox"], 1)

    def test_app_status_aggregates_mail_error_and_uses_persisted_probe(self):
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        cfg = self._status_cfg(state)
        now = dt.datetime.now().astimezone()
        record_mail_probe(
            cfg, self.root, ok=False, error_category="smtp:auth",
            source="doctor", now=now)
        with mock.patch("pigeon.services.status_service.process_alive",
                        return_value=True):
            status = build_app_status(cfg, self.root, now=now)
        sections = {section["id"]: section for section in status["sections"]}
        self.assertEqual(sections["core"]["state"], "ok")
        self.assertEqual(sections["mail"]["state"], "error")
        self.assertEqual(status["state"], "error")
        health = status["metrics"]["mail_health"]
        self.assertEqual(health["result"], "error")
        self.assertEqual(health["error_category"], "smtp:auth")
        self.assertEqual(health["source"], "doctor")
        self.assertTrue(health["timestamp"])
        self.assertIn("last_success_at", health)

    def test_app_status_stale_probe_is_unknown_without_network_access(self):
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        cfg = self._status_cfg(state)
        now = dt.datetime.now().astimezone()
        record_mail_probe(cfg, self.root, ok=True, source="doctor",
                          now=now - dt.timedelta(hours=1))
        with mock.patch("pigeon.services.status_service.process_alive",
                        return_value=True), \
                mock.patch("socket.create_connection",
                           side_effect=AssertionError("app-status attempted network access")):
            status = build_app_status(cfg, self.root, now=now)
        mail = next(x for x in status["sections"] if x["id"] == "mail")
        health = status["metrics"]["mail_health"]
        self.assertEqual(mail["state"], "warn")
        self.assertEqual(health["result"], "unknown")
        self.assertEqual(health["last_result"], "ok")
        self.assertEqual(health["freshness"], "stale")
        self.assertTrue(health["last_success_at"])
        self.assertEqual(status["state"], "warn")

    def test_doctor_persists_real_mail_probe_for_status_reads(self):
        cfg = {
            "workdir": str(self.root / "workdir"),
            "agent": {"new_args": ["codex"], "command": ""},
            "allow_senders": ["user@example.com"],
            "routes": [],
            "notify": {"lines": []},
            "fallback": {"enabled": True, "url": "http://127.0.0.1:3210/api/local-drop"},
            "imap": {"host": "imap.example", "port": 993, "user": "u", "password": "fake"},
            "smtp": {"host": "smtp.example", "port": 465, "user": "u",
                     "password": "fake", "use_ssl": True},
            "paths": {"state": str(self.root / "state.sqlite3")},
        }

        class FakeMailServer:
            def login(self, *_args):
                return None

            def logout(self):
                return None

            def quit(self):
                return None

        with mock.patch("pigeon.__main__.resolve_agent_command",
                        return_value="/fake/codex"), \
                mock.patch("pigeon.__main__.codex_home",
                           return_value=self.root / "missing-codex-home"), \
                mock.patch("imaplib.IMAP4_SSL", return_value=FakeMailServer()), \
                mock.patch("smtplib.SMTP_SSL", return_value=FakeMailServer()), \
                mock.patch("pigeon.adapters.local_drop.probe",
                           return_value={"ok": True, "url": "fake"}):
            doctor_checks(cfg, self.root / "pigeon.config.json", self.root)
        health = read_mail_health(cfg, self.root)
        self.assertEqual(health["result"], "ok")
        self.assertEqual(health["freshness"], "fresh")
        self.assertEqual(health["source"], "doctor")
        self.assertTrue(health["timestamp"])
        self.assertEqual(health["last_success_at"], health["timestamp"])

    def test_retry_outbox_success_updates_matching_delivery(self):
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        path = self._queue_failed_reply(store)
        calls = []
        with mock.patch.object(self.main, "smtp_send",
                               side_effect=lambda *args: calls.append(args) or "<sent>"):
            sent = self.main.retry_outbox(self._retry_cfg(), store, force=True)
        row = store.conn.execute(
            "SELECT delivery_status, external_confirmation FROM messages WHERE msgid='m1'"
        ).fetchone()
        self.assertEqual(sent, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(row["delivery_status"], "submitted")
        self.assertEqual(row["external_confirmation"], "unknown")
        self.assertFalse(path.exists())
        self.assertTrue(path.with_name(path.name + ".sent").exists())

    def test_retry_outbox_failure_persists_failed_and_keeps_file(self):
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        path = self._queue_failed_reply(store)
        with mock.patch.object(self.main, "smtp_send",
                               side_effect=RuntimeError("535 authentication failed")):
            sent = self.main.retry_outbox(self._retry_cfg(), store, force=True)
        row = store.conn.execute(
            "SELECT delivery_status, external_confirmation, delivery_detail "
            "FROM messages WHERE msgid='m1'"
        ).fetchone()
        self.assertEqual(sent, 0)
        self.assertEqual(row["delivery_status"], "failed")
        self.assertEqual(row["external_confirmation"], "unknown")
        self.assertIn("Outbox retry failed", row["delivery_detail"])
        self.assertTrue(path.exists())

    def test_retry_outbox_duplicate_and_successful_replay_are_idempotent(self):
        state = self.root / "state.sqlite3"
        store = self.main.Store(state)
        self._stores.append(store)
        path = self._queue_failed_reply(store)
        calls = []
        with mock.patch.object(self.main, "smtp_send",
                               side_effect=lambda *args: calls.append(args) or "<sent>"):
            first = self.main.retry_outbox(self._retry_cfg(), store, force=True)
            duplicate = self.main.retry_outbox(self._retry_cfg(), store, force=True)
        self.assertEqual((first, duplicate), (1, 0))
        self.assertEqual(len(calls), 1)

        store.add_message("m2", "2", "user@example.com", "Re: replayed", "hello")
        store.set_delivery("m2", "submitted", "SMTP accepted",
                           outbox=path, external_confirmation="unknown")
        replay = self.root / "outbox" / "reply-20261104-120001-replay.eml"
        replay.write_text(
            "From: bot@example.com\nTo: user@example.com\n"
            "Subject: Re: replayed\nX-Pigeon: test\n\nbody\n",
            encoding="utf-8")
        with mock.patch.object(self.main, "smtp_send",
                               side_effect=lambda *args: calls.append(args) or "<sent>"):
            replayed = self.main.retry_outbox(self._retry_cfg(), store, force=True)
        self.assertEqual(replayed, 0)
        self.assertEqual(len(calls), 1)
        row = store.conn.execute(
            "SELECT delivery_status, external_confirmation FROM messages WHERE msgid='m2'"
        ).fetchone()
        self.assertEqual(row["delivery_status"], "submitted")
        self.assertEqual(row["external_confirmation"], "unknown")

    def test_selftest_total_matches_reported_checks(self):
        output = io.StringIO()
        with redirect_stdout(output):
            result = self.main.selftest()
        text = output.getvalue()
        count_match = re.search(r"自检通过 ✓（(\d+) 项检查）", text)
        self.assertEqual(result, 0)
        self.assertIsNotNone(count_match, text)
        reported = sum(1 for line in text.splitlines() if "：OK" in line)
        self.assertEqual(int(count_match.group(1)), reported)


if __name__ == "__main__":
    unittest.main()
