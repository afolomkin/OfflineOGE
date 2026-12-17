"""Запуск справки: одна кнопка «?» и одно окно на всю программу.

Окно немодальное и переиспользуется: повторное нажатие «?» не плодит
копии, а показывает уже открытую справку (возможно, на другой теме).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QWidget

from app.ui_qt.design.widgets import make_icon_button
from app.ui_qt.help.window import HelpWindow
from app.ui_qt.theme import Theme

#: Открытое окно справки: одно на программу.
_window: HelpWindow | None = None


def _top_level(widget: QWidget | None) -> QWidget | None:
    """Верхнее окно: справка не должна закрываться вместе с формой."""
    while widget is not None and widget.parentWidget() is not None:
        widget = widget.parentWidget()
    return widget


def _reset_window(*_args) -> None:
    global _window
    _window = None


def open_help(
    parent: QWidget | None = None,
    topic_id: str | None = None,
) -> HelpWindow:
    """Показывает справку, при необходимости — сразу нужную тему."""
    global _window
    window = _window
    if window is not None:
        try:
            window.isVisible()
        except RuntimeError:  # окно уже удалено вместе с родителем
            window = None
            _window = None
    if window is None:
        window = HelpWindow(topic_id, _top_level(parent))
        window.finished.connect(_reset_window)
        _window = window
    elif topic_id:
        window.show_topic(topic_id)
    window.show()
    window.raise_()
    window.activateWindow()
    return window


def help_button(
    topic_id: str,
    tooltip: str = "Справка",
    *,
    size: int = Theme.CONTROL_HEIGHT_SM,
    parent: QWidget | None = None,
) -> QPushButton:
    """Маленькая кнопка «?»: открывает тему справки рядом с формой."""
    button = make_icon_button(
        "fa5s.question-circle", tooltip, "ghost", size, parent
    )
    button.setCursor(Qt.PointingHandCursor)
    button.setAccessibleName(tooltip)
    button.clicked.connect(
        lambda checked=False: open_help(button, topic_id)
    )
    return button


__all__ = ["help_button", "open_help"]
