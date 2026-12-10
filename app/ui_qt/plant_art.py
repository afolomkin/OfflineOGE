"""Векторные растения сада: четыре вида по семь стадий роста.

Рисуются QPainter — в том же стиле, что новогодние фигуры и ёлка
достижений: мягкие градиенты, округлые силуэты, блики и тени, палитра
подстраивается под светлую и вечернюю тему. Горшок и почва общие для
всех видов, поэтому сад выглядит единым.

Стадии те же, что в модели прогресса: ``0`` — семечко, ``1..7`` — рост.
Названия стадий берутся из ``app.ui_qt.plant_images``, чтобы подписи в
кабинете и подсказки не разъехались с картинками.

Готовые картинки кэшируются: сад пересобирается при каждом обновлении
профиля, но перерисовывать векторы заново не нужно — QLabel показывает
готовый QPixmap, поэтому прокрутка кабинета остаётся гладкой.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from app.ui_qt import plant_images
from app.ui_qt.new_year_art import draw_sparkle_star
from app.ui_qt.theme import Theme

#: Логическая система координат картинки; пропорции совпадают с QLabel
#: в кабинете (78×136) и в карточке учителя (62×108).
DESIGN_WIDTH = 100.0
DESIGN_HEIGHT = 175.0

#: Во сколько раз рисуем крупнее показа: сглаженный вектор при уменьшении
#: читается лучше, чем рисунок «пиксель в пиксель».
_RENDER_SCALE = 2.0

#: Горшок и почва: общие размеры для всех видов.
POT_TOP = 132.5
POT_BOTTOM = 166.6
SOIL_Y = 133.0
GROUND_Y = 167.0

#: Цвет серого силуэта будущих растений.
_SILHOUETTE_GREY = QColor(146, 153, 166)
_SILHOUETTE_ALPHA = 140

#: Кэш готовых картинок: (вид, стадия, тёмная тема, силуэт) -> QPixmap.
#: Ограничен, чтобы долгая работа не копила десятки мегабайт.
_CACHE: dict[tuple[int, int, bool, bool], QPixmap] = {}
_CACHE_LIMIT = 64


# ------------------------------------------------------------------ палитра
def _tint(value: str, lift: int) -> QColor:
    color = QColor(value)
    return color.lighter(lift) if lift else color


def _plant_colors(key: str, dark: bool) -> dict[str, QColor]:
    """Палитра вида: светлая тема чуть сочнее, вечерняя — мягче."""
    if key == "cactus":
        leaf, leaf_light, leaf_dark = "#5AAE6A", "#8ED79B", "#317A44"
        bloom, bloom_light, bloom_dark = "#F27BA6", "#FFB3CC", "#BE4F79"
        center, center_dark = "#FFD966", "#E0A82E"
        fruit, fruit_light = "#E1524C", "#FF8C82"
        trunk, trunk_dark = "#8A5A32", "#5E3A1F"
        lift = 104
    elif key == "fern":
        leaf, leaf_light, leaf_dark = "#3E9B5C", "#6FC983", "#26643C"
        bloom, bloom_light, bloom_dark = "#3E9B5C", "#6FC983", "#26643C"
        center, center_dark = "#B67C42", "#8A5A2C"
        fruit, fruit_light = "#B67C42", "#D3A064"
        trunk, trunk_dark = "#6E5F33", "#463B1F"
        lift = 110
    elif key == "apple":
        leaf, leaf_light, leaf_dark = "#3E8E4A", "#74C078", "#24602F"
        bloom, bloom_light, bloom_dark = "#F7B3CB", "#FFDCE7", "#D98BA9"
        center, center_dark = "#F5C443", "#C9902A"
        fruit, fruit_light = "#D93B3B", "#FF7A70"
        trunk, trunk_dark = "#8A5A32", "#5E3A1F"
        lift = 108
    else:  # daisy
        leaf, leaf_light, leaf_dark = "#3FA34D", "#73CC7F", "#2A7836"
        bloom, bloom_light, bloom_dark = "#FFFFFF", "#FFFFFF", "#D5E2F3"
        center, center_dark = "#F5C443", "#C9902A"
        fruit, fruit_light = "#C9A15C", "#E4C48A"
        trunk, trunk_dark = "#8A5A32", "#5E3A1F"
        lift = 110

    adjust = lift if dark else 0
    return {
        "leaf": _tint(leaf, adjust),
        "leaf_light": _tint(leaf_light, max(0, adjust - 2)),
        "leaf_dark": _tint(leaf_dark, adjust),
        "stem": _tint(leaf_dark, adjust),
        "bloom": _tint(bloom, max(0, adjust - 6)),
        "bloom_light": _tint(bloom_light, max(0, adjust - 6)),
        "bloom_dark": _tint(bloom_dark, adjust),
        "center": _tint(center, max(0, adjust - 4)),
        "center_dark": _tint(center_dark, adjust),
        "fruit": _tint(fruit, max(0, adjust - 4)),
        "fruit_light": _tint(fruit_light, max(0, adjust - 6)),
        "trunk": _tint(trunk, adjust),
        "trunk_dark": _tint(trunk_dark, adjust),
    }


def _pot_colors(dark: bool) -> dict[str, QColor]:
    if dark:
        return {
            "pot": QColor("#B7733F"),
            "pot_light": QColor("#D08A55"),
            "pot_dark": QColor("#8A4E24"),
            "rim": QColor("#CE8A57"),
            "soil": QColor("#3F2A19"),
            "soil_light": QColor("#5A3D26"),
            "shadow": QColor(0, 0, 0, 74),
            "speck": QColor("#7A5636"),
        }
    return {
        "pot": QColor("#C98052"),
        "pot_light": QColor("#E0A173"),
        "pot_dark": QColor("#A35E2C"),
        "rim": QColor("#DE9A68"),
        "soil": QColor("#5A3C28"),
        "soil_light": QColor("#744F35"),
        "shadow": QColor(22, 40, 68, 46),
        "speck": QColor("#8A6440"),
    }


# ------------------------------------------------------------------ примитивы
def _leaf(
    painter: QPainter,
    x: float,
    y: float,
    length: float,
    angle_deg: float,
    width: float,
    pal: dict[str, QColor],
    *,
    vein: bool = True,
) -> None:
    """Лист-линза: основание в ``(x, y)``, растёт под углом ``angle_deg``."""
    rad = math.radians(angle_deg)
    base = QPointF(x, y)
    tip = QPointF(x + math.cos(rad) * length, y + math.sin(rad) * length)
    mid = QPointF(
        x + math.cos(rad) * length * 0.48,
        y + math.sin(rad) * length * 0.48,
    )
    nx, ny = -math.sin(rad), math.cos(rad)
    path = QPainterPath(base)
    path.quadTo(QPointF(mid.x() + nx * width, mid.y() + ny * width), tip)
    path.quadTo(
        QPointF(mid.x() - nx * width * 0.85, mid.y() - ny * width * 0.85),
        base,
    )
    grad = QLinearGradient(base, tip)
    grad.setColorAt(0.0, pal["leaf_light"])
    grad.setColorAt(1.0, pal["leaf"])
    painter.setPen(QPen(pal["leaf_dark"], 0.6))
    painter.setBrush(grad)
    painter.drawPath(path)
    if vein and length > 9.0:
        painter.setPen(QPen(pal["leaf_dark"], 0.55))
        painter.drawLine(base, tip)


def _stalk(
    painter: QPainter,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    pal: dict[str, QColor],
    *,
    width: float = 1.6,
    bow: float = 3.0,
) -> None:
    """Тонкий стебель с лёгким изгибом."""
    path = QPainterPath(QPointF(x0, y0))
    path.quadTo(
        QPointF((x0 + x1) * 0.5 + bow, (y0 + y1) * 0.5),
        QPointF(x1, y1),
    )
    painter.setPen(QPen(pal["stem"], width, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)


def _bud(
    painter: QPainter,
    cx: float,
    cy: float,
    radius: float,
    pal: dict[str, QColor],
) -> None:
    """Закрытый бутон: зелёная чашечка и розовая головка."""
    path = QPainterPath(QPointF(cx, cy + radius * 1.05))
    path.cubicTo(
        QPointF(cx - radius * 1.05, cy + radius * 0.30),
        QPointF(cx - radius * 0.72, cy - radius * 1.05),
        QPointF(cx, cy - radius * 1.20),
    )
    path.cubicTo(
        QPointF(cx + radius * 0.72, cy - radius * 1.05),
        QPointF(cx + radius * 1.05, cy + radius * 0.30),
        QPointF(cx, cy + radius * 1.05),
    )
    painter.setPen(QPen(pal["bloom_dark"], 0.55))
    painter.setBrush(pal["bloom"])
    painter.drawPath(path)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["leaf"])
    painter.drawEllipse(
        QPointF(cx, cy + radius * 0.92), radius * 0.55, radius * 0.30
    )


def _flower(
    painter: QPainter,
    cx: float,
    cy: float,
    radius: float,
    pal: dict[str, QColor],
    *,
    petals: int = 10,
) -> None:
    """Цветок с лепестками-эллипсами и золотой серединкой."""
    painter.save()
    painter.translate(cx, cy)
    painter.setPen(QPen(pal["bloom_dark"], 0.5))
    painter.setBrush(pal["bloom_light"])
    for index in range(petals):
        painter.save()
        painter.rotate(360.0 * index / petals)
        painter.drawEllipse(
            QPointF(0.0, -radius * 0.60), radius * 0.30, radius * 0.52
        )
        painter.restore()
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["center"])
    painter.drawEllipse(QPointF(0.0, 0.0), radius * 0.38, radius * 0.38)
    painter.setBrush(pal["center_dark"])
    painter.drawEllipse(QPointF(0.0, 0.0), radius * 0.20, radius * 0.20)
    painter.restore()


def _fruit(
    painter: QPainter,
    cx: float,
    cy: float,
    radius: float,
    pal: dict[str, QColor],
    *,
    stem: bool = True,
) -> None:
    """Круглый плод с бликом и короткой веточкой."""
    if stem:
        painter.setPen(QPen(pal["trunk_dark"], 0.65))
        painter.drawLine(
            QPointF(cx, cy - radius * 0.85),
            QPointF(cx + radius * 0.22, cy - radius * 1.45),
        )
    painter.setPen(QPen(pal["trunk_dark"], 0.5))
    painter.setBrush(pal["fruit"])
    painter.drawEllipse(QPointF(cx, cy), radius, radius * 0.96)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fruit_light"])
    painter.drawEllipse(
        QPointF(cx - radius * 0.32, cy - radius * 0.34),
        radius * 0.30,
        radius * 0.26,
    )


# --------------------------------------------------------------- горшок, почва
def _paint_pot(painter: QPainter, colors: dict[str, QColor]) -> None:
    painter.setPen(Qt.NoPen)
    painter.setBrush(colors["shadow"])
    painter.drawEllipse(QPointF(50.0, GROUND_Y), 26.0, 4.6)

    body = QPainterPath()
    body.moveTo(29.2, 135.0)
    body.cubicTo(29.8, 146.0, 31.4, 157.0, 33.0, 163.8)
    body.quadTo(33.8, 166.6, 37.6, 166.6)
    body.lineTo(62.4, 166.6)
    body.quadTo(66.2, 166.6, 67.0, 163.8)
    body.cubicTo(68.6, 157.0, 70.2, 146.0, 70.8, 135.0)
    body.closeSubpath()
    grad = QLinearGradient(29.0, 0.0, 71.0, 0.0)
    grad.setColorAt(0.0, colors["pot_dark"])
    grad.setColorAt(0.30, colors["pot"])
    grad.setColorAt(0.62, colors["pot_light"])
    grad.setColorAt(1.0, colors["pot_dark"])
    painter.setBrush(grad)
    painter.drawPath(body)

    # Мягкий блик на боку.
    painter.setBrush(QColor(255, 240, 220, 34))
    painter.drawEllipse(QPointF(35.4, 150.0), 3.4, 9.5)

    # Горловина-ободок и почва внутри.
    painter.setPen(QPen(colors["rim"], 3.4))
    painter.setBrush(colors["rim"])
    painter.drawEllipse(QPointF(50.0, POT_TOP), 21.6, 5.4)
    painter.setPen(Qt.NoPen)
    painter.setBrush(colors["soil"])
    painter.drawEllipse(QPointF(50.0, POT_TOP), 18.8, 3.7)


def _paint_soil(painter: QPainter, colors: dict[str, QColor]) -> None:
    painter.setBrush(colors["soil_light"])
    painter.drawEllipse(QPointF(50.0, POT_TOP - 0.5), 16.8, 2.4)
    painter.setBrush(colors["speck"])
    for x, y, radius in (
        (39.0, 133.0, 0.9),
        (46.0, 134.2, 0.7),
        (57.5, 132.6, 0.8),
        (61.0, 133.8, 0.6),
        (52.0, 134.6, 0.55),
    ):
        painter.drawEllipse(QPointF(x, y), radius, radius * 0.7)


def _paint_seed(painter: QPainter, pal: dict[str, QColor]) -> None:
    painter.save()
    painter.translate(50.0, 130.6)
    painter.rotate(-18.0)
    painter.setPen(QPen(pal["trunk_dark"], 0.6))
    painter.setBrush(pal["trunk"])
    painter.drawEllipse(QPointF(0.0, 0.0), 5.4, 3.6)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fruit_light"])
    painter.drawEllipse(QPointF(-1.4, -1.1), 1.9, 0.9)
    painter.restore()


# -------------------------------------------------------------------- ромашка
_DAISY_TOPS = (0.0, 121.0, 107.0, 95.0, 81.0, 69.0, 61.0, 53.0)


def _daisy(
    painter: QPainter,
    stage: int,
    pal: dict[str, QColor],
    silhouette: bool,
) -> None:
    top = _DAISY_TOPS[stage]
    stem = QPainterPath(QPointF(50.0, 134.0))
    stem.quadTo(QPointF(47.6, (134.0 + top) * 0.5), QPointF(50.5, top))
    painter.setPen(QPen(pal["stem"], 2.6, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(stem)

    if stage >= 1:
        _leaf(painter, 49.2, 124.0, 9.0, -150.0, 3.0, pal)
        _leaf(painter, 50.8, 124.0, 9.0, -30.0, 3.0, pal)
    if stage >= 2:
        _leaf(painter, 49.0, 115.0, 12.0, -157.0, 3.8, pal)
        _leaf(painter, 51.0, 113.0, 12.0, -23.0, 3.8, pal)
    if stage >= 3:
        _leaf(painter, 48.5, 105.0, 14.0, -162.0, 4.2, pal)
        _leaf(painter, 51.5, 101.0, 14.0, -18.0, 4.2, pal)
    if stage >= 4:
        _leaf(painter, 48.2, 93.0, 13.0, -152.0, 3.9, pal)
        _leaf(painter, 51.8, 89.0, 13.0, -28.0, 3.9, pal)

    if stage == 4:
        _stalk(painter, 50.0, 94.0, 33.0, 79.0, pal)
        _stalk(painter, 50.0, 88.0, 68.0, 76.0, pal)
        _bud(painter, 33.0, 78.0, 4.6, pal)
        _bud(painter, 68.0, 75.0, 4.2, pal)
        _bud(painter, 50.5, 78.0, 5.4, pal)

    if stage >= 5:
        _stalk(painter, 50.0, 94.0, 33.0, 79.0, pal)
        _stalk(painter, 50.0, 88.0, 68.0, 76.0, pal)
        _flower(painter, 33.0, 77.0, 9.0, pal)
        _flower(painter, 68.0, 74.0, 8.6, pal)
        _flower(painter, 50.5, 70.0, 11.0, pal)

    if stage >= 6:
        _stalk(painter, 50.0, 100.0, 38.0, 95.0, pal, width=1.3)
        _stalk(painter, 50.0, 96.0, 63.0, 90.0, pal, width=1.3)
        # Созревшие семенные корзинки ромашки.
        for cx, cy, radius in ((38.0, 94.0, 4.0), (63.0, 89.0, 3.6)):
            painter.setPen(QPen(pal["center_dark"], 0.5))
            painter.setBrush(pal["fruit"])
            painter.drawEllipse(QPointF(cx, cy), radius, radius * 0.85)
            painter.setPen(Qt.NoPen)
            painter.setBrush(pal["fruit_light"])
            painter.drawEllipse(
                QPointF(cx - radius * 0.28, cy - radius * 0.30),
                radius * 0.36,
                radius * 0.26,
            )

    if stage >= 7:
        _stalk(painter, 50.0, 86.0, 43.0, 66.0, pal, width=1.3)
        _stalk(painter, 50.0, 84.0, 59.0, 63.0, pal, width=1.3)
        _flower(painter, 43.0, 65.0, 8.0, pal)
        _flower(painter, 59.0, 62.0, 8.0, pal)
        _bud(painter, 50.5, 50.0, 4.4, pal)
        _leaf(painter, 49.5, 80.0, 10.0, -145.0, 3.2, pal)
        _leaf(painter, 50.5, 78.0, 10.0, -35.0, 3.2, pal)
        if not silhouette:
            draw_sparkle_star(
                painter, QPointF(71.0, 56.0), 2.6, 1.1,
                QColor("#F5C443"), points=4, glow=False,
            )


# --------------------------------------------------------------------- кактус
_CACTUS_TOPS = (0.0, 121.0, 112.0, 100.0, 90.0, 82.0, 74.0, 66.0)


def _cactus_arm(
    painter: QPainter,
    side: int,
    y: float,
    reach: float,
    rise: float,
    body_half: float,
    pal: dict[str, QColor],
) -> float:
    """Колючая «ручка» кактуса; возвращает высоту её верхушки."""
    x_out = 50.0 + side * (body_half + reach)
    elbow = 50.0 + side * (body_half - 1.5)
    path = QPainterPath(QPointF(elbow, y))
    path.lineTo(QPointF(x_out, y))
    path.lineTo(QPointF(x_out, y - rise))
    painter.setPen(QPen(pal["leaf"], 7.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.setPen(QPen(pal["leaf_dark"], 1.0))
    path2 = QPainterPath(QPointF(elbow, y + 2.3))
    path2.lineTo(QPointF(x_out - side * 2.3, y + 2.3))
    painter.drawPath(path2)
    painter.setPen(QPen(pal["leaf_light"], 1.2))
    path3 = QPainterPath(QPointF(elbow, y - 2.3))
    path3.lineTo(QPointF(x_out + side * 1.2, y - 2.3))
    path3.lineTo(QPointF(x_out + side * 1.2, y - rise + 2.0))
    painter.drawPath(path3)
    return y - rise


def _cactus(
    painter: QPainter,
    stage: int,
    pal: dict[str, QColor],
    silhouette: bool,
) -> None:
    body_half = 10.0 if stage >= 3 else 9.0
    top = _CACTUS_TOPS[stage]

    if stage == 1:
        _stalk(painter, 50.0, 133.0, 50.0, 126.0, pal, width=3.4)
        _leaf(painter, 49.6, 128.0, 6.5, -145.0, 2.6, pal)
        _leaf(painter, 50.4, 127.0, 6.5, -35.0, 2.6, pal)
        return

    arm_tops: list[tuple[int, float]] = []
    if stage >= 4:
        arm_tops.append((1, _cactus_arm(painter, 1, 116.0, 7.0, 11.0, body_half, pal)))
    if stage >= 5:
        arm_tops.append((-1, _cactus_arm(painter, -1, 121.0, 6.0, 9.0, body_half, pal)))

    # Столбик: скруглённый сверху, слегка суженный книзу.
    body = QPainterPath()
    body.moveTo(50.0 - body_half + 1.2, 134.0)
    body.quadTo(QPointF(50.0 - body_half, 122.0), QPointF(50.0 - body_half, top + body_half))
    body.arcTo(
        QRectF(50.0 - body_half, top, body_half * 2.0, body_half * 2.0), 180.0, -180.0
    )
    body.quadTo(QPointF(50.0 + body_half, 122.0), QPointF(50.0 + body_half - 1.2, 134.0))
    body.closeSubpath()
    grad = QLinearGradient(50.0 - body_half, 0.0, 50.0 + body_half, 0.0)
    grad.setColorAt(0.0, pal["leaf_light"])
    grad.setColorAt(0.45, pal["leaf"])
    grad.setColorAt(1.0, pal["leaf_dark"])
    painter.setPen(QPen(pal["leaf_dark"], 0.7))
    painter.setBrush(grad)
    painter.drawPath(body)

    # Рёбра и колючки.
    painter.setPen(QPen(pal["leaf_dark"], 0.8))
    for offset in (-0.30, 0.0, 0.30):
        x = 50.0 + offset * body_half * 2.0
        painter.drawLine(
            QPointF(x, top + body_half + 1.5),
            QPointF(x, 132.5),
        )
    painter.setPen(QPen(QColor(255, 255, 255, 105), 0.9))
    painter.drawLine(
        QPointF(50.0 - body_half * 0.55, top + body_half),
        QPointF(50.0 - body_half * 0.55, 131.0),
    )
    painter.setPen(QPen(QColor(238, 240, 220, 210), 0.7))
    span = 133.0 - (top + body_half)
    rows = max(2, int(span / 8.0))
    for index in range(rows):
        y = top + body_half + 3.0 + index * (span / max(1, rows - 1))
        if y > 131.0:
            break
        for side in (-1, 1):
            x = 50.0 + side * (body_half - 0.6)
            painter.drawLine(
                QPointF(x, y), QPointF(x + side * 2.6, y - 1.4)
            )

    if stage >= 6:
        _flower(painter, 50.0, top + 1.0, 6.4, pal, petals=8)
        if arm_tops:
            side, arm_top = arm_tops[0]
            _flower(
                painter,
                50.0 + side * (body_half + 7.0),
                arm_top + 1.5,
                5.2,
                pal,
                petals=8,
            )

    if stage >= 7:
        _flower(painter, 50.0 - 2.0, top + 12.0, 4.4, pal, petals=8)
        _fruit(
            painter, 50.0 - body_half + 0.6, 124.0, 3.4, pal, stem=False
        )
        _fruit(
            painter, 50.0 + body_half - 0.6, 128.0, 3.0, pal, stem=False
        )
        if not silhouette:
            draw_sparkle_star(
                painter, QPointF(72.0, 74.0), 2.4, 1.0,
                QColor("#F5C443"), points=4, glow=False,
            )


# ----------------------------------------------------------------- папоротник
def _frond(
    painter: QPainter,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    bow: float,
    pal: dict[str, QColor],
    leaf_len: float,
    *,
    spores: bool = False,
) -> None:
    """Вайя: изогнутая ось и мелкие листочки по обе стороны."""
    ctrl = QPointF((x0 + x1) * 0.5 + bow, (y0 + y1) * 0.5 + 1.0)
    rachis = QPainterPath(QPointF(x0, y0))
    rachis.quadTo(ctrl, QPointF(x1, y1))
    painter.setPen(QPen(pal["leaf_dark"], 1.4, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(rachis)

    for index in range(1, 9):
        t = index / 9.0
        rest = 1.0 - t
        px = rest * rest * x0 + 2.0 * rest * t * ctrl.x() + t * t * x1
        py = rest * rest * y0 + 2.0 * rest * t * ctrl.y() + t * t * y1
        tx = 2.0 * rest * (ctrl.x() - x0) + 2.0 * t * (x1 - ctrl.x())
        ty = 2.0 * rest * (ctrl.y() - y0) + 2.0 * t * (y1 - ctrl.y())
        angle = math.degrees(math.atan2(ty, tx))
        size = leaf_len * (0.38 + 0.72 * math.sin(math.pi * min(1.0, t * 1.05)))
        _leaf(painter, px, py, size, angle - 55.0, size * 0.38, pal, vein=False)
        _leaf(painter, px, py, size, angle + 55.0, size * 0.38, pal, vein=False)
        if spores and t > 0.30 and index % 2 == 0:
            painter.setPen(Qt.NoPen)
            painter.setBrush(pal["center"])
            painter.drawEllipse(QPointF(px, py + 1.2), 0.9, 0.8)


def _fern(
    painter: QPainter,
    stage: int,
    pal: dict[str, QColor],
    silhouette: bool,
) -> None:
    if stage == 1:
        stem = QPainterPath(QPointF(50.0, 133.5))
        stem.quadTo(QPointF(49.0, 126.0), QPointF(51.0, 120.0))
        painter.setPen(QPen(pal["stem"], 2.4, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(stem)
        spiral = QPainterPath()
        first = True
        for index in range(30):
            t = index / 29.0
            angle = -math.pi * 0.5 + t * 3.4 * math.pi
            radius = 6.0 * (1.0 - 0.70 * t)
            point = QPointF(
                51.0 + radius * math.cos(angle),
                118.5 + radius * math.sin(angle),
            )
            if first:
                spiral.moveTo(point)
                first = False
            else:
                spiral.lineTo(point)
        painter.setPen(
            QPen(pal["leaf"], 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        )
        painter.drawPath(spiral)
        return

    counts = {2: 1, 3: 3, 4: 5, 5: 6, 6: 7, 7: 8}
    lengths = {2: 36.0, 3: 46.0, 4: 56.0, 5: 64.0, 6: 72.0, 7: 80.0}
    count = counts[stage]
    base_len = lengths[stage]
    leaf_len = 5.2 if stage <= 3 else 6.4

    for index in range(count):
        spread = 0.0 if count == 1 else -0.92 + 1.84 * index / (count - 1)
        length = base_len * (0.74 + 0.26 * math.cos(spread * 1.15))
        tip_x = 50.0 + math.sin(spread) * length
        tip_y = 133.5 - math.cos(spread) * length
        _frond(
            painter,
            50.0,
            133.5,
            tip_x,
            tip_y,
            bow=4.0 * math.sin(spread) + 1.5,
            pal=pal,
            leaf_len=leaf_len,
            spores=stage >= 5,
        )

    if stage >= 5:
        painter.setPen(Qt.NoPen)
        painter.setBrush(pal["center"])
        for x, y in ((42.0, 130.5), (47.0, 131.5), (54.0, 131.0), (58.0, 130.0)):
            painter.drawEllipse(QPointF(x, y), 0.9, 0.8)

    if stage >= 7 and not silhouette:
        draw_sparkle_star(
            painter, QPointF(76.0, 78.0), 2.4, 1.0,
            QColor("#F5C443"), points=4, glow=False,
        )


# -------------------------------------------------------------------- яблоня
def _crown(
    painter: QPainter,
    cx: float,
    cy: float,
    width: float,
    height: float,
    pal: dict[str, QColor],
) -> None:
    blobs = (
        (-0.30, 0.08, 0.34, 0.40),
        (0.30, 0.06, 0.34, 0.38),
        (0.0, -0.20, 0.40, 0.42),
        (-0.14, 0.24, 0.30, 0.30),
        (0.18, 0.22, 0.28, 0.28),
    )
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["leaf_dark"])
    for dx, dy, rx, ry in blobs:
        painter.drawEllipse(
            QPointF(cx + dx * width, cy + dy * height + height * 0.10),
            rx * width,
            ry * height,
        )
    painter.setBrush(pal["leaf"])
    for dx, dy, rx, ry in blobs:
        painter.drawEllipse(
            QPointF(cx + dx * width, cy + dy * height),
            rx * width * 0.93,
            ry * height * 0.88,
        )

    # Объём: мягкая тень снизу-справа и свет сверху-слева.
    shade = QColor(pal["leaf_dark"])
    shade.setAlpha(105)
    painter.setBrush(shade)
    painter.drawEllipse(
        QPointF(cx + width * 0.18, cy + height * 0.24),
        width * 0.22,
        height * 0.28,
    )

    light = QColor(pal["leaf_light"])
    light.setAlpha(180)
    painter.setBrush(light)
    for dx, dy, rx, ry in (
        (-0.26, -0.22, 0.16, 0.13),
        (0.10, -0.30, 0.12, 0.10),
        (0.34, -0.06, 0.10, 0.09),
    ):
        painter.drawEllipse(
            QPointF(cx + dx * width, cy + dy * height),
            rx * width,
            ry * height,
        )


def _apple(
    painter: QPainter,
    stage: int,
    pal: dict[str, QColor],
    silhouette: bool,
) -> None:
    base = 133.5
    cx = 50.0

    if stage == 1:
        painter.setPen(
            QPen(pal["trunk"], 1.8, Qt.SolidLine, Qt.RoundCap)
        )
        painter.drawLine(QPointF(cx, base), QPointF(cx, base - 16.0))
        _leaf(painter, cx - 0.4, base - 14.0, 8.5, -150.0, 2.8, pal)
        _leaf(painter, cx + 0.4, base - 16.0, 8.5, -30.0, 2.8, pal)
        return

    if stage == 2:
        painter.setPen(QPen(pal["trunk"], 2.6, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(cx, base), QPointF(cx, base - 30.0))
        _leaf(painter, cx - 0.6, base - 22.0, 10.0, -155.0, 3.2, pal)
        _leaf(painter, cx + 0.6, base - 25.0, 10.0, -25.0, 3.2, pal)
        _leaf(painter, cx - 0.6, base - 29.0, 9.0, -140.0, 3.0, pal)
        _leaf(painter, cx + 0.6, base - 30.0, 9.0, -40.0, 3.0, pal)
        return

    trunk_top = {3: 88.0, 4: 76.0, 5: 68.0, 6: 64.0, 7: 60.0}[stage]
    trunk = QPainterPath()
    trunk.moveTo(cx - 4.4, base)
    trunk.quadTo(QPointF(cx - 3.2, (base + trunk_top) * 0.5), QPointF(cx - 2.4, trunk_top))
    trunk.lineTo(cx + 2.4, trunk_top)
    trunk.quadTo(QPointF(cx + 3.4, (base + trunk_top) * 0.5), QPointF(cx + 4.4, base))
    trunk.closeSubpath()
    trunk_grad = QLinearGradient(cx - 4.4, 0.0, cx + 4.4, 0.0)
    trunk_grad.setColorAt(0.0, pal["trunk_dark"])
    trunk_grad.setColorAt(0.55, pal["trunk"])
    trunk_grad.setColorAt(1.0, pal["trunk_dark"])
    painter.setPen(QPen(pal["trunk_dark"], 0.6))
    painter.setBrush(trunk_grad)
    painter.drawPath(trunk)

    if stage == 3:
        painter.setPen(QPen(pal["trunk"], 2.2, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(
            QPointF(cx, trunk_top + 14.0), QPointF(cx - 13.0, trunk_top - 2.0)
        )
        painter.drawLine(
            QPointF(cx, trunk_top + 8.0), QPointF(cx + 13.0, trunk_top - 6.0)
        )
        _leaf(painter, cx - 13.0, trunk_top - 2.0, 9.0, -150.0, 3.0, pal)
        _leaf(painter, cx + 13.0, trunk_top - 6.0, 9.0, -30.0, 3.0, pal)
        _leaf(painter, cx - 6.0, trunk_top + 2.0, 8.0, -160.0, 2.8, pal)
        _leaf(painter, cx + 5.0, trunk_top - 2.0, 8.0, -20.0, 2.8, pal)
        return

    crown_cy = {4: 68.0, 5: 62.0, 6: 58.0, 7: 55.0}[stage]
    crown_w = {4: 40.0, 5: 48.0, 6: 54.0, 7: 58.0}[stage]
    crown_h = {4: 28.0, 5: 34.0, 6: 38.0, 7: 42.0}[stage]

    # Ветви, уходящие в крону.
    painter.setPen(QPen(pal["trunk"], 2.0, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(
        QPointF(cx, trunk_top + 8.0), QPointF(cx - crown_w * 0.22, crown_cy + crown_h * 0.30)
    )
    painter.drawLine(
        QPointF(cx, trunk_top + 4.0), QPointF(cx + crown_w * 0.20, crown_cy + crown_h * 0.26)
    )
    _crown(painter, cx, crown_cy, crown_w, crown_h, pal)

    if stage == 5:
        for x, y in ((36.0, 58.0), (63.0, 55.0), (50.0, 45.0), (42.0, 68.0), (60.0, 68.0)):
            _bud(painter, x, y, 2.6, pal)
    elif stage >= 6:
        for x, y in ((35.0, 57.0), (64.0, 54.0), (50.0, 44.0), (41.0, 68.0), (60.0, 67.0)):
            _flower(painter, x, y, 4.2, pal, petals=5)
    if stage >= 7:
        for x, y, radius in (
            (33.0, 66.0, 4.2),
            (50.0, 56.0, 4.6),
            (67.0, 62.0, 4.2),
            (45.0, 74.0, 3.8),
            (58.0, 76.0, 3.8),
        ):
            _fruit(painter, x, y, radius, pal)
        if not silhouette:
            draw_sparkle_star(
                painter, QPointF(73.0, 44.0), 2.8, 1.2,
                QColor("#F5C443"), points=4, glow=False,
            )


_DRAWERS = (_daisy, _cactus, _fern, _apple)


# --------------------------------------------------------------------- отрисовка
def _paint_plant(
    painter: QPainter,
    species: int,
    stage: int,
    pal: dict[str, QColor],
    silhouette: bool,
) -> None:
    if stage <= 0:
        _paint_seed(painter, pal)
    else:
        _DRAWERS[species % len(_DRAWERS)](painter, stage, pal, silhouette)


def _new_layer(width: int, height: int) -> QImage:
    layer = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    layer.fill(Qt.transparent)
    return layer


def _render(species: int, stage: int, dark: bool, silhouette: bool) -> QPixmap:
    width = int(DESIGN_WIDTH * _RENDER_SCALE)
    height = int(DESIGN_HEIGHT * _RENDER_SCALE)
    image = _new_layer(width, height)

    # Горшок и почва остаются цветными даже у силуэта.
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.scale(_RENDER_SCALE, _RENDER_SCALE)
        colors = _pot_colors(dark)
        _paint_pot(painter, colors)
        _paint_soil(painter, colors)
    finally:
        painter.end()

    # Растение рисуем отдельным слоем: у силуэта так проще один раз
    # приглушить всю непрозрачность, не затемняя стыки листьев.
    pal = _plant_colors(plant_images.species_for(species).key, dark)
    if silhouette:
        pal = {name: QColor(_SILHOUETTE_GREY) for name in pal}
    plant = _new_layer(width, height)
    painter = QPainter(plant)
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.scale(_RENDER_SCALE, _RENDER_SCALE)
        _paint_plant(painter, species, stage, pal, silhouette)
    finally:
        painter.end()

    if silhouette:
        painter = QPainter(plant)
        try:
            painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            painter.fillRect(plant.rect(), QColor(0, 0, 0, _SILHOUETTE_ALPHA))
        finally:
            painter.end()

    painter = QPainter(image)
    try:
        painter.drawImage(0, 0, plant)
    finally:
        painter.end()
    return QPixmap.fromImage(image)


def pixmap(species: int, stage: int, *, silhouette: bool = False) -> QPixmap:
    """Готовая картинка растения; результат кэшируется."""
    index = int(species) % len(_DRAWERS)
    level = max(0, min(7, int(stage)))
    dark = Theme.is_dark()
    key = (index, level, dark, bool(silhouette))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    result = _render(index, level, dark, bool(silhouette))
    if len(_CACHE) >= _CACHE_LIMIT:
        # Выкидываем самые старые записи, а не весь кэш: при переключении
        # темы или редкой стадии сад не перерисовывается целиком.
        for _ in range(max(1, _CACHE_LIMIT // 8)):
            oldest = next(iter(_CACHE), None)
            if oldest is None:
                break
            _CACHE.pop(oldest, None)
    _CACHE[key] = result
    return result


def clear_cache() -> None:
    """Сбрасывает кэш картинок (например, после смены масштаба)."""
    _CACHE.clear()


__all__ = [
    "DESIGN_HEIGHT",
    "DESIGN_WIDTH",
    "clear_cache",
    "pixmap",
]
