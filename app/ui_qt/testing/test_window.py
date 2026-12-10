"""Qt-окно прохождения теста и страница результата."""

from __future__ import annotations

import threading
import time
from functools import partial

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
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
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import anti_cheat
from app.core import pending_sessions
from app.core.error_log import log_ui_error
from app.ui_qt.design.widgets import (
    Card,
    apply_card,
    make_button,
    page_background,
    remove_window_close_button,
    restyle_button,
    show_message,
    summary_chip,
    tint,
)
from app.ui_qt.theme import Theme
from app.ui_qt import new_year as ui_new_year
from app.ui_qt.new_year_result import ConfettiOverlay, FestiveFigure
from app.ui_qt.bridge import app_bridge
from app.ui_qt.common import fit_message_buttons as _fit_message_buttons
from app.ui_qt.testing.canvas import PEN_COLORS, TaskCanvas
from app.ui_qt.testing.common import (
    ScaledImageLabel,
    ask_yes_no as _ask_yes_no,
)
from app.ui_qt.testing.draft_review import DraftReviewWindow
from app.ui_qt.testing.image_cache import TaskImageCache
from app.ui_qt.testing.session import TestResult, TestSession
from app.core.offline_exchange import (
    export_result_to_file,
    export_test_to_file,
    PACKAGE_EXTENSION,
)


# --------------------------------------------------------------------- helpers
def _task_button_qss(state: str) -> str:
    if state == "current":
        bg, hover, fg = Theme.PRIMARY, Theme.PRIMARY_HOVER, "#FFFFFF"
        border = Theme.PRIMARY
    elif state == "filled":
        bg, hover, fg = (
            tint(Theme.SUCCESS, 0.14),
            tint(Theme.SUCCESS, 0.22),
            Theme.SUCCESS_DARK,
        )
        border = tint(Theme.SUCCESS, 0.45)
    else:
        bg, hover, fg = Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_PRIMARY
        border = Theme.BORDER
    return (
        f"QPushButton {{ background-color: {bg}; color: {fg};"
        f"border: 1px solid {border}; border-radius: {Theme.RADIUS_SM}px;"
        "font-weight: 600; padding: 0; }"
        f"QPushButton:hover {{ background-color: {hover}; }}"
    )


class TheoryDialog(QDialog):
    def __init__(self, image_path: str, task_num: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Теория к заданию №{task_num}")
        self.setWindowFlag(Qt.Window, True)
        remove_window_close_button(self)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setMinimumSize(360, 280)
        self.resize(1000, 800)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        page_background(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel(f"Теория к заданию №{task_num}")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        layout.addWidget(title)

        card = Card(margins=(8, 8, 8, 8), spacing=0)
        card.body.addWidget(ScaledImageLabel(QPixmap(image_path)))
        layout.addWidget(card, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.addStretch()
        close_btn = make_button("Закрыть", "secondary", "fa5s.times")
        close_btn.clicked.connect(self.close)
        footer.addWidget(close_btn)
        layout.addLayout(footer)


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
        max_h = int(height * 0.68)
        base_y = height - 34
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
        page_background(self)
        self._build()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        practice = bool(getattr(self.result, "practice", False))
        no_save = bool(getattr(self.result, "no_save", False))
        if practice or no_save:
            color = Theme.PRIMARY
            grade_text = f"{self.result.total_score}/{self.result.total_tasks}"
        else:
            color = Theme.SUCCESS if self.result.grade >= 4 else Theme.DANGER
            grade_text = str(self.result.grade)
        header = Card(margins=(20, 16, 20, 16), spacing=14)
        hl = QHBoxLayout()
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(16)

        grade = QLabel(grade_text)
        grade.setFixedSize(72, 72)
        grade.setAlignment(Qt.AlignCenter)
        grade.setStyleSheet(
            f"background-color: {tint(color, 0.12)}; color: {color};"
            f"border: 1px solid {tint(color, 0.35)}; border-radius: {Theme.RADIUS_LG}px;"
            f"font-size: {22 if (practice or no_save) else 34}px; font-weight: bold;"
        )
        hl.addWidget(grade)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        if no_save:
            title_text = (
                getattr(self.result, "result_title", "") or "Тест завершён"
            )
        elif practice:
            title_text = "Тренировка завершена"
        else:
            title_text = "Тест завершён"
        title = QLabel(title_text)
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        text.addWidget(title)
        if no_save:
            who = f"Класс {self.result.klass} · результат не сохраняется"
        else:
            who = " · ".join(
                part for part in (self.result.student_fio, self.result.klass) if part
            )
            if practice:
                who = " · ".join(
                    part for part in (who, "в журнал не записывается") if part
                )
        subtitle = QLabel(who or f"Вариант №{self.result.variant}")
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(subtitle)
        if getattr(self.result, "queued", False):
            # База была занята: результат уже сохранён, но в журнал попадёт
            # из очереди. Без подсказки это выглядит как «результата нет».
            if getattr(self.result, "queued_local", False):
                queue_text = (
                    "Результат сохранён локально и дойдёт до журнала позже — "
                    "как только освободится база."
                )
            else:
                queue_text = (
                    "Результат сохранён и попадёт в журнал автоматически "
                    "в течение нескольких секунд."
                )
            queued_hint = QLabel(queue_text)
            queued_hint.setWordWrap(True)
            queued_hint.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_SMALL}px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            text.addWidget(queued_hint)
        hl.addLayout(text)

        hl.addStretch()

        score_chip, _ = summary_chip(
            "Правильных",
            f"{self.result.total_score} из {self.result.total_tasks}",
            color,
        )
        time_chip, _ = summary_chip("Время", self.result.time_str)
        hl.addWidget(score_chip)
        hl.addWidget(time_chip)

        back = make_button("Вернуться в меню", "primary", "fa5s.home")
        back.clicked.connect(self.back_requested.emit)
        hl.addWidget(back)

        if not practice and not no_save:
            export_btn = make_button(
                "Экспорт результата", "secondary", icon="fa5s.file-export", height=28
            )
            export_btn.clicked.connect(self._export_result)
            hl.addWidget(export_btn)

        self._confetti: ConfettiOverlay | None = None
        self._add_new_year_decor(
            hl, header, practice=practice, no_save=no_save
        )

        header.body.addLayout(hl)
        outer.addWidget(header)

        if not practice and not no_save:
            outer.addWidget(self._build_anti_cheat_card())

        chart_card = Card(margins=(16, 12, 16, 10), spacing=8)
        chart_head = QHBoxLayout()
        chart_head.setContentsMargins(0, 0, 0, 0)
        chart_head.setSpacing(8)
        chart_title = QLabel("Результаты по заданиям")
        chart_title.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        chart_head.addWidget(chart_title)
        chart_head.addStretch()
        chart_hint = QLabel("Клик по столбику — решение и черновик")
        chart_hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
            "background: transparent;"
        )
        chart_head.addWidget(chart_hint)
        chart_card.body.addLayout(chart_head)

        self.chart = ResultChart(self.result.scores, chart_card)
        self.chart.bar_clicked.connect(self.review_requested.emit)
        chart_card.body.addWidget(self.chart, 1)
        outer.addWidget(chart_card, 3)

        if self.result.compliment:
            compliment_card = Card(margins=(16, 12, 16, 12), spacing=0)
            compliment = QLabel(self.result.compliment)
            compliment.setWordWrap(True)
            compliment.setAlignment(Qt.AlignCenter)
            compliment.setStyleSheet(
                f"font-size: 15px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
            )
            compliment_card.body.addWidget(compliment)
            outer.addWidget(compliment_card)

        rec_card = Card(margins=(16, 12, 16, 12), spacing=8)
        rec_head = QHBoxLayout()
        rec_head.setContentsMargins(0, 0, 0, 0)
        rec_head.setSpacing(8)
        rec_icon = QLabel()
        rec_icon.setFixedSize(22, 22)
        rec_icon.setAlignment(Qt.AlignCenter)
        rec_icon.setStyleSheet(
            f"background-color: {tint(Theme.WARNING)};"
            f"border-radius: {Theme.RADIUS_SM // 2}px;"
        )
        try:
            import qtawesome as qta

            rec_icon.setPixmap(
                qta.icon("fa5s.lightbulb", color=Theme.WARNING).pixmap(12, 12)
            )
        except Exception:
            pass
        rec_head.addWidget(rec_icon)
        rec_title = QLabel("Рекомендации")
        rec_title.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        rec_head.addWidget(rec_title)
        rec_head.addStretch()
        rec_card.body.addLayout(rec_head)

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
        rec_card.body.addWidget(scroll, 1)
        outer.addWidget(rec_card, 2)

    def _add_new_year_decor(
        self, hl, header, *, practice: bool, no_save: bool
    ) -> None:
        """Фигурка в шапке и конфетти на «5» — если включено в «Оформлении»."""
        if practice or no_save:
            return
        if not ui_new_year.load_result(getattr(_state, "filepath", "")):
            return
        try:
            grade = int(getattr(self.result, "grade", 0) or 0)
        except (TypeError, ValueError):
            return
        if grade >= 5:
            figure = FestiveFigure("santa_5", header)
        elif grade == 4:
            figure = FestiveFigure("santa_4", header)
        elif grade == 3:
            figure = FestiveFigure("snowman_3", header)
        elif grade and grade <= 2:
            figure = FestiveFigure("snowman_2", header)
        else:
            return
        # Перед оценками и кнопками: фигурка стоит справа от ФИО.
        hl.insertWidget(3, figure)

        if grade >= 5:
            self._confetti = ConfettiOverlay(self)
            self._confetti.setGeometry(self.rect())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        confetti = getattr(self, "_confetti", None)
        if confetti is None:
            return
        confetti.setGeometry(self.rect())
        if not getattr(self, "_confetti_fired", False):
            self._confetti_fired = True
            # Небольшая пауза: страница успевает появиться целиком.
            QTimer.singleShot(220, confetti.start)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        confetti = getattr(self, "_confetti", None)
        if confetti is not None:
            confetti.setGeometry(self.rect())

    def _build_anti_cheat_card(self) -> QWidget:
        """Короткая карточка: что в работе стоит проверить учителю."""
        report = getattr(self.result, "anti_cheat", {}) or {}
        lines = anti_cheat.describe(report)
        color = Theme.WARNING if lines else Theme.SUCCESS

        card = Card(margins=(16, 10, 16, 10), spacing=6)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)

        icon = QLabel()
        icon.setFixedSize(20, 20)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(
            f"background-color: {tint(color, 0.16)}; border-radius: 10px;"
        )
        try:
            import qtawesome as qta

            icon.setPixmap(
                qta.icon(
                    "fa5s.exclamation-triangle" if lines else "fa5s.shield-alt",
                    color=color,
                ).pixmap(11, 11)
            )
        except Exception:
            pass
        head.addWidget(icon)

        title = QLabel("Самостоятельность")
        title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        head.addWidget(title)
        head.addStretch()

        badge = QLabel(
            f"Проверить: {len(lines)}" if lines else "Без замечаний"
        )
        badge.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            f"color: {color}; background: transparent;"
        )
        head.addWidget(badge)
        card.body.addLayout(head)

        if lines:
            for line in lines:
                item = QLabel(f"•  {line}")
                item.setWordWrap(True)
                item.setStyleSheet(
                    f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
                    "background: transparent;"
                )
                card.body.addWidget(item)
        else:
            hint = QLabel("Признаков, требующих проверки, не найдено.")
            hint.setStyleSheet(
                f"font-size: 12px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            card.body.addWidget(hint)
        return card

    def _export_result(self) -> None:
        """Экспортирует результат теста в .oge-файл для передачи учителю."""
        from PySide6.QtWidgets import QFileDialog

        r = self.result
        result_data = {
            "student_klass": r.klass,
            "student_lname": r.student_fio.split(" ")[0] if r.student_fio else "",
            "student_fname": r.student_fio.split(" ")[1] if len(r.student_fio.split(" ")) > 1 else "",
            "student_och": r.student_fio.split(" ")[2] if len(r.student_fio.split(" ")) > 2 else "",
            "variant": r.variant,
            "test_date": r.test_date,
            "grade": r.grade,
            "total_score": r.total_score,
            "total_tasks": r.total_tasks,
            "time_str": r.time_str,
            "duration_seconds": r.duration_seconds,
            "scores": r.scores,
            "answers": [t.get("answer", "") for t in r.tasks_payload.values()],
            "tasks_payload": r.tasks_payload,
            "drafts": r.drafts,
            "drawing_data": getattr(r, "drawing_data", {}),
            "per_task_seconds": getattr(r, "per_task_seconds", []),
            "theory_used": {int(k): int(v) for k, v in r.theory_used.items()},
            "theory_total": getattr(r, "theory_total", 0),
            "anti_cheat": getattr(r, "anti_cheat", {}) or {},
        }

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить результат для учителя",
            f"результат_{r.variant}.oge",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        if not path.endswith(PACKAGE_EXTENSION):
            path += PACKAGE_EXTENSION
        try:
            export_result_to_file(result_data, path)
            show_message(
                self,
                QMessageBox.Information,
                "Готово",
                f"Результат сохранён в файл:\n{path}",
            )
        except Exception as ex:  # noqa: BLE001
            show_message(self, QMessageBox.Critical, "Ошибка экспорта", str(ex))


# --------------------------------------------------------------------- test
class TestWindow(QMainWindow):
    """Полноэкранное окно теста: задания, ответы, теория, черновики, результат."""

    closed = Signal()

    #: Период фонового автосохранения и пауза после последней правки.
    #: Автосохранение пишет на локальный диск, поэтому частые записи дешевы,
    #: но и они не должны идти чаще минимального интервала.
    AUTOSAVE_INTERVAL_MS = 45_000
    AUTOSAVE_DEBOUNCE_MS = 6_000
    #: Минимальный интервал между записями автосохранения, секунды.
    AUTOSAVE_MIN_INTERVAL_S = 15.0

    def __init__(self, pending: dict | None = None) -> None:
        super().__init__()
        self.session = TestSession(pending)
        self._current_index: int | None = None
        self._image_cache = TaskImageCache(self)
        self._image_cache.decoded.connect(self._on_image_decoded)
        self._image_generation = 0
        self._image_request: tuple[int, int, int, str] | None = None
        self._image_displayed = False
        self._task_button_styles = {
            state: _task_button_qss(state)
            for state in ("current", "filled", "empty")
        }
        self._task_button_states: list[str | None] = [None] * self.session.total_tasks
        self._drawing = False
        self._tool = "pen"
        self._pen_index = 0
        self._pen_width = 4.0
        self._compact: set[int] = set()
        self._finished = False
        self._closing = False
        self._closed_emitted = False
        self._result: TestResult | None = None
        self._review_win: DraftReviewWindow | None = None
        self._chat_win = None
        # Счётчики уходов из окна продолжают восстановленные значения:
        # иначе после «Продолжить» они обнулялись и затирали старые при сдаче.
        self._focus_lost_count = int(
            getattr(self.session, "focus_lost_count", 0) or 0
        )
        self._focus_away_seconds = float(
            getattr(self.session, "focus_away_seconds", 0.0) or 0.0
        )
        self._focus_away_since: float | None = None
        #: Задание, в котором ученик покинул окно (индекс с нуля).
        self._focus_task_index: int | None = None
        #: Уходы по заданиям: ``{номер: {"count": "seconds"}}``.
        self._focus_by_task: dict[int, dict] = {}
        for task, slot in (getattr(self.session, "focus_by_task", {}) or {}).items():
            try:
                number = int(task)
            except (TypeError, ValueError):
                continue
            if number <= 0 or not isinstance(slot, dict):
                continue
            self._focus_by_task[number] = {
                "count": int(slot.get("count", 0) or 0),
                "seconds": float(slot.get("seconds", 0.0) or 0.0),
            }
        self._suppress_focus = False
        self._app = QApplication.instance()
        #: Есть несохранённые изменения ответов или рисунков.
        self._dirty = False
        #: ``time.monotonic()`` последней записи автосохранения.
        self._last_autosave_at = 0.0
        #: Отложенный повтор автосохранения, если запись шла слишком часто.
        self._autosave_pending = False
        #: Последнее сообщение о сбое сохранения: не показываем его повторно,
        #: пока проблема не исчезнет.
        self._save_problem = ""

        title = _state.oge_title or "Тестирование"
        if self.session.practice:
            title = f"Тренировка · {title}"
        if self.session.no_save:
            self.setWindowTitle(
                f"{self.session.mode_title or 'Тест'} · {self.session.klass}"
            )
        else:
            self.setWindowTitle(f"{title} | Вариант №{self.session.variant}")
        remove_window_close_button(self)
        self.setMinimumSize(1000, 650)
        self.resize(1400, 900)

        self._build_ui()
        QShortcut(QKeySequence("Ctrl+Z"), self, self._undo_drawing)
        QShortcut(QKeySequence("Ctrl+Y"), self, self._redo_drawing)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self._redo_drawing)
        try:
            app_bridge.effects_changed.connect(self._reload_newyear)
        except Exception:  # noqa: BLE001 — украшение не важнее запуска
            pass
        if self.session.practice:
            # «Отложить» пишет черновик по ключу ученика и могло бы затереть
            # недоделанный полный тест — в тренировке эта кнопка не нужна.
            later_btn = getattr(self, "later_btn", None)
            if later_btn is not None:
                later_btn.hide()
        if self.session.no_save:
            # Разбор ничего не сохраняет: ни черновиков, ни пакета варианта.
            for name in ("later_btn", "export_variant_btn"):
                button = getattr(self, name, None)
                if button is not None:
                    button.hide()
        self._start_timer()
        self._start_autosave()

        self._focus_banner_timer = QTimer(self)
        self._focus_banner_timer.setSingleShot(True)
        self._focus_banner_timer.setInterval(7000)
        self._focus_banner_timer.timeout.connect(self.focus_banner.hide)
        if self._app is not None:
            self._app.applicationStateChanged.connect(self._on_app_state_changed)

        QTimer.singleShot(0, self._initial_task)
        QTimer.singleShot(0, self._position_plant)

    def embed_into(self, container: QStackedWidget) -> None:
        """Показывает тест внутри главного окна, не создавая новое окно."""
        self.setMinimumSize(0, 0)
        self.setWindowFlags(Qt.Widget)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        container.addWidget(self)
        container.setCurrentWidget(self)
        self.show()
        # После добавления в QStackedWidget раскладка иногда остаётся от
        # исходного размера окна. Принудительно растягиваем тест на контейнер,
        # чтобы не приходилось «сворачивать/разворачивать» окно.
        self._fit_embedded(container)
        QTimer.singleShot(0, lambda: self._fit_embedded(container))
        self._update_toolbar_compact()
        QTimer.singleShot(0, self._position_plant)

    def _fit_embedded(self, container: QStackedWidget) -> None:
        if self.parentWidget() is not container:
            return
        try:
            self.resize(container.size())
            container.updateGeometry()
            self.updateGeometry()
        except Exception:
            pass

    def _initial_task(self) -> None:
        if self._current_index is None:
            self._switch_task(0)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        page_background(central)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_top_bar())

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        self.test_page = self._build_test_page()
        self.stack.addWidget(self.test_page)
        root.addWidget(self.stack, 1)

        # Новогоднее настроение: прозрачный слой с Дедом Морозом поверх
        # теста. Мышь он не ловит, поэтому ответы и кнопки работают как
        # обычно, а таймер крутится только пока окно видимо.
        self._newyear = ui_new_year.NewYearOverlay(
            central,
            enabled=ui_new_year.load_enabled(getattr(_state, "filepath", "")),
        )
        self._newyear.set_anchors(
            canvas_card=getattr(self, "canvas_card", None),
            sidebar=getattr(self, "_answers_sidebar", None),
        )
        answers = getattr(self.session, "answers", None) or []
        answered = sum(1 for ans in answers if str(ans or "").strip())
        self._newyear.set_progress(answered, len(answers))
        self._newyear.setGeometry(central.rect())
        self._newyear.show()
        self._newyear.raise_()
        central.installEventFilter(self)
        QTimer.singleShot(0, self._sync_newyear)

        self._update_toolbar_compact()

    def _build_top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("test-topbar")
        bar.setFixedHeight(58)
        bar.setStyleSheet(
            f"QFrame#test-topbar {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(12)
        self._topbar_layout = layout

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(0)
        if self.session.no_save:
            student_text = f"Класс {self.session.klass}"
            meta_text = f"{self.session.mode_title or 'Тест'} · {self.session.test_date}"
        else:
            student_text = f"{self.session.lname} {self.session.fname}"
            meta_text = (
                f"{self.session.klass} · Вариант №{self.session.variant}"
                f" · {self.session.test_date}"
            )
        student = QLabel(student_text)
        student.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.addWidget(student)
        meta = QLabel(meta_text)
        meta.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        info.addWidget(meta)
        layout.addLayout(info)
        layout.addStretch()

        self.timer_label = QLabel("00:00")
        self.timer_label.setFixedHeight(36)
        self.timer_label.setAlignment(Qt.AlignCenter)
        self.timer_label.setStyleSheet(self._timer_qss(Theme.TEXT_PRIMARY))
        layout.addWidget(self.timer_label)

        exit_btn = make_button("Выйти", "ghost", "fa5s.sign-out-alt", height=36)
        exit_btn.setToolTip("Выйти из теста без сохранения")
        exit_btn.clicked.connect(self.close)
        layout.addWidget(exit_btn)
        return bar

    def _timer_qss(self, color: str) -> str:
        return (
            f"background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 4px 18px;"
            "font-size: 19px;"
            f"font-weight: bold; color: {color};"
        )

    def _export_variant_for_student(self) -> None:
        """Экспортирует текущий вариант в .oge-файл для ученика.

        Не пишет ничего в базу. После сохранения закрывает окно теста.
        """
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        self._suppress_focus = True
        try:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Сохранить вариант для ученика",
                f"вариант_{self.session.variant}.oge",
                f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
            )
        finally:
            self._suppress_focus = False
        if not path:
            return
        if not path.endswith(PACKAGE_EXTENSION):
            path += PACKAGE_EXTENSION

        student = [
            self.session.klass,
            self.session.lname,
            self.session.fname,
            self.session.och,
            self.session.variant,
            self.session.test_date,
        ]

        try:
            export_test_to_file(
                self.session.filepath,
                student,
                self.session.variant,
                self.session.test_date,
                list(self.session.images),
                path,
            )
            show_message(
                self,
                QMessageBox.Information,
                "Готово",
                f"Вариант сохранён в файл:\n{path}\n\nОкно будет закрыто.",
            )
            self.close()
        except Exception as ex:  # noqa: BLE001
            show_message(self, QMessageBox.Critical, "Ошибка экспорта", str(ex))

    def _build_test_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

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
        hl.addStretch()

        if self.session.theory_available:
            self.theory_btn = make_button("Теория", "primary", "fa5s.book-open")
            self.theory_btn.clicked.connect(self._open_theory)
            hl.addWidget(self.theory_btn)

        self.chat_btn = make_button("Почта", "primary", "fa5s.envelope")
        self.chat_btn.clicked.connect(self._open_chat)
        hl.addWidget(self.chat_btn)

        self.clear_btn = make_button("Очистить", "secondary", "fa5s.eraser")
        self.clear_btn.clicked.connect(self._clear_drawings)
        hl.addWidget(self.clear_btn)

        self.draw_btn = make_button("Черновик", "danger", "fa5s.pen")
        self.draw_btn.clicked.connect(self._toggle_drawing)
        hl.addWidget(self.draw_btn)

        self.zoom_btn = make_button("", "secondary", "fa5s.search-minus")
        self.zoom_btn.setFixedWidth(46)
        self.zoom_btn.setToolTip("Уменьшить изображение")
        self.zoom_btn.clicked.connect(self._toggle_compact)
        hl.addWidget(self.zoom_btn)

        ll.addWidget(header)
        ll.addWidget(self._build_draft_bar())

        self.focus_banner = QLabel("")
        self.focus_banner.setWordWrap(True)
        self.focus_banner.setVisible(False)
        self.focus_banner.setStyleSheet(
            f"background-color: {tint(Theme.WARNING, 0.16)};"
            f"color: {Theme.TEXT_PRIMARY};"
            f"border: 1px solid {tint(Theme.WARNING, 0.45)};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 8px 12px;"
            "font-size: 13px; font-weight: bold;"
        )
        ll.addWidget(self.focus_banner)

        # Полоса о сбое сохранения: автосохранение повторяется часто, поэтому
        # окно на каждый сбой не показываем — только этот баннер.
        self.save_banner = QLabel("")
        self.save_banner.setWordWrap(True)
        self.save_banner.setVisible(False)
        self.save_banner.setStyleSheet(
            f"background-color: {tint(Theme.DANGER, 0.16)};"
            f"color: {Theme.TEXT_PRIMARY};"
            f"border: 1px solid {tint(Theme.DANGER, 0.45)};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 8px 12px;"
            "font-size: 13px; font-weight: bold;"
        )
        ll.addWidget(self.save_banner)

        self.canvas_card = QFrame()
        apply_card(self.canvas_card, Theme.RADIUS_LG)
        canvas_layout = QVBoxLayout(self.canvas_card)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = TaskCanvas(self.canvas_card)
        self.canvas.strokes_changed.connect(self._on_strokes_changed)
        self.canvas.history_changed.connect(self._update_history_buttons)
        self.canvas_card.installEventFilter(self)
        canvas_layout.addWidget(self.canvas, 1)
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

    def _build_draft_bar(self) -> QWidget:
        """Вторая строка инструментов: перо, фигуры, отмена, толщина, цвет."""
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

        hl.addWidget(self._draft_separator())

        self.undo_btn = make_button("", "secondary", "fa5s.undo", height=32)
        self.undo_btn.setFixedWidth(34)
        self.undo_btn.setToolTip("Отменить (Ctrl+Z)")
        self.undo_btn.clicked.connect(self._undo_drawing)
        hl.addWidget(self.undo_btn)

        self.redo_btn = make_button("", "secondary", "fa5s.redo", height=32)
        self.redo_btn.setFixedWidth(34)
        self.redo_btn.setToolTip("Повторить (Ctrl+Y)")
        self.redo_btn.clicked.connect(self._redo_drawing)
        hl.addWidget(self.redo_btn)

        self.reset_view_btn = make_button(
            "", "secondary", "fa5s.expand-arrows-alt", height=32
        )
        self.reset_view_btn.setFixedWidth(34)
        self.reset_view_btn.setToolTip("Сбросить масштаб")
        self.reset_view_btn.clicked.connect(self._reset_view)
        hl.addWidget(self.reset_view_btn)

        hl.addWidget(self._draft_separator())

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

        hl.addWidget(self._draft_separator())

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
        self.draft_hint = QLabel("Рисуйте в любом месте поля")
        self.draft_hint.setToolTip(
            "Рисовать можно по всему полю, не только по картинке.\n"
            "Колесо — масштаб, СКМ — двигать картинку."
        )
        self.draft_hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        hl.addWidget(self.draft_hint)

        bar.setVisible(False)
        self.draft_bar = bar
        self._restyle_pen_width()
        self._restyle_pen_color()
        self._update_history_buttons()
        return bar

    @staticmethod
    def _draft_separator() -> QWidget:
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFixedHeight(22)
        line.setStyleSheet(f"color: {Theme.BORDER};")
        return line

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        self._answers_sidebar = sidebar
        sidebar.setFixedWidth(340)
        sidebar.setObjectName("answers-sidebar")
        sidebar.setStyleSheet(
            f"QFrame#answers-sidebar {{ background-color: {Theme.BG_CARD};"
            f"border-left: 1px solid {Theme.BORDER}; }}\n"
            "QLabel { background: transparent; }"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        info = Card(margins=(14, 10, 14, 10), spacing=2)
        if self.session.no_save:
            name_text = f"Класс {self.session.klass}"
            info_meta_text = (
                f"{self.session.mode_title or 'Тест'} · {self.session.test_date}"
            )
        else:
            name_text = f"{self.session.lname} {self.session.fname}"
            info_meta_text = (
                f"Класс: {self.session.klass}  |  Вариант: {self.session.variant}"
            )
        name = QLabel(name_text)
        name.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.body.addWidget(name)

        meta = QLabel(info_meta_text)
        meta.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        info.body.addWidget(meta)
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

        for i in range(self.session.total_tasks):
            row = QFrame()
            apply_card(row, Theme.RADIUS_SM)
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
            entry.setMinimumHeight(Theme.CONTROL_HEIGHT)
            entry.setText(self.session.answers[i])
            entry.setStyleSheet(
                f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
                f"border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_SM}px;"
                "padding: 5px 9px; font-size: 14px;"
                f"color: {Theme.TEXT_PRIMARY}; }}"
                f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
            )
            entry.textChanged.connect(partial(self._on_answer_changed, i))
            entry.returnPressed.connect(partial(self._focus_next, i))
            rl.addWidget(entry, 1)
            self.entries.append(entry)

            rows.addWidget(row)

        rows.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        self.export_variant_btn = make_button(
            "Экспортировать вариант",
            "ghost",
            "fa5s.file-export",
            height=36,
        )
        self.export_variant_btn.setToolTip(
            "Сформировать пакет .oge для ученика и закрыть окно (не сохранять в базу)"
        )
        self.export_variant_btn.clicked.connect(self._export_variant_for_student)
        layout.addWidget(self.export_variant_btn)

        self.later_btn = make_button(
            "Отложить", "warning", "fa5s.clock", height=42
        )
        self.later_btn.clicked.connect(self._save_for_later)
        layout.addWidget(self.later_btn)

        self.finish_btn = make_button(
            "Завершить" if self.session.no_save else "Сдать работу",
            "success",
            "fa5s.check-circle",
            height=50,
        )
        self.finish_btn.setStyleSheet(
            self.finish_btn.styleSheet() + "QPushButton { font-size: 16px; }"
        )
        self.finish_btn.clicked.connect(self._finish)
        layout.addWidget(self.finish_btn)

        self._update_task_buttons()
        self._update_badge()
        return sidebar

    # ------------------------------------------------------------------ plant
    def _load_plant(self) -> None:
        total = int(getattr(_state, "plant_stage", 0) or 0)
        try:
            from app.core import plant_progress
            from app.ui import plant_images
            from app.ui_qt import plant_art

            active = plant_progress.active_index(total)
            if active is None:
                self.plant.hide()
                return
            stage = plant_progress.current_stage(total)
            pix = plant_art.pixmap(active, stage)
            if not pix.isNull():
                self.plant.setPixmap(
                    pix.scaled(80, 145, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                species = plant_images.species_for(active)
                self.plant.setToolTip(
                    f"{species.title} · "
                    f"{plant_images.get_stage_name(stage, active)} · "
                    f"{stage}/{plant_progress.STAGES_PER_PLANT}"
                )
                self.plant.show()
                self.plant.raise_()
        except Exception:
            self.plant.hide()

    def _position_plant(self) -> None:
        if self.plant.isVisible():
            self.plant.move(10, max(0, self.canvas_card.height() - self.plant.height() - 10))
            self.plant.raise_()

    # --------------------------------------------------------------- new year
    def _sync_newyear(self) -> None:
        """Растягивает слой с Дедом Морозом на всё окно теста."""
        overlay = getattr(self, "_newyear", None)
        central = self.centralWidget()
        if overlay is None or central is None:
            return
        overlay.setGeometry(central.rect())
        overlay.raise_()

    def _reload_newyear(self) -> None:
        """Администратор переключил режим — применяем без перезапуска."""
        overlay = getattr(self, "_newyear", None)
        if overlay is None:
            return
        overlay.set_enabled(ui_new_year.load_enabled(getattr(_state, "filepath", "")))

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.canvas_card and event.type() == QEvent.Resize:
            self._position_plant()
        if obj is self.centralWidget() and event.type() == QEvent.Resize:
            self._sync_newyear()
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------ tasks
    def _switch_task(self, index: int) -> None:
        if not (0 <= index < self.session.total_tasks):
            return
        if self._current_index is not None:
            self._persist_canvas()

        self.session.switch_to(index)
        self._current_index = index
        self._image_generation += 1
        self._image_displayed = False

        compact = index in self._compact
        image_path = self.session.images[index]
        self.canvas.set_placeholder("Загрузка изображения…")
        # Не оставляем прежнее задание на экране, пока worker читает новое.
        self.canvas.set_pixmap(None, compact=compact)
        request_id, image = self._image_cache.request(image_path)
        request = (request_id, self._image_generation, index, image_path)
        self._image_request = request
        if image is not None:
            self._display_task_image(*request, image)
        self.canvas.set_pen_index(self._pen_index)
        self.canvas.set_pen_width(self._pen_width)
        self.canvas.set_tool(self._tool)
        self.canvas.set_drawing_enabled(self._drawing)

        strokes = self.session.drawing_data.get(index, [])
        self.session.note_strokes(index, strokes)
        self.canvas.set_strokes(strokes, self.session.canvas_size)

        self.task_title.setText(f"Задание № {index + 1}")
        self._update_zoom_button(compact)
        self._update_task_buttons()

    def _on_image_decoded(self, request_id: int, path: str, image: QImage) -> None:
        request = self._image_request
        if request is None or request[0] != request_id or request[3] != path:
            return
        self._display_task_image(*request, image)

    def _display_task_image(
        self,
        request_id: int,
        generation: int,
        index: int,
        path: str,
        image: QImage,
    ) -> None:
        request = (request_id, generation, index, path)
        if (
            self._closing
            or generation != self._image_generation
            or index != self._current_index
            or self._image_request != request
            or not (0 <= index < len(self.session.images))
            or self.session.images[index] != path
        ):
            return
        if image.isNull():
            self.canvas.set_placeholder(
                f"Не удалось открыть изображение задания №{index + 1}"
            )
            return
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            self.canvas.set_placeholder(
                f"Не удалось открыть изображение задания №{index + 1}"
            )
            return
        self.canvas.set_pixmap(pixmap, compact=index in self._compact)
        if not self._image_displayed:
            self._image_displayed = True
            self._prefetch_adjacent(index)

    def _prefetch_adjacent(self, index: int) -> None:
        for neighbor in (index - 1, index + 1):
            if 0 <= neighbor < self.session.total_tasks:
                self._image_cache.prefetch(self.session.images[neighbor])

    def _persist_canvas(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        new = self.canvas.strokes()
        self.session.note_strokes(index, new)
        self.session.drawing_data[index] = new
        self.session.set_canvas_size(*self.canvas.coord_size)

    def _on_strokes_changed(self) -> None:
        if self._current_index is None:
            return
        index = self._current_index
        new = self.canvas.strokes()
        self.session.note_strokes(index, new)
        self.session.drawing_data[index] = new
        self.session.set_canvas_size(*self.canvas.coord_size)
        self._mark_dirty()

    def _update_task_buttons(self) -> None:
        for i, btn in enumerate(self.task_buttons):
            if i == self._current_index:
                state = "current"
            elif self.session.answer_is_filled(i):
                state = "filled"
            else:
                state = "empty"
            if self._task_button_states[i] == state:
                continue
            btn.setStyleSheet(self._task_button_styles[state])
            self._task_button_states[i] = state

    def _update_toolbar_compact(self) -> None:
        """На узком окне оставляет у второстепенных кнопок только иконки."""
        compact = self.width() < 1180
        for button, text in (
            (getattr(self, "theory_btn", None), "Теория"),
            (getattr(self, "clear_btn", None), "Очистить"),
        ):
            if button is None:
                continue
            button.setText("" if compact else text)
            button.setToolTip(text)
        hint = getattr(self, "draft_hint", None)
        if hint is not None:
            hint.setVisible(not compact)

    def _update_zoom_button(self, compact: bool) -> None:
        restyle_button(
            self.zoom_btn,
            "primary" if compact else "secondary",
            "fa5s.search-plus" if compact else "fa5s.search-minus",
        )
        self.zoom_btn.setToolTip(
            "Увеличить изображение" if compact else "Уменьшить изображение"
        )

    def _on_answer_changed(self, index: int, text: str) -> None:
        self.session.set_answer(index, text)
        self._update_task_buttons()
        self._mark_dirty()
        overlay = getattr(self, "_newyear", None)
        if overlay is not None and self.session.answers:
            answered = sum(1 for ans in self.session.answers if str(ans or "").strip())
            total = len(self.session.answers)
            overlay.set_progress(answered, total)
            if answered >= total:
                overlay.notify_all_answered()

    def _focus_next(self, index: int) -> None:
        if index + 1 < len(self.entries):
            self.entries[index + 1].setFocus()

    def _toggle_drawing(self) -> None:
        self._drawing = not self._drawing
        self.canvas.set_drawing_enabled(self._drawing)
        self.draft_bar.setVisible(self._drawing)
        if self._drawing:
            self.draw_btn.setText("Рисование")
            restyle_button(self.draw_btn, "success")
            self.canvas.set_pen_index(self._pen_index)
            self.canvas.set_pen_width(self._pen_width)
            self._set_tool(self._tool)
            self._restyle_pen_width()
            self._restyle_pen_color()
        else:
            self.draw_btn.setText("Черновик")
            restyle_button(self.draw_btn, "danger")

    def _set_tool(self, tool: str, *_args) -> None:
        allowed = {"pen", "line", "eraser", "rect", "ellipse", "arrow"}
        self._tool = tool if tool in allowed else "pen"
        self.canvas.set_tool(self._tool)
        for button, name, _tip in self._tool_buttons:
            restyle_button(
                button, "primary" if name == self._tool else "secondary"
            )

    def _set_pen_width(self, width: float) -> None:
        self._pen_width = float(width)
        if hasattr(self, "canvas"):
            self.canvas.set_pen_width(self._pen_width)
        self._restyle_pen_width()

    def _restyle_pen_width(self) -> None:
        for button, value in getattr(self, "width_buttons", ()):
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
        if hasattr(self, "canvas"):
            self.canvas.set_pen_index(self._pen_index)
        self._restyle_pen_color()

    def _restyle_pen_color(self) -> None:
        for button, value in getattr(self, "color_buttons", ()):
            selected = value == self._pen_index
            border = Theme.TEXT_PRIMARY if selected else Theme.BORDER
            border_width = 3 if selected else 1
            button.setStyleSheet(
                f"QPushButton {{ background-color: {PEN_COLORS[value]};"
                f"border: {border_width}px solid {border};"
                "border-radius: 11px; padding: 0; }"
            )

    def _undo_drawing(self) -> None:
        self.canvas.undo()

    def _redo_drawing(self) -> None:
        self.canvas.redo()

    def _reset_view(self) -> None:
        self.canvas.reset_view()

    def _update_history_buttons(self) -> None:
        canvas = getattr(self, "canvas", None)
        if canvas is None:
            return
        self.undo_btn.setEnabled(canvas.can_undo())
        self.redo_btn.setEnabled(canvas.can_redo())

    def _clear_drawings(self) -> None:
        if self._current_index is None:
            return
        current = self.canvas.strokes()
        if current:
            # backup_drafts — архив «всё, что когда-либо было нарисовано».
            # Никогда не перезаписываем его: иначе вторая очистка затрёт
            # первый рисунок, и учитель не увидит, что именно стёрли.
            self.session.note_strokes(self._current_index, current)
        self.canvas.clear_strokes()
        self.session.drawing_data[self._current_index] = []
        self._mark_dirty()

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
        self._update_zoom_button(compact)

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
        total = max(1, int(self.session.duration_minutes) * 60)
        if elapsed >= total / 3:
            color = Theme.DANGER
        elif elapsed >= total / 5:
            color = Theme.WARNING
        else:
            color = Theme.TEXT_PRIMARY
        self.timer_label.setStyleSheet(self._timer_qss(color))

    # -------------------------------------------------------------- autosave
    def _start_autosave(self) -> None:
        """Запускает автосохранение: раз в 45 с и через 6 с после правки.

        Без него ответы и рисунки жили только в памяти до «Сдать работу»:
        закрытие окна или обрыв питания терял всю попытку. Файл пишется на
        локальный диск, общая папка получает его только при «Отложить»
        и при сдаче.
        """
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(self.AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._autosave)
        if self._can_autosave():
            self._autosave_timer.start()

        self._autosave_debounce = QTimer(self)
        self._autosave_debounce.setSingleShot(True)
        self._autosave_debounce.setInterval(self.AUTOSAVE_DEBOUNCE_MS)
        self._autosave_debounce.timeout.connect(self._autosave)

    def _can_autosave(self) -> bool:
        """Тренировка и разбор ничего не пишут в черновики ученика."""
        return not (self.session.no_save or self.session.practice)

    def _mark_dirty(self) -> None:
        """Помечает попытку изменённой и взводит отложенное автосохранение."""
        if self._finished:
            return
        self._dirty = True
        debounce = getattr(self, "_autosave_debounce", None)
        if debounce is not None and self._can_autosave():
            debounce.start()

    def _autosave(self) -> None:
        """Тихо пишет ответы и рисунки в локальное автосохранение ученика."""
        if self._finished or self._closing or not self._dirty:
            return
        if not self._can_autosave():
            return

        # Не чаще одного раза в AUTOSAVE_MIN_INTERVAL_S: правка каждого поля
        # взводит debounce, и без ограничения запись шла бы пачками.
        elapsed = time.monotonic() - self._last_autosave_at
        remaining = self.AUTOSAVE_MIN_INTERVAL_S - elapsed
        if self._last_autosave_at and remaining > 0:
            if not self._autosave_pending:
                self._autosave_pending = True
                QTimer.singleShot(
                    int(remaining * 1000) + 50, self._autosave_deferred
                )
            return

        self._persist_canvas()
        lost, away = self._focus_stats()
        try:
            saved = self.session.autosave(
                focus_lost_count=lost,
                focus_away_seconds=away,
                focus_by_task=self._focus_stats_by_task(),
            )
        except Exception as ex:  # noqa: BLE001 — автосейв не прерывает тест
            message = log_ui_error(
                "Не удалось автосохранить ответы ученика", ex, show=True
            )
            self._notify_save_problem(message)
            return
        if saved:
            self._last_autosave_at = time.monotonic()
            self._dirty = False
            self._clear_save_problem()

    def _autosave_deferred(self) -> None:
        """Повтор автосохранения, отложенный из-за минимального интервала."""
        self._autosave_pending = False
        try:
            self._autosave()
        except RuntimeError:
            # Окно уже закрыто и уничтожено — отложенная запись не нужна.
            pass

    def _stop_autosave(self) -> None:
        self._autosave_pending = False
        for name in ("_autosave_timer", "_autosave_debounce"):
            timer = getattr(self, name, None)
            if timer is not None:
                timer.stop()

    def _notify_save_problem(self, text: str) -> None:
        """Показывает сбой сохранения без модального окна.

        Автосохранение повторяется каждые несколько секунд: окно на каждый
        сбой сделало бы тест невыносимым. Поэтому — баннер в окне теста и
        уведомление главного окна, один раз до устранения проблемы.
        """
        if not text or self._save_problem == text:
            return
        self._save_problem = text
        banner = getattr(self, "save_banner", None)
        if banner is not None:
            banner.setText(text)
            banner.show()
        main = self.window()
        toast = getattr(main, "show_toast", None)
        if callable(toast):
            try:
                toast(text, 8000)
            except Exception:  # noqa: BLE001 — уведомление не главное
                pass

    def _clear_save_problem(self) -> None:
        """Убирает сообщение о сбое сохранения после успешной записи."""
        if not self._save_problem:
            return
        self._save_problem = ""
        banner = getattr(self, "save_banner", None)
        if banner is not None:
            banner.hide()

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
        self._mark_dirty()
        dialog = TheoryDialog(path, index + 1, self)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    # ------------------------------------------------------------------ chat
    def _open_chat(self) -> None:
        if not self.session.student_id:
            QMessageBox.showerror("Ошибка", "Не удалось определить ученика")
            return

        if self._chat_win is not None:
            self._chat_win.show()
            self._chat_win.raise_()
            self._chat_win.activateWindow()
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
            self._chat_win.closed.connect(self._on_chat_closed)
            self._chat_win.show()
            self._chat_win.raise_()
            self._chat_win.activateWindow()
        except Exception as ex:
            log_ui_error("Не удалось открыть окно чата", ex)
            QMessageBox.warning(
                self,
                "Почта",
                "Не удалось открыть окно чата. Попробуйте позже.",
            )
            return
        QTimer.singleShot(700, self._update_badge)

    def _on_chat_closed(self) -> None:
        self._chat_win = None
        self._update_badge()

    def _update_badge(self) -> None:
        try:
            from app.core.messaging import MessageManager

            manager = MessageManager(self.session.db_path)
            unread = manager.get_unread_count(self.session.student_id, for_student=True)
            self.chat_btn.setText(f"Почта ({unread})" if unread else "Почта")
        except Exception as ex:
            log_ui_error("Не удалось обновить счётчик непрочитанных сообщений", ex)

    # ------------------------------------------------------------------ focus
    def _on_app_state_changed(self, state) -> None:
        """Считает уходы из окна теста (Alt+Tab, сворачивание) и их задания."""
        if self._finished or self._closing or self._suppress_focus:
            return
        if state == Qt.ApplicationActive:
            if self._focus_away_since is not None:
                away = time.monotonic() - self._focus_away_since
                self._focus_away_seconds += away
                self._account_focus_away(away)
                self._focus_away_since = None
                self._show_focus_banner()
            return
        if self._focus_away_since is None:
            self._focus_away_since = time.monotonic()
            self._focus_lost_count += 1
            # Запоминаем задание, в котором ученик ушёл из окна: по возвращении
            # время и счётчик уйдут именно ему, даже если потом он переключится.
            self._focus_task_index = self._current_index
            # Намеренно не пишем в базу на каждый Alt+Tab: на сетевой
            # папке такие случайные записи сталкиваются со сдачей работ.
            # Счётчик попадёт в результат и в итоговую запись журнала.

    def _account_focus_away(self, seconds: float) -> None:
        """Добавляет завершившийся уход в копилку задания, где он случился."""
        index = self._focus_task_index
        self._focus_task_index = None
        if index is None or index < 0:
            return
        task = index + 1
        slot = self._focus_by_task.setdefault(task, {"count": 0, "seconds": 0.0})
        slot["count"] = int(slot.get("count", 0) or 0) + 1
        slot["seconds"] = float(slot.get("seconds", 0.0) or 0.0) + max(0.0, seconds)

    def _focus_stats(self) -> tuple[int, float]:
        away = self._focus_away_seconds
        if self._focus_away_since is not None:
            away += time.monotonic() - self._focus_away_since
        return self._focus_lost_count, max(0.0, away)

    def _focus_stats_by_task(self) -> dict[int, dict]:
        """Уходы по заданиям с учётом ещё не завершённого отсутствия."""
        stats = {
            int(task): {
                "count": int(slot.get("count", 0) or 0),
                "seconds": float(slot.get("seconds", 0.0) or 0.0),
            }
            for task, slot in self._focus_by_task.items()
            if int(slot.get("count", 0) or 0) > 0
            or float(slot.get("seconds", 0.0) or 0.0) > 0
        }
        if self._focus_away_since is not None and self._focus_task_index is not None:
            task = self._focus_task_index + 1
            slot = stats.setdefault(task, {"count": 0, "seconds": 0.0})
            slot["count"] += 1
            slot["seconds"] += max(
                0.0, time.monotonic() - self._focus_away_since
            )
        return stats

    def _show_focus_banner(self) -> None:
        count, away = self._focus_stats()
        minutes, seconds = divmod(int(round(away)), 60)
        away_text = f"{minutes} мин {seconds} с" if minutes else f"{seconds} с"
        self.focus_banner.setText(
            f"Вы отлучались из окна теста: {count}. Вне окна — {away_text}. "
            "Это будет отмечено в результате."
        )
        self.focus_banner.show()
        self._focus_banner_timer.start()

    # ------------------------------------------------------------------ finish
    def _store_for_later(self) -> bool:
        """Сохраняет попытку в черновики. Возвращает ``False`` при ошибке."""
        self._persist_canvas()
        lost, away = self._focus_stats()
        try:
            self.session.save_for_later(
                focus_lost_count=lost,
                focus_away_seconds=away,
                focus_by_task=self._focus_stats_by_task(),
            )
        except Exception as ex:  # noqa: BLE001 — показываем ученику
            log_ui_error("Не удалось сохранить тест в черновики", ex)
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить тест:\n{ex}"
            )
            return False
        self._dirty = False
        return True

    def request_remote_shutdown(self) -> None:
        """Тихо закрывает тест по команде администратора.

        В отличие от кнопки закрытия, ничего не спрашивает: удалённое
        выключение некому подтверждать. Ответы по возможности уходят в
        черновики, чтобы ученик мог продолжить после запуска.
        """
        if self._finished or self._closing:
            self._closing = True
            self.close()
            return
        if self._can_autosave():
            self._persist_canvas()
            lost, away = self._focus_stats()
            try:
                self.session.save_for_later(
                    focus_lost_count=lost,
                    focus_away_seconds=away,
                    focus_by_task=self._focus_stats_by_task(),
                )
                self._dirty = False
            except Exception as ex:  # noqa: BLE001 — выход важнее сохранения
                log_ui_error(
                    "Не удалось сохранить тест перед удалённым закрытием", ex
                )
        self._closing = True
        self.close()

    def _save_for_later(self) -> None:
        if not self._store_for_later():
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
        if self.session.no_save:
            dialog_title = "Завершение теста"
            question = "Завершить? Результат не будет сохранён."
            yes_text = "Завершить"
        else:
            dialog_title = "Завершение теста"
            question = "Сдать работу? После сдачи изменить ответы будет нельзя."
            yes_text = "Сдать"
        if not _ask_yes_no(
            self,
            dialog_title,
            question,
            yes_text=yes_text,
            no_text="Вернуться",
        ):
            return

        self._persist_canvas()
        # С этого момента автосохранение не нужно: результат уходит в базу.
        self._stop_autosave()
        self._set_busy(True)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        lost, away = self._focus_stats()
        try:
            result = self.session.finish(
                focus_lost_count=lost,
                focus_away_seconds=away,
                focus_by_task=self._focus_stats_by_task(),
            )
        except Exception as ex:
            log_ui_error("Не удалось сдать работу (записать результат)", ex)
            QApplication.restoreOverrideCursor()
            self._set_busy(False)
            # Сдача не удалась — продолжаем страховать ответы автосохранением.
            if self._can_autosave():
                self._autosave_timer.start()
            if self.session.no_save:
                title_text = "Не удалось завершить тест"
            else:
                title_text = "Не удалось сохранить результат"
            QMessageBox.critical(
                self,
                title_text,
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
        self._start_deferred_analytics()

    def _start_deferred_analytics(self) -> None:
        """Пересчёт уровней заданий — в фоне, не задерживая сдачу работы."""
        if not getattr(self.session, "_pending_analytics", None):
            return

        def worker() -> None:
            from app.core import db_pool

            try:
                self.session.run_deferred_analytics()
            finally:
                db_pool.close_thread_resources()

        self._analytics_thread = threading.Thread(
            target=worker,
            name="test-analytics",
            daemon=True,
        )
        self._analytics_thread.start()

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
        bar = getattr(self, "draft_bar", None)
        if bar is not None:
            bar.setEnabled(not busy)
        if busy:
            self.finish_btn.setText(
                "Подсчёт…" if self.session.no_save else "Сохранение…"
            )
        else:
            self.finish_btn.setText(
                "Завершить" if self.session.no_save else "Сдать работу"
            )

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
    def _ask_close_choice(self) -> str:
        """Что делать с незавершённым тестом: later / exit / cancel.

        Первым идёт безопасный вариант — «Отложить и выйти»: он единственный,
        при котором ответы ученика сохранятся.
        """
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Выход")
        box.setText("Тест не завершён. Что сделать с ответами?")
        box.setStandardButtons(
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel
        )
        yes = box.button(QMessageBox.Yes)
        no = box.button(QMessageBox.No)
        cancel = box.button(QMessageBox.Cancel)
        if yes is not None:
            yes.setText("Отложить и выйти")
        if no is not None:
            no.setText("Выйти без сохранения")
        if cancel is not None:
            cancel.setText("Отмена")
        _fit_message_buttons(box)
        box.setDefaultButton(QMessageBox.Yes)
        box.setEscapeButton(QMessageBox.Cancel)
        answer = box.exec()
        if answer == QMessageBox.Yes:
            return "later"
        if answer == QMessageBox.No:
            return "exit"
        return "cancel"

    def _discard_saved_session(self) -> None:
        """Убирает черновик и автосохранение попытки (выход без сохранения).

        Иначе следующий запуск теста снова нашёл бы автосейв и предложил
        продолжить вариант, от которого ученик отказался.
        """
        try:
            pending_sessions.delete_session_anywhere(
                self.session.filepath, self.session.student_key
            )
        except Exception as ex:  # noqa: BLE001 — выход важнее уборки
            log_ui_error("Не удалось удалить черновик попытки", ex)

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._finished and not self._closing:
            if self._can_autosave():
                choice = self._ask_close_choice()
                if choice == "cancel":
                    event.ignore()
                    return
                if choice == "later" and not self._store_for_later():
                    # Сохранить не удалось — окно остаётся открытым.
                    event.ignore()
                    return
                if choice == "exit":
                    # «Выйти без сохранения» — ответы не нужны, значит и
                    # автосохранение с отложенной сессией тоже.
                    self._stop_autosave()
                    self._discard_saved_session()
            elif not _ask_yes_no(
                self,
                "Выход",
                "Завершить тестирование без сохранения?",
                yes_text="Выйти",
                no_text="Продолжить",
            ):
                event.ignore()
                return
            self._closing = True

        self._image_generation += 1
        self._image_request = None
        self._image_cache.close()
        self._stop_autosave()
        self._timer.stop()
        self._persist_canvas()
        if getattr(self, "_focus_banner_timer", None) is not None:
            self._focus_banner_timer.stop()
        if self._app is not None:
            try:
                self._app.applicationStateChanged.disconnect(
                    self._on_app_state_changed
                )
            except Exception:
                pass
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
        self._sync_newyear()
        self._update_toolbar_compact()
