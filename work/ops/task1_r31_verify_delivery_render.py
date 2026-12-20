#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "work" / "tmp" / "task1-r31-delivery-render.pdf"
DOCX = ROOT / "work" / "reports" / "Personal_OS_Task1_R3_1_完整交付总文件_2026-12-20.docx"
OUT = ROOT / "work" / "reports" / "task1-r31-evidence" / "delivery-word-render-check.json"
RENDER = ROOT / "work" / "tmp" / "task1-r31-render-pages"
RENDER.mkdir(parents=True, exist_ok=True)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


rendered = pdfium.PdfDocument(str(PDF))
pages = []
with pdfplumber.open(PDF) as document:
    for index, page in enumerate(document.pages, 1):
        text = page.extract_text() or ""
        words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
        chars = [char for char in page.chars]
        outside = [
            {"text": char.get("text"), "x0": char.get("x0"), "top": char.get("top"), "x1": char.get("x1"), "bottom": char.get("bottom")}
            for char in chars
            if char.get("x0", 0) < -0.6 or char.get("top", 0) < -0.6
            or char.get("x1", 0) > float(page.width) + 0.6 or char.get("bottom", 0) > float(page.height) + 0.6
        ]
        bitmap = rendered[index - 1].render(scale=96 / 72)
        image = bitmap.to_pil().convert("RGB")
        image_path = RENDER / f"page-{index:02d}.png"
        image.save(image_path, "PNG")
        # The PDF is white paper. Count pixels materially darker than paper and
        # locate the full ink bounding box to catch blank pages/edge clipping.
        gray = image.convert("L")
        mask = gray.point(lambda value: 255 if value < 246 else 0)
        bbox = mask.getbbox()
        histogram = mask.histogram()
        ink = histogram[255]
        coverage = ink / float(image.width * image.height)
        edge_safe = bool(bbox and bbox[0] >= 8 and bbox[1] >= 8 and bbox[2] <= image.width - 8 and bbox[3] <= image.height - 8)
        pages.append({
            "page": index,
            "width_pt": round(float(page.width), 2),
            "height_pt": round(float(page.height), 2),
            "text_chars": len(text),
            "word_count": len(words),
            "font_names": sorted({str(char.get("fontname")) for char in chars}),
            "replacement_glyphs": text.count("\ufffd") + text.count("□"),
            "characters_outside_page": len(outside),
            "outside_examples": outside[:5],
            "image_count": len(page.images),
            "raster_width_px": image.width,
            "raster_height_px": image.height,
            "ink_pixels": ink,
            "ink_coverage": round(coverage, 6),
            "ink_bbox_px": list(bbox) if bbox else None,
            "edge_safe_8px": edge_safe,
            "blank": len(text.strip()) < 10 and coverage < 0.002,
            "rendered_png": str(image_path.relative_to(ROOT)).replace("\\", "/"),
        })

all_text = "\n".join((page.extract_text() or "") for page in pdfplumber.open(PDF).pages)
required = [
    "Personal OS Task1 · R3.1",
    "R3 Baseline Preservation",
    "Peer Overlay Window Architecture",
    "Native Window Manager Verification",
    "VS Code Compatibility",
    "Microsoft Word Adapter",
    "Adobe Premiere Video Adapter",
    "Unified Companion UI",
    "Bridge v2 Security",
    "Cross-application Lifecycle",
    "Capability × Observability Matrix",
    "User Acceptance",
    "Preview Runbook",
    "Rollback Guide",
    "Application Context Contract v2",
    "R3.1 Test Results",
    "Companion 实际运行截图",
    "native-vscode-overlay.png",
]
required_checks = {value: value in all_text for value in required}
blank_pages = [page["page"] for page in pages if page["blank"]]
outside_pages = [page["page"] for page in pages if page["characters_outside_page"]]
unsafe_edges = [page["page"] for page in pages if not page["edge_safe_8px"]]
bad_glyphs = [page["page"] for page in pages if page["replacement_glyphs"]]
no_text = [page["page"] for page in pages if page["text_chars"] < 10]
report = {
    "schema": "personal-os.task1.r31.delivery-word-render-check.v1",
    "renderer": "Microsoft Word 16.0 ExportAsFixedFormat",
    "page_count": len(pages),
    "page_size_letter": all(abs(page["width_pt"] - 612) < 1 and abs(page["height_pt"] - 792) < 1 for page in pages),
    "blank_pages": blank_pages,
    "pages_with_characters_outside_page": outside_pages,
    "pages_with_ink_within_8px_edge_guard": [page["page"] for page in pages if page["edge_safe_8px"]],
    "pages_with_ink_too_close_to_edge": unsafe_edges,
    "pages_with_replacement_or_box_glyphs": bad_glyphs,
    "pages_with_less_than_10_text_chars": no_text,
    "required_content_checks": required_checks,
    "all_required_content_present": all(required_checks.values()),
    "total_text_chars": sum(page["text_chars"] for page in pages),
    "pages_with_images": [page["page"] for page in pages if page["image_count"] > 0],
    "docx": {"path": str(DOCX.relative_to(ROOT)).replace("\\", "/"), "bytes": DOCX.stat().st_size, "sha256": sha(DOCX)},
    "word_exported_pdf": {"path": str(PDF.relative_to(ROOT)).replace("\\", "/"), "bytes": PDF.stat().st_size, "sha256": sha(PDF)},
    "pages": pages,
}
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

result_path = ROOT / "work" / "tmp" / "task1-r31-delivery-document-result.json"
if result_path.exists():
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["pages_source"] = "Microsoft Word 16.0 ExportAsFixedFormat"
    result["pages"] = len(pages)
    result["render_check"] = str(OUT)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

print(json.dumps({
    "output": str(OUT),
    "pages": len(pages),
    "blank_pages": blank_pages,
    "outside_pages": outside_pages,
    "unsafe_edges": unsafe_edges,
    "bad_glyphs": bad_glyphs,
    "required_content": all(required_checks.values()),
    "images_pages": report["pages_with_images"],
}, ensure_ascii=False))

if blank_pages or outside_pages or unsafe_edges or bad_glyphs or no_text or not all(required_checks.values()):
    raise SystemExit(1)
