"""Zero-dependency local web adapter for the University OS Learning slice."""
from __future__ import annotations

import argparse
import json
import pathlib
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .learning import (
    LearningConflict,
    LearningError,
    LearningNotFound,
    LearningPersistenceError,
    LearningValidationError,
    LearningWorkspace,
)

ASSET_DIR = pathlib.Path(__file__).resolve().parent / "learning_web"
MAX_BODY_BYTES = 2 * 1024 * 1024


class DuplicateJsonKey(ValueError):
    pass


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKey(f"duplicate JSON key: {key}")
        result[key] = value
    return result


class LearningHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class LearningHandler(BaseHTTPRequestHandler):
    service: LearningWorkspace
    server_version = "UniversityOSLearning/1.0"

    def log_message(self, fmt, *args):  # noqa: A003
        print(f"[learning] {self.address_string()} {fmt % args}")

    def _discard_rejected_body(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if 0 < length <= 65536:
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _trusted_local_request(self) -> bool:
        host_text = self.headers.get("Host", "")
        try:
            host = urllib.parse.urlsplit(f"//{host_text}")
        except ValueError:
            self._discard_rejected_body()
            self._error(403, "local Host header required", code="LOCAL_ONLY")
            return False
        if (
            host.hostname not in {"127.0.0.1", "localhost", "::1"}
            or host.port != self.server.server_port
        ):
            self._discard_rejected_body()
            self._error(403, "local Host header required", code="LOCAL_ONLY")
            return False
        if self.command in {"POST", "PATCH", "PUT", "DELETE"}:
            origin = self.headers.get("Origin")
            if origin:
                try:
                    parsed = urllib.parse.urlsplit(origin)
                except ValueError:
                    parsed = None
                if (
                    parsed is None
                    or parsed.scheme != "http"
                    or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                    or parsed.port != self.server.server_port
                ):
                    self._discard_rejected_body()
                    self._error(403, "same-origin request required", code="ORIGIN_REJECTED")
                    return False
        return True

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )

    def _json(self, status: int, payload) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status: int, message: str, *, code: str = "") -> None:
        self._json(status, {
            "ok": False,
            "code": code or HTTPStatus(status).phrase,
            "message": message,
        })

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise LearningValidationError("invalid Content-Length") from exc
        if length <= 0 or length > MAX_BODY_BYTES:
            raise LearningValidationError("request body is missing or too large")
        raw = self.rfile.read(length)
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise LearningValidationError("Content-Type must be application/json")
        try:
            value = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_object)
        except (UnicodeDecodeError, json.JSONDecodeError, DuplicateJsonKey) as exc:
            raise LearningValidationError(f"invalid JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise LearningValidationError("request JSON must be an object")
        return value

    def _parts(self):
        url = urllib.parse.urlsplit(self.path)
        return url, [urllib.parse.unquote(part) for part in url.path.split("/") if part]

    def _static(self, path: str) -> bool:
        allowed = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/favicon.svg": ("favicon.svg", "image/svg+xml"),
            "/styles.css": ("styles.css", "text/css; charset=utf-8"),
        }
        if path not in allowed:
            return False
        name, content_type = allowed[path]
        file_path = ASSET_DIR / name
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)
        return True

    def _dispatch_error(self, exc: Exception) -> None:
        if isinstance(exc, LearningValidationError):
            self._error(400, str(exc), code="VALIDATION_ERROR")
        elif isinstance(exc, LearningNotFound):
            self._error(404, str(exc), code="NOT_FOUND")
        elif isinstance(exc, LearningConflict):
            self._error(409, str(exc), code="CONFLICT")
        elif isinstance(exc, LearningPersistenceError):
            self._error(500, str(exc), code="PERSISTENCE_ERROR")
        elif isinstance(exc, LearningError):
            self._error(400, str(exc), code="LEARNING_ERROR")
        else:
            self._error(500, "internal Learning error", code="INTERNAL_ERROR")

    def do_GET(self):  # noqa: N802
        if not self._trusted_local_request():
            return
        url, parts = self._parts()
        try:
            if self._static(url.path):
                return
            if parts == ["api", "learning", "home"]:
                return self._json(200, {"ok": True, "data": self.service.home()})
            if parts == ["api", "learning", "health"]:
                return self._json(200, {
                    "ok": True,
                    "data": {"status": "ok", "service": "learning", "version": 1},
                })
            if parts == ["api", "learning", "events"]:
                query = urllib.parse.parse_qs(url.query)
                return self._json(200, {
                    "ok": True,
                    "data": self.service.events(
                        project_id=(query.get("project_id") or [""])[0],
                        limit=int((query.get("limit") or ["50"])[0]),
                    ),
                })
            if parts == ["api", "learning", "portfolio"]:
                from .learning_portfolio import LearningPortfolio

                portfolio = LearningPortfolio(self.service)
                portfolio.bootstrap()
                return self._json(200, {
                    "ok": True,
                    "data": portfolio.portfolio(),
                })
            if parts == ["api", "learning", "activities"]:
                from .learning_daily import LearningDailyService

                query = urllib.parse.parse_qs(url.query)
                return self._json(200, {
                    "ok": True,
                    "data": {
                        "items": LearningDailyService(self.service).list_activities(
                            limit=int((query.get("limit") or ["30"])[0])
                        )
                    },
                })
            if len(parts) == 4 and parts[:3] == ["api", "learning", "activities"]:
                from .learning_daily import LearningDailyService

                return self._json(200, {
                    "ok": True,
                    "data": LearningDailyService(self.service).get_activity(parts[3]),
                })
            if (
                len(parts) == 5
                and parts[:4] == ["api", "learning", "courses", parts[3]]
                and parts[4] == "completion-review"
            ):
                from .learning_portfolio import LearningPortfolio

                return self._json(200, {
                    "ok": True,
                    "data": LearningPortfolio(self.service).completion_review(parts[3]),
                })
            if len(parts) == 4 and parts[:3] == ["api", "learning", "projects"]:
                return self._json(200, {"ok": True, "data": self.service.get_project(parts[3])})
            if len(parts) == 4 and parts[:3] == ["api", "learning", "sessions"]:
                return self._json(200, {"ok": True, "data": self.service.get_session(parts[3])})
            if len(parts) == 4 and parts[:3] == ["api", "learning", "assessments"]:
                from .learning_daily import LearningDailyService

                row = LearningDailyService(self.service).get_activity(parts[3])
                if row.get("activity_type") != "ASSESSMENT":
                    return self._error(404, "assessment not found", code="NOT_FOUND")
                return self._json(200, {"ok": True, "data": row})
            return self._error(404, "not found", code="NOT_FOUND")
        except Exception as exc:  # noqa: BLE001
            return self._dispatch_error(exc)

    def do_POST(self):  # noqa: N802
        if not self._trusted_local_request():
            return
        _, parts = self._parts()
        try:
            body = self._body()
            if parts == ["api", "learning", "portfolio", "bootstrap"]:
                from .learning_portfolio import LearningPortfolio

                return self._json(201, {
                    "ok": True,
                    "data": LearningPortfolio(self.service).bootstrap(),
                })
            if parts == ["api", "learning", "courses"]:
                from .learning_portfolio import LearningPortfolio

                return self._json(201, {
                    "ok": True,
                    "data": LearningPortfolio(self.service).add_course(body),
                })
            if parts == ["api", "learning", "courses", "batch"]:
                from .learning_portfolio import LearningPortfolio

                return self._json(201, {
                    "ok": True,
                    "data": LearningPortfolio(self.service).batch_add_courses(
                        body.get("courses") or []
                    ),
                })
            if parts == ["api", "learning", "courses", "resources", "sync"]:
                from .learning_portfolio import LearningPortfolio

                return self._json(200, {
                    "ok": True,
                    "data": LearningPortfolio(self.service).sync_course_resources(
                        body.get("resources") or []
                    ),
                })
            if parts == ["api", "learning", "activities", "preview"]:
                from .learning_daily import LearningDailyService

                return self._json(200, {
                    "ok": True,
                    "data": LearningDailyService(self.service).preview(body),
                })
            if parts == ["api", "learning", "activities"]:
                from .learning_daily import LearningDailyService

                return self._json(201, {
                    "ok": True,
                    "data": LearningDailyService(self.service).save(body),
                })
            if (
                len(parts) == 5
                and parts[:3] == ["api", "learning", "units"]
                and parts[4] == "workflow"
            ):
                from .learning_daily import LearningDailyService

                return self._json(200, {
                    "ok": True,
                    "data": LearningDailyService(self.service).mark_unit_workflow(
                        parts[3], body.get("workflow_state", "")
                    ),
                })
            if parts == ["api", "learning", "projects"]:
                result = self.service.create_project(
                    title=body.get("title", ""),
                    objective=body.get("objective", ""),
                    motivation=body.get("motivation", ""),
                    resource_refs=body.get("resource_refs") or [],
                    status=body.get("status", "ACTIVE"),
                )
                return self._json(201, {"ok": True, "data": result})
            if len(parts) == 5 and parts[:4] == ["api", "learning", "projects", parts[3]] and parts[4] == "units":
                result = self.service.add_unit(
                    parts[3],
                    title=body.get("title", ""),
                    objective=body.get("objective", ""),
                    materials=body.get("materials") or [],
                    practice=body.get("practice", ""),
                    success_criteria=body.get("success_criteria") or [],
                    prerequisite_unit_refs=body.get("prerequisite_unit_refs") or [],
                )
                return self._json(201, {"ok": True, "data": result})
            if len(parts) == 5 and parts[:4] == ["api", "learning", "projects", parts[3]] and parts[4] == "reorder":
                result = self.service.reorder_units(parts[3], body.get("ordered_unit_ids") or [])
                return self._json(200, {"ok": True, "data": result})
            if len(parts) == 5 and parts[:4] == ["api", "learning", "units", parts[3]] and parts[4] == "session":
                result = self.service.start_session(parts[3])
                return self._json(201, {"ok": True, "data": result})
            if len(parts) == 5 and parts[:4] == ["api", "learning", "sessions", parts[3]] and parts[4] == "end":
                from .learning_daily import LearningDailyService

                result = LearningDailyService(self.service).end_session(
                    parts[3],
                    note=body.get("note", ""),
                    self_assessment=body.get("self_assessment", "READ"),
                )
                return self._json(200, {"ok": True, "data": result})
            if len(parts) == 5 and parts[:4] == ["api", "learning", "sessions", parts[3]] and parts[4] == "evidence":
                result = self.service.save_evidence(
                    parts[3],
                    answer=body.get("answer", ""),
                    notes=body.get("notes", ""),
                    self_assessment=body.get("self_assessment", "READ"),
                )
                return self._json(201, {"ok": True, "data": result})
            if parts == ["api", "learning", "assessments"]:
                from .learning_daily import LearningDailyService

                result = LearningDailyService(self.service).start_assessment(body)
                return self._json(201, {"ok": True, "data": result})
            return self._error(404, "not found", code="NOT_FOUND")
        except Exception as exc:  # noqa: BLE001
            return self._dispatch_error(exc)

    def do_PATCH(self):  # noqa: N802
        if not self._trusted_local_request():
            return
        _, parts = self._parts()
        try:
            body = self._body()
            undo_activity = (
                len(parts) == 5
                and parts[:3] == ["api", "learning", "activities"]
                and parts[4] == "undo-status"
            )
            if undo_activity:
                from .learning_daily import LearningDailyService

                return self._json(200, {
                    "ok": True,
                    "data": LearningDailyService(self.service).undo_status(parts[3]),
                })
            if len(parts) == 4 and parts[:3] == ["api", "learning", "activities"]:
                from .learning_daily import LearningDailyService

                return self._json(200, {
                    "ok": True,
                    "data": LearningDailyService(self.service).update_activity(parts[3], body),
                })
            if len(parts) == 4 and parts[:3] == ["api", "learning", "courses"]:
                from .learning_portfolio import LearningPortfolio

                return self._json(200, {
                    "ok": True,
                    "data": LearningPortfolio(self.service).update_offering(
                        parts[3], body
                    ),
                })
            if len(parts) == 4 and parts[:3] == ["api", "learning", "projects"]:
                return self._json(200, {
                    "ok": True,
                    "data": self.service.update_project(parts[3], body),
                })
            if len(parts) == 4 and parts[:3] == ["api", "learning", "units"]:
                return self._json(200, {
                    "ok": True,
                    "data": self.service.update_unit(parts[3], body),
                })
            return self._error(404, "not found", code="NOT_FOUND")
        except Exception as exc:  # noqa: BLE001
            return self._dispatch_error(exc)


def make_server(data_dir, host: str = "127.0.0.1", port: int = 0) -> LearningHTTPServer:
    service = LearningWorkspace(data_dir)
    service.initialize()
    handler = type("BoundLearningHandler", (LearningHandler,), {"service": service})
    return LearningHTTPServer((host, int(port)), handler)


def serve_learning(data_dir, *, host: str = "127.0.0.1", port: int = 8765,
                   open_browser: bool = True) -> int:
    server = make_server(data_dir, host=host, port=port)
    url = f"http://{host}:{server.server_port}/"
    print(f"Learning Workspace: {url}")
    print("Learning data: isolated local JSON store")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args(argv)
    return serve_learning(args.data_dir, port=args.port, open_browser=not args.no_open)


if __name__ == "__main__":
    raise SystemExit(main())
