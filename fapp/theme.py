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

    # Sidebar (тёмный навигационный рельс, Microsoft Fluent / Win11).
    # Плоский тёмно-серый ``#1F1F1F`` без синего/фиолетового оттенка —
    # ``Mica``-like поверхность Win11. ``SIDEBAR_HOVER`` — чуть светлее
    # для мягкого overlay-эффекта при наведении. ``SIDEBAR_PRESSED`` —
    # основной синий (PRIMARY) для активного нажатия. ``SIDEBAR_INDICATOR``
    # — чистый голубой Fluent-акцент полоски-индикатора слева, без сиреневого.
    SIDEBAR = "#1F1F1F"
    SIDEBAR_HOVER = "#2D2D2D"
    SIDEBAR_PRESSED = "#2563EB"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#CBD5E1"
    SIDEBAR_INDICATOR = "#60CDFF"
    # ``SIDEBAR_DIVIDER`` — горизонтальный разделитель внутри тёмного
    # сайдбара (между секциями меню и под шапкой). Светлее чем фон,
    # темнее чем hover — единственный «дозволенный» граничный оттенок
    # на тёмной поверхности.
    SIDEBAR_DIVIDER = "#2E2E2E"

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
    # Fluent / Win11 палитра (Вариант B). Градиентов больше нет —
    # везде flat-цвета: фон сайдбара = ``SIDEBAR`` (#1F1F1F), фон
    # рабочей области = ``BG_BASE``. ``ADMIN_ACCENT`` — светлый Fluent
    # cyan для индикатора/иконок на ховере; ``ADMIN_ACCENT_ALT`` —
    # чистый ``PRIMARY``-синий вместо прежнего сиреневого ``#A78BFA``.
    ADMIN_ACCENT = "#60CDFF"
    ADMIN_ACCENT_ALT = "#2563EB"
    ADMIN_SURFACE_TINT = "#F3F8FF"

    # ---------------------------------------------- status badge colors
    BADGE_MASTERED_BG = "#D1FAE5"
    BADGE_MASTERED_FG = "#065F46"
    BADGE_PROGRESS_BG = "#FEF3C7"
    BADGE_PROGRESS_FG = "#92400E"
    BADGE_NOT_STARTED_BG = "#FEE2E2"
    BADGE_NOT_STARTED_FG = "#991B1B"

    # ------------------------------------------------- highlight cells
    HIGHLIGHT_ERROR_BG = "#FFEBEE"
    HIGHLIGHT_ERROR_CELL = "#E6B0AA"
    HIGHLIGHT_ALT_ROW = "#F2F6FC"
    HIGHLIGHT_FEW_BG = "#FFCCCB"

    # -------------------------------------------------- misc surfaces
    SHADOW_COLOR = "#0F172A"
    DARK_DIVIDER = "#3A3A3A"
    DARK_HOVER = "#3A3A3A"
    SNACKBAR_DEFAULT = "#2563EB"
    AMBER = "#F59E0B"

    # -------------------------------------------------------- chart palettes
    CHART_PERIOD_LEFT = "#FF7043"
    CHART_PERIOD_RIGHT = "#42A5F5"
    CHART_LEADERS = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]


