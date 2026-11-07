"""Qt-страница «Протокол контрольной».

Один класс и одна дата: матрица «ученик × задание», итоговые баллы,
оценки и типичные ошибки. В отличие от «Статистики класса» здесь нет
периода — это срез конкретной работы, который можно распечатать или
сохранить в CSV.
"""

from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.exam_protocol import (
    ExamProtocol,
    available_dates,
    failed_names,
    load_protocol,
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
from app.ui_qt.theme import Theme


SOLVED_BG = QColor("#DCFCE7")
WRONG_BG = QColor("#FEE2E2")


def _format_day(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return value or "—"


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


class ExamProtocolPage(QWidget):
    """Протокол одной контрольной: класс + дата."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._protocol: ExamProtocol | None = None
        self._loading = False
        self._build_ui()
        self._load_classes()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Протокол контрольной",
            "Один класс и одна дата: результаты по каждому заданию, "
            "оценки и типичные ошибки.",
            "fa5s.clipboard-check",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_students, self.chip_students_val = summary_chip("Учеников", "0")
        self.chip_avg, self.chip_avg_val = summary_chip("Средний балл", "—")
        self.chip_grade, self.chip_grade_val = summary_chip(
            "Средняя оценка", "—", Theme.SUCCESS
        )
        self.chip_failed, self.chip_failed_val = summary_chip(
            "На «2»", "0", Theme.DANGER
        )
        for chip in (
            self.chip_students,
            self.chip_avg,
            self.chip_grade,
            self.chip_failed,
        ):
            chips.addWidget(chip)
        chips.addStretch()

        export_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        export_btn.clicked.connect(self._export_csv)
        chips.addWidget(export_btn)
        layout.addLayout(chips)

        filters_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(120)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self._on_class_changed)
        filters.addWidget(self.class_combo)

        filters.addWidget(filter_label("Дата:"))
        self.date_combo = QComboBox()
        self.date_combo.setMinimumWidth(150)
        self.date_combo.setFixedHeight(34)
        self.date_combo.setStyleSheet(combo_style())
        self.date_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.date_combo)

        self.status = _note("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.status, 1)
        layout.addWidget(filters_card)

        self.table = stats_table(["№", "ФИО", "Оценка", "Балл", "Время"])
        self.table.setMinimumHeight(220)
        layout.addWidget(self.table, 1)

        self.errors_card = Card(margins=(16, 12, 16, 12), spacing=6)
        self.errors_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Типичные ошибки</span>"
            )
        )
        self.errors_label = QLabel("")
        self.errors_label.setWordWrap(True)
        self.errors_label.setTextFormat(Qt.RichText)
        self.errors_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.errors_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        self.errors_card.body.addWidget(self.errors_label, 1)
        layout.addWidget(self.errors_card)

    def _load_classes(self) -> None:
        values = load_class_list()
        self._loading = True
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

    # ------------------------------------------------------------- данные
    def refresh(self) -> None:
        if self._loading:
            return
        klass = self.class_combo.currentText().strip()
        day = self.date_combo.currentText().strip()
        if not klass or klass == "Нет данных" or not day:
            self._protocol = None
            self.table.setRowCount(0)
            self._render_empty()
            return

        protocol = load_protocol(
            db_path(),
            klass,
            day,
            academic_year=scope.current_academic_year() or None,
        )
        self._protocol = protocol
        self._render(protocol)

    def _render_empty(self) -> None:
        self.chip_students_val.setText("0")
        self.chip_avg_val.setText("—")
        self.chip_grade_val.setText("—")
        self.chip_failed_val.setText("0")
        self.status.setText("Нет тестов за выбранную дату.")
        self.errors_label.setText("")
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["№", "ФИО", "Оценка", "Балл", "Время"])

    def _render(self, protocol: ExamProtocol) -> None:
        self.chip_students_val.setText(str(protocol.students))
        self.chip_avg_val.setText(
            f"{protocol.average_score:.1f}".replace(".", ",")
            if protocol.students
            else "—"
        )
        self.chip_grade_val.setText(
            f"{protocol.average_grade:.1f}".replace(".", ",")
            if protocol.students
            else "—"
        )
        self.chip_failed_val.setText(str(protocol.failed_students))
        self.status.setText(
            f"{_format_day(protocol.test_date)} · {protocol.students} учеников"
        )

        headers = ["№", "ФИО", "Оценка", "Балл", "Время"] + [
            str(stat.number) for stat in protocol.tasks
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(protocol.rows))

        for row_index, row in enumerate(protocol.rows):
            values = (
                str(row_index + 1),
                row.fio,
                str(row.grade or "—"),
                f"{row.total} / {row.task_total}",
                row.duration or "—",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 1
                    else Qt.AlignCenter
                )
                if column == 2 and row.grade and row.grade <= 2:
                    item.setForeground(QColor(Theme.DANGER))
                self.table.setItem(row_index, column, item)

            for task_index, solved in enumerate(row.scores, start=5):
                item = QTableWidgetItem("✓" if solved else "—")
                item.setTextAlignment(Qt.AlignCenter)
                item.setBackground(SOLVED_BG if solved else WRONG_BG)
                item.setForeground(
                    QColor(Theme.SUCCESS if solved else Theme.DANGER)
                )
                self.table.setItem(row_index, task_index, item)

        header = self.table.horizontalHeader()
        for column in range(len(headers)):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.table.setColumnWidth(0, 42)
        self.table.setColumnWidth(1, 260)
        self.table.setColumnWidth(2, 80)
        self.table.setColumnWidth(3, 80)
        self.table.setColumnWidth(4, 80)
        for column in range(5, len(headers)):
            self.table.setColumnWidth(column, 44)
        header.setSectionResizeMode(1, QHeaderView.Stretch)

        self._render_errors(protocol)

    def _render_errors(self, protocol: ExamProtocol) -> None:
        if not protocol.rows:
            self.errors_label.setText("Нет данных.")
            return
        parts: list[str] = []
        for stat in protocol.weakest_tasks[:4]:
            names = failed_names(protocol, stat.number)
            tail = (
                f"<span style='color:{Theme.TEXT_TERTIARY}'>"
                f"{', '.join(names)}</span>"
                if names
                else ""
            )
            parts.append(
                f"<p style='margin:0 0 4px 0;'>"
                f"<b>№{stat.number}</b> — не решили {stat.failed} из {stat.total} "
                f"({100 - stat.percent}%)<br>{tail}</p>"
            )
        self.errors_label.setText("".join(parts))

    # ------------------------------------------------------------ действия
    def _export_csv(self) -> None:
        protocol = self._protocol
        if protocol is None or not protocol.rows:
            QMessageBox.information(
                self, "Экспорт", "Нет данных. Выберите класс и дату с тестами."
            )
            return
        default = f"protocol_{protocol.klass}_{protocol.test_date}.csv".replace(
            " ", "_"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить протокол", default, "CSV (*.csv)"
        )
        if not path:
            return
        headers = ["№", "ФИО", "Оценка", "Балл", "Из"] + [
            f"Задание {stat.number}" for stat in protocol.tasks
        ]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow([f"Протокол контрольной: {protocol.klass}, {protocol.test_date}"])
                writer.writerow(headers)
                for index, row in enumerate(protocol.rows, start=1):
                    writer.writerow(
                        [
                            index,
                            row.fio,
                            row.grade,
                            row.total,
                            row.task_total,
                            *row.scores,
                        ]
                    )
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(self, "Экспорт", f"Протокол сохранён:\n{path}")


__all__ = ["ExamProtocolPage"]
