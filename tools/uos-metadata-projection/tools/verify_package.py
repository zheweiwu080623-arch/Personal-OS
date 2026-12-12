#!/usr/bin/env python3
"""Verify the final SHA-256 ledger without modifying package inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--write-report", action="store_true")
    args = parser.parse_args()
    output_root = args.output_root.resolve()
    workspace = output_root.parents[1]
    ledger = output_root / "SHA256SUMS.txt"
    rows = []
    failures = []
    for line_number, line in enumerate(
        ledger.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        expected, raw_path = line.split(" *", 1)
        path = workspace / raw_path
        actual = sha256_file(path) if path.is_file() else None
        status = "PASS" if actual == expected else "FAIL"
        if status == "FAIL":
            failures.append(
                {
                    "line": line_number,
                    "path": raw_path,
                    "expected": expected,
                    "actual": actual,
                }
            )
        rows.append({"path": raw_path, "status": status})
    report = {
        "schema": "uos.owner_projection_package_verification.v1",
        "status": "PASS" if not failures else "FAIL",
        "entry_count": len(rows),
        "failure_count": len(failures),
        "failures": failures,
        "ledger_sha256": sha256_file(ledger),
    }
    if args.write_report:
        (output_root / "EVIDENCE" / "PACKAGE_VERIFICATION.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
