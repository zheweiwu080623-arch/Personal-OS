from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests import support


class PrivacyBoundaryTests(unittest.TestCase):
    def test_dual_process_boundary_and_raw_source_removal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "owner-source"
            projected_root = temp / "consumer-visible"
            source_file = support.copy_canonical_source(source_root)
            project = support.run_projector(
                source_root=source_root,
                projected_dir=projected_root,
                cursor_path=temp / "owner-evidence" / "source_cursor.json",
                manifest_path=temp / "owner-evidence" / "projection_manifest.json",
                evidence_dir=temp / "owner-evidence",
            )
            self.assertEqual(project.returncode, 0, project.stderr)
            source_file.unlink()
            audit_log = temp / "consumer-output" / "open-audit.jsonl"
            consume = support.run_recorder(
                projected_root=projected_root,
                output_dir=temp / "consumer-output",
                audit_log=audit_log,
            )
            self.assertEqual(consume.returncode, 0, consume.stderr)
            process_summary = json.loads(consume.stdout)
            self.assertTrue(process_summary["projection_contract_validated"])
            audit_text = audit_log.read_text(encoding="utf-8")
            self.assertNotIn(str(source_root), audit_text)
            self.assertIn("observation_runs.projected.jsonl", audit_text)

    def test_canaries_do_not_cross_any_consumer_or_output_boundary(self) -> None:
        canaries = support.load_canary_values()
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            project = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "owner-evidence",
            )
            self.assertEqual(project.returncode, 0, project.stderr)
            consume = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
                audit_log=temp / "recorder" / "open-audit.jsonl",
            )
            self.assertEqual(consume.returncode, 0, consume.stderr)
            self.assertEqual(
                support.scan_for_values(temp / "projected", canaries), []
            )
            self.assertEqual(
                support.scan_for_values(temp / "recorder", canaries), []
            )
            self.assertEqual(
                support.scan_for_values(temp / "state", canaries), []
            )
            self.assertEqual(
                support.scan_for_values(temp / "owner-evidence", canaries), []
            )

    def test_projected_stream_contains_no_nested_private_objects(self) -> None:
        canaries = support.load_canary_values()
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            result = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            text = (
                temp / "projected" / "observation_runs.projected.jsonl"
            ).read_text(encoding="utf-8")
            for canary in canaries:
                self.assertNotIn(canary, text)
            self.assertNotIn("source_results", text)
            self.assertNotIn('"summary"', text)
            self.assertNotIn('"errors"', text)

    def test_process_separation_is_not_described_as_os_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            result = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            limitations = " ".join(manifest["known_limitations"])
            self.assertIn("not OS-level security isolation", limitations)

    def test_owner_manifest_and_cursor_are_outside_projected_tree(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            result = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "owner-evidence" / "source_cursor.json",
                manifest_path=temp
                / "owner-evidence"
                / "projection_manifest.json",
                evidence_dir=temp / "owner-evidence",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            projected_text = "\n".join(
                path.read_text(encoding="utf-8")
                for path in (temp / "projected").rglob("*")
                if path.is_file()
            )
            self.assertNotIn('"source_locator"', projected_text)
            self.assertNotIn('"source_file_sha256"', projected_text)
            descriptor = support.read_json(
                temp / "projected" / "projected_stream.descriptor.json"
            )
            self.assertNotIn("source_locator", descriptor)
            self.assertNotIn("source_file_sha256", descriptor)
            self.assertTrue(
                (temp / "owner-evidence" / "projection_manifest.json").is_file()
            )


if __name__ == "__main__":
    unittest.main()
