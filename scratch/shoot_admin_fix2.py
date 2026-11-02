# -*- coding: utf-8 -*-
"""Повторный захват: динамика, отчёт по теории, переписка."""
import os
import sys
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()
from app.core import settings_repo

PASSWORD = settings_repo.get_admin_password() or "1234"
L.auto_passwords(PASSWORD)

from app.admin.panel import AdminPanelWindow

AdminPanelWindow()
L.pump(2.5)
tops = [w for w in L.root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_width() > 400]
WIN = max(tops, key=lambda t: t.winfo_width() * t.winfo_height())


def nav(text):
    target = text.lower()
    for w in L.walk(WIN):
        try:
            label = str(w.cget("text")).lower().replace("↗", "").strip()
        except Exception:
            continue
        if label == target or label.startswith(target):
            if hasattr(w, "invoke"):
                w.invoke()
                return True
    print("nav not found:", text, flush=True)
    return False


def cascade(win, klass="9а", passes=6):
    combos = [w for w in L.walk(win) if isinstance(w, ttk.Combobox)]
    for _ in range(passes):
        for cb in combos:
            vals = [v for v in cb["values"] if str(v).strip()]
            if not vals or cb.get() in vals:
                continue
            cb.set(klass if klass in vals else vals[0])
            cb.event_generate("<<ComboboxSelected>>")
            L.pump(0.5)
            break


print("-> dynamics", flush=True)
nav("Динамика")
L.pump(2.5)
cascade(WIN)
L.click_button(WIN, "Показать динамику")
L.pump(3.0)
L.grab_tk(WIN, "admin_08_dynamics", settle=2.0)

print("-> theory report", flush=True)
nav("Отчёт по теории")
L.pump(2.5)
cascade(WIN)
L.click_button(WIN, "Показать")
L.pump(3.0)
L.grab_tk(WIN, "admin_10_theory_report", settle=2.0)

print("-> messages", flush=True)
nav("Переписка")
L.pump(3.0)
opened = False
for w in L.walk(WIN):
    try:
        if not w.bind("<Button-1>"):
            continue
        text = str(w.cget("text"))
    except Exception:
        continue
    if "Лебедев" in text:
        print("chat label:", text, flush=True)
        w.event_generate("<Button-1>", x=5, y=5)
        opened = True
        break
print("chat opened:", opened, flush=True)
L.pump(3.0)
L.grab_tk(WIN, "admin_11_messages", settle=2.0)

L.root.destroy()
