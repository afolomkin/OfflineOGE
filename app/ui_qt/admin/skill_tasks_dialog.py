"""Qt-диалог «Задания навыка» (замена Tk TaskListWindow).

Показывает задания, привязанные к микронавыку: список + превью
изображения выбранного задания и его ответа.
"""

from __future__ import annotations

import os
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.tasks_repository import resolve_existing_task_path
from app.ui_qt.stats.common import db_path, stats_table
from app.ui_qt.theme import Theme


class SkillTasksDialog(QDialog):
    """Задания, привязанные к микронавыку (список + превью)."""

    def __init__(
        self,
        skill_id: int,
        task_type,
        skill_name: str,
        parent: QWidget | None = None,
        filepath: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Задания навыка: {skill_name}")
        self.resize(1100, 680)
        self.filepath = filepath or _filepath()
        self.tasks: list[dict] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        header = QLabel(f"[Задание {task_type}]  «{skill_name}»")
        header.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        layout.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(10)

        self.table = stats_table(["task_id", "Уровень", "Ответ"])
        self.table.setColumnWidth(0, 90)
        self.table.setColumnWidth(1, 90)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._on_select)
        body.addWidget(self.table, 5)

        right_box = QVBoxLayout()
        self.info_label = QLabel("Выберите задание")
        self.info_label.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_SECONDARY};")
        right_box.addWidget(self.info_label)
        self.preview = QLabel("—")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet(
            f"background: #F8FAFC; border: 1px solid {Theme.BORDER};"
            f"border-radius: 8px; color: {Theme.TEXT_MUTED};"
        )
        self.preview.setMinimumSize(380, 320)
        preview_scroll = QScrollArea()
        preview_scroll.setWidgetResizable(True)
        preview_scroll.setFrameShape(QScrollArea.NoFrame)
        preview_scroll.setWidget(self.preview)
        right_box.addWidget(preview_scroll, 1)
        answer_label = QLabel("Ответ:")
        answer_label.setStyleSheet(f"font-size: 12px; font-weight: bold;")
        right_box.addWidget(answer_label)
        self.answer_value = QLabel("—")
        self.answer_value.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_PRIMARY};")
        self.answer_value.setWordWrap(True)
        right_box.addWidget(self.answer_value)
        body.addLayout(right_box, 5)

        layout.addLayout(body, 1)

        self._load_tasks(skill_id)

    def _load_tasks(self, skill_id: int) -> None:
        try:
            conn = sqlite3.connect(db_path())
            cur = conn.cursor()
            cur.execute(
                "SELECT DISTINCT ts.task_id, t.level, t.answer"
                " FROM task_skills ts LEFT JOIN tasks t ON ts.task_id = t.image_path"
                " WHERE ts.skill_id = ? ORDER BY ts.task_id",
                (skill_id,),
            )
            for task_id, level, answer in cur.fetchall():
                self.tasks.append(
                    {
                        "task_id": task_id,
                        "level": level if level is not None else 0,
                        "answer": answer or "",
                    }
                )
            conn.close()
        except Exception as exc:
            print(f"[SkillTasksDialog] ошибка загрузки: {exc}")

        self.table.setRowCount(len(self.tasks))
        for row, task in enumerate(self.tasks):
            for col, value in enumerate(
                (str(task["task_id"]), str(task["level"]), task["answer"] or "—")
            ):
                item = QTableWidgetItem(value)
                if col < 2:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)
        if self.tasks:
            self.table.selectRow(0)

    def _on_select(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.tasks):
            return
        task = self.tasks[row]
        self.info_label.setText(f"task_id: {task['task_id']} · уровень {task['level']}")
        self.answer_value.setText(task["answer"] or "—")

        relative = resolve_existing_task_path(self.filepath, str(task["task_id"]))
        pixmap = QPixmap()
        if relative:
            image_path = os.path.join(self.filepath, relative.replace("/", os.sep))
            pixmap = QPixmap(image_path)
        if not pixmap.isNull():
            self.preview.setPixmap(
                pixmap.scaled(
                    self.preview.width() - 8,
                    self.preview.height() - 8,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation,
                )
            )
            self.preview.setStyleSheet(
                f"background: #F8FAFC; border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            )
        else:
            self.preview.clear()
            self.preview.setText(f"Изображение не найдено:\n{task['task_id']}")
            self.preview.setStyleSheet(
                f"background: #F8FAFC; border: 1px solid {Theme.BORDER}; border-radius: 8px;"
                f" color: {Theme.TEXT_MUTED};"
            )


def _filepath() -> str:
    from app import _state

    return _state.filepath
