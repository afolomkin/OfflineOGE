"""Entry point for the OfflineOGE application (modular ``app/`` package).

This mirrors the startup sequence at the top of start.py:

1. Create the splash window.
2. Read ``set.txt`` (путь к рабочей папке) и поднять интервал дат графиков
   из таблицы ``settings`` в ``database.db``.
3. Import heavy third-party libraries, stepping the splash progress
   bar between groups so the user sees the same UX as before.
4. Wire the long-lived singletons into :mod:`app._state` (``utils``,
   constants, cyrillic keysym map).
5. Import the class modules and call :func:`main` to build the
   main window.

start.py itself is untouched and remains a working fallback.
"""
from __future__ import annotations

import os as _os
import sys as _sys

from app import _state
from app import splash as _splash
from app.core import settings_repo as _settings_repo


_state.vers = "Версия 3.2.9-050526"
_splash.show(_state.vers)


_splash.update_progress(5, "Чтение настроек...")
if getattr(_sys, "frozen", False):
    _exe_dir = _os.path.dirname(_sys.executable)
    _set_txt = _os.path.join(_exe_dir, "set.txt")
    try:
        _state.filepath = open(_set_txt).read().strip()
        if not _os.path.isabs(_state.filepath):
            _state.filepath = _os.path.normpath(_os.path.join(_exe_dir, _state.filepath))
    except FileNotFoundError:
        _state.filepath = _exe_dir
else:
    try:
        _state.filepath = open("set.txt").read().strip()
        if not _os.path.isabs(_state.filepath):
            _state.filepath = _os.path.normpath(_os.path.join(_os.getcwd(), _state.filepath))
    except FileNotFoundError:
        _state.filepath = ""
_state.GRAPH_START_DATE, _state.GRAPH_END_DATE = _settings_repo.get_date_range(
    _state.filepath,
    default_start="2022-09-01",
    default_end="2026-12-31",
)
_state.current_academic_year = _settings_repo.get_current_academic_year(_state.filepath)
_state.current_school = _settings_repo.get_current_school(_state.filepath)
_state.grade_thresholds = _settings_repo.get_grade_thresholds(_state.filepath)
_state.subject_name = _settings_repo.get_subject_name(_state.filepath)
_state.oge_title = _settings_repo.get_oge_title(_state.filepath)
_state.max_tasks = _settings_repo.get_task_count(_state.filepath)

if _state.current_academic_year:
    try:
        _ay_start, _ay_end = _settings_repo.academic_year_to_date_range(_state.current_academic_year)
        _state.GRAPH_START_DATE = _ay_start
        _state.GRAPH_END_DATE = _ay_end
    except Exception:
        pass

# Миграция схемы БД — добавляет колонки academic_year, school
try:
    import sqlite3
    _db_path = _os.path.join(_state.filepath, "database.db") if _state.filepath else ""
    if _db_path and _os.path.exists(_db_path):
        _conn = sqlite3.connect(_db_path)
        _c = _conn.cursor()
        _c.execute("PRAGMA table_info(students)")
        _existing_cols = {_row[1] for _row in _c.fetchall()}
        if "academic_year" not in _existing_cols:
            _c.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
        if "school" not in _existing_cols:
            _c.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")
        if "plant_stage" not in _existing_cols:
            _c.execute("ALTER TABLE students ADD COLUMN plant_stage INTEGER NOT NULL DEFAULT 0")
            _c.execute("""
                UPDATE students SET plant_stage = (
                    SELECT CASE WHEN COUNT(*) > 7 THEN 7 ELSE COUNT(*) END
                    FROM test_history
                    WHERE test_history.student_id = students.id
                    AND test_history.grade > 2
                )
            """)
        if "is_exam" not in _existing_cols:
            _c.execute("ALTER TABLE students ADD COLUMN is_exam INTEGER NOT NULL DEFAULT 0")

        _c.execute("PRAGMA table_info(test_history)")
        _th_cols = {_row[1] for _row in _c.fetchall()}
        if "academic_year" not in _th_cols:
            _c.execute("ALTER TABLE test_history ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
            _c.execute("""
                UPDATE test_history 
                SET academic_year = COALESCE(
                    (SELECT students.academic_year FROM students WHERE students.id = test_history.student_id),
                    ''
                )
                WHERE academic_year = '' OR academic_year IS NULL
            """)
        _conn.commit()
        _conn.close()
except Exception as _e:
    print(f"[schema_migration] {_e}")


_splash.update_progress(10, "Загрузка базовых модулей...")
from tkinter import LabelFrame  # noqa: E402,F401

_splash.update_progress(15, "Загрузка системных модулей...")
import textwrap  # noqa: E402,F401
import ctypes  # noqa: E402,F401
import os  # noqa: E402,F401
import random  # noqa: E402,F401
import glob  # noqa: E402,F401
import json  # noqa: E402,F401
import time  # noqa: E402,F401
import threading  # noqa: E402,F401
import socket  # noqa: E402,F401
import webbrowser  # noqa: E402,F401
import shutil  # noqa: E402,F401
import subprocess  # noqa: E402,F401
import csv  # noqa: E402,F401
import getpass  # noqa: E402,F401

_splash.update_progress(25, "Загрузка модулей времени и данных...")
from datetime import datetime, timedelta  # noqa: E402,F401
from collections import Counter, defaultdict  # noqa: E402,F401
from tkinter import (  # noqa: E402,F401
    Toplevel, Frame, Button, Entry, Canvas, StringVar, BooleanVar, IntVar,
    PhotoImage, NW, CENTER, END, LEFT, RIGHT, TOP, BOTTOM, BOTH, X, Y,
    VERTICAL, HORIZONTAL, EW, NS, N, S, E, W, INSERT, FLAT, SOLID,
    messagebox, simpledialog, scrolledtext, ttk, filedialog, Scrollbar,
)

_splash.update_progress(40, "Загрузка графических библиотек...")
from PIL import Image, ImageTk, ImageGrab  # noqa: E402,F401
from tkcalendar import DateEntry  # noqa: E402,F401
from pandastable import Table  # noqa: E402,F401

_splash.update_progress(55, "Загрузка PDF библиотек...")
from reportlab.lib.pagesizes import A4  # noqa: E402,F401
from reportlab.pdfgen import canvas as pdf_canvas  # noqa: E402,F401
from reportlab.pdfbase import pdfmetrics  # noqa: E402,F401
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402,F401

_splash.update_progress(65, "Загрузка matplotlib...")
from matplotlib.figure import Figure  # noqa: E402,F401
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402,F401
import matplotlib  # noqa: E402

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt  # noqa: E402,F401

_splash.update_progress(75, "Загрузка numpy и scipy...")
import numpy as np  # noqa: E402,F401
from scipy.ndimage import gaussian_filter  # noqa: E402,F401

_splash.update_progress(80, "Загрузка pandas и seaborn...")
import pandas as pd  # noqa: E402,F401
import seaborn as sns  # noqa: E402,F401

_splash.update_progress(85, "Загрузка customtkinter...")
import customtkinter as ctk  # noqa: E402,F401

_splash.update_progress(90, "Загрузка plotly...")
import plotly.graph_objects as go  # noqa: E402,F401
from plotly.offline import plot  # noqa: E402,F401
from plotly.subplots import make_subplots  # noqa: E402,F401

_splash.update_progress(95, "Загрузка баз данных...")
import sqlite3  # noqa: E402,F401
import chardet  # noqa: E402,F401
import locale  # noqa: E402,F401

_splash.update_progress(100, "Запуск приложения...")
_splash.destroy()


ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")
ctk.DrawEngine.preferred_drawing_method = "polygon_shapes"


try:
    ctk.set_widget_scaling(1.0)
    ctk.set_window_scaling(1.0)
except Exception:
    pass

_state.CYRILLIC_KEYSYM_TO_CHAR = {
    "Cyrillic_a": "а", "Cyrillic_be": "б", "Cyrillic_ve": "в", "Cyrillic_ghe": "г",
    "Cyrillic_de": "д", "Cyrillic_ie": "е", "Cyrillic_zhe": "ж", "Cyrillic_ze": "з",
    "Cyrillic_i": "и", "Cyrillic_i_short": "й", "Cyrillic_ka": "к", "Cyrillic_el": "л",
    "Cyrillic_em": "м", "Cyrillic_en": "н", "Cyrillic_o": "о", "Cyrillic_pe": "п",
    "Cyrillic_er": "р", "Cyrillic_es": "с", "Cyrillic_te": "т", "Cyrillic_u": "у",
    "Cyrillic_ef": "ф", "Cyrillic_ha": "х", "Cyrillic_tse": "ц", "Cyrillic_che": "ч",
    "Cyrillic_sha": "ш", "Cyrillic_shcha": "щ", "Cyrillic_hardsign": "ъ",
    "Cyrillic_yeru": "ы", "Cyrillic_softsign": "ь", "Cyrillic_e": "э",
    "Cyrillic_yu": "ю", "Cyrillic_ya": "я",
    "Cyrillic_IO": "Ё",
    "Cyrillic_A": "А", "Cyrillic_BE": "Б", "Cyrillic_VE": "В", "Cyrillic_GHE": "Г",
    "Cyrillic_DE": "Д", "Cyrillic_IE": "Е", "Cyrillic_ZHE": "Ж", "Cyrillic_ZE": "З",
    "Cyrillic_I": "И", "Cyrillic_I_SHORT": "Й", "Cyrillic_KA": "К", "Cyrillic_EL": "Л",
    "Cyrillic_EM": "М", "Cyrillic_EN": "Н", "Cyrillic_O": "О", "Cyrillic_PE": "П",
    "Cyrillic_ER": "Р", "Cyrillic_ES": "С", "Cyrillic_TE": "Т", "Cyrillic_U": "У",
    "Cyrillic_EF": "Ф", "Cyrillic_HA": "Х", "Cyrillic_TSE": "Ц", "Cyrillic_CHE": "Ч",
    "Cyrillic_SHA": "Ш", "Cyrillic_SHCHA": "Щ", "Cyrillic_HARDSIGN": "Ъ",
    "Cyrillic_YERU": "Ы", "Cyrillic_SOFTSIGN": "Ь", "Cyrillic_E": "Э",
    "Cyrillic_YU": "Ю", "Cyrillic_YA": "Я",
}


if _sys.platform == "win32":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "OGE.MATH.SYSTEM.1.0"
        )
    except Exception:
        pass


from app.core.utils import Utils  # noqa: E402

Utils.check_single_instance()
_state.utils = Utils(_state.filepath)


from app._main_body import main  # noqa: E402


if __name__ == "__main__":
    main()
