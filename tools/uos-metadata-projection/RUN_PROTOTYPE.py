#!/usr/bin/env python3
"""Run the synthetic owner-projection prototype and emit bound evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
FORMAL_RECORDER = WORKSPACE / "dataset-recorder-mvp"
FIXED_CLOCK = "2026-11-15T14:00:00+00:00"
TRACKED_SOURCE_FILES = [
    "README.md",
    "owner_projector/projector.py",
    "owner_projector/projection_schema.json",
    "owner_projector/allowlist.json",
    "owner_projector/source_registry_scope.proposal.json",
    "owner_projector/source_cursor.json",
    "recorder_consumer/adapter.py",
    "recorder_consumer/recorder.py",
    "recorder_consumer/recorder_config.json",
    "recorder_consumer/contract/projection_schema.json",
    "recorder_consumer/contract/allowlist.json",
    "recorder_consumer/UPSTREAM_RECORDER_SHA256.txt",
    "fixtures/.synthetic-only",
    "fixtures/synthetic_observation_runs.jsonl",
    "fixtures/projection_cases.json",
    "tests/__init__.py",
    "tests/support.py",
    "tests/test_projection.py",
    "tests/test_privacy_boundary.py",
    "tests/test_stream_integrity.py",
    "tests/test_recorder_integration.py",
    "tests/run_tests.py",
    "tools/archive_failed_attempt.py",
    "tools/build_review_bundle.py",
    "tools/seal_outputs.py",
    "tools/verify_package.py",
    "RUN_PROTOTYPE.py",
]


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8", newline="\n")


def write_json(path: Path, value: Any) -> None:
    write_text(
        path,
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def hash_files(root: Path, relative_paths: list[str]) -> dict[str, str]:
    return {relative: sha256_file(root / relative) for relative in relative_paths}


def formal_recorder_files() -> list[str]:
    paths = ["recorder.py", "tests/test_recorder.py", "tests/run_tests.py"]
    paths.extend(
        path.relative_to(FORMAL_RECORDER).as_posix()
        for path in sorted((FORMAL_RECORDER / "fixtures").rglob("*"))
        if path.is_file()
    )
    return paths


def run_bound(
    *,
    name: str,
    command: list[str],
    cwd: Path,
    output_dir: Path,
    tracked_root: Path,
    tracked_files: list[str],
) -> dict[str, Any]:
    before = hash_files(tracked_root, tracked_files)
    started = datetime.now(timezone.utc)
    result = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=600,
        check=False,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    finished = datetime.now(timezone.utc)
    after = hash_files(tracked_root, tracked_files)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_text(output_dir / "stdout_stderr.txt", result.stdout + result.stderr)
    metadata = {
        "name": name,
        "command": command,
        "cwd": str(cwd.relative_to(WORKSPACE)),
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_seconds": round((finished - started).total_seconds(), 3),
        "exit_code": result.returncode,
        "source_hashes_before": before,
        "source_hashes_after": after,
        "source_hashes_stable": before == after,
        "stdout_stderr_chars": len(result.stdout) + len(result.stderr),
    }
    write_json(output_dir / "metadata.json", metadata)
    if result.returncode != 0 or before != after:
        raise RuntimeError(f"bound run failed or mutated source: {name}")
    return metadata


def run_command(
    command: list[str], cwd: Path, *, timeout: int = 120
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
        env={
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "POS_SYNTHETIC_ONLY": "1",
        },
    )


def projector_command(
    *,
    source_root: Path,
    projected_dir: Path,
    cursor_path: Path,
    manifest_path: Path,
    evidence_dir: Path,
    source_relative_path: str = "observation_runs.jsonl",
) -> list[str]:
    return [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(ROOT / "owner_projector" / "projector.py"),
        "--source-root",
        str(source_root),
        "--source-relative-path",
        source_relative_path,
        "--projected-dir",
        str(projected_dir),
        "--cursor-path",
        str(cursor_path),
        "--manifest-path",
        str(manifest_path),
        "--evidence-dir",
        str(evidence_dir),
        "--schema",
        str(ROOT / "owner_projector" / "projection_schema.json"),
        "--allowlist",
        str(ROOT / "owner_projector" / "allowlist.json"),
        "--clock",
        FIXED_CLOCK,
    ]


def recorder_command(
    *,
    projected_root: Path,
    output_dir: Path,
    audit_log: Path,
) -> list[str]:
    return [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(ROOT / "recorder_consumer" / "adapter.py"),
        "--projected-root",
        str(projected_root),
        "--config",
        str(ROOT / "recorder_consumer" / "recorder_config.json"),
        "--output-dir",
        str(output_dir),
        "--audit-log",
        str(audit_log),
        "--clock",
        FIXED_CLOCK,
    ]


def copy_source(source_root: Path) -> Path:
    source_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "fixtures" / ".synthetic-only", source_root / ".synthetic-only")
    target = source_root / "observation_runs.jsonl"
    shutil.copy2(ROOT / "fixtures" / "synthetic_observation_runs.jsonl", target)
    return target


def json_lines(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"expected JSON object: {path}")
    return value


def scan_canaries(root: Path, canaries: list[str]) -> list[str]:
    hits: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if "_archive" in path.relative_to(root).parts:
            continue
        data = path.read_bytes()
        for index, value in enumerate(canaries):
            if value.encode("utf-8") in data:
                hits.append(f"{path.relative_to(root).as_posix()}:#{index}")
    return hits


def path_targets_owner_source(
    value: Any, *, base: Path, owner_source_root: Path
) -> bool:
    if not isinstance(value, str) or value in {"", "-", "NUL", "nul"}:
        return False
    try:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = base / candidate
        candidate = candidate.resolve()
        owner_root = owner_source_root.resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return candidate == owner_root or owner_root in candidate.parents


def audit_targets_owner_source(
    audit_text: str, *, base: Path, owner_source_root: Path
) -> bool:
    for line in audit_text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("event") != "open":
            continue
        args = record.get("args")
        if not isinstance(args, list) or not args:
            continue
        if path_targets_owner_source(
            args[0], base=base, owner_source_root=owner_source_root
        ):
            return True
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    args = parser.parse_args(argv)
    output_root = args.output_root.resolve()
    if output_root.exists():
        active_entries = [
            path
            for path in output_root.iterdir()
            if path.name
            in {"EVIDENCE", "FINAL", "REPLAY_OUTPUT", "TEST_OUTPUT"}
        ]
        if active_entries:
            raise RuntimeError(
                "output root has active entries; archive them deliberately before rerun"
            )
    output_root.mkdir(parents=True, exist_ok=True)
    evidence_root = output_root / "EVIDENCE"
    test_root = output_root / "TEST_OUTPUT"
    replay_root = output_root / "REPLAY_OUTPUT"
    final_root = output_root / "FINAL"
    evidence_root.mkdir(parents=True, exist_ok=True)

    source_before = hash_files(ROOT, TRACKED_SOURCE_FILES)
    formal_files = formal_recorder_files()
    formal_before = hash_files(FORMAL_RECORDER, formal_files)

    bound_runs: list[dict[str, Any]] = []
    for run_number in (1, 2):
        bound_runs.append(
            run_bound(
                name=f"prototype_tests_run_{run_number}",
                command=[
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    str(ROOT / "tests" / "run_tests.py"),
                ],
                cwd=ROOT,
                output_dir=test_root / f"PROTOTYPE_RUN_{run_number}",
                tracked_root=ROOT,
                tracked_files=TRACKED_SOURCE_FILES,
            )
        )
    for run_number in (1, 2):
        bound_runs.append(
            run_bound(
                name=f"formal_recorder_tests_run_{run_number}",
                command=[
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    str(FORMAL_RECORDER / "tests" / "run_tests.py"),
                ],
                cwd=FORMAL_RECORDER,
                output_dir=test_root / f"RECORDER_RUN_{run_number}",
                tracked_root=FORMAL_RECORDER,
                tracked_files=formal_files,
            )
        )

    final_projected = final_root / "PROJECTED"
    final_recorder = final_root / "RECORDER"
    final_cursor = evidence_root / "source_cursor.json"
    final_manifest = evidence_root / "projection_manifest.json"
    final_project = run_command(
        projector_command(
            source_root=ROOT / "fixtures",
            source_relative_path="synthetic_observation_runs.jsonl",
            projected_dir=final_projected,
            cursor_path=final_cursor,
            manifest_path=final_manifest,
            evidence_dir=evidence_root,
        ),
        ROOT,
    )
    write_text(
        evidence_root / "final_projector_stdout_stderr.txt",
        final_project.stdout + final_project.stderr,
    )
    if final_project.returncode != 0:
        raise RuntimeError("final projector run failed")
    final_audit = evidence_root / "final_recorder_open_audit.jsonl"
    final_recorder_argv = recorder_command(
        projected_root=final_projected,
        output_dir=final_recorder,
        audit_log=final_audit,
    )
    final_consume = run_command(final_recorder_argv, ROOT)
    write_text(
        evidence_root / "final_recorder_stdout.txt",
        final_consume.stdout,
    )
    write_text(
        evidence_root / "final_recorder_stderr.txt",
        final_consume.stderr,
    )
    if final_consume.returncode != 0:
        raise RuntimeError("final recorder run failed")

    replay_source_root = replay_root / "SOURCE"
    replay_source_file = copy_source(replay_source_root)
    replay_projections: list[dict[str, Any]] = []
    for run_name in ("RUN_1", "RUN_2"):
        run_root = replay_root / run_name
        command = projector_command(
            source_root=replay_source_root,
            projected_dir=run_root / "PROJECTED",
            cursor_path=run_root / "EVIDENCE" / "source_cursor.json",
            manifest_path=run_root / "EVIDENCE" / "projection_manifest.json",
            evidence_dir=run_root / "EVIDENCE",
        )
        result = run_command(command, ROOT)
        write_text(
            run_root / "projector_stdout_stderr.txt",
            result.stdout + result.stderr,
        )
        if result.returncode != 0:
            raise RuntimeError(f"{run_name} projector replay failed")
        replay_projections.append(
            {
                "run": run_name,
                "projected_stream": run_root
                / "PROJECTED"
                / "observation_runs.projected.jsonl",
                "projection_manifest": run_root
                / "EVIDENCE"
                / "projection_manifest.json",
                "projection_cursor": run_root / "EVIDENCE" / "source_cursor.json",
            }
        )
    projection_stream_equal = (
        replay_projections[0]["projected_stream"].read_bytes()
        == replay_projections[1]["projected_stream"].read_bytes()
    )
    projection_manifest_equal = (
        replay_projections[0]["projection_manifest"].read_bytes()
        == replay_projections[1]["projection_manifest"].read_bytes()
    )
    if not projection_stream_equal or not projection_manifest_equal:
        raise RuntimeError("projection replay is not deterministic")
    replay_source_file.unlink()

    recorder_visible_root = replay_projections[0]["projected_stream"].parent
    recorder_replays: list[dict[str, Any]] = []
    for run_name in ("RUN_1", "RUN_2"):
        run_output = replay_root / run_name / "RECORDER"
        audit_log = replay_root / run_name / "recorder_open_audit.jsonl"
        result = run_command(
            recorder_command(
                projected_root=recorder_visible_root,
                output_dir=run_output,
                audit_log=audit_log,
            ),
            ROOT,
        )
        write_text(
            replay_root / run_name / "recorder_stdout_stderr.txt",
            result.stdout + result.stderr,
        )
        if result.returncode != 0:
            raise RuntimeError(f"{run_name} recorder replay failed")
        recorder_replays.append(
            {
                "run": run_name,
                "capture": run_output / "capture.jsonl",
                "cursor": run_output / "cursor.json",
                "manifest": run_output / "manifest.json",
                "audit_log": audit_log,
                "stdout": result.stdout,
            }
        )
    replay_checks = {
        "projected_stream_byte_equal": projection_stream_equal,
        "projection_manifest_byte_equal": projection_manifest_equal,
        "recorder_capture_byte_equal": recorder_replays[0]["capture"].read_bytes()
        == recorder_replays[1]["capture"].read_bytes(),
        "recorder_cursor_byte_equal": recorder_replays[0]["cursor"].read_bytes()
        == recorder_replays[1]["cursor"].read_bytes(),
        "recorder_manifest_byte_equal": recorder_replays[0]["manifest"].read_bytes()
        == recorder_replays[1]["manifest"].read_bytes(),
        "replay_source_removed_before_recorder": not replay_source_file.exists(),
    }
    if not all(replay_checks.values()):
        raise RuntimeError("full replay is not deterministic")

    cases = load_json(ROOT / "fixtures" / "projection_cases.json")
    canaries = cases["canary_markers"]
    canary_hits = scan_canaries(output_root, canaries)
    if canary_hits:
        raise RuntimeError("synthetic canary crossed an output boundary")

    audit_text = final_audit.read_text(encoding="utf-8")
    recorder_process = json.loads(final_consume.stdout)
    raw_source_root = ROOT / "fixtures"
    raw_source_path_in_arguments = any(
        path_targets_owner_source(
            value, base=ROOT, owner_source_root=raw_source_root
        )
        for value in final_recorder_argv
    )
    consumer_tree_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(final_projected.rglob("*"))
        if path.is_file()
    )
    privacy = {
        "schema": "uos.owner_projection_privacy_evidence.v1",
        "canary_count": len(canaries),
        "canary_hits": [],
        "consumer_output_scanned": True,
        "consumer_open_audit_scanned": True,
        "projection_contract_validated": recorder_process[
            "projection_contract_validated"
        ],
        "raw_source_path_in_arguments": raw_source_path_in_arguments,
        "raw_source_path_in_audit": audit_targets_owner_source(
            audit_text, base=ROOT, owner_source_root=raw_source_root
        ),
        "resolved_path_probe_passed": path_targets_owner_source(
            "uos-metadata-projection-prototype/fixtures/../fixtures/"
            "synthetic_observation_runs.jsonl",
            base=WORKSPACE,
            owner_source_root=raw_source_root,
        ),
        "source_locator_in_consumer_tree": '"source_locator"'
        in consumer_tree_text,
        "source_file_sha256_in_consumer_tree": '"source_file_sha256"'
        in consumer_tree_text,
        "owner_manifest_outside_consumer_tree": not final_manifest.is_relative_to(
            final_projected
        ),
        "owner_cursor_outside_consumer_tree": not final_cursor.is_relative_to(
            final_projected
        ),
        "source_removed_before_recorder_in_replay": replay_checks[
            "replay_source_removed_before_recorder"
        ],
        "os_level_security_isolation_claimed": False,
        "process_model": "two independent Python subprocesses under the same Windows user",
    }
    if (
        raw_source_path_in_arguments
        or privacy["raw_source_path_in_audit"]
        or privacy["source_locator_in_consumer_tree"]
        or privacy["source_file_sha256_in_consumer_tree"]
        or not privacy["owner_manifest_outside_consumer_tree"]
        or not privacy["owner_cursor_outside_consumer_tree"]
        or not privacy["resolved_path_probe_passed"]
    ):
        raise RuntimeError("owner/consumer path boundary failed")
    write_json(evidence_root / "PRIVACY_BOUNDARY.json", privacy)

    projected_events = json_lines(
        final_projected / "observation_runs.projected.jsonl"
    )
    capture_records = json_lines(final_recorder / "capture.jsonl")
    expected_fields = set(load_json(ROOT / "owner_projector" / "allowlist.json")[
        "allowed_fields"
    ])
    field_sets_correct = all(
        set(event["metadata"]) == expected_fields for event in projected_events
    )
    if not field_sets_correct:
        raise RuntimeError("projected field set differs from the frozen allowlist")

    replay_record = {
        "schema": "uos.owner_projection_replay_evidence.v1",
        "clock": FIXED_CLOCK,
        "checks": replay_checks,
        "hashes": {
            "projected_stream_run_1": sha256_file(
                replay_projections[0]["projected_stream"]
            ),
            "projected_stream_run_2": sha256_file(
                replay_projections[1]["projected_stream"]
            ),
            "projection_manifest_run_1": sha256_file(
                replay_projections[0]["projection_manifest"]
            ),
            "projection_manifest_run_2": sha256_file(
                replay_projections[1]["projection_manifest"]
            ),
            "recorder_capture_run_1": sha256_file(recorder_replays[0]["capture"]),
            "recorder_capture_run_2": sha256_file(recorder_replays[1]["capture"]),
            "recorder_cursor_run_1": sha256_file(recorder_replays[0]["cursor"]),
            "recorder_cursor_run_2": sha256_file(recorder_replays[1]["cursor"]),
            "recorder_manifest_run_1": sha256_file(recorder_replays[0]["manifest"]),
            "recorder_manifest_run_2": sha256_file(recorder_replays[1]["manifest"]),
        },
    }
    write_json(evidence_root / "DETERMINISTIC_REPLAY.json", replay_record)

    source_after = hash_files(ROOT, TRACKED_SOURCE_FILES)
    formal_after = hash_files(FORMAL_RECORDER, formal_files)
    if source_before != source_after:
        raise RuntimeError("prototype source changed during evidence run")
    if formal_before != formal_after:
        raise RuntimeError("formal Recorder source changed during evidence run")
    source_binding = {
        "schema": "uos.owner_projection_source_binding.v1",
        "attempt": args.attempt,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "prototype_files_before": source_before,
        "prototype_files_after": source_after,
        "prototype_hashes_stable": source_before == source_after,
        "formal_recorder_files_before": formal_before,
        "formal_recorder_files_after": formal_after,
        "formal_recorder_hashes_stable": formal_before == formal_after,
        "upstream_recorder_sha256": formal_before["recorder.py"],
        "isolated_recorder_sha256": sha256_file(
            ROOT / "recorder_consumer" / "recorder.py"
        ),
    }
    write_json(evidence_root / "SOURCE_BINDING.json", source_binding)
    source_binding_file_sha256 = sha256_file(
        evidence_root / "SOURCE_BINDING.json"
    )

    test_results = {
        "schema": "uos.owner_projection_test_results.v1",
        "original_recorder_expected": 44,
        "original_recorder_run_1": "PASS",
        "original_recorder_run_2": "PASS",
        "prototype_run_1": "PASS",
        "prototype_run_2": "PASS",
        "prototype_test_count": 40,
        "bound_runs": [
            {
                "name": record["name"],
                "exit_code": record["exit_code"],
                "source_hashes_stable": record["source_hashes_stable"],
            }
            for record in bound_runs
        ],
        "final_evidence": {
            "projected_event_count": len(projected_events),
            "recorder_capture_count": len(capture_records),
            "allowlist_fields": sorted(expected_fields),
            "field_sets_exact": field_sets_correct,
            "canary_hits": len(canary_hits),
        },
    }
    write_json(evidence_root / "TEST_RESULTS.json", test_results)
    write_json(
        evidence_root / "RUN_SUMMARY.json",
        {
            "schema": "uos.owner_projection_run_summary.v1",
            "attempt": args.attempt,
            "output_root": str(output_root.relative_to(WORKSPACE)),
            "verdict": "UOS_SYNTHETIC_PROJECTION_PROTOTYPE_PASS",
            "real_metadata_pilot_go": False,
            "source_binding_canonical_json_sha256": sha256_bytes(
                canonical_json(source_binding)
            ),
            "source_binding_file_sha256": source_binding_file_sha256,
            "privacy_boundary_sha256": sha256_bytes(canonical_json(privacy)),
            "deterministic_replay_sha256": sha256_bytes(
                canonical_json(replay_record)
            ),
            "test_results_sha256": sha256_bytes(canonical_json(test_results)),
        },
    )
    print(
        json.dumps(
            {
                "status": "PASS",
                "attempt": args.attempt,
                "output_root": str(output_root),
                "projected_events": len(projected_events),
                "capture_records": len(capture_records),
                "canary_hits": len(canary_hits),
                "replay_checks": replay_checks,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
