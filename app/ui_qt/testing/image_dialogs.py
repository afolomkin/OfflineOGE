"""Qt-диалоги чата: полноразмерный просмотр изображения задания и выбор задания."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_answer_map
from app.core import test_history_repo
from app.stats.data.task_slots import task_count_for_records
from app.ui_qt.theme import Theme
from app.ui_qt.testing.canvas import TaskCanvas
from app.ui_qt.testing.common import (
    TitleBar,
    apply_card,
    btn_style,
    set_icon,
)


def find_task_image(filepath: str, task_num: int, image_name: str) -> str:
    """Ищет файл задания в раскладках ``tasks/<n>`` и ``<n>``."""
    if image_name and os.path.isfile(image_name):
        return os.path.abspath(image_name)
    if not image_name:
        image_name = f"{task_num}_1.jpg"
    clean = os.path.basename(image_name)

    storage = TaskStorage(filepath)
    found = storage.resolve_abs(f"{task_num}/{clean}") or storage.resolve_abs(clean)
    if found:
        return found

    for _logical, full in storage.task_files(task_num):
        if full.lower().endswith((".jpg", ".jpeg", ".png")):
            return full
    return ""


class ImageZoomDialog(QDialog):
    """Полноразмерный просмотр изображения с рисованием (ЛКМ) и стиранием (ПКМ)."""

    def __init__(self, image_path: str, title: str = "Просмотр изображения",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.image_path = image_path
        self.setWindowTitle(f"{title} (ЛКМ — рисовать, ПКМ — стирать)")
        self.setWindowFlag(Qt.Window, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(1200, 800)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = TitleBar()
        bar.set_toggle_callback(self._toggle_max)
        bar.setFixedHeight(52)
        bar.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 10, 0)
        layout.setSpacing(10)

        label = QLabel(title)
        label.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(label)
        layout.addStretch()

        clear_btn = QPushButton("Очистить")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(btn_style("#FEE2E2", "#FECACA", "#DC2626"))
        _set_icon_safe(clear_btn, "fa5s.eraser", "#DC2626")
        clear_btn.clicked.connect(lambda: self.canvas.clear_strokes())
        layout.addWidget(clear_btn)

        save_btn = QPushButton("Сохранить")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setFixedHeight(34)
        save_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#15803D", "white"))
        _set_icon_safe(save_btn, "fa5s.download")
        save_btn.clicked.connect(self._save_image)
        layout.addWidget(save_btn)

        for text, callback in (
            ("—", self.showMinimized),
            ("□", self._toggle_max),
            ("✕", self.close),
        ):
            btn = QPushButton(text)
            btn.setFixedSize(38, 32)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {Theme.TEXT_SECONDARY};"
                "border: none; border-radius: 7px; font-size: 15px; font-weight: bold; }\n"
                f"QPushButton:hover {{ background-color: {Theme.BG_CARD}; }}"
            )
            btn.clicked.connect(callback)
            layout.addWidget(btn)

        root.addWidget(bar)

        self.canvas = TaskCanvas(self)
        self.canvas.set_pen_color(Theme.DANGER)
        self.canvas.set_drawing_enabled(True)
        pixmap = QPixmap(image_path)
        if pixmap.isNull():
            self.canvas.set_placeholder("Не удалось открыть изображение")
            self.canvas.set_pixmap(None)
        else:
            self.canvas.set_pixmap(pixmap)
        root.addWidget(self.canvas, 1)

    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _save_image(self) -> None:
        base = os.path.splitext(os.path.basename(self.image_path))[0]
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить изображение",
            f"{base}_annotated.png",
            "PNG files (*.png);;JPEG files (*.jpg);;All files (*.*)",
        )
        if not path:
            return
        if self.canvas.grab().save(path):
            QMessageBox.information(self, "Успех", f"Изображение сохранено:\n{path}")
        else:
            QMessageBox.critical(self, "Ошибка", "Не удалось сохранить изображение.")


class TaskImagePickerDialog(QDialog):
    """Выбор изображения задания из тестов ученика (для вложения в сообщение)."""

    def __init__(
        self,
        parent: QWidget | None,
        student_id: int,
        filepath: str,
        callback,
        current_variant=None,
        active_variant_data: dict | None = None,
    ) -> None:
        super().__init__(parent)
        self.student_id = student_id
        self.filepath = filepath
        self.callback = callback
        self.current_variant = current_variant
        self.active_variant_data = active_variant_data
        self.setWindowTitle("Выбор изображения задания")
        self.setWindowFlag(Qt.Window, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(1200, 700)

        self._tests: list[dict] = []
        self._scores: dict[str, list[int]] = {}
        self._student_answers: dict[str, list[str]] = {}
        self._correct: dict[str, str] = {}
        try:
            self._correct = get_answer_map(filepath)
        except Exception:
            self._correct = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = TitleBar()
        bar.set_toggle_callback(self._toggle_max)
        bar.setFixedHeight(52)
        bar.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 10, 0)
        title = QLabel("Выберите задание из тестов ученика")
        title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)
        layout.addStretch()
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(38, 32)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {Theme.TEXT_SECONDARY};"
            "border: none; border-radius: 7px; font-size: 15px; font-weight: bold; }\n"
            f"QPushButton:hover {{ background-color: {Theme.BG_CARD}; }}"
        )
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        root.addWidget(bar)

        body = QWidget()
        body.setStyleSheet(f"background-color: {Theme.BG_PANEL};")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)

        # левая панель — список тестов
        left = QWidget()
        left.setFixedWidth(300)
        left.setStyleSheet(f"background-color: {Theme.BG_CARD};")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        left_title = QLabel("Тесты ученика")
        left_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent; padding: 15px;"
        )
        ll.addWidget(left_title)
        self._tests_scroll = QScrollArea()
        self._tests_scroll.setWidgetResizable(True)
        self._tests_scroll.setFrameShape(QFrame.NoFrame)
        self._tests_scroll.setStyleSheet("background: transparent;")
        self._tests_inner = QWidget()
        self._tests_inner.setStyleSheet("background: transparent;")
        self._tests_layout = QVBoxLayout(self._tests_inner)
        self._tests_layout.setContentsMargins(10, 0, 10, 10)
        self._tests_layout.setSpacing(6)
        self._tests_scroll.setWidget(self._tests_inner)
        ll.addWidget(self._tests_scroll, 1)
        bl.addWidget(left)

        # правая панель — задания выбранного теста
        right = QWidget()
        right.setStyleSheet("background: transparent;")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self._tasks_title = QLabel("Выберите тест слева")
        self._tasks_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent; padding: 15px;"
        )
        rl.addWidget(self._tasks_title)
        tasks_scroll = QScrollArea()
        tasks_scroll.setWidgetResizable(True)
        tasks_scroll.setFrameShape(QFrame.NoFrame)
        tasks_scroll.setStyleSheet("background: transparent;")
        tasks_inner = QWidget()
        tasks_inner.setStyleSheet("background: transparent;")
        self._tasks_layout = QVBoxLayout(tasks_inner)
        self._tasks_layout.setContentsMargins(10, 0, 10, 10)
        self._tasks_layout.setSpacing(8)
        tasks_scroll.setWidget(tasks_inner)
        rl.addWidget(tasks_scroll, 1)
        bl.addWidget(right, 1)

        root.addWidget(body, 1)

        self._fill()
        self._show_active_or_first()

    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ------------------------------------------------------------------ data
    def _fill(self) -> None:
        if self.active_variant_data:
            return
        self._tests = self._load_tests_from_history()
        while self._tests_layout.count():
            item = self._tests_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self._tests:
            text = (
                f"Тест с вариантом {self.current_variant} не найден"
                if self.current_variant
                else "У ученика пока нет пройденных тестов"
            )
            empty = QLabel(text)
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            self._tests_layout.addWidget(empty)
            return
        for test in self._tests:
            self._tests_layout.addWidget(self._make_test_card(test))
        self._tests_layout.addStretch()

    def _load_tests_from_history(self) -> list[dict]:
        db_path = os.path.join(self.filepath, "database.db")
        tests: list[dict] = []
        if not os.path.exists(db_path):
            return tests
        try:
            for record in test_history_repo.iter_records(db_path):
                if record.get("student_id") != self.student_id:
                    continue
                variant_number = str(record.get("id", ""))
                if self.current_variant and variant_number != str(self.current_variant):
                    continue
                tasks = record.get("tasks") or {}
                test = {
                    "test_id": variant_number,
                    "variant_number": variant_number,
                    "test_date": str(record.get("test_date", "") or ""),
                    "tasks": tasks,
                }
                number_count = task_count_for_records([record])
                self._scores[variant_number] = [
                    int((tasks.get(str(i)) or {}).get("is_solved", 0) or 0)
                    if isinstance(tasks.get(str(i)), dict) else 0
                    for i in range(1, number_count + 1)
                ]
                self._student_answers[variant_number] = [
                    str((tasks.get(str(i)) or {}).get("answer", "") or "")
                    if isinstance(tasks.get(str(i)), dict) else ""
                    for i in range(1, number_count + 1)
                ]
                tests.append(test)
        except Exception as e:
            print(f"[TaskImagePicker] ошибка загрузки истории: {e}")
        tests.sort(key=lambda t: t["test_date"], reverse=True)
        return tests

    def _show_active_or_first(self) -> None:
        if self.active_variant_data:
            self._show_active_variant()
        elif self._tests:
            self._show_test_tasks(self._tests[0])

    def _show_active_variant(self) -> None:
        data = self.active_variant_data
        variant_number = str(data.get("variant", "Текущий"))
        self._tasks_title.setText(f"Задания варианта {variant_number} (активный)")
        self._clear_tasks()
        images = data.get("images", [])
        if not images:
            self._add_tasks_placeholder("В активном варианте нет заданий")
            return
        answers = data.get("answers", [])
        for i, image_path in enumerate(images, start=1):
            if not image_path:
                continue
            task_file = os.path.basename(image_path)
            student_answer = answers[i - 1] if i - 1 < len(answers) else ""
            correct = self._correct.get(task_file, "")
            self._add_task_item(i, task_file, 1, student_answer, correct)

    def _show_test_tasks(self, test: dict) -> None:
        variant = test["variant_number"]
        self._tasks_title.setText(f"Задания варианта {variant}")
        self._clear_tasks()
        tasks = test.get("tasks") or {}
        number_count = task_count_for_records([{"tasks": tasks}])
        scores = self._scores.get(variant, [0] * number_count)
        student_answers = self._student_answers.get(variant, [""] * number_count)
        shown = False
        for i in range(1, number_count + 1):
            slot = tasks.get(str(i)) or {}
            task_file = str(slot.get("image", "") or "") if isinstance(slot, dict) else ""
            if not task_file:
                continue
            score = scores[i - 1] if i - 1 < len(scores) else 0
            answer = student_answers[i - 1] if i - 1 < len(student_answers) else ""
            correct = self._correct.get(task_file, "")
            self._add_task_item(i, task_file, score, answer, correct)
            shown = True
        if not shown:
            self._add_tasks_placeholder("В этом варианте нет заданий")

    def _clear_tasks(self) -> None:
        while self._tasks_layout.count():
            item = self._tasks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add_tasks_placeholder(self, text: str) -> None:
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(f"color: {Theme.TEXT_TERTIARY}; background: transparent;")
        self._tasks_layout.addWidget(label)

    # ------------------------------------------------------------------ UI
    def _make_test_card(self, test: dict) -> QWidget:
        card = QFrame()
        apply_card(card, 8)
        vl = QVBoxLayout(card)
        vl.setContentsMargins(10, 8, 10, 8)
        vl.setSpacing(2)
        title = QLabel(f"Вариант {test['variant_number']}")
        title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        vl.addWidget(title)
        date = QLabel(test["test_date"] or "Дата неизвестна")
        date.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        vl.addWidget(date)
        btn = QPushButton("Показать задания")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(32)
        btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white"))
        btn.clicked.connect(lambda checked=False, t=test: self._show_test_tasks(t))
        vl.addWidget(btn)
        return card

    def _add_task_item(
        self,
        task_number: int,
        task_file: str,
        task_score: int,
        student_answer: str,
        correct_answer: str,
    ) -> None:
        card = QFrame()
        apply_card(card, 8)
        border = Theme.DANGER if task_score == 0 else Theme.BORDER
        card.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_CARD}; border-radius: 8px;"
            f"border: {2 if task_score == 0 else 1}px solid {border}; }}"
        )
        hl = QHBoxLayout(card)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(14)

        info = QWidget()
        info.setStyleSheet("background: transparent;")
        il = QVBoxLayout(info)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(3)

        title = QLabel(f"Задание {task_number}")
        title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        il.addWidget(title)
        file_lbl = QLabel(task_file)
        file_lbl.setStyleSheet(
            f"font-size: 10px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        il.addWidget(file_lbl)
        if student_answer:
            color = Theme.DANGER if task_score == 0 else Theme.SUCCESS
            ans = QLabel(f"Ответ учащегося: {student_answer}")
            ans.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {color};"
                "background: transparent;"
            )
            il.addWidget(ans)
        if correct_answer:
            right = QLabel(f"Правильный ответ: {correct_answer}")
            right.setStyleSheet(
                f"font-size: 11px; color: {Theme.PRIMARY}; background: transparent;"
            )
            il.addWidget(right)
        select_btn = QPushButton("Выбрать это задание")
        select_btn.setCursor(Qt.PointingHandCursor)
        select_btn.setFixedHeight(36)
        select_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#15803D", "white"))
        select_btn.clicked.connect(
            lambda checked=False, n=task_number, f=task_file: self._select_task(n, f)
        )
        il.addWidget(select_btn)
        il.addStretch()
        hl.addWidget(info, 1)

        image_path = find_task_image(self.filepath, task_number, task_file)
        if image_path:
            thumb = QLabel()
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                thumb.setPixmap(
                    pixmap.scaled(320, 320, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                thumb.setCursor(Qt.PointingHandCursor)
                thumb.setStyleSheet(
                    f"border: {2 if task_score == 0 else 1}px solid {border};"
                    "border-radius: 6px; background: transparent;"
                )
                thumb.mousePressEvent = (
                    lambda event, n=task_number, f=task_file: self._select_task(n, f)
                )
                hl.addWidget(thumb)

        self._tasks_layout.addWidget(card)

    def _select_task(self, task_number: int, task_file: str) -> None:
        self.callback(f"{task_number}/{task_file}")
        self.close()


def _set_icon_safe(btn: QPushButton, name: str, color: str | None = None) -> None:
    try:
        set_icon(btn, name, color)
    except Exception:
        pass
