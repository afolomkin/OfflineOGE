# -*- coding: utf-8 -*-
"""Скриншоты окна тестирования, теории и черновика."""
import json
import math
import os
import sqlite3
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()

from app import _state
from app.testing.adaptive_variant import build_adaptive_variant
from app.testing.oge_variant import OgeVariantWindow

db = os.path.join(_state.filepath, "database.db")
conn = sqlite3.connect(db)
row = conn.execute(
    "select id, lname, fname, och, level, skills from students where klass='9а' order by id limit 1"
).fetchone()
conn.close()
student_id, lname, fname, och, level, skills_json = row
skills = json.loads(skills_json) if skills_json else {}
images = build_adaptive_variant(
    base_path=_state.filepath, level=level or 0, student_skills=skills, db_path=db
)
print("tasks:", images, flush=True)

# для наглядности первым заданием ставим задание со схемой
diagram_idx = next((i for i, p in enumerate(images) if "pol26_04_6" in str(p)), None)
if diagram_idx:
    images = [images[diagram_idx]] + [p for i, p in enumerate(images) if i != diagram_idx]

_state.pending_test_data = {
    "student": ["9а", lname, fname, och, "4827361", "2025-12-10"],
    "images": images,
}
OgeVariantWindow()
L.pump(5.0)

tops = [w for w in L.root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_width() > 600]
WIN = max(tops, key=lambda t: t.winfo_width() * t.winfo_height())

# выбрать задание с картинкой
image_idx = next((i for i, p in enumerate(images) if str(p).lower().endswith((".jpg", ".jpeg", ".png"))), None)
print("image task index:", image_idx, flush=True)
if image_idx is not None:
    for w in L.walk(WIN):
        try:
            if str(w.cget("text")).strip() == str(image_idx + 1) and hasattr(w, "invoke"):
                w.invoke()
                break
        except Exception:
            continue
    L.pump(3.0)

L.grab_tk(WIN, "test_01_variant", settle=2.0)

if L.click_button(WIN, "Теория"):
    L.pump(2.5)
    extra = [w for w in L.root.winfo_children() if isinstance(w, tk.Toplevel) and w is not WIN]
    if extra:
        t = extra[-1]
        L.grab_tk(t, "test_02_theory", settle=1.5)
        t.destroy()
        L.pump(0.5)

# режим черновика и несколько штрихов на холсте
if L.click_button(WIN, "Черновик"):
    L.pump(1.5)
    canvas = None
    best = 0
    for w in L.walk(WIN):
        if isinstance(w, tk.Canvas):
            area = w.winfo_width() * w.winfo_height()
            if area > best:
                best = area
                canvas = w
    print("canvas:", canvas, best, flush=True)
    if canvas is not None:
        # кружок и подчёркивание — как пометки ученика на схеме
        cx, cy, r = 430, 300, 55
        canvas.event_generate("<Button-1>", x=cx + r, y=cy)
        for step in range(1, 60):
            angle = 2 * math.pi * step / 59
            canvas.event_generate(
                "<B1-Motion>",
                x=int(cx + r * math.cos(angle)),
                y=int(cy + r * 0.7 * math.sin(angle)),
                state=0x100,
            )
            L.root.update()
        canvas.event_generate("<ButtonRelease-1>", x=cx + r, y=cy)
        canvas.event_generate("<Button-1>", x=360, y=430)
        for step in range(1, 30):
            canvas.event_generate("<B1-Motion>", x=360 + step * 7, y=430 + int(4 * math.sin(step / 3.0)), state=0x100)
            L.root.update()
        canvas.event_generate("<ButtonRelease-1>", x=360 + 29 * 7, y=430)
    L.pump(1.5)
    L.grab_tk(WIN, "test_03_draft", settle=1.5)

L.root.destroy()
