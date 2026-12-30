"""Холст задания: изображение, масштабирование, панорама и черновик.

Штрихи хранятся в собственной системе координат ``coord_size``. Это
позволяет окну менять размер, не теряя привязку рисунка к картинке, а в
базу по-прежнему писать абсолютные координаты + canvas_width/height —
ровно в том формате, который читает ``DraftReviewWindow``.

Штрих — это прямоугольник ``(x1, y1, x2, y2)``. Пятый элемент — индекс
цвета в :data:`PEN_COLORS`; старые четырёхэлементные штрихи рисуются
цветом слоя, поэтому архив черновиков остаётся совместимым.
"""

from __future__ import annotations

import math

from PIL import Image, ImageFilter
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.ui_qt.common import pil_to_pixmap
from app.ui_qt.theme import Theme

# Увеличение сверх этих долей уже не даёт деталей, только размывает штрихи,
# поэтому для апскейла дополнительно поднимаем локальный контраст.
SHARPEN_MIN_SCALE = 1.15
SHARPEN_RADIUS = 1.0
SHARPEN_PERCENT = 50
SHARPEN_THRESHOLD = 3

#: Палитра пера. Индекс цвета пишется пятым элементом штриха.
PEN_COLORS = (
    "#E11D48",  # красный — основной
    "#1D4ED8",  # синий
    "#111827",  # чёрный
    "#16A34A",  # зелёный
    "#F59E0B",  # оранжевый
)

MIN_ZOOM = 0.5
MAX_ZOOM = 6.0
ZOOM_STEP = 1.15
UNDO_LIMIT = 60
DRAW_TOOLS = {"pen", "line", "eraser", "rect", "ellipse", "arrow"}
SHAPE_TOOLS = {"rect", "ellipse", "arrow"}
FREEHAND_STEP = 1.5
SHAPE_STEP = 2.5
SCALE_DEBOUNCE_MS = 90
MAX_STROKE_OVERLAY_PIXELS = 8_000_000

#: Цвет свободного поля в режиме черновика и рамки вокруг картинки. Рамка
#: нужна, чтобы граница «картинка / поле» была видна: картинка и холст оба
#: белые, и без неё ученик не понимает, где можно рисовать.
FIELD_COLOR = "#F8FAFC"
IMAGE_BORDER = "#CBD5E1"


def image_rect_in(
    width: float, height: float, image_size: QSize, compact: bool = False
) -> QRectF:
    """Прямоугольник картинки задания внутри области ``width`` × ``height``."""
    pad = 10
    avail_w = max(10, int(width) - 2 * pad)
    avail_h = max(10, int(height) - 2 * pad)
    if compact:
        avail_w = max(10, int(avail_w * 0.55))
        avail_h = max(10, int(avail_h * 0.55))
        target = image_size.scaled(QSize(avail_w, avail_h), Qt.KeepAspectRatio)
        return QRectF(pad, pad, target.width(), target.height())

    target = image_size.scaled(QSize(avail_w, avail_h), Qt.KeepAspectRatio)
    x = round((width - target.width()) / 2.0)
    return QRectF(x, pad, target.width(), target.height())


def page_rect_for(coord_size, strokes) -> QRectF:
    """Страница черновика: холст плюс всё, что дорисовано за его краями.

    Рисовать можно и по полю, вышедшему за холст (например, если ученик
    уменьшил масштаб и сдвинул картинку). Тогда в просмотре нужно показать
    весь рисунок, а не только область исходного холста: страница — это
    объединение холста и габаритов штрихов.
    """
    try:
        width = max(1.0, float(coord_size[0]))
        height = max(1.0, float(coord_size[1]))
    except (TypeError, ValueError, IndexError):
        width, height = 1000.0, 700.0
    page = QRectF(0.0, 0.0, width, height)
    x1 = y1 = math.inf
    x2 = y2 = -math.inf
    for stroke in strokes or ():
        try:
            x = float(stroke[0]), float(stroke[2])
            y = float(stroke[1]), float(stroke[3])
        except (TypeError, ValueError, IndexError):
            continue
        x1 = min(x1, *x)
        x2 = max(x2, *x)
        y1 = min(y1, *y)
        y2 = max(y2, *y)
    if math.isfinite(x1) and math.isfinite(y1):
        # Защита от битых координат: страница не раздувается больше чем в
        # несколько холстов, иначе картинка в просмотре станет точкой.
        limit = QRectF(-3 * width, -3 * height, 7 * width, 7 * height)
        box = QRectF(x1, y1, x2 - x1, y2 - y1).adjusted(-1.0, -1.0, 1.0, 1.0)
        page = page.united(box.intersected(limit))
    return page


def draft_page_rect(coord_size, strokes, full_page: bool = False) -> QRectF:
    """Страница черновика.

    По умолчанию это ровно тот холст, который видел ученик: картинка стоит
    на своём месте, как в «Тестировании», и сдвинуться из-за штрихов за
    краем не может. Рисунок за пределами холста (ученик рисовал с
    уменьшенным масштабом) показывает ``full_page`` — кнопка «Весь черновик».
    """
    try:
        width = max(1.0, float(coord_size[0]))
        height = max(1.0, float(coord_size[1]))
    except (TypeError, ValueError, IndexError):
        width, height = 1000.0, 700.0
    if full_page:
        return page_rect_for((width, height), strokes)
    return QRectF(0.0, 0.0, width, height)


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
    """Показывает картинку задания и (опционально) слой рисования."""

    strokes_changed = Signal()
    history_changed = Signal()
    #: Короткий клик левой кнопкой без перетаскивания. Просмотр черновика
    #: открывает по нему окно «решить вместе», поэтому клик не оставляет точку.
    clicked = Signal()
    #: Размер системы координат рисунка (в ней хранятся штрихи в базе).
    coord_size_changed = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        # Холст должен занимать всю доступную карточку задания, а не только
        # место под картинку: иначе белое поле вокруг рисунка не ловит мышь.
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        # paintEvent закрашивает весь виджет, поэтому Qt не нужно затирать
        # фон под ним: при быстром рисовании это заметно экономит время.
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)

        self._pixmap: QPixmap | None = None
        self._scaled: QPixmap | None = None
        self._scaled_key: tuple[int, int, float] | None = None
        self._view_settled = True
        self._scale_timer = QTimer(self)
        self._scale_timer.setSingleShot(True)
        self._scale_timer.setInterval(SCALE_DEBOUNCE_MS)
        self._scale_timer.timeout.connect(self._apply_pending_scaled)
        self._placeholder = "Изображение задания не найдено"
        self._compact = False

        self._strokes: list[tuple] = []
        self._strokes_ref_bbox: tuple[float, float, float, float] | None = None
        self._strokes_bbox_dirty = False
        self._coord_size: QSize | None = None
        # В «Тестировании» координаты рисунка — это пиксели холста ученика.
        # Тогда картинка и штрихи занимают в черновике ровно те же места, что
        # и на экране ученика, при любом размере окна.
        self._coord_auto = False
        self._stroke_overlay: QPixmap | None = None
        self._stroke_overlay_key: tuple | None = None
        self._stroke_overlay_count = 0
        self._stroke_overlay_rect: QRectF | None = None

        # Страница просмотра черновика: какой кусок холста показывать и где
        # на нём картинка. Обычный холст её не использует.
        self._page: QRectF | None = None
        self._page_image: QRectF | None = None

        self._base_strokes: list[tuple] = []
        self._base_coord_size: QSize | None = None
        self._base_color = QColor("#E11D48")
        self._base_visible = True
        self._editable_visible = True
        # Готовый слой черновика: тысячи точек ученика рисуются один раз в
        # pixmap страницы, а кадр — одним blit. Иначе при каждом движении пера
        # каждая точка перерисовывалась эллипсом и рисование «тормозило».
        self._base_layer: QPixmap | None = None
        self._base_layer_key: tuple | None = None

        # Слой стёртых учеником штрихов (показывается только в просмотре).
        self._ghost_strokes: list[tuple] = []
        self._ghost_coord_size: QSize | None = None
        self._ghost_color = QColor("#94A3B8")
        self._ghost_visible = True
        self._ghost_layer: QPixmap | None = None
        self._ghost_layer_key: tuple | None = None

        self._pen_color = QColor(PEN_COLORS[0])
        self._pen_index: int | None = None
        self._pen_width = 3.0
        self._drawing_enabled = False
        # Подсветка свободного поля и рамка вокруг картинки. В просмотрщике,
        # который сохраняет холст в PNG, их отключают: экспорт должен
        # оставаться белым.
        self._field_style = True
        self._erasing = False
        self._last_point: QPointF | None = None
        self._changed = False
        # Отличает короткий клик от перетаскивания: по клику окно просмотра
        # открывает «решить вместе», по перетаскиванию рисуется штрих.
        self._press_screen: QPointF | None = None
        self._press_moved = False
        self._press_stroke_count = 0

        self._tool = "pen"  # pen | line | eraser | rect | ellipse | arrow
        self._line_start: QPointF | None = None
        self._line_end: QPointF | None = None

        # Вид: масштаб и сдвиг поверх вписанной картинки.
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._panning = False
        self._pan_origin = QPointF(0.0, 0.0)

        # История: снимок штрихов до начала жеста.
        self._undo: list[list[tuple]] = []
        self._redo: list[list[tuple]] = []
        self._pending_snapshot: list[tuple] | None = None

        self._refresh_cursor()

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

    @property
    def coord_auto(self) -> bool:
        return self._coord_auto

    def set_coord_auto(self, enabled: bool = True) -> None:
        """Следить за размером холста как за системой координат рисунка.

        Включается в свежем «Тестировании»: ученик рисует в пикселях своего
        холста, а просмотр черновика строит картинку и штрихи по сохранённому
        размеру. Иначе на широком или высоком окне картинка в просмотре
        вставала не туда, где её видел ученик, и рисунок «уезжал» вниз.
        """
        self._coord_auto = bool(enabled)
        if self._coord_auto and not self._strokes and not self._base_strokes:
            self._set_coord_size(self._current_size())

    def _set_coord_size(self, size: QSize) -> None:
        if size.width() < 2 or size.height() < 2:
            return
        if self._coord_size == size:
            return
        self._coord_size = size
        self._invalidate_stroke_overlay()
        self.coord_size_changed.emit(size.width(), size.height())

    def _invalidate_scaled_request(self) -> None:
        self._scale_timer.stop()
        self._view_settled = True
        self._scaled = None
        self._scaled_key = None

    def _schedule_view_refresh(self) -> None:
        """Откладывает дорогой ресайз до конца серии zoom/resize."""
        self._view_settled = False
        self._scale_timer.start()

    def _apply_pending_scaled(self) -> None:
        self._view_settled = True
        self._scaled = None
        self._scaled_key = None
        self._invalidate_stroke_overlay()
        self.update()

    def _invalidate_stroke_overlay(self) -> None:
        self._stroke_overlay = None
        self._stroke_overlay_key = None
        self._stroke_overlay_count = 0
        self._stroke_overlay_rect = None

    def set_page(self, page: QRectF | None, image_rect: QRectF | None = None) -> None:
        """Страница черновика в координатах холста (для окна просмотра).

        Обычный холст растягивает координаты на весь виджет. Просмотр
        черновика показывает не весь холст, а ту страницу, которую видел
        ученик: ``page`` — её прямоугольник, ``image_rect`` — место картинки
        в тех же координатах.
        """
        self._page = QRectF(page) if page is not None else None
        self._page_image = QRectF(image_rect) if image_rect is not None else None
        self._invalidate_stroke_overlay()
        self.update()

    def set_pixmap(self, pixmap: QPixmap | None, compact: bool | None = None) -> None:
        self._invalidate_scaled_request()
        changed = pixmap is not self._pixmap
        self._pixmap = pixmap
        if compact is not None:
            self._compact = bool(compact)
        if changed:
            # Новое задание всегда открывается в исходном виде: случайный
            # зум/сдвиг колесом или СКМ не должен «прятать» картинку в углу
            # и создавать ощущение, что свободное поле не рисуется.
            self._zoom = 1.0
            self._pan = QPointF(0.0, 0.0)
            self._panning = False
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def set_compact(self, compact: bool) -> None:
        self._invalidate_scaled_request()
        self._compact = bool(compact)
        self.update()

    def is_compact(self) -> bool:
        return self._compact

    # ------------------------------------------------------------- pen tools
    def set_pen_color(self, color: str | QColor) -> None:
        """Цвет слоя. Явный цвет отключает палитру (штрих остаётся 4-элементным)."""
        self._pen_color = QColor(color)
        self._pen_index = None
        self._invalidate_stroke_overlay()
        self.update()

    def set_pen_index(self, index: int) -> None:
        """Выбирает цвет из палитры; новые штрихи пишут индекс пятым полем."""
        self._pen_index = max(0, min(int(index), len(PEN_COLORS) - 1))
        self._pen_color = QColor(PEN_COLORS[self._pen_index])
        self._invalidate_stroke_overlay()
        self.update()

    def pen_index(self) -> int | None:
        return self._pen_index

    def set_pen_width(self, width: float) -> None:
        self._pen_width = max(1.0, min(float(width), 24.0))

    def pen_width(self) -> float:
        return self._pen_width

    def _refresh_cursor(self) -> None:
        """Курсор холста: перекрестие при рисовании, стрелка в просмотре.

        Стрелка закрывает собой часть картинки и точку под кончиком, поэтому
        в режиме черновика рисуем перекрестием: тонкие линии почти не мешают
        видеть задание, а пересечение показывает точку штриха.
        """
        if self._panning:
            self.setCursor(Qt.ClosedHandCursor)
        elif self._drawing_enabled:
            self.setCursor(Qt.CrossCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def set_drawing_enabled(self, enabled: bool) -> None:
        self._drawing_enabled = bool(enabled)
        self._refresh_cursor()
        if not enabled:
            self._line_start = None
            self._line_end = None
            self._press_screen = None
            self._press_moved = False
        self.update()

    def drawing_enabled(self) -> bool:
        return self._drawing_enabled

    def set_field_style(self, enabled: bool) -> None:
        """Подсветка свободного поля и рамка вокруг картинки в режиме черновика."""
        self._field_style = bool(enabled)
        self.update()

    def set_tool(self, tool: str) -> None:
        """Инструмент: перо, линия, ластик, прямоугольник, окружность, стрелка."""
        self._tool = tool if tool in DRAW_TOOLS else "pen"
        self._line_start = None
        self._line_end = None
        self._refresh_cursor()
        self.update()

    def tool(self) -> str:
        return self._tool

    def is_actively_drawing(self) -> bool:
        """Идёт ли прямо сейчас жест рисования, стирания или сдвига холста."""
        return bool(
            self._pending_snapshot is not None
            or self._erasing
            or self._panning
            or self._line_start is not None
        )

    def strokes(self) -> list[tuple]:
        return list(self._strokes)

    def set_strokes(
        self,
        strokes: list | None,
        coord_size: tuple[int, int] | QSize | None = None,
    ) -> None:
        self._strokes = self._clean(strokes)
        self._strokes_ref_bbox = None
        self._strokes_bbox_dirty = bool(self._strokes)
        if coord_size is not None:
            if isinstance(coord_size, QSize):
                size = coord_size
            else:
                size = QSize(int(coord_size[0]), int(coord_size[1]))
            if size.width() > 1 and size.height() > 1:
                self._coord_size = size
                self._invalidate_stroke_overlay()
        else:
            self._ensure_coord_size()
        self._last_point = None
        self._line_start = None
        self._line_end = None
        self._undo.clear()
        self._redo.clear()
        self._pending_snapshot = None
        self._invalidate_stroke_overlay()
        self.history_changed.emit()
        self.update()

    def append_strokes(
        self,
        strokes: list | None,
        coord_size: tuple[int, int] | QSize | None = None,
    ) -> None:
        """Добавляет штрихи в конец, не перерисовывая уже нарисованное.

        Нужно живому показу доски: каждые 100–150 мс приходит только хвост
        новых точек, и кэш слоя дописывает их поверх старого кадра. Полный
        :meth:`set_strokes` в этом случае заново рисовал бы тысячи точек.
        """
        new = self._clean(strokes)
        if not new:
            return
        if coord_size is not None:
            if isinstance(coord_size, QSize):
                size = coord_size
            else:
                size = QSize(int(coord_size[0]), int(coord_size[1]))
            if size.width() > 1 and size.height() > 1:
                self._coord_size = size
        else:
            self._ensure_coord_size()
        self._strokes.extend(new)
        self._strokes_bbox_dirty = True
        self.update()

    def clear_strokes(self) -> None:
        if not self._strokes:
            return
        self._push_undo()
        self._strokes = []
        self._strokes_ref_bbox = None
        self._strokes_bbox_dirty = False
        self._last_point = None
        self._invalidate_stroke_overlay()
        self.update()
        self.history_changed.emit()
        self.strokes_changed.emit()

    def set_base_strokes(
        self,
        strokes: list | None,
        coord_size: tuple[int, int] | QSize | None = None,
        color: str | QColor = "#E11D48",
    ) -> None:
        self._base_strokes = self._clean(strokes)
        self._base_color = QColor(color)
        self._base_layer = None
        self._base_layer_key = None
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
        self._ghost_layer = None
        self._ghost_layer_key = None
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
    def _clean(raw) -> list[tuple]:
        """Приводит штрихи к формату 4/5 элементов, отбрасывая мусор."""
        result: list[tuple] = []
        for item in raw or []:
            try:
                values = list(item)
                if len(values) >= 5:
                    x1, y1, x2, y2 = (float(v) for v in values[:4])
                    index = int(values[4])
                    if 0 <= index < len(PEN_COLORS):
                        result.append((x1, y1, x2, y2, index))
                    else:
                        result.append((x1, y1, x2, y2))
                elif len(values) >= 4:
                    x1, y1, x2, y2 = (float(v) for v in values[:4])
                    result.append((x1, y1, x2, y2))
            except (TypeError, ValueError):
                continue
        return result

    # ---------------------------------------------------------------- history
    def _push_undo(self) -> None:
        self._undo.append(list(self._strokes))
        if len(self._undo) > UNDO_LIMIT:
            self._undo.pop(0)
        self._redo.clear()
        self.history_changed.emit()

    def _begin_gesture(self) -> None:
        if self._pending_snapshot is None:
            self._pending_snapshot = list(self._strokes)

    def _commit_gesture(self) -> None:
        if self._changed and self._pending_snapshot is not None:
            self._undo.append(self._pending_snapshot)
            if len(self._undo) > UNDO_LIMIT:
                self._undo.pop(0)
            self._redo.clear()
            self.history_changed.emit()
        self._pending_snapshot = None
        if self._changed:
            self._changed = False
            self.strokes_changed.emit()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(list(self._strokes))
        self._strokes = self._undo.pop()
        self._strokes_ref_bbox = None
        self._strokes_bbox_dirty = bool(self._strokes)
        self._last_point = None
        self._line_start = None
        self._line_end = None
        self._invalidate_stroke_overlay()
        self.update()
        self.history_changed.emit()
        self.strokes_changed.emit()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(list(self._strokes))
        self._strokes = self._redo.pop()
        self._strokes_ref_bbox = None
        self._strokes_bbox_dirty = bool(self._strokes)
        self._last_point = None
        self._line_start = None
        self._line_end = None
        self._invalidate_stroke_overlay()
        self.update()
        self.history_changed.emit()
        self.strokes_changed.emit()
        return True

    # ------------------------------------------------------------------- view
    def zoom(self) -> float:
        return self._zoom

    def reset_view(self) -> None:
        old_zoom = self._zoom
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        if abs(old_zoom - 1.0) > 1e-6:
            self._schedule_view_refresh()
        self.update()

    def view_state(self) -> tuple[float, QPointF]:
        """Текущий масштаб и сдвиг (нужно, чтобы временно сбросить вид)."""
        return self._zoom, QPointF(self._pan)

    def set_view_state(self, state: tuple[float, QPointF]) -> None:
        self._zoom, pan = state
        self._pan = QPointF(pan)
        self._clamp_pan()
        self._schedule_view_refresh()
        self.update()

    def _apply_view(self, painter: QPainter) -> None:
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        painter.translate(center + self._pan)
        painter.scale(self._zoom, self._zoom)
        painter.translate(-center)

    def _view_to_base(self, pos: QPointF) -> QPointF:
        """Экранная точка → координаты окна без учёта зума и сдвига.

        В координаты холста точка переводится отдельно, в :meth:`_to_ref`:
        там учитывается и страница, и размер холста. Если сделать это здесь,
        масштаб применится дважды и штрих уедет от курсора.
        """
        if self._zoom == 1.0 and self._pan.isNull():
            return QPointF(pos)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        return QPointF(
            center.x() + (pos.x() - center.x() - self._pan.x()) / self._zoom,
            center.y() + (pos.y() - center.y() - self._pan.y()) / self._zoom,
        )

    def _coord_map(self, coord_size: QSize) -> tuple[float, float, float, float]:
        """Координаты холста → координаты окна: ``r = c * s + o``."""
        page = self._page
        if page is not None and page.width() > 0 and page.height() > 0:
            # Страница просмотра масштабируется равномерно, как картинка:
            # иначе на широком окне она растягивалась по высоте и черновик
            # «съезжал» вниз относительно задания.
            scale = min(
                self.width() / page.width(), self.height() / page.height()
            )
            return scale, scale, -page.x() * scale, -page.y() * scale
        sx = self.width() / max(1, coord_size.width())
        sy = self.height() / max(1, coord_size.height())
        return sx, sy, 0.0, 0.0

    def _clamp_pan(self) -> None:
        """Не даёт утащить картинку целиком за пределы окна.

        Масштаб и перетаскивание свободные: картинку можно уменьшить и
        сдвинуть, а рисовать — по всему видимому полю.
        Ограничение только одно — центр картинки остаётся в окне, чтобы холст
        нельзя было потерять. При увеличении лимит растёт, иначе на большом
        масштабе не добраться до краёв задания.
        """
        limit_x = self.width() / 2.0 * max(1.0, self._zoom - 1.0)
        limit_y = self.height() / 2.0 * max(1.0, self._zoom - 1.0)
        x = min(limit_x, max(-limit_x, self._pan.x()))
        y = min(limit_y, max(-limit_y, self._pan.y()))
        if x != self._pan.x() or y != self._pan.y():
            self._pan = QPointF(x, y)

    def _zoom_at(self, pos: QPointF, factor: float) -> None:
        old = self._zoom
        new = min(MAX_ZOOM, max(MIN_ZOOM, old * factor))
        if abs(new - old) < 1e-6:
            return
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        base_x = center.x() + (pos.x() - center.x() - self._pan.x()) / old
        base_y = center.y() + (pos.y() - center.y() - self._pan.y()) / old
        self._pan = QPointF(
            pos.x() - center.x() - new * (base_x - center.x()),
            pos.y() - center.y() - new * (base_y - center.y()),
        )
        self._zoom = new
        self._clamp_pan()
        self._schedule_view_refresh()
        self.update()

    # ------------------------------------------------------------------ paint
    def _image_rect(self) -> QRectF:
        if self._pixmap is None or self._pixmap.isNull():
            return QRectF()
        coord = self._ensure_coord_size()
        if self._page is not None:
            width = self._page.width() or float(coord.width())
            height = self._page.height() or float(coord.height())
            rect = (
                QRectF(self._page_image)
                if self._page_image is not None
                else image_rect_in(width, height, self._pixmap.size(), self._compact)
            )
        else:
            # Картинка всегда лежит в координатах черновика, а не в пикселях
            # окна: иначе на окне другого размера она вставала не там, где её
            # видел ученик, и рисунок выглядел съехавшим. Исключение — старые
            # сессии с постоянной сеткой 1000×700: там рисунок записан в ней,
            # и растягивать по ней картинку нельзя.
            legacy = (
                not self._coord_auto
                and coord.width() == 1000
                and coord.height() == 700
            )
            if legacy:
                return image_rect_in(
                    self.width(), self.height(), self._pixmap.size(), self._compact
                )
            rect = image_rect_in(
                float(coord.width()),
                float(coord.height()),
                self._pixmap.size(),
                self._compact,
            )
        sx, sy, ox, oy = self._coord_map(coord)
        return QRectF(
            rect.x() * sx + ox,
            rect.y() * sy + oy,
            rect.width() * sx,
            rect.height() * sy,
        )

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

    def _display_pixmap(self, image_rect: QRectF, zoom: float = 1.0) -> QPixmap | None:
        dpr = self.devicePixelRatioF() * max(1.0, zoom)
        key = (
            max(1, round(image_rect.width() * dpr)),
            max(1, round(image_rect.height() * dpr)),
            dpr,
        )
        if self._scaled_key != key or self._scaled is None:
            if not self._view_settled and self._scaled is not None:
                # Во время серии колёсика/resize показываем прежний кадр;
                # таймер один раз закажет итоговый LANCZOS/Unsharp.
                return self._scaled
            scaled = self._scaled_pixmap(QSize(key[0], key[1]))
            if scaled is self._pixmap and dpr != 1.0:
                # Исходник отдаётся без ресайза — копия нужна, чтобы не менять
                # ему devicePixelRatio и не влиять на другие холсты.
                scaled = scaled.copy()
            scaled.setDevicePixelRatio(dpr)
            self._scaled = scaled
            self._scaled_key = key
        return self._scaled

    def _get_ref_bbox(self) -> tuple[float, float, float, float] | None:
        """Габариты штрихов в эталонных координатах за O(1) при рисовании."""
        if not self._strokes:
            self._strokes_ref_bbox = None
            self._strokes_bbox_dirty = False
            return None
        if not self._strokes_bbox_dirty and self._strokes_ref_bbox is not None:
            return self._strokes_ref_bbox
        x1 = y1 = math.inf
        x2 = y2 = -math.inf
        for stroke in self._strokes:
            sx1, sy1, sx2, sy2 = stroke[:4]
            if sx1 < x1:
                x1 = sx1
            if sx2 < x1:
                x1 = sx2
            if sx1 > x2:
                x2 = sx1
            if sx2 > x2:
                x2 = sx2
            if sy1 < y1:
                y1 = sy1
            if sy2 < y1:
                y1 = sy2
            if sy1 > y2:
                y2 = sy1
            if sy2 > y2:
                y2 = sy2
        if math.isfinite(x1) and math.isfinite(y1):
            self._strokes_ref_bbox = (x1, y1, x2, y2)
        else:
            self._strokes_ref_bbox = None
        self._strokes_bbox_dirty = False
        return self._strokes_ref_bbox

    def _overlay_rect(self, coord_size: QSize) -> QRectF:
        """Кусок окна, который должен покрывать кэш штрихов.

        Штрихи могут выходить за пределы холста: при уменьшенном масштабе
        или сдвинутой картинке ученик рисует по всему видимому полю. Поэтому
        слой расширяется по габаритам штрихов, а не только по виджету.
        Внешние границы квантуются шагом 256 px, чтобы ведение пера за краем
        холста не пересоздавало кэш QPixmap на каждый пиксель движения мыши.
        """
        rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
        bbox = self._get_ref_bbox()
        if bbox is not None:
            sx, sy, ox, oy = self._coord_map(coord_size)
            ax = bbox[0] * sx + ox
            ay = bbox[1] * sy + oy
            bx = bbox[2] * sx + ox
            by = bbox[3] * sy + oy
            tile = 256.0
            qx1 = math.floor(min(ax, bx) / tile) * tile
            qy1 = math.floor(min(ay, by) / tile) * tile
            qx2 = math.ceil(max(ax, bx) / tile) * tile
            qy2 = math.ceil(max(ay, by) / tile) * tile
            rect = rect.united(QRectF(qx1, qy1, qx2 - qx1, qy2 - qy1))
        margin = max(64.0, self.width() * 0.08, self.height() * 0.08)
        return rect.adjusted(-margin, -margin, margin, margin)

    def _stroke_overlay_for(self, coord_size: QSize) -> QPixmap:
        """Возвращает кэш штрихов, дописывая только новые точки."""
        rect = self._overlay_rect(coord_size)
        base_pixels = max(1, int(rect.width() * rect.height()))
        wanted_dpr = self.devicePixelRatioF() * max(1.0, self._zoom)
        max_dpr = math.sqrt(MAX_STROKE_OVERLAY_PIXELS / base_pixels)
        dpr = max(1.0, min(wanted_dpr, max_dpr))
        key = (
            round(rect.x(), 1),
            round(rect.y(), 1),
            round(rect.width(), 1),
            round(rect.height(), 1),
            coord_size.width(),
            coord_size.height(),
            round(dpr, 3),
            self._pen_color.rgba(),
        )
        count = len(self._strokes)
        can_reuse_transient = (
            not self._view_settled
            and self._stroke_overlay is not None
            and self._stroke_overlay_count == count
        )
        if self._stroke_overlay_key != key or self._stroke_overlay is None:
            if can_reuse_transient:
                return self._stroke_overlay
            self._invalidate_stroke_overlay()
        elif self._stroke_overlay_count > count:
            # Защита от нестандартного внешнего изменения списка.
            self._invalidate_stroke_overlay()

        if self._stroke_overlay is None:
            overlay = QPixmap(
                max(1, round(rect.width() * dpr)),
                max(1, round(rect.height() * dpr)),
            )
            overlay.setDevicePixelRatio(dpr)
            overlay.fill(Qt.transparent)
            self._stroke_overlay = overlay
            self._stroke_overlay_key = key
            self._stroke_overlay_rect = QRectF(rect)
            self._stroke_overlay_count = 0

        if self._stroke_overlay_count < count:
            painter = QPainter(self._stroke_overlay)
            painter.setRenderHint(QPainter.Antialiasing, True)
            self._draw_layer(
                painter,
                self._strokes[self._stroke_overlay_count :],
                coord_size,
                self._pen_color,
                offset=rect.topLeft(),
            )
            painter.end()
            self._stroke_overlay_count = count
        return self._stroke_overlay

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        # В режиме черновика всё поле слегка подкрашено: так видно, что
        # рисовать можно не только по картинке, а по всему видимому полю.
        highlight = self._drawing_enabled and self._field_style
        field_color = QColor(FIELD_COLOR) if highlight else QColor("#FFFFFF")
        p.fillRect(self.rect(), field_color)

        has_image = (
            self._pixmap is not None
            and not self._pixmap.isNull()
            and not self._image_rect().isEmpty()
        )
        if not has_image:
            p.setPen(QColor(Theme.TEXT_MUTED))
            font = p.font()
            font.setPointSize(13)
            p.setFont(font)
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self._placeholder)

        p.save()
        self._apply_view(p)

        if has_image:
            image_rect = self._image_rect()
            # Белая подложка: картинка задания должна оставаться на белом,
            # даже если поле вокруг неё подкрашено.
            p.fillRect(image_rect, QColor("#FFFFFF"))
            displayed = self._display_pixmap(image_rect, self._zoom)
            if displayed is not None and not displayed.isNull():
                p.drawPixmap(image_rect.topLeft(), displayed)
            if highlight:
                pen = QPen(QColor(IMAGE_BORDER), 1)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawRect(image_rect.adjusted(-0.5, -0.5, 0.5, 0.5))

        if self._ghost_visible and self._ghost_strokes:
            coord = self._ghost_coord_size or self._coord_size or self._current_size()
            layer = self._layer_pixmap(
                self._ghost_strokes,
                coord,
                self._ghost_color,
                False,
                "_ghost_layer_key",
                "_ghost_layer",
            )
            if layer is not None:
                page = self._layer_page(coord)
                p.drawPixmap(
                    self._layer_target(page, coord).topLeft(), layer
                )
        if self._base_visible and self._base_strokes:
            coord = self._base_coord_size or self._coord_size or self._current_size()
            layer = self._layer_pixmap(
                self._base_strokes,
                coord,
                self._base_color,
                True,
                "_base_layer_key",
                "_base_layer",
            )
            if layer is not None:
                page = self._layer_page(coord)
                p.drawPixmap(
                    self._layer_target(page, coord).topLeft(), layer
                )
        if self._strokes and self._editable_visible:
            overlay = self._stroke_overlay_for(
                self._coord_size or self._current_size()
            )
            origin = self._stroke_overlay_rect
            p.drawPixmap(origin.topLeft() if origin is not None else QPointF(0.0, 0.0), overlay)

        self._draw_preview(p)
        p.restore()
        p.end()

    def _stroke_color(self, stroke: tuple, fallback: QColor) -> QColor:
        if len(stroke) >= 5:
            try:
                index = int(stroke[4])
                if 0 <= index < len(PEN_COLORS):
                    return QColor(PEN_COLORS[index])
            except (TypeError, ValueError):
                pass
        return fallback

    def _layer_page(self, coord_size: QSize) -> QRectF:
        """Страница, в координатах которой лежат слои черновика."""
        page = self._page
        if page is not None and page.width() > 0 and page.height() > 0:
            return page
        return QRectF(
            0.0,
            0.0,
            float(max(1, coord_size.width())),
            float(max(1, coord_size.height())),
        )

    def _layer_target(self, page: QRectF, coord_size: QSize) -> QRectF:
        sx, sy, ox, oy = self._coord_map(coord_size)
        return QRectF(
            page.x() * sx + ox,
            page.y() * sy + oy,
            page.width() * sx,
            page.height() * sy,
        )

    def _layer_pixmap(
        self,
        strokes,
        coord_size: QSize,
        color: QColor,
        use_stroke_colors: bool,
        key_attr: str,
        pixmap_attr: str,
    ) -> QPixmap | None:
        """Готовый слой черновика: все точки один раз, дальше — один blit.

        Слой рисуется сразу в пикселях экрана, поэтому при отрисовке кадра
        он просто копируется 1:1 без дорогого сглаженного масштабирования.
        Тысячи штрихов ученика перерисовываются только при смене размера
        панели или страницы.
        """
        page = self._layer_page(coord_size)
        if page.isEmpty() or not strokes:
            return None
        target = self._layer_target(page, coord_size)
        if target.isEmpty():
            return None
        dpr = max(1.0, self.devicePixelRatioF())
        key = (
            round(page.x(), 1),
            round(page.y(), 1),
            round(page.width(), 1),
            round(page.height(), 1),
            round(target.x(), 1),
            round(target.y(), 1),
            round(target.width(), 1),
            round(target.height(), 1),
            round(dpr, 3),
            len(strokes),
            color.rgba(),
            bool(use_stroke_colors),
        )
        cached = getattr(self, pixmap_attr)
        if getattr(self, key_attr) == key and cached is not None:
            return cached

        width = max(1, int(round(target.width() * dpr)))
        height = max(1, int(round(target.height() * dpr)))
        layer = QPixmap(width, height)
        layer.fill(Qt.transparent)
        painter = QPainter(layer)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.scale(width / page.width(), height / page.height())
        painter.translate(-page.x(), -page.y())
        painter.setPen(Qt.NoPen)
        for stroke in strokes:
            x1, y1, x2, y2 = stroke[:4]
            painter.setBrush(
                self._stroke_color(stroke, color) if use_stroke_colors else color
            )
            painter.drawEllipse(
                QRectF(
                    min(x1, x2),
                    min(y1, y2),
                    max(1.0, abs(x2 - x1)),
                    max(1.0, abs(y2 - y1)),
                )
            )
        painter.end()
        layer.setDevicePixelRatio(dpr)
        setattr(self, key_attr, key)
        setattr(self, pixmap_attr, layer)
        return layer

    def _draw_layer(
        self,
        p: QPainter,
        strokes,
        coord_size: QSize,
        color: QColor,
        use_stroke_colors: bool = True,
        offset: QPointF | None = None,
    ) -> None:
        if coord_size.width() <= 0 or coord_size.height() <= 0:
            return
        sx, sy, ox, oy = self._coord_map(coord_size)
        if offset is not None:
            ox -= offset.x()
            oy -= offset.y()
        p.setPen(Qt.NoPen)
        for stroke in strokes:
            x1, y1, x2, y2 = stroke[:4]
            p.setBrush(self._stroke_color(stroke, color) if use_stroke_colors else color)
            rx1, ry1 = x1 * sx + ox, y1 * sy + oy
            rx2, ry2 = x2 * sx + ox, y2 * sy + oy
            w = max(1.0, abs(rx2 - rx1))
            h = max(1.0, abs(ry2 - ry1))
            p.drawEllipse(QRectF(min(rx1, rx2), min(ry1, ry2), w, h))

    def _draw_preview(self, p: QPainter) -> None:
        if self._line_start is None or self._line_end is None:
            return
        pen = QPen(QColor(self._pen_color), max(1.0, self._pen_width), Qt.DashLine)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        start, end = self._line_start, self._line_end
        if self._tool == "line":
            p.drawLine(start, end)
        elif self._tool == "rect":
            p.drawRect(QRectF(start, end).normalized())
        elif self._tool == "ellipse":
            p.drawEllipse(QRectF(start, end).normalized())
        elif self._tool == "arrow":
            p.drawLine(start, end)
            for tip in self._arrow_head_points(start, end):
                p.drawLine(end, tip)

    @staticmethod
    def _arrow_head_points(start: QPointF, end: QPointF) -> list[QPointF]:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return []
        head = min(length * 0.25, max(8.0, length * 0.15))
        angle = math.atan2(dy, dx)
        return [
            QPointF(
                end.x() + math.cos(angle + delta) * head,
                end.y() + math.sin(angle + delta) * head,
            )
            for delta in (math.pi * 5 / 6, -math.pi * 5 / 6)
        ]

    # ------------------------------------------------------------------ input
    def _to_ref(self, pos: QPointF) -> QPointF:
        size = self._ensure_coord_size()
        sx, sy, ox, oy = self._coord_map(size)
        sx = sx if abs(sx) > 1e-9 else 1.0
        sy = sy if abs(sy) > 1e-9 else 1.0
        return QPointF((pos.x() - ox) / sx, (pos.y() - oy) / sy)

    def _ref_half_size(self) -> tuple[float, float]:
        size = self._ensure_coord_size()
        zoom = max(1e-6, self._zoom)
        half = max(0.75, self._pen_width / 2.0)
        sx, sy, _ox, _oy = self._coord_map(size)
        sx = sx if abs(sx) > 1e-9 else 1.0
        sy = sy if abs(sy) > 1e-9 else 1.0
        return (max(0.75, half / sx / zoom), max(0.75, half / sy / zoom))

    def _append_ref_dot(self, ref: QPointF) -> None:
        rx, ry = self._ref_half_size()
        x1 = ref.x() - rx
        y1 = ref.y() - ry
        x2 = ref.x() + rx
        y2 = ref.y() + ry
        rect = (x1, y1, x2, y2)
        if self._pen_index is None:
            self._strokes.append(rect)
        else:
            self._strokes.append((*rect, self._pen_index))
        if not self._strokes_bbox_dirty:
            prev = self._strokes_ref_bbox
            if prev is None:
                self._strokes_ref_bbox = (x1, y1, x2, y2)
            else:
                self._strokes_ref_bbox = (
                    x1 if x1 < prev[0] else prev[0],
                    y1 if y1 < prev[1] else prev[1],
                    x2 if x2 > prev[2] else prev[2],
                    y2 if y2 > prev[3] else prev[3],
                )

    def _add_dot(self, pos: QPointF) -> None:
        self._append_ref_dot(self._to_ref(pos))

    def _add_line_ref(self, start: QPointF, end: QPointF, step: float = FREEHAND_STEP) -> None:
        distance = math.hypot(end.x() - start.x(), end.y() - start.y())
        count = max(1, int(distance / max(0.5, step)))
        for i in range(1, count + 1):
            t = i / count
            self._append_ref_dot(
                QPointF(
                    start.x() + (end.x() - start.x()) * t,
                    start.y() + (end.y() - start.y()) * t,
                )
            )

    def _add_line(self, start: QPointF, end: QPointF) -> None:
        self._add_line_ref(self._to_ref(start), self._to_ref(end))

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

    @staticmethod
    def _snap_shape(start: QPointF, end: QPointF, modifiers) -> QPointF:
        """Shift делает прямоугольник квадратом, а окружность — кругом."""
        if not (modifiers & Qt.ShiftModifier):
            return end
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        size = max(abs(dx), abs(dy))
        return QPointF(
            start.x() + math.copysign(size, dx or 1.0),
            start.y() + math.copysign(size, dy or 1.0),
        )

    def _rasterize_shape(self, tool: str, start: QPointF, end: QPointF) -> None:
        s = self._to_ref(start)
        e = self._to_ref(end)
        if tool == "rect":
            corners = [
                (s.x(), s.y()),
                (e.x(), s.y()),
                (e.x(), e.y()),
                (s.x(), e.y()),
                (s.x(), s.y()),
            ]
            for first, second in zip(corners, corners[1:]):
                self._add_line_ref(
                    QPointF(first[0], first[1]), QPointF(second[0], second[1]), SHAPE_STEP
                )
        elif tool == "ellipse":
            cx = (s.x() + e.x()) / 2.0
            cy = (s.y() + e.y()) / 2.0
            rx = abs(e.x() - s.x()) / 2.0
            ry = abs(e.y() - s.y()) / 2.0
            if rx < 0.5 or ry < 0.5:
                return
            perimeter = math.pi * (
                3 * (rx + ry) - math.sqrt((3 * rx + ry) * (rx + 3 * ry))
            )
            steps = max(24, min(1600, int(perimeter / SHAPE_STEP)))
            for i in range(steps + 1):
                angle = 2 * math.pi * i / steps
                self._append_ref_dot(
                    QPointF(cx + rx * math.cos(angle), cy + ry * math.sin(angle))
                )
        elif tool == "arrow":
            self._add_line_ref(s, e, SHAPE_STEP)
            for tip in self._arrow_head_points(s, e):
                self._add_line_ref(e, tip, SHAPE_STEP)

    def _base_to_screen(self, point: QPointF) -> QPointF:
        """Точка в координатах холста → точка виджета."""
        page = self._page
        if page is not None and page.width() > 0 and page.height() > 0:
            scale = min(
                self.width() / page.width(), self.height() / page.height()
            )
            x = (point.x() - page.x()) * scale
            y = (point.y() - page.y()) * scale
        else:
            sx, sy, ox, oy = self._coord_map(self._ensure_coord_size())
            x = point.x() * sx + ox
            y = point.y() * sy + oy
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        return QPointF(
            center.x() + (x - center.x()) * self._zoom + self._pan.x(),
            center.y() + (y - center.y()) * self._zoom + self._pan.y(),
        )

    def _base_view_to_screen(self, point: QPointF) -> QPointF:
        """Точка окна (после :meth:`_view_to_base`) → точка виджета."""
        if self._zoom == 1.0 and self._pan.isNull():
            return QPointF(point)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        return QPointF(
            center.x() + (point.x() - center.x()) * self._zoom + self._pan.x(),
            center.y() + (point.y() - center.y()) * self._zoom + self._pan.y(),
        )

    def _update_stroke_segment(self, first: QPointF, second: QPointF) -> None:
        """Перерисовывает только место нового штриха, а не весь холст.

        Полная перерисовка каждый раз заново растягивала картинку задания и
        тормозила перо на слабых компьютерах.
        """
        a = self._base_view_to_screen(first)
        b = self._base_view_to_screen(second)
        pad = 12.0 + self._pen_width * 2.0 * max(1.0, self._zoom)
        rect = QRectF(
            min(a.x(), b.x()) - pad,
            min(a.y(), b.y()) - pad,
            abs(a.x() - b.x()) + 2 * pad,
            abs(a.y() - b.y()) + 2 * pad,
        )
        self.update(rect.toAlignedRect())

    def _erase_at(self, pos: QPointF) -> bool:
        if not self._strokes:
            return False
        size = self._ensure_coord_size()
        zoom = max(1e-6, self._zoom)
        sx, sy, _ox, _oy = self._coord_map(size)
        sx = sx if abs(sx) > 1e-9 else 1.0
        sy = sy if abs(sy) > 1e-9 else 1.0
        rx = 15.0 / sx / zoom
        ry = 15.0 / sy / zoom
        ref = self._to_ref(pos)
        kept = []
        erased = False
        for stroke in self._strokes:
            x1, y1, x2, y2 = stroke[:4]
            dx = ((x1 + x2) / 2.0 - ref.x()) / max(1e-6, rx)
            dy = ((y1 + y2) / 2.0 - ref.y()) / max(1e-6, ry)
            if dx * dx + dy * dy <= 1.0:
                erased = True
                continue
            kept.append(stroke)
        if erased:
            self._strokes = kept
            self._strokes_ref_bbox = None
            self._strokes_bbox_dirty = bool(kept)
            self._changed = True
            self._invalidate_stroke_overlay()
            self.update()
        return erased

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_origin = event.position() - self._pan
            self._refresh_cursor()
            return
        if event.button() == Qt.LeftButton:
            # Клик распознаём и без рисования: картинку можно открыть
            # «решить вместе», даже когда черновик скрыт.
            self._press_screen = event.position()
            self._press_moved = False
            self._press_stroke_count = len(self._strokes)
        else:
            self._press_screen = None
        if not self._drawing_enabled:
            return super().mousePressEvent(event)

        pos = self._view_to_base(event.position())
        if event.button() == Qt.LeftButton:
            if self._tool in {"line"} | SHAPE_TOOLS:
                self._begin_gesture()
                self._line_start = pos
                self._line_end = pos
                self.update()
                return
            if self._tool == "eraser":
                self._begin_gesture()
                self._erasing = True
                self._erase_at(pos)
                return
            self._begin_gesture()
            self._last_point = pos
            self._add_dot(pos)
            self._changed = True
            self._update_stroke_segment(pos, pos)
        elif event.button() == Qt.RightButton:
            self._begin_gesture()
            self._erasing = True
            self._erase_at(pos)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._panning:
            self._pan = event.position() - self._pan_origin
            self._clamp_pan()
            self.update()
            return
        if self._press_screen is not None and not self._press_moved:
            if math.hypot(
                event.position().x() - self._press_screen.x(),
                event.position().y() - self._press_screen.y(),
            ) > 4.0:
                self._press_moved = True
        if not self._drawing_enabled:
            return super().mouseMoveEvent(event)
        pos = self._view_to_base(event.position())

        if self._tool == "line":
            if self._line_start is not None:
                self._line_end = self._snap_angle(
                    self._line_start, pos, event.modifiers()
                )
                self.update()
            return

        if self._tool in SHAPE_TOOLS:
            if self._line_start is not None:
                self._line_end = self._snap_shape(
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
                self._update_stroke_segment(smooth, smooth)
            else:
                self._add_line(self._last_point, smooth)
                self._update_stroke_segment(self._last_point, smooth)
                self._last_point = smooth
            self._changed = True
        elif event.buttons() & Qt.RightButton:
            self._erase_at(pos)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MiddleButton and self._panning:
            self._panning = False
            self._refresh_cursor()
            return

        # Короткий клик без движения — это не штрих, а команда «открыть
        # задание»: точку, добавленную при нажатии, убираем.
        was_click = False
        if (
            event.button() == Qt.LeftButton
            and self._press_screen is not None
            and not self._press_moved
            and (not self._drawing_enabled or self._tool == "pen")
        ):
            was_click = True
            if self._drawing_enabled:
                if len(self._strokes) > self._press_stroke_count:
                    del self._strokes[self._press_stroke_count:]
                self._strokes_ref_bbox = None
                self._strokes_bbox_dirty = bool(self._strokes)
                self._invalidate_stroke_overlay()
                self._changed = False
        self._press_screen = None
        self._press_moved = False

        if self._drawing_enabled and self._line_start is not None:
            end = (
                self._line_end
                if self._line_end is not None
                else self._view_to_base(event.position())
            )
            if self._tool == "line":
                end = self._snap_angle(self._line_start, end, event.modifiers())
                self._add_line(self._line_start, end)
            elif self._tool in SHAPE_TOOLS:
                end = self._snap_shape(self._line_start, end, event.modifiers())
                self._rasterize_shape(self._tool, self._line_start, end)
            self._line_start = None
            self._line_end = None
            self._changed = True
            self.update()

        if (
            not was_click
            and self._drawing_enabled
            and self._tool == "pen"
            and self._last_point is not None
        ):
            # Дотягиваем штрих до точки отпускания, чтобы не терять хвост.
            self._add_line(self._last_point, self._view_to_base(event.position()))
            self.update()

        self._last_point = None
        self._erasing = False
        self._commit_gesture()
        if was_click:
            self.update()
            self.clicked.emit()
            return
        if self._drawing_enabled:
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        # Колесо мыши масштабирует холст (как в 4.1.30 и раньше).
        delta = event.angleDelta().y()
        if delta == 0:
            return super().wheelEvent(event)
        factor = ZOOM_STEP if delta > 0 else 1.0 / ZOOM_STEP
        self._zoom_at(event.position(), factor)
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.Undo):
            self.undo()
            event.accept()
            return
        if event.matches(QKeySequence.Redo):
            self.redo()
            event.accept()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._last_point = None
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        if (
            self._coord_auto
            and not self._strokes
            and not self._base_strokes
            and event.size().width() > 1
            and event.size().height() > 1
        ):
            # Пока ученик ничего не нарисовал, координаты рисунка — это холст:
            # так черновик в просмотре совпадёт с экраном один в один.
            self._set_coord_size(QSize(event.size()))
        self._ensure_coord_size()
        self._clamp_pan()
        if event.size() != event.oldSize() and self._scaled is not None:
            self._schedule_view_refresh()
        else:
            self._invalidate_stroke_overlay()
        super().resizeEvent(event)
