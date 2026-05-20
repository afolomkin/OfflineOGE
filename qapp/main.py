from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from qapp.router import Router
from qapp.state import AppState
from qapp.theme import apply_theme
from qapp.views.main_view import MainWindow

VERS = "Версия 3.2.9-050526 · PySide6"


def _read_filepath() -> str:
    try:
        with open("set.txt", "r", encoding="utf-8") as fp:
            return fp.read().strip()
    except FileNotFoundError:
        return ""


def _read_organization_name(filepath: str) -> str:
    if not filepath:
        return ""
    try:
        from app.core import settings_repo

        return (settings_repo.get_setting(filepath, "organization_name", "") or "").strip()
    except Exception:
        return ""


def _bootstrap_state() -> AppState:
    filepath = _read_filepath()
    return AppState(
        vers=VERS,
        filepath=filepath,
        organization_name=_read_organization_name(filepath),
    )


def main() -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("OfflineOGE")
    app.setOrganizationName("OfflineOGE")
    app.setWindowIcon(QIcon(".any_files/pictures/logo.png"))
    state = _bootstrap_state()
    apply_theme(app)
    router = Router()
    window = MainWindow(state=state, router=router)
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
