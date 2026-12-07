"""Гирлянда по верхнему краю главного окна.

Украшение живёт отдельным прозрачным слоем поверх окна: лампочки висят на
проводе лёгкими волнами и мигают «бегущей волной». Слой не ловит мышь, так
что кнопки и меню под ним работают как обычно.

Режим хранится в таблице ``settings`` под ключом ``ui_ny_garland`` и
переключается в «Администратор → Оформление».
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from app.ui_qt.theme import Theme

#: Палитра лампочек: тёплые и холодные по кругу.
BULB_COLORS = (
    "#E23E3E",  # красная
    "#F2C94C",  # жёлтая
    "#34C759",  # зелёная
    "#4A90E2",  # синяя
    "#E86AA6",  # розовая
    "#36C7C7",  # бирюзовая
)


class GarlandOverlay(QWidget):
    """Прозрачный слой с гирляндой вдоль верхней кромки окна."""

    FRAME_MS = 110

    #: Высота слоя: провод с провисом и лампочки.
    HEIGHT = 34

    #: Шаг между «крючками», от которых провод провисает.
    ANCHOR_STEP = 260.0

    #: Насколько глубоко провод провисает между крючками.
    SAG = 13.0

    #: Минимальный и максимальный шаг между лампочками.
    BULB_STEP = 46.0

    def __init__(self, parent: QWidget | None = None, enabled: bool = True):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(self.HEIGHT)
        self._enabled = bool(enabled)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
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
            self.place()
            if self.isVisible() and not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self.hide()

    def place(self) -> None:
        """Растягивает гирлянду по верхнему краю родительского окна."""
        parent = self.parentWidget()
        if parent is None:
            return
        self.setGeometry(0, 0, max(1, parent.width()), self.HEIGHT)
        if self._enabled and parent.isVisible():
            self.show()
            self.raise_()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._enabled and not self._timer.isActive():
            self._timer.start()
        self.raise_()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        self._phase += self.FRAME_MS / 1000.0
        self.update()

    # ------------------------------------------------------------- отрисовка
    def _wire_y(self, x: float) -> float:
        """Высота провода в точке ``x``: дуги между крючками."""
        step = self.ANCHOR_STEP
        if step <= 0:
            return 10.0
        offset = math.fmod(max(0.0, x), step)
        return 9.0 + self.SAG * math.sin(math.pi * offset / step)

    def paintEvent(self, event):  # noqa: N802
        if not self._enabled:
            return
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            dark = Theme.is_dark()

            # Провод: тонкая дуга, заметная и на светлом, и на тёмном фоне.
            wire = QPainterPath()
            steps = max(24, int(width / 8.0))
            for index in range(steps + 1):
                x = width * index / steps
                y = self._wire_y(x)
                if index == 0:
                    wire.moveTo(QPointF(x, y))
                else:
                    wire.lineTo(QPointF(x, y))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(
                QPen(
                    QColor(120, 142, 120, 200) if not dark
                    else QColor(150, 175, 150, 190),
                    1.4,
                )
            )
            painter.drawPath(wire)

            # Лампочки вдоль провода.
            count = max(4, int(width / self.BULB_STEP))
            spacing = width / float(count)
            for index in range(count):
                x = spacing * (index + 0.5)
                y = self._wire_y(x) + 1.5
                brightness = 0.5 + 0.5 * math.sin(
                    self._phase * 2.1 - index * 0.65
                )
                brightness = max(0.22, brightness)
                color = QColor(BULB_COLORS[index % len(BULB_COLORS)])

                # Ореол вокруг лампочки.
                glow = QColor(color)
                glow.setAlpha(int(30 + 105 * brightness))
                gradient = QRadialGradient(QPointF(x, y + 4.0), 12.0)
                gradient.setColorAt(0.0, glow)
                glow_edge = QColor(color)
                glow_edge.setAlpha(0)
                gradient.setColorAt(1.0, glow_edge)
                painter.setPen(Qt.NoPen)
                painter.setBrush(gradient)
                painter.drawEllipse(QPointF(x, y + 4.0), 12.0, 12.0)

                # Патрон.
                painter.setBrush(QColor("#66707A"))
                painter.drawRoundedRect(
                    QRectF(x - 2.4, y + 1.0, 4.8, 4.6), 1.4, 1.4
                )

                # Сама лампочка: яркая или притушенная, по фазе волны.
                lit = QColor(color)
                lit.setAlpha(int(150 + 105 * brightness))
                painter.setBrush(lit)
                painter.setPen(QPen(QColor(255, 255, 255, 100), 0.7))
                painter.drawEllipse(
                    QPointF(x, y + 8.0), 4.2, 4.8
                )
                # Блик.
                painter.setPen(Qt.NoPen)
                highlight = QColor(255, 255, 255)
                highlight.setAlpha(int(70 + 110 * brightness))
                painter.setBrush(highlight)
                painter.drawEllipse(QPointF(x - 1.2, y + 6.4), 1.3, 1.5)
        finally:
            painter.end()
