"""«Новогоднее настроение» в окне тестирования: маленький Дед Мороз.

Слой живёт поверх окна теста, но не мешает работе: он прозрачен для мыши,
а таймер крутится только пока слой видим. Сценарии выбираются случайно:

* Дед Мороз идёт по низу окна с посохом;
* ползёт на четвереньках в обратную сторону;
* ставит лестницу, залезает по ней, машет и уходит.

Режим общий для всех компьютеров сети: он хранится в таблице ``settings``
под ключом ``ui_test_newyear`` и переключается в разделе «Оформление»
админки рядом с эффектом главной страницы.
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
)
from PySide6.QtWidgets import QWidget

from app.core import settings_repo
from app.ui_qt.theme import Theme

SETTING_KEY = "ui_test_newyear"
DEFAULT_ENABLED = True

#: Сколько секунд слой стоит «пустым» между сценариями.
PAUSE_MIN = 6.0
PAUSE_MAX = 11.0

#: Доля высоты окна, которую занимает фигурка (с шапкой).
FIGURE_SHARE = 0.095
FIGURE_MIN = 52.0
FIGURE_MAX = 82.0

#: Справа в окне теста живёт панель ответов — по ней не ходим.
SIDEBAR_RESERVE = 352
SMALL_WINDOW = 900


def _as_enabled(value: object) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return DEFAULT_ENABLED
    return text not in ("0", "false", "off", "no", "нет", "выкл")


def load_enabled(base_path: str) -> bool:
    """Читает режим из общей базы; при ошибке — значение по умолчанию."""
    try:
        raw = settings_repo.get_setting(base_path, SETTING_KEY, None)
    except Exception:  # noqa: BLE001 — украшение не важнее запуска
        return DEFAULT_ENABLED
    return _as_enabled(raw)


def save_enabled(base_path: str, enabled: bool) -> bool:
    """Сохраняет режим в общей базе и возвращает записанное значение."""
    value = bool(enabled)
    settings_repo.set_setting(base_path, SETTING_KEY, "1" if value else "0")
    return value


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _smooth(value: float) -> float:
    value = _clamp(value)
    return value * value * (3.0 - 2.0 * value)


def _lerp(start: float, end: float, t: float) -> float:
    return start + (end - start) * t


class NewYearOverlay(QWidget):
    """Прозрачный слой с гуляющим Дедом Морозом поверх окна теста."""

    FRAME_MS = 40

    SCENES = ("walk", "crawl", "ladder")

    def __init__(self, parent: QWidget | None = None, enabled: bool = DEFAULT_ENABLED):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._enabled = bool(enabled)
        self._rng = random.Random()
        self._elapsed = 0.0
        self._mode = "idle"
        self._scene = ""
        self._t = 0.0
        self._dur = 0.0
        self._pause = self._rng.uniform(1.2, 2.6)
        self._dir = 1
        self._anchor = 0.4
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
        self._enabled = enabled
        if enabled:
            self._pause = min(self._pause, 1.5)
            if self.isVisible():
                self._timer.start()
        else:
            self._timer.stop()
            self._mode = "idle"
            self._t = 0.0
        self.update()

    def start(self) -> None:
        if self._enabled and not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.start()
        self.raise_()

    def hideEvent(self, event):  # noqa: N802
        self.stop()
        super().hideEvent(event)

    # ------------------------------------------------------------- сценарии
    def _start_scene(self) -> None:
        choices = [name for name in self.SCENES if name != self._scene]
        self._scene = self._rng.choice(choices)
        self._mode = "scene"
        self._t = 0.0
        self._dir = self._rng.choice((-1, 1))
        if self._scene == "walk":
            self._dur = 9.0
        elif self._scene == "crawl":
            self._dur = 12.0
        else:
            self._dur = 20.0
            if self._dir > 0:
                self._anchor = self._rng.uniform(0.16, 0.34)
            else:
                self._anchor = self._rng.uniform(0.66, 0.84)

    def _advance(self) -> None:
        if not self._enabled:
            return
        dt = self.FRAME_MS / 1000.0
        self._elapsed += dt
        if self._mode == "idle":
            self._pause -= dt
            if self._pause <= 0.0:
                self._start_scene()
        else:
            self._t += dt
            if self._t >= self._dur:
                self._mode = "idle"
                self._scene = ""
                self._t = 0.0
                self._pause = self._rng.uniform(PAUSE_MIN, PAUSE_MAX)
        self.update()

    # ------------------------------------------------------------- геометрия
    def _track(self) -> tuple[float, float]:
        width = float(self.width())
        left = 10.0
        if width > SMALL_WINDOW:
            right = max(left + 120.0, width - SIDEBAR_RESERVE)
        else:
            right = max(left + 80.0, width - 12.0)
        return left, right

    def _x_at(self, norm: float) -> float:
        left, right = self._track()
        return left + norm * (right - left)

    def _figure_height(self) -> float:
        height = float(self.height())
        return max(FIGURE_MIN, min(FIGURE_MAX, height * FIGURE_SHARE))

    def _ground(self) -> float:
        return float(self.height()) - 6.0

    # ------------------------------------------------------------- отрисовка
    def paintEvent(self, event):  # noqa: N802
        if not self._enabled or self._mode != "scene":
            return
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0 or self._dur <= 0.0:
            return
        p = _clamp(self._t / self._dur)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            if self._scene == "walk":
                self._paint_walk(painter, p)
            elif self._scene == "crawl":
                self._paint_crawl(painter, p)
            elif self._scene == "ladder":
                self._paint_ladder_scene(painter, p)
        finally:
            painter.end()

    def _paint_walk(self, painter: QPainter, p: float) -> None:
        start = -0.10 if self._dir > 0 else 1.10
        end = 1.10 if self._dir > 0 else -0.10
        norm = _lerp(start, end, p)
        height = self._figure_height()
        bob = abs(math.sin(self._elapsed * 7.0)) * height * 0.035
        self._paint_ded(
            painter,
            self._x_at(norm),
            self._ground() - bob,
            height,
            self._dir,
            "walk",
            self._elapsed,
        )

    def _paint_crawl(self, painter: QPainter, p: float) -> None:
        start = 1.10 if self._dir > 0 else -0.10
        end = -0.10 if self._dir > 0 else 1.10
        norm = _lerp(start, end, p)
        height = self._figure_height() * 0.68
        self._paint_crawl_figure(
            painter,
            self._x_at(norm),
            self._ground(),
            height,
            -self._dir,
            self._elapsed,
        )

    def _paint_ladder_scene(self, painter: QPainter, p: float) -> None:
        entry = -0.10 if self._dir > 0 else 1.10
        # 0.00–0.22 — подходит к месту, 0.22–0.32 — ставит лестницу,
        # 0.32–0.55 — лезет, 0.55–0.64 — машет, 0.64–0.84 — слезает,
        # 0.84–0.88 — убирает лестницу, 0.88–1.00 — уходит.
        if p < 0.22:
            norm = _lerp(entry, self._anchor, p / 0.22)
            facing = self._dir
        elif p < 0.88:
            norm = self._anchor
            facing = self._dir
        else:
            norm = _lerp(self._anchor, entry, (p - 0.88) / 0.12)
            facing = -self._dir

        ladder_p = _smooth((p - 0.22) / 0.10)
        if p > 0.84:
            ladder_p = 1.0 - _smooth((p - 0.84) / 0.04)
        if p < 0.32:
            climb = 0.0
        elif p < 0.55:
            climb = _smooth((p - 0.32) / 0.23)
        elif p < 0.64:
            climb = 1.0
        else:
            climb = 1.0 - _smooth((p - 0.64) / 0.20)

        height = self._figure_height()
        ladder_h = max(90.0, min(170.0, self.height() * 0.17))
        ground = self._ground()
        cx = self._x_at(norm)

        if ladder_p > 0.01:
            self._paint_ladder(
                painter, self._x_at(self._anchor), ground, ladder_h, ladder_p, self._dir
            )

        if p < 0.32 or p > 0.84:
            pose = "walk"
            feet_y = ground - abs(math.sin(self._elapsed * 7.0)) * height * 0.03
        elif p < 0.55 or p > 0.64:
            pose = "climb"
            feet_y = ground - climb * ladder_h * 0.88
        else:
            pose = "wave"
            feet_y = ground - ladder_h * 0.88

        self._paint_ded(
            painter, cx, feet_y, height, facing, pose, self._elapsed
        )

    # ------------------------------------------------------------- фигурки
    @staticmethod
    def _star(painter: QPainter, center: QPointF, radius: float, color: QColor) -> None:
        painter.setPen(QPen(color, max(1.0, radius * 0.28), Qt.SolidLine, Qt.RoundCap))
        for index in range(6):
            angle = index * math.pi / 3.0
            painter.drawLine(
                QPointF(
                    center.x() + math.cos(angle) * radius * 0.32,
                    center.y() + math.sin(angle) * radius * 0.32,
                ),
                QPointF(
                    center.x() + math.cos(angle) * radius,
                    center.y() + math.sin(angle) * radius,
                ),
            )

    def _paint_ded(
        self,
        painter: QPainter,
        cx: float,
        feet_y: float,
        height: float,
        facing: int,
        pose: str,
        phase: float,
    ) -> None:
        painter.save()
        painter.translate(cx, feet_y)
        painter.scale(float(facing), 1.0)
        u = height / 11.5

        red = QColor("#D62F2F")
        red_dark = QColor("#A61F1F")
        red_light = QColor("#EC4B4B")
        fur = QColor("#FFFFFF")
        skin = QColor("#F7D3AF")
        boot = QColor("#7C1A1A")
        gold = QColor("#E9B949")
        wood = QColor("#8A5A2C")
        coal = QColor("#3A3540")

        swing = math.sin(phase * 7.0) * 0.30 if pose == "walk" else 0.0
        wave = math.sin(phase * 9.0) * 0.5 if pose == "wave" else 0.0

        # Тень на полу.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(20, 35, 60, 40))
        painter.drawEllipse(QPointF(0.0, 0.8 * u), 1.8 * u, 0.30 * u)

        # Валенки.
        painter.setBrush(boot)
        painter.drawRoundedRect(
            QRectF(-0.92 * u + swing, -1.25 * u, 0.78 * u, 1.32 * u),
            0.26 * u, 0.26 * u,
        )
        painter.drawRoundedRect(
            QRectF(0.14 * u - swing, -1.25 * u, 0.78 * u, 1.32 * u),
            0.26 * u, 0.26 * u,
        )

        # Шуба: трапеция с белой опушкой снизу.
        coat = QPainterPath()
        coat.moveTo(-1.05 * u, -8.10 * u)
        coat.lineTo(1.05 * u, -8.10 * u)
        coat.lineTo(1.42 * u, -1.55 * u)
        coat.quadTo(0.0, -0.90 * u, -1.42 * u, -1.55 * u)
        coat.closeSubpath()
        gradient = QLinearGradient(-1.4 * u, 0.0, 1.4 * u, 0.0)
        gradient.setColorAt(0.0, red_dark)
        gradient.setColorAt(0.5, red_light)
        gradient.setColorAt(1.0, red_dark)
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawPath(coat)

        hem = QPainterPath()
        hem.moveTo(-1.42 * u, -2.05 * u)
        hem.lineTo(1.42 * u, -2.05 * u)
        hem.lineTo(1.44 * u, -1.55 * u)
        hem.quadTo(0.0, -0.90 * u, -1.44 * u, -1.55 * u)
        hem.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(hem)

        # Белая полоса по борту.
        trim = QPainterPath()
        trim.moveTo(-0.20 * u, -8.05 * u)
        trim.lineTo(0.20 * u, -8.05 * u)
        trim.lineTo(0.30 * u, -2.05 * u)
        trim.lineTo(-0.30 * u, -2.05 * u)
        trim.closeSubpath()
        painter.drawPath(trim)

        # Пояс с пряжкой.
        painter.setBrush(QColor("#701414"))
        painter.drawRect(QRectF(-1.06 * u, -5.65 * u, 2.12 * u, 0.50 * u))
        painter.setBrush(gold)
        painter.drawRect(QRectF(-0.28 * u, -5.72 * u, 0.56 * u, 0.64 * u))
        painter.setBrush(QColor("#701414"))
        painter.drawRect(QRectF(-0.11 * u, -5.55 * u, 0.22 * u, 0.30 * u))

        # Руки.
        arm_pen = QPen(red, max(1.5, 0.34 * u), Qt.SolidLine, Qt.RoundCap)
        painter.setPen(arm_pen)
        if pose == "climb":
            painter.drawLine(
                QPointF(-0.95 * u, -7.55 * u), QPointF(-1.35 * u, -9.15 * u)
            )
            painter.drawLine(
                QPointF(0.95 * u, -7.55 * u), QPointF(1.35 * u, -9.15 * u)
            )
            painter.setBrush(fur)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(-1.35 * u, -9.15 * u), 0.30 * u, 0.25 * u)
            painter.drawEllipse(QPointF(1.35 * u, -9.15 * u), 0.30 * u, 0.25 * u)
        else:
            # Левая рука: при ходьбе качается, при приветствии поднята.
            if pose == "wave":
                elbow = QPointF(-1.45 * u, -9.35 * u)
                hand = QPointF(
                    -1.55 * u + wave * 0.25 * u,
                    -10.15 * u - wave * 0.20 * u,
                )
            else:
                elbow = QPointF(-1.35 * u, -5.95 * u + swing * u)
                hand = QPointF(-1.55 * u, -4.55 * u + swing * u)
            painter.drawLine(QPointF(-0.95 * u, -7.55 * u), elbow)
            painter.drawLine(elbow, hand)
            painter.setBrush(fur)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(hand, 0.30 * u, 0.25 * u)

            # Правая рука держит посох.
            hand_r = QPointF(1.70 * u, -5.35 * u)
            painter.setPen(arm_pen)
            painter.drawLine(QPointF(0.95 * u, -7.55 * u), hand_r)
            painter.setBrush(fur)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(hand_r, 0.30 * u, 0.25 * u)

            # Посох с золотой снежинкой.
            painter.setPen(
                QPen(wood, max(1.2, 0.17 * u), Qt.SolidLine, Qt.RoundCap)
            )
            painter.drawLine(
                QPointF(2.02 * u, 0.15 * u), QPointF(1.80 * u, -9.70 * u)
            )
            painter.setPen(Qt.NoPen)
            self._star(
                painter,
                QPointF(1.80 * u, -9.98 * u),
                0.56 * u,
                QColor("#F2C94C"),
            )

        # Голова и борода.
        painter.setPen(Qt.NoPen)
        painter.setBrush(skin)
        head_c = QPointF(0.0, -9.00 * u)
        head_r = 1.16 * u
        painter.drawEllipse(head_c, head_r, head_r)

        beard = QPainterPath()
        beard.moveTo(-1.12 * u, -8.95 * u)
        beard.quadTo(-1.38 * u, -8.05 * u, -0.55 * u, -7.62 * u)
        beard.quadTo(0.0, -7.38 * u, 0.55 * u, -7.62 * u)
        beard.quadTo(1.38 * u, -8.05 * u, 1.12 * u, -8.95 * u)
        beard.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(beard)

        # Усы.
        painter.drawEllipse(QPointF(-0.26 * u, -8.98 * u), 0.34 * u, 0.16 * u)
        painter.drawEllipse(QPointF(0.26 * u, -8.98 * u), 0.34 * u, 0.16 * u)

        # Глаза и нос.
        painter.setBrush(coal)
        painter.drawEllipse(QPointF(-0.40 * u, -9.42 * u), 0.10 * u, 0.12 * u)
        painter.drawEllipse(QPointF(0.40 * u, -9.42 * u), 0.10 * u, 0.12 * u)
        painter.setBrush(QColor("#E9A17A"))
        painter.drawEllipse(QPointF(0.0, -9.18 * u), 0.16 * u, 0.14 * u)

        # Красная шапка с белой опушкой и помпоном.
        painter.setBrush(red)
        hat = QPainterPath()
        hat.moveTo(-1.12 * u, -9.95 * u)
        hat.quadTo(-1.15 * u, -11.05 * u, 0.25 * u, -11.05 * u)
        hat.quadTo(0.95 * u, -11.05 * u, 0.95 * u, -10.35 * u)
        hat.lineTo(0.80 * u, -9.95 * u)
        hat.closeSubpath()
        painter.drawPath(hat)
        painter.setBrush(fur)
        painter.drawRoundedRect(
            QRectF(-1.28 * u, -10.12 * u, 2.56 * u, 0.48 * u),
            0.24 * u, 0.24 * u,
        )
        painter.drawEllipse(QPointF(1.02 * u, -10.55 * u), 0.34 * u, 0.34 * u)

        painter.restore()

    def _paint_crawl_figure(
        self,
        painter: QPainter,
        cx: float,
        ground: float,
        height: float,
        facing: int,
        phase: float,
    ) -> None:
        """Дед Мороз ползёт на четвереньках."""
        painter.save()
        painter.translate(cx, ground)
        painter.scale(float(facing), 1.0)
        u = height / 6.0

        red = QColor("#D62F2F")
        red_dark = QColor("#A61F1F")
        red_light = QColor("#EC4B4B")
        fur = QColor("#FFFFFF")
        skin = QColor("#F7D3AF")
        boot = QColor("#7C1A1A")
        coal = QColor("#3A3540")

        step = math.sin(phase * 9.0)
        bob = abs(step) * 0.10 * u

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(20, 35, 60, 35))
        painter.drawEllipse(QPointF(0.0, 0.6 * u), 2.3 * u, 0.28 * u)

        painter.translate(0.0, -bob)

        # Задние лапы.
        painter.setPen(QPen(red_dark, max(1.4, 0.30 * u), Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(
            QPointF(-1.25 * u, -1.35 * u),
            QPointF(-1.55 * u + step * 0.22 * u, -0.10 * u),
        )
        painter.drawLine(
            QPointF(-0.85 * u, -1.35 * u),
            QPointF(-1.10 * u - step * 0.22 * u, -0.10 * u),
        )
        painter.setBrush(boot)
        painter.drawEllipse(QPointF(-1.55 * u + step * 0.22 * u, -0.08 * u),
                            0.24 * u, 0.18 * u)
        painter.drawEllipse(QPointF(-1.10 * u - step * 0.22 * u, -0.08 * u),
                            0.24 * u, 0.18 * u)

        # Туловище.
        body = QRectF(-1.50 * u, -2.90 * u, 3.05 * u, 1.95 * u)
        gradient = QLinearGradient(0.0, body.top(), 0.0, body.bottom())
        gradient.setColorAt(0.0, red_light)
        gradient.setColorAt(1.0, red_dark)
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(body)
        painter.setBrush(fur)
        painter.drawEllipse(QRectF(-1.40 * u, -1.38 * u, 2.80 * u, 0.42 * u))

        # Передние лапы.
        painter.setPen(QPen(red, max(1.4, 0.32 * u), Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(
            QPointF(0.75 * u, -1.55 * u),
            QPointF(0.95 * u - step * 0.24 * u, -0.10 * u),
        )
        painter.drawLine(
            QPointF(1.15 * u, -1.55 * u),
            QPointF(1.40 * u + step * 0.24 * u, -0.10 * u),
        )
        painter.setBrush(fur)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(0.95 * u - step * 0.24 * u, -0.08 * u),
                            0.28 * u, 0.20 * u)
        painter.drawEllipse(QPointF(1.40 * u + step * 0.24 * u, -0.08 * u),
                            0.28 * u, 0.20 * u)

        # Мешок лежит на спине.
        painter.setBrush(QColor("#8C5A33"))
        painter.drawEllipse(QPointF(-0.55 * u, -3.45 * u), 0.52 * u, 0.48 * u)
        painter.setBrush(fur)
        painter.drawEllipse(QPointF(-0.55 * u, -3.92 * u), 0.21 * u, 0.12 * u)

        # Голова.
        head_c = QPointF(1.68 * u, -3.18 * u)
        head_r = 1.06 * u
        painter.setBrush(skin)
        painter.drawEllipse(head_c, head_r, head_r)

        beard = QPainterPath()
        beard.moveTo(head_c.x() - 0.98 * u, head_c.y() - 0.05 * u)
        beard.quadTo(head_c.x() - 1.15 * u, head_c.y() + 0.82 * u,
                     head_c.x() - 0.42 * u, head_c.y() + 1.08 * u)
        beard.quadTo(head_c.x() + 0.05 * u, head_c.y() + 1.22 * u,
                     head_c.x() + 0.38 * u, head_c.y() + 0.45 * u)
        beard.quadTo(head_c.x() + 0.45 * u, head_c.y() + 0.05 * u,
                     head_c.x() + 0.98 * u, head_c.y() - 0.05 * u)
        beard.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(beard)

        painter.setBrush(coal)
        painter.drawEllipse(QPointF(head_c.x() + 0.26 * u, head_c.y() - 0.24 * u),
                            0.09 * u, 0.11 * u)
        painter.drawEllipse(QPointF(head_c.x() + 0.66 * u, head_c.y() - 0.24 * u),
                            0.09 * u, 0.11 * u)
        painter.setBrush(QColor("#E9A17A"))
        painter.drawEllipse(QPointF(head_c.x() + 0.48 * u, head_c.y() - 0.01 * u),
                            0.13 * u, 0.12 * u)

        # Шапка.
        painter.setBrush(red)
        hat = QPainterPath()
        hat.moveTo(head_c.x() - 1.02 * u, head_c.y() - 0.78 * u)
        hat.quadTo(head_c.x() - 1.05 * u, head_c.y() - 1.72 * u,
                   head_c.x() + 0.18 * u, head_c.y() - 1.72 * u)
        hat.quadTo(head_c.x() + 0.88 * u, head_c.y() - 1.72 * u,
                   head_c.x() + 0.88 * u, head_c.y() - 1.02 * u)
        hat.lineTo(head_c.x() + 0.72 * u, head_c.y() - 0.78 * u)
        hat.closeSubpath()
        painter.drawPath(hat)
        painter.setBrush(fur)
        painter.drawRoundedRect(
            QRectF(head_c.x() - 1.16 * u, head_c.y() - 0.90 * u,
                   2.18 * u, 0.40 * u),
            0.20 * u, 0.20 * u,
        )
        painter.drawEllipse(QPointF(head_c.x() + 0.98 * u, head_c.y() - 1.24 * u),
                            0.28 * u, 0.28 * u)

        painter.restore()

    def _paint_ladder(
        self,
        painter: QPainter,
        cx: float,
        ground: float,
        height: float,
        progress: float,
        facing: int,
    ) -> None:
        """Стремянка: две стойки и перекладины."""
        painter.save()
        painter.setOpacity(_clamp(progress))
        painter.translate(cx, ground)
        painter.rotate(-5.0 * facing)
        half = max(13.0, height * 0.11)
        wood = QColor("#B27A3F")
        edge = QColor("#7C5124")
        rail = max(1.8, height * 0.018)
        painter.setPen(QPen(edge, rail + 0.8, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(-half, 0.0), QPointF(-half * 0.82, -height))
        painter.drawLine(QPointF(half, 0.0), QPointF(half * 0.82, -height))
        painter.setPen(QPen(wood, rail, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(-half, 0.0), QPointF(-half * 0.82, -height))
        painter.drawLine(QPointF(half, 0.0), QPointF(half * 0.82, -height))
        rungs = max(4, int(height / 15.0))
        painter.setPen(QPen(edge, max(1.2, rail * 0.55), Qt.SolidLine, Qt.RoundCap))
        for index in range(1, rungs + 1):
            t = index / (rungs + 1.0)
            y = -height * t
            inset = half * (1.0 - 0.18 * t)
            painter.drawLine(QPointF(-inset, y), QPointF(inset, y))
        painter.restore()
