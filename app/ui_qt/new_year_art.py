"""Общая векторная графика для новогодних и зимних элементов интерфейса.

Модуль объединяет отрисовку Деда Мороза, снеговика, снежинок и звёздочек,
чтобы украшения на главной странице, в окне тестирования, на карточке
ученика и на экране результата выглядели в едином стиле и адаптировались
под светлую и вечернюю зимнюю тему.
"""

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

from app.ui_qt.theme import Theme


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _blink_factor(phase: float, period: float = 4.6) -> float:
    """Возвращает 1.0 при открытых глазах и 0.15 в момент короткого моргания."""
    local = math.fmod(max(0.0, phase), period)
    if period - 0.18 < local < period - 0.04:
        return 0.15
    return 1.0


def draw_sparkle_star(
    painter: QPainter,
    center: QPointF,
    outer: float,
    inner: float,
    color: QColor,
    *,
    points: int = 5,
    glow: bool = True,
    rotation: float = 0.0,
) -> None:
    """Рисует гранёную звезду с мягким свечением и внутренним бликом."""
    painter.save()
    if glow:
        halo = QRadialGradient(center, outer * 2.6)
        glow_center = QColor(color)
        glow_center.setAlpha(165)
        glow_mid = QColor(color)
        glow_mid.setAlpha(55)
        glow_edge = QColor(color)
        glow_edge.setAlpha(0)
        halo.setColorAt(0.0, glow_center)
        halo.setColorAt(0.45, glow_mid)
        halo.setColorAt(1.0, glow_edge)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, outer * 2.6, outer * 2.6)

    total = max(4, points * 2)
    vertices: list[QPointF] = []
    for index in range(total):
        angle = -math.pi / 2.0 + rotation + index * math.pi / points
        radius = outer if index % 2 == 0 else inner
        vertices.append(
            QPointF(
                center.x() + math.cos(angle) * radius,
                center.y() + math.sin(angle) * radius,
            )
        )

    poly = QPolygonF(vertices)
    path = QPainterPath()
    path.addPolygon(poly)
    path.closeSubpath()

    star_grad = QRadialGradient(
        QPointF(center.x() - outer * 0.18, center.y() - outer * 0.22),
        outer * 1.15,
    )
    star_grad.setColorAt(0.0, color.lighter(135))
    star_grad.setColorAt(0.55, color)
    star_grad.setColorAt(1.0, color.darker(122))
    painter.setBrush(star_grad)
    painter.setPen(QPen(QColor(255, 255, 255, 175), max(0.65, outer * 0.08)))
    painter.drawPath(path)

    # Лёгкая огранка лучей для объёма (при заметном размере).
    if outer >= 2.8 and len(vertices) >= 6:
        painter.setPen(Qt.NoPen)
        facet_col = QColor(255, 255, 255, 75)
        shade_col = QColor(color.darker(145))
        shade_col.setAlpha(65)
        for idx in range(0, len(vertices), 2):
            tip = vertices[idx]
            prev_v = vertices[(idx - 1) % len(vertices)]
            next_v = vertices[(idx + 1) % len(vertices)]
            facet_l = QPainterPath()
            facet_l.moveTo(center)
            facet_l.lineTo(prev_v)
            facet_l.lineTo(tip)
            facet_l.closeSubpath()
            painter.setBrush(facet_col)
            painter.drawPath(facet_l)

            facet_r = QPainterPath()
            facet_r.moveTo(center)
            facet_r.lineTo(tip)
            facet_r.lineTo(next_v)
            facet_r.closeSubpath()
            painter.setBrush(shade_col)
            painter.drawPath(facet_r)

    painter.restore()


def draw_snowflake(
    painter: QPainter,
    center: QPointF,
    radius: float,
    color: QColor,
    *,
    angle: float = 0.0,
    line_width: float | None = None,
) -> None:
    """Рисует шестилучевую резную снежинку."""
    painter.save()
    painter.translate(center)
    painter.rotate(math.degrees(angle))
    width = line_width if line_width is not None else max(0.9, radius * 0.20)
    painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
    for index in range(6):
        ray_angle = index * math.pi / 3.0
        cos_a = math.cos(ray_angle)
        sin_a = math.sin(ray_angle)
        painter.drawLine(
            QPointF(0.0, 0.0),
            QPointF(cos_a * radius, sin_a * radius),
        )
        if radius >= 3.0:
            branch_start = radius * 0.56
            branch_len = radius * 0.34
            for side in (-0.58, 0.58):
                bx = cos_a * branch_start
                by = sin_a * branch_start
                painter.drawLine(
                    QPointF(bx, by),
                    QPointF(
                        bx + math.cos(ray_angle + side) * branch_len,
                        by + math.sin(ray_angle + side) * branch_len,
                    ),
                )
        if radius >= 5.0:
            inner_start = radius * 0.30
            inner_len = radius * 0.20
            for side in (-0.62, 0.62):
                bx = cos_a * inner_start
                by = sin_a * inner_start
                painter.drawLine(
                    QPointF(bx, by),
                    QPointF(
                        bx + math.cos(ray_angle + side) * inner_len,
                        by + math.sin(ray_angle + side) * inner_len,
                    ),
                )
    if radius >= 4.2:
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(0.0, 0.0), max(0.8, radius * 0.12), max(0.8, radius * 0.12))
    painter.restore()


def _santa_palette() -> dict[str, QColor]:
    dark = Theme.is_dark()
    return {
        "red": QColor("#D62F2F"),
        "red_dark": QColor("#8F1616"),
        "red_deep": QColor("#690E0E"),
        "red_light": QColor("#F25252"),
        "fur": QColor("#FFFFFF"),
        "fur_mid": QColor("#EEF5FC"),
        "fur_shade": QColor("#D0E1F4") if not dark else QColor("#C6DAF0"),
        "skin": QColor("#FAD8B6"),
        "skin_shade": QColor("#E7B48A"),
        "nose": QColor("#E8836B"),
        "nose_light": QColor("#FFAC96"),
        "boot": QColor("#561212"),
        "boot_light": QColor("#7C2222"),
        "boot_sole": QColor("#320808"),
        "belt": QColor("#4A0D0D"),
        "gold": QColor("#F4CA4E"),
        "gold_light": QColor("#FFE896"),
        "gold_dark": QColor("#B98419"),
        "wood": QColor("#825226"),
        "wood_light": QColor("#B77F48"),
        "wood_dark": QColor("#593514"),
        "sack": QColor("#A67042"),
        "sack_light": QColor("#C89258"),
        "sack_dark": QColor("#744720"),
        "sack_stitch": QColor("#563313"),
        "coal": QColor("#2C2735"),
        "cheek": QColor(238, 118, 108, 130),
        "outline": QColor(255, 255, 255, 48) if dark else QColor(65, 18, 18, 42),
        "shadow": QColor(12, 24, 48, 52) if dark else QColor(28, 52, 92, 36),
    }


def _draw_fluffy_band(
    painter: QPainter,
    x0: float,
    x1: float,
    cy: float,
    thickness: float,
    puffs: int,
    pal: dict[str, QColor],
    *,
    arch: float = 0.0,
) -> None:
    """Рисует мягкую меховую опушку плавным волнистым контуром с тенью."""
    puffs = max(3, puffs)
    span = x1 - x0
    half_t = thickness * 0.50
    wave = thickness * 0.16

    def _y_at(t: float) -> float:
        return cy + math.sin(math.pi * t) * arch

    path = QPainterPath()
    path.moveTo(x0, _y_at(0.0) - half_t * 0.72)
    # Верхняя волнистая кромка.
    for idx in range(puffs):
        t0 = idx / float(puffs)
        t1 = (idx + 1) / float(puffs)
        tm = (t0 + t1) * 0.5
        xm = x0 + span * tm
        x_next = x0 + span * t1
        ym = _y_at(tm) - half_t - wave
        yn = _y_at(t1) - half_t * 0.78
        path.quadTo(xm, ym, x_next, yn)
    # Правый скруглённый край.
    path.quadTo(x1 + half_t * 0.48, _y_at(1.0), x1, _y_at(1.0) + half_t * 0.78)
    # Нижняя волнистая кромка.
    for idx in range(puffs - 1, -1, -1):
        t0 = idx / float(puffs)
        t1 = (idx + 1) / float(puffs)
        tm = (t0 + t1) * 0.5
        xm = x0 + span * tm
        x_prev = x0 + span * t0
        ym = _y_at(tm) + half_t + wave
        yp = _y_at(t0) + half_t * 0.78
        path.quadTo(xm, ym, x_prev, yp)
    # Левый скруглённый край.
    path.quadTo(x0 - half_t * 0.48, _y_at(0.0), x0, _y_at(0.0) - half_t * 0.72)
    path.closeSubpath()

    painter.save()
    painter.setPen(Qt.NoPen)
    # Мягкая нижняя тень меха.
    painter.save()
    painter.translate(0.0, thickness * 0.14)
    painter.setBrush(pal["fur_shade"])
    painter.drawPath(path)
    painter.restore()

    # Основной пушистый слой с переходом цвета.
    grad = QLinearGradient(0.0, cy - half_t - wave, 0.0, cy + half_t + abs(arch) + wave)
    grad.setColorAt(0.0, pal["fur"])
    grad.setColorAt(0.68, pal["fur"])
    grad.setColorAt(1.0, pal.get("fur_mid", pal["fur_shade"]))
    painter.setBrush(grad)
    painter.drawPath(path)
    painter.restore()


def _draw_sleeve(
    painter: QPainter,
    shoulder: QPointF,
    elbow: QPointF,
    wrist: QPointF,
    u: float,
    pal: dict[str, QColor],
    *,
    scale_w: float = 1.0,
) -> float:
    """Рисует объёмный рукав шубы с мягким перегибом и меховым отворотом.

    Возвращает угол (в градусах) для ориентации варежки от запястья.
    """
    painter.save()
    w = 0.44 * u * scale_w
    painter.setPen(QPen(pal["red_dark"], w * 1.15, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    path = QPainterPath()
    path.moveTo(shoulder)
    path.quadTo(elbow, wrist)
    painter.drawPath(path)

    painter.setPen(QPen(pal["red"], w * 0.96, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPath(path)

    # Лёгкий верхний блик по рукаву.
    painter.setPen(QPen(pal["red_light"], max(0.8, w * 0.34), Qt.SolidLine, Qt.RoundCap))
    hi = QPainterPath()
    hi.moveTo(shoulder.x(), shoulder.y() - w * 0.18)
    hi.quadTo(elbow.x(), elbow.y() - w * 0.18, wrist.x(), wrist.y() - w * 0.14)
    painter.drawPath(hi)

    # Меховой отворот на запястье.
    dx = wrist.x() - elbow.x()
    dy = wrist.y() - elbow.y()
    angle = math.degrees(math.atan2(dy, dx))
    painter.translate(wrist)
    painter.rotate(angle + 90.0)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur_shade"])
    painter.drawRoundedRect(
        QRectF(-0.34 * u * scale_w, -0.14 * u * scale_w, 0.68 * u * scale_w, 0.30 * u * scale_w),
        0.14 * u * scale_w,
        0.14 * u * scale_w,
    )
    painter.setBrush(pal["fur"])
    painter.drawRoundedRect(
        QRectF(-0.34 * u * scale_w, -0.18 * u * scale_w, 0.68 * u * scale_w, 0.25 * u * scale_w),
        0.12 * u * scale_w,
        0.12 * u * scale_w,
    )
    painter.restore()
    return angle - 90.0


def _draw_mitten(
    painter: QPainter,
    center: QPointF,
    u: float,
    pal: dict[str, QColor],
    *,
    thumb_dir: float = 1.0,
    angle: float = 0.0,
    draw_cuff: bool = True,
) -> None:
    """Объёмная варежка с пушистой белой опушкой и бликом."""
    painter.save()
    painter.translate(center)
    if angle:
        painter.rotate(angle)
    painter.setPen(Qt.NoPen)

    if draw_cuff:
        # Опушка с лёгкой тенью.
        painter.setBrush(pal["fur_shade"])
        painter.drawRoundedRect(
            QRectF(-0.35 * u, -0.32 * u, 0.70 * u, 0.28 * u),
            0.13 * u,
            0.13 * u,
        )
        painter.setBrush(pal["fur"])
        painter.drawRoundedRect(
            QRectF(-0.34 * u, -0.36 * u, 0.68 * u, 0.24 * u),
            0.12 * u,
            0.12 * u,
        )
        offset_y = 0.08 * u
    else:
        offset_y = 0.20 * u

    # Основная часть варежки с градиентом.
    grad = QRadialGradient(QPointF(-0.08 * u, offset_y - 0.10 * u), 0.42 * u)
    grad.setColorAt(0.0, pal["red_light"])
    grad.setColorAt(0.65, pal["red"])
    grad.setColorAt(1.0, pal["red_dark"])
    painter.setBrush(grad)
    painter.drawEllipse(QPointF(0.0, offset_y), 0.30 * u, 0.31 * u)
    painter.drawEllipse(
        QPointF(thumb_dir * 0.24 * u, offset_y - 0.08 * u), 0.14 * u, 0.11 * u
    )

    # Мягкий блик.
    painter.setBrush(QColor(255, 255, 255, 65))
    painter.drawEllipse(QPointF(-0.08 * u, offset_y - 0.06 * u), 0.11 * u, 0.09 * u)
    painter.restore()


def _draw_valenok(
    painter: QPainter,
    cx: float,
    bottom_y: float,
    u: float,
    pal: dict[str, QColor],
    *,
    scale_x: float = 1.0,
    tilt: float = 0.0,
) -> None:
    """Скульптурный валенок с округлым носком, подошвой и пушистым отворотом."""
    painter.save()
    painter.translate(cx, bottom_y)
    painter.rotate(tilt)
    painter.scale(scale_x, 1.0)
    painter.setPen(Qt.NoPen)

    # Рифлёная подошва.
    painter.setBrush(pal["boot_sole"])
    painter.drawRoundedRect(QRectF(-0.46 * u, -0.24 * u, 1.04 * u, 0.32 * u), 0.15 * u, 0.15 * u)

    # Голенище и округлый носок.
    boot = QPainterPath()
    boot.moveTo(-0.38 * u, -1.12 * u)
    boot.lineTo(0.36 * u, -1.12 * u)
    boot.quadTo(0.38 * u, -0.64 * u, 0.48 * u, -0.46 * u)
    boot.cubicTo(0.62 * u, -0.36 * u, 0.62 * u, -0.10 * u, 0.42 * u, -0.10 * u)
    boot.lineTo(-0.34 * u, -0.10 * u)
    boot.quadTo(-0.44 * u, -0.12 * u, -0.42 * u, -0.44 * u)
    boot.closeSubpath()

    bgrad = QLinearGradient(-0.42 * u, -1.1 * u, 0.56 * u, -0.1 * u)
    bgrad.setColorAt(0.0, pal["boot_light"])
    bgrad.setColorAt(0.55, pal["boot"])
    bgrad.setColorAt(1.0, pal["boot_sole"])
    painter.setBrush(bgrad)
    painter.drawPath(boot)

    # Блик на носке валенка.
    painter.setBrush(QColor(255, 255, 255, 45))
    painter.drawEllipse(QPointF(0.28 * u, -0.30 * u), 0.15 * u, 0.08 * u)

    # Меховой отворот.
    _draw_fluffy_band(painter, -0.38 * u, 0.36 * u, -1.12 * u, 0.28 * u, 4, pal)
    painter.restore()


def _draw_ornate_belt(
    painter: QPainter,
    half_w: float,
    y: float,
    u: float,
    pal: dict[str, QColor],
    *,
    buckle_scale: float = 1.0,
    arch: float = 0.16,
) -> None:
    """Ремень с лёгким изгибом по объёму туловища и гранёной золотой пряжкой."""
    painter.save()
    painter.setPen(Qt.NoPen)

    # Тень под ремнём.
    belt = QPainterPath()
    h = 0.50 * u
    drop = arch * u
    belt.moveTo(-half_w, y)
    belt.quadTo(0.0, y + drop, half_w, y)
    belt.lineTo(half_w, y + h)
    belt.quadTo(0.0, y + h + drop, -half_w, y + h)
    belt.closeSubpath()

    painter.setBrush(QColor(35, 6, 6, 65))
    painter.save()
    painter.translate(0.0, 0.10 * u)
    painter.drawPath(belt)
    painter.restore()

    bgrad = QLinearGradient(-half_w, 0.0, half_w, 0.0)
    bgrad.setColorAt(0.0, pal["boot_sole"])
    bgrad.setColorAt(0.5, pal["belt"])
    bgrad.setColorAt(1.0, pal["boot_sole"])
    painter.setBrush(bgrad)
    painter.drawPath(belt)

    # Золотая пряжка с объёмным переливом.
    bw = 0.72 * u * buckle_scale
    bh = 0.74 * u * buckle_scale
    by = y + (h - bh) * 0.5 + drop * 0.5
    ggrad = QLinearGradient(-bw * 0.5, by, bw * 0.5, by + bh)
    ggrad.setColorAt(0.0, pal["gold_light"])
    ggrad.setColorAt(0.5, pal["gold"])
    ggrad.setColorAt(1.0, pal["gold_dark"])
    painter.setBrush(ggrad)
    painter.drawRoundedRect(QRectF(-bw * 0.5, by, bw, bh), 0.14 * u, 0.14 * u)

    inner_w = bw * 0.44
    inner_h = bh * 0.48
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(
        QRectF(-inner_w * 0.5, by + (bh - inner_h) * 0.5, inner_w, inner_h),
        0.06 * u,
        0.06 * u,
    )
    # Язычок пряжки.
    painter.setBrush(pal["gold_light"])
    painter.drawRoundedRect(
        QRectF(-0.04 * u, by + bh * 0.44, bw * 0.34, 0.09 * u),
        0.04 * u,
        0.04 * u,
    )
    painter.restore()


def _draw_magic_staff(
    painter: QPainter,
    bottom: QPointF,
    top: QPointF,
    u: float,
    phase: float,
    pal: dict[str, QColor],
) -> None:
    """Резной посох со спиральной лентой и кристаллической звездой."""
    painter.save()
    dx = top.x() - bottom.x()
    dy = top.y() - bottom.y()
    length = math.hypot(dx, dy)
    if length < 1.0:
        painter.restore()
        return

    # Ствол посоха.
    painter.setPen(QPen(pal["wood_dark"], max(1.6, 0.24 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(bottom, top)
    painter.setPen(QPen(pal["wood_light"], max(1.0, 0.12 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(
        QPointF(bottom.x() - 0.03 * u, bottom.y()),
        QPointF(top.x() - 0.03 * u, top.y()),
    )

    # Спиральная золотисто-ледяная обмотка вдоль верхней трети посоха.
    painter.setPen(QPen(pal["gold"], max(0.8, 0.07 * u), Qt.SolidLine, Qt.RoundCap))
    for seg in range(5):
        t0 = 0.62 + seg * 0.065
        t1 = t0 + 0.038
        p0 = QPointF(bottom.x() + dx * t0 - 0.09 * u, bottom.y() + dy * t0)
        p1 = QPointF(bottom.x() + dx * t1 + 0.09 * u, bottom.y() + dy * t1)
        painter.drawLine(p0, p1)

    # Золотой набалдашник под звездой.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["gold_dark"])
    painter.drawEllipse(QPointF(top.x(), top.y() + 0.42 * u), 0.22 * u, 0.14 * u)
    painter.setBrush(pal["gold_light"])
    painter.drawEllipse(QPointF(top.x(), top.y() + 0.36 * u), 0.18 * u, 0.10 * u)

    draw_sparkle_star(
        painter,
        top,
        0.58 * u,
        0.25 * u,
        pal["gold"],
        points=6,
        glow=True,
        rotation=phase * 0.6,
    )
    painter.restore()


def _draw_santa_head(
    painter: QPainter,
    head_c: QPointF,
    u: float,
    phase: float,
    pal: dict[str, QColor],
    *,
    pom_sway: float = 0.0,
    look_down: bool = False,
    beard_grow: float = 0.0,
) -> None:
    """Голова Деда Мороза: кудрявая борода, усы, улыбка, живые глаза и шапка.

    ``beard_grow`` (0..1) удлиняет и слегка расширяет бороду: у Деда Мороза
    на главной она должна быть пышнее, чем у коротко стриженного Санты.
    """
    head_r = 1.16 * u
    painter.setPen(Qt.NoPen)

    # Мягкие белые пряди у висков, встроенные в контур бороды.
    painter.setBrush(pal["fur_shade"])
    painter.drawEllipse(QPointF(head_c.x() - 1.06 * u, head_c.y() - 0.36 * u), 0.25 * u, 0.36 * u)
    painter.drawEllipse(QPointF(head_c.x() + 1.06 * u, head_c.y() - 0.36 * u), 0.25 * u, 0.36 * u)
    painter.setBrush(pal["fur"])
    painter.drawEllipse(QPointF(head_c.x() - 1.02 * u, head_c.y() - 0.40 * u), 0.21 * u, 0.30 * u)
    painter.drawEllipse(QPointF(head_c.x() + 1.02 * u, head_c.y() - 0.40 * u), 0.21 * u, 0.30 * u)

    # Основа лица с мягким светотеневым переходом и тенью от опушки шапки.
    face_grad = QRadialGradient(
        QPointF(head_c.x() - 0.22 * u, head_c.y() - 0.22 * u), head_r * 1.28
    )
    face_grad.setColorAt(0.0, pal["skin"])
    face_grad.setColorAt(0.75, pal["skin"])
    face_grad.setColorAt(1.0, pal["skin_shade"])
    painter.setBrush(face_grad)
    painter.drawEllipse(head_c, head_r, head_r)

    # Тёплая тень под опушкой шапки на лбу.
    painter.save()
    face_clip = QPainterPath()
    face_clip.addEllipse(head_c, head_r, head_r)
    painter.setClipPath(face_clip)
    painter.setBrush(QColor(186, 122, 88, 68))
    painter.drawEllipse(QPointF(head_c.x(), head_c.y() - 0.92 * u), 1.28 * u, 0.36 * u)
    painter.restore()

    # Многослойная кудрявая борода с объёмными завитками. При
    # ``beard_grow > 0`` борода вытягивается вниз и слегка вширь, а точка
    # крепления у щёк остаётся на месте; при нуле всё как раньше.
    bx_s = 1.0 + 0.14 * beard_grow
    by_s = 1.0 + 0.36 * beard_grow

    def _beard_cloud(scale: float, dy: float) -> QPainterPath:
        sx = bx_s * scale
        sy = by_s * scale
        top = head_c.y() - 0.04 * u + dy
        p = QPainterPath()
        p.moveTo(head_c.x() - 1.12 * u * sx, top)
        p.cubicTo(
            head_c.x() - 1.54 * u * sx, top + 0.54 * u * sy,
            head_c.x() - 1.38 * u * sx, top + 1.20 * u * sy,
            head_c.x() - 0.78 * u * sx, top + 1.48 * u * sy,
        )
        p.quadTo(
            head_c.x() - 0.42 * u * sx, top + 1.76 * u * sy,
            head_c.x(), top + 1.70 * u * sy,
        )
        p.quadTo(
            head_c.x() + 0.42 * u * sx, top + 1.76 * u * sy,
            head_c.x() + 0.78 * u * sx, top + 1.48 * u * sy,
        )
        p.cubicTo(
            head_c.x() + 1.38 * u * sx, top + 1.20 * u * sy,
            head_c.x() + 1.54 * u * sx, top + 0.54 * u * sy,
            head_c.x() + 1.12 * u * sx, top,
        )
        p.quadTo(
            head_c.x(), top + 0.28 * u * sy,
            head_c.x() - 1.12 * u * sx, top,
        )
        p.closeSubpath()
        return p

    painter.setBrush(pal["fur_shade"])
    painter.drawPath(_beard_cloud(1.04, 0.08 * u))

    beard_grad = QRadialGradient(
        QPointF(head_c.x() - 0.18 * u, head_c.y() + 0.45 * by_s * u),
        1.75 * u * max(bx_s, by_s),
    )
    beard_grad.setColorAt(0.0, pal["fur"])
    beard_grad.setColorAt(0.72, pal["fur_mid"])
    beard_grad.setColorAt(1.0, pal["fur_shade"])
    painter.setBrush(beard_grad)
    painter.drawPath(_beard_cloud(0.96, 0.02 * u))

    # Мягкие локоны внутри бороды для живости фактуры.
    curls = [
        (-0.92, 0.44, 0.34, 0.28),
        (0.92, 0.44, 0.34, 0.28),
        (-0.56, 1.00, 0.38, 0.31),
        (0.56, 1.00, 0.38, 0.31),
        (0.0, 1.20, 0.44, 0.34),
    ]
    if beard_grow > 0.3:
        curls.extend(
            [
                (-0.32, 1.52, 0.40, 0.32),
                (0.32, 1.52, 0.40, 0.32),
            ]
        )
    painter.setBrush(pal["fur"])
    for sx, sy, rx, ry in curls:
        painter.drawEllipse(
            QPointF(
                head_c.x() + sx * bx_s * u,
                head_c.y() + sy * by_s * u,
            ),
            rx * u,
            ry * u,
        )

    painter.setPen(QPen(QColor(186, 208, 232, 130), max(0.65, 0.045 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    for side in (-1.0, 1.0):
        curl = QPainterPath()
        curl.moveTo(
            head_c.x() + side * 0.72 * bx_s * u,
            head_c.y() + 0.48 * by_s * u,
        )
        curl.quadTo(
            head_c.x() + side * 0.88 * bx_s * u,
            head_c.y() + 0.92 * by_s * u,
            head_c.x() + side * 0.42 * bx_s * u,
            head_c.y() + 1.24 * by_s * u,
        )
        painter.drawPath(curl)

    # Добрый рот-улыбка под усами.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#D96B6B"))
    painter.drawEllipse(QPointF(head_c.x(), head_c.y() + 0.24 * u), 0.19 * u, 0.12 * u)

    # Тёплый румянец.
    painter.setBrush(pal["cheek"])
    painter.drawEllipse(QPointF(head_c.x() - 0.58 * u, head_c.y() - 0.05 * u), 0.26 * u, 0.17 * u)
    painter.drawEllipse(QPointF(head_c.x() + 0.58 * u, head_c.y() - 0.05 * u), 0.26 * u, 0.17 * u)

    # Глаза: при моргании — весёлая дуга вместо сплющенной точки.
    eye_y = head_c.y() - (0.30 if look_down else 0.38) * u
    blink = _blink_factor(phase)
    if blink < 0.5:
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(pal["coal"], max(1.0, 0.09 * u), Qt.SolidLine, Qt.RoundCap))
        for sx in (-0.38 * u, 0.38 * u):
            arc = QPainterPath()
            arc.moveTo(head_c.x() + sx - 0.12 * u, eye_y + 0.02 * u)
            arc.quadTo(head_c.x() + sx, eye_y - 0.10 * u, head_c.x() + sx + 0.12 * u, eye_y + 0.02 * u)
            painter.drawPath(arc)
    else:
        painter.setPen(Qt.NoPen)
        painter.setBrush(pal["coal"])
        for sx in (-0.38 * u, 0.38 * u):
            painter.drawEllipse(QPointF(head_c.x() + sx, eye_y), 0.115 * u, 0.135 * u)
            painter.setBrush(QColor(255, 255, 255, 235))
            painter.drawEllipse(
                QPointF(head_c.x() + sx - 0.035 * u, eye_y - 0.045 * u),
                0.042 * u,
                0.042 * u,
            )
            painter.drawEllipse(
                QPointF(head_c.x() + sx + 0.035 * u, eye_y + 0.04 * u),
                0.020 * u,
                0.020 * u,
            )
            painter.setBrush(pal["coal"])

    # Пышные изогнутые брови.
    painter.setPen(Qt.NoPen)
    for side in (-1.0, 1.0):
        brow = QPainterPath()
        bx = head_c.x() + side * 0.38 * u
        by = eye_y - 0.25 * u
        brow.moveTo(bx - side * 0.24 * u, by + 0.05 * u)
        brow.quadTo(bx, by - 0.14 * u, bx + side * 0.24 * u, by - 0.02 * u)
        brow.quadTo(bx, by + 0.04 * u, bx - side * 0.24 * u, by + 0.05 * u)
        brow.closeSubpath()
        painter.setBrush(pal["fur_shade"])
        painter.drawPath(brow)
        painter.save()
        painter.translate(0.0, -0.04 * u)
        painter.setBrush(pal["fur"])
        painter.drawPath(brow)
        painter.restore()

    # Пышные подкрученные усы с лёгкой тенью.
    for side in (-1.0, 1.0):
        stache = QPainterPath()
        stache.moveTo(head_c.x(), head_c.y() - 0.02 * u)
        stache.cubicTo(
            head_c.x() + side * 0.24 * u, head_c.y() - 0.14 * u,
            head_c.x() + side * 0.64 * u, head_c.y() - 0.02 * u,
            head_c.x() + side * 0.74 * u, head_c.y() + 0.14 * u,
        )
        stache.cubicTo(
            head_c.x() + side * 0.54 * u, head_c.y() + 0.26 * u,
            head_c.x() + side * 0.18 * u, head_c.y() + 0.20 * u,
            head_c.x(), head_c.y() + 0.12 * u,
        )
        stache.closeSubpath()
        painter.setBrush(pal["fur_shade"])
        painter.save()
        painter.translate(0.0, 0.05 * u)
        painter.drawPath(stache)
        painter.restore()
        painter.setBrush(pal["fur"])
        painter.drawPath(stache)

    # Румяный нос с бликом.
    nose_c = QPointF(head_c.x(), head_c.y() - 0.13 * u)
    nose_grad = QRadialGradient(QPointF(nose_c.x() - 0.05 * u, nose_c.y() - 0.05 * u), 0.24 * u)
    nose_grad.setColorAt(0.0, pal["nose_light"])
    nose_grad.setColorAt(1.0, pal["nose"])
    painter.setBrush(nose_grad)
    painter.drawEllipse(nose_c, 0.21 * u, 0.17 * u)
    painter.setBrush(QColor(255, 255, 255, 165))
    painter.drawEllipse(QPointF(nose_c.x() - 0.06 * u, nose_c.y() - 0.05 * u), 0.055 * u, 0.04 * u)

    # Шапка с мягкой складкой, бархатным бликом и пушистой опушкой.
    hat = QPainterPath()
    hat.moveTo(head_c.x() - 1.18 * u, head_c.y() - 0.84 * u)
    hat.cubicTo(
        head_c.x() - 1.24 * u,
        head_c.y() - 2.22 * u,
        head_c.x() + 0.18 * u,
        head_c.y() - 2.40 * u,
        head_c.x() + 1.10 * u + pom_sway,
        head_c.y() - 1.56 * u,
    )
    hat.quadTo(
        head_c.x() + 0.86 * u,
        head_c.y() - 1.08 * u,
        head_c.x() + 1.14 * u,
        head_c.y() - 0.84 * u,
    )
    hat.closeSubpath()
    hat_grad = QLinearGradient(
        head_c.x() - 1.1 * u, head_c.y() - 2.25 * u, head_c.x() + 1.1 * u, head_c.y() - 0.85 * u
    )
    hat_grad.setColorAt(0.0, pal["red_light"])
    hat_grad.setColorAt(0.55, pal["red"])
    hat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setBrush(hat_grad)
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.drawPath(hat)

    # Мягкий бархатный блик по верху шапки и складка ткани.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(255, 210, 210, 85), max(0.8, 0.10 * u), Qt.SolidLine, Qt.RoundCap))
    sheen = QPainterPath()
    sheen.moveTo(head_c.x() - 0.90 * u, head_c.y() - 1.48 * u)
    sheen.quadTo(head_c.x() - 0.35 * u, head_c.y() - 2.10 * u, head_c.x() + 0.42 * u, head_c.y() - 1.92 * u)
    painter.drawPath(sheen)

    painter.setPen(QPen(pal["red_deep"], max(0.7, 0.06 * u), Qt.SolidLine, Qt.RoundCap))
    fold = QPainterPath()
    fold.moveTo(head_c.x() + 0.12 * u, head_c.y() - 1.72 * u)
    fold.quadTo(head_c.x() + 0.56 * u, head_c.y() - 1.35 * u, head_c.x() + 0.88 * u, head_c.y() - 1.15 * u)
    painter.drawPath(fold)

    # Пушистая меховая опушка шапки.
    _draw_fluffy_band(
        painter,
        head_c.x() - 1.18 * u,
        head_c.x() + 1.18 * u,
        head_c.y() - 0.90 * u,
        0.48 * u,
        6,
        pal,
        arch=-0.10 * u,
    )

    # Пышный помпон с градиентом.
    pom_c = QPointF(head_c.x() + 1.14 * u + pom_sway, head_c.y() - 1.56 * u)
    painter.setPen(Qt.NoPen)
    pom_grad = QRadialGradient(QPointF(pom_c.x() - 0.10 * u, pom_c.y() - 0.10 * u), 0.42 * u)
    pom_grad.setColorAt(0.0, pal["fur"])
    pom_grad.setColorAt(0.68, pal["fur_mid"])
    pom_grad.setColorAt(1.0, pal["fur_shade"])
    painter.setBrush(pom_grad)
    painter.drawEllipse(pom_c, 0.36 * u, 0.36 * u)


def _draw_gift_box(
    painter: QPainter,
    box: QRectF,
    u: float,
    pal: dict[str, QColor],
    *,
    star_top: bool = True,
) -> None:
    """Объёмная подарочная коробка с крышкой, шёлковой лентой и двойным бантом."""
    painter.save()
    painter.setPen(Qt.NoPen)

    # Основа коробки с градиентом.
    box_grad = QLinearGradient(box.left(), box.top(), box.right(), box.bottom())
    box_grad.setColorAt(0.0, QColor("#4A9BFF"))
    box_grad.setColorAt(1.0, QColor("#1D5EC4"))
    painter.setBrush(box_grad)
    painter.drawRoundedRect(box, 0.20 * u, 0.20 * u)

    # Крышка коробки чуть шире основания + тень под ней.
    lid = QRectF(box.left() - 0.09 * u, box.top() - 0.06 * u, box.width() + 0.18 * u, box.height() * 0.26)
    painter.setBrush(QColor(15, 45, 100, 75))
    painter.drawRect(QRectF(box.left(), lid.bottom(), box.width(), 0.12 * u))
    painter.setBrush(QColor("#5FA8FF"))
    painter.drawRoundedRect(lid, 0.14 * u, 0.14 * u)

    # Золотая лента.
    rib_grad = QLinearGradient(box.left(), box.top(), box.right(), box.bottom())
    rib_grad.setColorAt(0.0, pal["gold_light"])
    rib_grad.setColorAt(0.5, pal["gold"])
    rib_grad.setColorAt(1.0, pal["gold_dark"])
    painter.setBrush(rib_grad)
    painter.drawRect(QRectF(box.center().x() - 0.15 * u, lid.top(), 0.30 * u, box.height() + 0.06 * u))
    painter.drawRect(QRectF(box.left(), box.center().y() - 0.12 * u, box.width(), 0.26 * u))

    # Двойной бант сверху.
    cx = box.center().x()
    by = lid.top()
    for side in (-1.0, 1.0):
        loop = QPainterPath()
        loop.moveTo(cx, by)
        loop.cubicTo(
            cx + side * 0.45 * u, by - 0.42 * u,
            cx + side * 0.56 * u, by + 0.02 * u,
            cx, by + 0.05 * u,
        )
        loop.closeSubpath()
        painter.setBrush(pal["gold"])
        painter.drawPath(loop)
    painter.setBrush(pal["gold_light"])
    painter.drawEllipse(QPointF(cx, by + 0.02 * u), 0.12 * u, 0.10 * u)

    if star_top:
        draw_sparkle_star(
            painter,
            QPointF(cx, by - 0.36 * u),
            0.36 * u,
            0.15 * u,
            pal["gold"],
            glow=True,
        )
    painter.restore()


def _draw_open_sack(
    painter: QPainter,
    center: QPointF,
    half_w: float,
    half_h: float,
    pal: dict[str, QColor],
    fill: float = 0.0,
    tilt: float = -7.0,
) -> QPointF:
    """Открытый фактурный мешок: заплатка, снежинка, отворот и снежная горка внутри."""
    fill = _clamp(fill)
    painter.save()
    painter.translate(center)
    painter.rotate(tilt)

    # Полотно: широкое у днища, сужается к открытой горловине.
    body = QPainterPath()
    body.moveTo(-0.62 * half_w, -0.84 * half_h)
    body.cubicTo(
        -half_w * 1.24, -0.28 * half_h,
        -half_w * 1.14, half_h * 0.74,
        -half_w * 0.40, half_h * 0.96,
    )
    body.cubicTo(
        -half_w * 0.12, half_h * 1.08,
        half_w * 0.12, half_h * 1.08,
        half_w * 0.40, half_h * 0.96,
    )
    body.cubicTo(
        half_w * 1.14, half_h * 0.74,
        half_w * 1.24, -0.28 * half_h,
        0.62 * half_w, -0.84 * half_h,
    )
    body.quadTo(0.0, -0.66 * half_h, -0.62 * half_w, -0.84 * half_h)
    body.closeSubpath()
    grad = QLinearGradient(-half_w, -half_h, half_w, half_h)
    grad.setColorAt(0.0, pal["sack_light"])
    grad.setColorAt(0.55, pal["sack"])
    grad.setColorAt(1.0, pal["sack_dark"])
    painter.setPen(QPen(pal["sack_stitch"], max(0.7, half_h * 0.035)))
    painter.setBrush(grad)
    painter.drawPath(body)

    # Мягкие складки ткани и декоративная заплатка со снежинкой.
    painter.setPen(QPen(QColor(86, 51, 19, 105), max(0.6, half_h * 0.028)))
    painter.setBrush(Qt.NoBrush)
    for dx, bend in ((-0.38, -0.10), (0.30, 0.10)):
        fold = QPainterPath()
        fold.moveTo(dx * half_w, -0.48 * half_h)
        fold.quadTo(
            (dx + bend) * half_w,
            0.14 * half_h,
            (dx + bend * 0.6) * half_w,
            0.84 * half_h,
        )
        painter.drawPath(fold)

    # Снежинка-печать на мешке.
    draw_snowflake(
        painter,
        QPointF(-0.04 * half_w, 0.22 * half_h),
        min(half_w, half_h) * 0.34,
        QColor(255, 246, 224, 140),
        line_width=max(0.6, half_h * 0.032),
    )

    # Заплатка внизу сбоку с прошивкой.
    patch_r = QRectF(0.18 * half_w, 0.36 * half_h, 0.48 * half_w, 0.34 * half_h)
    painter.setBrush(QColor("#B9814C"))
    painter.setPen(QPen(pal["sack_stitch"], max(0.55, half_h * 0.022), Qt.DashLine))
    painter.drawRoundedRect(patch_r, 0.08 * half_w, 0.08 * half_w)

    # Горло: тёмный провал и снег внутри, горка растёт с наполнением.
    mouth_y = -0.84 * half_h
    mouth_rect = QRectF(
        -0.62 * half_w,
        mouth_y - 0.21 * half_h,
        1.24 * half_w,
        0.42 * half_h,
    )
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#3E230B"))
    painter.drawEllipse(mouth_rect)

    painter.save()
    clip = QPainterPath()
    clip.addEllipse(
        mouth_rect.adjusted(
            0.04 * half_w, 0.03 * half_h, -0.04 * half_w, -0.03 * half_h
        )
    )
    painter.setClipPath(clip)
    surface_y = mouth_y + 0.16 * half_h - 0.32 * half_h * fill
    snow_grad = QLinearGradient(0.0, surface_y - 0.06 * half_h, 0.0, surface_y + 0.35 * half_h)
    snow_grad.setColorAt(0.0, QColor("#FFFFFF"))
    snow_grad.setColorAt(1.0, QColor("#CFE3FA"))
    painter.setBrush(snow_grad)
    painter.drawEllipse(
        QPointF(0.0, surface_y + 0.17 * half_h),
        0.66 * half_w,
        0.23 * half_h,
    )
    painter.restore()

    # Отворот кромки горловины.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(pal["sack_light"], max(1.1, half_h * 0.065)))
    painter.drawEllipse(QPointF(0.0, mouth_y), 0.63 * half_w, 0.21 * half_h)
    painter.setPen(QPen(pal["sack_stitch"], max(0.6, half_h * 0.025)))
    painter.drawEllipse(QPointF(0.0, mouth_y), 0.66 * half_w, 0.23 * half_h)
    painter.restore()

    # Точка горловины в координатах вызывающего кода.
    angle = math.radians(tilt)
    local_y = -0.90 * half_h
    return QPointF(
        center.x() - local_y * math.sin(angle),
        center.y() + local_y * math.cos(angle),
    )


def draw_snowman(
    painter: QPainter,
    cx: float,
    feet_y: float,
    height: float,
    *,
    mood: str = "sad",
    phase: float = 0.0,
    scarf_color: QColor | None = None,
) -> None:
    """Рисует объёмного снеговика с вязаным шарфом, шапкой/ведром и деталями.

    ``mood``:
    - ``"cheer"`` — весёлый снеговик в вязаной шапке с флажком;
    - ``"cocoa"`` — уютный снеговик с кружкой горячего какао и зефирками;
    - ``"sad"`` — сочувствующий, но ободряющий снеговик с металлическим ведёрком.
    """
    painter.save()
    painter.translate(cx, feet_y)
    u = height / 10.0
    dark = Theme.is_dark()
    scarf = QColor(scarf_color) if scarf_color is not None else QColor(Theme.PRIMARY)
    scarf_dark = scarf.darker(132)
    scarf_light = scarf.lighter(128)
    coal = QColor("#2F2A39")
    white = QColor(255, 255, 255)
    shade = QColor(202, 222, 246) if not dark else QColor(188, 210, 238)
    rim = QColor(162, 194, 232, 135)
    wood = QColor("#7D4E23")
    wood_light = QColor("#A66F3B")

    # Мягкая тень на снегу.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(24, 48, 86, 38))
    painter.drawEllipse(QPointF(0.0, 0.30 * u), 2.85 * u, 0.44 * u)

    bob = math.sin(phase * 2.0) * 0.06 * u
    painter.translate(0.0, bob)

    # Три снежных кома с глубоким светотеневым объёмом и тенями друг под другом.
    balls = (
        (QPointF(0.0, -1.65 * u), 2.28 * u, 1.74 * u),
        (QPointF(0.0, -4.10 * u), 1.70 * u, 1.48 * u),
        (QPointF(0.0, -6.32 * u), 1.26 * u, 1.19 * u),
    )
    for idx, (center, rx, ry) in enumerate(balls):
        if idx == 1:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(145, 178, 222, 85))
            painter.drawEllipse(QPointF(0.0, -2.75 * u), 1.38 * u, 0.34 * u)
        elif idx == 2:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(145, 178, 222, 85))
            painter.drawEllipse(QPointF(0.0, -5.08 * u), 1.04 * u, 0.28 * u)

        grad = QRadialGradient(
            QPointF(center.x() - rx * 0.36, center.y() - ry * 0.38),
            max(rx, ry) * 1.48,
        )
        grad.setColorAt(0.0, white)
        grad.setColorAt(0.58, QColor(244, 249, 255))
        grad.setColorAt(1.0, shade)
        painter.setPen(QPen(rim, max(0.7, 0.06 * u)))
        painter.setBrush(grad)
        painter.drawEllipse(center, rx, ry)

    # Пуговицы-угольки с лёгким бликом.
    painter.setPen(Qt.NoPen)
    for by in (-4.55 * u, -3.92 * u, -3.28 * u):
        painter.setBrush(coal)
        painter.drawEllipse(QPointF(0.0, by), 0.17 * u, 0.16 * u)
        painter.setBrush(QColor(255, 255, 255, 95))
        painter.drawEllipse(QPointF(-0.05 * u, by - 0.05 * u), 0.05 * u, 0.04 * u)

    # Вязаный полосатый шарф с узелком и бахромой.
    tail_sway = math.sin(phase * 2.2) * 0.16 * u
    painter.setBrush(scarf_dark)
    tail = QPainterPath()
    tail.moveTo(0.45 * u, -5.22 * u)
    tail.lineTo(1.28 * u + tail_sway, -3.88 * u)
    tail.lineTo(0.70 * u + tail_sway, -3.72 * u)
    tail.lineTo(0.18 * u, -5.02 * u)
    tail.closeSubpath()
    painter.drawPath(tail)

    # Полоски на хвостике шарфа + бахрома.
    painter.setPen(QPen(QColor(255, 255, 255, 165), max(0.8, 0.10 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(
        QPointF(0.62 * u + tail_sway * 0.6, -4.32 * u),
        QPointF(1.02 * u + tail_sway * 0.7, -4.40 * u),
    )
    for fx in (0.76, 0.96, 1.16):
        painter.drawLine(
            QPointF(fx * u + tail_sway, -3.76 * u),
            QPointF((fx + 0.04) * u + tail_sway, -3.48 * u),
        )

    # Ворот шарфа и узел.
    painter.setPen(Qt.NoPen)
    painter.setBrush(scarf)
    painter.drawRoundedRect(QRectF(-1.34 * u, -5.54 * u, 2.68 * u, 0.58 * u), 0.28 * u, 0.28 * u)
    painter.setBrush(QColor(255, 255, 255, 120))
    for sx in (-0.75 * u, 0.0, 0.75 * u):
        painter.drawRoundedRect(QRectF(sx - 0.10 * u, -5.48 * u, 0.20 * u, 0.46 * u), 0.08 * u, 0.08 * u)
    painter.setBrush(scarf_light)
    painter.drawEllipse(QPointF(0.44 * u, -5.24 * u), 0.34 * u, 0.29 * u)

    # Ветвистые руки-веточки и варежки.
    def _draw_twig(p0: QPointF, p1: QPointF, fork_dir: float) -> None:
        painter.setPen(QPen(wood, max(1.4, 0.22 * u), Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(p0, p1)
        painter.setPen(QPen(wood_light, max(0.9, 0.10 * u), Qt.SolidLine, Qt.RoundCap))
        mid = QPointF((p0.x() + p1.x()) * 0.52, (p0.y() + p1.y()) * 0.52)
        painter.drawLine(mid, QPointF(mid.x() + fork_dir * 0.34 * u, mid.y() - 0.42 * u))

    wave = math.sin(phase * 2.8) * 0.26 * u
    if mood == "cocoa":
        _draw_twig(QPointF(-1.45 * u, -4.40 * u), QPointF(-2.35 * u, -3.80 * u), -1.0)
        _draw_twig(QPointF(1.45 * u, -4.40 * u), QPointF(2.22 * u, -4.55 * u + wave * 0.4), 1.0)
        # Варежки на ветках.
        painter.setPen(Qt.NoPen)
        painter.setBrush(scarf)
        painter.drawEllipse(QPointF(-2.35 * u, -3.80 * u), 0.26 * u, 0.24 * u)

        # Керамическая кружка с ручкой, снежинкой, какао и зефирками.
        mug = QRectF(1.86 * u, -4.92 * u + wave * 0.4, 1.02 * u, 0.92 * u)
        painter.setPen(QPen(QColor("#B01C1C"), max(1.1, 0.14 * u), Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(
            QRectF(mug.right() - 0.14 * u, mug.top() + 0.16 * u, 0.48 * u, 0.56 * u),
            -90 * 16,
            180 * 16,
        )
        mgrad = QLinearGradient(mug.left(), mug.top(), mug.right(), mug.top())
        mgrad.setColorAt(0.0, QColor("#E84545"))
        mgrad.setColorAt(0.5, QColor("#D62F2F"))
        mgrad.setColorAt(1.0, QColor("#9C1818"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(mgrad)
        painter.drawRoundedRect(mug, 0.18 * u, 0.18 * u)
        # Полосатый леденец-палочка, торчащий из кружки.
        cane_m = QPainterPath()
        cane_m.moveTo(mug.right() - 0.24 * u, mug.top() + 0.14 * u)
        cane_m.lineTo(mug.right() - 0.12 * u, mug.top() - 0.34 * u)
        cane_m.arcTo(QRectF(mug.right() - 0.12 * u, mug.top() - 0.48 * u, 0.28 * u, 0.28 * u), 180, -180)
        painter.setPen(QPen(white, max(1.1, 0.12 * u), Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(cane_m)
        painter.setPen(QPen(QColor("#E23E3E"), max(0.7, 0.07 * u), Qt.DashLine, Qt.RoundCap))
        painter.drawPath(cane_m)

        # Пенка какао и мини-зефирки.
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#6E3B1E"))
        painter.drawEllipse(QPointF(mug.center().x(), mug.top() + 0.10 * u), 0.42 * u, 0.13 * u)
        painter.setBrush(white)
        painter.drawEllipse(QPointF(mug.center().x() - 0.14 * u, mug.top() + 0.08 * u), 0.11 * u, 0.08 * u)
        painter.drawEllipse(QPointF(mug.center().x() + 0.12 * u, mug.top() + 0.11 * u), 0.10 * u, 0.07 * u)
        # Белая снежинка на боку кружки.
        draw_snowflake(
            painter,
            QPointF(mug.center().x(), mug.center().y() + 0.06 * u),
            0.22 * u,
            QColor(255, 255, 255, 210),
            line_width=max(0.6, 0.04 * u),
        )
        # Вьющийся пар.
        painter.setPen(QPen(QColor(255, 255, 255, 175), max(0.9, 0.09 * u), Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        for sx in (-0.18 * u, 0.16 * u):
            sw = math.sin(phase * 3.0 + sx) * 0.14 * u
            steam = QPainterPath()
            steam.moveTo(mug.center().x() + sx, mug.top() - 0.10 * u)
            steam.quadTo(
                mug.center().x() + sx + sw, mug.top() - 0.36 * u,
                mug.center().x() + sx - sw * 0.7, mug.top() - 0.64 * u,
            )
            painter.drawPath(steam)
    else:
        left_end = QPointF(-2.55 * u, -4.95 * u - wave * 0.8 if mood == "cheer" else -3.65 * u)
        right_end = QPointF(2.55 * u, -5.05 * u + wave)
        _draw_twig(QPointF(-1.45 * u, -4.45 * u), left_end, -1.0)
        _draw_twig(QPointF(1.45 * u, -4.45 * u), right_end, 1.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(scarf)
        painter.drawEllipse(left_end, 0.30 * u, 0.27 * u)
        painter.drawEllipse(right_end, 0.30 * u, 0.27 * u)
        painter.setBrush(white)
        painter.drawRoundedRect(QRectF(left_end.x() - 0.24 * u, left_end.y() + 0.10 * u, 0.48 * u, 0.16 * u), 0.08 * u, 0.08 * u)
        painter.drawRoundedRect(QRectF(right_end.x() - 0.24 * u, right_end.y() + 0.10 * u, 0.48 * u, 0.16 * u), 0.08 * u, 0.08 * u)
        if mood == "cheer":
            painter.setPen(QPen(wood, max(1.2, 0.14 * u), Qt.SolidLine, Qt.RoundCap))
            pole_top = QPointF(right_end.x() + 0.15 * u, right_end.y() - 2.05 * u)
            painter.drawLine(right_end, pole_top)
            flag = QPainterPath()
            flag.moveTo(pole_top.x(), pole_top.y())
            flag.quadTo(
                pole_top.x() + 0.65 * u, pole_top.y() + 0.20 * u + math.sin(phase * 5.0) * 0.10 * u,
                pole_top.x() + 1.42 * u, pole_top.y() + 0.45 * u,
            )
            flag.quadTo(
                pole_top.x() + 0.65 * u, pole_top.y() + 0.72 * u + math.sin(phase * 5.0) * 0.10 * u,
                pole_top.x(), pole_top.y() + 0.94 * u,
            )
            flag.closeSubpath()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#F4CA4E"))
            painter.drawPath(flag)
            draw_sparkle_star(
                painter,
                QPointF(pole_top.x() + 0.48 * u, pole_top.y() + 0.46 * u),
                0.22 * u,
                0.09 * u,
                QColor("#E23E3E"),
                glow=False,
            )

    # Лицо: глаза с бликами, бровки, румянец, морковка, улыбка.
    blink = _blink_factor(phase + 1.2)
    painter.setPen(Qt.NoPen)
    if blink < 0.5:
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(coal, max(1.0, 0.10 * u), Qt.SolidLine, Qt.RoundCap))
        for sx in (-0.40 * u, 0.40 * u):
            arc = QPainterPath()
            arc.moveTo(sx - 0.12 * u, -6.56 * u)
            arc.quadTo(sx, -6.68 * u, sx + 0.12 * u, -6.56 * u)
            painter.drawPath(arc)
    else:
        painter.setBrush(coal)
        for sx in (-0.40 * u, 0.40 * u):
            painter.drawEllipse(QPointF(sx, -6.60 * u), 0.155 * u, 0.175 * u)
            painter.setBrush(white)
            painter.drawEllipse(QPointF(sx - 0.045 * u, -6.66 * u), 0.05 * u, 0.05 * u)
            painter.setBrush(coal)

    # Веточки-бровки по настроению.
    painter.setPen(QPen(wood, max(0.9, 0.09 * u), Qt.SolidLine, Qt.RoundCap))
    if mood == "sad":
        painter.drawLine(QPointF(-0.56 * u, -6.82 * u), QPointF(-0.22 * u, -7.02 * u))
        painter.drawLine(QPointF(0.22 * u, -7.02 * u), QPointF(0.56 * u, -6.82 * u))
    else:
        painter.drawLine(QPointF(-0.56 * u, -6.94 * u), QPointF(-0.24 * u, -7.02 * u))
        painter.drawLine(QPointF(0.24 * u, -7.02 * u), QPointF(0.56 * u, -6.94 * u))

    # Румянец.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(238, 132, 126, 115))
    painter.drawEllipse(QPointF(-0.68 * u, -6.22 * u), 0.25 * u, 0.16 * u)
    painter.drawEllipse(QPointF(0.68 * u, -6.22 * u), 0.25 * u, 0.16 * u)

    # Объёмная морковка с насечками.
    nose = QPainterPath()
    nose.moveTo(-0.04 * u, -6.36 * u)
    nose.quadTo(0.48 * u, -6.26 * u, 0.94 * u, -6.08 * u)
    nose.quadTo(0.46 * u, -5.96 * u, -0.04 * u, -5.94 * u)
    nose.closeSubpath()
    ngrad = QLinearGradient(0.0, -6.36 * u, 0.0, -5.94 * u)
    ngrad.setColorAt(0.0, QColor("#FFB35C"))
    ngrad.setColorAt(0.55, QColor("#F28D35"))
    ngrad.setColorAt(1.0, QColor("#C66016"))
    painter.setBrush(ngrad)
    painter.drawPath(nose)
    painter.setPen(QPen(QColor(150, 70, 12, 110), max(0.6, 0.045 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(0.26 * u, -6.26 * u), QPointF(0.26 * u, -6.06 * u))
    painter.drawLine(QPointF(0.54 * u, -6.20 * u), QPointF(0.54 * u, -6.04 * u))

    # Рот из мелких угольков.
    painter.setPen(Qt.NoPen)
    painter.setBrush(coal)
    if mood == "cheer":
        pts = ((-0.40, -5.76), (-0.21, -5.60), (0.0, -5.54), (0.21, -5.60), (0.40, -5.76))
        for mx, my in pts:
            painter.drawEllipse(QPointF(mx * u, my * u), 0.068 * u, 0.068 * u)
    elif mood == "cocoa":
        pts = ((-0.32, -5.68), (-0.16, -5.62), (0.0, -5.60), (0.16, -5.62), (0.32, -5.68))
        for mx, my in pts:
            painter.drawEllipse(QPointF(mx * u, my * u), 0.068 * u, 0.068 * u)
    else:
        # Мягкая сочувствующая дуга + маленький уголок-точка.
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(coal, max(1.0, 0.10 * u), Qt.SolidLine, Qt.RoundCap))
        sm = QPainterPath()
        sm.moveTo(-0.32 * u, -5.56 * u)
        sm.quadTo(0.0, -5.74 * u, 0.32 * u, -5.56 * u)
        painter.drawPath(sm)

    # Головной убор: вязаная полосатая шапочка или объёмное ведёрко со снегом.
    painter.setPen(Qt.NoPen)
    if mood in ("cheer", "cocoa"):
        cap = QPainterPath()
        cap.moveTo(-1.08 * u, -7.24 * u)
        cap.quadTo(0.0, -8.86 * u, 1.08 * u, -7.24 * u)
        cap.closeSubpath()
        cgrad = QLinearGradient(-1.0 * u, -8.8 * u, 1.0 * u, -7.2 * u)
        cgrad.setColorAt(0.0, scarf_light)
        cgrad.setColorAt(0.6, scarf)
        cgrad.setColorAt(1.0, scarf_dark)
        painter.setBrush(cgrad)
        painter.drawPath(cap)
        # Полоска и вязаная фактура на шапке.
        painter.setBrush(QColor(255, 255, 255, 165))
        painter.drawRoundedRect(QRectF(-0.76 * u, -7.78 * u, 1.52 * u, 0.18 * u), 0.09 * u, 0.09 * u)
        painter.setPen(QPen(scarf_dark, max(0.7, 0.05 * u), Qt.SolidLine, Qt.RoundCap))
        for kx in (-0.48 * u, 0.0, 0.48 * u):
            painter.drawLine(QPointF(kx, -7.35 * u), QPointF(kx * 0.55, -8.12 * u))
        # Пушистая резинка с вертикальными рубчиками и помпон.
        _draw_fluffy_band(painter, -1.08 * u, 1.08 * u, -7.26 * u, 0.36 * u, 5, {
            "fur": white,
            "fur_mid": QColor(242, 248, 255),
            "fur_shade": shade,
        })
        painter.setPen(QPen(shade, max(0.6, 0.04 * u), Qt.SolidLine, Qt.RoundCap))
        for rx in (-0.75 * u, -0.45 * u, -0.15 * u, 0.15 * u, 0.45 * u, 0.75 * u):
            painter.drawLine(QPointF(rx, -7.38 * u), QPointF(rx, -7.14 * u))
        painter.setPen(Qt.NoPen)
        painter.setBrush(shade)
        painter.drawEllipse(QPointF(0.0, -8.36 * u), 0.30 * u, 0.30 * u)
        painter.setBrush(white)
        painter.drawEllipse(QPointF(-0.04 * u, -8.40 * u), 0.28 * u, 0.28 * u)
    else:
        painter.save()
        painter.translate(0.08 * u, -7.28 * u)
        painter.rotate(9.0)
        # Дужка ведра.
        painter.setPen(QPen(QColor("#52606E"), max(0.8, 0.07 * u)))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(QRectF(-0.78 * u, -0.78 * u, 1.56 * u, 1.15 * u), 180 * 16, 180 * 16)

        bucket = QPainterPath()
        bucket.moveTo(-0.76 * u, 0.0)
        bucket.lineTo(-0.56 * u, -1.16 * u)
        bucket.lineTo(0.56 * u, -1.16 * u)
        bucket.lineTo(0.76 * u, 0.0)
        bucket.closeSubpath()
        bgrad = QLinearGradient(-0.76 * u, 0.0, 0.76 * u, 0.0)
        bgrad.setColorAt(0.0, QColor("#5B6978"))
        bgrad.setColorAt(0.35, QColor("#8D9CAC"))
        bgrad.setColorAt(0.65, QColor("#71808F"))
        bgrad.setColorAt(1.0, QColor("#4A5663"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(bgrad)
        painter.drawPath(bucket)
        # Ободок ведра.
        painter.setBrush(QColor("#9BAAB9"))
        painter.drawRoundedRect(QRectF(-0.88 * u, -0.16 * u, 1.76 * u, 0.30 * u), 0.12 * u, 0.12 * u)
        # Шапочка снега сверху ведёрка.
        painter.setBrush(white)
        painter.drawEllipse(QPointF(-0.10 * u, -1.18 * u), 0.44 * u, 0.16 * u)
        painter.restore()

    painter.restore()


def draw_cat_sitting(
    painter: QPainter,
    cx: float,
    feet_y: float,
    height: float,
    *,
    facing: int = 1,
    phase: float = 0.0,
    happy: bool = False,
) -> None:
    """Рисует сидящего кота-экзаменатора в очках.

    Кот серый, полосатый, с зелёными глазами и круглыми очками; кончик хвоста
    покачивается, глаза моргают. ``happy`` — кот довольно щурится (после
    щелчка по нему).
    """
    painter.save()
    painter.translate(cx, feet_y)
    if facing < 0:
        painter.scale(-1.0, 1.0)
    u = height / 10.0
    dark = Theme.is_dark()

    fur = QColor("#8E8C99") if not dark else QColor("#9A97A6")
    fur_light = QColor("#B4B2BE") if not dark else QColor("#C0BDCB")
    fur_dark = QColor("#6B6875") if not dark else QColor("#787483")
    belly = QColor("#EDE9F2") if not dark else QColor("#DAD5E4")
    pink = QColor("#F0A9B6")
    eye_green = QColor("#6FBF73") if not dark else QColor("#8FE394")
    ink = QColor("#2E2A33")

    sway = math.sin(phase * 2.2) * 0.55 * u
    blink = 1.0 if happy else _blink_factor(phase, 5.2)

    # Тень на полу.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(24, 48, 86, 40))
    painter.drawEllipse(QPointF(0.0, 0.16 * u), 2.3 * u, 0.34 * u)

    # Хвост: пушистая дуга с белым кончиком.
    tail = QPainterPath()
    tail.moveTo(1.60 * u, -1.10 * u)
    tail.cubicTo(
        3.05 * u, -1.60 * u + sway,
        3.55 * u, -3.60 * u + sway,
        2.55 * u, -4.55 * u + sway,
    )
    painter.setBrush(Qt.NoBrush)
    painter.setPen(
        QPen(fur_dark, 0.86 * u, Qt.SolidLine, Qt.RoundCap)
    )
    painter.drawPath(tail)
    painter.setPen(QPen(fur, 0.62 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawPath(tail)
    painter.setPen(QPen(belly, 0.24 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawPoint(QPointF(2.72 * u, -4.28 * u + sway))

    # Тело: сидячий треугольник с округлой грудкой.
    body = QPainterPath()
    body.moveTo(-0.10 * u, -5.10 * u)
    body.cubicTo(-1.30 * u, -4.60 * u, -1.90 * u, -2.60 * u, -1.78 * u, -0.10 * u)
    body.cubicTo(-0.60 * u, 0.30 * u, 1.55 * u, 0.30 * u, 1.72 * u, -0.10 * u)
    body.cubicTo(1.86 * u, -2.40 * u, 1.22 * u, -4.60 * u, -0.10 * u, -5.10 * u)
    body.closeSubpath()
    body_grad = QLinearGradient(-1.8 * u, -5.0 * u, 1.8 * u, 0.0)
    body_grad.setColorAt(0.0, fur_light)
    body_grad.setColorAt(0.55, fur)
    body_grad.setColorAt(1.0, fur_dark)
    painter.setPen(QPen(fur_dark, 0.10 * u))
    painter.setBrush(body_grad)
    painter.drawPath(body)

    # Полосатая грудка и передние лапки.
    painter.setPen(Qt.NoPen)
    painter.setBrush(belly)
    chest = QPainterPath()
    chest.moveTo(-0.10 * u, -4.70 * u)
    chest.cubicTo(-0.86 * u, -3.60 * u, -0.86 * u, -1.20 * u, -0.52 * u, -0.10 * u)
    chest.lineTo(0.62 * u, -0.10 * u)
    chest.cubicTo(0.80 * u, -1.60 * u, 0.56 * u, -3.80 * u, -0.10 * u, -4.70 * u)
    chest.closeSubpath()
    painter.drawPath(chest)

    painter.setBrush(fur_light)
    for paw_x in (-0.92, 0.98):
        painter.drawRoundedRect(
            QRectF(paw_x * u - 0.36 * u, -0.72 * u, 0.72 * u, 0.76 * u),
            0.30 * u,
            0.30 * u,
        )
    painter.setBrush(belly)
    for paw_x in (-0.92, 0.98):
        painter.drawRoundedRect(
            QRectF(paw_x * u - 0.22 * u, -0.40 * u, 0.44 * u, 0.40 * u),
            0.18 * u,
            0.18 * u,
        )

    # Полоски на боках.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(fur_dark, 0.15 * u, Qt.SolidLine, Qt.RoundCap))
    for offset in (-0.9, -0.2, 0.5):
        stripe = QPainterPath()
        stripe.moveTo(offset * u, -3.70 * u)
        stripe.quadTo(offset * u + 0.30 * u, -3.10 * u, offset * u + 0.10 * u, -2.55 * u)
        painter.drawPath(stripe)

    # Голова.
    head_center = QPointF(0.0, -6.15 * u)
    painter.setPen(QPen(fur_dark, 0.12 * u))
    head_grad = QRadialGradient(
        QPointF(-0.5 * u, -6.70 * u), 2.4 * u
    )
    head_grad.setColorAt(0.0, fur_light)
    head_grad.setColorAt(0.7, fur)
    head_grad.setColorAt(1.0, fur_dark)
    painter.setBrush(head_grad)
    painter.drawEllipse(head_center, 1.62 * u, 1.42 * u)

    # Уши с розовой подкладкой.
    for side in (-1.0, 1.0):
        ear = QPainterPath()
        ear.moveTo(side * 0.30 * u, -7.30 * u)
        ear.lineTo(side * 1.02 * u, -8.55 * u)
        ear.lineTo(side * 1.42 * u, -7.05 * u)
        ear.closeSubpath()
        painter.setPen(QPen(fur_dark, 0.10 * u))
        painter.setBrush(fur)
        painter.drawPath(ear)
        inner = QPainterPath()
        inner.moveTo(side * 0.60 * u, -7.35 * u)
        inner.lineTo(side * 1.00 * u, -8.05 * u)
        inner.lineTo(side * 1.18 * u, -7.15 * u)
        inner.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(pink)
        painter.drawPath(inner)

    # Белая мордочка, носик и рот.
    painter.setPen(Qt.NoPen)
    painter.setBrush(belly)
    painter.drawEllipse(QPointF(0.0, -5.65 * u), 0.92 * u, 0.62 * u)
    painter.setBrush(pink)
    nose = QPainterPath()
    nose.moveTo(-0.16 * u, -5.95 * u)
    nose.lineTo(0.16 * u, -5.95 * u)
    nose.lineTo(0.0, -5.72 * u)
    nose.closeSubpath()
    painter.drawPath(nose)
    painter.setPen(QPen(ink, 0.09 * u, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    mouth = QPainterPath()
    mouth.moveTo(0.0, -5.72 * u)
    mouth.quadTo(-0.22 * u, -5.42 * u, -0.44 * u, -5.52 * u)
    mouth.moveTo(0.0, -5.72 * u)
    mouth.quadTo(0.22 * u, -5.42 * u, 0.44 * u, -5.52 * u)
    painter.drawPath(mouth)

    # Усы.
    painter.setPen(QPen(QColor(90, 86, 100, 190), 0.07 * u, Qt.SolidLine, Qt.RoundCap))
    for index, dy in enumerate((-0.10, 0.14, 0.38)):
        length = 1.05 - index * 0.10
        painter.drawLine(
            QPointF(-0.52 * u, (-5.72 + dy) * u),
            QPointF(-0.52 * u - length * u, (-5.86 + dy * 2.4) * u),
        )
        painter.drawLine(
            QPointF(0.52 * u, (-5.72 + dy) * u),
            QPointF(0.52 * u + length * u, (-5.86 + dy * 2.4) * u),
        )

    # Глаза и круглые очки экзаменатора.
    for side in (-1.0, 1.0):
        ex = side * 0.62 * u
        ey = -6.55 * u
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(250, 248, 240))
        painter.drawEllipse(QPointF(ex, ey), 0.38 * u, 0.36 * u * max(0.2, blink))
        if blink > 0.5:
            painter.setBrush(eye_green)
            painter.drawEllipse(QPointF(ex, ey), 0.26 * u, 0.27 * u)
            painter.setBrush(ink)
            painter.drawEllipse(QPointF(ex, ey), 0.09 * u, 0.23 * u)
            painter.setBrush(QColor(255, 255, 255, 220))
            painter.drawEllipse(QPointF(ex - 0.07 * u, ey - 0.08 * u), 0.06 * u, 0.06 * u)
        else:
            painter.setPen(QPen(ink, 0.09 * u, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(
                QPointF(ex - 0.24 * u, ey), QPointF(ex + 0.24 * u, ey)
            )
        # Оправа очков.
        painter.setPen(QPen(QColor("#D8B24A") if not dark else QColor("#E6C465"), 0.10 * u))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(ex, ey), 0.50 * u, 0.48 * u)
    painter.drawLine(QPointF(-0.14 * u, -6.55 * u), QPointF(0.14 * u, -6.55 * u))
    painter.drawLine(QPointF(-1.12 * u, -6.62 * u), QPointF(-1.55 * u, -6.78 * u))
    painter.drawLine(QPointF(1.12 * u, -6.62 * u), QPointF(1.55 * u, -6.78 * u))

    # Карандаш за ухом — кот ведь экзаменатор.
    painter.save()
    painter.translate(1.10 * u, -7.55 * u)
    painter.rotate(32.0)
    painter.setPen(QPen(QColor("#E2A23B"), 0.16 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(0.0, 0.0), QPointF(0.9 * u, 0.0))
    painter.setPen(QPen(QColor("#3B3A42"), 0.16 * u, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(0.9 * u, 0.0), QPointF(1.06 * u, 0.0))
    painter.restore()

    painter.restore()


from app.ui_qt.new_year_santa import (  # noqa: E402,F401
    draw_santa_collecting,
    draw_santa_crawling,
    draw_santa_sitting,
    draw_santa_standing,
)
