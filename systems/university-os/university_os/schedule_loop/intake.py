"""Local text intake for the Mini Collaboration Loop.

Appends masked, hash-identified intake lines to a JSONL file. The runner
deduplicates by the line id, so re-adding the same text is a no-op.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import sys

INTAKE_SCHEMA = "personal-os.schedule-loop.intake.v1"
MAX_TEXT_CHARS = 2000


def intake_line(text: str, *, source: str = "cli", now=None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    cleaned = str(text or "").strip()
    if not cleaned:
        raise ValueError("intake text must not be empty")
    masked = cleaned[:MAX_TEXT_CHARS]
    return {
        "schema": INTAKE_SCHEMA,
        "id": "it_" + hashlib.sha256(masked.encode("utf-8")).hexdigest()[:24],
        "ts": now,
        "source": source,
        "text": masked,
    }


def append_line(path: pathlib.Path, line: dict) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    return path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="schedule-loop-intake")
    parser.add_argument("--intake", default=os.environ.get("SCHEDULE_LOOP_INTAKE_PATH"))
    parser.add_argument("--source", default="cli")
    parser.add_argument("--text", default="")
    parser.add_argument("--file", default="")
    args = parser.parse_args(argv)
    if not args.intake:
        raise SystemExit("--intake or SCHEDULE_LOOP_INTAKE_PATH is required")
    texts = []
    if args.text:
        texts.append(args.text)
    if args.file:
        texts.append(pathlib.Path(args.file).read_text(encoding="utf-8"))
    if not texts:
        raise SystemExit("--text or --file is required")
    target = pathlib.Path(args.intake)
    ids = []
    for text in texts:
        line = intake_line(text, source=args.source)
        append_line(target, line)
        ids.append(line["id"])
    print(json.dumps({"ok": True, "intake": str(target), "ids": ids}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
