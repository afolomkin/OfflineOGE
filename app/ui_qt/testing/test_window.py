"""Qt-окно прохождения теста и страница результата."""

from __future__ import annotations

import os
from functools import partial

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.ui_qt.theme import Theme
from app.ui_qt.testing.canvas import TaskCanvas
from app.ui_qt.testing.common import (
    ScaledImageLabel,
    apply_card as _apply_card,
    ask_yes_no as _ask_yes_no,
    TitleBar,
    btn_style as _btn_style,
    pil_to_pixmap as _pil_to_pixmap,
    set_icon as _set_icon,
    shadow as _shadow,
)
from app.ui_qt.testing.draft_review import DraftReviewWindow
from app.ui_qt.testing.session import TestResult, TestSession


# --------------------------------------------------------------------- helpers
class TheoryDialog(QDialog):
    def __init__(self, image_path: str, task_num: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Теория к заданию №{task_num}")
        self.setWindowFlag(Qt.Window, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.resize(1000, 800)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(ScaledImageLabel(QPixmap(image_path), self))


# --------------------------------------------------------------------- result
class ResultChart(QWidget):
    """Столбики по заданиям, как в легаси-окне (клик открывает черновик)."""

    bar_clicked = Signal(int)

    def __init__(self, scores: list[int], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scores = list(scores)
        self._hover = -1
        self.setMinimumHeight(230)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def _metrics(self):
        count = max(1, len(self._scores))
        width = max(1, self.width())
        height = max(1, self.height())
        bar_w = max(18, int(width * 0.055))
        gap = max(8, int((width - count * bar_w) / (count + 1)))
        max_h = int(height * 0.62)
        base_y = height - 58
        return count, bar_w, gap, max_h, base_y

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(Theme.BG_PANEL))

        count, bar_w, gap, max_h, base_y = self._metrics()
        green_light, green_dark = QColor("#DFF6DD"), QColor("#0E6E0E")
        red_light, red_dark = QColor("#FFCCCC"), QColor("#E11D48")

        for i in range(count):
            solved = i < len(self._scores) and self._scores[i] == 1
            x0 = gap + i * (bar_w + gap)
            bar_h = max_h if solved else int(max_h * 0.75)
            y0 = base_y - bar_h

            grad = QLinearGradient(x0, y0, x0, base_y)
            if solved:
                grad.setColorAt(0.0, green_dark)
                grad.setColorAt(1.0, green_light)
            else:
                grad.setColorAt(0.0, red_dark)
                grad.setColorAt(1.0, red_light)
            p.setPen(Qt.NoPen)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(x0, y0, bar_w, bar_h), 4, 4)

            if self._hover == i:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(Theme.PRIMARY), 2))
                p.drawRoundedRect(QRectF(x0 - 2, y0 - 2, bar_w + 4, bar_h + 4), 5, 5)

            p.setPen(green_dark if solved else red_dark)
            font = p.font()
            font.setPointSize(15)
            font.setBold(True)
            p.setFont(font)
            p.drawText(
                QRectF(x0 - 10, y0 - 30, bar_w + 20, 24),
                Qt.AlignHCenter | Qt.AlignVCenter,
                "✓" if solved else "✗",
            )

            p.setPen(QColor(Theme.TEXT_PRIMARY))
            font.setPointSize(10)
            font.setBold(False)
            p.setFont(font)
            p.drawText(
                QRectF(x0 - 10, base_y + 4, bar_w + 20, 20),
                Qt.AlignHCenter | Qt.AlignVCenter,
                str(i + 1),
            )

        p.setPen(QColor(Theme.TEXT_SECONDARY))
        font = p.font()
        font.setPointSize(10)
        p.setFont(font)
        p.drawText(
            QRectF(0, base_y + 26, self.width(), 24),
            Qt.AlignHCenter | Qt.AlignVCenter,
            "Нажмите на столбик, чтобы посмотреть решение и черновик",
        )
        p.end()

    def _bar_at(self, x: float) -> int:
        count, bar_w, gap, _max_h, _base_y = self._metrics()
        for i in range(count):
            x0 = gap + i * (bar_w + gap)
            if x0 <= x <= x0 + bar_w:
                return i
        return -1

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        index = self._bar_at(event.position().x())
        if index != self._hover:
            self._hover = index
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover != -1:
            self._hover = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            index = self._bar_at(event.position().x())
            if index >= 0:
                self.bar_clicked.emit(index)


class ResultPage(QWidget):
    back_requested = Signal()
    review_requested = Signal(int)

    def __init__(self, result: TestResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.result = result
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        self._build()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 18)
        outer.setSpacing(12)

        header = QFrame()
        _apply_card(header, 14)
        _shadow(header)
        hl = QVBoxLayout(header)
        hl.setContentsMargins(20, 14, 20, 14)
        hl.setSpacing(2)

        color = Theme.SUCCESS if self.result.grade >= 4 else Theme.DANGER
        grade = QLabel(f"Оценка: {self.result.grade}")
        grade.setAlignment(Qt.AlignCenter)
        grade.setStyleSheet(
            f"font-size: 40px; font-weight: bold; color: {color}; background: transparent;"
        )
        hl.addWidget(grade)

        score = QLabel(
            f"Правильных ответов: {self.result.total_score} из {self.result.total_tasks}"
        )
        score.setAlignment(Qt.AlignCenter)
        score.setStyleSheet(
            f"font-size: 15px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        hl.addWidget(score)

        time_label = QLabel(f"Время: {self.result.time_str}")
        time_label.setAlignment(Qt.AlignCenter)
        time_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        hl.addWidget(time_label)
        outer.addWidget(header)

        chart_card = QFrame()
        _apply_card(chart_card, 14)
        _shadow(chart_card)
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(12, 8, 12, 4)
        self.chart = ResultChart(self.result.scores, chart_card)
        self.chart.bar_clicked.connect(self.review_requested.emit)
        cl.addWidget(self.chart)
        outer.addWidget(chart_card, 3)

        if self.result.compliment:
            compliment = QLabel(self.result.compliment)
            compliment.setWordWrap(True)
            compliment.setAlignment(Qt.AlignCenter)
            compliment.setStyleSheet(
                f"font-size: 16px; color: {Theme.TEXT_PRIMARY};"
                f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};"
                "border-radius: 12px; padding: 12px 20px;"
            )
            outer.addWidget(compliment)

        rec_card = QFrame()
        _apply_card(rec_card, 14)
        _shadow(rec_card)
        rl = QVBoxLayout(rec_card)
        rl.setContentsMargins(16, 10, 16, 10)
        rl.setSpacing(6)

        rec_title = QLabel("Рекомендации")
        rec_title.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        rl.addWidget(rec_title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 4, 0)
        il.setSpacing(5)

        if self.result.recommendations:
            for text in self.result.recommendations:
                item = QLabel(f"•  {text}")
                item.setWordWrap(True)
                item.setStyleSheet(
                    f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
                    f"background-color: {Theme.BG_CARD}; border-radius: 7px;"
                    "padding: 6px 10px;"
                )
                il.addWidget(item)
        else:
            empty = QLabel("Дополнительных рекомендаций нет.")
            empty.setStyleSheet(
                f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            il.addWidget(empty)
        il.addStretch()
        scroll.setWidget(inner)
        rl.addWidget(scroll, 1)
        outer.addWidget(rec_card, 4)

        back = QPushButton("Вернуться в меню")
        back.setCursor(Qt.PointingHandCursor)
        back.setFixedHeight(48)
        back.setStyleSheet(
            _btn_style(Theme.TEXT_PRIMARY, "#1E293B", "white")
            + "QPushButton { font-size: 15px; }"
        )
        back.clicked.connect(self.back_requested.emit)
        outer.addWidget(back)


# --------------------------------------------------------------------- test
class TestWindow(QMainWindow):
    """Полноэкранное окно теста: задания, ответы, теория, черновики, результат."""

    closed = Signal()
    speech_done = Signal(int, str)
    speech_error = Signal(int)

    def __init__(self, pending: dict | None = None) -> None:
        super().__init__()
        self.session = TestSession(pending)
        self._current_index: int | None = None
        self._drawing = False
        self._compact: set[int] = set()
        self._finished = False
        self._closing = False
        self._closed_emitted = False
        self._result: TestResult | None = None
        self._review_win: DraftReviewWindow | None = None
        self._chat_win = None

        self.speech_done.connect(self._apply_speech)
        self.speech_error.connect(self._speech_failed)

        title = _state.oge_title or "Тестирование"
        self.setWindowTitle(f"{title} | Вариант №{self.session.variant}")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setMinimumSize(1000, 650)
        self.resize(1400, 900)

        self._build_ui()
        self._start_timer()

        QTimer.singleShot(0, self._initial_task)
        QTimer.singleShot(0, self._position_plant)

    def _initial_task(self) -> None:
        if self._current_index is None:
            self._switch_task(0)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_title_bar())

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        self.test_page = self._build_test_page()
        self.stack.addWidget(self.test_page)
        root.addWidget(self.stack, 1)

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

        self.timer_label = QLabel("00:00")
        self.timer_label.setFixedHeight(36)
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setStyleSheet(self._timer_qss(Theme.TEXT_PRIMARY))
        self.timer_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.timer_label)
        layout.addStretch()

        for text, callback, tooltip in (
            ("—", self.showMinimized, "Свернуть"),
            ("□", self._toggle_max, "Развернуть"),
            ("✕", self._request_close, "Закрыть"),
        ):
            btn = QPushButton(text)
            btn.setFixedSize(38, 32)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tooltip)
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {Theme.TEXT_SECONDARY};"
                "border: none; border-radius: 7px; font-size: 15px; font-weight: bold; }\n"
                f"QPushButton:hover {{ background-color: {Theme.BG_CARD}; }}"
            )
            btn.clicked.connect(callback)
            layout.addWidget(btn)

        return bar

    def _timer_qss(self, color: str) -> str:
        return (
            f"background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};"
            "border-radius: 10px; padding: 4px 16px; font-size: 19px;"
            f"font-weight: bold; color: {color};"
        )

    def _build_test_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(10, 10, 0, 10)
        layout.setSpacing(10)

        left = QWidget()
        left.setStyleSheet("background: transparent;")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)

        header = QFrame()
        _apply_card(header, 10)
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
        hl.addStretch()

        if self.session.theory_available:
            self.theory_btn = self._header_button("Теория", Theme.PRIMARY, Theme.PRIMARY_HOVER)
            _set_icon(self.theory_btn, "fa5s.book-open")
            self.theory_btn.clicked.connect(self._open_theory)
            hl.addWidget(self.theory_btn)

        self.chat_btn = self._header_button("Почта", Theme.PRIMARY, Theme.PRIMARY_HOVER)
        _set_icon(self.chat_btn, "fa5s.envelope")
        self.chat_btn.clicked.connect(self._open_chat)
        hl.addWidget(self.chat_btn)

        self.clear_btn = self._header_button(
            "Очистить", Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
            f"1px solid {Theme.BORDER}",
        )
        _set_icon(self.clear_btn, "fa5s.eraser", Theme.TEXT_PRIMARY)
        self.clear_btn.clicked.connect(self._clear_drawings)
        hl.addWidget(self.clear_btn)

        self.draw_btn = self._header_button("Черновик", Theme.DANGER, "#BE123C")
        _set_icon(self.draw_btn, "fa5s.pen")
        self.draw_btn.clicked.connect(self._toggle_drawing)
        hl.addWidget(self.draw_btn)

        self.zoom_btn = self._header_button(
            "", Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
            f"1px solid {Theme.BORDER}",
        )
        self.zoom_btn.setFixedWidth(46)
        self.zoom_btn.setToolTip("Уменьшить изображение")
        _set_icon(self.zoom_btn, "fa5s.search-minus", Theme.TEXT_PRIMARY)
        self.zoom_btn.clicked.connect(self._toggle_compact)
        hl.addWidget(self.zoom_btn)

        ll.addWidget(header)

        self.canvas_card = QFrame()
        _apply_card(self.canvas_card, 10)
        canvas_layout = QVBoxLayout(self.canvas_card)
        canvas_layout.setContentsMargins(5, 5, 5, 5)
        self.canvas = TaskCanvas(self.canvas_card)
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        self.canvas_card.installEventFilter(self)
        canvas_layout.addWidget(self.canvas)
        ll.addWidget(self.canvas_card, 1)

        self.plant = QLabel(self.canvas_card)
        self.plant.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.plant.setStyleSheet("background: transparent;")
        self.plant.resize(80, 145)
        self.plant.hide()
        self._load_plant()

        layout.addWidget(left, 1)
        layout.addWidget(self._build_sidebar())
        return page

    def _header_button(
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
        btn.setStyleSheet(_btn_style(bg, hover, fg, border))
        return btn

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setFixedWidth(340)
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
        _apply_card(info, 9)
        il = QVBoxLayout(info)
        il.setContentsMargins(14, 9, 14, 9)
        il.setSpacing(1)

        name = QLabel(f"{self.session.lname} {self.session.fname}")
        name.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        il.addWidget(name)

        meta = QLabel(
            f"Класс: {self.session.klass}  |  Вариант: {self.session.variant}"
        )
        meta.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        il.addWidget(meta)
        layout.addWidget(info)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 2, 0)
        rows.setSpacing(4)

        self.entries: list[QLineEdit] = []
        self.task_buttons: list[QPushButton] = []
        self.mic_buttons: list[QPushButton | None] = []
        voice_enabled = self._voice_enabled()

        for i in range(self.session.total_tasks):
            row = QFrame()
            _apply_card(row, 8)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(5, 4, 5, 4)
            rl.setSpacing(6)

            btn = QPushButton(str(i + 1))
            btn.setFixedSize(40, 38)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=i: self._switch_task(i))
            rl.addWidget(btn)
            self.task_buttons.append(btn)

            entry = QLineEdit()
            entry.setPlaceholderText("Ответ")
            entry.setMinimumHeight(34)
            entry.setText(self.session.answers[i])
            entry.setStyleSheet(
                f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
                f"border: 1px solid {Theme.BORDER}; border-radius: 7px;"
                "padding: 5px 9px; font-size: 14px;"
                f"color: {Theme.TEXT_PRIMARY}; }}"
                f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
            )
            entry.textChanged.connect(partial(self._on_answer_changed, i))
            entry.returnPressed.connect(partial(self._focus_next, i))
            rl.addWidget(entry, 1)
            self.entries.append(entry)

            mic = None
            if voice_enabled:
                mic = QPushButton("")
                mic.setFixedSize(36, 34)
                mic.setCursor(Qt.PointingHandCursor)
                mic.setToolTip("Голосовой ввод")
                mic.setStyleSheet(
                    "QPushButton { background-color: #DBEAFE; border: none;"
                    "border-radius: 7px; padding: 0; }"
                    "QPushButton:hover { background-color: #BFDBFE; }"
                    "QPushButton:disabled { background-color: #E2E8F0; }"
                )
                _set_icon(mic, "fa5s.microphone", Theme.PRIMARY, 14)
                mic.clicked.connect(lambda checked=False, i=i: self._start_speech(i))
                rl.addWidget(mic)
            self.mic_buttons.append(mic)

            rows.addWidget(row)

        rows.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        later = QPushButton("Отложить")
        self.later_btn = later
        later.setCursor(Qt.PointingHandCursor)
        later.setFixedHeight(44)
        later.setStyleSheet(_btn_style(Theme.WARNING, "#EA580C", "white"))
        _set_icon(later, "fa5s.clock")
        later.clicked.connect(self._save_for_later)
        layout.addWidget(later)

        self.finish_btn = QPushButton("Сдать работу")
        self.finish_btn.setCursor(Qt.PointingHandCursor)
        self.finish_btn.setFixedHeight(54)
        self.finish_btn.setStyleSheet(
            _btn_style(Theme.SUCCESS, "#15803D", "white")
            + "QPushButton { font-size: 17px; }"
        )
        _set_icon(self.finish_btn, "fa5s.check-circle")
        self.finish_btn.clicked.connect(self._finish)
        layout.addWidget(self.finish_btn)

        self._update_task_buttons()
        self._update_badge()
        return sidebar

    def _voice_enabled(self) -> bool:
        try:
            from app.core import settings_repo

            return settings_repo.get_int_setting(_state.filepath, "voice_input", 0) == 1
        except Exception:
            return False

    # ------------------------------------------------------------------ plant
    def _load_plant(self) -> None:
        stage = int(getattr(_state, "plant_stage", 0) or 0)
        try:
            from app.ui.plant_images import generate

            image = generate(stage)
            pix = _pil_to_pixmap(image)
            if not pix.isNull():
                self.plant.setPixmap(
                    pix.scaled(80, 145, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                self.plant.show()
                self.plant.raise_()
        except Exception:
            self.plant.hide()

    def _position_plant(self) -> None:
        if self.plant.isVisible():
            self.plant.move(10, max(0, self.canvas_card.height() - self.plant.height() - 10))
            self.plant.raise_()

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.canvas_card and event.type() == QEvent.Resize:
            self._position_plant()
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------ tasks
    def _switch_task(self, index: int) -> None:
        if not (0 <= index < self.session.total_tasks):
            return
        if self._current_index is not None:
            self._persist_canvas()

        self.session.switch_to(index)
        self._current_index = index

        compact = index in self._compact
        image_path = self.session.images[index]
        pixmap = QPixmap(image_path) if os.path.exists(image_path) else QPixmap()
        self.canvas.set_placeholder(f"Не удалось открыть изображение задания №{index + 1}")
        self.canvas.set_pixmap(pixmap if not pixmap.isNull() else None, compact=compact)
        self.canvas.set_pen_color(Theme.DANGER)
        self.canvas.set_drawing_enabled(self._drawing)

        strokes = self.session.drawing_data.get(index, [])
        self.canvas.set_strokes(strokes, self.session.canvas_size)

        self.task_title.setText(f"Задание № {index + 1}")
        _set_icon(
            self.zoom_btn,
            "fa5s.search-plus" if compact else "fa5s.search-minus",
            "white" if compact else Theme.TEXT_PRIMARY,
        )
        self.zoom_btn.setToolTip(
            "Увеличить изображение" if compact else "Уменьшить изображение"
        )
        if compact:
            self.zoom_btn.setStyleSheet(
                _btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white")
            )
        else:
            self.zoom_btn.setStyleSheet(
                _btn_style(
                    Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
                    f"1px solid {Theme.BORDER}",
                )
            )
        self._update_task_buttons()

    def _persist_canvas(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        new = self.canvas.strokes()
        old = self.session.drawing_data.get(index, [])
        if len(new) > len(old):
            backup = self.session.backup_drafts.setdefault(index, [])
            backup.extend(new[len(old):])
        self.session.drawing_data[index] = new
        self.session.set_canvas_size(*self.canvas.coord_size)

    def _on_strokes_changed(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        new = self.canvas.strokes()
        old = self.session.drawing_data.get(index, [])
        if len(new) > len(old):
            backup = self.session.backup_drafts.setdefault(index, [])
            backup.extend(new[len(old):])
        self.session.drawing_data[index] = new
        self.session.set_canvas_size(*self.canvas.coord_size)

    def _update_task_buttons(self) -> None:
        for i, btn in enumerate(self.task_buttons):
            if i == self._current_index:
                style = _btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white")
            elif self.session.answer_is_filled(i):
                style = _btn_style("#DCFCE7", "#BBF7D0", "#15803D", "1px solid #86EFAC")
            else:
                style = _btn_style(
                    Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
                    f"1px solid {Theme.BORDER}",
                )
            btn.setStyleSheet(style + "QPushButton { padding: 0; }")

    def _on_answer_changed(self, index: int, text: str) -> None:
        self.session.set_answer(index, text)
        self._update_task_buttons()

    def _focus_next(self, index: int) -> None:
        if index + 1 < len(self.entries):
            self.entries[index + 1].setFocus()

    def _toggle_drawing(self) -> None:
        self._drawing = not self._drawing
        self.canvas.set_drawing_enabled(self._drawing)
        if self._drawing:
            self.draw_btn.setText("Рисование")
            self.draw_btn.setStyleSheet(
                _btn_style(Theme.SUCCESS, "#15803D", "white")
            )
        else:
            self.draw_btn.setText("Черновик")
            self.draw_btn.setStyleSheet(
                _btn_style(Theme.DANGER, "#BE123C", "white")
            )

    def _clear_drawings(self) -> None:
        if self._current_index is None:
            return
        current = self.canvas.strokes()
        if current:
            self.session.backup_drafts[self._current_index] = list(current)
        self.canvas.clear_strokes()
        self.session.drawing_data[self._current_index] = []

    def _toggle_compact(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        compact = index not in self._compact
        if compact:
            self._compact.add(index)
        else:
            self._compact.discard(index)
        self.canvas.set_compact(compact)
        _set_icon(
            self.zoom_btn,
            "fa5s.search-plus" if compact else "fa5s.search-minus",
            "white" if compact else Theme.TEXT_PRIMARY,
        )
        self.zoom_btn.setToolTip(
            "Увеличить изображение" if compact else "Уменьшить изображение"
        )
        if compact:
            self.zoom_btn.setStyleSheet(
                _btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER, "white")
            )
        else:
            self.zoom_btn.setStyleSheet(
                _btn_style(
                    Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY,
                    f"1px solid {Theme.BORDER}",
                )
            )

    # ------------------------------------------------------------------ timer
    def _start_timer(self) -> None:
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._tick()

    def _tick(self) -> None:
        elapsed = self.session.elapsed_total()
        self.timer_label.setText(self.session.elapsed_text())
        if elapsed >= 3000:
            color = Theme.DANGER
        elif elapsed >= 1800:
            color = Theme.WARNING
        else:
            color = Theme.TEXT_PRIMARY
        self.timer_label.setStyleSheet(self._timer_qss(color))

    # ------------------------------------------------------------------ theory
    def _open_theory(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        path = self.session.theory_path(index)
        if not path:
            QMessageBox.information(
                self,
                "Теория",
                f"Теоретический материал для задания №{index + 1} пока отсутствует.",
            )
            return
        self.session.count_theory_open(index)
        dialog = TheoryDialog(path, index + 1, self)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    # ------------------------------------------------------------------ chat
    def _open_chat(self) -> None:
        if not self.session.student_id:
            QMessageBox.showerror("Ошибка", "Не удалось определить ученика")
            return

        try:
            from app.ui_qt.testing.chat_window import StudentChatWindow

            student_info = [
                self.session.klass,
                self.session.lname,
                self.session.fname,
                self.session.och,
                self.session.variant,
                self.session.test_date,
            ]
            self._chat_win = StudentChatWindow(
                self.session.student_id,
                student_info,
                self.session.filepath,
                parent=self,
            )
            self._chat_win.closed.connect(self._update_badge)
            self._chat_win.show()
            self._chat_win.raise_()
            self._chat_win.activateWindow()
        except Exception as ex:
            print(f"[TestWindow] Ошибка открытия чата: {ex}")
            QMessageBox.warning(
                self,
                "Почта",
                "Не удалось открыть окно чата. Попробуйте позже.",
            )
            return
        QTimer.singleShot(700, self._update_badge)

    def _update_badge(self) -> None:
        try:
            from app.core.messaging import MessageManager

            manager = MessageManager(self.session.db_path)
            unread = manager.get_unread_count(self.session.student_id, for_student=True)
            self.chat_btn.setText(f"Почта ({unread})" if unread else "Почта")
        except Exception:
            pass

    # ------------------------------------------------------------------ speech
    def _start_speech(self, index: int) -> None:
        mic = self.mic_buttons[index] if index < len(self.mic_buttons) else None
        if mic is None:
            return
        mic.setEnabled(False)
        _set_icon(mic, "fa5s.spinner", Theme.PRIMARY, 14)

        def _done(text: str) -> None:
            self.speech_done.emit(index, text)

        def _error() -> None:
            self.speech_error.emit(index)

        try:
            from app.core.speech_input import start_recording

            start_recording(_done, _error)
        except Exception:
            self._speech_failed(index)

    def _apply_speech(self, index: int, text: str) -> None:
        if 0 <= index < len(self.entries):
            self.entries[index].setText(text)
        mic = self.mic_buttons[index] if index < len(self.mic_buttons) else None
        if mic is not None:
            mic.setEnabled(True)
            _set_icon(mic, "fa5s.microphone", Theme.PRIMARY, 14)

    def _speech_failed(self, index: int) -> None:
        mic = self.mic_buttons[index] if index < len(self.mic_buttons) else None
        if mic is not None:
            mic.setEnabled(True)
            _set_icon(mic, "fa5s.microphone", Theme.PRIMARY, 14)

    # ------------------------------------------------------------------ finish
    def _save_for_later(self) -> None:
        self._persist_canvas()
        try:
            self.session.save_for_later()
        except Exception as ex:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить тест:\n{ex}")
            return
        QMessageBox.information(
            self,
            "Тест отложен",
            "Ответы сохранены. Продолжить тест можно на экране «Тестирование».",
        )
        self._closing = True
        self.close()

    def _finish(self) -> None:
        if self._finished:
            return
        if not _ask_yes_no(
            self,
            "Завершение теста",
            "Сдать работу? После сдачи изменить ответы будет нельзя.",
            yes_text="Сдать",
            no_text="Вернуться",
        ):
            return

        self._persist_canvas()
        self._set_busy(True)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = self.session.finish()
        except Exception as ex:
            QApplication.restoreOverrideCursor()
            self._set_busy(False)
            QMessageBox.critical(
                self,
                "Не удалось сохранить результат",
                f"{ex}\n\nОтветы не потеряны: тест можно сдать ещё раз.",
            )
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

        self._result = result
        self._finished = True
        self._timer.stop()
        self.timer_label.setText(result.time_str)
        self.timer_label.setStyleSheet(self._timer_qss(Theme.TEXT_PRIMARY))

        page = ResultPage(result, self)
        page.back_requested.connect(self._back_to_menu)
        page.review_requested.connect(self._open_review)
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)

    def _set_busy(self, busy: bool) -> None:
        self.finish_btn.setEnabled(not busy)
        self.later_btn.setEnabled(not busy)
        for entry in self.entries:
            entry.setEnabled(not busy)
        for btn in self.task_buttons:
            btn.setEnabled(not busy)
        for name in ("draw_btn", "clear_btn", "zoom_btn", "chat_btn", "theory_btn"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setEnabled(not busy)
        if busy:
            self.finish_btn.setText("Сохранение…")
        else:
            self.finish_btn.setText("Сдать работу")

    def _back_to_menu(self) -> None:
        self._closing = True
        self.close()

    def _open_review(self, task_index: int) -> None:
        if self._result is None:
            return
        if self._review_win is not None:
            try:
                self._review_win.close()
            except Exception:
                pass
        self._review_win = DraftReviewWindow(
            test_info=self._result.draft_review_payload(),
            initial_task_idx=task_index,
            parent=self,
        )
        self._review_win.showMaximized()
        self._review_win.raise_()
        self._review_win.activateWindow()

    # ------------------------------------------------------------------ window
    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _request_close(self) -> None:
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._finished and not self._closing:
            if not _ask_yes_no(
                self,
                "Выход",
                "Завершить тестирование без сохранения?",
                yes_text="Выйти",
                no_text="Продолжить",
            ):
                event.ignore()
                return

        self._timer.stop()
        self._persist_canvas()
        if self._review_win is not None:
            try:
                self._review_win.close()
            except Exception:
                pass
            self._review_win = None
        if self._chat_win is not None:
            try:
                self._chat_win.close()
            except Exception:
                pass
            self._chat_win = None
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit()
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_plant()
