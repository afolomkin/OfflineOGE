"""Qt-страница «Индивидуальный анализ» (статистика ученика).

Повторяет Tk-панель ``app/stats/student_summary.py`` в объёме MVP:
каскад фильтров класс → фамилия → имя → отчество, два сравниваемых
периода, таблица записей и гистограмма «верно/ошибка» по заданиям.
CSV-экспорт — позже.
"""

from __future__ import annotations

import datetime

import numpy as np

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.subject_profile import current_profile
from app.stats import scope
from app.stats.data.student_summary import (
    StudentSummaryData,
    load_student_summary,
)
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    make_figure,
    stats_table,
)
from app.ui_qt.theme import Theme

DANGER_SOFT = "#FEF2F2"

def _table_headers(num_tasks: int) -> list[str]:
    return (
        ["№", "Вариант", "ФИО", "Дата", "Класс", "Оценка"]
        + [f"Зад.{index}" for index in range(1, num_tasks + 1)]
        + ["Сумма", "Теория"]
    )


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


class StudentSummaryPage(QWidget):
    """Повторяет Tk-панель `StudentSummaryPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._students: list[dict] = []
        self._data = StudentSummaryData()
        self._num_tasks = current_profile().task_count
        self._build_ui()
        self._load_students()
        self._apply_periods()
        QTimer.singleShot(0, self.refresh)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Статистика ученика",
                "Сравнение двух периодов и результаты по заданиям",
                "fa5s.user",
            )
        )

        # Строка 1: класс → фамилия → имя → отчество
        filter_card, row1 = build_filter_card()
        row1.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(100)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self._on_class_changed)
        row1.addWidget(self.class_combo)

        row1.addSpacing(8)
        row1.addWidget(filter_label("Фамилия:"))
        self.surname_combo = QComboBox()
        self.surname_combo.setMinimumWidth(130)
        self.surname_combo.setFixedHeight(34)
        self.surname_combo.setStyleSheet(combo_style())
        self.surname_combo.currentIndexChanged.connect(self._on_surname_changed)
        row1.addWidget(self.surname_combo)

        row1.addSpacing(8)
        row1.addWidget(filter_label("Имя:"))
        self.name_combo = QComboBox()
        self.name_combo.setMinimumWidth(110)
        self.name_combo.setFixedHeight(34)
        self.name_combo.setStyleSheet(combo_style())
        self.name_combo.currentIndexChanged.connect(self.refresh)
        row1.addWidget(self.name_combo)

        row1.addSpacing(8)
        row1.addWidget(filter_label("Отчество:"))
        self.patronymic_combo = QComboBox()
        self.patronymic_combo.setMinimumWidth(130)
        self.patronymic_combo.setFixedHeight(34)
        self.patronymic_combo.setStyleSheet(combo_style())
        self.patronymic_combo.currentIndexChanged.connect(self.refresh)
        row1.addWidget(self.patronymic_combo)
        outer.addWidget(filter_card)

        # Строка 2: периоды + счётчики
        period_card, row2 = build_filter_card()
        row2.addWidget(filter_label("Период 1:"))
        self.start1 = QDateEdit()
        self.end1 = QDateEdit()
        self.start2 = QDateEdit()
        self.end2 = QDateEdit()
        for date_edit in (self.start1, self.end1, self.start2, self.end2):
            date_edit.setCalendarPopup(True)
            date_edit.setDisplayFormat("yyyy-MM-dd")
            date_edit.setFixedHeight(34)
            date_edit.setStyleSheet(combo_style())
        row2.addWidget(filter_label("с:"))
        row2.addWidget(self.start1)
        row2.addWidget(filter_label("по:"))
        row2.addWidget(self.end1)

        row2.addSpacing(12)
        row2.addWidget(filter_label("Период 2:"))
        row2.addWidget(filter_label("с:"))
        row2.addWidget(self.start2)
        row2.addWidget(filter_label("по:"))
        row2.addWidget(self.end2)

        refresh_btn = QPushButton("Обновить")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setFixedHeight(34)
        refresh_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(refresh_btn, "fa5s.sync-alt", "white", 14)
        refresh_btn.clicked.connect(self.refresh)
        row2.addWidget(refresh_btn)

        clear_btn = QPushButton("Очистить фильтры")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        clear_btn.clicked.connect(self._clear_filters)
        row2.addWidget(clear_btn)

        csv_btn = QPushButton("Экспорт в CSV")
        csv_btn.setCursor(Qt.PointingHandCursor)
        csv_btn.setFixedHeight(34)
        csv_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        set_icon(csv_btn, "fa5s.file-csv", "white", 14)
        csv_btn.clicked.connect(self._export_csv)
        row2.addWidget(csv_btn)

        self.count1 = QLabel("П1: 0")
        self.count2 = QLabel("П2: 0")
        for label in (self.count1, self.count2):
            label.setStyleSheet(
                f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            row2.addWidget(label)
        row2.addStretch()
        outer.addWidget(period_card)

        splitter = QSplitter(Qt.Vertical)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet("QSplitter::handle { background: transparent; }")

        table_card = QFrame()
        apply_card(table_card, 12)
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(8, 8, 8, 8)
        self.table = stats_table(_table_headers(self._num_tasks))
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
        splitter.setStretchFactor(1, 2)
        outer.addWidget(splitter, 1)

    def _apply_table_layout(self) -> None:
        table = self.table
        table.setColumnCount(6 + self._num_tasks + 2)
        table.setHorizontalHeaderLabels(_table_headers(self._num_tasks))
        table.setColumnWidth(0, 40)
        table.setColumnWidth(1, 70)
        table.setColumnWidth(2, 210)
        table.setColumnWidth(3, 90)
        table.setColumnWidth(4, 60)
        table.setColumnWidth(5, 64)
        for column in range(6, 6 + self._num_tasks):
            table.setColumnWidth(column, 70)
        table.setColumnWidth(6 + self._num_tasks, 60)
        table.setColumnWidth(6 + self._num_tasks + 1, 64)

    # -------------------------------------------------------------- filters
    def _load_students(self) -> None:
        try:
            self._students = read_students_from_db(
                db_path(), academic_year=_state.current_academic_year or None
            )
        except Exception:
            self._students = []

        classes = sorted(
            {
                str(student.get("klass", "") or "").strip()
                for student in self._students
                if str(student.get("klass", "") or "").strip()
            }
        )
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(classes if classes else ["Нет данных"])
        selected = scope.pick_default_class(classes if classes else ["Нет данных"])
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.class_combo.blockSignals(False)
        self._fill_surnames()

    def _fill_surnames(self) -> None:
        klass = self.class_combo.currentText().strip()
        exam_by_surname: dict[str, bool] = {}
        for student in self._students:
            if str(student.get("klass", "") or "").strip() != klass:
                continue
            surname = str(student.get("lname", "") or "").strip()
            if not surname:
                continue
            exam_by_surname[surname] = exam_by_surname.get(surname, False) or int(
                student.get("is_exam", 0) or 0
            ) == 1
        surnames = [
            f"{surname} *" if is_exam else surname
            for surname, is_exam in sorted(exam_by_surname.items())
        ]
        self.surname_combo.blockSignals(True)
        self.surname_combo.clear()
        self.surname_combo.addItems(surnames if surnames else [""])
        self.surname_combo.setCurrentIndex(-1)
        self.surname_combo.blockSignals(False)
        self._fill_names()

    def _fill_names(self) -> None:
        klass = self.class_combo.currentText().strip()
        surname = self.surname_combo.currentText().rstrip(" *").strip()
        matching = [
            student
            for student in self._students
            if str(student.get("klass", "") or "").strip() == klass
            and str(student.get("lname", "") or "").strip() == surname
        ]
        names = sorted(
            {
                str(student.get("fname", "") or "").strip()
                for student in matching
                if str(student.get("fname", "") or "").strip()
            }
        )
        patronymics = sorted(
            {
                str(student.get("och", "") or "").strip()
                for student in matching
                if str(student.get("och", "") or "").strip()
            }
        )
        self.name_combo.blockSignals(True)
        self.name_combo.clear()
        self.name_combo.addItems(names if names else [""])
        self.name_combo.setCurrentIndex(-1)
        self.name_combo.blockSignals(False)
        self.patronymic_combo.blockSignals(True)
        self.patronymic_combo.clear()
        self.patronymic_combo.addItems(patronymics if patronymics else [""])
        self.patronymic_combo.setCurrentIndex(-1)
        self.patronymic_combo.blockSignals(False)

    def _on_class_changed(self) -> None:
        self._fill_surnames()
        self.refresh()

    def _clear_filters(self) -> None:
        """Сбросить каскад фильтров (как в legacy-панели)."""
        self.surname_combo.blockSignals(True)
        self.surname_combo.setCurrentIndex(-1)
        self.surname_combo.blockSignals(False)
        self.name_combo.blockSignals(True)
        self.name_combo.setCurrentIndex(-1)
        self.name_combo.blockSignals(False)
        self.patronymic_combo.blockSignals(True)
        self.patronymic_combo.setCurrentIndex(-1)
        self.patronymic_combo.blockSignals(False)
        self.refresh()

    def _export_csv(self) -> None:
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        if not self._data.combined:
            QMessageBox.warning(self, "Внимание", "Сначала загрузите данные")
            return
        import csv

        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить CSV", "student_statistica.csv", "CSV files (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(_table_headers(self._num_tasks))
                for index, record in enumerate(self._data.combined, 1):
                    cells = [
                        index,
                        record.test_id,
                        record.fio,
                        record.record_date.strftime("%Y-%m-%d"),
                        record.klass,
                        record.grade,
                    ]
                    for task_index in range(self._num_tasks):
                        time_part = record.times[task_index]
                        cells.append(
                            f"{record.scores[task_index]} ({time_part})"
                            if time_part
                            else str(record.scores[task_index])
                        )
                    cells.extend([record.total, record.theory_total])
                    writer.writerow(cells)
            QMessageBox.information(self, "Успех", f"Данные экспортированы в:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка экспорта:\n{exc}")

    def _on_surname_changed(self) -> None:
        self._fill_names()
        self.refresh()

    def _apply_periods(self) -> None:
        (start1, end1), (start2, end2) = scope.split_admin_period()
        for date_edit, value in (
            (self.start1, start1),
            (self.end1, end1),
            (self.start2, start2),
            (self.end2, end2),
        ):
            date_edit.setDate(QDate(value.year, value.month, value.day))

    # --------------------------------------------------------------- render
    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        if klass == "Нет данных":
            klass = ""
        fio_filter = " ".join(
            part
            for part in (
                self.surname_combo.currentText().rstrip(" *").strip(),
                self.name_combo.currentText().strip(),
                self.patronymic_combo.currentText().strip(),
            )
            if part
        )

        try:
            self._data = load_student_summary(
                db_path(),
                klass or None,
                fio_filter or None,
                (
                    _qdate_to_date(self.start1.date()),
                    _qdate_to_date(self.end1.date()),
                ),
                (
                    _qdate_to_date(self.start2.date()),
                    _qdate_to_date(self.end2.date()),
                ),
            )
        except Exception as exc:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return

        self.count1.setText(f"П1: {len(self._data.period1)}")
        self.count2.setText(f"П2: {len(self._data.period2)}")
        self._num_tasks = max(
            (len(record.scores) for record in self._data.combined),
            default=current_profile().task_count,
        )
        self._apply_table_layout()
        self._fill_table()
        self._draw_histogram()

    def _fill_table(self) -> None:
        table = self.table
        records = self._data.combined
        table.setRowCount(len(records))

        # Заголовки заданий получают «*», если по заданию есть ошибки.
        headers = _table_headers(self._num_tasks)
        has_errors = [False] * self._num_tasks
        for record in records:
            for index in range(self._num_tasks):
                if index < len(record.scores) and record.scores[index] == 0:
                    has_errors[index] = True
        for index in range(self._num_tasks):
            title = headers[6 + index]
            table.setHorizontalHeaderItem(
                6 + index, QTableWidgetItem(f"{title}*" if has_errors[index] else title)
            )

        for row_index, record in enumerate(records):
            cells = [
                str(row_index + 1),
                str(record.test_id),
                record.fio,
                record.record_date.strftime("%Y-%m-%d"),
                record.klass,
                str(record.grade),
            ]
            for index in range(self._num_tasks):
                time_part = record.times[index]
                cells.append(
                    f"{record.scores[index]} ({time_part})" if time_part else
                    str(record.scores[index])
                )
            cells.append(str(record.total))
            cells.append(str(record.theory_total))

            background = QColor(DANGER_SOFT) if record.has_zero else None
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if background is not None:
                    item.setBackground(QBrush(background))
                if column == 2:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                table.setItem(row_index, column, item)
        table.resizeRowsToContents()

    def _draw_histogram(self) -> None:
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not self._data.period1 and not self._data.period2:
            self.chart_layout.addWidget(
                empty_state("Нет данных для отображения графика")
            )
            self.chart_layout.addStretch()
            return

        correct1, incorrect1 = self._data.correct_incorrect(self._data.period1)
        correct2, incorrect2 = self._data.correct_incorrect(self._data.period2)

        num_tasks = max(len(correct1), len(correct2))
        correct1 += [0] * (num_tasks - len(correct1))
        incorrect1 += [0] * (num_tasks - len(incorrect1))
        correct2 += [0] * (num_tasks - len(correct2))
        incorrect2 += [0] * (num_tasks - len(incorrect2))

        fig, canvas = make_figure()
        fig.set_size_inches(12, 3.8)
        ax = fig.add_subplot(111)

        task_numbers = np.arange(1, num_tasks + 1)
        bar_width = 0.35
        color_incorrect = Theme.BORDER

        ax.bar(
            task_numbers - bar_width / 2,
            correct1,
            bar_width,
            color=Theme.PRIMARY,
            label="П1: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers - bar_width / 2,
            incorrect1,
            bar_width,
            bottom=correct1,
            color=color_incorrect,
            label="П1: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers + bar_width / 2,
            correct2,
            bar_width,
            color=Theme.INFO,
            label="П2: Верно",
            edgecolor="white",
            linewidth=0.5,
        )
        ax.bar(
            task_numbers + bar_width / 2,
            incorrect2,
            bar_width,
            bottom=correct2,
            color=color_incorrect,
            label="П2: Ошибка",
            edgecolor="white",
            linewidth=0.5,
        )

        for index in range(num_tasks):
            total1 = correct1[index] + incorrect1[index]
            total2 = correct2[index] + incorrect2[index]
            if total1 > 0:
                ax.text(
                    task_numbers[index] - bar_width / 2,
                    total1 + 0.1,
                    str(total1),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=Theme.TEXT_MUTED,
                )
            if total2 > 0:
                ax.text(
                    task_numbers[index] + bar_width / 2,
                    total2 + 0.1,
                    str(total2),
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=Theme.TEXT_MUTED,
                )

        ax.set_xticks(task_numbers)
        ax.set_xticklabels([f"№{i}" for i in task_numbers], fontsize=9)
        ax.set_ylabel("Попытки", fontsize=10, fontweight="bold")
        ax.yaxis.grid(True, linestyle="--", alpha=0.7, color=Theme.BORDER)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.legend(loc="upper right", fontsize=8, frameon=False)
        fig.tight_layout()

        canvas.setFixedHeight(300)
        self.chart_layout.addWidget(canvas)
        self.chart_layout.addStretch()


__all__ = ["StudentSummaryPage"]
