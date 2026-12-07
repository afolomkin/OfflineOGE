"""Раздел «Проблемные микронавыки» центра статистики.

Порт Tk-панели `app/skills/low_coverage.py`: навыки с малым количеством
заданий (порог задаётся), фильтр «только проблемные», сводка, экспорт
CSV, двойной клик — задания навыка.
"""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QLabel,
    QMessageBox,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.ui_qt.stats.skill_tasks_dialog import SkillTasksDialog
from app.ui_qt.design.widgets import (
    PageHeader,
    build_filter_card,
    filter_label,
    fit_table_columns,
    make_button,
)
from app.ui_qt.stats.common import (
    checkbox_style,
    combo_style,
    db_path,
    stats_table,
)
from app.ui_qt.theme import Theme


# Бледный градиент фона строки: доля от порога (0.0–1.0) → цвет.
# Раньше за ним ходили в удалённую легаси-тему, из-за чего Qt-раздел тянул
# весь стек ради одной функции. Формула и остановки взяты оттуда без
# изменений — цвет строки обязан совпадать с прежним.
_GRADIENT_STOPS = (
    (0.0, (250, 251, 252)),
    (0.35, (246, 248, 250)),
    (0.70, (240, 242, 246)),
    (1.0, (232, 235, 240)),
)


def _gradient_background(ratio: float) -> QColor:
    """Фон строки таблицы по доле покрытия (0.0–1.0)."""
    try:
        ratio = max(0.0, min(1.0, float(ratio)))
    except (TypeError, ValueError):
        ratio = 0.0
    for index in range(len(_GRADIENT_STOPS) - 1):
        left_pos, left_rgb = _GRADIENT_STOPS[index]
        right_pos, right_rgb = _GRADIENT_STOPS[index + 1]
        if ratio <= right_pos:
            span = right_pos - left_pos
            factor = 0.0 if span <= 0 else (ratio - left_pos) / span
            return QColor(
                *(
                    int(round(left + (right - left) * factor))
                    for left, right in zip(left_rgb, right_rgb)
                )
            )
    return QColor(232, 235, 240)


HEADERS = ["Кол-во заданий", "ID", "Тип задания", "Название навыка", "Приоритет"]

# В покрытие считаются только активные задания: выключенные (active = 0)
# остались в базе после импорта, а «сироты» без строки в tasks отсекаются
# проверкой t.image_path IS NOT NULL (иначе COALESCE вернул бы 1).
FETCH_QUERY = """
    SELECT s.skill_id, s.task_type, s.skill_name, s.priority,
           COUNT(CASE WHEN t.image_path IS NOT NULL
                       AND COALESCE(t.active, 1) = 1
                      THEN ts.task_id END) AS task_count
    FROM skills s
    LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
    LEFT JOIN tasks t ON t.image_path = ts.task_id
    GROUP BY s.skill_id, s.task_type, s.skill_name, s.priority
    ORDER BY task_count ASC, s.task_type ASC, s.skill_id ASC
"""


class SkillsCoveragePage(QWidget):
    """Навыки с малым количеством заданий (покрытие заданиями)."""

    MAX_TASKS = 5

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db_path()
        self._rows: list[tuple] = []
        self._build_ui()
        self._load_report()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = PageHeader(
            "Проблемные микронавыки",
            "Навыки с малым числом привязанных заданий",
            "fa5s.exclamation-triangle",
        )
        csv_btn = make_button("Экспорт CSV", "success", "fa5s.file-csv")
        csv_btn.clicked.connect(self._export_csv)
        header.layout().addWidget(csv_btn)
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync")
        refresh_btn.clicked.connect(self._load_report)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        filter_frame, filters = build_filter_card()
        filters.addWidget(filter_label("Не более заданий:"))
        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(0, 99)
        self.threshold_spin.setValue(self.MAX_TASKS)
        self.threshold_spin.setStyleSheet(combo_style())
        self.threshold_spin.setFixedWidth(80)
        self.threshold_spin.valueChanged.connect(lambda _v: self._load_report())
        filters.addWidget(self.threshold_spin)
        self.only_problem_check = QCheckBox("Показывать только проблемные")
        self.only_problem_check.setChecked(True)
        self.only_problem_check.setStyleSheet(checkbox_style())
        self.only_problem_check.toggled.connect(lambda _v: self._load_report())
        filters.addWidget(self.only_problem_check)
        self.summary_label = QLabel("")
        self.summary_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        filters.addWidget(self.summary_label)
        layout.addWidget(filter_frame)

        self.table = stats_table(HEADERS)
        self.table.setColumnWidth(0, 140)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(2, 120)
        self.table.setColumnWidth(4, 120)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Interactive)
        self.table.setSortingEnabled(True)
        self.table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table, 1)

    def _fetch_rows(self) -> list[tuple]:
        from app.core.db_pool import read_connection

        with read_connection(self.db, timeout=5.0) as conn:
            cur = conn.cursor()
            cur.execute(FETCH_QUERY)
            return cur.fetchall()

    def _load_report(self) -> None:
        max_tasks = self.threshold_spin.value()
        try:
            self._rows = self._fetch_rows()
        except Exception as exc:
            self._rows = []
            QMessageBox.critical(self, "Ошибка", f"Ошибка загрузки данных: {exc}")
            return

        problem_rows = [row for row in self._rows if row[4] <= max_tasks]
        display_rows = problem_rows if self.only_problem_check.isChecked() else self._rows
        without_tasks = sum(1 for row in self._rows if row[4] == 0)
        self.summary_label.setText(
            f"Всего навыков: {len(self._rows)} | Без заданий: {without_tasks} | "
            f"Не более {max_tasks}: {len(problem_rows)}"
        )

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(display_rows))
        denominator = max_tasks if max_tasks > 0 else 1
        for row_idx, (skill_id, task_type, skill_name, priority, task_count) in enumerate(display_rows):
            values = (
                str(task_count),
                str(skill_id),
                str(task_type) if task_type else "-",
                skill_name,
                priority if priority else "-",
            )
            ratio = min(max(task_count, 0) / denominator, 1.0)
            bg = _gradient_background(ratio)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col != 3:
                    item.setTextAlignment(Qt.AlignCenter)
                item.setBackground(bg)
                self.table.setItem(row_idx, col, item)
        self.table.setSortingEnabled(True)
        fit_table_columns(self.table, min_width=60, max_width=360, fill_column=3)

    def _on_double_click(self, index) -> None:
        row = index.row()
        id_item = self.table.item(row, 1)
        if id_item is None:
            return
        try:
            skill_id = int(id_item.text())
        except (TypeError, ValueError):
            QMessageBox.warning(self, "Внимание", f"Некорректный ID навыка: {id_item.text()}")
            return
        dialog = SkillTasksDialog(
            skill_id,
            self.table.item(row, 2).text(),
            self.table.item(row, 3).text(),
            self,
            _state.filepath,
        )
        dialog.exec()

    def _export_csv(self) -> None:
        max_tasks = self.threshold_spin.value()
        filename, _ = QFileDialog.getSaveFileName(
            self, "Экспорт отчёта", f"low_coverage_skills_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            "CSV files (*.csv);;All files (*.*)",
        )
        if not filename:
            return
        try:
            rows = self._fetch_rows()
            if self.only_problem_check.isChecked():
                rows = [row for row in rows if row[4] <= max_tasks]
            with open(filename, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(HEADERS)
                for skill_id, task_type, skill_name, priority, task_count in rows:
                    writer.writerow(
                        [task_count, skill_id,
                         task_type if task_type else "-", skill_name,
                         priority if priority else "-"]
                    )
            QMessageBox.information(self, "Успех", f"Отчёт экспортирован в:\n{filename}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка экспорта: {exc}")
