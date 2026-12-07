"""Праздничное оформление экрана результата теста.

* маленькая фигурка в шапке результата: Дед Мороз с подарком на хорошую
  оценку или сочувствующий снеговик, если результат низкий;
* конфетти, которое падает несколько секунд после сдачи на «5».

Оба элемента прозрачны для мыши. Режим хранится в ``settings`` под ключом
``ui_ny_result`` и переключается в «Администратор → Оформление».
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

CONFETTI_COLORS = (
    "#E23E3E",
    "#F2C94C",
    "#4A90E2",
    "#34C759",
    "#E86AA6",
    "#36C7C7",
    "#F2994A",
    "#9B51E0",
)


class FestiveFigure(QWidget):
    """Маленький Дед Мороз или снеговик для шапки результата."""

    FRAME_MS = 90

    WIDTH = 70
    HEIGHT = 86

    def __init__(self, kind: str = "santa", parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._kind = "snowman" if kind == "snowman" else "santa"
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)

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

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            painter.scale(self.width() / 70.0, self.height() / 86.0)
            if self._kind == "snowman":
                self._paint_snowman(painter)
            else:
                self._paint_santa(painter)
        finally:
            painter.end()

    # ------------------------------------------------------------------ Дед
    def _paint_santa(self, painter: QPainter) -> None:
        red = QColor("#D62F2F")
        red_dark = QColor("#A61F1F")
        fur = QColor("#FFFFFF")
        skin = QColor("#F7D3AF")
        boot = QColor("#5E1010")
        gold = QColor("#E9B949")

        # Мягкая тень.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(30, 55, 95, 34))
        painter.drawEllipse(QPointF(36.0, 82.0), 24.0, 4.5)

        # Ноги и валенки.
        painter.setPen(QPen(red_dark, 7.0, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(31.0, 66.0), QPointF(29.0, 77.0))
        painter.drawLine(QPointF(41.0, 66.0), QPointF(43.0, 77.0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(boot)
        painter.drawRoundedRect(QRectF(23.0, 75.0, 13.0, 7.0), 3.5, 3.5)
        painter.drawRoundedRect(QRectF(38.0, 75.0, 13.0, 7.0), 3.5, 3.5)

        # Шуба.
        coat = QPainterPath()
        coat.moveTo(26.0, 40.0)
        coat.quadTo(23.0, 56.0, 24.0, 68.0)
        coat.quadTo(36.0, 73.0, 48.0, 68.0)
        coat.quadTo(49.0, 56.0, 46.0, 40.0)
        coat.quadTo(36.0, 34.0, 26.0, 40.0)
        coat.closeSubpath()
        grad = QLinearGradient(24.0, 0.0, 48.0, 0.0)
        grad.setColorAt(0.0, red_dark)
        grad.setColorAt(0.5, QColor("#EC4B4B"))
        grad.setColorAt(1.0, red_dark)
        painter.setBrush(grad)
        painter.drawPath(coat)

        # Опушка и пояс.
        painter.setBrush(fur)
        painter.drawRoundedRect(QRectF(24.0, 64.0, 24.0, 6.0), 3.0, 3.0)
        painter.setBrush(QColor("#701414"))
        painter.drawRect(QRectF(25.0, 55.0, 22.0, 4.5))
        painter.setBrush(gold)
        painter.drawRect(QRectF(33.0, 54.0, 6.0, 6.5))

        # Руки.
        wave = math.sin(self._phase * 2.0) * 4.0
        painter.setPen(QPen(red, 5.0, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(27.0, 44.0), QPointF(19.0, 58.0))
        painter.drawLine(QPointF(45.0, 44.0), QPointF(53.0, 52.0 + wave))
        painter.setPen(Qt.NoPen)
        painter.setBrush(fur)
        painter.drawEllipse(QPointF(18.0, 59.0), 3.4, 3.0)
        painter.drawEllipse(QPointF(54.0, 52.0 + wave), 3.4, 3.0)

        # Голова и борода.
        painter.setBrush(skin)
        painter.drawEllipse(QPointF(36.0, 28.0), 10.0, 10.0)
        beard = QPainterPath()
        beard.moveTo(27.0, 31.0)
        beard.cubicTo(25.0, 42.0, 31.0, 50.0, 36.0, 51.0)
        beard.cubicTo(41.0, 50.0, 47.0, 42.0, 45.0, 31.0)
        beard.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(beard)

        painter.setBrush(QColor("#3A3540"))
        painter.drawEllipse(QPointF(32.5, 25.5), 1.3, 1.4)
        painter.drawEllipse(QPointF(39.5, 25.5), 1.3, 1.4)
        painter.setBrush(QColor("#E9A17A"))
        painter.drawEllipse(QPointF(36.0, 29.0), 2.2, 1.9)
        painter.setBrush(fur)
        painter.drawEllipse(QPointF(32.0, 32.0), 4.0, 2.2)
        painter.drawEllipse(QPointF(40.0, 32.0), 4.0, 2.2)

        # Шапка.
        painter.setBrush(red)
        hat = QPainterPath()
        hat.moveTo(26.0, 20.0)
        hat.quadTo(28.0, 10.0, 37.0, 8.0)
        hat.quadTo(45.0, 10.0, 46.0, 20.0)
        hat.closeSubpath()
        painter.drawPath(hat)
        painter.setBrush(fur)
        painter.drawRoundedRect(QRectF(25.0, 17.0, 22.0, 5.0), 2.5, 2.5)
        pom = 44.0 + math.sin(self._phase * 1.6) * 1.4
        painter.drawEllipse(QPointF(pom, 7.0), 3.6, 3.6)

        # Подарок в руке.
        painter.setBrush(QColor("#2F80ED"))
        painter.drawRoundedRect(QRectF(52.0, 60.0, 15.0, 14.0), 2.5, 2.5)
        painter.setBrush(QColor("#F2C94C"))
        painter.drawRect(QRectF(58.0, 60.0, 3.0, 14.0))
        painter.drawRect(QRectF(52.0, 65.0, 15.0, 3.0))

    # -------------------------------------------------------------- Снеговик
    def _paint_snowman(self, painter: QPainter) -> None:
        white = QColor(255, 255, 255)
        shade = QColor(214, 228, 247)
        coal = QColor("#3A3540")

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(30, 55, 95, 30))
        painter.drawEllipse(QPointF(36.0, 82.0), 25.0, 4.0)

        # Три шара.
        base = QRadialGradient(QPointF(30.0, 62.0), 24.0)
        base.setColorAt(0.0, white)
        base.setColorAt(1.0, shade)
        painter.setBrush(base)
        painter.drawEllipse(QPointF(36.0, 68.0), 20.0, 15.0)

        mid = QRadialGradient(QPointF(30.0, 42.0), 20.0)
        mid.setColorAt(0.0, white)
        mid.setColorAt(1.0, shade)
        painter.setBrush(mid)
        painter.drawEllipse(QPointF(36.0, 48.0), 14.5, 13.0)

        head = QRadialGradient(QPointF(31.0, 26.0), 16.0)
        head.setColorAt(0.0, white)
        head.setColorAt(1.0, shade)
        painter.setBrush(head)
        painter.drawEllipse(QPointF(36.0, 30.0), 10.5, 10.0)

        # Руки-веточки, слегка опущены.
        painter.setPen(QPen(QColor("#8A5A2B"), 2.4, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(23.0, 44.0), QPointF(12.0, 54.0))
        painter.drawLine(QPointF(49.0, 44.0), QPointF(60.0, 54.0))
        painter.drawLine(QPointF(12.0, 54.0), QPointF(10.0, 49.0))
        painter.drawLine(QPointF(60.0, 54.0), QPointF(62.0, 49.0))

        # Глаза, нос-морковка, грустный рот.
        painter.setPen(Qt.NoPen)
        painter.setBrush(coal)
        painter.drawEllipse(QPointF(32.5, 27.5), 1.5, 1.6)
        painter.drawEllipse(QPointF(39.5, 27.5), 1.5, 1.6)
        painter.setBrush(QColor("#F2994A"))
        nose = QPainterPath()
        nose.moveTo(36.0, 30.0)
        nose.lineTo(43.0, 32.0)
        nose.lineTo(36.0, 33.2)
        nose.closeSubpath()
        painter.drawPath(nose)

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(coal, 1.4, Qt.SolidLine, Qt.RoundCap))
        sad = QPainterPath()
        sad.moveTo(32.0, 36.0)
        sad.quadTo(36.0, 33.0, 40.0, 36.0)
        painter.drawPath(sad)

        # Пуговицы и ведро на голове.
        painter.setPen(Qt.NoPen)
        painter.setBrush(coal)
        for y in (44.0, 49.0, 54.0):
            painter.drawEllipse(QPointF(36.0, y), 1.5, 1.5)

        painter.setBrush(QColor("#66707A"))
        painter.drawRoundedRect(QRectF(29.0, 15.0, 14.0, 4.0), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(31.0, 18.0, 10.0, 5.0), 1.2, 1.2)

        # Снежинки вокруг.
        for index, (x, y) in enumerate(((14.0, 24.0), (60.0, 30.0), (56.0, 14.0))):
            alpha = 70 + int(90 * abs(math.sin(self._phase * 1.2 + index)))
            flake = QColor(255, 255, 255, min(180, alpha))
            painter.setBrush(flake)
            painter.drawEllipse(QPointF(x, y), 1.6, 1.6)


class ConfettiOverlay(QWidget):
    """Короткий салют конфетти поверх экрана результата."""

    FRAME_MS = 33
    DURATION_MS = 3600
    COUNT = 90

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._elapsed = 0.0
        self._particles: list[dict] = []
        self._rng = random.Random(20260101)
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        """Запускает салют; повторный вызов начинает заново."""
        parent = self.parentWidget()
        width = parent.width() if parent is not None else self.width()
        height = parent.height() if parent is not None else self.height()
        if parent is not None:
            self.setGeometry(0, 0, width, height)
        self._elapsed = 0.0
        self._particles = []
        for _ in range(self.COUNT):
            self._particles.append(
                {
                    "x": self._rng.uniform(0.0, max(1.0, float(width))),
                    "y": self._rng.uniform(-height * 0.9, -8.0),
                    "vx": self._rng.uniform(-26.0, 26.0),
                    "vy": self._rng.uniform(95.0, 190.0),
                    "size": self._rng.uniform(4.0, 8.5),
                    "angle": self._rng.uniform(0.0, math.pi),
                    "spin": self._rng.uniform(-3.2, 3.2),
                    "color": QColor(self._rng.choice(CONFETTI_COLORS)),
                }
            )
        self.show()
        self.raise_()
        self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        dt = self.FRAME_MS / 1000.0
        self._elapsed += dt * 1000.0
        height = float(self.height())
        for particle in self._particles:
            particle["vy"] += 46.0 * dt
            particle["x"] += particle["vx"] * dt
            particle["y"] += particle["vy"] * dt
            particle["angle"] += particle["spin"] * dt
            if particle["y"] > height + 20.0:
                particle["y"] = -20.0
                particle["vy"] = 95.0
        self.update()
        if self._elapsed >= self.DURATION_MS:
            self._timer.stop()
            self.hide()

    def paintEvent(self, event):  # noqa: N802
        if not self._particles:
            return
        # К концу салюта конфетти становится прозрачнее.
        progress = min(1.0, self._elapsed / float(self.DURATION_MS))
        fade = 1.0
        if progress > 0.65:
            fade = max(0.0, 1.0 - (progress - 0.65) / 0.35)
        if fade <= 0.0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        try:
            for particle in self._particles:
                color = QColor(particle["color"])
                color.setAlpha(int(235 * fade))
                painter.setBrush(color)
                painter.save()
                painter.translate(particle["x"], particle["y"])
                painter.rotate(math.degrees(particle["angle"]))
                size = particle["size"]
                painter.drawRoundedRect(
                    QRectF(-size * 0.5, -size * 0.28, size, size * 0.56),
                    1.6,
                    1.6,
                )
                painter.restore()
        finally:
            painter.end()
