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

    CHART_PERIOD_LEFT = "#FF7043"
    CHART_PERIOD_RIGHT = "#42A5F5"
    CHART_LINE_CLASS_AVG = "#2563EB"
    CHART_LINE_CLASS_TESTS = "#16A34A"
    CHART_LINE_DYN_TESTS = "#10B981"
    CHART_LINE_DYN_THEORY = "#3B82F6"
    CHART_LEADERS = ["#ADD8E6", "#90EE90", "#FFB6C1", "#9370DB", "#FFDAB9"]
    CHART_AVG_COLORS = ["#a8c5e6", "#a3dcc1", "#ffb3b3", "#ffe89d", "#c9c4f0"]
    CHART_SKILLS = ["#2563EB", "#0EA5E9", "#06B6D4", "#6366F1", "#8B5CF6", "#A855F7", "#3B82F6", "#0891B2"]

    @classmethod
    def qss(cls):
        return f"""
            QWidget {{ color: {cls.TEXT_PRIMARY}; font-family: {cls.FONT_FAMILY}; }}
            QMainWindow {{ background-color: {cls.BG_BASE}; }}
            QFrame#sidebar {{ background-color: {cls.SIDEBAR}; border: none; }}
            QFrame#sidebar * {{ color: {cls.SIDEBAR_TEXT}; }}
            QFrame {{ border: none; }}
        """
