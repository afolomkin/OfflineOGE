"""Окно «Решить вместе»: черновик ученика и чистое поле рядом.

Открывается из окна «Решения и черновики» по клику на картинку задания.
Слева — работа ученика (только просмотр), справа — тот же лист без
черновика, на котором учитель может решать задание вместе с учеником.
Обе панели используют одну и ту же страницу холста, поэтому картинка и
рисунок совпадают по расположению.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import (
    apply_card,
    make_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.testing.canvas import TaskCanvas
from app.ui_qt.theme import Theme

TEACHER_COLOR = "#0066FF"
STUDENT_COLOR = "#E11D48"
ERASED_COLOR = "#94A3B8"


class SolveTogetherWindow(QMainWindow):
    """Слева черновик ученика, справа чистое поле для совместного решения."""

    def __init__(
        self,
        parent=None,
        *,
        image_path: str = "",
        task_num: int = 0,
        subtitle: str = "",
        strokes: list | None = None,
        erased: list | None = None,
        coord_size: tuple[int, int] = (1000, 700),
        page_rect=None,
        image_rect=None,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.image_path = str(image_path or "")
        self.task_num = int(task_num or 0)
        self.subtitle = str(subtitle or "")
        self._strokes = list(strokes or [])
        self._erased = list(erased or [])
        self._coord_size = (
            max(1, int(coord_size[0])),
            max(1, int(coord_size[1])),
        )
        self._page_rect = page_rect
        self._image_rect = image_rect
        self._compact = bool(compact)

        title = f"Решить вместе | Задание №{self.task_num}" if self.task_num else "Решить вместе"
        self.setWindowTitle(title)
        remove_window_close_button(self)
        self.setMinimumSize(1100, 640)
        self.resize(1500, 860)

        self._build_ui()
        self._render()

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
        bl.addWidget(
            self._build_panel(
                "Черновик ученика",
                "Работа ученика — только просмотр",
                editable=False,
                accent=STUDENT_COLOR,
            ),
            1,
        )
        bl.addWidget(
            self._build_panel(
                "Пустое поле",
                "Решайте здесь — ЛКМ рисует, ПКМ стирает",
                editable=True,
                accent=TEACHER_COLOR,
            ),
            1,
        )
        root.addWidget(body, 1)

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("solve-together-header")
        bar.setFixedHeight(60)
        bar.setStyleSheet(
            f"QFrame#solve-together-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 16, 0)
        layout.setSpacing(10)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel("Решить вместе")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        text.addWidget(title)
        subtitle = QLabel(self.subtitle or "Черновик ученика и чистое поле")
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(subtitle)
        layout.addLayout(text)
        layout.addStretch()

        reset_btn = make_button("Сбросить вид", "secondary", "fa5s.expand-arrows-alt", 34)
        reset_btn.clicked.connect(self._reset_views)
        layout.addWidget(reset_btn)

        close_btn = make_button("Закрыть", "primary", "fa5s.times", 34)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return bar

    def _build_panel(
        self, title: str, hint: str, *, editable: bool, accent: str
    ) -> QWidget:
        panel = QFrame()
        apply_card(panel, Theme.RADIUS_LG)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        head = QWidget()
        head.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(14, 8, 10, 8)
        hl.setSpacing(8)

        dot = QLabel("●")
        dot.setStyleSheet(
            f"color: {accent}; background: transparent; font-size: 12px;"
        )
        hl.addWidget(dot)

        label = QLabel(title)
        label.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        hl.addWidget(label)
        hl.addStretch()

        if editable:
            self.undo_btn = make_button("", "secondary", "fa5s.undo", 28)
            self.undo_btn.setFixedWidth(32)
            self.undo_btn.setToolTip("Отменить (Ctrl+Z)")
            self.undo_btn.clicked.connect(self._undo)
            hl.addWidget(self.undo_btn)

            self.redo_btn = make_button("", "secondary", "fa5s.redo", 28)
            self.redo_btn.setFixedWidth(32)
            self.redo_btn.setToolTip("Повторить (Ctrl+Y)")
            self.redo_btn.clicked.connect(self._redo)
            hl.addWidget(self.redo_btn)

            self.clear_btn = make_button("", "secondary", "fa5s.trash", 28)
            self.clear_btn.setFixedWidth(32)
            self.clear_btn.setToolTip("Очистить пустое поле")
            self.clear_btn.clicked.connect(self._clear)
            hl.addWidget(self.clear_btn)

        hint_label = QLabel(hint)
        hint_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        hl.addWidget(hint_label)
        layout.addWidget(head)

        canvas = TaskCanvas(panel)
        layout.addWidget(canvas, 1)

        if editable:
            self.solve_canvas = canvas
        else:
            self.draft_canvas = canvas
        return panel

    # --------------------------------------------------------------- render
    def _render(self) -> None:
        pixmap = (
            QPixmap(self.image_path)
            if self.image_path and os.path.exists(self.image_path)
            else QPixmap()
        )
        shown = pixmap if not pixmap.isNull() else None

        self.draft_canvas.set_placeholder("Изображение задания не найдено")
        self.draft_canvas.set_pixmap(shown, compact=self._compact)
        self.draft_canvas.set_pen_color(STUDENT_COLOR)
        self.draft_canvas.set_erased_strokes(self._erased, self._coord_size, ERASED_COLOR)
        self.draft_canvas.set_base_strokes(self._strokes, self._coord_size, STUDENT_COLOR)
        self.draft_canvas.set_field_style(False)
        self.draft_canvas.set_drawing_enabled(False)
        if self._page_rect is not None:
            self.draft_canvas.set_page(self._page_rect, self._image_rect)

        self.solve_canvas.set_placeholder("Изображение задания не найдено")
        self.solve_canvas.set_pixmap(shown, compact=self._compact)
        self.solve_canvas.set_pen_color(TEACHER_COLOR)
        self.solve_canvas.set_pen_width(3.0)
        self.solve_canvas.set_field_style(True)
        self.solve_canvas.set_drawing_enabled(True)
        self.solve_canvas.strokes_changed.connect(self._update_buttons)
        self.solve_canvas.history_changed.connect(self._update_buttons)
        if self._page_rect is not None:
            self.solve_canvas.set_page(self._page_rect, self._image_rect)
        self._update_buttons()

    # --------------------------------------------------------------- actions
    def _update_buttons(self) -> None:
        self.undo_btn.setEnabled(self.solve_canvas.can_undo())
        self.redo_btn.setEnabled(self.solve_canvas.can_redo())
        self.clear_btn.setEnabled(bool(self.solve_canvas.strokes()))

    def _undo(self) -> None:
        self.solve_canvas.undo()
        self._update_buttons()

    def _redo(self) -> None:
        self.solve_canvas.redo()
        self._update_buttons()

    def _clear(self) -> None:
        self.solve_canvas.clear_strokes()
        self._update_buttons()

    def _reset_views(self) -> None:
        self.draft_canvas.reset_view()
        self.solve_canvas.reset_view()


__all__ = ["SolveTogetherWindow"]
