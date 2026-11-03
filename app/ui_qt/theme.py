from PySide6.QtGui import QPalette, QColor


class Theme:
    FONT_FAMILY = "Segoe UI"
    FONT_SIZE_SMALL = 10
    FONT_SIZE_NORMAL = 12
    FONT_SIZE_LARGE = 14
    FONT_SIZE_XLARGE = 18
    FONT_SIZE_XXLARGE = 24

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

    @classmethod
    def palette(cls) -> QPalette:
        """Светлая палитра приложения.

        Нужна явно: в тёмной теме Windows Qt отдаёт тёмную системную
        палитру, и виджеты без правил QSS (например, QMessageBox) рисуются
        чёрными с тёмным текстом.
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
        p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
        p.setColor(QPalette.ToolTipBase, QColor(cls.TEXT_PRIMARY))
        p.setColor(QPalette.ToolTipText, QColor("#FFFFFF"))
        p.setColor(QPalette.PlaceholderText, QColor(cls.TEXT_MUTED))
        p.setColor(QPalette.Link, QColor(cls.PRIMARY))
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(QPalette.Disabled, role, QColor(cls.TEXT_MUTED))
        return p

    @classmethod
    def qss(cls):
        from app.ui_qt.design.qss import build_app_qss

        return build_app_qss()
