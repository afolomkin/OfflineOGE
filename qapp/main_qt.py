import os
import sys
import threading

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PACKAGE_DIR not in sys.path:
    sys.path.insert(0, PACKAGE_DIR)

from app import _state
from app.core import settings_repo, tasks_repository, test_history_repo  # noqa: F401 — triggers _deps before Qt
from app.core.data_manager import read_students_from_db  # noqa: F401 — triggers _deps before Qt
from app.core.utils import Utils

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from qapp.ui_qt.theme import Theme
from qapp.ui_qt.main_window import MainWindow


def _read_set_txt():
    if getattr(sys, "frozen", False):
        st = os.path.join(os.path.dirname(sys.executable), "set.txt")
        try:
            with open(st, "r", encoding="utf-8") as f:
                return f.read().strip()
        except: pass
    try:
        st = os.path.join(os.path.dirname(__file__), "..", "set.txt")
        st = os.path.normpath(st)
        if os.path.exists(st):
            with open(st, "r", encoding="utf-8") as f:
                return f.read().strip()
    except: pass
    try:
        st = os.path.join(os.path.dirname(__file__), "set.txt")
        if os.path.exists(st):
            with open(st, "r", encoding="utf-8") as f:
                return f.read().strip()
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

    try:
        _state.utils = Utils(_state.filepath)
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
    from qapp.ui_qt.bridge import app_bridge  # noqa: F401
    # Импорт редактора — подключает сигнал моста к слоту
    from qapp.editors.tasks_editor_qt import _setup_bridge  # noqa: F401
    _setup_bridge()

    win = MainWindow()
    win.showMaximized()

    app.exec()


def main(ver=""):
    _bootstrap_state()
    if ver:
        _state.vers = _state.vers or f"Версия {ver}"

    import customtkinter as ctk
    root = ctk.CTk()
    root.withdraw()
    _state.nachalo = root

    t = threading.Thread(target=_run_qt, daemon=True)
    t.start()

    root.mainloop()


if __name__ == "__main__":
    main()
