# -*- coding: utf-8 -*-
import os

import pymupdf

PDF = r"C:\Users\Admin\AppData\Local\Temp\opencode\npk_text_draft.pdf"
OUT = r"C:\Users\Admin\AppData\Local\Temp\opencode\text_pages"
os.makedirs(OUT, exist_ok=True)
pdf = pymupdf.open(PDF)
for i, page in enumerate(pdf):
    page.get_pixmap(dpi=100).save(os.path.join(OUT, f"p{i+1}.png"))
    text = "".join(page.get_text().split())
    blocks = page.get_text("blocks")
    bottom = max((b[3] for b in blocks), default=0)
    fill = 100.0 * (bottom - 60) / (page.rect.height - 120)
    print(f"p{i+1}: {len(text):4d} зн., заполнение ~{fill:5.1f}%")
