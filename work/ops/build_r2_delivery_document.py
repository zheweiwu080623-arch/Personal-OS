# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import json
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
EVIDENCE = REPORTS / "task1-r2-evidence"
OUTPUT = REPORTS / "Personal_OS_Task1_R2_完整交付总文件_2026-12-20.docx"
TEMP = ROOT / "work" / "tmp" / "task1-r2-delivery-document-build.docx"

PARTS = [
    ("第一部分", "Owner 与 API Contract Audit", "task1-r2-owner-contract-audit.md"),
    ("第二部分", "Owner API Gap Report", "task1-r2-owner-api-gap-report.md"),
    ("第三部分", "Schema Change Decision Pack", "task1-r2-schema-change-decision-pack.md"),
    ("第四部分", "Project Workspace", "task1-r2-project-workspace-report.md"),
    ("第五部分", "Task Workspace", "task1-r2-task-workspace-report.md"),
    ("第六部分", "Task Lifecycle", "task1-r2-task-lifecycle-report.md"),
    ("第七部分", "TaskIntent Formalization", "task1-r2-taskintent-formalization-report.md"),
    ("第八部分", "Activity / Inbox Closure", "task1-r2-activity-inbox-closure-report.md"),
    ("第九部分", "Assignment / Execution Boundary", "task1-r2-assignment-and-execution-boundary.md"),
    ("第十部分", "Capability × Observability", "task1-r2-capability-observability-matrix.md"),
    ("第十一部分", "User Acceptance", "task1-r2-user-acceptance-report.md"),
    ("第十二部分", "Rollback Guide", "task1-r2-rollback-guide.md"),
]
JSONS = [("附录 A", "R2 Test Results", "task1-r2-test-results.json")]
SOURCES = [x[2] for x in PARTS + JSONS]
SHOTS = [EVIDENCE / "screenshots" / "11-r2-project-workspace-p3r-1440.png", EVIDENCE / "screenshots" / "12-r2-task-workspace-owner-readback.png"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def add_header_footer(section):
    p = section.header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = p.add_run("Personal OS Task1 · R2 Project & Task Management Closure")
    ui.set_run_font(run, size=7.8, color=ui.GRAY)
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = p.add_run("2026-12-20 · Owner-supported R2 · 未 commit / push")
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
    title.add_run("Personal OS Task1 · R2")
    sub = doc.add_paragraph()
    run = sub.add_run("Project & Task Management Closure · 完整交付总文件")
    ui.set_run_font(run, size=24, bold=True, color=RGBColor(31, 78, 120))
    tests = json.loads((REPORTS / "task1-r2-test-results.json").read_text(encoding="utf-8"))
    cover = [
        ["R1 baseline", "R1 overlay 62 files replayed with 0 hash mismatches；R1 preview PID 42668 preserved"],
        ["R2 Preview", f"http://127.0.0.1:36971/ · {tests['preview']['r2_url']} · isolated data root"],
        ["Implemented", "Project context/edit/readback、Task workspace、four axes、Evidence/Receipts、queued command history、receipt acceptance queue"],
        ["Owner blocked", "formal Task create/apply、edit/assign/priority/due/reorder、dependency mutation、archive/reopen"],
        ["Tests", "R2 unified browser 39/39 · Workbench+R2 33/33 · v1.3 regression 47/47 · R2 unit 3/3"],
        ["Boundary", "No second task DB, no localStorage business state, no Task2 write, no production DB/credentials"],
    ]
    ui.add_table(doc, ["项目", "结果"], cover, usable_width=width, font_size=8.2)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    ui.add_bottom_border(p, color=ui.NAVY, size="12")
    ui.add_inline(p, "R2 宣布完成的范围是当前 Owner 合同实际支持的能力；所有需要新 Schema/权限的能力均明确标为 BLOCKED_BY_OWNER_APPROVAL，并由决策包给出最小提案。", size=9.8, bold=True, color=RGBColor(23, 54, 93))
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
    ui.add_inline(h, "附录 B · R2 实际运行截图", size=15, bold=True, color=RGBColor(23, 54, 93))
    for idx, shot in enumerate(SHOTS, 1):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(shot), width=Inches(6.7))
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = cap.add_run(f"图 B{idx} · {shot.name}")
        ui.set_run_font(run, size=8, italic=True, color=ui.GRAY)
    doc.core_properties.title = "Personal OS Task1 R2 完整交付总文件"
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
    (ROOT / "work" / "tmp" / "task1-r2-delivery-document-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if any(checks.values()) or not embedded:
        raise SystemExit(1)


if __name__ == "__main__":
    build()
