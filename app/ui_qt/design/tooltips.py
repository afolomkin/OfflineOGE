"""Подсказки, которые видно при любых локальных стилях.

Qt применяет к подсказке стиль виджета, на котором она показана. Если в этом
стиле (или у его родителя) задан ``color``, он перекрывает правило ``QToolTip``
из общего QSS: получается тёмный текст на тёмном фоне — подсказку не видно.
Например, так ломались подсказки на кнопках и на карте навыков.

Решение — обернуть текст подсказки в HTML с явным цветом. Это работает
независимо от стилей виджета. Фильтр ставится на всё приложение и заодно
поправляет подсказки ячеек таблиц и списков.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QToolTip,
    QWidget,
)

from app.ui_qt.theme import Theme

#: Запасной цвет текста подсказки, если тема ещё не инициализирована
#: (фон задаёт правило QToolTip в общем QSS).
TEXT_COLOR = "#FFFFFF"

_filter: "TooltipStyler | None" = None


def readable(text: str) -> str:
    """Текст подсказки с гарантированно светлым шрифтом.

    Готовую разметку не трогаем: если автор подсказки уже задал оформление,
    он отвечает за контраст.
    """
    text = str(text or "")
    if not text or text.lstrip().startswith("<"):
        return text
    return (
        f'<span style="color:{Theme.TOOLTIP_TEXT or TEXT_COLOR};">'
        + html.escape(text).replace("\n", "<br>")
        + "</span>"
    )


def _item_tooltip(widget: QWidget, event: QHelpEvent) -> str:
    """Подсказка ячейки таблицы/списка под курсором."""
    parent = widget.parent()
    if not isinstance(parent, QAbstractItemView) or parent.viewport() is not widget:
        return ""
    try:
        index = parent.indexAt(event.pos())
        if not index.isValid():
            return ""
        value = parent.model().data(index, Qt.ToolTipRole)
    except Exception:  # noqa: BLE001 - чужая модель не должна ломать показ
        return ""
    return str(value) if value else ""


class TooltipStyler(QObject):
    """Показывает подсказки в едином читаемом виде."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() != QEvent.ToolTip or not isinstance(event, QHelpEvent):
            return False
        if not isinstance(obj, QWidget):
            return False

        text = obj.toolTip() or _item_tooltip(obj, event)
        if not text:
            return False
        # Владельца не передаём специально: иначе подсказка наследует стиль
        # виджета (вплоть до «прозрачного» фона) и снова становится невидимой.
        QToolTip.showText(event.globalPos(), readable(text))
        return True


def install(app: QApplication | None = None) -> None:
    """Ставит фильтр подсказок (один раз на приложение)."""
    global _filter
    if _filter is not None:
        return
    app = app or QApplication.instance()
    if app is None:
        return
    _filter = TooltipStyler(app)
    app.installEventFilter(_filter)


__all__ = ["install", "readable"]
