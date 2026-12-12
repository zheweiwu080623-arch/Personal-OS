from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests import support


class StreamIntegrityTests(unittest.TestCase):
    def test_fixed_input_projection_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            for run_name in ("run1", "run2"):
                result = support.run_projector(
                    source_root=source_root,
                    projected_dir=temp / run_name / "projected",
                    cursor_path=temp / run_name / "evidence" / "source_cursor.json",
                    manifest_path=temp
                    / run_name
                    / "evidence"
                    / "projection_manifest.json",
                    evidence_dir=temp / run_name / "evidence",
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            stream1 = (
                temp / "run1" / "projected" / "observation_runs.projected.jsonl"
            ).read_bytes()
            stream2 = (
                temp / "run2" / "projected" / "observation_runs.projected.jsonl"
            ).read_bytes()
            self.assertEqual(stream1, stream2)
            manifest1 = support.read_json(
                temp / "run1" / "evidence" / "projection_manifest.json"
            )
            manifest2 = support.read_json(
                temp / "run2" / "evidence" / "projection_manifest.json"
            )
            self.assertEqual(manifest1, manifest2)

    def test_duplicate_and_new_revision_are_distinct(self) -> None:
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
            self.assertEqual(manifest["records_appended_this_run"], 5)
            self.assertEqual(manifest["duplicates_skipped_this_run"], 1)
            events = support.read_jsonl(
                temp / "projected" / "observation_runs.projected.jsonl"
            )
            revisions = [
                event["source_revision"]
                for event in events
                if event["source_record_id"] == "synthetic-run-001-finish"
            ]
            self.assertEqual(revisions, ["rev-1", "rev-2"])

    def test_projected_tail_crash_recovery_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            first = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            stream_path = (
                temp / "projected" / "observation_runs.projected.jsonl"
            )
            before = stream_path.read_bytes()
            with stream_path.open("ab") as handle:
                handle.write(b'{"incomplete":')
            cursor_path = temp / "evidence" / "source_cursor.json"
            cursor_value = support.read_json(cursor_path)
            cursor_value["streams"]["observation_runs.jsonl"]["last_byte_offset"] = 0
            cursor_value["streams"]["observation_runs.jsonl"]["last_consumed_line_number"] = 0
            cursor_value["streams"]["observation_runs.jsonl"]["last_record_anchor"] = None
            cursor_value["streams"]["observation_runs.jsonl"]["boundary_kind"] = "EMPTY"
            cursor_value["streams"]["observation_runs.jsonl"]["consumed_prefix_sha256"] = support.sha256_bytes(b"")
            support.write_json(cursor_path, cursor_value)
            second = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=cursor_path,
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(stream_path.read_bytes(), before)
            recovery_log = support.read_jsonl(
                temp / "evidence" / "owner-projection-recovery.jsonl"
            )
            self.assertEqual(len(recovery_log), 1)
            self.assertGreater(recovery_log[0]["discarded_incomplete_bytes"], 0)

    def test_source_anchor_edit_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            source_file = support.copy_canonical_source(source_root)
            first = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            lines = source_file.read_text(encoding="utf-8").splitlines()
            lines[1] = lines[1].replace('"items_seen":12', '"items_seen":99')
            source_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            second = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(second.returncode, 2, second.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            self.assertIn(
                manifest["failure"]["code"],
                {
                    "CURSOR_PREFIX_HASH_MISMATCH",
                    "CURSOR_ANCHOR_HASH_MISMATCH",
                    "CURSOR_ANCHOR_MOVED",
                },
            )

    def test_projection_and_cursor_hashes_are_present(self) -> None:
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
            for field in (
                "source_file_sha256",
                "projected_stream_sha256",
                "projection_cursor_sha256",
                "schema_sha256",
                "allowlist_sha256",
            ):
                self.assertRegex(manifest[field], r"^[0-9a-f]{64}$")
            self.assertEqual(
                manifest["projection_cursor_base"], "manifest_directory"
            )
            self.assertEqual(
                manifest["projection_cursor_path"], "source_cursor.json"
            )

    def test_blank_only_source_uses_explicit_empty_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            source_file = support.create_source(source_root, [])
            source_file.write_text("\n\n", encoding="utf-8")
            first = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            cursor = support.read_json(temp / "evidence" / "source_cursor.json")
            state = cursor["streams"]["observation_runs.jsonl"]
            self.assertEqual(state["boundary_kind"], "EMPTY")
            self.assertEqual(state["last_consumed_line_number"], 2)
            lines = support.read_jsonl(support.CANONICAL_SOURCE)
            with source_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(lines[1], sort_keys=True) + "\n")
            second = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            events = support.read_jsonl(
                temp / "projected" / "observation_runs.projected.jsonl"
            )
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["source_physical_line_number"], 3)


if __name__ == "__main__":
    unittest.main()
