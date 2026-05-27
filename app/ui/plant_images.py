import math
from PIL import Image, ImageDraw

_W = 100
_H = 175

POT_TOP = 130
POT_BOTTOM = 165
POT_LEFT = 28
POT_RIGHT = 72
SOIL_Y = 135


def _pot(draw):
    draw.polygon(
        [(POT_LEFT, POT_TOP), (POT_RIGHT, POT_TOP),
         (POT_RIGHT + 4, POT_BOTTOM), (POT_LEFT - 4, POT_BOTTOM)],
        fill=(160, 100, 50),
    )
    draw.rectangle(
        [POT_LEFT - 2, POT_TOP - 3, POT_RIGHT + 2, POT_TOP],
        fill=(140, 80, 40),
    )
    draw.ellipse(
        [POT_LEFT - 3, POT_BOTTOM - 3, POT_RIGHT + 3, POT_BOTTOM + 2],
        fill=(120, 70, 35),
    )


def _soil(draw):
    draw.rectangle(
        [POT_LEFT + 2, POT_TOP, POT_RIGHT - 2, POT_TOP + 6],
        fill=(100, 65, 45),
    )


def _stem(draw, x, y1, y2, width=4):
    draw.line([(x, y1), (x, y2)], fill=(60, 160, 70), width=width)


def _leaf(draw, cx, cy, size, angle_deg, scale=1.0):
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
        fill=(50, 140, 55),
    )
    draw.line([(cx, cy), (cx + dx, cy + dy)], fill=(40, 110, 45), width=1)


def _bud(draw, cx, cy, r):
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(230, 120, 160))


def _flower(draw, cx, cy, r):
    for i in range(5):
        a = math.radians(i * 72)
        px = cx + int(r * 0.6 * math.cos(a))
        py = cy + int(r * 0.6 * math.sin(a))
        draw.ellipse(
            [px - r // 2, py - r // 2, px + r // 2, py + r // 2],
            fill=(230, 80, 130),
        )
    draw.ellipse(
        [cx - r // 3, cy - r // 3, cx + r // 3, cy + r // 3],
        fill=(255, 220, 50),
    )


def _fruit(draw, cx, cy, r):
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 140, 30))
    draw.ellipse(
        [cx - r // 2, cy - r // 2 - 1, cx + r // 2, cy + r // 2 - 1],
        fill=(255, 180, 80),
    )


def generate(stage: int) -> Image.Image:
    img = Image.new("RGBA", (_W, _H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    _pot(draw)
    _soil(draw)

    cx = 50

    _stem_tops = [None, 120, 103, 83, 63, 45, 29, 7]
    stem_top = _stem_tops[stage] if stage >= 1 else None
    if stem_top is not None:
        _stem(draw, cx, stem_top, SOIL_Y - 2)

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

    return img


def get_stage_name(stage: int) -> str:
    names = [
        "Косточка",
        "Росток",
        "Стебель с листьями",
        "Куст",
        "Бутоны",
        "Цветы",
        "Плоды",
        "Полный цикл",
    ]
    return names[stage] if 0 <= stage < len(names) else ""
