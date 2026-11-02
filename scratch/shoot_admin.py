# -*- coding: utf-8 -*-
"""Скриншоты всех разделов админ-панели."""
import os
import sys
import tkinter as tk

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
print("admin window:", WIN.title(), WIN.winfo_geometry(), flush=True)

SECTIONS = [
    ("admin_01_records", "Записи"),
    ("admin_02_users", "Пользователи"),
    ("admin_03_drafts", "Черновики"),
    ("admin_04_student_skills", "Навыки ученика"),
    ("admin_05_skills_report", "Отчёт навыков"),
    ("admin_06_problem_skills", "Проблемные навыки"),
    ("admin_07_priorities", "Приоритеты навыков"),
    ("admin_08_dynamics", "Динамика"),
    ("admin_09_analytics", "Аналитика навыков"),
    ("admin_10_theory_report", "Отчёт по теории"),
    ("admin_11_messages", "Переписка"),
    ("admin_12_labeler", "Редактор навыков"),
    ("admin_13_tasks", "Задания для тестов"),
    ("admin_14_level_recalc", "Корректировка уровней"),
    ("admin_15_level_reset", "Сброс к эталону"),
    ("admin_16_settings", "Настройка"),
]


def find_nav(text):
    """Возвращает кнопку меню по подписи (без учёта пробелов и стрелки)."""
    target = text.lower()
    for w in L.walk(WIN):
        try:
            label = str(w.cget("text")).lower()
        except Exception:
            continue
        label = label.replace("↗", "").strip()
        if label == target or label.startswith(target):
            if hasattr(w, "invoke"):
                return w
    return None


for name, label in SECTIONS:
    print("->", label, flush=True)
    try:
        btn = find_nav(label)
        if btn is None:
            print("   NAV NOT FOUND", label, flush=True)
            continue
        btn.invoke()
        L.pump(3.5)
        L.grab_tk(WIN, name, settle=2.5)
    except Exception as exc:
        import traceback
        print("FAIL", name, repr(exc), flush=True)
        traceback.print_exc()

L.root.destroy()
