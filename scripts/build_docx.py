#!/usr/bin/env python3
"""
build_docx.py — Sinh báo cáo DOCX (nộp bài) từ docs/BAO_CAO.md.

    py -3 scripts/build_docx.py
    → docs/BAO_CAO.docx
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REPORTS = ROOT / "reports"

ACCENT = RGBColor(0x1D, 0x4E, 0xD8)
DARK = RGBColor(0x0F, 0x17, 0x2A)
GREY = RGBColor(0x55, 0x60, 0x78)


def shade(cell, hexcolor: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    el = OxmlElement("w:shd")
    el.set(qn("w:val"), "clear")
    el.set(qn("w:fill"), hexcolor)
    tcPr.append(el)


def add_inline(par, text: str, bold_all: bool = False) -> None:
    """Thêm text có hỗ trợ **bold**, `code`, *italic*."""
    tokens = re.split(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)", text)
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**"):
            run = par.add_run(tok[2:-2])
            run.bold = True
        elif tok.startswith("`") and tok.endswith("`"):
            run = par.add_run(tok[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
            run.font.color.rgb = RGBColor(0x0B, 0x3A, 0x6B)
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            run = par.add_run(tok[1:-1])
            run.italic = True
        else:
            run = par.add_run(tok)
        if bold_all:
            run.bold = True


def build() -> Path:
    md = (DOCS / "BAO_CAO.md").read_text(encoding="utf-8")
    lines = md.split("\n")

    doc = Document()

    # ---- style chung ----
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    for sec in doc.sections:
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.5)
        sec.right_margin = Cm(2.0)

    # ================= TRANG BÌA =================
    for _ in range(3):
        doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("TRƯỜNG ĐẠI HỌC CÔNG NGHỆ THÔNG TIN — ĐHQG TP.HCM")
    r.bold = True
    r.font.size = Pt(13)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("KHOA MẠNG MÁY TÍNH & TRUYỀN THÔNG")
    r.bold = True
    r.font.size = Pt(13)

    doc.add_paragraph()
    doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("BÁO CÁO PROJECT 3")
    r.bold = True
    r.font.size = Pt(26)
    r.font.color.rgb = ACCENT

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("XÂY DỰNG HỆ THỐNG STREAMING")
    r.bold = True
    r.font.size = Pt(20)
    r.font.color.rgb = DARK

    for _ in range(2):
        doc.add_paragraph()

    info = [
        ("Môn học", "Công nghệ Truyền thông Đa phương tiện"),
        ("Giảng viên hướng dẫn", "ThS. Đỗ Thị Hương Lan"),
        ("Nhóm thực hiện", "Nhóm __"),
        ("Thành viên", "_(điền họ tên & MSSV)_"),
        ("Năm học", "2026 – 2027"),
    ]
    for k, v in info:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(f"{k}: ")
        r.bold = True
        r.font.size = Pt(12)
        r2 = p.add_run(v)
        r2.font.size = Pt(12)

    doc.add_page_break()

    # ================= NỘI DUNG =================
    i = 0
    in_code = False
    code_buf: list[str] = []

    while i < len(lines):
        line = lines[i]

        # ---- code fence ----
        if line.strip().startswith("```"):
            if in_code:
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.5)
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(8)
                run = p.add_run("\n".join(code_buf))
                run.font.name = "Consolas"
                run.font.size = Pt(8.5)
                run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
                # nền xám
                pPr = p._p.get_or_add_pPr()
                el = OxmlElement("w:shd")
                el.set(qn("w:val"), "clear")
                el.set(qn("w:fill"), "F1F5F9")
                pPr.append(el)
                code_buf, in_code = [], False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        # ---- table ----
        if line.strip().startswith("|") and i + 1 < len(lines) and \
           re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            headers = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1

            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            hdr = table.rows[0].cells
            for k, h in enumerate(headers):
                hdr[k].text = ""
                par = hdr[k].paragraphs[0]
                add_inline(par, h, bold_all=True)
                par.runs[0].font.size = Pt(9.5)
                shade(hdr[k], "1D4ED8")
                par.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

            for row in rows:
                cells = table.add_row().cells
                for k, val in enumerate(row[:len(headers)]):
                    cells[k].text = ""
                    par = cells[k].paragraphs[0]
                    add_inline(par, val)
                    for run in par.runs:
                        run.font.size = Pt(9.5)

            doc.add_paragraph()
            continue

        # ---- heading ----
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            lvl = len(m.group(1))
            text = m.group(2)
            if lvl == 1:
                doc.add_page_break()
                p = doc.add_paragraph()
                r = p.add_run(text)
                r.bold = True
                r.font.size = Pt(18)
                r.font.color.rgb = ACCENT
                p.paragraph_format.space_after = Pt(10)
            elif lvl == 2:
                p = doc.add_paragraph()
                r = p.add_run(text)
                r.bold = True
                r.font.size = Pt(15)
                r.font.color.rgb = DARK
                p.paragraph_format.space_before = Pt(14)
                p.paragraph_format.space_after = Pt(6)
            elif lvl == 3:
                p = doc.add_paragraph()
                r = p.add_run(text)
                r.bold = True
                r.font.size = Pt(12.5)
                r.font.color.rgb = ACCENT
                p.paragraph_format.space_before = Pt(10)
                p.paragraph_format.space_after = Pt(4)
            else:
                p = doc.add_paragraph()
                r = p.add_run(text)
                r.bold = True
                r.font.size = Pt(11)
            i += 1
            continue

        # ---- hr ----
        if re.match(r"^\s*(-{3,}|\*{3,})\s*$", line):
            p = doc.add_paragraph()
            pPr = p._p.get_or_add_pPr()
            pbdr = OxmlElement("w:pBdr")
            bottom = OxmlElement("w:bottom")
            bottom.set(qn("w:val"), "single")
            bottom.set(qn("w:sz"), "6")
            bottom.set(qn("w:color"), "CBD5E1")
            pbdr.append(bottom)
            pPr.append(pbdr)
            i += 1
            continue

        # ---- blockquote ----
        if line.strip().startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.7)
            add_inline(p, " ".join(buf))
            for run in p.runs:
                run.italic = True
                run.font.color.rgb = GREY
            continue

        # ---- lists ----
        m_ul = re.match(r"^\s*[-*+]\s+(.*)$", line)
        m_ol = re.match(r"^\s*(\d+)[.)]\s+(.*)$", line)
        if m_ul or m_ol:
            text = m_ul.group(1) if m_ul else m_ol.group(2)
            style_name = "List Bullet" if m_ul else "List Number"
            p = doc.add_paragraph(style=style_name)
            add_inline(p, text)
            for run in p.runs:
                run.font.size = Pt(10.5)
            i += 1
            continue

        # ---- blank ----
        if not line.strip():
            i += 1
            continue

        # ---- paragraph ----
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        add_inline(p, line)
        i += 1

    # ================= PHỤ LỤC: KẾT QUẢ KIỂM THỬ =================
    rp = REPORTS / "verify-report.json"
    if rp.exists():
        data = json.loads(rp.read_text(encoding="utf-8"))
        doc.add_page_break()
        p = doc.add_paragraph()
        r = p.add_run("PHỤ LỤC A — KẾT QUẢ KIỂM THỬ TỰ ĐỘNG")
        r.bold = True
        r.font.size = Pt(16)
        r.font.color.rgb = ACCENT

        p = doc.add_paragraph()
        r = p.add_run(
            f"Thời điểm chạy: {data['generated_at']} · "
            f"Kết quả: {data['passed']}/{data['total']} chức năng đạt"
        )
        r.bold = True

        table = doc.add_table(rows=1, cols=4)
        table.style = "Table Grid"
        hdr = table.rows[0].cells
        for k, h in enumerate(["#", "Chức năng", "Kết quả", "Chi tiết"]):
            hdr[k].text = ""
            par = hdr[k].paragraphs[0]
            run = par.add_run(h)
            run.bold = True
            run.font.size = Pt(9.5)
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            shade(hdr[k], "1D4ED8")

        for row in data["results"]:
            cells = table.add_row().cells
            cells[0].text = str(row["no"])
            cells[1].text = row["name"]
            cells[2].text = "ĐẠT" if row["ok"] else "CHƯA"
            cells[3].text = (row.get("detail") or "")[:200]
            for c in cells:
                for par in c.paragraphs:
                    for run in par.runs:
                        run.font.size = Pt(9)
            if row["ok"]:
                shade(cells[2], "DCFCE7")
            else:
                shade(cells[2], "FEF3C7")

    out = DOCS / "BAO_CAO.docx"
    doc.save(str(out))
    return out


if __name__ == "__main__":
    p = build()
    print(f"✅ Đã sinh báo cáo DOCX: {p}")
    print(f"   Kích thước: {p.stat().st_size // 1024} KB")
