"""Fetch bounded public sources for G2-R1.

Writes only to Cairn's research-source cache. It does not import records into
University OS, execute an experiment, call a model provider, or download the
large LongMemEval S/M files.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader


WORKSPACE = Path(__file__).resolve().parents[4]
R0_ROOT = WORKSPACE / "cairn" / "data" / "research-sources" / "agent-memory-2026-11-22"
R1_ROOT = WORKSPACE / "cairn" / "data" / "research-sources" / "agent-memory-2026-11-22-r1"
ORACLE_PATH = WORKSPACE / "cairn" / "data" / "research-datasets" / "longmemeval-oracle" / "longmemeval_oracle.json"

EXISTING_IDS = [
    "2310.08560",
    "2410.10813",
    "2502.12110",
    "2504.19413",
    "2611.25123",
    "2611.26427",
    "2611.25407",
]
NEW_ARXIV_IDS = [
    "2608.15008",
    "2604.20006",
    "2608.29606",
    "2602.11243",
    "2605.12493",
    "2610.35089",
]
ALL_IDS = EXISTING_IDS + NEW_ARXIV_IDS

NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

STATUS_OVERRIDES = {
    "2310.08560": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2310.08560",
    },
    "2410.10813": {
        "publication_status": "PEER_REVIEWED_PUBLISHED",
        "venue": "ICLR 2025",
        "status_evidence_url": "https://arxiv.org/abs/2410.10813",
    },
    "2502.12110": {
        "publication_status": "ACCEPTED_CONFERENCE",
        "venue": "NeurIPS 2025",
        "status_evidence_url": "https://arxiv.org/abs/2502.12110",
    },
    "2504.19413": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2504.19413",
    },
    "2611.25123": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2611.25123",
    },
    "2611.26427": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2611.26427",
    },
    "2611.25407": {
        "publication_status": "UNDER_REVIEW",
        "venue": "ICLR 2027 submission (under review)",
        "status_evidence_url": "https://arxiv.org/abs/2611.25407",
    },
    "2608.15008": {
        "publication_status": "ACCEPTED_CONFERENCE",
        "venue": "NeurIPS 2026 Evaluations and Datasets Track",
        "status_evidence_url": "https://arxiv.org/abs/2608.15008",
    },
    "2604.20006": {
        "publication_status": "PEER_REVIEWED_PUBLISHED",
        "venue": "Findings of ACL 2026",
        "status_evidence_url": "https://aclanthology.org/2026.findings-acl.1337/",
        "doi": "10.18653/v1/2026.findings-acl.1337",
        "acl_url": "https://aclanthology.org/2026.findings-acl.1337/",
    },
    "2608.29606": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2608.29606",
    },
    "2602.11243": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2602.11243",
    },
    "2605.12493": {
        "publication_status": "PREPRINT",
        "venue": "",
        "status_evidence_url": "https://arxiv.org/abs/2605.12493",
    },
    "2610.35089": {
        "publication_status": "PEER_REVIEWED_PUBLISHED",
        "venue": "Vicinagearth 3, 15 (2026)",
        "status_evidence_url": "https://doi.org/10.1007/s44336-026-00044-1",
        "doi": "10.1007/s44336-026-00044-1",
    },
}


class WarningCollector(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record):
        message = record.getMessage()
        if message not in self.messages:
            self.messages.append(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def fetch(url: str, *, timeout: int = 90, headers: dict | None = None) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Cairn-Research/1.1 (+local research workspace)",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_json(url: str, *, timeout: int = 60):
    return json.loads(fetch(url, timeout=timeout).decode("utf-8"))


def fetch_with_retry(urls: list[str], *, timeout: int = 120) -> tuple[bytes, str]:
    errors = []
    for url in urls:
        for attempt in range(2):
            try:
                return fetch(url, timeout=timeout), url
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{url} attempt {attempt + 1}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(errors))


def arxiv_metadata() -> list[dict]:
    query = urllib.parse.urlencode({
        "id_list": ",".join(ALL_IDS),
        "max_results": len(ALL_IDS) + 2,
    })
    payload, used_url = fetch_with_retry([
        f"https://export.arxiv.org/api/query?{query}",
        f"http://export.arxiv.org/api/query?{query}",
    ], timeout=60)
    root = ET.fromstring(payload.decode("utf-8"))
    rows = []
    for entry in root.findall("a:entry", NS):
        versioned_id = entry.findtext("a:id", default="", namespaces=NS).rsplit("/", 1)[-1]
        match = re.match(r"^(\d{4}\.\d{4,5})(v\d+)?$", versioned_id)
        if not match:
            continue
        arxiv_id, version = match.group(1), match.group(2) or "v1"
        pdf_url = next(
            (
                link.get("href")
                for link in entry.findall("a:link", NS)
                if link.get("title") == "pdf"
            ),
            f"https://arxiv.org/pdf/{versioned_id}.pdf",
        )
        override = STATUS_OVERRIDES.get(arxiv_id, {})
        rows.append({
            "arxiv_id": arxiv_id,
            "arxiv_version": version,
            "arxiv_versioned_id": versioned_id,
            "title": " ".join(entry.findtext("a:title", default="", namespaces=NS).split()),
            "authors": [
                author.findtext("a:name", default="", namespaces=NS)
                for author in entry.findall("a:author", NS)
            ],
            "published": entry.findtext("a:published", default="", namespaces=NS),
            "updated": entry.findtext("a:updated", default="", namespaces=NS),
            "abstract": " ".join(entry.findtext("a:summary", default="", namespaces=NS).split()),
            "url": f"https://arxiv.org/abs/{versioned_id}",
            "pdf_url": pdf_url,
            "comment": " ".join(entry.findtext("arxiv:comment", default="", namespaces=NS).split()),
            "journal_ref": entry.findtext("arxiv:journal_ref", default="", namespaces=NS),
            "doi": entry.findtext("arxiv:doi", default="", namespaces=NS),
            **override,
            "metadata_source_url": used_url,
        })
    order = {value: index for index, value in enumerate(ALL_IDS)}
    rows.sort(key=lambda row: order.get(row["arxiv_id"], 999))
    return rows


def download_and_extract(rows: list[dict]) -> list[dict]:
    paper_dir = R1_ROOT / "new-papers"
    text_dir = R1_ROOT / "new-text"
    paper_dir.mkdir(parents=True, exist_ok=True)
    text_dir.mkdir(parents=True, exist_ok=True)

    collector = WarningCollector()
    logging.getLogger().addHandler(collector)
    logging.getLogger().setLevel(logging.WARNING)

    manifest = []
    for row in rows:
        slug = row["arxiv_versioned_id"].replace(".", "-")
        pdf_path = paper_dir / f"{slug}.pdf"
        if row["arxiv_id"] == "2604.20006":
            pdf_url = "https://aclanthology.org/2026.findings-acl.1337.pdf"
        else:
            pdf_url = row["pdf_url"]
        if not pdf_path.is_file():
            payload, used_url = fetch_with_retry(
                [pdf_url, pdf_url.replace("https://", "http://")],
                timeout=180,
            )
            pdf_path.write_bytes(payload)
            row["pdf_retrieval_url"] = used_url
        else:
            row["pdf_retrieval_url"] = pdf_url

        collector.messages.clear()
        try:
            reader = PdfReader(str(pdf_path))
            pages = [page.extract_text() or "" for page in reader.pages]
            extraction_state = "PARSED"
        except Exception as exc:  # noqa: BLE001
            reader = None
            pages = []
            extraction_state = "FULL_TEXT_RETRIEVED"
            row["extraction_error"] = f"{type(exc).__name__}: {exc}"

        full_text = "\n\n".join(
            f"=== PAGE {index} ===\n{text}"
            for index, text in enumerate(pages, start=1)
        )
        text_path = text_dir / f"{slug}.txt"
        text_path.write_text(full_text, encoding="utf-8")
        manifest.append({
            **row,
            "owner": "CAIRN",
            "source_state": "INSPECTED",
            "extraction_state": extraction_state,
            "pdf_path": str(pdf_path.relative_to(WORKSPACE)),
            "text_path": str(text_path.relative_to(WORKSPACE)),
            "pdf_sha256": sha256(pdf_path),
            "text_sha256": sha256(text_path),
            "page_count": len(reader.pages) if reader is not None else 0,
            "text_chars": len(full_text),
            "extraction_warnings": list(collector.messages),
            "inspected_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        })

    logging.getLogger().removeHandler(collector)
    return manifest


def benchmark_audit() -> dict:
    v1_repo = fetch_json(
        "https://hf-mirror.com/api/datasets/xiaowu0162/longmemeval-cleaned",
        timeout=45,
    )
    v2_repo = fetch_json(
        "https://hf-mirror.com/api/datasets/xiaowu0162/longmemeval-v2",
        timeout=45,
    )
    v1_tree = fetch_json(
        "https://hf-mirror.com/api/datasets/xiaowu0162/longmemeval-cleaned/tree/main?recursive=true&expand=true",
        timeout=45,
    )
    v2_tree = fetch_json(
        "https://hf-mirror.com/api/datasets/xiaowu0162/longmemeval-v2/tree/main?recursive=true&expand=true",
        timeout=45,
    )

    v1_files = {
        row["path"]: {
            "size_bytes": row.get("size"),
            "lfs_sha256": (row.get("lfs") or {}).get("oid"),
            "type": row.get("type"),
        }
        for row in v1_tree
    }
    v2_files = {
        row["path"]: {
            "size_bytes": row.get("size"),
            "lfs_sha256": (row.get("lfs") or {}).get("oid"),
            "type": row.get("type"),
        }
        for row in v2_tree
    }

    oracle = json.loads(ORACLE_PATH.read_text(encoding="utf-8"))
    question_types = Counter(str(row.get("question_type") or "UNKNOWN") for row in oracle)
    oracle_sessions = [len(row.get("haystack_sessions") or []) for row in oracle]

    v2_root = R1_ROOT / "longmemeval-v2-metadata"
    v2_root.mkdir(parents=True, exist_ok=True)
    selected_v2 = [
        "README.md",
        "DATA_CARD.md",
        "SCHEMA.md",
        "checksums.sha256",
        "LICENSE",
        "questions.jsonl",
        "haystacks/lme_v2_small.json",
        "haystacks/lme_v2_medium.json",
    ]
    for relative in selected_v2:
        target = v2_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            payload, _ = fetch_with_retry([
                f"https://hf-mirror.com/datasets/xiaowu0162/longmemeval-v2/resolve/main/{relative}",
            ], timeout=120)
            target.write_bytes(payload)

    v2_questions = [
        json.loads(line)
        for line in (v2_root / "questions.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    v2_types = Counter(str(row.get("question_type") or "UNKNOWN") for row in v2_questions)
    v2_domains = Counter(str(row.get("domain") or "UNKNOWN") for row in v2_questions)
    small_haystacks = json.loads((v2_root / "haystacks/lme_v2_small.json").read_text(encoding="utf-8"))
    medium_haystacks = json.loads((v2_root / "haystacks/lme_v2_medium.json").read_text(encoding="utf-8"))
    small_counts = [len(value) for value in small_haystacks.values()]
    medium_counts = [len(value) for value in medium_haystacks.values()]

    return {
        "schema": "cairn.research.g2-r1-benchmark-audit.v1",
        "checked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "longmemeval_v1": {
            "dataset_id": "xiaowu0162/longmemeval-cleaned",
            "snapshot_sha": v1_repo.get("sha"),
            "last_modified": v1_repo.get("lastModified"),
            "license": "MIT",
            "license_evidence": "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/raw/main/README.md",
            "github": "https://github.com/xiaowu0162/LongMemEval",
            "github_license": "MIT",
            "paper": "arXiv:2410.10813v2 / ICLR 2025",
            "questions": 500,
            "question_types": dict(sorted(question_types.items())),
            "abstention_questions": sum(
                str(row.get("question_id") or "").endswith("_abs")
                for row in oracle
            ),
            "oracle_session_count": {
                "min": min(oracle_sessions),
                "median": statistics.median(oracle_sessions),
                "mean": round(statistics.mean(oracle_sessions), 3),
                "max": max(oracle_sessions),
                "frequency": dict(sorted(Counter(oracle_sessions).items())),
            },
            "files": {
                name: v1_files.get(name)
                for name in (
                    "longmemeval_oracle.json",
                    "longmemeval_s_cleaned.json",
                    "longmemeval_m_cleaned.json",
                )
            },
            "download_policy": {
                "oracle": "LOCAL_SNAPSHOT_AVAILABLE",
                "s": "REMOTE_METADATA_ONLY_PENDING_USER_APPROVAL",
                "m": "REMOTE_METADATA_ONLY_PENDING_USER_APPROVAL",
            },
            "roles": {
                "oracle": "DIAGNOSTIC_OR_UPPER_BOUND_ONLY",
                "s": "CANDIDATE_PRIMARY_RETRIEVAL_BENCHMARK",
                "m": "CANDIDATE_STRESS_TEST_NOT_CURRENTLY_DOWNLOADED",
            },
        },
        "longmemeval_v2": {
            "dataset_id": "xiaowu0162/longmemeval-v2",
            "snapshot_sha": v2_repo.get("sha"),
            "last_modified": v2_repo.get("lastModified"),
            "license": "Apache-2.0",
            "license_evidence": "https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/raw/main/LICENSE",
            "github": "https://github.com/xiaowu0162/LongMemEval-V2",
            "github_license": "Apache-2.0",
            "paper": "arXiv:2605.12493v1 / work in progress",
            "questions": len(v2_questions),
            "question_types": dict(sorted(v2_types.items())),
            "domains": dict(sorted(v2_domains.items())),
            "files": {
                name: v2_files.get(name)
                for name in (
                    "questions.jsonl",
                    "haystacks/lme_v2_small.json",
                    "haystacks/lme_v2_medium.json",
                    "trajectories.jsonl",
                    "trajectory_screenshots/enterprise_screenshots_base.tar.gz",
                    "trajectory_screenshots/web_screenshots.tar.gz",
                )
            },
            "small_haystack": {
                "questions": len(small_counts),
                "min_trajectories": min(small_counts),
                "median_trajectories": statistics.median(small_counts),
                "max_trajectories": max(small_counts),
            },
            "medium_haystack": {
                "questions": len(medium_counts),
                "min_trajectories": min(medium_counts),
                "median_trajectories": statistics.median(medium_counts),
                "max_trajectories": max(medium_counts),
            },
            "downloaded_metadata_files": selected_v2,
            "excluded_large_files": [
                "trajectories.jsonl",
                "trajectory_screenshots/enterprise_screenshots_base.tar.gz",
                "trajectory_screenshots/web_screenshots.tar.gz",
            ],
            "classification": "NOT_FEASIBLE_CURRENTLY",
            "classification_reason": (
                "Requires roughly 1.2 GB trajectories plus 5.9 GB screenshot archives, "
                "a 9B fixed reader and an 8B embedding endpoint, and multimodal evaluation. "
                "The current laptop has one 8 GB GPU and no approved paid/cloud endpoint."
            ),
        },
        "local_hardware": {
            "cpu": "13th Gen Intel Core i9-13900H",
            "logical_processors": 20,
            "ram_gib": 31.7,
            "gpu": "NVIDIA RTX 2000 Ada Generation Laptop GPU",
            "vram_mib": 8188,
            "diagnostic_source": "Win32_Processor / Win32_VideoController / nvidia-smi",
        },
    }


def verify_existing_pdfs() -> list[dict]:
    rows = []
    papers = R0_ROOT / "papers"
    for pdf_path in sorted(papers.glob("*.pdf")):
        collector = WarningCollector()
        logging.getLogger().addHandler(collector)
        logging.getLogger().setLevel(logging.WARNING)
        try:
            reader = PdfReader(str(pdf_path))
            pages = [page.extract_text() or "" for page in reader.pages]
            error = ""
        except Exception as exc:  # noqa: BLE001
            reader = None
            pages = []
            error = f"{type(exc).__name__}: {exc}"
        rows.append({
            "file": pdf_path.name,
            "page_count": len(reader.pages) if reader is not None else 0,
            "text_chars": sum(len(page) for page in pages),
            "warnings": list(collector.messages),
            "error": error,
            "sha256": sha256(pdf_path),
        })
        logging.getLogger().removeHandler(collector)
    return rows


def main() -> int:
    R1_ROOT.mkdir(parents=True, exist_ok=True)
    metadata = arxiv_metadata()
    (R1_ROOT / "arxiv_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    new_rows = [row for row in metadata if row["arxiv_id"] in NEW_ARXIV_IDS]
    new_sources = download_and_extract(new_rows)
    existing_extraction = verify_existing_pdfs()
    benchmarks = benchmark_audit()
    audit = {
        "schema": "cairn.research.g2-r1-source-pack.v1",
        "owner": "CAIRN",
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "existing_literature_ids": EXISTING_IDS,
        "new_literature_ids": NEW_ARXIV_IDS,
        "all_paper_metadata": metadata,
        "existing_pdf_extraction_audit": existing_extraction,
        "new_paper_manifest": new_sources,
        "benchmark_audit": benchmarks,
        "constraints": {
            "paid_api_calls": 0,
            "model_calls": 0,
            "experiment_runs": 0,
            "longmemeval_s_downloaded": False,
            "longmemeval_m_downloaded": False,
            "longmemeval_v2_large_files_downloaded": False,
        },
    }
    (R1_ROOT / "manifest.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "ok": True,
        "metadata_papers": len(metadata),
        "new_full_texts": len(new_sources),
        "existing_extraction_audit": len(existing_extraction),
        "benchmark_snapshot": benchmarks["longmemeval_v1"]["snapshot_sha"],
        "v2_snapshot": benchmarks["longmemeval_v2"]["snapshot_sha"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
