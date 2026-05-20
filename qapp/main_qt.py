"""Qt entry point for the PySide6 version of OfflineOGE.

Run with:

    python -m qapp.main_qt
"""
from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QApplication

from qapp import _state
from qapp.core import settings_repo
from qapp.ui_qt.main_window import MainWindow, MainWindowState
from qapp.ui_qt.theme import Theme

VERS = "Версия 3.2.9-050526 · Qt"


def _read_filepath() -> str:
    try:
        with open("set.txt", "r", encoding="utf-8") as fp:
            return fp.read().strip()
    except FileNotFoundError:
        return ""


def _bootstrap_state() -> MainWindowState:
    _state.vers = VERS
    _state.filepath = _read_filepath()
    if _state.filepath:
        _state.GRAPH_START_DATE, _state.GRAPH_END_DATE = settings_repo.get_date_range(
            _state.filepath,
            default_start="2022-09-01",
            default_end="2026-12-31",
        )
        organization_name = (
            settings_repo.get_setting(_state.filepath, "organization_name", "") or ""
        ).strip()
    else:
        _state.GRAPH_START_DATE = "2022-09-01"
        _state.GRAPH_END_DATE = "2026-12-31"
        organization_name = ""
    return MainWindowState(
        filepath=_state.filepath,
        version=_state.vers,
        graph_start_date=_state.GRAPH_START_DATE,
        graph_end_date=_state.GRAPH_END_DATE,
        organization_name=organization_name,
    )


def main() -> int:
    state = _bootstrap_state()
    if not state.filepath:
        print(
            "[qapp.qt] Внимание: файл set.txt не найден или пуст. "
            "Главное окно запустится, но графики и БД будут недоступны.",
            file=sys.stderr,
        )
    elif not os.path.isdir(state.filepath):
        print(
            f"[qapp.qt] Внимание: рабочий каталог '{state.filepath}' не существует. "
            "Графики и БД будут недоступны.",
            file=sys.stderr,
        )

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("OfflineOGE")
    app.setStyleSheet(Theme.stylesheet())
    window = MainWindow(state)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
