"""Ёлка достижений для кабинета «Мой прогресс».

Рисуется вектором: три пушистых яруса, спиральная гирлянда, подарки под
ёлкой, снег и ёлочные шарики-достижения. На шарик можно навести курсор и
увидеть, какая это награда (полученная горит глянцем с узором, ближайшие
будущие висят матовыми силуэтами). Звезда на макушке загорается, когда
собраны все достижения, а по пасхалке — после трёх щелчков по ней (ключ
``ui_egg_tree_star``).

Настройка ``ui_ny_tree`` общая для всей сети и переключается в
«Администратор → Оформление».
"""

from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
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

    #: Пасхалка: три щелчка по звезде на макушке.
    egg_found = Signal()

    STAR_POINT = (100.0, 13.0)
    STAR_HIT = 15.0
    STAR_CLICKS = 3

    def __init__(
        self,
        earned: int = 0,
        total: int = 0,
        parent: QWidget | None = None,
        *,
        badges: list | tuple | None = None,
        egg_enabled: bool = False,
        star_found: bool = False,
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
        self._egg_enabled = bool(egg_enabled)
        self._egg_found = bool(star_found)
        self._star_clicks = self.STAR_CLICKS if self._egg_found else 0
        self._star_boost = 0.0
        self._star_hover = False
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
        if self._star_boost > 0.0:
            self._star_boost = max(0.0, self._star_boost - dt)
        self.update()

    # ---------------------------------------------------------- пасхалка
    def set_egg_enabled(self, enabled: bool) -> None:
        """Включает пасхалку со звездой (без пересборки ёлки)."""
        self._egg_enabled = bool(enabled)
        if not self._egg_enabled:
            self._star_hover = False
        self.update()

    def _star_at(self, pos: QPointF) -> bool:
        if not self._egg_enabled:
            return False
        scale, dx, dy = self._transform()
        lx = (pos.x() - dx) / scale
        ly = (pos.y() - dy) / scale
        sx, sy = self.STAR_POINT
        return (lx - sx) ** 2 + (ly - sy) ** 2 <= self.STAR_HIT ** 2

    def _click_star(self) -> None:
        """Считает щелчки по звезде и зажигает её на третьем."""
        if self._egg_found:
            self._star_boost = 0.7
            return
        self._star_clicks += 1
        self._star_boost = 0.9
        if self._star_clicks >= self.STAR_CLICKS:
            self._egg_found = True
            self._star_boost = 1.6
            self.egg_found.emit()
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
        on_star = self._star_at(event.position())
        if on_star != self._star_hover:
            self._star_hover = on_star
            self.update()
        spot = self._spot_at(event.position())
        if spot != self._hovered_spot:
            self._hovered_spot = spot
            self.update()
        if spot is not None or on_star:
            self.setCursor(Qt.PointingHandCursor)
            if spot is not None:
                tip = self._tooltip_for(spot)
                if tip:
                    QToolTip.showText(event.globalPosition().toPoint(), tip, self)
            else:
                QToolTip.hideText()
        else:
            self.setCursor(Qt.ArrowCursor)
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            if self._star_at(event.position()):
                self._click_star()
            else:
                spot = self._spot_at(event.position())
                if spot is not None:
                    self._jiggle_spot = spot
                    self._jiggle_left = 0.7
                    tip = self._tooltip_for(spot)
                    if tip:
                        QToolTip.showText(
                            event.globalPosition().toPoint(), tip, self
                        )
                    self.update()
        super().mousePressEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        if self._hovered_spot is not None:
            self._hovered_spot = None
            self.update()
        if self._star_hover:
            self._star_hover = False
            self.update()
        self.setCursor(Qt.ArrowCursor)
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
        glow = QRadialGradient(QPointF(100.0, 128.0), 116.0)
        glow.setColorAt(0.0, QColor(255, 236, 170, 48 if dark else 34))
        glow.setColorAt(1.0, QColor(255, 236, 170, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(100.0, 128.0), 116.0, 116.0)

        # Объёмный сугроб под ёлкой.
        snow = QLinearGradient(0.0, 213.0, 0.0, 236.0)
        snow.setColorAt(0.0, QColor(255, 255, 255))
        snow.setColorAt(0.65, QColor(235, 244, 255))
        snow.setColorAt(1.0, QColor(204, 222, 246) if not dark else QColor(186, 206, 234))
        painter.setBrush(snow)
        painter.drawEllipse(QPointF(100.0, 224.0), 88.0, 12.0)
        painter.setBrush(QColor(24, 48, 88, 36))
        painter.drawEllipse(QPointF(100.0, 230.0), 74.0, 6.5)

        # Ствол и деревянная кадка с дощечками, обручами и красным бантом.
        trunk_grad = QLinearGradient(92.0, 0.0, 108.0, 0.0)
        trunk_grad.setColorAt(0.0, QColor("#5A3617"))
        trunk_grad.setColorAt(0.45, QColor("#8A5629"))
        trunk_grad.setColorAt(1.0, QColor("#5A3617"))
        painter.setBrush(trunk_grad)
        painter.drawRoundedRect(QRectF(92.0, 193.0, 16.0, 18.0), 2.5, 2.5)

        tub = QPainterPath()
        tub.moveTo(83.0, 207.0)
        tub.lineTo(117.0, 207.0)
        tub.lineTo(113.5, 225.0)
        tub.lineTo(86.5, 225.0)
        tub.closeSubpath()
        tub_grad = QLinearGradient(83.0, 0.0, 117.0, 0.0)
        tub_grad.setColorAt(0.0, QColor("#70441F"))
        tub_grad.setColorAt(0.35, QColor("#B0733E"))
        tub_grad.setColorAt(0.70, QColor("#915B2C"))
        tub_grad.setColorAt(1.0, QColor("#663C1A"))
        painter.setPen(QPen(QColor("#522E12"), 0.7))
        painter.setBrush(tub_grad)
        painter.drawPath(tub)

        # Стыки дощечек кадки.
        painter.setPen(QPen(QColor(72, 38, 14, 110), 0.7))
        for px0, px1 in ((91.0, 92.5), (100.0, 100.0), (109.0, 107.5)):
            painter.drawLine(QPointF(px0, 207.5), QPointF(px1, 224.5))

        # Ободки кадки и красная лента с бантом.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#D4AF37"))
        painter.drawRoundedRect(QRectF(82.5, 206.5, 35.0, 2.6), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(85.5, 221.5, 29.0, 2.2), 1.0, 1.0)
        painter.setBrush(QColor("#C82828"))
        painter.drawRect(QRectF(84.5, 213.0, 31.0, 4.0))
        for side in (-1.0, 1.0):
            bow = QPainterPath()
            bow.moveTo(100.0, 215.0)
            bow.cubicTo(100.0 + side * 6.0, 211.0, 100.0 + side * 6.5, 218.5, 100.0, 216.0)
            bow.closeSubpath()
            painter.setBrush(QColor("#E63B3B"))
            painter.drawPath(bow)
        painter.setBrush(QColor("#F2C94C"))
        painter.drawEllipse(QPointF(100.0, 215.2), 1.8, 1.8)

        # Три пушистых яруса хвои (снизу вверх, чтобы верхние ветви естественно ложились поверх нижних).
        tiers = (
            (22.0, 56.0, 144.0, 96.0),
            (60.0, 40.0, 160.0, 150.0),
            (104.0, 24.0, 176.0, 202.0),
        )
        needle_col = QColor("#2D874B") if not dark else QColor("#2F8552")
        for tier_idx in range(len(tiers) - 1, -1, -1):
            top, left, right, bottom = tiers[tier_idx]
            mid_y = (top + bottom) * 0.5
            lx_mid = (100.0 + left) * 0.5
            rx_mid = (100.0 + right) * 0.5
            path = QPainterPath()
            path.moveTo(100.0, top)
            # Левый склон с пушистым выступом ветки.
            path.quadTo(lx_mid + 4.0, mid_y - 10.0, lx_mid - 7.0, mid_y + 1.0)
            path.quadTo(lx_mid - 1.0, mid_y + 4.0, left, bottom)
            scallops = 4 + tier_idx
            span = right - left
            for step in range(scallops):
                x0 = left + span * (step / scallops)
                x1 = left + span * ((step + 1) / scallops)
                xm = (x0 + x1) * 0.5
                path.quadTo(xm, bottom + 9.5, x1, bottom)
            # Правый склон с пушистым выступом ветки.
            path.quadTo(rx_mid + 1.0, mid_y + 4.0, rx_mid + 7.0, mid_y + 1.0)
            path.quadTo(rx_mid - 4.0, mid_y - 10.0, 100.0, top)
            path.closeSubpath()

            # Мягкая тень от текущего яруса на нижележащий.
            if tier_idx < len(tiers) - 1:
                painter.save()
                painter.translate(0.0, 4.5)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(8, 30, 15, 52))
                painter.drawPath(path)
                painter.restore()

            tier_grad = QLinearGradient(left, top, right, bottom)
            tier_grad.setColorAt(0.0, QColor("#349154") if not dark else QColor("#2A744A"))
            tier_grad.setColorAt(0.45, QColor("#277B44") if not dark else QColor("#22643E"))
            tier_grad.setColorAt(0.78, QColor("#185630") if not dark else QColor("#174C2E"))
            tier_grad.setColorAt(1.0, QColor("#103D20") if not dark else QColor("#0F3620"))
            painter.setPen(QPen(QColor("#134625") if not dark else QColor("#358B58"), 0.85))
            painter.setBrush(tier_grad)
            painter.drawPath(path)

            # Светлые штрихи-хвоинки внутри яруса и снежок на боковых веточках.
            painter.setPen(QPen(needle_col, 1.05, Qt.SolidLine, Qt.RoundCap))
            for step in range(scallops):
                xm = left + span * ((step + 0.5) / scallops)
                painter.drawLine(QPointF(xm - 2.0, bottom - 13.0), QPointF(xm - 4.5, bottom - 3.5))
                painter.drawLine(QPointF(xm + 2.0, bottom - 13.0), QPointF(xm + 4.5, bottom - 3.5))
            painter.drawLine(QPointF(lx_mid + 1.0, mid_y - 4.0), QPointF(lx_mid - 5.0, mid_y + 1.0))
            painter.drawLine(QPointF(rx_mid - 1.0, mid_y - 4.0), QPointF(rx_mid + 5.0, mid_y + 1.0))

            # Объёмная снежная изморозь с лёгкой голубой тенью на кончиках ветвей.
            painter.setPen(Qt.NoPen)
            for step in range(scallops):
                x0 = left + span * (step / scallops) + 1.5
                x1 = left + span * ((step + 1) / scallops) - 1.5
                xm = (x0 + x1) * 0.5
                rim = QPainterPath()
                rim.moveTo(x0, bottom - 0.5)
                rim.quadTo(xm, bottom + 7.2, x1, bottom - 0.5)
                rim.quadTo(xm, bottom + 1.4, x0, bottom - 0.5)
                rim.closeSubpath()
                painter.setBrush(QColor(186, 212, 240, 165))
                painter.drawPath(rim)
                rim_top = QPainterPath()
                rim_top.moveTo(x0 + 0.6, bottom - 1.0)
                rim_top.quadTo(xm, bottom + 5.6, x1 - 0.6, bottom - 1.0)
                rim_top.quadTo(xm, bottom + 0.6, x0 + 0.6, bottom - 1.0)
                rim_top.closeSubpath()
                painter.setBrush(QColor(255, 255, 255, 228))
                painter.drawPath(rim_top)

        # Объёмные подарки под ёлкой (1–3 коробочки + бирка + леденец-трость).
        gifts = (
            (50.0, 206.0, 22.0, 17.0, "#388BFF", "#1F5FC9", "#F4CA4E"),
            (126.0, 207.0, 23.0, 16.0, "#EA4343", "#AD1F1F", "#FFFFFF"),
            (72.0, 210.0, 16.0, 14.0, "#A960EE", "#7330B5", "#F4CA4E"),
        )
        gift_count = 0 if self._earned <= 0 else (1 if self._earned < 3 else (2 if self._earned < 7 else 3))
        for g_idx, (gx, gy, gw, gh, c_light, c_dark, rib_col) in enumerate(gifts[:gift_count]):
            painter.setPen(Qt.NoPen)
            # Тень под коробкой.
            painter.setBrush(QColor(20, 42, 78, 45))
            painter.drawEllipse(QPointF(gx + gw * 0.5, gy + gh + 0.5), gw * 0.54, 2.4)

            bgrad = QLinearGradient(gx, gy, gx + gw, gy + gh)
            bgrad.setColorAt(0.0, QColor(c_light))
            bgrad.setColorAt(1.0, QColor(c_dark))
            painter.setBrush(bgrad)
            painter.drawRoundedRect(QRectF(gx, gy, gw, gh), 2.4, 2.4)

            # Крышка коробки.
            painter.setBrush(QColor(c_light).lighter(110))
            painter.drawRoundedRect(QRectF(gx - 1.0, gy - 1.0, gw + 2.0, 4.2), 1.6, 1.6)
            painter.setBrush(QColor(0, 0, 0, 35))
            painter.drawRect(QRectF(gx, gy + 3.2, gw, 1.3))

            # Лента и двойной бант.
            painter.setBrush(QColor(rib_col))
            painter.drawRect(QRectF(gx + gw * 0.5 - 1.5, gy - 1.0, 3.0, gh + 1.0))
            painter.drawRect(QRectF(gx, gy + gh * 0.52 - 1.4, gw, 2.8))
            for side in (-1.0, 1.0):
                loop = QPainterPath()
                cx = gx + gw * 0.5
                loop.moveTo(cx, gy - 1.0)
                loop.cubicTo(cx + side * 4.5, gy - 5.2, cx + side * 5.2, gy - 0.5, cx, gy - 0.5)
                loop.closeSubpath()
                painter.drawPath(loop)
            painter.drawEllipse(QPointF(gx + gw * 0.5, gy - 1.2), 1.5, 1.3)
            if g_idx == 0:
                painter.save()
                painter.translate(gx + gw * 0.72, gy + 5.0)
                painter.rotate(18.0)
                painter.setBrush(QColor("#FFF8DC"))
                painter.drawRoundedRect(QRectF(-2.0, 0.0, 4.0, 5.2), 0.9, 0.9)
                painter.restore()

        if gift_count >= 3:
            # Леденец-трость возле правого подарка.
            cane = QPainterPath()
            cane.moveTo(153.0, 222.0)
            cane.lineTo(153.0, 211.0)
            cane.arcTo(QRectF(153.0, 207.5, 6.0, 6.0), 180, -180)
            painter.setPen(QPen(QColor("#FFFFFF"), 2.4, Qt.SolidLine, Qt.RoundCap))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(cane)
            painter.setPen(QPen(QColor("#E23E3E"), 1.5, Qt.DashLine, Qt.RoundCap))
            painter.drawPath(cane)

        # Золотистая мишура + спиральная гирлянда-огоньки на ёлке.
        garland_strands = (
            (82.0, 62.0, 120.0, 82.0, 7),
            (64.0, 108.0, 138.0, 134.0, 9),
            (44.0, 154.0, 158.0, 186.0, 11),
        )
        for row_idx, (x0, y0, x1, y1, count) in enumerate(garland_strands):
            wire = QPainterPath()
            wire.moveTo(x0, y0)
            wire.quadTo((x0 + x1) * 0.5, (y0 + y1) * 0.5 + 10.5, x1, y1)
            # Мягкий золотой отблеск мишуры.
            painter.setPen(QPen(QColor(255, 228, 150, 72), 2.4, Qt.SolidLine, Qt.RoundCap))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(wire)
            painter.setPen(QPen(QColor(255, 244, 205, 115), 0.9))
            painter.drawPath(wire)

            painter.setPen(Qt.NoPen)
            for idx in range(count):
                t = idx / float(max(1, count - 1))
                cx = (1 - t) * (1 - t) * x0 + 2 * (1 - t) * t * ((x0 + x1) * 0.5) + t * t * x1
                cy = (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * ((y0 + y1) * 0.5 + 10.5) + t * t * y1
                phase = self._phase * 2.2 - idx * 0.75 - row_idx * 1.1
                brightness = max(0.24, 0.5 + 0.5 * math.sin(phase))
                color = QColor(ORNAMENT_COLORS[(idx + row_idx) % len(ORNAMENT_COLORS)])
                halo = QColor(color)
                halo.setAlpha(int(26 + 108 * brightness))
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(cx, cy), 5.6, 5.6)
                lit = QColor(color)
                lit.setAlpha(int(165 + 90 * brightness))
                painter.setBrush(lit)
                painter.drawEllipse(QPointF(cx, cy), 2.1, 2.1)
                painter.setBrush(QColor(255, 255, 255, int(105 + 125 * brightness)))
                painter.drawEllipse(QPointF(cx - 0.5, cy - 0.5), 0.85, 0.85)
                if brightness > 0.82:
                    painter.setPen(QPen(QColor(255, 255, 235, int(160 * brightness)), 0.75, Qt.SolidLine, Qt.RoundCap))
                    painter.drawLine(QPointF(cx - 3.6, cy), QPointF(cx + 3.6, cy))
                    painter.drawLine(QPointF(cx, cy - 3.6), QPointF(cx, cy + 3.6))
                    painter.setPen(Qt.NoPen)

        # Шарики-достижения: колпачок, узор, глянец и маятниковое покачивание при наведении/клике.
        for index, (is_earned, _badge) in enumerate(self._spot_badges):
            x, y = ORNAMENT_SPOTS[index]
            hovered = index == self._hovered_spot
            if index == self._jiggle_spot:
                swing_deg = math.sin(self._phase * 18.0) * 14.0 * min(1.0, self._jiggle_left / 0.35)
            elif hovered:
                swing_deg = math.sin(self._phase * 4.8) * 6.5
            else:
                swing_deg = 0.0

            painter.save()
            pivot = QPointF(x, y - 7.5)
            painter.translate(pivot)
            painter.rotate(swing_deg)
            painter.translate(-pivot)

            # Золотой крючок-петелька и колпачок крепления.
            painter.setPen(QPen(QColor("#D4AF37" if is_earned else "#8C98A4"), 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(x, y - 7.2), 1.4, 1.4)

            if not is_earned:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(175, 190, 206, 120 if hovered else 80))
                painter.drawRoundedRect(QRectF(x - 1.8, y - 6.3, 3.6, 2.0), 0.7, 0.7)
                rim_col = QColor(208, 224, 240, 165 if hovered else 100)
                fill_col = QColor(255, 255, 255, 48 if hovered else 24)
                painter.setPen(QPen(rim_col, 1.0, Qt.DashLine if not hovered else Qt.SolidLine))
                painter.setBrush(fill_col)
                painter.drawEllipse(QPointF(x, y), 5.5, 5.5)
                painter.restore()
                continue

            color = QColor(ORNAMENT_COLORS[index % len(ORNAMENT_COLORS)])
            if hovered:
                halo = QColor(color)
                halo.setAlpha(120)
                painter.setPen(Qt.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(x, y), 9.6, 9.6)

            radius = 6.5 if hovered else 6.0
            shine = QRadialGradient(QPointF(x - 2.0, y - 2.2), radius * 1.42)
            shine.setColorAt(0.0, QColor(255, 255, 255, 245))
            shine.setColorAt(0.30, color.lighter(115))
            shine.setColorAt(0.75, color)
            shine.setColorAt(1.0, color.darker(150))
            painter.setPen(QPen(QColor(255, 255, 255, 145 if hovered else 95), 0.85))
            painter.setBrush(shine)
            painter.drawEllipse(QPointF(x, y), radius, radius)

            # Золотой колпачок шарика.
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#E3BD42"))
            painter.drawRoundedRect(QRectF(x - 2.1, y - radius - 0.9, 4.2, 2.2), 0.8, 0.8)

            # Четыре варианта праздничного узора внутри сферы.
            clip = QPainterPath()
            clip.addEllipse(QPointF(x, y), radius - 0.5, radius - 0.5)
            painter.save()
            painter.setClipPath(clip)
            pattern = index % 4
            if pattern == 0:
                painter.setPen(QPen(QColor(255, 245, 195, 165), 1.4, Qt.SolidLine, Qt.RoundCap))
                painter.setBrush(Qt.NoBrush)
                swirl = QPainterPath()
                swirl.moveTo(x - radius, y - 1.5)
                swirl.quadTo(x, y + 2.5, x + radius, y - 1.5)
                painter.drawPath(swirl)
                swirl2 = QPainterPath()
                swirl2.moveTo(x - radius, y + 2.0)
                swirl2.quadTo(x, y + 5.2, x + radius, y + 2.0)
                painter.drawPath(swirl2)
            elif pattern == 1:
                draw_sparkle_star(painter, QPointF(x, y + 0.4), 2.7, 1.1, QColor(255, 255, 255, 195), points=4, glow=False)
            elif pattern == 2:
                draw_snowflake(painter, QPointF(x, y + 0.3), 2.8, QColor(255, 255, 255, 185), line_width=0.7)
            else:
                painter.setBrush(QColor(255, 245, 190, 185))
                for dx, dy in ((-2.4, 1.6), (0.2, 2.6), (2.5, 1.1)):
                    painter.drawEllipse(QPointF(x + dx, y + dy), 0.9, 0.9)
            painter.restore()

            # Глянцевый блик стекла.
            painter.setBrush(QColor(255, 255, 255, 230))
            painter.drawEllipse(QPointF(x - 2.0, y - 2.4), 1.4, 1.2)
            painter.restore()

        # Звезда на макушке. Пасхалка: три щелчка зажигают её даже без
        # полного набора достижений; после находки она остаётся золотой.
        complete = self._total > 0 and self._earned >= self._total
        lit = complete or self._egg_found
        if lit or self._star_boost > 0.01:
            pulse = 0.72 + 0.28 * abs(math.sin(self._phase * 1.7))
            pulse = min(1.6, pulse + self._star_boost * 0.35)
            halo_r = 23.0 + 6.0 * self._star_boost
            star_col = QColor("#F6C445")
            halo = QRadialGradient(QPointF(100.0, 13.0), halo_r)
            halo.setColorAt(0.0, QColor(255, 236, 135, int(145 * pulse)))
            halo.setColorAt(0.55, QColor(246, 196, 69, int(65 * pulse)))
            halo.setColorAt(1.0, QColor(246, 196, 69, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(100.0, 13.0), halo_r, halo_r)
            draw_sparkle_star(
                painter,
                QPointF(100.0, 13.0),
                12.0 + 2.5 * self._star_boost,
                5.0 + 1.0 * self._star_boost,
                star_col,
                glow=False,
            )
            if self._egg_found:
                for index in range(4):
                    angle = self._phase * 1.8 + index * math.tau / 4.0
                    sx = 100.0 + math.cos(angle) * 24.0
                    sy = 13.0 + math.sin(angle) * 15.0
                    col = QColor(255, 248, 205, 200)
                    draw_snowflake(
                        painter,
                        QPointF(sx, sy),
                        2.2,
                        col,
                        angle=angle,
                        line_width=0.7,
                    )
        else:
            dim = QColor("#C9CFD6") if not dark else QColor("#7C8794")
            if self._star_hover:
                dim = QColor("#E4C765")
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
