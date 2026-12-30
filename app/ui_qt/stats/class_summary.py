"""Qt-страница «Статистика класса».

Повторяет Tk-панель ``app/stats/class_summary.py`` в объёме MVP:
таблица результатов по заданиям, график «Сумма баллов по заданиям»,
журнал класса. Экспорт CSV/PDF и подбор варианта — позже.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from functools import partial

import numpy as np

from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.stats import scope
from app.stats.data.class_summary import (
    ClassStudentOverview,
    ClassSummaryRecord,
    JournalData,
    load_class_summary,
    load_journal,
    load_student_overview,
)
from app.ui_qt.common import apply_card
from app.ui_qt.design.charts import ChartCard, chart_color, polish_axes
from app.ui_qt.design.widgets import (
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.help.links import help_button
from app.ui_qt.stats.class_overview import ClassOverviewPanel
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
from app.ui_qt.stats.heatmaps import heatmap_canvas, short_fio
from app.ui_qt.stats.period import PeriodSelector
from app.ui_qt.stats.single_flight import SingleFlightLoader
from app.ui_qt.theme import Theme

DANGER_SOFT = "#FEF2F2"
WARNING_SOFT = "#FFFBEB"


def _filter_entry_style() -> str:
    """Поле фильтра по фамилии — как остальные строки ввода в статистике."""
    return f"""
        QLineEdit {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: 8px;
            padding: 4px 10px;
            font-size: 13px;
            color: {Theme.TEXT_PRIMARY};
        }}
        QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
    """


@dataclass(frozen=True)
class _SummaryQuery:
    db_path: str
    klass: str
    start: datetime.date
    end: datetime.date
    only_exam: bool
    academic_year: str | None
    task_count: int


def _load_summary(
    query: _SummaryQuery,
) -> tuple[list[ClassSummaryRecord], list[ClassStudentOverview]]:
    """SQLite-загрузка с неизменяемым снимком фильтров (только worker).

    Вместе с вариантами за период собирается сводка по ученикам за учебный
    год (тесты, средний балл, созревшие повторения, западающие задания):
    оба запроса уходят в одном фоновом проходе, и экран получает всё сразу.
    """
    records = load_class_summary(
        query.db_path,
        query.klass,
        query.start,
        query.end,
        only_exam=query.only_exam,
        academic_year=query.academic_year,
        task_count=query.task_count,
    )
    overview = load_student_overview(
        query.db_path,
        query.klass,
        academic_year=query.academic_year,
    )
    return records, overview


def _load_classes() -> list[str]:
    """Список классов читается в том же worker-паттерне, что и таблица."""
    return load_class_list()


def _table_headers(num_tasks: int) -> list[str]:
    return (
        ["№", "Вариант", "ФИО", "Оценка", "Дата"]
        + [f"Зад.{index}" for index in range(1, num_tasks + 1)]
        + ["Сумма", "Теория"]
    )


def _row_background(grade: int) -> QColor | None:
    """Подсветка только плохих оценок, а не любой ошибки в варианте.

    Раньше строка краснела при наличии хотя бы одного нуля. В ОГЭ такой
    нуль есть почти всегда, поэтому красным становился весь класс.
    """
    if 1 <= grade <= 2:
        return QColor(DANGER_SOFT)
    if grade == 3:
        return QColor(WARNING_SOFT)
    return None


class ClassSummaryPage(QWidget):
    """Повторяет Tk-панель `ClassSummaryPanel` на Qt (MVP)."""

    open_overview = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._records: list[ClassSummaryRecord] = []
        self._num_tasks = current_profile().task_count
        self._table_num_tasks: int | None = None
        self._chart_figure = None
        self._chart_canvas = None
        self._chart_ax = None
        self._active_query: _SummaryQuery | None = None
        self._closed = False
        self._loader = SingleFlightLoader(self)
        self._classes_loader = SingleFlightLoader(self)
        self._build_ui()
        self._load_classes()

    # -------------------------------------------------------------- lifetime
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # Возврат на страницу всегда получает свежий снимок БД.
        self.refresh()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._loader.invalidate()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._closed = True
        self._active_query = None
        self._loader.close()
        self._classes_loader.close()
        super().closeEvent(event)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        header = build_header(
            "Статистика класса",
            "Оценки, результаты по заданиям и журнал класса",
            "fa5s.chart-bar",
        )
        outer.addWidget(header)

        # Действия — в шапке страницы: панель фильтров остаётся одной
        # строкой, и таблица получает больше высоты.
        header_actions = header.layout()
        header_actions.setSpacing(8)
        header_actions.addWidget(
            help_button(
                "class_stats",
                "Справка: как читать статистику класса",
                parent=self,
            )
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt", height=32)
        refresh_btn.clicked.connect(self.refresh)
        journal_btn = make_button("Журнал", "primary", "fa5s.table", height=32)
        journal_btn.setToolTip("Открыть вкладку «Журнал»")
        journal_btn.clicked.connect(self._open_journal)
        csv_btn = make_button("CSV", "secondary", height=32)
        csv_btn.setToolTip("Экспорт таблицы в CSV")
        csv_btn.clicked.connect(self._export_csv)
        variant_btn = make_button("Разбор проблем", "warning", "fa5s.play-circle", height=32)
        variant_btn.setToolTip(
            "Открыть задания 0 уровня по проблемным номерам в окне теста "
            "(без сохранения)"
        )
        variant_btn.clicked.connect(self._open_problem_review)
        teacher_btn = make_button(
            "Варианты учителя", "warning", "fa5s.clipboard-list", height=32
        )
        teacher_btn.setToolTip(
            "Варианты, собранные в «Редакторе заданий» кнопкой "
            "«Подбор варианта»: для класса — запуск здесь без сохранения, "
            "для ученика — в его «Мой прогресс»"
        )
        teacher_btn.clicked.connect(self._open_teacher_tests)
        full_btn = make_button("Все задания", "secondary", "fa5s.list-ol", height=32)
        full_btn.setToolTip(
            "Полный вариант из всех номеров заданий в окне теста (без сохранения)"
        )
        full_btn.clicked.connect(self._open_full_test)
        batch_btn = make_button("Подготовить вариант", "secondary", "fa5s.layer-group", height=32)
        batch_btn.setToolTip("Подбор варианта: пакет вариантов по заданиям")
        batch_btn.clicked.connect(self._open_batch_dialog)
        for button in (
            refresh_btn, journal_btn, csv_btn, variant_btn, teacher_btn,
            full_btn, batch_btn,
        ):
            header_actions.addWidget(button)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(120)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)

        filters.addSpacing(8)
        # Подпись и выбор периода — один блок: при нехватке ширины
        # они переносятся на новую строку вместе, а не по отдельности.
        period_row = QHBoxLayout()
        period_row.setContentsMargins(0, 0, 0, 0)
        period_row.setSpacing(8)
        period_row.addWidget(filter_label("Период:"))
        # По умолчанию — текущая неделя; при необходимости период
        # задаётся вручную полями «От» и «До».
        self.period = PeriodSelector(default_key="week", allow_custom=True)
        self.period.changed.connect(self.refresh)
        period_row.addWidget(self.period)
        filters.addLayout(period_row)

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

        # Плиточное меню отчётов доступно прямо из окна статистики класса:
        # кнопка открывает обзор в этом же окне, не уводя в отдельный диалог.
        filters.addSpacing(8)
        overview_btn = make_button(
            "Меню отчётов", "secondary", "fa5s.th-large", height=34
        )
        overview_btn.setToolTip("Открыть обзор отчётов плитками")
        overview_btn.clicked.connect(lambda: self.open_overview.emit())
        filters.addWidget(overview_btn)

        outer.addWidget(filter_card)

        # Панель отчётов: после фильтров сразу вкладки, каждая занимает
        # всю доступную высоту страницы. Варианты и график суммы — вместе.
        self.page_tabs = QTabWidget()
        self.page_tabs.setDocumentMode(True)
        self.page_tabs.setStyleSheet("QTabWidget { background: transparent; }")

        # «Сводка» — первая вкладка: тесты, средний балл, созревшие
        # повторения и западающие задания класса в одной таблице.
        self.overview_page = ClassOverviewPanel()
        self.overview_page.practice_requested.connect(self._open_review_variant)
        self.page_tabs.addTab(self.overview_page, "Сводка")

        main_page = QWidget()
        main_page.setStyleSheet("background: transparent;")
        main_layout = QVBoxLayout(main_page)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        table_card = QFrame()
        apply_card(table_card, 12)
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(8, 8, 8, 8)
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(8)
        filter_row.addWidget(filter_label("Фамилия:"))
        self.surname_filter = QLineEdit()
        self.surname_filter.setPlaceholderText("Фильтр по фамилии ученика")
        self.surname_filter.setToolTip("Показать только подходящих учеников")
        self.surname_filter.setClearButtonEnabled(True)
        self.surname_filter.setFixedWidth(220)
        self.surname_filter.setFixedHeight(32)
        self.surname_filter.setStyleSheet(_filter_entry_style())
        filter_row.addWidget(self.surname_filter)
        filter_row.addStretch()
        table_layout.addLayout(filter_row)
        self.table = stats_table(_table_headers(self._num_tasks))
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.doubleClicked.connect(self._on_row_double_click)
        self._apply_table_layout()
        self.surname_filter.textChanged.connect(self._fill_table)
        table_layout.addWidget(self.table)
        main_layout.addWidget(table_card, 1)

        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(10, 4, 10, 4)
        self.chart_layout.setSpacing(0)
        self._chart_empty = empty_state("Нет данных за выбранный период")
        self.chart_layout.addWidget(self._chart_empty)
        self.chart_layout.addStretch()

        chart_card = ChartCard(
            "Сумма баллов", "fa5s.chart-bar", "Баллы класса по заданиям"
        )
        chart_card.addWidget(self.chart_holder)
        # Высота — шапка карточки + сам график (170 px) + отступы: пустой
        # полосы под диаграммой не остаётся, а таблица получает её место.
        chart_card.setFixedHeight(232)
        main_layout.addWidget(chart_card, 0)
        self.page_tabs.addTab(main_page, "Варианты")

        heat_page, self.heatmap_layout = self._build_heatmap_page()
        self.journal_page = JournalPanel()
        self.compare_page = PeriodComparePanel()
        self.page_tabs.addTab(heat_page, "Карта ошибок")
        self.page_tabs.addTab(self.journal_page, "Журнал")
        self.page_tabs.addTab(self.compare_page, "Сравнение периодов")
        self.page_tabs.currentChanged.connect(self._on_page_tab_changed)
        outer.addWidget(self.page_tabs, 1)

    def _build_heatmap_page(self) -> tuple[QWidget, QVBoxLayout]:
        """Вкладка с тепловой картой: при большом классе прокручивается."""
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

    # -------------------------------------------------------------- filters
    def _load_classes(self) -> None:
        self._classes_loader.submit(
            "classes",
            _load_classes,
            self._on_classes_loaded,
            self._on_classes_error,
        )

    def _on_classes_loaded(self, values: list[str]) -> None:
        if self._closed:
            return
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.class_combo.blockSignals(False)
        self.refresh()

    def _on_classes_error(self, exc: Exception) -> None:
        if self._closed:
            return
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItem("Нет данных")
        self.class_combo.blockSignals(False)
        if self.isVisible():
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось загрузить список классов:\n{exc}"
            )

    # --------------------------------------------------------------- render
    def refresh(self) -> None:
        if self._closed:
            return
        if not self.isVisible():
            # Фильтры могут измениться на скрытой странице: не запускаем SQL,
            # а активный результат помечаем устаревшим до следующего показа.
            self._loader.invalidate()
            return

        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._active_query = None
            self._loader.invalidate()
            self._set_empty("Класс не выбран — данных для отображения нет")
            return

        start, end = self.period.period()
        if start > end:
            self._active_query = None
            self._loader.invalidate()
            self._set_empty("Начало периода позже конца — проверьте даты")
            return

        query = _SummaryQuery(
            db_path=db_path(),
            klass=klass,
            start=start,
            end=end,
            only_exam=self.only_exam_check.isChecked(),
            academic_year=scope.current_academic_year() or None,
            task_count=current_profile().task_count,
        )
        self._active_query = query
        self._loader.submit(
            query,
            partial(_load_summary, query),
            partial(self._on_summary_loaded, query),
            partial(self._on_summary_error, query),
        )
        # Открытые вкладки живут по тем же фильтрам класса и периода.
        current = self.page_tabs.currentWidget()
        if current is self.journal_page:
            self._load_journal()
        elif current is self.compare_page:
            self._load_comparison()

    def _on_summary_loaded(
        self,
        query: _SummaryQuery,
        payload: tuple[list[ClassSummaryRecord], list[ClassStudentOverview]],
    ) -> None:
        # generation проверяет SingleFlightLoader; ключ дополнительно связывает
        # результат с полным снимком фильтров, а не только с номером запроса.
        if self._closed or query != self._active_query:
            return
        if not self.isVisible():
            return

        records, overview = payload
        self._records = records
        prefix = "Сдают ОГЭ" if query.only_exam else "Учеников"
        self.count_label.setText(f"{prefix}: {len(records)}")
        self._num_tasks = (
            len(records[0].scores) if records else query.task_count
        )
        self._apply_table_layout()
        self._fill_table()
        self._draw_chart()
        self._draw_heatmap()
        # Сводка по ученикам не зависит от периода: фильтр «Только сдающие»
        # на неё тоже не влияет — она показывает весь класс за учебный год.
        self.overview_page.set_data(overview)

    def _on_summary_error(self, query: _SummaryQuery, exc: Exception) -> None:
        if self._closed or query != self._active_query:
            return
        if not self.isVisible():
            return
        QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")

    def _set_empty(self, text: str) -> None:
        self._records = []
        self.table.setRowCount(0)
        self._set_chart_empty(text)
        self._set_heatmap_empty(text)
        self.overview_page.set_data([])
        self.count_label.setText("Учеников: 0")

    def _set_chart_empty(self, text: str) -> None:
        if self._chart_canvas is not None:
            self._chart_canvas.hide()
        self._chart_empty.setText(text)
        self._chart_empty.show()

    def _set_heatmap_empty(self, text: str) -> None:
        self._clear_layout(self.heatmap_layout)
        self.heatmap_layout.addWidget(empty_state(text))
        self.heatmap_layout.addStretch()

    # ---------------------------------------------------------------- table
    def _apply_table_layout(self) -> None:
        if self._table_num_tasks == self._num_tasks:
            return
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
        self._table_num_tasks = self._num_tasks

    def _visible_records(self) -> list[ClassSummaryRecord]:
        """Строки таблицы вариантов под фильтр по фамилии."""
        query = self.surname_filter.text().strip().lower()
        if not query:
            return self._records
        return [record for record in self._records if query in record.fio.lower()]

    def _fill_table(self) -> None:
        table = self.table
        records = self._visible_records()
        updates_enabled = table.updatesEnabled()
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(records))
            for row_index, record in enumerate(records):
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
                row_background = _row_background(record.grade)
                for column, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    if row_background is not None:
                        item.setBackground(row_background)
                    if column in (2,):
                        item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    table.setItem(row_index, column, item)
            table.resizeRowsToContents()
        finally:
            table.setUpdatesEnabled(updates_enabled)

    def _on_row_double_click(self, index) -> None:
        row = index.row() if hasattr(index, "row") else int(index)
        records = self._visible_records()
        if not 0 <= row < len(records):
            return
        record = records[row]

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
        if not self._records:
            self._set_chart_empty("Нет данных за выбранный период")
            return

        if self._chart_canvas is None:
            fig, canvas = make_figure()
            fig.set_size_inches(12, 1.7)
            canvas.setFixedHeight(170)
            self.chart_layout.insertWidget(0, canvas)
            self._chart_figure = fig
            self._chart_canvas = canvas
            self._chart_ax = fig.add_subplot(111)

        sums = [0] * self._num_tasks
        for record in self._records:
            for index in range(self._num_tasks):
                try:
                    sums[index] += int(record.scores[index])
                except (IndexError, ValueError):
                    pass

        self._chart_empty.hide()
        self._chart_canvas.show()
        ax = self._chart_ax
        ax.clear()
        bars = ax.bar(
            range(1, self._num_tasks + 1), sums, color=Theme.PRIMARY, alpha=0.9
        )
        ax.set_xticks(range(1, self._num_tasks + 1))
        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                str(int(bar.get_height())),
                ha="center",
                va="bottom",
                fontsize=8,
            )
        polish_axes(ax, grid_axis="y")
        self._chart_figure.subplots_adjust(
            left=0.05, right=0.995, top=0.95, bottom=0.14
        )
        self._chart_canvas.draw_idle()

    # -------------------------------------------------------------- heatmap
    def _draw_heatmap(self) -> None:
        """Карта ошибок класса: строки — ученики, столбцы — задания."""
        self._clear_layout(self.heatmap_layout)
        if not self._records or self._num_tasks <= 0:
            self.heatmap_layout.addWidget(
                empty_state("Нет данных за выбранный период")
            )
            self.heatmap_layout.addStretch()
            return

        num_tasks = self._num_tasks
        totals: dict[str, np.ndarray] = {}
        counts: dict[str, np.ndarray] = {}
        for record in self._records:
            total = totals.setdefault(record.fio, np.zeros(num_tasks))
            count = counts.setdefault(record.fio, np.zeros(num_tasks))
            for index in range(min(num_tasks, len(record.scores))):
                try:
                    solved = int(record.scores[index])
                except (TypeError, ValueError):
                    solved = 0
                total[index] += 1 - solved
                count[index] += 1

        # Строки — по алфавиту: так карта не «прыгает» между обновлениями.
        students = sorted(totals)
        matrix = np.full((len(students), num_tasks), np.nan)
        for row, fio in enumerate(students):
            present = counts[fio] > 0
            matrix[row, present] = totals[fio][present] / counts[fio][present]

        _fig, canvas, height = heatmap_canvas(
            matrix,
            xticklabels=[f"№{index}" for index in range(1, num_tasks + 1)],
            yticklabels=[short_fio(fio) for fio in students],
            colorbar_label="Доля ошибок",
            smooth=True,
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

    # -------------------------------------------------------------- exports
    def _export_csv(self) -> None:
        records = self._visible_records()
        if not records:
            QMessageBox.warning(
                self, "Внимание", "Сначала загрузите данные или измените фильтр"
            )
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
                for index, record in enumerate(records, 1):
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

    def _open_problem_review(self) -> None:
        """Разбор проблемных заданий в обычном окне теста, без сохранения."""
        if not self._records:
            QMessageBox.warning(self, "Внимание", "Сначала загрузите данные")
            return

        images = self._problem_review_images()
        if not images:
            QMessageBox.information(
                self,
                "Инфо",
                "Не удалось найти задания для проблемных номеров",
            )
            return
        self._start_test_window(
            images,
            mode_title="Разбор проблемных заданий",
            result_title="Разбор завершён",
        )

    def _open_review_variant(self, task_types: list[int]) -> None:
        """Вариант для отработки с классом: разные микронавыки, уровни 0–2."""
        from app.testing.practice_variant import (
            REVIEW_VARIANT_TASK_COUNT,
            build_review_variant,
        )

        images = build_review_variant(
            _state.filepath,
            list(task_types),
            count=REVIEW_VARIANT_TASK_COUNT,
        )
        if not images:
            QMessageBox.information(
                self,
                "Инфо",
                "Не удалось подобрать задания для отработки: проверьте "
                "папки с заданиями в каталоге данных.",
            )
            return
        self._start_test_window(
            images,
            mode_title="Отработка западающих заданий",
            result_title="Отработка завершена",
        )

    def _open_full_test(self) -> None:
        """Полный вариант по всем номерам заданий, без сохранения."""
        images = self._full_variant_images()
        if not images:
            QMessageBox.information(
                self,
                "Инфо",
                "Не удалось найти задания: проверьте папки с заданиями в базе.",
            )
            return
        self._start_test_window(
            images,
            mode_title="Полный вариант",
            result_title="Просмотр варианта: результат не сохранён",
        )

    def _open_teacher_tests(self) -> None:
        """«Варианты учителя»: только варианты для класса из редактора."""
        from app.core import teacher_tests_repo
        from app.ui_qt.stats.teacher_tests import TeacherTestDialog

        dialog = TeacherTestDialog(self, only_class=True)
        if dialog.exec() != QDialog.Accepted or not dialog.chosen:
            return
        test = dialog.chosen
        images = teacher_tests_repo.resolve_teacher_test_images(
            _state.filepath, test
        )
        if not images:
            QMessageBox.warning(
                self,
                "Файлы не найдены",
                "Для этого варианта не осталось файлов заданий на диске.",
            )
            return
        self._start_test_window(
            images,
            mode_title=str(test.get("title", "") or "Вариант учителя"),
            result_title="Просмотр варианта: результат не сохранён",
            require_class=False,
        )

    def _start_test_window(
        self,
        images: list[str],
        mode_title: str,
        result_title: str,
        *,
        require_class: bool = True,
    ) -> None:
        """Открывает окно теста по готовому списку картинок (без сохранения)."""
        klass = self.class_combo.currentText().strip() if require_class else ""
        if require_class and (not klass or klass == "Нет данных"):
            QMessageBox.warning(self, "Внимание", "Выберите класс")
            return

        main = self.window()
        if getattr(main, "_active_test", None) is not None:
            QMessageBox.information(
                self, "Идёт тестирование", "Сначала завершите текущий тест."
            )
            return

        from app.ui_qt.testing.test_window import TestWindow

        today = datetime.datetime.now().strftime("%Y-%m-%d")
        if require_class:
            student = [klass, f"Класс {klass}", "", "", "", today]
        else:
            student = ["Учитель", "Вариант учителя", "", "", "", today]
        _state.pending_test_data = {
            "student": student,
            "images": images,
            "no_save": True,
            "mode_title": mode_title,
            "result_title": result_title,
        }
        try:
            window = TestWindow()
        except Exception as exc:  # noqa: BLE001
            _state.pending_test_data = None
            QMessageBox.critical(
                self, "Не удалось открыть тест", f"Ошибка запуска:\n{exc}"
            )
            return

        window.closed.connect(lambda: self._on_test_window_closed(window))
        embed = getattr(main, "embed_test_window", None)
        if main is not None and callable(embed):
            embed(window)
            return
        window.showMaximized()

    def _on_test_window_closed(self, window: QWidget) -> None:
        main = self.window()
        release = getattr(main, "release_test_window", None)
        if main is not None and callable(release):
            release(window)

    def _full_variant_images(self) -> list[str]:
        """По одному случайному заданию каждого номера варианта."""
        import os
        import random

        from app.core.tasks_repository import (
            active_task_filenames,
            list_tasks,
        )

        storage = TaskStorage(_state.filepath)
        extensions = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")
        try:
            tasks = list_tasks(_state.filepath)
        except Exception:
            tasks = []
        try:
            active_names: set[str] | None = active_task_filenames(_state.filepath)
        except Exception:
            active_names = None

        images: list[str] = []
        for number in current_profile().task_numbers():
            prefix = f"{number}/"
            candidates = [
                storage.resolve_abs(str(task.get("image_path", "")))
                for task in tasks
                if str(task.get("image_path", "")).startswith(prefix)
                and task.get("active", 1)
            ]
            candidates = [
                path for path in candidates if path and os.path.isfile(path)
            ]
            if not candidates:
                # База пустая — берём файлы прямо из папки задания.
                candidates = [
                    path
                    for filename, path in storage.task_files(number)
                    if filename.lower().endswith(extensions)
                    and (active_names is None or filename in active_names)
                ]
            if candidates:
                images.append(random.choice(candidates))
        return images

    def _weak_task_indexes(self) -> list[int]:
        """Номера заданий (от 0), где класс набрал меньше среднего."""
        task_sums = [0] * self._num_tasks
        for record in self._records:
            for index in range(self._num_tasks):
                try:
                    task_sums[index] += int(record.scores[index])
                except (IndexError, ValueError):
                    pass
        average = sum(task_sums) / self._num_tasks if self._num_tasks else 0
        weak = [index for index, value in enumerate(task_sums) if value < average]
        if not weak:
            weak = sorted(range(self._num_tasks), key=lambda i: task_sums[i])[:3]
        return sorted(weak)

    def _problem_review_images(self) -> list[str]:
        """По одному заданию 0 уровня на каждый проблемный номер (полные пути).

        0 уровень — самые простые задания номера: разбор начинается с них.
        Если заданий 0 уровня для номера нет, остаётся прежний выбор из
        заданий класса или папки задания.
        """
        import os
        import random

        from app.core.tasks_repository import (
            active_task_filenames,
            get_task_filenames_by_level,
        )

        storage = TaskStorage(_state.filepath)
        extensions = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")
        try:
            active_names: set[str] | None = active_task_filenames(_state.filepath)
        except Exception:
            active_names = None
        try:
            level_zero = get_task_filenames_by_level(_state.filepath, 0)
        except Exception:
            level_zero = {}
        images: list[str] = []
        for index in self._weak_task_indexes():
            number = index + 1
            found = ""
            # Сначала задания 0 уровня этого номера.
            zero_names = list(level_zero.get(number) or [])
            random.shuffle(zero_names)
            for name in zero_names:
                full = storage.resolve_abs(f"{number}/{name}")
                if full and os.path.isfile(full):
                    found = full
                    break

            if not found:
                names = {
                    (record.tasks.get(str(number)) or {}).get("image", "")
                    for record in self._records
                }
                names.discard("")
                candidates = sorted(names)
                random.shuffle(candidates)
                for name in candidates:
                    full = storage.resolve_abs(f"{number}/{name}")
                    if full and os.path.isfile(full):
                        found = full
                        break
            if not found:
                files = [
                    path
                    for filename, path in storage.task_files(number)
                    if filename.lower().endswith(extensions)
                    and (active_names is None or filename in active_names)
                ]
                if files:
                    found = random.choice(files)
            if found:
                images.append(found)
        return images

    def _open_batch_dialog(self) -> None:
        if not self._records:
            QMessageBox.warning(self, "Внимание", "Сначала загрузите данные")
            return
        dialog = BatchVariantDialog(self)
        dialog.exec()

    # -------------------------------------------------------------- journal
    def _journal_query(self) -> tuple[str, datetime.date, datetime.date] | None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            return None
        start, end = self.period.period()
        if start > end:
            return None
        return klass, start, end

    def _load_journal(self) -> bool:
        """Загружает журнал во вкладку «Журнал» под фильтры страницы."""
        query = self._journal_query()
        if query is None:
            return False
        klass, start, end = query
        try:
            data = load_journal(
                db_path(),
                klass,
                start,
                end,
                academic_year=scope.current_academic_year() or None,
            )
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось загрузить журнал:\n{exc}"
            )
            return False
        self.journal_page.set_data(klass, start, end, data)
        return True

    def _open_journal(self) -> None:
        """Показывает журнал вкладкой на странице, не открывая новое окно."""
        if self._journal_query() is None:
            QMessageBox.warning(
                self, "Внимание", "Выберите класс и корректный период"
            )
            return
        if not self._load_journal():
            return
        self.page_tabs.setCurrentWidget(self.journal_page)

    def _load_comparison(self) -> None:
        """Передаёт класс на вкладку сравнения периодов под текущий учебный год."""
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            return
        self.compare_page.load(
            klass, scope.current_academic_year() or None
        )

    def _on_page_tab_changed(self, _index: int) -> None:
        current = self.page_tabs.currentWidget()
        if current is self.compare_page:
            self._load_comparison()
            return
        if current is not self.journal_page:
            return
        query = self._journal_query()
        if query is not None and self.journal_page.query != query:
            self._load_journal()


class JournalPanel(QWidget):
    """Вкладка «Журнал»: оценки учеников по датам периода."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: JournalData | None = None
        self._klass = ""
        self._start: datetime.date | None = None
        self._end: datetime.date | None = None
        self._query: tuple[str, datetime.date, datetime.date] | None = None
        # День недели урока: как в legacy — 8-е классы чт, 9-е вт.
        self._lesson_day: int | None = None
        self.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(8)

        toolbar = QHBoxLayout()
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Фамилия")
        self.filter_edit.setToolTip("Фильтр по фамилии ученика")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setFixedWidth(160)
        self.filter_edit.setFixedHeight(32)
        self.filter_edit.setStyleSheet(_filter_entry_style())
        self.filter_edit.textChanged.connect(self._fill)
        toolbar.addWidget(self.filter_edit)
        self.only_exam = QCheckBox("Только сдающие экзамен (*)")
        self.only_exam.setStyleSheet(checkbox_style())
        self.only_exam.toggled.connect(self._fill)
        toolbar.addWidget(self.only_exam)
        self.hide_empty = QCheckBox("Убрать пустые строки")
        self.hide_empty.setToolTip(
            "Скрыть учеников, у которых нет оценок за период"
        )
        self.hide_empty.setStyleSheet(checkbox_style())
        self.hide_empty.setChecked(True)
        self.hide_empty.toggled.connect(self._fill)
        toolbar.addWidget(self.hide_empty)
        self.hide_empty_cols = QCheckBox("Убрать пустые столбцы")
        self.hide_empty_cols.setToolTip(
            "Скрыть даты, за которые ни у кого нет оценок"
        )
        self.hide_empty_cols.setStyleSheet(checkbox_style())
        self.hide_empty_cols.setChecked(True)
        self.hide_empty_cols.toggled.connect(self._fill)
        toolbar.addWidget(self.hide_empty_cols)
        self.low_grades = QCheckBox("Меньше 5 оценок")
        self.low_grades.setToolTip(
            "Подсветить учеников, у которых меньше 5 оценок за период"
        )
        self.low_grades.setStyleSheet(checkbox_style())
        self.low_grades.setChecked(True)
        self.low_grades.toggled.connect(self._fill)
        toolbar.addWidget(self.low_grades)
        self.avg_label = QLabel("Средний балл класса: -")
        self.avg_label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        toolbar.addWidget(self.avg_label)
        toolbar.addStretch()
        excel_btn = make_button("Скачать Excel", "success", "fa5s.file-excel", 32)
        excel_btn.clicked.connect(self._export_excel)
        toolbar.addWidget(excel_btn)
        layout.addLayout(toolbar)

        self.table = stats_table([])
        layout.addWidget(self.table, 1)
        self._fill()

    def set_data(
        self,
        klass: str,
        start: datetime.date,
        end: datetime.date,
        data: JournalData,
    ) -> None:
        """Показывает снимок журнала, загруженный для фильтров страницы."""
        self._klass = klass
        self._start = start
        self._end = end
        self._data = data
        self._query = (klass, start, end)
        self._lesson_day = None
        if "8" in klass:
            self._lesson_day = 4
        elif "9" in klass:
            self._lesson_day = 2
        self._fill()

    @property
    def query(self) -> tuple[str, datetime.date, datetime.date] | None:
        return self._query

    def _visible_rows(self) -> list:
        if self._data is None:
            return []
        only_exam = self.only_exam.isChecked()
        hide_empty = self.hide_empty.isChecked()
        query = self.filter_edit.text().strip().lower()
        rows = []
        for row in self._data.rows:
            if only_exam and not row.is_exam:
                continue
            if query and query not in row.fio.lower():
                continue
            if hide_empty and not any(
                value > 0 for values in row.grades.values() for value in values
            ):
                continue
            rows.append(row)
        return rows

    def _visible_dates(self, rows: list) -> list:
        """Даты периода; пустые столбцы можно скрыть одним флажком."""
        dates = list(self._data.dates)
        if not self.hide_empty_cols.isChecked():
            return dates
        return [day for day in dates if any(row.grades.get(day) for row in rows)]

    def _date_header(self, day) -> str:
        lesson = (
            " *"
            if self._lesson_day is not None and day.weekday() == self._lesson_day
            else ""
        )
        return f"{day.strftime('%d.%m')}{lesson}"

    def _fill(self) -> None:
        if self._data is None:
            self.table.clearContents()
            self.table.setRowCount(0)
            self.table.setColumnCount(2)
            self.table.setHorizontalHeaderLabels(["ФИО", "Ср."])
            self.table.setColumnWidth(1, 48)
            self.avg_label.setText("Средний балл класса: -")
            return
        rows = self._visible_rows()
        dates = self._visible_dates(rows)
        headers = ["ФИО", "Ср."] + [self._date_header(day) for day in dates]
        self.table.clearContents()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 48)
        avg_header = self.table.horizontalHeaderItem(1)
        if avg_header is not None:
            avg_header.setToolTip("Средний балл ученика за период")
        class_sum = 0
        class_count = 0
        for row_index, row in enumerate(rows):
            name = f"{row.fio} *".strip() if row.is_exam else row.fio
            total_sum = 0
            total_count = 0
            name_item = QTableWidgetItem(name)
            name_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.table.setItem(row_index, 0, name_item)
            row_items = [name_item]
            for date_index, record_date in enumerate(dates, 2):
                grades = row.grades.get(record_date, [])
                text = ", ".join(str(g) for g in grades)
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_index, date_index, item)
                row_items.append(item)
                for grade in grades:
                    try:
                        total_sum += int(grade)
                        total_count += 1
                    except (TypeError, ValueError):
                        pass
            average = f"{total_sum / total_count:.2f}" if total_count else "-"
            avg_item = QTableWidgetItem(average)
            avg_item.setTextAlignment(Qt.AlignCenter)
            if total_count:
                font = avg_item.font()
                font.setBold(True)
                avg_item.setFont(font)
                avg_item.setForeground(QColor(Theme.PRIMARY))
            self.table.setItem(row_index, 1, avg_item)
            row_items.append(avg_item)
            if self.low_grades.isChecked() and total_count < 5:
                background = QColor(DANGER_SOFT)
                for item in row_items:
                    item.setBackground(background)
            class_sum += total_sum
            class_count += total_count
        if class_count:
            self.avg_label.setText(
                f"Средний балл класса: {class_sum / class_count:.2f}"
            )
        else:
            self.avg_label.setText("Средний балл класса: -")
        self.table.resizeRowsToContents()
        self._compact_columns()

    def _compact_columns(self) -> None:
        """Колонки по содержимому, без растягивания ФИО на всю таблицу."""
        columns = self.table.columnCount()
        name_width = self.table.sizeHintForColumn(0)
        self.table.setColumnWidth(0, max(200, min(name_width, 320)))
        if columns <= 2:
            return
        for column in range(2, columns):
            width = self.table.sizeHintForColumn(column)
            self.table.setColumnWidth(column, max(46, min(width, 84)))
        # Средний балл — тоже узкая колонка, её ширину не трогаем содержимым.
        self.table.setColumnWidth(1, 48)

    def _export_excel(self) -> None:
        import pandas as pd

        rows = self._visible_rows()
        if not rows:
            QMessageBox.information(
                self,
                "Журнал пуст",
                "Нет учеников для экспорта: проверьте фильтр и отметки.",
            )
            return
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
            dates = self._visible_dates(rows)
            excel_data = []
            date_headers = [d.strftime("%d.%m") for d in dates]
            for row in rows:
                display = f"{row.fio} *".strip() if row.is_exam else row.fio
                row_dict = {"ФИО": display}
                total_sum, total_count = 0, 0
                for record_date, header in zip(dates, date_headers):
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
            frame = frame[["ФИО", "Ср. оценка"] + date_headers]
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                frame.to_excel(
                    writer, sheet_name=f"Журнал {self._klass}", index=False
                )
            QMessageBox.information(self, "Успех", f"Файл сохранен:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка Excel:\n{exc}")


class PeriodComparePanel(QWidget):
    """Сравнение двух периодов: две линии суммы баллов на одних осях."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._klass = ""
        self._academic_year: str | None = None
        self.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addWidget(filter_label("Период 1:"))
        self.period_a = PeriodSelector(default_key="last_week", allow_custom=True)
        controls.addWidget(self.period_a)
        controls.addSpacing(8)
        controls.addWidget(filter_label("Период 2:"))
        self.period_b = PeriodSelector(default_key="week", allow_custom=True)
        controls.addWidget(self.period_b)
        controls.addStretch()
        layout.addLayout(controls)

        self._chart_host = QWidget()
        self._chart_host.setStyleSheet("background: transparent;")
        self._chart_layout = QVBoxLayout(self._chart_host)
        self._chart_layout.setContentsMargins(0, 0, 0, 0)
        self._chart_layout.setSpacing(0)
        layout.addWidget(self._chart_host, 1)

        # По умолчанию — прошлая и текущая неделя. Периоды страницы и других
        # отчётов при этом не переносим: у сравнения свои две шкалы.
        today = datetime.date.today()
        monday = today - datetime.timedelta(days=today.weekday())
        self.period_a.set_period(
            monday - datetime.timedelta(days=7),
            monday - datetime.timedelta(days=1),
        )
        self.period_b.set_period(
            monday, monday + datetime.timedelta(days=6)
        )
        self.period_a.changed.connect(self._reload)
        self.period_b.changed.connect(self._reload)
        self._show_empty("Выберите класс")

    def load(self, klass: str, academic_year: str | None = None) -> None:
        """Загружает сравнение для класса из фильтров страницы."""
        self._klass = klass
        self._academic_year = academic_year
        self._reload()

    def _reload(self) -> None:
        if not self._klass:
            self._show_empty("Выберите класс")
            return
        start_a, end_a = self.period_a.period()
        start_b, end_b = self.period_b.period()
        try:
            records_a = load_class_summary(
                db_path(),
                self._klass,
                start_a,
                end_a,
                academic_year=self._academic_year,
            )
            records_b = load_class_summary(
                db_path(),
                self._klass,
                start_b,
                end_b,
                academic_year=self._academic_year,
            )
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сравнить периоды:\n{exc}"
            )
            self._show_empty("Не удалось загрузить сравнение")
            return
        self._draw(
            records_a,
            records_b,
            (_legend_text(self.period_a), _legend_text(self.period_b)),
        )

    def _clear_chart(self) -> None:
        while self._chart_layout.count():
            item = self._chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _show_empty(self, text: str) -> None:
        self._clear_chart()
        self._chart_layout.addWidget(empty_state(text))
        self._chart_layout.addStretch()

    def _draw(
        self,
        records_a: list,
        records_b: list,
        legends: tuple[str, str],
    ) -> None:
        if not records_a and not records_b:
            self._show_empty("Нет данных за выбранные периоды")
            return

        all_records = records_a + records_b
        num_tasks = max(
            [len(record.scores) for record in all_records]
            + [current_profile().task_count, 1]
        )
        sums_a = [0] * num_tasks
        sums_b = [0] * num_tasks
        for sums, records in ((sums_a, records_a), (sums_b, records_b)):
            for record in records:
                for index in range(min(num_tasks, len(record.scores))):
                    try:
                        sums[index] += int(record.scores[index])
                    except (TypeError, ValueError):
                        pass

        figure, canvas = make_figure(expanding=True)
        figure.set_size_inches(12, 4)
        ax = figure.add_subplot(111)
        positions = list(range(1, num_tasks + 1))
        color_a = chart_color(0)
        color_b = chart_color(1)
        # Парные столбики: у каждого задания рядом стоят два периода — так
        # разницу видно сразу, без наложения линий друг на друга.
        width = 0.38
        left_positions = [position - width / 2 for position in positions]
        right_positions = [position + width / 2 for position in positions]
        ax.bar(
            left_positions,
            sums_a,
            width=width,
            color=color_a,
            label=f"{legends[0]} · Σ{sum(sums_a)}",
            zorder=3,
        )
        ax.bar(
            right_positions,
            sums_b,
            width=width,
            color=color_b,
            label=f"{legends[1]} · Σ{sum(sums_b)}",
            zorder=3,
        )
        for x, value in zip(left_positions, sums_a):
            ax.text(
                x,
                value,
                str(int(value)),
                ha="center",
                va="bottom",
                fontsize=8,
                color=color_a,
            )
        for x, value in zip(right_positions, sums_b):
            ax.text(
                x,
                value,
                str(int(value)),
                ha="center",
                va="bottom",
                fontsize=8,
                color=color_b,
            )
        for position, value_a, value_b in zip(positions, sums_a, sums_b):
            delta = int(value_b) - int(value_a)
            if delta == 0:
                continue
            ax.annotate(
                f"Δ {delta:+d}",
                (position, max(value_a, value_b)),
                textcoords="offset points",
                xytext=(0, 16),
                ha="center",
                fontsize=8,
                fontweight="bold",
                color=Theme.TEXT_SECONDARY,
            )

        top = max(max(sums_a, default=0), max(sums_b, default=0), 1)
        ax.set_ylim(0, top * 1.22)
        ax.set_xticks(positions)
        ax.set_xlabel("Задание", fontsize=11, labelpad=8)
        ax.set_ylabel("Сумма баллов", fontsize=11, labelpad=8)
        ax.legend(loc="upper right", fontsize=10, framealpha=0.9)
        polish_axes(ax, grid_axis="y", labelsize=9, left_spine=True)
        figure.subplots_adjust(left=0.075, right=0.985, top=0.9, bottom=0.16)

        card = ChartCard(
            "Сравнение периодов",
            "fa5s.chart-bar",
            f"{legends[0]} / {legends[1]}",
        )
        card.addWidget(canvas, 1)
        self._clear_chart()
        self._chart_layout.addWidget(card, 1)
        canvas.draw_idle()


def _legend_text(selector: PeriodSelector) -> str:
    """Короткая подпись периода для легенды и подзаголовка карточки."""
    start, end = selector.period()
    if start.year != end.year:
        dates = f"{start:%d.%m.%y}–{end:%d.%m.%y}"
    else:
        dates = f"{start:%d.%m}–{end:%d.%m}"
    return f"{selector.combo.currentText()} ({dates})"


class BatchVariantDialog(QDialog):
    """Диалог «Подбор варианта»: пакет вариантов по выбранным заданиям."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Подбор варианта")
        remove_window_close_button(self)
        self.setFixedWidth(420)
        page_background(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("Пакетное формирование вариантов")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        layout.addWidget(title)

        grid_holder = QWidget()
        grid = QVBoxLayout(grid_holder)
        grid.setContentsMargins(0, 0, 8, 0)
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
            spin.setFixedSize(90, 30)
            self.counts.append(spin)
            row.addWidget(label)
            row.addWidget(spin)
            row.addStretch()
            grid.addLayout(row)
        grid.addStretch()

        grid_scroll = QScrollArea()
        grid_scroll.setWidgetResizable(True)
        grid_scroll.setFrameShape(QFrame.NoFrame)
        grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        grid_scroll.setFixedHeight(420)
        grid_scroll.setWidget(grid_holder)
        layout.addWidget(grid_scroll, 1)

        buttons = QHBoxLayout()
        all_btn = make_button("Заполнить всё (по 1)", "success")
        all_btn.clicked.connect(lambda: self._fill_all(1))
        clear_btn = make_button("Убрать всё", "danger")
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
        self.num_edit.setFixedSize(90, 30)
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
        generate_btn = make_button("Сформировать", "primary", height=36)
        generate_btn.clicked.connect(self._generate)
        actions.addWidget(generate_btn)
        close_btn = make_button("Закрыть", "secondary", height=36)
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
