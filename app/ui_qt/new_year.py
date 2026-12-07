"""«Новогоднее настроение» в окне тестирования: маленький Дед Мороз.

Слой живёт поверх окна теста, но не мешает работе: он прозрачен для мыши,
а таймер крутится только пока слой видим. Сценарии выбираются случайно и
привязаны к элементам окна теста:

* Дед Мороз идёт по низу карточки задания с посохом;
* ползёт на четвереньках с мешком подарков;
* приставляет лестницу к краю карточки задания, залезает, машет и уходит.

Отдельно на странице выбора ученика («Тестирование») на верхнем правом
углу карточки «Данные ученика» сидит Дед Мороз и свесил ноги: пока ученик
не выбран — спокойно ждёт со свитком, а когда данные готовы — поднимает
светящийся фонарик и машет.

Оба режима общие для всех компьютеров сети: они хранятся в таблице
``settings`` под ключами ``ui_test_newyear`` и ``ui_test_santa`` и
переключаются в разделе «Оформление» админки рядом с эффектом главной
страницы.
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from app.core import settings_repo
from app.ui_qt.new_year_art import (
    draw_santa_crawling,
    draw_santa_sitting,
    draw_santa_standing,
    draw_snowflake,
)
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

#: Сколько секунд слой стоит «пустым» между сценариями.
PAUSE_MIN = 6.0
PAUSE_MAX = 11.0

#: Доля высоты окна, которую занимает фигурка (с шапкой).
FIGURE_SHARE = 0.095
FIGURE_MIN = 54.0
FIGURE_MAX = 84.0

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
        self._canvas_card: QWidget | None = None
        self._sidebar: QWidget | None = None
        self._cheered = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
            self._timer.start()

    # ------------------------------------------------------------- состояние
    def enabled(self) -> bool:
        return self._enabled

    def set_anchors(
        self,
        *,
        canvas_card: QWidget | None = None,
        sidebar: QWidget | None = None,
    ) -> None:
        """Привязывает дорожку и лестницу к карточке задания и панели ответов."""
        self._canvas_card = canvas_card
        self._sidebar = sidebar
        self.update()

    def notify_all_answered(self) -> None:
        """Короткий приветственный жест, когда ученик ответил на все задания."""
        if not self._enabled or self._cheered or self._mode != "idle":
            return
        self._cheered = True
        self._scene = "cheer"
        self._mode = "scene"
        self._t = 0.0
        self._dur = 4.6
        self._dir = -1
        self._anchor = 0.88
        self.update()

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
            # Лестница приставляется к краю карточки задания или панели ответов.
            if self._dir > 0:
                self._anchor = self._rng.uniform(0.06, 0.14)
            else:
                self._anchor = self._rng.uniform(0.86, 0.94)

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
        card = self._canvas_card
        if card is not None and card.isVisible() and card.width() > 160:
            tl = card.mapTo(self, QPoint(0, 0))
            left = max(8.0, float(tl.x()) + 10.0)
            right = min(width - 10.0, float(tl.x() + card.width()) - 10.0)
            if right > left + 120.0:
                return left, right
        left = 10.0
        sidebar = self._sidebar
        if sidebar is not None and sidebar.isVisible() and width > SMALL_WINDOW:
            right = max(left + 120.0, width - float(sidebar.width()) - 12.0)
        elif width > SMALL_WINDOW:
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
        card = self._canvas_card
        if card is not None and card.isVisible() and card.height() > 120:
            tl = card.mapTo(self, QPoint(0, 0))
            bottom = float(tl.y() + card.height()) - 3.0
            if 100.0 < bottom <= float(self.height()):
                return bottom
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
            elif self._scene == "cheer":
                self._paint_cheer(painter, p)
        finally:
            painter.end()

    def _paint_walk(self, painter: QPainter, p: float) -> None:
        start = -0.08 if self._dir > 0 else 1.08
        end = 1.08 if self._dir > 0 else -0.08
        norm = _lerp(start, end, p)
        height = self._figure_height()
        bob = abs(math.sin(self._elapsed * 7.0)) * height * 0.035
        draw_santa_standing(
            painter,
            self._x_at(norm),
            self._ground() - bob,
            height,
            self._dir,
            "walk",
            self._elapsed,
        )

    def _paint_crawl(self, painter: QPainter, p: float) -> None:
        start = 1.08 if self._dir > 0 else -0.08
        end = -0.08 if self._dir > 0 else 1.08
        norm = _lerp(start, end, p)
        height = self._figure_height() * 0.68
        draw_santa_crawling(
            painter,
            self._x_at(norm),
            self._ground(),
            height,
            -self._dir,
            self._elapsed,
        )

    def _paint_cheer(self, painter: QPainter, p: float) -> None:
        # Выглядывает у правого края карточки задания, машет флажком и уходит.
        if p < 0.25:
            norm = _lerp(1.08, 0.90, _smooth(p / 0.25))
            pose = "walk"
            facing = -1
        elif p < 0.78:
            norm = 0.90
            pose = "flag"
            facing = -1
        else:
            norm = _lerp(0.90, 1.08, _smooth((p - 0.78) / 0.22))
            pose = "walk"
            facing = 1
        height = self._figure_height()
        bob = abs(math.sin(self._elapsed * 7.0)) * height * 0.03 if pose == "walk" else 0.0
        draw_santa_standing(
            painter,
            self._x_at(norm),
            self._ground() - bob,
            height,
            facing,
            pose,
            self._elapsed,
        )

    def _paint_ladder_scene(self, painter: QPainter, p: float) -> None:
        entry = -0.08 if self._dir > 0 else 1.08
        # 0.00–0.22 — подходит к краю карточки, 0.22–0.32 — ставит лестницу,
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

        draw_santa_standing(
            painter, cx, feet_y, height, facing, pose, self._elapsed
        )

    def _paint_ladder(
        self,
        painter: QPainter,
        cx: float,
        ground: float,
        height: float,
        progress: float,
        facing: int,
    ) -> None:
        """Деревянная стремянка вдоль края карточки задания."""
        painter.save()
        painter.setOpacity(_clamp(progress))
        painter.translate(cx, ground)
        painter.rotate(-5.0 * facing)
        half = max(13.0, height * 0.11)
        wood = QColor("#B27A3F")
        edge = QColor("#7C5124")
        rail = max(1.8, height * 0.018)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(20, 35, 60, 35))
        painter.drawEllipse(QPointF(0.0, 2.0), half * 1.4, 3.0)

        painter.setPen(QPen(edge, rail + 0.9, Qt.SolidLine, Qt.RoundCap))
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
    под ним работают как обычно. Реагирует на заполнение формы: пока ученик
    не выбран, спокойно ждёт со свитком, а когда данные готовы — поднимает
    фонарик и машет.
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
    ANCHOR_SHIFT_X = 14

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
        self._ready = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
            self._timer.start()

    # ------------------------------------------------------------- состояние
    def enabled(self) -> bool:
        return self._enabled

    def set_ready(self, ready: bool) -> None:
        """Переключает настроение Деда Мороза: ждёт ученика или готов к старту."""
        ready = bool(ready)
        if ready != self._ready:
            self._ready = ready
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
        draw_santa_sitting(painter, 81.0, 118.0, self._phase, ready=self._ready)

        # Искрящиеся снежинки вокруг сидящего Деда Мороза.
        sparkle_blue = QColor(150, 190, 235, 210) if not dark else QColor(186, 218, 250, 210)
        for index, (px, py, radius) in enumerate(
            (
                (18.0, 58.0, 2.6),
                (146.0, 50.0, 2.0),
                (152.0, 96.0, 3.0),
                (38.0, 158.0, 2.0),
                (132.0, 176.0, 2.6),
                (96.0, 198.0, 1.8),
            )
        ):
            alpha = 75 + int(115 * abs(math.sin(self._phase * 1.9 + index * 1.3)))
            color = QColor(sparkle_blue)
            color.setAlpha(min(230, alpha))
            if index % 2 == 0:
                draw_snowflake(
                    painter,
                    QPointF(px, py),
                    radius * 1.6,
                    color,
                    angle=self._phase * 0.4 + index,
                    line_width=0.9,
                )
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(px, py), radius, radius)
