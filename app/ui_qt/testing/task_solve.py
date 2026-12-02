"""Окно «Задание» для самостоятельного решения.

Показывает условие задания, поле для собственного рисунка и панель с
ответами, которые вводили дети. Черновики учеников не показываются:
рисунок на экране — только ваш.
"""

from __future__ import annotations

import os
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.task_storage import TaskStorage
from app.ui_qt.design.widgets import (
    apply_card,
    make_button,
    page_background,
    remove_window_close_button,
    restyle_button,
)
from app.ui_qt.testing.canvas import PEN_COLORS, TaskCanvas
from app.ui_qt.theme import Theme


def resolve_task_image(filepath: str, image_path: str) -> str:
    """Физический путь картинки задания по логическому пути из базы."""
    path = str(image_path or "").strip()
    if path and os.path.isfile(path):
        return os.path.abspath(path)
    if not path:
        return ""
    storage = TaskStorage(filepath)
    return storage.resolve_abs(path.replace("\\", "/")) or ""


def _times_word(count: int) -> str:
    """Склонение слова «раз» для счётчика ответов."""
    n = abs(int(count))
    if 11 <= n % 100 <= 14:
        return "раз"
    if n % 10 == 1:
        return "раз"
    if 2 <= n % 10 <= 4:
        return "раза"
    return "раз"


class TaskSolveWindow(QMainWindow):
    """Условие задания, своё поле для решения и ответы детей сбоку."""

    def __init__(
        self,
        parent=None,
        *,
        image_path: str = "",
        title: str = "Задание",
        subtitle: str = "",
        answers: list[dict] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.filepath = _state.filepath
        self.title_text = title
        self.subtitle_text = subtitle
        self.answers = list(answers or [])
        self._image_path = resolve_task_image(self.filepath, image_path)
        self._compact = False
        self._tool = "pen"
        self._pen_index = 0  # красный — цвет по умолчанию
        self._pen_width = 3.0

        self.setWindowTitle(title)
        remove_window_close_button(self)
        self.setMinimumSize(1000, 620)
        self.resize(1500, 900)

        self._build_ui()
        self._load_task()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        page_background(central)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(12, 12, 12, 12)
        bl.setSpacing(12)

        left = QWidget()
        left.setStyleSheet("background: transparent;")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        ll.addWidget(self._build_toolbar())

        canvas_card = QFrame()
        apply_card(canvas_card, Theme.RADIUS_LG)
        cl = QVBoxLayout(canvas_card)
        cl.setContentsMargins(0, 0, 0, 0)
        self.canvas = TaskCanvas(canvas_card)
        self.canvas.set_drawing_enabled(True)
        self.canvas.strokes_changed.connect(self._update_buttons)
        self.canvas.history_changed.connect(self._update_buttons)
        cl.addWidget(self.canvas, 1)
        ll.addWidget(canvas_card, 1)

        bl.addWidget(left, 1)
        bl.addWidget(self._build_sidebar())
        root.addWidget(body, 1)

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("solve-header")
        bar.setFixedHeight(60)
        bar.setStyleSheet(
            f"QFrame#solve-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 12, 0)
        layout.setSpacing(10)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel(self.title_text)
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        text.addWidget(title)
        subtitle = QLabel(self.subtitle_text or "Решите задание сами")
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(subtitle)
        layout.addLayout(text)
        layout.addStretch()

        hint = QLabel("ЛКМ — писать, ПКМ — стирать")
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)

        close_btn = make_button("Закрыть", "secondary", "fa5s.sign-out-alt", height=36)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return bar

    def _build_toolbar(self) -> QWidget:
        """Панель инструментов: перо, фигуры, отмена, толщина, цвет."""
        bar = QFrame()
        apply_card(bar, Theme.RADIUS_MD)
        bar.setFixedHeight(46)
        hl = QHBoxLayout(bar)
        hl.setContentsMargins(10, 4, 10, 4)
        hl.setSpacing(4)

        self.pen_btn = make_button("", "primary", "fa5s.pen", height=32)
        self.line_btn = make_button("", "secondary", "fa5s.slash", height=32)
        self.rect_btn = make_button("", "secondary", "fa5s.square", height=32)
        self.ellipse_btn = make_button("", "secondary", "fa5s.circle", height=32)
        self.arrow_btn = make_button("", "secondary", "fa5s.arrow-right", height=32)
        self.eraser_btn = make_button("", "secondary", "fa5s.eraser", height=32)
        self._tool_buttons = (
            (self.pen_btn, "pen", "Перо — свободное рисование"),
            (self.line_btn, "line", "Линия (Shift — угол 45°)"),
            (self.rect_btn, "rect", "Прямоугольник (Shift — квадрат)"),
            (self.ellipse_btn, "ellipse", "Окружность (Shift — круг)"),
            (self.arrow_btn, "arrow", "Стрелка (Shift — угол 45°)"),
            (self.eraser_btn, "eraser", "Ластик — стирать штрихи"),
        )
        for button, tool, tip in self._tool_buttons:
            button.setFixedWidth(34)
            button.setToolTip(tip)
            button.clicked.connect(partial(self._set_tool, tool))
            hl.addWidget(button)

        hl.addWidget(self._separator())

        self.undo_btn = make_button("", "secondary", "fa5s.undo", height=32)
        self.undo_btn.setFixedWidth(34)
        self.undo_btn.setToolTip("Отменить (Ctrl+Z)")
        self.undo_btn.clicked.connect(self._undo)
        hl.addWidget(self.undo_btn)

        self.redo_btn = make_button("", "secondary", "fa5s.redo", height=32)
        self.redo_btn.setFixedWidth(34)
        self.redo_btn.setToolTip("Повторить (Ctrl+Y)")
        self.redo_btn.clicked.connect(self._redo)
        hl.addWidget(self.redo_btn)

        self.clear_btn = make_button("", "secondary", "fa5s.trash", height=32)
        self.clear_btn.setFixedWidth(34)
        self.clear_btn.setToolTip("Очистить своё решение")
        self.clear_btn.clicked.connect(self._clear)
        hl.addWidget(self.clear_btn)

        reset_btn = make_button("", "secondary", "fa5s.expand-arrows-alt", height=32)
        reset_btn.setFixedWidth(34)
        reset_btn.setToolTip("Сбросить масштаб")
        reset_btn.clicked.connect(self._reset_view)
        hl.addWidget(reset_btn)

        hl.addWidget(self._separator())

        self.width_buttons: list[tuple[QPushButton, float]] = []
        for width, label, tip in (
            (2.0, "·", "Тонкое перо"),
            (4.0, "•", "Среднее перо"),
            (7.0, "●", "Толстое перо"),
        ):
            button = make_button(label, "secondary", None, height=32)
            button.setFixedWidth(30)
            button.setToolTip(tip)
            button.clicked.connect(partial(self._set_pen_width, width))
            self.width_buttons.append((button, width))
            hl.addWidget(button)

        hl.addWidget(self._separator())

        self.color_buttons: list[tuple[QPushButton, int]] = []
        for index, color in enumerate(PEN_COLORS):
            button = QPushButton()
            button.setFixedSize(22, 22)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip("Цвет пера")
            button.clicked.connect(partial(self._set_pen_color, index))
            self.color_buttons.append((button, index))
            hl.addWidget(button)

        hl.addStretch()
        hint = QLabel("Рисуйте в любом месте поля")
        hint.setToolTip(
            "Рисовать можно по всему полю, не только по картинке.\n"
            "Колесо — масштаб, СКМ — двигать картинку."
        )
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        hl.addWidget(hint)
        return bar

    @staticmethod
    def _separator() -> QWidget:
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFixedHeight(22)
        line.setStyleSheet(f"color: {Theme.BORDER};")
        return line

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setFixedWidth(320)
        sidebar.setObjectName("solve-answers")
        sidebar.setStyleSheet(
            f"QFrame#solve-answers {{ background-color: {Theme.BG_CARD};"
            f"border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_LG}px; }}\n"
            "QLabel { background: transparent; }"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        title = QLabel("Ответы детей")
        title.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        layout.addWidget(title)

        self.answers_meta = QLabel("")
        self.answers_meta.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(self.answers_meta)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self.answers_box = QVBoxLayout(inner)
        self.answers_box.setContentsMargins(0, 0, 2, 0)
        self.answers_box.setSpacing(4)
        self.answers_box.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)
        return sidebar

    # ------------------------------------------------------------------ data
    def _load_task(self) -> None:
        pixmap = (
            QPixmap(self._image_path)
            if self._image_path and os.path.exists(self._image_path)
            else QPixmap()
        )
        self.canvas.set_placeholder("Изображение задания не найдено")
        self.canvas.set_pixmap(
            pixmap if not pixmap.isNull() else None, compact=self._compact
        )
        self.canvas.set_pen_index(self._pen_index)
        self.canvas.set_pen_width(self._pen_width)
        self._set_tool(self._tool)
        self._restyle_pen_width()
        self._restyle_pen_color()
        self._update_buttons()
        self._fill_answers()

    def _fill_answers(self) -> None:
        """Сводка ответов: сколько раз какой ответ вводили."""
        while self.answers_box.count():
            item = self.answers_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        grouped: dict[str, dict] = {}
        for entry in self.answers:
            text = " ".join(str(entry.get("answer") or "").split())
            if not text:
                continue
            # «Москва» и «москва» — один и тот же ответ: считаем вместе,
            # а показываем самое частое написание.
            item = grouped.setdefault(
                text.casefold(), {"count": 0, "last": "", "forms": {}}
            )
            item["count"] += 1
            item["forms"][text] = item["forms"].get(text, 0) + 1
            date = str(entry.get("date") or "")
            if date > item["last"]:
                item["last"] = date

        total = sum(item["count"] for item in grouped.values())
        if total:
            self.answers_meta.setText(
                f"Всего ответов: {total} · разных: {len(grouped)}"
            )
        else:
            self.answers_meta.setText("Ответов по этому заданию пока нет")

        if not grouped:
            empty = QLabel("Никто ещё не вводил ответ на это задание.")
            empty.setWordWrap(True)
            empty.setStyleSheet(
                f"font-size: 12px; color: {Theme.TEXT_MUTED}; background: transparent;"
            )
            self.answers_box.addWidget(empty)
            self.answers_box.addStretch()
            return

        rows = []
        for item in grouped.values():
            text = max(item["forms"].items(), key=lambda pair: pair[1])[0]
            rows.append((text, item))
        for text, item in sorted(
            rows, key=lambda pair: (-pair[1]["count"], pair[0].casefold())
        ):
            card = QFrame()
            apply_card(card, Theme.RADIUS_SM)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 6, 10, 6)
            cl.setSpacing(1)

            answer = QLabel(text)
            answer.setWordWrap(True)
            answer.setTextInteractionFlags(Qt.TextSelectableByMouse)
            answer.setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
                "background: transparent;"
            )
            cl.addWidget(answer)

            meta_parts = [f"{item['count']} {_times_word(item['count'])}"]
            if item["last"]:
                meta_parts.append(f"последний {item['last']}")
            meta = QLabel(" · ".join(meta_parts))
            meta.setStyleSheet(
                f"font-size: 10px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            cl.addWidget(meta)
            self.answers_box.addWidget(card)
        self.answers_box.addStretch()

    # ------------------------------------------------------------------ actions
    def _set_tool(self, tool: str, *_args) -> None:
        allowed = {"pen", "line", "eraser", "rect", "ellipse", "arrow"}
        self._tool = tool if tool in allowed else "pen"
        self.canvas.set_tool(self._tool)
        for button, name, _tip in self._tool_buttons:
            restyle_button(button, "primary" if name == self._tool else "secondary")

    def _set_pen_width(self, width: float) -> None:
        self._pen_width = float(width)
        self.canvas.set_pen_width(self._pen_width)
        self._restyle_pen_width()

    def _restyle_pen_width(self) -> None:
        for button, value in self.width_buttons:
            restyle_button(
                button,
                "primary" if abs(value - self._pen_width) < 0.1 else "secondary",
            )
            # У узкой кнопки штатные боковые отступы съедают весь текст.
            button.setStyleSheet(
                button.styleSheet() + "QPushButton { padding: 0; font-size: 15px; }"
            )

    def _set_pen_color(self, index: int) -> None:
        self._pen_index = max(0, min(int(index), len(PEN_COLORS) - 1))
        self.canvas.set_pen_index(self._pen_index)
        self._restyle_pen_color()

    def _restyle_pen_color(self) -> None:
        for button, value in self.color_buttons:
            selected = value == self._pen_index
            border = Theme.TEXT_PRIMARY if selected else Theme.BORDER
            border_width = 3 if selected else 1
            button.setStyleSheet(
                f"QPushButton {{ background-color: {PEN_COLORS[value]};"
                f"border: {border_width}px solid {border};"
                "border-radius: 11px; padding: 0; }"
            )

    def _undo(self) -> None:
        self.canvas.undo()

    def _redo(self) -> None:
        self.canvas.redo()

    def _clear(self) -> None:
        self.canvas.clear_strokes()

    def _reset_view(self) -> None:
        self.canvas.reset_view()

    def _update_buttons(self, *_args) -> None:
        self.undo_btn.setEnabled(self.canvas.can_undo())
        self.redo_btn.setEnabled(self.canvas.can_redo())
        self.clear_btn.setEnabled(bool(self.canvas.strokes()))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        if event.matches(QKeySequence.StandardKey.Undo):
            self._undo()
            return
        if event.matches(QKeySequence.StandardKey.Redo):
            self._redo()
            return
        super().keyPressEvent(event)
