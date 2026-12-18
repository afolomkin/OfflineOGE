"""Гринч-воришка в окне теста: раз за сессию уносит кнопку «Завершить».

Виджет встаёт на место кнопки внутри той же раскладки, поэтому остальные
кнопки не сдвигаются. Сначала Гринч вылезает из-под кнопки и поднимает
её, потом перебегает к началу кнопки и толкает её вправо — за край
экрана. Щелчок по Гринчу возвращает кнопку сразу, а если ученик не
заметил пропажу — она вернётся сама через три секунды после толчка
(таймер живёт в :class:`TestWindow`).
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QRegion,
)
from PySide6.QtWidgets import QWidget

from app.ui_qt.theme import Theme

#: Длительности этапов представления, мс (общий танец — 3,4 с).
APPEAR_END = 650
LIFT_START = 600
LIFT_END = 1500
WALK_START = 1450
WALK_END = 2600
PUSH_START = 2600
PUSH_END = 3400
ANIM_MS = PUSH_END

#: Виджет Гринча заметно выше кнопки: ему нужно место, чтобы вымахать
#: в полный рост и станцевать после кражи. Кнопка при этом остаётся внизу.
GRINCH_EXTRA_HEIGHT = 84.0
MIN_GRINCH_HEIGHT = 134.0
GRINCH_BOTTOM_OVERHANG = 10.0


def overlay_height(button_height: float) -> float:
    """Высота слоя Гринча для кнопки заданной высоты."""
    return max(MIN_GRINCH_HEIGHT, float(button_height) + GRINCH_EXTRA_HEIGHT)


#: Цвета меха и шапки: от темы не зависят — Гринч всегда узнаваем.
FUR = QColor("#5FA83C")
FUR_DARK = QColor("#3D7A26")
FUR_LIGHT = QColor("#8ED45E")
FUR_SHADE = QColor("#4C9230")
BELLY = QColor("#B4E486")
EAR_INNER = QColor("#3F8A2B")
OUTLINE = QColor("#234A17")
HAT = QColor("#D62828")
HAT_DARK = QColor("#8F1919")
PILL = QColor("#2F8F4E")
PILL_HOVER = QColor("#37A45C")
PILL_DARK = QColor("#1E6B39")
EYE = QColor("#F9D84A")
INK = QColor("#12200F")
WHITE = QColor("#FFFFFF")
TEETH = QColor("#FFFDF2")
MOUTH = QColor("#32150E")
GOLD = QColor("#FFD86B")
SHADOW = QColor(0, 0, 0, 52)



class GrinchThief(QWidget):
    """Кнопка-обманка: зелёный Гринч уносит украденное «Завершить»."""

    clicked = Signal()
    #: Толчок завершён, кнопка улетела за экран — можно запускать автовозврат.
    pushed_off = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        text: str = "Завершить",
        base_width: float = 0.0,
        base_height: float = 0.0,
    ) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAutoFillBackground(False)
        self.setMinimumWidth(120)
        self.setMouseTracking(True)
        self._hover = False
        self._text = text or "Завершить"
        #: Ширина и высота исходной кнопки: по ним рисуем украденную пилюлю.
        self._base_width = float(base_width or 0.0)
        self._base_height = float(base_height or 0.0)
        # Фазы представления в диапазоне 0..1.
        self._appear = 0.0
        self._lift = 0.0
        self._walk = 0.0
        self._push = 0.0
        self._push_started = False
        # Победный танец после толчка (пока кнопка летит/ждёт возврата).
        self._idle_active = False
        self._idle_t = 0.0
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(33)
        self._idle_timer.timeout.connect(self._on_idle_tick)
        self._mask_rects: tuple[QRectF, ...] = ()
        self._push_anim = QVariantAnimation(self)
        self._push_anim.setDuration(ANIM_MS)
        self._push_anim.setStartValue(0.0)
        self._push_anim.setEndValue(1.0)
        self._push_anim.valueChanged.connect(self._on_progress)
        self._push_anim.finished.connect(self._on_anim_finished)

    def _on_idle_tick(self) -> None:
        self._idle_t += 0.033
        self.update()

    @staticmethod
    def _phase(now: float, start: float, end: float) -> float:
        if end <= start:
            return 1.0 if now >= end else 0.0
        return max(0.0, min(1.0, (now - start) / (end - start)))

    @staticmethod
    def _ease_in_out(value: float) -> float:
        return value * value * (3.0 - 2.0 * value)

    @staticmethod
    def _ease_out(value: float) -> float:
        return 1.0 - (1.0 - value) ** 3

    @staticmethod
    def _ease_out_back(value: float) -> float:
        """Выскакивание с лёгким перелётом — Гринч выпрыгивает снизу."""
        c1 = 1.15
        c3 = c1 + 1.0
        t = value - 1.0
        return 1.0 + c3 * t * t * t + c1 * t * t

    @staticmethod
    def _smooth(value: float) -> float:
        value = max(0.0, min(1.0, value))
        return value * value * (3.0 - 2.0 * value)

    @staticmethod
    def _lerp(a: QPointF, b: QPointF, t: float) -> QPointF:
        return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)

    def _on_progress(self, value) -> None:
        now = float(value) * ANIM_MS
        appear = self._phase(now, 0.0, APPEAR_END)
        self._appear = self._ease_out_back(appear) if 0.0 < appear < 1.0 else appear
        self._lift = self._ease_in_out(self._phase(now, LIFT_START, LIFT_END))
        self._walk = self._ease_in_out(self._phase(now, WALK_START, WALK_END))
        self._push = self._phase(now, PUSH_START, PUSH_END)
        self._sync_mask()
        self.update()

    def _on_anim_finished(self) -> None:
        self._idle_active = True
        self._idle_t = 0.0
        if not self._idle_timer.isActive():
            self._idle_timer.start()
        self.pushed_off.emit()

    def hideEvent(self, event) -> None:  # noqa: N802 — API Qt
        self._idle_timer.stop()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802 — API Qt
        super().resizeEvent(event)
        self._sync_mask()

    def showEvent(self, event) -> None:  # noqa: N802 — API Qt
        super().showEvent(event)
        self._sync_mask()
        if not self._push_started:
            self._push_started = True
            # Небольшая пауза, чтобы окно успело отрисоваться.
            QTimer.singleShot(60, self._start_push)

    def _start_push(self) -> None:
        if self._push_anim.state() != QVariantAnimation.Running:
            self._push_anim.start()

    def sizeHint(self):  # noqa: N802 — API Qt
        return QSize(320, int(overlay_height(50.0)))

    def enterEvent(self, event) -> None:  # noqa: N802 — API Qt
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 — API Qt
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 — API Qt
        if event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------ layout
    def _layout(self) -> dict:
        width = float(self.width())
        height = float(self.height())
        base = width
        if self._base_width > 0.0:
            base = max(40.0, min(width, self._base_width))
        if self._base_height > 0.0:
            btn_h = min(self._base_height, max(24.0, height - 2.0 * GRINCH_BOTTOM_OVERHANG))
        else:
            btn_h = max(24.0, min(50.0, height * 0.45))
        btn_h = max(24.0, min(btn_h, max(24.0, height - 2.0 * GRINCH_BOTTOM_OVERHANG)))
        pill_h = max(22.0, btn_h * 0.80)
        pill_w = max(40.0, base - 3.0)
        bar_cy = height - GRINCH_BOTTOM_OVERHANG - btn_h / 2.0
        scale = max(0.62, min(1.05, height / 132.0))
        return {
            "width": width,
            "height": height,
            "base": base,
            "btn_h": btn_h,
            "pill_h": pill_h,
            "pill_w": pill_w,
            "bar_cy": bar_cy,
            "scale": scale,
            "ground": height - 7.0,
        }

    def _pill_state(self, layout: dict) -> dict:
        lift = self._lift
        walk = self._walk
        p = self._push
        step = walk * math.pi * 4.0
        walk_busy = 0.0 < walk < 1.0
        wind = self._smooth(min(1.0, p / 0.22)) if p > 0.0 else 0.0
        shove_t = max(0.0, min(1.0, (p - 0.24) / 0.58))
        push_ease = shove_t ** 2.3
        recover = self._smooth(max(0.0, min(1.0, (p - 0.82) / 0.18))) if p > 0.0 else 0.0
        lift_y = 16.0 * lift + (3.4 * abs(math.sin(step)) if walk_busy else 0.0)
        pill_cy = layout["bar_cy"] - lift_y - 18.0 * math.sin(push_ease * math.pi)
        pill_cx = (
            1.5
            + layout["pill_w"] / 2.0
            - 4.0 * wind
            + (layout["width"] + 36.0) * push_ease
        )
        tilt = (
            -3.5 * lift
            + (2.6 * math.sin(step) if walk_busy else 0.0)
            - 4.5 * wind
            + 34.0 * push_ease
        )
        return {
            "wind": wind,
            "shove_t": shove_t,
            "push_ease": push_ease,
            "recover": recover,
            "pill_cx": pill_cx,
            "pill_cy": pill_cy,
            "tilt": tilt,
            "step": step,
            "walk_busy": walk_busy,
        }

    def _grinch_state(self, layout: dict, pill: dict) -> dict:
        s = layout["scale"]
        walk = self._walk
        p = self._push
        step = walk * math.pi * 4.0
        walk_busy = pill["walk_busy"]
        appear = self._appear
        rise = (1.0 - appear) * 132.0 * s
        bob_walk = -abs(math.sin(step)) * 3.4 * s if walk_busy else 0.0
        lift_hop = -1.8 * s * math.sin(self._lift * math.pi)
        crouch = 3.2 * s * pill["wind"] if p > 0.0 else 0.0
        idle = self._idle_t if self._idle_active else 0.0
        idle_hop = (
            -abs(math.sin(idle * math.pi * 2.0)) * 4.2 * s
            if self._idle_active
            else 0.0
        )
        right_cx = layout["base"] - 38.0 * s
        left_cx = 42.0 * s
        cx = right_cx + (left_cx - right_cx) * walk
        if walk_busy:
            cx += math.sin(step) * 2.2 * s
        if p > 0.0:
            cx += 9.0 * s * pill["shove_t"] - 8.0 * s * pill["wind"]
            cx -= 3.5 * s * pill["recover"]
        ground_now = layout["ground"] + rise + bob_walk + lift_hop + crouch + idle_hop
        return {
            "cx": cx,
            "ground": ground_now,
            "ground_base": layout["ground"],
            "rise": rise,
            "idle": idle,
            "face": 1.0 if p > 0.0 else -1.0,
            "step": step,
            "walk_busy": walk_busy,
        }

    def _sync_mask(self) -> None:
        """Пропускает щелчки мимо Гринча и украденной кнопки к соседям."""
        if self.width() <= 0 or self.height() <= 0:
            return
        layout = self._layout()
        pill = self._pill_state(layout)
        grin = self._grinch_state(layout, pill)
        s = layout["scale"]
        width = layout["width"]
        height = layout["height"]
        band_top = max(0.0, layout["bar_cy"] - layout["btn_h"] / 2.0 - 12.0)
        rects = [QRectF(0.0, band_top, width, max(0.0, height - band_top))]
        if pill["push_ease"] > 0.0 or pill["wind"] > 0.0:
            angle = math.radians(pill["tilt"])
            cos_a = abs(math.cos(angle))
            sin_a = abs(math.sin(angle))
            half_w = cos_a * layout["pill_w"] / 2.0 + sin_a * layout["pill_h"] / 2.0
            half_h = sin_a * layout["pill_w"] / 2.0 + cos_a * layout["pill_h"] / 2.0
            left = max(0.0, pill["pill_cx"] - half_w - 70.0)
            right = min(width, pill["pill_cx"] + half_w + 20.0)
            top = max(0.0, pill["pill_cy"] - half_h - 18.0)
            bottom = min(height, pill["pill_cy"] + half_h + 18.0)
            if right > left and bottom > top:
                rects.append(QRectF(left, top, right - left, bottom - top))
        char_left = max(0.0, grin["cx"] - 58.0 * s)
        char_right = min(width, grin["cx"] + 58.0 * s)
        char_top = max(0.0, layout["ground"] + grin["rise"] - 123.0 * s)
        char_bottom = height
        if char_right > char_left and char_bottom > char_top:
            rects.append(
                QRectF(char_left, char_top, char_right - char_left, char_bottom - char_top)
            )
        region = QRegion()
        for rect in rects:
            region = region.united(QRegion(rect.toAlignedRect()))
        self._mask_rects = tuple(rects)
        self.setMask(region)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802 — API Qt
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        layout = self._layout()
        pill = self._pill_state(layout)
        grin = self._grinch_state(layout, pill)
        self._paint_motion_backdrop(painter, layout, pill, grin)
        self._paint_pill(painter, layout, pill)
        self._paint_grinch(painter, layout, pill, grin)

    @staticmethod
    def _star_path(cx: float, cy: float, radius: float, inner: float = 0.34) -> QPainterPath:
        path = QPainterPath()
        for index in range(8):
            angle = -math.pi / 2.0 + index * math.pi / 4.0
            r = radius if index % 2 == 0 else radius * inner
            point = QPointF(cx + math.cos(angle) * r, cy + math.sin(angle) * r)
            if index == 0:
                path.moveTo(point)
            else:
                path.lineTo(point)
        path.closeSubpath()
        return path

    def _paint_motion_backdrop(self, painter: QPainter, layout: dict, pill: dict, grin: dict) -> None:
        """Скоростные штрихи и звёздный след, когда кнопка уже летит."""
        if pill["push_ease"] <= 0.02 or pill["recover"] >= 0.999:
            return
        width = layout["width"]
        height = layout["height"]
        s = layout["scale"]
        fade = 1.0 - pill["recover"]
        painter.save()
        # Золотой/белый след из искр на прежних местах пилюли.
        for index in range(1, 5):
            pe = pill["push_ease"] - index * 0.055
            if pe <= 0.0:
                continue
            px = 1.5 + layout["pill_w"] / 2.0 + (width + 36.0) * pe
            py = (
                layout["bar_cy"]
                - 16.0 * self._lift
                - 18.0 * math.sin(pe * math.pi)
            )
            radius = max(2.0, (6.0 - index * 0.8) * s)
            color = QColor(GOLD if index % 2 else WHITE)
            color.setAlpha(max(0, int((170 - index * 34) * fade)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawPath(self._star_path(px, py, radius))
        # Штрихи скорости левее пилюли.
        left_edge = pill["pill_cx"] - layout["pill_w"] / 2.0
        for index in range(5):
            y = pill["pill_cy"] - 15.0 * s + index * 7.5 * s
            length = (42.0 - index * 5.0) * s
            x1 = max(0.0, left_edge - 8.0 - index * 5.0 * s)
            x0 = max(0.0, x1 - length)
            if x1 - x0 < 2.0:
                continue
            color = QColor(WHITE)
            color.setAlpha(int(120 * min(1.0, pill["push_ease"] * 2.4) * fade))
            pen = QPen(color, max(1.5, 2.6 * s))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(x0, min(height, y)), QPointF(x1, min(height, y)))
        painter.restore()

    def _paint_pill(self, painter: QPainter, layout: dict, pill: dict) -> None:
        pill_w = layout["pill_w"]
        pill_h = layout["pill_h"]
        radius = min(Theme.RADIUS_SM + 2, pill_h / 2.0)
        painter.save()
        painter.translate(pill["pill_cx"], pill["pill_cy"])
        painter.rotate(pill["tilt"])
        local = QRectF(-pill_w / 2.0, -pill_h / 2.0, pill_w, pill_h)
        painter.setPen(QPen(PILL_DARK, 2.0))
        painter.setBrush(PILL_HOVER if self._hover else PILL)
        painter.drawRoundedRect(local, radius, radius)
        # Лёгкий блик сверху — пилюля выглядит объёмнее.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 30))
        painter.drawRoundedRect(
            QRectF(-pill_w / 2.0 + 5.0, -pill_h / 2.0 + 3.0, pill_w - 10.0, pill_h * 0.36),
            radius * 0.7,
            radius * 0.7,
        )
        # Надпись украденной кнопки — её Гринч и утащил.
        text_rect = QRectF(
            -pill_w / 2.0 + 8.0,
            -pill_h / 2.0,
            max(10.0, pill_w - 78.0),
            pill_h,
        )
        font = QFont(self.font())
        font.setFamily(Theme.FONT_FAMILY)
        font.setBold(True)
        font.setPixelSize(max(14, int(layout["btn_h"] * 0.32)))
        painter.setFont(font)
        painter.setPen(WHITE)
        painter.drawText(text_rect, Qt.AlignCenter, self._text)
        painter.restore()

    def _paint_grinch(self, painter: QPainter, layout: dict, pill: dict, grin: dict) -> None:
        painter.save()
        self._paint_grinch_shadow(painter, layout, pill, grin)
        self._paint_grinch_character(painter, layout, pill, grin)
        self._paint_grinch_front_fx(painter, layout, pill, grin)
        painter.restore()

    def _paint_grinch_shadow(
        self, painter: QPainter, layout: dict, pill: dict, grin: dict
    ) -> None:
        appear = max(0.0, min(1.0, self._appear))
        if appear <= 0.01:
            return
        s = layout["scale"]
        cx = grin["cx"]
        gy = layout["ground"]
        spread = 1.0
        if self._idle_active:
            spread = 1.0 - 0.16 * abs(math.sin(grin["idle"] * math.pi * 2.0))
        color = QColor(SHADOW)
        color.setAlpha(int(SHADOW.alpha() * appear))
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(
            QRectF(cx - 25.0 * s * spread, gy - 2.0 * s, 50.0 * s * spread, 9.0 * s)
        )
        painter.restore()

    def _blend_pose(
        self, a: tuple[QPointF, ...], b: tuple[QPointF, ...], t: float
    ) -> tuple[QPointF, ...]:
        return tuple(self._lerp(a[i], b[i], t) for i in range(4))

    def _arm_pose(
        self,
        layout: dict,
        pill: dict,
        grin: dict,
        ux: float,
        gy: float,
        s: float,
    ) -> tuple[QPointF, ...]:
        """Четыре точки: локоть/кисть левой и правой руки (экранные)."""
        p = self._push
        walk = self._walk
        lift = self._lift
        appear = self._appear
        # Поза «вылезает»: руки в стороны и чуть вверх.
        wiggle = math.sin(max(0.0, min(1.0, appear)) * math.pi * 2.0)
        creep = (
            QPointF(ux - 26.0 * s, gy - 48.0 * s),
            QPointF(ux - 31.0 * s - 2.0 * s * wiggle, gy - 64.0 * s),
            QPointF(ux + 26.0 * s, gy - 48.0 * s),
            QPointF(ux + 31.0 * s + 2.0 * s * wiggle, gy - 64.0 * s),
        )
        # Поза «ухватил кнопку»: обе лапы на верхнем краю пилюли.
        pill_top = pill["pill_cy"] - layout["pill_h"] / 2.0
        grab = (
            QPointF(ux - 28.0 * s, gy - 55.0 * s),
            QPointF(ux - 24.0 * s, pill_top + 3.0 * s),
            QPointF(ux + 28.0 * s, gy - 55.0 * s),
            QPointF(ux + 22.0 * s, pill_top + 3.0 * s),
        )
        # Поза «крадётся на цыпочках»: руки балансируют в стороны.
        swing = math.sin(grin["step"]) if grin["walk_busy"] else 0.0
        sneak = (
            QPointF(ux - 27.0 * s, gy - 48.0 * s + 2.0 * s * swing),
            QPointF(ux - 35.0 * s - 4.0 * s * swing, gy - 61.0 * s + 3.0 * s * swing),
            QPointF(ux + 27.0 * s, gy - 48.0 * s - 2.0 * s * swing),
            QPointF(ux + 35.0 * s - 4.0 * s * swing, gy - 61.0 * s - 3.0 * s * swing),
        )
        if self._idle_active:
            return self._idle_pose(ux, gy, s, grin["idle"])
        if p > 0.0:
            # Замах: сжимается и тянет лапы к груди.
            windup = (
                QPointF(ux - 24.0 * s, gy - 47.0 * s),
                QPointF(ux - 3.0 * s, gy - 46.0 * s),
                QPointF(ux + 18.0 * s, gy - 53.0 * s),
                QPointF(ux + 6.0 * s, gy - 50.0 * s),
            )
            # Толчок: обе лапы выбрасываются вправо, к кнопке.
            pill_push_cy = layout["bar_cy"] - 16.0
            shove = (
                QPointF(ux + 10.0 * s, gy - 55.0 * s),
                QPointF(ux + 29.0 * s, pill_push_cy - 4.0 * s),
                QPointF(ux + 19.0 * s, gy - 49.0 * s),
                QPointF(ux + 34.0 * s, pill_push_cy + 5.0 * s),
            )
            pose = self._blend_pose(sneak, windup, pill["wind"])
            pose = self._blend_pose(pose, shove, pill["shove_t"])
            idle_zero = self._idle_pose(ux, gy, s, 0.0)
            if pill["recover"] > 0.0:
                pose = self._blend_pose(pose, idle_zero, pill["recover"])
            return pose
        if walk > 0.001 or lift > 0.5:
            if walk <= 0.001:
                return self._blend_pose(creep, grab, lift)
            enter = min(1.0, walk / 0.16)
            return self._blend_pose(grab, sneak, self._smooth(enter))
        return self._blend_pose(creep, grab, lift)

    def _idle_pose(
        self, ux: float, gy: float, s: float, idle: float
    ) -> tuple[QPointF, ...]:
        wave = math.sin(idle * math.pi * 3.4)
        wave2 = math.sin(idle * math.pi * 3.4 + math.pi * 0.5)
        return (
            QPointF(ux - 29.0 * s, gy - 55.0 * s),
            QPointF(ux - 28.0 * s - 5.0 * s * wave, gy - 72.0 * s - 6.0 * s * abs(wave)),
            QPointF(ux + 29.0 * s, gy - 55.0 * s),
            QPointF(ux + 28.0 * s + 5.0 * s * wave2, gy - 72.0 * s - 6.0 * s * abs(wave2)),
        )

    def _draw_arm(
        self, painter: QPainter, shoulder: QPointF, elbow: QPointF, hand: QPointF, s: float
    ) -> None:
        path = QPainterPath(shoulder)
        path.quadTo(elbow, hand)
        painter.setBrush(Qt.NoBrush)
        pen = QPen(OUTLINE, max(3.0, 11.0 * s))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        pen = QPen(FUR, max(2.0, 7.4 * s))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        # Кисть с тремя когтистыми пальцами.
        painter.setPen(QPen(OUTLINE, max(1.0, 1.7 * s)))
        painter.setBrush(FUR_LIGHT)
        painter.drawEllipse(hand, 6.2 * s, 5.8 * s)
        direction = hand - elbow
        length = math.hypot(direction.x(), direction.y())
        if length > 0.01:
            dx = direction.x() / length
            dy = direction.y() / length
            nx, ny = -dy, dx
            painter.setPen(QPen(OUTLINE, max(1.0, 1.5 * s)))
            for spread in (-3.2, 0.0, 3.2):
                base = QPointF(
                    hand.x() + dx * 4.0 * s + nx * spread * s,
                    hand.y() + dy * 4.0 * s + ny * spread * s,
                )
                tip = QPointF(base.x() + dx * 3.4 * s, base.y() + dy * 3.4 * s)
                painter.drawLine(base, tip)

    def _draw_tail(
        self, painter: QPainter, ux: float, gy: float, s: float, face: float
    ) -> None:
        side = -face
        wag = 0.0
        if 0.0 < self._walk < 1.0:
            wag = math.sin(self._walk * math.pi * 8.0) * 6.0 * s
        elif self._idle_active:
            wag = math.sin(self._idle_t * math.pi * 3.6) * 6.0 * s
        base = QPointF(ux + side * 15.0 * s, gy - 29.0 * s)
        ctrl = QPointF(ux + side * 29.0 * s, gy - 22.0 * s)
        tip = QPointF(ux + side * 34.0 * s, gy - 39.0 * s + wag)
        path = QPainterPath(base)
        path.quadTo(ctrl, tip)
        pen = QPen(OUTLINE, max(2.0, 9.0 * s))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        pen = QPen(FUR, max(1.5, 5.6 * s))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawPath(path)

    def _draw_legs(
        self,
        painter: QPainter,
        cx: float,
        gy: float,
        s: float,
        grin: dict,
        pill: dict,
    ) -> None:
        face = grin["face"]
        idle = grin["idle"]
        shove_t = pill["shove_t"]
        for i in (0, 1):
            side = -1.0 if i == 0 else 1.0
            hip = QPointF(cx + side * 8.5 * s, gy - 23.0 * s)
            lift = 0.0
            dx = 0.0
            if grin["walk_busy"]:
                phase = grin["step"] + i * math.pi
                lift = max(0.0, math.sin(phase)) * 8.5 * s
                dx = -math.cos(phase) * 5.5 * s
            elif self._idle_active:
                tap = math.sin(idle * math.pi * 4.0 + i * math.pi)
                lift = max(0.0, tap) * 4.0 * s
            elif self._push > 0.0:
                if i == 0:
                    dx = -4.0 * s * (1.0 - 0.5 * shove_t)
                    if shove_t > 0.2:
                        lift = max(
                            0.0, math.sin((shove_t - 0.2) / 0.8 * math.pi)
                        ) * 5.0 * s
                else:
                    dx = 6.0 * s * shove_t
            elif self._appear < 1.0:
                swing = math.sin(self._appear * math.pi * 3.0 + i * math.pi)
                dx = swing * 4.0 * s
                lift = max(0.0, swing) * 3.0 * s
            foot = QPointF(
                cx + side * 10.0 * s + dx + face * 3.0 * s, gy - 2.0 * s - lift
            )
            pen = QPen(OUTLINE, max(2.0, 8.2 * s))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(hip, foot)
            pen = QPen(FUR, max(1.5, 5.4 * s))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(hip, foot)
            foot_rect = QRectF(
                foot.x() - 7.0 * s + face * 2.5 * s,
                foot.y() - 4.0 * s,
                15.0 * s,
                8.0 * s,
            )
            painter.setPen(QPen(OUTLINE, max(1.2, 1.8 * s)))
            painter.setBrush(FUR_DARK)
            painter.drawEllipse(foot_rect)
            painter.setPen(QPen(OUTLINE, max(0.8, 1.2 * s)))
            toe_x = foot.x() + face * (7.0 * s)
            for toe in (-1.6, 1.6):
                painter.drawLine(
                    QPointF(foot.x() + face * 3.0 * s, foot.y() + toe * s),
                    QPointF(toe_x, foot.y() + toe * s),
                )

    def _draw_body(
        self, painter: QPainter, ux: float, gy: float, s: float, face: float
    ) -> None:
        top = gy - 63.0 * s
        bottom = gy - 17.0 * s
        path = QPainterPath()
        path.moveTo(ux - 15.0 * s, top)
        path.cubicTo(ux - 24.0 * s, top + 6.0 * s, ux - 29.0 * s, gy - 38.0 * s, ux - 22.0 * s, gy - 24.0 * s)
        path.cubicTo(ux - 18.0 * s, gy - 16.0 * s, ux - 8.0 * s, bottom, ux, bottom)
        path.cubicTo(ux + 8.0 * s, bottom, ux + 18.0 * s, gy - 16.0 * s, ux + 22.0 * s, gy - 24.0 * s)
        path.cubicTo(ux + 29.0 * s, gy - 38.0 * s, ux + 24.0 * s, top + 6.0 * s, ux + 15.0 * s, top)
        path.cubicTo(ux + 10.0 * s, top - 4.0 * s, ux - 10.0 * s, top - 4.0 * s, ux - 15.0 * s, top)
        path.closeSubpath()
        painter.setPen(QPen(OUTLINE, max(1.4, 2.1 * s)))
        painter.setBrush(FUR)
        painter.drawPath(path)
        # Светлое брюшко.
        belly = QRectF(ux - 13.0 * s + face * 2.0 * s, gy - 51.0 * s, 26.0 * s, 31.0 * s)
        painter.setPen(Qt.NoPen)
        painter.setBrush(BELLY)
        painter.drawEllipse(belly)
        # Пара штрихов шерсти на боку.
        painter.setPen(QPen(FUR_SHADE, max(1.0, 1.7 * s)))
        for dx, dy in ((-17.0, -42.0), (-15.0, -36.0), (17.0, -41.0)):
            painter.drawLine(
                QPointF(ux + dx * s, gy + dy * s),
                QPointF(ux + (dx + 2.2) * s, gy + (dy + 3.0) * s),
            )

    def _paint_grinch_character(
        self, painter: QPainter, layout: dict, pill: dict, grin: dict
    ) -> None:
        s = layout["scale"]
        cx = grin["cx"]
        gy = grin["ground"]
        face = grin["face"]
        lean = 0.0
        if pill["walk_busy"]:
            lean += -4.5 * s * math.sin(self._walk * math.pi)
        if self._push > 0.0:
            lean += -5.0 * s * pill["wind"] + 7.0 * s * pill["shove_t"]
            lean -= 2.0 * s * pill["recover"]
        ux = cx + lean
        self._draw_tail(painter, ux, gy, s, face)
        self._draw_legs(painter, cx, gy, s, grin, pill)
        self._draw_body(painter, ux, gy, s, face)
        pose = self._arm_pose(layout, pill, grin, ux, gy, s)
        shoulder_l = QPointF(ux - 15.0 * s, gy - 54.0 * s)
        shoulder_r = QPointF(ux + 15.0 * s, gy - 54.0 * s)
        self._draw_arm(painter, shoulder_l, pose[0], pose[1], s)
        self._draw_arm(painter, shoulder_r, pose[2], pose[3], s)
        head_cx = ux + face * 2.0 * s
        head_cy = gy - 74.0 * s
        self._draw_grinch_head(painter, head_cx, head_cy, s, layout, pill, grin)

    def _draw_grinch_head(
        self,
        painter: QPainter,
        hx: float,
        hy: float,
        s: float,
        layout: dict,
        pill: dict,
        grin: dict,
    ) -> None:
        face = grin["face"]
        appear = max(0.0, min(1.0, self._appear))
        walk = self._walk
        lift = self._lift
        p = self._push

        # Уши торчком (за головой), с зелёной серединкой.
        ear_pen = QPen(OUTLINE, max(1.2, 1.9 * s))
        for side in (-1.0, 1.0):
            ear = QPainterPath()
            ear.moveTo(hx + side * 18.0 * s, hy - 12.0 * s)
            ear.quadTo(hx + side * 32.0 * s, hy - 23.0 * s, hx + side * 37.0 * s, hy - 15.0 * s)
            ear.quadTo(hx + side * 30.0 * s, hy - 4.0 * s, hx + side * 19.0 * s, hy + 1.0 * s)
            ear.closeSubpath()
            painter.setPen(ear_pen)
            painter.setBrush(FUR)
            painter.drawPath(ear)
            inner = QPainterPath()
            inner.moveTo(hx + side * 23.0 * s, hy - 11.0 * s)
            inner.quadTo(hx + side * 30.0 * s, hy - 18.0 * s, hx + side * 33.0 * s, hy - 14.0 * s)
            inner.quadTo(hx + side * 27.0 * s, hy - 7.0 * s, hx + side * 22.0 * s, hy - 4.0 * s)
            inner.closeSubpath()
            painter.setPen(Qt.NoPen)
            painter.setBrush(EAR_INNER)
            painter.drawPath(inner)

        # Голова и меховые щёчки.
        head_pen = QPen(OUTLINE, max(1.5, 2.2 * s))
        painter.setPen(head_pen)
        painter.setBrush(FUR)
        painter.drawEllipse(QRectF(hx - 24.0 * s, hy - 21.0 * s, 48.0 * s, 42.0 * s))
        for side in (-1.0, 1.0):
            tuft = QPainterPath()
            tuft.moveTo(hx + side * 19.0 * s, hy + 5.0 * s)
            tuft.lineTo(hx + side * 29.0 * s, hy + 11.0 * s)
            tuft.lineTo(hx + side * 20.0 * s, hy + 15.0 * s)
            tuft.closeSubpath()
            painter.setPen(head_pen)
            painter.setBrush(FUR)
            painter.drawPath(tuft)
        painter.setPen(Qt.NoPen)
        painter.setBrush(FUR_LIGHT)
        painter.drawEllipse(QRectF(hx - 15.0 * s, hy + 1.0 * s, 30.0 * s, 16.0 * s))

        # Новогодний колпак: конус с загнутым вбок кончиком, меховая опушка, помпон.
        sway = 0.0
        if self._idle_active:
            sway = math.sin(grin["idle"] * math.pi * 4.4) * 4.0 * s
        elif grin["walk_busy"]:
            sway = math.sin(grin["step"]) * 3.2 * s
        else:
            sway = math.sin(appear * math.pi * 2.0) * 3.0 * s
        hat = QPainterPath()
        hat.moveTo(hx - 22.0 * s, hy - 17.0 * s)
        hat.quadTo(hx - 4.0 * s, hy - 38.0 * s, hx + 24.0 * s + sway, hy - 32.0 * s)
        hat.quadTo(hx + 20.0 * s, hy - 22.0 * s, hx + 22.0 * s, hy - 16.0 * s)
        hat.closeSubpath()
        painter.setPen(QPen(HAT_DARK, max(1.2, 2.1 * s)))
        painter.setBrush(HAT)
        painter.drawPath(hat)
        fold = QPainterPath()
        fold.moveTo(hx - 8.0 * s, hy - 22.0 * s)
        fold.quadTo(hx + 2.0 * s, hy - 32.0 * s, hx + 14.0 * s, hy - 31.0 * s)
        fold_pen = QPen(QColor(255, 255, 255, 55), max(1.0, 1.8 * s))
        fold_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(fold_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(fold)
        white_pen = QPen(QColor("#D8D8D8"), max(0.8, 1.2 * s))
        painter.setPen(white_pen)
        painter.setBrush(WHITE)
        painter.drawRoundedRect(QRectF(hx - 24.0 * s, hy - 25.0 * s, 47.0 * s, 7.6 * s), 3.8 * s, 3.8 * s)
        painter.setPen(white_pen)
        painter.setBrush(WHITE)
        painter.drawEllipse(QPointF(hx + 24.0 * s + sway, hy - 32.0 * s), 5.6 * s, 5.6 * s)

        # Выражение морды: прищур, широкие глаза или довольный прижмур.
        if p > 0.0:
            squint = 0.62 * (1.0 - pill["shove_t"]) + 0.08 * pill["shove_t"]
            if pill["recover"] > 0.0:
                squint = squint * (1.0 - pill["recover"]) + 0.30 * pill["recover"]
        elif walk > 0.001:
            squint = 0.55 * min(1.0, walk * 1.5)
        elif lift > 0.001:
            squint = 0.36 * lift
        elif self._idle_active:
            squint = 0.30
        else:
            squint = 0.0
        blink = self._idle_active and ((self._idle_t % 1.55) > 1.43)
        if blink:
            pen = QPen(OUTLINE, max(1.6, 2.6 * s))
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            for side in (-1.0, 1.0):
                ex = hx + side * 10.5 * s
                path = QPainterPath(QPointF(ex - 7.5 * s, hy - 1.0 * s))
                path.quadTo(QPointF(ex, hy - 8.0 * s), QPointF(ex + 7.5 * s, hy - 1.0 * s))
                painter.drawPath(path)
        else:
            rx = 8.2 * s
            ry = 9.6 * s * (1.0 - 0.34 * squint)
            eye_y = hy - 2.4 * s
            look_x = face * 2.6 * s
            look_y = 0.8 * s
            if self._idle_active:
                look_x = face * 1.2 * s
                look_y = 0.2 * s
            for side in (-1.0, 1.0):
                ex = hx + side * 10.5 * s
                painter.setPen(QPen(OUTLINE, max(1.0, 1.5 * s)))
                painter.setBrush(EYE)
                painter.drawEllipse(QRectF(ex - rx, eye_y - ry, rx * 2.0, ry * 2.0))
                prx = 3.5 * s
                pry = max(2.4 * s, 4.6 * s - 1.4 * s * squint)
                painter.setPen(Qt.NoPen)
                painter.setBrush(INK)
                painter.drawEllipse(
                    QRectF(ex + look_x - prx, eye_y + look_y - pry, prx * 2.0, pry * 2.0)
                )
                painter.setBrush(WHITE)
                painter.drawEllipse(
                    QRectF(
                        ex + look_x - 2.3 * s,
                        eye_y + look_y - 3.0 * s,
                        1.9 * s,
                        1.9 * s,
                    )
                )

        # Хитрые брови.
        brow_lift = 1.0 if self._idle_active else max(0.0, 1.0 - appear)
        pen = QPen(OUTLINE, max(1.6, 3.0 * s))
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        outer_y = hy - 16.8 * s - 0.8 * s * brow_lift
        inner_y = hy - 13.2 * s - 1.6 * s * brow_lift
        painter.drawLine(QPointF(hx - 18.0 * s, outer_y), QPointF(hx - 4.0 * s, inner_y))
        painter.drawLine(QPointF(hx + 18.0 * s, outer_y), QPointF(hx + 4.0 * s, inner_y))

        # Нос.
        nose = QPainterPath()
        nose.moveTo(hx - 4.0 * s, hy + 3.0 * s)
        nose.lineTo(hx + 4.0 * s, hy + 3.0 * s)
        nose.lineTo(hx, hy + 7.5 * s)
        nose.closeSubpath()
        painter.setPen(QPen(OUTLINE, max(1.0, 1.4 * s)))
        painter.setBrush(FUR_SHADE)
        painter.drawPath(nose)

        # Широкая зубастая ухмылка.
        left = QPointF(hx - 15.0 * s, hy + 8.5 * s)
        right = QPointF(hx + 15.0 * s, hy + 8.0 * s)
        mouth = QPainterPath(left)
        mouth.quadTo(QPointF(hx, hy + 11.5 * s), right)
        mouth.quadTo(QPointF(hx + 11.0 * s, hy + 21.0 * s), QPointF(hx + 1.0 * s, hy + 21.5 * s))
        mouth.quadTo(QPointF(hx - 11.0 * s, hy + 21.0 * s), left)
        mouth.closeSubpath()
        painter.setPen(QPen(OUTLINE, max(1.2, 1.7 * s)))
        painter.setBrush(MOUTH)
        painter.drawPath(mouth)
        painter.save()
        painter.setClipPath(mouth)
        painter.setPen(Qt.NoPen)
        painter.setBrush(TEETH)
        painter.drawRect(QRectF(hx - 15.0 * s, hy + 7.0 * s, 30.0 * s, 5.8 * s))
        painter.setPen(QPen(OUTLINE, max(0.7, 1.0 * s)))
        for dx in (-5.0 * s, 0.0, 5.0 * s):
            painter.drawLine(
                QPointF(hx + dx, hy + 8.0 * s), QPointF(hx + dx, hy + 12.8 * s)
            )
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#E56B7A"))
        painter.drawEllipse(QRectF(hx - 7.0 * s, hy + 17.0 * s, 14.0 * s, 5.0 * s))
        painter.restore()

    def _paint_grinch_front_fx(
        self, painter: QPainter, layout: dict, pill: dict, grin: dict
    ) -> None:
        s = layout["scale"]
        cx = grin["cx"]
        gy = grin["ground"]
        base_ground = layout["ground"]
        painter.save()
        # Появление: облачко снежной пыли у ног.
        appear = self._appear
        if 0.05 < appear < 1.15:
            t = max(0.0, min(1.0, appear))
            alpha = int(150 * (1.0 - t))
            if alpha > 0:
                for i in range(5):
                    dx = (-22.0 + i * 11.0) * s
                    dist = (1.0 - t) * 18.0 * s + abs(i - 2) * 4.0 * s
                    px = cx + dx + (-1 if i < 2 else 1) * dist * 0.35
                    py = base_ground + 1.0 * s - (1.0 - t) * 3.0 * s
                    color = QColor(255, 255, 255)
                    color.setAlpha(alpha)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(color)
                    radius = (3.0 + 4.0 * (1.0 - t) + (i % 2) * 1.5) * s
                    painter.drawEllipse(QPointF(px, py), radius, radius * 0.7)
        # Крадётся на цыпочках: снежинки за пятками.
        if pill["walk_busy"]:
            for i in range(2):
                phase = grin["step"] - i * 0.9
                px = cx + (24.0 + i * 8.0) * s + math.sin(phase) * 3.0 * s
                py = base_ground - (2.0 + i * 3.0) * s + math.cos(phase) * 2.0 * s
                color = QColor(255, 255, 255)
                color.setAlpha(int(110 + 60 * math.sin(phase)))
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                radius = (2.6 + 1.5 * abs(math.sin(phase))) * s
                painter.drawEllipse(QPointF(px, py), radius, radius)
        # Толчок: звёздочки-искры из-под лап.
        if self._push > 0.0 and pill["shove_t"] > 0.0:
            burst = min(1.0, pill["shove_t"] / 0.2) * max(
                0.0, 1.0 - (pill["shove_t"] - 0.2) / 0.5
            )
            if burst > 0.05:
                origin = QPointF(cx + 28.0 * s, layout["bar_cy"] - 14.0 * s)
                for i in range(6):
                    angle = -0.9 + i * 0.36
                    dist = (14.0 + 16.0 * (1.0 - burst)) * s
                    x = origin.x() + math.cos(angle) * dist
                    y = origin.y() + math.sin(angle) * dist
                    color = QColor(GOLD if i % 2 == 0 else WHITE)
                    color.setAlpha(int(210 * burst))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(color)
                    painter.drawPath(self._star_path(x, y, (2.5 + 2.5 * burst) * s))
        # Победный танец: золотые и белые искры вокруг Гринча.
        if self._idle_active:
            t = grin["idle"]
            center_x = cx + 6.0 * s
            center_y = gy - 58.0 * s
            for i in range(6):
                angle = t * 1.9 + i * math.pi * 2.0 / 6.0
                rx = (40.0 + 5.0 * math.sin(t * 2.2 + i)) * s
                ry = (42.0 + 4.0 * math.cos(t * 2.7 + i * 0.7)) * s
                px = center_x + math.cos(angle) * rx
                py = center_y + math.sin(angle) * ry
                tw = 0.55 + 0.45 * math.sin(t * 5.2 + i * 1.7)
                if tw <= 0.12:
                    continue
                color = QColor(GOLD if i % 2 == 0 else WHITE)
                color.setAlpha(int(220 * tw))
                painter.setPen(Qt.NoPen)
                painter.setBrush(color)
                painter.drawPath(self._star_path(px, py, (3.6 + 2.6 * tw) * s))
        painter.restore()
