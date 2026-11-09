# -*- coding: utf-8 -*-
"""Скриншоты главного меню и его разделов для документации.

Работает на копии демо-данных (scratch/demo_data), поэтому база в fle/
не затрагивается.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(REPO, "scratch", "demo_data")
OUT = os.path.join(REPO, "scratch", "shots", "menu")
os.makedirs(OUT, exist_ok=True)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

sys.path.insert(0, REPO)

import app.main_qt as mq  # noqa: E402

mq.read_set_txt = lambda: DEMO

from app import _state  # noqa: E402

mq._bootstrap_state()

from PySide6.QtWidgets import QMessageBox  # noqa: E402

app = mq._create_app()

# Модальные окна не должны блокировать автоматическую съёмку.
for _name in ("warning", "information", "critical"):
    setattr(QMessageBox, _name, staticmethod(lambda *a, **k: QMessageBox.Ok))


def pump(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def fill_selector(selector) -> None:
    """Выбирает первого доступного ученика в связанных списках."""
    class_combo = selector.class_combo.combo
    classes = [class_combo.itemText(i) for i in range(class_combo.count()) if class_combo.itemText(i)]
    if not classes:
        return
    class_combo.setCurrentText(classes[0])
    pump(0.4)
    for wrapper in (selector.surname_combo, selector.name_combo, selector.patronymic_combo):
        combo = wrapper.combo
        values = [combo.itemText(i) for i in range(combo.count()) if combo.itemText(i)]
        if values:
            combo.setCurrentText(values[0])
            pump(0.3)


def shot(widget, name: str, settle: float = 1.2) -> str:
    pump(settle)
    pixmap = widget.grab()
    path = os.path.join(OUT, name + ".png")
    pixmap.save(path)
    print(f"saved {name}.png {pixmap.width()}x{pixmap.height()}", flush=True)
    return path


from app.ui_qt.main_window import MainWindow, _AboutDialog  # noqa: E402

win = MainWindow()
win.showMaximized()
pump(6.0)
shot(win, "menu_01_home", settle=0.5)

# --- Тестирование ---------------------------------------------------------
win.sidebar._buttons["testing"].click()
pump(2.0)
fill_selector(win.testing_panel.selector)
pump(1.0)
shot(win, "menu_02_testing", settle=0.5)

# --- Мой прогресс: выбор ученика ------------------------------------------
from app.ui_qt.student.picker import StudentPickerDialog  # noqa: E402

dialog = StudentPickerDialog(win)
dialog.show()
pump(1.5)

selector = dialog.selector
fill_selector(selector)
pump(1.0)
shot(dialog, "menu_03_profile_picker", settle=0.5)

student = selector.current_student()
dialog.close()
pump(0.5)

# --- Мой прогресс: кабинет ученика ----------------------------------------
if student is not None:
    win.open_cabinet(student)
    pump(4.0)
    shot(win, "menu_04_cabinet", settle=0.5)
    win.close_cabinet("manual")
    pump(1.0)

# --- Статистика -----------------------------------------------------------
from app.ui_qt.stats.window import StatisticsWindow  # noqa: E402

stats = StatisticsWindow()
stats.showMaximized()
pump(5.0)
shot(stats, "menu_05_stats", settle=0.5)
stats.close()
pump(0.5)

# --- Администратор: пароль и панель ---------------------------------------
from app.ui_qt.admin.window import AdminWindow, PasswordDialog  # noqa: E402

password = PasswordDialog(win)
password.show()
pump(1.0)
shot(password, "menu_06_admin_password", settle=0.5)
password.close()
pump(0.5)

admin = AdminWindow(win)
admin.showMaximized()
pump(6.0)
shot(admin, "menu_07_admin", settle=0.5)
admin.close()
pump(0.5)

# --- О программе ----------------------------------------------------------
_state.vers = "Версия 4.0.6"
about = _AboutDialog(win)
about.show()
pump(2.0)
shot(about, "menu_08_about", settle=0.5)
about.close()
pump(0.5)

win.close()
pump(0.5)
print("DONE", flush=True)
