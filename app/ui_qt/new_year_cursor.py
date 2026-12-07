"""Ёлочный шар на нитке, который висит у курсора.

Шар — это маленький прозрачный виджет поверх главного окна: он ничего не
ловит мышью, не забирает фокус и не мешает печатать. Пока указатель стоит,
шар спокойно висит внизу; при движении он отстаёт и покачивается на нитке,
как настоящее украшение.

Виджет небольшой и просто переезжает за курсором: перерисовывается только
его площадка, а не всё окно.

Режим хранится в таблице ``settings`` под ключом ``ui_ny_cursor`` и
переключается в «Администратор → Оформление».
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QCursor,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

#: Тёплый праздничный шар: красный бок с золотой шапочкой.
BAUBLE_MAIN = "#D62F2F"
BAUBLE_DARK = "#8E1414"
BAUBLE_HIGHLIGHT = "#FF8A8A"
CAP_COLOR = "#E9B949"


class BaubleCursorOverlay(QWidget):
    """Прозрачный виджет: рисует шар, подвешенный к курсору."""

    #: 30 кадров в секунду — покачивание остаётся плавным.
    FRAME_MS = 33

    #: Длина нитки и радиус шара в пикселях.
    STRING = 24.0
    RADIUS = 8.5

    #: Предел отклонения нитки от вертикали (радианы).
    MAX_ANGLE = 0.85

    #: Размер площадки под шар и положение точки подвеса внутри неё.
    WIDTH = 78
    HEIGHT = 58
    PIVOT_Y = 10.0

    def __init__(self, parent: QWidget | None = None, enabled: bool = True):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._enabled = bool(enabled)
        self._angle = 0.0
        self._omega = 0.0
        self._vx = 0.0
        self._flip = False
        self._last_pos: QPointF | None = None
        self._last_time = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._tick)
        if self._enabled:
            self._timer.start()

    # ------------------------------------------------------------- состояние
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if enabled:
            self._last_pos = None
            self._last_time = 0.0
            self._angle = 0.0
            self._omega = 0.0
            self._timer.start()
        else:
            self._timer.stop()
            self.hide()

    def place(self) -> None:
        """Сбрасывает отслеживание: следующий кадр поставит шар на место."""
        self._last_pos = None
        self._last_time = 0.0

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._enabled and not self._timer.isActive():
            self._timer.start()

    # ------------------------------------------------------------- анимация
    def _tick(self) -> None:
        if not self._enabled:
            return
        parent = self.parentWidget()
        if parent is None or not parent.isVisible() or not parent.isActiveWindow():
            self._hide_ball()
            return

        local = parent.mapFromGlobal(QCursor.pos())
        if not parent.rect().contains(local):
            self._hide_ball()
            return

        # У нижнего края окна шар перевешиваем наверх, чтобы его не срезало.
        flip = local.y() > parent.height() - (self.HEIGHT - self.PIVOT_Y) - 6
        self._flip = flip
        top = (
            local.y() - (self.HEIGHT - self.PIVOT_Y)
            if flip
            else local.y() - self.PIVOT_Y
        )
        target_pos = (int(local.x() - self.WIDTH / 2), int(top))
        if self.pos().x() != target_pos[0] or self.pos().y() != target_pos[1]:
            self.move(*target_pos)
        if not self.isVisible():
            self.show()
            self.raise_()

        now = time.monotonic()
        dt = min(0.06, now - self._last_time) if self._last_time else 0.016
        self._last_time = now

        point = QPointF(float(local.x()), float(local.y()))
        if self._last_pos is not None and dt > 0.0:
            vx = (point.x() - self._last_pos.x()) / dt
            self._vx = self._vx * 0.55 + vx * 0.45
        else:
            self._vx = 0.0
        self._last_pos = point

        # Шар отстаёт от указателя: чем быстрее движение, тем сильнее наклон.
        target = max(-self.MAX_ANGLE, min(self.MAX_ANGLE, -self._vx * 0.0016))
        target += 0.045 * math.sin(now * 2.3)
        force = (target - self._angle) * 130.0 - self._omega * 15.0
        self._omega += force * dt
        self._angle += self._omega * dt
        self._angle = max(-self.MAX_ANGLE, min(self.MAX_ANGLE, self._angle))
        self.update()

    def _hide_ball(self) -> None:
        self._last_pos = None
        self._last_time = 0.0
        self._vx = 0.0
        if self.isVisible():
            self.hide()

    # ------------------------------------------------------------- отрисовка
    def _pivot(self) -> QPointF:
        return QPointF(self.WIDTH / 2.0, self.PIVOT_Y)

    def _ball_center(self) -> QPointF:
        pivot = self._pivot()
        sign = -1.0 if self._flip else 1.0
        return QPointF(
            pivot.x() + math.sin(self._angle) * self.STRING,
            pivot.y() + sign * math.cos(self._angle) * self.STRING,
        )

    def paintEvent(self, event):  # noqa: N802
        if not self._enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            center = self._ball_center()
            pivot = self._pivot()

            # Нитка от указателя к шапке шара.
            painter.setPen(QPen(QColor(210, 220, 232, 210), 1.2))
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(pivot, center)

            # Шапочка с петелькой.
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(CAP_COLOR))
            painter.drawRoundedRect(
                QRectF(center.x() - 2.6, center.y() - self.RADIUS - 2.4, 5.2, 4.0),
                1.4,
                1.4,
            )

            # Сам шар: объёмный градиент с бликом.
            gradient = QRadialGradient(
                QPointF(center.x() - 2.6, center.y() - 3.0),
                self.RADIUS * 1.9,
            )
            gradient.setColorAt(0.0, QColor(BAUBLE_HIGHLIGHT))
            gradient.setColorAt(0.35, QColor(BAUBLE_MAIN))
            gradient.setColorAt(1.0, QColor(BAUBLE_DARK))
            painter.setPen(QPen(QColor(255, 255, 255, 120), 0.8))
            painter.setBrush(gradient)
            painter.drawEllipse(center, self.RADIUS, self.RADIUS)

            # Блик и тонкое кольцо — шар не выглядит плоским.
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 215))
            painter.drawEllipse(
                QPointF(center.x() - 2.8, center.y() - 3.2), 2.0, 2.2
            )
            band = QPainterPath()
            band.addEllipse(center, self.RADIUS * 0.78, self.RADIUS * 0.78)
            painter.setPen(QPen(QColor(255, 255, 255, 70), 3.2))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(band)
        finally:
            painter.end()
