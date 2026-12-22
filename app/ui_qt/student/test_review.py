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

from app.core import settings_repo, test_history_repo
from app.core.db_pool import SCREEN_TIMEOUT, read_connection
from app.core.error_log import log_ui_error
from app.core.skill_rules import (
    level_label,
    task_number as slot_task_number,
    theory_used as slot_theory_used,
)
from app.core.task_storage import TaskStorage
from app.testing.recommendations import task_microskills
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


def _student_level(filepath: str, student_id: int) -> int | None:
    """Уровень ученика для проверки доступа к теории (``None`` при сбое)."""
    if int(student_id or 0) <= 0:
        return None
    db_path = os.path.join(filepath, "database.db")
    if not os.path.isfile(db_path):
        return None
    try:
        with read_connection(db_path, timeout=SCREEN_TIMEOUT) as conn:
            row = conn.execute(
                "SELECT COALESCE(level, 0) FROM students WHERE id = ? LIMIT 1",
                (int(student_id),),
            ).fetchone()
    except Exception as exc:  # noqa: BLE001 — без уровня доступ закрыт
        log_ui_error("Не удалось прочитать уровень ученика для доступа к теории", exc)
        return None
    if not row:
        return None
    try:
        return int(row[0] or 0)
    except (TypeError, ValueError):
        return 0


def _theory_available(filepath: str, student_id: int) -> bool:
    """Проверяет ``theory_perm_level`` так же, как экран прохождения теста."""
    try:
        status, perm = settings_repo.read_int_setting(
            filepath, "theory_perm_level"
        )
    except Exception as exc:  # noqa: BLE001 — сбой не открывает доступ
        log_ui_error("Не удалось прочитать доступ к теории", exc)
        return False
    if status == "error":
        return False
    if status == "missing":
        perm = 0
    if perm is None or perm < 0:
        return False
    level = _student_level(filepath, student_id)
    if level is None:
        return False
    return level <= perm


def _difficulty_text(
    task: dict, skills: list[tuple[str, float]]
) -> tuple[str, str]:
    """Текст блока «Где именно возникла трудность» и цвет."""
    number = int(task["number"])
    if task["solved"]:
        return ("Нет — задание решено верно.", Theme.SUCCESS)
    if not skills:
        return (
            "У задания нет привязанных микронавыков. Начни с теории и "
            f"одной тренировки задания №{number}.",
            Theme.DANGER,
        )

    weakest_name, weakest_value = skills[0]
    pct = int(round(weakest_value * 100))
    label = level_label(weakest_value)
    if weakest_value <= 0.6:
        head = (
            f"Слабее всего навык «{weakest_name}» — {pct}% ({label}). "
            f"С него и стоит начать: теория и тренировка задания №{number}."
        )
        color = Theme.DANGER
    else:
        head = (
            f"Слабых микронавыков нет: ближайший «{weakest_name}» — "
            f"{pct}% ({label}). Перепроверь условие и ответ задания №{number}."
        )
        color = Theme.WARNING
    tail = " · ".join(
        f"«{name}» {int(round(value * 100))}%" for name, value in skills
    )
    return (f"{head}\nМикронавыки задания: {tail}", color)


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
        self._student_id = int(student_id or 0)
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
        self._microskills_cache: dict[str, list[tuple[str, float]]] = {}
        self._theory_available = _theory_available(filepath, student_id)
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

        self.table = stats_table(["№", "Результат", "Ответ", "Время", "Теория"])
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

        self.difficulty_title = QLabel("Где именно возникла трудность")
        self.difficulty_title.setStyleSheet(
            f"font-size: 12px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.addWidget(self.difficulty_title)
        self.difficulty = QLabel("")
        self.difficulty.setWordWrap(True)
        self.difficulty.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        info.addWidget(self.difficulty)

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
            self.difficulty.setText("Нет данных для разбора.")
            return

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        parsed: list[tuple[int, str, dict]] = []
        for key, slot in tasks.items():
            if not isinstance(slot, dict):
                continue
            number = slot_task_number(key, slot)
            if number is None:
                continue
            try:
                solved = bool(int(slot.get("is_solved", 0) or 0))
            except (TypeError, ValueError):
                solved = False
            parsed.append(
                (
                    number,
                    str(key),
                    {
                        "number": number,
                        "solved": solved,
                        "answer": str(slot.get("answer", "") or ""),
                        "time": slot.get("time", ""),
                        "theory": slot_theory_used(slot),
                        "image": str(slot.get("image", "") or ""),
                    },
                )
            )
        parsed.sort(key=lambda item: (item[0], item[1]))
        self._tasks = [item[2] for item in parsed]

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
                _format_seconds(task["time"]),
                "да" if task["theory"] else "—",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 2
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
        self.table.setColumnWidth(2, 260)
        self.table.setColumnWidth(3, 80)
        self.table.setColumnWidth(4, 70)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.Stretch)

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
            self.difficulty.setText("Нет данных о заданиях.")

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
            f"Время: {_format_seconds(task['time'])}",
            f"Теория: {'открывал' if task['theory'] else 'не открывал'}",
        ]
        self.task_detail.setText(" · ".join(detail))

        image_name = os.path.basename(str(task["image"] or ""))
        task_id = f"{task['number']}/{image_name}" if image_name else ""
        if task_id not in self._microskills_cache:
            self._microskills_cache[task_id] = task_microskills(
                os.path.join(self._filepath, "database.db"),
                self._student_id,
                task_id,
                int(task["number"]),
            )
        text, color = _difficulty_text(task, self._microskills_cache[task_id])
        self.difficulty.setText(text)
        self.difficulty.setStyleSheet(
            f"font-size: 12px; color: {color}; background: transparent;"
        )

        self._show_image(task)
        theory_path = self._theory_path(self._active_number)
        self.theory_btn.setEnabled(bool(theory_path))
        if not self._theory_available:
            tip = "Доступ к теории ограничен настройками."
        else:
            tip = theory_path or "Для этого номера нет файла теории."
        self.theory_btn.setToolTip(tip)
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
        if not self._theory_available:
            return ""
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
        if not self._theory_available:
            QMessageBox.information(
                self, "Теория", "Доступ к теории ограничен настройками."
            )
            return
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
