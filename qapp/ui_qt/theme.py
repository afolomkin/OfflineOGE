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

    @classmethod
    def qss(cls):
        return f"""
            QWidget {{ color: {cls.TEXT_PRIMARY}; font-family: {cls.FONT_FAMILY}; }}
            QMainWindow {{ background-color: {cls.BG_BASE}; }}
            QFrame#sidebar {{ background-color: {cls.SIDEBAR}; border: none; }}
            QFrame#sidebar * {{ color: {cls.SIDEBAR_TEXT}; }}
            QFrame {{ border: none; }}
        """
