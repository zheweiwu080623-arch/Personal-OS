import json
import pathlib
from contextlib import redirect_stdout
from io import StringIO
import tempfile
import unittest

from university_os.schedule_loop import intake


class IntakeLineTests(unittest.TestCase):
    def test_line_has_schema_and_stable_deterministic_id(self):
        line = intake.intake_line("Linear algebra homework due Friday", now="2026-12-13T02:00:00+00:00")
        self.assertEqual(line["schema"], "personal-os.schedule-loop.intake.v1")
        self.assertTrue(line["id"].startswith("it_"))
        self.assertEqual(line["ts"], "2026-12-13T02:00:00+00:00")
        self.assertEqual(line["source"], "cli")
        self.assertIn("Linear algebra homework", line["text"])
        again = intake.intake_line("Linear algebra homework due Friday", now="2026-12-13T02:00:00+00:00")
        self.assertEqual(again["id"], line["id"])

    def test_line_rejects_empty_text(self):
        with self.assertRaises(ValueError):
            intake.intake_line("   ")

    def test_line_truncates_oversized_text(self):
        line = intake.intake_line("x" * (intake.MAX_TEXT_CHARS + 500))
        self.assertEqual(len(line["text"]), intake.MAX_TEXT_CHARS)


class IntakeFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.tmp.name) / "intake.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_line_writes_jsonl(self):
        line = intake.intake_line("Physics quiz Monday", now="2026-12-13T02:00:00+00:00")
        intake.append_line(self.path, line)
        rows = [json.loads(r) for r in self.path.read_text(encoding="utf-8").splitlines() if r.strip()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], line["id"])

    def test_cli_appends_and_reports_ids(self):
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = intake.main(
                ["--intake", str(self.path), "--source", "test", "--text", "Read chapter 4"]
            )
        self.assertEqual(code, 0)
        rows = [json.loads(r) for r in self.path.read_text(encoding="utf-8").splitlines() if r.strip()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "test")
        report = json.loads(buffer.getvalue())
        self.assertTrue(report["ok"])
        self.assertEqual(report["ids"], [rows[0]["id"]])


if __name__ == "__main__":
    unittest.main()
