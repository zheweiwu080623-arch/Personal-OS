"""Fetch and inspect bounded public Agent-memory papers for G2-R0.

This helper writes only into Cairn's research-source cache. It does not import
records into University OS and does not execute any research code.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader


WORKSPACE = Path(__file__).resolve().parents[4]
DATA_ROOT = WORKSPACE / "cairn" / "data" / "research-sources" / "agent-memory-2026-11-22"
IDS = [
    "2310.08560",
    "2410.10813",
    "2502.12110",
    "2504.19413",
    "2611.25123",
    "2611.26427",
    "2611.25407",
]
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def fetch(url: str, *, timeout: int = 90) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Cairn-Research/1.0 (+local research workspace)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def metadata() -> list[dict]:
    query = urllib.parse.urlencode({
        "id_list": ",".join(IDS),
        "max_results": len(IDS),
    })
    root = ET.fromstring(
        fetch(f"https://export.arxiv.org/api/query?{query}", timeout=60).decode("utf-8")
    )
    rows = []
    for entry in root.findall("a:entry", NS):
        url = entry.findtext("a:id", default="", namespaces=NS)
        versioned = url.rsplit("/", 1)[-1]
        base_id, version = (
            versioned.split("v", 1) if "v" in versioned else (versioned, "1")
        )
        pdf_url = next(
            (
                link.get("href")
                for link in entry.findall("a:link", NS)
                if link.get("title") == "pdf"
            ),
            f"https://arxiv.org/pdf/{versioned}",
        )
        rows.append({
            "arxiv_id": base_id,
            "arxiv_version": f"v{version}",
            "arxiv_versioned_id": versioned,
            "title": " ".join(
                entry.findtext("a:title", default="", namespaces=NS).split()
            ),
            "authors": [
                author.findtext("a:name", default="", namespaces=NS)
                for author in entry.findall("a:author", NS)
            ],
            "published": entry.findtext("a:published", default="", namespaces=NS),
            "updated": entry.findtext("a:updated", default="", namespaces=NS),
            "abstract": " ".join(
                entry.findtext("a:summary", default="", namespaces=NS).split()
            ),
            "url": f"https://arxiv.org/abs/{versioned}",
            "pdf_url": pdf_url,
            "comment": entry.findtext("arxiv:comment", default="", namespaces=NS),
            "journal_ref": entry.findtext("arxiv:journal_ref", default="", namespaces=NS),
            "doi": entry.findtext("arxiv:doi", default="", namespaces=NS),
            "primary_category": (
                entry.find("arxiv:primary_category", NS).get("term")
                if entry.find("arxiv:primary_category", NS) is not None
                else ""
            ),
        })
    order = {value: index for index, value in enumerate(IDS)}
    rows.sort(key=lambda row: order.get(row["arxiv_id"], 999))
    return rows


def page_hits(pages: list[str]) -> list[dict]:
    patterns = [
        "contribution",
        "evaluation",
        "benchmark",
        "limitation",
        "memory",
        "retrieval",
        "temporal",
        "token",
        "latency",
    ]
    hits = []
    for page_number, text in enumerate(pages, start=1):
        lower = text.lower()
        matched = [term for term in patterns if term in lower]
        if matched:
            excerpt = re.sub(r"\s+", " ", text).strip()[:900]
            hits.append({
                "page": page_number,
                "matched_terms": matched,
                "excerpt": excerpt,
            })
    return hits[:30]


def main() -> int:
    paper_dir = DATA_ROOT / "papers"
    text_dir = DATA_ROOT / "text"
    paper_dir.mkdir(parents=True, exist_ok=True)
    text_dir.mkdir(parents=True, exist_ok=True)
    rows = metadata()
    manifest = []
    for row in rows:
        slug = row["arxiv_versioned_id"].replace(".", "-")
        pdf_path = paper_dir / f"{slug}.pdf"
        if not pdf_path.is_file():
            pdf_path.write_bytes(fetch(row["pdf_url"], timeout=120))
        reader = PdfReader(str(pdf_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        full_text = "\n\n".join(
            f"=== PAGE {index} ===\n{text}"
            for index, text in enumerate(pages, start=1)
        )
        text_path = text_dir / f"{slug}.txt"
        text_path.write_text(full_text, encoding="utf-8")
        record = {
            **row,
            "owner": "CAIRN",
            "source_state": "INSPECTED",
            "pdf_ref": f"cairn:research-source:agent-memory:{slug}:pdf",
            "text_ref": f"cairn:research-source:agent-memory:{slug}:text",
            "pdf_sha256": sha256(pdf_path),
            "text_sha256": sha256(text_path),
            "page_count": len(reader.pages),
            "text_chars": len(full_text),
            "page_hits": page_hits(pages),
            "inspected_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "license_or_access": "arXiv public preprint; code/data terms must be checked separately before reuse.",
        }
        manifest.append(record)
    output = {
        "schema": "cairn.research.agent-memory-source-pack.v1",
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "query_topic": "Agent Memory & Context Continuity",
        "source_authority": "ARXIV_PUBLIC",
        "papers": manifest,
        "limitations": [
            "arXiv availability does not grant rights to redistribute full text.",
            "This helper inspects a bounded keyword-based page set, not every sentence.",
            "Benchmark code/data licenses must be verified before experiment execution.",
        ],
    }
    (DATA_ROOT / "manifest.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "ok": True,
        "papers": len(manifest),
        "pages": sum(row["page_count"] for row in manifest),
        "manifest": str(DATA_ROOT / "manifest.json"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
