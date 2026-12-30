"""Qt-страница «Статистика по заданиям».

Повторяет Tk-панель ``app/stats/task_summary.py`` в объёме MVP:
«Карта проблем» (тепловая карта ошибок), «По ученику» (верно/ошибка
по датам для выбранных заданий), «Рост класса» (средний балл по датам).
"""

from __future__ import annotations

import datetime

import numpy as np
from scipy.ndimage import gaussian_filter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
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
from app.core.tasks_repository import resolve_existing_task_path
from app.stats import scope
from app.stats.data.task_diagnostics import (
    TaskDiagnostic,
    format_seconds,
    lesson_focus,
    load_task_diagnostics,
)
from app.stats.data.task_summary import TaskRecord, load_task_records_cached
from app.ui_qt.common import apply_card
from app.ui_qt.design.charts import ChartCard, polish_axes
from app.ui_qt.design.widgets import page_background, FilterBar, make_button
from app.ui_qt.stats.common import (
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
    open_file,
    stats_table,
)
from app.ui_qt.stats.period import PeriodSelector
from app.ui_qt.theme import Theme


def _entry_style() -> str:
    return f"""
        QLineEdit {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: 8px;
            padding: 4px 10px;
            font-size: 13px;
            color: {Theme.TEXT_PRIMARY};
            min-height: 26px;
        }}
        QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
    """


def _step_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    return label


def _class_row(layout, on_change=None) -> QComboBox:
    layout.addWidget(filter_label("Класс:"))
    combo = QComboBox()
    combo.setMinimumWidth(120)
    combo.setFixedHeight(34)
    combo.setStyleSheet(combo_style())
    if on_change is not None:
        combo.currentTextChanged.connect(on_change)
    layout.addWidget(combo)
    return combo


def _period_row(layout) -> PeriodSelector:
    """Добавляет в панель фильтров выбор готового периода."""
    layout.addSpacing(8)
    layout.addWidget(filter_label("Период:"))
    selector = PeriodSelector()
    layout.addWidget(selector)
    return selector


def _fill_classes(combo: QComboBox) -> None:
    values = load_class_list()
    combo.blockSignals(True)
    combo.clear()
    combo.addItems(values)
    selected = scope.pick_default_class(values)
    if selected:
        index = combo.findText(selected)
        if index >= 0:
            combo.setCurrentIndex(index)
    combo.blockSignals(False)


class TaskSummaryPage(QWidget):
    """Повторяет Tk-панель `TaskSummaryPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._heatmap_dirty = True
        self._growth_dirty = True
        self._diagnostics_dirty = True
        self._diagnostics: list[TaskDiagnostic] = []
        self._diagnostic_image_path = ""
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Статистика по заданиям",
                "Карта проблем, разбор по ученику и рост класса",
                "fa5s.tasks",
            )
        )

        self.tabs = QTabWidget()

        self.tabs.addTab(self._build_heatmap_tab(), "Карта проблем")
        self.tabs.addTab(self._build_student_tab(), "По ученику")
        self.tabs.addTab(self._build_class_tab(), "Рост класса")
        self.tabs.addTab(self._build_diagnostics_tab(), "Диагностика заданий")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        outer.addWidget(self.tabs, 1)

    def _on_tab_changed(self, index: int) -> None:
        if index == 0 and self._heatmap_dirty:
            self._draw_heatmap()
        elif index == 2 and self._growth_dirty:
            self._draw_class_growth()
        elif index == 3 and self._diagnostics_dirty:
            self._draw_diagnostics()

    # ------------------------------------------------------------- heatmap
    def _build_heatmap_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = FilterBar()
        self.heatmap_class = _class_row(controls)
        self.heatmap_period = _period_row(controls)
        self.heatmap_period.changed.connect(self._draw_heatmap)
        build_btn = make_button("Построить карту", "primary", "fa5s.fire")
        build_btn.clicked.connect(self._draw_heatmap)
        controls.addWidget(build_btn)
        layout.addWidget(controls)

        self.heatmap_holder, self.heatmap_layout = self._scroll_holder()
        layout.addWidget(self.heatmap_holder, 1)
        return page

    def _draw_heatmap(self) -> None:
        self._heatmap_dirty = False
        self._clear_layout(self.heatmap_layout)
        klass = self.heatmap_class.currentText().strip()
        if not klass or klass == "Нет данных":
            self.heatmap_layout.addWidget(empty_state("Класс не выбран"))
            self.heatmap_layout.addStretch()
            return

        data = load_task_records_cached(
            db_path(),
            klass,
            *self.heatmap_period.period(),
            academic_year=scope.current_academic_year() or None,
        )
        if not data:
            self.heatmap_layout.addWidget(empty_state("Нет данных за период"))
            self.heatmap_layout.addStretch()
            return

        daily: dict[datetime.date, list[tuple[int, ...]]] = {}
        for record in data:
            daily.setdefault(record.record_date, []).append(record.results)
        sorted_dates = sorted(daily)
        matrix = np.array(
            [1 - np.mean(daily[day], axis=0) for day in sorted_dates]
        )

        display_dates = [day.strftime("%d.%m") for day in sorted_dates]
        if len(sorted_dates) < 5:
            matrix = np.repeat(matrix, 3, axis=0)
            stretched = []
            for label in display_dates:
                stretched.extend([label, "", ""])
            display_dates = stretched

        smoothed = gaussian_filter(matrix, sigma=(0.8, 0.5))

        fig, canvas = make_figure()
        fig.set_size_inches(11, max(4.0, len(display_dates) * 0.28 + 1.5))
        ax = fig.add_subplot(111)
        image = ax.imshow(
            smoothed, aspect="auto", cmap="YlOrRd", interpolation="bicubic"
        )
        num_tasks = matrix.shape[1] if matrix.ndim == 2 else 0
        ax.set_xticks(range(num_tasks))
        ax.set_xticklabels([f"#{i + 1}" for i in range(num_tasks)])
        ax.set_yticks(range(len(display_dates)))
        ax.set_yticklabels(display_dates, fontsize=8)
        colorbar = fig.colorbar(image, ax=ax, label="Концентрация ошибок")
        colorbar.outline.set_edgecolor(Theme.BORDER)
        fig.subplots_adjust(left=0.07, right=0.93, top=0.96, bottom=0.08)

        card = ChartCard(f"Карта ошибок: {klass}", "fa5s.fire")
        card.addWidget(canvas)
        canvas.setMinimumHeight(360)
        self.heatmap_layout.addWidget(card)
        self.heatmap_layout.addStretch()

    # ------------------------------------------------------------- student
    def _build_student_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet("QSplitter::handle { background: transparent; }")

        filter_panel = QFrame()
        apply_card(filter_panel, 12)
        panel_layout = QVBoxLayout(filter_panel)
        panel_layout.setContentsMargins(14, 14, 14, 14)
        panel_layout.setSpacing(6)

        panel_layout.addWidget(_step_label("1. Выберите класс:"))
        self.student_class = QComboBox()
        self.student_class.setFixedHeight(34)
        self.student_class.setStyleSheet(combo_style())
        self.student_class.currentTextChanged.connect(self._update_students_list)
        panel_layout.addWidget(self.student_class)

        panel_layout.addWidget(_step_label("2. Выберите ученика:"))
        self.student_combo = QComboBox()
        self.student_combo.setFixedHeight(34)
        self.student_combo.setStyleSheet(combo_style())
        panel_layout.addWidget(self.student_combo)

        panel_layout.addWidget(_step_label("3. Задания (через запятую):"))
        self.tasks_edit = QLineEdit()
        self.tasks_edit.setPlaceholderText("Например: 1, 5, 8")
        self.tasks_edit.setFixedHeight(34)
        self.tasks_edit.setStyleSheet(_entry_style())
        panel_layout.addWidget(self.tasks_edit)

        panel_layout.addWidget(_step_label("4. Период:"))
        self.student_period = PeriodSelector()
        self.student_period.changed.connect(self._draw_student_charts)
        panel_layout.addWidget(self.student_period)

        build_btn = make_button("Построить графики", "primary", "fa5s.chart-area")
        build_btn.clicked.connect(self._draw_student_charts)
        panel_layout.addWidget(build_btn)
        panel_layout.addStretch()

        splitter.addWidget(filter_panel)

        self.student_holder, self.student_layout = self._scroll_holder()
        splitter.addWidget(self.student_holder)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter)
        return page

    def _update_students_list(self) -> None:
        klass = self.student_class.currentText().strip()
        students: list[str] = []
        if klass and klass != "Нет данных":
            try:
                for student in read_students_from_db(
                    db_path(), academic_year=_state.current_academic_year or None
                ):
                    if str(student.get("klass", "") or "").strip() == klass:
                        name = " ".join(
                            part
                            for part in (
                                str(student.get("lname", "") or "").strip(),
                                str(student.get("fname", "") or "").strip(),
                                str(student.get("och", "") or "").strip(),
                            )
                            if part
                        )
                        if name:
                            students.append(name)
            except Exception:
                students = []

        students.sort()
        self.student_combo.clear()
        self.student_combo.addItems(students if students else ["Нет учеников"])

    def _draw_student_charts(self) -> None:
        self._clear_layout(self.student_layout)
        student = self.student_combo.currentText().strip()
        if not student or student == "Нет учеников":
            self.student_layout.addWidget(empty_state("Ученик не выбран"))
            self.student_layout.addStretch()
            return

        num_tasks = current_profile().task_count
        tasks_text = self.tasks_edit.text().strip()
        if not tasks_text:
            target_tasks = list(range(1, num_tasks + 1))
        else:
            target_tasks = [
                int(part.strip())
                for part in tasks_text.split(",")
                if part.strip().isdigit() and 1 <= int(part.strip()) <= num_tasks
            ]

        data = load_task_records_cached(
            db_path(),
            self.student_class.currentText().strip(),
            *self.student_period.period(),
            academic_year=scope.current_academic_year() or None,
        )
        student_data = [row for row in data if row.fio == student]
        if not student_data:
            self.student_layout.addWidget(
                empty_state("Нет данных по этому ученику за выбранный период")
            )
            self.student_layout.addStretch()
            return

        for task_num in target_tasks:
            date_results: dict[datetime.date, list[int]] = {}
            for row in student_data:
                date_results.setdefault(row.record_date, []).append(
                    row.results[task_num - 1]
                )
            if not date_results:
                continue
            sorted_dates = sorted(date_results)

            fig, canvas = make_figure()
            fig.set_size_inches(10, 2.8)
            ax = fig.add_subplot(111)

            for position, day in enumerate(sorted_dates):
                results = date_results[day]
                average = sum(results) / len(results) if results else 0
                if average >= 0.5:
                    color, label_text = Theme.SUCCESS, "1"
                else:
                    color, label_text = Theme.DANGER, "0"
                ax.bar(
                    position,
                    1.0,
                    color=color,
                    edgecolor="white",
                    linewidth=0.5,
                    width=0.8,
                )
                ax.text(
                    position,
                    0.5,
                    label_text,
                    ha="center",
                    va="center",
                    fontsize=10,
                    color="white",
                    fontweight="bold",
                )

            ax.set_xticks(range(len(sorted_dates)))
            ax.set_xticklabels(
                [day.strftime("%d.%m") for day in sorted_dates],
                rotation=45,
                ha="right",
                fontsize=9,
            )
            ax.set_ylabel("Попытки", fontsize=10, fontweight="bold")
            ax.set_ylim(0, 1.1)
            ax.set_yticks([])

            from matplotlib.patches import Patch

            ax.legend(
                handles=[
                    Patch(facecolor=Theme.SUCCESS, label="Верно"),
                    Patch(facecolor=Theme.DANGER, label="Ошибка"),
                ],
                loc="upper right",
                fontsize=8,
                frameon=False,
            )
            polish_axes(ax, grid_axis="y")
            fig.subplots_adjust(left=0.06, right=0.99, top=0.93, bottom=0.20)

            card = ChartCard(f"Задание №{task_num}", "fa5s.tasks", student)
            card.addWidget(canvas)
            canvas.setFixedHeight(280)
            self.student_layout.addWidget(card)

        self.student_layout.addStretch()

    # --------------------------------------------------------- class growth
    def _build_class_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = FilterBar()
        self.growth_class = _class_row(controls)
        self.growth_period = _period_row(controls)
        self.growth_period.changed.connect(self._draw_class_growth)
        build_btn = make_button("Показать рост", "primary", "fa5s.chart-line")
        build_btn.clicked.connect(self._draw_class_growth)
        controls.addWidget(build_btn)
        layout.addWidget(controls)

        self.growth_holder, self.growth_layout = self._scroll_holder()
        layout.addWidget(self.growth_holder, 1)
        return page

    def _draw_class_growth(self) -> None:
        self._growth_dirty = False
        self._clear_layout(self.growth_layout)
        klass = self.growth_class.currentText().strip()
        if not klass or klass == "Нет данных":
            self.growth_layout.addWidget(empty_state("Класс не выбран"))
            self.growth_layout.addStretch()
            return

        data = load_task_records_cached(
            db_path(),
            klass,
            *self.growth_period.period(),
            academic_year=scope.current_academic_year() or None,
        )
        if not data:
            self.growth_layout.addWidget(empty_state("Нет данных за период"))
            self.growth_layout.addStretch()
            return

        daily_totals: dict[datetime.date, list[int]] = {}
        for record in data:
            daily_totals.setdefault(record.record_date, []).append(record.total)
        sorted_dates = sorted(daily_totals)
        # Накопительное среднее с начала периода: одна разминка по одному
        # заданию не должна «обрушивать» график на свою дату. К концу периода
        # точка — это среднее по всем работам класса с начала периода.
        averages: list[float] = []
        running_sum = 0
        running_count = 0
        for day in sorted_dates:
            running_sum += sum(daily_totals[day])
            running_count += len(daily_totals[day])
            averages.append(running_sum / running_count)

        fig, canvas = make_figure()
        fig.set_size_inches(11, 4.2)
        ax = fig.add_subplot(111)
        ax.plot(
            [day.strftime("%d.%m") for day in sorted_dates],
            averages,
            color=Theme.PRIMARY,
            marker="o",
            linewidth=2,
            markersize=6,
            label="Среднее кол-во решённых заданий",
        )
        ax.set_xlabel("Дата")
        ax.set_ylabel("Среднее кол-во решённых заданий")
        # Верхняя граница — по профилю предмета и по самим данным: фиксированные
        # 11 баллов обрезали график, когда заданий в профиле больше 12.
        top = max(
            int(current_profile().task_count),
            int(round(max(averages, default=0.0))),
            1,
        )
        ax.set_ylim(0, top * 1.1)
        polish_axes(ax, grid_axis="y")
        ax.legend(frameon=False)
        fig.subplots_adjust(left=0.07, right=0.99, top=0.94, bottom=0.14)

        card = ChartCard(f"Рост класса: {klass}", "fa5s.chart-line")
        card.addWidget(canvas)
        canvas.setFixedHeight(420)
        self.growth_layout.addWidget(card)
        self.growth_layout.addStretch()

    # -------------------------------------------------------- diagnostics
    def _build_diagnostics_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = FilterBar()
        self.diag_class = _class_row(controls, self._draw_diagnostics)
        self.diag_period = _period_row(controls)
        self.diag_period.changed.connect(self._draw_diagnostics)
        build_btn = make_button("Проверить задания", "primary", "fa5s.stethoscope")
        build_btn.clicked.connect(self._draw_diagnostics)
        controls.addWidget(build_btn)
        layout.addWidget(controls)

        self.diag_summary = QLabel("")
        self.diag_summary.setWordWrap(True)
        self.diag_summary.setTextFormat(Qt.RichText)
        self.diag_summary.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY};"
            "border: none; background: transparent;"
        )
        layout.addWidget(self.diag_summary)

        self.diag_table = stats_table(
            [
                "Задание",
                "Файл",
                "Попыток",
                "Верно",
                "% верных",
                "Ср. время",
                "Частая ошибка",
                "Вывод",
            ]
        )
        self.diag_table.itemSelectionChanged.connect(self._show_diag_details)
        self.diag_table.doubleClicked.connect(
            lambda _index: self._open_diag_draft()
        )
        self.diag_table.setToolTip(
            "Двойной клик открывает черновик ученика с этим заданием: "
            "можно разобрать решение по шагам."
        )
        layout.addWidget(self.diag_table, 1)

        details = QFrame()
        apply_card(details, 12)
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(14, 10, 14, 10)
        details_layout.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.diag_details_title = QLabel("Выберите задание в таблице")
        self.diag_details_title.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {Theme.TEXT_PRIMARY};"
            "border: none; background: transparent;"
        )
        header.addWidget(self.diag_details_title, 1)
        self.diag_open_btn = make_button("Открыть картинку", "secondary", "fa5s.image", 30)
        self.diag_open_btn.clicked.connect(self._open_diag_image)
        self.diag_open_btn.setEnabled(False)
        header.addWidget(self.diag_open_btn)
        details_layout.addLayout(header)

        self.diag_details = QLabel("")
        self.diag_details.setWordWrap(True)
        self.diag_details.setTextFormat(Qt.RichText)
        self.diag_details.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
            "border: none; background: transparent;"
        )
        details_layout.addWidget(self.diag_details)
        layout.addWidget(details)
        return page

    def _draw_diagnostics(self) -> None:
        self._diagnostics_dirty = False
        self.diag_table.setRowCount(0)
        self._diagnostics = []
        self._diagnostic_image_path = ""
        self.diag_open_btn.setEnabled(False)
        self.diag_details_title.setText("Выберите задание в таблице")
        self.diag_details.setText("")

        klass = self.diag_class.currentText().strip()
        if not klass or klass == "Нет данных":
            self.diag_summary.setText("Класс не выбран — диагностировать нечего.")
            return

        diagnostics = load_task_diagnostics(
            db_path(),
            str(_state.filepath or ""),
            klass,
            *self.diag_period.period(),
            academic_year=scope.current_academic_year() or None,
        )
        self._diagnostics = diagnostics
        if not diagnostics:
            self.diag_summary.setText(
                "За выбранный период нет работ — нечего проверять."
            )
            return

        attention = [
            item
            for item in diagnostics
            if item.flag
            in {"Все решают неверно", "Нет эталона", "Проверить эталон"}
        ]
        focus = lesson_focus(diagnostics)
        parts = [
            f"Проверено картинок: <b>{len(diagnostics)}</b> · "
            f"попыток: <b>{sum(item.attempts for item in diagnostics)}</b>."
        ]
        if attention:
            parts.append(
                f"<span style='color:{Theme.DANGER};'>"
                f"<b>Проверить эталон:</b> "
                f"{self._task_list(attention)}</span>"
            )
        if focus:
            parts.append(
                f"<span style='color:{Theme.WARNING};'><b>Разобрать на уроке:</b> "
                f"{self._task_list(focus)}</span>"
            )
        if not attention and not focus:
            parts.append("Подозрительных заданий нет — всё в пределах нормы.")
        self.diag_summary.setText(" ".join(parts))

        self.diag_table.setRowCount(len(diagnostics))
        for row, item in enumerate(diagnostics):
            wrong = item.top_wrong
            values = (
                item.title,
                item.file_name,
                str(item.attempts),
                str(item.solved),
                f"{item.percent}%",
                format_seconds(item.average_seconds),
                f"«{wrong.text}» × {wrong.count}" if wrong else "—",
                item.flag,
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column in (0, 1, 6)
                    else Qt.AlignCenter
                )
                if column == 7:
                    color = self._flag_color(item.flag)
                    cell.setForeground(QColor(color))
                if item.severity <= 1:
                    cell.setToolTip(item.advice)
                self.diag_table.setItem(row, column, cell)

        header = self.diag_table.horizontalHeader()
        for column in range(self.diag_table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.diag_table.resizeColumnsToContents()
        self.diag_table.setColumnWidth(0, max(76, self.diag_table.columnWidth(0) + 10))
        self.diag_table.setColumnWidth(1, max(120, self.diag_table.columnWidth(1) + 10))
        self.diag_table.setColumnWidth(6, min(240, max(150, self.diag_table.columnWidth(6) + 10)))
        header.setSectionResizeMode(6, QHeaderView.Stretch)

        if diagnostics:
            self.diag_table.selectRow(0)
            self._show_diag_details()

    @staticmethod
    def _task_list(items: list[TaskDiagnostic], limit: int = 5) -> str:
        names = [f"№{item.number}" if item.number else item.file_name for item in items[:limit]]
        return ", ".join(names)

    @staticmethod
    def _flag_color(flag: str) -> str:
        if flag in {"Все решают неверно", "Нет эталона", "Проверить эталон"}:
            return Theme.DANGER
        if flag == "Разобрать на уроке":
            return Theme.WARNING
        if flag == "Слишком лёгкое":
            return Theme.INFO
        if flag == "Норма":
            return Theme.SUCCESS
        return Theme.TEXT_TERTIARY

    def _selected_diagnostic(self) -> TaskDiagnostic | None:
        row = self.diag_table.currentRow()
        if 0 <= row < len(self._diagnostics):
            return self._diagnostics[row]
        return None

    def _show_diag_details(self) -> None:
        item = self._selected_diagnostic()
        if item is None:
            self.diag_details_title.setText("Выберите задание в таблице")
            self.diag_details.setText("")
            self.diag_open_btn.setEnabled(False)
            return
        self.diag_details_title.setText(f"{item.title} · {item.file_name}")
        lines = [
            f"Попыток: <b>{item.attempts}</b> · верно: <b>{item.solved}</b> "
            f"({item.percent}%) · среднее время: <b>"
            f"{format_seconds(item.average_seconds)}</b>",
        ]
        if item.wrong_answers:
            lines.append("<b>Частые неверные ответы:</b>")
            for index, wrong in enumerate(item.wrong_answers, start=1):
                share = round(wrong.count * 100 / item.attempts) if item.attempts else 0
                lines.append(
                    f"{index}. «{wrong.text}» — {wrong.count} раз ({share}%)"
                )
        lines.append(f"<b>Вывод:</b> {item.advice}")
        self.diag_details.setText("<br>".join(lines))

        path = ""
        if item.image:
            try:
                path = resolve_existing_task_path(
                    str(_state.filepath or ""), item.image
                )
            except Exception:
                path = ""
        self._diagnostic_image_path = path or ""
        self.diag_open_btn.setEnabled(bool(self._diagnostic_image_path))

    def _open_diag_image(self) -> None:
        if not self._diagnostic_image_path:
            return
        try:
            open_file(self._diagnostic_image_path)
        except Exception as exc:  # noqa: BLE001 — не роняем статистику
            self.diag_details.setText(f"Не удалось открыть картинку: {exc}")

    def _open_diag_draft(self) -> None:
        """Двойной клик: черновик последней работы с этим заданием."""
        item = self._selected_diagnostic()
        if item is None or not item.sample_test:
            return
        try:
            from app.ui_qt.testing.draft_review import DraftReviewWindow

            window = DraftReviewWindow(
                self.window(),
                test_info=dict(item.sample_test),
                initial_task_idx=max(0, int(item.sample_index or 0)),
            )
            window.show()
        except Exception as exc:  # noqa: BLE001 — не роняем статистику
            self.diag_details.setText(f"Не удалось открыть черновик: {exc}")

    # -------------------------------------------------------------- helpers
    def _scroll_holder(self) -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        scroll.setWidget(inner)
        return scroll, layout

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _init_defaults(self) -> None:
        for combo in (
            self.heatmap_class,
            self.student_class,
            self.growth_class,
            self.diag_class,
        ):
            _fill_classes(combo)
        self._update_students_list()
        self._draw_heatmap()


__all__ = ["TaskSummaryPage"]
