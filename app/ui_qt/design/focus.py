"""Убирает системный пунктирный прямоугольник фокуса у виджетов.

Когда кнопка или ячейка таблицы получает фокус (клик мышью или выбор
строки), стиль Windows рисует вокруг текста пунктирную рамку. Собственные
стили приложения уже показывают фокус (рамка/подсветка), поэтому системный
пунктир выглядит как артефакт отрисовки.

Перехватывается только ``PE_FrameFocusRect``: вся остальная отрисовка
остаётся у базового стиля.
"""

from __future__ import annotations

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QApplication,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QStyleOption,
    QWidget,
)


class _NoFocusRectStyle(QProxyStyle):
    """Прокси-стиль, который не рисует пунктирную рамку фокуса."""

    def drawPrimitive(
        self,
        element: QStyle.PrimitiveElement,
        option: QStyleOption,
        painter: QPainter,
        widget: QWidget | None = None,
    ) -> None:
        if element == QStyle.PrimitiveElement.PE_FrameFocusRect:
            return
        super().drawPrimitive(element, option, painter, widget)


def remove_focus_rectangles(app: QApplication) -> None:
    """Ставит приложению стиль без пунктирной рамки фокуса.

    Вызывать до ``app.setStyleSheet(...)``: базовый стиль берётся из
    текущего (нативного) стиля приложения.
    """
    current = app.style()
    if isinstance(current, _NoFocusRectStyle):
        return
    base = QStyleFactory.create(current.objectName()) or QStyleFactory.create("Fusion")
    app.setStyle(_NoFocusRectStyle(base))


__all__ = ["remove_focus_rectangles"]
