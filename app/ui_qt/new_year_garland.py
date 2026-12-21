"""Гирлянда по верхнему краю главного окна.

Украшение живёт отдельным прозрачным слоем поверх окна: еловая веточка
провисает лёгкими дугами с привязкой к границе сайдбара, а каплевидные
лампочки переливаются «бегущей волной» и мягким свечением. Слой не ловит
мышь, так что кнопки и меню под ним работают как обычно.

Режим хранится в таблице ``settings`` под ключом ``ui_ny_garland`` и
переключается в «Администратор → Оформление».

Пасхалка: три щелчка по лампочкам (ключ ``ui_egg_garland``) дают ученику
достижение «Электрик». Щелчки считает :class:`app.ui_qt.eggs_ui.ClickEgg`.
На главном экране ученик не выбран, поэтому пасхалка включается только в
открытом кабинете «Мой прогресс»; слой при этом остаётся прозрачным для
мыши, и кнопки под ним работают как обычно.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from app.ui_qt.eggs_ui import ClickEgg
from app.ui_qt.theme import Theme

#: Палитра лампочек: тёплые и холодные по кругу.
BULB_COLORS = (
    "#E63E3E",  # красная
    "#F6C945",  # тёплая золотая
    "#34C759",  # изумрудная
    "#4A90E2",  # сапфировая
    "#EC6AA8",  # розовая
    "#38D0D0",  # бирюзовая
)


class GarlandOverlay(QWidget):
    """Прозрачный слой с еловой гирляндой вдоль верхней кромки окна."""

    FRAME_MS = 100

    #: Высота слоя: пушистая веточка с провисом, лампочки и мягкое свечение.
    HEIGHT = 42

    #: Шаг между «крючками» в рабочей части окна.
    ANCHOR_STEP = 260.0

    #: Насколько глубоко гирлянда провисает между крючками.
    SAG = 12.0

    #: Шаг между лампочками.
    BULB_STEP = 44.0

    #: Пасхалка: три щелчка по лампочкам гирлянды.
    egg_found = Signal()
    EGG_CLICKS = 3
    EGG_RADIUS = 14.0

    def __init__(
        self,
        parent: QWidget | None = None,
        enabled: bool = True,
        sidebar: QWidget | None = None,
        *,
        egg_enabled: bool = False,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(self.HEIGHT)
        self._enabled = bool(enabled)
        self._sidebar = sidebar
        self._phase = 0.0
        self._egg_enabled = bool(egg_enabled)
        self._egg: ClickEgg | None = None
        self._egg_found = False
        self._egg_flash = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        if self._enabled and self.isVisible():
            self._timer.start()
        self._sync_egg()

    # ------------------------------------------------------------- состояние
    def enabled(self) -> bool:
        return self._enabled

    def set_sidebar(self, sidebar: QWidget | None) -> None:
        """Привязывает точку подвеса к границе левого меню."""
        self._sidebar = sidebar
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

    # ---------------------------------------------------------- пасхалка
    def set_egg_enabled(self, enabled: bool) -> None:
        """Включает пасхалку: щелчки по лампочкам гирлянды."""
        self._egg_enabled = bool(enabled)
        self._sync_egg()
        self.update()

    def _sync_egg(self) -> None:
        if self._egg_enabled and self._egg is None:
            self._egg = ClickEgg(
                self,
                clicks=self.EGG_CLICKS,
                hit=self._hit_bulb,
                parent=self,
            )
            self._egg.clicked.connect(self._on_egg_click)
            self._egg.found.connect(self._on_egg_found)
        elif not self._egg_enabled and self._egg is not None:
            self._egg.stop()
            self._egg.deleteLater()
            self._egg = None

    def _bulb_center(
        self, index: int, width: int, seam: float
    ) -> QPointF | None:
        count = max(4, int(width / self.BULB_STEP))
        if index < 0 or index >= count:
            return None
        spacing = width / float(count)
        x = spacing * (index + 0.5)
        y = self._wire_y(x, seam, width) + 1.0
        return QPointF(x, y + 8.5)

    def _hit_bulb(self, pos: QPointF) -> bool:
        """Щелчок засчитывается по самой лампочке и её свечению."""
        width = self.width()
        if width <= 0:
            return False
        seam = self._seam_x(width)
        count = max(4, int(width / self.BULB_STEP))
        spacing = width / float(count)
        nearest = int(pos.x() / spacing - 0.5)
        limit = self.EGG_RADIUS ** 2
        for index in (nearest - 1, nearest, nearest + 1):
            center = self._bulb_center(index, width, seam)
            if center is None:
                continue
            if (pos.x() - center.x()) ** 2 + (pos.y() - center.y()) ** 2 <= limit:
                return True
        return False

    def _on_egg_click(self) -> None:
        self._egg_flash = 0.8
        self.update()

    def _on_egg_found(self) -> None:
        self._egg_found = True
        self._egg_flash = 1.4
        self.update()
        self.egg_found.emit()

    def place(self) -> None:
        """Растягивает гирлянду по верхнему краю родительского окна."""
        parent = self.parentWidget()
        if parent is None:
            return
        self.setGeometry(0, 0, max(1, parent.width()), self.HEIGHT)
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
        if self._egg_flash > 0.0:
            self._egg_flash = max(0.0, self._egg_flash - self.FRAME_MS / 1000.0)
        self.update()

    # ------------------------------------------------------------- геометрия
    def _seam_x(self, width: int) -> float:
        sidebar = self._sidebar
        if (
            sidebar is not None
            and sidebar.isVisible()
            and 40 <= sidebar.width() < width - 100
        ):
            return float(sidebar.width())
        return 0.0

    def _wire_y(self, x: float, seam: float, width: int) -> float:
        """Высота провода в точке ``x``: отдельная дуга над меню и равные дуги над полем."""
        if seam > 0.0 and x <= seam:
            t = max(0.0, min(1.0, x / seam))
            return 8.0 + (self.SAG * 0.72) * math.sin(math.pi * t)

        span_x = max(0.0, x - seam)
        content_w = max(80.0, float(width) - seam)
        arches = max(1, round(content_w / self.ANCHOR_STEP))
        step = content_w / float(arches)
        offset = math.fmod(span_x, step)
        if abs(span_x - content_w) < 0.5:
            offset = step
        return 8.0 + self.SAG * math.sin(math.pi * offset / step)

    def _anchor_xs(self, seam: float, width: int) -> list[float]:
        """Возвращает X-координаты точек подвеса гирлянды (для бантиков)."""
        anchors: list[float] = []
        if seam > 0.0:
            anchors.append(seam)
        content_w = max(80.0, float(width) - seam)
        arches = max(1, round(content_w / self.ANCHOR_STEP))
        step = content_w / float(arches)
        for idx in range(1, arches):
            anchors.append(seam + step * idx)
        return anchors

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
            dark = Theme.is_dark()
            seam = self._seam_x(width)

            # Тёмная основа провода и многослойная пышная еловая ветка.
            wire = QPainterPath()
            steps = max(32, int(width / 8.0))
            for index in range(steps + 1):
                x = width * index / steps
                y = self._wire_y(x, seam, width)
                if index == 0:
                    wire.moveTo(QPointF(x, y))
                else:
                    wire.lineTo(QPointF(x, y))

            needle_dark = QColor("#154728") if not dark else QColor("#123D23")
            needle_mid = QColor("#256B40") if not dark else QColor("#22643B")
            needle_light = QColor("#368E57") if not dark else QColor("#2F7D4E")
            needle_frost = QColor(225, 242, 255, 110 if not dark else 90)

            needle_step = 4.6
            needle_count = max(12, int(width / needle_step))
            painter.setPen(QPen(needle_dark, 1.5, Qt.SolidLine, Qt.RoundCap))
            for index in range(needle_count):
                nx = (index + 0.5) * (width / float(needle_count))
                ny = self._wire_y(nx, seam, width)
                spread = 4.2 + ((index * 7) % 4) * 0.9
                lean = 2.6 + (index % 3) * 0.9
                painter.drawLine(QPointF(nx, ny), QPointF(nx + lean, ny - spread * 0.72))
                painter.drawLine(QPointF(nx, ny), QPointF(nx + lean * 0.85, ny + spread * 0.88))

            painter.setPen(QPen(needle_mid, 1.15, Qt.SolidLine, Qt.RoundCap))
            for index in range(needle_count):
                nx = (index + 0.25) * (width / float(needle_count))
                ny = self._wire_y(nx, seam, width)
                spread = 3.5 + ((index * 5) % 3) * 0.85
                painter.drawLine(QPointF(nx, ny), QPointF(nx + 2.8, ny + spread * 0.75))
                painter.drawLine(QPointF(nx, ny), QPointF(nx - 2.2, ny - spread * 0.55))

            painter.setPen(QPen(needle_light, 0.95, Qt.SolidLine, Qt.RoundCap))
            for index in range(0, needle_count, 2):
                nx = (index + 0.6) * (width / float(needle_count))
                ny = self._wire_y(nx, seam, width)
                painter.drawLine(QPointF(nx, ny), QPointF(nx + 2.2, ny + 3.2))

            painter.setPen(QPen(needle_frost, 0.85, Qt.SolidLine, Qt.RoundCap))
            for index in range(1, needle_count, 4):
                nx = (index + 0.5) * (width / float(needle_count))
                ny = self._wire_y(nx, seam, width)
                painter.drawLine(QPointF(nx + 0.6, ny - 1.2), QPointF(nx + 2.6, ny - 3.6))

            painter.setBrush(Qt.NoBrush)
            painter.setPen(
                QPen(
                    QColor(28, 64, 40, 230) if not dark else QColor(38, 86, 56, 230),
                    2.2,
                    Qt.SolidLine,
                    Qt.RoundCap,
                )
            )
            painter.drawPath(wire)

            # Листочки остролиста и глянцевые ягодки между лампочками.
            berry_step = self.BULB_STEP * 2.0
            berry_count = max(2, int(width / berry_step))
            for index in range(berry_count):
                bx = (index + 0.25) * (width / float(berry_count))
                by = self._wire_y(bx, seam, width) + 1.2
                # Пара остроконечных листочков.
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("#1B6B38"))
                for side in (-1.0, 1.0):
                    leaf = QPainterPath()
                    leaf.moveTo(bx, by)
                    leaf.quadTo(bx + side * 4.5, by - 3.0, bx + side * 7.5, by + 0.8)
                    leaf.quadTo(bx + side * 4.0, by + 3.5, bx, by)
                    leaf.closeSubpath()
                    painter.drawPath(leaf)
                # Гроздь из трёх глянцевых ягодок.
                for ox, oy, r in ((-1.7, 0.2, 1.8), (1.7, 0.5, 1.8), (0.0, 2.2, 1.7)):
                    painter.setBrush(QColor("#C82222"))
                    painter.drawEllipse(QPointF(bx + ox, by + oy), r, r)
                    painter.setBrush(QColor(255, 255, 255, 170))
                    painter.drawEllipse(QPointF(bx + ox - 0.5, by + oy - 0.5), 0.55, 0.55)

                # Небольшая еловая шишка рядом с остролистом.
                if index % 2 == 1:
                    cx_c = bx + 9.5
                    cy_c = self._wire_y(cx_c, seam, width) + 3.2
                    painter.save()
                    painter.translate(cx_c, cy_c)
                    painter.rotate(16.0)
                    painter.setBrush(QColor("#784822"))
                    painter.drawEllipse(QPointF(0.0, 0.0), 2.3, 3.3)
                    painter.setPen(QPen(QColor("#A36938"), 0.7, Qt.SolidLine, Qt.RoundCap))
                    painter.drawLine(QPointF(-1.4, -1.0), QPointF(1.4, -1.0))
                    painter.drawLine(QPointF(-1.6, 0.6), QPointF(1.6, 0.6))
                    painter.restore()

            # Праздничные красные бантики в точках крепления дуг гирлянды.
            for ax in self._anchor_xs(seam, width):
                ay = self._wire_y(ax, seam, width)
                painter.setPen(Qt.NoPen)
                for side in (-1.0, 1.0):
                    loop = QPainterPath()
                    loop.moveTo(ax, ay)
                    loop.cubicTo(ax + side * 7.5, ay - 5.5, ax + side * 8.0, ay + 4.5, ax, ay + 1.2)
                    loop.closeSubpath()
                    painter.setBrush(QColor("#D92626"))
                    painter.drawPath(loop)
                    ribbon = QPainterPath()
                    ribbon.moveTo(ax, ay + 1.0)
                    ribbon.lineTo(ax + side * 4.8, ay + 7.5)
                    ribbon.lineTo(ax + side * 2.2, ay + 7.8)
                    ribbon.closeSubpath()
                    painter.setBrush(QColor("#B31B1B"))
                    painter.drawPath(ribbon)
                painter.setBrush(QColor("#F4CA4E"))
                painter.drawEllipse(QPointF(ax, ay + 0.5), 2.1, 2.1)

            # Каплевидные лампочки с нитью накаливания, латунным патроном и мягким свечением.
            count = max(4, int(width / self.BULB_STEP))
            spacing = width / float(count)
            for index in range(count):
                x = spacing * (index + 0.5)
                y = self._wire_y(x, seam, width) + 1.0
                brightness = 0.5 + 0.5 * math.sin(self._phase * 2.2 - index * 0.65)
                brightness = max(0.24, brightness)
                if self._egg_flash > 0.0:
                    # Найденная пасхалка: короткая яркая волна по лампочкам.
                    brightness = min(
                        1.0,
                        brightness + self._egg_flash * 0.85,
                    )
                sway = math.sin(self._phase * 1.4 + index * 0.85) * 2.6
                color = QColor(BULB_COLORS[index % len(BULB_COLORS)])

                painter.save()
                painter.translate(x, y + 1.0)
                painter.rotate(sway)

                # Многослойное свечение вокруг лампочки.
                halo_r = 16.0 if dark else 13.0
                glow = QColor(color)
                glow.setAlpha(int((52 if dark else 30) + (135 if dark else 100) * brightness))
                gradient = QRadialGradient(QPointF(0.0, 8.5), halo_r)
                gradient.setColorAt(0.0, glow)
                glow_edge = QColor(color)
                glow_edge.setAlpha(0)
                gradient.setColorAt(1.0, glow_edge)
                painter.setPen(Qt.NoPen)
                painter.setBrush(gradient)
                painter.drawEllipse(QPointF(0.0, 8.5), halo_r, halo_r)

                # Латунный рифлёный патрон.
                painter.setBrush(QColor("#4F5862"))
                painter.drawRoundedRect(QRectF(-2.3, -0.4, 4.6, 4.5), 1.4, 1.4)
                painter.setBrush(QColor("#C69E4B"))
                painter.drawRoundedRect(QRectF(-2.6, 2.5, 5.2, 1.5), 0.6, 0.6)

                # Каплевидная стеклянная колба с градиентом.
                bulb = QPainterPath()
                bulb.moveTo(-2.2, 4.0)
                bulb.cubicTo(-5.2, 7.0, -4.6, 13.4, 0.0, 14.3)
                bulb.cubicTo(4.6, 13.4, 5.2, 7.0, 2.2, 4.0)
                bulb.closeSubpath()

                lit = QColor(color)
                lit.setAlpha(int(160 + 95 * brightness))
                bgrad = QRadialGradient(QPointF(-1.0, 7.2), 7.5)
                bgrad.setColorAt(0.0, lit.lighter(130))
                bgrad.setColorAt(0.7, lit)
                bgrad.setColorAt(1.0, lit.darker(135))
                painter.setBrush(bgrad)
                painter.setPen(QPen(QColor(255, 255, 255, 125), 0.7))
                painter.drawPath(bulb)

                # Светящаяся нить накаливания и блик стекла.
                painter.setPen(QPen(QColor(255, 252, 224, int(115 + 140 * brightness)), 0.9, Qt.SolidLine, Qt.RoundCap))
                painter.setBrush(Qt.NoBrush)
                fil = QPainterPath()
                fil.moveTo(-1.1, 6.2)
                fil.quadTo(0.0, 10.6, 1.1, 6.2)
                painter.drawPath(fil)

                painter.setPen(Qt.NoPen)
                core = QColor(255, 252, 232, int(80 + 135 * brightness))
                painter.setBrush(core)
                painter.drawEllipse(QPointF(0.0, 8.8), 1.8, 2.4)
                painter.setBrush(QColor(255, 255, 255, int(105 + 125 * brightness)))
                painter.drawEllipse(QPointF(-1.4, 7.0), 0.95, 1.7)
                if brightness > 0.85:
                    painter.setPen(QPen(QColor(255, 255, 235, int(130 * brightness)), 0.8, Qt.SolidLine, Qt.RoundCap))
                    painter.drawLine(QPointF(-4.2, 8.8), QPointF(4.2, 8.8))
                    painter.drawLine(QPointF(0.0, 4.6), QPointF(0.0, 13.0))
                painter.restore()
        finally:
            painter.end()
