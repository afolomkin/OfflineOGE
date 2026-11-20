"""Отрисовка графа «как в ОГЭ»: чёрные точки-вершины и подписи рядом.

`core.draw_graph` рисует букву внутри кружка — для схем дорог это хуже:
у вершины с 4 входящими рёбрами стрелки сливаются с кружком. Здесь
вершина — маленькая точка, подпись стоит рядом (по умолчанию сверху),
стрелки заканчиваются, не доходя до точки.

Подключается заменой `core.draw_graph`: сигнатура и возвращаемое значение
совпадают, поэтому `core.render` работает без изменений.
"""

from __future__ import annotations

import math

DOT_RADIUS = 4
ARROW_SIZE = 8
ARROW_GAP = 9
LABEL_GAP = 15
DEFAULT_OFFSET = (0, -LABEL_GAP)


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

    for name, (nx, ny) in nodes.items():
        dx, dy = offsets.get(name, DEFAULT_OFFSET)
        anchor = "ms" if dy < 0 else "mt"
        draw.text(
            (x0 + nx + dx, y + ny + dy),
            str(name),
            font=font,
            fill="black",
            anchor=anchor,
            stroke_width=3,
            stroke_fill="white",
        )
    return height