from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from recorder import (  # noqa: E402
    RecorderError,
    Recorder,
    build_capture_index,
    normalize_timestamp,
    read_capture,
    sha256_file,
)


FIXED_CLOCK = "2026-11-12T12:00:00+08:00"


class RecorderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.source_root = self.root / "fixtures"
        self.output_dir = self.root / "output"
        self.source_root.mkdir(parents=True)
        (self.source_root / ".synthetic-only").write_text(
            "synthetic test fixture\n", encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _write_jsonl(self, relative: str, records: list[dict], *, append: bool = False) -> Path:
        path = self.source_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = "ab" if append else "wb"
        data = b"".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8")
            + b"\n"
            for record in records
        )
        with path.open(mode) as handle:
            handle.write(data)
        return path

    def _stream(
        self,
        stream_id: str,
        owner: str,
        stream: str,
        adapter: str,
        relative: str,
        *,
        capture_mode: str = "SOURCE_LOG",
    ) -> dict:
        return {
            "id": stream_id,
            "source_owner": owner,
            "source_stream": stream,
            "adapter": adapter,
            "adapter_version": "1.0.0",
            "capture_mode": capture_mode,
            "path": relative,
        }

    def _run(self, streams: list[dict], *, clock: str = FIXED_CLOCK, output_dir: Path | None = None):
        recorder = Recorder(
            source_root=self.source_root,
            output_dir=output_dir or self.output_dir,
            dataset_id="ds_test",
            dataset_name="Synthetic recorder tests",
            clock=clock,
        )
        code, manifest = recorder.run(streams)
        return recorder, code, manifest

    def _uos_stream(self, relative: str = "uos/events.jsonl") -> dict:
        return self._stream(
            "uos_events",
            "university-os",
            "events",
            "uos_jsonl_offset",
            relative,
        )

    def _relay_stream(self, relative: str = "relay/events.jsonl") -> dict:
        return self._stream(
            "relay_events",
            "agent-relay",
            "pipeline_events",
            "relay_event_id",
            relative,
        )

    def _cairn_stream(self, relative: str = "cairn/decisions.jsonl") -> dict:
        return self._stream(
            "cairn_decisions",
            "cairn",
            "decision_log",
            "cairn_decision_snapshot",
            relative,
            capture_mode="SNAPSHOT_DERIVED",
        )

    def test_01_initial_reads_uos_and_relay(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [
                {
                    "id": "evt_001",
                    "timestamp": "2026-11-01T00:00:00Z",
                    "recorded_at": "2026-11-01T00:00:01Z",
                    "event_type": "evidence:file_exists",
                    "actor": "adapter",
                    "evidence_id": "ev_001",
                }
            ],
        )
        self._write_jsonl(
            "relay/events.jsonl",
            [
                {
                    "event_id": 1,
                    "task_id": "task_001",
                    "revision": 1,
                    "event_type": "TASK_CREATED",
                    "timestamp": "2026-11-01T01:00:00+08:00",
                }
            ],
        )
        streams = [self._uos_stream(), self._relay_stream()]
        recorder, code, manifest = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(manifest["completeness"]["status"], "COMPLETE")
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)

    def test_02_incremental_read(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        first_offset = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]["last_byte_offset"]
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_002", "timestamp": "2026-11-01T00:01:00Z", "event_type": "two"}],
            append=True,
        )
        _, code, manifest = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(self.output_dir / "capture.jsonl")), 2)
        second_offset = json.loads(
            (self.output_dir / "cursor.json").read_text(encoding="utf-8")
        )["streams"]["uos_events"]["last_byte_offset"]
        self.assertGreater(second_offset, first_offset)

    def test_03_duplicate_event_id_is_idempotent(self) -> None:
        row = {
            "event_id": 10,
            "task_id": "task_010",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:00:00Z",
        }
        self._write_jsonl("relay/events.jsonl", [row, row])
        recorder, code, manifest = self._run([self._relay_stream()])
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)
        coverage = manifest["source_coverage"][0]
        self.assertEqual(coverage["duplicates_skipped"], 1)

    def test_04_same_event_new_revision_preserved(self) -> None:
        first = {
            "id": "decision_001",
            "at": 1793750400000,
            "last_at": 1793750400000,
            "seen_count": 1,
            "kind": "relevance",
            "outcome": "surfaced",
            "reason_code": "relevance-push",
            "actor": "system",
        }
        second = {**first, "last_at": 1793754000000, "seen_count": 2}
        self._write_jsonl("cairn/decisions.jsonl", [first])
        streams = [self._cairn_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self._write_jsonl("cairn/decisions.jsonl", [second], append=True)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        records = read_capture(recorder.capture_path)
        self.assertEqual(len(records), 2)
        self.assertEqual(len({row["source_event_id"] for row in records}), 1)
        self.assertEqual(len({row["source_revision"] for row in records}), 2)

    def test_05_capture_before_cursor_crash_is_recoverable(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        cursor_after_first = recorder.cursor_path.read_bytes()
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_002", "timestamp": "2026-11-01T00:01:00Z", "event_type": "two"}],
            append=True,
        )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)
        recorder.cursor_path.write_bytes(cursor_after_first)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)

    def test_06_cursor_recovery(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        first_cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        second_cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            first_cursor["streams"]["uos_events"]["last_byte_offset"],
            second_cursor["streams"]["uos_events"]["last_byte_offset"],
        )
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)

    def test_07_incomplete_jsonl_tail_does_not_advance(self) -> None:
        valid = {"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}
        path = self._write_jsonl("uos/events.jsonl", [valid])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        offset = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]["last_byte_offset"]
        with path.open("ab") as handle:
            handle.write(b'{"id":"evt_002"')
        _, code, manifest = self._run(streams)
        self.assertEqual(code, 2)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(cursor["streams"]["uos_events"]["last_byte_offset"], offset)
        self.assertEqual(
            cursor["streams"]["uos_events"]["failure_state"]["code"],
            "INCOMPLETE_JSONL_TAIL",
        )
        self.assertEqual(manifest["completeness"]["status"], "PARTIAL")
        with path.open("ab") as handle:
            handle.write(b',"timestamp":"2026-11-01T00:01:00Z","event_type":"two"}\n')
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)

    def test_08_corrupt_jsonl_does_not_skip_record(self) -> None:
        valid = {"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}
        path = self._write_jsonl("uos/events.jsonl", [valid])
        with path.open("ab") as handle:
            handle.write(b"{not-json}\n")
        recorder, code, manifest = self._run([self._uos_stream()])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            cursor["streams"]["uos_events"]["failure_state"]["code"],
            "INVALID_JSONL_RECORD",
        )
        self.assertEqual(manifest["completeness"]["status"], "PARTIAL")
        quarantine = recorder.quarantine_path.read_text(encoding="utf-8")
        self.assertIn("INVALID_JSONL_RECORD", quarantine)
        self.assertNotIn("not-json", quarantine)

    def test_09_missing_timestamp_is_unknown(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_missing_time", "event_type": "source_unavailable"}],
        )
        recorder, code, _ = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        record = read_capture(recorder.capture_path)[0]
        self.assertIsNone(record["occurred_at"])
        self.assertIn("MISSING_TIMESTAMP", record["unknowns"])

    def test_10_mixed_timezones_normalize_to_utc(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [
                {"id": "evt_1", "timestamp": "2026-11-01T08:00:00+08:00", "event_type": "one"},
                {"id": "evt_2", "timestamp": "2026-11-01T00:00:00Z", "event_type": "two"},
            ],
        )
        recorder, code, _ = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        records = read_capture(recorder.capture_path)
        instants = [
            datetime.fromisoformat(row["occurred_at"]).astimezone(timezone.utc)
            for row in records
        ]
        self.assertEqual(instants[0], instants[1])
        self.assertEqual(records[0]["occurred_at_source_offset"], "+08:00")
        self.assertEqual(records[1]["occurred_at_source_offset"], "+00:00")

    def test_11_duplicate_source_event_in_batch(self) -> None:
        row = {
            "id": "evt_duplicate",
            "timestamp": "2026-11-01T00:00:00Z",
            "event_type": "evidence:file_exists",
        }
        self._write_jsonl("uos/events.jsonl", [row, row])
        recorder, code, manifest = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)
        self.assertEqual(manifest["source_coverage"][0]["duplicates_skipped"], 1)

    def test_12_privacy_canary_never_enters_outputs(self) -> None:
        canaries = [
            "CANARY_BODY",
            "CANARY_CHAT",
            "CANARY_TOKEN",
            "CANARY_ATTACHMENT",
            "CANARY_TOOL_INPUT",
            "CANARY_PRIVATE_MEMORY",
            "CANARY_REF",
            "CANARY_EVENT_TYPE",
            "CANARY_ACTOR",
        ]
        self._write_jsonl(
            "uos/events.jsonl",
            [
                {
                    "id": "evt_private",
                    "timestamp": {"nested": canaries[0]},
                    "event_type": "CANARY_EVENT_TYPE_MUST_NOT_BE_CAPTURED",
                    "actor": "CANARY_ACTOR_MUST_NOT_BE_CAPTURED",
                    "body": canaries[0],
                    "private_chat": canaries[1],
                    "api_token": canaries[2],
                    "attachment": canaries[3],
                    "tool_input": canaries[4],
                    "personal_memory": canaries[5],
                    "source_refs": ["CANARY_REF_MUST_NOT_BE_CAPTURED"],
                }
            ],
        )
        recorder, code, _ = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        output = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (
                recorder.capture_path,
                recorder.manifest_path,
                recorder.cursor_path,
                recorder.quarantine_path,
            )
            if path.exists()
        )
        for canary in canaries:
            self.assertNotIn(canary, output)

    def test_13_manifest_checksums(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        recorder, code, manifest = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        self.assertEqual(
            manifest["checksums"]["capture_jsonl_sha256"],
            sha256_file(recorder.capture_path),
        )
        self.assertEqual(
            manifest["checksums"]["cursor_json_sha256"],
            sha256_file(recorder.cursor_path),
        )

    def test_14_same_fixture_replay_is_deterministic(self) -> None:
        first = self.root / "first"
        second = self.root / "second"
        config = json.loads(
            (ROOT / "fixtures" / "config.json").read_text(encoding="utf-8")
        )
        source_root = ROOT / "fixtures"
        for output in (first, second):
            recorder = Recorder(
                source_root=source_root,
                output_dir=output,
                dataset_id="ds_test",
                dataset_name="Synthetic recorder tests",
                clock=FIXED_CLOCK,
            )
            code, manifest = recorder.run(config["streams"])
            self.assertEqual(code, 0)
            self.assertEqual(manifest["data_counts"]["total_events"], 11)
        for name in ("capture.jsonl", "cursor.json", "manifest.json"):
            self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())

    def test_15_malformed_timestamp_reported(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_bad_time", "timestamp": "not-a-timestamp", "event_type": "one"}],
        )
        recorder, code, _ = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        record = read_capture(recorder.capture_path)[0]
        self.assertIsNone(record["occurred_at"])
        self.assertIn("MALFORMED_TIMESTAMP", record["unknowns"])

    def test_16_naive_timezone_is_not_guessed(self) -> None:
        normalized, raw, offset, unknown = normalize_timestamp("2026-11-01T08:00:00")
        self.assertIsNone(normalized)
        self.assertEqual(raw, "2026-11-01T08:00:00")
        self.assertIsNone(offset)
        self.assertEqual(unknown, "TIMEZONE_MISSING")

    def test_17_relay_incremental_read_uses_byte_cursor(self) -> None:
        first = {
            "event_id": 1001,
            "task_id": "task_1001",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:00:00Z",
        }
        second = {
            "event_id": 1002,
            "task_id": "task_1001",
            "revision": 1,
            "event_type": "TASK_STATE_CHANGED",
            "timestamp": "2026-11-01T00:01:00Z",
        }
        self._write_jsonl("relay/events.jsonl", [first])
        streams = [self._relay_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self._write_jsonl("relay/events.jsonl", [second], append=True)
        _, code, manifest = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(manifest["source_coverage"][0]["records_read"], 1)
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(cursor["streams"]["relay_events"]["last_event_id"], 1002)

    def test_18_lock_file_is_reusable_after_normal_exit(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_lock", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        streams = [self._uos_stream()]
        recorder, first_code, _ = self._run(streams)
        self.assertEqual(first_code, 0)
        self.assertTrue(recorder.lock_path.exists())
        _, second_code, _ = self._run(streams)
        self.assertEqual(second_code, 0)

    def test_19_relay_idle_rerun_keeps_cursor(self) -> None:
        self._write_jsonl(
            "relay/events.jsonl",
            [
                {
                    "event_id": 2001,
                    "task_id": "task_idle",
                    "revision": 1,
                    "event_type": "TASK_CREATED",
                    "timestamp": "2026-11-01T00:00:00Z",
                }
            ],
        )
        streams = [self._relay_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        before = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        after = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            before["streams"]["relay_events"]["last_byte_offset"],
            after["streams"]["relay_events"]["last_byte_offset"],
        )
        self.assertGreater(after["streams"]["relay_events"]["last_byte_offset"], 0)

    def test_20_relay_invalid_first_record_does_not_advance(self) -> None:
        self._write_jsonl(
            "relay/events.jsonl",
            [
                {"event_id": "bad", "task_id": "bad", "event_type": "TASK_CREATED"},
                {
                    "event_id": 3002,
                    "task_id": "good",
                    "revision": 1,
                    "event_type": "TASK_CREATED",
                    "timestamp": "2026-11-01T00:00:00Z",
                },
            ],
        )
        recorder, code, _ = self._run([self._relay_stream()])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 0)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(cursor["streams"]["relay_events"]["last_byte_offset"], 0)

    def test_21_behind_cursor_replay_is_idempotent(self) -> None:
        first = {
            "event_id": 100,
            "task_id": "task_100",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:00:00Z",
        }
        behind = {
            "event_id": 50,
            "task_id": "task_050",
            "revision": 1,
            "event_type": "TASK_STATE_CHANGED",
            "timestamp": "2026-10-31T00:00:00Z",
        }
        later = {
            "event_id": 101,
            "task_id": "task_101",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:01:00Z",
        }
        self._write_jsonl("relay/events.jsonl", [first])
        streams = [self._relay_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        cursor_after_first = recorder.cursor_path.read_bytes()
        self._write_jsonl("relay/events.jsonl", [behind, later], append=True)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 3)
        recorder.cursor_path.write_bytes(cursor_after_first)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 3)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 3)

    def test_22_partial_capture_tail_is_recovered(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        with recorder.capture_path.open("ab") as handle:
            handle.write(b'{"partial":')
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_002", "timestamp": "2026-11-01T00:01:00Z", "event_type": "two"}],
            append=True,
        )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 2)
        self.assertTrue(recorder.recovery_path.exists())

    def test_23_synthetic_marker_is_required(self) -> None:
        marker = self.source_root / ".synthetic-only"
        marker.unlink()
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        with self.assertRaises(RecorderError):
            self._run([self._uos_stream()])

    def test_24_source_path_cannot_escape_fixture_root(self) -> None:
        outside = self.root / "outside.jsonl"
        outside.write_text(
            json.dumps(
                {
                    "id": "outside",
                    "timestamp": "2026-11-01T00:00:00Z",
                    "event_type": "one",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        stream = self._uos_stream("../outside.jsonl")
        recorder, code, manifest = self._run([stream])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 0)
        self.assertEqual(
            manifest["source_coverage"][0]["failure"]["code"],
            "UNSAFE_SOURCE_PATH",
        )

    def test_25_canonical_fixture_canaries_never_enter_outputs(self) -> None:
        config = json.loads(
            (ROOT / "fixtures" / "config.json").read_text(encoding="utf-8")
        )
        recorder = Recorder(
            source_root=ROOT / "fixtures",
            output_dir=self.output_dir,
            dataset_id="ds_canary",
            dataset_name="Canary scan",
            clock=FIXED_CLOCK,
        )
        code, _ = recorder.run(config["streams"])
        self.assertEqual(code, 0)
        for path in (
            recorder.capture_path,
            recorder.manifest_path,
            recorder.cursor_path,
            recorder.quarantine_path,
            recorder.recovery_path,
        ):
            if path.exists():
                self.assertNotIn("CANARY_", path.read_text(encoding="utf-8"))

    def test_26_manifest_records_source_integrity_hashes(self) -> None:
        source = self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        recorder, code, manifest = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        self.assertEqual(len(manifest["source_streams"]), 1)
        self.assertEqual(
            manifest["source_streams"][0]["source_file_sha256"],
            sha256_file(source),
        )
        self.assertEqual(
            manifest["source_streams"][0]["source_locator"],
            "uos/events.jsonl",
        )

    def test_27_workflow_finished_at_is_used(self) -> None:
        self._write_jsonl(
            "uos/workflow_runs.jsonl",
            [
                {
                    "kind": "finish",
                    "job_id": "wfrun_finish",
                    "status": "done",
                    "finished_at": "2026-11-02T07:00:05+08:00",
                }
            ],
        )
        recorder, code, _ = self._run(
            [
                self._stream(
                    "uos_workflow_runs",
                    "university-os",
                    "workflow_runs",
                    "uos_jsonl_offset",
                    "uos/workflow_runs.jsonl",
                )
            ]
        )
        self.assertEqual(code, 0)
        record = read_capture(recorder.capture_path)[0]
        self.assertEqual(record["occurred_at"], "2026-11-01T23:00:05.000000+00:00")
        self.assertNotIn("MISSING_TIMESTAMP", record["unknowns"])

    def test_28_numeric_epoch_does_not_claim_source_offset(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_epoch", "timestamp": 1793750400000, "event_type": "one"}],
        )
        recorder, code, _ = self._run([self._uos_stream()])
        self.assertEqual(code, 0)
        record = read_capture(recorder.capture_path)[0]
        self.assertIsNone(record["occurred_at_source_offset"])
        self.assertIn("SOURCE_TIMEZONE_UNKNOWN", record["unknowns"])

    def test_29_relay_invalid_later_record_stops_at_boundary(self) -> None:
        first = {
            "event_id": 4001,
            "task_id": "task_good",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:00:00Z",
        }
        broken = {"event_id": "bad", "task_id": "task_bad", "event_type": "TASK_STATE_CHANGED"}
        later = {
            "event_id": 4002,
            "task_id": "task_later",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:01:00Z",
        }
        path = self._write_jsonl("relay/events.jsonl", [first, broken, later])
        recorder, code, _ = self._run([self._relay_stream()])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        expected_boundary = len(
            (
                json.dumps(first, ensure_ascii=False, sort_keys=True) + "\n"
            ).encode("utf-8")
        )
        self.assertEqual(
            cursor["streams"]["relay_events"]["last_byte_offset"],
            expected_boundary,
        )
        self.assertLess(
            cursor["streams"]["relay_events"]["last_byte_offset"],
            path.stat().st_size,
        )

    def test_30_compound_source_failures_stop_at_earliest_boundary(self) -> None:
        missing_id = {"timestamp": "2026-11-01T00:00:00Z", "event_type": "bad"}
        path = self._write_jsonl("uos/events.jsonl", [missing_id])
        with path.open("ab") as handle:
            handle.write(b"{bad-json}\n")
        recorder, code, _ = self._run([self._uos_stream()])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 0)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(cursor["streams"]["uos_events"]["last_byte_offset"], 0)

    def test_31_cairn_scalar_privacy_and_internal_flag_injection(self) -> None:
        self._write_jsonl(
            "cairn/decisions.jsonl",
            [
                {
                    "id": "decision_canary",
                    "at": 1793750400000,
                    "seen_count": "CANARY_SEEN_COUNT_MUST_NOT_BE_CAPTURED",
                    "last_at": {"secret": "CANARY_LAST_AT_MUST_NOT_BE_CAPTURED"},
                    "kind": "relevance",
                    "outcome": "surfaced",
                    "actor": "system",
                    "_recorder_quality_flags": [
                        "CANARY_INTERNAL_FLAG_MUST_NOT_BE_CAPTURED"
                    ],
                }
            ],
        )
        recorder, code, _ = self._run([self._cairn_stream()])
        self.assertEqual(code, 0)
        record = read_capture(recorder.capture_path)[0]
        self.assertIn("CAIRN_SEEN_COUNT_UNKNOWN", record["unknowns"])
        self.assertIn("CAIRN_LAST_AT_UNKNOWN", record["unknowns"])
        text = recorder.capture_path.read_text(encoding="utf-8")
        self.assertNotIn("CANARY_", text)

    def test_32_trailing_whitespace_line_keeps_cursor_stable(self) -> None:
        path = self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        with path.open("ab") as handle:
            handle.write(b"   \n")
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)

    def test_33_nonzero_cursor_without_hash_is_rejected(self) -> None:
        self._write_jsonl(
            "uos/events.jsonl",
            [{"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}],
        )
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        cursor["streams"]["uos_events"]["last_record_hash"] = None
        recorder.cursor_path.write_text(
            json.dumps(cursor, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        updated = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            updated["streams"]["uos_events"]["failure_state"]["code"],
            "CURSOR_BOUNDARY_HASH_MISSING",
        )

    def test_34_relay_invalid_then_incomplete_stops_before_invalid(self) -> None:
        path = self._write_jsonl(
            "relay/events.jsonl",
            [{"event_id": "bad", "task_id": "task_bad", "event_type": "TASK_CREATED"}],
        )
        with path.open("ab") as handle:
            handle.write(b'{"event_id":2')
        recorder, code, _ = self._run([self._relay_stream()])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 0)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(cursor["streams"]["relay_events"]["last_byte_offset"], 0)
        self.assertEqual(
            cursor["streams"]["relay_events"]["failure_state"]["code"],
            "INVALID_EVENT_ID",
        )

    def test_35_relay_invalid_middle_does_not_skip_later_valid_record(self) -> None:
        first = {
            "event_id": 5001,
            "task_id": "task_5001",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:00:00Z",
        }
        broken = {"event_id": "bad", "task_id": "task_bad", "event_type": "TASK_STATE_CHANGED"}
        later = {
            "event_id": 5002,
            "task_id": "task_5002",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:01:00Z",
        }
        path = self._write_jsonl("relay/events.jsonl", [first, broken, later])
        with path.open("ab") as handle:
            handle.write(b'{"event_id":5003')
        recorder, code, _ = self._run([self._relay_stream()])
        self.assertEqual(code, 2)
        self.assertEqual(len(read_capture(recorder.capture_path)), 1)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        expected_boundary = len(
            (json.dumps(first, ensure_ascii=False, sort_keys=True) + "\n").encode(
                "utf-8"
            )
        )
        self.assertEqual(
            cursor["streams"]["relay_events"]["last_byte_offset"],
            expected_boundary,
        )
        self.assertEqual(
            cursor["streams"]["relay_events"]["failure_state"]["code"],
            "INVALID_EVENT_ID",
        )

    def test_36_blank_only_source_uses_empty_boundary_anchor(self) -> None:
        path = self.source_root / "uos" / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"   \n\n")
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        self.assertEqual(len(read_capture(recorder.capture_path)), 0)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            cursor["streams"]["uos_events"]["last_record_hash"],
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )

    def test_37_blank_prefix_before_incomplete_tail_stays_stable(self) -> None:
        valid = {"id": "evt_001", "timestamp": "2026-11-01T00:00:00Z", "event_type": "one"}
        path = self._write_jsonl("uos/events.jsonl", [valid])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        with path.open("ab") as handle:
            handle.write(b"   \n{\"id\":\"evt_002\"")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        first_failure = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            first_failure["streams"]["uos_events"]["failure_state"]["code"],
            "INCOMPLETE_JSONL_TAIL",
        )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        second_failure = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            second_failure["streams"]["uos_events"]["failure_state"]["code"],
            "INCOMPLETE_JSONL_TAIL",
        )
        self.assertEqual(
            first_failure["streams"]["uos_events"]["last_byte_offset"],
            second_failure["streams"]["uos_events"]["last_byte_offset"],
        )

    def test_38_blank_lines_preserve_offset_anchor_and_detect_record_edit(self) -> None:
        path = self._write_jsonl(
            "uos/events.jsonl",
            [
                {
                    "id": "evt_001",
                    "timestamp": "2026-11-01T00:00:00Z",
                    "event_type": "one",
                }
            ],
        )
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        original_cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        original_state = original_cursor["streams"]["uos_events"]
        original_anchor = original_state["last_record_anchor"]
        self.assertEqual(original_anchor["line_number"], 1)

        with path.open("ab") as handle:
            handle.write(b"\n\n\n")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        blank_cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        blank_state = blank_cursor["streams"]["uos_events"]
        self.assertEqual(blank_state["last_record_anchor"], original_anchor)
        self.assertEqual(blank_state["last_byte_offset"], path.stat().st_size)
        self.assertEqual(blank_state["last_consumed_line_number"], 4)
        self.assertEqual(blank_state["last_line_number"], 1)

        original = path.read_bytes()
        modified = original.replace(b'"event_type": "one"', b'"event_type": "two"', 1)
        self.assertEqual(len(modified), len(original))
        with path.open("r+b") as handle:
            handle.seek(0)
            handle.write(modified)

        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        failed_cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        failed_state = failed_cursor["streams"]["uos_events"]
        self.assertEqual(
            failed_state["failure_state"]["code"],
            "CURSOR_RECORD_HASH_MISMATCH",
        )
        self.assertEqual(
            failed_state["failure_state"]["offset"],
            original_anchor["byte_offset"],
        )

    def test_39_physical_line_number_after_blank_only_batches(self) -> None:
        first = {
            "id": "evt_001",
            "timestamp": "2026-11-01T00:00:00Z",
            "event_type": "one",
        }
        second = {
            "id": "evt_002",
            "timestamp": "2026-11-01T00:01:00Z",
            "event_type": "two",
        }
        path = self._write_jsonl("uos/events.jsonl", [first])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        with path.open("ab") as handle:
            handle.write(b"\n\n\n")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        with path.open("ab") as handle:
            handle.write(
                (json.dumps(second, ensure_ascii=False, sort_keys=True) + "\n").encode(
                    "utf-8"
                )
            )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        records = read_capture(recorder.capture_path)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[1]["source_line_number"], 5)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        state = cursor["streams"]["uos_events"]
        self.assertEqual(state["last_record_anchor"]["line_number"], 5)
        self.assertEqual(state["last_consumed_line_number"], 5)

    def test_40_consecutive_blank_batches_and_restart_keep_anchor(self) -> None:
        first = {
            "id": "evt_001",
            "timestamp": "2026-11-01T00:00:00Z",
            "event_type": "one",
        }
        second = {
            "id": "evt_002",
            "timestamp": "2026-11-01T00:02:00Z",
            "event_type": "two",
        }
        path = self._write_jsonl("uos/events.jsonl", [first])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        original = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]["last_record_anchor"]

        with path.open("ab") as handle:
            handle.write(b"\n")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        first_blank = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]
        self.assertEqual(first_blank["last_record_anchor"], original)
        self.assertEqual(first_blank["last_consumed_line_number"], 2)

        with path.open("ab") as handle:
            handle.write(b"\n\n")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        second_blank = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]
        self.assertEqual(second_blank["last_record_anchor"], original)
        self.assertEqual(second_blank["last_consumed_line_number"], 4)

        with path.open("ab") as handle:
            handle.write(
                (json.dumps(second, ensure_ascii=False, sort_keys=True) + "\n").encode(
                    "utf-8"
                )
            )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        records = read_capture(recorder.capture_path)
        self.assertEqual(records[-1]["source_line_number"], 5)

    def test_41_blank_then_invalid_json_stops_before_later_valid_record(self) -> None:
        first = {
            "id": "evt_001",
            "timestamp": "2026-11-01T00:00:00Z",
            "event_type": "one",
        }
        later = {
            "id": "evt_999",
            "timestamp": "2026-11-01T00:09:00Z",
            "event_type": "must_not_skip",
        }
        path = self._write_jsonl("uos/events.jsonl", [first])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        anchor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]["last_record_anchor"]
        with path.open("ab") as handle:
            handle.write(b"\nnot-json\n")
            handle.write(
                (json.dumps(later, ensure_ascii=False, sort_keys=True) + "\n").encode(
                    "utf-8"
                )
            )

        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        state = cursor["streams"]["uos_events"]
        self.assertEqual(state["last_record_anchor"], anchor)
        self.assertEqual(state["last_consumed_line_number"], 2)
        self.assertEqual(state["failure_state"]["code"], "INVALID_JSONL_RECORD")
        self.assertEqual(state["failure_state"]["line_number"], 3)
        records = read_capture(recorder.capture_path)
        self.assertEqual([record["source_event_id"] for record in records], ["evt_001"])

    def test_42_blank_then_incomplete_tail_stops_before_error(self) -> None:
        first = {
            "id": "evt_001",
            "timestamp": "2026-11-01T00:00:00Z",
            "event_type": "one",
        }
        path = self._write_jsonl("uos/events.jsonl", [first])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        anchor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]["last_record_anchor"]
        boundary_before_tail = path.stat().st_size
        with path.open("ab") as handle:
            handle.write(b"\n\n{\"id\":\"evt_002\"")

        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        first_failure = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        first_state = first_failure["streams"]["uos_events"]
        self.assertEqual(first_state["last_record_anchor"], anchor)
        self.assertEqual(first_state["last_consumed_line_number"], 3)
        self.assertEqual(
            first_state["failure_state"]["code"], "INCOMPLETE_JSONL_TAIL"
        )
        self.assertEqual(first_state["failure_state"]["line_number"], 4)
        self.assertEqual(first_state["last_byte_offset"], boundary_before_tail + 2)

        _, code, _ = self._run(streams)
        self.assertEqual(code, 2)
        second_failure = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(
            second_failure["streams"]["uos_events"]["last_byte_offset"],
            first_state["last_byte_offset"],
        )

    def test_43_relay_blank_lines_preserve_anchor_and_line_number(self) -> None:
        first = {
            "event_id": 7001,
            "task_id": "task_7001",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:00:00Z",
        }
        second = {
            "event_id": 7002,
            "task_id": "task_7002",
            "revision": 1,
            "event_type": "TASK_CREATED",
            "timestamp": "2026-11-01T00:01:00Z",
        }
        path = self._write_jsonl("relay/events.jsonl", [first])
        streams = [self._relay_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        anchor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["relay_events"]["last_record_anchor"]
        with path.open("ab") as handle:
            handle.write(b"\n\n\n")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        blank_state = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["relay_events"]
        self.assertEqual(blank_state["last_record_anchor"], anchor)
        self.assertEqual(blank_state["last_consumed_line_number"], 4)
        with path.open("ab") as handle:
            handle.write(
                (json.dumps(second, ensure_ascii=False, sort_keys=True) + "\n").encode(
                    "utf-8"
                )
            )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        records = read_capture(recorder.capture_path)
        self.assertEqual(records[-1]["source_line_number"], 5)

    def test_44_legacy_empty_cursor_recovers_real_anchor_for_migration(self) -> None:
        first = {
            "id": "evt_001",
            "timestamp": "2026-11-01T00:00:00Z",
            "event_type": "one",
        }
        second = {
            "id": "evt_002",
            "timestamp": "2026-11-01T00:03:00Z",
            "event_type": "two",
        }
        path = self._write_jsonl("uos/events.jsonl", [first])
        streams = [self._uos_stream()]
        recorder, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        with path.open("ab") as handle:
            handle.write(b"\n\n\n")
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)

        cursor = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))
        legacy = cursor["streams"]["uos_events"]
        legacy["last_record_hash"] = (
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )
        legacy["last_record_offset"] = legacy["last_byte_offset"]
        legacy["last_line_number"] = 1
        for key in (
            "boundary_kind",
            "last_record_anchor",
            "last_consumed_line_number",
            "consumed_boundary",
        ):
            legacy.pop(key, None)
        recorder.cursor_path.write_text(
            json.dumps(cursor, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        with path.open("ab") as handle:
            handle.write(
                (json.dumps(second, ensure_ascii=False, sort_keys=True) + "\n").encode(
                    "utf-8"
                )
            )
        _, code, _ = self._run(streams)
        self.assertEqual(code, 0)
        migrated = json.loads(recorder.cursor_path.read_text(encoding="utf-8"))[
            "streams"
        ]["uos_events"]
        self.assertEqual(
            migrated["cursor_migration"],
            "LEGACY_EMPTY_ANCHOR_RECOVERED_UNVERIFIED",
        )
        records = read_capture(recorder.capture_path)
        self.assertEqual(records[-1]["source_line_number"], 5)


if __name__ == "__main__":
    unittest.main()
