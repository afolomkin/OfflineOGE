"""Qt-страница «Сравнение классов».

Один период — все классы рядом: участие, средний балл, оценка и доля
решённого. Ниже матрица «задание × класс», чтобы видеть провалы по
номерам, и график рейтинга классов.
"""

from __future__ import annotations

import csv
from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.class_compare import ClassCompare, load_class_compare
from app.ui_qt.design.charts import (
    ChartCard,
    horizontal_bars,
    make_figure,
    show_empty,
)
from app.ui_qt.design.widgets import make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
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
    format_day,
    note_label,
    percent_color,
)
from app.ui_qt.theme import Theme


def _cell_bg(value: int | None) -> QColor | None:
    if value is None:
        return QColor("#F1F5F9")
    if value >= 80:
        return QColor("#DCFCE7")
    if value >= 60:
        return QColor("#DBEAFE")
    if value >= 40:
        return QColor("#FEF3C7")
    return QColor("#FEE2E2")


class ClassComparePage(QWidget):
    """Сравнение всех классов за выбранный период."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report: ClassCompare | None = None
        self._build_ui()
        self._apply_period()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Сравнение классов",
            "Один период — все классы: участие, баллы, оценки и задания.",
            "fa5s.balance-scale",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_classes, self.chip_classes_val = summary_chip("Классов", "0")
        self.chip_best, self.chip_best_val = summary_chip(
            "Лучший класс", "—", Theme.SUCCESS
        )
        self.chip_avg, self.chip_avg_val = summary_chip("Средняя доля", "—")
        self.chip_tests, self.chip_tests_val = summary_chip("Работ", "0")
        for chip in (
            self.chip_classes,
            self.chip_best,
            self.chip_avg,
            self.chip_tests,
        ):
            chips.addWidget(chip)
        chips.addStretch()
        csv_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        csv_btn.clicked.connect(self._export_csv)
        chips.addWidget(csv_btn)
        layout.addLayout(chips)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Период с:"))
        self.start_edit = QDateEdit()
        self.end_edit = QDateEdit()
        for edit in (self.start_edit, self.end_edit):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd.MM.yyyy")
            edit.setFixedHeight(34)
            edit.setStyleSheet(combo_style())
            edit.dateChanged.connect(self.refresh)
        filters.addWidget(self.start_edit)
        filters.addWidget(filter_label("по:"))
        filters.addWidget(self.end_edit)
        show_btn = make_button("Показать", "success", "fa5s.filter", 34)
        show_btn.clicked.connect(self.refresh)
        filters.addWidget(show_btn)
        self.status = note_label("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.status)
        layout.addWidget(filter_card)

        self.chart_card = ChartCard(
            "Доля решённого по классам",
            "fa5s.chart-bar",
            "Чем выше, тем лучше",
        )
        self.chart_card.setMinimumHeight(190)
        self.chart_figure, self.chart_canvas = make_figure()
        self.chart_canvas.setFixedHeight(185)
        self.chart_card.addWidget(self.chart_canvas)
        layout.addWidget(self.chart_card)

        splitter = QSplitter(Qt.Vertical)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background-color: {Theme.BG_BASE}; height: 6px; }}"
        )

        summary_card = QWidget()
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        summary_layout.setSpacing(4)
        summary_layout.addWidget(self._section_label("Итоги классов"))
        self.summary_table = stats_table(
            [
                "Класс",
                "Учеников",
                "Писали",
                "Работ",
                "Ср. балл",
                "Ср. оценка",
                "Доля",
                "Δ",
            ]
        )
        summary_layout.addWidget(self.summary_table, 1)
        splitter.addWidget(summary_card)

        tasks_card = QWidget()
        tasks_layout = QVBoxLayout(tasks_card)
        tasks_layout.setContentsMargins(0, 0, 0, 0)
        tasks_layout.setSpacing(4)
        tasks_layout.addWidget(self._section_label("Задания по классам"))
        self.tasks_table = stats_table(["Задание"])
        tasks_layout.addWidget(self.tasks_table, 1)
        splitter.addWidget(tasks_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

    @staticmethod
    def _section_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        return label

    def _apply_period(self) -> None:
        start, end = scope.admin_period()
        self.start_edit.blockSignals(True)
        self.end_edit.blockSignals(True)
        self.start_edit.setDate(QDate(start.year, start.month, start.day))
        self.end_edit.setDate(QDate(end.year, end.month, end.day))
        self.start_edit.blockSignals(False)
        self.end_edit.blockSignals(False)

    @staticmethod
    def _to_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())

    # ------------------------------------------------------------- данные
    def refresh(self) -> None:
        start = self._to_date(self.start_edit.date())
        end = self._to_date(self.end_edit.date())
        if start > end:
            start, end = end, start
        try:
            self._report = load_class_compare(
                db_path(),
                start,
                end,
                academic_year=scope.current_academic_year() or None,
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

        self.chip_classes_val.setText(str(len(report.classes)))
        best = report.best_class
        self.chip_best_val.setText(
            f"{best.klass} · {best.percent}%" if best else "—"
        )
        self.chip_avg_val.setText(
            f"{report.average_percent}%" if report.total_tests else "—"
        )
        self.chip_tests_val.setText(str(report.total_tests))
        self.status.setText(
            f"{format_day(report.date_from)}–{format_day(report.date_to)} · "
            f"классов: {len(report.classes)} · работ: {report.total_tests}"
        )
        self._render_summary(report)
        self._render_tasks(report)
        self._draw_chart(report)

    def _render_empty(self) -> None:
        self.chip_classes_val.setText("0")
        self.chip_best_val.setText("—")
        self.chip_avg_val.setText("—")
        self.chip_tests_val.setText("0")
        self.status.setText("Нет данных за выбранный период.")
        self.summary_table.setRowCount(0)
        self.tasks_table.setRowCount(0)
        self.tasks_table.setColumnCount(1)
        self.tasks_table.setHorizontalHeaderLabels(["Задание"])
        self._draw_chart(None)

    def _render_summary(self, report: ClassCompare) -> None:
        rows = report.classes
        self.summary_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                row.klass,
                str(row.students_total),
                f"{row.students_tested} ({row.tested_percent}%)",
                str(row.tests_total),
                f"{row.average_score:.1f}".replace(".", ",") if row.tests_total else "—",
                f"{row.average_grade:.1f}".replace(".", ",") if row.average_grade else "—",
                f"{row.percent}%" if row.tests_total else "—",
                delta_text(row.delta_points),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if column == 6 and row.tests_total:
                    item.setForeground(QColor(percent_color(row.percent)))
                if column == 7:
                    item.setForeground(QColor(delta_color(row.delta_points)))
                self.summary_table.setItem(index, column, item)

        header = self.summary_table.horizontalHeader()
        for column in range(self.summary_table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.summary_table.resizeColumnsToContents()
        for column in range(1, self.summary_table.columnCount()):
            self.summary_table.setColumnWidth(
                column, max(76, self.summary_table.columnWidth(column) + 14)
            )
        header.setSectionResizeMode(0, QHeaderView.Stretch)

    def _render_tasks(self, report: ClassCompare) -> None:
        classes = [row.klass for row in report.classes]
        headers = ["Задание", *classes]
        self.tasks_table.setColumnCount(len(headers))
        self.tasks_table.setHorizontalHeaderLabels(headers)
        self.tasks_table.setRowCount(len(report.tasks))

        for row_index, task in enumerate(report.tasks):
            head = QTableWidgetItem(f"№{task.number}")
            head.setTextAlignment(Qt.AlignCenter)
            self.tasks_table.setItem(row_index, 0, head)
            for column, value in enumerate(task.values, start=1):
                item = QTableWidgetItem("—" if value is None else f"{value}%")
                item.setTextAlignment(Qt.AlignCenter)
                background = _cell_bg(value)
                if background is not None:
                    item.setBackground(background)
                if value is not None:
                    item.setForeground(QColor(percent_color(value)))
                self.tasks_table.setItem(row_index, column, item)

        header = self.tasks_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(column, QHeaderView.Stretch)

    def _draw_chart(self, report: ClassCompare | None) -> None:
        fig = self.chart_figure
        fig.clear()
        ax = fig.add_subplot(111)
        if report is None:
            show_empty(ax, "Нет данных")
        else:
            active = [row for row in report.classes if row.tests_total]
            if not active:
                show_empty(ax, "За период работ нет")
            else:
                horizontal_bars(
                    ax,
                    [row.klass for row in active],
                    [float(row.percent) for row in active],
                    value_format="{:.0f}%",
                )
        fig.set_size_inches(8.2, 2.1)
        fig.subplots_adjust(left=0.12, right=0.98, top=0.96, bottom=0.08)
        self.chart_canvas.draw_idle()

    # ------------------------------------------------------------ действия
    def _export_csv(self) -> None:
        report = self._report
        if report is None or not report.classes:
            QMessageBox.information(self, "Экспорт", "Нет данных для экспорта.")
            return
        default = (
            f"classes_{report.date_from.isoformat()}_{report.date_to.isoformat()}.csv"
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
                        "Сравнение классов",
                        f"{format_day(report.date_from)}–"
                        f"{format_day(report.date_to)}",
                    ]
                )
                writer.writerow(
                    [
                        "Класс",
                        "Учеников",
                        "Писали",
                        "Работ",
                        "Ср. балл",
                        "Ср. оценка",
                        "Доля",
                        "Δ к прошлому",
                    ]
                )
                for row in report.classes:
                    writer.writerow(
                        [
                            row.klass,
                            row.students_total,
                            row.students_tested,
                            row.tests_total,
                            f"{row.average_score:.2f}".replace(".", ","),
                            f"{row.average_grade:.2f}".replace(".", ",")
                            if row.average_grade
                            else "",
                            row.percent if row.tests_total else "",
                            delta_text(row.delta_points),
                        ]
                    )
                writer.writerow([])
                writer.writerow(["Задание", *[row.klass for row in report.classes]])
                for task in report.tasks:
                    writer.writerow(
                        [
                            task.number,
                            *[
                                "" if value is None else value
                                for value in task.values
                            ],
                        ]
                    )
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(self, "Экспорт", f"Сравнение сохранено:\n{path}")


__all__ = ["ClassComparePage"]
