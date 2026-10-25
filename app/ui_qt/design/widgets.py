"""Базовые компоненты дизайн-системы: кнопки, карточки, шапки, фильтры."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.flow import FlowLayout
from app.ui_qt.design.icons import set_icon
from app.ui_qt.theme import Theme


# ---------------------------------------------------------------------- #
# Карточки и фон
# ---------------------------------------------------------------------- #

def card_style(radius: int = Theme.RADIUS_LG) -> str:
    return f"""
        QFrame#card {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: {radius}px;
        }}
    """


def apply_card(frame: QFrame, radius: int = Theme.RADIUS_LG) -> None:
    """Красит только сам фрейм, не задевая QLabel-потомки."""
    frame.setObjectName("card")
    frame.setStyleSheet(card_style(radius))


class Card(QFrame):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        radius: int = Theme.RADIUS_LG,
        margins: tuple[int, int, int, int] = (16, 14, 16, 14),
        spacing: int = 10,
    ) -> None:
        super().__init__(parent)
        apply_card(self, radius)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)


def page_background(widget: QWidget) -> None:
    """Фон только у самого контейнера: без селектора правило красит всех потомков."""
    name = widget.objectName() or f"pageRoot{id(widget):x}"
    widget.setObjectName(name)
    widget.setAttribute(Qt.WA_StyledBackground, True)
    widget.setStyleSheet(
        f"QWidget#{name} {{ background-color: {Theme.BG_BASE}; }}"
    )


# ---------------------------------------------------------------------- #
# Кнопки
# ---------------------------------------------------------------------- #

_BUTTON_KINDS = {
    "primary": (Theme.PRIMARY, Theme.PRIMARY_HOVER, Theme.TEXT_ON_PRIMARY, Theme.PRIMARY),
    "success": (Theme.SUCCESS, Theme.SUCCESS_DARK, "#FFFFFF", Theme.SUCCESS),
    "warning": (Theme.WARNING, "#EA580C", Theme.TEXT_PRIMARY, Theme.WARNING),
    "danger": (Theme.DANGER, Theme.DANGER_DARK, "#FFFFFF", Theme.DANGER),
    "secondary": (Theme.BG_PANEL, Theme.BG_CARD, Theme.TEXT_SECONDARY, Theme.BORDER),
    "ghost": ("transparent", Theme.BG_CARD, Theme.TEXT_SECONDARY, "transparent"),
}


def make_button(
    text: str,
    kind: str = "secondary",
    icon: str | None = None,
    height: int = Theme.CONTROL_HEIGHT,
    parent: QWidget | None = None,
) -> QPushButton:
    bg, hover, fg, border = _BUTTON_KINDS.get(kind, _BUTTON_KINDS["secondary"])
    button = QPushButton(text, parent)
    button.setCursor(Qt.PointingHandCursor)
    button.setFixedHeight(height)
    button.setStyleSheet(
        f"""
        QPushButton {{
            background-color: {bg}; color: {fg};
            border: 1px solid {border}; border-radius: {Theme.RADIUS_SM}px;
            padding: 0 14px; font-size: {Theme.FONT_SIZE_BODY}px;
            font-weight: {'bold' if kind in ('primary', 'success', 'warning', 'danger') else '500'};
        }}
        QPushButton:hover {{ background-color: {hover}; }}
        QPushButton:pressed {{ background-color: {hover}; }}
        QPushButton:focus {{ border: 2px solid {Theme.PRIMARY_HOVER}; }}
        QPushButton:disabled {{ background-color: {Theme.BG_CARD}; color: {Theme.TEXT_MUTED}; }}
        """
    )
    if icon:
        set_icon(button, icon, fg if fg != "transparent" else Theme.TEXT_SECONDARY, 14)
    return button


# ---------------------------------------------------------------------- #
# Шапка страницы и фильтры
# ---------------------------------------------------------------------- #

class PageHeader(QFrame):
    """Шапка страницы. layout() — QHBoxLayout, действия добавляются справа."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon: str = "fa5s.chart-bar",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        apply_card(self, 14)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(14)

        badge = QLabel()
        badge.setFixedSize(44, 44)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 12px;"
        )
        if icon:
            try:
                import qtawesome as qta

                badge.setPixmap(qta.icon(icon, color=Theme.PRIMARY).pixmap(22, 22))
            except Exception:
                pass
        layout.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        text.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setWordWrap(True)
            subtitle_label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            text.addWidget(subtitle_label)
        layout.addLayout(text, 1)


class FilterBar(QFrame):
    """Карточка фильтров с переносом контролов на узких экранах.

    Совместима с прежним API QHBoxLayout: addWidget/addSpacing/addStretch/addLayout.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_card(self, Theme.RADIUS_LG)
        self._flow = FlowLayout(h_spacing=10, v_spacing=8)
        self._flow.setContentsMargins(14, 10, 14, 10)
        self.setLayout(self._flow)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def addWidget(self, widget: QWidget, stretch: int = 0, alignment=None) -> None:  # noqa: N802
        if stretch:
            widget.setSizePolicy(QSizePolicy.Expanding, widget.sizePolicy().verticalPolicy())
        self._flow.addWidget(widget)

    def addSpacing(self, amount: int) -> None:  # noqa: N802
        self._flow.addSpacing(amount)

    def addStretch(self, stretch: int = 0) -> None:  # noqa: N802
        # В потоке выравнивание всегда слева; вызов оставлен для совместимости.
        return

    def addLayout(self, layout) -> None:  # noqa: N802
        holder = QWidget()
        holder.setLayout(layout)
        self._flow.addWidget(holder)


def filter_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
        "background: transparent;"
    )
    return label


def build_filter_card() -> tuple[FilterBar, FilterBar]:
    bar = FilterBar()
    return bar, bar


def build_header(title: str, subtitle: str, icon: str = "fa5s.chart-bar") -> PageHeader:
    return PageHeader(title, subtitle, icon)


# ---------------------------------------------------------------------- #
# KPI и сводки
# ---------------------------------------------------------------------- #

class KpiCard(QFrame):
    def __init__(
        self,
        caption: str,
        value: str = "0",
        hint: str = "",
        icon: str = "fa5s.chart-bar",
        color: str = Theme.PRIMARY,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        apply_card(self, Theme.RADIUS_LG)
        self.setMinimumHeight(88)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        badge = QLabel()
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {color}18; border-radius: 10px;"
        )
        if icon:
            try:
                import qtawesome as qta

                badge.setPixmap(qta.icon(icon, color=color).pixmap(20, 20))
            except Exception:
                pass
        layout.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        self.value_label = QLabel(value)
        self.value_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_DISPLAY}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        text.addWidget(self.value_label)
        caption_label = QLabel(caption)
        caption_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(caption_label)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
                "background: transparent;"
            )
            text.addWidget(hint_label)
        layout.addLayout(text, 1)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


def summary_chip(
    caption: str, value: str, color: str = Theme.PRIMARY
) -> tuple[QFrame, QLabel]:
    """Компактная плашка «подпись / значение» для шапок и сводок."""
    frame = QFrame()
    apply_card(frame, Theme.RADIUS_MD)
    frame.setMinimumWidth(78)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(12, 6, 12, 6)
    layout.setSpacing(0)

    value_label = QLabel(value)
    value_label.setStyleSheet(
        f"font-size: 18px; font-weight: bold; color: {color}; background: transparent;"
    )
    caption_label = QLabel(caption)
    caption_label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent;"
    )
    layout.addWidget(value_label)
    layout.addWidget(caption_label)
    return frame, value_label


def empty_state(text: str, hint: str = "") -> QLabel:
    label = QLabel(f"{text}\n{hint}".strip())
    label.setAlignment(Qt.AlignCenter)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    label.setStyleSheet(
        f"font-size: 14px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent; padding: 40px 20px;"
    )
    return label


# ---------------------------------------------------------------------- #
# Таблицы
# ---------------------------------------------------------------------- #

TABLE_STYLE = f"""
    QTableWidget {{
        background-color: {Theme.BG_PANEL};
        alternate-background-color: {Theme.BG_CARD};
        border: none;
        gridline-color: {Theme.DIVIDER};
        color: {Theme.TEXT_PRIMARY};
        font-size: 12px;
    }}
    QTableWidget::item {{ padding: 4px 8px; }}
    QTableWidget::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background-color: {Theme.BG_CARD};
        color: {Theme.TEXT_SECONDARY};
        border: none;
        border-bottom: 1px solid {Theme.BORDER};
        padding: 6px 8px;
        font-size: 12px;
        font-weight: bold;
    }}
"""


def apply_table_style(table: QTableWidget) -> None:
    table.setStyleSheet(TABLE_STYLE)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(30)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignCenter)
    header.setHighlightSections(False)


def make_table(headers: list[str], parent: QWidget | None = None) -> QTableWidget:
    table = QTableWidget(parent)
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    apply_table_style(table)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    return table


__all__ = [
    "Card",
    "FilterBar",
    "KpiCard",
    "PageHeader",
    "TABLE_STYLE",
    "apply_card",
    "apply_table_style",
    "build_filter_card",
    "build_header",
    "card_style",
    "empty_state",
    "filter_label",
    "make_button",
    "make_table",
    "page_background",
    "set_icon",
    "summary_chip",
]
