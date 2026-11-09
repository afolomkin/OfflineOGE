"""Готовые периоды для страниц статистики: неделя, месяц, учебный год.

Вместо двух полей с датами страницы используют один компактный список
пресетов. Так отчёт открывается в понятном периоде («этот месяц»,
«прошлая неделя»), а календарный попап с системной тёмной палитрой
больше не нужен.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QWidget

from app import _state
from app.ui_qt.stats.common import combo_style

MONTH_NAMES = (
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
)

#: Пресет, который выбирается при открытии страницы.
DEFAULT_KEY = "month"


def _week_range(today: dt.date, weeks_ago: int = 0) -> tuple[dt.date, dt.date]:
    monday = today - dt.timedelta(days=today.weekday())
    monday -= dt.timedelta(weeks=weeks_ago)
    return monday, monday + dt.timedelta(days=6)


def _month_range(year: int, month: int) -> tuple[dt.date, dt.date]:
    last_day = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1), dt.date(year, month, last_day)


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def academic_start_year(today: dt.date | None = None) -> int:
    """Первый год учебного года: из настроек, иначе по календарю."""
    raw = str(getattr(_state, "current_academic_year", "") or "").strip()
    match = re.match(r"(\d{4})", raw)
    if match:
        return int(match.group(1))
    today = today or dt.date.today()
    return today.year if today.month >= 9 else today.year - 1


def _academic_range(today: dt.date) -> tuple[dt.date, dt.date]:
    start_year = academic_start_year(today)
    return dt.date(start_year, 9, 1), dt.date(start_year + 1, 8, 31)


def _format_range(start: dt.date, end: dt.date) -> str:
    if start.year != end.year:
        return f"{start:%d.%m.%y} – {end:%d.%m.%y}"
    return f"{start:%d.%m} – {end:%d.%m}"


def _build_presets(today: dt.date) -> list[tuple[str, str, dt.date, dt.date]]:
    """(подпись, ключ, начало, конец) — в порядке показа в списке."""
    week_start, week_end = _week_range(today)
    last_week_start, last_week_end = _week_range(today, weeks_ago=1)

    month_start, month_end = _month_range(today.year, today.month)
    previous_year, previous_month = _shift_month(today.year, today.month, -1)
    last_month_start, last_month_end = _month_range(previous_year, previous_month)

    year_start, year_end = _academic_range(today)
    year_label = (
        f"Учебный год {year_start.year}/{year_start.year + 1}"
    )

    return [
        ("Эта неделя", "week", week_start, week_end),
        ("Прошлая неделя", "last_week", last_week_start, last_week_end),
        (
            f"{MONTH_NAMES[today.month - 1]} {today.year}",
            "month",
            month_start,
            month_end,
        ),
        (
            f"{MONTH_NAMES[previous_month - 1]} {previous_year}",
            "last_month",
            last_month_start,
            last_month_end,
        ),
        (year_label, "year", year_start, year_end),
    ]


class PeriodSelector(QWidget):
    """Компактный список готовых периодов (даты — в подсказке)."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._presets = _build_presets(dt.date.today())

        self.combo = QComboBox()
        self.combo.setFixedHeight(34)
        self.combo.setMinimumWidth(170)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.combo.setStyleSheet(combo_style())
        self.combo.addItems([label for label, _key, _start, _end in self._presets])
        default_index = next(
            (index for index, item in enumerate(self._presets) if item[1] == DEFAULT_KEY),
            0,
        )
        self.combo.setCurrentIndex(default_index)
        layout.addWidget(self.combo)

        self.combo.currentIndexChanged.connect(self._on_changed)
        self._update_range()

    # ------------------------------------------------------------- API
    def period(self) -> tuple[dt.date, dt.date]:
        index = max(0, self.combo.currentIndex())
        _label, _key, start, end = self._presets[index]
        return start, end

    def key(self) -> str:
        index = max(0, self.combo.currentIndex())
        return self._presets[index][1]

    def set_key(self, key: str) -> None:
        for index, item in enumerate(self._presets):
            if item[1] == key:
                self.combo.setCurrentIndex(index)
                return

    # --------------------------------------------------------- internal
    def _on_changed(self, _index: int) -> None:
        self._update_range()
        self.changed.emit()

    def _update_range(self) -> None:
        # Точные даты — в подсказке: список остаётся компактным.
        start, end = self.period()
        self.combo.setToolTip(f"Период отчёта: {_format_range(start, end)}")


__all__ = ["PeriodSelector", "academic_start_year"]
