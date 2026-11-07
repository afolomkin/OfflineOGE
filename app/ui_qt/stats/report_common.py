"""Мелкие общие элементы новых отчётов «Учителю».

Подписи, очистка layout'ов и форматирование изменений в процентных
пунктах — чтобы страницы не дублировали одно и то же.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtWidgets import QLabel

from app.ui_qt.theme import Theme


def note_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


def clear_layout(layout) -> None:
    """Удаляет все виджеты и вложенные layout'ы из контейнера."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            clear_layout(child)


def format_iso(value: str) -> str:
    """``2026-11-06`` → ``06.11.2026``."""
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return str(value or "—")


def format_day(value) -> str:
    return value.strftime("%d.%m.%Y") if value else "—"


def format_short_day(value) -> str:
    return value.strftime("%d.%m") if value else "—"


def delta_text(value: int | None) -> str:
    if value is None:
        return "—"
    if value > 0:
        return f"+{value}"
    return str(value).replace("-", "−")


def delta_color(value: int | None) -> str:
    if value is None:
        return Theme.TEXT_TERTIARY
    if value > 0:
        return Theme.SUCCESS
    if value < 0:
        return Theme.DANGER
    return Theme.TEXT_SECONDARY


def percent_color(value: int) -> str:
    """Цвет доли решённого: зелёный — хорошо, красный — плохо."""
    if value >= 80:
        return Theme.SUCCESS
    if value >= 60:
        return Theme.INFO
    if value >= 40:
        return "#D97706"
    return Theme.DANGER


__all__ = [
    "clear_layout",
    "delta_color",
    "delta_text",
    "format_day",
    "format_iso",
    "format_short_day",
    "note_label",
    "percent_color",
]
