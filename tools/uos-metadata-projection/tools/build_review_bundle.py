#!/usr/bin/env python3
"""Create the frozen pre-review manifest for the synthetic prototype."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


OUTPUT_EXCLUDED_TOP_LEVEL = {
    "_archive",
    "SHA256SUMS.txt",
    "EVIDENCE/PACKAGE_VERIFICATION.json",
}
OUTPUT_EXCLUDED_DYNAMIC = {
    "EVIDENCE/DSH_REVIEW_RAW.ndjson",
    "EVIDENCE/DSH_REVIEW_STDERR.log",
    "EVIDENCE/DSH_REVIEW_PROCESS.json",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def include_path(workspace: Path, path: Path) -> bool:
    relative = path.relative_to(workspace).as_posix()
    if "__pycache__" in path.parts or path.suffix == ".pyc":
        return False
    if relative.startswith("uos-metadata-projection-prototype/output/"):
        return False
    if relative.startswith(
        "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/_archive/"
    ):
        return False
    if relative == (
        "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/"
        "EVIDENCE/REVIEW_BUNDLE.json"
    ):
        return False
    if relative in {
        "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/SHA256SUMS.txt",
        "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/EVIDENCE/PACKAGE_VERIFICATION.json",
    }:
        return False
    if relative.replace(
        "outputs/POS-DATA-UOS-OWNER-PROJECTION-PROTOTYPE-P1-R1/", ""
    ) in OUTPUT_EXCLUDED_DYNAMIC:
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    output_root = args.output_root.resolve()
    workspace = output_root.parents[1]
    prototype = workspace / "uos-metadata-projection-prototype"
    roots = [prototype, output_root]
    entries = []
    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.is_file() and include_path(workspace, path):
                entries.append(
                    {
                        "path": path.relative_to(workspace).as_posix(),
                        "sha256": sha256_file(path),
                        "bytes": path.stat().st_size,
                    }
                )
    identity = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    manifest = {
        "schema": "uos.owner_projection_review_bundle.v1",
        "status": "FROZEN_FOR_INDEPENDENT_READ_ONLY_REVIEW",
        "file_count": len(entries),
        "total_bytes": sum(int(entry["bytes"]) for entry in entries),
        "entries": entries,
        "manifest_sha256": hashlib.sha256(identity).hexdigest(),
        "exclusions": {
            "prototype_output": "manual preflight sample excluded from final review bundle",
            "output_archive": "superseded/failed attempts retained locally",
            "dsh_dynamic_transport": "created only as a consequence of the review",
            "checksum_and_verification_reports": "describe the final ledger",
        },
    }
    target = output_root / "EVIDENCE" / "REVIEW_BUNDLE.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": "PASS",
        "path": str(target),
        "file_count": manifest["file_count"],
        "manifest_sha256": manifest["manifest_sha256"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
