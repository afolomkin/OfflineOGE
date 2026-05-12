"""Палитра и шрифты для Flet UI.

Зеркало ``app/ui/theme.py`` (Microsoft Fluent / Windows 11 accent), но
без зависимостей от tkinter/customtkinter. Используется во всех View'ах
``fapp/views/*``: импортируйте ``Theme`` и берите цвета/шрифты отсюда,
не пишите магические литералы.
"""
from __future__ import annotations


class Theme:
    """Единый Windows-подобный стиль (Fluent Design) для Flet UI."""

    # ------------------------------------------------------------------ fonts
    FONT_FAMILY_UI = "Segoe UI"
    FONT_FAMILY_MONO = "Consolas"

    SIZE_SMALL = 11
    SIZE_NORMAL = 13
    SIZE_LARGE = 15
    SIZE_XLARGE = 18
    SIZE_XXLARGE = 24

    # ------------------------------------------------------------ palette: brand
    PRIMARY = "#2563EB"
    PRIMARY_HOVER = "#1D4ED8"
    PRIMARY_PRESSED = "#1E40AF"
    PRIMARY_LIGHT = "#DBEAFE"

    SUCCESS = "#16A34A"
    SUCCESS_HOVER = "#15803D"
    SUCCESS_LIGHT = "#DCFCE7"

    DANGER = "#E11D48"
    DANGER_HOVER = "#BE123C"
    DANGER_LIGHT = "#FFE4E6"

    WARNING = "#F97316"
    WARNING_HOVER = "#EA580C"
    WARNING_LIGHT = "#FFEDD5"

    INFO = "#0EA5E9"
    INFO_HOVER = "#0284C7"

    # ------------------------------------------------------- palette: surfaces
    BG_BASE = "#EEF2FF"
    BG_PANEL = "#FFFFFF"
    BG_CARD = "#F8FAFC"
    BG_HOVER = "#F1F5F9"
    BG_ACTIVE = "#E0F2FE"
    BG_SUBTLE = "#F8FAFC"
    BG_ELEVATED = "#FFFFFF"
    BG_GLASS = "#FFFFFFE6"

    # Sidebar (тёмный навигационный рельс).
    # ``SIDEBAR_HOVER`` — мягкий серый «overlay» на ховер (Win11-стиль).
    # ``SIDEBAR_PRESSED`` — более тёмный для активного нажатия.
    # ``SIDEBAR_INDICATOR`` — синий акцент полоски-индикатора слева.
    SIDEBAR = "#0B1120"
    SIDEBAR_HOVER = "#172033"
    SIDEBAR_PRESSED = "#1D4ED8"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#CBD5E1"
    SIDEBAR_INDICATOR = "#38BDF8"
    # ``SIDEBAR_DIVIDER`` — горизонтальный разделитель внутри тёмного
    # сайдбара (между секциями меню и под шапкой). Светлее чем фон,
    # темнее чем hover — единственный «дозволенный» граничный оттенок
    # на тёмной поверхности.
    SIDEBAR_DIVIDER = "#1E293B"

    # ------------------------------------------------------ palette: borders
    BORDER = "#E2E8F0"
    BORDER_STRONG = "#CBD5E1"
    BORDER_FOCUS = "#2563EB"
    DIVIDER = "#E5E7EB"

    # ------------------------------------------------------- palette: text
    TEXT_PRIMARY = "#0F172A"
    TEXT_SECONDARY = "#334155"
    TEXT_TERTIARY = "#64748B"
    TEXT_MUTED = "#94A3B8"
    TEXT_DISABLED = "#CBD5E1"
    TEXT_ON_PRIMARY = "#FFFFFF"
    TEXT_LINK = "#2563EB"

    # -------------------------------------------------- admin-modern accents
    ADMIN_GRADIENT_START = "#0F172A"
    ADMIN_GRADIENT_END = "#312E81"
    ADMIN_ACCENT = "#38BDF8"
    ADMIN_ACCENT_ALT = "#A78BFA"
    ADMIN_SURFACE_TINT = "#EFF6FF"

    # -------------------------------------------------------- chart palettes
    # Те же цвета, что в matplotlib MainPanel — плавный визуальный переход.
    CHART_PERIOD_LEFT = "#FF7043"
    CHART_PERIOD_RIGHT = "#42A5F5"
    CHART_LEADERS = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]
