"""Qt-страница «Навыки класса».

Повторяет Tk-панель ``app/skills/class_panel.py`` в объёме MVP:
таблица освоения микронавыков учениками класса и столбчатая
диаграмма среднего прогресса. Сортировка кликом и CSV — позже.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHeaderView,
    QLabel,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.stats import scope
from app.stats.data.skills import ClassSkillsRow, load_class_skills, load_skill_names
from app.ui_qt.design.charts import ChartCard, polish_axes, truncate_label
from app.ui_qt.design.widgets import fit_table_columns, page_background, make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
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


class ClassSkillsPage(QWidget):
    """Повторяет Tk-панель `ClassSkillsPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[ClassSkillsRow] = []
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

        self.graphs_btn = make_button("График", "primary", "fa5s.chart-bar")
        self.graphs_btn.clicked.connect(self._toggle_view)
        filters.addWidget(self.graphs_btn)
        outer.addWidget(filter_card)

        self.body = QStackedWidget()
        outer.addWidget(self.body, 1)

        # Вид 0: таблица
        table_page = QWidget()
        table_page.setStyleSheet("background: transparent;")
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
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
        self.table_empty = empty_state(
            "Нет учеников с начатыми навыками"
        )
        self.table_stack.addWidget(self.table_empty)
        self.table_stack.setCurrentIndex(1)
        table_layout.addWidget(self.table_stack, 1)
        self.summary_label = QLabel("")
        self.summary_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        table_layout.addWidget(self.summary_label)
        self.body.addWidget(table_page)

        # Вид 1: гистограмма по навыкам
        graphs_page = QWidget()
        graphs_page.setStyleSheet("background: transparent;")
        graphs_layout = QVBoxLayout(graphs_page)
        graphs_layout.setContentsMargins(0, 0, 0, 0)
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
        self.body.addWidget(graphs_page)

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
            self._skill_names = load_skill_names(db_path())
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить навыки:\n{exc}")
            return

        if not self._rows:
            self._set_empty("В классе нет учеников с начатыми навыками")
            return
        self._fill_table()
        self._graphs_dirty = True
        if self.body.currentIndex() == 1:
            self._draw_histogram()

    def _set_empty(self, text: str) -> None:
        self._rows = []
        self._graphs_dirty = False
        self.table.setRowCount(0)
        self.table_empty.setText(text)
        self.table_stack.setCurrentIndex(1)
        self.summary_label.setText("")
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

    def _export_csv(self) -> None:
        """Экспорт сводки навыков в CSV (как в legacy-панели)."""
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        if not self._rows:
            QMessageBox.warning(self, "Внимание", "Нет данных для экспорта")
            return
        import csv

        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить CSV",
            f"class_skills_{self.class_combo.currentText().strip()}.csv",
            "CSV files (*.csv)",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(TABLE_HEADERS)
                for row in self._rows:
                    writer.writerow(
                        [
                            row.fio,
                            row.level,
                            f"{row.avg_grade:.1f}",
                            row.mastered,
                            row.in_progress,
                            f"{row.avg_percent:.1f}%",
                        ]
                    )
            QMessageBox.information(self, "Успех", f"Данные экспортированы в:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка экспорта:\n{exc}")

    def _toggle_view(self) -> None:
        if self.body.currentIndex() == 0:
            self.body.setCurrentIndex(1)
            if self._graphs_dirty:
                self._draw_histogram()
            self.graphs_btn.setText("Показать таблицу")
        else:
            self.body.setCurrentIndex(0)
            self.graphs_btn.setText("График")

    def _draw_histogram(self) -> None:
        self._clear(self.graphs_layout)

        # Средний прогресс по каждому навыку (только ученики с прогрессом > 0).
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
