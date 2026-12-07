"""Qt-диалог «Задания навыка» (замена Tk TaskListWindow).

Показывает задания, привязанные к микронавыку: список + превью
изображения выбранного задания и его ответа.
"""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.task_storage import TaskStorage
from app.ui_qt.design.widgets import (
    Card,
    fit_table_columns,
    make_button,
    page_background,
    remove_window_close_button,
    tint,
)
from app.ui_qt.stats.common import db_path, stats_table
from app.ui_qt.theme import Theme


class _PreviewLabel(QLabel):
    """Превью задания, которое пересчитывает масштаб под свой размер."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source = QPixmap()
        self.setAlignment(Qt.AlignCenter)
        self.setText("—")
        self.setMinimumSize(380, 320)

    def show_pixmap(self, pixmap: QPixmap, missing_text: str) -> None:
        self._source = pixmap
        if pixmap.isNull():
            self.clear()
            self.setText(missing_text)
            return
        self.setText("")
        self._update_pixmap()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_pixmap()

    def _update_pixmap(self) -> None:
        if self._source.isNull():
            return
        target = self.size() - QSize(16, 16)
        if target.width() < 10 or target.height() < 10:
            return
        self.setPixmap(
            self._source.scaled(
                target, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )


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
        remove_window_close_button(self)
        self.resize(1100, 680)
        self.filepath = filepath or _filepath()
        self.tasks: list[dict] = []

        page_background(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header(task_type, skill_name))

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(body)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        table_card = Card(margins=(10, 10, 10, 10), spacing=0)
        self.table = stats_table(["task_id", "Уровень", "Ответ"])
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(1, 90)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.itemSelectionChanged.connect(self._on_select)
        table_card.body.addWidget(self.table)
        layout.addWidget(table_card, 5)

        right_card = Card(margins=(14, 12, 14, 12), spacing=8)
        preview_title = QLabel("Просмотр задания")
        preview_title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        right_card.body.addWidget(preview_title)

        self.info_label = QLabel("Выберите задание")
        self.info_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        right_card.body.addWidget(self.info_label)

        self.preview = _PreviewLabel()
        self._apply_preview_qss(Theme.TEXT_MUTED)
        preview_scroll = QScrollArea()
        preview_scroll.setWidgetResizable(True)
        preview_scroll.setFrameShape(QScrollArea.NoFrame)
        preview_scroll.setStyleSheet("background: transparent;")
        preview_scroll.setWidget(self.preview)
        right_card.body.addWidget(preview_scroll, 1)

        answer_caption = QLabel("Правильный ответ")
        answer_caption.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
            f"color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        right_card.body.addWidget(answer_caption)
        self.answer_value = QLabel("—")
        self.answer_value.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        self.answer_value.setWordWrap(True)
        right_card.body.addWidget(self.answer_value)
        layout.addWidget(right_card, 5)

        root.addWidget(body, 1)

        self._load_tasks(skill_id)

    def _build_header(self, task_type, skill_name: str) -> QWidget:
        bar = QFrame()
        bar.setObjectName("skill-header")
        bar.setFixedHeight(60)
        bar.setStyleSheet(
            f"QFrame#skill-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 16, 0)
        layout.setSpacing(12)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel(f"[Задание {task_type}]  «{skill_name}»")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        text.addWidget(title)
        subtitle = QLabel("Задания, привязанные к микронавыку")
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(subtitle)
        layout.addLayout(text)
        layout.addStretch()

        close_btn = make_button("Закрыть", "secondary", "fa5s.times")
        close_btn.clicked.connect(self.reject)
        layout.addWidget(close_btn)
        return bar

    def _apply_preview_qss(self, color: str) -> None:
        self.preview.setStyleSheet(
            f"background-color: {tint(Theme.PRIMARY, 0.03)};"
            f"border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_MD}px; color: {color};"
        )

    def _load_tasks(self, skill_id: int) -> None:
        try:
            from app.core.db_pool import read_connection

            with read_connection(db_path(), timeout=5.0) as conn:
                cur = conn.cursor()
                # Выключенные задания и «сироты» из task_skills не показываем:
                # сейчас это старые задания, оставшиеся после импорта.
                cur.execute(
                    "SELECT DISTINCT ts.task_id, t.level, t.answer"
                    " FROM task_skills ts LEFT JOIN tasks t ON ts.task_id = t.image_path"
                    " WHERE ts.skill_id = ?"
                    "   AND t.image_path IS NOT NULL AND COALESCE(t.active, 1) = 1"
                    " ORDER BY ts.task_id",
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
        fit_table_columns(self.table, min_width=70, max_width=260, fill_column=2)
        if self.tasks:
            self.table.selectRow(0)

    def _on_select(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.tasks):
            return
        task = self.tasks[row]
        self.info_label.setText(f"task_id: {task['task_id']} · уровень {task['level']}")
        self.answer_value.setText(task["answer"] or "—")

        image_path = TaskStorage(self.filepath).resolve_abs(str(task["task_id"]))
        pixmap = QPixmap(image_path) if image_path else QPixmap()
        self.preview.show_pixmap(
            pixmap, f"Изображение не найдено:\n{task['task_id']}"
        )
        self._apply_preview_qss(
            Theme.TEXT_PRIMARY if not pixmap.isNull() else Theme.TEXT_MUTED
        )


def _filepath() -> str:
    from app import _state

    return _state.filepath
