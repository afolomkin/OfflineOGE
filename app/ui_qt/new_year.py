"""«Новогоднее настроение» в окне тестирования: маленький Дед Мороз.

Слой живёт поверх окна теста, но не мешает работе: он прозрачен для мыши,
а таймер крутится только пока слой видим. Сценарии выбираются случайно:

* Дед Мороз идёт по низу окна с посохом;
* ползёт на четвереньках в обратную сторону;
* ставит лестницу, залезает по ней, машет и уходит.

Отдельно на странице выбора ученика («Тестирование») на верхнем правом
углу карточки «Данные ученика» сидит Дед Мороз и свесил ноги — это лёгкая
картинка-украшение, которая тоже не ловит мышь.

Оба режима общие для всех компьютеров сети: они хранятся в таблице
``settings`` под ключами ``ui_test_newyear`` и ``ui_test_santa`` и
переключаются в разделе «Оформление» админки рядом с эффектом главной
страницы.
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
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

#: Дед Мороз на углу страницы выбора ученика — отдельная настройка.
SANTA_SETTING_KEY = "ui_test_santa"
DEFAULT_SANTA = True

#: Гирлянда по верхнему краю главного окна.
GARLAND_SETTING_KEY = "ui_ny_garland"
DEFAULT_GARLAND = True

#: Ёлка достижений в кабинете «Мой прогресс».
TREE_SETTING_KEY = "ui_ny_tree"
DEFAULT_TREE = True

#: Праздничное оформление экрана результата теста.
RESULT_SETTING_KEY = "ui_ny_result"
DEFAULT_RESULT = True

#: Ёлочный шар на нитке, который висит у курсора.
CURSOR_SETTING_KEY = "ui_ny_cursor"
DEFAULT_CURSOR = True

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


def _as_enabled(value: object, default: bool = DEFAULT_ENABLED) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return default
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


def load_santa(base_path: str) -> bool:
    """Показывать ли Деда Мороза в углу страницы «Тестирование»."""
    return _load_flag(base_path, SANTA_SETTING_KEY, DEFAULT_SANTA)


def save_santa(base_path: str, enabled: bool) -> bool:
    """Сохраняет режим «Дед Мороз на углу» в общей базе."""
    return _save_flag(base_path, SANTA_SETTING_KEY, enabled)


def _load_flag(base_path: str, key: str, default: bool) -> bool:
    """Читает булеву настройку; при ошибке — значение по умолчанию."""
    try:
        raw = settings_repo.get_setting(base_path, key, None)
    except Exception:  # noqa: BLE001 — украшение не важнее запуска
        return default
    return _as_enabled(raw, default)


def _save_flag(base_path: str, key: str, enabled: bool) -> bool:
    value = bool(enabled)
    settings_repo.set_setting(base_path, key, "1" if value else "0")
    return value


def load_garland(base_path: str) -> bool:
    """Показывать ли гирлянду по верхнему краю главного окна."""
    return _load_flag(base_path, GARLAND_SETTING_KEY, DEFAULT_GARLAND)


def save_garland(base_path: str, enabled: bool) -> bool:
    return _save_flag(base_path, GARLAND_SETTING_KEY, enabled)


def load_tree(base_path: str) -> bool:
    """Показывать ли ёлку достижений в кабинете «Мой прогресс»."""
    return _load_flag(base_path, TREE_SETTING_KEY, DEFAULT_TREE)


def save_tree(base_path: str, enabled: bool) -> bool:
    return _save_flag(base_path, TREE_SETTING_KEY, enabled)


def load_result(base_path: str) -> bool:
    """Украшать ли экран результата теста к Новому году."""
    return _load_flag(base_path, RESULT_SETTING_KEY, DEFAULT_RESULT)


def save_result(base_path: str, enabled: bool) -> bool:
    return _save_flag(base_path, RESULT_SETTING_KEY, enabled)


def load_cursor(base_path: str) -> bool:
    """Висит ли ёлочный шар у курсора."""
    return _load_flag(base_path, CURSOR_SETTING_KEY, DEFAULT_CURSOR)


def save_cursor(base_path: str, enabled: bool) -> bool:
    return _save_flag(base_path, CURSOR_SETTING_KEY, enabled)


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


class CornerSantaOverlay(QWidget):
    """Дед Мороз сидит на верхнем правом углу карточки «Данные ученика».

    Картинка рисуется вектором, поэтому не зависит от набора иконок и
    масштаба экрана. Слой прозрачен для мыши: выбор класса, ФИО и кнопки
    под ним работают как обычно. Ноги и помпон шапки слегка покачиваются.
    """

    FRAME_MS = 80

    #: Логическая система координат рисунка (в ней заданы все точки).
    DESIGN_WIDTH = 162.0
    DESIGN_HEIGHT = 214.0
    PAD_TOP = 6.0

    #: Размер виджета на экране: рисунок вписан в него без искажений.
    WIDTH = 138
    HEIGHT = 182
    MARGIN_RIGHT = 8
    MARGIN_TOP = 0

    #: Насколько центр фигуры смещён влево от правого края карточки.
    ANCHOR_SHIFT_X = 12

    #: Доля высоты виджета до линии «сидения» — по ней фигура ставится на
    #: верхнюю кромку карточки.
    SEAT_RATIO = 0.58

    #: На совсем узкой странице украшение не показываем.
    MIN_PAGE_WIDTH = 420

    def __init__(
        self,
        parent: QWidget | None = None,
        enabled: bool = DEFAULT_SANTA,
        anchor: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._anchor = anchor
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

    def set_anchor(self, anchor: QWidget | None) -> None:
        self._anchor = anchor
        self.place()

    def place(self) -> None:
        """Ставит фигуру на верхнюю кромку карточки, свесив ноги вниз."""
        parent = self.parentWidget()
        if parent is None:
            return
        if parent.width() < self.MIN_PAGE_WIDTH:
            self.hide()
            return
        anchor = self._anchor
        if anchor is not None and anchor.parentWidget() is parent:
            corner = anchor.mapTo(parent, QPoint(0, 0))
            right = corner.x() + anchor.width()
            x = right - self.ANCHOR_SHIFT_X - self.width() // 2
            y = corner.y() - int(round(self.height() * self.SEAT_RATIO))
        else:
            x = parent.width() - self.width() - self.MARGIN_RIGHT
            y = self.MARGIN_TOP
        self.move(max(0, x), max(0, y))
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
            painter.scale(
                width / self.DESIGN_WIDTH, height / self.DESIGN_HEIGHT
            )
            painter.translate(0.0, self.PAD_TOP)
            self._paint_figure(painter)
        finally:
            painter.end()

    def _paint_figure(self, painter: QPainter) -> None:
        dark = Theme.is_dark()
        cx = 81.0
        seat = 118.0
        head_y = 36.0

        red = QColor("#D62F2F")
        red_dark = QColor("#A61F1F")
        red_light = QColor("#EC4B4B")
        fur = QColor("#FFFFFF")
        skin = QColor("#F7D3AF")
        boot = QColor("#7C1A1A")
        gold = QColor("#E9B949")
        coal = QColor("#3A3540")
        cheek = QColor("#F09A86")

        # Мягкая тень под карнизом, на котором сидит Дед Мороз.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(30, 55, 95, 26))
        painter.drawEllipse(QPointF(cx, seat + 20.0), 56.0, 9.0)

        # Ноги: слегка покачиваются, будто и правда свесил их с карниза.
        swing_left = math.sin(self._phase * 1.7) * 3.2
        swing_right = math.sin(self._phase * 1.7 + 0.6) * 3.2
        leg_pen = QPen(red_dark, 13.0, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(leg_pen)
        painter.drawLine(
            QPointF(cx - 12.0, seat - 2.0), QPointF(cx - 20.0, seat + 40.0)
        )
        painter.drawLine(
            QPointF(cx - 20.0, seat + 40.0),
            QPointF(cx - 19.0 + swing_left, seat + 70.0),
        )
        painter.drawLine(
            QPointF(cx + 12.0, seat - 2.0), QPointF(cx + 22.0, seat + 38.0)
        )
        painter.drawLine(
            QPointF(cx + 22.0, seat + 38.0),
            QPointF(cx + 23.0 + swing_right, seat + 68.0),
        )

        # Валенки.
        painter.setPen(Qt.NoPen)
        for offset_x, offset_y, angle in (
            (cx - 19.0 + swing_left, seat + 70.0, -7.0),
            (cx + 23.0 + swing_right, seat + 68.0, 7.0),
        ):
            painter.save()
            painter.translate(offset_x, offset_y)
            painter.rotate(angle)
            painter.setBrush(boot)
            painter.drawRoundedRect(QRectF(-10.0, -12.0, 20.0, 27.0), 8.0, 8.0)
            painter.setBrush(QColor("#5E1010"))
            painter.drawEllipse(QRectF(-13.0, 4.0, 26.0, 13.0))
            painter.restore()

        # Снежный карниз: ноги уходят за его передний край и свисают вниз.
        snow_top = QColor(255, 255, 255)
        snow_bottom = QColor(214, 227, 245) if not dark else QColor(198, 213, 235)
        snow_grad = QLinearGradient(0.0, seat - 8.0, 0.0, seat + 16.0)
        snow_grad.setColorAt(0.0, snow_top)
        snow_grad.setColorAt(1.0, snow_bottom)
        painter.setBrush(snow_grad)
        painter.drawEllipse(QPointF(cx - 4.0, seat + 6.0), 52.0, 11.0)
        painter.drawEllipse(QPointF(cx + 30.0, seat + 4.0), 22.0, 8.0)
        painter.drawEllipse(QPointF(cx - 38.0, seat + 5.0), 18.0, 7.0)
        painter.setBrush(
            QColor(226, 236, 250) if not dark else QColor(186, 203, 228)
        )
        painter.drawEllipse(QPointF(cx, seat + 11.0), 52.0, 6.0)

        # Шуба: трапеция с белой опушкой по низу.
        coat = QPainterPath()
        coat.moveTo(cx - 27.0, seat - 50.0)
        coat.quadTo(cx - 31.0, seat - 22.0, cx - 30.0, seat + 2.0)
        coat.quadTo(cx, seat + 11.0, cx + 30.0, seat + 2.0)
        coat.quadTo(cx + 31.0, seat - 22.0, cx + 27.0, seat - 50.0)
        coat.quadTo(cx, seat - 58.0, cx - 27.0, seat - 50.0)
        coat.closeSubpath()
        coat_grad = QLinearGradient(cx - 30.0, 0.0, cx + 30.0, 0.0)
        coat_grad.setColorAt(0.0, red_dark)
        coat_grad.setColorAt(0.5, red_light)
        coat_grad.setColorAt(1.0, red_dark)
        painter.setPen(Qt.NoPen)
        painter.setBrush(coat_grad)
        painter.drawPath(coat)

        hem = QPainterPath()
        hem.moveTo(cx - 30.0, seat - 2.0)
        hem.quadTo(cx, seat + 7.0, cx + 30.0, seat - 2.0)
        hem.lineTo(cx + 30.0, seat + 6.0)
        hem.quadTo(cx, seat + 15.0, cx - 30.0, seat + 6.0)
        hem.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(hem)

        # Белая полоса по борту.
        trim = QPainterPath()
        trim.moveTo(cx - 5.0, seat - 49.0)
        trim.lineTo(cx + 5.0, seat - 49.0)
        trim.lineTo(cx + 7.0, seat + 4.0)
        trim.lineTo(cx - 7.0, seat + 4.0)
        trim.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(trim)

        # Пояс с пряжкой.
        painter.setBrush(QColor("#701414"))
        painter.drawRect(QRectF(cx - 30.0, seat - 26.0, 60.0, 8.0))
        painter.setBrush(gold)
        painter.drawRect(QRectF(cx - 6.0, seat - 28.0, 12.0, 13.0))
        painter.setBrush(QColor("#701414"))
        painter.drawRect(QRectF(cx - 2.5, seat - 24.5, 5.0, 6.0))

        # Руки лежат на карнизе.
        arm_pen = QPen(red, 8.0, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(arm_pen)
        painter.drawLine(
            QPointF(cx - 26.0, seat - 46.0), QPointF(cx - 40.0, seat - 8.0)
        )
        painter.drawLine(
            QPointF(cx + 26.0, seat - 46.0), QPointF(cx + 40.0, seat - 8.0)
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(fur)
        painter.drawEllipse(QPointF(cx - 41.0, seat - 7.0), 6.0, 5.0)
        painter.drawEllipse(QPointF(cx + 41.0, seat - 7.0), 6.0, 5.0)

        # Голова и борода.
        painter.setBrush(skin)
        painter.drawEllipse(QPointF(cx, head_y), 17.0, 17.0)
        beard = QPainterPath()
        beard.moveTo(cx - 15.0, head_y + 2.0)
        beard.cubicTo(
            cx - 20.0, head_y + 18.0,
            cx - 9.0, head_y + 34.0, cx, head_y + 36.0,
        )
        beard.cubicTo(
            cx + 9.0, head_y + 34.0,
            cx + 20.0, head_y + 18.0, cx + 15.0, head_y + 2.0,
        )
        beard.closeSubpath()
        painter.setBrush(fur)
        painter.drawPath(beard)

        # Усы, нос, глаза и румянец.
        painter.drawEllipse(QPointF(cx - 6.0, head_y + 10.0), 7.5, 4.0)
        painter.drawEllipse(QPointF(cx + 6.0, head_y + 10.0), 7.5, 4.0)
        painter.setBrush(QColor("#E9A17A"))
        painter.drawEllipse(QPointF(cx, head_y + 5.0), 3.4, 3.0)
        painter.setBrush(coal)
        painter.drawEllipse(QPointF(cx - 6.5, head_y - 2.0), 1.8, 2.0)
        painter.drawEllipse(QPointF(cx + 6.5, head_y - 2.0), 1.8, 2.0)
        rosy = QColor(cheek)
        rosy.setAlpha(120)
        painter.setBrush(rosy)
        painter.drawEllipse(QPointF(cx - 9.5, head_y + 3.0), 4.0, 3.0)
        painter.drawEllipse(QPointF(cx + 9.5, head_y + 3.0), 4.0, 3.0)

        # Красная шапка с белой опушкой и помпоном.
        painter.setBrush(red)
        hat = QPainterPath()
        hat.moveTo(cx - 18.0, head_y - 13.0)
        hat.quadTo(cx - 14.0, head_y - 30.0, cx + 2.0, head_y - 33.0)
        hat.quadTo(cx + 15.0, head_y - 31.0, cx + 18.0, head_y - 13.0)
        hat.closeSubpath()
        painter.drawPath(hat)
        painter.setBrush(fur)
        painter.drawRoundedRect(
            QRectF(cx - 20.0, head_y - 18.0, 40.0, 9.0), 4.5, 4.5
        )
        pom_x = cx + 12.0 + math.sin(self._phase * 1.3) * 2.0
        painter.drawEllipse(QPointF(pom_x, head_y - 34.0), 6.0, 6.0)

        # Немного искрящегося снега вокруг.
        sparkle_blue = QColor(150, 190, 235, 200) if not dark else QColor(180, 210, 245, 200)
        painter.setPen(Qt.NoPen)
        for index, (px, py, radius) in enumerate(
            (
                (18.0, 60.0, 2.0),
                (146.0, 52.0, 1.6),
                (152.0, 96.0, 2.2),
                (40.0, 158.0, 1.6),
                (132.0, 176.0, 2.0),
                (96.0, 200.0, 1.4),
            )
        ):
            alpha = 70 + int(
                110 * abs(math.sin(self._phase * 1.9 + index * 1.3))
            )
            color = QColor(sparkle_blue)
            color.setAlpha(min(230, alpha))
            painter.setBrush(color)
            painter.drawEllipse(QPointF(px, py), radius, radius)

