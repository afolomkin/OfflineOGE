# -*- coding: utf-8 -*-
"""Дамп заполненного учеником рабочего листа в текст."""
import sys
import io

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

SRC = r"C:\Users\Admin\Downloads\NPK_Vzlyot_Rabochiy_list_uchenika.docx"
OUT = r"C:\Users\Admin\AppData\Local\Temp\opencode\student_answers.txt"


def iter_block_items(parent):
    body = parent.element.body
    for child in body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, parent)
        elif child.tag.endswith("}tbl"):
            yield Table(child, parent)


doc = Document(SRC)
lines = []
t_idx = 0
for block in iter_block_items(doc):
    if isinstance(block, Paragraph):
        text = block.text.strip()
        if text:
            lines.append("[P] " + text)
    else:
        t_idx += 1
        lines.append(f"===== ТАБЛИЦА {t_idx} ({len(block.rows)}x{len(block.columns)}) =====")
        for r_i, row in enumerate(block.rows):
            cells = []
            seen = set()
            for c in row.cells:
                if id(c._tc) in seen:
                    continue
                seen.add(id(c._tc))
                cells.append(" ".join(c.text.split()))
            lines.append(f"  R{r_i}: " + " || ".join(cells))

text = "\n".join(lines)
with io.open(OUT, "w", encoding="utf-8") as f:
    f.write(text)
print("chars:", len(text), "tables:", t_idx)
print("out:", OUT)