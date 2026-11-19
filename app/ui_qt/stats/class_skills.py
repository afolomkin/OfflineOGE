"""Qt-страница «Навыки класса».

Повторяет Tk-панель ``app/skills/class_panel.py`` в объёме MVP:
таблица освоения микронавыков учениками класса, сводная матрица
«навык × ученик» и столбчатая диаграмма среднего прогресса.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.stats import scope
from app.stats.data.skills import (
    ClassSkillRow,
    ClassSkillsMatrix,
    ClassSkillsRow,
    load_class_skills,
    load_class_skills_matrix,
    load_skill_names,
)
from app.ui_qt.design.charts import ChartCard, polish_axes, truncate_label
from app.ui_qt.design.widgets import (
    FilterBar,
    fit_table_columns,
    make_button,
    page_background,
    table_style,
)
from app.ui_qt.stats.common import (
    build_filter_card,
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

TABLE_HEADERS = [
    "Фамилия Имя",
    "Уровень",
    "Оценка",
    "Освоено",
    "В процессе",
    "Средний процент прогресса",
]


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

# Плавная шкала «красный → жёлтый → зелёный»: фон и текст ячейки
# интерполируются между опорными точками, а не переключаются ступенями.
MATRIX_STOPS: tuple[tuple[float, QColor, QColor], ...] = (
    (0.00, QColor("#F8FAFC"), QColor("#9F1239")),
    (0.35, QColor("#FECDD3"), QColor("#9F1239")),
    (0.65, QColor("#FED7AA"), QColor("#9A3412")),
    (0.85, QColor("#FEF08A"), QColor("#854D0E")),
    (1.00, QColor("#BBF7D0"), QColor("#047857")),
)


def _mix_color(start: QColor, end: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        round(start.red() + (end.red() - start.red()) * t),
        round(start.green() + (end.green() - start.green()) * t),
        round(start.blue() + (end.blue() - start.blue()) * t),
    )


def matrix_colors(ratio: float) -> tuple[QColor, QColor]:
    """Цвета ячейки матрицы для значения 0..1: (фон, цвет текста)."""
    ratio = max(0.0, min(1.0, float(ratio)))
    if ratio <= 0.0:
        return QColor(Theme.BG_PANEL), QColor(Theme.TEXT_MUTED)
    for (p0, bg0, fg0), (p1, bg1, fg1) in zip(MATRIX_STOPS, MATRIX_STOPS[1:]):
        if ratio <= p1:
            t = (ratio - p0) / (p1 - p0)
            return _mix_color(bg0, bg1, t), _mix_color(fg0, fg1, t)
    return MATRIX_STOPS[-1][1], MATRIX_STOPS[-1][2]


class _MatrixItem(QTableWidgetItem):
    """Ячейка матрицы: процент сформированности и сортировка по числу."""

    def __init__(self, value: float) -> None:
        try:
            ratio = float(value)
        except (TypeError, ValueError):
            ratio = 0.0
        ratio = max(0.0, min(1.0, ratio))
        super().__init__(f"{ratio * 100:.0f}%")
        self._ratio = ratio
        self.setTextAlignment(Qt.AlignCenter)
        background, foreground = matrix_colors(ratio)
        self.setForeground(foreground)
        if ratio > 0.0:
            self.setBackground(background)

    def __lt__(self, other) -> bool:  # noqa: D105
        if isinstance(other, _MatrixItem):
            return self._ratio < other._ratio
        return super().__lt__(other)


class _MatrixHeader(QHeaderView):
    """Шапка матрицы: в сжатом режиме подписи учеников рисуются вертикально."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Horizontal, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self._vertical = False

    def set_vertical_text(self, value: bool) -> None:
        if self._vertical == value:
            return
        self._vertical = value
        self.update()

    def paintSection(self, painter: QPainter, rect, logical_index: int) -> None:
        if not self._vertical or logical_index == 0:
            super().paintSection(painter, rect, logical_index)
            return
        model = self.model()
        text = ""
        if model is not None:
            value = model.headerData(logical_index, Qt.Horizontal, Qt.DisplayRole)
            text = str(value or "")
        painter.save()
        painter.fillRect(rect, QColor(Theme.BG_CARD))
        painter.setPen(QColor(Theme.BORDER))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.drawLine(rect.topRight(), rect.bottomRight())
        painter.setPen(QColor(Theme.TEXT_PRIMARY))
        painter.setFont(self.font())
        painter.translate(rect.left() + rect.width() / 2.0, rect.bottom() - 5.0)
        painter.rotate(-90.0)
        metrics = QFontMetrics(self.font())
        # «Фамилия Имя» — в две вертикальные строки: фамилия слева, имя справа.
        parts = [part for part in text.split(" ", 1) if part]
        line_height = rect.width() / 2.0
        box_width = max(10.0, rect.height() - 8.0)
        for index, part in enumerate(parts):
            if len(parts) == 1:
                center = 0.0
            else:
                center = (-rect.width() / 4.0) + index * line_height
            box = QRectF(
                0.0,
                center - line_height / 2.0,
                box_width,
                line_height,
            )
            elided = metrics.elidedText(part, Qt.ElideRight, int(box_width))
            painter.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, elided)
        painter.restore()


class _NumberItem(QTableWidgetItem):
    """Ячейка с «человеческим» текстом, но сортировкой по числу.

    ``setData(Qt.EditRole, …)`` заставлял Qt рисовать сырое число
    (``27,8788`` вместо ``27.9%``), поэтому число хранится отдельно.
    """

    def __init__(self, text: str, value: float) -> None:
        super().__init__(text)
        self._value = value

    def __lt__(self, other) -> bool:  # noqa: D105
        if isinstance(other, _NumberItem):
            return self._value < other._value
        return super().__lt__(other)


class _SkillItem(QTableWidgetItem):
    """Название навыка в матрице: сортировка в исходном порядке строк."""

    def __init__(self, text: str, order: int) -> None:
        super().__init__(text)
        self._order = order

    def __lt__(self, other) -> bool:  # noqa: D105
        if isinstance(other, _SkillItem):
            return self._order < other._order
        return super().__lt__(other)


class ClassSkillsPage(QWidget):
    """Повторяет Tk-панель `ClassSkillsPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[ClassSkillsRow] = []
        self._matrix: ClassSkillsMatrix | None = None
        self._skill_names: dict[str, str] = {}
        self._graphs_dirty = True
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
                "Навыки класса",
                "Освоение микронавыков учениками класса",
                "fa5s.users",
            )
        )

        filter_card, filters = build_filter_card()

        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(100)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)

        self.year_label = QLabel("")
        self.year_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        filters.addWidget(self.year_label)

        filters.addStretch()
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        filters.addWidget(refresh_btn)

        csv_btn = make_button("Экспорт CSV", "success", "fa5s.file-csv")
        csv_btn.clicked.connect(self._export_csv)
        filters.addWidget(csv_btn)
        outer.addWidget(filter_card)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_students_tab(), "По ученикам")
        self.tabs.addTab(self._build_matrix_tab(), "Сводная таблица")
        self.tabs.addTab(self._build_graphs_tab(), "График")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        outer.addWidget(self.tabs, 1)

    def _build_students_tab(self) -> QWidget:
        table_page = QWidget()
        table_page.setStyleSheet("background: transparent;")
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(10, 10, 10, 10)
        table_layout.setSpacing(6)
        self.table = stats_table(TABLE_HEADERS)
        self.table.setColumnWidth(0, 250)
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(2, 90)
        self.table.setColumnWidth(3, 110)
        self.table.setColumnWidth(4, 110)
        self.table.setColumnWidth(5, 200)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table_stack = QStackedWidget()
        self.table_stack.addWidget(self.table)
        self.table_empty = empty_state("Нет учеников с начатыми навыками")
        self.table_stack.addWidget(self.table_empty)
        self.table_stack.setCurrentIndex(1)
        table_layout.addWidget(self.table_stack, 1)
        self.summary_label = QLabel("")
        self.summary_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        table_layout.addWidget(self.summary_label)
        return table_page

    def _build_matrix_tab(self) -> QWidget:
        matrix_page = QWidget()
        matrix_page.setStyleSheet("background: transparent;")
        matrix_layout = QVBoxLayout(matrix_page)
        matrix_layout.setContentsMargins(10, 10, 10, 10)
        matrix_layout.setSpacing(8)

        controls = FilterBar()
        controls.addWidget(filter_label("Задание:"))
        self.task_combo = QComboBox()
        self.task_combo.setMinimumWidth(110)
        self.task_combo.setFixedHeight(32)
        self.task_combo.setStyleSheet(combo_style())
        self.task_combo.addItem("Все задания", None)
        self.task_combo.currentIndexChanged.connect(self._fill_matrix)
        controls.addWidget(self.task_combo)

        controls.addWidget(filter_label("Порог:"))
        self.threshold_combo = QComboBox()
        self.threshold_combo.setFixedHeight(32)
        self.threshold_combo.setStyleSheet(combo_style())
        self.threshold_combo.setToolTip(
            "Оставить навыки, у которых хотя бы у одного ученика"
            " сформированность не ниже порога"
        )
        self.threshold_combo.addItem("любой", 0)
        for percent in range(10, 90, 10):
            self.threshold_combo.addItem(f"≥ {percent}%", percent)
        self.threshold_combo.currentIndexChanged.connect(self._fill_matrix)
        controls.addWidget(self.threshold_combo)

        controls.addWidget(filter_label("Поиск:"))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("навык или ID")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedHeight(32)
        self.search_edit.setMinimumWidth(170)
        self.search_edit.setStyleSheet(_entry_style())
        self.search_edit.textChanged.connect(self._fill_matrix)
        controls.addWidget(self.search_edit)

        self.active_check = QCheckBox("Только учеников с прогрессом")
        self.active_check.setStyleSheet(checkbox_style())
        self.active_check.toggled.connect(self._fill_matrix)
        controls.addWidget(self.active_check)

        self.compact_check = QCheckBox("Сжатый режим")
        self.compact_check.setStyleSheet(checkbox_style())
        self.compact_check.setToolTip(
            "Мелкий шрифт, вертикальные подписи учеников — весь класс влезает"
            " по ширине экрана"
        )
        self.compact_check.toggled.connect(self._apply_compact)
        controls.addWidget(self.compact_check)

        matrix_layout.addWidget(controls)

        self.matrix_table = stats_table(["Навык"])
        self.matrix_table.setHorizontalHeader(_MatrixHeader(self.matrix_table))
        self.matrix_table.horizontalHeader().setMinimumSectionSize(24)
        self._base_header_font = QFont(self.matrix_table.horizontalHeader().font())
        self._base_row_height = self.matrix_table.verticalHeader().defaultSectionSize()
        self._base_min_row_height = (
            self.matrix_table.verticalHeader().minimumSectionSize()
        )

        self.matrix_stack = QStackedWidget()
        self.matrix_stack.addWidget(self.matrix_table)
        self.matrix_empty = empty_state("Нет навыков с прогрессом")
        self.matrix_stack.addWidget(self.matrix_empty)
        self.matrix_stack.setCurrentIndex(1)
        matrix_layout.addWidget(self.matrix_stack, 1)
        self.matrix_summary = QLabel("")
        self.matrix_summary.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        matrix_layout.addWidget(self.matrix_summary)
        return matrix_page

    def _build_graphs_tab(self) -> QWidget:
        graphs_page = QWidget()
        graphs_page.setStyleSheet("background: transparent;")
        graphs_layout = QVBoxLayout(graphs_page)
        graphs_layout.setContentsMargins(10, 10, 10, 10)
        graphs_layout.setSpacing(8)
        self.graphs_scroll = QScrollArea()
        self.graphs_scroll.setWidgetResizable(True)
        self.graphs_scroll.setFrameShape(QFrame.NoFrame)
        self.graphs_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        self.graphs_holder = QWidget()
        self.graphs_holder.setStyleSheet("background: transparent;")
        self.graphs_layout = QVBoxLayout(self.graphs_holder)
        self.graphs_layout.setContentsMargins(0, 0, 0, 0)
        self.graphs_layout.setSpacing(10)
        self.graphs_scroll.setWidget(self.graphs_holder)
        graphs_layout.addWidget(self.graphs_scroll, 1)
        return graphs_page

    def _on_tab_changed(self, index: int) -> None:
        if index == 1 and self.compact_check.isChecked():
            QTimer.singleShot(0, self._fit_matrix_layout)
        elif index == 2 and self._graphs_dirty:
            self._draw_histogram()

    def showEvent(self, event) -> None:  # noqa: D105
        super().showEvent(event)
        if self.compact_check.isChecked():
            QTimer.singleShot(0, self._fit_matrix_layout)

    # ---------------------------------------------------------------- data
    def _init_defaults(self) -> None:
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
        self.refresh()

    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        year = str(getattr(_state, "current_academic_year", "") or "").strip()
        self.year_label.setText(
            f"Учебный год: {year}" if year else "Учебный год: все (не задан)"
        )
        if not klass or klass == "Нет данных":
            self._set_empty("Класс не выбран")
            return
        try:
            self._rows = load_class_skills(db_path(), klass, year or None)
            self._matrix = load_class_skills_matrix(db_path(), klass, year or None)
            self._skill_names = load_skill_names(db_path())
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить навыки:\n{exc}")
            return

        if not self._rows:
            self._set_empty("В классе нет учеников с начатыми навыками")
            return
        self._fill_table()
        self._fill_task_filter()
        self._fill_matrix()
        self._graphs_dirty = True
        if self.tabs.currentIndex() == 2:
            self._draw_histogram()

    def _set_empty(self, text: str) -> None:
        self._rows = []
        self._matrix = None
        self._graphs_dirty = False
        self.table.setRowCount(0)
        self.table_empty.setText(text)
        self.table_stack.setCurrentIndex(1)
        self.summary_label.setText("")
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem("Все задания", None)
        self.task_combo.blockSignals(False)
        self.matrix_table.setRowCount(0)
        self.matrix_table.setColumnCount(1)
        self.matrix_empty.setText(text)
        self.matrix_stack.setCurrentIndex(1)
        self.matrix_summary.setText("")
        self._clear(self.graphs_layout)
        self.graphs_layout.addWidget(empty_state(text))
        self.graphs_layout.addStretch()

    def _clear(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    # --------------------------------------------------------------- render
    def _fill_table(self) -> None:
        table = self.table
        self.table_stack.setCurrentIndex(0)
        table.setSortingEnabled(False)
        table.setRowCount(len(self._rows))
        for row_index, row in enumerate(self._rows):
            values = (
                (row.fio, None),
                (str(row.level), row.level),
                (f"{row.avg_grade:.1f}", row.avg_grade),
                (str(row.mastered), row.mastered),
                (str(row.in_progress), row.in_progress),
                (f"{row.avg_percent:.1f}%", row.avg_percent),
            )
            for column, (text, numeric) in enumerate(values):
                item = (
                    _NumberItem(text, float(numeric))
                    if numeric is not None
                    else QTableWidgetItem(text)
                )
                if column == 0:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                table.setItem(row_index, column, item)
        table.resizeRowsToContents()
        table.setSortingEnabled(True)
        fit_table_columns(table, min_width=70, max_width=340, fill_column=0)
        self.summary_label.setText(
            f"Всего учеников с начатыми навыками: {len(self._rows)}"
        )

    def _fill_task_filter(self) -> None:
        """Список номеров заданий, встречающихся в матрице класса."""
        current = self.task_combo.currentData()
        types = (
            sorted({skill.task_type for skill in self._matrix.skills})
            if self._matrix
            else []
        )
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem("Все задания", None)
        for task_type in types:
            self.task_combo.addItem(f"Задание №{task_type}", task_type)
        index = self.task_combo.findData(current)
        self.task_combo.setCurrentIndex(max(0, index))
        self.task_combo.blockSignals(False)

    def _filtered_matrix(self) -> tuple[list[ClassSkillRow], list[int]]:
        """Строки и столбцы матрицы после применения фильтров."""
        matrix = self._matrix
        if matrix is None or not matrix.skills or not matrix.students:
            return [], []
        task_type = self.task_combo.currentData()
        threshold = float(self.threshold_combo.currentData() or 0) / 100.0
        query = self.search_edit.text().strip().lower()
        rows: list[ClassSkillRow] = []
        for skill in matrix.skills:
            if task_type is not None and skill.task_type != task_type:
                continue
            if (
                query
                and query not in skill.skill_name.lower()
                and query not in skill.skill_id
            ):
                continue
            if skill.best + 1e-9 < threshold:
                continue
            rows.append(skill)
        if self.active_check.isChecked():
            columns = [
                index
                for index in range(len(matrix.students))
                if any(skill.values[index] > 0 for skill in rows)
            ]
        else:
            columns = list(range(len(matrix.students)))
        return rows, columns

    def _fill_matrix(self) -> None:
        matrix = self._matrix
        if matrix is None or not matrix.skills or not matrix.students:
            self.matrix_table.setRowCount(0)
            self.matrix_table.setColumnCount(1)
            self.matrix_empty.setText("Нет навыков с прогрессом")
            self.matrix_stack.setCurrentIndex(1)
            self.matrix_summary.setText("")
            return

        rows, columns = self._filtered_matrix()
        if not rows or not columns:
            self.matrix_table.setRowCount(0)
            self.matrix_table.setColumnCount(1)
            self.matrix_empty.setText("По выбранным фильтрам ничего не найдено")
            self.matrix_stack.setCurrentIndex(1)
            self.matrix_summary.setText("")
            return

        table = self.matrix_table
        self.matrix_stack.setCurrentIndex(0)
        table.setSortingEnabled(False)
        table.clear()
        table.setColumnCount(len(columns) + 1)
        table.setHorizontalHeaderLabels(
            ["Навык", *[matrix.students[index] for index in columns]]
        )
        for column in range(1, table.columnCount()):
            header_item = table.horizontalHeaderItem(column)
            if header_item is not None:
                header_item.setToolTip(header_item.text())
        table.setRowCount(len(rows))
        for row_index, skill in enumerate(rows):
            name = " ".join(str(skill.skill_name).split())
            name_item = _SkillItem(name, row_index)
            name_item.setToolTip(
                f"Навык {skill.skill_id} · задание №{skill.task_type}: {name}"
            )
            table.setItem(row_index, 0, name_item)
            for column, index in enumerate(columns, start=1):
                table.setItem(row_index, column, _MatrixItem(skill.values[index]))
        if not self.compact_check.isChecked():
            table.resizeRowsToContents()
        table.resizeColumnsToContents()
        self._fit_matrix_layout()
        table.setSortingEnabled(True)
        table.horizontalHeader().setSortIndicator(0, Qt.AscendingOrder)
        self.matrix_summary.setText(
            f"Навыков: {len(rows)} из {len(matrix.skills)}"
            f" · учеников: {len(columns)} из {len(matrix.students)}"
            " · заливка: красный → жёлтый → зелёный"
        )
        if self.compact_check.isChecked():
            QTimer.singleShot(0, self._fit_matrix_layout)

    def _fit_matrix_layout(self) -> None:
        """Ширина колонок и высота строк; в сжатом режиме — под экран."""
        table = self.matrix_table
        if table.rowCount() == 0:
            return
        compact = self.compact_check.isChecked()
        if not compact:
            header = table.horizontalHeader()
            metrics = QFontMetrics(header.font())
            table.setColumnWidth(0, 420)
            for column in range(1, table.columnCount()):
                item = table.horizontalHeaderItem(column)
                name = item.text() if item is not None else ""
                # Фамилия с именем не должна обрезаться: колонка растёт по
                # фактической ширине подписи (с разумным потолком, чтобы
                # таблица не расползлась на километр).
                table.setColumnWidth(
                    column,
                    max(90, min(340, metrics.horizontalAdvance(name) + 40)),
                )
            table.verticalHeader().setDefaultSectionSize(self._base_row_height)
            return

        # Сжатый режим: подписи учеников вертикально, колонки делят ширину окна.
        students = max(1, table.columnCount() - 1)
        skill_width = 300
        viewport_width = table.viewport().width()
        per = (viewport_width - skill_width - 2) // students
        per = max(28, min(64, per))
        table.setColumnWidth(0, skill_width)
        for column in range(1, table.columnCount()):
            table.setColumnWidth(column, per)
        self._fit_compact_header()
        self._fit_matrix_rows()

    def _fit_compact_header(self) -> None:
        """Высота шапки по самой длинной подписи — иначе фамилии обрезаются."""
        table = self.matrix_table
        header = table.horizontalHeader()
        metrics = QFontMetrics(header.font())
        longest = 0
        for column in range(1, table.columnCount()):
            item = table.horizontalHeaderItem(column)
            if item is not None:
                longest = max(longest, metrics.horizontalAdvance(item.text()))
        header.setFixedHeight(max(96, min(280, longest + 28)))

    def _fit_matrix_rows(self) -> None:
        """Сжатый режим: высота строк, чтобы все навыки влезли по вертикали."""
        table = self.matrix_table
        if not self.compact_check.isChecked() or table.rowCount() == 0:
            return
        available = table.viewport().height()
        if available <= 0:
            return
        height = max(10, min(24, (available - 2) // table.rowCount()))
        table.verticalHeader().setMinimumSectionSize(9)
        for row in range(table.rowCount()):
            table.setRowHeight(row, height)

    def _apply_compact(self) -> None:
        """Переключает мелкий/обычный шрифт и вертикальные подписи учеников."""
        compact = self.compact_check.isChecked()
        table = self.matrix_table
        header = table.horizontalHeader()
        if compact:
            table.setStyleSheet(
                table_style()
                + "QTableWidget { font-size: 9px; }"
                + "QTableWidget::item { padding: 0px 1px; }"
            )
            header_font = QFont(self._base_header_font)
            header_font.setPixelSize(8)
            header_font.setBold(True)
            header.setFont(header_font)
            header.setFixedHeight(96)
            table.verticalHeader().setVisible(False)
        else:
            table.setStyleSheet(table_style())
            header.setFont(QFont(self._base_header_font))
            header.setMinimumHeight(0)
            header.setMaximumHeight(16_777_215)
            table.verticalHeader().setVisible(False)
            table.verticalHeader().setMinimumSectionSize(self._base_min_row_height)
            table.verticalHeader().setDefaultSectionSize(self._base_row_height)
        header.set_vertical_text(compact)
        self._fill_matrix()

    def resizeEvent(self, event) -> None:  # noqa: D105
        super().resizeEvent(event)
        if getattr(self, "compact_check", None) is not None and (
            self.compact_check.isChecked()
        ):
            self._fit_matrix_layout()

    def _export_csv(self) -> None:
        """Экспорт активной вкладки в CSV."""
        index = self.tabs.currentIndex()
        if index == 1:
            self._export_matrix_csv()
        elif index == 2:
            self._export_skill_summary_csv()
        else:
            self._export_students_csv()

    def _save_csv(
        self, default_name: str, headers: list[str], rows: list[list]
    ) -> None:
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        import csv

        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить CSV", default_name, "CSV files (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                writer.writerows(rows)
            QMessageBox.information(self, "Успех", f"Данные экспортированы в:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка экспорта:\n{exc}")

    def _export_students_csv(self) -> None:
        """Сводка по ученикам (вкладка «По ученикам»)."""
        if not self._rows:
            QMessageBox.warning(self, "Внимание", "Нет данных для экспорта")
            return
        rows = [
            [
                row.fio,
                row.level,
                f"{row.avg_grade:.1f}",
                row.mastered,
                row.in_progress,
                f"{row.avg_percent:.1f}%",
            ]
            for row in self._rows
        ]
        self._save_csv(
            f"class_skills_{self.class_combo.currentText().strip()}.csv",
            TABLE_HEADERS,
            rows,
        )

    def _export_matrix_csv(self) -> None:
        """Сводная матрица «навык × ученик» (только видимое после фильтров)."""
        matrix = self._matrix
        rows, columns = self._filtered_matrix()
        if matrix is None or not rows or not columns:
            QMessageBox.warning(self, "Внимание", "Нет данных для экспорта")
            return
        data = [
            [
                skill.skill_name,
                *[f"{skill.values[index] * 100:.0f}%" for index in columns],
            ]
            for skill in rows
        ]
        self._save_csv(
            f"class_skills_matrix_{self.class_combo.currentText().strip()}.csv",
            ["Навык", *[matrix.students[index] for index in columns]],
            data,
        )

    def _export_skill_summary_csv(self) -> None:
        """Сводка по навыкам (вкладка «График»)."""
        skill_data = self._skill_progress()
        if not skill_data:
            QMessageBox.warning(self, "Внимание", "Нет данных для экспорта")
            return
        rows = [
            [
                item["id"],
                item["name"],
                f"{item['progress']:.1f}%",
                item["count"],
            ]
            for item in skill_data
        ]
        self._save_csv(
            f"class_skills_by_skill_{self.class_combo.currentText().strip()}.csv",
            ["ID навыка", "Навык", "Средний прогресс", "Учеников"],
            rows,
        )

    def _skill_progress(self) -> list[dict]:
        """Средний прогресс по навыкам (ученики с прогрессом > 0)."""
        skill_data = []
        for skill_id in sorted(self._skill_names.keys()):
            total = 0.0
            count = 0
            for row in self._rows:
                value = row.skills.get(skill_id)
                if value is not None and value > 0:
                    total += value
                    count += 1
            if count > 0:
                skill_data.append(
                    {
                        "id": skill_id,
                        "name": self._skill_names[skill_id],
                        "progress": total / count * 100,
                        "count": count,
                    }
                )
        return skill_data

    def _draw_histogram(self) -> None:
        self._clear(self.graphs_layout)

        skill_data = self._skill_progress()
        if not skill_data:
            self._graphs_dirty = False
            self.graphs_layout.addWidget(empty_state("Нет навыков с прогрессом > 0"))
            self.graphs_layout.addStretch()
            return

        progress_values = [item["progress"] for item in skill_data]
        colormap = None
        try:
            from matplotlib import colormaps

            colormap = colormaps.get_cmap("RdYlGn")
        except Exception:
            colormap = None
        colors = (
            [colormap(p / 100) for p in progress_values]
            if colormap is not None
            else Theme.PRIMARY
        )

        fig, canvas = make_figure()
        fig_height = max(5.0, len(skill_data) * 0.22 + 1.5)
        fig.set_size_inches(11, fig_height)
        ax = fig.add_subplot(111)
        bars = ax.barh(
            range(len(skill_data)),
            progress_values,
            height=0.8,
            color=colors,
            edgecolor="white",
            linewidth=0.5,
        )
        # Ручные подписи и отступы вместо Tick-объектов/tight_layout:
        # на 90+ навыках это была самая дорогая часть построения.
        ax.set_yticks([])
        ax.set_ylim(-0.5, len(skill_data) - 0.5)
        for index, item in enumerate(skill_data):
            ax.text(
                -0.01,
                index,
                truncate_label(item["name"], 38),
                transform=ax.get_yaxis_transform(),
                ha="right",
                va="center",
                fontsize=8,
            )
        ax.set_xlabel("Средний прогресс (%)", fontsize=10, fontweight="bold")
        ax.set_xlim(0, 115)  # запас справа под подписи значений
        for index, (bar, value, item) in enumerate(
            zip(bars, progress_values, skill_data)
        ):
            ax.text(
                value + 1,
                index,
                f"{value:.1f}% ({item['count']} уч.)",
                va="center",
                fontsize=7,
                fontweight="bold",
            )
        polish_axes(ax, grid_axis="x", labelsize=9)
        ax.spines["bottom"].set_visible(False)
        ax.tick_params(axis="x", labelbottom=False)
        fig.subplots_adjust(left=0.36, right=0.99, top=0.98, bottom=0.03)

        card = ChartCard(
            "Прогресс по микронавыкам",
            "fa5s.chart-bar",
            f"{len(skill_data)} навыков класса",
        )
        card.addWidget(canvas)
        canvas.setFixedHeight(int(fig_height * 100) + 20)
        self.graphs_layout.addWidget(card)
        self.graphs_layout.addStretch()
        self._graphs_dirty = False


__all__ = ["ClassSkillsPage"]
