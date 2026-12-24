"""«Новогоднее настроение» в окне тестирования: маленький Дед Мороз.

Слой живёт поверх окна теста, но не мешает работе: он прозрачен для мыши,
а таймер крутится только пока слой видим. Сценарии выбираются случайно и
привязаны к элементам окна теста:

* Дед Мороз идёт по низу карточки задания с посохом;
* ползёт на четвереньках с мешком подарков;
* приставляет лестницу к краю карточки задания, залезает, машет и уходит.

Рядом с карточкой задания раньше сидел кот-экзаменатор. Теперь эта
пасхалка живёт в окне «Мой прогресс»: как только класс и ФИО выбраны,
в правом нижнем углу появляется крошечное ухо кошки Ириски (ключ
``ui_egg_cat``). Щелчок по нему даёт ученику достижение, но не меняет ни
ответы, ни таймер, ни журнал.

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
import time
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from app.core import settings_repo
from app.ui_qt.eggs_ui import ClickEgg
from app.ui_qt.new_year_art import (
    draw_santa_crawling,
    draw_santa_sitting,
    draw_santa_standing,
    draw_snowflake,
    draw_sparkle_star,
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

#: Сколько раз нужно щёлкнуть по Деду Морозу, чтобы вышел Гринч.
SANTA_CLICKS_TO_GRINCH = 20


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


@dataclass
class _TestBurst:
    x: float
    y: float
    vx: float
    vy: float
    size: float
    angle: float
    spin: float
    life: float
    max_life: float
    kind: str
    color: QColor


_PROGRESS_BULB_COLORS = (
    "#F4CA4E",
    "#34C759",
    "#E63E3E",
    "#4A90E2",
    "#EC6AA8",
    "#38D0D0",
)


class NewYearOverlay(QWidget):
    """Прозрачный слой с гуляющим Дедом Морозом и прогресс-гирляндой поверх окна теста."""

    FRAME_MS = 40

    SCENES = ("walk", "crawl", "ladder")

    #: 20 щелчков по Деду Морозу — и за кнопкой приходит Гринч.
    santa_limit_reached = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        enabled: bool = DEFAULT_ENABLED,
    ):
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
        self._canvas: QWidget | None = None
        self._tick_seq = 0
        self._prev_dirty_region: QRegion | None = None
        self._cheered = False
        self._answered = 0
        self._total = 0
        self._bursts: list[_TestBurst] = []
        self._hop_left = 0.0
        self._last_santa_rect: QRectF | None = None
        self._santa_clicks = 0
        self._santa_dismissed = False
        self._last_click_key: tuple[int, int, int] | None = None
        self._last_click_at = 0.0
        self._filter_installed = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
            self._timer.start()
            self._set_filter_active(True)

    # ------------------------------------------------------------- состояние
    def enabled(self) -> bool:
        return self._enabled

    def _set_filter_active(self, active: bool) -> None:
        app = QApplication.instance()
        if app is None:
            return
        if active and not self._filter_installed:
            app.installEventFilter(self)
            self._filter_installed = True
        elif not active and self._filter_installed:
            app.removeEventFilter(self)
            self._filter_installed = False

    def set_anchors(
        self,
        *,
        canvas_card: QWidget | None = None,
        sidebar: QWidget | None = None,
        canvas: QWidget | None = None,
    ) -> None:
        """Привязывает дорожку, лестницу и гирлянду к карточке задания и панели ответов."""
        self._canvas_card = canvas_card
        self._sidebar = sidebar
        self._canvas = canvas
        self.update()

    def set_progress(self, answered: int, total: int) -> None:
        """Обновляет число зажжённых огоньков на карточке задания."""
        prev = self._answered
        self._answered = max(0, int(answered))
        self._total = max(0, int(total))
        if self._enabled and self._answered > prev and self._total > 0:
            bulb_pt = self._progress_bulb_pos(self._answered - 1)
            if bulb_pt is not None:
                self._spawn_burst(bulb_pt.x(), bulb_pt.y() + 4.0, count=9, stars=True)
        self.update()

    def notify_all_answered(self) -> None:
        """Короткий приветственный жест, когда ученик ответил на все задания."""
        if (
            not self._enabled
            or self._santa_dismissed
            or self._cheered
            or self._mode != "idle"
        ):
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
                self._set_filter_active(True)
        else:
            self._timer.stop()
            self._set_filter_active(False)
            self._mode = "idle"
            self._t = 0.0
            self._bursts.clear()
            self._last_santa_rect = None
        self.update()

    def start(self) -> None:
        if self._enabled and not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.start()
        if self._enabled:
            self._set_filter_active(True)
        self.raise_()

    def hideEvent(self, event):  # noqa: N802
        self.stop()
        self._set_filter_active(False)
        super().hideEvent(event)

    def _spawn_burst(
        self, x: float, y: float, *, count: int = 14, stars: bool = False
    ) -> None:
        dark = Theme.is_dark()
        flake_col = QColor("#FFFFFF") if dark else QColor("#8EC0F0")
        for idx in range(count):
            ang = self._rng.uniform(-math.pi * 0.92, -math.pi * 0.08)
            spd = self._rng.uniform(42.0, 125.0)
            is_star = stars and idx % 2 == 0
            col = (
                QColor(self._rng.choice(_PROGRESS_BULB_COLORS))
                if is_star
                else QColor(flake_col)
            )
            max_life = self._rng.uniform(0.55, 1.05)
            self._bursts.append(
                _TestBurst(
                    x=x + self._rng.uniform(-6.0, 6.0),
                    y=y + self._rng.uniform(-4.0, 4.0),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 12.0,
                    size=self._rng.uniform(3.2, 6.2),
                    angle=self._rng.uniform(0.0, math.tau),
                    spin=self._rng.uniform(-4.5, 4.5),
                    life=max_life,
                    max_life=max_life,
                    kind="star" if is_star else ("flake" if idx % 2 == 0 else "dot"),
                    color=col,
                )
            )
        if len(self._bursts) > 120:
            self._bursts = self._bursts[-120:]

    def _click_santa(self, pt: QPointF) -> None:
        """Считает щелчки по Деду Морозу и на двадцатом выпускает Гринча."""
        if self._santa_dismissed:
            return
        self._hop_left = 0.44
        self._spawn_burst(pt.x(), pt.y() - 8.0, count=16, stars=True)
        self._santa_clicks += 1
        if self._santa_clicks >= SANTA_CLICKS_TO_GRINCH:
            self._spawn_burst(pt.x(), pt.y() - 8.0, count=30, stars=True)
            self.dismiss_santa()
            self.santa_limit_reached.emit()
            return
        self.update()

    def dismiss_santa(self) -> None:
        """Убирает гуляющего Деда Мороза до конца попытки (гирлянда остаётся)."""
        if self._santa_dismissed:
            return
        self._santa_dismissed = True
        self._mode = "idle"
        self._scene = ""
        self._t = 0.0
        self._last_santa_rect = None
        self.update()

    def eventFilter(self, obj, event):  # noqa: N802
        if (
            self._enabled
            and self.isVisible()
            and event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
            and getattr(event, "button", lambda: None)() == Qt.LeftButton
        ):
            try:
                gpos = event.globalPosition().toPoint()
                local = self.mapFromGlobal(gpos)
            except Exception:
                return False
            if self.rect().contains(local):
                # Слой прозрачен для мыши, поэтому один физический щелчок
                # приходит сюда несколько раз — по мере всплытия события от
                # дочернего виджета к родителям. Считаем его только один раз.
                try:
                    stamp = int(event.timestamp())
                except Exception:
                    stamp = 0
                now = time.monotonic()
                key = (stamp, gpos.x(), gpos.y())
                if self._last_click_key is not None:
                    same_spot = self._last_click_key[1:] == key[1:]
                    same_stamp = (
                        stamp > 0
                        and self._last_click_key[0] > 0
                        and self._last_click_key[0] == stamp
                    )
                    time_fallback = (
                        (stamp == 0 or self._last_click_key[0] == 0)
                        and now - self._last_click_at < 0.03
                    )
                    if same_spot and (same_stamp or time_fallback):
                        return False
                self._last_click_key = key
                self._last_click_at = now
                pt = QPointF(local)
                if (
                    self._last_santa_rect is not None
                    and self._last_santa_rect.contains(pt)
                ):
                    self._click_santa(pt)
                else:
                    strip = self._card_top_strip()
                    if strip is not None and strip.contains(pt):
                        self._spawn_burst(pt.x(), strip.top() + 5.0, count=12, stars=False)
                        self.update()
        return False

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

    def _active_dirty_region(self, *, include_garland: bool) -> QRegion:
        """Локальная область анимации, чтобы не перерисовывать весь холст теста 25 раз/с."""
        region = QRegion()
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return region
        if include_garland and self._total > 0:
            strip = self._card_top_strip()
            if strip is not None:
                region |= strip.adjusted(-16.0, -14.0, 16.0, 18.0).toAlignedRect()
        if self._mode == "scene" or self._hop_left > 0.0:
            fig_h = self._figure_height()
            ground = self._ground()
            left, right = self._track()
            if self._scene == "ladder":
                ladder_h = max(90.0, min(170.0, h * 0.17))
                top_y = ground - ladder_h - fig_h - 32.0
            else:
                top_y = ground - fig_h * 1.45 - 24.0
            band = QRectF(
                max(0.0, left - fig_h * 1.2 - 24.0),
                max(0.0, top_y),
                min(float(w), (right - left) + fig_h * 2.4 + 48.0),
                min(float(h), ground - max(0.0, top_y) + 28.0),
            )
            region |= band.toAlignedRect()
        if self._bursts:
            bx1 = min(p.x - p.size - 10.0 for p in self._bursts)
            by1 = min(p.y - p.size - 10.0 for p in self._bursts)
            bx2 = max(p.x + p.size + 10.0 for p in self._bursts)
            by2 = max(p.y + p.size + 10.0 for p in self._bursts)
            region |= QRectF(bx1, by1, bx2 - bx1, by2 - by1).toAlignedRect()
        return region

    def _advance(self) -> None:
        if not self._enabled:
            return
        # Пока ученик ведёт линию пером по черновику, не конкурируем с ним за
        # перерисовку окна теста — анимация плавно продолжится после отпускания мыши.
        canvas = self._canvas
        if canvas is not None:
            is_drawing = getattr(canvas, "is_actively_drawing", None)
            if callable(is_drawing) and is_drawing():
                return

        self._tick_seq += 1
        dt = self.FRAME_MS / 1000.0
        self._elapsed += dt
        was_animating = (
            self._mode != "idle" or bool(self._bursts) or self._hop_left > 0.0
        )
        if self._hop_left > 0.0:
            self._hop_left = max(0.0, self._hop_left - dt)
        if self._bursts:
            alive: list[_TestBurst] = []
            for p in self._bursts:
                p.life -= dt
                if p.life <= 0.0:
                    continue
                p.vy += 170.0 * dt
                p.vx *= 1.0 - min(0.8, dt * 1.4)
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.angle += p.spin * dt
                alive.append(p)
            self._bursts = alive
        if self._mode == "idle":
            if not self._santa_dismissed:
                self._pause -= dt
                if self._pause <= 0.0:
                    self._start_scene()
        else:
            self._t += dt
            if self._t >= self._dur:
                self._mode = "idle"
                self._scene = ""
                self._t = 0.0
                self._last_santa_rect = None
                self._pause = self._rng.uniform(PAUSE_MIN, PAUSE_MAX)

        now_animating = (
            self._mode != "idle" or bool(self._bursts) or self._hop_left > 0.0
        )
        garland_pulse = self._answered > 0 and (self._tick_seq % 4 == 0)
        if not now_animating and not was_animating and not garland_pulse:
            return

        current_region = self._active_dirty_region(include_garland=garland_pulse)
        dirty = QRegion(current_region)
        if self._prev_dirty_region is not None:
            dirty |= self._prev_dirty_region
        self._prev_dirty_region = current_region if now_animating else None
        if not dirty.isEmpty():
            self.update(dirty)

    # ------------------------------------------------------------- геометрия
    def _card_top_strip(self) -> QRectF | None:
        card = self._canvas_card
        if card is None or not card.isVisible() or card.width() < 160:
            return None
        tl = self.mapFromGlobal(card.mapToGlobal(QPoint(0, 0)))
        return QRectF(float(tl.x()) + 14.0, float(tl.y()) - 4.0, float(card.width()) - 28.0, 22.0)

    def _progress_bulb_pos(self, index: int) -> QPointF | None:
        strip = self._card_top_strip()
        if strip is None or self._total <= 0:
            return None
        bulbs = min(24, self._total)
        idx = min(bulbs - 1, max(0, int(round(index * (bulbs - 1) / max(1, self._total - 1))))) if self._total > 1 else 0
        t = (idx + 0.5) / float(bulbs)
        x = strip.left() + strip.width() * t
        y = strip.top() + 5.0 + 4.5 * math.sin(math.pi * t)
        return QPointF(x, y)

    def _track(self) -> tuple[float, float]:
        width = float(self.width())
        card = self._canvas_card
        if card is not None and card.isVisible() and card.width() > 160:
            tl = self.mapFromGlobal(card.mapToGlobal(QPoint(0, 0)))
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
            tl = self.mapFromGlobal(card.mapToGlobal(QPoint(0, 0)))
            bottom = float(tl.y() + card.height()) - 3.0
            if 100.0 < bottom <= float(self.height()):
                return bottom
        return float(self.height()) - 6.0

    def _hop_offset(self, height: float) -> float:
        if self._hop_left <= 0.0:
            return 0.0
        k = 1.0 - self._hop_left / 0.44
        return math.sin(math.pi * k) * height * 0.24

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
            self._paint_progress_garland(painter)
            if self._mode == "scene" and self._dur > 0.0:
                p = _clamp(self._t / self._dur)
                if self._scene == "walk":
                    self._paint_walk(painter, p)
                elif self._scene == "crawl":
                    self._paint_crawl(painter, p)
                elif self._scene == "ladder":
                    self._paint_ladder_scene(painter, p)
                elif self._scene == "cheer":
                    self._paint_cheer(painter, p)
            else:
                self._last_santa_rect = None
            self._paint_bursts(painter)
        finally:
            painter.end()

    def _paint_progress_garland(self, painter: QPainter) -> None:
        """Тонкая новогодняя прогресс-гирлянда вдоль верхней кромки карточки задания."""
        strip = self._card_top_strip()
        if strip is None or self._total <= 0:
            return
        dark = Theme.is_dark()
        bulbs = min(24, self._total)
        lit_count = (
            bulbs
            if self._answered >= self._total
            else int(round(bulbs * (self._answered / float(self._total))))
        )
        all_lit = self._answered >= self._total and self._total > 0

        # Тонкий провод гирлянды с лёгким провисом.
        wire = QPainterPath()
        x0, x1 = strip.left(), strip.right()
        y0 = strip.top() + 5.0
        wire.moveTo(x0, y0)
        wire.quadTo((x0 + x1) * 0.5, y0 + 9.0, x1, y0)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(45, 92, 62, 145 if dark else 115), 1.4, Qt.SolidLine, Qt.RoundCap))
        painter.drawPath(wire)

        painter.setPen(Qt.NoPen)
        for idx in range(bulbs):
            t = (idx + 0.5) / float(bulbs)
            bx = x0 + (x1 - x0) * t
            by = y0 + 4.5 * math.sin(math.pi * t) + 2.5
            is_lit = idx < lit_count
            if not is_lit:
                painter.setBrush(QColor(170, 188, 208, 70 if dark else 95))
                painter.drawEllipse(QPointF(bx, by), 2.3, 2.8)
                continue

            col = QColor(_PROGRESS_BULB_COLORS[idx % len(_PROGRESS_BULB_COLORS)])
            wave = (
                0.55 + 0.45 * math.sin(self._elapsed * 3.2 - idx * 0.55)
                if all_lit
                else 0.78 + 0.22 * math.sin(self._elapsed * 1.8 + idx)
            )
            halo = QRadialGradient(QPointF(bx, by), 8.5)
            hc = QColor(col)
            hc.setAlpha(int((95 if dark else 70) * wave))
            he = QColor(col)
            he.setAlpha(0)
            halo.setColorAt(0.0, hc)
            halo.setColorAt(1.0, he)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(bx, by), 8.5, 8.5)

            painter.setBrush(col)
            painter.drawEllipse(QPointF(bx, by), 2.7, 3.3)
            painter.setBrush(QColor(255, 255, 255, int(190 * wave)))
            painter.drawEllipse(QPointF(bx - 0.7, by - 0.9), 0.9, 1.1)

    def _paint_bursts(self, painter: QPainter) -> None:
        if not self._bursts:
            return
        for p in self._bursts:
            alpha = int(245 * _clamp(p.life / max(0.01, p.max_life)))
            col = QColor(p.color)
            col.setAlpha(alpha)
            if p.kind == "star":
                draw_sparkle_star(
                    painter,
                    QPointF(p.x, p.y),
                    p.size * 0.75,
                    p.size * 0.30,
                    col,
                    points=4,
                    glow=False,
                    rotation=p.angle,
                )
            elif p.kind == "flake":
                draw_snowflake(
                    painter,
                    QPointF(p.x, p.y),
                    p.size * 0.85,
                    col,
                    angle=p.angle,
                    line_width=1.0,
                )
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(col)
                painter.drawEllipse(QPointF(p.x, p.y), p.size * 0.36, p.size * 0.36)

    def _paint_walk(self, painter: QPainter, p: float) -> None:
        start = -0.08 if self._dir > 0 else 1.08
        end = 1.08 if self._dir > 0 else -0.08
        norm = _lerp(start, end, p)
        height = self._figure_height()
        bob = abs(math.sin(self._elapsed * 7.0)) * height * 0.035 + self._hop_offset(height)
        cx = self._x_at(norm)
        feet_y = self._ground() - bob
        self._last_santa_rect = QRectF(cx - height * 0.36, feet_y - height, height * 0.72, height)
        draw_santa_standing(
            painter,
            cx,
            feet_y,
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
        cx = self._x_at(norm)
        gy = self._ground() - self._hop_offset(height)
        self._last_santa_rect = QRectF(cx - height * 0.65, gy - height, height * 1.30, height)
        draw_santa_crawling(
            painter,
            cx,
            gy,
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
        bob = (abs(math.sin(self._elapsed * 7.0)) * height * 0.03 if pose == "walk" else 0.0) + self._hop_offset(height)
        cx = self._x_at(norm)
        feet_y = self._ground() - bob
        self._last_santa_rect = QRectF(cx - height * 0.36, feet_y - height, height * 0.72, height)
        draw_santa_standing(
            painter,
            cx,
            feet_y,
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

        feet_y -= self._hop_offset(height)
        self._last_santa_rect = QRectF(cx - height * 0.36, feet_y - height, height * 0.72, height)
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
        """Деревянная стремянка вдоль края карточки задания со следами снежка."""
        painter.save()
        painter.setOpacity(_clamp(progress))
        painter.translate(cx, ground)
        painter.rotate(-5.0 * facing)
        half = max(13.0, height * 0.11)
        wood = QColor("#BA8244")
        wood_hi = QColor("#D59C5B")
        edge = QColor("#70471E")
        rail = max(2.0, height * 0.020)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(20, 35, 60, 38))
        painter.drawEllipse(QPointF(0.0, 2.0), half * 1.4, 3.2)

        # Ступеньки с лёгкой тенью и инеем сверху.
        rungs = max(4, int(height / 15.0))
        rung_w = max(1.4, rail * 0.62)
        for index in range(1, rungs + 1):
            t = index / (rungs + 1.0)
            y = -height * t
            inset = half * (1.0 - 0.18 * t)
            painter.setPen(QPen(edge, rung_w + 0.8, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(-inset, y), QPointF(inset, y))
            painter.setPen(QPen(wood, rung_w, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(-inset, y), QPointF(inset, y))
            painter.setPen(QPen(QColor(245, 250, 255, 165), max(0.8, rung_w * 0.38), Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(-inset * 0.72, y - rung_w * 0.35), QPointF(inset * 0.72, y - rung_w * 0.35))

        # Боковые тетивы с объёмной кромкой и бликом дерева.
        painter.setPen(QPen(edge, rail + 1.1, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(-half, 0.0), QPointF(-half * 0.82, -height))
        painter.drawLine(QPointF(half, 0.0), QPointF(half * 0.82, -height))
        painter.setPen(QPen(wood, rail, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(-half, 0.0), QPointF(-half * 0.82, -height))
        painter.drawLine(QPointF(half, 0.0), QPointF(half * 0.82, -height))
        painter.setPen(QPen(wood_hi, max(0.7, rail * 0.32), Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(-half - 0.4, -2.0), QPointF(-half * 0.82 - 0.4, -height + 2.0))
        painter.drawLine(QPointF(half - 0.4, -2.0), QPointF(half * 0.82 - 0.4, -height + 2.0))
        painter.restore()


class CornerSantaOverlay(QWidget):
    """Дед Мороз сидит на верхнем правом углу карточки «Данные ученика».

    Картинка рисуется вектором, поэтому не зависит от набора иконок и
    масштаба экрана. Слой прозрачен для мыши: выбор класса, ФИО и кнопки
    под ним работают как обычно. Реагирует на заполнение формы: пока ученик
    не выбран, спокойно ждёт со свитком, а когда данные готовы — поднимает
    фонарик и машет.
    """

    FRAME_MS = 40

    #: Логическая система координат рисунка (в ней заданы все точки).
    DESIGN_WIDTH = 162.0
    DESIGN_HEIGHT = 176.0
    PAD_TOP = 6.0

    #: Длительность и высота подскока: обычный щелчок и находка пасхалки.
    BUMP_CLICK = 0.42
    BUMP_FOUND = 0.95

    #: Размер виджета на экране: рисунок вписан в него без искажений.
    WIDTH = 138
    HEIGHT = 150
    MARGIN_RIGHT = 8
    MARGIN_TOP = 0

    #: Насколько центр фигуры смещён влево от правого края карточки.
    ANCHOR_SHIFT_X = 28

    #: Доля высоты виджета до линии «сидения» — по ней фигура ставится на
    #: верхнюю кромку карточки.
    SEAT_RATIO = 0.70

    #: На совсем узкой странице украшение не показываем.
    MIN_PAGE_WIDTH = 420

    #: Пасхалка: пять щелчков по Деду Морозу.
    egg_found = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        enabled: bool = DEFAULT_SANTA,
        anchor: QWidget | None = None,
        *,
        egg_enabled: bool = False,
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
        self._bump = 0.0
        self._bump_total = 0.0
        self._celebrate = False
        self._egg_enabled = bool(egg_enabled)
        self._egg: ClickEgg | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
            self._timer.start()
        self._sync_egg()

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

    def set_egg_enabled(self, enabled: bool) -> None:
        """Включает пасхалку: щелчки по Деду Морозу в углу."""
        self._egg_enabled = bool(enabled)
        self._sync_egg()

    def _sync_egg(self) -> None:
        if self._egg_enabled and self._egg is None:
            self._egg = ClickEgg(
                self,
                clicks=5,
                parent=self,
            )
            self._egg.clicked.connect(self._on_egg_click)
            self._egg.found.connect(self._on_egg_found)
        elif not self._egg_enabled and self._egg is not None:
            self._egg.stop()
            self._egg.deleteLater()
            self._egg = None

    def _on_egg_click(self) -> None:
        self._bump_total = self.BUMP_CLICK
        self._bump = self.BUMP_CLICK
        self._celebrate = False
        self.update()

    def _on_egg_found(self) -> None:
        self._bump_total = self.BUMP_FOUND
        self._bump = self.BUMP_FOUND
        self._celebrate = True
        self.update()
        self.egg_found.emit()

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
        if self._bump > 0.0:
            self._bump = max(0.0, self._bump - self.FRAME_MS / 1000.0)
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
            if self._bump > 0.0 and self._bump_total > 0.0:
                # Плавный подскок: фигура отрывается от кромки и мягко
                # садится обратно. Раньше отсчёт стартовал с середины,
                # поэтому первый кадр выглядел как рывок вверх.
                k = 1.0 - min(1.0, self._bump / self._bump_total)
                if self._celebrate:
                    lift = abs(math.sin(math.pi * 2.0 * k)) * 13.0
                    tilt = math.sin(math.pi * 4.0 * k) * 2.6
                else:
                    lift = math.sin(math.pi * k) * 9.0
                    tilt = math.sin(math.pi * 2.0 * k) * 2.0
            else:
                lift = 0.0
                tilt = 0.0
            painter.translate(0.0, self.PAD_TOP)
            self._paint_figure(painter, lift=lift, tilt=tilt)
        finally:
            painter.end()

    def _paint_figure(
        self, painter: QPainter, *, lift: float = 0.0, tilt: float = 0.0
    ) -> None:
        dark = Theme.is_dark()
        draw_santa_sitting(
            painter,
            81.0,
            114.0,
            self._phase,
            ready=self._ready,
            lift=lift,
            tilt=tilt,
        )

        # Искрящиеся снежинки вокруг сидящего Деда Мороза.
        sparkle_blue = QColor(150, 190, 235, 210) if not dark else QColor(186, 218, 250, 210)
        for index, (px, py, radius) in enumerate(
            (
                (18.0, 44.0, 2.4),
                (144.0, 38.0, 2.0),
                (150.0, 88.0, 2.6),
                (26.0, 134.0, 1.9),
                (136.0, 142.0, 2.4),
                (82.0, 160.0, 1.7),
            )
        ):
            alpha = 75 + int(115 * abs(math.sin(self._phase * 1.9 + index * 1.3)))
            color = QColor(sparkle_blue)
            color.setAlpha(min(230, alpha))
            if index % 2 == 0:
                draw_snowflake(
                    painter,
                    QPointF(px, py),
                    radius * 1.55,
                    color,
                    angle=self._phase * 0.4 + index,
                    line_width=0.9,
                )
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(px, py), radius, radius)
