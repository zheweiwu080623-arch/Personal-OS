"""Download the public LongMemEval oracle snapshot and record provenance."""
from __future__ import annotations

import hashlib
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parents[4]
ROOT = WORKSPACE / "cairn" / "data" / "research-datasets" / "longmemeval-oracle"
URL = (
    "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/"
    "resolve/main/longmemeval_oracle.json"
)
LICENSE_URL = "https://raw.githubusercontent.com/xiaowu0162/LongMemEval/main/LICENSE"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def fetch(url: str, timeout: int = 120) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Cairn-Research/1.0 (+local research workspace)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def main() -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    data_path = ROOT / "longmemeval_oracle.json"
    if not data_path.is_file():
        data_path.write_bytes(fetch(URL, timeout=240))
    license_path = ROOT / "LICENSE.txt"
    if not license_path.is_file():
        license_path.write_bytes(fetch(LICENSE_URL, timeout=45))
    rows = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("LongMemEval oracle root must be an array")
    schema = sorted(rows[0].keys()) if rows else []
    manifest = {
        "schema": "cairn.research.dataset-snapshot.v1",
        "dataset_id": "longmemeval-oracle-cleaned",
        "title": "LongMemEval cleaned oracle split",
        "source_url": URL,
        "repository_url": "https://github.com/xiaowu0162/LongMemEval",
        "license": "MIT",
        "license_url": LICENSE_URL,
        "version": "2025-09-cleaned; downloaded 2026-11-22",
        "snapshot_date": "2026-11-22",
        "sha256": sha256(data_path),
        "size_bytes": data_path.stat().st_size,
        "record_count": len(rows),
        "schema_fields": schema,
        "privacy_classification": "PUBLIC",
        "contains_personal_user_data": False,
        "notes": [
            "This is the oracle split, not the full LongMemEval_M history.",
            "Downloading the data does not approve or execute an experiment.",
        ],
        "recorded_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    (ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "ok": True,
        "records": len(rows),
        "sha256": manifest["sha256"],
        "manifest": str(ROOT / "manifest.json"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
