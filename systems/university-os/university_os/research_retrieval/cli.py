"""Command-line interface for the deterministic RQ3 retrieval pilot."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .download import download_longmemeval_s, download_preflight
from .runner import build_preflight, run_fixture_experiment, run_main_experiment


def _print(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m university_os.research_retrieval.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    fixture = commands.add_parser("test-fixtures", help="run TEST_ONLY synthetic fixture")
    fixture.add_argument("--fixture", required=True)
    fixture.add_argument("--output", required=True)
    fixture.add_argument("--protocol")
    fixture.add_argument("--budget", type=int, default=None)
    fixture.add_argument("--folds", type=int, default=None)

    preflight = commands.add_parser("preflight", help="validate readiness without downloading")
    preflight.add_argument("--dataset")
    preflight.add_argument("--output", required=True)
    preflight.add_argument("--protocol")

    plan = commands.add_parser("download-plan", help="report disk/network requirements only")
    plan.add_argument("--destination", required=True)

    download = commands.add_parser("download-s", help="download the approved LongMemEval-S snapshot")
    download.add_argument("--destination", required=True)
    download.add_argument("--approve-token", required=True)

    run = commands.add_parser("run", help="run the approved real-benchmark protocol")
    run.add_argument("--dataset", required=True)
    run.add_argument("--protocol", required=True)
    run.add_argument("--output", required=True)
    run.add_argument("--approve-token", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "test-fixtures":
            result = run_fixture_experiment(
                dataset_path=Path(args.fixture),
                output_root=Path(args.output),
                protocol_path=Path(args.protocol) if args.protocol else None,
                budget=args.budget,
                fold_count=args.folds,
            )
            _print({
                "ok": True,
                "mode": "TEST_ONLY_SYNTHETIC_FIXTURE",
                "result_status": result["result_status"],
                "run_dir": result["run_dir"],
                "metrics_by_method": result["metrics_by_method"],
            })
            return 0
        if args.command == "preflight":
            result = build_preflight(
                dataset_path=args.dataset,
                output_path=Path(args.output),
                protocol_path=Path(args.protocol) if args.protocol else None,
            )
            _print({"ok": True, **result})
            return 0
        if args.command == "download-plan":
            _print({"ok": True, **download_preflight(Path(args.destination))})
            return 0
        if args.command == "download-s":
            _print({
                "ok": True,
                **download_longmemeval_s(
                    Path(args.destination),
                    approval_token=args.approve_token,
                ),
            })
            return 0
        if args.command == "run":
            result = run_main_experiment(
                dataset_path=Path(args.dataset),
                output_root=Path(args.output),
                protocol_path=Path(args.protocol),
                approval_token=args.approve_token,
            )
            _print({
                "ok": True,
                "result_status": result["result_status"],
                "run_dir": result["run_dir"],
                "paired_primary_ci": result["paired_primary_ci"],
                "paired_recall20_ci": result["paired_recall20_ci"],
            })
            return 0
    except PermissionError as exc:
        _print({"ok": False, "code": "APPROVAL_REQUIRED", "error": str(exc)})
        return 2
    except (ValueError, FileNotFoundError, OSError, RuntimeError) as exc:
        _print({"ok": False, "code": "PREFLIGHT_OR_RUN_ERROR", "error": str(exc)})
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
