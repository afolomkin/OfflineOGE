"""Единый QSS приложения. Точечные селекторы вместо глобальных запретов."""

from __future__ import annotations

from app.ui_qt.design.icons import icon_asset
from app.ui_qt.theme import Theme


def build_app_qss() -> str:
    arrow = icon_asset("fa5s.chevron-down", Theme.TEXT_SECONDARY)
    arrow_qss = f"image: url({arrow}); width: 14px; height: 14px;" if arrow else ""
    arrow_up = icon_asset("fa5s.chevron-up", Theme.TEXT_SECONDARY)
    arrow_up_qss = (
        f"image: url({arrow_up}); width: 10px; height: 10px;" if arrow_up else ""
    )
    check = icon_asset("fa5s.check", "#FFFFFF", 14)
    check_qss = f"image: url({check});" if check else ""

    return f"""
    QWidget {{
        color: {Theme.TEXT_PRIMARY};
        font-family: "{Theme.FONT_FAMILY}";
    }}
    QMainWindow, QDialog {{ background-color: {Theme.BG_BASE}; }}

    /* QMessageBox: в тёмной теме Windows диалог иначе рисуется чёрным
       с почти невидимым тёмным текстом. */
    QMessageBox {{ background-color: {Theme.BG_PANEL}; }}
    QMessageBox QLabel {{
        color: {Theme.TEXT_PRIMARY};
        background: transparent;
    }}
    QMessageBox QPushButton {{ min-width: 84px; }}

    QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 4px 10px;
        min-height: 26px;
        font-size: {Theme.FONT_SIZE_BODY}px;
        color: {Theme.TEXT_PRIMARY};
        selection-background-color: {Theme.PRIMARY_LIGHT};
        selection-color: {Theme.TEXT_PRIMARY};
    }}
    QLineEdit:hover, QComboBox:hover, QDateEdit:hover,
    QSpinBox:hover, QDoubleSpinBox:hover {{
        border-color: {Theme.TEXT_MUTED};
    }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus,
    QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {Theme.PRIMARY};
    }}
    QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled,
    QSpinBox:disabled, QDoubleSpinBox:disabled {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_MUTED};
    }}
    QComboBox::drop-down, QDateEdit::drop-down {{
        border: none;
        width: 26px;
    }}
    QComboBox::down-arrow, QDateEdit::down-arrow {{ {arrow_qss} }}
    QSpinBox, QDoubleSpinBox {{ padding-right: 24px; min-width: 56px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border; subcontrol-position: top right;
        width: 20px; background: {Theme.BG_CARD};
        border-left: 1px solid {Theme.BORDER};
        border-top-right-radius: {Theme.RADIUS_SM}px;
    }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border; subcontrol-position: bottom right;
        width: 20px; background: {Theme.BG_CARD};
        border-left: 1px solid {Theme.BORDER};
        border-bottom-right-radius: {Theme.RADIUS_SM}px;
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background: {Theme.HOVER};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ {arrow_up_qss} }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ {arrow_qss} }}
    /* Попап списка — отдельное окно, и фон ему нужен и у самого попапа,
       и у каждой строки. Если фон задать только попапу, а контейнер
       страницы красит фон прозрачным, попап рисуется чёрным с тёмным
       текстом (страницы со скроллом: ``background: transparent``). */
    QComboBox QAbstractItemView {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 4px;
        outline: none;
        selection-background-color: {Theme.PRIMARY_LIGHT};
        selection-color: {Theme.TEXT_PRIMARY};
    }}
    QComboBox QAbstractItemView::item {{
        background-color: {Theme.BG_PANEL};
        min-height: 28px;
        padding: 2px 8px;
        color: {Theme.TEXT_PRIMARY};
    }}
    QComboBox QAbstractItemView::item:hover,
    QComboBox QAbstractItemView::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}

    QPushButton {{
        background-color: {Theme.BG_PANEL};
        color: {Theme.TEXT_SECONDARY};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 6px 12px;
        font-size: {Theme.FONT_SIZE_BODY}px;
    }}
    QPushButton:hover {{
        background-color: {Theme.HOVER};
        border-color: {Theme.TEXT_MUTED};
    }}
    QPushButton:focus {{ border-color: {Theme.PRIMARY}; }}
    QPushButton:pressed {{ background-color: {Theme.PRESSED}; }}
    QPushButton:disabled {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_MUTED};
    }}

    QTableWidget, QTableView {{
        background-color: {Theme.BG_PANEL};
        alternate-background-color: {Theme.BG_CARD};
        border: none;
        gridline-color: {Theme.DIVIDER};
        color: {Theme.TEXT_PRIMARY};
        font-size: 12px;
        selection-background-color: {Theme.PRIMARY_LIGHT};
        selection-color: {Theme.TEXT_PRIMARY};
    }}
    QTableWidget::item, QTableView::item {{ padding: 4px 8px; }}
    QHeaderView::section {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {Theme.BORDER};
        padding: 6px 8px;
        font-size: 12px;
        font-weight: bold;
    }}
    QHeaderView::section:horizontal {{ border-right: 1px solid {Theme.DIVIDER}; }}
    /* Пустое место справа от последней колонки иначе красится тёмным
       фоном стиля по умолчанию. */
    QHeaderView {{ background-color: {Theme.BG_CARD}; }}
    QTableCornerButton::section {{
        background-color: {Theme.BG_CARD};
        border: none;
        border-bottom: 1px solid {Theme.BORDER};
    }}

    QTabWidget::pane {{
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        background-color: {Theme.BG_PANEL};
        top: -1px;
    }}
    QTabBar::tab {{
        background: transparent;
        color: {Theme.TEXT_TERTIARY};
        border: none;
        border-bottom: 2px solid transparent;
        padding: 7px 14px;
        font-size: {Theme.FONT_SIZE_BODY}px;
    }}
    QTabBar::tab:hover {{ color: {Theme.TEXT_PRIMARY}; }}
    QTabBar::tab:focus {{
        color: {Theme.TEXT_PRIMARY};
        border-bottom: 2px solid {Theme.PRIMARY_LIGHT};
    }}
    QTabBar::tab:selected {{
        color: {Theme.PRIMARY};
        border-bottom: 2px solid {Theme.PRIMARY};
        font-weight: 600;
    }}

    QCheckBox, QRadioButton {{
        color: {Theme.TEXT_SECONDARY};
        font-size: 12px;
        spacing: 8px;
        background: transparent;
    }}
    QCheckBox:focus, QRadioButton:focus {{
        color: {Theme.TEXT_PRIMARY};
    }}
    /* Фокус подсвечиваем самому индикатору: запись вида
       ``QRadioButton:focus::indicator`` Qt понимает как рамку вокруг всего
       виджета — получались синие прямоугольники у всех радио и чекбоксов. */
    QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
        border: 2px solid {Theme.PRIMARY};
    }}
    QCheckBox::indicator, QRadioButton::indicator {{
        width: 18px;
        height: 18px;
        border: 1.5px solid {Theme.TEXT_TERTIARY};
        border-radius: 5px;
        background: {Theme.BG_PANEL};
    }}
    QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
        border-color: {Theme.PRIMARY};
    }}
    QCheckBox::indicator:checked {{
        background-color: {Theme.PRIMARY};
        border-color: {Theme.PRIMARY};
        {check_qss}
    }}
    QRadioButton::indicator {{ border-radius: 9px; }}
    QRadioButton::indicator:checked {{
        background-color: {Theme.PRIMARY};
        border: 1.5px solid {Theme.PRIMARY};
        border-radius: 9px;
    }}
    QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
        border-color: {Theme.BORDER};
        background: {Theme.BG_CARD};
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {Theme.TEXT_MUTED};
        border-radius: 4px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {Theme.TEXT_TERTIARY}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {Theme.TEXT_MUTED};
        border-radius: 4px;
        min-width: 30px;
    }}
    QScrollBar::handle:horizontal:hover {{ background: {Theme.TEXT_TERTIARY}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}

    /* --- Календарь (QDateEdit calendarPopup) ------------------------- */
    /* Явно задаём цвет всем вложенным виджетам, иначе системная палитра
       делает текст белым на белом фоне. */
    QCalendarWidget {{
        background-color: {Theme.BG_PANEL};
        color: {Theme.TEXT_PRIMARY};
    }}
    QCalendarWidget QWidget {{
        alternate-background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_PRIMARY};
    }}
    QCalendarWidget QAbstractItemView {{
        background-color: {Theme.BG_PANEL};
        color: {Theme.TEXT_PRIMARY};
        selection-background-color: {Theme.PRIMARY};
        selection-color: #FFFFFF;
        alternate-background-color: {Theme.BG_CARD};
        outline: 0;
        border: none;
    }}
    QCalendarWidget QAbstractItemView:enabled {{
        color: {Theme.TEXT_PRIMARY};
        background-color: {Theme.BG_PANEL};
    }}
    QCalendarWidget QAbstractItemView:disabled {{
        color: {Theme.TEXT_MUTED};
    }}
    /* Без этого padding из общего правила QTableView::item сжимает даты
       в попапе до «...» — попап узкий, а отступы по 8 px с каждой стороны. */
    QCalendarWidget QAbstractItemView::item {{
        padding: 0;
        color: {Theme.TEXT_PRIMARY};
    }}
    /* Заголовки дней недели (Пн, Вт, ...) */
    QCalendarWidget QHeaderView::section {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_SECONDARY};
        border: none;
        padding: 3px;
        font-size: 11px;
        font-weight: bold;
    }}
    /* Навбар с месяцем/годом */
    QCalendarWidget QWidget#qt_calendar_navigationbar {{
        background-color: {Theme.PRIMARY};
        border-bottom: 1px solid {Theme.PRIMARY_HOVER};
    }}
    QCalendarWidget QToolButton {{
        background: transparent;
        color: #FFFFFF;
        border: none;
        padding: 4px 10px;
        font-weight: bold;
        font-size: 13px;
    }}
    QCalendarWidget QToolButton:hover {{
        background-color: {Theme.PRIMARY_HOVER};
        border-radius: 6px;
    }}
    QCalendarWidget QToolButton::menu-indicator {{ image: none; width: 0px; }}
    QCalendarWidget QSpinBox {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: 6px;
        color: {Theme.TEXT_PRIMARY};
        selection-background-color: {Theme.PRIMARY_LIGHT};
        selection-color: {Theme.TEXT_PRIMARY};
    }}

    QToolTip {{
        background-color: {Theme.TOOLTIP_BG};
        color: {Theme.TOOLTIP_TEXT};
        border: none;
        border-radius: 6px;
        padding: 6px 8px;
        font-size: 12px;
    }}
    QMenu {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 18px;
        border-radius: 6px;
        color: {Theme.TEXT_SECONDARY};
        font-size: 12px;
    }}
    QMenu::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}
    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:hover {{ background: {Theme.PRIMARY_LIGHT}; }}

    /* --- Общие контейнеры и списки ---------------------------------- */
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QListWidget, QListView {{
        background-color: {Theme.BG_PANEL};
        alternate-background-color: {Theme.BG_CARD};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        color: {Theme.TEXT_PRIMARY};
        outline: none;
        font-size: {Theme.FONT_SIZE_BODY}px;
    }}
    QListWidget::item, QListView::item {{
        padding: 5px 8px;
        border-radius: 6px;
        color: {Theme.TEXT_PRIMARY};
    }}
    QListWidget::item:hover, QListView::item:hover {{
        background-color: {Theme.HOVER};
    }}
    QListWidget::item:selected, QListView::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}

    QTextEdit, QPlainTextEdit {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 8px;
        color: {Theme.TEXT_PRIMARY};
        selection-background-color: {Theme.PRIMARY_LIGHT};
        selection-color: {Theme.TEXT_PRIMARY};
        font-size: {Theme.FONT_SIZE_BODY}px;
    }}
    QTextEdit:focus, QPlainTextEdit:focus {{
        border-color: {Theme.PRIMARY};
    }}
    QTextEdit#codeEditor, QPlainTextEdit#codeEditor {{
        font-family: "{Theme.FONT_FAMILY_MONO}";
        font-size: {Theme.FONT_SIZE_BODY}px;
        padding: 12px;
    }}

    QGroupBox {{
        background-color: transparent;
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        margin-top: 12px;
        padding-top: 10px;
        font-weight: 600;
        color: {Theme.TEXT_SECONDARY};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 4px;
        background-color: {Theme.BG_PANEL};
    }}

    QToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: {Theme.RADIUS_SM}px;
        padding: 4px;
    }}
    QToolButton:hover {{
        background-color: {Theme.HOVER};
        border-color: {Theme.BORDER};
    }}
    QToolButton:pressed {{ background-color: {Theme.PRESSED}; }}

    QProgressBar {{
        background-color: {Theme.BG_CARD};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        color: {Theme.TEXT_SECONDARY};
        text-align: center;
        min-height: 12px;
    }}
    QProgressBar::chunk {{
        background-color: {Theme.PRIMARY};
        border-radius: 6px;
    }}

    QSlider::groove:horizontal {{
        background: {Theme.BORDER};
        height: 4px;
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: {Theme.PRIMARY};
        width: 16px;
        margin: -6px 0;
        border-radius: 8px;
    }}
    QSlider::sub-page:horizontal {{
        background: {Theme.PRIMARY};
        border-radius: 2px;
    }}

    QTableWidget::indicator, QTableView::indicator {{
        width: 16px;
        height: 16px;
        border: 1px solid {Theme.TEXT_MUTED};
        border-radius: 4px;
        background: {Theme.BG_PANEL};
    }}
    QTableWidget::indicator:hover, QTableView::indicator:hover {{
        border-color: {Theme.PRIMARY};
    }}
    QTableWidget::indicator:checked, QTableView::indicator:checked {{
        background-color: {Theme.PRIMARY};
        border-color: {Theme.PRIMARY};
        {check_qss}
    }}

    /* --- Небольшие типовые элементы интерфейса ------------------------ */
    QLabel[role="pill"] {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_TERTIARY};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 2px 8px;
        font-size: {Theme.FONT_SIZE_CAPTION}px;
        font-weight: 600;
    }}
    QLabel[role="readonlyValue"] {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_PRIMARY};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 6px 10px;
        font-size: {Theme.FONT_SIZE_BODY}px;
    }}
    QLabel[role="cardTitle"] {{
        color: {Theme.TEXT_PRIMARY};
        font-size: {Theme.FONT_SIZE_LARGE}px;
        font-weight: 700;
        background: transparent;
    }}
    QLabel[role="cardTitle"][tone="success"] {{ color: {Theme.SUCCESS}; }}
    QLabel[role="cardTitle"][tone="warning"] {{ color: {Theme.WARNING}; }}
    QFrame[role="divider"] {{
        background-color: {Theme.DIVIDER};
        border: none;
        min-height: 1px;
        max-height: 1px;
    }}
    QLabel#taskPreview {{
        background-color: {Theme.BG_CARD};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        color: {Theme.TEXT_MUTED};
    }}
    QLabel#editorToast {{
        background-color: {Theme.TOAST_BG};
        color: {Theme.TOAST_TEXT};
        border: 1px solid {Theme.BORDER};
        border-radius: {Theme.RADIUS_SM}px;
        padding: 7px 18px;
        font-size: {Theme.FONT_SIZE_BODY}px;
        font-weight: 600;
    }}
    QLabel#editorToast[error="true"] {{
        background-color: {Theme.TOAST_ERROR_BG};
        border-color: {Theme.TOAST_ERROR_BG};
    }}
    """


__all__ = ["build_app_qss"]
