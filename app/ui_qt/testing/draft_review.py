"""Qt-окно просмотра решений и черновиков ученика."""

from __future__ import annotations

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
from app.core.skill_rules import task_number as slot_task_number
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_answer_map
from app.ui_qt.design.widgets import (
    Card,
    apply_card,
    make_button,
    page_background,
    remove_window_close_button,
    restyle_button,
    tint,
)
from app.ui_qt.theme import Theme
from app.ui_qt.testing.canvas import (
    TaskCanvas,
    draft_page_rect,
    image_rect_in,
)

TEACHER_COLOR = "#0066FF"


def _review_task_qss(state: str) -> str:
    if state == "current":
        bg, hover, fg, border = (
            Theme.PRIMARY,
            Theme.PRIMARY_HOVER,
            "#FFFFFF",
            Theme.PRIMARY,
        )
    elif state == "solved":
        bg, hover, fg = (
            tint(Theme.SUCCESS, 0.14),
            tint(Theme.SUCCESS, 0.22),
            Theme.SUCCESS_DARK,
        )
        border = tint(Theme.SUCCESS, 0.45)
    elif state == "wrong":
        bg, hover, fg = (
            tint(Theme.DANGER, 0.10),
            tint(Theme.DANGER, 0.18),
            Theme.DANGER,
        )
        border = tint(Theme.DANGER, 0.40)
    else:
        bg, hover, fg = Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY
        border = Theme.BORDER
    return (
        f"QPushButton {{ background-color: {bg}; color: {fg};"
        f"border: 1px solid {border}; border-radius: {Theme.RADIUS_SM}px;"
        "font-weight: 600; padding: 0 6px; }"
        f"QPushButton:hover {{ background-color: {hover}; }}"
    )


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
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.test_info = test_info or {}
        self.on_close = on_close
        self.filepath = _state.filepath
        self.initial_task_idx = max(0, int(initial_task_idx or 0))
        self._current: int | None = None
        self._show_draft = True
        self._show_erased = True
        self._compact = False
        self._teacher_strokes: dict[int, list] = {}
        self._teacher_coord: tuple[int, int] | None = None
        # Страница текущего черновика: холст ученика и всё, что он дорисовал
        # за его пределами (рисование при уменьшенном масштабе).
        self._page_coord: tuple[int, int] = (1000, 700)
        self._page_strokes: list = []
        self._page_pixmap = None
        self._page_rect = None
        self._page_image_rect = None
        # Показывать ли рисунок и за верхним/левым краем холста (иначе
        # картинка остаётся на своём месте и не «съезжает» вниз).
        self._show_full_page = False
        self._solve_win = None
        self._current_image_path = ""
        self._current_task_num = 0

        self._load_data()
        self.correct_answers = {}
        try:
            self.correct_answers = get_answer_map(self.filepath)
        except Exception:
            pass

        variant = self.test_info.get("variant_num", "")
        fio = self.test_info.get("student_name", "")
        self.setWindowTitle(f"Решения и черновики | Вариант №{variant} — {fio}")
        remove_window_close_button(self)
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
        if not isinstance(tasks, dict):
            tasks = {}
        numbers = []
        self._numbers: dict[int, int] = {}
        for key, slot in tasks.items():
            try:
                position = int(key)
            except (TypeError, ValueError):
                continue
            numbers.append(position)
            number = slot_task_number(
                key, slot if isinstance(slot, dict) else {}
            )
            self._numbers[position] = number if number is not None else position
        numbers.extend(self.drafts)
        self.total_tasks = (
            max(numbers) if numbers else current_profile().task_count
        )

    def _number(self, position: int) -> int:
        """Настоящий номер задания для позиции в варианте."""
        return self._numbers.get(position, position)

    def _draft(self, task_num: int) -> dict | None:
        return self.drafts.get(task_num)

    @staticmethod
    def _has_draft(draft: dict | None) -> bool:
        return bool(
            draft and (draft.get("strokes") or draft.get("erased_strokes"))
        )

    def _task_data(self, task_num: int) -> dict:
        tasks = self.test_info.get("tasks") or {}
        return tasks.get(str(task_num)) or tasks.get(task_num) or {}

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

        header = QFrame()
        apply_card(header, Theme.RADIUS_LG)
        header.setFixedHeight(56)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 8, 12, 8)
        hl.setSpacing(8)

        self.task_title = QLabel("Задание № 1")
        self.task_title.setStyleSheet(
            f"font-size: 18px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        hl.addWidget(self.task_title)
        hl.addSpacing(6)

        self.badge = QLabel("Нет черновика")
        self.badge.setMinimumWidth(100)
        self.badge.setStyleSheet(
            self._badge_qss(Theme.BG_CARD, Theme.TEXT_MUTED)
        )
        hl.addWidget(self.badge)
        hl.addStretch()

        self.show_btn = make_button("Скрыть", "success", "fa5s.eye")
        self.show_btn.setFixedWidth(100)
        self.show_btn.setToolTip("Показать или скрыть черновик ученика")
        self.show_btn.clicked.connect(self._toggle_draft)
        hl.addWidget(self.show_btn)

        self.erased_btn = make_button("Стёртое", "primary", "fa5s.ghost")
        self.erased_btn.setFixedWidth(100)
        self.erased_btn.setToolTip("Показать или скрыть штрихи, стёртые учеником")
        self.erased_btn.clicked.connect(self._toggle_erased)
        hl.addWidget(self.erased_btn)

        self.reset_btn = make_button("", "secondary", "fa5s.undo")
        self.reset_btn.setFixedWidth(40)
        self.reset_btn.setToolTip("Вернуть исходный черновик ученика")
        self.reset_btn.clicked.connect(self._reset_to_original)
        hl.addWidget(self.reset_btn)

        self.clear_btn = make_button("", "secondary", "fa5s.eraser")
        self.clear_btn.setFixedWidth(40)
        self.clear_btn.setToolTip("Очистить только заметки учителя")
        self.clear_btn.clicked.connect(self._clear_notes)
        hl.addWidget(self.clear_btn)

        self.page_btn = make_button("", "secondary", "fa5s.expand-arrows-alt")
        self.page_btn.setFixedWidth(40)
        self.page_btn.setToolTip(
            "Показать весь черновик, включая рисунок за верхним или левым краем"
        )
        self.page_btn.clicked.connect(self._toggle_full_page)
        hl.addWidget(self.page_btn)

        self.zoom_btn = make_button("", "secondary", "fa5s.search-minus")
        self.zoom_btn.setFixedWidth(44)
        self.zoom_btn.setToolTip("Уменьшить изображение")
        self.zoom_btn.clicked.connect(self._toggle_zoom)
        hl.addWidget(self.zoom_btn)

        ll.addWidget(header)

        canvas_card = QFrame()
        apply_card(canvas_card, Theme.RADIUS_LG)
        cl = QVBoxLayout(canvas_card)
        cl.setContentsMargins(0, 0, 0, 0)
        self.canvas = TaskCanvas(canvas_card)
        self.canvas.set_pen_color(TEACHER_COLOR)
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        self.canvas.clicked.connect(self._open_solve_together)
        cl.addWidget(self.canvas, 1)
        ll.addWidget(canvas_card, 1)

        bl.addWidget(left, 1)
        bl.addWidget(self._build_sidebar())
        root.addWidget(body, 1)

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("review-header")
        bar.setFixedHeight(60)
        bar.setStyleSheet(
            f"QFrame#review-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(12)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel("Решения и черновики")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        text.addWidget(title)

        fio = self.test_info.get("student_name", "")
        klass = self.test_info.get("klass", "")
        variant = self.test_info.get("variant_num", "")
        date = self.test_info.get("test_date", "")
        subtitle_text = " · ".join(
            part
            for part in (
                fio,
                klass,
                f"Вариант №{variant}" if variant else "",
                date,
            )
            if part
        )
        subtitle = QLabel(subtitle_text or "Просмотр работ ученика")
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(subtitle)
        layout.addLayout(text)
        layout.addStretch()

        hint = QLabel(
            "Клик по картинке — решить вместе · ЛКМ — рисовать, ПКМ — стирать"
        )
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)
        return bar

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setFixedWidth(330)
        sidebar.setObjectName("review-sidebar")
        sidebar.setStyleSheet(
            f"QFrame#review-sidebar {{ background-color: {Theme.BG_CARD};"
            f"border-left: 1px solid {Theme.BORDER}; }}\n"
            "QLabel { background: transparent; }"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        info = Card(margins=(14, 10, 14, 10), spacing=2)
        fio = QLabel(self.test_info.get("student_name", "Ученик"))
        fio.setWordWrap(True)
        fio.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.body.addWidget(fio)

        klass = self.test_info.get("klass", "")
        variant = self.test_info.get("variant_num", "")
        date = self.test_info.get("test_date", "")
        for text in (
            f"Класс: {klass}  |  Вариант: {variant}",
            f"Дата: {date}",
        ):
            label = QLabel(text)
            label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            info.body.addWidget(label)
        layout.addWidget(info)

        details = Card(margins=(14, 9, 14, 10), spacing=2)
        self.detail_title = QLabel("Задание № 1")
        self.detail_title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        details.body.addWidget(self.detail_title)

        self.detail_status = QLabel("—")
        self.detail_status.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        details.body.addWidget(self.detail_status)

        self.detail_user = QLabel("Ответ ученика: —")
        self.detail_user.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        details.body.addWidget(self.detail_user)

        self.detail_right = QLabel("Правильный ответ: —")
        self.detail_right.setStyleSheet(
            f"font-size: 11px; color: {Theme.SUCCESS}; background: transparent;"
        )
        details.body.addWidget(self.detail_right)
        layout.addWidget(details)

        self.solve_btn = make_button(
            "Решить вместе", "primary", "fa5s-pen", height=40
        )
        self.solve_btn.setToolTip(
            "Открыть черновик ученика и чистое поле рядом"
        )
        self.solve_btn.clicked.connect(self._open_solve_together)
        layout.addWidget(self.solve_btn)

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
            position = i + 1
            task_num = self._number(position)
            t_data = self._task_data(position)
            draft = self._draft(position)
            has_draft = self._has_draft(draft)
            user_ans = str(t_data.get("answer", "") or "")
            is_solved = bool(t_data.get("is_solved", 0))

            row = QFrame()
            apply_card(row, Theme.RADIUS_SM)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(5, 4, 6, 4)
            rl.setSpacing(6)

            btn = QPushButton(f"{task_num} •" if has_draft else str(task_num))
            btn.setFixedHeight(36)
            btn.setMinimumWidth(52 if has_draft else 42)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(_review_task_qss("empty"))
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

        close_btn = make_button(
            "Закрыть просмотр", "secondary", "fa5s.sign-out-alt", height=42
        )
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return sidebar

    # ------------------------------------------------------------------ tasks
    def _load_task(self, index: int) -> None:
        if not (0 <= index < self.total_tasks):
            return
        if self._current is not None:
            self._save_teacher_strokes()
            self._close_solve_window()

        self._current = index
        position = index + 1
        task_num = self._number(position)
        self.task_title.setText(f"Задание № {task_num}")

        image_name = ""
        draft = self._draft(position)
        t_data = self._task_data(position)
        if draft:
            image_name = str(draft.get("image_path") or "")
        if not image_name:
            image_name = str(t_data.get("image_path") or t_data.get("image") or "")
        image_path = self._find_image(task_num, image_name)
        self._current_image_path = image_path or ""
        self._current_task_num = task_num

        pixmap = QPixmap(image_path) if image_path and os.path.exists(image_path) else QPixmap()
        self.canvas.set_placeholder(f"Изображение задания №{task_num} не найдено")
        self.canvas.set_pixmap(pixmap if not pixmap.isNull() else None, compact=self._compact)

        strokes = (draft or {}).get("strokes") or []
        erased = (draft or {}).get("erased_strokes") or []
        # Если ученик всё стёр, показываем архив как основной рисунок,
        # а серый слой оставляем пустым.
        if not strokes and erased:
            strokes, erased = erased, []
        coord_w = int((draft or {}).get("canvas_width") or 1000)
        coord_h = int((draft or {}).get("canvas_height") or 700)

        self.canvas.set_pen_color(TEACHER_COLOR)
        self.canvas.set_erased_strokes(erased, (coord_w, coord_h), "#94A3B8")
        self.canvas.set_base_strokes(strokes, (coord_w, coord_h), "#E11D48")
        teacher = self._teacher_strokes.get(index, [])
        self.canvas.set_strokes(teacher, self._teacher_coord or (coord_w, coord_h))
        self._page_coord = (coord_w, coord_h)
        self._page_strokes = list(strokes) + list(erased)
        self._page_pixmap = pixmap if not pixmap.isNull() else None
        self._apply_page()
        self.canvas.set_base_visible(self._show_draft)
        self.canvas.set_editable_visible(self._show_draft)
        self.canvas.set_erased_visible(self._show_draft and self._show_erased)
        self.canvas.set_drawing_enabled(self._show_draft)
        self.erased_btn.setEnabled(bool(erased))

        self._update_task_buttons()
        self._update_details(position, task_num, image_name, image_path)
        self._update_badge()

    def _apply_page(self) -> None:
        """Показывает ту страницу холста, которую видел ученик.

        Обычно это сам холст. Если ученик рисовал при уменьшенном масштабе,
        штрихи выходят за его края — страница расширяется вниз/вправо, чтобы
        был виден весь рисунок, но её верхний левый угол остаётся на месте:
        картинка не смещается. Полная страница (с рисунком выше/левее холста)
        включается кнопкой «Весь черновик».
        """
        coord_w, coord_h = self._page_coord
        page = draft_page_rect(
            (coord_w, coord_h), self._page_strokes, self._show_full_page
        )
        image_rect = None
        pixmap = self._page_pixmap
        if pixmap is not None and not pixmap.isNull():
            image_rect = image_rect_in(coord_w, coord_h, pixmap.size(), self._compact)
        self._page_rect = page
        self._page_image_rect = image_rect
        self.canvas.set_page(page, image_rect)

    def _toggle_full_page(self) -> None:
        self._show_full_page = not self._show_full_page
        self._apply_page()
        if self._show_full_page:
            restyle_button(self.page_btn, "primary", "fa5s.compress-arrows-alt")
            self.page_btn.setToolTip(
                "Вернуть картинку на место (рисунок за краем поля будет скрыт)"
            )
        else:
            restyle_button(self.page_btn, "secondary", "fa5s.expand-arrows-alt")
            self.page_btn.setToolTip(
                "Показать весь черновик, включая рисунок за верхним или левым краем"
            )

    def _find_image(self, task_num: int, image_name: str) -> str:
        if image_name and os.path.isfile(image_name):
            return os.path.abspath(image_name)
        if not image_name:
            image_name = f"{task_num}_1.jpg"
        clean = os.path.basename(image_name)

        storage = TaskStorage(self.filepath)
        found = storage.resolve_abs(f"{task_num}/{clean}") or storage.resolve_abs(clean)
        if found:
            return found

        for _logical, full in storage.task_files(task_num):
            if full.lower().endswith((".jpg", ".jpeg", ".png")):
                return full
        return ""

    def _update_task_buttons(self) -> None:
        for i, btn in enumerate(self.task_buttons):
            position = i + 1
            task_num = self._number(position)
            t_data = self._task_data(position)
            draft = self._draft(position)
            has_draft = self._has_draft(draft)
            text = f"{task_num} •" if has_draft else str(task_num)
            btn.setText(text)

            if i == self._current:
                state = "current"
            elif t_data.get("is_solved"):
                state = "solved"
            elif t_data.get("answer"):
                state = "wrong"
            else:
                state = "empty"
            btn.setStyleSheet(_review_task_qss(state))

    def _update_details(
        self, position: int, task_num: int, image_name: str, image_path: str
    ) -> None:
        t_data = self._task_data(position)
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
        has_strokes = bool(draft and draft.get("strokes"))
        erased_strokes = bool(draft and draft.get("erased_strokes"))
        has_draft = has_strokes or erased_strokes

        if teacher:
            text, bg, fg = (
                "Заметки учителя",
                tint(Theme.PRIMARY, 0.12),
                Theme.PRIMARY,
            )
        elif has_draft:
            was_erased = bool(
                draft.get("was_erased_by_student") or draft.get("was_erased")
            )
            if erased_strokes and has_strokes:
                text, bg, fg = (
                    "Черновик + стёртое",
                    tint(Theme.WARNING, 0.16),
                    Theme.WARNING,
                )
            elif erased_strokes or was_erased:
                text, bg, fg = (
                    "Стёрт учеником",
                    tint(Theme.WARNING, 0.16),
                    Theme.WARNING,
                )
            else:
                text, bg, fg = (
                    "Черновик ученика",
                    tint(Theme.SUCCESS, 0.14),
                    Theme.SUCCESS_DARK,
                )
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
        self.canvas.set_erased_visible(self._show_draft and self._show_erased)
        self.canvas.set_drawing_enabled(self._show_draft)
        if self._show_draft:
            self.show_btn.setText("Скрыть")
            restyle_button(self.show_btn, "success", "fa5s.eye")
        else:
            self.show_btn.setText("Показать")
            restyle_button(self.show_btn, "primary", "fa5s.eye-slash")

    def _toggle_erased(self) -> None:
        self._show_erased = not self._show_erased
        self.canvas.set_erased_visible(self._show_draft and self._show_erased)
        restyle_button(
            self.erased_btn,
            "primary" if self._show_erased else "secondary",
            "fa5s.ghost",
        )

    def _toggle_zoom(self) -> None:
        self._compact = not self._compact
        self.canvas.set_compact(self._compact)
        self._apply_page()
        if self._compact:
            restyle_button(self.zoom_btn, "primary", "fa5s.search-plus")
            self.zoom_btn.setToolTip("Увеличить изображение")
        else:
            restyle_button(self.zoom_btn, "secondary", "fa5s.search-minus")
            self.zoom_btn.setToolTip("Уменьшить изображение")

    def _open_solve_together(self) -> None:
        """Клик по картинке: черновик ученика и чистое поле рядом."""
        if self._current is None:
            return
        position = self._current + 1
        task_num = self._current_task_num or self._number(position)
        draft = self._draft(position) or {}
        strokes = list(draft.get("strokes") or [])
        erased = list(draft.get("erased_strokes") or [])
        if not strokes and erased:
            strokes, erased = erased, []
        coord_w, coord_h = self._page_coord

        fio = self.test_info.get("student_name", "")
        klass = self.test_info.get("klass", "")
        subtitle = " · ".join(
            part
            for part in (f"Задание №{task_num}", fio, klass)
            if part
        )

        self._close_solve_window()
        try:
            from app.ui_qt.testing.solve_together import SolveTogetherWindow

            self._solve_win = SolveTogetherWindow(
                self,
                image_path=self._current_image_path,
                task_num=task_num,
                subtitle=subtitle,
                strokes=strokes,
                erased=erased,
                coord_size=(coord_w, coord_h),
                page_rect=self._page_rect,
                image_rect=self._page_image_rect,
                compact=self._compact,
            )
            self._solve_win.show()
            self._solve_win.raise_()
            self._solve_win.activateWindow()
        except Exception:
            self._solve_win = None

    def _close_solve_window(self) -> None:
        window = self._solve_win
        self._solve_win = None
        if window is None:
            return
        try:
            window.close()
        except RuntimeError:
            pass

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
    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_teacher_strokes()
        self._close_solve_window()
        if callable(self.on_close):
            try:
                self.on_close()
            except Exception:
                pass
        event.accept()
