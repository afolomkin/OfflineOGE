"""Qt-страница «Сводка класса за неделю».

Календарная неделя (пн–вс): работы по дням, средний балл, задания,
кто писал и кто пропустил. Для сравнения задаются два произвольных
периода с датами «от» и «до».
"""

from __future__ import annotations

import csv
from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QScrollArea,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.weekly_summary import (
    ScoreComparison,
    ScoreComparisonRow,
    WeeklySummary,
    load_score_comparison,
    load_weekly_summary,
    week_bounds,
)
from app.stats.data.report_utils import plural_ru
from app.ui_qt.design.charts import ChartCard, make_figure, polish_axes, show_empty
from app.ui_qt.design.widgets import Card, make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    filter_label,
    load_class_list,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.stats.report_common import (
    delta_text,
    format_day,
    format_short_day,
    note_label,
    percent_color,
)
from app.ui_qt.theme import Theme

WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def _format_score(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _score_color(value: float, tests: int) -> str:
    if not tests:
        return Theme.TEXT_TERTIARY
    if value <= 0:
        return Theme.DANGER
    return Theme.TEXT_PRIMARY


def _trend_text(row: ScoreComparisonRow) -> str:
    if row.trend == "up":
        return "↑ повысился"
    if row.trend == "down":
        return "↓ понизился"
    if row.trend == "same":
        return "→ без изменений"
    return "— нет работ"


def _trend_tooltip(row: ScoreComparisonRow) -> str:
    if row.trend == "none":
        return "Нет работ ни в одном из периодов — средний балл 0,0."
    first = _format_score(row.first_score)
    second = _format_score(row.second_score)
    delta = f"{row.delta:+.1f}".replace(".", ",").replace("-", "−")
    return (
        f"Средний балл: {first} → {second} ({delta}). "
        f"Работ: {row.first_tests} и {row.second_tests}."
    )


class WeeklySummaryPage(QWidget):
    """Недельная сводка класса."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._summary: WeeklySummary | None = None
        self._comparison: ScoreComparison | None = None
        self._loading = True
        self._build_ui()
        self._load_classes()
        self._set_week(0)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        content = QWidget()
        page_background(content)
        scroll.setWidget(content)
        root.addWidget(scroll)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Сводка класса за неделю",
            "Сравнение средних баллов класса за два периода.",
            "fa5s.calendar-week",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        csv_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        csv_btn.clicked.connect(self._export_csv)
        header.layout().addWidget(csv_btn)
        layout.addWidget(header)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(110)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)
        filters.addSpacing(10)
        hint = note_label("В таблице — все ученики класса, включая тех, кто не писал.")
        hint.setWordWrap(False)
        filters.addWidget(hint)
        layout.addWidget(filter_card)

        self.table_tabs = QTabWidget()
        self.table_tabs.setStyleSheet("QTabWidget { background: transparent; }")

        compare_tab = QWidget()
        compare_tab.setStyleSheet("background: transparent;")
        compare_layout = QVBoxLayout(compare_tab)
        compare_layout.setContentsMargins(8, 8, 8, 8)
        compare_layout.setSpacing(6)

        period_row = QHBoxLayout()
        period_row.setSpacing(6)
        period_row.addWidget(filter_label("Период 1:"))
        self.first_start_edit = self._make_date_edit("Начало 1-го периода")
        self.first_end_edit = self._make_date_edit("Конец 1-го периода")
        period_row.addWidget(self.first_start_edit)
        period_row.addWidget(filter_label("по"))
        period_row.addWidget(self.first_end_edit)
        period_row.addSpacing(14)
        period_row.addWidget(filter_label("Период 2:"))
        self.second_start_edit = self._make_date_edit("Начало 2-го периода")
        self.second_end_edit = self._make_date_edit("Конец 2-го периода")
        period_row.addWidget(self.second_start_edit)
        period_row.addWidget(filter_label("по"))
        period_row.addWidget(self.second_end_edit)
        period_row.addStretch(1)
        compare_layout.addLayout(period_row)

        self._bind_period(self.first_start_edit, self.first_end_edit)
        self._bind_period(self.second_start_edit, self.second_end_edit)

        self.compare_note = note_label("")
        compare_layout.addWidget(self.compare_note)
        self.compare_table = stats_table(
            [
                "ФИО",
                "Средний балл\nза 1-й период",
                "Средний балл\nза 2-й период",
                "Состояние",
            ]
        )
        self.compare_table.setMinimumHeight(420)
        self.compare_table.verticalHeader().setDefaultSectionSize(24)
        compare_layout.addWidget(self.compare_table, 1)
        self.table_tabs.addTab(compare_tab, "Сравнение периодов")

        weekly_tab = QWidget()
        weekly_tab.setStyleSheet("background: transparent;")
        weekly_layout = QVBoxLayout(weekly_tab)
        weekly_layout.setContentsMargins(8, 8, 8, 8)
        weekly_layout.setSpacing(8)

        week_card, week_filters = build_filter_card()
        week_filters.addWidget(filter_label("Неделя:"))
        self.week_edit = QDateEdit()
        self.week_edit.setCalendarPopup(True)
        self.week_edit.setDisplayFormat("dd.MM.yyyy")
        self.week_edit.setFixedHeight(34)
        self.week_edit.setStyleSheet(combo_style())
        self.week_edit.dateChanged.connect(self.refresh)
        week_filters.addWidget(self.week_edit)

        this_week = make_button("Текущая", "ghost", "fa5s.calendar-day", 34)
        this_week.clicked.connect(lambda: self._set_week(0))
        week_filters.addWidget(this_week)
        last_week = make_button("Прошлая", "ghost", "fa5s.calendar-minus", 34)
        last_week.clicked.connect(lambda: self._set_week(-1))
        week_filters.addWidget(last_week)

        show_btn = make_button("Показать", "success", "fa5s.filter", 34)
        show_btn.clicked.connect(self.refresh)
        week_filters.addWidget(show_btn)

        self.status = note_label("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        week_filters.addWidget(self.status)
        weekly_layout.addWidget(week_card)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_tests, self.chip_tests_val = summary_chip("Работ", "0")
        self.chip_students, self.chip_students_val = summary_chip(
            "Писали", "0", Theme.SUCCESS
        )
        self.chip_score, self.chip_score_val = summary_chip("Средний балл", "—")
        self.chip_grade, self.chip_grade_val = summary_chip(
            "Средняя оценка", "—", Theme.INFO
        )
        for chip in (
            self.chip_tests,
            self.chip_students,
            self.chip_score,
            self.chip_grade,
        ):
            chips.addWidget(chip)
        chips.addStretch()
        weekly_layout.addLayout(chips)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.chart_card = ChartCard(
            "Средний балл по дням",
            "fa5s.chart-bar",
            "Только дни, когда были работы",
        )
        self.chart_card.setMinimumHeight(220)
        self.chart_figure, self.chart_canvas = make_figure()
        self.chart_canvas.setFixedHeight(205)
        self.chart_card.addWidget(self.chart_canvas)
        cards.addWidget(self.chart_card, 2)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.tasks_card = Card(margins=(14, 10, 14, 10), spacing=6)
        self.tasks_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>Задания</span>"
            )
        )
        self.tasks_label = QLabel("")
        self.tasks_label.setWordWrap(True)
        self.tasks_label.setTextFormat(Qt.RichText)
        self.tasks_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        self.tasks_card.body.addWidget(self.tasks_label)
        self.tasks_card.body.addStretch(1)
        side.addWidget(self.tasks_card, 1)

        self.missing_card = Card(margins=(14, 10, 14, 10), spacing=6)
        self.missing_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Не писали на неделе</span>"
            )
        )
        self.missing_label = QLabel("")
        self.missing_label.setWordWrap(True)
        self.missing_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        self.missing_card.body.addWidget(self.missing_label)
        self.missing_card.body.addStretch(1)
        side.addWidget(self.missing_card, 1)
        cards.addLayout(side, 1)
        weekly_layout.addLayout(cards)

        self.weekly_note = note_label("")
        weekly_layout.addWidget(self.weekly_note)
        self.table = stats_table(
            ["ФИО", "Тестов", "Ср. балл", "Ср. оценка", "Доля решённого"]
        )
        self.table.setMinimumHeight(220)
        weekly_layout.addWidget(self.table, 1)
        self.table_tabs.addTab(weekly_tab, "Детали недели")

        layout.addWidget(self.table_tabs, 1)

    # ------------------------------------------------------------- данные
    def _make_date_edit(self, tooltip: str) -> QDateEdit:
        edit = QDateEdit()
        edit.setCalendarPopup(True)
        edit.setDisplayFormat("dd.MM.yyyy")
        edit.setFixedHeight(34)
        edit.setMinimumWidth(110)
        edit.setStyleSheet(combo_style())
        edit.setToolTip(tooltip)
        return edit

    def _bind_period(
        self, start: QDateEdit, end: QDateEdit
    ) -> None:
        start.dateChanged.connect(
            lambda _value: self._period_changed(start, end, "start")
        )
        end.dateChanged.connect(
            lambda _value: self._period_changed(start, end, "end")
        )

    def _period_changed(
        self, start: QDateEdit, end: QDateEdit, changed: str
    ) -> None:
        if self._to_date(start.date()) > self._to_date(end.date()):
            for control in (start, end):
                control.blockSignals(True)
            if changed == "start":
                end.setDate(start.date())
            else:
                start.setDate(end.date())
            for control in (start, end):
                control.blockSignals(False)
        self.refresh()

    def _load_classes(self) -> None:
        values = load_class_list()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.class_combo.blockSignals(False)
        self._loading = False

    def _set_week(self, offset: int) -> None:
        target = date.today() + timedelta(days=7 * offset)
        second_start, second_end = week_bounds(target)
        first_start = second_start - timedelta(days=7)
        first_end = second_start - timedelta(days=1)
        controls = (
            self.week_edit,
            self.first_start_edit,
            self.first_end_edit,
            self.second_start_edit,
            self.second_end_edit,
        )
        for control in controls:
            control.blockSignals(True)
        self.week_edit.setDate(self._to_qdate(target))
        self.first_start_edit.setDate(self._to_qdate(first_start))
        self.first_end_edit.setDate(self._to_qdate(first_end))
        self.second_start_edit.setDate(self._to_qdate(second_start))
        self.second_end_edit.setDate(self._to_qdate(second_end))
        for control in controls:
            control.blockSignals(False)
        self.refresh()

    @staticmethod
    def _to_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())

    @staticmethod
    def _to_qdate(value: date) -> QDate:
        return QDate(value.year, value.month, value.day)

    def refresh(self) -> None:
        if self._loading:
            return
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._summary = None
            self._comparison = None
            self._render()
            return
        week_day = self._to_date(self.week_edit.date())
        self._summary = load_weekly_summary(
            db_path(),
            klass,
            week_day,
            academic_year=scope.current_academic_year() or None,
        )
        self._comparison = load_score_comparison(
            db_path(),
            klass,
            self._to_date(self.first_start_edit.date()),
            self._to_date(self.first_end_edit.date()),
            self._to_date(self.second_start_edit.date()),
            self._to_date(self.second_end_edit.date()),
            academic_year=scope.current_academic_year() or None,
        )
        self._render()

    # ---------------------------------------------------------- отрисовка
    def _render(self) -> None:
        summary = self._summary
        if summary is None:
            self.chip_tests_val.setText("0")
            self.chip_students_val.setText("0")
            self.chip_score_val.setText("—")
            self.chip_grade_val.setText("—")
            self.status.setText("Класс не выбран.")
            self.tasks_label.setText("")
            self.missing_label.setText("")
            self.table.setRowCount(0)
            self.compare_table.setRowCount(0)
            self.compare_table.setMinimumHeight(420)
            self.weekly_note.setText("")
            self.compare_note.setText("")
            self._draw_chart(None)
            return

        self.chip_tests_val.setText(str(summary.tests_total))
        self.chip_students_val.setText(
            f"{summary.students_tested} ({summary.tested_percent}%)"
        )
        self.chip_score_val.setText(
            f"{summary.average_score:.1f}".replace(".", ",")
            if summary.tests_total
            else "—"
        )
        self.chip_grade_val.setText(
            f"{summary.average_grade:.1f}".replace(".", ",")
            if summary.average_grade
            else "—"
        )
        self.status.setText(
            f"{format_day(summary.week_start)}–{format_day(summary.week_end)} · "
            f"работ: {summary.tests_total}"
        )
        self._render_tasks(summary)
        self._render_missing(summary)
        self._render_comparison(self._comparison)
        self._render_table(summary)
        self._draw_chart(summary)

    def _draw_chart(self, summary: WeeklySummary | None) -> None:
        fig = self.chart_figure
        fig.clear()
        ax = fig.add_subplot(111)
        if summary is None:
            show_empty(ax, "Выберите класс")
        elif not summary.days or not summary.tests_total:
            show_empty(ax, "На этой неделе работ не было")
        else:
            labels = [
                f"{WEEKDAYS[day.day.weekday()]}\n{format_short_day(day.day)}"
                for day in summary.days
            ]
            values = [day.average_score if day.has_data else 0 for day in summary.days]
            colors = [
                Theme.PRIMARY if day.has_data else Theme.DIVIDER
                for day in summary.days
            ]
            bars = ax.bar(range(len(values)), values, color=colors, width=0.62)
            top = max(1, summary.task_total)
            for bar, day in zip(bars, summary.days):
                text = (
                    f"{day.average_score:.1f}".replace(".", ",")
                    if day.has_data
                    else "—"
                )
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + top * 0.03,
                    text,
                    ha="center",
                    va="bottom",
                    fontsize=9,
                    color=Theme.TEXT_SECONDARY if day.has_data else Theme.TEXT_MUTED,
                )
            ax.set_xticks(range(len(labels)))
            ax.set_xticklabels(labels)
            ax.set_ylim(0, top * 1.16)
            ax.set_yticks(range(0, top + 1))
            ax.set_ylabel(f"Балл из {top}")
            polish_axes(ax, grid_axis="y")
            ax.tick_params(axis="x", labelsize=9)

        fig.set_size_inches(8.2, 2.35)
        fig.subplots_adjust(left=0.09, right=0.98, top=0.94, bottom=0.2)
        self.chart_canvas.draw_idle()

    def _render_tasks(self, summary: WeeklySummary) -> None:
        if not summary.tasks:
            self.tasks_label.setText("Заданий за неделю нет.")
            return
        parts: list[str] = []
        weak = summary.weak_tasks
        if weak:
            parts.append(
                f"<p style='margin:0 0 3px 0; color:{Theme.DANGER};'>"
                "<b>Западает:</b></p>"
            )
            for task in weak:
                parts.append(
                    f"<p style='margin:0 0 2px 0;'>№{task.number} — "
                    f"{task.percent}% <span style='color:{Theme.TEXT_TERTIARY}'>"
                    f"({task.solved} из {task.attempts})</span></p>"
                )
        strong = summary.strong_tasks
        if strong:
            parts.append(
                f"<p style='margin:6px 0 3px 0; color:{Theme.SUCCESS};'>"
                "<b>Получается:</b></p>"
            )
            for task in strong:
                parts.append(
                    f"<p style='margin:0 0 2px 0;'>№{task.number} — "
                    f"{task.percent}%</p>"
                )
        if not parts:
            parts.append(
                "<p style='margin:0;'>Все задания решают верно примерно "
                "одинаково — от 70 до 85% попыток.</p>"
            )
        self.tasks_label.setText("".join(parts))

    def _render_missing(self, summary: WeeklySummary) -> None:
        if not summary.missing:
            self.missing_label.setText("Писали все ученики класса.")
            return
        names = [row.fio for row in summary.missing]
        head = (
            f"<p style='margin:0 0 4px 0;'><b>{len(names)}</b> "
            f"{plural_ru(len(names), 'ученик', 'ученика', 'учеников')}</p>"
        )
        shown = "<br>".join(names[:6])
        tail = (
            f"<br><span style='color:{Theme.TEXT_TERTIARY}'>…и ещё "
            f"{len(names) - 6}</span>"
            if len(names) > 6
            else ""
        )
        self.missing_label.setText(f"{head}{shown}{tail}")

    def _render_comparison(self, comparison: ScoreComparison | None) -> None:
        if comparison is None:
            self.compare_table.setRowCount(0)
            self.compare_table.setMinimumHeight(420)
            self.compare_note.setText("")
            return

        rows = comparison.rows
        if not rows:
            self.compare_table.setRowCount(0)
            self.compare_table.setMinimumHeight(420)
            self.compare_note.setText("В выбранном классе нет учеников.")
            return

        first_period = (
            f"{format_short_day(comparison.first_start)}–"
            f"{format_short_day(comparison.first_end)}"
        )
        second_period = (
            f"{format_short_day(comparison.second_start)}–"
            f"{format_short_day(comparison.second_end)}"
        )
        note = (
            f"1-й период: {first_period}; 2-й: {second_period}. "
            f"Все ученики; без работ — 0,0. "
            f"↑ повысился: {comparison.improved}, "
            f"↓ понизился: {comparison.declined}, "
            f"→ без изменений: {comparison.unchanged}"
        )
        if comparison.without_works:
            note += f", нет работ: {comparison.without_works}"
        self.compare_note.setText(note + ".")

        self.compare_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                row.fio + (" · ОГЭ" if row.is_exam else ""),
                _format_score(row.first_score),
                _format_score(row.second_score),
                _trend_text(row),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if column == 0:
                    item.setToolTip(row.fio)
                elif column == 1:
                    item.setForeground(
                        QColor(_score_color(row.first_score, row.first_tests))
                    )
                    item.setToolTip(
                        f"Средний балл за 1-й период: "
                        f"{_format_score(row.first_score)}. "
                        f"Работ: {row.first_tests}."
                        if row.first_tests
                        else "За 1-й период работ не было — 0,0."
                    )
                elif column == 2:
                    item.setForeground(
                        QColor(_score_color(row.second_score, row.second_tests))
                    )
                    item.setToolTip(
                        f"Средний балл за 2-й период: "
                        f"{_format_score(row.second_score)}. "
                        f"Работ: {row.second_tests}."
                        if row.second_tests
                        else "За 2-й период работ не было — 0,0."
                    )
                elif column == 3:
                    color = {
                        "up": Theme.SUCCESS,
                        "down": Theme.DANGER,
                        "same": Theme.TEXT_SECONDARY,
                    }.get(row.trend, Theme.TEXT_TERTIARY)
                    item.setForeground(QColor(color))
                    item.setToolTip(_trend_tooltip(row))
                self.compare_table.setItem(index, column, item)

        header = self.compare_table.horizontalHeader()
        for column in range(self.compare_table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.compare_table.setColumnWidth(1, 180)
        self.compare_table.setColumnWidth(2, 180)
        self.compare_table.setColumnWidth(3, 160)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header_height = max(44, self.compare_table.horizontalHeader().height())
        self.compare_table.setMinimumHeight(
            max(420, header_height + len(rows) * 24 + 4)
        )

    def _render_table(self, summary: WeeklySummary) -> None:
        rows = summary.rows
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                row.fio + (" · ОГЭ" if row.is_exam else ""),
                str(row.tests),
                f"{row.average_score:.1f}".replace(".", ","),
                f"{row.average_grade:.1f}".replace(".", ",") if row.average_grade else "—",
                f"{row.percent}%",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if column == 4:
                    item.setForeground(QColor(percent_color(row.percent)))
                self.table.setItem(index, column, item)

        header = self.table.horizontalHeader()
        for column in range(self.table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.table.resizeColumnsToContents()
        for column in range(1, self.table.columnCount()):
            self.table.setColumnWidth(
                column, max(90, self.table.columnWidth(column) + 14)
            )
        header.setSectionResizeMode(0, QHeaderView.Stretch)

        self.weekly_note.setText(
            f"Писавших: {len(rows)}. Средняя оценка — по работам недели."
        )
        delta = summary.delta_points
        if delta is not None:
            self.weekly_note.setText(
                self.weekly_note.text()
                + f" К прошлой неделе: {delta_text(delta)} п.п."
            )

    # ------------------------------------------------------------ действия
    def _export_csv(self) -> None:
        summary = self._summary
        comparison = self._comparison
        comparison_rows = comparison.rows if comparison is not None else ()
        if summary is None or (not summary.rows and not comparison_rows):
            QMessageBox.information(
                self, "Экспорт", "Нет данных для экспорта."
            )
            return
        default = (
            f"week_{summary.klass}_{summary.week_start.isoformat()}.csv"
        ).replace(" ", "_")
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить сводку", default, "CSV (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(
                    [f"Сводка класса {summary.klass} за неделю"]
                )
                writer.writerow(
                    [
                        f"Период: {format_day(summary.week_start)}–"
                        f"{format_day(summary.week_end)}"
                    ]
                )
                writer.writerow(
                    [
                        "Работ",
                        summary.tests_total,
                        "Писали",
                        summary.students_tested,
                        "из",
                        summary.students_total,
                        "Средний балл",
                        f"{summary.average_score:.2f}".replace(".", ","),
                        "Средняя оценка",
                        f"{summary.average_grade:.2f}".replace(".", ","),
                    ]
                )
                writer.writerow([])
                writer.writerow(
                    ["ФИО", "Тестов", "Ср. балл", "Ср. оценка", "Доля решённого"]
                )
                for row in summary.rows:
                    writer.writerow(
                        [
                            row.fio,
                            row.tests,
                            f"{row.average_score:.2f}".replace(".", ","),
                            f"{row.average_grade:.2f}".replace(".", ",")
                            if row.average_grade
                            else "",
                            row.percent,
                        ]
                    )
                writer.writerow([])
                comparison = self._comparison
                if comparison is not None and comparison.rows:
                    writer.writerow(["Сравнение средних баллов"])
                    writer.writerow(
                        [
                            "1 период",
                            f"{format_day(comparison.first_start)}–"
                            f"{format_day(comparison.first_end)}",
                            "2 период",
                            f"{format_day(comparison.second_start)}–"
                            f"{format_day(comparison.second_end)}",
                        ]
                    )
                    writer.writerow(
                        [
                            "ФИО",
                            "Средний балл за 1-й период",
                            "Средний балл за 2-й период",
                            "Состояние",
                        ]
                    )
                    for row in comparison.rows:
                        writer.writerow(
                            [
                                row.fio,
                                _format_score(row.first_score),
                                _format_score(row.second_score),
                                _trend_text(row),
                            ]
                        )
                writer.writerow([])
                writer.writerow(["Не писали"])
                for row in summary.missing:
                    writer.writerow([row.fio])
                writer.writerow([])
                writer.writerow(["Выводы"])
                for line in summary.conclusions:
                    writer.writerow([line])
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        saved = max(len(summary.rows), len(comparison_rows))
        QMessageBox.information(
            self, "Экспорт", f"Сохранено учеников: {saved}\n{path}"
        )


__all__ = ["WeeklySummaryPage"]
