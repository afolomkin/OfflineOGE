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
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.common import apply_card
from app.ui_qt.theme import Theme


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


__all__ = [
    "CHART_COLORS",
    "ChartCanvas",
    "build_filter_card",
    "build_header",
    "chart_color",
    "empty_state",
    "filter_label",
    "make_figure",
    "page_background",
    "summary_chip",
]
