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
) -> None:
    """Голова Деда Мороза: кудрявая борода, усы, улыбка, живые глаза и шапка."""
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

    # Многослойная кудрявая борода с объёмными завитками.
    def _beard_cloud(scale: float, dy: float) -> QPainterPath:
        p = QPainterPath()
        p.moveTo(head_c.x() - 1.12 * u * scale, head_c.y() - 0.04 * u + dy)
        p.cubicTo(
            head_c.x() - 1.54 * u * scale, head_c.y() + 0.50 * u * scale + dy,
            head_c.x() - 1.38 * u * scale, head_c.y() + 1.16 * u * scale + dy,
            head_c.x() - 0.78 * u * scale, head_c.y() + 1.44 * u * scale + dy,
        )
        p.quadTo(
            head_c.x() - 0.42 * u * scale, head_c.y() + 1.72 * u * scale + dy,
            head_c.x(), head_c.y() + 1.66 * u * scale + dy,
        )
        p.quadTo(
            head_c.x() + 0.42 * u * scale, head_c.y() + 1.72 * u * scale + dy,
            head_c.x() + 0.78 * u * scale, head_c.y() + 1.44 * u * scale + dy,
        )
        p.cubicTo(
            head_c.x() + 1.38 * u * scale, head_c.y() + 1.16 * u * scale + dy,
            head_c.x() + 1.54 * u * scale, head_c.y() + 0.50 * u * scale + dy,
            head_c.x() + 1.12 * u * scale, head_c.y() - 0.04 * u + dy,
        )
        p.quadTo(head_c.x(), head_c.y() + 0.24 * u + dy, head_c.x() - 1.12 * u * scale, head_c.y() - 0.04 * u + dy)
        p.closeSubpath()
        return p

    painter.setBrush(pal["fur_shade"])
    painter.drawPath(_beard_cloud(1.04, 0.08 * u))

    beard_grad = QRadialGradient(
        QPointF(head_c.x() - 0.18 * u, head_c.y() + 0.45 * u),
        1.75 * u,
    )
    beard_grad.setColorAt(0.0, pal["fur"])
    beard_grad.setColorAt(0.72, pal["fur_mid"])
    beard_grad.setColorAt(1.0, pal["fur_shade"])
    painter.setBrush(beard_grad)
    painter.drawPath(_beard_cloud(0.96, 0.02 * u))

    # Мягкие локоны внутри бороды для живости фактуры.
    painter.setBrush(pal["fur"])
    for sx, sy, rx, ry in (
        (-0.92, 0.44, 0.34, 0.28),
        (0.92, 0.44, 0.34, 0.28),
        (-0.56, 1.00, 0.38, 0.31),
        (0.56, 1.00, 0.38, 0.31),
        (0.0, 1.20, 0.44, 0.34),
    ):
        painter.drawEllipse(QPointF(head_c.x() + sx * u, head_c.y() + sy * u), rx * u, ry * u)

    painter.setPen(QPen(QColor(186, 208, 232, 130), max(0.65, 0.045 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    for side in (-1.0, 1.0):
        curl = QPainterPath()
        curl.moveTo(head_c.x() + side * 0.72 * u, head_c.y() + 0.48 * u)
        curl.quadTo(
            head_c.x() + side * 0.88 * u, head_c.y() + 0.92 * u,
            head_c.x() + side * 0.42 * u, head_c.y() + 1.24 * u,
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

    # Шуба: широкий круглый живот с мягкой драпировкой.
    coat = QPainterPath()
    coat.moveTo(-1.32 * u, -7.55 * u)
    coat.quadTo(-2.02 * u, -6.15 * u, -2.16 * u, -4.30 * u)
    coat.quadTo(-2.08 * u, -2.35 * u, -1.64 * u, -1.58 * u)
    coat.quadTo(0.0, -1.20 * u, 1.64 * u, -1.58 * u)
    coat.quadTo(2.08 * u, -2.35 * u, 2.16 * u, -4.30 * u)
    coat.quadTo(2.02 * u, -6.15 * u, 1.32 * u, -7.55 * u)
    coat.quadTo(0.0, -8.05 * u, -1.32 * u, -7.55 * u)
    coat.closeSubpath()
    coat_grad = QLinearGradient(-2.16 * u, 0.0, 2.16 * u, 0.0)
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
        fold.moveTo(side * 0.85 * u, -3.95 * u)
        fold.quadTo(side * 1.15 * u, -2.85 * u, side * 1.25 * u, -1.90 * u)
        painter.drawPath(fold)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(105, 12, 12, 55))
    painter.drawEllipse(QPointF(0.0, -7.45 * u), 1.18 * u, 0.42 * u)

    # Золотой морозный узор по подолу.
    for idx in range(-3, 4):
        ex = idx * 0.44 * u
        ey = -2.05 * u + abs(idx) * 0.03 * u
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
    placket.lineTo(0.35 * u, -1.52 * u)
    placket.lineTo(-0.35 * u, -1.52 * u)
    placket.closeSubpath()
    painter.drawPath(placket)
    painter.setBrush(pal["fur"])
    placket_in = QPainterPath()
    placket_in.moveTo(-0.23 * u, -7.50 * u)
    placket_in.lineTo(0.23 * u, -7.50 * u)
    placket_in.lineTo(0.30 * u, -1.54 * u)
    placket_in.lineTo(-0.30 * u, -1.54 * u)
    placket_in.closeSubpath()
    painter.drawPath(placket_in)

    _draw_fluffy_band(painter, -1.62 * u, 1.62 * u, -1.48 * u, 0.48 * u, 7, pal, arch=0.18 * u)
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

    # Голова чуть крупнее обычной — для добродушной полноты.
    _draw_santa_head(
        painter,
        QPointF(0.0, -9.35 * u),
        u * 1.02,
        phase,
        pal,
        pom_sway=pom_sway,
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
) -> None:
    """Уютный пухленький Дед Мороз сидит на заснеженном углу карточки.

    Если ``ready=False`` — спокойно ждёт выбора ученика со свитком.
    Если ``ready=True`` — поднимает светящийся фонарик и машет.
    """
    pal = _santa_palette()
    dark = Theme.is_dark()
    head_u = 16.0
    head_y = seat - 70.0
    breath = math.sin(phase * 1.8) * 0.9
    u = 14.5

    # Мягкая тень на верхней кромке карточки.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["shadow"])
    painter.drawEllipse(QPointF(cx, seat + 7.0), 48.0, 5.5)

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
