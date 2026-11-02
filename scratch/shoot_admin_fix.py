# -*- coding: utf-8 -*-
"""Дозахват проблемных разделов админ-панели: диалог пароля, навыки ученика, динамика, отчёт по теории, переписка."""
import os
import sys
import time
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()
from app.core import settings_repo

PASSWORD = settings_repo.get_admin_password() or "1234"


def capture_dialog(win):
    try:
        win.attributes("-alpha", 1.0)
    except Exception:
        pass
    for _ in range(25):
        win.update_idletasks()
        win.update()
        time.sleep(0.04)
    L.grab_tk(win, "admin_00_password", settle=0.1)


L.auto_passwords(PASSWORD, on_dialog=capture_dialog)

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


def cascade_combos(win, klass="9а", passes=5):
    """Последовательно заполняет связанные выпадающие списки, имитируя выбор."""
    combos = [w for w in L.walk(win) if isinstance(w, ttk.Combobox)]
    print("combos:", [(c.get(), len(c["values"])) for c in combos], flush=True)
    for _ in range(passes):
        changed = False
        for cb in combos:
            vals = [v for v in cb["values"] if str(v).strip()]
            if not vals:
                continue
            current = cb.get()
            if current in vals:
                continue
            pick = klass if klass in vals else vals[0]
            cb.set(pick)
            cb.event_generate("<<ComboboxSelected>>")
            L.pump(0.6)
            changed = True
            break
        if not changed:
            break


def shoot(name, wait=3.5):
    L.pump(wait)
    L.grab_tk(WIN, name, settle=2.0)


print("-> student skills", flush=True)
nav("Навыки ученика")
L.pump(3.0)
cascade_combos(WIN)
for btn in ("Показать отчёт", "Построить", "Показать"):
    L.click_button(WIN, btn)
    L.pump(1.5)
shoot("admin_04_student_skills")

print("-> dynamics", flush=True)
nav("Динамика")
L.pump(3.0)
cascade_combos(WIN)
for btn in ("Построить", "Показать", "Обновить"):
    L.click_button(WIN, btn)
    L.pump(2.0)
shoot("admin_08_dynamics")

print("-> theory report", flush=True)
nav("Отчёт по теории")
L.pump(3.0)
cascade_combos(WIN)
for btn in ("Построить", "Показать", "Обновить"):
    L.click_button(WIN, btn)
    L.pump(2.0)
shoot("admin_10_theory_report")

print("-> messages", flush=True)
nav("Переписка")
L.pump(3.0)
clicked = False
for w in L.walk(WIN):
    try:
        bound = bool(w.bind("<Button-1>"))
        cls = w.winfo_class()
    except Exception:
        continue
    if bound and cls == "Frame" and w.winfo_rootx() - WIN.winfo_rootx() < 500:
        w.event_generate("<Button-1>", x=5, y=5)
        clicked = True
        break
print("chat click:", clicked, flush=True)
L.pump(2.5)
shoot("admin_11_messages")

L.root.destroy()
