"""Холст задания: изображение, масштабирование и рисование черновика."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from app.ui_qt.theme import Theme


class TaskCanvas(QWidget):
    """Показывает картинку задания и (опционально) слой рисования.

    Штрихи хранятся в собственной системе координат ``coord_size``.  Это
    позволяет окну менять размер, не теряя привязку рисунка к картинке, а в
    базу по-прежнему писать абсолютные координаты + canvas_width/height —
    ровно в том формате, который читает ``DraftReviewWindow``.
    """

    strokes_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._pixmap: QPixmap | None = None
        self._placeholder = "Изображение задания не найдено"
        self._compact = False

        self._strokes: list[tuple[float, float, float, float]] = []
        self._coord_size: QSize | None = None

        self._base_strokes: list[tuple[float, float, float, float]] = []
        self._base_coord_size: QSize | None = None
        self._base_color = QColor("#E11D48")
        self._base_visible = True
        self._editable_visible = True

        self._pen_color = QColor("#E11D48")
        self._drawing_enabled = False
        self._erasing = False
        self._last_point: QPointF | None = None
        self._changed = False

        self.setCursor(Qt.ArrowCursor)

    # ------------------------------------------------------------------ data
    @property
    def coord_size(self) -> tuple[int, int]:
        size = self._coord_size or self._current_size()
        return (max(1, size.width()), max(1, size.height()))

    def _current_size(self) -> QSize:
        return QSize(max(1, self.width()), max(1, self.height()))

    def _ensure_coord_size(self) -> QSize:
        if self._coord_size is None or self._coord_size.width() < 2 or self._coord_size.height() < 2:
            self._coord_size = self._current_size()
        return self._coord_size

    def set_pixmap(self, pixmap: QPixmap | None, compact: bool | None = None) -> None:
        self._pixmap = pixmap
        if compact is not None:
            self._compact = bool(compact)
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def set_compact(self, compact: bool) -> None:
        self._compact = bool(compact)
        self.update()

    def is_compact(self) -> bool:
        return self._compact

    def set_pen_color(self, color: str | QColor) -> None:
        self._pen_color = QColor(color)

    def set_drawing_enabled(self, enabled: bool) -> None:
        self._drawing_enabled = bool(enabled)
        self.setCursor(Qt.CrossCursor if enabled else Qt.ArrowCursor)
        self.update()

    def drawing_enabled(self) -> bool:
        return self._drawing_enabled

    def strokes(self) -> list[tuple[float, float, float, float]]:
        return list(self._strokes)

    def set_strokes(
        self,
        strokes: list | None,
        coord_size: tuple[int, int] | QSize | None = None,
    ) -> None:
        self._strokes = self._clean(strokes)
        if coord_size is not None:
            if isinstance(coord_size, QSize):
                size = coord_size
            else:
                size = QSize(int(coord_size[0]), int(coord_size[1]))
            if size.width() > 1 and size.height() > 1:
                self._coord_size = size
        else:
            self._ensure_coord_size()
        self._last_point = None
        self.update()

    def clear_strokes(self) -> None:
        if not self._strokes:
            return
        self._strokes = []
        self._last_point = None
        self.update()
        self.strokes_changed.emit()

    def set_base_strokes(
        self,
        strokes: list | None,
        coord_size: tuple[int, int] | QSize | None = None,
        color: str | QColor = "#E11D48",
    ) -> None:
        self._base_strokes = self._clean(strokes)
        self._base_color = QColor(color)
        if coord_size is not None:
            if isinstance(coord_size, QSize):
                self._base_coord_size = coord_size
            else:
                self._base_coord_size = QSize(int(coord_size[0]), int(coord_size[1]))
        self.update()

    def set_base_visible(self, visible: bool) -> None:
        self._base_visible = bool(visible)
        self.update()

    def set_editable_visible(self, visible: bool) -> None:
        self._editable_visible = bool(visible)
        self.update()

    @staticmethod
    def _clean(raw) -> list[tuple[float, float, float, float]]:
        result = []
        for item in raw or []:
            try:
                x1, y1, x2, y2 = item
                result.append((float(x1), float(y1), float(x2), float(y2)))
            except (TypeError, ValueError):
                continue
        return result

    # ------------------------------------------------------------------ paint
    def _image_rect(self) -> QRectF:
        if self._pixmap is None or self._pixmap.isNull():
            return QRectF()
        pad = 10
        avail_w = max(10, self.width() - 2 * pad)
        avail_h = max(10, self.height() - 2 * pad)
        if self._compact:
            avail_w = max(10, int(avail_w * 0.55))
            avail_h = max(10, int(avail_h * 0.55))
            target = self._pixmap.size().scaled(
                QSize(avail_w, avail_h), Qt.KeepAspectRatio
            )
            return QRectF(pad, pad, target.width(), target.height())

        target = self._pixmap.size().scaled(QSize(avail_w, avail_h), Qt.KeepAspectRatio)
        x = (self.width() - target.width()) / 2.0
        return QRectF(x, pad, target.width(), target.height())

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#FFFFFF"))

        image_rect = self._image_rect()
        if self._pixmap is not None and not self._pixmap.isNull() and not image_rect.isEmpty():
            p.drawPixmap(
                image_rect,
                self._pixmap,
                QRectF(self._pixmap.rect()),
            )
        else:
            p.setPen(QColor(Theme.TEXT_MUTED))
            font = p.font()
            font.setPointSize(13)
            p.setFont(font)
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self._placeholder)

        if self._base_visible and self._base_strokes:
            self._draw_layer(
                p,
                self._base_strokes,
                self._base_coord_size or self._coord_size or self._current_size(),
                self._base_color,
            )
        if self._strokes and self._editable_visible:
            self._draw_layer(
                p,
                self._strokes,
                self._coord_size or self._current_size(),
                self._pen_color,
            )

        if image_rect.isEmpty() and (self._strokes or self._base_strokes):
            # Рисунок без картинки всё равно должен быть виден.
            pass
        p.end()

    def _draw_layer(self, p: QPainter, strokes, coord_size: QSize, color: QColor) -> None:
        if coord_size.width() <= 0 or coord_size.height() <= 0:
            return
        sx = self.width() / coord_size.width()
        sy = self.height() / coord_size.height()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for x1, y1, x2, y2 in strokes:
            rx1, ry1 = x1 * sx, y1 * sy
            rx2, ry2 = x2 * sx, y2 * sy
            w = max(2.0, abs(rx2 - rx1))
            h = max(2.0, abs(ry2 - ry1))
            p.drawEllipse(QRectF(min(rx1, rx2), min(ry1, ry2), w, h))

    # ------------------------------------------------------------------ input
    def _to_ref(self, pos: QPointF) -> QPointF:
        size = self._ensure_coord_size()
        sx = size.width() / max(1, self.width())
        sy = size.height() / max(1, self.height())
        return QPointF(pos.x() * sx, pos.y() * sy)

    def _add_dot(self, pos: QPointF) -> None:
        size = self._ensure_coord_size()
        ref = self._to_ref(pos)
        rx = max(1.5, 2.0 * size.width() / max(1, self.width()))
        ry = max(1.5, 2.0 * size.height() / max(1, self.height()))
        self._strokes.append((ref.x() - rx, ref.y() - ry, ref.x() + rx, ref.y() + ry))

    def _add_line(self, start: QPointF, end: QPointF) -> None:
        distance = math.hypot(end.x() - start.x(), end.y() - start.y())
        step = 2.0
        count = max(1, int(distance / step))
        for i in range(1, count + 1):
            t = i / count
            self._add_dot(QPointF(start.x() + (end.x() - start.x()) * t,
                                  start.y() + (end.y() - start.y()) * t))

    def _erase_at(self, pos: QPointF) -> bool:
        if not self._strokes:
            return False
        size = self._ensure_coord_size()
        sx = self.width() / max(1, size.width())
        sy = self.height() / max(1, size.height())
        kept = []
        erased = False
        for stroke in self._strokes:
            x1, y1, x2, y2 = stroke
            cx = (x1 + x2) / 2.0 * sx
            cy = (y1 + y2) / 2.0 * sy
            if math.hypot(cx - pos.x(), cy - pos.y()) <= 15.0:
                erased = True
                continue
            kept.append(stroke)
        if erased:
            self._strokes = kept
            self.update()
            self.strokes_changed.emit()
        return erased

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._drawing_enabled:
            return super().mousePressEvent(event)
        pos = event.position()
        if event.button() == Qt.LeftButton:
            self._last_point = pos
            self._add_dot(pos)
            self._changed = True
            self.update()
        elif event.button() == Qt.RightButton:
            self._erasing = True
            self._erase_at(pos)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._drawing_enabled:
            return super().mouseMoveEvent(event)
        pos = event.position()
        if event.buttons() & Qt.LeftButton:
            if self._last_point is None:
                self._last_point = pos
                self._add_dot(pos)
            else:
                self._add_line(self._last_point, pos)
                self._last_point = pos
            self._changed = True
            self.update()
        elif event.buttons() & Qt.RightButton:
            self._erase_at(pos)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._last_point = None
        self._erasing = False
        if self._changed:
            self._changed = False
            self.strokes_changed.emit()
        if self._drawing_enabled:
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._last_point = None
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._ensure_coord_size()
        super().resizeEvent(event)
