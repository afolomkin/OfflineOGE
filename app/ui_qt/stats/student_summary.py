"""Qt-страница «Индивидуальный анализ» (статистика ученика).

Повторяет Tk-панель ``app/stats/student_summary.py`` в объёме MVP:
каскад фильтров класс → фамилия → имя → отчество, два сравниваемых
периода, таблица записей и гистограмма «верно/ошибка» по заданиям.
CSV-экспорт — позже.
"""

from __future__ import annotations

import numpy as np

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSplitter,
    QTabWidget,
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
from app.ui_qt.common import apply_card
from app.ui_qt.design.charts import ChartCard, polish_axes
from app.ui_qt.design.widgets import page_background, make_button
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
from app.ui_qt.stats.heatmaps import heatmap_canvas
from app.ui_qt.stats.period import PeriodSelector
from app.ui_qt.theme import Theme

DANGER_SOFT = "#FEF2F2"
WARNING_SOFT = "#FFFBEB"


def _table_headers(num_tasks: int) -> list[str]:
    return (
        ["№", "Вариант", "ФИО", "Дата", "Класс", "Оценка"]
        + [f"Зад.{index}" for index in range(1, num_tasks + 1)]
        + ["Сумма", "Теория"]
    )


def _row_background(grade: int) -> QColor | None:
    """Подсветка только плохих оценок, а не любой ошибки в варианте."""
    if 1 <= grade <= 2:
        return QColor(DANGER_SOFT)
    if grade == 3:
        return QColor(WARNING_SOFT)
    return None


class StudentSummaryPage(QWidget):
    """Повторяет Tk-панель `StudentSummaryPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._students: list[dict] = []
        self._data = StudentSummaryData()
        self._num_tasks = current_profile().task_count
        self._build_ui()
        self._load_students()
        QTimer.singleShot(0, self.refresh)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        header = build_header(
            "Статистика ученика",
            "Сравнение двух периодов и результаты по заданиям",
            "fa5s.user",
        )
        csv_btn = make_button("Экспорт в CSV", "success", "fa5s.file-csv")
        csv_btn.clicked.connect(self._export_csv)
        clear_btn = make_button("Очистить фильтры", "secondary")
        clear_btn.clicked.connect(self._clear_filters)
        refresh_btn = make_button("Обновить", "primary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        for button in (csv_btn, clear_btn, refresh_btn):
            header.layout().addWidget(button)
        outer.addWidget(header)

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
        # По умолчанию — половины периода из админ-настроек, как и раньше;
        # каждый период можно сменить на странице.
        (start1, end1), (start2, end2) = scope.split_admin_period()
        row2.addWidget(filter_label("Период 1:"))
        self.period1 = PeriodSelector(
            allow_custom=True, default_range=(start1, end1)
        )
        self.period1.changed.connect(self.refresh)
        row2.addWidget(self.period1)

        row2.addSpacing(12)
        row2.addWidget(filter_label("Период 2:"))
        self.period2 = PeriodSelector(
            allow_custom=True, default_range=(start2, end2)
        )
        self.period2.changed.connect(self.refresh)
        row2.addWidget(self.period2)

        self.count1 = QLabel("П1: 0")
        self.count2 = QLabel("П2: 0")
        for label in (self.count1, self.count2):
            label.setFixedHeight(34)
            label.setAlignment(Qt.AlignVCenter)
            label.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_SECONDARY};"
                "background: transparent;"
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

        chart_card = ChartCard(
            "Анализ по заданиям", "fa5s.chart-bar", "Периоды 1 и 2"
        )
        self.chart_tabs = QTabWidget()
        self.chart_tabs.setDocumentMode(True)
        self.chart_tabs.setStyleSheet("QTabWidget { background: transparent; }")

        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(10, 8, 10, 8)
        self.chart_layout.setSpacing(0)

        heat_page, self.heatmap_layout = self._build_heatmap_page()
        self.chart_tabs.addTab(self.chart_holder, "Верно и ошибки")
        self.chart_tabs.addTab(heat_page, "Карта ошибок")
        chart_card.addWidget(self.chart_tabs)
        splitter.addWidget(chart_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        outer.addWidget(splitter, 1)

    def _build_heatmap_page(self) -> tuple[QWidget, QVBoxLayout]:
        """Вкладка с тепловой картой: высокая карта прокручивается."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page, layout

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
                self.period1.period(),
                self.period2.period(),
                academic_year=scope.current_academic_year() or None,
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
        self._draw_heatmap()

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

            background = _row_background(record.grade)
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
        fig.set_size_inches(12, 3.0)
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
        polish_axes(ax, grid_axis="y")
        ax.legend(loc="upper right", fontsize=8, frameon=False)
        fig.subplots_adjust(left=0.06, right=0.99, top=0.94, bottom=0.15)

        canvas.setFixedHeight(300)
        self.chart_layout.addWidget(canvas)
        self.chart_layout.addStretch()

    # ------------------------------------------------------------- heatmap
    def _draw_heatmap(self) -> None:
        """Карта ошибок: попытки одного ученика или дни всего класса."""
        self._clear_layout(self.heatmap_layout)
        records = sorted(
            self._data.combined,
            key=lambda record: (record.record_date, record.test_id),
        )
        num_tasks = max((len(record.scores) for record in records), default=0)
        if not records or num_tasks <= 0:
            self.heatmap_layout.addWidget(
                empty_state("Нет данных для тепловой карты")
            )
            self.heatmap_layout.addStretch()
            return

        def solved(record, index: int) -> int:
            return record.scores[index] if index < len(record.scores) else 0

        labels: list[str] = []
        if len({record.fio for record in records}) <= 1:
            # Один ученик: каждая строка — отдельная попытка.
            rows = [
                [1 - solved(record, index) for index in range(num_tasks)]
                for record in records
            ]
            # Одинаковые даты различаем номером попытки, иначе строки сливаются.
            seen: dict = {}
            for record in records:
                count = seen.get(record.record_date, 0) + 1
                seen[record.record_date] = count
                label = record.record_date.strftime("%d.%m")
                labels.append(label if count == 1 else f"{label} ({count})")
        else:
            # Ученик не выбран: усредняем класс по дням — иначе строк будут
            # сотни, и карта превратится в нечитаемую простыню.
            daily: dict = {}
            for record in records:
                daily.setdefault(record.record_date, []).append(record)
            dates = sorted(daily)
            rows = [
                [
                    1
                    - sum(solved(record, index) for record in daily[day])
                    / len(daily[day])
                    for index in range(num_tasks)
                ]
                for day in dates
            ]
            labels = [day.strftime("%d.%m") for day in dates]

        matrix = np.array(rows, dtype=float)

        _fig, canvas, height = heatmap_canvas(
            matrix,
            xticklabels=[f"№{index}" for index in range(1, num_tasks + 1)],
            yticklabels=labels,
        )
        canvas.setFixedHeight(height)
        self.heatmap_layout.addWidget(canvas, 0, Qt.AlignTop)
        self.heatmap_layout.addStretch()

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()


__all__ = ["StudentSummaryPage"]
