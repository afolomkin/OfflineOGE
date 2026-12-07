"""Ёлка достижений для кабинета «Мой прогресс».

Рисуется вектором: три пушистых яруса, спиральная гирлянда, подарки под
ёлкой, снег и ёлочные шарики-достижения. На шарик можно навести курсор и
увидеть, какая это награда (полученная горит глянцем с узором, ближайшие
будущие висят матовыми силуэтами). Звезда на макушке загорается, когда
собраны все достижения.

Настройка ``ui_ny_tree`` общая для всей сети и переключается в
«Администратор → Оформление».
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QToolTip, QWidget

from app.ui_qt.new_year_art import draw_snowflake, draw_sparkle_star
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

#: Позиции шариков в логической системе координат 200×236.
ORNAMENT_SPOTS = (
    (100.0, 68.0),
    (83.0, 84.0),
    (117.0, 84.0),
    (73.0, 114.0),
    (100.0, 106.0),
    (127.0, 114.0),
    (86.0, 138.0),
    (114.0, 138.0),
    (54.0, 164.0),
    (83.0, 156.0),
    (117.0, 156.0),
    (146.0, 164.0),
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
    """Интерактивная ёлка с шариками по достижениям и мигающими огоньками."""

    FRAME_MS = 90

    DESIGN_WIDTH = 200.0
    DESIGN_HEIGHT = 236.0

    def __init__(
        self,
        earned: int = 0,
        total: int = 0,
        parent: QWidget | None = None,
        *,
        badges: list | tuple | None = None,
    ):
        super().__init__(parent)
        self.setMinimumSize(200, 236)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self._earned = max(0, int(earned))
        self._total = max(0, int(total))
        self._badges = list(badges) if badges is not None else []
        self._spot_badges: list[tuple[bool, object | None]] = []
        self._hovered_spot: int | None = None
        self._jiggle_spot: int | None = None
        self._jiggle_left = 0.0
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self._rebuild_spots()

    # ------------------------------------------------------------- состояние
    def _rebuild_spots(self) -> None:
        spots = len(ORNAMENT_SPOTS)
        if self._badges:
            earned_list = [b for b in self._badges if getattr(b, "earned", False)]
            locked_list = [b for b in self._badges if not getattr(b, "earned", False)]
            ordered = [(True, b) for b in earned_list[:spots]]
            if len(ordered) < spots:
                need = spots - len(ordered)
                ordered.extend((False, b) for b in locked_list[:need])
            self._spot_badges = ordered
            return
        lit = min(self._earned, spots)
        total_slots = min(max(self._total, lit), spots)
        self._spot_badges = [
            (idx < lit, None) for idx in range(total_slots)
        ]

    def set_progress(
        self,
        earned: int,
        total: int,
        *,
        badges: list | tuple | None = None,
    ) -> None:
        self._earned = max(0, int(earned))
        self._total = max(0, int(total))
        if badges is not None:
            self._badges = list(badges)
        self._rebuild_spots()
        self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        dt = self.FRAME_MS / 1000.0
        self._phase += dt
        if self._jiggle_left > 0.0:
            self._jiggle_left = max(0.0, self._jiggle_left - dt)
            if self._jiggle_left == 0.0:
                self._jiggle_spot = None
        self.update()

    # ------------------------------------------------------- мышь и подсказки
    def _transform(self) -> tuple[float, float, float]:
        width = max(1, self.width())
        height = max(1, self.height())
        scale = min(width / self.DESIGN_WIDTH, height / self.DESIGN_HEIGHT)
        dx = (width - self.DESIGN_WIDTH * scale) / 2.0
        dy = (height - self.DESIGN_HEIGHT * scale) / 2.0
        return scale, dx, dy

    def _spot_at(self, pos: QPointF) -> int | None:
        scale, dx, dy = self._transform()
        lx = (pos.x() - dx) / scale
        ly = (pos.y() - dy) / scale
        hit_r = 9.5
        for index in range(len(self._spot_badges)):
            sx, sy = ORNAMENT_SPOTS[index]
            if (lx - sx) ** 2 + (ly - sy) ** 2 <= hit_r * hit_r:
                return index
        return None

    def _tooltip_for(self, index: int) -> str:
        if not (0 <= index < len(self._spot_badges)):
            return ""
        is_earned, badge = self._spot_badges[index]
        if badge is None:
            return "Награда получена" if is_earned else "Доступное место на ёлке"
        title = str(getattr(badge, "title", "") or "Достижение")
        desc = str(getattr(badge, "description", "") or "")
        status = "Получено!" if is_earned else "Ещё не открыто"
        return f"{title} ({status})\n{desc}" if desc else f"{title} ({status})"

    def mouseMoveEvent(self, event):  # noqa: N802
        spot = self._spot_at(event.position())
        if spot != self._hovered_spot:
            self._hovered_spot = spot
            self.setCursor(Qt.PointingHandCursor if spot is not None else Qt.ArrowCursor)
            self.update()
        if spot is not None:
            tip = self._tooltip_for(spot)
            if tip:
                QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            spot = self._spot_at(event.position())
            if spot is not None:
                self._jiggle_spot = spot
                self._jiggle_left = 0.7
                tip = self._tooltip_for(spot)
                if tip:
                    QToolTip.showText(event.globalPosition().toPoint(), tip, self)
                self.update()
        super().mousePressEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        if self._hovered_spot is not None:
            self._hovered_spot = None
            self.setCursor(Qt.ArrowCursor)
            self.update()
        QToolTip.hideText()
        super().leaveEvent(event)

    def event(self, ev):
        if ev.type() == QEvent.ToolTip and self._hovered_spot is not None:
            tip = self._tooltip_for(self._hovered_spot)
            if tip:
                QToolTip.showText(ev.globalPos(), tip, self)
                return True
        return super().event(ev)

    # ------------------------------------------------------------- отрисовка
    def paintEvent(self, event):  # noqa: N802
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return
        scale, dx, dy = self._transform()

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

        # Мягкое праздничное свечение вокруг ёлки.
        glow = QRadialGradient(QPointF(100.0, 128.0), 112.0)
        glow.setColorAt(0.0, QColor(255, 236, 170, 42 if dark else 30))
        glow.setColorAt(1.0, QColor(255, 236, 170, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(100.0, 128.0), 112.0, 112.0)

        # Сугроб под ёлкой.
        snow = QLinearGradient(0.0, 214.0, 0.0, 235.0)
        snow.setColorAt(0.0, QColor(255, 255, 255))
        snow.setColorAt(1.0, QColor(214, 228, 247) if not dark else QColor(196, 212, 236))
        painter.setBrush(snow)
        painter.drawEllipse(QPointF(100.0, 224.0), 86.0, 11.5)
        painter.setBrush(QColor(28, 52, 92, 32))
        painter.drawEllipse(QPointF(100.0, 230.0), 74.0, 6.5)

        # Ствол и декоративная кадка.
        painter.setBrush(QColor("#784B24"))
        painter.drawRoundedRect(QRectF(92.0, 194.0, 16.0, 20.0), 3.0, 3.0)
        painter.setBrush(QColor("#9E6737"))
        painter.drawRoundedRect(QRectF(85.0, 208.0, 30.0, 16.0), 4.0, 4.0)
        painter.setBrush(QColor("#C62828"))
        painter.drawRect(QRectF(85.0, 214.0, 30.0, 4.0))

        # Три пушистых яруса хвои.
        tiers = (
            (22.0, 56.0, 144.0, 96.0),
            (60.0, 40.0, 160.0, 150.0),
            (104.0, 24.0, 176.0, 202.0),
        )
        for tier_idx, (top, left, right, bottom) in enumerate(tiers):
            mid_y = (top + bottom) * 0.5
            path = QPainterPath()
            path.moveTo(100.0, top)
            path.quadTo(left + 12.0, mid_y - 4.0, left, bottom)
            # Фестоны нижнего края ветвей.
            scallops = 4 + tier_idx
            span = right - left
            for step in range(scallops):
                x0 = left + span * (step / scallops)
                x1 = left + span * ((step + 1) / scallops)
                xm = (x0 + x1) * 0.5
                path.quadTo(xm, bottom + 9.0, x1, bottom)
            path.quadTo(right - 12.0, mid_y - 4.0, 100.0, top)
            path.closeSubpath()

            # Тень под предыдущим ярусом.
            if tier_idx > 0:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(10, 38, 20, 45))
                painter.drawEllipse(QPointF(100.0, top + 14.0), 22.0 + tier_idx * 9.0, 7.0)

            tier_grad = QLinearGradient(0.0, top, 0.0, bottom)
            tier_grad.setColorAt(0.0, QColor("#328A4E") if not dark else QColor("#2B7048"))
            tier_grad.setColorAt(0.55, QColor("#206D3C") if not dark else QColor("#1E5A37"))
            tier_grad.setColorAt(1.0, QColor("#134B28") if not dark else QColor("#123F26"))
            painter.setPen(QPen(QColor("#144927") if not dark else QColor("#358B58"), 0.8))
            painter.setBrush(tier_grad)
            painter.drawPath(path)

            # Снежная изморозь по кончикам ветвей.
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 195))
            for step in range(scallops):
                x0 = left + span * (step / scallops) + 2.0
                x1 = left + span * ((step + 1) / scallops) - 2.0
                xm = (x0 + x1) * 0.5
                rim = QPainterPath()
                rim.moveTo(x0, bottom - 0.5)
                rim.quadTo(xm, bottom + 6.5, x1, bottom - 0.5)
                rim.quadTo(xm, bottom + 2.0, x0, bottom - 0.5)
                rim.closeSubpath()
                painter.drawPath(rim)

        # Подарки под ёлкой (1–3 коробочки в зависимости от прогресса).
        gifts = (
            (54.0, 207.0, 20.0, 16.0, "#2F80ED", "#F2C94C"),
            (126.0, 208.0, 22.0, 15.0, "#E23E3E", "#FFFFFF"),
            (72.0, 211.0, 15.0, 13.0, "#9B51E0", "#F2C94C"),
        )
        gift_count = 0 if self._earned <= 0 else (1 if self._earned < 3 else (2 if self._earned < 7 else 3))
        for gx, gy, gw, gh, box_col, rib_col in gifts[:gift_count]:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(box_col))
            painter.drawRoundedRect(QRectF(gx, gy, gw, gh), 2.5, 2.5)
            painter.setBrush(QColor(rib_col))
            painter.drawRect(QRectF(gx + gw * 0.5 - 1.5, gy, 3.0, gh))
            painter.drawRect(QRectF(gx, gy + gh * 0.5 - 1.5, gw, 3.0))
            painter.drawEllipse(QPointF(gx + gw * 0.5 - 2.4, gy - 1.4), 2.6, 1.8)
            painter.drawEllipse(QPointF(gx + gw * 0.5 + 2.4, gy - 1.4), 2.6, 1.8)

        # Спиральная гирлянда-огоньки на ёлке.
        garland_strands = (
            (84.0, 62.0, 118.0, 82.0, 7),
            (66.0, 108.0, 136.0, 134.0, 9),
            (46.0, 154.0, 156.0, 186.0, 11),
        )
        for row_idx, (x0, y0, x1, y1, count) in enumerate(garland_strands):
            wire = QPainterPath()
            wire.moveTo(x0, y0)
            wire.quadTo((x0 + x1) * 0.5, (y0 + y1) * 0.5 + 10.0, x1, y1)
            painter.setPen(QPen(QColor(255, 240, 190, 95), 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(wire)
            painter.setPen(Qt.NoPen)
            for idx in range(count):
                t = idx / float(max(1, count - 1))
                cx = (1 - t) * (1 - t) * x0 + 2 * (1 - t) * t * ((x0 + x1) * 0.5) + t * t * x1
                cy = (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * ((y0 + y1) * 0.5 + 10.0) + t * t * y1
                phase = self._phase * 2.2 - idx * 0.75 - row_idx * 1.1
                brightness = max(0.22, 0.5 + 0.5 * math.sin(phase))
                color = QColor(ORNAMENT_COLORS[(idx + row_idx) % len(ORNAMENT_COLORS)])
                halo = QColor(color)
                halo.setAlpha(int(24 + 98 * brightness))
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(cx, cy), 5.4, 5.4)
                lit = QColor(color)
                lit.setAlpha(int(155 + 100 * brightness))
                painter.setBrush(lit)
                painter.drawEllipse(QPointF(cx, cy), 2.0, 2.0)

        # Шарики-достижения (полученные — глянцевые с узором, будущие — силуэты).
        for index, (is_earned, _badge) in enumerate(self._spot_badges):
            x, y = ORNAMENT_SPOTS[index]
            hovered = index == self._hovered_spot
            jiggle = (
                math.sin(self._phase * 18.0) * 1.6
                if index == self._jiggle_spot
                else (math.sin(self._phase * 4.5) * 0.9 if hovered else 0.0)
            )
            bx = x + jiggle
            by = y

            # Золотой крючок-петелька сверху шарика.
            painter.setPen(QPen(QColor("#D4AF37" if is_earned else "#8C98A4"), 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(bx, by - 6.6), 1.6, 1.6)

            if not is_earned:
                rim_col = QColor(200, 218, 236, 150 if hovered else 95)
                fill_col = QColor(255, 255, 255, 44 if hovered else 24)
                painter.setPen(QPen(rim_col, 1.0, Qt.DashLine if not hovered else Qt.SolidLine))
                painter.setBrush(fill_col)
                painter.drawEllipse(QPointF(bx, by), 5.4, 5.4)
                continue

            color = QColor(ORNAMENT_COLORS[index % len(ORNAMENT_COLORS)])
            if hovered:
                halo = QColor(color)
                halo.setAlpha(110)
                painter.setPen(Qt.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(bx, by), 9.2, 9.2)

            radius = 6.3 if hovered else 5.8
            shine = QRadialGradient(QPointF(bx - 1.8, by - 2.1), radius * 1.35)
            shine.setColorAt(0.0, QColor(255, 255, 255, 240))
            shine.setColorAt(0.35, color)
            shine.setColorAt(1.0, color.darker(140))
            painter.setPen(QPen(QColor(255, 255, 255, 130 if hovered else 90), 0.85))
            painter.setBrush(shine)
            painter.drawEllipse(QPointF(bx, by), radius, radius)

            # Узор на шарике: полоска или звёздочка.
            painter.setPen(Qt.NoPen)
            if index % 2 == 0:
                painter.setBrush(QColor(255, 245, 195, 150))
                painter.drawRoundedRect(QRectF(bx - radius + 1.0, by - 1.0, (radius - 1.0) * 2.0, 2.0), 1.0, 1.0)
            else:
                draw_sparkle_star(painter, QPointF(bx, by + 0.5), 2.5, 1.1, QColor(255, 255, 255, 180), points=4, glow=False)

            painter.setBrush(QColor(255, 255, 255, 225))
            painter.drawEllipse(QPointF(bx - 1.9, by - 2.3), 1.4, 1.4)

        # Звезда на макушке.
        complete = self._total > 0 and self._earned >= self._total
        if complete:
            pulse = 0.72 + 0.28 * abs(math.sin(self._phase * 1.7))
            star_col = QColor("#F6C445")
            halo = QColor(246, 196, 69, int(85 * pulse))
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(100.0, 13.0), 19.0, 19.0)
            draw_sparkle_star(painter, QPointF(100.0, 13.0), 11.5, 4.8, star_col, glow=False)
        else:
            dim = QColor("#C9CFD6") if not dark else QColor("#7C8794")
            draw_sparkle_star(painter, QPointF(100.0, 13.0), 10.5, 4.4, dim, glow=False)

        # Снежинки внутри композиции.
        for index, (x, y, speed, radius) in enumerate(FLAKES):
            yy = 8.0 + math.fmod(y + self._phase * speed, 218.0)
            alpha = 90 + int(95 * abs(math.sin(self._phase * 0.9 + index)))
            flake_col = QColor(255, 255, 255, min(210, alpha))
            if index % 3 == 0:
                draw_snowflake(
                    painter,
                    QPointF(x, yy),
                    radius * 1.8,
                    flake_col,
                    angle=self._phase * 0.5 + index,
                    line_width=0.9,
                )
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(flake_col)
                painter.drawEllipse(QPointF(x, yy), radius, radius)
