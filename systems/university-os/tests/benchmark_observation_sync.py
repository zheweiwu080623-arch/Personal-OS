"""Reproducible duplicate-only observation benchmark (synthetic, offline)."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import time
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from tests import fakes
from university_os import config, observations
from university_os.orchestrator import build_services


def main(count: int = 500) -> dict:
    with tempfile.TemporaryDirectory(
            prefix="uos-storage-bench-", dir=str(config.scratch_dir())) as tmp:
        data_dir = pathlib.Path(tmp)
        svc = build_services(data_dir, with_adapters=False)
        facts = [
            fakes.fake_git(
                f"sha-{idx}",
                f"benchmark commit {idx}",
                at=f"2026-10-30T{idx % 24:02d}:{idx % 60:02d}:00+00:00",
            )
            for idx in range(count)
        ]
        fixture = fakes.write_fixture(data_dir / "benchmark.json", facts)
        fakes.register_synthetic(svc, "git:benchmark", "GIT", fixture)

        first_start = time.perf_counter()
        first = observations.observe(svc, source_ids=["git:benchmark"])
        first_seconds = time.perf_counter() - first_start

        writes: list[tuple[str, int]] = []
        original = __import__("university_os.store", fromlist=["_write_json"])._write_json

        def spy(path, data):
            serialized = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            writes.append((pathlib.Path(path).name, len(serialized)))
            return original(path, data)

        second_start = time.perf_counter()
        with mock.patch("university_os.store._write_json", side_effect=spy):
            second = observations.observe(svc, source_ids=["git:benchmark"])
        second_seconds = time.perf_counter() - second_start
        return {
            "schema": "uos.storage_benchmark.v1",
            "items": count,
            "first": {
                "seconds": round(first_seconds, 4),
                "new_observations": first["new_count"],
                "duplicates": first["dedup_count"],
            },
            "duplicate_only": {
                "seconds": round(second_seconds, 4),
                "new_observations": second["new_count"],
                "duplicates": second["dedup_count"],
                "write_count": len(writes),
                "writes": [{"file": name, "bytes": size} for name, size in writes],
                "evidence_json_writes": sum(1 for name, _ in writes if name == "evidence.json"),
                "observations_json_writes":
                    sum(1 for name, _ in writes if name == "observations.json"),
            },
            "evidence_bytes": (data_dir / "store" / "evidence.json").stat().st_size,
            "observation_bytes": (data_dir / "store" / "observations.json").stat().st_size,
        }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
