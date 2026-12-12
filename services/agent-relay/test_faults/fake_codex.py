#!/usr/bin/env python3
"""Deterministic provider shim for Relay fault-path tests."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def main() -> int:
    output = None
    argv = sys.argv[1:]
    if "--version" in argv:
        print("fake-codex 0")
        return 0
    delay = os.environ.get("RELAY_FAKE_CODEX_SLEEP_SECONDS")
    if delay:
        time.sleep(float(delay))
    if "--output-last-message" in argv:
        index = argv.index("--output-last-message")
        if index + 1 < len(argv):
            output = Path(argv[index + 1])
    readme = Path.cwd() / "README.md"
    if readme.exists():
        readme.write_text(
            readme.read_text(encoding="utf-8")
            + "\nFault-path deterministic implementation marker.\n",
            encoding="utf-8",
        )
    ignored_file = os.environ.get("RELAY_FAKE_IGNORED_FILE")
    if ignored_file:
        ignored_path = Path.cwd() / ignored_file
        ignored_path.parent.mkdir(parents=True, exist_ok=True)
        ignored_path.write_text(
            "ignored fixture content produced by fake Codex\n",
            encoding="utf-8",
        )
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("FAKE CODEX DONE\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
