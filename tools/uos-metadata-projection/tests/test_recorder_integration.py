from __future__ import annotations

import json
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

from tests import support


class RecorderIntegrationTests(unittest.TestCase):
    def _project(self, temp: Path, source_root: Path) -> None:
        result = support.run_projector(
            source_root=source_root,
            projected_dir=temp / "projected",
            cursor_path=temp / "evidence" / "source_cursor.json",
            manifest_path=temp / "evidence" / "projection_manifest.json",
            evidence_dir=temp / "owner-evidence",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_first_read_and_incremental_consumption(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            source_file = support.copy_canonical_source(source_root)
            lines = source_file.read_text(encoding="utf-8").splitlines()
            source_file.write_text(
                "\n".join(lines[:2]) + "\n", encoding="utf-8"
            )
            self._project(temp, source_root)
            first = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(
                support.read_json(temp / "recorder" / "manifest.json")[
                    "data_counts"
                ]["total_events"],
                2,
            )
            with source_file.open("a", encoding="utf-8") as handle:
                handle.write(lines[2] + "\n")
                handle.write(lines[3] + "\n")
            self._project(temp, source_root)
            second = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(manifest["data_counts"]["total_events"], 3)

    def test_recorder_duplicate_replay_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            first = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            capture_before = (temp / "recorder" / "capture.jsonl").read_bytes()
            second = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(
                (temp / "recorder" / "capture.jsonl").read_bytes(),
                capture_before,
            )

    def test_recorder_capture_crash_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            first = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            capture = temp / "recorder" / "capture.jsonl"
            before = capture.read_bytes()
            with capture.open("ab") as handle:
                handle.write(b'{"incomplete":')
            second = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(capture.read_bytes(), before)
            recovery = support.read_jsonl(
                temp / "recorder" / "capture-recovery.jsonl"
            )
            self.assertEqual(len(recovery), 1)

    def test_corrupt_projected_line_stops_and_is_metadata_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            lines = stream.read_bytes().splitlines(keepends=True)
            lines.insert(2, b'{"corrupt":\n')
            stream.write_bytes(b"".join(lines))
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(manifest["source_coverage"][0]["quarantined"], 1)
            quarantine = support.read_jsonl(
                temp / "recorder" / "quarantine.jsonl"
            )
            self.assertEqual(
                quarantine[0]["failure"]["code"], "INVALID_JSONL_RECORD"
            )
            self.assertNotIn("corrupt", json.dumps(quarantine))

    def test_missing_event_time_remains_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            consume = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(consume.returncode, 0, consume.stderr)
            captures = support.read_jsonl(temp / "recorder" / "capture.jsonl")
            missing = next(
                row
                for row in captures
                if row["source_event_id"] == "synthetic-run-002-finish"
            )
            self.assertIsNone(missing["occurred_at"])
            self.assertIn("SOURCE_EVENT_TIME_MISSING", missing["unknowns"])
            self.assertIn("OCCURRED_AT_UNKNOWN", missing["quality_flags"])

    def test_recorder_preserves_projection_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            consume = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(consume.returncode, 0, consume.stderr)
            captures = support.read_jsonl(temp / "recorder" / "capture.jsonl")
            self.assertEqual(len(captures), 5)
            for record in captures:
                self.assertEqual(record["schema_version"], "dataset-event.v1")
                self.assertEqual(record["source_owner"], "university-os")
                self.assertEqual(
                    record["owner_projection"]["projection_version"], "1.0.0"
                )
                self.assertTrue(record["owner_projected_metadata"]["run_id"])

    def test_recorder_rejects_unapproved_projected_metadata_field(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            first = support.read_jsonl(stream)[0]
            first["metadata"]["unexpected"] = "blocked"
            support.write_jsonl(stream, [first])
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_SCHEMA_INVALID",
            )

    def test_recorder_rejects_raw_record_at_projected_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            projected = support.read_jsonl(stream)[0]
            raw_record = projected["metadata"]
            support.write_jsonl(stream, [raw_record])
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_SCHEMA_REQUIRED",
            )
            self.assertEqual(
                support.read_jsonl(temp / "recorder" / "capture.jsonl"), []
            )

    def test_recorder_rejects_nested_metadata_injection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events[0]["metadata"]["started_at"]["unapproved_nested"] = "blocked"
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_SCHEMA_INVALID",
            )

    def test_recorder_rejects_metadata_digest_forgery(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events[1]["metadata"]["items_changed"] = 999
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_DIGEST_MISMATCH",
            )

    def test_recorder_rejects_recomputed_digest_with_unapproved_source_id(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events[0]["metadata"]["source_id"] = "private summary text with spaces"
            support.resign_projected_event(events[0])
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_VALUE_INVALID",
            )

    def test_recorder_rejects_recomputed_digest_with_free_form_time_text(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events[1]["metadata"]["started_at"]["raw"] = "free form timestamp text"
            support.resign_projected_event(events[1])
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_VALUE_INVALID",
            )

    def test_recorder_rejects_padded_allowed_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            base_events = support.read_jsonl(stream)
            for label in ("source_id", "source_ids", "run_id"):
                with self.subTest(field=label):
                    events = json.loads(json.dumps(base_events))
                    if label == "source_id":
                        events[0]["metadata"]["source_id"] = (
                            " synthetic-calendar "
                        )
                    elif label == "source_ids":
                        events[0]["metadata"]["source_ids"][0] = (
                            "\u00a0synthetic-calendar\u00a0"
                        )
                    else:
                        events[0]["metadata"]["run_id"] = (
                            "obsrun_syn_owner_001 "
                        )
                    support.resign_projected_event(events[0])
                    support.write_jsonl(stream, events)
                    support.refresh_projected_descriptor(temp / "projected")
                    output_dir = temp / f"recorder-{label}"
                    result = support.run_recorder(
                        projected_root=temp / "projected",
                        output_dir=output_dir,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    manifest = support.read_json(output_dir / "manifest.json")
                    self.assertEqual(
                        manifest["source_coverage"][0]["failure"]["code"],
                        "OWNER_PROJECTION_VALUE_INVALID",
                    )

    def test_recorder_rejects_unsafe_source_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            base_events = support.read_jsonl(stream)
            for label, revision in (
                ("freeform", "free form revision text"),
                ("canary", "CANARY_PRIVATE_PAYLOAD_01"),
                ("padded", " rev-1 "),
            ):
                with self.subTest(revision=label):
                    events = json.loads(json.dumps(base_events))
                    events[0]["source_revision"] = revision
                    support.resign_projected_event(events[0])
                    support.write_jsonl(stream, events)
                    support.refresh_projected_descriptor(temp / "projected")
                    output_dir = temp / f"recorder-revision-{label}"
                    result = support.run_recorder(
                        projected_root=temp / "projected",
                        output_dir=output_dir,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    manifest = support.read_json(output_dir / "manifest.json")
                    self.assertEqual(
                        manifest["source_coverage"][0]["failure"]["code"],
                        "OWNER_PROJECTION_VALUE_INVALID",
                    )

    def test_recorder_duplicate_suppression_with_canonical_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events.append(json.loads(json.dumps(events[1])))
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(manifest["data_counts"]["total_events"], 5)
            self.assertEqual(
                manifest["source_coverage"][0]["duplicates_skipped"], 1
            )

    def test_null_source_revision_duplicate_uses_one_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events[0]["source_revision"] = None
            support.resign_projected_event(events[0])
            events.append(json.loads(json.dumps(events[0])))
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(manifest["data_counts"]["total_events"], 5)
            self.assertEqual(
                manifest["source_coverage"][0]["duplicates_skipped"], 1
            )

    def test_derived_and_explicit_revision_identity_do_not_collide(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            derived = json.loads(json.dumps(events[0]))
            derived["source_revision"] = None
            support.resign_projected_event(derived)
            explicit = json.loads(json.dumps(derived))
            explicit["source_revision"] = (
                f"projection:{derived['metadata_digest']}"
            )
            support.resign_projected_event(explicit)
            events.extend([derived, explicit])
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(manifest["data_counts"]["total_events"], 7)


    def test_adapter_rejects_generic_raw_adapter_before_source_read(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            source_file = support.copy_canonical_source(source_root)
            malicious_config = temp / "raw_config.json"
            support.write_json(
                malicious_config,
                {
                    "streams": [
                        {
                            "id": "raw",
                            "source_owner": "university-os",
                            "source_stream": "observation_runs",
                            "adapter": "uos_jsonl_offset",
                            "adapter_version": "1.0.0",
                            "capture_mode": "SOURCE_LOG",
                            "path": "observation_runs.jsonl",
                        }
                    ]
                },
            )
            audit = temp / "audit.jsonl"
            result = support.run_recorder(
                projected_root=source_root,
                output_dir=temp / "recorder",
                audit_log=audit,
                config=malicious_config,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("REJECTED_BEFORE_RECORDER_READ", result.stdout)
            self.assertFalse((temp / "recorder" / "capture.jsonl").exists())
            self.assertNotIn(
                str(source_file.resolve()),
                audit.read_text(encoding="utf-8"),
            )

    def test_isolated_recorder_rejects_generic_raw_adapter_directly(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            recorder_path = (
                support.ROOT / "recorder_consumer" / "recorder.py"
            )
            spec = importlib.util.spec_from_file_location(
                "isolated_recorder_direct_test", recorder_path
            )
            self.assertIsNotNone(spec)
            self.assertIsNotNone(spec.loader)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            for adapter, owner in (
                ("uos_jsonl_offset", "university-os"),
                ("relay_event_id", "agent-relay"),
                ("cairn_decision_snapshot", "cairn"),
            ):
                config_path = temp / f"{adapter}.json"
                support.write_json(
                    config_path,
                    {
                        "streams": [
                            {
                                "id": adapter,
                                "source_owner": owner,
                                "source_stream": "observation_runs",
                                "adapter": adapter,
                                "adapter_version": "1.0.0",
                                "capture_mode": (
                                    "SNAPSHOT_DERIVED"
                                    if adapter == "cairn_decision_snapshot"
                                    else "SOURCE_LOG"
                                ),
                                "path": "observation_runs.jsonl",
                            }
                        ]
                    },
                )
                with self.subTest(adapter=adapter):
                    with self.assertRaises(ValueError):
                        module.load_config(config_path)

    def test_recorder_rejects_projection_version_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            source_root = temp / "source"
            support.copy_canonical_source(source_root)
            self._project(temp, source_root)
            stream = temp / "projected" / "observation_runs.projected.jsonl"
            events = support.read_jsonl(stream)
            events[0]["projection_version"] = "1.1.0"
            support.write_jsonl(stream, events)
            support.refresh_projected_descriptor(temp / "projected")
            result = support.run_recorder(
                projected_root=temp / "projected",
                output_dir=temp / "recorder",
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            manifest = support.read_json(temp / "recorder" / "manifest.json")
            self.assertEqual(
                manifest["source_coverage"][0]["failure"]["code"],
                "OWNER_PROJECTION_SCHEMA_INVALID",
            )


if __name__ == "__main__":
    unittest.main()
