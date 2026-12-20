"""Позы Деда Мороза для новогодних элементов интерфейса."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

from app.ui_qt.new_year_art import (
    _blink_factor,
    _clamp,
    _draw_fluffy_band,
    _draw_gift_box,
    _draw_magic_staff,
    _draw_mitten,
    _draw_open_sack,
    _draw_ornate_belt,
    _draw_santa_head,
    _draw_sleeve,
    _draw_valenok,
    _santa_palette,
    draw_snowflake,
    draw_sparkle_star,
)
from app.ui_qt.theme import Theme


def draw_santa_standing(
    painter: QPainter,
    cx: float,
    feet_y: float,
    height: float,
    facing: int = 1,
    pose: str = "walk",
    phase: float = 0.0,
) -> None:
    """Рисует Деда Мороза в полный рост.

    Поддерживаемые позы ``pose``:
    ``walk`` (идёт с посохом), ``climb`` (лезет по лестнице),
    ``wave`` (машет рукой), ``gift`` (держит подарок и звезду),
    ``flag`` (держит праздничный флажок).
    """
    painter.save()
    painter.translate(cx, feet_y)
    painter.scale(float(facing), 1.0)
    u = height / 11.8
    pal = _santa_palette()

    swing = math.sin(phase * 6.8) * 0.42 if pose == "walk" else 0.0
    wave = math.sin(phase * 7.5) * 0.45 if pose in ("wave", "gift", "flag") else 0.0
    pom_sway = math.sin(phase * 2.2) * 0.14 * u

    # Тень на поверхности.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["shadow"])
    painter.drawEllipse(QPointF(0.0, 0.42 * u), 2.05 * u, 0.34 * u)

    # Ноги и скульптурные валенки с меховой опушкой.
    left_x = -0.58 * u + swing * u * 0.72
    right_x = 0.58 * u - swing * u * 0.72
    painter.setPen(QPen(pal["red_dark"], max(1.6, 0.44 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(-0.42 * u, -2.1 * u), QPointF(left_x, -0.75 * u))
    painter.drawLine(QPointF(0.42 * u, -2.1 * u), QPointF(right_x, -0.75 * u))

    _draw_valenok(painter, left_x, 0.16 * u, u, pal, scale_x=1.0)
    _draw_valenok(painter, right_x, 0.16 * u, u, pal, scale_x=1.0)

    # Шуба с объёмным градиентом и мягкими складками.
    coat = QPainterPath()
    coat.moveTo(-1.14 * u, -8.12 * u)
    coat.quadTo(-1.46 * u, -4.9 * u, -1.58 * u, -1.62 * u)
    coat.quadTo(0.0, -0.92 * u, 1.58 * u, -1.62 * u)
    coat.quadTo(1.46 * u, -4.9 * u, 1.14 * u, -8.12 * u)
    coat.quadTo(0.0, -8.65 * u, -1.14 * u, -8.12 * u)
    coat.closeSubpath()
    coat_grad = QLinearGradient(-1.58 * u, 0.0, 1.58 * u, 0.0)
    coat_grad.setColorAt(0.0, pal["red_dark"])
    coat_grad.setColorAt(0.32, pal["red"])
    coat_grad.setColorAt(0.50, pal["red_light"])
    coat_grad.setColorAt(0.75, pal["red"])
    coat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.setBrush(coat_grad)
    painter.drawPath(coat)

    # Мягкие складки шубы и тень от бороды на груди.
    painter.setPen(QPen(QColor(115, 14, 14, 75), max(0.8, 0.08 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    for side in (-1.0, 1.0):
        fold = QPainterPath()
        fold.moveTo(side * 0.62 * u, -5.05 * u)
        fold.quadTo(side * 0.84 * u, -3.55 * u, side * 0.96 * u, -2.18 * u)
        painter.drawPath(fold)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(105, 12, 12, 55))
    painter.drawEllipse(QPointF(0.0, -7.82 * u), 1.08 * u, 0.42 * u)

    # Золотой морозный узор (ромбы и звёздочки) вдоль подола.
    for idx in range(-3, 4):
        ex = idx * 0.39 * u
        ey = -2.38 * u + abs(idx) * 0.03 * u
        if idx % 2 == 0:
            draw_sparkle_star(painter, QPointF(ex, ey), 0.14 * u, 0.055 * u, pal["gold"], points=4, glow=False)
        else:
            diamond = QPolygonF([
                QPointF(ex, ey - 0.10 * u),
                QPointF(ex + 0.08 * u, ey),
                QPointF(ex, ey + 0.10 * u),
                QPointF(ex - 0.08 * u, ey),
            ])
            painter.setBrush(pal["gold"])
            painter.drawPolygon(diamond)

    # Пушистая белая планка по центру и по подолу.
    trim = QPainterPath()
    trim.moveTo(-0.26 * u, -8.08 * u)
    trim.lineTo(0.26 * u, -8.08 * u)
    trim.lineTo(0.34 * u, -1.80 * u)
    trim.lineTo(-0.34 * u, -1.80 * u)
    trim.closeSubpath()
    painter.setBrush(pal["fur_shade"])
    painter.drawPath(trim)
    trim_inner = QPainterPath()
    trim_inner.moveTo(-0.22 * u, -8.08 * u)
    trim_inner.lineTo(0.22 * u, -8.08 * u)
    trim_inner.lineTo(0.29 * u, -1.84 * u)
    trim_inner.lineTo(-0.29 * u, -1.84 * u)
    trim_inner.closeSubpath()
    painter.setBrush(pal["fur"])
    painter.drawPath(trim_inner)

    _draw_fluffy_band(painter, -1.52 * u, 1.52 * u, -1.62 * u, 0.54 * u, 7, pal, arch=0.22 * u)

    # Пышная меховая пелерина-воротник на плечах.
    _draw_fluffy_band(painter, -1.24 * u, 1.24 * u, -8.02 * u, 0.52 * u, 6, pal, arch=0.14 * u)

    # Пояс с объёмной пряжкой.
    _draw_ornate_belt(painter, 1.28 * u, -5.62 * u, u, pal, buckle_scale=1.0)

    # Руки и атрибуты.
    if pose == "climb":
        ang_l = _draw_sleeve(painter, QPointF(-1.02 * u, -7.50 * u), QPointF(-1.35 * u, -8.35 * u), QPointF(-1.45 * u, -9.25 * u), u, pal)
        ang_r = _draw_sleeve(painter, QPointF(1.02 * u, -7.50 * u), QPointF(1.35 * u, -8.35 * u), QPointF(1.45 * u, -9.25 * u), u, pal)
        _draw_mitten(painter, QPointF(-1.45 * u, -9.25 * u), u, pal, thumb_dir=-1.0, angle=ang_l, draw_cuff=False)
        _draw_mitten(painter, QPointF(1.45 * u, -9.25 * u), u, pal, thumb_dir=1.0, angle=ang_r, draw_cuff=False)
    else:
        # Левая рука.
        if pose == "wave":
            elbow = QPointF(-1.72 * u, -8.25 * u)
            hand_l = QPointF(-1.86 * u + wave * 0.30 * u, -9.80 * u - wave * 0.22 * u)
        else:
            elbow = QPointF(-1.44 * u, -5.88 * u + swing * 0.65 * u)
            hand_l = QPointF(-1.62 * u, -4.45 * u + swing * 0.90 * u)
        ang_l = _draw_sleeve(painter, QPointF(-1.02 * u, -7.45 * u), elbow, hand_l, u, pal)
        _draw_mitten(painter, hand_l, u, pal, thumb_dir=1.0, angle=ang_l, draw_cuff=False)

        # Правая рука и предмет (посох, подарок, флажок).
        if pose == "gift":
            hand_r = QPointF(1.56 * u, -5.60 * u - wave * 0.22 * u)
            elbow_r = QPointF(1.42 * u, -6.50 * u)
            ang_r = _draw_sleeve(painter, QPointF(1.02 * u, -7.45 * u), elbow_r, hand_r, u, pal)
            box = QRectF(1.18 * u, -5.25 * u - wave * 0.16 * u, 1.56 * u, 1.44 * u)
            _draw_gift_box(painter, box, u, pal, star_top=True)
            _draw_mitten(painter, hand_r, u, pal, thumb_dir=-1.0, angle=ang_r, draw_cuff=False)
        elif pose == "flag":
            hand_r = QPointF(1.62 * u, -6.20 * u - wave * 0.28 * u)
            elbow_r = QPointF(1.45 * u, -6.80 * u)
            ang_r = _draw_sleeve(painter, QPointF(1.02 * u, -7.45 * u), elbow_r, hand_r, u, pal)
            pole_top = QPointF(1.88 * u, -10.35 * u - wave * 0.25 * u)
            painter.setPen(QPen(pal["wood_light"], max(1.2, 0.16 * u), Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(1.70 * u, -3.50 * u), pole_top)

            # Развевающийся вымпел с золотой каймой и звёздочкой.
            flutter = math.sin(phase * 6.2) * 0.14 * u
            flag = QPainterPath()
            flag.moveTo(pole_top.x(), pole_top.y() + 0.12 * u)
            flag.cubicTo(
                pole_top.x() + 0.65 * u, pole_top.y() + 0.05 * u - flutter,
                pole_top.x() + 1.05 * u, pole_top.y() + 0.45 * u + flutter,
                pole_top.x() + 1.58 * u, pole_top.y() + 0.56 * u + wave * 0.2 * u,
            )
            flag.cubicTo(
                pole_top.x() + 1.00 * u, pole_top.y() + 0.85 * u + flutter,
                pole_top.x() + 0.55 * u, pole_top.y() + 1.12 * u - flutter,
                pole_top.x(), pole_top.y() + 1.08 * u,
            )
            flag.closeSubpath()
            fgrad = QLinearGradient(pole_top.x(), pole_top.y(), pole_top.x() + 1.5 * u, pole_top.y() + 1.0 * u)
            fgrad.setColorAt(0.0, QColor("#388BFF"))
            fgrad.setColorAt(1.0, QColor("#1E5BC6"))
            painter.setPen(QPen(pal["gold"], max(0.7, 0.06 * u)))
            painter.setBrush(fgrad)
            painter.drawPath(flag)
            draw_sparkle_star(
                painter,
                QPointF(pole_top.x() + 0.56 * u, pole_top.y() + 0.60 * u),
                0.24 * u,
                0.10 * u,
                pal["gold"],
                points=5,
                glow=False,
            )
            draw_sparkle_star(painter, pole_top, 0.32 * u, 0.14 * u, pal["gold"], glow=False)
            _draw_mitten(painter, hand_r, u, pal, thumb_dir=-1.0, angle=ang_r, draw_cuff=False)
        else:
            hand_r = QPointF(1.68 * u, -5.50 * u)
            elbow_r = QPointF(1.48 * u, -6.50 * u)
            ang_r = _draw_sleeve(painter, QPointF(1.02 * u, -7.45 * u), elbow_r, hand_r, u, pal)
            staff_top = QPointF(1.94 * u, -10.20 * u)
            _draw_magic_staff(painter, QPointF(2.04 * u, 0.15 * u), staff_top, u, phase, pal)
            _draw_mitten(painter, hand_r, u, pal, thumb_dir=-1.0, angle=ang_r, draw_cuff=False)

    # Голова.
    _draw_santa_head(
        painter,
        QPointF(0.0, -9.15 * u),
        u,
        phase,
        pal,
        pom_sway=pom_sway,
    )
    painter.restore()


def draw_santa_collecting(
    painter: QPainter,
    cx: float,
    feet_y: float,
    height: float,
    facing: int = 1,
    phase: float = 0.0,
    fill: float = 0.0,
) -> None:
    """Толстенький Дед Мороз идёт и собирает снег в мешок слева.

    ``fill`` (0..1) — насколько полон мешок: по ходу прогулки он растёт,
    а снежинки со снега втягиваются в горловину.
    """
    fill = _clamp(fill)
    painter.save()
    painter.translate(cx, feet_y)
    painter.scale(float(facing), 1.0)
    u = height / 11.8
    pal = _santa_palette()

    swing = math.sin(phase * 6.8) * 0.34
    pom_sway = math.sin(phase * 2.2) * 0.14 * u

    # Тень под Дедом Морозом и отдельно под мешком.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["shadow"])
    painter.drawEllipse(QPointF(0.0, 0.44 * u), 2.60 * u, 0.35 * u)
    painter.drawEllipse(QPointF(-2.95 * u, 0.32 * u), 1.22 * u, 0.25 * u)

    # Мешок стоит на снегу слева: он растёт по мере того, как копится снег.
    sack_w = (0.98 + 0.38 * fill) * u
    sack_h = (1.46 + 0.46 * fill) * u
    sack_c = QPointF(-2.95 * u, -sack_h * 1.02 - 0.02 * u)
    mouth = _draw_open_sack(painter, sack_c, sack_w, sack_h, pal, fill)

    # Короткие ноги и крупные валенки.
    left_x = -0.78 * u + swing * 0.55 * u
    right_x = 0.78 * u - swing * 0.55 * u
    painter.setPen(
        QPen(pal["red_dark"], max(1.8, 0.52 * u), Qt.SolidLine, Qt.RoundCap)
    )
    painter.drawLine(QPointF(-0.55 * u, -2.05 * u), QPointF(left_x, -0.78 * u))
    painter.drawLine(QPointF(0.55 * u, -2.05 * u), QPointF(right_x, -0.78 * u))

    _draw_valenok(painter, left_x, 0.18 * u, u * 1.12, pal)
    _draw_valenok(painter, right_x, 0.18 * u, u * 1.12, pal)

    # Длинная шуба до земли с широким подолом: русский Дед Мороз, а не
    # короткий кафтан Санта-Клауса, заканчивающийся выше колен.
    coat = QPainterPath()
    coat.moveTo(-1.32 * u, -7.55 * u)
    coat.quadTo(-2.02 * u, -6.10 * u, -2.14 * u, -4.30 * u)
    coat.quadTo(-2.28 * u, -2.40 * u, -2.26 * u, -0.56 * u)
    coat.quadTo(0.0, -0.04 * u, 2.26 * u, -0.56 * u)
    coat.quadTo(2.28 * u, -2.40 * u, 2.14 * u, -4.30 * u)
    coat.quadTo(2.02 * u, -6.10 * u, 1.32 * u, -7.55 * u)
    coat.quadTo(0.0, -8.05 * u, -1.32 * u, -7.55 * u)
    coat.closeSubpath()
    coat_grad = QLinearGradient(-2.26 * u, 0.0, 2.26 * u, 0.0)
    coat_grad.setColorAt(0.0, pal["red_dark"])
    coat_grad.setColorAt(0.30, pal["red"])
    coat_grad.setColorAt(0.50, pal["red_light"])
    coat_grad.setColorAt(0.72, pal["red"])
    coat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.setBrush(coat_grad)
    painter.drawPath(coat)

    # Мягкие складки шубы и тень от бороды.
    painter.setPen(QPen(QColor(115, 14, 14, 72), max(0.8, 0.08 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    for side in (-1.0, 1.0):
        fold = QPainterPath()
        fold.moveTo(side * 0.82 * u, -4.05 * u)
        fold.quadTo(side * 1.18 * u, -2.55 * u, side * 1.46 * u, -0.80 * u)
        painter.drawPath(fold)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(105, 12, 12, 55))
    painter.drawEllipse(QPointF(0.0, -7.45 * u), 1.18 * u, 0.42 * u)

    # Золотой морозный узор по подолу.
    for idx in range(-3, 4):
        ex = idx * 0.58 * u
        ey = -1.00 * u + abs(idx) * 0.03 * u
        if idx % 2 == 0:
            draw_sparkle_star(painter, QPointF(ex, ey), 0.14 * u, 0.055 * u, pal["gold"], points=4, glow=False)
        else:
            diamond = QPolygonF([
                QPointF(ex, ey - 0.10 * u),
                QPointF(ex + 0.08 * u, ey),
                QPointF(ex, ey + 0.10 * u),
                QPointF(ex - 0.08 * u, ey),
            ])
            painter.setBrush(pal["gold"])
            painter.drawPolygon(diamond)

    # Центральная белая опушка шубы, подол и воротник.
    painter.setBrush(pal["fur_shade"])
    placket = QPainterPath()
    placket.moveTo(-0.27 * u, -7.50 * u)
    placket.lineTo(0.27 * u, -7.50 * u)
    placket.lineTo(0.35 * u, -0.36 * u)
    placket.lineTo(-0.35 * u, -0.36 * u)
    placket.closeSubpath()
    painter.drawPath(placket)
    painter.setBrush(pal["fur"])
    placket_in = QPainterPath()
    placket_in.moveTo(-0.23 * u, -7.50 * u)
    placket_in.lineTo(0.23 * u, -7.50 * u)
    placket_in.lineTo(0.30 * u, -0.38 * u)
    placket_in.lineTo(-0.30 * u, -0.38 * u)
    placket_in.closeSubpath()
    painter.drawPath(placket_in)

    _draw_fluffy_band(
        painter,
        -2.12 * u,
        2.12 * u,
        -0.42 * u,
        0.64 * u,
        9,
        pal,
        arch=0.16 * u,
    )
    _draw_fluffy_band(painter, -1.36 * u, 1.36 * u, -7.68 * u, 0.50 * u, 6, pal, arch=0.14 * u)

    # Пояс с большой золотой пряжкой поверх круглого живота.
    _draw_ornate_belt(painter, 2.04 * u, -4.55 * u, u, pal, buckle_scale=1.35, arch=0.26)

    # Руки: левая держит верёвку мешка, правая — посох.
    elbow_l = QPointF(-1.98 * u, -6.00 * u)
    hand_l = QPointF(-2.18 * u, -4.42 * u)
    ang_l = _draw_sleeve(painter, QPointF(-1.20 * u, -7.30 * u), elbow_l, hand_l, u, pal, scale_w=1.10)

    # Верёвка от варежки к горловине мешка и золотое кольцо на кромке.
    knot = QPointF(mouth.x() + 0.56 * sack_w, mouth.y() + 0.10 * u)
    rope = QPainterPath()
    rope.moveTo(hand_l.x(), hand_l.y() + 0.18 * u)
    rope.quadTo(
        (hand_l.x() + knot.x()) / 2.0 + 0.28 * u,
        (hand_l.y() + knot.y()) / 2.0,
        knot.x(),
        knot.y(),
    )
    painter.setPen(
        QPen(QColor("#9A6A38"), max(1.2, 0.13 * u), Qt.SolidLine, Qt.RoundCap)
    )
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(rope)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["gold"])
    painter.drawEllipse(knot, 0.14 * u, 0.14 * u)
    painter.setBrush(pal["gold_dark"])
    painter.drawEllipse(knot, 0.065 * u, 0.065 * u)
    _draw_mitten(painter, hand_l, u * 1.05, pal, thumb_dir=1.0, angle=ang_l, draw_cuff=False)

    hand_r = QPointF(2.05 * u, -5.45 * u)
    elbow_r = QPointF(1.88 * u, -6.40 * u)
    ang_r = _draw_sleeve(painter, QPointF(1.20 * u, -7.30 * u), elbow_r, hand_r, u, pal, scale_w=1.10)

    # Резной посох со звездой.
    staff_x = 2.35 * u
    _draw_magic_staff(
        painter,
        QPointF(staff_x, 0.15 * u),
        QPointF(staff_x, -10.35 * u),
        u,
        phase,
        pal,
    )
    _draw_mitten(painter, hand_r, u * 1.05, pal, thumb_dir=-1.0, angle=ang_r, draw_cuff=False)

    # Голова чуть крупнее обычной — для добродушной полноты; борода
    # заметно длиннее, чем у Санта-Клауса.
    _draw_santa_head(
        painter,
        QPointF(0.0, -9.35 * u),
        u * 1.02,
        phase,
        pal,
        pom_sway=pom_sway,
        beard_grow=1.1,
    )

    # Морозный вихрь: мягкая дуга снежной пыли + снежинки, втягиваемые в мешок.
    start = QPointF(mouth.x() - 2.05 * u, -0.10 * u)
    ctrl = QPointF(mouth.x() - 1.38 * u, mouth.y() - 0.88 * u)
    flake_base = QColor("#FFFFFF") if Theme.is_dark() else QColor("#7FA9D6")

    wind = QPainterPath()
    wind.moveTo(start)
    wind.quadTo(ctrl, mouth)
    wind_col = QColor(flake_base)
    wind_col.setAlpha(42)
    painter.setPen(QPen(wind_col, max(0.8, 0.10 * u), Qt.DashLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(wind)

    for index in range(6):
        k = (phase * 0.42 + index / 6.0) % 1.0
        rest = 1.0 - k
        fx = (
            rest * rest * start.x()
            + 2.0 * rest * k * ctrl.x()
            + k * k * mouth.x()
        )
        fy = (
            rest * rest * start.y()
            + 2.0 * rest * k * ctrl.y()
            + k * k * mouth.y()
        )
        fx += math.sin(k * 9.0 + phase * 2.0 + index) * 0.10 * u * rest
        color = QColor(flake_base)
        fade = min(1.0, k * 6.0) * min(1.0, rest * 6.0)
        color.setAlpha(int(245 * fade))
        if index % 2 == 0:
            draw_snowflake(
                painter,
                QPointF(fx, fy),
                (0.25 - 0.11 * k) * u,
                color,
                angle=k * 3.0 + index,
                line_width=max(0.7, 0.035 * u),
            )
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(fx, fy), (0.10 - 0.04 * k) * u, (0.10 - 0.04 * k) * u)
    painter.restore()


def draw_santa_crawling(
    painter: QPainter,
    cx: float,
    ground: float,
    height: float,
    facing: int = 1,
    phase: float = 0.0,
) -> None:
    """Дед Мороз ползёт на четвереньках с мешком подарков на спине."""
    painter.save()
    painter.translate(cx, ground)
    painter.scale(float(facing), 1.0)
    u = height / 6.2
    pal = _santa_palette()

    step = math.sin(phase * 8.5)
    bob = abs(step) * 0.10 * u

    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["shadow"])
    painter.drawEllipse(QPointF(0.0, 0.44 * u), 2.55 * u, 0.32 * u)
    painter.translate(0.0, -bob)

    # Задние ноги с валенками.
    painter.setPen(QPen(pal["red_dark"], max(1.4, 0.36 * u), Qt.SolidLine, Qt.RoundCap))
    for ox, shift in ((-1.30, step * 0.24), (-0.88, -step * 0.24)):
        foot_pt = QPointF((ox - 0.28 + shift) * u, -0.14 * u)
        painter.drawLine(QPointF(ox * u, -1.40 * u), foot_pt)
        _draw_valenok(painter, foot_pt.x(), foot_pt.y() + 0.18 * u, u * 0.65, pal, tilt=10.0)
        painter.setPen(QPen(pal["red_dark"], max(1.4, 0.36 * u), Qt.SolidLine, Qt.RoundCap))

    # Туловище шубы.
    body = QRectF(-1.58 * u, -2.98 * u, 3.16 * u, 2.04 * u)
    gradient = QLinearGradient(0.0, body.top(), 0.0, body.bottom())
    gradient.setColorAt(0.0, pal["red_light"])
    gradient.setColorAt(0.55, pal["red"])
    gradient.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.setBrush(gradient)
    painter.drawEllipse(body)

    # Пояс вокруг ползущего туловища.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(QRectF(-0.18 * u, -2.92 * u, 0.34 * u, 1.92 * u), 0.14 * u, 0.14 * u)
    painter.setBrush(pal["gold"])
    painter.drawRoundedRect(QRectF(-0.22 * u, -2.15 * u, 0.42 * u, 0.46 * u), 0.08 * u, 0.08 * u)

    # Меховая опушка по низу шубы.
    _draw_fluffy_band(painter, -1.38 * u, 1.38 * u, -1.18 * u, 0.42 * u, 6, pal)

    # Объёмный мешок подарков на спине: выглядывает леденец-трость и коробка.
    sack = QPointF(-0.56 * u, -3.52 * u)
    # Торчащий леденец-трость из горловины мешка.
    cane = QPainterPath()
    cane.moveTo(sack.x() + 0.12 * u, sack.y() - 0.50 * u)
    cane.lineTo(sack.x() + 0.24 * u, sack.y() - 1.05 * u)
    cane.arcTo(QRectF(sack.x() + 0.24 * u, sack.y() - 1.24 * u, 0.36 * u, 0.36 * u), 180, -180)
    painter.setPen(QPen(QColor("#FFFFFF"), max(1.2, 0.16 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(cane)
    painter.setPen(QPen(pal["red"], max(0.8, 0.09 * u), Qt.DashLine, Qt.RoundCap))
    painter.drawPath(cane)

    # Уголок подарка у горловины мешка.
    painter.save()
    painter.translate(sack.x() - 0.22 * u, sack.y() - 0.68 * u)
    painter.rotate(-18.0)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#2F80ED"))
    painter.drawRoundedRect(QRectF(-0.24 * u, -0.24 * u, 0.48 * u, 0.42 * u), 0.06 * u, 0.06 * u)
    painter.setBrush(pal["gold"])
    painter.drawRect(QRectF(-0.05 * u, -0.24 * u, 0.10 * u, 0.42 * u))
    painter.restore()

    # Тело мешка с градиентом, перевязкой и веточкой остролиста.
    sgrad = QRadialGradient(QPointF(sack.x() - 0.18 * u, sack.y() - 0.16 * u), 0.85 * u)
    sgrad.setColorAt(0.0, pal["sack_light"])
    sgrad.setColorAt(0.6, pal["sack"])
    sgrad.setColorAt(1.0, pal["sack_dark"])
    painter.setPen(QPen(pal["sack_stitch"], max(0.6, 0.04 * u)))
    painter.setBrush(sgrad)
    painter.drawEllipse(sack, 0.72 * u, 0.58 * u)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["gold"])
    painter.drawRoundedRect(QRectF(sack.x() - 0.26 * u, sack.y() - 0.62 * u, 0.52 * u, 0.18 * u), 0.07 * u, 0.07 * u)
    painter.setBrush(pal["sack"])
    painter.drawEllipse(QPointF(sack.x(), sack.y() - 0.72 * u), 0.28 * u, 0.16 * u)
    # Веточка остролиста на перевязке мешка.
    painter.setBrush(QColor("#23733F"))
    painter.drawEllipse(QPointF(sack.x() + 0.14 * u, sack.y() - 0.54 * u), 0.16 * u, 0.08 * u)
    painter.drawEllipse(QPointF(sack.x() - 0.12 * u, sack.y() - 0.54 * u), 0.15 * u, 0.08 * u)
    painter.setBrush(pal["red"])
    painter.drawEllipse(QPointF(sack.x() + 0.02 * u, sack.y() - 0.52 * u), 0.08 * u, 0.08 * u)

    # Передние руки с рукавами и варежками.
    for ox, shift in ((0.78, -step * 0.24), (1.16, step * 0.24)):
        hand_pt = QPointF((ox + 0.24 + shift) * u, -0.16 * u)
        elbow_pt = QPointF((ox + 0.12 + shift * 0.5) * u, -0.84 * u)
        ang = _draw_sleeve(painter, QPointF(ox * u, -1.52 * u), elbow_pt, hand_pt, u, pal, scale_w=0.85)
        _draw_mitten(painter, hand_pt, u * 0.85, pal, thumb_dir=-1.0, angle=ang, draw_cuff=False)

    # Голова.
    _draw_santa_head(
        painter,
        QPointF(1.66 * u, -3.12 * u),
        u * 0.90,
        phase,
        pal,
        pom_sway=math.sin(phase * 3.0) * 0.10 * u,
    )
    painter.restore()


def draw_santa_sitting(
    painter: QPainter,
    cx: float,
    seat: float,
    phase: float,
    *,
    ready: bool = False,
    lift: float = 0.0,
    tilt: float = 0.0,
) -> None:
    """Уютный пухленький Дед Мороз сидит на заснеженном углу карточки.

    Если ``ready=False`` — спокойно ждёт выбора ученика со свитком.
    Если ``ready=True`` — поднимает светящийся фонарик и машет.

    ``lift`` и ``tilt`` приподнимают и наклоняют только самого Деда Мороза:
    снежная кромка, сосульки и тень остаются на карточке. Иначе при прыжке
    вместе с фигурой уезжал и сугроб, и подскок выглядел странно.
    """
    pal = _santa_palette()
    dark = Theme.is_dark()
    head_u = 16.0
    head_y = seat - 70.0
    breath = math.sin(phase * 1.8) * 0.9
    u = 14.5

    # Мягкая тень на верхней кромке карточки. При подскоке фигура
    # отрывается, поэтому тень чуть уменьшается.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["shadow"])
    shadow_k = max(0.6, 1.0 - max(0.0, lift) / 26.0)
    painter.drawEllipse(
        QPointF(cx, seat + 7.0), 48.0 * shadow_k, 5.5 * shadow_k
    )

    # Снежный сугробчик, естественно облегающий верхнюю кромку карточки.
    snow_grad = QLinearGradient(0.0, seat - 8.0, 0.0, seat + 8.0)
    snow_grad.setColorAt(0.0, QColor(255, 255, 255))
    snow_grad.setColorAt(0.65, QColor(240, 248, 255))
    snow_grad.setColorAt(1.0, QColor(210, 228, 248) if not dark else QColor(190, 212, 238))
    painter.setBrush(snow_grad)
    painter.setPen(QPen(QColor(176, 206, 238, 140), 0.9))
    cornice = QPainterPath()
    cornice.moveTo(cx - 52.0, seat + 4.5)
    cornice.cubicTo(cx - 46.0, seat - 6.0, cx - 22.0, seat - 7.0, cx, seat - 5.0)
    cornice.cubicTo(cx + 22.0, seat - 7.0, cx + 44.0, seat - 5.0, cx + 52.0, seat + 4.5)
    cornice.quadTo(cx + 48.0, seat + 8.0, cx + 38.0, seat + 7.2)
    cornice.lineTo(cx - 38.0, seat + 7.2)
    cornice.quadTo(cx - 48.0, seat + 8.0, cx - 52.0, seat + 4.5)
    cornice.closeSubpath()
    painter.drawPath(cornice)

    # Небольшие аккуратные сосульки по краям снежка.
    painter.setPen(Qt.NoPen)
    for ix, ih in ((cx + 35.0, 13.0), (cx + 43.0, 9.0), (cx - 40.0, 10.0), (cx - 32.0, 7.0)):
        icicle_grad = QLinearGradient(ix, seat + 6.0, ix, seat + 7.0 + ih)
        icicle_grad.setColorAt(0.0, QColor(235, 247, 255, 230))
        icicle_grad.setColorAt(0.6, QColor(180, 220, 250, 175))
        icicle_grad.setColorAt(1.0, QColor(140, 198, 245, 85))
        icicle = QPainterPath()
        icicle.moveTo(ix - 2.8, seat + 6.5)
        icicle.lineTo(ix + 2.8, seat + 6.5)
        icicle.lineTo(ix + 0.4, seat + 6.5 + ih)
        icicle.lineTo(ix - 0.4, seat + 6.5 + ih)
        icicle.closeSubpath()
        painter.setBrush(icicle_grad)
        painter.drawPath(icicle)

    # Короткие уютные ножки и пухлые валенки, мило болтающиеся под краем карточки.
    # Дальше двигается только сам Дед Мороз: снег и тень уже нарисованы.
    hopped = bool(lift) or bool(tilt)
    if hopped:
        painter.save()
        painter.translate(cx, seat)
        painter.rotate(tilt)
        painter.translate(-cx, -seat)
        painter.translate(0.0, -lift)
    swing_left = math.sin(phase * 1.9) * 2.6
    swing_right = math.sin(phase * 1.9 + 0.85) * 2.6
    for hip_x, ankle_x in (
        (cx - 14.0, cx - 15.5 + swing_left),
        (cx + 14.0, cx + 15.5 + swing_right),
    ):
        leg_grad = QLinearGradient(hip_x - 7.0, seat, hip_x + 7.0, seat + 28.0)
        leg_grad.setColorAt(0.0, pal["red"])
        leg_grad.setColorAt(0.6, pal["red_dark"])
        leg_grad.setColorAt(1.0, pal["red_deep"])
        painter.setPen(QPen(leg_grad, 14.5, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(hip_x, seat + 3.0), QPointF(ankle_x, seat + 26.0))

    _draw_valenok(painter, cx - 16.0 + swing_left, seat + 36.5, 18.0, pal, scale_x=-1.0, tilt=-8.0 + swing_left * 1.2)
    _draw_valenok(painter, cx + 16.0 + swing_right, seat + 36.5, 18.0, pal, scale_x=1.0, tilt=8.0 + swing_right * 1.2)

    # Шуба уютного пухленького Деда Мороза.
    painter.save()
    painter.translate(0.0, breath)
    coat = QPainterPath()
    coat.moveTo(cx - 25.0, seat - 48.0)
    coat.cubicTo(cx - 36.0, seat - 34.0, cx - 38.0, seat - 12.0, cx - 33.0, seat + 1.0)
    coat.quadTo(cx, seat + 10.0, cx + 33.0, seat + 1.0)
    coat.cubicTo(cx + 38.0, seat - 12.0, cx + 36.0, seat - 34.0, cx + 25.0, seat - 48.0)
    coat.quadTo(cx, seat - 54.0, cx - 25.0, seat - 48.0)
    coat.closeSubpath()
    coat_grad = QLinearGradient(cx - 35.0, 0.0, cx + 35.0, 0.0)
    coat_grad.setColorAt(0.0, pal["red_dark"])
    coat_grad.setColorAt(0.30, pal["red"])
    coat_grad.setColorAt(0.50, pal["red_light"])
    coat_grad.setColorAt(0.72, pal["red"])
    coat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], 1.0))
    painter.setBrush(coat_grad)
    painter.drawPath(coat)

    # Тень от бороды и мягкие складки на шубе.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(105, 12, 12, 48))
    painter.drawEllipse(QPointF(cx, seat - 45.0), 18.0, 6.0)

    # Центральная планка, подол и воротник.
    painter.setBrush(pal["fur_shade"])
    trim = QPainterPath()
    trim.moveTo(cx - 5.2, seat - 46.0)
    trim.lineTo(cx + 5.2, seat - 46.0)
    trim.lineTo(cx + 7.2, seat + 3.0)
    trim.lineTo(cx - 7.2, seat + 3.0)
    trim.closeSubpath()
    painter.drawPath(trim)
    painter.setBrush(pal["fur"])
    trim_in = QPainterPath()
    trim_in.moveTo(cx - 4.3, seat - 46.0)
    trim_in.lineTo(cx + 4.3, seat - 46.0)
    trim_in.lineTo(cx + 6.0, seat + 3.0)
    trim_in.lineTo(cx - 6.0, seat + 3.0)
    trim_in.closeSubpath()
    painter.drawPath(trim_in)

    _draw_fluffy_band(painter, cx - 32.0, cx + 32.0, seat + 1.5, 9.0, 7, pal, arch=4.5)
    _draw_fluffy_band(painter, cx - 25.0, cx + 25.0, seat - 46.0, 8.5, 6, pal, arch=3.0)

    painter.save()
    painter.translate(cx, 0.0)
    _draw_ornate_belt(painter, 34.0, seat - 23.0, 15.5, pal, buckle_scale=1.12, arch=0.22)
    painter.restore()

    # Руки: со свитком или с фонариком.
    if ready:
        wave = math.sin(phase * 3.8) * 5.0
        left_hand = QPointF(cx - 43.0 + wave * 0.45, seat - 52.0 - wave * 0.45)
        right_hand = QPointF(cx + 42.0, seat - 20.0)
        ang_l = _draw_sleeve(painter, QPointF(cx - 24.0, seat - 42.0), QPointF(cx - 39.0, seat - 38.0), left_hand, u, pal, scale_w=1.22)
        ang_r = _draw_sleeve(painter, QPointF(cx + 24.0, seat - 42.0), QPointF(cx + 36.0, seat - 30.0), right_hand, u, pal, scale_w=1.22)

        # Кованый новогодний фонарик и тёплый отблеск на шубе и снегу.
        lantern_c = QPointF(right_hand.x() + 2.0, right_hand.y() + 17.0)
        pulse = 0.85 + 0.15 * math.sin(phase * 6.0)

        ambient = QRadialGradient(lantern_c, 40.0 * pulse)
        ambient.setColorAt(0.0, QColor(255, 226, 120, 75))
        ambient.setColorAt(0.55, QColor(255, 195, 85, 32))
        ambient.setColorAt(1.0, QColor(255, 195, 85, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(ambient)
        painter.drawEllipse(lantern_c, 40.0 * pulse, 40.0 * pulse)

        painter.setPen(QPen(pal["gold_dark"], 1.8))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(lantern_c.x(), lantern_c.y() - 10.5), 2.8, 2.8)
        painter.drawLine(right_hand, QPointF(lantern_c.x(), lantern_c.y() - 12.5))

        glow = QRadialGradient(lantern_c, 21.0 * pulse)
        glow.setColorAt(0.0, QColor(255, 236, 145, 210))
        glow.setColorAt(0.5, QColor(255, 198, 90, 95))
        glow.setColorAt(1.0, QColor(255, 198, 90, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(lantern_c, 21.0 * pulse, 21.0 * pulse)

        lgrad = QRadialGradient(lantern_c, 8.2)
        lgrad.setColorAt(0.0, QColor("#FFFFFF"))
        lgrad.setColorAt(0.55, QColor("#FFE885"))
        lgrad.setColorAt(1.0, QColor("#F5A623"))
        painter.setBrush(lgrad)
        painter.drawRoundedRect(QRectF(lantern_c.x() - 5.8, lantern_c.y() - 7.2, 11.6, 13.5), 2.5, 2.5)

        painter.setBrush(QColor("#FFF8E0"))
        painter.drawEllipse(QPointF(lantern_c.x(), lantern_c.y() + 0.5), 2.1, 3.5 * pulse)

        roof = QPainterPath()
        roof.moveTo(lantern_c.x() - 7.8, lantern_c.y() - 6.8)
        roof.lineTo(lantern_c.x(), lantern_c.y() - 12.0)
        roof.lineTo(lantern_c.x() + 7.8, lantern_c.y() - 6.8)
        roof.closeSubpath()
        painter.setBrush(pal["gold_dark"])
        painter.drawPath(roof)
        painter.drawRoundedRect(QRectF(lantern_c.x() - 6.8, lantern_c.y() + 5.8, 13.6, 2.8), 1.2, 1.2)
        painter.setPen(QPen(pal["gold_dark"], 1.0))
        painter.drawLine(QPointF(lantern_c.x(), lantern_c.y() - 6.8), QPointF(lantern_c.x(), lantern_c.y() + 5.8))

        _draw_mitten(painter, left_hand, 16.0, pal, thumb_dir=1.0, angle=ang_l, draw_cuff=False)
        _draw_mitten(painter, right_hand, 16.0, pal, thumb_dir=-1.0, angle=ang_r, draw_cuff=False)
    else:
        left_hand = QPointF(cx - 32.0, seat - 10.0)
        right_hand = QPointF(cx + 32.0, seat - 10.0)
        ang_l = _draw_sleeve(painter, QPointF(cx - 24.0, seat - 42.0), QPointF(cx - 33.0, seat - 25.0), left_hand, u, pal, scale_w=1.20)
        ang_r = _draw_sleeve(painter, QPointF(cx + 24.0, seat - 42.0), QPointF(cx + 33.0, seat - 25.0), right_hand, u, pal, scale_w=1.20)

        # Пергаментный свиток с ручками и сургучной печатью.
        scroll_r = QRectF(cx - 29.0, seat - 13.0, 58.0, 13.0)
        sgrad = QLinearGradient(0.0, scroll_r.top(), 0.0, scroll_r.bottom())
        sgrad.setColorAt(0.0, QColor("#FFFDF2"))
        sgrad.setColorAt(0.75, QColor("#F8E8C1"))
        sgrad.setColorAt(1.0, QColor("#DFC58F"))
        painter.setPen(QPen(QColor("#C2A06A"), 1.0))
        painter.setBrush(sgrad)
        painter.drawRoundedRect(scroll_r, 5.0, 5.0)

        painter.setPen(Qt.NoPen)
        painter.setBrush(pal["wood"])
        painter.drawRoundedRect(QRectF(scroll_r.left() - 2.8, scroll_r.top() - 1.5, 5.2, 16.0), 2.4, 2.4)
        painter.drawRoundedRect(QRectF(scroll_r.right() - 2.4, scroll_r.top() - 1.5, 5.2, 16.0), 2.4, 2.4)

        painter.setBrush(pal["red"])
        painter.drawRect(QRectF(cx - 2.6, scroll_r.top() - 0.4, 5.2, 13.8))
        painter.setBrush(pal["red_dark"])
        painter.drawEllipse(QPointF(cx, seat - 6.5), 4.6, 4.6)
        painter.setBrush(pal["gold"])
        painter.drawEllipse(QPointF(cx, seat - 6.5), 2.4, 2.4)

        _draw_mitten(painter, left_hand, 15.0, pal, thumb_dir=1.0, angle=ang_l, draw_cuff=False)
        _draw_mitten(painter, right_hand, 15.0, pal, thumb_dir=-1.0, angle=ang_r, draw_cuff=False)

    # Крупная добрая голова.
    _draw_santa_head(
        painter,
        QPointF(cx, head_y),
        head_u,
        phase,
        pal,
        pom_sway=math.sin(phase * 1.4) * 2.4,
        look_down=not ready,
    )
    painter.restore()
    if hopped:
        painter.restore()


