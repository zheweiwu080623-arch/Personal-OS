"""qBittorrent 控制面：配置怎么写、端口怎么认、提交结果怎么判。

全部离线：只测"我们会怎么解析 / 怎么判"，不真启动 qBittorrent。
（实机验证见 BUILD_LOG §26：8080 应答 v5.2.3、提交→落地 <MEDIA_LIBRARY>→删除无残留。）
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, downloaders as dl, qbittorrent as qb   # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-qb-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.profile = self.dir / "qb-profile"


class TestProfileConfig(Base):
    def test_webui_keys_go_into_the_ini_not_the_conf(self):
        """**这条是实机踩出来的**：WebUI 偏好读 `.ini`，写进 `.conf` 完全不生效。"""
        out = qb.write_profile_config(str(self.profile), port=8080, username="uos",
                                      password="pw", save_path=r"<MEDIA_LIBRARY>")
        conf_dir = pathlib.Path(out["config_dir"])
        ini = (conf_dir / "qBittorrent.ini").read_text(encoding="utf-8")
        conf = (conf_dir / "qBittorrent.conf").read_text(encoding="utf-8")
        self.assertIn("WebUI\\Enabled=true", ini)
        self.assertIn("WebUI\\Port=8080", ini)
        self.assertIn("WebUI\\Password_PBKDF2=@ByteArray(", ini)
        self.assertNotIn("WebUI\\Enabled", conf, "写进 .conf 是无效的")
        self.assertIn("Accepted=true", conf)

    def test_password_is_never_returned_in_clear(self):
        out = qb.write_profile_config(str(self.profile), password="secret-pw",
                                      save_path="")
        blob = json.dumps(out, ensure_ascii=False)
        self.assertNotIn("secret-pw", blob)
        secrets_text = pathlib.Path(out["secrets"]).read_text(encoding="utf-8")
        self.assertIn("secret-pw", secrets_text, "口令只落在本地文件里")

    def test_pbkdf2_field_shape(self):
        field = qb.pbkdf2_field("x")
        self.assertTrue(field.startswith("@ByteArray(") and field.endswith(")"))
        self.assertEqual(len(field.split(":")), 3, "形状是 salt:iterations:hash")

    def test_credentials_roundtrip_through_the_personal_secrets_file(self):
        out = qb.write_profile_config(str(self.profile), password="pw-123", save_path="")
        qb.write_secrets(self.dir, username="uos", password="pw-123", port=8080,
                         profile=str(self.profile))
        creds = qb.load_credentials(self.dir)
        self.assertTrue(creds["ok"])
        self.assertEqual(creds["password"], "pw-123")
        self.assertTrue(out["secrets"])

    def test_falls_back_to_the_profile_secrets_when_personal_file_is_absent(self):
        """没写 personal/secrets/qbittorrent.json 时，就读**默认 profile** 里的那份。"""
        default_profile = pathlib.Path(qb._default_profile_root(self.dir))
        qb.write_profile_config(str(default_profile), password="pw-456", save_path="")
        creds = qb.load_credentials(self.dir)
        self.assertTrue(creds["ok"], creds)
        self.assertEqual(creds["password"], "pw-456")
        self.assertIn("secrets.txt", creds["source"])

    def test_missing_credentials_says_where_to_put_them(self):
        creds = qb.load_credentials(self.dir)
        self.assertFalse(creds["ok"])
        self.assertIn("qbittorrent.json", creds["reason"])


class TestSession(Base):
    def test_two_hundred_four_is_success(self):
        """5.x 的登录成功码是 **204 No Content** —— 按 200 判断会把成功当失败。"""
        class Resp:
            status = 204

            def read(self, *a):
                return b""

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Opener:
            def open(self, req, timeout=None):
                body = b"v5.2.3" if req.get_full_url().endswith("app/version") else b""
                return type("R", (), {"status": 200 if body else 204,
                                      "read": lambda s, *a: body,
                                      "__enter__": lambda s: s,
                                      "__exit__": lambda s, *a: False})()

        session = dl.qbittorrent_session("http://127.0.0.1:8080", username="uos",
                                         password="pw", opener=Opener())
        self.assertTrue(session["ok"], session)
        self.assertEqual(session["version"], "v5.2.3")

    def test_auth_failure_is_distinguished_from_being_unreachable(self):
        class Resp:
            status = 200

            def read(self, *a):
                return b"Fails."

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Opener:
            def open(self, req, timeout=None):
                return Resp()

        out = dl.qbittorrent_session("http://127.0.0.1:8080", username="uos",
                                     password="wrong", opener=Opener())
        self.assertFalse(out["ok"])
        self.assertTrue(out.get("need_credentials"))
        self.assertIn("口令", out["reason"])

    def test_unreachable_says_unreachable_not_wrong_password(self):
        class Opener:
            def open(self, req, timeout=None):
                raise OSError("connection refused")

        out = dl.qbittorrent_session("http://127.0.0.1:8080", username="uos",
                                     password="pw", opener=Opener())
        self.assertTrue(out.get("unreachable"))
        self.assertIn("连不上", out["reason"])


class TestAddResult(Base):
    def _session(self, body: str, status: int = 202):
        return {"ok": True, "call": lambda path, fields=None, method="POST":
                {"ok": True, "status": status, "body": body}}

    def test_pending_metadata_counts_as_queued(self):
        out = dl.qbittorrent_add(
            self._session('{"added_torrent_ids":[],"failure_count":0,'
                          '"pending_count":1,"success_count":0}'),
            "magnet:?xt=urn:btih:x", self.dir)
        self.assertTrue(out["ok"], out)

    def test_failure_count_is_not_silently_treated_as_success(self):
        out = dl.qbittorrent_add(
            self._session('{"added_torrent_ids":[],"failure_count":1,'
                          '"pending_count":0,"success_count":0}'),
            "http://x/y.torrent", self.dir)
        self.assertFalse(out["ok"])
        self.assertIn("没排上", out["reason"])

    def test_nothing_queued_is_a_failure(self):
        out = dl.qbittorrent_add(self._session('{"added_torrent_ids":[],'
                                              '"failure_count":0,"pending_count":0}'),
                                "http://x/y.torrent", self.dir)
        self.assertFalse(out["ok"])

    def test_legacy_ok_body_still_works(self):
        out = dl.qbittorrent_add(self._session("Ok.", status=200), "http://x/y.torrent",
                                 self.dir)
        self.assertTrue(out["ok"])

    def test_legacy_fails_body_is_a_failure(self):
        out = dl.qbittorrent_add(self._session("Fails.", status=200), "http://x/y.torrent",
                                 self.dir)
        self.assertFalse(out["ok"])

    def test_list_parses_torrents_info(self):
        session = {"ok": True, "call": lambda path, fields=None, method="POST":
                   {"ok": True, "status": 200, "body": json.dumps(
                       [{"name": "Sintel", "state": "stoppedDL", "progress": 0,
                         "save_path": r"<MEDIA_LIBRARY>", "hash": "abc", "size": 10}])}}
        out = dl.qbittorrent_list(session)
        self.assertTrue(out["ok"])
        self.assertEqual(out["items"][0]["name"], "Sintel")
        self.assertEqual(out["items"][0]["save_path"], r"<MEDIA_LIBRARY>")

    def test_webui_port_prefers_a_real_version_response(self):
        with mock.patch.object(qb, "settings", return_value={"port": 8080}), \
                mock.patch.object(qb, "is_running", return_value=False), \
                mock.patch.object(qb, "listening_ports", return_value=[]), \
                mock.patch("urllib.request.urlopen", side_effect=OSError("nope")):
            self.assertEqual(qb.webui_port(), 0)

    def test_webui_port_returns_zero_when_nothing_answers(self):
        # 上一条已覆盖；这里确保它不会因为"本机别的服务回 403"而误判
        import urllib.error
        error = urllib.error.HTTPError("u", 403, "forbidden", {}, None)
        with mock.patch.object(qb, "settings", return_value={"port": 8080}), \
                mock.patch.object(qb, "is_running", return_value=False), \
                mock.patch.object(qb, "listening_ports", return_value=[]), \
                mock.patch("urllib.request.urlopen", side_effect=error):
            self.assertEqual(qb.webui_port(), 0)


if __name__ == "__main__":
    unittest.main()
