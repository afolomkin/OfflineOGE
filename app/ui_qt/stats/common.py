"""Общие помощники Qt-окна статистики: карточки, графики, заголовки."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import qtawesome as qta

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import test_history_repo
from app.ui_qt.common import apply_card
from app.ui_qt.theme import Theme


def db_path() -> str:
    return f"{_state.filepath}/database.db"


# ------------------------------------------------------------------ #
# Ассеты для QSS: qtawesome-иконки, отрендеренные в PNG, чтобы
# использовать их в стилях (стрелка комбобокса, галочка чекбокса).
# ------------------------------------------------------------------ #

import os
import tempfile


def _icon_asset(name: str, color: str, size: int = 16) -> str:
    """PNG-файл иконки в кэше; путь можно подставлять в QSS url()."""
    asset_dir = os.path.join(tempfile.gettempdir(), "oge_qt_assets")
    os.makedirs(asset_dir, exist_ok=True)
    path = os.path.join(asset_dir, f"{name.replace('/', '_')}_{color.strip('#')}_{size}.png")
    if not os.path.exists(path):
        try:
            qta.icon(name, color=color).pixmap(size, size).save(path, "PNG")
        except Exception:
            return ""
    return path.replace("\\", "/")


def open_file(path: str) -> None:
    """Открывает файл в системном просмотрщике, не блокируя GUI."""
    import subprocess

    if os.name == "nt":
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(  # noqa: S606
            ["xdg-open", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def combo_style() -> str:
    """Стиль выпадающих списков и дат: кастомная стрелка и меню."""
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
            min-height: 26px;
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
            min-height: 30px;
            padding: 2px 10px;
            border-radius: 6px;
            color: {Theme.TEXT_PRIMARY};
        }}
        QComboBox QAbstractItemView::item:hover {{
            background-color: {Theme.PRIMARY_LIGHT};
        }}
    """


def checkbox_style() -> str:
    """Стиль чекбоксов: заметный индикатор с белой галочкой."""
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
    """Стиль радиокнопок в той же системе, что и чекбоксы."""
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


# Синхронно с app/stats/ui_style.py: те же цвета серий, что в Tk-панелях.
CHART_COLORS = (
    "#2563EB",
    "#0EA5E9",
    "#10B981",
    "#F59E0B",
    "#8B5CF6",
    "#F97316",
    "#E11D48",
    "#64748B",
    "#14B8A6",
    "#6366F1",
)

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
        "font.size": 9,
        "axes.edgecolor": Theme.TEXT_MUTED,
        "axes.labelcolor": Theme.TEXT_SECONDARY,
        "xtick.color": Theme.TEXT_SECONDARY,
        "ytick.color": Theme.TEXT_SECONDARY,
        "grid.color": Theme.DIVIDER,
        "grid.linewidth": 0.8,
        "figure.facecolor": Theme.BG_PANEL,
        "axes.facecolor": Theme.BG_PANEL,
        "text.color": Theme.TEXT_PRIMARY,
    }
)


def chart_color(index: int) -> str:
    return CHART_COLORS[index % len(CHART_COLORS)]


class ChartCanvas(FigureCanvasQTAgg):
    """Canvas для встраивания в Qt без Tk-бэкенда."""

    def __init__(self, fig: Figure) -> None:
        super().__init__(fig)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet("background: transparent;")


def make_figure() -> tuple[Figure, ChartCanvas]:
    fig = Figure(dpi=100, facecolor=Theme.BG_PANEL)
    return fig, ChartCanvas(fig)


def build_header(title: str, subtitle: str, icon: str = "fa5s.chart-bar") -> QFrame:
    """Заголовок страницы: иконка, название и короткое пояснение."""
    frame = QFrame()
    apply_card(frame, 14)
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(14)

    badge = QLabel()
    badge.setFixedSize(44, 44)
    badge.setAlignment(Qt.AlignCenter)
    badge.setStyleSheet(
        f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 12px;"
    )
    try:
        badge.setPixmap(qta.icon(icon, color=Theme.PRIMARY).pixmap(22, 22))
    except Exception:
        pass
    layout.addWidget(badge)

    text = QVBoxLayout()
    text.setContentsMargins(0, 0, 0, 0)
    text.setSpacing(2)
    title_label = QLabel(title)
    title_label.setStyleSheet(
        f"font-size: 20px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    subtitle_label = QLabel(subtitle)
    subtitle_label.setWordWrap(True)
    subtitle_label.setStyleSheet(
        f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    text.addWidget(title_label)
    text.addWidget(subtitle_label)
    layout.addLayout(text, 1)
    return frame


def build_filter_card() -> tuple[QFrame, QHBoxLayout]:
    """Белая карточка-панель фильтров (без рамки вокруг содержимого)."""
    frame = QFrame()
    apply_card(frame, 12)
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(16, 10, 16, 10)
    layout.setSpacing(8)
    return frame, layout


def filter_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 12px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
    )
    return label


def empty_state(text: str) -> QLabel:
    label = QLabel(text)
    label.setAlignment(Qt.AlignCenter)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 14px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent; padding: 40px 20px;"
    )
    return label


def summary_chip(
    caption: str, value: str, color: str = Theme.PRIMARY
) -> tuple[QFrame, QLabel]:
    """Компактная плашка «подпись / значение» для сводки над графиком."""
    frame = QFrame()
    apply_card(frame, 10)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 8, 14, 8)
    layout.setSpacing(1)

    value_label = QLabel(value)
    value_label.setStyleSheet(
        f"font-size: 20px; font-weight: bold; color: {color}; background: transparent;"
    )
    caption_label = QLabel(caption)
    caption_label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    layout.addWidget(value_label)
    layout.addWidget(caption_label)
    return frame, value_label


def page_background(widget: QWidget) -> None:
    widget.setStyleSheet(f"background-color: {Theme.BG_BASE};")


TABLE_STYLE = f"""
    QTableWidget {{
        background-color: {Theme.BG_PANEL};
        alternate-background-color: {Theme.BG_CARD};
        border: none;
        gridline-color: {Theme.DIVIDER};
        color: {Theme.TEXT_PRIMARY};
        font-size: 12px;
    }}
    QTableWidget::item {{ padding: 4px 8px; }}
    QTableWidget::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {Theme.BORDER};
        padding: 6px 8px;
        font-size: 12px;
        font-weight: bold;
    }}
"""


def stats_table(headers: list[str]) -> QTableWidget:
    """Единый вид таблиц разделов: чередование строк, фиксированная шапка."""
    table = QTableWidget()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setStyleSheet(TABLE_STYLE)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(30)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.Interactive)
    header.setDefaultAlignment(Qt.AlignCenter)
    header.setHighlightSections(False)
    return table


__all__ = [
    "CHART_COLORS",
    "SCROLLBAR_STYLE",
    "ChartCanvas",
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
    "stats_table",
    "summary_chip",
]
