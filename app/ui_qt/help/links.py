"""Запуск справки: одна кнопка «?» и одно окно на всю программу.

Кнопка создаётся с ключом окна (см. :mod:`targets`), а не с идентификатором
темы: тему для окна выбирает учитель в админке. Пока темы нет, кнопка
скрыта — «?» появляется сама, когда учитель привяжет к окну тему и
сохранит её. :func:`refresh_help` обновляет кнопки и открытое окно сразу
после сохранения.
"""

from __future__ import annotations

import weakref

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from app.ui_qt.design.widgets import make_icon_button, tint
from app.ui_qt.help import service
from app.ui_qt.help.window import HelpWindow
from app.ui_qt.theme import Theme

#: Открытое окно справки: одно на программу.
_window: HelpWindow | None = None
#: Созданные кнопки «?»: (слабая ссылка, ключ окна).
_buttons: list[tuple[weakref.ref, str]] = []


def _top_level(widget: QWidget | None) -> QWidget | None:
    """Верхнее окно: справка не должна закрываться вместе с формой."""
    while widget is not None and widget.parentWidget() is not None:
        widget = widget.parentWidget()
    return widget


def _desired_parent(parent: QWidget | None) -> QWidget | None:
    """Кому подчинить справку: активной модальной форме, если она есть.

    Немодальное окно, открытое из модальной формы, Qt считает чужим и
    блокирует: оно уходит за форму и не принимает щелчки. Ребёнок модальной
    формы входит в её группу окон — остаётся сверху и работает.
    """
    modal = QApplication.activeModalWidget()
    if modal is not None:
        return modal
    return _top_level(parent)


def _current_parent(window: HelpWindow) -> QWidget | None:
    try:
        return window.parentWidget()
    except RuntimeError:  # окно уже удалено
        return None


def _discard_window(window: HelpWindow) -> None:
    """Прячет справку, открытую при другом родителе, и готовит её к удалению."""
    global _window
    _window = None
    try:
        window.hide()
        window.deleteLater()
    except RuntimeError:
        pass


def _reset_window(*_args) -> None:
    global _window
    _window = None


def _live_window() -> HelpWindow | None:
    global _window
    window = _window
    if window is None:
        return None
    try:
        window.isVisible()
    except RuntimeError:  # окно уже удалено вместе с родителем
        _window = None
        return None
    return window


def open_help(
    parent: QWidget | None = None,
    topic_id: str | None = None,
    *,
    window_key: str | None = None,
) -> HelpWindow:
    """Показывает справку — с темой окна ``window_key`` или ``topic_id``."""
    global _window
    # Тему находим до создания окна: иначе первое открытие показывало бы
    # первую тему списка, а не тему нажатой кнопки «?».
    topic = None
    if topic_id:
        topic = service.topic_by_id(topic_id)
    elif window_key:
        topic = service.topic_for_window(window_key)
    parent_widget = _desired_parent(parent)
    window = _live_window()
    if window is not None and _current_parent(window) is not parent_widget:
        # Справка была открыта из главного окна, а теперь нажата в модальной
        # форме. Пересоздаём её внутри этой формы: иначе модальность держит
        # справку за формой и не пропускает к ней щелчки.
        _discard_window(window)
        window = None
    if window is None:
        window = HelpWindow(
            topic.id if topic is not None else None, parent_widget
        )
        window.finished.connect(_reset_window)
        _window = window
    elif topic is not None:
        window.show_topic(topic.id)
    window.show()
    window.raise_()
    window.activateWindow()
    return window


def _registered_buttons() -> list[tuple[weakref.ref, str]]:
    """Живые кнопки «?»; удалённые виджеты убираем из списка."""
    global _buttons
    alive: list[tuple[weakref.ref, str]] = []
    for ref, key in _buttons:
        widget = ref()
        if widget is None:
            continue
        try:
            widget.isVisible()
        except RuntimeError:
            continue
        alive.append((ref, key))
    _buttons = alive
    return alive


def refresh_help() -> None:
    """Обновляет справку и кнопки «?» после правок тем в админке."""
    for ref, key in _registered_buttons():
        widget = ref()
        if widget is None:
            continue
        widget.setVisible(service.has_topic_for_window(key))
    window = _live_window()
    if window is not None:
        window.reload_topics()


def help_button(
    window_key: str,
    tooltip: str = "Справка",
    *,
    size: int = Theme.CONTROL_HEIGHT_SM,
    parent: QWidget | None = None,
) -> QPushButton:
    """Маленькая кнопка «?»: видна, только если для окна есть тема."""
    button = make_icon_button("fa5s.question-circle", tooltip, "ghost", size, parent)
    # Рамка «?» раздражала: ghost-стиль оставлял рамку фокуса после нажатия.
    # Оставляем только мягкий круг при наведении, без границ.
    button.setStyleSheet(
        "QPushButton { background: transparent; border: none; padding: 0; }"
        f"QPushButton:hover {{ background-color: {tint(Theme.PRIMARY, 0.12)};"
        f" border: none; border-radius: {size // 2}px; }}"
        "QPushButton:pressed, QPushButton:focus { border: none; }"
    )
    button.setCursor(Qt.PointingHandCursor)
    button.setAccessibleName(tooltip)
    button.setVisible(service.has_topic_for_window(window_key))
    button.clicked.connect(
        lambda checked=False: open_help(button, window_key=window_key)
    )
    _buttons.append((weakref.ref(button), window_key))
    return button


__all__ = ["help_button", "open_help", "refresh_help"]
