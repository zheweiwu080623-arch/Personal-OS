#!/usr/bin/env python3
"""Run the complete VS-01A offline suite and its exit-code matrix."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import validate_contracts as validator


def _capture_main(argv: list[str]) -> tuple[int, str]:
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = validator.main(argv)
    return result, output.getvalue()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--f1-package", required=True)
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--f1-derived-json")
    parser.add_argument("--f1-manifest-sha256")
    parser.add_argument("--f1-sums-sha256")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.f1_derived_json:
        derived = json.loads(Path(args.f1_derived_json).read_text(encoding="utf-8"))
        args.f1_manifest_sha256 = derived["derived_manifest_sha256"]
        args.f1_sums_sha256 = derived["derived_sums_sha256"]
    repo = Path(__file__).resolve().parents[1]
    report_dir = Path(args.report_dir).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)

    common = [
        "--fixtures",
        str(repo / "tests" / "fixtures"),
        "--f1-package",
        str(Path(args.f1_package).resolve()),
    ]
    if args.f1_manifest_sha256:
        common.extend(["--f1-manifest-sha256", args.f1_manifest_sha256])
    if args.f1_sums_sha256:
        common.extend(["--f1-sums-sha256", args.f1_sums_sha256])
    pass_code, pass_output = _capture_main(
        [
            "--contracts",
            str(repo / "contracts" / "v1"),
            *common,
            "--output",
            str(report_dir),
        ]
    )
    report_path = report_dir / "validator-result.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    normalized_bytes = (
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    normalized_sha256 = hashlib.sha256(normalized_bytes).hexdigest().upper()

    invalid_code, _ = _capture_main(
        [
            "--contracts",
            str(repo / "tests" / "fixtures" / "invalid"),
            *common,
        ]
    )
    unsupported_code, _ = _capture_main(
        [
            "--contracts",
            str(repo / "contracts" / "v1"),
            "--fixtures",
            str(repo / "tests" / "fixtures"),
            "--f1-package",
            str(report_dir / "missing-f1-package"),
        ]
    )
    with mock.patch.object(
        validator,
        "_load_json_file",
        side_effect=RuntimeError("synthetic internal failure"),
    ):
        internal_code, _ = _capture_main(
            [
                "--contracts",
                str(repo / "contracts" / "v1"),
                *common,
            ]
        )

    exit_matrix = {
        "PASS": {
            "expected": 0,
            "observed": pass_code,
            "status": "PASS" if pass_code == 0 else "FAIL",
        },
        "INVALID_INPUT_OR_CONTRACT": {
            "expected": 1,
            "observed": invalid_code,
            "status": "PASS" if invalid_code == 1 else "FAIL",
        },
        "INTERNAL_FAILURE": {
            "expected": 2,
            "observed": internal_code,
            "status": "PASS" if internal_code == 2 else "FAIL",
        },
        "UNSUPPORTED_OR_UNKNOWN": {
            "expected": 3,
            "observed": unsupported_code,
            "status": "PASS" if unsupported_code == 3 else "FAIL",
        },
    }
    suite_pass = (
        pass_code == 0
        and report.get("status") == "PASS"
        and len(report.get("fixtures", {}).get("cases", [])) == 33
        and len(report.get("errors", [])) == 0
        and all(row["status"] == "PASS" for row in exit_matrix.values())
        and report.get("network", {}).get("denied_attempts") == 0
        and pass_output.strip().startswith("{")
    )
    summary = {
        "suite": "personal-os.vs01a.acceptance-suite",
        "schema_version": 1,
        "status": "PASS" if suite_pass else "FAIL",
        "validator_exit_code": pass_code,
        "fixture_cases": len(report.get("fixtures", {}).get("cases", [])),
        "normalized_result_sha256": normalized_sha256,
        "exit_code_matrix": exit_matrix,
        "network_guard": report.get("network"),
        "f1_full_validator": report.get("f1_binding", {}).get(
            "full_f1_package_validator"
        ),
    }
    summary_path = report_dir / "acceptance-summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if suite_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
