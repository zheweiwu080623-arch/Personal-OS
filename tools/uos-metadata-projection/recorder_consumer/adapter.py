#!/usr/bin/env python3
"""Recorder consumer process for an owner-projected metadata stream."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any


EXPECTED_SCHEMA_SHA256 = (
    "3a0175ea7fc276dc87117aa957979f1c88cc453548d722c680608e7e25eea4a9"
)
EXPECTED_ALLOWLIST_SHA256 = (
    "d1ee1f8161bed143e189c82060ce1b77ca66a8689ce81707e6b80a5e9acecc03"
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_projected_consumer_contract(
    config: dict[str, Any], projected_root: Path
) -> Path:
    streams = config.get("streams")
    if not isinstance(streams, list) or len(streams) != 1:
        raise ValueError("consumer config must contain exactly one projected stream")
    stream = streams[0]
    if not isinstance(stream, dict):
        raise ValueError("consumer stream must be an object")
    if stream.get("adapter") != "owner_projected_uos_offset":
        raise ValueError("consumer rejects non-projected Recorder adapters")
    if stream.get("source_owner") != "university-os":
        raise ValueError("consumer source owner must be university-os")
    if stream.get("source_stream") != "observation_runs":
        raise ValueError("consumer source stream must be observation_runs")
    if stream.get("capture_mode") != "SOURCE_LOG":
        raise ValueError("consumer capture mode must be SOURCE_LOG")
    raw_path = stream.get("path")
    if not isinstance(raw_path, str) or Path(raw_path).is_absolute():
        raise ValueError("consumer stream path must be relative")
    stream_path = (projected_root / raw_path).resolve()
    try:
        stream_path.relative_to(projected_root)
    except ValueError as exc:
        raise ValueError("consumer stream path escapes the projected root") from exc
    marker = projected_root / ".synthetic-only"
    if (
        not marker.is_file()
        or marker.read_text(encoding="utf-8").strip()
        != "SYNTHETIC_OWNER_PROJECTED_STREAM"
    ):
        raise ValueError("consumer root is not a synthetic owner-projected stream")
    descriptor_path = projected_root / "projected_stream.descriptor.json"
    if not descriptor_path.is_file():
        raise ValueError("consumer projected-stream descriptor is missing")
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    expected_descriptor_keys = {
        "schema",
        "owner",
        "source_stream",
        "projected_stream",
        "projected_stream_sha256",
        "projected_event_count",
        "projection_schema",
        "projection_version",
        "schema_sha256",
        "allowlist_sha256",
        "completeness",
        "generated_at",
    }
    if set(descriptor) != expected_descriptor_keys:
        raise ValueError("consumer descriptor contains unapproved properties")
    if descriptor.get("schema") != "uos.owner_projected_stream_descriptor.v1":
        raise ValueError("consumer descriptor schema is invalid")
    if descriptor.get("owner") != "university-os":
        raise ValueError("consumer descriptor owner is invalid")
    if descriptor.get("source_stream") != "observation_runs.jsonl":
        raise ValueError("consumer descriptor stream is invalid")
    if descriptor.get("projected_stream") != raw_path:
        raise ValueError("consumer descriptor path does not match config")
    if descriptor.get("projection_schema") != "uos.owner_projection_event.v1":
        raise ValueError("consumer descriptor projection schema is invalid")
    if descriptor.get("projection_version") != "1.0.0":
        raise ValueError("consumer descriptor projection version is invalid")
    if descriptor.get("schema_sha256") != EXPECTED_SCHEMA_SHA256:
        raise ValueError("consumer descriptor schema hash is not frozen")
    if descriptor.get("allowlist_sha256") != EXPECTED_ALLOWLIST_SHA256:
        raise ValueError("consumer descriptor allowlist hash is not frozen")
    if not stream_path.is_file():
        raise ValueError("consumer projected stream is missing")
    stream_hash = _sha256_file(stream_path)
    if descriptor.get("projected_stream_sha256") != stream_hash:
        raise ValueError("consumer projected stream hash does not match descriptor")
    event_count = sum(
        1
        for line in stream_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if descriptor.get("projected_event_count") != event_count:
        raise ValueError("consumer projected event count does not match descriptor")
    return stream_path


def _load_recorder(path: Path):
    spec = importlib.util.spec_from_file_location("projected_recorder", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load isolated recorder copy")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _install_audit_log(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a", encoding="utf-8", buffering=1)

    def audit(event: str, args: tuple[Any, ...]) -> None:
        if event not in {"open", "os.rename", "os.remove", "os.replace"}:
            return
        safe_args: list[str | int | bool | None] = []
        for value in args[:3]:
            if isinstance(value, (str, int, bool)) or value is None:
                safe_args.append(value)
            else:
                safe_args.append(type(value).__name__)
        record = {"event": event, "args": safe_args}
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    sys.addaudithook(audit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projected-root", type=Path, required=True)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).with_name("recorder_config.json"),
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--audit-log", type=Path, default=None)
    parser.add_argument("--clock", default=None)
    parser.add_argument(
        "--dataset-id",
        default="ds_pos_uos_owner_projected_synthetic_v1",
    )
    parser.add_argument(
        "--dataset-name",
        default="Personal OS UOS Owner-Projected Metadata Synthetic Prototype",
    )
    args = parser.parse_args(argv)
    if args.audit_log is not None:
        _install_audit_log(args.audit_log.resolve())
    recorder_path = Path(__file__).with_name("recorder.py")
    recorder = _load_recorder(recorder_path)
    try:
        config = recorder.load_config(args.config)
        _validate_projected_consumer_contract(
            config, args.projected_root.resolve()
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(
            json.dumps(
                {
                    "status": "REJECTED_BEFORE_RECORDER_READ",
                    "error": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    instance = recorder.Recorder(
        source_root=args.projected_root,
        output_dir=args.output_dir,
        dataset_id=args.dataset_id,
        dataset_name=args.dataset_name,
        clock=args.clock,
    )
    exit_code, manifest = instance.run(config["streams"])
    print(
        json.dumps(
            {
                "status": manifest["completeness"]["status"],
                "recorder_version": manifest["recorder_version"],
                "capture": str(instance.capture_path),
                "manifest": str(instance.manifest_path),
                "cursor": str(instance.cursor_path),
                "total_events": manifest["data_counts"]["total_events"],
                "failed_streams": manifest["completeness"]["failed_streams"],
                "projection_contract_validated": True,
                "accepted_adapter": "owner_projected_uos_offset",
                "pos_environment_keys": sorted(
                    key for key in os.environ if key.startswith("POS_")
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
