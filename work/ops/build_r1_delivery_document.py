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

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "work" / "reports"
EVIDENCE = REPORTS / "task1-r1-evidence"
OUTPUT = REPORTS / "Personal_OS_Task1_R1_完整交付总文件_2026-12-20.docx"
TEMP = ROOT / "work" / "tmp" / "task1-r1-delivery-document-build.docx"

MD_PARTS = [
    ("第一部分", "来源选择与 Provenance", "task1-r1-source-selection-and-provenance-report.md"),
    ("第二部分", "Unified Shell 架构", "task1-r1-unified-shell-architecture.md"),
    ("第三部分", "导航与路由", "task1-r1-navigation-and-routing-report.md"),
    ("第四部分", "模块生命周期", "task1-r1-module-lifecycle-report.md"),
    ("第五部分", "Today 恢复", "task1-r1-today-restoration-report.md"),
    ("第六部分", "Growth / Habits 与 Local Music", "task1-r1-growth-music-report.md"),
    ("第七部分", "Calendar 独立恢复", "task1-r1-calendar-report.md"),
    ("第八部分", "Wallpaper Engine 独立服务", "task1-r1-wallpaper-independent-engine-report.md"),
    ("第九部分", "Settings 与 Five-step Onboarding", "task1-r1-settings-onboarding-report.md"),
    ("第十部分", "Projects / Activity 集成", "task1-r1-project-integration-report.md"),
    ("第十一部分", "Owner / API Contract Map", "task1-r1-owner-api-contract-map.md"),
    ("第十二部分", "Visual System", "task1-r1-visual-system-report.md"),
    ("第十三部分", "Capability × Observability", "task1-r1-capability-observability-matrix.md"),
    ("第十四部分", "User Acceptance", "task1-r1-user-acceptance-report.md"),
    ("第十五部分", "Rollback Guide", "task1-r1-rollback-guide.md"),
    ("第十六部分", "Failure and Recovery Log", "task1-r1-failure-log.md"),
]
JSON_PARTS = [
    ("附录 A", "R1 Restoration Manifest", "task1-r1-restoration-manifest.json"),
    ("附录 B", "R1 Test Results", "task1-r1-test-results.json"),
]
SOURCES = [name for _, _, name in MD_PARTS] + [name for _, _, name in JSON_PARTS]
SCREENSHOTS = sorted((EVIDENCE / "screenshots").glob("*.png"))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def add_header_footer(section):
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header.paragraph_format.space_after = Pt(0)
    run = header.add_run("Personal OS Task1 · R1 Unified Desktop Shell")
    ui.set_run_font(run, size=7.8, color=ui.GRAY)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = footer.add_run("2026-12-20 · 隔离 Preview · 未 commit / push")
    ui.set_run_font(run, size=7.8, color=ui.GRAY)
    run = footer.add_run()
    tab = OxmlElement("w:ptab")
    for attribute, value in (("alignment", "right"), ("relativeTo", "margin"), ("leader", "none")):
        tab.set(qn("w:" + attribute), value)
    run._r.append(tab)
    ui.add_page_number(footer)


def xml_bytes(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def inject_sources(temp_docx, output_docx):
    content_type_ns = "http://schemas.openxmlformats.org/package/2006/content-types"
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    ET.register_namespace("", content_type_ns)
    with zipfile.ZipFile(temp_docx, "r") as source_zip:
        content_types = ET.fromstring(source_zip.read("[Content_Types].xml"))
        for filename in SOURCES:
            override = ET.SubElement(content_types, f"{{{content_type_ns}}}Override")
            override.set("PartName", f"/provenance/source-files/{filename}")
            override.set("ContentType", "application/json" if filename.endswith(".json") else "text/markdown")
        content_xml = xml_bytes(content_types)
        ET.register_namespace("", rel_ns)
        relationships = ET.fromstring(source_zip.read("_rels/.rels"))
        for idx, filename in enumerate(SOURCES, start=1):
            relation = ET.SubElement(relationships, f"{{{rel_ns}}}Relationship")
            relation.set("Id", f"rIdR1Source{idx}")
            relation.set("Type", "urn:personal-os:provenance:source-file")
            relation.set("Target", f"provenance/source-files/{filename}")
        rel_xml = xml_bytes(relationships)
        with zipfile.ZipFile(output_docx, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as target:
            for item in source_zip.infolist():
                if item.filename == "[Content_Types].xml":
                    target.writestr(item, content_xml)
                elif item.filename == "_rels/.rels":
                    target.writestr(item, rel_xml)
                else:
                    target.writestr(item, source_zip.read(item.filename))
            for filename in SOURCES:
                target.writestr(f"provenance/source-files/{filename}", (REPORTS / filename).read_bytes())


def render_json_code(doc, filename):
    text = (REPORTS / filename).read_text(encoding="utf-8")
    for line in text.splitlines():
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.12)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.keep_together = True
        ui.shade_paragraph(p, "F4F6F8")
        run = p.add_run(line if line else " ")
        ui.set_run_font(run, size=6.15, color=RGBColor(38, 47, 57), name="Consolas")
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(2)


def build():
    # Support inline code nested inside bold report spans.
    from build_r1_gate_integrated import add_inline_nested  # local import avoids modifying shared helper

    ui.add_inline = add_inline_nested
    ui.REPORTS = REPORTS
    ROOT.joinpath("work", "tmp").mkdir(parents=True, exist_ok=True)
    manifest = json.loads((REPORTS / "task1-r1-restoration-manifest.json").read_text(encoding="utf-8"))
    tests = json.loads((REPORTS / "task1-r1-test-results.json").read_text(encoding="utf-8"))
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.58)
    section.bottom_margin = Inches(0.58)
    section.left_margin = Inches(0.55)
    section.right_margin = Inches(0.55)
    section.header_distance = Inches(0.22)
    section.footer_distance = Inches(0.24)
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
    add_header_footer(section)

    title = doc.add_paragraph(style="Title")
    title.paragraph_format.space_before = Pt(30)
    title.add_run("Personal OS Task1 · R1")
    sub = doc.add_paragraph()
    sub.paragraph_format.space_after = Pt(16)
    run = sub.add_run("Unified Desktop Shell · 完整交付总文件")
    ui.set_run_font(run, size=25, bold=True, color=RGBColor(31, 78, 120))
    deck = doc.add_paragraph()
    run = deck.add_run("统一 Shell、真实生活能力恢复、Calendar 与 Wallpaper 完全独立、Owner-backed Projects、双主题与隔离验收")
    ui.set_run_font(run, size=11.7, color=ui.GRAY)

    preview = json.loads((ROOT / "work" / "tmp" / "task1-r1-preview" / "preview-runtime.json").read_text(encoding="utf-8"))
    cover = [
        ["交付状态", "R1 IMPLEMENTED / TESTED；未 commit、push、merge 或 deploy"],
        ["Preview", f"{preview['url']} · 仅回环监听 · PID {preview['pid']}"],
        ["默认入口", "`/` → `#/today`；一级导航 Today / Calendar / Projects / Activity"],
        ["硬边界", "Calendar 与 Wallpaper Engine 完全独立；禁止 Calendar-driven wallpaper。"],
        ["真实能力", "Briefing / Priority / Needs You / Habits / Music / Calendar / Wallpaper / Settings / Onboarding / Projects / Inbox"],
        ["测试", "R1 browser 35/35 · v1.3 browser 47/47 · Workbench 26/26 · focused classic 72/72"],
        ["Provenance", f"R0 aggregate verified · {len(manifest['entries'])} restoration entries · {len(SOURCES)} sources embedded byte-for-byte"],
        ["日期", "2026-12-20"],
    ]
    ui.add_table(doc, ["项目", "结果"], cover, usable_width=width, font_size=8.2)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    ui.add_bottom_border(p, color=ui.NAVY, size="12")
    ui.add_inline(p, "本文件按版块整合本轮全部正式交付；每份 Markdown 报告全文与两份 JSON 的完整内容均进入正文，原始文件字节同时封装在 DOCX 内。", size=9.8, bold=True, color=RGBColor(23, 54, 93))

    rows = []
    for label, title_text, filename in MD_PARTS + JSON_PARTS:
        data = (REPORTS / filename).read_bytes()
        rows.append([label, title_text, f"{len(data):,}", sha(data)])
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    ui.add_inline(p, "Delivery ledger", size=11, bold=True, color=RGBColor(23, 54, 93))
    ui.add_table(doc, ["Part", "Section", "Bytes", "SHA-256"], rows, usable_width=width, font_size=6.5)

    for part, section_title, filename in MD_PARTS:
        h = doc.add_paragraph(style="Heading 1")
        h.paragraph_format.page_break_before = True
        ui.add_inline(h, f"{part} · {section_title}", size=15, bold=True, color=RGBColor(23, 54, 93))
        ui.add_source_ledger(doc, filename, width, package_part=True)
        ui.render_markdown(doc, (REPORTS / filename).read_text(encoding="utf-8"), usable_width=width)

    for part, section_title, filename in JSON_PARTS:
        h = doc.add_paragraph(style="Heading 1")
        h.paragraph_format.page_break_before = True
        ui.add_inline(h, f"{part} · {section_title}", size=15, bold=True, color=RGBColor(23, 54, 93))
        p = doc.add_paragraph()
        ui.add_inline(p, f"`{filename}` 的完整 JSON 正文如下；所有字段、数组、哈希与结果均保留。", size=8.6, color=ui.GRAY)
        render_json_code(doc, filename)

    h = doc.add_paragraph(style="Heading 1")
    h.paragraph_format.page_break_before = True
    ui.add_inline(h, "附录 C · 实际运行截图", size=15, bold=True, color=RGBColor(23, 54, 93))
    for idx, shot in enumerate(SCREENSHOTS, start=1):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(shot), width=Inches(6.65))
        cap = doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.paragraph_format.space_after = Pt(8)
        run = cap.add_run(f"图 C{idx} · {shot.name}")
        ui.set_run_font(run, size=8, italic=True, color=ui.GRAY)

    doc.core_properties.title = "Personal OS Task1 R1 Unified Desktop Shell 完整交付总文件"
    doc.core_properties.author = "Personal OS"
    doc.core_properties.subject = "R1 implementation reports, provenance, tests and acceptance"
    doc.save(TEMP)
    inject_sources(TEMP, OUTPUT)
    final = Document(OUTPUT)
    text = ui.normalized_document_text(final)
    checks = {}
    for _, _, filename in MD_PARTS:
        units = ui.markdown_semantic_units((REPORTS / filename).read_text(encoding="utf-8"))
        missing = [unit for unit in units if unit and unit not in text]
        checks[filename] = {"units": len(units), "missing": len(missing)}
    embedded = {}
    with zipfile.ZipFile(OUTPUT, "r") as z:
        for filename in SOURCES:
            embedded[filename] = sha(z.read(f"provenance/source-files/{filename}")) == sha((REPORTS / filename).read_bytes())
    result = {
        "output": str(OUTPUT), "bytes": OUTPUT.stat().st_size, "sha256": sha(OUTPUT.read_bytes()),
        "paragraphs": len(final.paragraphs), "tables": len(final.tables), "images": len(final.inline_shapes),
        "markdown_complete": all(row["missing"] == 0 for row in checks.values()), "checks": checks,
        "embedded_all_match": all(embedded.values()), "embedded_count": len(SOURCES),
    }
    (ROOT / "work" / "tmp" / "task1-r1-delivery-document-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["markdown_complete"] or not result["embedded_all_match"]:
        raise SystemExit(1)


if __name__ == "__main__":
    build()
