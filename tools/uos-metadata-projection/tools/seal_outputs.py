#!/usr/bin/env python3
"""Build the final deterministic SHA-256 ledger for the prototype package."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


EXCLUDED_RELATIVE = {
    "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/SHA256SUMS.txt",
    "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/EVIDENCE/PACKAGE_VERIFICATION.json",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def included(workspace: Path, path: Path) -> bool:
    relative = path.relative_to(workspace).as_posix()
    if relative in EXCLUDED_RELATIVE:
        return False
    if "__pycache__" in path.parts or path.suffix == ".pyc":
        return False
    if relative.startswith("uos-metadata-projection-prototype/output/"):
        return False
    if relative.startswith(
        "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/_archive/"
    ):
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    output_root = args.output_root.resolve()
    workspace = output_root.parents[1]
    roots = [
        workspace / "uos-metadata-projection-prototype",
        output_root,
    ]
    paths: list[Path] = []
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and included(workspace, path):
                paths.append(path)
    ledger = output_root / "SHA256SUMS.txt"
    lines = [
        f"{sha256_file(path)} *{path.relative_to(workspace).as_posix()}"
        for path in sorted(paths, key=lambda item: item.relative_to(workspace).as_posix())
    ]
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(
        f"PASS files={len(lines)} sha256={sha256_file(ledger)} ledger={ledger}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
