"""Qt-страница «Статистика класса».

Повторяет Tk-панель ``app/stats/class_summary.py`` в объёме MVP:
таблица результатов по заданиям, график «Сумма баллов по заданиям»,
журнал класса. Экспорт CSV/PDF и подбор варианта — позже.
"""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.stats import scope
from app.stats.data.class_summary import (
    ClassSummaryRecord,
    JournalData,
    load_class_summary,
    load_journal,
)
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_filter_card,
    open_file,
    build_header,
    checkbox_style,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
    stats_table,
)
from app.ui_qt.theme import Theme

DANGER_SOFT = "#FEF2F2"

def _table_headers(num_tasks: int) -> list[str]:
    return (
        ["№", "Вариант", "ФИО", "Оценка", "Дата"]
        + [f"Зад.{index}" for index in range(1, num_tasks + 1)]
        + ["Сумма", "Теория"]
    )


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


class ClassSummaryPage(QWidget):
    """Повторяет Tk-панель `ClassSummaryPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._records: list[ClassSummaryRecord] = []
        self._num_tasks = current_profile().task_count
        self._build_ui()
        self._load_classes()
        self._apply_period()
        QTimer.singleShot(0, self.refresh)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Статистика класса",
                "Оценки, результаты по заданиям и журнал класса",
                "fa5s.chart-bar",
            )
        )

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(120)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)

        filters.addSpacing(8)
        filters.addWidget(filter_label("Период с:"))
        self.start_edit = QDateEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_edit.setFixedHeight(34)
        self.start_edit.setStyleSheet(combo_style())
        filters.addWidget(self.start_edit)

        filters.addWidget(filter_label("по:"))
        self.end_edit = QDateEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_edit.setFixedHeight(34)
        self.end_edit.setStyleSheet(combo_style())
        filters.addWidget(self.end_edit)

        self.only_exam_check = QCheckBox("Только сдающие (*)")
        self.only_exam_check.setStyleSheet(checkbox_style())
        self.only_exam_check.toggled.connect(self.refresh)
        filters.addWidget(self.only_exam_check)

        self.count_label = QLabel("Учеников: 0")
        self.count_label.setStyleSheet(
            f"font-size: 12px; font-weight: bold;"
            f"color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        filters.addWidget(self.count_label)

        filters.addStretch()

        refresh_btn = QPushButton("Обновить")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setFixedHeight(34)
        refresh_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        set_icon(refresh_btn, "fa5s.sync-alt", Theme.TEXT_SECONDARY, 14)
        refresh_btn.clicked.connect(self.refresh)
        filters.addWidget(refresh_btn)

        journal_btn = QPushButton("Открыть журнал")
        journal_btn.setCursor(Qt.PointingHandCursor)
        journal_btn.setFixedHeight(34)
        journal_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(journal_btn, "fa5s.table", "white", 14)
        journal_btn.clicked.connect(self._open_journal)
        filters.addWidget(journal_btn)

        csv_btn = QPushButton("CSV")
        csv_btn.setCursor(Qt.PointingHandCursor)
        csv_btn.setFixedHeight(34)
        csv_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        csv_btn.clicked.connect(self._export_csv)
        filters.addWidget(csv_btn)

        variant_btn = QPushButton("Вариант по проблемам")
        variant_btn.setCursor(Qt.PointingHandCursor)
        variant_btn.setFixedHeight(34)
        variant_btn.setStyleSheet(btn_style(Theme.WARNING, "#DD6B20"))
        set_icon(variant_btn, "fa5s.file-pdf", "white", 14)
        variant_btn.clicked.connect(self._generate_problem_variant)
        filters.addWidget(variant_btn)

        batch_btn = QPushButton("Подбор варианта")
        batch_btn.setCursor(Qt.PointingHandCursor)
        batch_btn.setFixedHeight(34)
        batch_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        set_icon(batch_btn, "fa5s.layer-group", Theme.TEXT_SECONDARY, 14)
        batch_btn.clicked.connect(self._open_batch_dialog)
        filters.addWidget(batch_btn)

        outer.addWidget(filter_card)

        splitter = QSplitter(Qt.Vertical)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet(
            "QSplitter::handle { background: transparent; }"
        )

        table_card = QFrame()
        apply_card(table_card, 12)
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(8, 8, 8, 8)
        self.table = stats_table(_table_headers(self._num_tasks))
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.doubleClicked.connect(self._on_row_double_click)
        self._apply_table_layout()
        table_layout.addWidget(self.table)
        splitter.addWidget(table_card)

        chart_card = QFrame()
        apply_card(chart_card, 12)
        chart_outer = QVBoxLayout(chart_card)
        chart_outer.setContentsMargins(10, 10, 10, 10)
        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(0)
        chart_outer.addWidget(self.chart_holder)
        splitter.addWidget(chart_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        outer.addWidget(splitter, 1)

    # -------------------------------------------------------------- filters
    def _load_classes(self) -> None:
        from app.ui_qt.stats.class_dynamics import load_class_list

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

    def _apply_period(self) -> None:
        start, end = scope.admin_period()
        self.start_edit.setDate(QDate(start.year, start.month, start.day))
        self.end_edit.setDate(QDate(end.year, end.month, end.day))

    # --------------------------------------------------------------- render
    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._set_empty("Класс не выбран — данных для отображения нет")
            return

        start = _qdate_to_date(self.start_edit.date())
        end = _qdate_to_date(self.end_edit.date())
        if start > end:
            self._set_empty("Начало периода позже конца — проверьте даты")
            return

        try:
            self._records = load_class_summary(
                db_path(),
                klass,
                start,
                end,
                only_exam=self.only_exam_check.isChecked(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return

        only_exam = self.only_exam_check.isChecked()
        prefix = "Сдают ОГЭ" if only_exam else "Учеников"
        self.count_label.setText(f"{prefix}: {len(self._records)}")

        if self._records:
            self._num_tasks = len(self._records[0].scores)
        else:
            self._num_tasks = current_profile().task_count
        self._apply_table_layout()
        self._fill_table()
        self._draw_chart()

    def _set_empty(self, text: str) -> None:
        self._records = []
        self.table.setRowCount(0)
        self._clear_chart()
        self.chart_layout.addWidget(empty_state(text))
        self.chart_layout.addStretch()
        self.count_label.setText("Учеников: 0")

    def _clear_chart(self) -> None:
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    # ---------------------------------------------------------------- table
    def _apply_table_layout(self) -> None:
        table = self.table
        table.setColumnCount(5 + self._num_tasks + 2)
        table.setHorizontalHeaderLabels(_table_headers(self._num_tasks))
        table.setColumnWidth(0, 40)   # №
        table.setColumnWidth(1, 70)   # Вариант
        table.setColumnWidth(2, 230)  # ФИО
        table.setColumnWidth(3, 64)   # Оценка
        table.setColumnWidth(4, 90)   # Дата
        for column in range(5, 5 + self._num_tasks):
            table.setColumnWidth(column, 48)
        table.setColumnWidth(5 + self._num_tasks, 60)      # Сумма
        table.setColumnWidth(5 + self._num_tasks + 1, 64)  # Теория

    def _fill_table(self) -> None:
        table = self.table
        table.setRowCount(len(self._records))
        for row_index, record in enumerate(self._records):
            values = (
                str(row_index + 1),
                str(record.test_id),
                f"{record.fio} *".strip() if record.is_exam else record.fio,
                str(record.grade),
                record.record_date.strftime("%Y-%m-%d"),
                *record.scores,
                str(record.total),
                str(record.theory_total),
            )
            row_background = QColor(DANGER_SOFT) if record.has_zero else None
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if row_background is not None:
                    item.setBackground(row_background)
                if column in (2,):
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                table.setItem(row_index, column, item)
        table.resizeRowsToContents()

    def _on_row_double_click(self, index) -> None:
        row = index.row() if hasattr(index, "row") else int(index)
        if not 0 <= row < len(self._records):
            return
        record = self._records[row]

        from app.ui_qt.testing.draft_review import DraftReviewWindow

        test_info = {
            "test_id": record.test_id,
            "student_id": record.student_id,
            "variant_num": str(record.test_id),
            "student_name": record.fio,
            "klass": record.klass,
            "test_date": record.record_date.strftime("%Y-%m-%d"),
            "total_score": record.total,
            "grade": record.grade,
            "tasks": record.tasks,
        }
        window = DraftReviewWindow(self.window(), test_info=test_info)
        window.show()

    # ---------------------------------------------------------------- chart
    def _draw_chart(self) -> None:
        self._clear_chart()
        if not self._records:
            self.chart_layout.addWidget(empty_state("Нет данных за выбранный период"))
            self.chart_layout.addStretch()
            return

        sums = [0] * self._num_tasks
        for record in self._records:
            for index in range(self._num_tasks):
                try:
                    sums[index] += int(record.scores[index])
                except (IndexError, ValueError):
                    pass

        fig, canvas = make_figure()
        fig.set_size_inches(12, 2.8)
        ax = fig.add_subplot(111)
        bars = ax.bar(
            range(1, self._num_tasks + 1), sums, color=Theme.PRIMARY, alpha=0.9
        )
        ax.set_xticks(range(1, self._num_tasks + 1))
        ax.set_title("Сумма баллов по заданиям", fontsize=11, color=Theme.TEXT_PRIMARY)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.grid(True, axis="y", color=Theme.BORDER, linestyle="--", alpha=0.8)
        ax.set_axisbelow(True)
        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                str(int(bar.get_height())),
                ha="center",
                va="bottom",
                fontsize=8,
            )
        fig.tight_layout()

        card = QFrame()
        card.setStyleSheet("background: transparent;")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.addWidget(canvas)
        canvas.setFixedHeight(int(2.8 * 100) + 10)
        self.chart_layout.addWidget(card)
        self.chart_layout.addStretch()

    # -------------------------------------------------------------- exports
    def _export_csv(self) -> None:
        if not self._records:
            QMessageBox.warning(self, "Внимание", "Сначала загрузите данные")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить CSV", "statistica_classa.csv", "CSV files (*.csv)"
        )
        if not path:
            return
        import csv

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(_table_headers(self._num_tasks))
                for index, record in enumerate(self._records, 1):
                    writer.writerow(
                        [
                            index,
                            record.test_id,
                            f"{record.fio} *".strip() if record.is_exam else record.fio,
                            record.grade,
                            record.record_date.strftime("%Y-%m-%d"),
                            *record.scores,
                            record.total,
                            record.theory_total,
                        ]
                    )
            QMessageBox.information(self, "OK", f"Сохранено в CSV:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка сохранения CSV:\n{exc}")

    def _generate_problem_variant(self) -> None:
        """PDF «вариант для работы над ошибками» по слабым заданиям."""
        if not self._records:
            QMessageBox.warning(self, "Внимание", "Сначала загрузите данные")
            return

        import os
        import random
        import subprocess

        from app import _state
        from app.stats.data.pdf_reports import generate_problem_variant_pdf

        task_sums = [0] * self._num_tasks
        for record in self._records:
            for index in range(self._num_tasks):
                try:
                    task_sums[index] += int(record.scores[index])
                except (IndexError, ValueError):
                    pass
        average = sum(task_sums) / self._num_tasks if self._num_tasks else 0
        weak = [i for i, value in enumerate(task_sums) if value < average]
        if not weak:
            weak = sorted(
                range(self._num_tasks), key=lambda i: task_sums[i]
            )[:3]

        tasks_to_print: list[tuple[int, str]] = []
        storage = TaskStorage(_state.filepath)
        for task_index in weak:
            images = list(
                {
                    (record.tasks.get(str(task_index + 1)) or {}).get("image", "")
                    for record in self._records
                    if (record.tasks.get(str(task_index + 1)) or {}).get("image")
                }
            )
            random.shuffle(images)
            for image in images[:3]:
                full = storage.resolve_abs(f"{task_index + 1}/{image}")
                if full:
                    tasks_to_print.append((task_index + 1, full))

        if not tasks_to_print:
            QMessageBox.information(
                self, "Инфо", "Не удалось найти файлы изображений для выбранных заданий"
            )
            return

        try:
            pdf_path = generate_problem_variant_pdf(
                _state.filepath,
                self.class_combo.currentText().strip(),
                tasks_to_print,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка генерации PDF:\n{exc}")
            return

        open_file(pdf_path)

    def _open_batch_dialog(self) -> None:
        if not self._records:
            QMessageBox.warning(self, "Внимание", "Сначала загрузите данные")
            return
        dialog = BatchVariantDialog(self)
        dialog.exec()

    # -------------------------------------------------------------- journal
    def _open_journal(self) -> None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            QMessageBox.warning(self, "Внимание", "Выберите класс")
            return
        start = _qdate_to_date(self.start_edit.date())
        end = _qdate_to_date(self.end_edit.date())
        try:
            data = load_journal(db_path(), klass, start, end)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить журнал:\n{exc}")
            return
        if not data.rows or not any(
            any(grades for grades in row.grades.values()) for row in data.rows
        ):
            QMessageBox.information(
                self, "Информация", "Нет данных за выбранный период"
            )
            return
        dialog = JournalDialog(self.window(), klass, start, end, data)
        dialog.exec()


class JournalDialog(QDialog):
    """Журнал класса: оценки учеников по датам периода (без экспорта)."""

    def __init__(
        self,
        parent: QWidget | None,
        klass: str,
        start: datetime.date,
        end: datetime.date,
        data: JournalData,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(
            f"Журнал: {klass} ({start.strftime('%d.%m')} - {end.strftime('%d.%m')})"
        )
        self.resize(1100, 600)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        # День недели урока: как в legacy — 8-е классы чт, 9-е вт.
        lesson_day = None
        if "8" in klass:
            lesson_day = 4
        elif "9" in klass:
            lesson_day = 2

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.only_exam = QCheckBox("Только сдающие экзамен (*)")
        self.only_exam.setStyleSheet(checkbox_style())
        self.only_exam.toggled.connect(self._fill)
        toolbar.addWidget(self.only_exam)
        toolbar.addStretch()
        close_btn = QPushButton("Закрыть")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedHeight(32)
        close_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        close_btn.clicked.connect(self.accept)
        toolbar.addWidget(close_btn)
        layout.addLayout(toolbar)

        headers = ["ФИО"] + [
            f"{d.strftime('%d.%m')}{' *' if lesson_day is not None and d.weekday() == lesson_day else ''}"
            for d in data.dates
        ] + ["Ср."]
        self.table = stats_table(headers)
        self.table.setColumnWidth(0, 230)
        layout.addWidget(self.table, 1)

        self._data = data
        self._klass = klass
        self._start = start
        self._end = end

        excel_btn = QPushButton("Скачать Excel")
        excel_btn.setCursor(Qt.PointingHandCursor)
        excel_btn.setFixedHeight(32)
        excel_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        set_icon(excel_btn, "fa5s.file-excel", "white", 14)
        excel_btn.clicked.connect(self._export_excel)
        toolbar.insertWidget(toolbar.indexOf(close_btn), excel_btn)

        self._fill()

    def _fill(self) -> None:
        only_exam = self.only_exam.isChecked()
        rows = [row for row in self._data.rows if row.is_exam or not only_exam]
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            name = f"{row.fio} *".strip() if row.is_exam else row.fio
            total_sum = 0
            total_count = 0
            name_item = QTableWidgetItem(name)
            name_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(row_index, 0, name_item)
            for date_index, record_date in enumerate(self._data.dates, 1):
                grades = row.grades.get(record_date, [])
                text = ", ".join(str(g) for g in grades)
                self.table.setItem(row_index, date_index, QTableWidgetItem(text))
                for grade in grades:
                    try:
                        total_sum += int(grade)
                        total_count += 1
                    except (TypeError, ValueError):
                        pass
            average = f"{total_sum / total_count:.2f}" if total_count else "-"
            self.table.setItem(
                row_index, len(self._data.dates) + 1, QTableWidgetItem(average)
            )
        self.table.resizeRowsToContents()

    def _export_excel(self) -> None:
        import pandas as pd

        default_name = (
            f"{self._klass}_{self._start.strftime('%d.%m')}-"
            f"{self._end.strftime('%d.%m')}.xlsx"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить журнал", default_name, "Excel files (*.xlsx)"
        )
        if not path:
            return
        try:
            only_exam = self.only_exam.isChecked()
            rows = [row for row in self._data.rows if row.is_exam or not only_exam]
            excel_data = []
            date_headers = [d.strftime("%d.%m") for d in self._data.dates]
            for row in rows:
                display = f"{row.fio} *".strip() if row.is_exam else row.fio
                row_dict = {"ФИО": display}
                total_sum, total_count = 0, 0
                for record_date, header in zip(self._data.dates, date_headers):
                    grades = row.grades.get(record_date, [])
                    row_dict[header] = ", ".join(str(g) for g in grades)
                    for grade in grades:
                        try:
                            total_sum += int(grade)
                            total_count += 1
                        except (TypeError, ValueError):
                            pass
                row_dict["Ср. оценка"] = (
                    round(total_sum / total_count, 2) if total_count else "-"
                )
                excel_data.append(row_dict)

            frame = pd.DataFrame(excel_data)
            frame = frame[["ФИО"] + date_headers + ["Ср. оценка"]]
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                frame.to_excel(
                    writer, sheet_name=f"Журнал {self._klass}", index=False
                )
            QMessageBox.information(self, "Успех", f"Файл сохранен:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка Excel:\n{exc}")


class BatchVariantDialog(QDialog):
    """Диалог «Подбор варианта»: пакет вариантов по выбранным заданиям."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Подбор варианта")
        self.setFixedWidth(420)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("Пакетное формирование вариантов")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        layout.addWidget(title)

        grid = QVBoxLayout()
        grid.setSpacing(4)
        self.counts: list[QSpinBox] = []
        for task_num in current_profile().task_numbers():
            row = QHBoxLayout()
            label = QLabel(f"Задание {task_num}")
            label.setFixedWidth(90)
            label.setStyleSheet(
                f"font-size: 13px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
            )
            spin = QSpinBox()
            spin.setRange(0, 20)
            spin.setValue(0)
            spin.setFixedHeight(30)
            self.counts.append(spin)
            row.addWidget(label)
            row.addWidget(spin)
            row.addStretch()
            grid.addLayout(row)
        layout.addLayout(grid)

        buttons = QHBoxLayout()
        all_btn = QPushButton("Заполнить всё (по 1)")
        all_btn.setCursor(Qt.PointingHandCursor)
        all_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        all_btn.clicked.connect(lambda: self._fill_all(1))
        clear_btn = QPushButton("Убрать всё")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setStyleSheet(btn_style(Theme.DANGER, "#BE123C"))
        clear_btn.clicked.connect(lambda: self._fill_all(0))
        buttons.addWidget(all_btn)
        buttons.addWidget(clear_btn)
        buttons.addStretch()
        layout.addLayout(buttons)

        count_row = QHBoxLayout()
        count_row.addWidget(filter_label("Количество вариантов:"))
        self.num_edit = QSpinBox()
        self.num_edit.setRange(1, 50)
        self.num_edit.setValue(1)
        self.num_edit.setFixedHeight(30)
        count_row.addWidget(self.num_edit)
        count_row.addStretch()
        layout.addLayout(count_row)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        layout.addWidget(self.status_label)

        actions = QHBoxLayout()
        actions.addStretch()
        generate_btn = QPushButton("Сформировать")
        generate_btn.setCursor(Qt.PointingHandCursor)
        generate_btn.setFixedHeight(36)
        generate_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        generate_btn.clicked.connect(self._generate)
        actions.addWidget(generate_btn)
        close_btn = QPushButton("Закрыть")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedHeight(36)
        close_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        close_btn.clicked.connect(self.reject)
        actions.addWidget(close_btn)
        layout.addLayout(actions)

    def _fill_all(self, value: int) -> None:
        for spin in self.counts:
            spin.setValue(value)

    def _generate(self) -> None:
        import os
        import subprocess

        from PySide6.QtWidgets import QApplication

        from app import _state
        from app.stats.data.pdf_reports import generate_batch_variants

        counts = [spin.value() for spin in self.counts]
        num_variants = self.num_edit.value()
        if sum(counts) == 0:
            QMessageBox.warning(self, "Внимание", "Выберите хотя бы одно задание")
            return

        self.progress.setVisible(True)
        self.progress.setRange(0, 100)

        def on_progress(done: float, text: str) -> None:
            self.progress.setValue(int(done * 100))
            self.status_label.setText(text)
            QApplication.processEvents()

        try:
            created = generate_batch_variants(
                _state.filepath, counts, num_variants, progress=on_progress
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка генерации:\n{exc}")
            self.progress.setVisible(False)
            return

        self.progress.setVisible(False)
        if not created:
            self.status_label.setText("Не найдено изображений!")
            return
        self.status_label.setText(f"Создано вариантов: {len(created)}")
        first = created[0] if created else ""
        if first:
            open_file(first)


__all__ = ["ClassSummaryPage"]
