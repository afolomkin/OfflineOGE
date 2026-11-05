"""Холст задания: изображение, масштабирование и рисование черновика."""

from __future__ import annotations

import math

from PIL import Image, ImageFilter
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from app.ui_qt.common import pil_to_pixmap
from app.ui_qt.theme import Theme

# Увеличение сверх этих долей уже не даёт деталей, только размывает штрихи,
# поэтому для апскейла дополнительно поднимаем локальный контраст.
SHARPEN_MIN_SCALE = 1.15
SHARPEN_RADIUS = 1.0
SHARPEN_PERCENT = 50
SHARPEN_THRESHOLD = 3


def _pixmap_to_pil(pixmap: QPixmap) -> Image.Image:
    image = pixmap.toImage().convertToFormat(QImage.Format_RGBA8888)
    return Image.frombytes(
        "RGBA",
        (image.width(), image.height()),
        bytes(image.constBits()),
        "raw",
        "RGBA",
        image.bytesPerLine(),
    )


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
        self._scaled: QPixmap | None = None
        self._scaled_key: tuple[int, int, float] | None = None
        self._placeholder = "Изображение задания не найдено"
        self._compact = False

        self._strokes: list[tuple[float, float, float, float]] = []
        self._coord_size: QSize | None = None

        self._base_strokes: list[tuple[float, float, float, float]] = []
        self._base_coord_size: QSize | None = None
        self._base_color = QColor("#E11D48")
        self._base_visible = True
        self._editable_visible = True

        # Слой стёртых учеником штрихов (показывается только в просмотре).
        self._ghost_strokes: list[tuple[float, float, float, float]] = []
        self._ghost_coord_size: QSize | None = None
        self._ghost_color = QColor("#94A3B8")
        self._ghost_visible = True

        self._pen_color = QColor("#E11D48")
        self._drawing_enabled = False
        self._erasing = False
        self._last_point: QPointF | None = None
        self._changed = False

        self._tool = "pen"  # "pen" | "line" | "eraser"
        self._line_start: QPointF | None = None
        self._line_end: QPointF | None = None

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
        self._scaled = None
        self._scaled_key = None
        if compact is not None:
            self._compact = bool(compact)
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def set_compact(self, compact: bool) -> None:
        self._compact = bool(compact)
        self._scaled = None
        self._scaled_key = None
        self.update()

    def is_compact(self) -> bool:
        return self._compact

    def set_pen_color(self, color: str | QColor) -> None:
        self._pen_color = QColor(color)

    def set_drawing_enabled(self, enabled: bool) -> None:
        self._drawing_enabled = bool(enabled)
        # Обычная стрелка вместо перекрестия: видно, где именно кончик
        # указателя, и проще попасть в нужную точку черновика.
        self.setCursor(Qt.ArrowCursor)
        if not enabled:
            self._line_start = None
            self._line_end = None
        self.update()

    def drawing_enabled(self) -> bool:
        return self._drawing_enabled

    def set_tool(self, tool: str) -> None:
        """Инструмент рисования: ``pen`` (перо), ``line`` (линия), ``eraser``."""
        self._tool = tool if tool in {"pen", "line", "eraser"} else "pen"
        self._line_start = None
        self._line_end = None
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def tool(self) -> str:
        return self._tool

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

    def set_erased_strokes(
        self,
        strokes: list | None,
        coord_size: tuple[int, int] | QSize | None = None,
        color: str | QColor = "#94A3B8",
    ) -> None:
        """Штрихи, которые ученик стёр (ластиком или кнопкой «Очистить»)."""
        self._ghost_strokes = self._clean(strokes)
        self._ghost_color = QColor(color)
        if coord_size is not None:
            if isinstance(coord_size, QSize):
                self._ghost_coord_size = coord_size
            else:
                self._ghost_coord_size = QSize(int(coord_size[0]), int(coord_size[1]))
        self.update()

    def set_erased_visible(self, visible: bool) -> None:
        self._ghost_visible = bool(visible)
        self.update()

    def has_erased_strokes(self) -> bool:
        return bool(self._ghost_strokes)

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
        x = round((self.width() - target.width()) / 2.0)
        return QRectF(x, pad, target.width(), target.height())

    def _scaled_pixmap(self, target: QSize) -> QPixmap:
        """Ресайзит картинку LANCZOS (как старый Tk-холст) с лёгкой резкостью.

        Кэширует результат ``_display_pixmap``: при перерисовке штрихов и
        повторной отрисовке кадра ресайз не выполняется.
        """
        if self._pixmap is None or self._pixmap.isNull():
            return QPixmap()
        if target == self._pixmap.size():
            return self._pixmap

        source = _pixmap_to_pil(self._pixmap)
        resized = source.resize(
            (target.width(), target.height()), Image.Resampling.LANCZOS
        )
        if target.width() > source.width * SHARPEN_MIN_SCALE:
            resized = resized.filter(
                ImageFilter.UnsharpMask(
                    radius=SHARPEN_RADIUS,
                    percent=SHARPEN_PERCENT,
                    threshold=SHARPEN_THRESHOLD,
                )
            )
        return pil_to_pixmap(resized)

    def _display_pixmap(self, image_rect: QRectF) -> QPixmap | None:
        dpr = self.devicePixelRatioF()
        key = (
            max(1, round(image_rect.width() * dpr)),
            max(1, round(image_rect.height() * dpr)),
            dpr,
        )
        if self._scaled_key != key or self._scaled is None:
            scaled = self._scaled_pixmap(QSize(key[0], key[1]))
            if scaled is self._pixmap and dpr != 1.0:
                # Исходник отдаётся без ресайза — копия нужна, чтобы не менять
                # ему devicePixelRatio и не влиять на другие холсты.
                scaled = scaled.copy()
            scaled.setDevicePixelRatio(dpr)
            self._scaled = scaled
            self._scaled_key = key
        return self._scaled

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), QColor("#FFFFFF"))

        image_rect = self._image_rect()
        if self._pixmap is not None and not self._pixmap.isNull() and not image_rect.isEmpty():
            displayed = self._display_pixmap(image_rect)
            if displayed is not None and not displayed.isNull():
                p.drawPixmap(image_rect.topLeft(), displayed)
        else:
            p.setPen(QColor(Theme.TEXT_MUTED))
            font = p.font()
            font.setPointSize(13)
            p.setFont(font)
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self._placeholder)

        if self._ghost_visible and self._ghost_strokes:
            self._draw_layer(
                p,
                self._ghost_strokes,
                self._ghost_coord_size or self._coord_size or self._current_size(),
                self._ghost_color,
            )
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

        if self._line_start is not None and self._line_end is not None:
            p.setPen(QPen(self._pen_color, 2, Qt.DashLine))
            p.drawLine(self._line_start, self._line_end)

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
        # Меньше шаг — плотнее штрих, линия выглядит ровнее и не «бусинами».
        step = 1.5
        count = max(1, int(distance / step))
        for i in range(1, count + 1):
            t = i / count
            self._add_dot(QPointF(start.x() + (end.x() - start.x()) * t,
                                  start.y() + (end.y() - start.y()) * t))

    def _smooth_point(self, pos: QPointF) -> QPointF:
        """Лёгкое сглаживание свободного пера, чтобы убрать дрожание руки."""
        if self._last_point is None:
            return pos
        alpha = 0.45
        return QPointF(
            self._last_point.x() + (pos.x() - self._last_point.x()) * alpha,
            self._last_point.y() + (pos.y() - self._last_point.y()) * alpha,
        )

    @staticmethod
    def _snap_angle(start: QPointF, end: QPointF, modifiers) -> QPointF:
        """При зажатом Shift привязывает линию к углам 0/45/90/... градусов."""
        if not (modifiers & Qt.ShiftModifier):
            return end
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        if dx == 0 and dy == 0:
            return end
        length = math.hypot(dx, dy)
        step = math.pi / 4.0
        angle = round(math.atan2(dy, dx) / step) * step
        return QPointF(
            start.x() + math.cos(angle) * length,
            start.y() + math.sin(angle) * length,
        )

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
            if self._tool == "line":
                self._line_start = pos
                self._line_end = pos
                self.update()
                return
            if self._tool == "eraser":
                self._erasing = True
                self._erase_at(pos)
                return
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

        if self._tool == "line":
            if self._line_start is not None:
                self._line_end = self._snap_angle(
                    self._line_start, pos, event.modifiers()
                )
                self.update()
            return

        if self._tool == "eraser":
            if event.buttons() & Qt.LeftButton or event.buttons() & Qt.RightButton:
                self._erase_at(pos)
            return

        if event.buttons() & Qt.LeftButton:
            smooth = self._smooth_point(pos)
            if self._last_point is None:
                self._last_point = smooth
                self._add_dot(smooth)
            else:
                self._add_line(self._last_point, smooth)
                self._last_point = smooth
            self._changed = True
            self.update()
        elif event.buttons() & Qt.RightButton:
            self._erase_at(pos)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drawing_enabled and self._tool == "line" and self._line_start is not None:
            end = self._line_end if self._line_end is not None else event.position()
            end = self._snap_angle(self._line_start, end, event.modifiers())
            self._add_line(self._line_start, end)
            self._line_start = None
            self._line_end = None
            self._changed = True
            self.update()

        if self._drawing_enabled and self._tool == "pen" and self._last_point is not None:
            # Дотягиваем штрих до точки отпускания, чтобы не терять хвост.
            self._add_line(self._last_point, event.position())
            self.update()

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
