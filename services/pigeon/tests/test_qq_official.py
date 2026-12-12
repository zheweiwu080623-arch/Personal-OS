from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pigeon import qq_official  # noqa: E402


class QQOfficialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pigeon-qq-official-")
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.patches = [
            mock.patch.object(qq_official, "STATE_PATH", root / "state" / "state.json"),
            mock.patch.object(qq_official, "STAGING_ROOT", root / "staging"),
            mock.patch.object(qq_official, "ENV_PATH", root / ".env"),
            mock.patch.object(qq_official, "CONFIG_PATH", root / "pigeon.config.json"),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        qq_official.CONFIG_PATH.write_text("{}", encoding="utf-8")

    def pair(self):
        challenge = qq_official.pair_start(60)["challenge"]
        return qq_official.pair_confirm("owner-openid", challenge)

    def event(self, path: pathlib.Path, suffix: str = "pdf"):
        return {
            "t": "C2C_MESSAGE_CREATE",
            "id": "msg-1",
            "content": "放进 TOEFL Speaking",
            "author": {"user_openid": "owner-openid"},
            "attachments": [{
                "id": f"att-{suffix}",
                "filename": f"practice.{suffix}",
                "size": path.stat().st_size,
                "local_path": str(path),
            }],
        }

    def test_pairing_is_required_and_exact_identity_is_enforced(self):
        result = qq_official.accept_event({"t": "C2C_MESSAGE_CREATE"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "PAIRING_REQUIRED")
        self.pair()
        bad = qq_official.accept_event({
            "t": "C2C_MESSAGE_CREATE",
            "id": "bad",
            "author": {"user_openid": "someone-else"},
            "attachments": [],
        })
        self.assertEqual(bad["code"], "UNAUTHORIZED_SENDER")

    def test_attachment_handoff_and_event_replay_are_idempotent(self):
        self.pair()
        source = pathlib.Path(self.tmp.name) / "practice.pdf"
        source.write_bytes(b"%PDF-1.7\nlocal test attachment\n")
        event = self.event(source)
        with mock.patch.object(qq_official, "_post_cairn", return_value={
            "ok": True,
            "cairn_ref": "cairn:learning-material:test",
            "pending_material": {"id": "lmat_test"},
        }) as post:
            first = qq_official.accept_event(event)
            second = qq_official.accept_event(event)
            self.assertTrue(first["ok"])
            self.assertFalse(first["deduplicated"])
            self.assertTrue(second["deduplicated"])
            self.assertEqual(post.call_count, 1)
            payload = post.call_args.args[0]
            self.assertEqual(payload["source"], "qq_official")
            self.assertEqual(payload["sender_ref"], "owner-openid")
            self.assertIn("content_base64", payload)

    def test_setup_writes_secret_to_env_not_json(self):
        result = qq_official.setup("app-test", "secret-test", "channel")
        self.assertTrue(result["configured"])
        env_text = qq_official.ENV_PATH.read_text(encoding="utf-8")
        config_text = qq_official.CONFIG_PATH.read_text(encoding="utf-8")
        self.assertIn("PIGEON_QQ_APP_SECRET=secret-test", env_text)
        self.assertNotIn("secret-test", config_text)
        self.assertNotIn("secret-test", json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
