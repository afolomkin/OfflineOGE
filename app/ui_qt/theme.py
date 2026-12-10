"""Цветовые токены интерфейса: светлая, тёмная, розовая и зимняя палитры.

Тема применяется до создания первого окна (:func:`apply`) и может
переключаться на лету. Почти все окна подставляют цвета в свои
``setStyleSheet`` в момент создания, поэтому перекрасить уже нарисованные
виджеты нельзя — смена темы пересобирает главное окно
(:func:`app.ui_qt.theme_switch.switch_theme`). Это доли секунды и не требует
перезапуска программы.

Класс ``Theme`` хранит текущие значения как обычные атрибуты: код вида
``f"color: {Theme.TEXT_PRIMARY};"`` работает без изменений, но получает
цвета активной темы.
"""

from PySide6.QtGui import QPalette, QColor


class Theme:
    FONT_FAMILY = "Segoe UI"
    FONT_FAMILY_MONO = "Consolas"
    FONT_SIZE_SMALL = 10
    FONT_SIZE_NORMAL = 12
    FONT_SIZE_LARGE = 14
    FONT_SIZE_XLARGE = 18
    FONT_SIZE_XXLARGE = 24

    # --- Токены светлой темы (значения по умолчанию) ----------------------
    PRIMARY = "#2563EB"
    PRIMARY_HOVER = "#1D4ED8"
    PRIMARY_LIGHT = "#DBEAFE"
    SUCCESS = "#16A34A"
    DANGER = "#E11D48"
    WARNING = "#F97316"
    INFO = "#0EA5E9"

    SIDEBAR = "#1F1F1F"
    SIDEBAR_HOVER = "#2D2D2D"
    SIDEBAR_PRESSED = "#2563EB"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#CBD5E1"
    SIDEBAR_INDICATOR = "#60CDFF"
    SIDEBAR_DIVIDER = "#2E2E2E"

    BG_BASE = "#EEF2FF"
    BG_PANEL = "#FFFFFF"
    BG_PANEL_SOFT = "#F5F8FF"
    BG_CARD = "#F8FAFC"

    TEXT_PRIMARY = "#0F172A"
    TEXT_SECONDARY = "#334155"
    TEXT_TERTIARY = "#64748B"
    TEXT_MUTED = "#94A3B8"
    TEXT_ON_PRIMARY = "#FFFFFF"

    BORDER = "#E2E8F0"
    DIVIDER = "#E5E7EB"

    CHART_PERIOD_LEFT = "#E65100"
    CHART_PERIOD_RIGHT = "#1565C0"
    CHART_LINE_CLASS_AVG = "#1E40AF"
    CHART_LINE_CLASS_TESTS = "#15803D"
    CHART_LINE_DYN_TESTS = "#059669"
    CHART_LINE_DYN_THEORY = "#2563EB"
    CHART_LEADERS = ["#4FC3F7", "#81C784", "#F06292", "#BA68C8", "#FFD54F"]
    CHART_AVG_COLORS = ["#4FC3F7", "#81C784", "#F06292", "#FFD54F", "#BA68C8"]
    CHART_SKILLS = ["#1E40AF", "#0EA5E9", "#0891B2", "#4F46E5", "#7C3AED", "#9333EA", "#2563EB", "#06B6D4"]
    #: Общая палитра графиков статистики (кольца, столбцы, линии).
    CHART_PALETTE = (
        "#2563EB",
        "#0EA5E9",
        "#10B981",
        "#F59E0B",
        "#8B5CF6",
        "#F97316",
        "#E11D48",
        "#64748B",
        "#14B8A6",
        "#6366F1",
    )
    CARD_BORDER = "rgba(0,0,0,0.06)"
    CARD_SHADOW_COLOR = "#1A00000F"
    CARD_SHADOW_BLUR = 16

    # --- Токены раскладки -------------------------------------------------
    SPACE_XS = 4
    SPACE_SM = 8
    SPACE_MD = 12
    SPACE_LG = 16
    SPACE_XL = 24

    RADIUS_SM = 8
    RADIUS_MD = 10
    RADIUS_LG = 12

    FONT_SIZE_CAPTION = 11
    FONT_SIZE_BODY = 13
    FONT_SIZE_TITLE = 20
    FONT_SIZE_DISPLAY = 26

    CONTROL_HEIGHT_SM = 30
    CONTROL_HEIGHT = 34
    CONTROL_HEIGHT_LG = 38

    HOVER = "#F1F5F9"
    PRESSED = "#E2E8F0"
    FOCUS = "#93C5FD"

    SUCCESS_LIGHT = "#DCFCE7"
    SUCCESS_DARK = "#059669"
    WARNING_LIGHT = "#FFEDD5"
    DANGER_LIGHT = "#FFE4E6"
    DANGER_DARK = "#BE123C"
    INFO_LIGHT = "#E0F2FE"

    # --- Светлая навигация ------------------------------------------------
    # Панель чуть темнее белого: отделяется от карточек, но остаётся светлой.
    SIDEBAR_LIGHT = "#E5EBF4"
    SIDEBAR_LIGHT_HOVER = "#D9E0EB"
    SIDEBAR_LIGHT_ACTIVE = "#C9DDFA"
    SIDEBAR_LIGHT_TEXT = "#1F2937"
    SIDEBAR_LIGHT_TEXT_ACTIVE = "#1E40AF"
    SIDEBAR_LIGHT_MUTED = "#4A5567"
    SIDEBAR_LIGHT_BORDER = "#CBD5E3"

    # Подсказки: тёмная плашка и светлый текст в обеих темах читаются лучше
    # всего, поэтому цвета вынесены отдельно от TEXT_PRIMARY.
    TOOLTIP_BG = "#0F172A"
    TOOLTIP_TEXT = "#FFFFFF"
    TOAST_BG = "#0F172A"
    TOAST_TEXT = "#FFFFFF"
    TOAST_ERROR_BG = "#BE123C"

    #: Действующая тема: ``"light"``, ``"dark"``, ``"pink"`` или ``"winter"``.
    mode = "light"

    #: Отличия тёмной темы. Остальные токены (шрифты, отступы, радиусы)
    #: в темах одинаковы.
    DARK = {
        "PRIMARY": "#3B82F6",
        "PRIMARY_HOVER": "#60A5FA",
        "PRIMARY_LIGHT": "#1E3A8A",
        "SUCCESS": "#22C55E",
        "DANGER": "#F43F5E",
        "WARNING": "#FB923C",
        "INFO": "#38BDF8",
        "SIDEBAR": "#0B1220",
        "SIDEBAR_HOVER": "#1B2739",
        "SIDEBAR_PRESSED": "#2563EB",
        "SIDEBAR_TEXT": "#F8FAFC",
        "SIDEBAR_TEXT_MUTED": "#CBD5E1",
        "SIDEBAR_INDICATOR": "#60CDFF",
        "SIDEBAR_DIVIDER": "#1F2937",
        "BG_BASE": "#0B1220",
        "BG_PANEL": "#151E2E",
        "BG_PANEL_SOFT": "#1A2436",
        "BG_CARD": "#0F1928",
        "TEXT_PRIMARY": "#E2E8F0",
        "TEXT_SECONDARY": "#C7D2E0",
        "TEXT_TERTIARY": "#94A3B8",
        "TEXT_MUTED": "#7A8AA0",
        "TEXT_ON_PRIMARY": "#FFFFFF",
        "BORDER": "#2A3547",
        "DIVIDER": "#243044",
        "CHART_PERIOD_LEFT": "#FB8C00",
        "CHART_PERIOD_RIGHT": "#64B5F6",
        "CHART_LINE_CLASS_AVG": "#93C5FD",
        "CHART_LINE_CLASS_TESTS": "#4ADE80",
        "CHART_LINE_DYN_TESTS": "#34D399",
        "CHART_LINE_DYN_THEORY": "#60A5FA",
        "CHART_SKILLS": ["#93C5FD", "#38BDF8", "#22D3EE", "#A5B4FC", "#C4B5FD", "#D8B4FE", "#60A5FA", "#2DD4BF"],
        # На тёмном фоне светлые пастельные линии читаются, но бледно: берём
        # насыщенные оттенки той же последовательности.
        "CHART_LEADERS": ["#60A5FA", "#34D399", "#F472B6", "#C084FC", "#FBBF24"],
        "CHART_AVG_COLORS": ["#38BDF8", "#4ADE80", "#F472B6", "#FBBF24", "#A78BFA"],
        "CHART_PALETTE": (
            "#60A5FA",
            "#38BDF8",
            "#34D399",
            "#FBBF24",
            "#C084FC",
            "#FB923C",
            "#FB7185",
            "#94A3B8",
            "#2DD4BF",
            "#A5B4FC",
        ),
        "CARD_BORDER": "rgba(255,255,255,0.08)",
        "CARD_SHADOW_COLOR": "#80000000",
        "HOVER": "#1E2A3D",
        "PRESSED": "#26344A",
        "FOCUS": "#3B82F6",
        "SUCCESS_LIGHT": "#14351F",
        "SUCCESS_DARK": "#4ADE80",
        "WARNING_LIGHT": "#3B2A12",
        "DANGER_LIGHT": "#3B1520",
        "DANGER_DARK": "#FB7185",
        "INFO_LIGHT": "#0F2E40",
        "SIDEBAR_LIGHT": "#121B2B",
        "SIDEBAR_LIGHT_HOVER": "#1B2739",
        "SIDEBAR_LIGHT_ACTIVE": "#1E3A8A",
        "SIDEBAR_LIGHT_TEXT": "#E2E8F0",
        "SIDEBAR_LIGHT_TEXT_ACTIVE": "#BFDBFE",
        "SIDEBAR_LIGHT_MUTED": "#93A4BA",
        "SIDEBAR_LIGHT_BORDER": "#243044",
        "TOOLTIP_BG": "#020617",
        "TOOLTIP_TEXT": "#E2E8F0",
        "TOAST_BG": "#020617",
        "TOAST_TEXT": "#E2E8F0",
        "TOAST_ERROR_BG": "#9F1239",
    }

    #: Отличия розовой темы. Это светлая тема с розовыми акцентами и
    #: сливовым сайдбаром. Включается только из админ-панели.
    PINK = {
        "PRIMARY": "#DB2777",
        "PRIMARY_HOVER": "#BE185D",
        "PRIMARY_LIGHT": "#FCE7F3",
        "SUCCESS": "#16A34A",
        "DANGER": "#E11D48",
        "WARNING": "#EA580C",
        "INFO": "#C026D3",
        "SIDEBAR": "#4A0E2E",
        "SIDEBAR_HOVER": "#61153C",
        "SIDEBAR_PRESSED": "#9D174D",
        "SIDEBAR_TEXT": "#FFFFFF",
        "SIDEBAR_TEXT_MUTED": "#FBCFE8",
        "SIDEBAR_INDICATOR": "#F9A8D4",
        "SIDEBAR_DIVIDER": "#5F1B3D",
        "BG_BASE": "#FDF2F8",
        "BG_PANEL": "#FFFFFF",
        "BG_PANEL_SOFT": "#FCE7F3",
        "BG_CARD": "#FCE7F3",
        "TEXT_PRIMARY": "#3B0A2A",
        "TEXT_SECONDARY": "#6B2148",
        "TEXT_TERTIARY": "#8A4B66",
        "TEXT_MUTED": "#A87A91",
        "TEXT_ON_PRIMARY": "#FFFFFF",
        "BORDER": "#F3D0E0",
        "DIVIDER": "#F5D9E7",
        "CHART_PERIOD_LEFT": "#E11D48",
        "CHART_PERIOD_RIGHT": "#7C3AED",
        "CHART_LINE_CLASS_AVG": "#BE185D",
        "CHART_LINE_CLASS_TESTS": "#15803D",
        "CHART_LINE_DYN_TESTS": "#059669",
        "CHART_LINE_DYN_THEORY": "#DB2777",
        "CHART_SKILLS": ["#9D174D", "#DB2777", "#EC4899", "#F472B6", "#C026D3", "#A21CAF", "#BE185D", "#E11D48"],
        "CHART_LEADERS": ["#F472B6", "#A78BFA", "#FB7185", "#FBBF24", "#C084FC"],
        "CHART_AVG_COLORS": ["#F472B6", "#C084FC", "#FB923C", "#DB2777", "#A78BFA"],
        "CHART_PALETTE": (
            "#DB2777",
            "#EC4899",
            "#C026D3",
            "#A855F7",
            "#F472B6",
            "#FB7185",
            "#F59E0B",
            "#10B981",
            "#64748B",
            "#8B5CF6",
        ),
        "CARD_BORDER": "rgba(157,23,77,0.10)",
        "CARD_SHADOW_COLOR": "#1A9D174D",
        "HOVER": "#FCE7F3",
        "PRESSED": "#FBCFE8",
        "FOCUS": "#F9A8D4",
        "SUCCESS_LIGHT": "#DCFCE7",
        "SUCCESS_DARK": "#059669",
        "WARNING_LIGHT": "#FFEDD5",
        "DANGER_LIGHT": "#FFE4E6",
        "DANGER_DARK": "#BE123C",
        "INFO_LIGHT": "#FAE8FF",
        "SIDEBAR_LIGHT": "#FCE7F3",
        "SIDEBAR_LIGHT_HOVER": "#FBCFE8",
        "SIDEBAR_LIGHT_ACTIVE": "#F9A8D4",
        "SIDEBAR_LIGHT_TEXT": "#3B0A2A",
        "SIDEBAR_LIGHT_TEXT_ACTIVE": "#9D174D",
        "SIDEBAR_LIGHT_MUTED": "#8A5A73",
        "SIDEBAR_LIGHT_BORDER": "#F3D0E0",
        "TOOLTIP_BG": "#3B0A2A",
        "TOOLTIP_TEXT": "#FFFFFF",
        "TOAST_BG": "#3B0A2A",
        "TOAST_TEXT": "#FFFFFF",
        "TOAST_ERROR_BG": "#9F1239",
    }

    #: Отличия зимней темы. Вечерняя: глубокий ночной синий фон, снежные
    #: панели и ледяные акценты. Тёмная по контрасту, поэтому
    #: :meth:`is_dark` считает её тёмной — значки, снег и графики берут
    #: светлые варианты. Доступна и пользователю, и администратору.
    WINTER = {
        "PRIMARY": "#2679B3",
        "PRIMARY_HOVER": "#2E8BC9",
        "PRIMARY_LIGHT": "#153A57",
        "SUCCESS": "#34D399",
        "DANGER": "#FB7185",
        "WARNING": "#FBBF24",
        "INFO": "#7DD3FC",
        "SIDEBAR": "#050D18",
        "SIDEBAR_HOVER": "#0E1D30",
        "SIDEBAR_PRESSED": "#1E6E9E",
        "SIDEBAR_TEXT": "#EAF4FC",
        "SIDEBAR_TEXT_MUTED": "#9FBCD3",
        "SIDEBAR_INDICATOR": "#7DD3FC",
        "SIDEBAR_DIVIDER": "#132A40",
        "BG_BASE": "#081422",
        "BG_PANEL": "#0F1F33",
        "BG_PANEL_SOFT": "#142941",
        "BG_CARD": "#0C1B2D",
        "TEXT_PRIMARY": "#ECF5FC",
        "TEXT_SECONDARY": "#C6DBEC",
        "TEXT_TERTIARY": "#A3BED3",
        "TEXT_MUTED": "#8AA6BC",
        "TEXT_ON_PRIMARY": "#FFFFFF",
        "BORDER": "#1F3650",
        "DIVIDER": "#1B3048",
        "CHART_PERIOD_LEFT": "#FBBF24",
        "CHART_PERIOD_RIGHT": "#7DD3FC",
        "CHART_LINE_CLASS_AVG": "#93C5FD",
        "CHART_LINE_CLASS_TESTS": "#34D399",
        "CHART_LINE_DYN_TESTS": "#2DD4BF",
        "CHART_LINE_DYN_THEORY": "#60A5FA",
        "CHART_SKILLS": ["#7DD3FC", "#38BDF8", "#22D3EE", "#A5B4FC", "#C4B5FD", "#F9A8D4", "#60A5FA", "#2DD4BF"],
        "CHART_LEADERS": ["#7DD3FC", "#34D399", "#F9A8D4", "#C084FC", "#FBBF24"],
        "CHART_AVG_COLORS": ["#38BDF8", "#4ADE80", "#F9A8D4", "#FBBF24", "#A78BFA"],
        "CHART_PALETTE": (
            "#7DD3FC",
            "#38BDF8",
            "#34D399",
            "#FBBF24",
            "#C084FC",
            "#FB923C",
            "#FB7185",
            "#93A9BE",
            "#2DD4BF",
            "#A5B4FC",
        ),
        "CARD_BORDER": "rgba(125,211,252,0.12)",
        "CARD_SHADOW_COLOR": "#99020A14",
        "HOVER": "#16293D",
        "PRESSED": "#1D344C",
        "FOCUS": "#38BDF8",
        "SUCCESS_LIGHT": "#0F3327",
        "SUCCESS_DARK": "#4ADE80",
        "WARNING_LIGHT": "#3A2A10",
        "DANGER_LIGHT": "#3B1520",
        "DANGER_DARK": "#FB7185",
        "INFO_LIGHT": "#0E3145",
        "SIDEBAR_LIGHT": "#0B1828",
        "SIDEBAR_LIGHT_HOVER": "#152A42",
        "SIDEBAR_LIGHT_ACTIVE": "#1B4B6E",
        "SIDEBAR_LIGHT_TEXT": "#DCEBF9",
        "SIDEBAR_LIGHT_TEXT_ACTIVE": "#A5E0FF",
        "SIDEBAR_LIGHT_MUTED": "#89A6BD",
        "SIDEBAR_LIGHT_BORDER": "#1F3650",
        "TOOLTIP_BG": "#04101C",
        "TOOLTIP_TEXT": "#E4F1FB",
        "TOAST_BG": "#04101C",
        "TOAST_TEXT": "#E4F1FB",
        "TOAST_ERROR_BG": "#9F1239",
    }

    @classmethod
    def normalize_mode(cls, mode: str | None) -> str:
        """Приводит значение из настроек к ``light``/``dark``/``pink``/``winter``."""
        value = str(mode or "").strip().lower()
        if value in {"dark", "тёмная", "темная", "night"}:
            return "dark"
        if value in {"pink", "розовая", "розовый", "rose"}:
            return "pink"
        if value in {"winter", "зимняя", "зимняя тема", "frozen", "frost"}:
            return "winter"
        return "light"

    @classmethod
    def apply(cls, mode: str | None = None) -> str:
        """Переключает палитру. Вызывать до создания окон."""
        name = cls.normalize_mode(mode)
        palette = (
            cls.DARK
            if name == "dark"
            else cls.PINK
            if name == "pink"
            else cls.WINTER
            if name == "winter"
            else cls._LIGHT
        )
        for key in cls.DARK:
            setattr(cls, key, palette[key])
        cls.mode = name
        return name

    @classmethod
    def is_dark(cls) -> bool:
        """Тёмная по контрасту тема: тёмная и вечерняя зимняя."""
        return cls.mode in {"dark", "winter"}

    @classmethod
    def palette(cls) -> QPalette:
        """Палитра приложения под активную тему.

        Нужна явно: в тёмной теме Windows Qt отдаёт тёмную системную
        палитру, и виджеты без правил QSS (например, QMessageBox) рисуются
        чёрными с тёмным текстом. При светлой теме — наоборот, системная
        тёмная палитра красит их нечитаемо.
        """
        p = QPalette()
        p.setColor(QPalette.Window, QColor(cls.BG_BASE))
        p.setColor(QPalette.WindowText, QColor(cls.TEXT_PRIMARY))
        p.setColor(QPalette.Base, QColor(cls.BG_PANEL))
        p.setColor(QPalette.AlternateBase, QColor(cls.BG_CARD))
        p.setColor(QPalette.Text, QColor(cls.TEXT_PRIMARY))
        p.setColor(QPalette.Button, QColor(cls.BG_PANEL))
        p.setColor(QPalette.ButtonText, QColor(cls.TEXT_SECONDARY))
        p.setColor(QPalette.BrightText, QColor(cls.DANGER))
        p.setColor(QPalette.Highlight, QColor(cls.PRIMARY))
        p.setColor(QPalette.HighlightedText, QColor(cls.TEXT_ON_PRIMARY))
        p.setColor(QPalette.ToolTipBase, QColor(cls.TOOLTIP_BG))
        p.setColor(QPalette.ToolTipText, QColor(cls.TOOLTIP_TEXT))
        p.setColor(QPalette.PlaceholderText, QColor(cls.TEXT_MUTED))
        p.setColor(QPalette.Link, QColor(cls.PRIMARY))
        p.setColor(QPalette.LinkVisited, QColor(cls.PRIMARY_HOVER))
        # Светотени рамок и «3D»-элементов. Стиль Windows берёт их из
        # системной палитры, и в тёмном режиме они остаются тёмными даже
        # поверх светлой темы.
        p.setColor(QPalette.Light, QColor(cls.BG_PANEL))
        p.setColor(QPalette.Midlight, QColor(cls.BG_PANEL_SOFT))
        p.setColor(QPalette.Mid, QColor(cls.BORDER))
        p.setColor(QPalette.Dark, QColor(cls.BORDER))
        p.setColor(QPalette.Shadow, QColor(cls.DIVIDER))
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(QPalette.Disabled, role, QColor(cls.TEXT_MUTED))
        return p

    @classmethod
    def qss(cls):
        from app.ui_qt.design.qss import build_app_qss

        return build_app_qss()


#: Снимок светлых значений: нужен, чтобы вернуться из тёмной темы, не
#: дублируя палитру двумя одинаковыми словарями.
Theme._LIGHT = {key: getattr(Theme, key) for key in Theme.DARK}
