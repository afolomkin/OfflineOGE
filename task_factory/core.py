"""Ядро фабрики: бланк задания из блоков (текст, таблица, граф, код).

Модуль не знает, что за задание: он получает спецификацию от семейства
(``task_factory/families/taskNN.py``) и рисует её единым стилем —
шрифт с засечками, выравнивание по ширине, номер в квадрате, вотермарка.

Спецификация — словарь::

    {
        "blocks": [
            ("text", "обычный абзац"),
            ("formula", "(X ≤ 21) ИЛИ НЕ (X кратно 3)"),
            ("table", {"header": [...], "rows": [[...]], "widths": [...]}),
            ("graph", {"nodes": {"A": (40, 60), ...},
                       "edges": [("A", "B", 5), ...],
                       "width": 420, "height": 160, "directed": False}),
            ("code", {"lines": [...], "caption": "Python"}),
            ("list", ["А) .pdf", "Б) sotr", ...]),
            ("draw", callable(draw, x, y, width) -> height),
        ],
        "answer": "42",
        "level": 1,
    }
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

IMG_WIDTH = 940
PADDING = 22
LINE_HEIGHT = 30
PARAGRAPH_GAP = 14
FONT_SIZE = 20
BADGE_SIZE = 30
BADGE_INDENT = 46
TABLE_ROW_HEIGHT = 34
TABLE_SHADE = "#d0d0d0"
TABLE_PAD_X = 16
TABLE_PAD_Y = 7
TABLE_LINE = "#5b5b5b"
TEXT_WIDTH = IMG_WIDTH - PADDING * 2 - BADGE_INDENT
WATERMARK_TEXT = "OfflineOGE"
WATERMARK_TAGS = (
    "#АдаптивнаяСистема #ИнновационнаяПлощадкаЯгодное "
    "#МойБаллМояЗаслуга #УверенСдам"
)

FONT_CANDIDATES = (
    # Windows (кириллица в стандартном шрифте Pillow отсутствует)
    r"C:\Windows\Fonts\georgia.ttf",
    r"C:\Windows\Fonts\times.ttf",
    r"C:\Windows\Fonts\cambria.ttc",
    r"C:\Windows\Fonts\constan.ttf",
    r"C:\Windows\Fonts\DejaVuSerif.ttf",
    # Linux
    "/usr/share/fonts/TTF/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/TTF/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
)

MONO_CANDIDATES = (
    # Windows
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\cour.ttf",
    r"C:\Windows\Fonts\lucon.ttf",
    # Linux
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
)

_probe = ImageDraw.Draw(Image.new("RGB", (1, 1), "white"))


# --------------------------------------------------------------- шрифты


def _first_font(candidates, size: int):
    for candidate in candidates:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def load_font(path: str | None = None, size: int = FONT_SIZE):
    """Основной шрифт бланка (с засечками)."""
    if path and Path(path).is_file():
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return _first_font(FONT_CANDIDATES, size)


def load_mono(size: int = 17):
    """Моноширинный шрифт для листингов и таблиц кодов."""
    return _first_font(MONO_CANDIDATES, size)


# ------------------------------------------------------------- текст


def text_width(font, text: str) -> float:
    return _probe.textlength(text, font=font)


def wrap_text(text: str, font, width: int) -> list[str]:
    """Перенос по словам без выхода за ``width``."""
    lines: list[str] = []
    current = ""
    for word in str(text).split():
        trial = word if not current else f"{current} {word}"
        if text_width(font, trial) <= width:
            current = trial
            continue
        if current:
            lines.append(current)
        current = word
    if current:
        lines.append(current)
    return lines or [""]


def _justify(draw, y: int, words: list[str], font, width: int, x0: int) -> None:
    """Строка по ширине: лишнее место делится между словами."""
    if not words:
        return
    if len(words) == 1:
        draw.text((x0, y), words[0], font=font, fill="black")
        return
    total = sum(text_width(font, word) for word in words)
    gap = (width - total) / (len(words) - 1)
    x = x0
    for index, word in enumerate(words):
        draw.text((x, y), word, font=font, fill="black")
        x += text_width(font, word)
        if index < len(words) - 1:
            x += gap


def draw_paragraph(draw, y: int, text: str, font) -> int:
    """Абзац с выравниванием по ширине; возвращает высоту."""
    lines = wrap_text(text, font, TEXT_WIDTH)
    for index, line in enumerate(lines):
        if index == len(lines) - 1:
            draw.text((PADDING + BADGE_INDENT, y), line, font=font, fill="black")
        else:
            _justify(
                draw, y, line.split(), font, TEXT_WIDTH, PADDING + BADGE_INDENT
            )
        y += LINE_HEIGHT
    return LINE_HEIGHT * len(lines)


def draw_plain(draw, y: int, text: str, font) -> int:
    """Абзац без выравнивания по ширине — для перечислений и списков."""
    lines = wrap_text(text, font, TEXT_WIDTH)
    for line in lines:
        draw.text((PADDING + BADGE_INDENT, y), line, font=font, fill="black")
        y += LINE_HEIGHT
    return LINE_HEIGHT * len(lines)


def draw_list(draw, y: int, lines, font) -> int:
    """Список строк слева: без рамки, выравнивания по ширине и отступа."""
    for line in lines or []:
        draw.text((PADDING + BADGE_INDENT, y), str(line), font=font, fill="black")
        y += LINE_HEIGHT
    return LINE_HEIGHT * len(lines or [])


def draw_formula(draw, y: int, text: str, font) -> int:
    """Строки формулы по центру; каждая строка текста — отдельная строка."""
    lines: list[str] = []
    for part in str(text).split("\n"):
        lines.extend(wrap_text(part, font, TEXT_WIDTH))
    for line in lines:
        width = text_width(font, line)
        x = PADDING + BADGE_INDENT + (TEXT_WIDTH - width) / 2
        draw.text((x, y), line, font=font, fill="black")
        y += LINE_HEIGHT
    return LINE_HEIGHT * len(lines)


# ------------------------------------------------------------ таблица


def draw_table(draw, y: int, spec: dict, font) -> int:
    """Таблица с рамкой; ширины колонок считаются по содержимому."""
    header = [str(cell) for cell in spec.get("header") or []]
    rows = [[str(cell) for cell in row] for row in spec.get("rows") or []]
    if not rows and not header:
        return 0
    columns = max(len(row) for row in rows + ([header] if header else []))
    widths = spec.get("widths")
    if not widths:
        widths = []
        for column in range(columns):
            widest = 0
            for row in rows + ([header] if header else []):
                if column < len(row):
                    widest = max(widest, text_width(font, row[column]))
            widths.append(int(widest) + TABLE_PAD_X * 2)
    total = sum(widths)
    x0 = PADDING + BADGE_INDENT + max(0, (TEXT_WIDTH - total) // 2)
    row_height = TABLE_ROW_HEIGHT
    height = row_height * (len(rows) + (1 if header else 0))
    shaded = {
        (int(cell[0]), int(cell[1]))
        for cell in spec.get("shade") or []
        if len(cell) >= 2
    }
    shade_corner = bool(spec.get("shade_corner")) and bool(header)

    for index, row in enumerate(([header] if header else []) + rows):
        row_top = y + index * row_height
        data_index = index - (1 if header else 0)
        left = x0
        for column, width in enumerate(widths):
            if shade_corner and index == 0 and column == 0:
                draw.rectangle(
                    (left + 1, row_top + 1, left + width - 1,
                     row_top + row_height - 1),
                    fill=TABLE_SHADE,
                )
            elif (data_index, column) in shaded:
                draw.rectangle(
                    (left + 1, row_top + 1, left + width - 1,
                     row_top + row_height - 1),
                    fill=TABLE_SHADE,
                )
            left += width
        draw.rectangle(
            (x0, row_top, x0 + total, row_top + row_height),
            outline=TABLE_LINE,
            width=1,
        )
        x = x0
        for column, width in enumerate(widths):
            if column:
                draw.line(
                    (x, row_top, x, row_top + row_height),
                    fill=TABLE_LINE,
                    width=1,
                )
            value = row[column] if column < len(row) else ""
            draw.text(
                (x + width / 2, row_top + row_height / 2),
                value,
                font=font,
                fill="black",
                anchor="mm",
            )
            x += width
    return height


# -------------------------------------------------------------- граф


def draw_graph(draw, y: int, spec: dict, font) -> int:
    """Неориентированный/ориентированный граф: кружки, рёбра, веса."""
    nodes: dict = spec.get("nodes") or {}
    edges = spec.get("edges") or []
    width = int(spec.get("width") or TEXT_WIDTH)
    height = int(spec.get("height") or 180)
    directed = bool(spec.get("directed"))
    radius = int(spec.get("radius") or 16)
    x0 = PADDING + BADGE_INDENT

    for edge in edges:
        a, b = edge[0], edge[1]
        weight = edge[2] if len(edge) > 2 else ""
        if a not in nodes or b not in nodes:
            continue
        ax, ay = nodes[a]
        bx, by = nodes[b]
        draw.line(
            (x0 + ax, y + ay, x0 + bx, y + by), fill="black", width=2
        )
        if directed:
            _arrow_head(draw, x0 + ax, y + ay, x0 + bx, y + by, radius)
        if weight != "":
            draw.text(
                (
                    x0 + (ax + bx) / 2,
                    y + (ay + by) / 2 - 12,
                ),
                str(weight),
                font=font,
                fill="black",
                anchor="mm",
            )
    for name, (nx, ny) in nodes.items():
        draw.ellipse(
            (x0 + nx - radius, y + ny - radius, x0 + nx + radius, y + ny + radius),
            fill="#ffffff",
            outline="black",
            width=2,
        )
        draw.text(
            (x0 + nx, y + ny),
            str(name),
            font=font,
            fill="black",
            anchor="mm",
        )
    return height


def _arrow_head(draw, ax: float, ay: float, bx: float, by: float, radius: int):
    """Стрелка у конца ребра (для ориентированного графа)."""
    import math

    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    tip_x, tip_y = bx - ux * radius, by - uy * radius
    size = 10
    left = (tip_x - ux * size - uy * size * 0.6, tip_y - uy * size + ux * size * 0.6)
    right = (tip_x - ux * size + uy * size * 0.6, tip_y - uy * size - ux * size * 0.6)
    draw.polygon([(tip_x, tip_y), left, right], fill="black")


# --------------------------------------------------------- код и блоки


def draw_code(draw, y: int, spec: dict, mono) -> int:
    """Фрагмент программы в рамке с подписью языка."""
    lines = [str(line) for line in spec.get("lines") or []]
    caption = str(spec.get("caption") or "")
    if not lines:
        return 0
    line_height = 22
    height = line_height * len(lines) + TABLE_PAD_Y * 2 + (22 if caption else 0)
    x0 = PADDING + BADGE_INDENT
    width = TEXT_WIDTH
    draw.rectangle((x0, y, x0 + width, y + height), outline=TABLE_LINE)
    cursor = y + 4
    if caption:
        draw.text((x0 + TABLE_PAD_X, cursor), caption, font=mono, fill="#555555")
        cursor += 22
    for line in lines:
        draw.text((x0 + TABLE_PAD_X, cursor), line, font=mono, fill="black")
        cursor += line_height
    return height


# -------------------------------------------------------- сборка листа


def _draw_badge(draw, number: int) -> None:
    draw.rounded_rectangle(
        (PADDING, PADDING + 2, PADDING + BADGE_SIZE, PADDING + 2 + BADGE_SIZE),
        radius=4,
        outline="black",
        width=2,
    )
    font = _first_font(FONT_CANDIDATES, 20)
    draw.text(
        (PADDING + BADGE_SIZE / 2, PADDING + 2 + BADGE_SIZE / 2),
        str(number),
        font=font,
        fill="black",
        anchor="mm",
    )


def _watermark_lines(font) -> list[str]:
    full = f"{WATERMARK_TEXT} · {WATERMARK_TAGS}"
    limit = IMG_WIDTH - PADDING * 2
    if text_width(font, full) <= limit:
        return [full]
    lines = [WATERMARK_TEXT]
    current = ""
    for tag in WATERMARK_TAGS.split():
        trial = f"{current} {tag}".strip()
        if text_width(font, trial) <= limit:
            current = trial
            continue
        if current:
            lines.append(current)
        current = tag
    if current:
        lines.append(current)
    return lines


def _draw_watermark(draw, height: int, font) -> None:
    lines = _watermark_lines(font)
    y = height - 8 - 16 * (len(lines) - 1)
    for line in lines:
        draw.text(
            (IMG_WIDTH - PADDING, y), line, font=font, fill="#bfbfbf", anchor="rs"
        )
        y += 16


def measure(spec: dict, font, mono) -> list[int]:
    """Высоты блоков: нужен проход до отрисовки, чтобы знать размер листа."""
    heights: list[int] = []
    for kind, payload in spec.get("blocks") or []:
        if kind in ("text", "raw"):
            heights.append(LINE_HEIGHT * len(wrap_text(payload, font, TEXT_WIDTH)))
        elif kind == "formula":
            heights.append(
                LINE_HEIGHT
                * sum(
                    len(wrap_text(part, font, TEXT_WIDTH))
                    for part in str(payload).split("\n")
                )
            )
        elif kind == "table":
            rows = payload.get("rows") or []
            header = 1 if payload.get("header") else 0
            heights.append(TABLE_ROW_HEIGHT * (len(rows) + header))
        elif kind == "graph":
            heights.append(int(payload.get("height") or 180))
        elif kind == "code":
            lines = payload.get("lines") or []
            heights.append(22 * len(lines) + TABLE_PAD_Y * 2 + (
                22 if payload.get("caption") else 0
            ))
        elif kind == "list":
            heights.append(LINE_HEIGHT * len(payload or []))
        elif kind == "draw":
            if callable(payload):
                heights.append(180)
            else:
                heights.append(int(payload.get("height") or 180))
        else:
            heights.append(0)
    return heights


def render(
    spec: dict,
    out_path: Path,
    *,
    number: int = 1,
    font_path: str | None = None,
) -> Path:
    """Рисует бланк задания и сохраняет PNG."""
    font = load_font(font_path)
    mono = load_mono()
    heights = measure(spec, font, mono)
    gaps = PARAGRAPH_GAP * max(len(heights) - 1, 0)
    watermark = len(_watermark_lines(_wfont())) * 16 + 14
    height = PADDING * 2 + watermark + sum(heights) + gaps

    image = Image.new("RGB", (IMG_WIDTH, max(height, 120)), "white")
    draw = ImageDraw.Draw(image)
    _draw_badge(draw, number)

    y = PADDING
    for index, block in enumerate(spec.get("blocks") or []):
        kind = block[0]
        payload = block[1] if len(block) > 1 else None
        if kind == "text":
            draw_paragraph(draw, y, payload, font)
        elif kind == "raw":
            draw_plain(draw, y, payload, font)
        elif kind == "formula":
            draw_formula(draw, y, payload, font)
        elif kind == "table":
            draw_table(draw, y, payload, font)
        elif kind == "graph":
            draw_graph(draw, y, payload, font)
        elif kind == "code":
            draw_code(draw, y, payload, mono)
        elif kind == "list":
            draw_list(draw, y, payload, font)
        elif kind == "draw" and callable(payload):
            payload(draw, PADDING + BADGE_INDENT, y, TEXT_WIDTH)
        y += heights[index] + PARAGRAPH_GAP

    _draw_watermark(draw, height, _wfont())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path, format="PNG", optimize=True)
    return out_path


def _wfont():
    return _first_font(FONT_CANDIDATES, 13)