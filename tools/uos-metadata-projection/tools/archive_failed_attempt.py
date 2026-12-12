#!/usr/bin/env python3
"""Archive a failed synthetic evidence attempt without deleting its contents."""

from __future__ import annotations

import argparse
import shutil
from datetime import datetime, timezone
from pathlib import Path


ALLOWED_ATTEMPT_ENTRIES = {
    "EVIDENCE",
    "FINAL",
    "REPLAY_OUTPUT",
    "TEST_OUTPUT",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--label", default="failed")
    args = parser.parse_args()
    output_root = args.output_root.resolve()
    if not output_root.is_dir():
        raise SystemExit("output root does not exist")
    archive_parent = output_root / "_archive"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_label = "".join(
        character if character.isalnum() or character in {"-", "_"} else "-"
        for character in args.label
    ).strip("-") or "failed"
    destination = archive_parent / f"attempt-{args.attempt}-{safe_label}-{stamp}"
    entries = [
        child
        for child in sorted(output_root.iterdir())
        if child.name in ALLOWED_ATTEMPT_ENTRIES
    ]
    if entries:
        if destination.exists():
            raise SystemExit("archive destination already exists")
        destination.mkdir(parents=True, exist_ok=False)
        for child in entries:
            target = destination / child.name
            if target.exists():
                raise SystemExit(f"archive target already exists: {target}")
            shutil.move(str(child), str(target))
        print(destination)
        return 0
    raise SystemExit("no allowlisted failed-attempt entries were found")


if __name__ == "__main__":
    raise SystemExit(main())
