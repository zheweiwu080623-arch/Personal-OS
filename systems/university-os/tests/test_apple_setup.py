"""Apple Music 凭据这条链路：怎么存、怎么自检、缺什么怎么说。

不联网：verify / 歌单列表都用注入的假客户端。
重点盯"**令牌不外泄**"与"缺凭据时给出下一步"，而不是"能不能连上 Apple"。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import apple_music as am, cli, config           # noqa: E402
from university_os.orchestrator import build_services              # noqa: E402

DEV = "eyJhbGciOiJFUzI1NiIsInR5cCI6IkpXVCJ9.FAKE.DEV"
USER = "AeFaKeUserToken1234"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-am-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.svc = build_services(self.dir, with_adapters=False)
        self.secrets = self.dir / am.SECRET_FILE


class TestCredentialParsing(Base):
    def test_key_names_are_forgiving(self):
        self.assertEqual(am._pick({"Dev-Token": "A"}, "developer_token", "dev_token"), "A")
        self.assertEqual(am._pick({"musicUserToken": "B"}, "user_token"), "B")
        self.assertEqual(am._pick({}, "developer_token"), "")

    def test_alternative_keys_are_accepted(self):
        self.secrets.parent.mkdir(parents=True, exist_ok=True)
        self.secrets.write_text(json.dumps({"dev_token": DEV, "music_user_token": USER}),
                                encoding="utf-8")
        creds = am.load_credentials(self.dir)
        self.assertTrue(creds["ok"])
        self.assertEqual(creds["developer_token"], DEV)

    def test_env_vars_work_too(self):
        with mock.patch.dict("os.environ",
                             {"UNIVERSITY_OS_APPLE_MUSIC_DEV_TOKEN": DEV,
                              "UNIVERSITY_OS_APPLE_MUSIC_USER_TOKEN": USER}):
            self.assertTrue(am.load_credentials(self.dir)["ok"])

    def test_shape_never_carries_token_content(self):
        self.secrets.parent.mkdir(parents=True, exist_ok=True)
        self.secrets.write_text(json.dumps({"developer_token": DEV, "user_token": USER}),
                                encoding="utf-8")
        blob = json.dumps(am.credentials_shape(self.dir), ensure_ascii=False)
        self.assertNotIn(DEV, blob)
        self.assertNotIn(USER, blob)
        self.assertIn('"developer_token": true', blob)


class TestSaveCredentials(Base):
    def test_save_then_shape_is_ok_without_leaking(self):
        saved = am.save_credentials(DEV, USER, data_dir=self.dir)
        self.assertTrue(saved["ok"])
        self.assertNotIn("developer_token_len", saved)
        self.assertNotIn("user_token_len", saved)
        self.assertNotIn(DEV, json.dumps(saved, ensure_ascii=False))
        self.assertTrue(self.secrets.is_file(), "令牌要真的落进本地文件")
        self.assertTrue(am.load_credentials(self.dir)["ok"])

    def test_missing_half_is_refused(self):
        out = am.save_credentials(DEV, "", data_dir=self.dir)
        self.assertFalse(out["ok"])
        self.assertFalse(self.secrets.exists(), "没配齐就不该写出半个文件")

    def test_credential_writes_stay_inside_the_isolated_test_directory(self):
        saved = am.save_credentials(DEV, USER, data_dir=self.dir)
        self.assertTrue(saved["ok"])
        self.assertTrue(self.secrets.is_file())
        self.assertTrue(str(self.secrets).startswith(str(self.dir)))
        self.assertNotIn("path", am.credentials_shape(self.dir))

    def test_login_command_reports_verify_result(self):
        class FakeClient:
            def verify(self):
                return {"ok": True, "storefront": "us", "reason": "令牌可用；账号店面 = us"}

        # CLI 走的是 config.data_dir()：**必须把它指到临时目录**，
        # 否则会把测试用的假令牌写进真实 personal/（2026-10-13 真踩到过）
        with mock.patch.dict("os.environ", {"UNIVERSITY_OS_DATA": str(self.dir)}), \
                mock.patch.object(am, "client_for", return_value=FakeClient()):
            code = cli.main(["playlist", "login", "--dev-token", DEV,
                             "--user-token", USER, "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(self.secrets.is_file())


class TestStatus(Base):
    def test_without_credentials_it_says_the_next_step(self):
        from university_os.watchers import WatchStore
        WatchStore(self.dir).add("Example Playlist")
        res = cli._playlist_status(self.svc)
        self.assertFalse(res["credentials"]["ok"])
        self.assertIn("playlist howto", res["next"])
        self.assertEqual(res["watch"], ["Example Playlist"], "已经登记在盯那个歌单")

    def test_with_credentials_it_lists_playlists_and_finds_the_watch_target(self):
        class FakeClient:
            def verify(self):
                return {"ok": True, "storefront": "us", "reason": "ok"}

            def _call(self, method, path, params=None, body=None, user=True):
                return {"ok": True, "status": 200, "data": {"data": [
                    {"id": "p.1", "attributes": {"name": "Example Playlist"}},
                    {"id": "p.2", "attributes": {"name": "2026 音乐回忆"}}]}}

        self.secrets.parent.mkdir(parents=True, exist_ok=True)
        self.secrets.write_text(json.dumps({"developer_token": DEV, "user_token": USER}),
                                encoding="utf-8")
        with mock.patch.object(am, "client_for", return_value=FakeClient()):
            res = cli._playlist_status(self.svc)
        self.assertTrue(res["playlists"]["has_ai_bu_shi_er"])
        self.assertEqual(res["playlists"]["count"], 2)

    def test_howto_mentions_both_routes(self):
        text = cli._playlist_howto()
        self.assertIn("MusicKit.getInstance().developerToken", text)
        self.assertIn("Music-User-Token", text, "要有兜底办法")
        self.assertIn("playlist login", text)


if __name__ == "__main__":
    unittest.main()
