"""Integrity-checked, resumable LongMemEval-S acquisition gate."""
from __future__ import annotations

import json
import os
import shutil
import urllib.request
from pathlib import Path

from .config import EXPERIMENT_CONFIG
from .dataset import sha256_file


PRIMARY_URL = (
    "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/"
    f"resolve/{EXPERIMENT_CONFIG.dataset_snapshot}/{EXPERIMENT_CONFIG.dataset_file}"
)
FALLBACK_URL = (
    "https://hf-mirror.com/datasets/xiaowu0162/longmemeval-cleaned/"
    f"resolve/{EXPERIMENT_CONFIG.dataset_snapshot}/{EXPERIMENT_CONFIG.dataset_file}"
)
APPROVAL_TOKEN = f"APPROVE_G2R2_LONGMEMEVAL_S_{EXPERIMENT_CONFIG.dataset_sha256}"


def download_preflight(destination_dir: Path) -> dict:
    destination_dir = Path(destination_dir)
    free = shutil.disk_usage(destination_dir if destination_dir.exists() else destination_dir.parent).free
    reserve = 512 * 1024 * 1024
    return {
        "schema": "uos.research.longmemeval-s-download-preflight.v1",
        "dataset": EXPERIMENT_CONFIG.dataset_name,
        "snapshot": EXPERIMENT_CONFIG.dataset_snapshot,
        "file": EXPERIMENT_CONFIG.dataset_file,
        "expected_bytes": EXPERIMENT_CONFIG.dataset_bytes,
        "expected_sha256": EXPERIMENT_CONFIG.dataset_sha256,
        "license": EXPERIMENT_CONFIG.dataset_license,
        "destination": str(destination_dir),
        "free_bytes": free,
        "reserve_bytes": reserve,
        "sufficient_disk": free >= EXPERIMENT_CONFIG.dataset_bytes + reserve,
        "requires_approval_token": APPROVAL_TOKEN,
        "network_urls": [PRIMARY_URL, FALLBACK_URL],
    }


def verify_downloaded_file(path: Path, *, expected_size: int, expected_sha256: str) -> dict:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    size = path.stat().st_size
    if size != expected_size:
        raise ValueError(f"dataset size mismatch: expected {expected_size}, got {size}")
    digest = sha256_file(path)
    if digest != expected_sha256.upper():
        raise ValueError("dataset SHA-256 mismatch")
    return {"bytes": size, "sha256": digest}


def _download_once(url: str, part: Path, expected_size: int) -> None:
    offset = part.stat().st_size if part.exists() else 0
    if offset > expected_size:
        raise ValueError("partial download is larger than expected")
    if offset == expected_size:
        return
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Cairn-Research/1.2 (+local RQ3 pilot)",
            "Range": f"bytes={offset}-",
        },
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        status = getattr(response, "status", 200)
        if offset and status != 206:
            raise RuntimeError("server did not honor resume Range request")
        if status not in {200, 206}:
            raise RuntimeError(f"download returned HTTP {status}")
        mode = "ab" if offset and status == 206 else "wb"
        with part.open(mode) as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                handle.flush()


def download_longmemeval_s(
    destination_dir: Path,
    *,
    approval_token: str,
) -> dict:
    if approval_token != APPROVAL_TOKEN:
        raise PermissionError("exact user approval token is required")
    destination_dir = Path(destination_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    final = destination_dir / EXPERIMENT_CONFIG.dataset_file
    part = Path(str(final) + ".part")
    metadata = Path(str(final) + ".part.json")
    lock = Path(str(final) + ".lock")
    if final.exists():
        verified = verify_downloaded_file(
            final,
            expected_size=EXPERIMENT_CONFIG.dataset_bytes,
            expected_sha256=EXPERIMENT_CONFIG.dataset_sha256,
        )
        return {
            "status": "DATASET_ALREADY_VERIFIED",
            "path": str(final),
            **verified,
        }
    try:
        lock_handle = lock.open("x")
    except FileExistsError as exc:
        raise RuntimeError("another downloader process holds the acquisition lock") from exc
    try:
        preflight = download_preflight(destination_dir)
        if not preflight["sufficient_disk"]:
            raise OSError("insufficient free disk for dataset plus reserve")
        metadata.write_text(json.dumps({
            **preflight,
            "status": "DOWNLOADING",
            "started_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ).isoformat(),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        errors = []
        for url in (PRIMARY_URL, FALLBACK_URL):
            try:
                _download_once(url, part, EXPERIMENT_CONFIG.dataset_bytes)
                break
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{url}: {type(exc).__name__}: {exc}")
        else:
            raise RuntimeError("; ".join(errors))
        verified = verify_downloaded_file(
            part,
            expected_size=EXPERIMENT_CONFIG.dataset_bytes,
            expected_sha256=EXPERIMENT_CONFIG.dataset_sha256,
        )
        os.replace(part, final)
        result = {
            "status": "DATASET_VERIFIED",
            "path": str(final),
            **verified,
        }
        metadata.write_text(json.dumps({
            **preflight,
            **result,
            "finished_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ).isoformat(),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    finally:
        lock_handle.close()
        try:
            lock.unlink()
        except FileNotFoundError:
            pass
