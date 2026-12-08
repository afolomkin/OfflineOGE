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
        return 0.18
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
    """Рисует звезду с мягким свечением вокруг."""
    painter.save()
    if glow:
        halo = QRadialGradient(center, outer * 2.4)
        glow_center = QColor(color)
        glow_center.setAlpha(155)
        glow_edge = QColor(color)
        glow_edge.setAlpha(0)
        halo.setColorAt(0.0, glow_center)
        halo.setColorAt(1.0, glow_edge)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, outer * 2.4, outer * 2.4)

    poly = QPolygonF()
    total = max(4, points * 2)
    for index in range(total):
        angle = -math.pi / 2.0 + rotation + index * math.pi / points
        radius = outer if index % 2 == 0 else inner
        poly.append(
            QPointF(
                center.x() + math.cos(angle) * radius,
                center.y() + math.sin(angle) * radius,
            )
        )
    path = QPainterPath()
    path.addPolygon(poly)
    path.closeSubpath()
    painter.setBrush(color)
    painter.setPen(QPen(QColor(255, 255, 255, 160), max(0.7, outer * 0.08)))
    painter.drawPath(path)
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
    """Рисует аккуратную шестилучевую снежинку."""
    painter.save()
    painter.translate(center)
    painter.rotate(math.degrees(angle))
    width = line_width if line_width is not None else max(0.9, radius * 0.22)
    painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
    for index in range(6):
        ray_angle = index * math.pi / 3.0
        cos_a = math.cos(ray_angle)
        sin_a = math.sin(ray_angle)
        painter.drawLine(
            QPointF(0.0, 0.0),
            QPointF(cos_a * radius, sin_a * radius),
        )
        if radius >= 3.2:
            branch_start = radius * 0.54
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
    painter.restore()


def _santa_palette() -> dict[str, QColor]:
    dark = Theme.is_dark()
    return {
        "red": QColor("#D62F2F"),
        "red_dark": QColor("#981B1B"),
        "red_light": QColor("#F04E4E"),
        "fur": QColor("#FFFFFF"),
        "fur_shade": QColor("#DCE8F6") if not dark else QColor("#D2E2F5"),
        "skin": QColor("#F8D4B0"),
        "skin_shade": QColor("#E9BA92"),
        "boot": QColor("#5B1212"),
        "boot_sole": QColor("#360909"),
        "belt": QColor("#5D1010"),
        "gold": QColor("#F2C94C"),
        "gold_dark": QColor("#C99722"),
        "wood": QColor("#8A5A2C"),
        "wood_light": QColor("#B27A43"),
        "coal": QColor("#2F2A36"),
        "cheek": QColor(238, 124, 114, 125),
        "outline": QColor(255, 255, 255, 45) if dark else QColor(60, 20, 20, 40),
        "shadow": QColor(15, 28, 52, 48) if dark else QColor(30, 55, 95, 34),
    }


def _draw_mitten(
    painter: QPainter,
    center: QPointF,
    u: float,
    pal: dict[str, QColor],
    *,
    thumb_dir: float = 1.0,
) -> None:
    """Варежка с белой опушкой."""
    painter.save()
    painter.translate(center)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur"])
    painter.drawRoundedRect(
        QRectF(-0.34 * u, -0.34 * u, 0.68 * u, 0.30 * u),
        0.14 * u,
        0.14 * u,
    )
    painter.setBrush(pal["red"])
    painter.drawEllipse(QPointF(0.0, 0.06 * u), 0.30 * u, 0.30 * u)
    painter.drawEllipse(
        QPointF(thumb_dir * 0.24 * u, -0.02 * u), 0.14 * u, 0.12 * u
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
    """Голова Деда Мороза: пушистая борода, усы, брови, моргание и шапка."""
    head_r = 1.16 * u
    painter.setPen(Qt.NoPen)

    # Основа лица.
    face_grad = QRadialGradient(
        QPointF(head_c.x() - 0.2 * u, head_c.y() - 0.25 * u), head_r * 1.2
    )
    face_grad.setColorAt(0.0, pal["skin"])
    face_grad.setColorAt(1.0, pal["skin_shade"])
    painter.setBrush(face_grad)
    painter.drawEllipse(head_c, head_r, head_r)

    # Многослойная борода.
    beard_back = QPainterPath()
    beard_back.moveTo(head_c.x() - 1.18 * u, head_c.y() - 0.02 * u)
    beard_back.cubicTo(
        head_c.x() - 1.52 * u,
        head_c.y() + 1.05 * u,
        head_c.x() - 0.68 * u,
        head_c.y() + 1.65 * u,
        head_c.x(),
        head_c.y() + 1.72 * u,
    )
    beard_back.cubicTo(
        head_c.x() + 0.68 * u,
        head_c.y() + 1.65 * u,
        head_c.x() + 1.52 * u,
        head_c.y() + 1.05 * u,
        head_c.x() + 1.18 * u,
        head_c.y() - 0.02 * u,
    )
    beard_back.closeSubpath()
    painter.setBrush(pal["fur_shade"])
    painter.drawPath(beard_back)

    beard_front = QPainterPath()
    beard_front.moveTo(head_c.x() - 1.08 * u, head_c.y() + 0.04 * u)
    beard_front.cubicTo(
        head_c.x() - 1.35 * u,
        head_c.y() + 0.96 * u,
        head_c.x() - 0.56 * u,
        head_c.y() + 1.50 * u,
        head_c.x(),
        head_c.y() + 1.58 * u,
    )
    beard_front.cubicTo(
        head_c.x() + 0.56 * u,
        head_c.y() + 1.50 * u,
        head_c.x() + 1.35 * u,
        head_c.y() + 0.96 * u,
        head_c.x() + 1.08 * u,
        head_c.y() + 0.04 * u,
    )
    beard_front.closeSubpath()
    painter.setBrush(pal["fur"])
    painter.drawPath(beard_front)

    # Румянец.
    painter.setBrush(pal["cheek"])
    painter.drawEllipse(QPointF(head_c.x() - 0.58 * u, head_c.y() - 0.05 * u), 0.25 * u, 0.16 * u)
    painter.drawEllipse(QPointF(head_c.x() + 0.58 * u, head_c.y() - 0.05 * u), 0.25 * u, 0.16 * u)

    # Глаза (с лёгким морганием) и пушистые брови.
    eye_y = head_c.y() - (0.30 if look_down else 0.38) * u
    blink = _blink_factor(phase)
    painter.setBrush(pal["coal"])
    for sx in (-0.38 * u, 0.38 * u):
        painter.drawEllipse(QPointF(head_c.x() + sx, eye_y), 0.11 * u, 0.13 * u * blink)
        if blink > 0.5:
            painter.setBrush(QColor(255, 255, 255, 220))
            painter.drawEllipse(
                QPointF(head_c.x() + sx - 0.03 * u, eye_y - 0.04 * u),
                0.038 * u,
                0.038 * u,
            )
            painter.setBrush(pal["coal"])

    painter.setPen(QPen(pal["fur"], max(1.1, 0.16 * u), Qt.SolidLine, Qt.RoundCap))
    brow_y = eye_y - 0.24 * u
    painter.drawLine(
        QPointF(head_c.x() - 0.58 * u, brow_y + 0.04 * u),
        QPointF(head_c.x() - 0.18 * u, brow_y - 0.02 * u),
    )
    painter.drawLine(
        QPointF(head_c.x() + 0.18 * u, brow_y - 0.02 * u),
        QPointF(head_c.x() + 0.58 * u, brow_y + 0.04 * u),
    )

    # Усы и тёплый нос.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur"])
    painter.drawEllipse(QPointF(head_c.x() - 0.28 * u, head_c.y() + 0.06 * u), 0.38 * u, 0.18 * u)
    painter.drawEllipse(QPointF(head_c.x() + 0.28 * u, head_c.y() + 0.06 * u), 0.38 * u, 0.18 * u)
    painter.setBrush(QColor("#E69270"))
    painter.drawEllipse(QPointF(head_c.x(), head_c.y() - 0.14 * u), 0.19 * u, 0.16 * u)

    # Шапка с мягким изгибом, белой опушкой и качающимся помпоном.
    hat = QPainterPath()
    hat.moveTo(head_c.x() - 1.15 * u, head_c.y() - 0.88 * u)
    hat.cubicTo(
        head_c.x() - 1.18 * u,
        head_c.y() - 2.15 * u,
        head_c.x() + 0.15 * u,
        head_c.y() - 2.35 * u,
        head_c.x() + 1.05 * u + pom_sway,
        head_c.y() - 1.55 * u,
    )
    hat.quadTo(
        head_c.x() + 0.88 * u,
        head_c.y() - 1.10 * u,
        head_c.x() + 1.12 * u,
        head_c.y() - 0.88 * u,
    )
    hat.closeSubpath()
    hat_grad = QLinearGradient(
        head_c.x() - 1.1 * u, head_c.y() - 2.2 * u, head_c.x() + 1.1 * u, head_c.y() - 0.9 * u
    )
    hat_grad.setColorAt(0.0, pal["red_light"])
    hat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setBrush(hat_grad)
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.drawPath(hat)

    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur_shade"])
    painter.drawRoundedRect(
        QRectF(head_c.x() - 1.28 * u, head_c.y() - 1.08 * u, 2.56 * u, 0.50 * u),
        0.24 * u,
        0.24 * u,
    )
    painter.setBrush(pal["fur"])
    painter.drawRoundedRect(
        QRectF(head_c.x() - 1.28 * u, head_c.y() - 1.14 * u, 2.56 * u, 0.44 * u),
        0.22 * u,
        0.22 * u,
    )
    pom_c = QPointF(head_c.x() + 1.10 * u + pom_sway, head_c.y() - 1.55 * u)
    painter.setBrush(pal["fur_shade"])
    painter.drawEllipse(QPointF(pom_c.x(), pom_c.y() + 0.06 * u), 0.35 * u, 0.35 * u)
    painter.setBrush(pal["fur"])
    painter.drawEllipse(pom_c, 0.34 * u, 0.34 * u)


def _draw_open_sack(
    painter: QPainter,
    center: QPointF,
    half_w: float,
    half_h: float,
    pal: dict[str, QColor],
    fill: float = 0.0,
    tilt: float = -7.0,
) -> QPointF:
    """Открытый мешок: тёмное горло, внутри растёт снежная горка.

    Возвращает точку горловины в системе координат вызывающего кода —
    туда «втягиваются» снежинки.
    """
    fill = _clamp(fill)
    painter.save()
    painter.translate(center)
    painter.rotate(tilt)

    # Полотно: широкое у днища, сужается к открытой горловине.
    body = QPainterPath()
    body.moveTo(-0.62 * half_w, -0.84 * half_h)
    body.cubicTo(
        -half_w * 1.20, -0.30 * half_h,
        -half_w * 1.12, half_h * 0.74,
        -half_w * 0.40, half_h * 0.96,
    )
    body.cubicTo(
        -half_w * 0.12, half_h * 1.07,
        half_w * 0.12, half_h * 1.07,
        half_w * 0.40, half_h * 0.96,
    )
    body.cubicTo(
        half_w * 1.12, half_h * 0.74,
        half_w * 1.20, -0.30 * half_h,
        0.62 * half_w, -0.84 * half_h,
    )
    body.quadTo(0.0, -0.66 * half_h, -0.62 * half_w, -0.84 * half_h)
    body.closeSubpath()
    grad = QLinearGradient(-half_w, -half_h, half_w, half_h)
    grad.setColorAt(0.0, QColor("#C08A4E"))
    grad.setColorAt(0.55, QColor("#A56E41"))
    grad.setColorAt(1.0, QColor("#7A4C24"))
    painter.setPen(QPen(QColor("#5E3A18"), max(0.7, half_h * 0.035)))
    painter.setBrush(grad)
    painter.drawPath(body)

    # Мягкие вертикальные складки ткани.
    painter.setPen(QPen(QColor(94, 58, 24, 110), max(0.6, half_h * 0.03)))
    painter.setBrush(Qt.NoBrush)
    for dx, bend in ((-0.36, -0.10), (0.26, 0.10)):
        fold = QPainterPath()
        fold.moveTo(dx * half_w, -0.50 * half_h)
        fold.quadTo(
            (dx + bend) * half_w,
            0.12 * half_h,
            (dx + bend * 0.6) * half_w,
            0.84 * half_h,
        )
        painter.drawPath(fold)

    # Горло: тёмный провал и снег внутри, горка растёт с наполнением.
    mouth_y = -0.84 * half_h
    mouth_rect = QRectF(
        -0.60 * half_w,
        mouth_y - 0.20 * half_h,
        1.20 * half_w,
        0.40 * half_h,
    )
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#42280F"))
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
    painter.setBrush(QColor("#F2F8FF"))
    painter.drawEllipse(
        QPointF(0.0, surface_y + 0.17 * half_h),
        0.64 * half_w,
        0.22 * half_h,
    )
    painter.restore()

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor("#6B4420"), max(0.8, half_h * 0.045)))
    painter.drawEllipse(QPointF(0.0, mouth_y), 0.62 * half_w, 0.21 * half_h)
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
    painter.drawEllipse(QPointF(0.0, 0.45 * u), 1.95 * u, 0.32 * u)

    # Ноги и валенки с белой опушкой.
    left_x = -0.58 * u + swing * u * 0.72
    right_x = 0.58 * u - swing * u * 0.72
    painter.setPen(QPen(pal["red_dark"], max(1.6, 0.42 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(-0.42 * u, -2.1 * u), QPointF(left_x, -0.55 * u))
    painter.drawLine(QPointF(0.42 * u, -2.1 * u), QPointF(right_x, -0.55 * u))

    painter.setPen(Qt.NoPen)
    for bx in (left_x, right_x):
        painter.setBrush(pal["boot_sole"])
        painter.drawRoundedRect(QRectF(bx - 0.44 * u, -0.18 * u, 0.94 * u, 0.36 * u), 0.16 * u, 0.16 * u)
        painter.setBrush(pal["boot"])
        painter.drawRoundedRect(QRectF(bx - 0.40 * u, -1.05 * u, 0.80 * u, 1.00 * u), 0.24 * u, 0.24 * u)
        painter.setBrush(pal["fur"])
        painter.drawRoundedRect(QRectF(bx - 0.44 * u, -1.18 * u, 0.88 * u, 0.30 * u), 0.14 * u, 0.14 * u)

    # Шуба с объёмным градиентом.
    coat = QPainterPath()
    coat.moveTo(-1.12 * u, -8.15 * u)
    coat.quadTo(-1.42 * u, -4.9 * u, -1.52 * u, -1.65 * u)
    coat.quadTo(0.0, -0.95 * u, 1.52 * u, -1.65 * u)
    coat.quadTo(1.42 * u, -4.9 * u, 1.12 * u, -8.15 * u)
    coat.quadTo(0.0, -8.65 * u, -1.12 * u, -8.15 * u)
    coat.closeSubpath()
    coat_grad = QLinearGradient(-1.5 * u, 0.0, 1.5 * u, 0.0)
    coat_grad.setColorAt(0.0, pal["red_dark"])
    coat_grad.setColorAt(0.48, pal["red_light"])
    coat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.setBrush(coat_grad)
    painter.drawPath(coat)

    # Золотой узор на подоле над опушкой.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["gold"])
    for idx in range(-3, 4):
        painter.drawEllipse(QPointF(idx * 0.36 * u, -2.30 * u + abs(idx) * 0.03 * u), 0.07 * u, 0.07 * u)

    # Белая опушка снизу, по центру и воротник.
    hem = QPainterPath()
    hem.moveTo(-1.56 * u, -2.08 * u)
    hem.quadTo(0.0, -1.52 * u, 1.56 * u, -2.08 * u)
    hem.lineTo(1.58 * u, -1.52 * u)
    hem.quadTo(0.0, -0.90 * u, -1.58 * u, -1.52 * u)
    hem.closeSubpath()
    painter.setBrush(pal["fur"])
    painter.drawPath(hem)

    trim = QPainterPath()
    trim.moveTo(-0.24 * u, -8.10 * u)
    trim.lineTo(0.24 * u, -8.10 * u)
    trim.lineTo(0.32 * u, -1.85 * u)
    trim.lineTo(-0.32 * u, -1.85 * u)
    trim.closeSubpath()
    painter.drawPath(trim)

    painter.drawRoundedRect(QRectF(-1.20 * u, -8.28 * u, 2.40 * u, 0.48 * u), 0.24 * u, 0.24 * u)

    # Пояс с двойной золотой пряжкой.
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(QRectF(-1.26 * u, -5.65 * u, 2.52 * u, 0.54 * u), 0.14 * u, 0.14 * u)
    painter.setBrush(pal["gold"])
    painter.drawRoundedRect(QRectF(-0.34 * u, -5.75 * u, 0.68 * u, 0.74 * u), 0.12 * u, 0.12 * u)
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(QRectF(-0.15 * u, -5.56 * u, 0.30 * u, 0.36 * u), 0.06 * u, 0.06 * u)

    # Руки и атрибуты.
    arm_pen = QPen(pal["red"], max(1.6, 0.42 * u), Qt.SolidLine, Qt.RoundCap)
    if pose == "climb":
        painter.setPen(arm_pen)
        painter.drawLine(QPointF(-1.02 * u, -7.50 * u), QPointF(-1.45 * u, -9.25 * u))
        painter.drawLine(QPointF(1.02 * u, -7.50 * u), QPointF(1.45 * u, -9.25 * u))
        _draw_mitten(painter, QPointF(-1.45 * u, -9.25 * u), u, pal, thumb_dir=1.0)
        _draw_mitten(painter, QPointF(1.45 * u, -9.25 * u), u, pal, thumb_dir=-1.0)
    else:
        # Левая рука.
        if pose == "wave":
            elbow = QPointF(-1.55 * u, -8.90 * u)
            hand_l = QPointF(-1.72 * u + wave * 0.32 * u, -10.10 * u - wave * 0.22 * u)
        else:
            elbow = QPointF(-1.42 * u, -5.85 * u + swing * 0.65 * u)
            hand_l = QPointF(-1.62 * u, -4.45 * u + swing * 0.90 * u)
        painter.setPen(arm_pen)
        painter.drawLine(QPointF(-1.02 * u, -7.45 * u), elbow)
        painter.drawLine(elbow, hand_l)
        _draw_mitten(painter, hand_l, u, pal, thumb_dir=1.0)

        # Правая рука и предмет (посох, подарок, флажок).
        if pose == "gift":
            hand_r = QPointF(1.55 * u, -5.60 * u - wave * 0.22 * u)
            painter.setPen(arm_pen)
            painter.drawLine(QPointF(1.02 * u, -7.45 * u), hand_r)
            # Подарочная коробка с бантом.
            box = QRectF(1.18 * u, -5.25 * u - wave * 0.16 * u, 1.55 * u, 1.45 * u)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#2F80ED"))
            painter.drawRoundedRect(box, 0.24 * u, 0.24 * u)
            painter.setBrush(pal["gold"])
            painter.drawRect(QRectF(box.center().x() - 0.16 * u, box.top(), 0.32 * u, box.height()))
            painter.drawRect(QRectF(box.left(), box.center().y() - 0.16 * u, box.width(), 0.32 * u))
            draw_sparkle_star(
                painter,
                QPointF(box.center().x(), box.top() - 0.32 * u),
                0.42 * u,
                0.18 * u,
                pal["gold"],
                glow=True,
            )
            _draw_mitten(painter, hand_r, u, pal, thumb_dir=-1.0)
        elif pose == "flag":
            hand_r = QPointF(1.62 * u, -6.20 * u - wave * 0.28 * u)
            painter.setPen(arm_pen)
            painter.drawLine(QPointF(1.02 * u, -7.45 * u), hand_r)
            pole_top = QPointF(1.88 * u, -10.35 * u - wave * 0.25 * u)
            painter.setPen(QPen(pal["wood_light"], max(1.2, 0.16 * u), Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(1.70 * u, -3.50 * u), pole_top)
            flag = QPainterPath()
            flag.moveTo(pole_top.x(), pole_top.y() + 0.12 * u)
            flag.lineTo(pole_top.x() + 1.45 * u, pole_top.y() + 0.55 * u + wave * 0.2 * u)
            flag.lineTo(pole_top.x(), pole_top.y() + 1.05 * u)
            flag.closeSubpath()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#2F80ED"))
            painter.drawPath(flag)
            draw_sparkle_star(painter, pole_top, 0.30 * u, 0.13 * u, pal["gold"], glow=False)
            _draw_mitten(painter, hand_r, u, pal, thumb_dir=-1.0)
        else:
            hand_r = QPointF(1.68 * u, -5.50 * u)
            painter.setPen(arm_pen)
            painter.drawLine(QPointF(1.02 * u, -7.45 * u), hand_r)
            staff_top = QPointF(1.94 * u, -10.20 * u)
            painter.setPen(QPen(pal["wood"], max(1.4, 0.18 * u), Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(2.04 * u, 0.15 * u), staff_top)
            draw_sparkle_star(
                painter,
                staff_top,
                0.56 * u,
                0.24 * u,
                pal["gold"],
                points=6,
                glow=True,
                rotation=phase * 0.6,
            )
            _draw_mitten(painter, hand_r, u, pal, thumb_dir=-1.0)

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
    painter.drawEllipse(QPointF(0.0, 0.45 * u), 2.55 * u, 0.34 * u)
    painter.drawEllipse(QPointF(-2.95 * u, 0.32 * u), 1.15 * u, 0.24 * u)

    # Мешок стоит на снегу слева: он растёт по мере того, как копится снег.
    sack_w = (0.95 + 0.38 * fill) * u
    sack_h = (1.45 + 0.45 * fill) * u
    sack_c = QPointF(-2.95 * u, -sack_h * 1.02 - 0.02 * u)
    mouth = _draw_open_sack(painter, sack_c, sack_w, sack_h, pal, fill)

    # Короткие ноги и большие валенки.
    left_x = -0.78 * u + swing * 0.55 * u
    right_x = 0.78 * u - swing * 0.55 * u
    painter.setPen(
        QPen(pal["red_dark"], max(1.8, 0.52 * u), Qt.SolidLine, Qt.RoundCap)
    )
    painter.drawLine(QPointF(-0.55 * u, -2.05 * u), QPointF(left_x, -0.62 * u))
    painter.drawLine(QPointF(0.55 * u, -2.05 * u), QPointF(right_x, -0.62 * u))
    painter.setPen(Qt.NoPen)
    for bx in (left_x, right_x):
        painter.setBrush(pal["boot_sole"])
        painter.drawRoundedRect(
            QRectF(bx - 0.52 * u, -0.20 * u, 1.08 * u, 0.40 * u),
            0.18 * u, 0.18 * u,
        )
        painter.setBrush(pal["boot"])
        painter.drawRoundedRect(
            QRectF(bx - 0.47 * u, -1.20 * u, 0.94 * u, 1.04 * u),
            0.26 * u, 0.26 * u,
        )
        painter.setBrush(pal["fur"])
        painter.drawRoundedRect(
            QRectF(bx - 0.50 * u, -1.33 * u, 1.00 * u, 0.30 * u),
            0.15 * u, 0.15 * u,
        )

    # Шуба: широкий круглый живот.
    coat = QPainterPath()
    coat.moveTo(-1.30 * u, -7.55 * u)
    coat.quadTo(-1.98 * u, -6.15 * u, -2.12 * u, -4.30 * u)
    coat.quadTo(-2.05 * u, -2.35 * u, -1.62 * u, -1.60 * u)
    coat.quadTo(0.0, -1.25 * u, 1.62 * u, -1.60 * u)
    coat.quadTo(2.05 * u, -2.35 * u, 2.12 * u, -4.30 * u)
    coat.quadTo(1.98 * u, -6.15 * u, 1.30 * u, -7.55 * u)
    coat.quadTo(0.0, -8.05 * u, -1.30 * u, -7.55 * u)
    coat.closeSubpath()
    coat_grad = QLinearGradient(-2.1 * u, 0.0, 2.1 * u, 0.0)
    coat_grad.setColorAt(0.0, pal["red_dark"])
    coat_grad.setColorAt(0.48, pal["red_light"])
    coat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.setBrush(coat_grad)
    painter.drawPath(coat)

    # Белая опушка по подолу.
    hem = QPainterPath()
    hem.moveTo(-1.68 * u, -1.72 * u)
    hem.quadTo(0.0, -1.32 * u, 1.68 * u, -1.72 * u)
    hem.lineTo(1.70 * u, -1.30 * u)
    hem.quadTo(0.0, -0.92 * u, -1.70 * u, -1.30 * u)
    hem.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur"])
    painter.drawPath(hem)

    # Воротник и пояс с большой пряжкой поверх живота.
    painter.drawRoundedRect(
        QRectF(-1.34 * u, -7.92 * u, 2.68 * u, 0.48 * u), 0.24 * u, 0.24 * u
    )
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(
        QRectF(-2.02 * u, -4.52 * u, 4.04 * u, 0.50 * u), 0.16 * u, 0.16 * u
    )
    painter.setBrush(pal["gold"])
    painter.drawRoundedRect(
        QRectF(-0.62 * u, -4.74 * u, 1.24 * u, 0.92 * u), 0.14 * u, 0.14 * u
    )
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(
        QRectF(-0.26 * u, -4.50 * u, 0.52 * u, 0.46 * u), 0.08 * u, 0.08 * u
    )

    # Руки: левая держит верёвку мешка, правая — посох.
    arm_pen = QPen(pal["red"], max(1.8, 0.50 * u), Qt.SolidLine, Qt.RoundCap)
    painter.setPen(arm_pen)
    elbow_l = QPointF(-1.98 * u, -6.00 * u)
    hand_l = QPointF(-2.18 * u, -4.42 * u)
    painter.drawLine(QPointF(-1.18 * u, -7.30 * u), elbow_l)
    painter.drawLine(elbow_l, hand_l)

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
    painter.drawEllipse(knot, 0.12 * u, 0.12 * u)
    painter.setBrush(pal["gold_dark"])
    painter.drawEllipse(knot, 0.06 * u, 0.06 * u)
    _draw_mitten(painter, hand_l, u * 1.05, pal, thumb_dir=1.0)

    hand_r = QPointF(2.05 * u, -5.45 * u)
    painter.setPen(arm_pen)
    painter.drawLine(QPointF(1.18 * u, -7.30 * u), hand_r)
    _draw_mitten(painter, hand_r, u * 1.05, pal, thumb_dir=-1.0)

    # Посох со звездой.
    staff_x = 2.35 * u
    painter.setPen(
        QPen(pal["wood"], max(1.5, 0.20 * u), Qt.SolidLine, Qt.RoundCap)
    )
    painter.drawLine(QPointF(staff_x, 0.15 * u), QPointF(staff_x, -10.35 * u))
    draw_sparkle_star(
        painter,
        QPointF(staff_x, -10.35 * u),
        0.55 * u,
        0.24 * u,
        pal["gold"],
        points=6,
        glow=True,
        rotation=phase * 0.6,
    )

    # Голова чуть крупнее обычной — для полноты.
    _draw_santa_head(
        painter,
        QPointF(0.0, -9.35 * u),
        u * 1.02,
        phase,
        pal,
        pom_sway=pom_sway,
    )

    # Снежинки: снег с земли затягивает в открытую горловину мешка.
    start = QPointF(mouth.x() - 1.95 * u, -0.10 * u)
    ctrl = QPointF(mouth.x() - 1.35 * u, mouth.y() - 0.85 * u)
    flake_base = QColor("#FFFFFF") if Theme.is_dark() else QColor("#7FA9D6")
    for index in range(5):
        k = (phase * 0.42 + index / 5.0) % 1.0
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
        draw_snowflake(
            painter,
            QPointF(fx, fy),
            (0.24 - 0.11 * k) * u,
            color,
            angle=k * 3.0 + index,
            line_width=max(0.7, 0.035 * u),
        )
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
    painter.drawEllipse(QPointF(0.0, 0.45 * u), 2.4 * u, 0.30 * u)
    painter.translate(0.0, -bob)

    # Задние ноги с валенками.
    painter.setPen(QPen(pal["red_dark"], max(1.4, 0.34 * u), Qt.SolidLine, Qt.RoundCap))
    for ox, shift in ((-1.30, step * 0.24), (-0.88, -step * 0.24)):
        foot_pt = QPointF((ox - 0.28 + shift) * u, -0.12 * u)
        painter.drawLine(QPointF(ox * u, -1.40 * u), foot_pt)
        painter.setPen(Qt.NoPen)
        painter.setBrush(pal["boot"])
        painter.drawRoundedRect(
            QRectF(foot_pt.x() - 0.28 * u, foot_pt.y() - 0.18 * u, 0.56 * u, 0.38 * u),
            0.15 * u,
            0.15 * u,
        )
        painter.setBrush(pal["fur"])
        painter.drawRoundedRect(
            QRectF(foot_pt.x() - 0.24 * u, foot_pt.y() - 0.28 * u, 0.48 * u, 0.16 * u),
            0.08 * u,
            0.08 * u,
        )
        painter.setPen(QPen(pal["red_dark"], max(1.4, 0.34 * u), Qt.SolidLine, Qt.RoundCap))

    # Туловище.
    body = QRectF(-1.55 * u, -2.95 * u, 3.10 * u, 2.00 * u)
    gradient = QLinearGradient(0.0, body.top(), 0.0, body.bottom())
    gradient.setColorAt(0.0, pal["red_light"])
    gradient.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], max(0.7, 0.05 * u)))
    painter.setBrush(gradient)
    painter.drawEllipse(body)
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur"])
    painter.drawEllipse(QRectF(-1.42 * u, -1.42 * u, 2.84 * u, 0.46 * u))

    # Мешок подарков на спине с золотой лентой.
    sack = QPointF(-0.52 * u, -3.45 * u)
    painter.setBrush(QColor("#8C5A33"))
    painter.drawEllipse(sack, 0.64 * u, 0.54 * u)
    painter.setBrush(QColor("#A56E41"))
    painter.drawEllipse(QPointF(sack.x() - 0.10 * u, sack.y() - 0.12 * u), 0.36 * u, 0.26 * u)
    painter.setBrush(pal["gold"])
    painter.drawRoundedRect(QRectF(sack.x() - 0.24 * u, sack.y() - 0.58 * u, 0.48 * u, 0.16 * u), 0.07 * u, 0.07 * u)
    painter.setBrush(QColor("#8C5A33"))
    painter.drawEllipse(QPointF(sack.x(), sack.y() - 0.68 * u), 0.26 * u, 0.16 * u)

    # Передние руки с варежками.
    for ox, shift in ((0.78, -step * 0.24), (1.16, step * 0.24)):
        painter.setPen(QPen(pal["red"], max(1.4, 0.34 * u), Qt.SolidLine, Qt.RoundCap))
        hand_pt = QPointF((ox + 0.24 + shift) * u, -0.16 * u)
        painter.drawLine(QPointF(ox * u, -1.52 * u), hand_pt)
        _draw_mitten(painter, hand_pt, u * 0.85, pal, thumb_dir=-1.0)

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
    """Дед Мороз сидит на снежном карнизе на углу карточки.

    Если ``ready=False`` — спокойно ждёт выбора ученика со свитком.
    Если ``ready=True`` — поднимает светящийся фонарик/звёздочку и машет.
    """
    pal = _santa_palette()
    dark = Theme.is_dark()
    head_y = 36.0
    breath = math.sin(phase * 1.8) * 1.0

    # Мягкая тень под карнизом.
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["shadow"])
    painter.drawEllipse(QPointF(cx, seat + 20.0), 54.0, 9.0)

    # Ноги слегка покачиваются.
    swing_left = math.sin(phase * 1.7) * 3.4
    swing_right = math.sin(phase * 1.7 + 0.65) * 3.4
    painter.setPen(QPen(pal["red_dark"], 13.0, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(cx - 12.0, seat - 2.0), QPointF(cx - 20.0, seat + 40.0))
    painter.drawLine(QPointF(cx - 20.0, seat + 40.0), QPointF(cx - 19.0 + swing_left, seat + 70.0))
    painter.drawLine(QPointF(cx + 12.0, seat - 2.0), QPointF(cx + 22.0, seat + 38.0))
    painter.drawLine(QPointF(cx + 22.0, seat + 38.0), QPointF(cx + 23.0 + swing_right, seat + 68.0))

    # Валенки с белыми манжетами.
    painter.setPen(Qt.NoPen)
    for offset_x, offset_y, angle in (
        (cx - 19.0 + swing_left, seat + 70.0, -7.0),
        (cx + 23.0 + swing_right, seat + 68.0, 7.0),
    ):
        painter.save()
        painter.translate(offset_x, offset_y)
        painter.rotate(angle)
        painter.setBrush(pal["boot"])
        painter.drawRoundedRect(QRectF(-10.0, -12.0, 20.0, 26.0), 8.0, 8.0)
        painter.setBrush(pal["fur"])
        painter.drawRoundedRect(QRectF(-11.0, -14.0, 22.0, 7.0), 3.5, 3.5)
        painter.setBrush(pal["boot_sole"])
        painter.drawEllipse(QRectF(-13.0, 5.0, 26.0, 12.0))
        painter.restore()

    # Снежный карниз с плавным изгибом и парой ледяных сосулек по правому краю.
    snow_grad = QLinearGradient(0.0, seat - 8.0, 0.0, seat + 16.0)
    snow_grad.setColorAt(0.0, QColor(255, 255, 255))
    snow_grad.setColorAt(1.0, QColor(214, 229, 246) if not dark else QColor(196, 214, 238))
    painter.setBrush(snow_grad)
    painter.setPen(QPen(QColor(175, 204, 236, 130), 1.0))
    cornice = QPainterPath()
    cornice.moveTo(cx - 56.0, seat + 10.0)
    cornice.cubicTo(cx - 54.0, seat - 4.0, cx - 22.0, seat - 5.0, cx, seat - 3.0)
    cornice.cubicTo(cx + 24.0, seat - 5.0, cx + 52.0, seat - 2.0, cx + 56.0, seat + 12.0)
    cornice.cubicTo(cx + 36.0, seat + 19.0, cx - 32.0, seat + 19.0, cx - 56.0, seat + 10.0)
    cornice.closeSubpath()
    painter.drawPath(cornice)

    # Маленькие сосульки под правым краем карниза.
    painter.setPen(Qt.NoPen)
    icicle_grad = QLinearGradient(0.0, seat + 12.0, 0.0, seat + 32.0)
    icicle_grad.setColorAt(0.0, QColor(228, 243, 255, 220))
    icicle_grad.setColorAt(1.0, QColor(156, 205, 245, 110))
    painter.setBrush(icicle_grad)
    for ix, ih in ((cx + 34.0, 15.0), (cx + 44.0, 11.0), (cx - 44.0, 10.0)):
        icicle = QPainterPath()
        icicle.moveTo(ix - 3.0, seat + 12.0)
        icicle.lineTo(ix + 3.0, seat + 12.0)
        icicle.lineTo(ix, seat + 12.0 + ih)
        icicle.closeSubpath()
        painter.drawPath(icicle)

    # Шуба.
    painter.save()
    painter.translate(0.0, breath)
    coat = QPainterPath()
    coat.moveTo(cx - 27.0, seat - 50.0)
    coat.quadTo(cx - 32.0, seat - 22.0, cx - 31.0, seat + 2.0)
    coat.quadTo(cx, seat + 11.0, cx + 31.0, seat + 2.0)
    coat.quadTo(cx + 32.0, seat - 22.0, cx + 27.0, seat - 50.0)
    coat.quadTo(cx, seat - 58.0, cx - 27.0, seat - 50.0)
    coat.closeSubpath()
    coat_grad = QLinearGradient(cx - 31.0, 0.0, cx + 31.0, 0.0)
    coat_grad.setColorAt(0.0, pal["red_dark"])
    coat_grad.setColorAt(0.5, pal["red_light"])
    coat_grad.setColorAt(1.0, pal["red_dark"])
    painter.setPen(QPen(pal["outline"], 1.0))
    painter.setBrush(coat_grad)
    painter.drawPath(coat)

    hem = QPainterPath()
    hem.moveTo(cx - 31.0, seat - 2.0)
    hem.quadTo(cx, seat + 7.0, cx + 31.0, seat - 2.0)
    hem.lineTo(cx + 31.0, seat + 6.0)
    hem.quadTo(cx, seat + 15.0, cx - 31.0, seat + 6.0)
    hem.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.setBrush(pal["fur"])
    painter.drawPath(hem)

    trim = QPainterPath()
    trim.moveTo(cx - 5.0, seat - 49.0)
    trim.lineTo(cx + 5.0, seat - 49.0)
    trim.lineTo(cx + 7.0, seat + 4.0)
    trim.lineTo(cx - 7.0, seat + 4.0)
    trim.closeSubpath()
    painter.drawPath(trim)

    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(QRectF(cx - 30.0, seat - 26.0, 60.0, 8.0), 3.0, 3.0)
    painter.setBrush(pal["gold"])
    painter.drawRoundedRect(QRectF(cx - 6.5, seat - 28.5, 13.0, 13.5), 2.5, 2.5)
    painter.setBrush(pal["belt"])
    painter.drawRoundedRect(QRectF(cx - 2.6, seat - 24.5, 5.2, 5.5), 1.0, 1.0)

    # Руки: в режиме ожидания держит свиток, при готовом ученике — фонарик-звёздочку и машет.
    arm_pen = QPen(pal["red"], 8.5, Qt.SolidLine, Qt.RoundCap)
    if ready:
        wave = math.sin(phase * 3.8) * 5.0
        left_hand = QPointF(cx - 42.0, seat - 36.0 + wave)
        right_hand = QPointF(cx + 42.0, seat - 22.0)
        painter.setPen(arm_pen)
        painter.drawLine(QPointF(cx - 26.0, seat - 46.0), left_hand)
        painter.drawLine(QPointF(cx + 26.0, seat - 46.0), right_hand)
        # Фонарик с тёплым сиянием в правой руке.
        lantern_c = QPointF(right_hand.x() + 2.0, right_hand.y() + 14.0)
        painter.setPen(QPen(pal["gold_dark"], 1.5))
        painter.drawLine(right_hand, QPointF(lantern_c.x(), lantern_c.y() - 7.0))
        glow = QRadialGradient(lantern_c, 18.0)
        glow.setColorAt(0.0, QColor(255, 232, 130, 175))
        glow.setColorAt(1.0, QColor(255, 232, 130, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(lantern_c, 18.0, 18.0)
        painter.setBrush(QColor("#FFF0A6"))
        painter.drawRoundedRect(QRectF(lantern_c.x() - 5.5, lantern_c.y() - 7.0, 11.0, 13.0), 3.0, 3.0)
        painter.setBrush(pal["gold_dark"])
        painter.drawRect(QRectF(lantern_c.x() - 6.5, lantern_c.y() - 8.5, 13.0, 2.5))
        painter.drawRect(QRectF(lantern_c.x() - 6.5, lantern_c.y() + 5.0, 13.0, 2.5))
        _draw_mitten(painter, left_hand, 16.0, pal, thumb_dir=1.0)
        _draw_mitten(painter, right_hand, 16.0, pal, thumb_dir=-1.0)
    else:
        left_hand = QPointF(cx - 34.0, seat - 12.0)
        right_hand = QPointF(cx + 34.0, seat - 12.0)
        painter.setPen(arm_pen)
        painter.drawLine(QPointF(cx - 26.0, seat - 46.0), left_hand)
        painter.drawLine(QPointF(cx + 26.0, seat - 46.0), right_hand)
        # Свёрнутый свиток списка.
        painter.setPen(QPen(QColor("#C8A878"), 1.0))
        painter.setBrush(QColor("#FFF6DC"))
        painter.drawRoundedRect(QRectF(cx - 30.0, seat - 14.0, 60.0, 12.0), 5.0, 5.0)
        painter.setBrush(pal["red"])
        painter.drawRect(QRectF(cx - 2.5, seat - 14.5, 5.0, 13.0))
        _draw_mitten(painter, left_hand, 15.0, pal, thumb_dir=1.0)
        _draw_mitten(painter, right_hand, 15.0, pal, thumb_dir=-1.0)

    # Голова.
    _draw_santa_head(
        painter,
        QPointF(cx, head_y),
        14.8,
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
    """Рисует объёмного снеговика с шарфом цвета темы.

    ``mood``:
    - ``"cheer"`` — весёлый снеговик с шапкой и флажком;
    - ``"cocoa"`` — уютный снеговик с кружкой горячего какао;
    - ``"sad"`` — сочувствующий, но ободряющий снеговик с ведёрком.
    """
    painter.save()
    painter.translate(cx, feet_y)
    u = height / 10.0
    dark = Theme.is_dark()
    scarf = QColor(scarf_color) if scarf_color is not None else QColor(Theme.PRIMARY)
    scarf_dark = scarf.darker(130)
    coal = QColor("#322E3B")
    white = QColor(255, 255, 255)
    shade = QColor(206, 224, 246) if not dark else QColor(194, 214, 238)
    rim = QColor(168, 198, 232, 130)
    wood = QColor("#8A5A2B")

    # Тень.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(25, 48, 86, 36))
    painter.drawEllipse(QPointF(0.0, 0.3 * u), 2.8 * u, 0.42 * u)

    bob = math.sin(phase * 2.0) * 0.06 * u
    painter.translate(0.0, bob)

    # Три снежных шара с объёмным градиентом.
    balls = (
        (QPointF(0.0, -1.65 * u), 2.25 * u, 1.72 * u),
        (QPointF(0.0, -4.10 * u), 1.68 * u, 1.46 * u),
        (QPointF(0.0, -6.30 * u), 1.24 * u, 1.18 * u),
    )
    for center, rx, ry in balls:
        grad = QRadialGradient(QPointF(center.x() - rx * 0.35, center.y() - ry * 0.35), max(rx, ry) * 1.45)
        grad.setColorAt(0.0, white)
        grad.setColorAt(0.65, QColor(246, 250, 255))
        grad.setColorAt(1.0, shade)
        painter.setPen(QPen(rim, max(0.7, 0.06 * u)))
        painter.setBrush(grad)
        painter.drawEllipse(center, rx, ry)

    # Пуговицы-угольки.
    painter.setPen(Qt.NoPen)
    painter.setBrush(coal)
    for by in (-4.55 * u, -3.95 * u, -3.35 * u):
        painter.drawEllipse(QPointF(0.0, by), 0.16 * u, 0.16 * u)

    # Шарфик (с развевающимся хвостиком).
    tail_sway = math.sin(phase * 2.2) * 0.16 * u
    painter.setBrush(scarf_dark)
    tail = QPainterPath()
    tail.moveTo(0.45 * u, -5.25 * u)
    tail.lineTo(1.25 * u + tail_sway, -3.95 * u)
    tail.lineTo(0.72 * u + tail_sway, -3.78 * u)
    tail.lineTo(0.18 * u, -5.05 * u)
    tail.closeSubpath()
    painter.drawPath(tail)

    painter.setBrush(scarf)
    painter.drawRoundedRect(QRectF(-1.32 * u, -5.52 * u, 2.64 * u, 0.56 * u), 0.28 * u, 0.28 * u)
    painter.setBrush(QColor(255, 255, 255, 70))
    painter.drawRoundedRect(QRectF(-1.10 * u, -5.42 * u, 2.20 * u, 0.14 * u), 0.07 * u, 0.07 * u)

    # Руки-веточки и варежки.
    painter.setPen(QPen(wood, max(1.4, 0.22 * u), Qt.SolidLine, Qt.RoundCap))
    wave = math.sin(phase * 2.8) * 0.26 * u
    if mood == "cocoa":
        painter.drawLine(QPointF(-1.45 * u, -4.40 * u), QPointF(-2.35 * u, -3.80 * u))
        painter.drawLine(QPointF(1.45 * u, -4.40 * u), QPointF(2.25 * u, -4.55 * u + wave * 0.4))
        # Кружка с горячим какао.
        mug = QRectF(1.85 * u, -4.85 * u + wave * 0.4, 0.92 * u, 0.85 * u)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#D62F2F"))
        painter.drawRoundedRect(mug, 0.16 * u, 0.16 * u)
        painter.setBrush(QColor("#6E3B1E"))
        painter.drawEllipse(QPointF(mug.center().x(), mug.top() + 0.08 * u), 0.38 * u, 0.12 * u)
        painter.setPen(QPen(QColor(255, 255, 255, 165), max(1.0, 0.10 * u), Qt.SolidLine, Qt.RoundCap))
        for sx in (-0.16 * u, 0.16 * u):
            painter.drawLine(
                QPointF(mug.center().x() + sx, mug.top() - 0.12 * u),
                QPointF(mug.center().x() + sx + math.sin(phase * 3.0 + sx) * 0.12 * u, mug.top() - 0.58 * u),
            )
    else:
        left_end = QPointF(-2.55 * u, -4.95 * u - wave * 0.8 if mood == "cheer" else -3.65 * u)
        right_end = QPointF(2.55 * u, -5.05 * u + wave)
        painter.drawLine(QPointF(-1.45 * u, -4.45 * u), left_end)
        painter.drawLine(QPointF(1.45 * u, -4.45 * u), right_end)
        painter.setPen(Qt.NoPen)
        painter.setBrush(scarf)
        painter.drawEllipse(left_end, 0.28 * u, 0.26 * u)
        painter.drawEllipse(right_end, 0.28 * u, 0.26 * u)
        if mood == "cheer":
            painter.setPen(QPen(wood, max(1.2, 0.14 * u), Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(right_end, QPointF(right_end.x() + 0.15 * u, right_end.y() - 2.0 * u))
            flag = QPainterPath()
            flag.moveTo(right_end.x() + 0.15 * u, right_end.y() - 2.0 * u)
            flag.lineTo(right_end.x() + 1.35 * u, right_end.y() - 1.55 * u)
            flag.lineTo(right_end.x() + 0.15 * u, right_end.y() - 1.10 * u)
            flag.closeSubpath()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#F2C94C"))
            painter.drawPath(flag)

    # Лицо: глаза с бликами, брови, нос-морковка, рот.
    blink = _blink_factor(phase + 1.2)
    painter.setPen(Qt.NoPen)
    painter.setBrush(coal)
    for sx in (-0.40 * u, 0.40 * u):
        painter.drawEllipse(QPointF(sx, -6.58 * u), 0.15 * u, 0.17 * u * blink)
        if blink > 0.5:
            painter.setBrush(white)
            painter.drawEllipse(QPointF(sx - 0.04 * u, -6.64 * u), 0.045 * u, 0.045 * u)
            painter.setBrush(coal)

    # Румянец.
    painter.setBrush(QColor(238, 132, 126, 105))
    painter.drawEllipse(QPointF(-0.68 * u, -6.22 * u), 0.24 * u, 0.15 * u)
    painter.drawEllipse(QPointF(0.68 * u, -6.22 * u), 0.24 * u, 0.15 * u)

    # Нос-морковка.
    nose = QPainterPath()
    nose.moveTo(-0.04 * u, -6.34 * u)
    nose.lineTo(0.88 * u, -6.08 * u)
    nose.lineTo(-0.04 * u, -5.94 * u)
    nose.closeSubpath()
    painter.setBrush(QColor("#F2994A"))
    painter.drawPath(nose)

    # Выражение лица.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(coal, max(1.1, 0.14 * u), Qt.SolidLine, Qt.RoundCap))
    mouth = QPainterPath()
    if mood == "cheer":
        mouth.moveTo(-0.42 * u, -5.78 * u)
        mouth.quadTo(0.0, -5.42 * u, 0.42 * u, -5.78 * u)
    elif mood == "cocoa":
        mouth.moveTo(-0.34 * u, -5.68 * u)
        mouth.quadTo(0.0, -5.58 * u, 0.34 * u, -5.68 * u)
    else:
        mouth.moveTo(-0.38 * u, -5.55 * u)
        mouth.quadTo(0.0, -5.85 * u, 0.38 * u, -5.55 * u)
    painter.drawPath(mouth)

    # Головной убор: шапочка или ведёрко.
    painter.setPen(Qt.NoPen)
    if mood in ("cheer", "cocoa"):
        painter.setBrush(scarf)
        cap = QPainterPath()
        cap.moveTo(-1.05 * u, -7.25 * u)
        cap.quadTo(0.0, -8.75 * u, 1.05 * u, -7.25 * u)
        cap.closeSubpath()
        painter.drawPath(cap)
        painter.setBrush(white)
        painter.drawRoundedRect(QRectF(-1.14 * u, -7.45 * u, 2.28 * u, 0.38 * u), 0.19 * u, 0.19 * u)
        painter.drawEllipse(QPointF(0.0, -8.35 * u), 0.28 * u, 0.28 * u)
    else:
        painter.save()
        painter.translate(0.08 * u, -7.30 * u)
        painter.rotate(8.0)
        bucket = QPainterPath()
        bucket.moveTo(-0.75 * u, 0.0)
        bucket.lineTo(-0.56 * u, -1.10 * u)
        bucket.lineTo(0.56 * u, -1.10 * u)
        bucket.lineTo(0.75 * u, 0.0)
        bucket.closeSubpath()
        painter.setBrush(QColor("#667483"))
        painter.drawPath(bucket)
        painter.setBrush(QColor("#8292A2"))
        painter.drawRoundedRect(QRectF(-0.88 * u, -0.14 * u, 1.76 * u, 0.28 * u), 0.12 * u, 0.12 * u)
        painter.restore()

    painter.restore()
