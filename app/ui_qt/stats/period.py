"""Готовые периоды для страниц статистики: неделя, месяц, учебный год.

Вместо двух полей с датами страницы используют один компактный список
пресетов. Так отчёт открывается в понятном периоде («этот месяц»,
«прошлая неделя»). Если нужен произвольный диапазон, включается режим
«Свой период» — тогда рядом появляются поля «От» и «До».
"""

from __future__ import annotations

import calendar
import datetime as dt
import re

from PySide6.QtCore import QDate, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QDateEdit, QHBoxLayout, QWidget

from app import _state
from app.stats import scope
from app.ui_qt.stats.common import combo_style, filter_label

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

#: Пункт «Свой период»: вместо готового диапазона показывает поля «От»/«До».
CUSTOM_KEY = "custom"
CUSTOM_LABEL = "Свой период"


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


def _qdate_to_date(value: QDate) -> dt.date:
    return dt.date(value.year(), value.month(), value.day())


def _date_to_qdate(value: dt.date) -> QDate:
    return QDate(value.year, value.month, value.day)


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
    """Список готовых периодов и, при необходимости, диапазон «От — До»."""

    changed = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        default_key: str = DEFAULT_KEY,
        allow_custom: bool = False,
        default_range: tuple[dt.date, dt.date] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")

        self._allow_custom = allow_custom
        self._last_preset_range: tuple[dt.date, dt.date] | None = None
        self._custom_range: tuple[dt.date, dt.date] | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._presets = _build_presets(dt.date.today())

        self.combo = QComboBox()
        self.combo.setFixedHeight(34)
        self.combo.setMinimumWidth(170)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.combo.setStyleSheet(combo_style())
        labels = [label for label, _key, _start, _end in self._presets]
        if allow_custom:
            labels.append(CUSTOM_LABEL)
        self.combo.addItems(labels)
        default_index = next(
            (index for index, item in enumerate(self._presets) if item[1] == default_key),
            0,
        )
        self.combo.setCurrentIndex(default_index)
        layout.addWidget(self.combo)

        # Поля произвольного периода: видны только в режиме «Свой период».
        self._from_label = filter_label("От:")
        self.start_edit = self._make_date_edit()
        self._to_label = filter_label("До:")
        self.end_edit = self._make_date_edit()
        for widget in (self._from_label, self.start_edit, self._to_label, self.end_edit):
            layout.addWidget(widget)

        # Ввод даты с клавиатуры не должен дёргать отчёт на каждый символ.
        self._changed_timer = QTimer(self)
        self._changed_timer.setSingleShot(True)
        self._changed_timer.setInterval(250)
        self._changed_timer.timeout.connect(self.changed.emit)

        self.start_edit.dateChanged.connect(
            lambda _value: self._on_date_changed(start=True)
        )
        self.end_edit.dateChanged.connect(
            lambda _value: self._on_date_changed(start=False)
        )
        self.combo.currentIndexChanged.connect(self._on_changed)

        self._set_custom_visible(False)
        self._last_preset_range = self._preset_period()
        self._update_range()
        # Если учитель уже выбрал период на другом экране статистики,
        # переносим его сюда, иначе используем исходный диапазон страницы.
        saved = scope.remembered_period()
        if saved is not None:
            saved_key, saved_start, saved_end = saved
            if saved_key == CUSTOM_KEY and self._allow_custom and saved_start and saved_end:
                self.set_period(saved_start, saved_end)
            else:
                for idx, item in enumerate(self._presets):
                    if item[1] == saved_key:
                        self.combo.blockSignals(True)
                        self.combo.setCurrentIndex(idx)
                        self.combo.blockSignals(False)
                        self._last_preset_range = self._preset_period()
                        self._set_custom_visible(False)
                        self._update_range()
                        break
        elif default_range is not None:
            self.set_period(*default_range)

    # ------------------------------------------------------------- API
    def period(self) -> tuple[dt.date, dt.date]:
        if self._is_custom():
            return (
                _qdate_to_date(self.start_edit.date()),
                _qdate_to_date(self.end_edit.date()),
            )
        return self._preset_period()

    def key(self) -> str:
        if self._is_custom():
            return CUSTOM_KEY
        return self._presets[self._preset_index()][1]

    def set_key(self, key: str) -> None:
        if key == CUSTOM_KEY and self._allow_custom:
            self.combo.setCurrentIndex(len(self._presets))
            return
        for index, item in enumerate(self._presets):
            if item[1] == key:
                self.combo.setCurrentIndex(index)
                return

    def set_period(self, start: dt.date, end: dt.date) -> None:
        """Показать заданный диапазон.

        Если диапазон совпадает с готовым пресетом, выбирается он; иначе
        (при ``allow_custom``) включается режим «Свой период» с этими
        датами. Сигнал ``changed`` не выдаётся: вызывать до первого refresh.
        """
        for index, item in enumerate(self._presets):
            if item[2] == start and item[3] == end:
                self.combo.blockSignals(True)
                self.combo.setCurrentIndex(index)
                self.combo.blockSignals(False)
                self._last_preset_range = (start, end)
                self._set_custom_visible(False)
                self._update_range()
                return
        if not self._allow_custom:
            return
        self._custom_range = (start, end)
        self._set_dates(start, end)
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(len(self._presets))
        self.combo.blockSignals(False)
        self._last_preset_range = (start, end)
        self._set_custom_visible(True)
        self._update_range()

    # --------------------------------------------------------- internal
    def _make_date_edit(self) -> QDateEdit:
        edit = QDateEdit()
        edit.setCalendarPopup(True)
        edit.setDisplayFormat("dd.MM.yyyy")
        edit.setFixedHeight(34)
        edit.setMinimumWidth(132)
        edit.setStyleSheet(combo_style())
        return edit

    def _preset_index(self) -> int:
        return min(max(0, self.combo.currentIndex()), len(self._presets) - 1)

    def _preset_period(self) -> tuple[dt.date, dt.date]:
        _label, _key, start, end = self._presets[self._preset_index()]
        return start, end

    def _is_custom(self) -> bool:
        return self._allow_custom and self.combo.currentIndex() >= len(self._presets)

    def _set_custom_visible(self, visible: bool) -> None:
        for widget in (self._from_label, self.start_edit, self._to_label, self.end_edit):
            widget.setVisible(visible)
        self.updateGeometry()

    def _set_dates(self, start: dt.date, end: dt.date) -> None:
        for edit, value in ((self.start_edit, start), (self.end_edit, end)):
            edit.blockSignals(True)
            edit.setDate(_date_to_qdate(value))
            edit.blockSignals(False)

    def _on_changed(self, _index: int) -> None:
        if self._is_custom():
            # Первый вход в «Свой период» начинается с последнего готового
            # диапазона (на страницах по умолчанию — текущая неделя).
            if self._custom_range is None:
                self._custom_range = (
                    self._last_preset_range or _week_range(dt.date.today())
                )
            self._set_dates(*self._custom_range)
        else:
            self._last_preset_range = self._preset_period()
        self._set_custom_visible(self._is_custom())
        self._update_range()
        start, end = self.period()
        scope.remember_period(self.key(), start, end)
        self.changed.emit()

    def _on_date_changed(self, *, start: bool) -> None:
        if not self._is_custom():
            return
        start_date = _qdate_to_date(self.start_edit.date())
        end_date = _qdate_to_date(self.end_edit.date())
        # Диапазон не «переворачиваем»: вторая дата подтягивается за первой.
        if start_date > end_date:
            if start:
                end_date = start_date
            else:
                start_date = end_date
            self._set_dates(start_date, end_date)
        self._custom_range = (start_date, end_date)
        self._update_range()
        scope.remember_period(CUSTOM_KEY, start_date, end_date)
        self._changed_timer.start()

    def _update_range(self) -> None:
        # Точные даты — в подсказке: список остаётся компактным.
        start, end = self.period()
        self.combo.setToolTip(f"Период отчёта: {_format_range(start, end)}")


__all__ = ["CUSTOM_KEY", "PeriodSelector", "academic_start_year"]
