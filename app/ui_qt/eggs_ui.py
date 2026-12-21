"""Общие элементы пасхалок: счётчик щелчков и маленькие рисунки.

``ClickEgg`` считает щелчки по области виджета, не перехватывая мышь: фильтр
стоит на приложении, поэтому клики доходят до кнопок и полей как обычно.
Это важно для прозрачных слоёв (Дед Мороз в углу, гирлянда) и для горшка
растения, внутри которого лежат картинки и подписи.

``GrinchSack`` — мешок на экране результата, ``SnowmanJanitor`` — снеговик
с метлой в «Оформлении» админки, ``IriskaCat`` — полосатая кошка с жёлтыми
глазами, которая выходит из крошечного уха в углу окна «Мой прогресс».
Всё рисуется вектором и не зависит от набора иконок.

``EggToast`` — плашка «Пасхалка найдена», ``EggSparkle`` — короткий салют
над пасхалкой без собственной анимации.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QRegion,
)
from PySide6.QtWidgets import QApplication, QWidget

from app.ui_qt.new_year_art import draw_snowflake, draw_snowman, draw_sparkle_star
from app.ui_qt.theme import Theme


class ClickEgg(QObject):
    """Считает левые щелчки внутри ``target`` и сообщает о находке.

    Параметры:
    - ``clicks`` — сколько щелчков нужно;
    - ``hit`` — необязательная проверка точки в координатах ``target``.

    Фильтр снимается сам после находки и при удалении ``target`` или самого
    объекта, поэтому повторная сборка страницы не оставляет «вечных» счётчиков.
    """

    clicked = Signal()
    found = Signal()

    def __init__(
        self,
        target: QWidget,
        *,
        clicks: int = 1,
        hit=None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent if parent is not None else target)
        self._target = target
        self._needed = max(1, int(clicks))
        self._hit = hit
        self._count = 0
        self._installed = False
        self._last_key: tuple[int, int, int] | None = None
        self._last_at = 0.0
        self.start()

    # ------------------------------------------------------------- состояние
    @property
    def count(self) -> int:
        return self._count

    def start(self) -> None:
        app = QApplication.instance()
        if app is not None and not self._installed:
            app.installEventFilter(self)
            self._installed = True

    def stop(self) -> None:
        app = QApplication.instance()
        if app is not None and self._installed:
            app.removeEventFilter(self)
        self._installed = False
        self._target = None

    # ------------------------------------------------------------ фильтр
    def eventFilter(self, obj, event):  # noqa: N802
        if (
            not self._installed
            or event.type()
            not in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
            or getattr(event, "button", lambda: None)() != Qt.LeftButton
        ):
            return False
        target = self._target
        if target is None:
            return False
        try:
            if not target.isVisible():
                return False
            gpos = event.globalPosition().toPoint()
            local = target.mapFromGlobal(gpos)
            rect = target.rect()
        except RuntimeError:  # цель уже удалена
            self.stop()
            return False
        if not rect.contains(local):
            return False
        point = QPointF(local)
        if self._hit is not None:
            try:
                if not self._hit(point):
                    return False
            except Exception:  # noqa: BLE001 — проверка не важнее клика
                return False
        # Один физический щелчок приходит несколько раз по мере всплытия
        # события; считаем его только один раз.
        try:
            stamp = int(event.timestamp())
        except Exception:
            stamp = 0
        now = time.monotonic()
        key = (stamp, gpos.x(), gpos.y())
        if self._last_key is not None:
            same_spot = self._last_key[1:] == key[1:]
            same_stamp = (
                stamp > 0
                and self._last_key[0] > 0
                and self._last_key[0] == stamp
            )
            time_fallback = (
                (stamp == 0 or self._last_key[0] == 0)
                and now - self._last_at < 0.03
            )
            if same_spot and (same_stamp or time_fallback):
                return False
        self._last_key = key
        self._last_at = now
        self._count += 1
        self.clicked.emit()
        if self._count >= self._needed:
            self.stop()
            self.found.emit()
        return False


class EggToast(QWidget):
    """Плашка «Пасхалка найдена» поверх окна.

    Всплывающая подсказка нужна там, где обычный ``QToolTip`` легко
    пропустить: он исчезает при переключении окна или движении мыши.
    Плашка рисуется сама, прозрачна для мыши и гаснет через несколько
    секунд, не мешая тесту.
    """

    SHOW_MS = 4800
    HEIGHT = 64

    def __init__(self, parent: QWidget, *, top_offset: int = 16) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        #: Отступ от верхней кромки: в окне теста над плашкой ещё панель.
        self._top_offset = max(0, int(top_offset))
        self._title = ""
        self._subtitle = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, title: str, subtitle: str = "") -> None:
        self._title = str(title)
        self._subtitle = str(subtitle)
        self.reposition()
        self.show()
        self.raise_()
        self.update()
        self._timer.start(self.SHOW_MS)

    def reposition(self) -> None:
        """Ставит плашку по центру верхней кромки родителя."""
        parent = self.parentWidget()
        if parent is None:
            return
        width = min(560, max(280, parent.width() - 48))
        width = min(width, max(1, parent.width() - 24))
        self.setGeometry(
            max(12, (parent.width() - width) // 2),
            self._top_offset,
            width,
            self.HEIGHT,
        )

    def paintEvent(self, event):  # noqa: N802
        if not self._title:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, 12.0, 12.0)
            painter.setPen(QPen(QColor(Theme.BORDER), 1.0))
            painter.setBrush(QColor(Theme.BG_CARD))
            painter.drawPath(path)

            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(Theme.SUCCESS))
            painter.drawRoundedRect(
                QRectF(
                    rect.left(),
                    rect.top() + 10.0,
                    4.0,
                    rect.height() - 20.0,
                ),
                2.0,
                2.0,
            )

            title_font = QFont()
            title_font.setPixelSize(15)
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.setPen(QColor(Theme.TEXT_PRIMARY))
            painter.drawText(
                QRectF(
                    rect.left() + 16.0,
                    rect.top() + 7.0,
                    rect.width() - 28.0,
                    24.0,
                ),
                Qt.AlignLeft | Qt.AlignVCenter,
                self._title,
            )

            subtitle_font = QFont()
            subtitle_font.setPixelSize(12)
            painter.setFont(subtitle_font)
            painter.setPen(QColor(Theme.TEXT_MUTED))
            painter.drawText(
                QRectF(
                    rect.left() + 16.0,
                    rect.top() + 31.0,
                    rect.width() - 28.0,
                    24.0,
                ),
                Qt.AlignLeft | Qt.AlignVCenter,
                self._subtitle,
            )
        finally:
            painter.end()


def _smooth(value: float) -> float:
    """Плавная кривая 0…1: без рывков в начале и в конце."""
    value = max(0.0, min(1.0, value))
    return value * value * (3.0 - 2.0 * value)


def _draw_iriska_ear(
    painter: QPainter,
    cx: float,
    base_y: float,
    width: float,
    height: float,
    *,
    tilt: float = 0.0,
) -> None:
    """Ухо кошки, выглядывающее из-за нижнего края страницы."""
    dark = Theme.is_dark()
    # Ириска — полосатая кошка: серо-коричневая шёрстка и тёмные полосы.
    fur = QColor("#9C7F5F") if not dark else QColor("#A98C6A")
    fur_light = QColor("#B99B79") if not dark else QColor("#C3A581")
    fur_dark = QColor("#5B4431") if not dark else QColor("#6A5138")
    pink = QColor("#E38FA4")
    # Толщины линий считаем от размера уха: крошечное ухо в 10 px не должно
    # превращаться в сплошное пятно из-за штрихов в два пикселя.
    unit = max(0.05, width / 152.0)

    painter.save()
    painter.translate(cx, base_y)
    painter.rotate(tilt)

    outer = QPainterPath()
    outer.moveTo(-width * 0.52, 0.0)
    outer.cubicTo(
        -width * 0.54, -height * 0.30,
        -width * 0.38, -height * 0.66,
        -width * 0.16, -height * 0.90,
    )
    # Верхушка уха скруглённая: треугольник с острым углом смотрелся бы
    # как морковка, а не как кошачье ухо.
    outer.cubicTo(
        -width * 0.09, -height * 0.99,
        width * 0.01, -height * 0.99,
        width * 0.08, -height * 0.92,
    )
    outer.cubicTo(
        width * 0.26, -height * 0.70,
        width * 0.44, -height * 0.32,
        width * 0.50, 0.0,
    )
    outer.closeSubpath()

    gradient = QLinearGradient(0.0, -height, 0.0, 0.0)
    gradient.setColorAt(0.0, fur_light)
    gradient.setColorAt(0.55, fur)
    gradient.setColorAt(1.0, fur_dark)
    painter.setPen(QPen(fur_dark, max(0.6, 2.4 * unit)))
    painter.setBrush(gradient)
    painter.drawPath(outer)

    inner = QPainterPath()
    inner.moveTo(-width * 0.29, -height * 0.02)
    inner.cubicTo(
        -width * 0.26, -height * 0.38,
        -width * 0.17, -height * 0.64,
        -width * 0.08, -height * 0.74,
    )
    inner.cubicTo(
        width * 0.00, -height * 0.79,
        width * 0.09, -height * 0.70,
        width * 0.15, -height * 0.58,
    )
    inner.cubicTo(
        width * 0.23, -height * 0.38,
        width * 0.27, -height * 0.16,
        width * 0.28, -height * 0.02,
    )
    inner.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(pink.red(), pink.green(), pink.blue(), 205))
    painter.drawPath(inner)

    # Пушистые прядки из глубины уха: без них внутренность выглядит
    # гладким лепестком.
    painter.setPen(
        QPen(
            QColor(255, 244, 228, 210),
            max(0.5, 3.0 * unit),
            Qt.SolidLine,
            Qt.RoundCap,
        )
    )
    for kx, ky, lean in (
        (-0.21, -0.34, -0.03),
        (-0.11, -0.45, -0.01),
        (0.00, -0.50, 0.01),
        (0.11, -0.43, 0.03),
        (0.20, -0.31, 0.04),
    ):
        painter.drawLine(
            QPointF(width * kx, -height * 0.02),
            QPointF(width * (kx + lean), height * ky),
        )

    # Тень у левого края: ухо объёмное, а не плоское пятно.
    painter.setPen(
        QPen(
            QColor(fur_dark.red(), fur_dark.green(), fur_dark.blue(), 90),
            max(0.6, 3.2 * unit),
        )
    )
    rim = QPainterPath()
    rim.moveTo(-width * 0.46, -height * 0.06)
    rim.cubicTo(
        -width * 0.48, -height * 0.34,
        -width * 0.36, -height * 0.62,
        -width * 0.18, -height * 0.82,
    )
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(rim)

    # Пушистая шёрстка у самого края: ухо «растёт» из-за страницы.
    painter.setPen(QPen(fur, max(0.6, 2.2 * unit), Qt.SolidLine, Qt.RoundCap))
    for index in range(4):
        offset = (index - 1.5) * width * 0.16
        painter.drawLine(
            QPointF(offset, height * 0.01),
            QPointF(offset * 1.15, -height * 0.12),
        )
    painter.restore()


def _draw_iriska_cat(
    painter: QPainter,
    cx: float,
    feet_y: float,
    height: float,
    phase: float,
    *,
    happy: bool = False,
) -> None:
    """Полосатая кошка Ириска: большая, пушистая и очень довольная."""
    u = height / 10.0
    dark = Theme.is_dark()
    # Настоящая Ириска — коричневая полосатая кошка с жёлтыми глазами.
    fur = QColor("#9C7F5F") if not dark else QColor("#A98C6A")
    fur_light = QColor("#B99B79") if not dark else QColor("#C3A581")
    fur_dark = QColor("#5B4431") if not dark else QColor("#6A5138")
    cream = QColor("#F3E8D7") if not dark else QColor("#EADDC8")
    pink = QColor("#E38FA4")
    eye = QColor("#F2C14E") if not dark else QColor("#FFD25A")
    eye_edge = QColor("#B27B1C") if not dark else QColor("#C78C1E")
    ink = QColor("#2E2218")

    breathe = math.sin(phase * 1.1) * 0.06 * u
    blink = 1.0 if happy else max(0.08, abs(math.sin(phase * 0.62)))

    painter.save()
    painter.translate(cx, feet_y)
    painter.translate(0.0, breathe)

    # Тень под кошкой.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(24, 48, 86, 38))
    painter.drawEllipse(QPointF(0.0, 0.12 * u), 2.5 * u, 0.34 * u)

    # Хвост: пушистая дуга с белым кончиком.
    sway = math.sin(phase * 1.6) * 0.5 * u
    tail = QPainterPath()
    tail.moveTo(1.45 * u, -1.05 * u)
    tail.cubicTo(
        3.00 * u, -1.55 * u + sway,
        3.55 * u, -3.40 * u + sway,
        2.70 * u, -4.30 * u + sway,
    )
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(fur_dark, 0.92 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawPath(tail)
    painter.setPen(QPen(fur, 0.66 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawPath(tail)
    painter.setPen(QPen(cream, 0.26 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawPoint(QPointF(2.86 * u, -4.06 * u + sway))

    # Тёмные кольца на хвосте, как у полосатой кошки.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(fur_dark, 0.34 * u, Qt.SolidLine, Qt.RoundCap))
    for ring_x, ring_y, ring_angle in (
        (2.62, -2.35, 30.0),
        (3.05, -3.05, 55.0),
        (3.10, -3.65, 80.0),
    ):
        painter.save()
        painter.translate(ring_x * u, ring_y * u + sway)
        painter.rotate(ring_angle)
        painter.drawLine(QPointF(-0.32 * u, 0.0), QPointF(0.32 * u, 0.0))
        painter.restore()

    # Тело.
    body = QPainterPath()
    body.moveTo(-0.10 * u, -4.90 * u)
    body.cubicTo(-1.30 * u, -4.40 * u, -1.90 * u, -2.40 * u, -1.78 * u, -0.08 * u)
    body.cubicTo(-0.60 * u, 0.30 * u, 1.55 * u, 0.30 * u, 1.72 * u, -0.08 * u)
    body.cubicTo(1.86 * u, -2.30 * u, 1.20 * u, -4.40 * u, -0.10 * u, -4.90 * u)
    body.closeSubpath()
    body_grad = QLinearGradient(-1.8 * u, -4.8 * u, 1.8 * u, 0.0)
    body_grad.setColorAt(0.0, fur_light)
    body_grad.setColorAt(0.55, fur)
    body_grad.setColorAt(1.0, fur_dark)
    painter.setPen(QPen(fur_dark, 0.10 * u))
    painter.setBrush(body_grad)
    painter.drawPath(body)

    # Полоски на боках: у Ириски настоящий полосатый окрас. Полосы
    # повторяют округлость тела, а не висят ровными линиями.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(fur_dark, 0.17 * u, Qt.SolidLine, Qt.RoundCap))
    for points in (
        ((0.28, -4.25), (0.62, -4.05), (0.82, -3.80), (0.78, -3.55)),
        ((0.80, -3.50), (1.15, -3.30), (1.30, -3.05), (1.22, -2.80)),
        ((1.08, -2.70), (1.40, -2.50), (1.52, -2.25), (1.45, -2.02)),
        ((1.30, -1.80), (1.58, -1.62), (1.66, -1.38), (1.58, -1.16)),
        ((1.36, -0.95), (1.62, -0.78), (1.70, -0.55), (1.60, -0.38)),
        ((-0.35, -4.20), (-0.68, -4.00), (-0.88, -3.78), (-0.84, -3.55)),
        ((-0.88, -3.48), (-1.18, -3.28), (-1.34, -3.05), (-1.26, -2.80)),
        ((-1.16, -2.68), (-1.44, -2.48), (-1.56, -2.24), (-1.48, -2.00)),
        ((-1.34, -1.78), (-1.60, -1.60), (-1.68, -1.36), (-1.60, -1.14)),
        ((-1.40, -0.95), (-1.64, -0.78), (-1.72, -0.54), (-1.62, -0.36)),
    ):
        stripe = QPainterPath(QPointF(points[0][0] * u, points[0][1] * u))
        stripe.cubicTo(
            points[1][0] * u,
            points[1][1] * u,
            points[2][0] * u,
            points[2][1] * u,
            points[3][0] * u,
            points[3][1] * u,
        )
        painter.drawPath(stripe)

    # Светлая грудка и передние лапки.
    painter.setPen(Qt.NoPen)
    chest = QPainterPath()
    chest.moveTo(-0.05 * u, -4.50 * u)
    chest.cubicTo(-0.90 * u, -3.40 * u, -0.90 * u, -1.20 * u, -0.55 * u, -0.08 * u)
    chest.lineTo(0.62 * u, -0.08 * u)
    chest.cubicTo(0.84 * u, -1.50 * u, 0.60 * u, -3.60 * u, -0.05 * u, -4.50 * u)
    chest.closeSubpath()
    painter.setBrush(cream)
    painter.drawPath(chest)

    for paw_x in (-0.84 * u, 0.84 * u):
        painter.setBrush(cream)
        painter.setPen(QPen(fur_dark, 0.07 * u))
        painter.drawEllipse(QPointF(paw_x, -0.12 * u), 0.50 * u, 0.26 * u)
        painter.setPen(QPen(fur_dark, 0.05 * u))
        painter.drawLine(
            QPointF(paw_x - 0.18 * u, -0.20 * u),
            QPointF(paw_x - 0.18 * u, -0.06 * u),
        )
        painter.drawLine(
            QPointF(paw_x + 0.18 * u, -0.20 * u),
            QPointF(paw_x + 0.18 * u, -0.06 * u),
        )

    # Голова: чуть покачивается из стороны в сторону.
    head_y = -6.40 * u
    painter.save()
    painter.translate(0.0, head_y)
    painter.rotate(math.sin(phase * 0.7) * 2.0)

    for side in (-1.0, 1.0):
        ear = QPainterPath()
        ear.moveTo(side * 2.00 * u, -0.55 * u)
        ear.lineTo(side * 1.35 * u, -2.15 * u)
        ear.lineTo(side * 0.55 * u, -1.05 * u)
        ear.closeSubpath()
        painter.setPen(QPen(fur_dark, 0.08 * u))
        painter.setBrush(fur)
        painter.drawPath(ear)

        inner_ear = QPainterPath()
        inner_ear.moveTo(side * 1.72 * u, -0.75 * u)
        inner_ear.lineTo(side * 1.38 * u, -1.80 * u)
        inner_ear.lineTo(side * 0.92 * u, -1.10 * u)
        inner_ear.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(pink)
        painter.drawPath(inner_ear)

    head_grad = QRadialGradient(
        QPointF(-0.6 * u, -0.9 * u), 3.2 * u
    )
    head_grad.setColorAt(0.0, fur_light)
    head_grad.setColorAt(0.65, fur)
    head_grad.setColorAt(1.0, fur_dark)
    painter.setPen(QPen(fur_dark, 0.10 * u))
    painter.setBrush(head_grad)
    painter.drawEllipse(QPointF(0.0, 0.0), 2.20 * u, 2.05 * u)

    # Полоски на лбу и щеках.
    painter.setPen(QPen(fur_dark, 0.13 * u, Qt.SolidLine, Qt.RoundCap))
    for index in range(3):
        offset = (index - 1) * 0.42 * u
        painter.drawLine(
            QPointF(offset, -1.55 * u),
            QPointF(offset * 0.75, -0.95 * u),
        )
    for side in (-1.0, 1.0):
        painter.drawLine(
            QPointF(side * 1.62 * u, -0.62 * u),
            QPointF(side * 1.92 * u, -0.34 * u),
        )

    # Мордочка.
    painter.setPen(Qt.NoPen)
    painter.setBrush(cream)
    painter.drawEllipse(QPointF(-0.55 * u, 0.55 * u), 0.72 * u, 0.55 * u)
    painter.drawEllipse(QPointF(0.55 * u, 0.55 * u), 0.72 * u, 0.55 * u)

    # Глаза: жёлтые, с янтарным ободком и бликом; при моргании
    # превращаются в щёлочки.
    for side in (-1.0, 1.0):
        eye_cx = side * 0.85 * u
        eye_cy = -0.15 * u
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 235))
        painter.drawEllipse(QPointF(eye_cx, eye_cy), 0.52 * u, 0.58 * u * blink)
        painter.setBrush(eye_edge)
        painter.drawEllipse(QPointF(eye_cx, eye_cy), 0.44 * u, 0.50 * u * blink)
        painter.setBrush(eye)
        painter.drawEllipse(QPointF(eye_cx, eye_cy), 0.38 * u, 0.46 * u * blink)
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(eye_cx, eye_cy), 0.14 * u, 0.32 * u * blink)
        if blink > 0.6:
            painter.setBrush(QColor(255, 255, 255, 230))
            painter.drawEllipse(
                QPointF(eye_cx - 0.13 * u, eye_cy - 0.16 * u),
                0.10 * u,
                0.12 * u,
            )

    # Носик и улыбка.
    nose = QPainterPath()
    nose.moveTo(-0.22 * u, 0.42 * u)
    nose.lineTo(0.22 * u, 0.42 * u)
    nose.lineTo(0.0, 0.68 * u)
    nose.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(pink)
    painter.drawPath(nose)
    painter.setPen(QPen(ink, 0.08 * u, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawArc(
        QRectF(-0.42 * u, 0.55 * u, 0.42 * u, 0.36 * u), 200 * 16, 140 * 16
    )
    painter.drawArc(
        QRectF(0.0 * u, 0.55 * u, 0.42 * u, 0.36 * u), 200 * 16, 140 * 16
    )

    # Усы.
    painter.setPen(QPen(ink, 0.05 * u, Qt.SolidLine, Qt.RoundCap))
    for side in (-1.0, 1.0):
        for dy in (-0.18 * u, 0.0, 0.18 * u):
            painter.drawLine(
                QPointF(side * 0.80 * u, 0.55 * u + dy * 0.4),
                QPointF(side * 2.35 * u, 0.45 * u + dy),
            )

    if happy:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(242, 168, 184, 90))
        painter.drawEllipse(QPointF(-1.35 * u, 0.75 * u), 0.38 * u, 0.24 * u)
        painter.drawEllipse(QPointF(1.35 * u, 0.75 * u), 0.38 * u, 0.24 * u)

    painter.restore()
    painter.restore()


class IriskaCat(QWidget):
    """Пасхалка «Кошка Ириска»: крошечное ухо, из которого выходит кошка.

    Ухо живёт в окне «Мой прогресс»: как только класс и ФИО выбраны, в
    правом нижнем углу появляется совсем маленькое ухо — 10×10 пикселей.
    Щелчок по нему — и из угла неторопливо выбирается большая кошка,
    улыбается и через несколько секунд уходит. Виджет создаётся только
    тогда, когда пасхалка ещё не найдена, поэтому второй раз она не
    появляется.
    """

    found = Signal()

    FRAME_MS = 33

    WIDTH = 340
    HEIGHT = 400
    EAR_W = 152
    EAR_H = 134
    EAR_MARGIN = 14

    PEEK_TIME = 2.2
    GROW_TIME = 2.4
    HOLD_TIME = 5.0
    FADE_TIME = 1.3

    def __init__(self, parent: QWidget, *, tiny: bool = False) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self._tiny = bool(tiny)
        if self._tiny:
            # «Реально маленькое» ухо: 10×10 пикселей в углу окна.
            self._ear_w = 10.0
            self._ear_h = 10.0
            self._ear_margin_x = 6.0
            self._ear_margin_y = 6.0
            self._peek_time = 0.35
        else:
            self._ear_w = float(self.EAR_W)
            self._ear_h = float(self.EAR_H)
            self._ear_margin_x = float(self.EAR_MARGIN)
            self._ear_margin_y = 0.0
            self._peek_time = self.PEEK_TIME
        self._mode = "peek"
        self._t = 0.0
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self.hide()

    # ---------------------------------------------------------------- запуск
    def start(self) -> None:
        """Начинает медленное появление уха."""
        self._mode = "peek"
        self._t = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self._apply_mask()
        self.show()
        self.raise_()
        self.update()
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def is_peeking(self) -> bool:
        return self._mode in ("peek", "ear")

    def _ear_rect(self) -> QRectF:
        return QRectF(
            self.width() - self._ear_w - self._ear_margin_x,
            self.height() - self._ear_h - self._ear_margin_y,
            self._ear_w,
            self._ear_h,
        )

    def _apply_mask(self) -> None:
        """Пока видно только ухо, остальная площадь пропускает мышь."""
        pad = max(6.0, self._ear_w * 0.06)
        rect = self._ear_rect().adjusted(-pad, -pad, pad, pad)
        self.setMask(QRegion(rect.toAlignedRect()))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.is_peeking():
            self._apply_mask()

    # -------------------------------------------------------------- действия
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton and self.is_peeking():
            self._begin_grow()
            return
        super().mousePressEvent(event)

    def _begin_grow(self) -> None:
        if self._mode not in ("peek", "ear"):
            return
        self._mode = "grow"
        self._t = 0.0
        self.clearMask()
        # Дальше кошка только украшение: щелчки проходят сквозь неё.
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setCursor(Qt.ArrowCursor)
        self.update()
        self.found.emit()

    def _advance(self) -> None:
        self._t += self.FRAME_MS / 1000.0
        self._phase += self.FRAME_MS / 1000.0
        if self._mode == "peek" and self._t >= self._peek_time:
            self._mode = "ear"
            self._t = 0.0
        elif self._mode == "grow" and self._t >= self.GROW_TIME:
            self._mode = "hold"
            self._t = 0.0
        elif self._mode == "hold" and self._t >= self.HOLD_TIME:
            self._mode = "fade"
            self._t = 0.0
        elif self._mode == "fade" and self._t >= self.FADE_TIME:
            self._mode = "done"
            self._timer.stop()
            self.hide()
            return
        self.update()

    # ------------------------------------------------------------- отрисовка
    def paintEvent(self, event):  # noqa: N802
        if self.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            if self._mode in ("peek", "ear"):
                self._paint_ear(painter)
            elif self._mode in ("grow", "hold", "fade"):
                self._paint_cat(painter)
        finally:
            painter.end()

    def _paint_ear(self, painter: QPainter) -> None:
        ear = self._ear_rect()
        if self._mode == "peek":
            progress = _smooth(self._t / self._peek_time)
            rise = (1.0 - progress) * (self._ear_h + 8.0)
            opacity = progress
            tilt = 0.0
        else:
            rise = 0.0
            opacity = 1.0
            tilt = -4.0 + math.sin(self._t * 1.1) * 3.0
        painter.setOpacity(opacity)
        _draw_iriska_ear(
            painter,
            ear.center().x(),
            ear.bottom() + rise,
            ear.width(),
            ear.height(),
            tilt=tilt,
        )

    def _paint_cat(self, painter: QPainter) -> None:
        if self._mode == "grow":
            progress = _smooth(self._t / self.GROW_TIME)
            scale = 0.45 + 0.55 * progress
            drop = (1.0 - progress) * self.height() * 0.85
            opacity = min(1.0, progress * 1.7)
            happy = progress > 0.55
        elif self._mode == "fade":
            progress = _smooth(self._t / self.FADE_TIME)
            scale = 1.0
            drop = 0.0
            opacity = 1.0 - progress
            happy = True
        else:
            scale = 1.0
            drop = 0.0
            opacity = 1.0
            happy = True

        # Кошка растёт от нижнего края: в маленьком окне она чуть меньше,
        # но всё равно заметно крупнее уха.
        cat_height = min(self.HEIGHT * 0.82, max(180.0, self.height() * 0.92))
        feet_x = self.width() - cat_height * 0.36
        feet_y = self.height() - 4.0 + drop
        painter.setOpacity(opacity)
        painter.save()
        painter.translate(feet_x, feet_y)
        painter.scale(scale, scale)
        painter.translate(-feet_x, -feet_y)
        _draw_iriska_cat(
            painter,
            feet_x,
            feet_y,
            cat_height,
            self._phase,
            happy=happy,
        )
        painter.restore()


class EggSparkle(QWidget):
    """Короткий салют из искр над пасхалкой без собственной анимации.

    Горшок растения стоит в карточке кабинета и сам не двигается, поэтому
    при находке над ним вспыхивают искры. Салют рисуется поверх родителя,
    прозрачен для мыши и через секунду гаснет.
    """

    FRAME_MS = 70
    DURATION = 1.3

    def __init__(self, parent: QWidget, *, color: str = "#F2B705") -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._color = QColor(color)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self.hide()

    def start(self) -> None:
        self._phase = 0.0
        self.show()
        self.raise_()
        self.update()
        if not self._timer.isActive():
            self._timer.start()

    def is_playing(self) -> bool:
        return self._timer.isActive()

    def _advance(self) -> None:
        self._phase += self.FRAME_MS / 1000.0
        if self._phase >= self.DURATION:
            self._timer.stop()
            self.hide()
            return
        self.update()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):  # noqa: N802
        width = self.width()
        height = self.height()
        if width <= 0 or height <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            progress = min(1.0, self._phase / self.DURATION)
            center = QPointF(width * 0.5, height * 0.72)
            halo_r = width * 0.36
            halo = QRadialGradient(center, halo_r)
            halo.setColorAt(
                0.0,
                QColor(
                    self._color.red(),
                    self._color.green(),
                    self._color.blue(),
                    int(70 * (1.0 - progress)),
                ),
            )
            halo.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(center, halo_r, halo_r)
            for index in range(14):
                delay = (index % 4) * 0.07
                local = (progress - delay) / max(0.001, 1.0 - delay)
                if local <= 0.0 or local >= 1.0:
                    continue
                spread = 0.08 + 0.14 * (index % 3)
                x = width * 0.5 + width * spread * math.sin(
                    index * 1.9 + local * 2.2
                )
                x += (index - 6.5) * width * 0.022
                y = height * (0.94 - 0.82 * local)
                color = QColor(self._color)
                if index % 3 == 1:
                    color = QColor("#8FDCA0")
                color.setAlpha(int(240 * (1.0 - local)))
                size = 3.0 + 4.0 * (1.0 - local)
                draw_sparkle_star(
                    painter,
                    QPointF(x, y),
                    size,
                    size * 0.42,
                    color,
                    glow=False,
                )
        finally:
            painter.end()


class GrinchSack(QWidget):
    """Мешок Гринча на экране результата: один щелчок — достижение."""

    clicked = Signal()

    FRAME_MS = 110
    WIDTH = 62
    HEIGHT = 78

    def __init__(self, parent: QWidget | None = None, *, enabled: bool = True):
        super().__init__(parent)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self._enabled = bool(enabled)
        self._found = False
        self._phase = 0.0
        self._hop = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self.setToolTip("Старый мешок. Интересно, что внутри?")
        if self._enabled:
            self.show()
        else:
            self.hide()

    # ------------------------------------------------------------- состояние
    def found(self) -> bool:
        return self._found

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.setVisible(self._enabled)
        if self._enabled and self.isVisible():
            self._timer.start()

    def set_found(self, found: bool = True) -> None:
        self._found = bool(found)
        if self._found:
            self._hop = 0.6
        self.update()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._enabled and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        self._phase += self.FRAME_MS / 1000.0
        if self._hop > 0.0:
            self._hop = max(0.0, self._hop - self.FRAME_MS / 1000.0)
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._hop = 0.5
            self.update()
            self.clicked.emit()
        super().mousePressEvent(event)

    # ------------------------------------------------------------- отрисовка
    def paintEvent(self, event):  # noqa: N802
        if not self._enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            painter.scale(self.width() / 62.0, self.height() / 78.0)
            if self._hop > 0.0:
                k = 1.0 - self._hop / 0.5
                painter.translate(0.0, -math.sin(math.pi * k) * 7.0)
            self._paint_sack(painter)
        finally:
            painter.end()

    def _paint_sack(self, painter: QPainter) -> None:
        dark = Theme.is_dark()
        sway = math.sin(self._phase * 1.6) * 1.6

        # Тень на полу.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(24, 48, 86, 45))
        painter.drawEllipse(QPointF(31.0, 75.0), 20.0, 3.4)

        # Верёвка, которой мешок подвешен за спиной.
        painter.setPen(QPen(QColor("#B9A26B"), 2.0, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(45.0, 8.0), QPointF(50.0, 2.0 + sway))

        # Само полотно мешка: пузатое, с перетянутой горловиной.
        sack = QPainterPath()
        sack.moveTo(20.0, 22.0)
        sack.cubicTo(6.0, 34.0 + sway, 7.0, 66.0, 25.0, 71.0)
        sack.cubicTo(38.0, 75.0, 50.0, 72.0, 55.0, 63.0)
        sack.cubicTo(62.0, 50.0 + sway, 58.0, 31.0, 44.0, 22.0)
        sack.closeSubpath()
        body = QLinearGradient(10.0, 0.0, 56.0, 0.0)
        body.setColorAt(0.0, QColor("#8B663C") if dark else QColor("#C29B67"))
        body.setColorAt(0.45, QColor("#B08A56"))
        body.setColorAt(1.0, QColor("#7A572F"))
        painter.setPen(QPen(QColor("#5E4122"), 1.0))
        painter.setBrush(body)
        painter.drawPath(sack)

        # Заплатки и стежки грубой мешковины.
        painter.setPen(QPen(QColor(92, 66, 36, 130), 0.8))
        for y0, y1 in ((36.0, 40.0), (47.0, 49.5), (58.0, 62.0)):
            painter.drawLine(QPointF(16.0, y0), QPointF(52.0, y1))
        painter.setPen(QPen(QColor(238, 220, 178, 145), 0.7, Qt.DashLine))
        painter.drawLine(QPointF(14.0, 43.5), QPointF(51.0, 46.0))

        # Горловина и верёвка с узлом.
        painter.setPen(QPen(QColor("#5E4122"), 1.0))
        painter.setBrush(QColor("#A97F4B"))
        painter.drawRoundedRect(QRectF(19.0, 18.0, 26.0, 7.0), 3.0, 3.0)
        painter.setPen(QPen(QColor("#D9C27A"), 2.1, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(18.0, 22.0), QPointF(46.0, 24.0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#E8D288"))
        painter.drawEllipse(QPointF(47.0, 24.0), 2.4, 2.2)

        # Бирка «ГРИНЧ».
        painter.save()
        painter.translate(48.0, 34.0 + sway)
        painter.rotate(16.0)
        painter.setPen(QPen(QColor(255, 255, 255, 185), 0.8))
        painter.setBrush(QColor("#3C8B4E") if not dark else QColor("#2F7040"))
        painter.drawRoundedRect(QRectF(-7.0, -4.5, 14.0, 9.0), 1.6, 1.6)
        painter.setPen(QPen(QColor("#F4F6F2"), 1.0))
        font = QFont("Segoe UI", 4, QFont.Bold)
        painter.setFont(font)
        painter.drawText(QRectF(-7.0, -4.5, 14.0, 9.0), Qt.AlignCenter, "ГРИНЧ")
        painter.restore()

        # Если мешок уже открыт — из него вылетают искры.
        if self._found:
            for index in range(5):
                angle = self._phase * 2.4 + index * 1.3
                sx = 32.0 + math.cos(angle) * (10.0 + index * 2.0)
                sy = 18.0 - index * 3.0 + math.sin(angle) * 2.0
                col = QColor("#F4CA4E")
                col.setAlpha(235)
                draw_snowflake(painter, QPointF(sx, sy), 2.2, col, angle=angle, line_width=0.7)


class SnowmanJanitor(QWidget):
    """Снеговик с метлой для вкладки «Новогоднее» в «Оформлении»."""

    FRAME_MS = 90
    WIDTH = 150
    HEIGHT = 172

    def __init__(self, parent: QWidget | None = None, *, enabled: bool = True):
        super().__init__(parent)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._enabled = bool(enabled)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._advance)
        self.setToolTip(
            "Снеговик-дворник подметает оформление. На главной странице "
            "вместо него гуляет Дед Мороз."
        )
        self.setVisible(self._enabled)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.setVisible(self._enabled)
        if self._enabled and self.isVisible():
            self._timer.start()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._enabled and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        self._phase += self.FRAME_MS / 1000.0
        self.update()

    def paintEvent(self, event):  # noqa: N802
        if not self._enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        try:
            painter.scale(self.width() / 150.0, self.height() / 172.0)
            self._paint_scene(painter)
        finally:
            painter.end()

    def _paint_scene(self, painter: QPainter) -> None:
        dark = Theme.is_dark()
        swing = math.sin(self._phase * 1.8)
        # Снежный наст под ногами.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(150, 190, 235, 90))
        painter.drawEllipse(QPointF(70.0, 166.0), 62.0, 7.0)

        draw_snowman(
            painter,
            86.0,
            164.0,
            126.0,
            mood="cheer",
            phase=self._phase,
            scarf_color=QColor(Theme.PRIMARY),
        )

        # Метла: черенок и пушистая метёлка, которая подметает снег.
        painter.save()
        painter.translate(40.0, 158.0)
        painter.rotate(18.0 + 7.0 * swing)
        painter.setPen(QPen(QColor("#8A5A2B"), 4.0, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(0.0, 0.0), QPointF(4.0, -74.0))
        painter.setPen(QPen(QColor("#B9814A"), 1.4, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(-0.6, -4.0), QPointF(3.4, -70.0))
        bristles = QPainterPath()
        bristles.moveTo(-2.0, 0.0)
        bristles.lineTo(-20.0, 18.0)
        bristles.lineTo(-2.0, 24.0)
        bristles.lineTo(10.0, 12.0)
        bristles.closeSubpath()
        painter.setPen(QPen(QColor("#8A6A34"), 0.8))
        painter.setBrush(QColor("#D9B45E"))
        painter.drawPath(bristles)
        painter.setPen(QPen(QColor("#F0D68C"), 0.8))
        for index in range(4):
            painter.drawLine(
                QPointF(-1.0 + index * 1.6, 6.0 + index * 3.0),
                QPointF(-17.0 + index * 2.4, 15.0 + index * 2.0),
            )
        painter.restore()

        # Снежинки, которые дворник подметает.
        for index, (fx, fy, fr) in enumerate(
            ((28.0, 150.0, 2.1), (18.0, 138.0, 1.6), (42.0, 168.0, 1.9), (120.0, 150.0, 1.7))
        ):
            alpha = 70 + int(110 * abs(math.sin(self._phase * 1.4 + index)))
            col = QColor(255, 255, 255) if dark else QColor(120, 168, 220)
            col.setAlpha(alpha)
            draw_snowflake(
                painter,
                QPointF(fx + math.sin(self._phase + index) * 6.0, fy),
                fr * 1.7,
                col,
                angle=self._phase * 0.6 + index,
                line_width=0.8,
            )

        painter.setPen(QPen(QColor(Theme.TEXT_TERTIARY), 1.0))
        painter.setFont(QFont("Segoe UI", 7))
        painter.drawText(
            QRectF(0.0, 150.0, 150.0, 16.0),
            Qt.AlignCenter,
            "дворник оформил и подметает",
        )


__all__ = ["ClickEgg", "GrinchSack", "SnowmanJanitor"]
