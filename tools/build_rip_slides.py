"""Сборка презентации к докладу о РИП.

    py -3.13 tools/build_rip_slides.py

Что делает скрипт:

1. рисует графики мониторинга (matplotlib) в ``docs/rip/img``;
2. собирает ``docs/rip/РИП_доклад.pptx`` в фирменной палитре проекта
   (``app/ui_qt/theme.py``) с логотипом из ``.any_files/pictures/logo-app.png``.

Текст выступления к каждому слайду лежит в ``docs/rip/doklad.md``.
Правка контента — в списке ``SLIDES`` ниже; стилистика — в константах цветов.
"""

from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO_ROOT, "docs", "rip")
IMG_DIR = os.path.join(OUT_DIR, "img")
LOGO_PATH = os.path.join(REPO_ROOT, ".any_files", "pictures", "logo-app.png")
PPTX_PATH = os.path.join(OUT_DIR, "РИП_доклад.pptx")

# --- Фирменные токены (см. app/ui_qt/theme.py и логотип) --------------------
DEEP = RGBColor(0x0B, 0x3E, 0x6F)
PRIMARY = RGBColor(0x25, 0x63, 0xEB)
PRIMARY_DARK = RGBColor(0x1E, 0x40, 0xAF)
TEAL = RGBColor(0x14, 0xB8, 0xA6)
SKY = RGBColor(0x0E, 0xA5, 0xE9)
SUCCESS = RGBColor(0x16, 0xA3, 0x4A)
WARNING = RGBColor(0xF9, 0x73, 0x16)
DANGER = RGBColor(0xE1, 0x1D, 0x48)
INK = RGBColor(0x0F, 0x17, 0x2A)
BODY = RGBColor(0x33, 0x41, 0x55)
MUTED = RGBColor(0x64, 0x74, 0x8B)
SOFT = RGBColor(0xEE, 0xF2, 0xFF)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BORDER = RGBColor(0xE2, 0xE8, 0xF0)

FONT = "Segoe UI"
FONT_LIGHT = "Segoe UI Light"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

FOOTER_TEXT = "ГБОУ СОШ с. Ягодное · региональная инновационная площадка, 2026–2029"


# --- Низкоуровневые помощники ----------------------------------------------


def _hex(color: RGBColor) -> str:
    return "%02X%02X%02X" % (color[0], color[1], color[2])


def _plain(shape):
    """Убирает тему оформления PowerPoint: без тени и наследуемых эффектов."""
    style = shape._element.find(qn("p:style"))
    if style is not None:
        shape._element.remove(style)
    shape.shadow.inherit = False
    return shape


def _rect(slide, left, top, width, height, fill, shape=MSO_SHAPE.RECTANGLE, line=None):
    box = _plain(slide.shapes.add_shape(shape, left, top, width, height))
    if fill is None:
        box.fill.background()
    else:
        box.fill.solid()
        box.fill.fore_color.rgb = fill
    if line is None:
        box.line.fill.background()
    else:
        box.line.color.rgb = line
        box.line.width = Pt(1)
    return box


def _text(
    slide,
    left,
    top,
    width,
    height,
    text,
    *,
    size=18,
    color=BODY,
    bold=False,
    font=FONT,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    line_spacing=1.1,
):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    for index, chunk in enumerate(str(text).split("\n")):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.line_spacing = line_spacing
        run = paragraph.add_run()
        run.text = chunk
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = font
        run.font.color.rgb = color
    return box


def _set_bullet(paragraph, char="•", color=PRIMARY, indent_emu=Emu(228600)):
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("marL", str(int(indent_emu)))
    pPr.set("indent", str(-int(indent_emu)))
    buClr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(buClr, qn("a:srgbClr")).set("val", _hex(color))
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(pPr, qn("a:buChar")).set("char", char)


def _bullets(slide, left, top, width, height, items, *, size=18, gap=12, bullet=PRIMARY):
    """Список тезисов. Элемент — строка или (заголовок, пояснение)."""
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    for index, item in enumerate(items):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.line_spacing = 1.15
        paragraph.space_after = Pt(gap)
        _set_bullet(paragraph, color=bullet)
        head, tail = item if isinstance(item, tuple) else (item, "")
        if head:
            run = paragraph.add_run()
            run.text = head
            run.font.size = Pt(size)
            run.font.bold = True
            run.font.name = FONT
            run.font.color.rgb = INK
        if tail:
            run = paragraph.add_run()
            run.text = (" " if head else "") + tail
            run.font.size = Pt(size)
            run.font.name = FONT
            run.font.color.rgb = BODY
    return box


def _picture(slide, path, left, top, max_w, max_h):
    from PIL import Image

    with Image.open(path) as image:
        width, height = image.size
    scale = min(max_w / width, max_h / height)
    w, h = int(width * scale), int(height * scale)
    return slide.shapes.add_picture(
        path, left + int((max_w - w) / 2), top + int((max_h - h) / 2), w, h
    )


# --- Каркас слайда ---------------------------------------------------------


def _blank(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _rect(slide, 0, 0, SLIDE_W, SLIDE_H, WHITE)
    return slide


def _header(slide, title, kicker=None):
    _rect(slide, 0, 0, SLIDE_W, Inches(0.09), PRIMARY)
    _rect(slide, 0, Inches(0.09), Inches(2.2), Inches(0.04), TEAL)
    top = Inches(0.42)
    if kicker:
        _text(
            slide,
            Inches(0.8),
            top,
            Inches(11.7),
            Inches(0.3),
            kicker.upper(),
            size=12,
            color=PRIMARY,
            bold=True,
        )
        top += Inches(0.34)
    _text(slide, Inches(0.8), top, Inches(11.7), Inches(0.95), title, size=30, color=INK, bold=True)
    return top + Inches(0.95)


def _footer(slide, number, *, dark=False):
    color = RGBColor(0xAB, 0xC4, 0xE8) if dark else MUTED
    _text(
        slide,
        Inches(0.8),
        Inches(6.85),
        Inches(10.5),
        Inches(0.35),
        FOOTER_TEXT,
        size=11,
        color=color,
    )
    _text(
        slide,
        Inches(11.6),
        Inches(6.85),
        Inches(0.95),
        Inches(0.35),
        str(number),
        size=11,
        color=color,
        align=PP_ALIGN.RIGHT,
    )


def _stat(container, left, top, width, value, label, *, color=PRIMARY, value_size=40):
    _rect(container, left, top, width, Inches(1.55), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.08
    _text(container, left + Inches(0.28), top + Inches(0.22), width - Inches(0.5), Inches(0.75), value, size=value_size, color=color, bold=True)
    _text(container, left + Inches(0.28), top + Inches(0.94), width - Inches(0.5), Inches(0.5), label, size=13, color=MUTED)


# --- Графики ---------------------------------------------------------------


def build_charts() -> dict[str, str]:
    os.makedirs(IMG_DIR, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 13,
            "axes.edgecolor": "#CBD5E1",
            "axes.labelcolor": "#334155",
            "text.color": "#0F172A",
            "xtick.color": "#475569",
            "ytick.color": "#475569",
        }
    )
    years = ["2023/24", "2024/25", "2025/26"]
    paths = {}

    # 1. Средний балл: первый тест → ОГЭ.
    start = [3.22, 3.30, 3.36]
    exam = [3.89, 4.05, 4.14]
    fig, ax = plt.subplots(figsize=(8.2, 4.0), dpi=200)
    xs = range(len(years))
    width = 0.34
    bars1 = ax.bar([x - width / 2 for x in xs], start, width, label="Первый полный тест", color="#93B4F6")
    bars2 = ax.bar([x + width / 2 for x in xs], exam, width, label="Результат ОГЭ", color="#2563EB")
    for bar, value in list(zip(bars1, start)) + list(zip(bars2, exam)):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 0.06, f"{value:.2f}".replace(".", ","),
                ha="center", va="bottom", fontsize=11, color="#0F172A")
    for bar1, bar2, delta in zip(bars1, bars2, [0.67, 0.75, 0.78]):
        ax.annotate(
            f"+{delta:.2f}".replace(".", ","),
            xy=(bar2.get_x() + bar2.get_width() / 2, bar2.get_height() + 0.42),
            ha="center", fontsize=12, color="#16A34A", fontweight="bold",
        )
    ax.set_xticks(list(xs))
    ax.set_xticklabels(years)
    ax.set_ylim(0, 5.6)
    ax.set_ylabel("Средний балл")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=2, fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#E2E8F0", linewidth=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    paths["baly"] = os.path.join(IMG_DIR, "chart_baly.png")
    fig.savefig(paths["baly"], transparent=False, facecolor="white")
    plt.close(fig)

    # 2. Красная зона приоритетных микронавыков.
    zone_start = [43, 39, 36]
    zone_end = [21, 17, 14]
    fig, ax = plt.subplots(figsize=(8.2, 4.0), dpi=200)
    bars1 = ax.bar([x - width / 2 for x in xs], zone_start, width, label="Начало года", color="#FCA5A5")
    bars2 = ax.bar([x + width / 2 for x in xs], zone_end, width, label="Конец года", color="#16A34A")
    for bar, value in list(zip(bars1, zone_start)) + list(zip(bars2, zone_end)):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 1.2, f"{value} %",
                ha="center", va="bottom", fontsize=11, color="#0F172A")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(years)
    ax.set_ylim(0, 52)
    ax.set_ylabel("Микронавыки ниже 45 %")
    ax.legend(frameon=False, loc="upper right", fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#E2E8F0", linewidth=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    paths["zona"] = os.path.join(IMG_DIR, "chart_zona.png")
    fig.savefig(paths["zona"], transparent=False, facecolor="white")
    plt.close(fig)

    # 3. Экономия времени учителя и совпадение отметок.
    time_gain = [54, 63, 70]
    marks = [83, 90, 91]
    fig, ax = plt.subplots(figsize=(8.2, 4.0), dpi=200)
    bars = ax.bar(list(xs), time_gain, width=0.42, color="#0EA5E9", label="Экономия времени учителя")
    for bar, value in zip(bars, time_gain):
        ax.text(bar.get_x() + bar.get_width() / 2, value - 7, f"{value} %",
                ha="center", color="white", fontsize=12, fontweight="bold")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(years)
    ax.set_ylim(0, 110)
    ax.set_ylabel("Проценты")
    ax.spines[["top"]].set_visible(False)
    ax2 = ax.twinx()
    ax2.plot(list(xs), marks, marker="o", markersize=8, linewidth=3, color="#1E40AF",
             label="Совпадение отметок")
    for x, value in zip(xs, marks):
        ax2.annotate(f"{value} %", (x, value), textcoords="offset points", xytext=(0, 12),
                     ha="center", fontsize=11, color="#1E40AF", fontweight="bold")
    ax2.set_ylim(60, 110)
    ax2.set_ylabel("Совпадение отметок, %", color="#1E40AF")
    ax2.tick_params(colors="#1E40AF")
    ax2.spines[["top"]].set_visible(False)
    handles1, labels1 = ax.get_legend_handles_labels()
    handles2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(handles1 + handles2, labels1 + labels2, frameon=False,
              loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=2, fontsize=10)
    fig.tight_layout()
    paths["effekt"] = os.path.join(IMG_DIR, "chart_effekt.png")
    fig.savefig(paths["effekt"], transparent=False, facecolor="white")
    plt.close(fig)

    return paths


# --- Слайды ----------------------------------------------------------------


def slide_title(prs, number):
    slide = _blank(prs)
    _rect(slide, 0, 0, SLIDE_W, SLIDE_H, DEEP)
    _rect(slide, 0, 0, SLIDE_W, Inches(0.12), TEAL)
    _rect(slide, Inches(0.8), Inches(4.62), Inches(2.4), Inches(0.06), TEAL)
    if os.path.exists(LOGO_PATH):
        slide.shapes.add_picture(LOGO_PATH, Inches(11.35), Inches(0.55), Inches(1.35), Inches(1.33))
    _text(slide, Inches(0.8), Inches(1.05), Inches(9.5), Inches(0.4),
          "ФЕСТИВАЛЬ РЕГИОНАЛЬНЫХ ИННОВАЦИОННЫХ ПЛОЩАДОК · САМАРА, 9 ДЕКАБРЯ 2026",
          size=13, color=SKY, bold=True)
    _text(slide, Inches(0.8), Inches(1.65), Inches(11.2), Inches(2.4),
          "Адаптивная система\nперсонализированной подготовки\nк ОГЭ по информатике",
          size=40, color=WHITE, bold=True, line_spacing=1.05)
    _text(slide, Inches(0.8), Inches(4.85), Inches(10.5), Inches(0.9),
          "Диагностика микронавыков, адаптивная сложность заданий\nи развёртывание в новой школе за полчаса",
          size=18, color=RGBColor(0xC7, 0xDD, 0xF7), font=FONT_LIGHT)
    _text(slide, Inches(0.8), Inches(6.15), Inches(11.0), Inches(0.8),
          "Фоломкин Алексей Иванович, учитель информатики ГБОУ СОШ с. Ягодное —\n"
          "руководитель региональной инновационной площадки, 2026–2029",
          size=14, color=RGBColor(0xAB, 0xC4, 0xE8))
    return slide


def slide_problem(prs, number):
    slide = _blank(prs)
    top = _header(slide, "В одном классе — разный уровень подготовки", "Зачем это нужно")
    _bullets(
        slide, Inches(0.8), top + Inches(0.25), Inches(7.3), Inches(3.9),
        [
            ("Разный старт.", "Одному нужен разбор с нуля, другому — задания повышенного уровня. Один вариант на всех бесполезен."),
            ("Списывание.", "Онлайн-платформы дают доступ к готовым ответам: тест перестаёт показывать реальную картину."),
            ("Время учителя.", "Тридцать индивидуальных карточек за вечер не собрать, не проверить и не разобрать."),
            ("Оценка без причины.", "Ноль за задание 1 — это четыре разных дефицита: формула, запятая, единицы, кодировка."),
        ],
        size=16,
    )
    _rect(slide, Inches(8.55), top + Inches(0.25), Inches(4.0), Inches(3.45), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.05
    _text(slide, Inches(8.9), top + Inches(0.5), Inches(3.4), Inches(0.4), "Ягодное, 2025/26", size=13, color=PRIMARY, bold=True)
    _text(slide, Inches(8.9), top + Inches(0.95), Inches(3.4), Inches(1.1), "78 из 85", size=44, color=PRIMARY, bold=True)
    _text(slide, Inches(8.9), top + Inches(2.0), Inches(3.4), Inches(0.9), "девятиклассников выбрали ОГЭ по информатике — больше 90 % параллели", size=14, color=BODY)
    _text(slide, Inches(8.9), top + Inches(3.05), Inches(3.4), Inches(1.0), "Массовый выбор = максимальная нагрузка на учителя", size=13, color=MUTED)
    _footer(slide, number)
    return slide


def slide_microskill(prs, number):
    slide = _blank(prs)
    top = _header(slide, "Единица работы — микронавык, а не номер задания", "Методическая основа")
    _bullets(
        slide, Inches(0.8), top + Inches(0.2), Inches(6.6), Inches(3.6),
        [
            ("Задание 1 — это пять умений:", "формула объёма, лишние запятая и пробел, перевод Кбайт в биты, кодировки, двойной пробел."),
            ("Чинить надо конкретный пробел.", "Если ошибка в запятой, учить формулу бессмысленно."),
            ("Разметка экспертиза + нейросеть.", "Веса навыков проверяет учитель — финальное слово всегда за ним."),
        ],
        size=16,
    )
    _rect(slide, Inches(7.65), top + Inches(0.2), Inches(4.9), Inches(3.55), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=BORDER).adjustments[0] = 0.04
    _text(slide, Inches(8.0), top + Inches(0.45), Inches(4.2), Inches(0.4), "Рабочая база сегодня", size=13, color=PRIMARY, bold=True)
    _text(slide, Inches(8.0), top + Inches(0.95), Inches(2.1), Inches(0.8), "97", size=44, color=PRIMARY, bold=True)
    _text(slide, Inches(8.0), top + Inches(1.85), Inches(2.1), Inches(0.6), "микронавыков", size=13, color=MUTED)
    _text(slide, Inches(10.2), top + Inches(0.95), Inches(2.1), Inches(0.8), "964", size=44, color=TEAL, bold=True)
    _text(slide, Inches(10.2), top + Inches(1.85), Inches(2.1), Inches(0.6), "задания в банке", size=13, color=MUTED)
    _text(slide, Inches(8.0), top + Inches(2.75), Inches(4.2), Inches(0.7),
          "1 404 теста выполнено учениками · 271 ученик в базе", size=13, color=BODY)
    _footer(slide, number)
    return slide


def slide_contours(prs, number):
    slide = _blank(prs)
    top = _header(slide, "Два контура адаптивности работают одновременно", "Как это работает")
    row_h = Inches(1.0)
    box_w = Inches(3.15)
    gap = Inches(0.55)
    start_x = Inches(0.8)

    labels = (
        ("Контур 1 · сложность", PRIMARY, [
            "Уровень ученика",
            "Задание нужной трудности",
            "Верно — вверх, ошибка — вниз",
        ]),
        ("Контур 2 · микронавыки", TEAL, [
            "Матрица навыков после ответа",
            "Приоритеты учителя",
            "Индивидуальный вариант",
        ]),
    )
    y = top + Inches(0.35)
    row_step = Inches(1.95)
    for caption, color, boxes in labels:
        _text(slide, start_x, y, Inches(4.0), Inches(0.35), caption.upper(), size=12, color=color, bold=True)
        for index, label in enumerate(boxes):
            left = start_x + index * (box_w + gap)
            _rect(slide, left, y + Inches(0.45), box_w, row_h, WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=color).adjustments[0] = 0.12
            _text(slide, left + Inches(0.2), y + Inches(0.45), box_w - Inches(0.4), row_h, label,
                  size=14, color=INK, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER)
            if index < len(boxes) - 1:
                arrow = _plain(slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, left + box_w + Inches(0.1),
                                                      y + Inches(0.78), Inches(0.35), Inches(0.34)))
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = color
                arrow.line.fill.background()
        y += row_step

    _rect(slide, start_x, top + Inches(4.15), Inches(11.9), Inches(0.85), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.15
    _text(slide, start_x + Inches(0.35), top + Inches(4.15), Inches(11.2), Inches(0.85),
          "Вариант собирается под конкретного ученика на конкретный день — списать у соседа нечего",
          size=16, color=PRIMARY_DARK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    _footer(slide, number)
    return slide


def slide_teacher_view(prs, number):
    slide = _blank(prs)
    top = _header(slide, "Что видит учитель: от теста к адресному заданию", "Результат для педагога")
    heatmap = os.path.join(REPO_ROOT, "docs_images", "chart_class_heatmap.png")
    if os.path.exists(heatmap):
        _picture(slide, heatmap, Inches(0.8), top + Inches(0.35), Inches(6.4), Inches(3.6))
        _text(slide, Inches(0.8), top + Inches(4.05), Inches(6.4), Inches(0.4),
              "Тепловая карта микронавыков класса", size=12, color=MUTED, align=PP_ALIGN.CENTER)
    _bullets(
        slide, Inches(7.6), top + Inches(0.35), Inches(4.95), Inches(4.0),
        [
            ("Карта навыков", "по классу и по каждому ученику: что закреплено, где пробел."),
            ("Отчёты", "статистика класса, динамика, низкая решаемость, паттерны ошибок, сравнение периодов."),
            ("Защита от списывания", "детектор аномалий по времени, анализ повторов, учёт подсказок, цветовая идентификация места."),
            ("Полная автономность", "локальная сеть школы, без интернета и без облака."),
        ],
        size=15,
        gap=10,
    )
    _footer(slide, number)
    return slide


def slide_results(prs, number, charts):
    slide = _blank(prs)
    top = _header(slide, "Что показал мониторинг в нашей школе", "Три учебных года")
    _picture(slide, charts["baly"], Inches(0.6), top + Inches(0.25), Inches(8.0), Inches(4.3))
    _bullets(
        slide, Inches(9.0), top + Inches(0.4), Inches(3.6), Inches(4.0),
        [
            ("65 / 70 / 78", "учеников в 2023/24, 2024/25, 2025/26 — всего 213."),
            ("+0,67 / +0,75 / +0,78", "балла от первого полного теста до ОГЭ."),
            ("Одна и та же группа", "стартовый срез сравнивается с экзаменационным результатом."),
        ],
        size=15,
        gap=12,
    )
    _footer(slide, number)
    return slide


def slide_second_block(prs, number, charts):
    slide = _blank(prs)
    top = _header(slide, "Пробелы закрываются, времени уходит меньше", "Внутри школы")
    _picture(slide, charts["zona"], Inches(0.5), top + Inches(0.15), Inches(6.2), Inches(3.4))
    _picture(slide, charts["effekt"], Inches(6.85), top + Inches(0.15), Inches(6.2), Inches(3.4))
    _text(slide, Inches(0.5), top + Inches(3.55), Inches(6.2), Inches(0.4),
          "Доля приоритетных микронавыков ниже 45 %: 43 → 21, 39 → 17, 36 → 14 %",
          size=12, color=BODY, align=PP_ALIGN.CENTER)
    _text(slide, Inches(6.85), top + Inches(3.55), Inches(6.2), Inches(0.4),
          "Экономия времени учителя: 54 → 63 → 70 % · совпадение годовой и экзаменационной отметки: 83 → 91 %",
          size=12, color=BODY, align=PP_ALIGN.CENTER)
    _text(slide, Inches(0.6), Inches(6.35), Inches(11.9), Inches(0.4),
          "Внутренний мониторинг, не контролируемый эксперимент: цифры описывают совокупный эффект методики, "
          "а не изолированный вклад программы",
          size=11, color=MUTED, align=PP_ALIGN.CENTER)
    _footer(slide, number)
    return slide


def slide_years(prs, number):
    slide = _blank(prs)
    top = _header(slide, "Три учебных года до статуса: что мы делали", "Предыстория площадки")
    cards = (
        ("В своей школе", PRIMARY,
         "Собирали и анализировали результаты: 213 девятиклассников, каждый тест и каждый микронавык — "
         "от первого полного теста до ОГЭ."),
        ("В школах района", TEAL,
         "Устанавливали программу для сбора и анализа данных: другая наполняемость, другая техника, "
         "другие учителя."),
    )
    left = Inches(0.8)
    for title, color, text in cards:
        _rect(slide, left, top + Inches(0.2), Inches(5.75), Inches(1.8), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=BORDER).adjustments[0] = 0.05
        _rect(slide, left, top + Inches(0.2), Inches(0.09), Inches(1.8), color)
        _text(slide, left + Inches(0.42), top + Inches(0.42), Inches(5.0), Inches(0.4), title, size=18, color=INK, bold=True)
        _text(slide, left + Inches(0.42), top + Inches(0.92), Inches(4.95), Inches(0.95), text, size=14, color=BODY)
        left += Inches(6.15)

    line_y = top + Inches(3.05)
    _rect(slide, Inches(1.3), line_y + Inches(0.14), Inches(10.4), Inches(0.03), BORDER)
    points = (
        ("2023/24", "старт наблюдений", PRIMARY),
        ("2024/25", "второй год", PRIMARY),
        ("2025/26", "78 учеников из 85", PRIMARY),
        ("июнь 2026", "статус РИП", TEAL),
    )
    for index, (year, label, color) in enumerate(points):
        x = Inches(1.3) + index * Inches(3.25)
        dot = _plain(slide.shapes.add_shape(MSO_SHAPE.OVAL, x, line_y, Inches(0.3), Inches(0.3)))
        dot.fill.solid()
        dot.fill.fore_color.rgb = color
        dot.line.fill.background()
        _text(slide, x - Inches(0.15), line_y - Inches(0.55), Inches(2.3), Inches(0.4), year, size=15, color=color, bold=True)
        _text(slide, x - Inches(0.15), line_y + Inches(0.42), Inches(2.3), Inches(0.4), label, size=12, color=MUTED)

    _rect(slide, Inches(0.8), top + Inches(4.05), Inches(11.65), Inches(0.95), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.15
    _text(slide, Inches(1.15), top + Inches(4.05), Inches(11.0), Inches(0.95),
          "Итог трёх лет: увидели не только результаты, но и пробелы в системе — и настоящие запросы школ",
          size=16, color=PRIMARY_DARK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    _footer(slide, number)
    return slide


def slide_schools(prs, number):
    slide = _blank(prs)
    top = _header(slide, "Что выяснили в школах и что изменили", "Обратная связь площадки")

    found = (
        ("Количество и разный уровень", "25–30 учеников в классе, подготовка разная: одному нужен разбор с нуля, другому — задание повышенного уровня."),
        ("Нет локальной сети", "Сетевую версию не развернуть: общей базы результатов в школе не появляется."),
        ("Нет сервера для базы", "Хранить результаты негде — всё остаётся в журнале учителя."),
        ("Запросы на доработки", "«На бумаге решать неудобно», «хочу видеть, как изменился результат за период»."),
    )
    changed = (
        ("Черновики в программе", "Ученик решает на экране вместо листа: решение сохраняется, почерк разбирать не нужно."),
        ("Отчёты сравнения периодов", "Как изменился результат за четверть и за год — по классу и по каждому ученику."),
        ("Локальный режим", "Установочный пакет для школ без сети: развёртывание за полчаса, без программиста."),
        ("Обновления по запросам", "Список доработок собираем у коллег и учеников — и включаем в релизы."),
    )

    _rect(slide, Inches(0.8), top + Inches(0.15), Inches(5.6), Inches(3.95), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=BORDER).adjustments[0] = 0.03
    _text(slide, Inches(1.1), top + Inches(0.38), Inches(5.0), Inches(0.35), "ЧТО ВЫЯСНИЛИ В ШКОЛАХ", size=12, color=DANGER, bold=True)
    _bullets(slide, Inches(1.1), top + Inches(0.8), Inches(5.0), Inches(3.2), found, size=12, gap=10, bullet=DANGER)

    arrow = _plain(slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(6.55), top + Inches(1.8), Inches(0.5), Inches(0.55)))
    arrow.fill.solid()
    arrow.fill.fore_color.rgb = RGBColor(0x94, 0xA3, 0xB8)
    arrow.line.fill.background()

    _rect(slide, Inches(7.15), top + Inches(0.15), Inches(5.35), Inches(3.95), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.03
    _text(slide, Inches(7.45), top + Inches(0.38), Inches(4.8), Inches(0.35), "ЧТО ИЗМЕНИЛИ В ПРОГРАММЕ", size=12, color=SUCCESS, bold=True)
    _bullets(slide, Inches(7.45), top + Inches(0.8), Inches(4.8), Inches(3.2), changed, size=12, gap=10, bullet=SUCCESS)
    _footer(slide, number)
    return slide


def slide_now(prs, number):
    slide = _blank(prs)
    top = _header(slide, "Площадка в этом году: сообщество и пять школ", "2026/27 учебный год")
    _rect(slide, Inches(0.8), top + Inches(0.15), Inches(11.65), Inches(1.0), PRIMARY, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.12
    _text(slide, Inches(1.15), top + Inches(0.15), Inches(11.0), Inches(1.0),
          "Задача года: собрать сообщество учителей и подключить не менее 5 школ",
          size=19, color=WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE)

    columns = (
        ("Уже работают", PRIMARY,
         "Гимназия № 38 (Тольятти), с. Выселки, с. Тимофеевка, пос. Луначарский.\n"
         "13 ноября 2026 — официальный старт в гимназии № 38."),
        ("Что делаем сейчас", TEAL,
         "Семинары, вебинары и методические объединения района, стажировки в Ягодном, "
         "помощь с установкой и настройкой базы, сбор входных срезов."),
        ("Готовность продукта", SKY,
         "Рецензия СФ МГПУ, призёр «Взлёта», победитель «Профильного стартапа: 2030»."),
    )
    left = Inches(0.8)
    for title, color, text in columns:
        _rect(slide, left, top + Inches(1.45), Inches(3.7), Inches(2.55), WHITE, MSO_SHAPE.ROUNDED_RECTANGLE, line=BORDER).adjustments[0] = 0.04
        _rect(slide, left, top + Inches(1.45), Inches(3.7), Inches(0.09), color)
        _text(slide, left + Inches(0.3), top + Inches(1.75), Inches(3.1), Inches(0.45), title, size=17, color=INK, bold=True)
        _text(slide, left + Inches(0.3), top + Inches(2.3), Inches(3.1), Inches(1.6), text, size=13, color=BODY)
        left += Inches(3.95)

    _rect(slide, Inches(0.8), top + Inches(4.25), Inches(11.65), Inches(0.62), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.2
    _text(slide, Inches(1.15), top + Inches(4.25), Inches(11.0), Inches(0.62),
          "12 декабря — «Педагогическая Гавань», всероссийский уровень: ещё один канал к школам области",
          size=15, color=PRIMARY_DARK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    _footer(slide, number)
    return slide


def slide_plan(prs, number):
    slide = _blank(prs)
    top = _header(slide, "План площадки: 2026–2029", "Три этапа")
    stages = (
        ("I этап · идёт сейчас", "сентябрь 2026 — май 2027", ["Не менее 5 школ района и г. о. Жигулёвск", "Соглашения, семинары, сетевое сообщество", "Акты внедрения и отзывы учителей"], PRIMARY),
        ("II этап", "сентябрь 2027 — май 2028", ["Не менее 10 школ Самарской области", "Обучение учителей, серверный модуль на АльтЛинукс", "Входное и итоговое тестирование в каждой школе"], TEAL),
        ("III этап", "сентябрь 2028 — август 2029", ["Анализ двух лет и корректировка алгоритма", "Методические рекомендации, итоговые отчёты", "Не менее 3 публикаций и итоговые семинары"], SKY),
    )
    left = Inches(0.8)
    for index, (name, period, items, color) in enumerate(stages, start=1):
        _rect(slide, left, top + Inches(0.3), Inches(3.7), Inches(0.95), color, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.12
        _text(slide, left + Inches(0.3), top + Inches(0.4), Inches(3.1), Inches(0.35), name, size=17, color=WHITE, bold=True)
        _text(slide, left + Inches(0.3), top + Inches(0.74), Inches(3.1), Inches(0.35), period, size=12, color=WHITE)
        _bullets(slide, left + Inches(0.05), top + Inches(1.5), Inches(3.6), Inches(2.6), items, size=13, gap=8, bullet=color)
        if index < 3:
            arrow = _plain(slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, left + Inches(3.72),
                                                  top + Inches(0.55), Inches(0.22), Inches(0.4)))
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = RGBColor(0x94, 0xA3, 0xB8)
            arrow.line.fill.background()
        left += Inches(3.95)

    _rect(slide, Inches(0.8), top + Inches(3.9), Inches(11.65), Inches(0.95), SOFT, MSO_SHAPE.ROUNDED_RECTANGLE).adjustments[0] = 0.15
    _text(slide, Inches(1.15), top + Inches(3.9), Inches(11.0), Inches(0.95),
          "Опора этапов — то, что уже сделано: работающая программа, рецензированные методические рекомендации, "
          "действующие договоры и первая внешняя апробация в гимназии № 38",
          size=15, color=PRIMARY_DARK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    _footer(slide, number)
    return slide


def slide_final(prs, number):
    slide = _blank(prs)
    _rect(slide, 0, 0, SLIDE_W, SLIDE_H, DEEP)
    _rect(slide, 0, 0, SLIDE_W, Inches(0.12), TEAL)
    if os.path.exists(LOGO_PATH):
        slide.shapes.add_picture(LOGO_PATH, Inches(11.4), Inches(0.75), Inches(1.25), Inches(1.23))
    _text(slide, Inches(0.8), Inches(1.15), Inches(9.5), Inches(0.5), "ЧТО НУЖНО ОТ ШКОЛЫ", size=13, color=SKY, bold=True)
    _text(slide, Inches(0.8), Inches(1.65), Inches(9.8), Inches(1.6),
          "Желание попробовать\nи один компьютерный класс", size=38, color=WHITE, bold=True, line_spacing=1.1)
    _text(slide, Inches(0.8), Inches(3.35), Inches(9.8), Inches(1.0),
          "Дальше — стажировка на базе площадки в Ягодном, методическая и техническая поддержка,\nобновления программы в течение учебного года.",
          size=16, color=RGBColor(0xC7, 0xDD, 0xF7))
    _rect(slide, Inches(0.8), Inches(4.55), Inches(2.4), Inches(0.06), TEAL)
    _text(slide, Inches(0.8), Inches(4.9), Inches(10.5), Inches(1.2),
          "Фоломкин Алексей Иванович, руководитель площадки\n"
          "+7 927 891-20-80 · a.folomkin@yandex.ru\n"
          "445144, Самарская обл., Ставропольский р-н, с. Ягодное, ул. Вознесенского, 32-А",
          size=15, color=WHITE, line_spacing=1.3)
    _text(slide, Inches(0.8), Inches(6.55), Inches(11.0), Inches(0.4),
          "yagodnoe-sch.cuso-edu.ru/news/3614 — страница региональной инновационной площадки",
          size=13, color=RGBColor(0xAB, 0xC4, 0xE8))
    return slide


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    charts = build_charts()

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    builders = [
        slide_title,
        slide_problem,
        slide_microskill,
        slide_contours,
        slide_teacher_view,
        slide_years,
        lambda p, n: slide_results(p, n, charts),
        lambda p, n: slide_second_block(p, n, charts),
        slide_schools,
        slide_now,
        slide_plan,
        slide_final,
    ]
    for number, build in enumerate(builders, start=1):
        build(prs, number)

    prs.save(PPTX_PATH)
    print(f"Слайдов: {len(prs.slides._sldIdLst)}")
    print(f"Презентация: {PPTX_PATH}")
    print(f"Графики: {IMG_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
