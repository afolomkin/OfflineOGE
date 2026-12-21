"""Qt-страница «Эффект тренировок».

Тренировки из кабинета ученика сравниваются с обычными тестами: как
ученик решал те же номера заданий до первой тренировки и после
последней. Окно сравнения — 14, 30 или 60 дней.

Ниже таблицы заданий показываются микронавыки тренированных заданий:
средний уровень до и после, прирост и число учеников. В строке ученика
есть колонка «Навыки Δ» — средний прирост его микронавыков.
"""

from __future__ import annotations

import csv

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
from app.stats.data.training_effect import (
    TrainingReport,
    load_training_report,
)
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
from app.ui_qt.stats.period import PeriodSelector
from app.ui_qt.theme import Theme

WINDOWS = (("14 дней", 14), ("30 дней", 30), ("60 дней", 60))


def _status_colors() -> dict[str, str]:
    """Цвета статусов под текущую тему."""
    return {
        "ок": Theme.SUCCESS,
        "нет «до»": Theme.WARNING if Theme.is_dark() else "#D97706",
        "нет «после»": Theme.WARNING if Theme.is_dark() else "#D97706",
        "нет данных": Theme.TEXT_TERTIARY,
        "нет заданий": Theme.DANGER,
    }


class TrainingEffectPage(QWidget):
    """Сравнение обычных тестов до и после тренировок."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report: TrainingReport | None = None
        self._loading = True
        self._build_ui()
        self._load_classes()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Эффект тренировок",
            "Как короткие тренировки из кабинета отражаются на обычных "
            "тестах: те же номера заданий до и после.",
            "fa5s.dumbbell",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_practices, self.chip_practices_val = summary_chip("Тренировок", "0")
        self.chip_students, self.chip_students_val = summary_chip("Учеников", "0")
        self.chip_delta, self.chip_delta_val = summary_chip(
            "Средний Δ", "—", Theme.SUCCESS
        )
        self.chip_skills, self.chip_skills_val = summary_chip(
            "Навыки Δ", "—", Theme.SUCCESS
        )
        self.chip_data, self.chip_data_val = summary_chip("С данными", "0")
        for chip in (
            self.chip_practices,
            self.chip_students,
            self.chip_delta,
            self.chip_skills,
            self.chip_data,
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
        self.class_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)

        filters.addWidget(filter_label("Период:"))
        # По умолчанию — период из админ-настроек; учитель может выбрать
        # свой, не меняя настройки школы.
        self.period = PeriodSelector(
            allow_custom=True, default_range=scope.admin_period()
        )
        self.period.changed.connect(self.refresh)
        filters.addWidget(self.period)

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

        self.conclusions_card = Card(margins=(16, 10, 16, 10), spacing=5)
        self.conclusions_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Что показали тренировки</span>"
            )
        )
        self.conclusions_label = QLabel("")
        self.conclusions_label.setWordWrap(True)
        self.conclusions_label.setTextFormat(Qt.RichText)
        self.conclusions_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        self.conclusions_card.body.addWidget(self.conclusions_label)
        layout.addWidget(self.conclusions_card)

        splitter = QSplitter(Qt.Vertical)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background-color: {Theme.BG_BASE}; height: 6px; }}"
        )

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
            [
                "ФИО",
                "Тренировок",
                "Задания",
                "До",
                "После",
                "Δ",
                "Навыки Δ",
                "Статус",
            ]
        )
        students_layout.addWidget(self.students_table, 1)
        splitter.addWidget(students_card)

        tasks_card = QWidget()
        tasks_layout = QVBoxLayout(tasks_card)
        tasks_layout.setContentsMargins(0, 0, 0, 0)
        tasks_layout.setSpacing(4)
        self.tasks_caption = QLabel("Задания, которые тренировали")
        self.tasks_caption.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        tasks_layout.addWidget(self.tasks_caption)
        self.tasks_table = stats_table(["Задание", "До", "После", "Δ"])
        tasks_layout.addWidget(self.tasks_table, 1)
        splitter.addWidget(tasks_card)

        skills_card = QWidget()
        skills_layout = QVBoxLayout(skills_card)
        skills_layout.setContentsMargins(0, 0, 0, 0)
        skills_layout.setSpacing(4)
        self.skills_caption = QLabel("Микронавыки, которые тренировали")
        self.skills_caption.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        skills_layout.addWidget(self.skills_caption)
        self.skills_table = stats_table(
            ["Навык", "Задание", "До", "После", "Δ", "Учеников"]
        )
        skills_layout.addWidget(self.skills_table, 1)
        splitter.addWidget(skills_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 2)
        layout.addWidget(splitter, 1)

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

    # ------------------------------------------------------------- данные
    def refresh(self) -> None:
        if self._loading:
            return
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._report = None
            self._render()
            return
        start, end = self.period.period()
        if start > end:
            start, end = end, start
        window_days = int(self.window_combo.currentData() or 30)
        self._report = load_training_report(
            db_path(),
            klass,
            start,
            end,
            window_days=window_days,
            academic_year=scope.current_academic_year() or None,
        )
        self._render()

    # ---------------------------------------------------------- отрисовка
    def _render(self) -> None:
        report = self._report
        if report is None:
            self.chip_practices_val.setText("0")
            self.chip_students_val.setText("0")
            self.chip_delta_val.setText("—")
            self.chip_skills_val.setText("—")
            self.chip_data_val.setText("0")
            self.status.setText("Класс не выбран.")
            self.conclusions_label.setText("Выберите класс, чтобы увидеть эффект.")
            self.students_table.setRowCount(0)
            self.tasks_table.setRowCount(0)
            self.skills_table.setRowCount(0)
            return

        self.chip_practices_val.setText(str(report.practices_total))
        self.chip_students_val.setText(str(report.students_with_practice))
        average = report.average_delta
        self.chip_delta_val.setText(
            f"{delta_text(average)} п.п." if average is not None else "—"
        )
        skill_average = report.average_skill_delta
        self.chip_skills_val.setText(
            f"{delta_text(skill_average)} п.п."
            if skill_average is not None
            else "—"
        )
        self.chip_data_val.setText(str(report.students_with_data))
        self.status.setText(
            f"{format_day(report.date_from)}–{format_day(report.date_to)} · "
            f"тренировок: {report.practices_total} · "
            f"окно {report.window_days} дн."
        )
        self._render_conclusions(report)
        self._render_students(report)
        self._render_tasks(report)
        self._render_skills(report)

    def _render_conclusions(self, report: TrainingReport) -> None:
        if not report.conclusions:
            self.conclusions_label.setText("")
            return
        items = "".join(
            f"<p style='margin:0 0 3px 0;'>• {line}</p>"
            for line in report.conclusions
        )
        self.conclusions_label.setText(items)

    def _render_students(self, report: TrainingReport) -> None:
        rows = report.students
        self.students_table.setRowCount(len(rows))
        status_colors = _status_colors()
        for index, row in enumerate(rows):
            values = (
                row.fio,
                str(row.practices),
                ", ".join(f"№{number}" for number in row.numbers) or "—",
                f"{row.before_percent}%" if row.before_attempts else "—",
                f"{row.after_percent}%" if row.after_attempts else "—",
                delta_text(row.delta),
                (
                    f"{delta_text(row.skill_delta)} п.п."
                    if row.skill_delta is not None
                    else "—"
                ),
                row.status,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if column == 5:
                    item.setForeground(QColor(delta_color(row.delta)))
                if column == 6:
                    item.setForeground(QColor(delta_color(row.skill_delta)))
                if column == 7:
                    item.setForeground(
                        QColor(status_colors.get(row.status, Theme.TEXT_SECONDARY))
                    )
                self.students_table.setItem(index, column, item)

        header = self.students_table.horizontalHeader()
        for column in range(self.students_table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.students_table.resizeColumnsToContents()
        for column in range(1, self.students_table.columnCount()):
            self.students_table.setColumnWidth(
                column, max(80, self.students_table.columnWidth(column) + 14)
            )
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.students_caption.setText(
            f"Ученики — {len(rows)}"
        )

    def _render_tasks(self, report: TrainingReport) -> None:
        rows = report.tasks
        self.tasks_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                f"№{row.number}",
                f"{row.before_percent}%" if row.before_attempts else "—",
                f"{row.after_percent}%" if row.after_attempts else "—",
                delta_text(row.delta),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter)
                if column == 3:
                    item.setForeground(QColor(delta_color(row.delta)))
                self.tasks_table.setItem(index, column, item)
        header = self.tasks_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.tasks_caption.setText(
            f"Задания, которые тренировали — {len(rows)}"
        )

    def _render_skills(self, report: TrainingReport) -> None:
        rows = report.skills
        self.skills_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (
                row.skill_name,
                f"№{row.task_type}" if row.task_type else "—",
                f"{row.before_percent}%",
                f"{row.after_percent}%",
                f"{delta_text(row.delta)} п.п.",
                str(row.students),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if column == 4:
                    item.setForeground(QColor(delta_color(row.delta)))
                self.skills_table.setItem(index, column, item)
        header = self.skills_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, self.skills_table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.skills_caption.setText(
            f"Микронавыки, которые тренировали — {len(rows)}"
        )

    # ------------------------------------------------------------ действия
    def _export_csv(self) -> None:
        report = self._report
        if report is None or not report.students:
            QMessageBox.information(self, "Экспорт", "Нет данных для экспорта.")
            return
        default = (
            f"training_{report.klass}_{report.date_from.isoformat()}"
            f"_{report.date_to.isoformat()}.csv"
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
                        f"Эффект тренировок: {report.klass}",
                        f"{format_day(report.date_from)}–"
                        f"{format_day(report.date_to)}",
                        f"окно {report.window_days} дн.",
                    ]
                )
                writer.writerow([])
                writer.writerow(
                    [
                        "ФИО",
                        "Тренировок",
                        "Задания",
                        "До",
                        "После",
                        "Δ",
                        "Навыки Δ",
                        "Статус",
                    ]
                )
                for row in report.students:
                    writer.writerow(
                        [
                            row.fio,
                            row.practices,
                            ", ".join(str(number) for number in row.numbers),
                            row.before_percent if row.before_attempts else "",
                            row.after_percent if row.after_attempts else "",
                            delta_text(row.delta),
                            delta_text(row.skill_delta),
                            row.status,
                        ]
                    )
                writer.writerow([])
                writer.writerow(["Задание", "До", "После", "Δ"])
                for row in report.tasks:
                    writer.writerow(
                        [
                            row.number,
                            row.before_percent if row.before_attempts else "",
                            row.after_percent if row.after_attempts else "",
                            delta_text(row.delta),
                        ]
                    )
                writer.writerow([])
                writer.writerow(
                    ["Микронавык", "Задание", "До", "После", "Δ", "Учеников"]
                )
                for row in report.skills:
                    writer.writerow(
                        [
                            row.skill_name,
                            row.task_type,
                            row.before_percent,
                            row.after_percent,
                            delta_text(row.delta),
                            row.students,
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


__all__ = ["TrainingEffectPage"]
