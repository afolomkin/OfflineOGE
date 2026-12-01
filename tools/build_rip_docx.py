"""Сборка доклада в .docx из ``docs/rip/doklad.md``.

    py -3.13 tools/build_rip_docx.py

Текст доклада правится в Markdown (``docs/rip/doklad.md``), а этот скрипт
переносит его в Word с оформлением под печать: Times New Roman 14, интервал
1,5, выравнивание по ширине, поля 2 / 1,5 см, таблица источников.

Поддерживается ограниченный набор Markdown: заголовки ``#``/``##``, цитаты ``>``,
списки ``-``, таблицы ``| ... |``, разделители ``---`` и ``**жирный**`` внутри строки.
"""

from __future__ import annotations

import os
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MD_PATH = os.path.join(REPO_ROOT, "docs", "rip", "doklad.md")
DOCX_PATH = os.path.join(REPO_ROOT, "docs", "rip", "РИП_доклад.docx")

FONT = "Times New Roman"
ACCENT = RGBColor(0x1E, 0x40, 0xAF)
MUTED = RGBColor(0x33, 0x41, 0x55)

BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def _runs(paragraph, text: str, *, size=14, italic=False, color=None, bold=False):
    """Добавляет текст в абзац, разбирая **жирные** фрагменты и `код`."""
    text = text.replace("`", "")
    position = 0
    for match in BOLD_RE.finditer(text):
        _run(paragraph, text[position:match.start()], size, italic, color, bold)
        _run(paragraph, match.group(1), size, italic, color, True)
        position = match.end()
    _run(paragraph, text[position:], size, italic, color, bold)


def _run(paragraph, text, size, italic, color, bold):
    if not text:
        return
    run = paragraph.add_run(text)
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.italic = italic
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)


def _setup(document):
    section = document.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2)
    section.right_margin = Cm(1.5)

    normal = document.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(14)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.first_line_indent = Cm(1.25)


def _heading(document, text, level):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.space_before = Pt(18 if level == 2 else 0)
    paragraph.paragraph_format.space_after = Pt(8)
    paragraph.paragraph_format.keep_with_next = True
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if level == 2 else WD_ALIGN_PARAGRAPH.CENTER
    if level == 1:
        _runs(paragraph, text, size=18, color=ACCENT, bold=True)
    else:
        _runs(paragraph, text, size=15, color=ACCENT, bold=True)
    return paragraph


def _quote(document, lines):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0.75)
    paragraph.paragraph_format.space_after = Pt(10)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        _runs(paragraph, line, size=11, italic=True, color=MUTED)


def _bullet(document, text):
    paragraph = document.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.space_after = Pt(4)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    _runs(paragraph, text, size=13)


def _table(document, rows):
    header, body = rows[0], rows[1:]
    table = document.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text in zip(table.rows[0].cells, header):
        cell.text = ""
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.line_spacing = 1.0
        paragraph.paragraph_format.space_after = Pt(2)
        _runs(paragraph, text, size=10, bold=True)
    for row in body:
        cells = table.add_row().cells
        for cell, text in zip(cells, row):
            cell.text = ""
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.0
            paragraph.paragraph_format.space_after = Pt(2)
            _runs(paragraph, text, size=10)


def _split_table_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def convert(md_path: str = MD_PATH, docx_path: str = DOCX_PATH) -> str:
    with open(md_path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()

    document = Document()
    _setup(document)

    quote: list[str] = []
    table: list[list[str]] = []
    buffer: list[str] = []

    def flush_quote():
        if quote:
            _quote(document, list(quote))
            quote.clear()

    def flush_table():
        if table:
            _table(document, list(table))
            table.clear()
            document.add_paragraph().paragraph_format.space_after = Pt(2)

    def flush_paragraph():
        if buffer:
            paragraph = document.add_paragraph()
            _runs(paragraph, " ".join(buffer))
            buffer.clear()

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if stripped.startswith("|"):
            flush_paragraph()
            flush_quote()
            if set(stripped) <= set("|-: "):
                continue
            table.append(_split_table_row(stripped))
            continue
        flush_table()

        if stripped.startswith(">"):
            flush_paragraph()
            quote.append(stripped[1:].strip())
            continue
        flush_quote()

        if not stripped or stripped == "---":
            flush_paragraph()
            continue
        if stripped.startswith("## "):
            flush_paragraph()
            _heading(document, stripped[3:], 2)
        elif stripped.startswith("# "):
            flush_paragraph()
            _heading(document, stripped[2:], 1)
        elif stripped.startswith(("- ", "* ")):
            flush_paragraph()
            _bullet(document, stripped[2:])
        else:
            buffer.append(stripped)

    flush_paragraph()
    flush_quote()
    flush_table()

    document.save(docx_path)
    return docx_path


def main() -> int:
    path = convert()
    print(f"Документ: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
