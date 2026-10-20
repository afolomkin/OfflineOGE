"""Генерация иконок для бокового меню через PIL (без внешних файлов)."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from customtkinter import CTkImage


_SZ = 20


def _img(draw_fn):
    img = Image.new("RGBA", (_SZ, _SZ), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw_fn(draw)
    return img


def _ctk(pil_img):
    try:
        return CTkImage(light_image=pil_img, dark_image=pil_img, size=(_SZ, _SZ))
    except Exception:
        return None


def _r(draw, x1, y1, x2, y2, color="#FFFFFF"):
    draw.rectangle([x1, y1, x2, y2], fill=color)


def _c(draw, cx, cy, r, color="#FFFFFF"):
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)


def chart_bar(color="#60CDFF"):
    def fn(d):
        _r(d, 2, 8, 5, 17, color)
        _r(d, 7, 3, 10, 17, color)
        _r(d, 12, 6, 15, 17, color)
    return _ctk(_img(fn))


def chart_line(color="#4FC3F7"):
    def fn(d):
        pts = [(2, 14), (6, 10), (10, 12), (14, 5), (17, 8)]
        d.line(pts, fill=color, width=2)
        for x, y in pts:
            _c(d, x, y, 2, color)
    return _ctk(_img(fn))


def person(color="#81C784"):
    def fn(d):
        _c(d, 10, 6, 5, color)
        d.polygon([(3, 17), (17, 17), (14, 10), (6, 10)], fill=color)
    return _ctk(_img(fn))


def users(color="#4FC3F7"):
    def fn(d):
        _c(d, 7, 5, 3, color)
        d.polygon([(2, 15), (12, 15), (10, 10), (4, 10)], fill=color)
        _c(d, 14, 6, 3, color)
        d.polygon([(11, 17), (18, 17), (17, 12), (12, 12)], fill=color)
    return _ctk(_img(fn))


def star(color="#FFD54F"):
    def fn(d):
        cx, cy = 10, 10
        pts = []
        for i in range(5):
            a = i * 4 * math.pi / 5 - math.pi / 2
            r = 7 if i % 2 == 0 else 3
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        d.polygon(pts, fill=color)
    return _ctk(_img(fn))


def clock(color="#F06292"):
    def fn(d):
        _c(d, 10, 10, 8, color)
        d.line([(10, 5), (10, 10), (13, 12)], fill="#1F1F1F", width=2)
    return _ctk(_img(fn))


def book(color="#BA68C8"):
    def fn(d):
        _r(d, 3, 3, 6, 17, color)
        _r(d, 7, 3, 16, 17, color)
        d.line([(7, 5), (14, 5)], fill="#FFFFFF", width=1)
        d.line([(7, 8), (14, 8)], fill="#FFFFFF", width=1)
        d.line([(7, 11), (12, 11)], fill="#FFFFFF", width=1)
    return _ctk(_img(fn))


def task_list(color="#4DD0E1"):
    def fn(d):
        _r(d, 3, 2, 16, 5, color)
        _r(d, 3, 8, 16, 11, color)
        _r(d, 3, 14, 16, 17, color)
        d.line([(2, 3), (17, 3)], fill="#FFFFFF", width=1)
        d.line([(2, 9), (17, 9)], fill="#FFFFFF", width=1)
        d.line([(2, 15), (17, 15)], fill="#FFFFFF", width=1)
    return _ctk(_img(fn))


def gear(color="#90A4AE"):
    def fn(d):
        _c(d, 10, 10, 7, color)
        _c(d, 10, 10, 4, "#1F1F1F")
        for a in range(0, 360, 45):
            rad = a * math.pi / 180
            x = 10 + 8 * math.cos(rad)
            y = 10 + 8 * math.sin(rad)
            _c(d, x, y, 2.5, color)
    return _ctk(_img(fn))


def exit_icon(color="#E11D48"):
    def fn(d):
        d.line([(3, 3), (17, 17)], fill=color, width=2)
        d.line([(17, 3), (3, 17)], fill=color, width=2)
    return _ctk(_img(fn))


def message(color="#4FC3F7"):
    def fn(d):
        _r(d, 2, 3, 17, 13, color)
        d.polygon([(3, 13), (8, 13), (10, 17)], fill=color)
    return _ctk(_img(fn))


def refresh(color="#4DD0E1"):
    def fn(d):
        d.arc([(2, 3), (17, 17)], 45, 315, fill=color, width=2)
        d.polygon([(13, 3), (17, 7), (13, 11)], fill=color)
    return _ctk(_img(fn))


def settings_icon(color="#90A4AE"):
    def fn(d):
        for x, y, r in [(10, 5, 2.5), (5, 10, 2.5), (10, 15, 2.5),
                         (15, 10, 2.5), (7, 7, 2.5), (13, 7, 2.5),
                         (13, 13, 2.5), (7, 13, 2.5)]:
            _c(d, x, y, r, color)
        _c(d, 10, 10, 4, "#1F1F1F")
    return _ctk(_img(fn))


def warning_icon(color="#F97316"):
    def fn(d):
        d.polygon([(10, 2), (18, 17), (2, 17)], fill=color)
        _r(d, 9, 7, 11, 13, "#1F1F1F")
        _r(d, 9, 14, 11, 15, "#1F1F1F")
    return _ctk(_img(fn))


def theory(color="#42A5F5"):
    def fn(d):
        _r(d, 3, 2, 6, 17, color)
        d.ellipse([(8, 2), (16, 9)], fill=color)
        _r(d, 8, 10, 16, 17, color)
    return _ctk(_img(fn))


def student(color="#66BB6A"):
    def fn(d):
        _c(d, 10, 6, 4, color)
        d.ellipse([(3, 11), (17, 18)], fill=color)
    return _ctk(_img(fn))


def report(color="#AB47BC"):
    def fn(d):
        _r(d, 3, 2, 16, 17, color)
        _r(d, 6, 5, 14, 7, "#1F1F1F")
        _r(d, 6, 9, 14, 11, "#1F1F1F")
        _r(d, 6, 13, 10, 15, "#1F1F1F")
    return _ctk(_img(fn))


def edit_icon(color="#FFA726"):
    def fn(d):
        d.polygon([(4, 16), (14, 5), (17, 8), (6, 18)], fill=color)
        _r(d, 13, 3, 17, 7, color)
        _r(d, 15, 3, 19, 7, color)
        _r(d, 13, 5, 17, 9, color)
    return _ctk(_img(fn))


def dynamics(color="#26C6DA"):
    def fn(d):
        pts = [(2, 15), (6, 10), (10, 11), (14, 4), (17, 3)]
        d.line(pts, fill=color, width=2)
        d.line([(2, 15), (17, 15)], fill=color, width=1)
        for x, y in pts:
            _c(d, x, y, 2, color)
    return _ctk(_img(fn))
