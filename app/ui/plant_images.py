"""Картинки сада: четыре вида растений по восемь стадий.

Рисуются процедурно Pillow, без отдельных файлов-ассетов: поставка и база
не растут. Общий горшок и почва одинаковы, а над ними каждый вид растёт
по-своему — ромашка, кактус, папоротник и яблоня. Силуэт для закрытых
слотов получается из готовой картинки, поэтому отдельных изображений
для него тоже не нужно.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from app.core.plant_progress import STAGES_PER_PLANT

_W = 100
_H = 175

POT_TOP = 130
POT_BOTTOM = 165
POT_LEFT = 28
POT_RIGHT = 72
SOIL_Y = 135

_POT_FILL = (160, 100, 50)
_POT_EDGE = (140, 80, 40)
_POT_BOTTOM = (120, 70, 35)
_SOIL_FILL = (100, 65, 45)


@dataclass(frozen=True)
class PlantSpecies:
    key: str
    title: str
    stages: tuple[str, ...]


#: Порядок видов совпадает с порядком слотов в саду.
SPECIES = (
    PlantSpecies(
        "daisy",
        "Ромашка",
        (
            "Семечко",
            "Росток",
            "Стебелёк",
            "Кустик",
            "Бутоны",
            "Цветение",
            "Плоды",
            "Полный рост",
        ),
    ),
    PlantSpecies(
        "cactus",
        "Кактус",
        (
            "Семечко",
            "Росток",
            "Шарик",
            "Столбик",
            "Веточки",
            "Бутон",
            "Цветок",
            "Плоды",
        ),
    ),
    PlantSpecies(
        "fern",
        "Папоротник",
        (
            "Семечко",
            "Завиток",
            "Лист",
            "Вайи",
            "Куст",
            "Споры",
            "Спороносные",
            "Взрослый",
        ),
    ),
    PlantSpecies(
        "apple",
        "Яблоня",
        (
            "Семечко",
            "Росток",
            "Саженец",
            "Ветки",
            "Крона",
            "Бутоны",
            "Цветение",
            "Плоды",
        ),
    ),
)


def species_for(index: int) -> PlantSpecies:
    """Вид растения для слота сада; индекс повторяется по кругу."""
    return SPECIES[int(index) % len(SPECIES)]


# ------------------------------------------------------------------ common
def _pot(draw: ImageDraw.ImageDraw) -> None:
    draw.polygon(
        [
            (POT_LEFT, POT_TOP),
            (POT_RIGHT, POT_TOP),
            (POT_RIGHT + 4, POT_BOTTOM),
            (POT_LEFT - 4, POT_BOTTOM),
        ],
        fill=_POT_FILL,
    )
    draw.rectangle(
        [POT_LEFT - 2, POT_TOP - 3, POT_RIGHT + 2, POT_TOP],
        fill=_POT_EDGE,
    )
    draw.ellipse(
        [POT_LEFT - 3, POT_BOTTOM - 3, POT_RIGHT + 3, POT_BOTTOM + 2],
        fill=_POT_BOTTOM,
    )


def _soil(draw: ImageDraw.ImageDraw) -> None:
    draw.rectangle(
        [POT_LEFT + 2, POT_TOP, POT_RIGHT - 2, POT_TOP + 6],
        fill=_SOIL_FILL,
    )


def _seed(draw: ImageDraw.ImageDraw) -> None:
    draw.ellipse(
        [44, 125, 56, 134],
        fill=(176, 124, 72),
        outline=(112, 72, 40),
    )
    draw.arc([46, 127, 54, 132], 200, 340, fill=(214, 170, 112), width=1)


def _ellipse(draw, cx, cy, rx, ry, fill) -> None:
    draw.ellipse(
        [
            int(round(cx - rx)),
            int(round(cy - ry)),
            int(round(cx + rx)),
            int(round(cy + ry)),
        ],
        fill=fill,
    )


def _leaf(
    draw,
    cx,
    cy,
    size,
    angle_deg,
    scale=1.0,
    fill=(50, 140, 55),
    line=(40, 110, 45),
) -> None:
    sz = int(size * scale)
    rad = math.radians(angle_deg)
    dx = int(sz * math.cos(rad))
    dy = int(sz * math.sin(rad))
    mx = cx + dx // 2
    my = cy + dy // 2
    perp_rad = rad + math.pi / 2
    px = int(sz * 0.35 * math.cos(perp_rad))
    py = int(sz * 0.35 * math.sin(perp_rad))
    draw.polygon(
        [(cx, cy), (mx + px, my + py), (cx + dx, cy + dy), (mx - px, my - py)],
        fill=fill,
    )
    draw.line([(cx, cy), (cx + dx, cy + dy)], fill=line, width=1)


def _bud(draw, cx, cy, r, fill=(230, 120, 160)) -> None:
    _ellipse(draw, cx, cy, r, r, fill)


def _flower(
    draw,
    cx,
    cy,
    r,
    petal=(230, 80, 130),
    center=(255, 220, 50),
) -> None:
    for index in range(5):
        angle = math.radians(index * 72)
        px = cx + r * 0.6 * math.cos(angle)
        py = cy + r * 0.6 * math.sin(angle)
        _ellipse(draw, px, py, r * 0.5, r * 0.5, petal)
    _ellipse(draw, cx, cy, r / 3, r / 3, center)


def _fruit(
    draw,
    cx,
    cy,
    r,
    fill=(255, 140, 30),
    light=(255, 180, 80),
) -> None:
    _ellipse(draw, cx, cy, r, r, fill)
    _ellipse(draw, cx - r * 0.25, cy - r * 0.35, r * 0.35, r * 0.3, light)


# ------------------------------------------------------------------ daisy
_STEM_TOPS = (None, 120, 103, 83, 63, 45, 29, 7)


def _daisy(draw: ImageDraw.ImageDraw, stage: int) -> None:
    cx = 50
    stem_top = _STEM_TOPS[stage]
    draw.line([(cx, stem_top), (cx, SOIL_Y - 2)], fill=(60, 160, 70), width=4)

    if stage >= 2:
        _leaf(draw, cx + 1, 113, 16, -30)
        _leaf(draw, cx - 1, 113, 16, 210)

    if stage >= 3:
        _leaf(draw, cx + 1, 97, 14, -20)
        _leaf(draw, cx - 1, 97, 14, 200)
        _leaf(draw, cx + 1, 87, 12, -40)
        _leaf(draw, cx - 1, 87, 12, 220)

    if stage >= 4:
        _bud(draw, cx + 10, 73, 5)
        _bud(draw, cx - 10, 77, 5)
        _bud(draw, cx + 14, 85, 4)
        _bud(draw, cx, 65, 6)

    if stage >= 5:
        _flower(draw, cx - 14, 61, 8)
        _flower(draw, cx + 14, 65, 8)
        _flower(draw, cx, 49, 10)
        _bud(draw, cx + 18, 79, 4)

    if stage >= 6:
        _fruit(draw, cx - 16, 51, 5)
        _fruit(draw, cx + 16, 55, 5)
        _fruit(draw, cx, 35, 6)
        _bud(draw, cx - 20, 71, 4)
        _bud(draw, cx + 20, 73, 4)

    if stage >= 7:
        _flower(draw, cx - 18, 41, 9)
        _flower(draw, cx, 15, 12)
        _flower(draw, cx + 18, 43, 9)
        _fruit(draw, cx - 10, 61, 5)
        _fruit(draw, cx + 10, 31, 5)
        _fruit(draw, cx + 22, 67, 4)
        _bud(draw, cx - 22, 67, 4)
        _leaf(draw, cx + 1, 75, 12, 30)
        _leaf(draw, cx - 1, 79, 12, 210)


# ------------------------------------------------------------------ cactus
def _cactus_arm(draw, side: int, top: int, base: int, width: int = 10) -> None:
    body = (70, 152, 96)
    dark = (46, 112, 70)
    light = (112, 190, 132)
    x = 50 + side * 19
    draw.rounded_rectangle(
        [x - width // 2, top, x + width // 2, base],
        radius=width // 2,
        fill=body,
    )
    inner = 50 + side * 8
    x0, x1 = sorted((inner, x))
    draw.rounded_rectangle(
        [x0, base - 10, x1, base],
        radius=5,
        fill=body,
    )
    draw.line([(x + side * 2, top + 6), (x + side * 2, base - 4)], fill=light, width=2)
    draw.line([(x - side * 2, top + 6), (x - side * 2, base - 4)], fill=dark, width=1)


def _cactus(draw: ImageDraw.ImageDraw, stage: int) -> None:
    body = (70, 152, 96)
    dark = (46, 112, 70)
    light = (112, 190, 132)
    spine = (238, 240, 220)
    flower = (238, 100, 150)
    center = (255, 220, 70)
    fruit = (224, 70, 66)
    fruit_light = (250, 130, 120)

    cx = 50
    tops = (None, 116, 98, 84, 76, 68, 60, 52)
    top = tops[stage]
    width = 18 if stage <= 2 else 22
    left = cx - width // 2
    right = cx + width // 2

    draw.rounded_rectangle(
        [left, top, right, SOIL_Y - 2],
        radius=width // 2,
        fill=body,
    )
    draw.line([(left + 4, top + 8), (left + 4, SOIL_Y - 8)], fill=light, width=2)
    for dx in (-5, 0, 5):
        draw.line([(cx + dx, top + 8), (cx + dx, SOIL_Y - 6)], fill=dark, width=1)

    if stage >= 2:
        for y in range(top + 10, SOIL_Y - 8, 9):
            draw.line([(left - 1, y), (left - 5, y - 2)], fill=spine, width=1)
            draw.line([(right + 1, y), (right + 5, y - 2)], fill=spine, width=1)

    if stage >= 3:
        _cactus_arm(draw, 1, top + 8, SOIL_Y - 18)
    if stage >= 4:
        _cactus_arm(draw, -1, top + 16, SOIL_Y - 14)

    if stage == 5:
        _bud(draw, cx, top - 3, 5, fill=flower)
        _bud(draw, cx + 19, top + 5, 4, fill=flower)
        _bud(draw, cx - 19, top + 13, 4, fill=flower)
    elif stage >= 6:
        _flower(draw, cx, top - 4, 7, petal=flower, center=center)
        _flower(draw, cx + 19, top + 3, 6, petal=flower, center=center)
        _flower(draw, cx - 19, top + 11, 5, petal=flower, center=center)

    if stage >= 7:
        _fruit(draw, cx - 15, top + 24, 4, fill=fruit, light=fruit_light)
        _fruit(draw, cx + 15, top + 34, 4, fill=fruit, light=fruit_light)
        _bud(draw, cx + 10, top + 12, 3, fill=flower)


# ------------------------------------------------------------------ fern
def _frond(
    draw,
    x0,
    y0,
    x1,
    y1,
    cx,
    cy,
    color,
    dark,
    leaf=6.0,
) -> None:
    points = []
    for index in range(11):
        t = index / 10
        x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1
        y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
        points.append((x, y))
    draw.line(points, fill=dark, width=2, joint="curve")

    for index in range(1, 8):
        t = index / 8
        x = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1
        y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1
        tx = 2 * (1 - t) * (cx - x0) + 2 * t * (x1 - cx)
        ty = 2 * (1 - t) * (cy - y0) + 2 * t * (y1 - cy)
        length = math.hypot(tx, ty) or 1.0
        nx = -ty / length
        ny = tx / length
        size = leaf * math.sin(math.pi * t)
        for side in (-1, 1):
            draw.line(
                [(x, y), (x + nx * size * side, y + ny * size * side)],
                fill=color,
                width=2,
            )


def _fern(draw: ImageDraw.ImageDraw, stage: int) -> None:
    green = (66, 152, 82)
    dark = (42, 106, 58)
    spore = (156, 112, 62)

    if stage == 1:
        draw.line(
            [(50, SOIL_Y - 2), (50, 124), (49, 119), (52, 115), (57, 113)],
            fill=dark,
            width=3,
            joint="curve",
        )
        draw.arc([43, 108, 57, 122], 180, 360, fill=green, width=2)
        draw.arc([46, 111, 54, 119], 0, 180, fill=green, width=2)
        return

    counts = {2: 2, 3: 3, 4: 5, 5: 6, 6: 7, 7: 8}
    lengths = {2: 32, 3: 42, 4: 52, 5: 62, 6: 72, 7: 82}
    count = counts[stage]
    base_length = lengths[stage]
    leaf = 4.5 if stage <= 3 else 6.0

    for index in range(count):
        spread = 0.0 if count == 1 else -0.85 + 1.7 * index / (count - 1)
        length = base_length * (0.72 + 0.28 * math.cos(spread * 1.1))
        tip_x = 50 + math.sin(spread) * length
        tip_y = SOIL_Y - 2 - math.cos(spread) * length
        control_x = (50 + tip_x) / 2 + 5 * math.sin(spread)
        control_y = (SOIL_Y - 2 + tip_y) / 2 + 2
        _frond(
            draw,
            50,
            SOIL_Y - 2,
            tip_x,
            tip_y,
            control_x,
            control_y,
            green,
            dark,
            leaf=leaf,
        )

    if stage >= 6:
        for x, y in ((38, 130), (44, 132), (56, 131), (62, 129), (50, 132)):
            _ellipse(draw, x, y, 1, 1, spore)


# ------------------------------------------------------------------ apple
def _crown(draw, cx, cy, width, height, leaf, light, dark) -> None:
    _ellipse(draw, cx, cy + height * 0.10, width * 0.46, height * 0.42, dark)
    _ellipse(draw, cx, cy, width * 0.44, height * 0.40, leaf)
    for dx, dy, rx, ry in (
        (-0.30, 0.05, 0.30, 0.30),
        (0.30, 0.03, 0.30, 0.30),
        (-0.16, -0.20, 0.28, 0.26),
        (0.16, -0.22, 0.28, 0.26),
    ):
        _ellipse(
            draw,
            cx + dx * width,
            cy + dy * height,
            rx * width,
            ry * height,
            leaf,
        )
    _ellipse(draw, cx - width * 0.18, cy - height * 0.20, width * 0.16, height * 0.14, light)
    _ellipse(draw, cx + width * 0.16, cy - height * 0.10, width * 0.12, height * 0.11, light)


def _apple(draw: ImageDraw.ImageDraw, stage: int) -> None:
    trunk = (128, 84, 52)
    trunk_dark = (92, 58, 34)
    leaf = (62, 146, 72)
    leaf_dark = (42, 108, 48)
    leaf_light = (104, 188, 112)
    bud = (240, 150, 180)
    flower = (238, 142, 178)
    center = (255, 220, 70)
    fruit = (220, 62, 62)
    fruit_light = (250, 130, 130)

    cx = 50
    base = SOIL_Y - 2

    if stage == 1:
        draw.line([(cx, base), (cx, base - 18)], fill=trunk, width=2)
        _leaf(draw, cx, base - 13, 10, -40, fill=leaf, line=leaf_dark)
        _leaf(draw, cx, base - 16, 10, 220, fill=leaf_light, line=leaf_dark)
        return

    if stage == 2:
        draw.line([(cx, base), (cx, base - 32)], fill=trunk, width=3)
        for y, angle in (
            (base - 20, 210),
            (base - 24, -30),
            (base - 29, 200),
            (base - 31, -20),
        ):
            _leaf(draw, cx, y, 9, angle, fill=leaf, line=leaf_dark)
        return

    trunk_top = {3: 86, 4: 74, 5: 62, 6: 56, 7: 50}[stage]
    draw.polygon(
        [(cx - 5, base), (cx + 5, base), (cx + 3, trunk_top), (cx - 3, trunk_top)],
        fill=trunk,
    )
    draw.line([(cx - 5, base), (cx - 3, trunk_top)], fill=trunk_dark, width=1)
    draw.line([(cx, trunk_top + 22), (cx - 18, trunk_top + 2)], fill=trunk, width=3)
    draw.line([(cx, trunk_top + 16), (cx + 18, trunk_top - 4)], fill=trunk, width=3)

    if stage == 3:
        _leaf(draw, cx - 18, trunk_top + 2, 9, 210, fill=leaf, line=leaf_dark)
        _leaf(draw, cx + 18, trunk_top - 4, 9, -30, fill=leaf_light, line=leaf_dark)
        _leaf(draw, cx - 10, trunk_top + 10, 8, 200, fill=leaf, line=leaf_dark)
        return

    crown_cy = {4: 64, 5: 50, 6: 44, 7: 40}[stage]
    crown_w = {4: 42, 5: 54, 6: 60, 7: 64}[stage]
    crown_h = {4: 26, 5: 34, 6: 40, 7: 44}[stage]
    _crown(draw, cx, crown_cy, crown_w, crown_h, leaf, leaf_light, leaf_dark)

    if stage == 5:
        for x, y in ((38, 48), (58, 44), (50, 58), (44, 62), (62, 58)):
            _bud(draw, x, y, 2, fill=bud)
    elif stage >= 6:
        for x, y in ((36, 46), (60, 42), (48, 56), (62, 56), (42, 60)):
            _flower(draw, x, y, 4, petal=flower, center=center)

    if stage >= 7:
        for x, y in ((34, 54), (52, 44), (64, 50), (46, 66), (58, 64)):
            _fruit(draw, x, y, 4, fill=fruit, light=fruit_light)


# ------------------------------------------------------------------- public
_DRAWERS = (_daisy, _cactus, _fern, _apple)


def generate(stage: int, species: int = 0) -> Image.Image:
    """Картинка растения нужного вида на стадии ``0..7``."""
    stage = max(0, min(STAGES_PER_PLANT, int(stage)))
    image = Image.new("RGBA", (_W, _H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    _pot(draw)
    _soil(draw)
    if stage == 0:
        _seed(draw)
    else:
        _DRAWERS[int(species) % len(_DRAWERS)](draw, stage)
    return image


def silhouette(image: Image.Image) -> Image.Image:
    """Серый силуэт растения; горшок и почва остаются цветными."""
    alpha = image.getchannel("A").point(lambda value: int(value * 0.55))
    layer = Image.new("RGBA", image.size, (146, 153, 166, 255))
    layer.putalpha(alpha)
    draw = ImageDraw.Draw(layer)
    _pot(draw)
    _soil(draw)
    return layer


def get_stage_name(stage: int, species: int = 0) -> str:
    """Название стадии для выбранного вида растения."""
    stage = max(0, min(STAGES_PER_PLANT, int(stage)))
    return species_for(species).stages[stage]


__all__ = [
    "POT_BOTTOM",
    "POT_LEFT",
    "POT_RIGHT",
    "POT_TOP",
    "SOIL_Y",
    "SPECIES",
    "PlantSpecies",
    "generate",
    "get_stage_name",
    "silhouette",
    "species_for",
]
