"""Декоративные эффекты на главной странице (дашборде).

Эффект — это лёгкая анимация поверх карточек: мелкий снег, бабочки,
солнышко или «барби». Рисуется отдельным прозрачным слоем, который не
перехватывает мышь, поэтому карточки и кнопки остаются рабочими.

Снег не исчезает на лету: снежинки ложатся сугробами вдоль нижнего края,
основание сугроба светлое, а верх белый. Высота сугробов сглаживается:
снежинки добавляют снег небольшими порциями, а рисуется плавно
подтянутая высота, поэтому горка не дёргается. Раз в сорок секунд по
экрану проходит снеговик с лопатой и сгребает сугробы, после чего всё
начинается заново. Снеговика можно отключить отдельно — снег при этом
остаётся (ключ ``ui_snowman``).

Выбор эффекта общий для всех компьютеров и хранится в таблице ``settings``
общей базы под ключом ``ui_effect``. Администратор меняет его в разделе
«Оформление»; значение ``none`` полностью отключает анимацию.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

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

from app.core import settings_repo
from app.ui_qt.theme import Theme

EFFECT_NONE = "none"
DEFAULT_EFFECT = "snow"
SETTING_KEY = "ui_effect"
#: Снеговик — отдельная настройка: его можно выключить, оставив снег.
SNOWMAN_SETTING_KEY = "ui_snowman"
DEFAULT_SNOWMAN = True

#: Снег ложится сугробами: экран по ширине делится на столбики, в каждом
#: копится своя высота снега (доля от высоты окна).
SNOW_COLUMNS = 56
SNOW_PILE_CAP = 0.060
SNOW_PILE_CHUNK = 0.011
#: Сколько секунд копится снег, прежде чем выйдет снеговик.
SNOW_SWEEP_INTERVAL = 40.0
#: За сколько секунд снеговик проходит экран и сгребает сугробы.
SNOW_WALK_DURATION = 11.0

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


def _as_enabled(value: object, default: bool = True) -> bool:
    """Читает булево значение из настроек (пустое — значение по умолчанию)."""
    text = str(value or "").strip().lower()
    if not text:
        return default
    return text not in ("0", "false", "off", "no", "нет", "выкл")


def load_snowman(base_path: str) -> bool:
    """Показывать ли снеговика на главной; при ошибке — включён."""
    try:
        raw = settings_repo.get_setting(base_path, SNOWMAN_SETTING_KEY, None)
    except Exception:  # noqa: BLE001 — оформление не важнее запуска
        return DEFAULT_SNOWMAN
    return _as_enabled(raw, DEFAULT_SNOWMAN)


def save_snowman(base_path: str, enabled: bool) -> bool:
    """Сохраняет режим снеговика в общей базе."""
    value = bool(enabled)
    settings_repo.set_setting(
        base_path, SNOWMAN_SETTING_KEY, "1" if value else "0"
    )
    return value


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

    def __init__(
        self,
        parent: QWidget | None = None,
        effect: str = DEFAULT_EFFECT,
        snowman: bool = DEFAULT_SNOWMAN,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._effect = normalize_effect(effect)
        self._snowman = bool(snowman)
        self._elapsed = 0.0
        self._particles: list = []
        # Сугробы и снеговик живут только у эффекта «снег».
        self._snow_piles: list[float] = []
        # Показываемая высота сугробов плавно догоняет настоящую: иначе
        # каждая упавшая снежинка дёргала бы горку вверх.
        self._snow_shown: list[float] = []
        self._snow_cycle = 0.0
        self._snowman_active = False
        self._snowman_x = -0.12
        self._snowman_phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self._seed()
        if self._effect != EFFECT_NONE and self.isVisible():
            self._timer.start()

    def effect(self) -> str:
        return self._effect

    def snowman_enabled(self) -> bool:
        return self._snowman

    def set_snowman(self, enabled: bool) -> None:
        """Включает или выключает снеговика, не трогая сам снег."""
        enabled = bool(enabled)
        if enabled == self._snowman:
            return
        self._snowman = enabled
        if not enabled:
            # Если снеговик уже шёл, убираем его сразу; сугробы остаются.
            self._snowman_active = False
            self._snowman_phase = 0.0
        else:
            # После включения даём снегу накопиться заново.
            self._snow_cycle = 0.0
        self.update()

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
        # Снеговик и сугробы не должны переезжать в другие эффекты.
        self._snow_piles = []
        self._snow_shown = []
        self._snow_cycle = 0.0
        self._snowman_active = False
        self._snowman_x = -0.12
        self._snowman_phase = 0.0
        if effect == "snow":
            self._snow_piles = [0.0] * SNOW_COLUMNS
            self._snow_shown = [0.0] * SNOW_COLUMNS
            self._particles = [
                _Flake(
                    x=rng.random(),
                    y=rng.random(),
                    radius=rng.uniform(0.9, 2.4),
                    speed=rng.uniform(0.050, 0.110),
                    sway=rng.uniform(0.004, 0.016),
                    phase=rng.uniform(0.0, math.tau),
                    alpha=rng.randint(90, 180),
                )
                for _ in range(70)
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
            self._advance_snow(dt)
        elif self._effect == "barbie":
            for heart in self._particles:
                heart.y -= heart.speed * dt
                if heart.y < -0.05:
                    heart.y = 1.05
                    heart.x = random.random()
        self.update()

    def _advance_snow(self, dt: float) -> None:
        """Движение снежинок, накопление сугробов и выход снеговика."""
        piles = self._snow_piles
        if not piles:
            self._snow_piles = piles = [0.0] * SNOW_COLUMNS
            self._snow_shown = [0.0] * SNOW_COLUMNS
        shown = self._snow_shown
        if len(shown) != SNOW_COLUMNS:
            shown = self._snow_shown = [0.0] * SNOW_COLUMNS

        for flake in self._particles:
            flake.y += flake.speed * dt
            x = (flake.x + math.sin(self._elapsed * 0.9 + flake.phase)
                 * flake.sway) % 1.0
            column = min(SNOW_COLUMNS - 1, max(0, int(x * SNOW_COLUMNS)))
            # Снежинка садится на видимую горку, а не на «настоящую»:
            # так она не проваливается сквозь плавно растущий сугроб.
            ground = 1.0 - shown[column]
            if flake.y < ground:
                continue
            # Снежинка долетела до сугроба: добавляем к нему снег и
            # возвращаем снежинку наверх. Немного проваливаемся в соседние
            # столбики, чтобы горки получались плавными.
            if piles[column] < SNOW_PILE_CAP:
                chunk = SNOW_PILE_CHUNK * random.uniform(0.6, 1.5)
                piles[column] = min(SNOW_PILE_CAP, piles[column] + chunk)
                for neighbour in (column - 1, column + 1):
                    if 0 <= neighbour < SNOW_COLUMNS:
                        piles[neighbour] = min(
                            SNOW_PILE_CAP, piles[neighbour] + chunk * 0.25
                        )
            flake.y = -0.02 - random.random() * 0.05
            flake.x = random.random()

        if not self._snowman:
            # Снеговик отключён в оформлении: сугробы просто копятся.
            self._snowman_active = False
        elif self._snowman_active:
            self._snowman_phase += dt
            # Идёт слева направо; как только проходит столбик, сугроб тает.
            self._snowman_x += dt / SNOW_WALK_DURATION * 1.24
            passed = self._snowman_x
            for index in range(SNOW_COLUMNS):
                centre = (index + 0.5) / SNOW_COLUMNS
                if centre > passed:
                    continue
                piles[index] = max(0.0, piles[index] - dt * 0.9)
            if self._snowman_x > 1.12:
                # Ушёл за правый край — начинаем копить снег заново.
                self._snowman_active = False
                self._snowman_phase = 0.0
                self._snow_cycle = 0.0
                self._snow_piles = [0.0] * SNOW_COLUMNS
                self._snow_shown = [0.0] * SNOW_COLUMNS
                return
        else:
            self._snow_cycle += dt
            if self._snow_cycle >= SNOW_SWEEP_INTERVAL:
                self._snowman_active = True
                self._snowman_phase = 0.0
                self._snowman_x = -0.12

        # Плавное догоняние: горка подрастает и тает без рывков.
        ease = 1.0 - math.exp(-dt * 4.0)
        for index in range(SNOW_COLUMNS):
            shown[index] += (piles[index] - shown[index]) * ease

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
        if self._snow_shown and any(pile > 0.0 for pile in self._snow_shown):
            self._paint_snow_piles(painter, width, height)
        base = QColor(255, 255, 255) if Theme.is_dark() else QColor(132, 176, 226)
        painter.setPen(Qt.NoPen)
        for flake in self._particles:
            x = (flake.x + math.sin(self._elapsed * 0.9 + flake.phase) * flake.sway) % 1.0
            color = QColor(base)
            color.setAlpha(flake.alpha)
            painter.setBrush(color)
            radius = max(0.8, flake.radius * scale)
            painter.drawEllipse(QPointF(x * width, flake.y * height),
                                radius, radius)
        if self._snowman_active:
            self._paint_snowman(painter, width, height, scale)

    def _paint_snow_piles(self, painter: QPainter, width: int, height: int) -> None:
        """Рисует сугробы вдоль нижнего края окна плавной волной."""
        piles = self._snow_shown
        count = len(piles)
        if count < 2:
            return
        points = [
            (index / (count - 1) * width, height - piles[index] * height)
            for index in range(count)
        ]
        path = QPainterPath()
        path.moveTo(points[0][0], height)
        path.lineTo(points[0][0], points[0][1])
        for index in range(1, count - 1):
            x, y = points[index]
            next_x, next_y = points[index + 1]
            path.quadTo(x, y, (x + next_x) / 2.0, (y + next_y) / 2.0)
        path.lineTo(points[-1][0], points[-1][1])
        path.lineTo(width, height)
        path.closeSubpath()

        dark = Theme.is_dark()
        max_pile = max(piles)
        top_y = height - max_pile * height
        if top_y >= height - 0.5:
            return
        ratio = min(1.0, max_pile / SNOW_PILE_CAP)
        # Основание сугроба чуть серее, верх — белый. Оттенок светлый:
        # снег должен читаться как снег, а не как серая тень.
        shade = int(26 * ratio)
        if dark:
            bottom = QColor(240 - shade, 245 - shade, 252 - shade)
        else:
            bottom = QColor(244 - shade, 248 - shade, 253 - shade)
        gradient = QLinearGradient(0.0, height, 0.0, top_y)
        gradient.setColorAt(0.0, bottom)
        gradient.setColorAt(
            0.5,
            QColor(
                (bottom.red() + 255) // 2,
                (bottom.green() + 255) // 2,
                (bottom.blue() + 255) // 2,
            ),
        )
        gradient.setColorAt(1.0, QColor(255, 255, 255))
        edge = QColor(196, 214, 238, 110) if dark else QColor(184, 205, 232, 140)
        painter.setPen(QPen(edge, 1.1))
        painter.setBrush(gradient)
        painter.drawPath(path)
        painter.setPen(Qt.NoPen)

    def _paint_snowman(self, painter: QPainter, width: int, height: int,
                       scale: float) -> None:
        """Снеговик с лопатой, который идёт по низу и сгребает сугробы."""
        cx = self._snowman_x * width
        ground = height - 4.0
        r = max(16.0, min(width, height) * 0.05)
        bob = abs(math.sin(self._elapsed * 7.0)) * 0.12 * r
        body_white = QColor(255, 255, 255)
        outline = QColor(165, 195, 225) if Theme.is_dark() else QColor(145, 180, 215)
        coal = QColor(55, 58, 68)

        painter.save()
        # Тень на снегу.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(40, 70, 110, 45))
        painter.drawEllipse(QPointF(cx, ground + 2.0), r * 1.15, r * 0.26)

        painter.translate(0.0, -bob)
        painter.setPen(QPen(outline, max(1.0, r * 0.045)))
        painter.setBrush(body_white)
        painter.drawEllipse(QPointF(cx, ground - r), r, r)
        mid_r = r * 0.68
        mid_c = QPointF(cx, ground - 1.90 * r)
        painter.drawEllipse(mid_c, mid_r, mid_r)
        head_r = r * 0.50
        head_c = QPointF(cx, ground - 2.95 * r)
        painter.drawEllipse(head_c, head_r, head_r)

        # Пуговицы на среднем коме.
        painter.setPen(Qt.NoPen)
        painter.setBrush(coal)
        for offset in (-0.34, 0.02, 0.38):
            painter.drawEllipse(
                QPointF(cx, mid_c.y() + offset * mid_r),
                r * 0.055, r * 0.055,
            )

        # Глаза, морковка и улыбка.
        painter.setBrush(coal)
        eye_r = max(1.0, head_r * 0.11)
        painter.drawEllipse(
            QPointF(head_c.x() - head_r * 0.34, head_c.y() - head_r * 0.10),
            eye_r, eye_r,
        )
        painter.drawEllipse(
            QPointF(head_c.x() + head_r * 0.34, head_c.y() - head_r * 0.10),
            eye_r, eye_r,
        )
        painter.setBrush(QColor(243, 146, 55))
        nose = QPainterPath()
        nose.moveTo(head_c.x() + head_r * 0.10, head_c.y() + head_r * 0.02)
        nose.lineTo(head_c.x() + head_r * 0.10, head_c.y() + head_r * 0.24)
        nose.lineTo(head_c.x() + head_r * 0.92, head_c.y() + head_r * 0.13)
        nose.closeSubpath()
        painter.drawPath(nose)
        painter.setPen(QPen(coal, max(1.0, r * 0.03)))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(
            QRectF(head_c.x() - head_r * 0.42, head_c.y() + head_r * 0.16,
                   head_r * 0.84, head_r * 0.52),
            200 * 16, 140 * 16,
        )

        # Красная шапка.
        hat_dark = QColor(150, 40, 40)
        hat_fill = QColor(219, 68, 68)
        painter.setPen(QPen(hat_dark, max(1.0, r * 0.035)))
        painter.setBrush(hat_fill)
        painter.drawRoundedRect(
            QRectF(head_c.x() - head_r * 0.62, head_c.y() - head_r * 1.52,
                   head_r * 1.24, head_r * 0.78),
            head_r * 0.14, head_r * 0.14,
        )
        painter.drawEllipse(
            QRectF(head_c.x() - head_r * 0.98, head_c.y() - head_r * 1.02,
                   head_r * 1.96, head_r * 0.34)
        )

        # Руки-веточки: левая поднята, правая держит лопату.
        arm = QColor(120, 82, 52)
        painter.setPen(QPen(arm, max(1.2, r * 0.05)))
        painter.drawLine(
            QPointF(cx - mid_r * 0.85, mid_c.y() - mid_r * 0.05),
            QPointF(cx - r * 1.20, mid_c.y() - r * 0.62),
        )
        painter.drawLine(
            QPointF(cx - r * 1.20, mid_c.y() - r * 0.62),
            QPointF(cx - r * 1.55, mid_c.y() - r * 0.42),
        )
        hand = QPointF(cx + r * 1.12, mid_c.y() + r * 0.18)
        painter.drawLine(
            QPointF(cx + mid_r * 0.85, mid_c.y()),
            hand,
        )

        # Лопата: черенок и металлический совок, чуть покачивается.
        sweep = math.sin(self._elapsed * 5.0 + self._snowman_phase) * 0.30
        painter.save()
        painter.translate(hand)
        painter.rotate(math.degrees(sweep))
        handle_len = r * 1.55
        painter.setPen(QPen(QColor(133, 92, 60), max(1.6, r * 0.075)))
        painter.drawLine(QPointF(0.0, 0.0), QPointF(0.0, handle_len))
        painter.setPen(QPen(QColor(120, 132, 142), max(1.0, r * 0.04)))
        painter.setBrush(QColor(180, 194, 205))
        blade = QPainterPath()
        blade_x = -r * 0.34
        blade.moveTo(blade_x, handle_len)
        blade.lineTo(blade_x + r * 0.72, handle_len)
        blade.lineTo(blade_x + r * 0.58, handle_len + r * 0.48)
        blade.lineTo(blade_x + r * 0.14, handle_len + r * 0.48)
        blade.closeSubpath()
        painter.drawPath(blade)
        painter.restore()

        painter.restore()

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
