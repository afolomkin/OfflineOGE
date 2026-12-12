"""Диалог «Разбор теста» в кабинете ученика.

Показывает задания конкретного теста: что решено, что нет, сколько
времени заняло и пользовался ли ученик теорией. По выбранному заданию
можно открыть картинку, теорию и сразу начать тренировку этого номера.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core import test_history_repo
from app.core.error_log import log_ui_error
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_answer_map
from app.ui_qt.design.widgets import Card, build_header, make_button
from app.ui_qt.stats.common import open_file, stats_table, summary_chip
from app.ui_qt.theme import Theme


THEORY_EXTENSIONS = (".jpg", ".jpeg", ".png")


def _format_day(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return value or "—"


def _format_seconds(value) -> str:
    """Время задания в записи хранится как «1.34» (секунды)."""
    text = str(value or "").strip().replace(",", ".")
    if not text:
        return "—"
    try:
        seconds = float(text)
    except ValueError:
        return text
    if seconds < 60:
        return f"{seconds:.1f} с".replace(".", ",")
    minutes = int(seconds // 60)
    rest = int(seconds % 60)
    return f"{minutes}:{rest:02d}"


def _load_record(filepath: str, student_id: int, test_id: int) -> dict | None:
    """Находит запись теста. Ошибку чтения caller пишет в журнал."""
    db_path = os.path.join(filepath, "database.db")
    for record in test_history_repo.iter_records(
        db_path, student_id=int(student_id)
    ):
        if int(record.get("id") or 0) == int(test_id):
            return record
    return None


class TestReviewDialog(QDialog):
    """Разбор одного теста с переходом в тренировку."""

    practice_requested = Signal(int)
    practice_mistakes_requested = Signal(list)

    def __init__(
        self,
        student_id: int,
        test_id: int,
        filepath: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._filepath = filepath
        self._load_error = False
        try:
            self._record = _load_record(filepath, student_id, test_id)
        except Exception as exc:  # noqa: BLE001 — диалог должен открыться
            self._record = None
            self._load_error = True
            log_ui_error("Не удалось прочитать результат теста для разбора", exc)
        self._tasks: list[dict] = []
        self._active_number = 0
        self._theory_cache: dict[int, str] = {}
        self.setWindowTitle("Разбор теста")
        self.setMinimumSize(920, 700)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        self.setStyleSheet(f"QDialog {{ background-color: {Theme.BG_BASE}; }}")
        self._build_ui()
        self._fill_data()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 12)
        outer.setSpacing(10)

        self.header = build_header(
            "Разбор теста",
            "Ошибки, время и теория по каждому заданию",
            "fa5s.search",
        )
        close_top = make_button("Закрыть", "ghost", "fa5s.times", 32)
        close_top.clicked.connect(self.reject)
        self.header.layout().addWidget(close_top)
        outer.addWidget(self.header)

        self.meta = QLabel("")
        self.meta.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        outer.addWidget(self.meta)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_score, self.chip_score_val = summary_chip("Балл", "—")
        self.chip_grade, self.chip_grade_val = summary_chip("Оценка", "—")
        self.chip_time, self.chip_time_val = summary_chip("Время", "—")
        self.chip_theory, self.chip_theory_val = summary_chip(
            "Теория", "—", Theme.INFO
        )
        for chip in (
            self.chip_score,
            self.chip_grade,
            self.chip_time,
            self.chip_theory,
        ):
            chips.addWidget(chip)
        chips.addStretch()
        outer.addLayout(chips)

        self.table = stats_table(["№", "Результат", "Ответ", "Правильный", "Время", "Теория"])
        self.table.setMinimumHeight(190)
        self.table.itemSelectionChanged.connect(self._on_select)
        outer.addWidget(self.table, 3)

        preview = Card(margins=(14, 12, 14, 12), spacing=8)
        row = QHBoxLayout()
        row.setSpacing(12)

        self.image_label = QLabel("Выберите задание")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setFixedSize(380, 260)
        self.image_label.setStyleSheet(
            f"background-color: {Theme.BG_PANEL};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 10px;"
            f" color: {Theme.TEXT_TERTIARY}; font-size: 12px;"
        )
        row.addWidget(self.image_label)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(6)
        self.task_title = QLabel("Задание")
        self.task_title.setStyleSheet(
            f"font-size: 16px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.addWidget(self.task_title)
        self.task_result = QLabel("")
        self.task_result.setStyleSheet(
            f"font-size: 13px; font-weight: 600; background: transparent;"
        )
        info.addWidget(self.task_result)
        self.task_detail = QLabel("")
        self.task_detail.setWordWrap(True)
        self.task_detail.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        info.addWidget(self.task_detail)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.theory_btn = make_button(
            "Показать теорию", "secondary", "fa5s.book-open", 32
        )
        self.theory_btn.clicked.connect(self._open_theory)
        buttons.addWidget(self.theory_btn)
        self.practice_btn = make_button(
            "Потренировать", "primary", "fa5s.dumbbell", 32
        )
        self.practice_btn.clicked.connect(self._practice_active)
        buttons.addWidget(self.practice_btn)
        self.mistakes_btn = make_button(
            "Тренировать ошибки", "secondary", "fa5s.exclamation-triangle", 32
        )
        self.mistakes_btn.setToolTip("Начать тренировку с первого нерешённого задания")
        self.mistakes_btn.clicked.connect(self._practice_mistakes)
        buttons.addWidget(self.mistakes_btn)
        info.addLayout(buttons)
        info.addStretch(1)

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        info.addWidget(self.hint)

        row.addLayout(info, 1)
        preview.body.addLayout(row)
        outer.addWidget(preview, 2)

    # -------------------------------------------------------------- данные
    def _fill_data(self) -> None:
        record = self._record
        if record is None:
            if self._load_error:
                # Отличает сбой чтения базы от отсутствующей записи.
                self.hint.setText(
                    "Не удалось прочитать результат из базы. Проверьте, что "
                    "папка с базой доступна, и откройте разбор снова."
                )
            else:
                self.hint.setText(
                    "В базе нет этого теста. Возможно, запись удалили в админке."
                )
            self.practice_btn.setEnabled(False)
            self.theory_btn.setEnabled(False)
            self.mistakes_btn.setEnabled(False)
            return

        try:
            answer_map = get_answer_map(self._filepath)
        except Exception:
            answer_map = {}

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        self._tasks = []
        for key in sorted(tasks, key=lambda item: int(item) if str(item).isdigit() else 999):
            slot = tasks.get(key) or {}
            if not isinstance(slot, dict):
                continue
            try:
                number = int(key)
            except (TypeError, ValueError):
                continue
            try:
                solved = bool(int(slot.get("is_solved", 0) or 0))
            except (TypeError, ValueError):
                solved = False
            image_name = str(slot.get("image", "") or "")
            correct = (
                answer_map.get(f"/{number}/{image_name}")
                or answer_map.get(f"{number}/{image_name}")
                or answer_map.get(image_name)
                or ""
            )
            self._tasks.append(
                {
                    "number": number,
                    "solved": solved,
                    "answer": str(slot.get("answer", "") or ""),
                    "correct": str(correct),
                    "time": slot.get("time", ""),
                    "theory": bool(int(slot.get("theory_used", 0) or 0))
                    if str(slot.get("theory_used", "0")).isdigit()
                    else bool(slot.get("theory_used")),
                    "image": image_name,
                }
            )

        solved = sum(1 for task in self._tasks if task["solved"])
        total = len(self._tasks)
        score = int(record.get("total_score") or solved)
        grade = int(record.get("grade") or 0)
        self.meta.setText(
            f"{_format_day(str(record.get('test_date') or ''))} · "
            f"вариант {record.get('id')} · {record.get('duration') or '—'}"
        )
        self.chip_score_val.setText(f"{score} / {total}" if total else str(score))
        self.chip_grade_val.setText(str(grade or "—"))
        self.chip_time_val.setText(str(record.get("duration") or "—"))
        theory = int(record.get("theory_total") or 0)
        self.chip_theory_val.setText(f"{theory} раз" if theory else "нет")

        self.table.setRowCount(len(self._tasks))
        first_wrong = None
        for index, task in enumerate(self._tasks):
            values = (
                str(task["number"]),
                "верно" if task["solved"] else "ошибка",
                task["answer"] or "—",
                task["correct"] or "—",
                _format_seconds(task["time"]),
                "да" if task["theory"] else "—",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column in (2, 3)
                    else Qt.AlignCenter
                )
                if column == 1:
                    item.setForeground(
                        QColor(Theme.SUCCESS if task["solved"] else Theme.DANGER)
                    )
                self.table.setItem(index, column, item)
            if not task["solved"] and first_wrong is None:
                first_wrong = index

        self.table.setColumnWidth(0, 46)
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(2, 180)
        self.table.setColumnWidth(3, 180)
        self.table.setColumnWidth(4, 80)
        self.table.setColumnWidth(5, 70)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)

        if self._tasks:
            self.table.selectRow(first_wrong if first_wrong is not None else 0)
            wrong = sum(1 for task in self._tasks if not task["solved"])
            self.hint.setText(
                "Выберите строку, чтобы увидеть задание. "
                f"Ошибок: {wrong} из {total}."
            )
        else:
            self.hint.setText("В записи нет данных о заданиях.")
            self.practice_btn.setEnabled(False)
            self.theory_btn.setEnabled(False)
            self.mistakes_btn.setEnabled(False)

    # -------------------------------------------------------------- выбор
    def _task_by_number(self, number: int) -> dict | None:
        for task in self._tasks:
            if task["number"] == number:
                return task
        return None

    def _on_select(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        if not (0 <= row < len(self._tasks)):
            return
        task = self._tasks[row]
        self._active_number = int(task["number"])

        self.task_title.setText(f"Задание №{self._active_number}")
        if task["solved"]:
            self.task_result.setText("Решено верно")
            self.task_result.setStyleSheet(
                f"font-size: 13px; font-weight: 600; color: {Theme.SUCCESS};"
                "background: transparent;"
            )
        else:
            self.task_result.setText("Ошибка")
            self.task_result.setStyleSheet(
                f"font-size: 13px; font-weight: 600; color: {Theme.DANGER};"
                "background: transparent;"
            )

        detail = [
            f"Ответ ученика: {task['answer'] or '—'}",
            f"Правильный ответ: {task['correct'] or '—'}",
            f"Время: {_format_seconds(task['time'])}",
            f"Теория: {'открывал' if task['theory'] else 'не открывал'}",
        ]
        self.task_detail.setText(" · ".join(detail))

        self._show_image(task)
        theory_path = self._theory_path(self._active_number)
        self.theory_btn.setEnabled(bool(theory_path))
        self.theory_btn.setToolTip(
            theory_path or "Для этого номера нет файла теории."
        )
        self.practice_btn.setText(f"Потренировать №{self._active_number}")
        self.practice_btn.setEnabled(self._active_number > 0)

    def _show_image(self, task: dict) -> None:
        image = task.get("image", "")
        path = None
        if image:
            try:
                storage = TaskStorage(self._filepath)
                path = storage.resolve_abs(f"{task['number']}/{image}")
            except Exception as exc:  # noqa: BLE001 — картинка не критична
                log_ui_error("Не удалось открыть изображение задания", exc)
                path = None
        if not path:
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText("Изображение задания не найдено")
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText("Не удалось открыть изображение")
            return
        self.image_label.setText("")
        self.image_label.setPixmap(
            pixmap.scaled(
                self.image_label.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def _theory_path(self, number: int) -> str:
        if number in self._theory_cache:
            return self._theory_cache[number]
        base = os.path.join(self._filepath, "teoriya")
        for extension in THEORY_EXTENSIONS:
            path = os.path.join(base, f"{number}{extension}")
            if os.path.isfile(path):
                self._theory_cache[number] = path
                return path
        self._theory_cache[number] = ""
        return ""

    # ----------------------------------------------------------- действия
    def _open_theory(self) -> None:
        path = self._theory_path(self._active_number)
        if not path:
            QMessageBox.information(
                self, "Теория", "Для этого задания нет файла теории."
            )
            return
        open_file(path)

    def _practice_active(self) -> None:
        number = self._active_number
        if number <= 0:
            return
        self.practice_requested.emit(number)
        self.accept()

    def _practice_mistakes(self) -> None:
        wrong = sorted({int(task["number"]) for task in self._tasks if not task["solved"]})
        if not wrong:
            QMessageBox.information(
                self, "Разбор теста", "В этом тесте нет ошибок — отличная работа."
            )
            return
        self.practice_mistakes_requested.emit(wrong)
        self.accept()


__all__ = ["TestReviewDialog"]
