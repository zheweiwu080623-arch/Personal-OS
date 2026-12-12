from __future__ import annotations

import json
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PROJECTOR = ROOT / "owner_projector" / "projector.py"
RECORDER_ADAPTER = ROOT / "recorder_consumer" / "adapter.py"
SCHEMA = ROOT / "owner_projector" / "projection_schema.json"
ALLOWLIST = ROOT / "owner_projector" / "allowlist.json"
RECORDER_CONFIG = ROOT / "recorder_consumer" / "recorder_config.json"
FIXTURES = ROOT / "fixtures"
CANONICAL_SOURCE = FIXTURES / "synthetic_observation_runs.jsonl"
PROJECTION_CASES = FIXTURES / "projection_cases.json"
FIXED_CLOCK = "2026-11-15T14:00:00+00:00"


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AssertionError(f"expected JSON object: {path}")
    return value


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            value = json.loads(line)
            if not isinstance(value, dict):
                raise AssertionError(f"expected JSON object line: {path}")
            records.append(value)
    return records


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
            for record in records
        ),
        encoding="utf-8",
    )


def copy_canonical_source(source_root: Path) -> Path:
    source_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURES / ".synthetic-only", source_root / ".synthetic-only")
    target = source_root / "observation_runs.jsonl"
    shutil.copy2(CANONICAL_SOURCE, target)
    return target


def create_source(source_root: Path, records: list[dict[str, Any]]) -> Path:
    source_root.mkdir(parents=True, exist_ok=True)
    (source_root / ".synthetic-only").write_text(
        "SYNTHETIC_TEST_ONLY\n", encoding="utf-8"
    )
    target = source_root / "observation_runs.jsonl"
    write_jsonl(target, records)
    return target


def run_projector(
    *,
    source_root: Path,
    projected_dir: Path,
    cursor_path: Path,
    manifest_path: Path,
    evidence_dir: Path,
    allowlist: Path = ALLOWLIST,
    clock: str = FIXED_CLOCK,
) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(PROJECTOR),
        "--source-root",
        str(source_root),
        "--source-relative-path",
        "observation_runs.jsonl",
        "--projected-dir",
        str(projected_dir),
        "--cursor-path",
        str(cursor_path),
        "--manifest-path",
        str(manifest_path),
        "--evidence-dir",
        str(evidence_dir),
        "--schema",
        str(SCHEMA),
        "--allowlist",
        str(allowlist),
        "--clock",
        clock,
    ]
    return subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def run_recorder(
    *,
    projected_root: Path,
    output_dir: Path,
    audit_log: Path | None = None,
    clock: str = FIXED_CLOCK,
    config: Path = RECORDER_CONFIG,
) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(RECORDER_ADAPTER),
        "--projected-root",
        str(projected_root),
        "--config",
        str(config),
        "--output-dir",
        str(output_dir),
        "--clock",
        clock,
    ]
    if audit_log is not None:
        command.extend(["--audit-log", str(audit_log)])
    environment = os.environ.copy()
    for key in list(environment):
        if key.upper().startswith("POS_RAW"):
            environment.pop(key, None)
    return subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
        env=environment,
    )


def load_canary_values() -> list[str]:
    cases = read_json(PROJECTION_CASES)
    values = cases.get("canary_markers")
    if not isinstance(values, list) or not all(
        isinstance(value, str) for value in values
    ):
        raise AssertionError("projection_cases.json has no canary marker list")
    return values


def scan_for_values(root: Path, values: list[str]) -> list[str]:
    hits: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        for index, value in enumerate(values):
            if value.encode("utf-8") in data:
                hits.append(f"{path.relative_to(root).as_posix()}:#{index}")
    return hits


def make_allowlist_copy(path: Path, *, status: str) -> Path:
    value = read_json(ALLOWLIST)
    value["authorization"]["status"] = status
    write_json(path, value)
    return path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )


def refresh_projected_descriptor(projected_root: Path) -> None:
    stream = projected_root / "observation_runs.projected.jsonl"
    descriptor_path = projected_root / "projected_stream.descriptor.json"
    descriptor = read_json(descriptor_path)
    descriptor["projected_stream_sha256"] = sha256_bytes(stream.read_bytes())
    descriptor["projected_event_count"] = sum(
        1 for line in stream.read_text(encoding="utf-8").splitlines() if line.strip()
    )
    write_json(descriptor_path, descriptor)


def resign_projected_event(event: dict[str, Any]) -> None:
    metadata_digest = sha256_json(event["metadata"])
    event["metadata_digest"] = metadata_digest
    identity = {
        "owner": event["owner"],
        "source_stream": event["source_stream"],
        "source_record_id": event["source_record_id"],
        "source_revision": (
            {"kind": "SOURCE", "value": event["source_revision"]}
            if event["source_revision"] is not None
            else {"kind": "DERIVED", "value": metadata_digest}
        ),
        "metadata_digest": metadata_digest,
    }
    event["projection_event_id"] = "projev_" + sha256_json(identity)[:40]
