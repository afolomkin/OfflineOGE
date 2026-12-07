"""Гирлянда по верхнему краю главного окна.

Украшение живёт отдельным прозрачным слоем поверх окна: еловая веточка
провисает лёгкими дугами с привязкой к границе сайдбара, а каплевидные
лампочки переливаются «бегущей волной» и мягким свечением. Слой не ловит
мышь, так что кнопки и меню под ним работают как обычно.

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
    "#E63E3E",  # красная
    "#F6C945",  # тёплая золотая
    "#34C759",  # изумрудная
    "#4A90E2",  # сапфировая
    "#EC6AA8",  # розовая
    "#38D0D0",  # бирюзовая
)


class GarlandOverlay(QWidget):
    """Прозрачный слой с еловой гирляндой вдоль верхней кромки окна."""

    FRAME_MS = 100

    #: Высота слоя: веточка с провисом, лампочки и мягкое свечение.
    HEIGHT = 38

    #: Шаг между «крючками» в рабочей части окна.
    ANCHOR_STEP = 260.0

    #: Насколько глубоко гирлянда провисает между крючками.
    SAG = 12.0

    #: Шаг между лампочками.
    BULB_STEP = 44.0

    def __init__(
        self,
        parent: QWidget | None = None,
        enabled: bool = True,
        sidebar: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(self.HEIGHT)
        self._enabled = bool(enabled)
        self._sidebar = sidebar
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
            self._timer.start()

    # ------------------------------------------------------------- состояние
    def enabled(self) -> bool:
        return self._enabled

    def set_sidebar(self, sidebar: QWidget | None) -> None:
        """Привязывает точку подвеса к границе левого меню."""
        self._sidebar = sidebar
        self.update()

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

    # ------------------------------------------------------------- геометрия
    def _seam_x(self, width: int) -> float:
        sidebar = self._sidebar
        if (
            sidebar is not None
            and sidebar.isVisible()
            and 40 <= sidebar.width() < width - 100
        ):
            return float(sidebar.width())
        return 0.0

    def _wire_y(self, x: float, seam: float, width: int) -> float:
        """Высота провода в точке ``x``: отдельная дуга над меню и равные дуги над полем."""
        if seam > 0.0 and x <= seam:
            t = max(0.0, min(1.0, x / seam))
            return 7.5 + (self.SAG * 0.72) * math.sin(math.pi * t)

        span_x = max(0.0, x - seam)
        content_w = max(80.0, float(width) - seam)
        arches = max(1, round(content_w / self.ANCHOR_STEP))
        step = content_w / float(arches)
        offset = math.fmod(span_x, step)
        if abs(span_x - content_w) < 0.5:
            offset = step
        return 7.5 + self.SAG * math.sin(math.pi * offset / step)

    # ------------------------------------------------------------- отрисовка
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
            seam = self._seam_x(width)

            # Тёмная основа провода и мягкие иголки еловой гирлянды.
            wire = QPainterPath()
            steps = max(32, int(width / 8.0))
            for index in range(steps + 1):
                x = width * index / steps
                y = self._wire_y(x, seam, width)
                if index == 0:
                    wire.moveTo(QPointF(x, y))
                else:
                    wire.lineTo(QPointF(x, y))

            needle_dark = QColor("#1F5A36") if not dark else QColor("#194D2E")
            needle_light = QColor("#2F7D4E") if not dark else QColor("#2B7449")
            needle_step = 7.5
            needle_count = max(8, int(width / needle_step))
            painter.setPen(QPen(needle_dark, 1.5, Qt.SolidLine, Qt.RoundCap))
            for index in range(needle_count):
                nx = (index + 0.5) * (width / float(needle_count))
                ny = self._wire_y(nx, seam, width)
                spread = 4.5 + (index % 3) * 1.1
                tilt = -0.35 if index % 2 == 0 else 0.35
                painter.drawLine(
                    QPointF(nx, ny),
                    QPointF(nx + tilt * 5.0, ny - spread * 0.65),
                )
                painter.drawLine(
                    QPointF(nx, ny),
                    QPointF(nx - tilt * 4.5, ny + spread * 0.80),
                )

            painter.setPen(QPen(needle_light, 1.1, Qt.SolidLine, Qt.RoundCap))
            for index in range(0, needle_count, 2):
                nx = (index + 0.5) * (width / float(needle_count))
                ny = self._wire_y(nx, seam, width)
                painter.drawLine(QPointF(nx, ny), QPointF(nx + 2.5, ny + 4.2))

            painter.setBrush(Qt.NoBrush)
            painter.setPen(
                QPen(
                    QColor(34, 72, 46, 220) if not dark else QColor(42, 92, 60, 220),
                    2.0,
                    Qt.SolidLine,
                    Qt.RoundCap,
                )
            )
            painter.drawPath(wire)

            # Красные декоративные ягодки между лампочками.
            painter.setPen(Qt.NoPen)
            berry_step = self.BULB_STEP * 2.0
            berry_count = max(2, int(width / berry_step))
            for index in range(berry_count):
                bx = (index + 0.25) * (width / float(berry_count))
                by = self._wire_y(bx, seam, width) + 1.0
                painter.setBrush(QColor("#C62828"))
                painter.drawEllipse(QPointF(bx - 1.6, by), 1.8, 1.8)
                painter.drawEllipse(QPointF(bx + 1.6, by + 1.0), 1.7, 1.7)

            # Каплевидные лампочки вдоль гирлянды.
            count = max(4, int(width / self.BULB_STEP))
            spacing = width / float(count)
            for index in range(count):
                x = spacing * (index + 0.5)
                y = self._wire_y(x, seam, width) + 1.2
                brightness = 0.5 + 0.5 * math.sin(self._phase * 2.2 - index * 0.65)
                brightness = max(0.24, brightness)
                color = QColor(BULB_COLORS[index % len(BULB_COLORS)])

                # Многослойное свечение вокруг лампочки.
                halo_r = 15.0 if dark else 12.0
                glow = QColor(color)
                glow.setAlpha(int((48 if dark else 28) + (125 if dark else 95) * brightness))
                gradient = QRadialGradient(QPointF(x, y + 8.5), halo_r)
                gradient.setColorAt(0.0, glow)
                glow_edge = QColor(color)
                glow_edge.setAlpha(0)
                gradient.setColorAt(1.0, glow_edge)
                painter.setPen(Qt.NoPen)
                painter.setBrush(gradient)
                painter.drawEllipse(QPointF(x, y + 8.5), halo_r, halo_r)

                # Золотистый/латунный патрон.
                painter.setBrush(QColor("#5C6670"))
                painter.drawRoundedRect(QRectF(x - 2.3, y + 0.6, 4.6, 4.4), 1.4, 1.4)
                painter.setBrush(QColor("#B69249"))
                painter.drawRect(QRectF(x - 2.5, y + 3.6, 5.0, 1.3))

                # Каплевидная форма лампочки.
                bulb = QPainterPath()
                bulb.moveTo(x - 2.2, y + 4.8)
                bulb.cubicTo(x - 5.0, y + 7.6, x - 4.4, y + 13.4, x, y + 14.2)
                bulb.cubicTo(x + 4.4, y + 13.4, x + 5.0, y + 7.6, x + 2.2, y + 4.8)
                bulb.closeSubpath()

                lit = QColor(color)
                lit.setAlpha(int(155 + 100 * brightness))
                painter.setBrush(lit)
                painter.setPen(QPen(QColor(255, 255, 255, 115), 0.7))
                painter.drawPath(bulb)

                # Тёплое ядро и блик стекла.
                painter.setPen(Qt.NoPen)
                core = QColor(255, 252, 230, int(90 + 140 * brightness))
                painter.setBrush(core)
                painter.drawEllipse(QPointF(x, y + 9.2), 1.7, 2.3)
                painter.setBrush(QColor(255, 255, 255, int(90 + 115 * brightness)))
                painter.drawEllipse(QPointF(x - 1.3, y + 7.4), 1.0, 1.6)
        finally:
            painter.end()
