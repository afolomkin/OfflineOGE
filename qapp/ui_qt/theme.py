from PySide6.QtGui import QPalette, QColor


class Theme:
    FONT_FAMILY = "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    FONT_SIZE_SMALL = 10
    FONT_SIZE_NORMAL = 12
    FONT_SIZE_LARGE = 14
    FONT_SIZE_XLARGE = 18
    FONT_SIZE_XXLARGE = 24

    PRIMARY = "#2563EB"          # Royal Blue 600
    PRIMARY_HOVER = "#1D4ED8"    # Royal Blue 700
    PRIMARY_LIGHT = "#DBEAFE"    # Royal Blue 100
    SUCCESS = "#10B981"          # Emerald 500
    DANGER = "#EF4444"           # Red 500
    WARNING = "#F59E0B"          # Amber 500
    INFO = "#3B82F6"             # Blue 500

    SIDEBAR = "#1F1F1F"
    SIDEBAR_HOVER = "#2D2D2D"
    SIDEBAR_PRESSED = "#2563EB"
    SIDEBAR_TEXT = "#FFFFFF"
    SIDEBAR_TEXT_MUTED = "#CBD5E1"
    SIDEBAR_INDICATOR = "#60CDFF"
    SIDEBAR_DIVIDER = "#2E2E2E"

    BG_BASE = "#F8FAFC"          # Premium Slate 50 base
    BG_PANEL = "#FFFFFF"         # White card background
    BG_CARD = "#FFFFFF"

    TEXT_PRIMARY = "#0F172A"     # Slate 900
    TEXT_SECONDARY = "#334155"   # Slate 700
    TEXT_TERTIARY = "#64748B"    # Slate 500
    TEXT_MUTED = "#94A3B8"       # Slate 400
    TEXT_ON_PRIMARY = "#FFFFFF"

    BORDER = "#E2E8F0"           # Slate 200
    DIVIDER = "#E2E8F0"

    CHART_PERIOD_LEFT = "#EF4444"
    CHART_PERIOD_RIGHT = "#3B82F6"
    CHART_LINE_CLASS_AVG = "#2563EB"
    CHART_LINE_CLASS_TESTS = "#10B981"
    CHART_LINE_DYN_TESTS = "#10B981"
    CHART_LINE_DYN_THEORY = "#0284C7"
    CHART_LEADERS = ["#3B82F6", "#10B981", "#38BDF8", "#0EA5E9", "#F59E0B"]
    CHART_AVG_COLORS = ["#3B82F6", "#10B981", "#38BDF8", "#F59E0B", "#0EA5E9"]
    CHART_SKILLS = ["#2563EB", "#3B82F6", "#06B6D4", "#10B981", "#0284C7", "#0EA5E9", "#F59E0B", "#EF4444"]
    CARD_BORDER = "rgba(0,0,0,0.06)"
    CARD_SHADOW_COLOR = "#0000000D"
    CARD_SHADOW_BLUR = 16

    @classmethod
    def qss(cls):
        return f"""
            QWidget {{
                color: {cls.TEXT_PRIMARY};
                font-family: {cls.FONT_FAMILY};
            }}
            QMainWindow {{
                background-color: {cls.BG_BASE};
            }}
            QFrame#sidebar {{
                background-color: {cls.SIDEBAR};
                border: none;
            }}
            QFrame#sidebar * {{
                color: {cls.SIDEBAR_TEXT};
            }}
            QFrame {{
                border: none;
            }}
            
            /* Global inputs and selectors */
            QLineEdit {{
                background-color: white;
                border: 1px solid {cls.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                color: {cls.TEXT_PRIMARY};
                selection-background-color: {cls.PRIMARY_LIGHT};
                selection-color: {cls.PRIMARY};
            }}
            QLineEdit:focus {{
                border: 1px solid {cls.PRIMARY};
                background-color: white;
            }}
            
            /* Modern QComboBox styling */
            QComboBox {{
                background-color: white;
                border: 1px solid {cls.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                color: {cls.TEXT_PRIMARY};
                min-height: 24px;
            }}
            QComboBox:focus {{
                border: 1px solid {cls.PRIMARY};
            }}
            QComboBox::drop-down {{
                border: none;
                width: 24px;
            }}
            QComboBox::down-arrow {{
                image: none;
                border-width: 5px 5px 0 5px;
                border-style: solid;
                border-color: {cls.TEXT_TERTIARY} transparent transparent transparent;
                margin-right: 8px;
            }}
            QComboBox QAbstractItemView {{
                background-color: white;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                selection-background-color: {cls.PRIMARY_LIGHT};
                selection-color: {cls.PRIMARY};
                outline: none;
                padding: 4px;
            }}
            QComboBox QAbstractItemView::item {{
                padding: 8px 12px;
                border-radius: 4px;
                color: {cls.TEXT_SECONDARY};
            }}
            QComboBox QAbstractItemView::item:hover {{
                background-color: #F1F5F9;
                color: {cls.TEXT_PRIMARY};
            }}
            
            /* Global Button Styles */
            QPushButton {{
                background-color: white;
                border: 1px solid {cls.BORDER};
                border-radius: 8px;
                padding: 8px 16px;
                color: {cls.TEXT_SECONDARY};
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: #F8FAFC;
                border-color: #CBD5E1;
                color: {cls.TEXT_PRIMARY};
            }}
            QPushButton:pressed {{
                background-color: #F1F5F9;
            }}
            QPushButton:disabled {{
                background-color: #F1F5F9;
                color: {cls.TEXT_MUTED};
                border-color: {cls.BORDER};
            }}
            
            /* Premium Splitters */
            QSplitter::handle {{
                background-color: {cls.BORDER};
            }}
            QSplitter::handle:horizontal {{
                width: 4px;
            }}
            QSplitter::handle:vertical {{
                height: 4px;
            }}
            QSplitter::handle:hover {{
                background-color: {cls.PRIMARY};
            }}
            
            /* Global ScrollBar styling (Clean & Premium) */
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 0px;
                border-radius: 4px;
            }}
            QScrollBar::handle:vertical {{
                background-color: #CBD5E1;
                min-height: 20px;
                border-radius: 4px;
            }}
            QScrollBar::handle:vertical:hover {{
                background-color: #94A3B8;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                background: none;
                height: 0px;
            }}
            QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical {{
                background: none;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: none;
            }}

            QScrollBar:horizontal {{
                background: transparent;
                height: 8px;
                margin: 0px;
                border-radius: 4px;
            }}
            QScrollBar::handle:horizontal {{
                background-color: #CBD5E1;
                min-width: 20px;
                border-radius: 4px;
            }}
            QScrollBar::handle:horizontal:hover {{
                background-color: #94A3B8;
            }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
                background: none;
                width: 0px;
            }}
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
                background: none;
            }}
            
            /* Premium Chart Cards */
            QFrame#chart-card {{
                background-color: {cls.BG_PANEL};
                border: 1px solid {cls.BORDER};
                border-radius: 16px;
            }}
        """
