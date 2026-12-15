"""Совместимость: прежние помощники страниц статистики поверх design-системы."""

from __future__ import annotations

import importlib
import os
import subprocess

from PySide6.QtWidgets import QFrame, QLabel, QTableWidget

from app import _state
from app.core import test_history_repo
from app.ui_qt.design.icons import icon_asset as _icon_asset
from app.ui_qt.design.icons import set_icon
from app.ui_qt.design.widgets import (
    apply_card,
    build_filter_card,
    build_header,
    empty_state,
    filter_label,
    make_table,
    page_background,
    summary_chip,
)
from app.ui_qt.theme import Theme


def db_path() -> str:
    return f"{_state.filepath}/database.db"


def open_file(path: str) -> None:
    """Открывает файл в системном просмотрщике, не блокируя GUI."""
    if os.name == "nt":
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(  # noqa: S606
            ["xdg-open", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def load_class_list() -> list[str]:
    """Список классов для фильтров (ученики, затем — из записей тестов)."""
    try:
        if _state.utils is not None:
            values = list(
                _state.utils.load_class_list(
                    academic_year=_state.current_academic_year or None
                )
            )
        else:
            values = []
    except Exception:
        values = []
    if not values or values == ["Нет данных"]:
        try:
            values = test_history_repo.existing_classes(
                f"{_state.filepath}/database.db",
                _state.current_academic_year or None,
            )
        except Exception:
            values = []
    return values or ["Нет данных"]


# ---------------------------------------------------------------------- #
# Локальные стили контролов (тот же вид, что и в глобальном QSS).
# ---------------------------------------------------------------------- #

def combo_style() -> str:
    arrow = _icon_asset("fa5s.chevron-down", Theme.TEXT_SECONDARY)
    arrow_qss = f"image: url({arrow}); width: 14px; height: 14px;" if arrow else ""
    return f"""
        QComboBox, QDateEdit {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: 8px;
            padding: 4px 12px;
            font-size: 13px;
            color: {Theme.TEXT_PRIMARY};
            /* 24 + 2*4 (padding) + 2*1 (border) = 34 = Theme.CONTROL_HEIGHT:
               при фиксированной высоте 34px рамка не срезается снизу. */
            min-height: 24px;
        }}
        QComboBox:hover, QDateEdit:hover {{ border-color: {Theme.PRIMARY}; }}
        QComboBox:focus, QDateEdit:focus {{ border-color: {Theme.PRIMARY}; }}
        QComboBox::drop-down, QDateEdit::drop-down {{
            border: none; width: 26px;
        }}
        QComboBox::down-arrow, QDateEdit::down-arrow {{ {arrow_qss} }}
        QComboBox QAbstractItemView {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: 8px;
            padding: 4px;
            outline: none;
            selection-background-color: {Theme.PRIMARY_LIGHT};
            selection-color: {Theme.TEXT_PRIMARY};
        }}
        QComboBox QAbstractItemView::item {{
            background-color: {Theme.BG_PANEL};
            min-height: 30px;
            padding: 2px 10px;
            border-radius: 6px;
            color: {Theme.TEXT_PRIMARY};
        }}
        QComboBox QAbstractItemView::item:hover,
        QComboBox QAbstractItemView::item:selected {{
            background-color: {Theme.PRIMARY_LIGHT};
            color: {Theme.TEXT_PRIMARY};
        }}
    """


def checkbox_style() -> str:
    check = _icon_asset("fa5s.check", "#FFFFFF", 14)
    check_qss = f"image: url({check});" if check else ""
    return f"""
        QCheckBox {{
            color: {Theme.TEXT_SECONDARY};
            font-size: 12px;
            spacing: 8px;
            background: transparent;
        }}
        QCheckBox::indicator {{
            width: 18px; height: 18px;
            border: 1.5px solid {Theme.TEXT_TERTIARY};
            border-radius: 5px;
            background: {Theme.BG_PANEL};
        }}
        QCheckBox::indicator:hover {{ border-color: {Theme.PRIMARY}; }}
        QCheckBox::indicator:checked {{
            background-color: {Theme.PRIMARY};
            border-color: {Theme.PRIMARY};
            {check_qss}
        }}
        QCheckBox::indicator:disabled {{
            border-color: {Theme.BORDER};
            background: {Theme.BG_CARD};
        }}
    """


def radio_style() -> str:
    dot = _icon_asset("fa5s.circle", Theme.PRIMARY, 10)
    dot_qss = f"image: url({dot});" if dot else ""
    return f"""
        QRadioButton {{
            color: {Theme.TEXT_SECONDARY};
            font-size: 12px;
            spacing: 8px;
            background: transparent;
        }}
        QRadioButton::indicator {{
            width: 18px; height: 18px;
            border: 1.5px solid {Theme.TEXT_TERTIARY};
            border-radius: 9px;
            background: {Theme.BG_PANEL};
        }}
        QRadioButton::indicator:hover {{ border-color: {Theme.PRIMARY}; }}
        QRadioButton::indicator:checked {{
            border-color: {Theme.PRIMARY};
            {dot_qss}
        }}
    """


SCROLLBAR_STYLE = f"""
    QScrollBar:vertical {{
        background: transparent; width: 10px; margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {Theme.TEXT_MUTED}; border-radius: 4px; min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {Theme.TEXT_TERTIARY}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{
        background: transparent; height: 10px; margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {Theme.TEXT_MUTED}; border-radius: 4px; min-width: 30px;
    }}
    QScrollBar::handle:horizontal:hover {{ background: {Theme.TEXT_TERTIARY}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
"""


def stats_table(headers: list[str]) -> QTableWidget:
    return make_table(headers)


_CHART_EXPORTS = {"CHART_COLORS", "ChartCanvas", "chart_color", "make_figure"}


def __getattr__(name: str):
    if name in _CHART_EXPORTS:
        value = getattr(importlib.import_module("app.ui_qt.design.charts"), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "CHART_COLORS",
    "SCROLLBAR_STYLE",
    "ChartCanvas",
    "apply_card",
    "build_filter_card",
    "build_header",
    "chart_color",
    "checkbox_style",
    "combo_style",
    "db_path",
    "empty_state",
    "filter_label",
    "load_class_list",
    "make_figure",
    "open_file",
    "page_background",
    "radio_style",
    "set_icon",
    "stats_table",
    "summary_chip",
]
