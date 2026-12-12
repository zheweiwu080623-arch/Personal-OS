"""Verify the live G2-R2 retrieval-readiness state without executing a run."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from university_os.research import ResearchWorkspace, _validate_state  # noqa: E402


WORKSPACE = REPO.parent
DATA_DIR = REPO / "personal"
OUTPUT = WORKSPACE / "outputs" / "POS-RESEARCH-G2-R2-2026-11-22"
PROTOCOL_PATH = OUTPUT / "EXPERIMENT_PROTOCOL_G2R2_V3.md"
PREFLIGHT_PATH = OUTPUT / "BENCHMARK_ACQUISITION_PREFLIGHT.json"
RESULT_PATH = OUTPUT / "READINESS_VERIFICATION.json"
EXPORT_DIR = Path.home() / "Desktop" / "Learning Exports" / "Research"
DATASET_DIR = WORKSPACE / "cairn" / "data" / "research-datasets"

EXPECTED_PROTOCOL_HASH = (
    "C125AC4B686D8C367BA68F16B35F2D26738E6F703A009255A4422ED6EA305FED"
)
EXPECTED_DATASET_HASH = (
    "D6F21EA9D60A0D56F34A05B609C79C88A451D2AE03597821EA3D5A9678C3A442"
)
EXPECTED_DATASET_ID = "rdata_d9685dcd3ca3"
EXPECTED_MEMO_ID = "rmemo_532e64dd1b04"
EXPECTED_PUBLICATION_ID = "rpub_8e56b2d04d43"
EXPECTED_PDF_HASH = (
    "775AE3B723B35B3E7939C666C2E6AF57BFC2E137A6F8B5ED5013D928DFA4E2C9"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def main() -> int:
    state = ResearchWorkspace(DATA_DIR).state()
    _validate_state(state)
    project = next(
        row
        for row in state["projects"]
        if row["title"] == "Agent Memory & Context Continuity"
    )
    protocol = next(
        row
        for row in state["protocols"]
        if row["id"] == "rprot_51102a7ff0d9"
    )
    dataset = next(
        row for row in state["datasets"] if row["id"] == EXPECTED_DATASET_ID
    )
    memo = next(row for row in state["memos"] if row["id"] == EXPECTED_MEMO_ID)
    publication = next(
        row
        for row in state["publications"]
        if row["id"] == EXPECTED_PUBLICATION_ID
    )
    pdf_path = EXPORT_DIR / publication["file_name"]
    preflight = json.loads(PREFLIGHT_PATH.read_text(encoding="utf-8"))
    completed_runs = [
        row
        for row in state["runs"]
        if str(row.get("status") or "").upper() == "COMPLETED"
    ]
    dataset_files = []
    if DATASET_DIR.exists():
        dataset_files = [
            str(path.relative_to(WORKSPACE)).replace("\\", "/")
            for path in DATASET_DIR.rglob("*")
            if path.is_file()
            and (
                path.name.lower().startswith("longmemeval_s_cleaned")
                or path.name.lower().startswith("longmemeval_m")
                or path.name.lower().startswith("longmemeval_v2")
            )
        ]

    checks = {
        "state_schema_valid": True,
        "project_stage_method_design": project["stage"] == "METHOD_DESIGN",
        "project_maturity_literature_supported": (
            project["maturity"] == "LITERATURE_SUPPORTED"
        ),
        "protocol_v3": int(protocol["version"]) == 3,
        "protocol_draft": protocol["status"] == "DRAFT",
        "implementation_ready": (
            protocol["implementation_status"] == "IMPLEMENTATION_READY"
        ),
        "waiting_for_dataset_approval": (
            protocol["preflight_status"] == "WAITING_FOR_DATASET_APPROVAL"
            and protocol["dataset_gate"] == "WAITING_FOR_DATASET_APPROVAL"
        ),
        "protocol_hash_matches_file": (
            protocol["protocol_hash"] == EXPECTED_PROTOCOL_HASH
            and PROTOCOL_PATH.is_file()
            and sha256(PROTOCOL_PATH) == EXPECTED_PROTOCOL_HASH
        ),
        "offline_tests_15_pass": (
            protocol["implementation_metadata"]["offline_tests"]["status"] == "PASS"
            and protocol["implementation_metadata"]["offline_tests"]["total"] == 15
            and protocol["implementation_metadata"]["offline_tests"][
                "scientific_result"
            ]
            is False
        ),
        "dataset_ref_frozen": protocol["dataset_ref"] == EXPECTED_DATASET_ID,
        "dataset_metadata_only": dataset["source_state"] == "METADATA_RETRIEVED",
        "dataset_hash_frozen": EXPECTED_DATASET_HASH in json.dumps(
            protocol, ensure_ascii=False
        ).upper(),
        "preflight_no_download": (
            preflight["dataset"]["downloaded"] is False
            and preflight["dataset"]["verified"] is False
        ),
        "no_large_dataset_file": not dataset_files,
        "no_completed_real_run": not completed_runs,
        "run_registry_only_planned": (
            len(state["runs"]) == 1 and state["runs"][0]["status"] == "PLANNED"
        ),
        "memo_v7_latest": memo["version"] == 7,
        "publication_matches_memo": publication["memo_id"] == memo["id"],
        "pdf_exists": pdf_path.is_file(),
        "pdf_hash_matches": (
            pdf_path.is_file() and sha256(pdf_path) == EXPECTED_PDF_HASH
        ),
        "publication_hash_matches": (
            publication["file_sha256"] == EXPECTED_PDF_HASH
        ),
        "paid_calls_zero": (
            preflight["paid_api_calls"] == 0
            and preflight["model_calls"] == 0
            and preflight["external_gpu_calls"] == 0
        ),
    }

    result = {
        "schema": "uos.research.g2r2-readiness-verification.v1",
        "project": {
            "id": project["id"],
            "stage": project["stage"],
            "maturity": project["maturity"],
            "next_action": project["next_action"],
        },
        "protocol": {
            "id": protocol["id"],
            "version": protocol["version"],
            "status": protocol["status"],
            "implementation_status": protocol["implementation_status"],
            "preflight_status": protocol["preflight_status"],
            "dataset_gate": protocol["dataset_gate"],
            "protocol_hash": protocol["protocol_hash"],
            "offline_tests": protocol["implementation_metadata"]["offline_tests"],
        },
        "dataset": {
            "id": dataset["id"],
            "title": dataset["title"],
            "source_state": dataset["source_state"],
            "expected_sha256": EXPECTED_DATASET_HASH,
            "download_gate": dataset["download_gate"],
            "matching_files_present": dataset_files,
        },
        "run_registry": {
            "total": len(state["runs"]),
            "completed_real_runs": len(completed_runs),
        },
        "publication": {
            "memo_id": memo["id"],
            "memo_version": memo["version"],
            "publication_id": publication["id"],
            "file_name": publication["file_name"],
            "sha256": publication["file_sha256"],
            "size_bytes": publication["size_bytes"],
        },
        "checks": checks,
        "ok": all(checks.values()),
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
