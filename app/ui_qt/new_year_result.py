"""Праздничное оформление экрана результата теста.

* маленькая фигурка в шапке результата:
  - на «5» — Дед Мороз с подарком и звездой;
  - на «4» — Дед Мороз с праздничным флажком;
  - на «3» — уютный снеговик в шарфе с кружкой горячего какао;
  - на «2» и ниже — сочувствующий снеговик в ведёрке и тёплом шарфе;
* салют из звёздочек, снежинок и конфетти после сдачи на «5».

Оба элемента прозрачны для мыши. Режим хранится в ``settings`` под ключом
``ui_ny_result`` и переключается в «Администратор → Оформление».
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from app.ui_qt.new_year_art import (
    draw_santa_standing,
    draw_snowflake,
    draw_snowman,
    draw_sparkle_star,
)
from app.ui_qt.theme import Theme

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

#: Карта допустимых режимов фигурки к параметрам рисования.
_FIGURE_SPECS = {
    "santa": ("santa", "gift"),
    "santa_5": ("santa", "gift"),
    "santa_4": ("santa", "flag"),
    "snowman_4": ("snowman", "cheer"),
    "snowman_3": ("snowman", "cocoa"),
    "snowman_2": ("snowman", "sad"),
    "snowman": ("snowman", "sad"),
}


class FestiveFigure(QWidget):
    """Новогодний персонаж для шапки экрана результата."""

    FRAME_MS = 80

    WIDTH = 74
    HEIGHT = 90

    def __init__(self, kind: str = "santa", parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._kind = kind if kind in _FIGURE_SPECS else "santa"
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
            painter.scale(self.width() / 74.0, self.height() / 90.0)
            actor, mood = _FIGURE_SPECS[self._kind]
            if actor == "snowman":
                draw_snowman(
                    painter,
                    36.0,
                    84.0,
                    70.0,
                    mood=mood,
                    phase=self._phase,
                    scarf_color=QColor(Theme.PRIMARY),
                )
            else:
                draw_santa_standing(
                    painter,
                    33.0,
                    84.0,
                    72.0,
                    facing=1,
                    pose=mood,
                    phase=self._phase,
                )

            # Лёгкие искрящиеся снежинки вокруг.
            flake_col = QColor(255, 255, 255) if Theme.is_dark() else QColor(145, 192, 238)
            for index, (fx, fy, fr) in enumerate(((11.0, 20.0, 2.2), (62.0, 16.0, 2.5), (64.0, 40.0, 1.8))):
                alpha = 80 + int(115 * abs(math.sin(self._phase * 1.4 + index * 1.1)))
                col = QColor(flake_col)
                col.setAlpha(min(215, alpha))
                draw_snowflake(
                    painter,
                    QPointF(fx, fy),
                    fr * 1.6,
                    col,
                    angle=self._phase * 0.5 + index,
                    line_width=0.9,
                )
        finally:
            painter.end()


class ConfettiOverlay(QWidget):
    """Праздничный салют из звёздочек, снежинок и конфетти поверх результата."""

    FRAME_MS = 33
    DURATION_MS = 3900
    COUNT = 96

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
        for idx in range(self.COUNT):
            kind = "star" if idx % 5 == 0 else ("flake" if idx % 7 == 0 else "ribbon")
            self._particles.append(
                {
                    "kind": kind,
                    "x": self._rng.uniform(0.0, max(1.0, float(width))),
                    "y": self._rng.uniform(-height * 0.75, -8.0),
                    "vx": self._rng.uniform(-34.0, 34.0),
                    "vy": self._rng.uniform(100.0, 200.0),
                    "sway_phase": self._rng.uniform(0.0, math.tau),
                    "size": self._rng.uniform(4.5, 9.0),
                    "angle": self._rng.uniform(0.0, math.pi),
                    "spin": self._rng.uniform(-3.6, 3.6),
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
        t_sec = self._elapsed / 1000.0
        height = float(self.height())
        for particle in self._particles:
            particle["vy"] += 42.0 * dt
            particle["x"] += (particle["vx"] + math.sin(t_sec * 3.0 + particle["sway_phase"]) * 18.0) * dt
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
        # К концу салюта частицы мягко растворяются.
        progress = min(1.0, self._elapsed / float(self.DURATION_MS))
        fade = 1.0
        if progress > 0.65:
            fade = max(0.0, 1.0 - (progress - 0.65) / 0.35)
        if fade <= 0.0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            for particle in self._particles:
                color = QColor(particle["color"])
                color.setAlpha(int(235 * fade))
                px = particle["x"]
                py = particle["y"]
                size = particle["size"]
                kind = particle["kind"]
                if kind == "star":
                    draw_sparkle_star(
                        painter,
                        QPointF(px, py),
                        size * 0.68,
                        size * 0.28,
                        color,
                        points=4,
                        glow=True,
                        rotation=particle["angle"],
                    )
                elif kind == "flake":
                    flake_col = QColor(255, 255, 255, int(220 * fade)) if Theme.is_dark() else color
                    draw_snowflake(
                        painter,
                        QPointF(px, py),
                        size * 0.72,
                        flake_col,
                        angle=particle["angle"],
                        line_width=1.1,
                    )
                else:
                    # 3D-вращение ленточки конфетти с металлическим бликом.
                    tilt = math.cos(particle["angle"] * 1.7 + particle["sway_phase"])
                    ribbon_col = color.lighter(118) if tilt >= 0 else color.darker(122)
                    ribbon_col.setAlpha(int(235 * fade))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(ribbon_col)
                    painter.save()
                    painter.translate(px, py)
                    painter.rotate(math.degrees(particle["angle"]))
                    painter.scale(1.0, max(0.25, abs(tilt)))
                    painter.drawRoundedRect(
                        QRectF(-size * 0.56, -size * 0.26, size * 1.12, size * 0.52),
                        1.8,
                        1.8,
                    )
                    if tilt > 0.35:
                        painter.setBrush(QColor(255, 255, 255, int(95 * fade)))
                        painter.drawRoundedRect(
                            QRectF(-size * 0.42, -size * 0.16, size * 0.84, size * 0.14),
                            0.9,
                            0.9,
                        )
                    painter.restore()
        finally:
            painter.end()
