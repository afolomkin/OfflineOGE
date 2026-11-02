# -*- coding: utf-8 -*-
"""Пересъёмка раздела «Навыки ученика» в центре статистики."""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()

from app.stats.hub import StatisticsHubWindow
from app.stats import ui_style
from app.skills.student_panel import StudentSkillsPanel

hub = StatisticsHubWindow(L.root)
L.pump(2.0)
hub._set_active_section("student_skills")
hub._clear_content()
frame = tk.Frame(hub.current_content_frame if hub.current_content_frame else hub.content_container, bg=ui_style.PAGE_BG)
frame.pack(fill="both", expand=True)
panel = StudentSkillsPanel(frame)
L.pump(1.5)

klass = "9а"
panel.class_cb.set(klass)
panel._update_surnames()
L.pump(0.4)
entries = panel.all_classes.get(klass, {})
best = None
for sn, lst in entries.items():
    if lst:
        fn, oc, sid = lst[0]
        best = (sn, fn, oc)
        break
print("picked:", best, flush=True)

panel.surname_cb.set(best[0])
panel._on_surname_selected()
panel.name_cb.set(best[1])
panel._update_patrs()
panel.patr_cb.set(best[2])
panel._open_report()
L.pump(2.0)

print("report children:", len(panel.report_container.winfo_children()), flush=True)
hub.window.focus_force()
panel.class_cb.focus_set()
L.pump(0.6)
L.grab_tk(hub.window, "stats_05_student_skills", settle=1.5)
L.root.destroy()
