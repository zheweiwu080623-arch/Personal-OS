from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests import support


class ProjectionTests(unittest.TestCase):
    def test_allowlist_and_nested_private_fields(self) -> None:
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
            events = support.read_jsonl(
                temp / "projected" / "observation_runs.projected.jsonl"
            )
            self.assertEqual(len(events), 5)
            allowed = set(support.read_json(support.ALLOWLIST)["allowed_fields"])
            for event in events:
                self.assertEqual(set(event["metadata"]), allowed)
                self.assertNotIn("source_results", event)
                self.assertNotIn("summary", event)
                self.assertNotIn("errors", event)
                self.assertNotIn("payload", event)
                self.assertTrue(event["quality_flags"])

    def test_unknown_fields_are_default_denied(self) -> None:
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
            events = support.read_jsonl(
                temp / "projected" / "observation_runs.projected.jsonl"
            )
            changed = next(
                event
                for event in events
                if event["source_revision"] == "rev-2"
            )
            self.assertIn(
                "UNRECOGNIZED_FIELDS_EXCLUDED", changed["quality_flags"]
            )
            self.assertNotIn("unreviewed_extension", changed["metadata"])

    def test_type_error_stops_before_record_output(self) -> None:
        record = {
            "schema": "uos.observe_run.v1",
            "kind": "finish",
            "run_id": "obsrun_type_error",
            "record_id": "record-type-error",
            "source_revision": "rev-1",
            "source_id": "synthetic-calendar",
            "source_ids": ["synthetic-calendar"],
            "trigger_type": "test",
            "started_at": "2026-11-15T00:00:00Z",
            "finished_at": "2026-11-15T00:00:01Z",
            "status": "SUCCESS",
            "ok": True,
            "items_seen": "not-an-integer",
            "items_changed": 0,
            "items_deduplicated": 0,
            "candidates_created": 0,
            "actions_proposed": 0,
            "actions_executed": 0,
            "actions_requiring_approval": 0,
            "last_success_at": "2026-11-15T00:00:01Z",
            "next_run_at": "2026-11-15T00:15:00Z",
        }
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.create_source(source_root, [record])
            result = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            self.assertEqual(manifest["failure"]["code"], "INVALID_COUNT")
            self.assertEqual(manifest["projected_event_count"], 0)

    def test_controlled_enum_validation(self) -> None:
        record = {
            "schema": "uos.observe_run.v1",
            "kind": "finish",
            "run_id": "obsrun_enum_error",
            "trigger_type": "uncontrolled_trigger",
            "source_id": "synthetic-calendar",
            "source_ids": ["synthetic-calendar"],
            "started_at": "2026-11-15T00:00:00Z",
            "finished_at": "2026-11-15T00:00:01Z",
            "status": "SUCCESS",
            "ok": True,
        }
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.create_source(source_root, [record])
            result = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            self.assertEqual(manifest["failure"]["code"], "INVALID_ENUM")

    def test_timestamp_normalization_preserves_raw_and_offset(self) -> None:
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
            events = support.read_jsonl(
                temp / "projected" / "observation_runs.projected.jsonl"
            )
            finish = next(
                event for event in events if event["metadata"]["kind"] == "finish"
            )
            started = finish["metadata"]["started_at"]
            self.assertEqual(started["utc"], "2026-11-15T00:00:00.000000+00:00")
            self.assertEqual(started["raw"], "2026-11-15T08:00:00+08:00")
            self.assertEqual(started["source_offset"], "+08:00")

    def test_cursor_continuity_and_incremental_append(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            source_file = support.copy_canonical_source(source_root)
            initial_lines = source_file.read_text(encoding="utf-8").splitlines()
            source_file.write_text(
                "\n".join(initial_lines[:2]) + "\n", encoding="utf-8"
            )
            first = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            with source_file.open("a", encoding="utf-8") as handle:
                handle.write(initial_lines[2] + "\n")
            second = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            self.assertEqual(manifest["records_appended_this_run"], 0)
            self.assertEqual(manifest["duplicates_skipped_this_run"], 1)
            cursor = support.read_json(temp / "evidence" / "source_cursor.json")
            self.assertEqual(cursor["streams"]["observation_runs.jsonl"]["last_consumed_line_number"], 3)

    def test_incomplete_record_stops_without_skipping(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            source_file = support.copy_canonical_source(source_root)
            lines = source_file.read_text(encoding="utf-8").splitlines()
            source_file.write_text(
                lines[0] + "\n" + lines[1][:-8], encoding="utf-8"
            )
            first = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
            )
            self.assertEqual(first.returncode, 2, first.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            self.assertEqual(
                manifest["failure"]["code"], "INCOMPLETE_JSONL_TAIL"
            )
            self.assertEqual(manifest["projected_event_count"], 1)
            with source_file.open("a", encoding="utf-8") as handle:
                handle.write(lines[1][-8:] + "\n")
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
            self.assertEqual(len(events), 2)

    def test_revocation_simulation_reads_no_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            revoked = support.make_allowlist_copy(
                temp / "revoked_allowlist.json", status="REVOKED"
            )
            result = support.run_projector(
                source_root=source_root,
                projected_dir=temp / "projected",
                cursor_path=temp / "evidence" / "source_cursor.json",
                manifest_path=temp / "evidence" / "projection_manifest.json",
                evidence_dir=temp / "evidence",
                allowlist=revoked,
            )
            self.assertEqual(result.returncode, 3, result.stderr)
            manifest = support.read_json(
                temp / "evidence" / "projection_manifest.json"
            )
            self.assertEqual(manifest["completeness"], "REVOKED")
            self.assertFalse(manifest["source_read"])
            self.assertEqual(manifest["projected_stream_sha256"], None)

    def test_source_registry_proposal_keeps_authorization_states_distinct(
        self,
    ) -> None:
        proposal = support.read_json(
            support.ROOT
            / "owner_projector"
            / "source_registry_scope.proposal.json"
        )
        states = proposal["authorization_state"]
        self.assertTrue(states["proposed_scope"])
        self.assertFalse(states["schema_validated_scope"])
        self.assertFalse(states["registered_source"])
        self.assertFalse(states["enabled_source"])
        self.assertFalse(states["authorized_read"])
        self.assertEqual(proposal["status"], "PROPOSAL_ONLY")


if __name__ == "__main__":
    unittest.main()
