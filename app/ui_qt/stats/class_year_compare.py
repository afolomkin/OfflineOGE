"""Qt-страница «Сравнение классов и лет».

Классы 9а, 9б, 9в (и любые другие) рядом друг с другом и с прошлым
учебным годом: средний результат, ошибки по конкретным заданиям и
освоение микронавыков. Все показатели нормированы на число попыток,
поэтому класс с малым числом работ не выглядит лучше или хуже только
из-за объёма выборки.
"""

from __future__ import annotations

import csv

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.class_year_compare import (
    ClassYearCompare,
    academic_year_for,
    available_years,
    load_class_year_compare,
    previous_academic_year,
)
from app.ui_qt.design.charts import (
    ChartCard,
    make_figure,
    polish_axes,
    show_empty,
)
from app.ui_qt.design.widgets import make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    checkbox_style,
    combo_style,
    db_path,
    filter_label,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.stats.report_common import (
    delta_color,
    delta_text,
    note_label,
    percent_color,
)
from app.ui_qt.theme import Theme

PREVIOUS_COLOR = "#94A3B8"


# ---------------------------------------------------------------------- #
# Вспомогательное форматирование
# ---------------------------------------------------------------------- #

def _pair(current: int, previous: int) -> str:
    return f"{current} / {previous}"


def _percent(value: int | None) -> str:
    return "—" if value is None else f"{round(value)}%"


def _mastered_percent(stats) -> int | None:
    if stats.skill_pairs <= 0:
        return None
    return round(stats.skill_mastered_share * 100)


def _score(value: float, attempts: int) -> str:
    if attempts <= 0:
        return "—"
    return f"{value:.1f}".replace(".", ",")


def _error_bg(value: int | None) -> QColor | None:
    if value is None:
        return QColor("#F1F5F9")
    if value <= 15:
        return QColor("#DCFCE7")
    if value <= 30:
        return QColor("#E0F2FE")
    if value <= 50:
        return QColor("#FEF3C7")
    return QColor("#FEE2E2")


def _error_color(value: int | None) -> str:
    if value is None:
        return Theme.TEXT_TERTIARY
    if value <= 15:
        return Theme.SUCCESS
    if value <= 30:
        return Theme.INFO
    if value <= 50:
        return "#D97706"
    return Theme.DANGER


def _error_delta_color(value: int | None) -> str:
    """Для ошибок минус — хорошо: класс стал ошибаться реже."""
    if value is None:
        return Theme.TEXT_TERTIARY
    if value < 0:
        return Theme.SUCCESS
    if value > 0:
        return Theme.DANGER
    return Theme.TEXT_SECONDARY


def _item(
    text: str,
    *,
    center: bool = True,
    color: str | None = None,
    background: QColor | None = None,
    tooltip: str = "",
) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setTextAlignment(
        Qt.AlignCenter if center else (Qt.AlignLeft | Qt.AlignVCenter)
    )
    if color:
        item.setForeground(QColor(color))
    if background is not None:
        item.setBackground(background)
    if tooltip:
        item.setToolTip(tooltip)
    return item


def _draw_grouped(
    ax,
    labels: list[str],
    current: list[float],
    previous: list[float],
    title: str,
) -> None:
    if not labels:
        show_empty(ax, "Нет данных")
        return
    positions = list(range(len(labels)))
    height = 0.36
    ax.barh(
        [pos - height / 2 for pos in positions],
        current,
        height=height,
        color=Theme.PRIMARY,
        label="Текущий год",
    )
    ax.barh(
        [pos + height / 2 for pos in positions],
        previous,
        height=height,
        color=PREVIOUS_COLOR,
        label="Прошлый год",
    )
    ax.set_yticks(positions)
    ax.set_yticklabels(labels, fontsize=9)
    ax.invert_yaxis()
    top = max(current + previous + [1.0])
    ax.set_xlim(0, top * 1.2)
    for offset, values in ((-height / 2, current), (height / 2, previous)):
        for pos, value in zip(positions, values):
            if value > 0:
                ax.text(
                    value + top * 0.015,
                    pos + offset,
                    f"{value:.0f}%",
                    va="center",
                    fontsize=8,
                    color=Theme.TEXT_SECONDARY,
                )
    ax.set_title(title, fontsize=10, color=Theme.TEXT_PRIMARY)
    ax.legend(fontsize=8, loc="lower right", frameon=False)
    polish_axes(ax, grid_axis="x")


class ClassYearComparePage(QWidget):
    """Сравнение классов за текущий и прошлый учебный год."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report: ClassYearCompare | None = None
        self._years: list[str] = []
        self._build_ui()
        self._fill_years()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Сравнение классов и лет",
            "Классы между собой и с прошлым годом: баллы, задания, навыки.",
            "fa5s.history",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_classes, self.chip_classes_val = summary_chip("Классов", "0")
        self.chip_best, self.chip_best_val = summary_chip(
            "Лучший результат", "—", Theme.SUCCESS
        )
        self.chip_growth, self.chip_growth_val = summary_chip(
            "Лучший прирост", "—", Theme.INFO
        )
        self.chip_works, self.chip_works_val = summary_chip("Работ", "0")
        for chip in (
            self.chip_classes,
            self.chip_best,
            self.chip_growth,
            self.chip_works,
        ):
            chips.addWidget(chip)
        chips.addStretch()
        csv_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        csv_btn.clicked.connect(self._export_csv)
        chips.addWidget(csv_btn)
        layout.addLayout(chips)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Текущий год:"))
        self.year_combo = QComboBox()
        self.period_combo = QComboBox()
        for combo in (self.year_combo, self.period_combo):
            combo.setFixedHeight(34)
            combo.setMinimumWidth(120)
            combo.setStyleSheet(combo_style())
            combo.currentTextChanged.connect(self.refresh)
        filters.addWidget(self.year_combo)
        filters.addWidget(filter_label("Сравнить с:"))
        filters.addWidget(self.period_combo)
        self.ninth_only = QCheckBox("Только 9-е классы")
        self.ninth_only.setStyleSheet(checkbox_style())
        self.ninth_only.stateChanged.connect(self.refresh)
        filters.addWidget(self.ninth_only)
        show_btn = make_button("Показать", "success", "fa5s.filter", 34)
        show_btn.clicked.connect(self.refresh)
        filters.addWidget(show_btn)
        self.status = note_label("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.status)
        layout.addWidget(filter_card)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_summary_tab(), "Итоги")
        self.tabs.addTab(self._build_tasks_tab(), "Ошибки по заданиям")
        self.tabs.addTab(self._build_skills_tab(), "Навыки")
        layout.addWidget(self.tabs, 1)

    @staticmethod
    def _section_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        return label

    def _build_summary_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        tab_layout = QVBoxLayout(page)
        tab_layout.setContentsMargins(10, 10, 10, 10)
        tab_layout.setSpacing(8)

        self.chart_card = ChartCard(
            "Классы",
            "fa5s.chart-bar",
        )
        self.chart_card.setMinimumHeight(250)
        self.chart_figure, self.chart_canvas = make_figure()
        self.chart_canvas.setFixedHeight(200)
        self.chart_card.addWidget(self.chart_canvas)
        tab_layout.addWidget(self.chart_card)

        tab_layout.addWidget(self._section_label("Итоги классов за два года"))
        self.summary_table = stats_table(
            [
                "Класс",
                "Учеников",
                "Попыток",
                "Балл",
                "Доля",
                "Δ доли",
                "Оценка",
                "Ошибки",
                "Δ ошибок",
                "Навыки",
                "Δ навыков",
                "Освоено",
            ]
        )
        tab_layout.addWidget(self.summary_table, 1)
        tab_layout.addWidget(
            note_label(
                "Все доли нормированы на число попыток: работы — для балла, "
                "записи заданий — для ошибок, ученики с начатым навыком — для навыков. "
                "«Доля» — доля решённого; «Освоено» — навыки со сформированностью "
                "не ниже 80%. Формат ячеек: текущий год / прошлый год."
            )
        )
        return page

    def _build_tasks_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        tab_layout = QVBoxLayout(page)
        tab_layout.setContentsMargins(10, 10, 10, 10)
        tab_layout.setSpacing(8)
        self.tasks_note = note_label()
        tab_layout.addWidget(self.tasks_note)
        self.tasks_table = stats_table(["Задание"])
        self.tasks_table.horizontalHeader().setDefaultAlignment(
            Qt.AlignCenter | Qt.AlignVCenter
        )
        tab_layout.addWidget(self.tasks_table, 1)
        return page

    def _build_skills_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        tab_layout = QVBoxLayout(page)
        tab_layout.setContentsMargins(10, 10, 10, 10)
        tab_layout.setSpacing(8)
        self.skills_note = note_label()
        tab_layout.addWidget(self.skills_note)
        self.skills_table = stats_table(["Навык"])
        self.skills_table.horizontalHeader().setDefaultAlignment(
            Qt.AlignCenter | Qt.AlignVCenter
        )
        tab_layout.addWidget(self.skills_table, 1)
        return page

    # ------------------------------------------------------------- годы
    def _fill_years(self) -> None:
        years = available_years(db_path())
        current = scope.current_academic_year() or academic_year_for()
        previous = previous_academic_year(current)
        if current and current not in years:
            years.append(current)
        if previous and previous not in years:
            years.append(previous)
        if not years:
            years = [academic_year_for()]
        years = sorted({year for year in years if year}, reverse=True)
        self._years = years

        self.year_combo.blockSignals(True)
        self.period_combo.blockSignals(True)
        self.year_combo.clear()
        self.period_combo.clear()
        self.year_combo.addItems(years)
        self.period_combo.addItems(years)
        index = self.year_combo.findText(current)
        if index >= 0:
            self.year_combo.setCurrentIndex(index)
        index = self.period_combo.findText(previous)
        if index >= 0:
            self.period_combo.setCurrentIndex(index)
        self.year_combo.blockSignals(False)
        self.period_combo.blockSignals(False)

    def _current_year(self) -> str:
        return self.year_combo.currentText().strip() or academic_year_for()

    def _previous_year(self) -> str:
        value = self.period_combo.currentText().strip()
        return value or previous_academic_year(self._current_year())

    # ------------------------------------------------------------- данные
    def refresh(self) -> None:
        current = self._current_year()
        previous = self._previous_year()
        try:
            self._report = load_class_year_compare(
                db_path(),
                current,
                previous,
                only_ninth=self.ninth_only.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось загрузить сравнение:\n{exc}"
            )
            self._report = None
        self._render()

    # ---------------------------------------------------------- отрисовка
    def _render(self) -> None:
        report = self._report
        if report is None:
            self._render_empty()
            return

        self.chip_classes_val.setText(str(len(report.rows)))
        best = report.best_class
        self.chip_best_val.setText(
            f"{best.klass} · {best.current.average_percent:.0f}%" if best else "—"
        )
        growth = report.best_delta
        self.chip_growth_val.setText(
            f"{growth.klass} · {delta_text(growth.delta_percent)}"
            if growth is not None and growth.delta_percent is not None
            else "—"
        )
        self.chip_works_val.setText(
            _pair(report.total_attempts, report.total_attempts_previous)
        )
        self.status.setText(
            f"{report.current_year} / {report.previous_year} · "
            f"классов: {len(report.rows)} · "
            f"работ: {report.total_attempts} / {report.total_attempts_previous}"
        )
        self.tasks_note.setText(
            "Доля ошибок = нерешённые ÷ попытки по этому заданию. "
            f"«тек.» — {report.current_year}, «прошл.» — {report.previous_year}. "
            "Δ — изменение к прошлому году: минус означает, что класс стал "
            "ошибаться реже. В подсказке — число попыток и решённых."
        )
        self.skills_note.setText(
            "Средняя сформированность навыка по ученикам, у которых он начат "
            "(0–100%). "
            f"«тек.» — {report.current_year}, «прошл.» — {report.previous_year}. "
            "Δ — прирост к прошлому году. В подсказке — сколько учеников учитывалось."
        )
        self._render_summary(report)
        self._render_tasks(report)
        self._render_skills(report)
        self._draw_chart(report)

    def _render_empty(self) -> None:
        self.chip_classes_val.setText("0")
        self.chip_best_val.setText("—")
        self.chip_growth_val.setText("—")
        self.chip_works_val.setText("0")
        self.status.setText("Нет данных за выбранные годы.")
        self.summary_table.setRowCount(0)
        for table in (self.tasks_table, self.skills_table):
            table.setRowCount(0)
            table.setColumnCount(1)
            table.setHorizontalHeaderLabels(["Нет данных"])
        self._draw_chart(None)

    def _render_summary(self, report: ClassYearCompare) -> None:
        rows = report.rows
        self.summary_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            current = row.current
            previous = row.previous
            score_pair = _pair(
                _score(current.average_score, current.attempts),
                _score(previous.average_score, previous.attempts),
            )
            percent_pair = _pair(
                _percent(current.average_percent if current.attempts else None),
                _percent(previous.average_percent if previous.attempts else None),
            )
            grade_pair = _pair(
                _score(current.average_grade, current.attempts),
                _score(previous.average_grade, previous.attempts),
            )
            error_pair = _pair(
                _percent(current.error_percent),
                _percent(previous.error_percent),
            )
            skill_pair = _pair(
                _percent(current.skill_percent),
                _percent(previous.skill_percent),
            )
            mastered_now = _mastered_percent(current)
            mastered_before = _mastered_percent(previous)
            mastered_pair = _pair(
                _percent(mastered_now),
                _percent(mastered_before),
            )
            items = [
                _item(row.klass, center=False),
                _item(
                    _pair(current.students_total, previous.students_total),
                    tooltip=(
                        f"Писали работы: {current.students_tested} / "
                        f"{previous.students_tested}"
                    ),
                ),
                _item(_pair(current.attempts, previous.attempts)),
                _item(score_pair),
                _item(
                    percent_pair,
                    color=(
                        percent_color(round(current.average_percent))
                        if current.attempts
                        else Theme.TEXT_TERTIARY
                    ),
                ),
                _item(delta_text(row.delta_percent),
                      color=delta_color(row.delta_percent)),
                _item(grade_pair),
                _item(error_pair, color=_error_color(current.error_percent)),
                _item(delta_text(row.delta_error),
                      color=_error_delta_color(row.delta_error)),
                _item(
                    skill_pair,
                    color=(
                        percent_color(current.skill_percent)
                        if current.skill_percent is not None
                        else Theme.TEXT_TERTIARY
                    ),
                ),
                _item(delta_text(row.delta_skills),
                      color=delta_color(row.delta_skills)),
                _item(
                    mastered_pair,
                    color=(
                        percent_color(mastered_now)
                        if mastered_now is not None
                        else Theme.TEXT_TERTIARY
                    ),
                ),
            ]
            for column, item in enumerate(items):
                self.summary_table.setItem(index, column, item)

        header = self.summary_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        self.summary_table.setColumnWidth(0, 90)
        for column in range(1, self.summary_table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Stretch)

    def _render_tasks(self, report: ClassYearCompare) -> None:
        classes = list(report.active_classes)
        headers = ["Задание"]
        for klass in classes:
            headers.extend([f"{klass}\nтек.", f"{klass}\nпрошл.", "Δ"])
        self.tasks_table.setColumnCount(len(headers))
        self.tasks_table.setHorizontalHeaderLabels(headers)
        self.tasks_table.setRowCount(len(report.tasks))

        for row_index, task in enumerate(report.tasks):
            head = _item(f"№{task.number}")
            self.tasks_table.setItem(row_index, 0, head)
            column = 1
            for cell in task.cells:
                now = _item(
                    _percent(cell.error_percent),
                    color=_error_color(cell.error_percent),
                    background=_error_bg(cell.error_percent),
                    tooltip=(
                        f"{cell.klass}, {report.current_year}: "
                        f"попыток {cell.attempts}, решено {cell.solved}"
                        if cell.attempts
                        else f"{cell.klass}, {report.current_year}: нет попыток"
                    ),
                )
                self.tasks_table.setItem(row_index, column, now)
                before = _item(
                    _percent(cell.previous_percent),
                    color=Theme.TEXT_SECONDARY,
                    tooltip=(
                        f"{cell.klass}, {report.previous_year}: "
                        f"попыток {cell.previous_attempts}, "
                        f"решено {cell.previous_solved}"
                    ),
                )
                self.tasks_table.setItem(row_index, column + 1, before)
                delta = _item(
                    delta_text(cell.delta),
                    color=_error_delta_color(cell.delta),
                )
                self.tasks_table.setItem(row_index, column + 2, delta)
                column += 3

        header = self.tasks_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(column, QHeaderView.Stretch)

    def _render_skills(self, report: ClassYearCompare) -> None:
        classes = list(report.active_classes)
        headers = ["Навык"]
        for klass in classes:
            headers.extend([f"{klass}\nтек.", f"{klass}\nпрошл.", "Δ"])
        self.skills_table.setColumnCount(len(headers))
        self.skills_table.setHorizontalHeaderLabels(headers)
        self.skills_table.setRowCount(len(report.skills))

        for row_index, skill in enumerate(report.skills):
            title = f"№{skill.task_type} · {skill.skill_name}" if skill.task_type else skill.skill_name
            head = _item(title, center=False, tooltip=skill.skill_name)
            self.skills_table.setItem(row_index, 0, head)
            column = 1
            for cell in skill.cells:
                now = _item(
                    _percent(cell.percent),
                    color=(
                        percent_color(cell.percent)
                        if cell.percent is not None
                        else Theme.TEXT_TERTIARY
                    ),
                    tooltip=(
                        f"{cell.klass}: учеников с навыком {cell.students}"
                    ),
                )
                self.skills_table.setItem(row_index, column, now)
                before = _item(
                    _percent(cell.previous_percent),
                    color=Theme.TEXT_SECONDARY,
                    tooltip=(
                        f"{cell.klass}, {report.previous_year}: "
                        f"учеников с навыком {cell.previous_students}"
                    ),
                )
                self.skills_table.setItem(row_index, column + 1, before)
                delta = _item(
                    delta_text(cell.delta),
                    color=delta_color(cell.delta),
                )
                self.skills_table.setItem(row_index, column + 2, delta)
                column += 3

        header = self.skills_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        self.skills_table.setColumnWidth(0, 370)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(column, QHeaderView.Stretch)

    def _draw_chart(self, report: ClassYearCompare | None) -> None:
        fig = self.chart_figure
        fig.clear()
        if report is None or not report.rows:
            ax = fig.add_subplot(111)
            show_empty(ax, "Нет данных")
        else:
            rows = [
                row
                for row in report.rows
                if row.klass in report.active_classes
            ]
            if not rows:
                ax = fig.add_subplot(111)
                show_empty(ax, "Нет работ и навыков")
            else:
                labels = [row.klass for row in rows]
                left = fig.add_subplot(1, 2, 1)
                right = fig.add_subplot(1, 2, 2)
                _draw_grouped(
                    left,
                    labels,
                    [
                        row.current.average_percent if row.current.attempts else 0.0
                        for row in rows
                    ],
                    [
                        row.previous.average_percent if row.previous.attempts else 0.0
                        for row in rows
                    ],
                    "Доля решённого",
                )
                _draw_grouped(
                    right,
                    labels,
                    [float(row.current.skill_percent or 0) for row in rows],
                    [float(row.previous.skill_percent or 0) for row in rows],
                    "Навыки",
                )
        fig.set_size_inches(8.4, 2.05)
        fig.subplots_adjust(left=0.08, right=0.98, top=0.90, bottom=0.08, wspace=0.28)
        self.chart_canvas.draw_idle()

    # ------------------------------------------------------------ экспорт
    def _export_csv(self) -> None:
        report = self._report
        if report is None or not report.rows:
            QMessageBox.information(self, "Экспорт", "Нет данных для экспорта.")
            return
        default = (
            f"classes_years_{report.current_year}_{report.previous_year}.csv"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить сравнение", default, "CSV (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(
                    [
                        "Сравнение классов и лет",
                        f"{report.current_year} / {report.previous_year}",
                    ]
                )
                writer.writerow(
                    [
                        "Класс",
                        "Учеников тек.",
                        "Учеников прошл.",
                        "Попыток тек.",
                        "Попыток прошл.",
                        "Ср. балл тек.",
                        "Ср. балл прошл.",
                        "Доля тек.",
                        "Доля прошл.",
                        "Δ доли",
                        "Оценка тек.",
                        "Оценка прошл.",
                        "Ошибки тек.",
                        "Ошибки прошл.",
                        "Δ ошибок",
                        "Навыки тек.",
                        "Навыки прошл.",
                        "Δ навыков",
                        "Освоено тек.",
                        "Освоено прошл.",
                        "Δ освоено",
                    ]
                )
                for row in report.rows:
                    current, previous = row.current, row.previous
                    writer.writerow(
                        [
                            row.klass,
                            current.students_total,
                            previous.students_total,
                            current.attempts,
                            previous.attempts,
                            _score(current.average_score, current.attempts),
                            _score(previous.average_score, previous.attempts),
                            round(current.average_percent) if current.attempts else "",
                            round(previous.average_percent) if previous.attempts else "",
                            delta_text(row.delta_percent),
                            _score(current.average_grade, current.attempts),
                            _score(previous.average_grade, previous.attempts),
                            "" if current.error_percent is None else current.error_percent,
                            "" if previous.error_percent is None else previous.error_percent,
                            delta_text(row.delta_error),
                            "" if current.skill_percent is None else current.skill_percent,
                            "" if previous.skill_percent is None else previous.skill_percent,
                            delta_text(row.delta_skills),
                            "" if _mastered_percent(current) is None
                            else _mastered_percent(current),
                            "" if _mastered_percent(previous) is None
                            else _mastered_percent(previous),
                            delta_text(row.delta_mastered),
                        ]
                    )

                writer.writerow([])
                writer.writerow(["Ошибки по заданиям, %"])
                if report.tasks:
                    writer.writerow(
                        ["Задание"]
                        + [
                            f"{klass} {report.current_year}"
                            for klass in report.active_classes
                        ]
                        + [
                            f"{klass} {report.previous_year}"
                            for klass in report.active_classes
                        ]
                    )
                    for task in report.tasks:
                        writer.writerow(
                            [task.number]
                            + [
                                "" if cell.error_percent is None
                                else cell.error_percent
                                for cell in task.cells
                            ]
                            + [
                                "" if cell.previous_percent is None
                                else cell.previous_percent
                                for cell in task.cells
                            ]
                        )

                writer.writerow([])
                writer.writerow(["Навыки, %"])
                if report.skills:
                    writer.writerow(
                        ["Навык"]
                        + [
                            f"{klass} {report.current_year}"
                            for klass in report.active_classes
                        ]
                        + [
                            f"{klass} {report.previous_year}"
                            for klass in report.active_classes
                        ]
                    )
                    for skill in report.skills:
                        writer.writerow(
                            [f"{skill.task_type}. {skill.skill_name}"]
                            + [
                                "" if cell.percent is None else cell.percent
                                for cell in skill.cells
                            ]
                            + [
                                "" if cell.previous_percent is None
                                else cell.previous_percent
                                for cell in skill.cells
                            ]
                        )
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(self, "Экспорт", f"Сравнение сохранено:\n{path}")


__all__ = ["ClassYearComparePage"]
