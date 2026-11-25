#!/usr/bin/env python3
"""Просмотрщик заданий из tasks_process (Самарский регион, 2027).

Запуск:
    python tasks_process/viewer.py
    python tasks_process/viewer.py --db путь/к/database.db --images путь/к/images

Только stdlib + PySide6. Ничего из app/ не импортируется.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QKeySequence,
    QPalette,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

APP_TITLE = "Просмотр заданий — tasks_process (Самара, 2027)"
MAX_IMAGE_WIDTH = 900
ANSWER_PREVIEW_CHARS = 40
MAX_ROWS = 20000

FAMILY_TITLES = {
    "word_removal": "Вычеркнуть слово",
    "insertion": "Вставить слово",
    "volume": "Объём статьи",
    "text_volume": "Объём предложения",
    "char_count": "Количество символов",
    "unit_conversion": "Перевод единиц",
    "duplication": "Дублирование слова",
}

# уровень -> (фон, текст бейджа)
LEVEL_COLORS = {
    0: ("#e6f4ea", "#1e6b3a"),
    1: ("#fff3d6", "#8a5a00"),
    2: ("#fde3e3", "#9b2226"),
}
LEVEL_FALLBACK = ("#eceff1", "#37474f")


@dataclass
class Task:
    """Одно задание из БД."""

    id: int
    task_num: int
    image_path: str
    answer: str
    level: int
    reference_level: int
    active: int
    family: str
    statement: str
    family_ru: str = ""
    skills: list[tuple[str, float]] = field(default_factory=list)

    @property
    def family_title(self) -> str:
        if self.family_ru:
            return self.family_ru
        if not self.family:
            return "Без семейства"
        return FAMILY_TITLES.get(self.family, self.family)

    @property
    def answer_preview(self) -> str:
        text = " ".join((self.answer or "").split())
        if len(text) <= ANSWER_PREVIEW_CHARS:
            return text or "—"
        return text[:ANSWER_PREVIEW_CHARS].rstrip() + "…"


# --------------------------------------------------------------------------- #
# данные
# --------------------------------------------------------------------------- #


class DataError(Exception):
    """База отсутствует или не читается."""


def _connect(db_path: Path) -> sqlite3.Connection:
    uri = "file:" + str(db_path) + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=2.0)
    conn.row_factory = sqlite3.Row
    return conn


def _skill_keys(image_path: str) -> list[str]:
    """Ключи, под которыми task_skills может ссылаться на задание."""
    keys = [image_path]
    name = Path(image_path).name
    if name not in keys:
        keys.append(name)
    if image_path.startswith("images/"):
        keys.append(image_path[len("images/"):])
    return keys


def _task_num_from_path(image_path: str) -> int:
    """Номер задания из пути ``N/N_k.png`` (для баз без колонки task_num)."""
    head = str(image_path).split("/", 1)[0]
    return int(head) if head.isdigit() else 0


def load_tasks(db_path: Path) -> list[Task]:
    """Читает задания и навыки. Бросает DataError с понятным текстом."""
    if not db_path.exists():
        raise DataError(
            "Сначала запустите generate.py — база не найдена:\n" + str(db_path)
        )
    if not db_path.is_file():
        raise DataError("Путь к базе не является файлом:\n" + str(db_path))

    try:
        conn = _connect(db_path)
    except sqlite3.Error as exc:
        raise DataError(f"Не удалось открыть базу:\n{db_path}\n{exc}") from exc

    try:
        try:
            rows = conn.execute(
                "SELECT id, task_num, image_path, answer, level, "
                "reference_level, active, family, family_title, statement "
                "FROM tasks ORDER BY task_num, id LIMIT ?",
                (MAX_ROWS,),
            ).fetchall()
        except sqlite3.Error as exc:
            raise DataError(
                "База есть, но таблица tasks не читается — вероятно, это другая база:\n"
                f"{db_path}\n{exc}"
            ) from exc

        skills_by_key: dict[str, list[tuple[str, float]]] = {}
        try:
            skill_rows = conn.execute(
                "SELECT ts.task_id AS task_id, s.skill_name AS skill_name, "
                "ts.weight AS weight "
                "FROM task_skills ts LEFT JOIN skills s ON s.skill_id = ts.skill_id "
                "ORDER BY ts.weight DESC"
            ).fetchall()
        except sqlite3.Error:
            skill_rows = []

        for row in skill_rows:
            task_id = row["task_id"]
            if task_id is None:
                continue
            name = row["skill_name"] or f"навык #{task_id}"
            try:
                weight = float(row["weight"] or 0.0)
            except (TypeError, ValueError):
                weight = 0.0
            skills_by_key.setdefault(str(task_id), []).append((name, weight))
    finally:
        conn.close()

    tasks: list[Task] = []
    for row in rows:
        image_path = str(row["image_path"] or "")
        skills: list[tuple[str, float]] = []
        for key in _skill_keys(image_path):
            if key in skills_by_key:
                skills = skills_by_key[key]
                break
        tasks.append(
            Task(
                id=int(row["id"] or 0),
                task_num=int(row["task_num"] or 0)
                if "task_num" in row.keys()
                else _task_num_from_path(image_path),
                image_path=image_path,
                answer=str(row["answer"] or ""),
                level=int(row["level"] or 0),
                reference_level=int(row["reference_level"] or 0),
                active=int(row["active"] if row["active"] is not None else 1),
                family=str(row["family"] or ""),
                family_ru=str(row["family_title"] or "")
                if "family_title" in row.keys()
                else "",
                statement=str(row["statement"] or ""),
                skills=skills,
            )
        )
    return tasks


# --------------------------------------------------------------------------- #
# виджеты
# --------------------------------------------------------------------------- #


class ClickableImage(QLabel):
    """Картинка задания: клик открывает файл системным просмотрщиком."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QLabel { background: #ffffff; border: 1px solid #cfd8dc; }"
        )
        # Ширина тянется по панели, высота — ровно под масштабированную картинку.
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(200)
        self.setFixedHeight(220)
        self._source: QPixmap | None = None
        self._file_path: Path | None = None
        self._placeholder = "Нет задания"
        self._scaled_width = -1

    def set_source(self, pixmap: QPixmap | None, file_path: Path | None) -> None:
        self._source = pixmap if pixmap is not None and not pixmap.isNull() else None
        self._file_path = file_path
        self._scaled_width = -1
        self._apply_scale()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self._source = None
        self._file_path = None
        self._scaled_width = -1
        self._apply_scale()

    def _apply_scale(self) -> None:
        if self._source is None:
            self.setPixmap(QPixmap())
            self.setText(self._placeholder)
            self.setStyleSheet(
                "QLabel { background: #ffffff; border: 1px solid #cfd8dc;"
                " color: #78909c; padding: 24px; }"
            )
            self.setFixedHeight(220)
            return

        self.setText("")
        self.setStyleSheet(
            "QLabel { background: #ffffff; border: 1px solid #cfd8dc; }"
        )
        width = self.width() - 2
        if width < 160:
            width = min(self._source.width(), 480)
        target = min(width, MAX_IMAGE_WIDTH, self._source.width())
        if target == self._scaled_width and self.pixmap() is not None:
            return
        self._scaled_width = target
        scaled = self._source.scaledToWidth(target, Qt.SmoothTransformation)
        self.setPixmap(scaled)
        self.setFixedHeight(scaled.height() + 2)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._apply_scale()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.LeftButton and self._file_path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._file_path)))
        super().mouseReleaseEvent(event)


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet("color: #607d8b;")
    return label


def _section(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    font.setPointSize(max(8, font.pointSize() - 1))
    label.setFont(font)
    label.setStyleSheet("color: #546e7a; letter-spacing: 1px;")
    return label


class TaskRow(QWidget):
    """Строка списка: бейдж уровня, семейство, №id, превью ответа."""

    def __init__(self, task: Task, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)

        bg, fg = LEVEL_COLORS.get(task.level, LEVEL_FALLBACK)
        badge = QLabel(f"ур. {task.level}")
        badge.setStyleSheet(
            f"QLabel {{ background: {bg}; color: {fg}; border-radius: 6px;"
            " padding: 1px 6px; font-size: 10px; font-weight: 600; }}"
        )
        badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        family = QLabel(task.family_title)
        family_font = family.font()
        family_font.setBold(True)
        family.setFont(family_font)

        ident = _muted(f"задание {task.task_num}")
        ident_font = ident.font()
        ident_font.setPointSize(max(8, ident_font.pointSize() - 1))
        ident.setFont(ident_font)

        top.addWidget(badge)
        top.addWidget(family, 1)
        top.addWidget(ident)

        preview = _muted(task.answer_preview)
        preview_font = preview.font()
        preview_font.setPointSize(max(8, preview_font.pointSize() - 1))
        preview.setFont(preview_font)

        layout.addLayout(top)
        layout.addWidget(preview)


# --------------------------------------------------------------------------- #
# окно
# --------------------------------------------------------------------------- #


class ViewerWindow(QMainWindow):
    def __init__(self, db_path: Path, images_dir: Path) -> None:
        super().__init__()
        QApplication.instance().setPalette(build_light_palette())
        self.db_path = Path(db_path)
        self.images_dir = Path(images_dir)

        self._all_tasks: list[Task] = []
        self._tasks: list[Task] = []
        self._error: str | None = None
        self._db_mtime = self._mtime()

        self.setWindowTitle(APP_TITLE)
        self.resize(1280, 820)

        try:
            self._all_tasks = load_tasks(self.db_path)
        except DataError as exc:
            self._all_tasks = []
            self._error = str(exc)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(
            "QLabel { background: #fdecea; border: 1px solid #f0c2bd;"
            " color: #8c1d18; padding: 8px 10px; border-radius: 4px; }"
        )
        self.banner.setVisible(False)
        root.addWidget(self.banner)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_left())
        splitter.addWidget(self._build_center())
        splitter.addWidget(self._build_right())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([310, 600, 330])
        root.addWidget(splitter, 1)

        self.setCentralWidget(central)
        self.setPalette(build_light_palette())
        self._update_status()

        shortcut_find = QShortcut(QKeySequence.Find, self)
        shortcut_find.activated.connect(self._focus_search)

        # База пересобирается на ходу: раз в 2 секунды проверяем mtime файла.
        self._reload_timer = QTimer(self)
        self._reload_timer.setInterval(2000)
        self._reload_timer.timeout.connect(self._reload_if_changed)
        self._reload_timer.start()

        if self._error:
            self.banner.setText(self._error)
            self.banner.setVisible(True)
            self.image.set_placeholder("Заданий нет")
            self.list_widget.setEnabled(False)
            self.counter.setText("0 из 0")
        else:
            self._refresh_list()

    # -- построение -------------------------------------------------------- #

    def _build_left(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по тексту задания и ответу…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_list)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.level_combo = QComboBox()
        for label, value in (
            ("Уровень: все", None),
            ("Уровень: 0", 0),
            ("Уровень: 1", 1),
            ("Уровень: 2", 2),
        ):
            self.level_combo.addItem(label, value)
        self.level_combo.currentIndexChanged.connect(self._refresh_list)

        self.task_combo = QComboBox()
        self.task_combo.addItem("Задание: все", None)
        for number in sorted({task.task_num for task in self._all_tasks}):
            self.task_combo.addItem(f"Задание: №{number}", number)
        self.task_combo.currentIndexChanged.connect(self._refresh_list)
        self.counter = _muted("0 из 0")
        row.addWidget(self.task_combo, 1)
        row.addWidget(self.level_combo, 1)
        row.addWidget(self.counter)

        self.list_widget = QListWidget()
        self.list_widget.setUniformItemSizes(False)
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        self.list_widget.setStyleSheet(
            "QListWidget::item { border-bottom: 1px solid #eceff1; }"
        )

        layout.addWidget(self.search_edit)
        layout.addLayout(row)
        layout.addWidget(self.list_widget, 1)

        panel.setMinimumWidth(300)
        panel.setMaximumWidth(420)
        return panel

    def _build_center(self) -> QWidget:
        panel = QWidget()
        # Пустое место вокруг картинки должно быть светлым, а не фоном окна:
        # на тёмных темах системы середина панели иначе становится чёрной.
        panel.setObjectName("centerPanel")
        panel.setAutoFillBackground(True)
        panel.setStyleSheet(
            "QWidget#centerPanel { background: #ffffff; }"
        )
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.image = ClickableImage()
        self.image.setMinimumHeight(180)
        image_title = _section("Изображение задания")
        image_title.setToolTip("Клик по картинке — открыть файл в системе")
        layout.addWidget(image_title)
        layout.addWidget(self.image, 0)
        layout.addStretch(1)

        self.statement_edit = QPlainTextEdit()
        self.statement_edit.setReadOnly(True)
        self.statement_edit.setMinimumHeight(140)
        self.statement_edit.setMaximumHeight(240)
        self.statement_edit.setPlaceholderText("Текст задания не заполнен")
        layout.addWidget(_section("Текст задания"))
        layout.addWidget(self.statement_edit, 0)

        return panel

    def _build_right(self) -> QWidget:
        panel = QWidget()
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(6)

        layout.addWidget(_section("Ответ"))
        self.answer_label = QLabel("—")
        self.answer_label.setWordWrap(True)
        answer_font = QFont(self.answer_label.font())
        answer_font.setPointSize(answer_font.pointSize() + 8)
        answer_font.setBold(True)
        self.answer_label.setFont(answer_font)
        self.answer_label.setStyleSheet(
            "QLabel { background: #ffffff; border: 1px solid #cfd8dc;"
            " border-radius: 4px; padding: 10px; color: #102027; }"
        )
        self.answer_hidden_label = _muted("ответ скрыт")
        self.toggle_button = QPushButton("Показать ответ")
        self.toggle_button.setCheckable(False)
        self.toggle_button.clicked.connect(self.toggle_answer)

        layout.addWidget(self.answer_hidden_label)
        layout.addWidget(self.answer_label)
        layout.addWidget(self.toggle_button)

        self._answer_visible = False
        self.answer_label.setVisible(False)

        layout.addSpacing(8)
        layout.addWidget(_section("Уровень"))
        self.level_label = QLabel("—")
        self.level_label.setWordWrap(True)
        layout.addWidget(self.level_label)

        layout.addSpacing(8)
        layout.addWidget(_section("Семейство"))
        self.family_label = QLabel("—")
        self.family_label.setWordWrap(True)
        layout.addWidget(self.family_label)

        layout.addSpacing(8)
        layout.addWidget(_section("Файл"))
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        self.path_edit.setStyleSheet(
            "QLineEdit { background: #ffffff; color: #263238;"
            " border: 1px solid #cfd8dc; padding: 3px 6px; }"
        )
        self.copy_button = QPushButton("Копировать путь")
        self.copy_button.clicked.connect(self._copy_path)
        layout.addWidget(self.path_edit)
        layout.addWidget(self.copy_button)

        layout.addSpacing(8)
        layout.addWidget(_section("Навыки"))
        self.skills_label = QLabel("—")
        self.skills_label.setWordWrap(True)
        self.skills_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.skills_label)

        layout.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        panel.setMinimumWidth(280)
        panel.setMaximumWidth(400)
        return panel

    # -- список ------------------------------------------------------------ #

    def _mtime(self) -> float | None:
        try:
            return self.db_path.stat().st_mtime
        except OSError:
            return None

    def _reload_if_changed(self) -> None:
        """Подхватывает пересобранную базу, сохраняя выбранное задание."""
        mtime = self._mtime()
        if mtime is None or mtime == self._db_mtime:
            return
        self._db_mtime = mtime
        previous = self.current_task()
        try:
            tasks = load_tasks(self.db_path)
        except DataError:
            return
        self._all_tasks = tasks
        self._error = None
        self.banner.setVisible(False)
        self._sync_task_combo()
        self._refresh_list()
        self._update_status()
        if previous is not None:
            for index, task in enumerate(self._tasks):
                if task.id == previous.id:
                    self.list_widget.setCurrentRow(index)
                    break

    def _sync_task_combo(self) -> None:
        """Список номеров заданий — ровно те, что есть в базе."""
        current = self.task_combo.currentData()
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem("Задание: все", None)
        for number in sorted({task.task_num for task in self._all_tasks}):
            self.task_combo.addItem(f"Задание: №{number}", number)
        if current is not None:
            index = self.task_combo.findData(current)
            if index >= 0:
                self.task_combo.setCurrentIndex(index)
        self.task_combo.blockSignals(False)

    def _update_status(self) -> None:
        counts: dict[int, int] = {}
        for task in self._all_tasks:
            counts[task.task_num] = counts.get(task.task_num, 0) + 1
        summary = ", ".join(f"№{num}: {total}" for num, total in sorted(counts.items()))
        self.statusBar().showMessage(
            f"База: {self.db_path} · всего {len(self._all_tasks)}"
            + (f" · {summary}" if summary else "")
        )

    def _refresh_list(self) -> None:
        query = self.search_edit.text().strip().lower()
        level = self.level_combo.currentData()
        task_num = self.task_combo.currentData()

        self._tasks = [
            task
            for task in self._all_tasks
            if (level is None or task.level == level)
            and (task_num is None or task.task_num == task_num)
            and (
                not query
                or query in task.statement.lower()
                or query in task.answer.lower()
            )
        ]

        previous = self.current_task()
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for task in self._tasks:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 56))
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, TaskRow(task))
        self.list_widget.blockSignals(False)

        self.counter.setText(f"{len(self._tasks)} из {len(self._all_tasks)}")

        target = 0
        if previous is not None:
            for index, task in enumerate(self._tasks):
                if task.id == previous.id:
                    target = index
                    break
        if self._tasks:
            self.list_widget.setCurrentRow(target)
            self._on_row_changed(target)
        else:
            self._on_row_changed(-1)

    def current_task(self) -> Task | None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._tasks):
            return self._tasks[row]
        return None

    def _on_row_changed(self, row: int) -> None:
        task = self.current_task()
        if task is None:
            self.image.set_placeholder("Заданий нет" if not self._error else "База не найдена")
            self.answer_label.setText("—")
            self.level_label.setText("—")
            self.family_label.setText("—")
            self.path_edit.setText("")
            self.skills_label.setText("—")
            self.statement_edit.setPlainText("")
            return

        image_file = self.images_dir / task.image_path
        pixmap = QPixmap(str(image_file))
        if pixmap.isNull():
            self.image.set_placeholder(f"Картинка не найдена:\n{image_file}")
        else:
            self.image.set_source(pixmap, image_file)

        self.answer_label.setText(task.answer or "—")
        self.level_label.setText(
            f"текущий {task.level} · эталонный {task.reference_level}"
            + ("" if task.active else " · неактивно")
        )
        self.family_label.setText(f"{task.family_title} ({task.family or '—'})")
        self.path_edit.setText(str(image_file))
        self.path_edit.setCursorPosition(0)
        self.statement_edit.setPlainText(task.statement or "")
        self._update_skills(task)

    def _update_skills(self, task: Task) -> None:
        if not task.skills:
            self.skills_label.setText("навыки не заданы")
            self.skills_label.setStyleSheet("color: #607d8b;")
            return
        self.skills_label.setStyleSheet("")
        lines = [
            f"{name} — {weight:.2f}" for name, weight in task.skills
        ]
        self.skills_label.setText("\n".join(lines))

    # -- действия ---------------------------------------------------------- #

    def toggle_answer(self) -> None:
        self._answer_visible = not self._answer_visible
        self.answer_label.setVisible(self._answer_visible)
        self.answer_hidden_label.setVisible(not self._answer_visible)
        self.toggle_button.setText(
            "Скрыть" if self._answer_visible else "Показать ответ"
        )

    def show_answer(self, visible: bool = True) -> None:
        if visible != self._answer_visible:
            self.toggle_answer()

    def _copy_path(self) -> None:
        text = self.path_edit.text()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.copy_button.setText("Скопировано")
        QTimer.singleShot(1200, lambda: self.copy_button.setText("Копировать путь"))

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def select_offset(self, offset: int) -> None:
        if not self._tasks:
            return
        row = self.list_widget.currentRow()
        if row < 0:
            row = 0
        target = max(0, min(len(self._tasks) - 1, row + offset))
        if target != row:
            self.list_widget.setCurrentRow(target)
            self.list_widget.scrollToItem(self.list_widget.item(target))

    # -- клавиатура -------------------------------------------------------- #

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        key = event.key()
        if key == Qt.Key_Space and event.modifiers() == Qt.NoModifier:
            self.toggle_answer()
            event.accept()
            return
        if key == Qt.Key_Left:
            self.select_offset(-1)
            event.accept()
            return
        if key == Qt.Key_Right:
            self.select_offset(1)
            event.accept()
            return
        super().keyPressEvent(event)


# --------------------------------------------------------------------------- #
# запуск
# --------------------------------------------------------------------------- #


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Просмотр сгенерированных заданий")
    parser.add_argument(
        "--db", default=str(base / "database.db"), help="путь к database.db"
    )
    parser.add_argument(
        "--images", default=str(base / "images"), help="папка с изображениями заданий"
    )
    return parser.parse_args(argv)


def build_light_palette() -> QPalette:
    """Светлая палитра: приложение не зависит от тёмной темы системы."""
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor("#f5f7f8"))
    palette.setColor(QPalette.WindowText, QColor("#263238"))
    palette.setColor(QPalette.Base, QColor("#ffffff"))
    palette.setColor(QPalette.AlternateBase, QColor("#f3f6f7"))
    palette.setColor(QPalette.Text, QColor("#263238"))
    palette.setColor(QPalette.Button, QColor("#eef2f4"))
    palette.setColor(QPalette.ButtonText, QColor("#263238"))
    palette.setColor(QPalette.Highlight, QColor("#cfe4f5"))
    palette.setColor(QPalette.HighlightedText, QColor("#102027"))
    palette.setColor(QPalette.ToolTipBase, QColor("#ffffff"))
    palette.setColor(QPalette.ToolTipText, QColor("#263238"))
    palette.setColor(QPalette.PlaceholderText, QColor("#8fa3ad"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor("#9aabb3"))
    return palette


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setPalette(build_light_palette())
    window = ViewerWindow(Path(args.db), Path(args.images))
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())