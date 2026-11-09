"""Раскладки, которые переносят элементы при нехватке ширины."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QLayout,
    QLayoutItem,
    QSizePolicy,
    QSpacerItem,
    QWidget,
)


class FlowLayout(QLayout):
    """Горизонтальный поток с переносом строк; высота считается по ширине."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = 0,
        h_spacing: int = 8,
        v_spacing: int = 8,
    ) -> None:
        super().__init__(parent)
        self.setContentsMargins(margin, margin, margin, margin)
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self._items: list[QLayoutItem] = []

    # ------------------------------------------------------------ QLayout
    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        self._items.append(item)
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            item = self._items.pop(index)
            self.invalidate()
            return item
        return None

    def expandingDirections(self) -> Qt.Orientations:  # noqa: N802
        return Qt.Orientations()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(
            margins.left() + margins.right(), margins.top() + margins.bottom()
        )

    # -------------------------------------------------------------- helpers
    def addSpacing(self, amount: int) -> None:  # noqa: N802
        if amount > 0:
            self.addItem(
                QSpacerItem(amount, 1, QSizePolicy.Fixed, QSizePolicy.Minimum)
            )

    def addWidget(self, widget: QWidget, stretch: int = 0) -> None:  # noqa: N802
        # QLayout.addWidget сам перепривязывает виджет к родителю и создаёт item.
        super().addWidget(widget)

    def setSpacing(self, spacing: int) -> None:  # noqa: N802
        self._h_spacing = spacing
        self._v_spacing = spacing
        self.invalidate()

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        x = area.x()
        y = area.y()
        line_height = 0
        line: list[tuple[QLayoutItem, QPoint, QSize]] = []

        def place_line(top: int) -> None:
            for item, point, hint in line:
                if test_only:
                    continue
                # Разная высота (поле 34px, подпись 16px) — выравниваем по центру строки.
                offset = (line_height - hint.height()) // 2
                item.setGeometry(QRect(QPoint(point.x(), top + offset), hint))

        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_spacing
            if (
                next_x - self._h_spacing > area.right() + 1
                and line
            ):
                place_line(y)
                x = area.x()
                y += line_height + self._v_spacing
                next_x = x + hint.width() + self._h_spacing
                line = []
                line_height = 0
            line.append((item, QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())

        place_line(y)
        return y + line_height - rect.y() + margins.bottom()


class ResponsiveGrid(QWidget):
    """Сетка карточек: число колонок подбирается по ширине и высоте."""

    def __init__(
        self,
        min_column_width: int = 340,
        spacing: int = 16,
        max_columns: int = 0,
        min_row_height: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._min_column_width = max(160, min_column_width)
        self._max_columns = max(0, max_columns)
        # Если задан, сетка добавляет колонки при нехватке высоты, чтобы
        # все карточки помещались без вертикальной прокрутки.
        self._min_row_height = max(0, min_row_height)
        self._spacing = spacing
        self._columns = 0
        self._widgets: list[QWidget] = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def addWidget(self, widget: QWidget) -> None:  # noqa: N802
        self._widgets.append(widget)
        self._columns = 0
        self._relayout()

    def set_min_column_width(self, width: int) -> None:
        self._min_column_width = max(160, width)
        self._columns = 0
        self._relayout()

    def clear(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._widgets.clear()
        self._columns = 0

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self) -> None:
        if not self._widgets:
            return
        width = self.width()
        columns = max(1, width // self._min_column_width)
        if self._min_row_height and self.height() > 0:
            # Сколько рядов влезет по высоте — столько и оставляем,
            # остальное раскидываем в дополнительные колонки.
            max_rows = max(
                1,
                (self.height() + self._spacing)
                // (self._min_row_height + self._spacing),
            )
            needed = (len(self._widgets) + max_rows - 1) // max_rows
            columns = max(columns, needed)
        if self._max_columns:
            columns = min(columns, self._max_columns)
        columns = min(columns, len(self._widgets))
        if columns == self._columns:
            return
        self._columns = columns

        while self._grid.count():
            self._grid.takeAt(0)
        # QGridLayout хранит stretch и минимумы строк/колонок даже после
        # удаления элементов. Без сброса строки прежней раскладки (например,
        # шесть строк при одной колонке) продолжают делить высоту с новыми
        # и карточки остаются прижатыми кверху.
        for row in range(self._grid.rowCount()):
            self._grid.setRowStretch(row, 0)
            self._grid.setRowMinimumHeight(row, 0)
        for column in range(self._grid.columnCount()):
            self._grid.setColumnStretch(column, 0)
            self._grid.setColumnMinimumWidth(column, 0)
        for index, widget in enumerate(self._widgets):
            self._grid.addWidget(widget, index // columns, index % columns)
        rows = (len(self._widgets) + columns - 1) // columns
        for row in range(rows):
            self._grid.setRowStretch(row, 1)
        for column in range(columns):
            self._grid.setColumnStretch(column, 1)


__all__ = ["FlowLayout", "ResponsiveGrid"]
