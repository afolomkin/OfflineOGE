"""Отрисовка графа «как в ОГЭ»: чёрные точки-вершины и подписи рядом.

`core.draw_graph` рисует букву внутри кружка — для схем дорог это хуже:
у вершины с 4 входящими рёбрами стрелки сливаются с кружком. Здесь
вершина — маленькая точка, подпись стоит рядом (по умолчанию сверху),
стрелки заканчиваются, не доходя до точки.

Белая обводка буквы «режет» линию, поэтому положение подписи подбирается
автоматически: из восьми направлений берётся то, где нет пересечений с
рёбрами, точками и уже поставленными подписями. Явные `label_offsets`
из задания задают только предпочитаемую сторону.

Подключается заменой `core.draw_graph`: сигнатура и возвращаемое значение
совпадают, поэтому `core.render` работает без изменений.
"""

from __future__ import annotations

import math

DOT_RADIUS = 4
ARROW_SIZE = 8
ARROW_GAP = 9
LABEL_GAP = 8
STROKE_WIDTH = 3

# PADDING + BADGE_INDENT + TEXT_WIDTH из core.
RIGHT_LIMIT = 918

# Порядок предпочтения: сверху, снизу, справа, слева, затем диагонали.
DIRECTIONS = (
    (0, -1),
    (0, 1),
    (1, 0),
    (-1, 0),
    (1, -1),
    (-1, -1),
    (1, 1),
    (-1, 1),
)

COST_EDGE = 1000.0
COST_DOT = 800.0
COST_LABEL = 500.0
COST_NEAR_DOT = 400.0
COST_BORDER = 300.0

# Если подпись не помещается вплотную, её относят от вершины на столько пикселей.
DISTANCE_STEPS = (0, 8, 16, 24)


def _arrow(draw, ax: float, ay: float, bx: float, by: float) -> None:
    """Стрелка у конца ребра: острие не доходит до точки-вершины."""
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    tip_x, tip_y = bx - ux * ARROW_GAP, by - uy * ARROW_GAP
    left = (
        tip_x - ux * ARROW_SIZE - uy * ARROW_SIZE * 0.55,
        tip_y - uy * ARROW_SIZE + ux * ARROW_SIZE * 0.55,
    )
    right = (
        tip_x - ux * ARROW_SIZE + uy * ARROW_SIZE * 0.55,
        tip_y - uy * ARROW_SIZE - ux * ARROW_SIZE * 0.55,
    )
    draw.polygon([(tip_x, tip_y), left, right], fill="black")


def _segment_hits_rect(p, q, rect) -> bool:
    """Пересекает ли отрезок ``p``-``q`` прямоугольник ``rect`` (Лиан-Барски)."""
    x0, y0, x1, y1 = rect
    px, py = p
    dx, dy = q[0] - px, q[1] - py
    t0, t1 = 0.0, 1.0
    for p_i, q_i in (
        (-dx, px - x0),
        (dx, x1 - px),
        (-dy, py - y0),
        (dy, y1 - py),
    ):
        if p_i == 0:
            if q_i < 0:
                return False
            continue
        r = q_i / p_i
        if p_i < 0:
            if r > t1:
                return False
            t0 = max(t0, r)
        else:
            if r < t0:
                return False
            t1 = min(t1, r)
        if t0 > t1:
            return False
    return True


def _rects_overlap(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _label_center(px: float, py: float, ux: int, uy: int,
                  w: float, h: float, gap: float) -> tuple[float, float]:
    """Центр подписи: ближайший край (или угол) отстоит от точки на ``gap``."""
    hw, hh = w / 2, h / 2
    if ux and uy:
        disc = 2 * gap * gap - (hw - hh) ** 2
        t = (hw + hh + math.sqrt(disc)) / 2 if disc > 0 else max(hw, hh) + gap
    elif ux:
        t = hw + gap
    else:
        t = hh + gap
    return px + ux * t, py + uy * t


def _preferred_direction(offset) -> tuple[int, int]:
    dx, dy = offset
    ux = 0 if abs(dx) < 1 else (1 if dx > 0 else -1)
    uy = 0 if abs(dy) < 1 else (1 if dy > 0 else -1)
    if ux == 0 and uy == 0:
        return 0, -1
    return ux, uy


def _place_labels(draw, nodes: dict, edges: list, font, offsets: dict,
                  x0: float, y: float, height: int) -> dict:
    """Подбирает для каждой вершины точку-центр подписи без перекрытий."""
    segments = []
    for edge in edges:
        a, b = edge[0], edge[1]
        if a in nodes and b in nodes:
            segments.append(
                (
                    (x0 + nodes[a][0], y + nodes[a][1]),
                    (x0 + nodes[b][0], y + nodes[b][1]),
                )
            )
    dots = [(x0 + nx, y + ny) for nx, ny in nodes.values()]

    degree = {name: 0 for name in nodes}
    for edge in edges:
        a, b = edge[0], edge[1]
        if a in degree:
            degree[a] += 1
        if b in degree:
            degree[b] += 1

    # Сначала ставим подписи самым «занятым» вершинам — им сложнее найти место.
    order = sorted(nodes, key=lambda n: (-degree[n], nodes[n][1], nodes[n][0]))

    placed: list[tuple] = []
    centers: dict[str, tuple[float, float]] = {}
    for name in order:
        px, py = x0 + nodes[name][0], y + nodes[name][1]
        text = str(name)
        probe = draw.textbbox((px, py), text, font=font, anchor="mm")
        w = probe[2] - probe[0]
        h = probe[3] - probe[1]

        directions = []
        if name in offsets:
            directions.append(_preferred_direction(offsets[name]))
        directions.extend(d for d in DIRECTIONS if d not in directions)

        best = None
        for ux, uy in directions:
            for step in DISTANCE_STEPS:
                cx, cy = _label_center(
                    px, py, ux, uy, w, h, DOT_RADIUS + LABEL_GAP + step
                )
                rect = draw.textbbox((cx, cy), text, font=font, anchor="mm")
                padded = (
                    rect[0] - STROKE_WIDTH - 1,
                    rect[1] - STROKE_WIDTH - 1,
                    rect[2] + STROKE_WIDTH + 1,
                    rect[3] + STROKE_WIDTH + 1,
                )
                cost = step * 0.2
                if ux and uy:
                    cost += 0.5
                for p, q in segments:
                    if _segment_hits_rect(p, q, padded):
                        cost += COST_EDGE
                own = math.hypot(cx - px, cy - py)
                for ox, oy in dots:
                    if padded[0] <= ox <= padded[2] and padded[1] <= oy <= padded[3]:
                        cost += COST_DOT
                    elif math.hypot(cx - ox, cy - oy) < own:
                        cost += COST_NEAR_DOT
                for other in placed:
                    if _rects_overlap(padded, other):
                        cost += COST_LABEL
                if padded[1] < y + 2 or padded[3] > y + height - 2:
                    cost += COST_BORDER
                if padded[0] < 2 or padded[2] > RIGHT_LIMIT:
                    cost += COST_BORDER

                if best is None or cost < best[0]:
                    best = (cost, cx, cy, padded)
                if cost < 0.1:
                    break
            if best is not None and best[0] < 0.1:
                break

        _, cx, cy, padded = best
        placed.append(padded)
        centers[name] = (cx, cy)

    return centers


def draw_graph(draw, y: int, spec: dict, font) -> int:
    """Граф: точки-вершины, подписи с белой обводкой, стрелки для directed."""
    nodes: dict = spec.get("nodes") or {}
    edges = spec.get("edges") or []
    height = int(spec.get("height") or 180)
    directed = bool(spec.get("directed"))
    offsets: dict = spec.get("label_offsets") or {}
    x0 = spec.get("_x0") or 68  # PADDING + BADGE_INDENT из core

    for edge in edges:
        a, b = edge[0], edge[1]
        if a not in nodes or b not in nodes:
            continue
        ax, ay = nodes[a]
        bx, by = nodes[b]
        draw.line((x0 + ax, y + ay, x0 + bx, y + by), fill="black", width=1)
        if directed:
            _arrow(draw, x0 + ax, y + ay, x0 + bx, y + by)
        weight = edge[2] if len(edge) > 2 else ""
        if weight != "":
            draw.text(
                (x0 + (ax + bx) / 2, y + (ay + by) / 2 - 10),
                str(weight),
                font=font,
                fill="black",
                anchor="mm",
                stroke_width=3,
                stroke_fill="white",
            )

    for name, (nx, ny) in nodes.items():
        draw.ellipse(
            (x0 + nx - DOT_RADIUS, y + ny - DOT_RADIUS,
             x0 + nx + DOT_RADIUS, y + ny + DOT_RADIUS),
            fill="black",
        )

    centers = _place_labels(draw, nodes, edges, font, offsets, x0, y, height)
    for name, (cx, cy) in centers.items():
        draw.text(
            (cx, cy),
            str(name),
            font=font,
            fill="black",
            anchor="mm",
            stroke_width=STROKE_WIDTH,
            stroke_fill="white",
        )
    return height
