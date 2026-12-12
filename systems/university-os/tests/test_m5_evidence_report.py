"""M5 —— 晨报「昨天完成了什么」接真实证据（Evidence First）。"""
from __future__ import annotations

import datetime as dt
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from university_os import config, daily_review                # noqa: E402
from university_os.evidence.model import CONFIRMED, Evidence  # noqa: E402
from university_os.orchestrator import build_services         # noqa: E402


class FakeCairn:
    def tasks_full(self, limit=300):
        return {"ok": True, "data": {"schema": "cairn.state.tasks.v1", "count": 2, "tasks": [
            {"id": "c1", "title": "写 README", "status": "done",
             "due_at": "2026-10-13T12:00", "priority": 1},
            {"id": "c2", "title": "复习期中考", "status": "done",
             "due_at": "2026-10-13T12:00", "priority": 2},
        ]}}


class TestEvidenceBackedReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="uos-m5-", dir=str(config.scratch_dir()))
        self.addCleanup(self.tmp.cleanup)
        self.svc = build_services(pathlib.Path(self.tmp.name), with_adapters=False)
        self.now = dt.datetime(2026, 10, 14, 8, 0)

    def test_completed_task_with_matching_evidence_is_not_status_only(self):
        self.svc.cairn = FakeCairn()
        self.svc.evidence.add(Evidence(
            source="git:local", source_type="GIT", subject="写 README",
            event="commit_created", confidence=CONFIRMED,
            provenance={"token": "t1"}))
        y = daily_review.yesterday(self.svc, now=self.now)
        by_title = {r["title"]: r for r in y["completed"]}
        self.assertFalse(by_title["写 README"]["status_only"])
        self.assertEqual(by_title["写 README"]["evidence"][0]["event"], "commit_created")
        self.assertTrue(by_title["复习期中考"]["status_only"])
        self.assertEqual(y["numbers"]["完成且有证据"], 1)
        self.assertTrue(any("只凭状态" in u for u in y["unknowns"]))

    def test_no_evidence_is_reported_not_faked(self):
        self.svc.cairn = FakeCairn()
        y = daily_review.yesterday(self.svc, now=self.now)
        self.assertEqual(y["numbers"]["完成且有证据"], 0)
        self.assertTrue(all(r["status_only"] for r in y["completed"]))

    def test_brief_renders_evidence_gap_line(self):
        self.svc.cairn = FakeCairn()
        b = daily_review.brief(self.svc, now=self.now)
        self.assertIn("只凭任务状态", b["markdown"])


if __name__ == "__main__":
    unittest.main()
