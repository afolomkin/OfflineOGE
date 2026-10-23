"""Qt-окно просмотра решений и черновиков ученика."""

from __future__ import annotations

import glob
import os
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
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
from app.core import drafts_repo
from app.core.tasks_repository import get_answer_map
from app.ui_qt.theme import Theme
from app.ui_qt.testing.canvas import TaskCanvas
from app.ui_qt.testing.common import (
    TitleBar,
    btn_style,
    apply_card,
    set_icon,
)

TEACHER_COLOR = "#0066FF"


class DraftReviewWindow(QMainWindow):
    """Показывает задания, ответы и черновик ученика; учитель может рисовать поверх."""

    def __init__(
        self,
        parent=None,
        test_info: dict | None = None,
        initial_task_idx: int = 0,
        on_close=None,
    ) -> None:
        super().__init__(parent)
        self.test_info = test_info or {}
        self.on_close = on_close
        self.filepath = _state.filepath
        self.initial_task_idx = max(0, int(initial_task_idx or 0))
        self._current: int | None = None
        self._show_draft = True
        self._compact = False
        self._teacher_strokes: dict[int, list] = {}
        self._teacher_coord: tuple[int, int] | None = None

        self._load_data()
        self.correct_answers = {}
        try:
            self.correct_answers = get_answer_map(self.filepath)
        except Exception:
            pass

        variant = self.test_info.get("variant_num", "")
        fio = self.test_info.get("student_name", "")
        self.setWindowTitle(f"Решения и черновики | Вариант №{variant} — {fio}")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setMinimumSize(1000, 600)
        self.resize(1400, 900)

        self._build_ui()
        self._load_task(min(self.initial_task_idx, self.total_tasks - 1))

    # ------------------------------------------------------------------ data
    def _load_data(self) -> None:
        raw = self.test_info.get("drafts")
        if not raw or not isinstance(raw, dict):
            raw = drafts_repo.get_drafts_for_test(
                filepath=self.filepath,
                test_id=self.test_info.get("test_id"),
                student_id=self.test_info.get("student_id"),
                test_date=self.test_info.get("test_date"),
                variant_num=str(self.test_info.get("variant_num", "")),
            )

        self.drafts: dict[int, dict] = {}
        for key, value in (raw or {}).items():
            try:
                self.drafts[int(key)] = value
            except (TypeError, ValueError):
                continue

        tasks = self.test_info.get("tasks") or {}
        if tasks:
            self.total_tasks = max(1, min(10, len(tasks)))
        elif self.drafts:
            self.total_tasks = max(1, min(10, max(self.drafts)))
        else:
            self.total_tasks = 10

    def _draft(self, task_num: int) -> dict | None:
        return self.drafts.get(task_num)

    def _task_data(self, task_num: int) -> dict:
        tasks = self.test_info.get("tasks") or {}
        return tasks.get(str(task_num)) or tasks.get(task_num) or {}

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_title_bar())

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(10, 10, 0, 10)
        bl.setSpacing(10)

        left = QWidget()
        left.setStyleSheet("background: transparent;")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)

        header = QFrame()
        apply_card(header, 10)
        header.setFixedHeight(62)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 8, 12, 8)
        hl.setSpacing(6)

        self.task_title = QLabel("Задание № 1")
        self.task_title.setStyleSheet(
            f"font-size: 18px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        hl.addWidget(self.task_title)
        hl.addSpacing(6)

        self.badge = QLabel("Нет черновика")
        self.badge.setMinimumWidth(100)
        self.badge.setStyleSheet(self._badge_qss(Theme.BG_CARD, Theme.TEXT_MUTED))
        hl.addWidget(self.badge)
        hl.addStretch()

        self.show_btn = self._button("Скрыть", Theme.SUCCESS, "#15803D")
        set_icon(self.show_btn, "fa5s.eye")
        self.show_btn.setFixedWidth(100)
        self.show_btn.setToolTip("Показать или скрыть черновик ученика")
        self.show_btn.clicked.connect(self._toggle_draft)
        hl.addWidget(self.show_btn)

        self.reset_btn = self._button(
            "", "#F1F5F9", "#E2E8F0", Theme.TEXT_PRIMARY,
            "1px solid " + Theme.BORDER,
        )
        set_icon(self.reset_btn, "fa5s.undo", Theme.TEXT_PRIMARY)
        self.reset_btn.setFixedWidth(40)
        self.reset_btn.setToolTip("Вернуть исходный черновик ученика")
        self.reset_btn.clicked.connect(self._reset_to_original)
        hl.addWidget(self.reset_btn)

        self.clear_btn = self._button(
            "", "#FEE2E2", "#FECACA", "#DC2626",
            "1px solid #FECACA",
        )
        set_icon(self.clear_btn, "fa5s.eraser", "#DC2626")
        self.clear_btn.setFixedWidth(40)
        self.clear_btn.setToolTip("Очистить только заметки учителя")
        self.clear_btn.clicked.connect(self._clear_notes)
        hl.addWidget(self.clear_btn)

        self.zoom_btn = self._button(
            "", Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
            "1px solid " + Theme.BORDER,
        )
        set_icon(self.zoom_btn, "fa5s.search-minus", Theme.TEXT_PRIMARY)
        self.zoom_btn.setFixedWidth(44)
        self.zoom_btn.setToolTip("Уменьшить изображение")
        self.zoom_btn.clicked.connect(self._toggle_zoom)
        hl.addWidget(self.zoom_btn)

        ll.addWidget(header)

        canvas_card = QFrame()
        apply_card(canvas_card, 10)
        cl = QVBoxLayout(canvas_card)
        cl.setContentsMargins(5, 5, 5, 5)
        self.canvas = TaskCanvas(canvas_card)
        self.canvas.set_pen_color(TEACHER_COLOR)
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        cl.addWidget(self.canvas)
        ll.addWidget(canvas_card, 1)

        bl.addWidget(left, 1)
        bl.addWidget(self._build_sidebar())
        root.addWidget(body, 1)

    def _build_title_bar(self) -> QWidget:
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

        title = QLabel(self.windowTitle())
        title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)
        layout.addStretch()

        hint = QLabel("ЛКМ — рисовать (синий), ПКМ — стирать")
        hint.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(hint)
        layout.addStretch()

        for text, callback in (("—", self.showMinimized), ("□", self._toggle_max), ("✕", self.close)):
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
        return bar

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setFixedWidth(330)
        sidebar.setObjectName("sidebar")
        sidebar.setStyleSheet(
            f"QFrame#sidebar {{ background-color: {Theme.BG_CARD};"
            f"border-left: 1px solid {Theme.BORDER}; }}\n"
            "QLabel { background: transparent; }"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)

        info = QFrame()
        apply_card(info, 9)
        il = QVBoxLayout(info)
        il.setContentsMargins(14, 9, 14, 9)
        il.setSpacing(2)

        fio = QLabel(self.test_info.get("student_name", "Ученик"))
        fio.setWordWrap(True)
        fio.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        il.addWidget(fio)

        klass = self.test_info.get("klass", "")
        variant = self.test_info.get("variant_num", "")
        date = self.test_info.get("test_date", "")
        for text in (
            f"Класс: {klass}  |  Вариант: {variant}",
            f"Дата: {date}",
        ):
            label = QLabel(text)
            label.setStyleSheet(
                f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            il.addWidget(label)
        layout.addWidget(info)

        details = QFrame()
        apply_card(details, 9)
        dl = QVBoxLayout(details)
        dl.setContentsMargins(14, 8, 14, 9)
        dl.setSpacing(2)

        self.detail_title = QLabel("Задание № 1")
        self.detail_title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        dl.addWidget(self.detail_title)

        self.detail_status = QLabel("—")
        self.detail_status.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        dl.addWidget(self.detail_status)

        self.detail_user = QLabel("Ответ ученика: —")
        self.detail_user.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        dl.addWidget(self.detail_user)

        self.detail_right = QLabel("Правильный ответ: —")
        self.detail_right.setStyleSheet(
            f"font-size: 11px; color: {Theme.SUCCESS}; background: transparent;"
        )
        dl.addWidget(self.detail_right)
        layout.addWidget(details)

        title = QLabel("Задания варианта")
        title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        layout.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 2, 0)
        rows.setSpacing(3)

        self.task_buttons: list[QPushButton] = []
        self.answer_labels: list[QLabel] = []
        for i in range(self.total_tasks):
            task_num = i + 1
            t_data = self._task_data(task_num)
            draft = self._draft(task_num)
            has_draft = bool(draft and draft.get("strokes"))
            user_ans = str(t_data.get("answer", "") or "")
            is_solved = bool(t_data.get("is_solved", 0))

            row = QFrame()
            apply_card(row, 8)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(5, 4, 6, 4)
            rl.setSpacing(6)

            btn = QPushButton(f"{task_num} •" if has_draft else str(task_num))
            btn.setFixedHeight(36)
            btn.setMinimumWidth(52 if has_draft else 42)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, idx=i: self._load_task(idx))
            rl.addWidget(btn)
            self.task_buttons.append(btn)

            if is_solved:
                symbol, color = "✔", Theme.SUCCESS
            elif user_ans:
                symbol, color = "✖", Theme.DANGER
            else:
                symbol, color = "—", Theme.TEXT_MUTED
            label = QLabel(f"{symbol} Ответ: {user_ans or 'нет'}")
            label.setWordWrap(False)
            label.setStyleSheet(
                f"font-size: 10px; font-weight: bold; color: {color};"
                "background: transparent;"
            )
            rl.addWidget(label, 1)
            self.answer_labels.append(label)
            rows.addWidget(row)

        rows.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        close_btn = QPushButton("Закрыть просмотр")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedHeight(44)
        close_btn.setStyleSheet(btn_style("#64748B", "#475569", "white"))
        set_icon(close_btn, "fa5s.sign-out-alt")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return sidebar

    def _button(
        self,
        text: str,
        bg: str,
        hover: str,
        fg: str = "white",
        border: str = "none",
    ) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(38)
        btn.setStyleSheet(btn_style(bg, hover, fg, border))
        return btn

    # ------------------------------------------------------------------ tasks
    def _load_task(self, index: int) -> None:
        if not (0 <= index < self.total_tasks):
            return
        if self._current is not None:
            self._save_teacher_strokes()

        self._current = index
        task_num = index + 1
        self.task_title.setText(f"Задание № {task_num}")

        image_name = ""
        draft = self._draft(task_num)
        t_data = self._task_data(task_num)
        if draft:
            image_name = str(draft.get("image_path") or "")
        if not image_name:
            image_name = str(t_data.get("image_path") or t_data.get("image") or "")
        image_path = self._find_image(task_num, image_name)

        pixmap = QPixmap(image_path) if image_path and os.path.exists(image_path) else QPixmap()
        self.canvas.set_placeholder(f"Изображение задания №{task_num} не найдено")
        self.canvas.set_pixmap(pixmap if not pixmap.isNull() else None, compact=self._compact)

        strokes = (draft or {}).get("strokes") or []
        coord_w = int((draft or {}).get("canvas_width") or 1000)
        coord_h = int((draft or {}).get("canvas_height") or 700)

        self.canvas.set_pen_color(TEACHER_COLOR)
        self.canvas.set_base_strokes(strokes, (coord_w, coord_h), "#E11D48")
        teacher = self._teacher_strokes.get(index, [])
        self.canvas.set_strokes(teacher, self._teacher_coord or (coord_w, coord_h))
        self.canvas.set_base_visible(self._show_draft)
        self.canvas.set_editable_visible(self._show_draft)
        self.canvas.set_drawing_enabled(self._show_draft)

        self._update_task_buttons()
        self._update_details(task_num, image_name, image_path)
        self._update_badge()

    def _find_image(self, task_num: int, image_name: str) -> str:
        if image_name and os.path.isfile(image_name):
            return os.path.abspath(image_name)
        if not image_name:
            image_name = f"{task_num}_1.jpg"
        clean = os.path.basename(image_name)

        candidate = os.path.join(self.filepath, str(task_num), clean)
        if os.path.isfile(candidate):
            return candidate
        candidate = os.path.join(self.filepath, image_name)
        if os.path.isfile(candidate):
            return candidate

        task_dir = os.path.join(self.filepath, str(task_num))
        if os.path.isdir(task_dir):
            for ext in ("*.jpg", "*.jpeg", "*.png"):
                found = glob.glob(os.path.join(task_dir, ext))
                if found:
                    return found[0]
        return ""

    def _update_task_buttons(self) -> None:
        for i, btn in enumerate(self.task_buttons):
            task_num = i + 1
            t_data = self._task_data(task_num)
            draft = self._draft(task_num)
            has_draft = bool(draft and draft.get("strokes"))
            text = f"{task_num} •" if has_draft else str(task_num)
            btn.setText(text)

            if i == self._current:
                style = btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white")
            elif t_data.get("is_solved"):
                style = btn_style("#DCFCE7", "#BBF7D0", Theme.SUCCESS)
            elif t_data.get("answer"):
                style = btn_style("#FEE2E2", "#FECACA", Theme.DANGER)
            else:
                style = btn_style(
                    Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
                    "1px solid " + Theme.BORDER,
                )
            btn.setStyleSheet(style)

    def _update_details(self, task_num: int, image_name: str, image_path: str) -> None:
        t_data = self._task_data(task_num)
        user_ans = str(t_data.get("answer", "") or "")
        is_solved = bool(t_data.get("is_solved", 0))

        self.detail_title.setText(f"Задание № {task_num}")
        if is_solved:
            self.detail_status.setText("✔ Решено верно")
            self.detail_status.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {Theme.SUCCESS};"
                "background: transparent;"
            )
        elif user_ans:
            self.detail_status.setText("✖ Ошибка")
            self.detail_status.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {Theme.DANGER};"
                "background: transparent;"
            )
        else:
            self.detail_status.setText("— Нет ответа")
            self.detail_status.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_MUTED};"
                "background: transparent;"
            )

        self.detail_user.setText(f"Ответ ученика: {user_ans or 'нет'}")
        clean = os.path.basename(image_path or image_name)
        right = self.correct_answers.get(clean, "—") if clean else "—"
        self.detail_right.setText(f"Правильный ответ: {right or '—'}")

    def _update_badge(self) -> None:
        if self._current is None:
            return
        index = self._current
        task_num = index + 1
        teacher = self._teacher_strokes.get(index) or []
        draft = self._draft(task_num)
        has_draft = bool(draft and draft.get("strokes"))

        if teacher:
            text, bg, fg = "Заметки учителя", Theme.PRIMARY_LIGHT, Theme.PRIMARY
        elif has_draft:
            erased = bool(draft.get("was_erased_by_student") or draft.get("was_erased"))
            if erased:
                text, bg, fg = (
                    "Стёрт учеником", "#FEF3C7", "#D97706"
                )
            else:
                text, bg, fg = "Черновик ученика", "#DCFCE7", Theme.SUCCESS
        else:
            text, bg, fg = "Нет черновика", Theme.BG_CARD, Theme.TEXT_MUTED
        self.badge.setText(text)
        self.badge.setStyleSheet(self._badge_qss(bg, fg))

    @staticmethod
    def _badge_qss(bg: str, fg: str) -> str:
        return (
            f"background-color: {bg}; color: {fg}; border-radius: 7px;"
            "padding: 5px 10px; font-size: 11px; font-weight: bold;"
        )

    # ------------------------------------------------------------------ actions
    def _toggle_draft(self) -> None:
        self._show_draft = not self._show_draft
        self.canvas.set_base_visible(self._show_draft)
        self.canvas.set_editable_visible(self._show_draft)
        self.canvas.set_drawing_enabled(self._show_draft)
        if self._show_draft:
            self.show_btn.setText("Скрыть")
            self.show_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#15803D", "white"))
            set_icon(self.show_btn, "fa5s.eye")
        else:
            self.show_btn.setText("Показать")
            self.show_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white"))
            set_icon(self.show_btn, "fa5s.eye-slash")

    def _toggle_zoom(self) -> None:
        self._compact = not self._compact
        self.canvas.set_compact(self._compact)
        if self._compact:
            set_icon(self.zoom_btn, "fa5s.search-plus", "white")
            self.zoom_btn.setToolTip("Увеличить изображение")
            self.zoom_btn.setStyleSheet(
                btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white")
            )
        else:
            set_icon(self.zoom_btn, "fa5s.search-minus", Theme.TEXT_PRIMARY)
            self.zoom_btn.setToolTip("Уменьшить изображение")
            self.zoom_btn.setStyleSheet(
                btn_style(
                    Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
                    "1px solid " + Theme.BORDER,
                )
            )

    def _save_teacher_strokes(self) -> None:
        if self._current is None:
            return
        strokes = self.canvas.strokes()
        self._teacher_strokes[self._current] = strokes
        if strokes:
            self._teacher_coord = self.canvas.coord_size

    def _on_strokes_changed(self) -> None:
        self._save_teacher_strokes()
        self._update_badge()

    def _reset_to_original(self) -> None:
        if self._current is None:
            return
        self._teacher_strokes.pop(self._current, None)
        self.canvas.set_strokes([])
        self.canvas.set_base_visible(self._show_draft)
        self.canvas.set_editable_visible(self._show_draft)
        self._update_badge()

    def _clear_notes(self) -> None:
        if self._current is None:
            return
        self._teacher_strokes[self._current] = []
        self.canvas.set_strokes([])
        self._update_badge()

    # ------------------------------------------------------------------ window
    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_teacher_strokes()
        if callable(self.on_close):
            try:
                self.on_close()
            except Exception:
                pass
        event.accept()
