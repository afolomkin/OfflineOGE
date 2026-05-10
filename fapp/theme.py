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
    PRIMARY = "#0078D4"
    PRIMARY_HOVER = "#106EBE"
    PRIMARY_PRESSED = "#005A9E"
    PRIMARY_LIGHT = "#DEECF9"

    SUCCESS = "#107C10"
    SUCCESS_HOVER = "#0E6E0E"
    SUCCESS_LIGHT = "#DFF6DD"

    DANGER = "#D13438"
    DANGER_HOVER = "#A4262C"
    DANGER_LIGHT = "#FDE7E9"

    WARNING = "#F7630C"
    WARNING_HOVER = "#D9540B"
    WARNING_LIGHT = "#FFF4CE"

    INFO = "#2B88D8"
    INFO_HOVER = "#1A7BC5"

    # ------------------------------------------------------- palette: surfaces
    BG_BASE = "#F3F3F3"
    BG_PANEL = "#FFFFFF"
    BG_CARD = "#FAFAFA"
    BG_HOVER = "#F5F5F5"
    BG_ACTIVE = "#EAEAEA"
    BG_SUBTLE = "#F8F9FA"

    # Sidebar (тёмный навигационный рельс).
    # ``SIDEBAR_HOVER`` — мягкий серый «overlay» на ховер (Win11-стиль).
    # ``SIDEBAR_PRESSED`` — более тёмный для активного нажатия.
    # ``SIDEBAR_INDICATOR`` — синий акцент полоски-индикатора слева.
    SIDEBAR = "#2B2B2B"
    SIDEBAR_HOVER = "#3D3D3D"
    SIDEBAR_PRESSED = "#0078D4"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#D5D5D5"
    SIDEBAR_INDICATOR = "#0078D4"
    # ``SIDEBAR_DIVIDER`` — горизонтальный разделитель внутри тёмного
    # сайдбара (между секциями меню и под шапкой). Светлее чем фон,
    # темнее чем hover — единственный «дозволенный» граничный оттенок
    # на тёмной поверхности.
    SIDEBAR_DIVIDER = "#3A3A3A"

    # ------------------------------------------------------ palette: borders
    BORDER = "#E1E1E1"
    BORDER_STRONG = "#C8C8C8"
    BORDER_FOCUS = "#0078D4"
    DIVIDER = "#EDEDED"

    # ------------------------------------------------------- palette: text
    TEXT_PRIMARY = "#1F1F1F"
    TEXT_SECONDARY = "#424242"
    TEXT_TERTIARY = "#616161"
    TEXT_MUTED = "#8A8886"
    TEXT_DISABLED = "#A0A0A0"
    TEXT_ON_PRIMARY = "#FFFFFF"
    TEXT_LINK = "#0078D4"

    # -------------------------------------------------------- chart palettes
    # Те же цвета, что в matplotlib MainPanel — плавный визуальный переход.
    CHART_PERIOD_LEFT = "#FF7043"
    CHART_PERIOD_RIGHT = "#42A5F5"
    CHART_LEADERS = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]
