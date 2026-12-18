"""Гринч-воришка в окне теста: раз за сессию уносит кнопку «Завершить».

Виджет встаёт на место кнопки внутри той же раскладки, поэтому остальные
кнопки не сдвигаются. Сначала Гринч вылезает из-под кнопки и поднимает
её, потом перебегает к началу кнопки и толкает её вправо — за край
экрана. Щелчок по Гринчу возвращает кнопку сразу, а если ученик не
заметил пропажу — она вернётся сама через три секунды после толчка
(таймер живёт в :class:`TestWindow`).
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from app.ui_qt.theme import Theme

#: Длительности этапов представления, мс.
APPEAR_END = 650
LIFT_START = 600
LIFT_END = 1500
WALK_START = 1450
WALK_END = 2600
PUSH_START = 2600
PUSH_END = 3400
ANIM_MS = PUSH_END

#: Цвета меха и шапки: от темы не зависят — Гринч всегда узнаваем.
FUR = QColor("#5FA83C")
FUR_DARK = QColor("#3D7A26")
HAT = QColor("#D62828")
HAT_DARK = QColor("#A81E1E")
PILL = QColor("#2F8F4E")
PILL_HOVER = QColor("#37A45C")
PILL_DARK = QColor("#1E6B39")
EYE = QColor("#F7D046")
INK = QColor("#12200F")
WHITE = QColor("#FFFFFF")


class GrinchThief(QWidget):
    """Кнопка-обманка: зелёный Гринч уносит украденное «Завершить»."""

    clicked = Signal()
    #: Толчок завершён, кнопка улетела за экран — можно запускать автовозврат.
    pushed_off = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        text: str = "Завершить",
        base_width: float = 0.0,
    ) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAutoFillBackground(False)
        self.setMinimumWidth(120)
        self._hover = False
        self._text = text or "Завершить"
        #: Ширина исходной кнопки: справа от неё остаётся запас, чтобы
        #: пилюля уезжала за край экрана, а не обрезалась о край ячейки.
        self._base_width = float(base_width or 0.0)
        # Фазы представления в диапазоне 0..1.
        self._appear = 0.0
        self._lift = 0.0
        self._walk = 0.0
        self._push = 0.0
        self._push_started = False
        self._push_anim = QVariantAnimation(self)
        self._push_anim.setDuration(ANIM_MS)
        self._push_anim.setStartValue(0.0)
        self._push_anim.setEndValue(1.0)
        self._push_anim.valueChanged.connect(self._on_progress)
        self._push_anim.finished.connect(self._on_anim_finished)

    @staticmethod
    def _phase(now: float, start: float, end: float) -> float:
        if end <= start:
            return 1.0 if now >= end else 0.0
        return max(0.0, min(1.0, (now - start) / (end - start)))

    @staticmethod
    def _ease_in_out(value: float) -> float:
        return value * value * (3.0 - 2.0 * value)

    @staticmethod
    def _ease_out(value: float) -> float:
        return 1.0 - (1.0 - value) ** 3

    def _on_progress(self, value) -> None:
        now = float(value) * ANIM_MS
        self._appear = self._ease_out(self._phase(now, 0.0, APPEAR_END))
        self._lift = self._ease_in_out(self._phase(now, LIFT_START, LIFT_END))
        self._walk = self._ease_in_out(self._phase(now, WALK_START, WALK_END))
        push = self._phase(now, PUSH_START, PUSH_END)
        self._push = push * push
        self.update()

    def _on_anim_finished(self) -> None:
        self.pushed_off.emit()

    def showEvent(self, event) -> None:  # noqa: N802 — API Qt
        super().showEvent(event)
        if not self._push_started:
            self._push_started = True
            # Небольшая пауза, чтобы окно успело отрисоваться.
            QTimer.singleShot(60, self._start_push)

    def _start_push(self) -> None:
        if self._push_anim.state() != QVariantAnimation.Running:
            self._push_anim.start()

    def sizeHint(self):  # noqa: N802 — API Qt
        return QSize(280, 50)

    def enterEvent(self, event) -> None:  # noqa: N802 — API Qt
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 — API Qt
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 — API Qt
        if event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802 — API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        width = float(self.width())
        height = float(self.height())

        # Украденная кнопка: та же «успешная» зелёная пилюля, только темнее.
        # Гринч сначала поднимает её, а потом толкает вправо за край экрана.
        base = width
        if self._base_width > 0.0:
            base = max(40.0, min(width, self._base_width))
        lift = -5.0 * self._lift
        shift = (width + 24.0) * self._push
        tilt = 8.0 * self._push
        pill_w = max(40.0, base - 3.0)
        pill_h = height * 0.80
        radius = min(Theme.RADIUS_SM + 2, pill_h / 2.0)

        painter.save()
        painter.translate(1.5 + pill_w / 2.0 + shift, height / 2.0 + lift)
        painter.rotate(tilt)
        local = QRectF(-pill_w / 2.0, -pill_h / 2.0, pill_w, pill_h)
        painter.setPen(QPen(PILL_DARK, 2.0))
        painter.setBrush(PILL_HOVER if self._hover else PILL)
        painter.drawRoundedRect(local, radius, radius)

        # Надпись украденной кнопки — её Гринч и утащил.
        text_rect = QRectF(
            -pill_w / 2.0 + 8.0,
            -pill_h / 2.0,
            max(10.0, pill_w - 78.0),
            pill_h,
        )
        font = QFont(self.font())
        font.setFamily(Theme.FONT_FAMILY)
        font.setBold(True)
        font.setPixelSize(max(14, int(height * 0.32)))
        painter.setFont(font)
        painter.setPen(WHITE)
        painter.drawText(text_rect, Qt.AlignCenter, self._text)
        painter.restore()

        # Гринч вылезает справа, поднимает кнопку, перебегает к её началу
        # и оттуда толкает пилюлю вправо — за край экрана.
        appear_off = (1.0 - self._appear) * height * 1.35
        bob = 0.0
        if 0.0 < self._walk < 1.0:
            bob = -abs(math.sin(self._walk * math.pi * 4.0)) * 2.0
        cx = (base - 34.0) + (34.0 - (base - 34.0)) * self._walk
        cx += 22.0 * self._push
        cy = height * 0.68 + appear_off + bob

        # Лапа упёрта в кнопку со стороны Гринча.
        painter.setPen(QPen(FUR_DARK, 1.2))
        painter.setBrush(FUR)
        toward = 1.0 if cx < base / 2.0 else -1.0
        if toward > 0:
            paw = QRectF(cx + 10.0, cy - 9.0, 30.0, 15.0)
            claw_x = cx + 31.0
        else:
            paw = QRectF(cx - 40.0, cy - 9.0, 30.0, 15.0)
            claw_x = cx - 38.0
        painter.drawRoundedRect(paw, 7.0, 7.0)
        painter.setPen(QPen(FUR_DARK, 1.0))
        for offset in (0.0, 7.0):
            painter.drawLine(
                QPointF(claw_x + offset, cy - 3.0),
                QPointF(claw_x + offset, cy + 4.0),
            )

        self._paint_grinch(painter, cx, cy, height)

    @staticmethod
    def _paint_grinch(painter: QPainter, cx: float, cy: float, height: float) -> None:
        scale = max(0.58, min(0.76, height / 66.0))

        # Уши-торчком.
        painter.setPen(QPen(FUR_DARK, 1.0))
        painter.setBrush(FUR)
        painter.drawEllipse(
            QRectF(cx - 22.0 * scale, cy - 6.0 * scale, 8.0 * scale, 12.0 * scale)
        )
        painter.drawEllipse(
            QRectF(cx + 14.0 * scale, cy - 6.0 * scale, 8.0 * scale, 12.0 * scale)
        )

        # Голова.
        head = QRectF(
            cx - 17.0 * scale, cy - 18.0 * scale, 34.0 * scale, 36.0 * scale
        )
        painter.setBrush(FUR)
        painter.setPen(QPen(FUR_DARK, 1.5))
        painter.drawEllipse(head)

        # Новогодний колпак.
        hat = QPainterPath()
        hat.moveTo(cx - 19.0 * scale, cy - 14.0 * scale)
        hat.lineTo(cx + 17.0 * scale, cy - 14.0 * scale)
        hat.lineTo(cx + 2.0 * scale, cy - 38.0 * scale)
        hat.closeSubpath()
        painter.setBrush(HAT)
        painter.setPen(QPen(HAT_DARK, 1.2))
        painter.drawPath(hat)
        pompom = QRectF(
            cx - 3.0 * scale, cy - 42.0 * scale, 9.0 * scale, 9.0 * scale
        )
        painter.setBrush(WHITE)
        painter.setPen(QPen(QColor("#D9D9D9"), 0.8))
        painter.drawEllipse(pompom)
        boot = QRectF(
            cx - 21.0 * scale, cy - 17.0 * scale, 38.0 * scale, 7.0 * scale
        )
        painter.setBrush(WHITE)
        painter.setPen(QPen(QColor("#D9D9D9"), 0.8))
        painter.drawRoundedRect(boot, 3.0 * scale, 3.0 * scale)

        # Глаза: жёлтые, с хитрым прищуром.
        painter.setBrush(EYE)
        painter.setPen(QPen(INK, 1.0))
        left_eye = QRectF(
            cx - 11.0 * scale, cy - 4.0 * scale, 9.0 * scale, 11.0 * scale
        )
        right_eye = QRectF(
            cx + 2.0 * scale, cy - 4.0 * scale, 9.0 * scale, 11.0 * scale
        )
        painter.drawEllipse(left_eye)
        painter.drawEllipse(right_eye)
        painter.setBrush(INK)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(
            QRectF(cx - 7.0 * scale, cy + 1.0 * scale, 3.4 * scale, 4.2 * scale)
        )
        painter.drawEllipse(
            QRectF(cx + 6.0 * scale, cy + 1.0 * scale, 3.4 * scale, 4.2 * scale)
        )

        # Брови и ухмылка.
        painter.setPen(QPen(FUR_DARK, 1.6))
        painter.drawLine(
            QPointF(cx - 12.0 * scale, cy - 7.0 * scale),
            QPointF(cx - 3.0 * scale, cy - 9.0 * scale),
        )
        painter.drawLine(
            QPointF(cx + 3.0 * scale, cy - 9.0 * scale),
            QPointF(cx + 12.0 * scale, cy - 7.0 * scale),
        )
        smirk = QPainterPath()
        smirk.moveTo(cx - 9.0 * scale, cy + 9.0 * scale)
        smirk.quadTo(
            cx, cy + 15.0 * scale, cx + 10.0 * scale, cy + 8.0 * scale
        )
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(INK, 1.6))
        painter.drawPath(smirk)
