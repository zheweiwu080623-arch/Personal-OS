# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "reports" / "task1-architecture-reconciliation-20261220"))
import build_d0_r0_integrated as ui  # noqa: E402
from build_r1_gate_integrated import add_inline_nested  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "work" / "reports"
EVIDENCE = REPORTS / "task1-r31-evidence"
OUTPUT = REPORTS / "Personal_OS_Task1_R3_1_完整交付总文件_2026-12-20.docx"
TEMP = ROOT / "work" / "tmp" / "task1-r31-delivery-document-build.docx"

PARTS = [
    ("第一部分", "R3 Baseline Preservation", "task1-r3-1-r3-baseline-preservation.md"),
    ("第二部分", "Peer Overlay Window Architecture", "task1-r3-1-overlay-window-architecture.md"),
    ("第三部分", "Native Window Manager Verification", "task1-r3-1-window-manager-report.md"),
    ("第四部分", "VS Code Compatibility", "task1-r3-1-vscode-compatibility-report.md"),
    ("第五部分", "Microsoft Word Adapter", "task1-r3-1-word-adapter-report.md"),
    ("第六部分", "Adobe Premiere Video Adapter", "task1-r3-1-premiere-adapter-report.md"),
    ("第七部分", "Unified Companion UI", "task1-r3-1-unified-companion-ui-report.md"),
    ("第八部分", "Bridge v2 Security", "task1-r3-1-bridge-security-report.md"),
    ("第九部分", "Cross-application Lifecycle", "task1-r3-1-cross-application-lifecycle-report.md"),
    ("第十部分", "Capability × Observability Matrix", "task1-r3-1-capability-observability-matrix.md"),
    ("第十一部分", "User Acceptance", "task1-r3-1-user-acceptance-report.md"),
    ("第十二部分", "Preview Runbook", "task1-r3-1-preview-runbook.md"),
    ("第十三部分", "Rollback Guide", "task1-r3-1-rollback-guide.md"),
    ("第十四部分", "Reserved Rail & Click-Hide Fix", "task1-r3-1-reserved-rail-hotfix-report.md"),
]
JSONS = [
    ("附录 A", "Application Context Contract v2", "task1-r3-1-application-context-v2.json"),
    ("附录 B", "R3.1 Test Results", "task1-r31-test-results.json"),
]
SOURCES = [x[2] for x in PARTS + JSONS]
SHOTS = sorted((EVIDENCE / "screenshots").glob("*.png")) + [
    EVIDENCE / "native-vscode-overlay.png",
    EVIDENCE / "native-companion-reserved-rail.png",
    EVIDENCE / "native-word-reserved-window.png",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def add_header_footer(section):
    p = section.header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = p.add_run("Personal OS Task1 · R3.1 Cross-Application Peer Overlay")
    ui.set_run_font(run, size=7.8, color=ui.GRAY)
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run("2026-12-20 · R3.1 Peer Overlay · 未 commit / push / deploy")
    ui.set_run_font(run, size=7.8, color=ui.GRAY)
    run = p.add_run()
    tab = OxmlElement("w:ptab")
    for attribute, value in (("alignment", "right"), ("relativeTo", "margin"), ("leader", "none")):
        tab.set(qn("w:" + attribute), value)
    run._r.append(tab)
    ui.add_page_number(p)


def xml_bytes(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def inject(temp_docx, output_docx):
    ct_ns = "http://schemas.openxmlformats.org/package/2006/content-types"
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    ET.register_namespace("", ct_ns)
    with zipfile.ZipFile(temp_docx, "r") as z:
        ct = ET.fromstring(z.read("[Content_Types].xml"))
        for name in SOURCES:
            node = ET.SubElement(ct, f"{{{ct_ns}}}Override")
            node.set("PartName", f"/provenance/source-files/{name}")
            node.set("ContentType", "application/json" if name.endswith(".json") else "text/markdown")
        rels = ET.fromstring(z.read("_rels/.rels"))
        ET.register_namespace("", rel_ns)
        for idx, name in enumerate(SOURCES, 1):
            node = ET.SubElement(rels, f"{{{rel_ns}}}Relationship")
            node.set("Id", f"rIdR2Source{idx}")
            node.set("Type", "urn:personal-os:provenance:source-file")
            node.set("Target", f"provenance/source-files/{name}")
        with zipfile.ZipFile(output_docx, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as out:
            for item in z.infolist():
                if item.filename == "[Content_Types].xml":
                    out.writestr(item, xml_bytes(ct))
                elif item.filename == "_rels/.rels":
                    out.writestr(item, xml_bytes(rels))
                else:
                    out.writestr(item, z.read(item.filename))
            for name in SOURCES:
                out.writestr(f"provenance/source-files/{name}", (REPORTS / name).read_bytes())


def render_json(doc, filename):
    for line in (REPORTS / filename).read_text(encoding="utf-8").splitlines():
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(.12)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.keep_together = True
        ui.shade_paragraph(p, "F4F6F8")
        run = p.add_run(line if line else " ")
        ui.set_run_font(run, size=6.3, color=RGBColor(38, 47, 57), name="Consolas")


def build():
    ui.add_inline = add_inline_nested
    ui.REPORTS = REPORTS
    doc = Document()
    s = doc.sections[0]
    s.page_width = Inches(8.5)
    s.page_height = Inches(11)
    s.top_margin = s.bottom_margin = Inches(.58)
    s.left_margin = s.right_margin = Inches(.55)
    s.header_distance = Inches(.22)
    s.footer_distance = Inches(.24)
    width = 8.5 - 1.1
    ui.set_style_font(doc.styles["Normal"], size=9.4)
    doc.styles["Normal"].paragraph_format.space_after = Pt(3.2)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.06
    ui.set_style_font(doc.styles["Title"], size=22, bold=True, color=RGBColor(23, 54, 93))
    for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    for name, size in {"Heading 1": 15, "Heading 2": 12.5, "Heading 3": 11, "Heading 4": 10, "Heading 5": 9.5, "Heading 6": 9.2}.items():
        ui.set_style_font(doc.styles[name], size=size, bold=True, color=RGBColor(23, 54, 93))
        doc.styles[name].paragraph_format.keep_with_next = True
        doc.styles[name].paragraph_format.space_before = Pt(7)
        doc.styles[name].paragraph_format.space_after = Pt(3)
    add_header_footer(s)
    title = doc.add_paragraph(style="Title")
    title.paragraph_format.space_before = Pt(30)
    title.add_run("Personal OS Task1 · R3.1")
    sub = doc.add_paragraph()
    run = sub.add_run("Cross-Application Peer Overlay · 完整交付总文件")
    ui.set_run_font(run, size=24, bold=True, color=RGBColor(31, 78, 120))
    tests = json.loads((REPORTS / "task1-r31-test-results.json").read_text(encoding="utf-8"))
    cover = [
        ["R3 baseline", "151 files hash-verified in recovery overlay；17 tracked + 134 untracked；0 SHA-256 mismatches"],
        ["R3.1 Preview", "http://127.0.0.1:38971/ · Bridge http://127.0.0.1:38974/ · isolated data root"],
        ["Implemented", "Default Reserve 22% right rail、target window left tiling、stable target/Z-order recovery、v2 context contract、three application packages、unified GUI"],
        ["Verified", "Node tests 16/16 · UI browser 16/16 · native states 23/23 · VS Code real host 12/12 · real Word/VS Code rail overlap=0 · R2 regressions preserved"],
        ["Real-host boundary", "Word window layout verified；Office.js Add-in activation still blocked by trust/HTTPS setup；Premiere UXP Developer Tool absent"],
        ["Safety", "No commit/push/merge/deploy；no external edit/apply；Agent Core NOT_CONNECTED；no 3210 or production DB access"],
    ]
    ui.add_table(doc, ["项目", "结果"], cover, usable_width=width, font_size=8.2)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    ui.add_bottom_border(p, color=ui.NAVY, size="12")
    ui.add_inline(p, "R3.1b 交付把默认交互改为右侧 22% Reserved Rail：VS Code 与 Word 自动让出右侧并排列到左侧，点击目标不再把 Companion 压在下面；同时保留可选 Overlay。真实 VS Code/Word 窗口布局、Win32 Topmost 与恢复逻辑已实测，Word Add-in 与 Premiere UXP 的真实上下文激活阻断状态保持不变。", size=9.8, bold=True, color=RGBColor(23, 54, 93))
    rows = []
    for label, title_text, name in PARTS + JSONS:
        data = (REPORTS / name).read_bytes()
        rows.append([label, title_text, f"{len(data):,}", sha(data)])
    ui.add_table(doc, ["Part", "Section", "Bytes", "SHA-256"], rows, usable_width=width, font_size=6.6)
    for label, title_text, name in PARTS:
        h = doc.add_paragraph(style="Heading 1")
        h.paragraph_format.page_break_before = True
        ui.add_inline(h, f"{label} · {title_text}", size=15, bold=True, color=RGBColor(23, 54, 93))
        ui.add_source_ledger(doc, name, width, package_part=True)
        ui.render_markdown(doc, (REPORTS / name).read_text(encoding="utf-8"), usable_width=width)
    for label, title_text, name in JSONS:
        h = doc.add_paragraph(style="Heading 1")
        h.paragraph_format.page_break_before = True
        ui.add_inline(h, f"{label} · {title_text}", size=15, bold=True, color=RGBColor(23, 54, 93))
        render_json(doc, name)
    h = doc.add_paragraph(style="Heading 1")
    h.paragraph_format.page_break_before = True
    ui.add_inline(h, "附录 C · Companion 实际运行截图", size=15, bold=True, color=RGBColor(23, 54, 93))
    for idx, shot in enumerate(SHOTS, 1):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        width_px, height_px = struct.unpack(">II", shot.read_bytes()[16:24])
        tall_ratio = height_px / float(width_px)
        picture_width = Inches(8.0 / tall_ratio) if tall_ratio > 1.5 else Inches(6.7)
        p.add_run().add_picture(str(shot), width=picture_width)
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = cap.add_run(f"图 C{idx} · {shot.name}")
        ui.set_run_font(run, size=8, italic=True, color=ui.GRAY)
    doc.core_properties.title = "Personal OS Task1 R3.1 Cross-Application Peer Overlay 完整交付总文件"
    doc.save(TEMP)
    inject(TEMP, OUTPUT)
    final = Document(OUTPUT)
    text = ui.normalized_document_text(final)
    checks = {}
    for _, _, name in PARTS:
        units = ui.markdown_semantic_units((REPORTS / name).read_text(encoding="utf-8"))
        checks[name] = sum(1 for unit in units if unit and unit not in text)
    with zipfile.ZipFile(OUTPUT) as z:
        embedded = all(sha(z.read(f"provenance/source-files/{name}")) == sha((REPORTS / name).read_bytes()) for name in SOURCES)
    result = {"output": str(OUTPUT), "bytes": OUTPUT.stat().st_size, "sha256": sha(OUTPUT.read_bytes()), "pages_source": "pending Word render", "paragraphs": len(final.paragraphs), "tables": len(final.tables), "images": len(final.inline_shapes), "markdown_missing": checks, "embedded_all_match": embedded}
    (ROOT / "work" / "tmp" / "task1-r31-delivery-document-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if any(checks.values()) or not embedded:
        raise SystemExit(1)


if __name__ == "__main__":
    build()
