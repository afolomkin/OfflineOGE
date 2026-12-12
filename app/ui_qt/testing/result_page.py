"""Диалог теории и страница результатов прохождения теста."""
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
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import anti_cheat
from app.core import pending_sessions
from app.core.error_log import log_ui_error
from app.core.subject_profile import current_profile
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
    retry_mistakes_requested = Signal(list)

    def __init__(self, result: TestResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.result = result
        page_background(self)
        self._build()

    def _grade_scale_hint(self) -> str:
        """Текст шкалы ОГЭ и остатка до следующей оценки (без запросов к БД)."""
        try:
            profile = current_profile(getattr(_state, "filepath", ""))
            thresholds = profile.grade_thresholds or {}
        except Exception:
            return ""
        t3 = thresholds.get("3")
        t4 = thresholds.get("4")
        t5 = thresholds.get("5")
        parts: list[str] = []
        if t3 is not None:
            parts.append(f"«3» от {t3}")
        if t4 is not None:
            parts.append(f"«4» от {t4}")
        if t5 is not None:
            parts.append(f"«5» от {t5}")
        if not parts:
            return ""
        scale = "Шкала: " + " · ".join(parts)
        score = int(self.result.total_score)
        next_target: tuple[str, int] | None = None
        for label, threshold in (("3", t3), ("4", t4), ("5", t5)):
            if threshold is not None and score < int(threshold):
                next_target = (label, int(threshold) - score)
                break
        if next_target is not None:
            grade_lbl, diff = next_target
            return f"{scale} · До «{grade_lbl}» не хватило {diff} б."
        return scale

    def _wrong_task_numbers(self) -> list[int]:
        wrong: list[int] = []
        for idx, solved in enumerate(self.result.scores):
            if not solved:
                wrong.append(idx + 1)
        return wrong

    def _build_answers_table(self) -> QTableWidget:
        table = QTableWidget(self.result.total_tasks, 4)
        table.setHorizontalHeaderLabels(["№", "Мой ответ", "Правильный", "Итог"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setCursor(Qt.PointingHandCursor)

        payload = self.result.tasks_payload or {}
        correct_list = getattr(self.result, "correct_answers", None) or []

        for idx in range(self.result.total_tasks):
            slot = payload.get(str(idx + 1)) or {}
            user_ans = str(slot.get("answer", "") or "").strip()
            right_ans = (
                str(correct_list[idx]).strip()
                if idx < len(correct_list) and correct_list[idx] is not None
                else ""
            )
            solved = bool(self.result.scores[idx]) if idx < len(self.result.scores) else False
            values = (
                str(idx + 1),
                user_ans or "—",
                right_ans or "—",
                "Верно" if solved else "Ошибка",
            )
            for col, text_val in enumerate(values):
                item = QTableWidgetItem(text_val)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if col in (1, 2)
                    else Qt.AlignCenter
                )
                if col == 3:
                    item.setForeground(
                        QColor(Theme.SUCCESS if solved else Theme.DANGER)
                    )
                table.setItem(idx, col, item)

        hdr = table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Fixed)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        table.setColumnWidth(0, 38)
        table.setColumnWidth(3, 76)
        table.cellClicked.connect(lambda row, _col: self.review_requested.emit(row))
        return table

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
            if self.result.grade >= 4:
                color = Theme.SUCCESS
            elif self.result.grade == 3:
                color = Theme.WARNING
            else:
                color = Theme.DANGER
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
        if not practice and not no_save:
            scale_text = self._grade_scale_hint()
            if scale_text:
                scale_lbl = QLabel(scale_text)
                scale_lbl.setWordWrap(True)
                scale_lbl.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
                    "background: transparent;"
                )
                text.addWidget(scale_lbl)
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

        wrong_nums = self._wrong_task_numbers()
        if wrong_nums and not no_save:
            retry_btn = make_button(
                f"Работа над ошибками ({len(wrong_nums)})",
                "warning",
                "fa5s.redo",
            )
            retry_btn.setToolTip(
                "Запустить тренировку по всем ошибочным заданиям этого теста"
            )
            retry_btn.clicked.connect(
                lambda _checked=False, nums=list(wrong_nums): self.retry_mistakes_requested.emit(nums)
            )
            hl.addWidget(retry_btn)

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
        chart_hint = QLabel("Клик по столбику или строке — решение и черновик")
        chart_hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
            "background: transparent;"
        )
        chart_head.addWidget(chart_hint)
        chart_card.body.addLayout(chart_head)

        body_split = QHBoxLayout()
        body_split.setContentsMargins(0, 0, 0, 0)
        body_split.setSpacing(12)
        self.chart = ResultChart(self.result.scores, chart_card)
        self.chart.bar_clicked.connect(self.review_requested.emit)
        body_split.addWidget(self.chart, 3)

        self.answers_table = self._build_answers_table()
        body_split.addWidget(self.answers_table, 2)
        chart_card.body.addLayout(body_split, 1)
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


