"""Local loopback HTTP bridge tests.

The browser extension is intentionally tested through its public contract:
small JSON requests, a strict token, an extension Origin, and HTML only.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config  # noqa: E402
from university_os.resources import LocalBridge  # noqa: E402
from university_os.resources.bridge_http import (  # noqa: E402
    TOKEN_HEADER,
    create_server,
    ensure_bridge_token,
    write_extension_config,
)

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
EXT_ORIGIN = "chrome-extension://" + "a" * 32


class TestBridgeHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-bridge-http-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.data = pathlib.Path(self.tmp.name)
        self.bridge = LocalBridge(self.data)
        self.token = ensure_bridge_token(self.data)
        self.server = create_server(self.bridge, self.token, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def _request(self, path: str, *, method: str = "GET", body: dict | None = None,
                 token: str = "", origin: str = EXT_ORIGIN):
        payload = None
        headers = {}
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers[TOKEN_HEADER] = token
        if origin:
            headers["Origin"] = origin
        req = urllib.request.Request(
            self.base + path, data=payload, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                raw = response.read().decode("utf-8")
                return response.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read().decode("utf-8")
                return exc.code, json.loads(raw) if raw else {}
            finally:
                exc.close()

    def test_health_is_loopback_only_contract(self):
        status, data = self._request("/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["service"], "cairn-grape-bridge")

    def test_capture_requires_token(self):
        html = (FIXTURES / "grape_torrents.html").read_text(encoding="utf-8")
        status, data = self._request(
            "/capture",
            method="POST",
            body={"url": "https://pt.sjtu.edu.cn/torrents.php", "html": html},
        )
        self.assertEqual(status, 401)
        self.assertFalse(data["ok"])

    def test_capture_rejects_non_extension_origin(self):
        html = (FIXTURES / "grape_torrents.html").read_text(encoding="utf-8")
        status, data = self._request(
            "/capture",
            method="POST",
            token=self.token,
            origin="https://evil.example",
            body={"url": "https://pt.sjtu.edu.cn/torrents.php", "html": html},
        )
        self.assertEqual(status, 403)
        self.assertFalse(data["ok"])

    def test_capture_accepts_authenticated_grape_page(self):
        html = (FIXTURES / "grape_torrents.html").read_text(encoding="utf-8")
        status, data = self._request(
            "/capture",
            method="POST",
            token=self.token,
            body={"url": "https://pt.sjtu.edu.cn/torrents.php", "html": html},
        )
        self.assertEqual(status, 201)
        self.assertTrue(data["ok"])
        self.assertEqual(data["capture"]["kind"], "torrents")
        self.assertEqual(len(self.bridge.all()), 1)

    def test_capture_rejects_login_page(self):
        html = "<html><body><form><input type=\"password\"></form>" + "x" * 100 + "</body></html>"
        status, data = self._request(
            "/capture",
            method="POST",
            token=self.token,
            body={"url": "https://pt.sjtu.edu.cn/usercp.php", "html": html},
        )
        self.assertEqual(status, 401)
        self.assertIn("登录", data["error"])

    def test_capture_rejects_non_grape_url(self):
        html = "<html><body>" + "x" * 100 + "</body></html>"
        status, data = self._request(
            "/capture",
            method="POST",
            token=self.token,
            body={"url": "https://example.com/torrents.php", "html": html},
        )
        self.assertEqual(status, 400)
        self.assertIn("pt.sjtu.edu.cn", data["error"])

    def test_extension_config_is_generated_without_cli_output(self):
        target = write_extension_config(
            self.data / "extension", self.token, port=self.server.server_port
        )
        text = target.read_text(encoding="utf-8")
        self.assertIn("CAIRN_BRIDGE_CONFIG", text)
        self.assertIn(self.token, text)
        self.assertIn("/capture", text)


class TestEdgeExtensionPackage(unittest.TestCase):
    def setUp(self):
        self.extension = (
            pathlib.Path(__file__).resolve().parent.parent
            / "extensions"
            / "grape-bridge"
        )

    def test_manifest_has_no_cookie_or_webrequest_access(self):
        manifest = json.loads((self.extension / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertNotIn("cookies", manifest.get("permissions", []))
        self.assertNotIn("webRequest", manifest.get("permissions", []))
        self.assertIn("https://pt.sjtu.edu.cn/*", manifest["host_permissions"])
        self.assertIn("http://127.0.0.1/*", manifest["host_permissions"])

    def test_popup_never_reads_browser_credentials(self):
        script = (self.extension / "popup.js").read_text(encoding="utf-8")
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("chrome.cookies", script)
        self.assertIn('input[type="password"]', script)


if __name__ == "__main__":
    unittest.main()
