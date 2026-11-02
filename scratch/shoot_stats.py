# -*- coding: utf-8 -*-
"""Скриншоты окна «Центр статистики»."""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()

from app.stats.hub import StatisticsHubWindow
from app.stats import ui_style

hub = StatisticsHubWindow(L.root)
L.pump(2.5)


def show_student_skills():
    """Панель «Навыки ученика» с выбранным учеником и открытым отчётом."""
    from app.skills.student_panel import StudentSkillsPanel

    hub._clear_content()
    frame = tk.Frame(hub.content_container, bg=ui_style.PAGE_BG)
    frame.pack(fill="both", expand=True)
    hub.current_content_frame = frame
    panel = StudentSkillsPanel(frame)
    L.pump(1.2)
    panel.class_cb.set("9а")
    panel._update_surnames()
    L.pump(0.4)
    names = list(panel.surname_cb["values"])
    if names:
        panel.surname_cb.set(names[0])
        panel._on_surname_selected()
        L.pump(0.4)
        panel._open_report()


SCREENS = [
    ("stats_01_class", "_show_class_stats", "class_stats", ()),
    ("stats_02_tasks", "_show_task_stats", "task_stats", ("Построить карту",)),
    ("stats_03_class_dynamics", "_show_class_dynamics", "class_dynamics", ("Показать",)),
    ("stats_04_individual", "_show_individual_analysis", "individual", ()),
    ("stats_05_student_skills", show_student_skills, "student_skills", ()),
    ("stats_06_class_skills", "_show_class_skills", "class_skills", ()),
    ("stats_07_theory", "_show_theory_analysis", "theory_analysis", ("Анализировать",)),
    ("stats_08_theory_graph", "_show_theory_graph", "theory_graph", ("Построить график",)),
    ("stats_09_class_progress", "_show_teacher_report", "teacher_report", ("Построить",)),
    ("stats_10_errors", "_show_error_analysis", "error_analysis", ("Анализировать",)),
    ("stats_11_fatigue", "_show_fatigue_analysis", "fatigue_analysis", ("Построить",)),
    ("stats_12_patterns", "_show_pattern_analysis", "pattern_analysis", ("Анализировать",)),
]

for name, target, section, buttons in SCREENS:
    print(name, flush=True)
    try:
        if callable(target):
            target()
        else:
            getattr(hub, target)()
        hub._set_active_section(section)
        L.pump(1.5)
        for b in buttons:
            L.click_button(hub.current_content_frame, b)
            L.pump(2.0)
        L.grab_tk(hub.window, name, settle=2.5)
    except Exception as exc:
        import traceback
        print("FAIL", name, repr(exc), flush=True)
        traceback.print_exc()

L.root.destroy()
