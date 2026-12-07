"""Ёлка достижений для кабинета «Мой прогресс».

Рисуется вектором: три яруса, ствол, снег и шарики. Число шариков равно
количеству полученных достижений (не больше двенадцати), а звезда на
макушке загорается, когда собраны все. Снежинки и огоньки живут на таймере
только пока виджет виден.

Настройка ``ui_ny_tree`` общая для всей сети и переключается в
«Администратор → Оформление».
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from app.ui_qt.theme import Theme

#: Цвета шариков-достижений.
ORNAMENT_COLORS = (
    "#E23E3E",
    "#F2C94C",
    "#4A90E2",
    "#34C759",
    "#E86AA6",
    "#36C7C7",
    "#F2994A",
    "#9B51E0",
)

#: Позиции шариков в логической системе координат 200×230.
ORNAMENT_SPOTS = (
    (100.0, 72.0),
    (84.0, 86.0),
    (116.0, 86.0),
    (74.0, 112.0),
    (100.0, 104.0),
    (126.0, 112.0),
    (88.0, 136.0),
    (112.0, 136.0),
    (56.0, 158.0),
    (84.0, 150.0),
    (116.0, 150.0),
    (144.0, 158.0),
)

#: Снежинки: (x, y, скорость, радиус).
FLAKES = (
    (24.0, 40.0, 10.0, 1.6),
    (58.0, 130.0, 8.0, 1.2),
    (142.0, 60.0, 9.0, 1.4),
    (176.0, 150.0, 11.0, 1.8),
    (34.0, 186.0, 7.0, 1.2),
    (166.0, 18.0, 8.0, 1.5),
    (12.0, 96.0, 9.0, 1.3),
    (188.0, 108.0, 7.0, 1.1),
    (92.0, 198.0, 10.0, 1.4),
)


class NewYearTreeWidget(QWidget):
    """Ёлка с шариками по числу достижений и мигающими огоньками."""

    FRAME_MS = 90

    DESIGN_WIDTH = 200.0
    DESIGN_HEIGHT = 230.0

    def __init__(
        self,
        earned: int = 0,
        total: int = 0,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setMinimumSize(200, 230)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._earned = max(0, int(earned))
        self._total = max(0, int(total))
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)

    # ------------------------------------------------------------- состояние
    def set_progress(self, earned: int, total: int) -> None:
        self._earned = max(0, int(earned))
        self._total = max(0, int(total))
        self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        self._phase += self.FRAME_MS / 1000.0
        self.update()

    # ------------------------------------------------------------- отрисовка
    def paintEvent(self, event):  # noqa: N802
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return
        scale = min(width / self.DESIGN_WIDTH, height / self.DESIGN_HEIGHT)
        dx = (width - self.DESIGN_WIDTH * scale) / 2.0
        dy = (height - self.DESIGN_HEIGHT * scale) / 2.0

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            painter.translate(dx, dy)
            painter.scale(scale, scale)
            self._paint_tree(painter)
        finally:
            painter.end()

    def _paint_tree(self, painter: QPainter) -> None:
        dark = Theme.is_dark()

        # Мягкое свечение вокруг ёлки — «праздничный» фон без картинки.
        glow = QRadialGradient(QPointF(100.0, 128.0), 110.0)
        glow.setColorAt(0.0, QColor(255, 236, 170, 34))
        glow.setColorAt(1.0, QColor(255, 236, 170, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(100.0, 128.0), 110.0, 110.0)

        # Снег под ёлкой.
        snow = QLinearGradient(0.0, 214.0, 0.0, 232.0)
        snow.setColorAt(0.0, QColor(255, 255, 255))
        snow.setColorAt(1.0, QColor(214, 228, 247) if not dark else QColor(196, 212, 236))
        painter.setBrush(snow)
        painter.drawEllipse(QPointF(100.0, 222.0), 82.0, 12.0)
        painter.setBrush(QColor(28, 52, 92, 30))
        painter.drawEllipse(QPointF(100.0, 228.0), 70.0, 7.0)

        # Ствол.
        painter.setBrush(QColor("#8A5A2B"))
        painter.drawRoundedRect(QRectF(92.0, 196.0, 16.0, 26.0), 4.0, 4.0)

        # Три яруса: тёмная зелень с бликом по центру.
        tiers = (
            (24.0, 58.0, 142.0, 98.0),
            (62.0, 44.0, 156.0, 152.0),
            (106.0, 28.0, 172.0, 204.0),
        )
        for top, left, right, bottom in tiers:
            path = QPainterPath()
            path.moveTo(100.0, top)
            path.quadTo(left + 6.0, (top + bottom) / 2.0, left, bottom)
            path.quadTo(100.0, bottom + 8.0, right, bottom)
            path.quadTo(right - 6.0, (top + bottom) / 2.0, 100.0, top)
            path.closeSubpath()
            tier_grad = QLinearGradient(0.0, top, 0.0, bottom)
            tier_grad.setColorAt(0.0, QColor("#2E7D46") if not dark else QColor("#276440"))
            tier_grad.setColorAt(0.55, QColor("#1F6B3A") if not dark else QColor("#1D5533"))
            tier_grad.setColorAt(1.0, QColor("#14512B") if not dark else QColor("#123F26"))
            painter.setPen(Qt.NoPen)
            painter.setBrush(tier_grad)
            painter.drawPath(path)

            # Снежная кромка на нижней ветке яруса.
            rim = QPainterPath()
            rim.moveTo(left + 2.0, bottom)
            rim.quadTo(100.0, bottom + 7.0, right - 2.0, bottom)
            rim.lineTo(right - 8.0, bottom - 4.0)
            rim.quadTo(100.0, bottom + 1.0, left + 8.0, bottom - 4.0)
            rim.closeSubpath()
            rim_color = QColor(255, 255, 255, 210)
            painter.setBrush(rim_color)
            painter.drawPath(rim)

        # Гирлянда-огоньки: по три нитки на ярусах, мигают волной.
        light_rows = (86.0, 140.0, 192.0)
        for row_index, y in enumerate(light_rows):
            half = 14.0 + row_index * 12.0
            count = 5 + row_index
            for index in range(count):
                t = index / (count - 1.0)
                x = 100.0 - half - (10.0 + row_index * 6.0) * (t - 0.5) * 2.0
                phase = self._phase * 2.2 - index * 0.8 - row_index * 1.1
                brightness = max(0.2, 0.5 + 0.5 * math.sin(phase))
                color = QColor(ORNAMENT_COLORS[(index + row_index) % len(ORNAMENT_COLORS)])
                halo = QColor(color)
                halo.setAlpha(int(20 + 90 * brightness))
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(x, y), 5.2, 5.2)
                lit = QColor(color)
                lit.setAlpha(int(150 + 105 * brightness))
                painter.setBrush(lit)
                painter.drawEllipse(QPointF(x, y), 1.9, 1.9)

        # Шарики — достижения. Больше двенадцати не рисуем: иначе каша.
        earned = min(self._earned, len(ORNAMENT_SPOTS))
        for index, (x, y) in enumerate(ORNAMENT_SPOTS[:earned]):
            color = QColor(ORNAMENT_COLORS[index % len(ORNAMENT_COLORS)])
            shine = QRadialGradient(QPointF(x - 1.6, y - 2.0), 7.0)
            shine.setColorAt(0.0, QColor(255, 255, 255, 235))
            shine.setColorAt(0.35, color)
            darker = QColor(color)
            darker = darker.darker(135)
            shine.setColorAt(1.0, darker)
            painter.setPen(QPen(QColor(255, 255, 255, 90), 0.8))
            painter.setBrush(shine)
            painter.drawEllipse(QPointF(x, y), 5.6, 5.6)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 210))
            painter.drawEllipse(QPointF(x - 1.8, y - 2.2), 1.4, 1.4)

        # Звезда: золотая, когда собраны все достижения, иначе приглушённая.
        complete = self._total > 0 and self._earned >= self._total
        star_path = QPainterPath()
        points = []
        for index in range(10):
            angle = -math.pi / 2.0 + index * math.pi / 5.0
            radius = 11.0 if index % 2 == 0 else 4.6
            points.append(
                QPointF(100.0 + radius * math.cos(angle), 14.0 + radius * math.sin(angle))
            )
        star_path.addPolygon(QPolygonF(points))
        star_path.closeSubpath()
        if complete:
            pulse = 0.72 + 0.28 * abs(math.sin(self._phase * 1.7))
            star_color = QColor("#F6C445")
            halo = QColor(246, 196, 69, int(70 * pulse))
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(100.0, 14.0), 19.0, 19.0)
            painter.setBrush(star_color)
            painter.setPen(QPen(QColor("#FFF3C4"), 1.0))
        else:
            star_color = QColor("#C9CFD6") if not dark else QColor("#7C8794")
            painter.setBrush(star_color)
            painter.setPen(QPen(QColor(255, 255, 255, 70), 0.8))
        painter.drawPath(star_path)
        painter.setPen(Qt.NoPen)

        # Снежинки внутри картинки.
        for index, (x, y, speed, radius) in enumerate(FLAKES):
            yy = 8.0 + math.fmod(y + self._phase * speed, 214.0)
            alpha = 90 + int(90 * abs(math.sin(self._phase * 0.9 + index)))
            flake = QColor(255, 255, 255, min(200, alpha))
            painter.setBrush(flake)
            painter.drawEllipse(QPointF(x, yy), radius, radius)
