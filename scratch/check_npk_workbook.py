# -*- coding: utf-8 -*-
"""Проверка: конвертация docx -> pdf через Word, рендер страниц в png."""
import glob
import os
import sys

import win32com.client

DOCX = sorted(glob.glob(r"C:\Users\Admin\Desktop\VS_proga\OfflineOGE\docs\*.docx"))[-1]
PDF = r"C:\Users\Admin\AppData\Local\Temp\opencode\npk_workbook.pdf"
OUTDIR = r"C:\Users\Admin\AppData\Local\Temp\opencode\npk_pages"
os.makedirs(OUTDIR, exist_ok=True)

word = win32com.client.DispatchEx("Word.Application")
word.Visible = False
word.DisplayAlerts = 0
try:
    doc = word.Documents.Open(DOCX, ReadOnly=True)
    pages = doc.ComputeStatistics(2)
    doc.ExportAsFixedFormat(PDF, 17)
    doc.Close(0)
finally:
    word.Quit()

print("docx:", os.path.basename(DOCX))
print("pages:", pages)
print("pdf:", PDF, os.path.getsize(PDF))

import pymupdf

pdf = pymupdf.open(PDF)
print("pdf pages:", pdf.page_count)
for i, page in enumerate(pdf):
    pix = page.get_pixmap(dpi=110)
    path = os.path.join(OUTDIR, f"p{i + 1}.png")
    pix.save(path)
print("rendered to", OUTDIR)