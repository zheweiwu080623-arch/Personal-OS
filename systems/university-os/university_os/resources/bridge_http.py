"""Local-only HTTP receiver for browser-originated resource captures.

The browser extension is the only client this endpoint is designed for.  It
accepts authenticated page HTML, never browser cookies or form credentials,
and binds to loopback only.
"""
from __future__ import annotations

import hmac
import json
import os
import pathlib
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .bridge import CAPTURE_KINDS, LocalBridge

DEFAULT_BRIDGE_HOST = "127.0.0.1"
DEFAULT_BRIDGE_PORT = 3212
MAX_CAPTURE_BYTES = 5 * 1024 * 1024
TOKEN_HEADER = "X-Cairn-Bridge-Token"
EXTENSION_ORIGIN_RE = re.compile(
    r"^(?:chrome-extension|extension)://[a-p]{32}$", re.IGNORECASE
)
LOOPBACK_ORIGIN_RE = re.compile(
    r"^http://(?:127\.0\.0\.1|localhost)(?::\d+)?$", re.IGNORECASE
)
PASSWORD_INPUT_RE = re.compile(r"<input\b[^>]*\btype\s*=\s*[\"']?password", re.IGNORECASE)


class BridgeHTTPError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def bridge_token_path(data_dir: pathlib.Path) -> pathlib.Path:
    return pathlib.Path(data_dir) / "resources" / "bridge-token.txt"


def ensure_bridge_token(data_dir: pathlib.Path) -> str:
    """Return the local bridge token, creating it on first use.

    The token is a local capability, not a website credential.  It is stored
    under the user's personal-data directory and never returned by /health.
    """
    path = bridge_token_path(data_dir)
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError:
        token = ""
    if len(token) >= 32:
        return token
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(36)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def capture_kind_for_url(url: str) -> str:
    parsed = urlsplit(str(url or ""))
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != "pt.sjtu.edu.cn":
        raise BridgeHTTPError(400, "只接受 https://pt.sjtu.edu.cn 下的页面")
    path = parsed.path.lower()
    if path.endswith("/usercp.php"):
        return "usercp"
    if path.endswith("/torrents.php"):
        return "torrents"
    if path.endswith("/details.php"):
        return "details"
    return "page"


def validate_capture_payload(payload: dict, *, expected_kind: str = "") -> tuple[str, str, str]:
    if not isinstance(payload, dict):
        raise BridgeHTTPError(400, "请求体必须是 JSON 对象")
    forbidden = {"cookie", "cookies", "password", "passwd", "passkey", "authorization", "auth"}
    leaked = sorted(forbidden.intersection(payload))
    if leaked:
        raise BridgeHTTPError(400, f"桥拒绝凭据字段：{', '.join(leaked)}")
    url = str(payload.get("url") or "").strip()
    html = str(payload.get("html") or "")
    kind = str(payload.get("kind") or "").strip()
    inferred = capture_kind_for_url(url)
    if kind and kind not in CAPTURE_KINDS:
        raise BridgeHTTPError(400, f"未知的 capture 类型：{kind}")
    if kind and kind != inferred:
        raise BridgeHTTPError(400, f"capture 类型与页面不符：{kind} != {inferred}")
    if expected_kind and inferred != expected_kind:
        raise BridgeHTTPError(400, f"这里需要 {expected_kind} 页面，收到 {inferred}")
    if len(html) < 40:
        raise BridgeHTTPError(400, "抓到的页面太短，可能没有登录或加载失败")
    if PASSWORD_INPUT_RE.search(html):
        raise BridgeHTTPError(401, "页面仍是登录页；请先在 Edge 完成葡萄登录")
    return url, html, inferred


def write_extension_config(extension_dir: pathlib.Path, token: str,
                           *, host: str = DEFAULT_BRIDGE_HOST,
                           port: int = DEFAULT_BRIDGE_PORT) -> pathlib.Path:
    """Write the local token/config consumed by the unpacked Edge extension."""
    base = f"http://{host}:{int(port)}"
    config = {
        "endpoint": base + "/capture",
        "healthEndpoint": base + "/health",
        "token": token,
    }
    target = pathlib.Path(extension_dir) / "config.local.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "globalThis.CAIRN_BRIDGE_CONFIG = Object.freeze("
        + json.dumps(config, ensure_ascii=False)
        + ");\n",
        encoding="utf-8",
    )
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target


class _BridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, bridge: LocalBridge, token: str):
        self.bridge = bridge
        self.bridge_token = token
        super().__init__(address, BridgeRequestHandler)


class BridgeRequestHandler(BaseHTTPRequestHandler):
    server: _BridgeHTTPServer
    server_version = "CairnBridge/1"
    sys_version = ""

    def log_message(self, fmt, *args):
        # The extension never puts the token in a URL; keep the default safe log
        # format while avoiding request bodies.
        super().log_message(fmt, *args)

    def _origin_allowed(self) -> bool:
        origin = str(self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        return bool(EXTENSION_ORIGIN_RE.match(origin) or LOOPBACK_ORIGIN_RE.match(origin))

    def _common_headers(self) -> None:
        origin = str(self.headers.get("Origin") or "").strip()
        if origin and self._origin_allowed():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers",
                         f"Content-Type, {TOKEN_HEADER}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._common_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._send_json(status, {"ok": False, "error": message})

    def _read_json(self) -> dict:
        if not self._origin_allowed():
            raise BridgeHTTPError(403, "请求来源不受信任")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise BridgeHTTPError(400, "Content-Length 无效") from exc
        if length <= 0:
            raise BridgeHTTPError(400, "请求体为空")
        if length > MAX_CAPTURE_BYTES:
            raise BridgeHTTPError(413, "页面过大，拒绝写入")
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BridgeHTTPError(400, "请求体不是有效 JSON") from exc
        return payload

    def do_OPTIONS(self):
        if not self._origin_allowed():
            self._error(403, "请求来源不受信任")
            return
        self.send_response(204)
        self._common_headers()
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path != "/health":
            self._error(404, "not found")
            return
        self._send_json(200, {
            "ok": True,
            "service": "cairn-grape-bridge",
            "captures": len(self.server.bridge.all(limit=50)),
        })

    def do_POST(self):
        if urlsplit(self.path).path != "/capture":
            self._error(404, "not found")
            return
        try:
            if not self._origin_allowed():
                raise BridgeHTTPError(403, "请求来源不受信任")
            supplied = str(self.headers.get(TOKEN_HEADER) or "")
            if not hmac.compare_digest(supplied, self.server.bridge_token):
                raise BridgeHTTPError(401, "本地桥令牌无效")
            payload = self._read_json()
            url, html, inferred = validate_capture_payload(payload)
            record = self.server.bridge.ingest(
                url=url,
                kind=inferred,
                html=html,
                captured_at=str(payload.get("capturedAt") or ""),
                session_label="edge-extension",
                note="Edge extension loopback capture",
            )
            self._send_json(201, {"ok": True, "capture": record})
        except BridgeHTTPError as exc:
            self._error(exc.status, exc.message)
        except ValueError as exc:
            self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            self._error(500, f"桥写入失败：{type(exc).__name__}: {exc}")


def create_server(bridge: LocalBridge, token: str, *, host: str = DEFAULT_BRIDGE_HOST,
                  port: int = DEFAULT_BRIDGE_PORT) -> _BridgeHTTPServer:
    return _BridgeHTTPServer((str(host), int(port)), bridge, token)


def serve_bridge(bridge: LocalBridge, *, host: str = DEFAULT_BRIDGE_HOST,
                 port: int = DEFAULT_BRIDGE_PORT, token: str | None = None,
                 extension_dir: pathlib.Path | None = None) -> int:
    data_dir = bridge.dir.parent.parent
    if token is None:
        token = ensure_bridge_token(data_dir)
    if extension_dir is not None:
        write_extension_config(extension_dir, token, host=host, port=port)
    server = create_server(bridge, token, host=host, port=port)
    print(json.dumps({
        "ok": True,
        "service": "cairn-grape-bridge",
        "listen": f"http://{host}:{port}",
        "capture_path": "/capture",
        "health_path": "/health",
        "token_file": str(bridge_token_path(data_dir)),
        "extension_config": str(pathlib.Path(extension_dir) / "config.local.js")
        if extension_dir is not None else None,
    }, ensure_ascii=False), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0
