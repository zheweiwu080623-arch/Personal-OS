"""HTTP contract tests for the zero-dependency Learning Workspace web surface."""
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
from university_os.learning_web import make_server  # noqa: E402


class LearningWebBase(unittest.TestCase):
    def setUp(self):
        config.scratch_dir().mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(
            prefix="uos-g1a-web-", dir=str(config.scratch_dir())
        )
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.server = None
        self.thread = None
        self.start_server()

    def start_server(self):
        self.server = make_server(self.dir, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop_server(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.thread:
            self.thread.join(3)
        self.server = None
        self.thread = None

    def tearDown(self):
        self.stop_server()

    def request(self, path, method="GET", payload=None, raw=None, extra_headers=None):
        data = raw
        headers = dict(extra_headers or {})
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if data is not None:
            headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(
            self.base + path, data=data, headers=headers, method=method
        )
        try:
            response = urllib.request.urlopen(request, timeout=5)
            body = response.read()
            return response.status, dict(response.headers), body
        except urllib.error.HTTPError as error:
            body = error.read()
            headers = dict(error.headers)
            status = error.code
            error.close()
            return status, headers, body

    def json_request(self, path, method="GET", payload=None, expected=200):
        status, headers, body = self.request(path, method=method, payload=payload)
        self.assertEqual(status, expected, body.decode("utf-8", errors="replace"))
        return json.loads(body.decode("utf-8")), headers


class TestLearningWeb(LearningWebBase):
    def test_static_assets_and_security_headers_are_real(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("Learning Workspace", body.decode("utf-8"))
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")

        status, _, script = self.request("/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"create-project", script)

    def test_health_and_empty_home_are_derived_from_store(self):
        health, _ = self.json_request("/api/learning/health")
        self.assertEqual(health["data"]["status"], "ok")
        home, _ = self.json_request("/api/learning/home")
        self.assertEqual(home["data"]["counts"]["projects"], 0)
        self.assertEqual(home["data"]["projects"], [])

    def test_complete_http_slice_and_restart_persistence(self):
        created, _ = self.json_request(
            "/api/learning/projects",
            method="POST",
            expected=201,
            payload={
                "title": "HTTP 持久化测试",
                "objective": "验证项目、单元、会话与证据。",
                "motivation": "证明这是真实功能。",
                "resource_refs": ["local fixture"],
                "status": "ACTIVE",
            },
        )
        project = created["data"]
        first, _ = self.json_request(
            f"/api/learning/projects/{project['id']}/units",
            method="POST",
            expected=201,
            payload={
                "title": "第一单元",
                "objective": "完成第一项练习。",
                "materials": ["fixture.md"],
                "practice": "写出解释。",
                "success_criteria": ["回答已记录"],
                "prerequisite_unit_refs": [],
            },
        )
        second, _ = self.json_request(
            f"/api/learning/projects/{project['id']}/units",
            method="POST",
            expected=201,
            payload={
                "title": "第二单元",
                "objective": "完成第二项练习。",
                "materials": [],
                "practice": "写出第二份解释。",
                "success_criteria": ["回答已记录"],
                "prerequisite_unit_refs": [first["data"]["id"]],
            },
        )
        blocked, _ = self.json_request(
            f"/api/learning/units/{second['data']['id']}/session",
            method="POST",
            payload={},
            expected=409,
        )
        self.assertEqual(blocked["code"], "CONFLICT")

        session, _ = self.json_request(
            f"/api/learning/units/{first['data']['id']}/session",
            method="POST",
            payload={},
            expected=201,
        )
        evidence, _ = self.json_request(
            f"/api/learning/sessions/{session['data']['id']}/evidence",
            method="POST",
            payload={
                "answer": "原始回答必须完整保留。",
                "notes": "原始笔记也必须完整保留。",
                "self_assessment": "FAMILIAR",
            },
            expected=201,
        )
        self.assertEqual(evidence["data"]["status"], "RESPONSE_RECORDED")

        self.stop_server()
        self.start_server()
        home, _ = self.json_request("/api/learning/home")
        detail, _ = self.json_request(f"/api/learning/projects/{project['id']}")
        reopened, _ = self.json_request(
            f"/api/learning/sessions/{session['data']['id']}"
        )
        self.assertEqual(home["data"]["counts"]["projects"], 1)
        self.assertEqual(home["data"]["counts"]["units"], 2)
        self.assertEqual(home["data"]["counts"]["evidence"], 1)
        self.assertEqual(detail["data"]["evidence"][0]["raw_answer"], "原始回答必须完整保留。")
        self.assertEqual(reopened["data"]["status"], "COMPLETED")

    def test_reorder_and_project_patch_are_available_over_http(self):
        project, _ = self.json_request(
            "/api/learning/projects",
            method="POST",
            expected=201,
            payload={"title": "排序", "objective": "验证排序。", "status": "ACTIVE"},
        )
        unit_ids = []
        for title in ("A", "B"):
            unit, _ = self.json_request(
                f"/api/learning/projects/{project['data']['id']}/units",
                method="POST",
                expected=201,
                payload={"title": title, "objective": f"学习 {title}"},
            )
            unit_ids.append(unit["data"]["id"])
        reordered, _ = self.json_request(
            f"/api/learning/projects/{project['data']['id']}/reorder",
            method="POST",
            payload={"ordered_unit_ids": list(reversed(unit_ids))},
        )
        self.assertEqual(reordered["data"]["ordered_unit_ids"], list(reversed(unit_ids)))
        patched, _ = self.json_request(
            f"/api/learning/projects/{project['data']['id']}",
            method="PATCH",
            payload={"status": "PAUSED", "title": "已暂停排序"},
        )
        self.assertEqual(patched["data"]["status"], "PAUSED")
        self.assertEqual(patched["data"]["title"], "已暂停排序")

    def test_duplicate_json_keys_and_non_object_bodies_are_rejected(self):
        status, _, body = self.request(
            "/api/learning/projects",
            method="POST",
            raw=b'{"title":"A","title":"B","objective":"x"}',
        )
        self.assertEqual(status, 400)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["code"], "VALIDATION_ERROR")
        self.assertIn("duplicate JSON key", payload["message"])

        status, _, body = self.request(
            "/api/learning/projects",
            method="POST",
            raw=b'["not","an","object"]',
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body.decode("utf-8"))["code"], "VALIDATION_ERROR")

    def test_internal_errors_do_not_return_local_paths_or_stack_traces(self):
        status, _, body = self.request("/api/learning/projects/does-not-exist")
        self.assertEqual(status, 404)
        payload = json.loads(body.decode("utf-8"))
        text = json.dumps(payload)
        self.assertNotIn(str(self.dir), text)
        self.assertNotIn("Traceback", text)

    def test_local_only_host_origin_and_json_content_type_guards(self):
        status, _, body = self.request(
            "/api/learning/health",
            extra_headers={"Host": f"attacker.example:{self.server.server_port}"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(body.decode("utf-8"))["code"], "LOCAL_ONLY")

        status, _, body = self.request(
            "/api/learning/projects",
            method="POST",
            payload={"title": "blocked", "objective": "blocked"},
            extra_headers={"Origin": "http://attacker.example"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(body.decode("utf-8"))["code"], "ORIGIN_REJECTED")

        status, _, body = self.request(
            "/api/learning/projects",
            method="POST",
            raw=b'{"title":"x","objective":"y"}',
            extra_headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(status, 400)
        self.assertIn("application/json", json.loads(body.decode("utf-8"))["message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
