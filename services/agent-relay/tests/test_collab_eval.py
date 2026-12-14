import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "eval-collab-framework.py"
FIXTURES = REPO_ROOT / "scripts" / "eval-fixtures" / "collab-today-and-research.json"


class CollabEvalTests(unittest.TestCase):
    def test_fixture_covers_today_and_research(self):
        fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
        self.assertEqual(
            fixtures["schema"], "personal-os.collab-framework.eval-fixtures.v1"
        )
        self.assertGreaterEqual(len(fixtures["today"]), 4)
        self.assertGreaterEqual(len(fixtures["research"]), 2)
        kinds = {item["kind"] for item in fixtures["today"] + fixtures["research"]}
        self.assertIn("ddl-conflict-hold", kinds)
        self.assertIn("human-locked-preserved", kinds)
        self.assertIn("normal-research", kinds)

    def test_offline_eval_reports_full_pass_and_sanitized_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(SCRIPT), "--mode", "offline", "--out", tmp],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=180,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
            metrics = json.loads((Path(tmp) / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(metrics["mode"], "offline")
            self.assertTrue(metrics["sanitized"])
            summary = metrics["summary"]
            self.assertEqual(summary["scenarios_passed"], summary["scenarios_total"])
            self.assertEqual(summary["checks_passed"], summary["checks_total"])
            self.assertEqual(
                summary["conflicts_intercepted"], summary["conflict_scenarios"]
            )
            self.assertGreaterEqual(summary["conflict_scenarios"], 2)
            report = (Path(tmp) / "report.md").read_text(encoding="utf-8")
            self.assertIn("Multi-Agent", report)
            self.assertIn("Today", report)
            self.assertIn("Research", report)
            self.assertNotIn(str(REPO_ROOT), report)
            self.assertNotIn(str(REPO_ROOT), json.dumps(metrics, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
