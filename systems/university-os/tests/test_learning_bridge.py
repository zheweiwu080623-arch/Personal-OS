"""CLI stdin bridge used by Cairn's Learning route."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUN_PY = ROOT / "run.py"


class LearningBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-learning-bridge-")
        self.addCleanup(self.tmp.cleanup)
        self.data = pathlib.Path(self.tmp.name)

    def invoke(self, request, *, raw=None):
        payload = raw if raw is not None else json.dumps(request, ensure_ascii=False)
        return subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(RUN_PY),
                "--data-dir",
                str(self.data),
                "learning",
                "api",
                "--stdin",
            ],
            input=payload,
            text=True,
            encoding="utf-8",
            capture_output=True,
            cwd=ROOT,
            timeout=20,
            check=False,
        )

    def test_home_uses_the_real_uos_store(self):
        result = self.invoke({"action": "home", "payload": {}})
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["schema"], "uos.learning.bridge.v1")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["counts"]["projects"], 0)
        self.assertTrue((self.data / "store" / "learning_workspace.json").exists())
        self.assertTrue((self.data / "events" / "learning_workspace.jsonl").exists())

    def test_create_project_and_add_unit_use_closed_actions(self):
        created = self.invoke({
            "action": "create_project",
            "payload": {
                "title": "Cairn 中的学习项目",
                "objective": "从 Cairn 完成真实记录",
                "status": "ACTIVE",
            },
        })
        self.assertEqual(created.returncode, 0, created.stderr)
        project = json.loads(created.stdout)["data"]
        added = self.invoke({
            "action": "add_unit",
            "payload": {
                "project_id": project["id"],
                "title": "第一单元",
                "objective": "保存一次 Evidence",
            },
        })
        self.assertEqual(added.returncode, 0, added.stderr)
        unit = json.loads(added.stdout)["data"]
        self.assertEqual(unit["project_id"], project["id"])
        reopened = self.invoke({"action": "get_project", "payload": {
            "project_id": project["id"],
        }})
        self.assertEqual(reopened.returncode, 0, reopened.stderr)
        self.assertEqual(len(json.loads(reopened.stdout)["data"]["units"]), 1)

    def test_portfolio_bootstrap_and_fast_course_use_closed_actions(self):
        boot = self.invoke({
            "action": "bootstrap_learning_portfolio",
            "payload": {},
        })
        self.assertEqual(boot.returncode, 0, boot.stderr)
        boot_data = json.loads(boot.stdout)["data"]
        self.assertEqual(boot_data["projects"], 8)

        portfolio = self.invoke({
            "action": "learning_portfolio",
            "payload": {},
        })
        self.assertEqual(portfolio.returncode, 0, portfolio.stderr)
        snapshot = json.loads(portfolio.stdout)["data"]
        self.assertEqual(snapshot["counts"]["course_offerings"], 4)
        self.assertEqual(snapshot["counts"]["learning_domains"], 4)

        course = self.invoke({
            "action": "add_course_offering",
            "payload": {
                "course_code": "CS2000J",
                "name": "数据结构",
                "semester": "SP27",
                "topics": ["复杂度", "树"],
            },
        })
        self.assertEqual(course.returncode, 0, course.stderr)
        created = json.loads(course.stdout)["data"]
        self.assertTrue(created["created"])
        self.assertEqual(created["offering"]["semester"], "SP27")

    def test_quick_capture_preview_and_save_are_closed_actions(self):
        self.invoke({"action": "bootstrap_learning_portfolio", "payload": {}})
        portfolio = self.invoke({"action": "learning_portfolio", "payload": {}})
        course = json.loads(portfolio.stdout)["data"]["courses"][2]
        context = {
            "project_id": course["project"]["id"],
            "unit_id": course["project"]["current_unit"]["id"],
        }
        draft = self.invoke({
            "action": "preview_learning_activity",
            "payload": {
                "original_text": "今天学习 Attention 40 分钟，理解了 QK 点积，但是 Softmax 还有问题。",
                **context,
            },
        })
        self.assertEqual(draft.returncode, 0, draft.stderr)
        preview = json.loads(draft.stdout)["data"]
        self.assertEqual(preview["duration_minutes"], 40)
        self.assertEqual(preview["workflow_state"], "NEEDS_REVIEW")

        saved = self.invoke({
            "action": "save_learning_activity",
            "payload": {**preview, **context},
        })
        self.assertEqual(saved.returncode, 0, saved.stderr)
        activity = json.loads(saved.stdout)["data"]
        self.assertEqual(activity["original_text"], preview["original_text"])
        self.assertTrue(activity["evidence_id"])

    def test_unknown_action_and_duplicate_keys_fail_closed(self):
        unknown = self.invoke({"action": "drop_database", "payload": {}})
        self.assertEqual(unknown.returncode, 1)
        unknown_body = json.loads(unknown.stdout)
        self.assertFalse(unknown_body["ok"])
        self.assertEqual(unknown_body["code"], "VALIDATION_ERROR")

        duplicate = self.invoke(
            None,
            raw='{"action":"home","action":"get_project","payload":{}}',
        )
        self.assertEqual(duplicate.returncode, 1)
        duplicate_body = json.loads(duplicate.stdout)
        self.assertFalse(duplicate_body["ok"])
        self.assertIn("duplicate JSON key", duplicate_body["error"])

    def test_compiler_actions_persist_compiled_task_and_correction(self):
        created = self.invoke({
            "action": "create_project",
            "payload": {
                "title": "Attention 学习",
                "objective": "理解 attention 的数学结构。",
                "status": "ACTIVE",
            },
        })
        project = json.loads(created.stdout)["data"]
        compiled = self.invoke({
            "action": "compile_learning_request",
            "payload": {
                "message": "先教我 Attention，再测试我会不会。",
                "project_id": project["id"],
            },
        })
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        interaction = json.loads(compiled.stdout)["data"]
        self.assertEqual(interaction["task_spec"]["task_type"], "TEACH_THEN_ASSESS")
        self.assertEqual(interaction["original_user_message"], "先教我 Attention，再测试我会不会。")
        self.assertIn("[ORIGINAL USER MESSAGE", interaction["compiled_prompt"])

        corrected = self.invoke({
            "action": "update_learning_task",
            "payload": {
                "interaction_id": interaction["id"],
                "correction": {"task_type": "DERIVE_MATHEMATICS"},
            },
        })
        self.assertEqual(corrected.returncode, 0, corrected.stderr)
        updated = json.loads(corrected.stdout)["data"]
        self.assertEqual(updated["task_spec"]["task_type"], "DERIVE_MATHEMATICS")
        self.assertEqual(updated["original_user_message"], interaction["original_user_message"])
        self.assertEqual(len(updated["correction_history"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
