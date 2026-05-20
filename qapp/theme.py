from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


class Theme:
    FONT_FAMILY_UI = "Segoe UI"
    FONT_FAMILY_MONO = "Consolas"

    ACCENT = "#0078D4"
    ACCENT_HOVER = "#106EBE"
    ACCENT_PRESSED = "#005A9E"
    ACCENT_LIGHT = "#E5F1FB"

    SIDEBAR = "#1F1F1F"
    SIDEBAR_HOVER = "#2D2D2D"
    SIDEBAR_ACTIVE = "#333333"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_MUTED = "#C8C8C8"
    SIDEBAR_DIVIDER = "#3A3A3A"

    BG_BASE = "#F3F6FB"
    BG_PANEL = "#FFFFFF"
    BG_CARD = "#FAFBFD"
    BG_HOVER = "#F2F8FD"
    BORDER = "#E1E5EA"
    TEXT_PRIMARY = "#1A1A1A"
    TEXT_SECONDARY = "#4F5B67"
    TEXT_MUTED = "#8A94A6"
    DANGER = "#C42B1C"
    DANGER_HOVER = "#E81123"


def build_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(Theme.BG_BASE))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(Theme.TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(Theme.BG_PANEL))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(Theme.BG_CARD))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(Theme.SIDEBAR))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(Theme.SIDEBAR_TEXT))
    palette.setColor(QPalette.ColorRole.Text, QColor(Theme.TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Button, QColor(Theme.BG_PANEL))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(Theme.TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(Theme.ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    return palette


def build_qss() -> str:
    return f"""
* {{
    font-family: "{Theme.FONT_FAMILY_UI}";
    font-size: 14px;
}}
QMainWindow, QWidget#RootWindow {{
    background: {Theme.BG_BASE};
}}
QFrame#Sidebar {{
    background: {Theme.SIDEBAR};
}}
QLabel#LogoTitle {{
    color: {Theme.SIDEBAR_TEXT};
    font-size: 20px;
    font-weight: 700;
}}
QLabel#OrgLabel {{
    color: {Theme.SIDEBAR_MUTED};
    font-size: 12px;
}}
QPushButton#NavButton {{
    background: transparent;
    color: {Theme.SIDEBAR_TEXT};
    border: none;
    border-radius: 8px;
    padding: 0 18px;
    text-align: left;
    font-size: 16px;
    font-weight: 600;
}}
QPushButton#NavButton:hover {{
    background: {Theme.SIDEBAR_HOVER};
}}
QPushButton#NavButton[active="true"] {{
    background: {Theme.SIDEBAR_ACTIVE};
}}
QPushButton#ExitButton {{
    background: transparent;
    color: {Theme.SIDEBAR_TEXT};
    border: none;
    border-radius: 8px;
    padding: 0 18px;
    text-align: left;
    font-size: 16px;
    font-weight: 600;
}}
QPushButton#ExitButton:hover {{
    background: {Theme.DANGER};
}}
QFrame#NavIndicator {{
    background: transparent;
    border-radius: 2px;
}}
QFrame#NavIndicator[active="true"] {{
    background: {Theme.ACCENT};
}}
QFrame#TopBar {{
    background: {Theme.SIDEBAR};
}}
QLabel#TopStats {{
    color: {Theme.SIDEBAR_TEXT};
    font-size: 13px;
    font-weight: 500;
}}
QPushButton#WindowButton {{
    background: transparent;
    color: {Theme.SIDEBAR_TEXT};
    border: none;
    border-radius: 0;
    font-size: 16px;
}}
QPushButton#WindowButton:hover {{
    background: {Theme.SIDEBAR_HOVER};
}}
QPushButton#CloseButton {{
    background: transparent;
    color: {Theme.SIDEBAR_TEXT};
    border: none;
    border-radius: 0;
    font-size: 16px;
}}
QPushButton#CloseButton:hover {{
    background: {Theme.DANGER_HOVER};
}}
QFrame#ContentPanel {{
    background: {Theme.BG_BASE};
}}
QFrame#Card {{
    background: {Theme.BG_PANEL};
    border: 1px solid {Theme.BORDER};
    border-radius: 8px;
}}
QLabel#CardTitle {{
    color: {Theme.TEXT_PRIMARY};
    font-size: 15px;
    font-weight: 700;
}}
QLabel#MutedText {{
    color: {Theme.TEXT_MUTED};
}}
QLabel#StubIcon {{
    color: {Theme.ACCENT};
    font-size: 48px;
}}
QLabel#StubTitle {{
    color: {Theme.TEXT_PRIMARY};
    font-size: 24px;
    font-weight: 700;
}}
QLabel#StubText {{
    color: {Theme.TEXT_SECONDARY};
    font-size: 16px;
}}
"""


def apply_theme(app: QApplication) -> None:
    app.setPalette(build_palette())
    app.setStyleSheet(build_qss())
