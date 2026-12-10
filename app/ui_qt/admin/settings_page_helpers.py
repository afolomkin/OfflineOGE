"""Общие UI-помощники страницы настроек админки."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from app.ui_qt.design.widgets import Card
from app.ui_qt.theme import Theme


def caption_qss() -> str:
    """Стиль подписи под полем — цвета берутся под текущую тему."""
    return (
        f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent;"
    )


def note_qss() -> str:
    """Стиль пояснения — цвета берутся под текущую тему."""
    return (
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
        "background: transparent;"
    )


def _section(title: str) -> tuple[Card, QVBoxLayout]:
    card = Card(margins=(24, 20, 24, 20), spacing=8)
    header = QLabel(title)
    header.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
        f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
    )
    card.body.addWidget(header)
    return card, card.body


def _tab_page(title: str) -> tuple[QWidget, QVBoxLayout]:
    """Содержимое вкладки: прозрачный фон, заголовок и отступы.

    Вкладки уже стоят в рамке ``QTabWidget``, поэтому карточку вокруг не
    делаем — иначе получился бы «карточка в карточке».
    """
    page = QWidget()
    page.setStyleSheet("background: transparent;")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(8)
    header = QLabel(title)
    header.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
        f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
    )
    layout.addWidget(header)
    return page, layout


def _info_box(text: str, bg: str | None = None, border: str | None = None,
              color: str | None = None) -> QFrame:
    # Цвета по умолчанию — на момент вызова: в сигнатуре они запомнили бы
    # светлую тему ещё при импорте модуля.
    bg = bg or Theme.PRIMARY_LIGHT
    border = border or Theme.PRIMARY
    color = color or Theme.TEXT_SECONDARY
    frame = QFrame()
    frame.setStyleSheet(
        f"QFrame {{ background-color: {bg}; border: 1px solid {border};"
        f" border-radius: {Theme.RADIUS_SM}px; }}"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 10, 16, 10)
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {color}; border: none;"
        "background: transparent;"
    )
    layout.addWidget(label)
    return frame


