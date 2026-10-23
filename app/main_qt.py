import os
import sys
import threading
import sqlite3

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PACKAGE_DIR not in sys.path:
    sys.path.insert(0, PACKAGE_DIR)

from app import _state
from app.core import settings_repo, tasks_repository, test_history_repo  # noqa: F401 — triggers _deps before Qt
from app.core.data_manager import read_students_from_db  # noqa: F401 — triggers _deps before Qt
from app.core.utils import Utils
from app.core.settings_repo import ensure_settings_table

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from app.ui_qt.theme import Theme
from app.ui_qt.main_window import MainWindow


def _read_set_txt():
    if getattr(sys, "frozen", False):
        st = os.path.join(os.path.dirname(sys.executable), "set.txt")
        try:
            with open(st, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw:
                return raw if os.path.isabs(raw) else os.path.normpath(os.path.join(os.path.dirname(st), raw))
        except: pass
    try:
        st = os.path.join(os.path.dirname(__file__), "..", "set.txt")
        st = os.path.normpath(st)
        if os.path.exists(st):
            with open(st, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw:
                return raw if os.path.isabs(raw) else os.path.normpath(os.path.join(os.path.dirname(st), raw))
    except: pass
    try:
        st = os.path.join(os.path.dirname(__file__), "set.txt")
        if os.path.exists(st):
            with open(st, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw:
                return raw if os.path.isabs(raw) else os.path.normpath(os.path.join(os.path.dirname(st), raw))
    except: pass
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return ""


def _bootstrap_state():
    fp = _read_set_txt()
    if not fp:
        if getattr(sys, "frozen", False):
            fp = os.path.dirname(sys.executable)
        else:
            fp = os.path.join(os.path.dirname(__file__), "..")
    _state.filepath = os.path.normpath(fp)

    try:
        _state.vers = settings_repo.get_setting(_state.filepath, "version", "")
    except:
        pass

    try:
        sd = settings_repo.get_date_range(
            _state.filepath,
            default_start="2022-09-01",
            default_end="2026-12-31",
        )
        if sd:
            _state.GRAPH_START_DATE, _state.GRAPH_END_DATE = sd
    except:
        pass

    # Миграция схемы БД — добавляет колонки academic_year, school и т.д.
    try:
        db_path = os.path.join(_state.filepath, "database.db")
        if os.path.exists(db_path):
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute("PRAGMA table_info(students)")
            existing_cols = {row[1] for row in c.fetchall()}
            if "academic_year" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
            if "school" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")
            if "plant_stage" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN plant_stage INTEGER NOT NULL DEFAULT 0")
                c.execute("""
                    UPDATE students SET plant_stage = (
                        SELECT CASE WHEN COUNT(*) > 7 THEN 7 ELSE COUNT(*) END
                        FROM test_history
                        WHERE test_history.student_id = students.id
                        AND test_history.grade > 2
                    )
                """)
            if "is_exam" not in existing_cols:
                c.execute("ALTER TABLE students ADD COLUMN is_exam INTEGER NOT NULL DEFAULT 0")

            c.execute("PRAGMA table_info(test_history)")
            th_cols = {row[1] for row in c.fetchall()}
            if "academic_year" not in th_cols:
                c.execute("ALTER TABLE test_history ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
                c.execute("""
                    UPDATE test_history 
                    SET academic_year = COALESCE(
                        (SELECT students.academic_year FROM students WHERE students.id = test_history.student_id),
                        ''
                    )
                    WHERE academic_year = '' OR academic_year IS NULL
                """)
            conn.commit()
            conn.close()
    except Exception as e:
        print(f"[schema_migration] {e}")

    try:
        _state.utils = Utils(_state.filepath)
    except:
        pass

    try:
        _state.current_academic_year = settings_repo.get_current_academic_year(
            _state.filepath
        )
        _state.current_school = settings_repo.get_current_school(_state.filepath)
        _state.grade_thresholds = settings_repo.get_grade_thresholds(_state.filepath)
        _state.subject_name = settings_repo.get_subject_name(_state.filepath)
        _state.oge_title = settings_repo.get_oge_title(_state.filepath)
        _state.max_tasks = settings_repo.get_task_count(_state.filepath)
    except:
        pass

    print(f"[Qt] Filepath: {_state.filepath}")


def _run_qt():
    """Запускает Qt-приложение в фоновом потоке."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)

    font = QFont()
    font.setFamilies([Theme.FONT_FAMILY])
    font.setPointSize(Theme.FONT_SIZE_NORMAL)
    app.setFont(font)

    app.setStyleSheet(Theme.qss())

    # Импорт моста в Qt-потоке — QObject создаётся здесь
    from app.ui_qt.bridge import app_bridge  # noqa: F401
    # Импорт редакторов — подключает сигналы моста к слотам
    from app.editors.tasks_editor_qt import _setup_bridge  # noqa: F401
    _setup_bridge()
    from app.skills.skills_editor_qt import _setup_bridge as _setup_skills_bridge  # noqa: F401
    _setup_skills_bridge()

    win = MainWindow()
    win.showMaximized()

    app.exec()


def _compute_scale(root):
    """Повторяет логику легаси-ветки: масштаб относительно 1920×1080."""
    try:
        scale = min(
            root.winfo_screenwidth() / 1920,
            root.winfo_screenheight() / 1080,
        )
        _state.SCALE_FACTOR = max(0.7, min(scale, 1.5))
    except Exception:
        _state.SCALE_FACTOR = 1.0


def main(ver=""):
    _bootstrap_state()
    if ver:
        _state.vers = _state.vers or f"Версия {ver}"

    import customtkinter as ctk
    from app.ui.theme import Theme as TkTheme

    root = ctk.CTk()
    _state.nachalo = root

    # Единый стиль для всех легаси-окон (статистика, админка, тест):
    # шрифты, ttk-тема, цвета customtkinter, шрифты matplotlib.
    _compute_scale(root)
    TkTheme.apply_global_style(root)
    root.configure(fg_color=TkTheme.BG_BASE)

    root.withdraw()

    t = threading.Thread(target=_run_qt, daemon=True)
    t.start()

    root.mainloop()


if __name__ == "__main__":
    main()
