"""Раздел «Использование навыков» центра статистики.

Порт Tk-панели `app/skills/usage_report.py`: использование микронавыков
в базе (сколько заданий привязано), цветовая индикация по отношению к
максимуму, сортировка, экспорт CSV, двойной клик — задания навыка.
"""

from __future__ import annotations

import csv
import os
import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileDialog,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.ui_qt.stats.skill_tasks_dialog import SkillTasksDialog
from app.ui_qt.design.widgets import PageHeader, fit_table_columns, make_button
from app.ui_qt.stats.common import db_path, stats_table
from app.ui_qt.theme import Theme


# Бледный градиент фона строки: доля от максимума (0.0–1.0) → цвет.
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
    """Фон строки таблицы по доле использования (0.0–1.0)."""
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


# Считаются только активные задания: выключенные после импорта остались в
# task_skills, а «сироты» без строки в tasks отсекаются по t.image_path.
QUERY = """
    SELECT s.skill_id, s.skill_name, s.task_type, s.priority,
           COUNT(CASE WHEN t.image_path IS NOT NULL
                       AND COALESCE(t.active, 1) = 1
                      THEN ts.task_id END) as usage_count,
           COALESCE(MIN(CASE WHEN t.image_path IS NOT NULL
                              AND COALESCE(t.active, 1) = 1
                             THEN t.level END), -1) as task_level
    FROM skills s
    LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
    LEFT JOIN tasks t ON ts.task_id = t.image_path
    GROUP BY s.skill_id, s.skill_name, s.task_type, s.priority
    ORDER BY usage_count ASC, s.skill_id ASC
"""

HEADERS = ["ID", "Тип задания", "Название навыка", "Уровень", "Кол-во использований"]


class SkillsUsagePage(QWidget):
    """Отчёт по использованию микронавыков."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db_path()
        self._max_count = 1
        self._rows: list[tuple] = []
        self._build_ui()
        self._load_report()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = PageHeader(
            "Отчёт по использованию микронавыков",
            "Сколько заданий привязано к каждому навыку",
            "fa5s.tags",
        )
        csv_btn = make_button("Экспорт CSV", "success", "fa5s.file-csv")
        csv_btn.clicked.connect(self._export_csv)
        header.layout().addWidget(csv_btn)
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync")
        refresh_btn.clicked.connect(self._load_report)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        hint = QLabel("Двойной клик по навыку — список его заданий")
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)

        self.table = stats_table(HEADERS)
        self.table.setColumnWidth(0, 70)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(3, 90)
        self.table.setColumnWidth(4, 160)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.setSortingEnabled(True)
        self.table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table, 1)

    def _load_report(self) -> None:
        try:
            from app.core.db_pool import read_connection

            with read_connection(self.db, timeout=5.0) as conn:
                cur = conn.cursor()
                cur.execute(QUERY)
                self._rows = cur.fetchall()
        except Exception as exc:
            self._rows = []
            QMessageBox.critical(self, "Ошибка", f"Ошибка загрузки данных: {exc}")

        self._max_count = max((row[4] for row in self._rows), default=1) or 1
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._rows))
        for row_idx, row in enumerate(self._rows):
            skill_id, skill_name, task_type, _priority, usage_count, task_level = row
            values = (
                str(skill_id),
                str(task_type) if task_type else "-",
                skill_name,
                str(task_level) if task_level >= 0 else "-",
                str(usage_count),
            )
            ratio = min(max(usage_count, 0) / max(self._max_count, 1), 1.0)
            bg = _gradient_background(ratio)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col != 2:
                    item.setTextAlignment(Qt.AlignCenter)
                item.setBackground(bg)
                self.table.setItem(row_idx, col, item)
        self.table.setSortingEnabled(True)
        fit_table_columns(self.table, min_width=60, max_width=360, fill_column=2)

    def _on_double_click(self, index) -> None:
        row = index.row()
        id_item = self.table.item(row, 0)
        if id_item is None:
            return
        try:
            skill_id = int(id_item.text())
        except (TypeError, ValueError):
            QMessageBox.warning(self, "Внимание", f"Некорректный ID навыка: {id_item.text()}")
            return
        dialog = SkillTasksDialog(
            skill_id,
            self.table.item(row, 1).text(),
            self.table.item(row, 2).text(),
            self,
            _state.filepath,
        )
        dialog.exec()

    def _export_csv(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self, "Экспорт отчёта", f"skills_usage_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            "CSV files (*.csv);;All files (*.*)",
        )
        if not filename:
            return
        try:
            from app.core.db_pool import read_connection

            with read_connection(self.db, timeout=5.0) as conn:
                cur = conn.cursor()
                cur.execute(QUERY)
                rows = cur.fetchall()
            with open(filename, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(
                    ["ID навыка", "Название", "Тип задания", "Уровень", "Приоритет",
                     "Кол-во использований"]
                )
                for skill_id, skill_name, task_type, priority, usage_count, task_level in rows:
                    writer.writerow(
                        [
                            skill_id, skill_name, task_type,
                            str(task_level) if task_level >= 0 else "-",
                            priority if priority else "-",
                            usage_count,
                        ]
                    )
            QMessageBox.information(self, "Успех", f"Отчёт экспортирован в:\n{filename}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка экспорта: {exc}")
