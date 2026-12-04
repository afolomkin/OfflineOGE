"""Декоративные эффекты на главной странице (дашборде).

Эффект — это лёгкая анимация поверх карточек: мелкий снег, бабочки,
солнышко или «барби». Рисуется отдельным прозрачным слоем, который не
перехватывает мышь, поэтому карточки и кнопки остаются рабочими.

Выбор эффекта общий для всех компьютеров и хранится в таблице ``settings``
общей базы под ключом ``ui_effect``. Администратор меняет его в разделе
«Оформление»; значение ``none`` полностью отключает анимацию.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from app.core import settings_repo
from app.ui_qt.theme import Theme

EFFECT_NONE = "none"
DEFAULT_EFFECT = "snow"
SETTING_KEY = "ui_effect"

#: Порядок пунктов в админке. «Нет» стоит первым, чтобы его было легко найти.
EFFECT_LABELS = {
    EFFECT_NONE: "Нет (отключить)",
    "snow": "Мелкий снег",
    "butterflies": "Бабочки",
    "sun": "Солнышко",
    "barbie": "Барби",
}


def normalize_effect(value: object) -> str:
    """Приводит значение к известному имени эффекта."""
    text = str(value or "").strip().lower()
    return text if text in EFFECT_LABELS else DEFAULT_EFFECT


def effect_label(value: object) -> str:
    return EFFECT_LABELS[normalize_effect(value)]


def load_effect(base_path: str) -> str:
    """Эффект из общей базы; при ошибке — значение по умолчанию."""
    try:
        raw = settings_repo.get_setting(base_path, SETTING_KEY, DEFAULT_EFFECT)
    except Exception:  # noqa: BLE001 — эффект не важнее запуска
        return DEFAULT_EFFECT
    return normalize_effect(raw)


def save_effect(base_path: str, value: object) -> str:
    """Сохраняет выбор эффекта в общей базе."""
    effect = normalize_effect(value)
    settings_repo.set_setting(base_path, SETTING_KEY, effect)
    return effect


@dataclass
class _Flake:
    x: float
    y: float
    radius: float
    speed: float
    sway: float
    phase: float
    alpha: int


@dataclass
class _Butterfly:
    speed_x: float
    speed_y: float
    phase: float
    flap: float
    size: float
    color: QColor


@dataclass
class _Sun:
    x: float
    y: float
    radius: float
    phase: float
    speed: float


@dataclass
class _Heart:
    x: float
    y: float
    size: float
    speed: float
    sway: float
    phase: float
    alpha: int
    sparkle: bool


def _heart_path(size: float) -> QPainterPath:
    """Сердечко размером примерно ``2 * size`` по высоте."""
    path = QPainterPath()
    path.moveTo(0.0, size * 0.40)
    path.cubicTo(-size * 0.65, -size * 0.10, -size * 0.55, -size * 0.85,
                 0.0, -size * 0.40)
    path.cubicTo(size * 0.55, -size * 0.85, size * 0.65, -size * 0.10,
                 0.0, size * 0.40)
    path.closeSubpath()
    return path


class EffectOverlay(QWidget):
    """Прозрачный слой с анимацией поверх дашборда.

    Слой не принимает мышь и не рисует фон: видны только частицы. Таймер
    работает лишь пока слой видим, поэтому переход на другую страницу не
    тратит процессор.
    """

    FRAME_MS = 40

    def __init__(self, parent: QWidget | None = None, effect: str = DEFAULT_EFFECT):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._effect = normalize_effect(effect)
        self._elapsed = 0.0
        self._particles: list = []
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self._seed()
        if self._effect != EFFECT_NONE and self.isVisible():
            self._timer.start()

    def effect(self) -> str:
        return self._effect

    def set_effect(self, effect: str) -> None:
        effect = normalize_effect(effect)
        if effect == self._effect:
            return
        self._effect = effect
        self._elapsed = 0.0
        self._seed()
        if effect == EFFECT_NONE:
            self._timer.stop()
        elif self.isVisible():
            self._timer.start()
        self.update()

    def start(self) -> None:
        if self._effect != EFFECT_NONE and not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.start()

    def hideEvent(self, event):  # noqa: N802
        self.stop()
        super().hideEvent(event)

    def _seed(self) -> None:
        rng = random.Random()
        effect = self._effect
        if effect == "snow":
            self._particles = [
                _Flake(
                    x=rng.random(),
                    y=rng.random(),
                    radius=rng.uniform(0.9, 2.4),
                    speed=rng.uniform(0.035, 0.085),
                    sway=rng.uniform(0.004, 0.016),
                    phase=rng.uniform(0.0, math.tau),
                    alpha=rng.randint(90, 180),
                )
                for _ in range(55)
            ]
        elif effect == "butterflies":
            palette = [
                QColor("#F59E0B"),
                QColor("#3B82F6"),
                QColor("#EC4899"),
                QColor("#10B981"),
                QColor("#8B5CF6"),
            ]
            self._particles = [
                _Butterfly(
                    speed_x=rng.uniform(0.25, 0.55),
                    speed_y=rng.uniform(0.20, 0.45),
                    phase=rng.uniform(0.0, math.tau),
                    flap=rng.uniform(5.0, 9.0),
                    size=rng.uniform(7.0, 12.0),
                    color=rng.choice(palette),
                )
                for _ in range(9)
            ]
        elif effect == "sun":
            self._particles = [
                _Sun(
                    x=rng.uniform(0.08, 0.92),
                    y=rng.uniform(0.08, 0.92),
                    radius=rng.uniform(7.0, 13.0),
                    phase=rng.uniform(0.0, math.tau),
                    speed=rng.uniform(0.25, 0.60),
                )
                for _ in range(7)
            ]
        elif effect == "barbie":
            self._particles = [
                _Heart(
                    x=rng.random(),
                    y=rng.random(),
                    size=rng.uniform(4.5, 10.0),
                    speed=rng.uniform(0.020, 0.060),
                    sway=rng.uniform(0.008, 0.024),
                    phase=rng.uniform(0.0, math.tau),
                    alpha=rng.randint(110, 200),
                    sparkle=rng.random() < 0.35,
                )
                for _ in range(32)
            ]
        else:
            self._particles = []

    def _advance(self) -> None:
        dt = self.FRAME_MS / 1000.0
        self._elapsed += dt
        if self._effect == "snow":
            for flake in self._particles:
                flake.y += flake.speed * dt
                if flake.y > 1.05:
                    flake.y = -0.05
                    flake.x = random.random()
        elif self._effect == "barbie":
            for heart in self._particles:
                heart.y -= heart.speed * dt
                if heart.y < -0.05:
                    heart.y = 1.05
                    heart.x = random.random()
        self.update()

    def paintEvent(self, event):  # noqa: N802
        if self._effect == EFFECT_NONE or not self._particles:
            return
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        scale = max(0.7, min(width, height) / 800.0)
        try:
            if self._effect == "snow":
                self._paint_snow(painter, width, height, scale)
            elif self._effect == "butterflies":
                self._paint_butterflies(painter, width, height, scale)
            elif self._effect == "sun":
                self._paint_suns(painter, width, height, scale)
            elif self._effect == "barbie":
                self._paint_barbie(painter, width, height, scale)
        finally:
            painter.end()

    def _paint_snow(self, painter: QPainter, width: int, height: int,
                    scale: float) -> None:
        base = QColor(255, 255, 255) if Theme.is_dark() else QColor(96, 150, 210)
        painter.setPen(Qt.NoPen)
        for flake in self._particles:
            x = (flake.x + math.sin(self._elapsed * 0.9 + flake.phase) * flake.sway) % 1.0
            color = QColor(base)
            color.setAlpha(flake.alpha)
            painter.setBrush(color)
            radius = max(0.8, flake.radius * scale)
            painter.drawEllipse(QPointF(x * width, flake.y * height),
                                radius, radius)

    def _paint_butterflies(self, painter: QPainter, width: int, height: int,
                           scale: float) -> None:
        for butterfly in self._particles:
            x = 0.5 + 0.42 * math.sin(
                self._elapsed * butterfly.speed_x + butterfly.phase
            )
            y = 0.5 + 0.38 * math.sin(
                self._elapsed * butterfly.speed_y + butterfly.phase * 1.7
            )
            angle = 18.0 * math.sin(self._elapsed * 0.8 + butterfly.phase)
            wing = 0.35 + 0.65 * abs(
                math.sin(self._elapsed * butterfly.flap + butterfly.phase)
            )
            size = butterfly.size * scale
            painter.save()
            painter.translate(x * width, y * height)
            painter.rotate(angle)
            painter.scale(wing, 1.0)
            wing_color = QColor(butterfly.color)
            wing_color.setAlpha(200)
            painter.setPen(Qt.NoPen)
            painter.setBrush(wing_color)
            painter.drawEllipse(QPointF(-size * 0.45, 0.0),
                                size * 0.55, size * 0.38)
            painter.drawEllipse(QPointF(size * 0.45, 0.0),
                                size * 0.55, size * 0.38)
            painter.setBrush(QColor(60, 40, 30, 200))
            painter.drawEllipse(QPointF(0.0, 0.0), size * 0.10, size * 0.45)
            painter.restore()

    def _paint_suns(self, painter: QPainter, width: int, height: int,
                    scale: float) -> None:
        for sun in self._particles:
            cx = (sun.x + 0.01 * math.sin(self._elapsed * 0.2 + sun.phase)) * width
            cy = (sun.y + 0.01 * math.cos(self._elapsed * 0.2 + sun.phase)) * height
            radius = sun.radius * scale
            glow = QRadialGradient(QPointF(cx, cy), radius * 2.6)
            glow.setColorAt(0.0, QColor(245, 158, 11, 55))
            glow.setColorAt(1.0, QColor(245, 158, 11, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(QPointF(cx, cy), radius * 2.6, radius * 2.6)

            painter.setPen(QPen(QColor(217, 119, 6, 160), 1.6))
            for index in range(8):
                angle = (self._elapsed * sun.speed + sun.phase
                         + index * math.tau / 8.0)
                painter.drawLine(
                    QPointF(cx + math.cos(angle) * radius * 1.15,
                            cy + math.sin(angle) * radius * 1.15),
                    QPointF(cx + math.cos(angle) * radius * 1.80,
                            cy + math.sin(angle) * radius * 1.80),
                )
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(251, 191, 36, 190))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

    def _paint_barbie(self, painter: QPainter, width: int, height: int,
                      scale: float) -> None:
        dark = Theme.is_dark()
        heart_color = "#F472B6" if dark else "#DB2777"
        sparkle_color = "#F9A8D4" if dark else "#F472B6"
        for heart in self._particles:
            x = (heart.x + math.sin(self._elapsed * 0.9 + heart.phase)
                 * heart.sway) % 1.0
            color = QColor(sparkle_color if heart.sparkle else heart_color)
            color.setAlpha(heart.alpha)
            size = heart.size * scale
            painter.save()
            painter.translate(x * width, heart.y * height)
            painter.rotate(12.0 * math.sin(self._elapsed * 0.7 + heart.phase))
            if heart.sparkle:
                painter.setPen(QPen(color, 1.6))
                painter.drawLine(QPointF(-size * 0.6, 0.0),
                                 QPointF(size * 0.6, 0.0))
                painter.drawLine(QPointF(0.0, -size * 0.6),
                                 QPointF(0.0, size * 0.6))
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                painter.drawPath(_heart_path(size))
            painter.restore()
