"""Отрисовка бланка: `core.render` + блок «колонки кода» и графы ОГЭ-стиля.

Зачем свой рендер:
* в №6 программа дана в три колонки (Python / Паскаль / C++) — `core`
  умеет только один листинг на всю ширину;
* схему дорог лучше рисовать точками с подписями рядом (`graphx`),
  а не буквой внутри кружка.

Остальные блоки (`text`, `raw`, `formula`, `table`, `list`, `code`, `graph`)
рисуются функциями `core`, поэтому вид совпадает с task_factory.
"""

from __future__ import annotations

from pathlib import Path

import core
import graphx

CODE_LINE = 18
CODE_HEADER = 22
CODE_PAD = 8
COLUMN_GAP = 12

_MEASURE = core.measure
_RENDER = core.render


def _code_columns_blocks(spec: dict) -> list[tuple]:
    """Нормализует колонки к списку ``(подпись, строки)``."""
    columns = []
    for column in (spec or {}).get("columns") or []:
        columns.append(
            (
                str(column.get("caption") or ""),
                [str(line) for line in column.get("lines") or []],
            )
        )
    return columns


def measure_code_columns(spec: dict) -> int:
    columns = _code_columns_blocks(spec)
    if not columns:
        return 0
    lines = max(len(rows) for _, rows in columns)
    header = CODE_HEADER if any(caption for caption, _ in columns) else 0
    return lines * CODE_LINE + header + CODE_PAD * 2


def draw_code_columns(draw, y: int, spec: dict, mono, *, ttf) -> int:
    columns = _code_columns_blocks(spec)
    if not columns:
        return 0
    widths = list(spec.get("widths") or [])
    total = core.TEXT_WIDTH
    if len(widths) != len(columns):
        share = total // len(columns)
        widths = [share] * len(columns)
        widths[-1] += total - sum(widths)
    else:
        scale = total / max(1, sum(widths))
        widths = [int(width * scale) for width in widths]
        widths[-1] += total - sum(widths)

    height = measure_code_columns(spec)
    x0 = core.PADDING + core.BADGE_INDENT
    draw.rectangle((x0, y, x0 + total, y + height), outline=core.TABLE_LINE)

    x = x0
    for (caption, lines), width in zip(columns, widths):
        if caption:
            draw.text((x + CODE_PAD, y + 4), caption, font=ttf, fill="#555555")
        cursor = y + (CODE_HEADER if caption or any(c for c, _ in columns) else 0)
        for line in lines:
            draw.text((x + CODE_PAD, cursor + 2), line, font=mono, fill="black")
            cursor += CODE_LINE
        x += width
        if x < x0 + total:
            draw.line((x, y, x, y + height), fill=core.TABLE_LINE)
    return height


def measure(spec: dict, font, mono) -> list[int]:
    heights = []
    for kind, payload in spec.get("blocks") or []:
        if kind == "code_columns":
            heights.append(measure_code_columns(payload))
        else:
            heights.append(_MEASURE({"blocks": [[kind, payload]]}, font, mono)[0])
    return heights


def render(spec: dict, out_path: Path, *, number: int = 1) -> Path:
    font = core.load_font()
    mono = core.load_mono()
    heights = measure(spec, font, mono)
    gaps = core.PARAGRAPH_GAP * max(len(heights) - 1, 0)
    watermark = len(core._watermark_lines(core._wfont())) * 16 + 14
    height = core.PADDING * 2 + watermark + sum(heights) + gaps

    from PIL import Image, ImageDraw

    image = Image.new("RGB", (core.IMG_WIDTH, max(height, 120)), "white")
    draw = ImageDraw.Draw(image)
    core._draw_badge(draw, number)

    y = core.PADDING
    for index, block in enumerate(spec.get("blocks") or []):
        kind = block[0]
        payload = block[1] if len(block) > 1 else None
        if kind == "text":
            core.draw_paragraph(draw, y, payload, font)
        elif kind == "raw":
            core.draw_plain(draw, y, payload, font)
        elif kind == "formula":
            core.draw_formula(draw, y, payload, font)
        elif kind == "table":
            core.draw_table(draw, y, payload, font)
        elif kind == "graph":
            graphx.draw_graph(draw, y, payload, font)
        elif kind == "code":
            core.draw_code(draw, y, payload, mono)
        elif kind == "list":
            core.draw_list(draw, y, payload, font)
        elif kind == "code_columns":
            draw_code_columns(draw, y, payload, mono, ttf=font)
        y += heights[index] + core.PARAGRAPH_GAP

    core._draw_watermark(draw, height, core._wfont())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path, format="PNG", optimize=True)
    return out_path