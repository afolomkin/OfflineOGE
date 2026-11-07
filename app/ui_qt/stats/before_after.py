"""Qt-страница «До / после по заданиям».

Точка отсчёта — контрольная. Одинаковые окна до и после неё показывают,
какие номера заданий подтянулись, а какие просели. Отдельная таблица —
по ученикам, чтобы видеть, у кого изменения самые заметные.
"""

from __future__ import annotations

import csv
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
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
from app.stats.data.before_after import (
    BeforeAfterReport,
    load_before_after,
)
from app.stats.data.exam_protocol import available_dates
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
    delta_color,
    delta_text,
    format_day,
    note_label,
)
from app.ui_qt.theme import Theme

WINDOWS = (("7 дней", 7), ("14 дней", 14), ("30 дней", 30))


class BeforeAfterPage(QWidget):
    """Сравнение заданий до и после контрольной."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report: BeforeAfterReport | None = None
        self._loading = True
        self._build_ui()
        self._load_classes()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "До / после по заданиям",
            "Что изменилось после контрольной: доля верных ответов по "
            "каждому номеру до и после выбранной даты.",
            "fa5s.exchange-alt",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_before, self.chip_before_val = summary_chip("До", "—")
        self.chip_after, self.chip_after_val = summary_chip(
            "После", "—", Theme.SUCCESS
        )
        self.chip_delta, self.chip_delta_val = summary_chip("Δ", "—", Theme.INFO)
        self.chip_improved, self.chip_improved_val = summary_chip(
            "Заданий выросло", "0"
        )
        for chip in (
            self.chip_before,
            self.chip_after,
            self.chip_delta,
            self.chip_improved,
        ):
            chips.addWidget(chip)
        chips.addStretch()
        csv_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        csv_btn.clicked.connect(self._export_csv)
        chips.addWidget(csv_btn)
        layout.addLayout(chips)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(110)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self._on_class_changed)
        filters.addWidget(self.class_combo)

        filters.addWidget(filter_label("Контрольная:"))
        self.date_combo = QComboBox()
        self.date_combo.setMinimumWidth(140)
        self.date_combo.setFixedHeight(34)
        self.date_combo.setStyleSheet(combo_style())
        self.date_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.date_combo)

        filters.addWidget(filter_label("Окно:"))
        self.window_combo = QComboBox()
        self.window_combo.setFixedHeight(34)
        self.window_combo.setStyleSheet(combo_style())
        for title, days in WINDOWS:
            self.window_combo.addItem(title, days)
        self.window_combo.setCurrentIndex(1)
        self.window_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.window_combo)

        show_btn = make_button("Показать", "success", "fa5s.filter", 34)
        show_btn.clicked.connect(self.refresh)
        filters.addWidget(show_btn)
        self.status = note_label("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.status)
        layout.addWidget(filter_card)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.chart_card = ChartCard(
            "До и после по заданиям",
            "fa5s.chart-bar",
            "Доля верных ответов, %",
        )
        self.chart_card.setMinimumHeight(220)
        self.chart_figure, self.chart_canvas = make_figure()
        self.chart_canvas.setFixedHeight(215)
        self.chart_card.addWidget(self.chart_canvas)
        top.addWidget(self.chart_card, 2)

        self.conclusions_card = Card(margins=(14, 10, 14, 10), spacing=5)
        self.conclusions_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Коротко</span>"
            )
        )
        self.conclusions_label = QLabel("")
        self.conclusions_label.setWordWrap(True)
        self.conclusions_label.setTextFormat(Qt.RichText)
        self.conclusions_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        self.conclusions_card.body.addWidget(self.conclusions_label)
        self.conclusions_card.body.addStretch(1)
        top.addWidget(self.conclusions_card, 1)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Vertical)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background-color: {Theme.BG_BASE}; height: 6px; }}"
        )

        tasks_card = QWidget()
        tasks_layout = QVBoxLayout(tasks_card)
        tasks_layout.setContentsMargins(0, 0, 0, 0)
        tasks_layout.setSpacing(4)
        self.tasks_caption = QLabel("Задания")
        self.tasks_caption.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        tasks_layout.addWidget(self.tasks_caption)
        self.tasks_table = stats_table(
            ["Задание", "До", "После", "Δ"]
        )
        tasks_layout.addWidget(self.tasks_table, 1)
        splitter.addWidget(tasks_card)

        students_card = QWidget()
        students_layout = QVBoxLayout(students_card)
        students_layout.setContentsMargins(0, 0, 0, 0)
        students_layout.setSpacing(4)
        self.students_caption = QLabel("Ученики")
        self.students_caption.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        students_layout.addWidget(self.students_caption)
        self.students_table = stats_table(
            ["ФИО", "До", "После", "Δ"]
        )
        students_layout.addWidget(self.students_table, 1)
        splitter.addWidget(students_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

    # ------------------------------------------------------------- данные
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
        self._reload_dates()
        self.refresh()

    def _on_class_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._reload_dates()
        self.refresh()

    def _reload_dates(self) -> None:
        klass = self.class_combo.currentText().strip()
        dates = (
            available_dates(
                db_path(),
                klass,
                academic_year=scope.current_academic_year() or None,
            )
            if klass and klass != "Нет данных"
            else []
        )
        current = self.date_combo.currentText()
        self.date_combo.blockSignals(True)
        self.date_combo.clear()
        self.date_combo.addItems(dates)
        index = self.date_combo.findText(current)
        self.date_combo.setCurrentIndex(max(0, index))
        self.date_combo.blockSignals(False)

    @staticmethod
    def _parse_day(value: str) -> date | None:
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            return None

    # ------------------------------------------------------------- отчёт
    def refresh(self) -> None:
        if self._loading:
            return
        klass = self.class_combo.currentText().strip()
        pivot = self._parse_day(self.date_combo.currentText().strip())
        if not klass or klass == "Нет данных" or pivot is None:
            self._report = None
            self._render()
            return
        window_days = int(self.window_combo.currentData() or 14)
        self._report = load_before_after(
            db_path(),
            klass,
            pivot,
            window_days=window_days,
            academic_year=scope.current_academic_year() or None,
        )
        self._render()

    # ---------------------------------------------------------- отрисовка
    def _render(self) -> None:
        report = self._report
        if report is None:
            self.chip_before_val.setText("—")
            self.chip_after_val.setText("—")
            self.chip_delta_val.setText("—")
            self.chip_improved_val.setText("0")
            self.status.setText("Нет данных для выбранной даты.")
            self.conclusions_label.setText("")
            self.tasks_table.setRowCount(0)
            self.students_table.setRowCount(0)
            self._draw_chart(None)
            return

        self.chip_before_val.setText(
            f"{report.before_percent}%" if report.before_tests else "—"
        )
        self.chip_after_val.setText(
            f"{report.after_percent}%" if report.after_tests else "—"
        )
        delta = report.delta_points
        self.chip_delta_val.setText(
            f"{delta_text(delta)} п.п." if delta is not None else "—"
        )
        self.chip_improved_val.setText(str(len(report.improved_tasks)))
        self.status.setText(
            f"{format_day(report.pivot)} · до {format_day(report.before_from)}–"
            f"{format_day(report.before_to)} · после "
            f"{format_day(report.after_from)}–{format_day(report.after_to)}"
        )
        self._render_conclusions(report)
        self._render_tasks(report)
        self._render_students(report)
        self._draw_chart(report)

    def _render_conclusions(self, report: BeforeAfterReport) -> None:
        if not report.conclusions:
            self.conclusions_label.setText("")
            return
        self.conclusions_label.setText(
            "".join(
                f"<p style='margin:0 0 3px 0;'>• {line}</p>"
                for line in report.conclusions
            )
        )

    def _render_tasks(self, report: BeforeAfterReport) -> None:
        rows = report.tasks
        self.tasks_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                f"№{row.number}",
                f"{row.before_percent}%",
                f"{row.after_percent}%",
                delta_text(row.delta),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter)
                if column == 1:
                    item.setToolTip(
                        f"До: {row.before_solved} из {row.before_attempts}"
                    )
                if column == 2:
                    item.setToolTip(
                        f"После: {row.after_solved} из {row.after_attempts}"
                    )
                if column == 3:
                    item.setForeground(QColor(delta_color(row.delta)))
                self.tasks_table.setItem(index, column, item)
        header = self.tasks_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.tasks_caption.setText(f"Задания — {len(rows)}")

    def _render_students(self, report: BeforeAfterReport) -> None:
        rows = report.students
        self.students_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                row.fio,
                f"{row.before_percent}%" if row.before_attempts else "—",
                f"{row.after_percent}%" if row.after_attempts else "—",
                delta_text(row.delta),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if column == 3:
                    item.setForeground(QColor(delta_color(row.delta)))
                self.students_table.setItem(index, column, item)
        header = self.students_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.students_caption.setText(
            f"Ученики — {len(rows)}"
            if rows
            else "Ученики — нет общих тестов до и после"
        )

    def _draw_chart(self, report: BeforeAfterReport | None) -> None:
        fig = self.chart_figure
        fig.clear()
        ax = fig.add_subplot(111)
        if report is None or not report.tasks:
            show_empty(ax, "Нет данных")
        else:
            numbers = [task.number for task in report.tasks]
            before = [task.before_percent for task in report.tasks]
            after = [task.after_percent for task in report.tasks]
            positions = list(range(len(numbers)))
            width = 0.36
            ax.bar(
                [position - width / 2 for position in positions],
                before,
                width=width,
                color=Theme.TEXT_MUTED,
                label="До",
            )
            ax.bar(
                [position + width / 2 for position in positions],
                after,
                width=width,
                color=Theme.PRIMARY,
                label="После",
            )
            ax.set_xticks(positions)
            ax.set_xticklabels([f"№{number}" for number in numbers])
            ax.set_ylim(0, 108)
            ax.set_yticks(range(0, 101, 20))
            ax.set_ylabel("% верных")
            polish_axes(ax, grid_axis="y")
            handles, labels = ax.get_legend_handles_labels()
            fig.legend(
                handles,
                labels,
                loc="upper center",
                bbox_to_anchor=(0.5, 0.99),
                ncol=2,
                frameon=False,
                fontsize=9,
            )
        fig.set_size_inches(8.4, 2.3)
        fig.subplots_adjust(left=0.08, right=0.98, top=0.84, bottom=0.16)
        self.chart_canvas.draw_idle()

    # ------------------------------------------------------------ действия
    def _export_csv(self) -> None:
        report = self._report
        if report is None or not report.tasks:
            QMessageBox.information(self, "Экспорт", "Нет данных для экспорта.")
            return
        default = (
            f"before_after_{report.klass}_{report.pivot.isoformat()}.csv"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить отчёт", default, "CSV (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(
                    [
                        f"До / после: {report.klass}",
                        format_day(report.pivot),
                        f"окно {report.window_days} дн.",
                    ]
                )
                writer.writerow(
                    [
                        "До",
                        f"{format_day(report.before_from)}–"
                        f"{format_day(report.before_to)}",
                        "После",
                        f"{format_day(report.after_from)}–"
                        f"{format_day(report.after_to)}",
                    ]
                )
                writer.writerow([])
                writer.writerow(
                    [
                        "Задание",
                        "До, %",
                        "Решено до",
                        "Из",
                        "После, %",
                        "Решено после",
                        "Из",
                        "Δ",
                    ]
                )
                for row in report.tasks:
                    writer.writerow(
                        [
                            row.number,
                            row.before_percent,
                            row.before_solved,
                            row.before_attempts,
                            row.after_percent,
                            row.after_solved,
                            row.after_attempts,
                            delta_text(row.delta),
                        ]
                    )
                writer.writerow([])
                writer.writerow(["ФИО", "До, %", "После, %", "Δ"])
                for row in report.students:
                    writer.writerow(
                        [
                            row.fio,
                            row.before_percent if row.before_attempts else "",
                            row.after_percent if row.after_attempts else "",
                            delta_text(row.delta),
                        ]
                    )
                writer.writerow([])
                writer.writerow(["Выводы"])
                for line in report.conclusions:
                    writer.writerow([line])
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(self, "Экспорт", f"Отчёт сохранён:\n{path}")


__all__ = ["BeforeAfterPage"]
