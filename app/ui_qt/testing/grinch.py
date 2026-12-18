"""Гринч-воришка в окне теста: раз за сессию уносит кнопку «Завершить».

Виджет встаёт на место кнопки внутри той же раскладки, поэтому остальные
кнопки не сдвигаются. Сначала Гринч легонько отталкивает кнопку лапой —
пилюля уезжает влево и наклоняется. Щелчок по Гринчу возвращает кнопку
сразу, а если ученик не заметил пропажу — она вернётся сама через две
секунды (таймер живёт в :class:`TestWindow`).
"""

from __future__ import annotations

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
    """Кнопка-обманка: зелёный Гринч держит украденное «Завершить»."""

    clicked = Signal()

    def __init__(
        self, parent: QWidget | None = None, text: str = "Завершить"
    ) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAutoFillBackground(False)
        self.setMinimumWidth(120)
        self._hover = False
        self._text = text or "Завершить"
        #: 0 — кнопка на месте, 1 — Гринч уже столкнул её в сторону.
        self._push = 0.0
        self._push_started = False
        self._push_anim = QVariantAnimation(self)
        self._push_anim.setDuration(1550)
        # Толчок неспешный: короткий замах, заметный толчок, потом
        # кнопка чуть проскакивает и доворачивается на месте.
        for position, value in (
            (0.0, 0.0),
            (0.27, -0.10),
            (0.62, 1.06),
            (0.76, 0.96),
            (0.88, 1.0),
            (1.0, 1.0),
        ):
            self._push_anim.setKeyValueAt(position, value)
        self._push_anim.valueChanged.connect(self._on_push)

    def _on_push(self, value) -> None:
        self._push = float(value)
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 — API Qt
        super().showEvent(event)
        if not self._push_started:
            self._push_started = True
            # Короткая пауза, чтобы ученик успел увидеть кнопку до толчка.
            QTimer.singleShot(100, self._start_push)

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
        # Гринч толкает её влево, поэтому пилюля уезжает и наклоняется.
        shift = min(40.0, width * 0.13) * self._push
        tilt = -6.0 * self._push
        pill = QRectF(1.5, height * 0.10, max(40.0, width - 3.0), height * 0.80)
        radius = min(Theme.RADIUS_SM + 2, pill.height() / 2.0)

        painter.save()
        painter.translate(pill.center())
        painter.translate(-shift, 0.0)
        painter.rotate(tilt)
        local = QRectF(
            -pill.width() / 2.0, -pill.height() / 2.0, pill.width(), pill.height()
        )
        painter.setPen(QPen(PILL_DARK, 2.0))
        painter.setBrush(PILL_HOVER if self._hover else PILL)
        painter.drawRoundedRect(local, radius, radius)

        # Надпись украденной кнопки — её Гринч и утащил.
        text_rect = QRectF(
            -pill.width() / 2.0 + 8.0,
            -pill.height() / 2.0,
            max(10.0, pill.width() - 78.0),
            pill.height(),
        )
        font = QFont(self.font())
        font.setFamily(Theme.FONT_FAMILY)
        font.setBold(True)
        font.setPixelSize(max(14, int(height * 0.32)))
        painter.setFont(font)
        painter.setPen(WHITE)
        painter.drawText(text_rect, Qt.AlignCenter, self._text)
        painter.restore()

        # Гринч выглядывает справа и упирается лапой в край кнопки.
        cx = width - 34.0
        cy = height * 0.68

        painter.setPen(QPen(FUR_DARK, 1.2))
        painter.setBrush(FUR)
        paw = QRectF(width - 66.0, cy - 9.0, 30.0, 15.0)
        painter.drawRoundedRect(paw, 7.0, 7.0)
        painter.setPen(QPen(FUR_DARK, 1.0))
        for offset in (0.0, 7.0):
            painter.drawLine(
                QPointF(width - 60.0 + offset, cy - 3.0),
                QPointF(width - 60.0 + offset, cy + 4.0),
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
