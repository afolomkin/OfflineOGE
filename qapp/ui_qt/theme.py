"""Fluent Design theme helpers for the PySide6 main window."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget
from PySide6.QtGui import QColor


class Theme:
    FONT_FAMILY_UI = "Segoe UI"

    PRIMARY = "#0078D4"
    PRIMARY_HOVER = "#106EBE"
    PRIMARY_PRESSED = "#005A9E"
    PRIMARY_LIGHT = "#DEECF9"

    SIDEBAR = "#1F1F1F"
    SIDEBAR_HOVER = "#2D2D2D"
    SIDEBAR_PRESSED = "#333333"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#CBD5E1"
    SIDEBAR_INDICATOR = "#0078D4"
    DARK_DIVIDER = "#3A3A3A"
    DARK_HOVER = "#3A3A3A"

    BG_BASE = "#F3F3F3"
    BG_PANEL = "#FFFFFF"
    BG_CARD = "#FAFAFA"
    BG_HOVER = "#F5F5F5"
    BORDER = "#E1E1E1"
    DIVIDER = "#EDEDED"

    TEXT_PRIMARY = "#1F1F1F"
    TEXT_SECONDARY = "#424242"
    TEXT_TERTIARY = "#616161"
    TEXT_MUTED = "#8A8886"
    TEXT_ON_PRIMARY = "#FFFFFF"

    SUCCESS = "#107C10"
    DANGER = "#D13438"
    WARNING = "#F7630C"
    CHART_PERIOD_LEFT = "#FF7043"
    CHART_PERIOD_RIGHT = "#42A5F5"
    CHART_LEADERS = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]
    CHART_AVG = ["#A8C5E6", "#A3DCC1", "#FFB3B3", "#FFE89D", "#C9C4F0"]

    CARD_RADIUS = 8

    @classmethod
    def stylesheet(cls) -> str:
        return f"""
        * {{
            font-family: '{cls.FONT_FAMILY_UI}';
            color: {cls.TEXT_PRIMARY};
        }}
        QMainWindow, QWidget#Root {{
            background: {cls.BG_BASE};
        }}
        QWidget#Sidebar {{
            background: {cls.SIDEBAR};
        }}
        QLabel#LogoTitle {{
            color: {cls.SIDEBAR_TEXT};
            font-size: 17px;
            font-weight: 700;
        }}
        QLabel#OrganizationLabel {{
            color: {cls.SIDEBAR_TEXT_MUTED};
            font-size: 12px;
        }}
        QLabel#TopBarInfo {{
            color: {cls.SIDEBAR_TEXT};
            font-size: 13px;
            font-weight: 600;
        }}
        QWidget#TopBar {{
            background: {cls.SIDEBAR};
            border-left: 1px solid {cls.DARK_DIVIDER};
        }}
        QPushButton#WindowButton {{
            background: transparent;
            border: none;
            color: {cls.SIDEBAR_TEXT};
            font-size: 16px;
        }}
        QPushButton#WindowButton:hover {{
            background: {cls.DARK_HOVER};
        }}
        QPushButton#CloseButton {{
            background: transparent;
            border: none;
            color: {cls.SIDEBAR_TEXT};
            font-size: 16px;
        }}
        QPushButton#CloseButton:hover {{
            background: {cls.DANGER};
        }}
        QPushButton#NavButton {{
            background: transparent;
            border: none;
            border-radius: 8px;
            color: {cls.SIDEBAR_TEXT};
            font-size: 15px;
            font-weight: 600;
            text-align: left;
            padding: 0 14px;
        }}
        QPushButton#NavButton:hover {{
            background: {cls.SIDEBAR_HOVER};
        }}
        QPushButton#NavButton:pressed {{
            background: {cls.SIDEBAR_PRESSED};
        }}
        QFrame#SidebarDivider {{
            background: {cls.DARK_DIVIDER};
            max-height: 1px;
            min-height: 1px;
        }}
        QWidget#ContentArea {{
            background: {cls.BG_BASE};
        }}
        QFrame#ChartCard {{
            background: {cls.BG_PANEL};
            border: 1px solid {cls.BORDER};
            border-radius: {cls.CARD_RADIUS}px;
        }}
        QLabel#CardTitle {{
            color: {cls.TEXT_PRIMARY};
            font-size: 14px;
            font-weight: 700;
        }}
        QLabel#EmptyState {{
            color: {cls.TEXT_MUTED};
            font-size: 13px;
        }}
        QLabel#StubTitle {{
            color: {cls.TEXT_PRIMARY};
            font-size: 28px;
            font-weight: 700;
        }}
        QLabel#StubSubtitle {{
            color: {cls.TEXT_SECONDARY};
            font-size: 16px;
        }}
        QDialog {{
            background: {cls.BG_PANEL};
        }}
        QPushButton#PrimaryButton {{
            background: {cls.PRIMARY};
            border: none;
            border-radius: 8px;
            color: {cls.TEXT_ON_PRIMARY};
            font-weight: 600;
            padding: 8px 20px;
        }}
        QPushButton#PrimaryButton:hover {{
            background: {cls.PRIMARY_HOVER};
        }}
        """

    @classmethod
    def add_shadow(
        cls,
        widget: QWidget,
        *,
        blur: int = 28,
        y_offset: int = 6,
        color: str = "#1F1F1F26",
    ) -> None:
        effect = QGraphicsDropShadowEffect(widget)
        effect.setBlurRadius(blur)
        effect.setOffset(0, y_offset)
        effect.setColor(QColor(color))
        widget.setGraphicsEffect(effect)

    @staticmethod
    def animate_widget(widget: QWidget, property_name: bytes, start, end, *, duration: int = 180) -> QPropertyAnimation:
        animation = QPropertyAnimation(widget, property_name, widget)
        animation.setDuration(duration)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        return animation
