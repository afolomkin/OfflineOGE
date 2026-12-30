"""«Решить вместе с классом»: доска учителя на экранах учеников.

Учитель открывает окно из «Монитора класса», выбирает задание и пишет на
общем холсте. Ученики видят ту же страницу с теми же штрихами: в обычном
режиме — окном поверх рабочего стола, а по кнопке «Замри» — во весь экран
с блокировкой ввода, пока идёт объяснение.

Модуль содержит сторону ученика (:class:`StudentBoardWindow`) и общие
помощники. Окно учителя живёт в :mod:`app.ui_qt.admin.class_broadcast`.
Страница доски — это обычная система координат ``TaskCanvas``, поэтому
картинка и рисунок на компьютере учителя и на экранах учеников совпадают.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QBuffer, QIODevice, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.testing.canvas import TaskCanvas, image_rect_in
from app.ui_qt.theme import Theme

#: Максимальный размер картинки задания в одном пакете. Пакет целиком
#: ограничен 2 МБ (``online_assist.MAX_PACKET_BYTES``), заголовок и
#: шифрование тоже занимают место, поэтому оставляем запас.
MAX_IMAGE_BYTES = 1_400_000

#: Длинная сторона страницы доски в координатах рисунка. Так штрихи с
#: любого монитора выглядят одинаково крупно, а координаты остаются
#: компактными для передачи по сети.
MAX_PAGE_SIDE = 1400

#: Защита от хулиганского пакета: больше этого числа штрихов не рисуем.
MAX_BOARD_STROKES = 8000

#: Сколько точек может быть в одном штрихе (по факту у нас точки-эллипсы).
MAX_POINTS = 4000


def task_number_for_path(image_path: object) -> int:
    """Номер задания из логического пути ``7/7_1.jpg`` (0 — не разобрать)."""
    text = str(image_path or "").strip().replace("\\", "/")
    if not text:
        return 0
    head = text.split("/", 1)[0]
    return int(head) if head.isdigit() else 0


def task_short_name(image_path: object) -> str:
    """Короткое имя файла задания без каталога."""
    text = str(image_path or "").strip().replace("\\", "/")
    return text.rsplit("/", 1)[-1] if text else ""


def page_for_image(image_size: QSize) -> tuple[QRectF, QRectF]:
    """Страница доски и место картинки в её координатах.

    Страница повторяет пропорции задания и укладывается в
    :data:`MAX_PAGE_SIDE`, чтобы координаты штрихов не разрастались.
    """
    width = max(1, int(image_size.width()))
    height = max(1, int(image_size.height()))
    scale = MAX_PAGE_SIDE / float(max(width, height))
    page_w = max(320, int(round(width * scale)))
    page_h = max(240, int(round(height * scale)))
    page = QRectF(0.0, 0.0, float(page_w), float(page_h))
    rect = image_rect_in(page_w, page_h, image_size, compact=False)
    return page, rect


def parse_board_page(raw: object, image_size: QSize | None = None) -> QRectF:
    """Проверяет присланный размер страницы; при ошибке берёт размер картинки."""
    try:
        width = float(raw[0])
        height = float(raw[1])
    except (TypeError, ValueError, IndexError):
        width = height = 0.0
    if width < 32.0 or height < 32.0 or width != width or height != height:
        if image_size is not None and not image_size.isEmpty():
            return QRectF(0.0, 0.0, float(image_size.width()), float(image_size.height()))
        return QRectF(0.0, 0.0, 1000.0, 700.0)
    return QRectF(0.0, 0.0, min(20000.0, width), min(20000.0, height))


def parse_board_rect(raw: object, page: QRectF, image_size: QSize | None = None) -> QRectF:
    """Прямоугольник картинки внутри страницы (уже в координатах страницы)."""
    try:
        x = float(raw[0])
        y = float(raw[1])
        width = float(raw[2])
        height = float(raw[3])
    except (TypeError, ValueError, IndexError):
        width = height = 0.0
        x = y = 0.0
    if width < 2.0 or height < 2.0 or page.isEmpty():
        if image_size is not None and not image_size.isEmpty():
            return image_rect_in(
                page.width(), page.height(), image_size, compact=False
            )
        return QRectF(page)
    return QRectF(x, y, width, height)


def clean_board_strokes(raw: object) -> list[tuple]:
    """Штрихи доски: только числа, разумные границы и не больше лимита."""
    if not isinstance(raw, (list, tuple)):
        return []
    result: list[tuple] = []
    for item in raw[:MAX_BOARD_STROKES]:
        if not isinstance(item, (list, tuple)) or len(item) < 4:
            continue
        try:
            x1 = float(item[0])
            y1 = float(item[1])
            x2 = float(item[2])
            y2 = float(item[3])
        except (TypeError, ValueError):
            continue
        if any(
            not math.isfinite(value) or abs(value) > 100000.0
            for value in (x1, y1, x2, y2)
        ):
            continue
        if len(item) >= 5:
            try:
                index = int(item[4])
            except (TypeError, ValueError):
                index = 0
            result.append((x1, y1, x2, y2, max(0, min(4, index))))
        else:
            result.append((x1, y1, x2, y2))
    return result


def strokes_meta(strokes: object) -> list[list[int]]:
    """Штрихи для сети: целые координаты, чтобы пакеты не разрастались."""
    result: list[list[int]] = []
    for stroke in strokes or ():
        try:
            item = [
                int(round(float(stroke[0]))),
                int(round(float(stroke[1]))),
                int(round(float(stroke[2]))),
                int(round(float(stroke[3]))),
            ]
        except (TypeError, ValueError, IndexError):
            continue
        if len(stroke) >= 5:
            try:
                item.append(max(0, min(4, int(stroke[4]))))
            except (TypeError, ValueError):
                pass
        result.append(item)
    return result


def image_payload(path: str, pixmap: QPixmap | None = None) -> bytes:
    """Байты картинки задания для первого пакета показа.

    Небольшие файлы уходят как есть (качество не теряется). Крупные —
    сжимаются в JPEG, чтобы уложиться в ограничение одного пакета.
    """
    raw = b""
    if path:
        try:
            with open(path, "rb") as stream:
                raw = stream.read()
        except OSError:
            raw = b""
    if raw and len(raw) <= MAX_IMAGE_BYTES:
        return raw

    image = QImage()
    if pixmap is not None and not pixmap.isNull():
        image = pixmap.toImage()
    elif path:
        image = QImage(path)
    if image.isNull():
        return b""
    if max(image.width(), image.height()) > 1800:
        image = image.scaled(
            1800, 1800, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
    if image.hasAlphaChannel():
        # JPEG не умеет прозрачность: без белой подложки фон задания станет
        # чёрным, и ученики увидят не ту страницу, что учитель.
        flat = QImage(image.size(), QImage.Format_RGB32)
        flat.fill(QColor("#FFFFFF"))
        painter = QPainter(flat)
        painter.drawImage(0, 0, image)
        painter.end()
        image = flat
    for quality in (88, 78, 68):
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        try:
            ok = image.save(buffer, "JPEG", int(quality))
            data = bytes(buffer.data()) if ok else b""
        finally:
            buffer.close()
        if data and len(data) <= MAX_IMAGE_BYTES:
            return data
    return data if "data" in locals() else b""


class BoardStage(QWidget):
    """Тёмная сцена, внутри которой холст держит пропорции страницы."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(280, 200)
        self._aspect = 1000.0 / 700.0
        self.canvas = TaskCanvas(self)
        self.canvas.setMinimumSize(1, 1)
        self.setMouseTracking(False)

    def set_aspect(self, width: float, height: float) -> None:
        try:
            aspect = float(width) / float(height)
        except (TypeError, ValueError, ZeroDivisionError):
            aspect = 1000.0 / 700.0
        if not math.isfinite(aspect) or aspect <= 0.05:
            aspect = 1000.0 / 700.0
        self._aspect = aspect
        self._layout_canvas()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_canvas()

    def _layout_canvas(self) -> None:
        rect = self.rect()
        if rect.isEmpty():
            return
        if rect.width() / max(1, rect.height()) > self._aspect:
            height = rect.height()
            width = int(round(height * self._aspect))
        else:
            width = rect.width()
            height = int(round(width / self._aspect))
        width = max(1, min(rect.width(), width))
        height = max(1, min(rect.height(), height))
        x = (rect.width() - width) // 2
        y = (rect.height() - height) // 2
        self.canvas.setGeometry(QRect(x, y, width, height))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0B1220"))


def _screen_rect() -> QRect:
    screen = QGuiApplication.primaryScreen()
    return QRect(screen.geometry()) if screen is not None else QRect()


def _available_rect() -> QRect:
    screen = QGuiApplication.primaryScreen()
    return (
        QRect(screen.availableGeometry())
        if screen is not None
        else QRect(0, 0, 1280, 720)
    )


class StudentBoardWindow(QWidget):
    """Окно ученика: доска учителя и режим «Замри» на весь экран."""

    RAISE_INTERVAL_MS = 1400

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("Решить вместе с классом")
        self.setObjectName("studentBoardWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "QWidget#studentBoardWindow { background-color: #0B1220; }"
        )
        self._active = False
        self._frozen = False
        self._task_num = 0
        self._title_text = ""
        self._page = QRectF(0.0, 0.0, 1000.0, 700.0)
        self._image_rect = QRectF()
        self._pixmap = QPixmap()

        self._build_ui()
        self._raise_timer = QTimer(self)
        self._raise_timer.setInterval(self.RAISE_INTERVAL_MS)
        self._raise_timer.timeout.connect(self._keep_on_top)
        self._apply_flags()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = QFrame()
        self.header.setObjectName("studentBoardHeader")
        self.header.setFixedHeight(56)
        hl = QHBoxLayout(self.header)
        hl.setContentsMargins(18, 0, 18, 0)
        hl.setSpacing(12)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(1)
        self.title_label = QLabel("Решить вместе с классом")
        self.title_label.setStyleSheet(
            "font-size: 16px; font-weight: 700; color: #FFFFFF;"
            "background: transparent;"
        )
        titles.addWidget(self.title_label)
        self.subtitle_label = QLabel("")
        self.subtitle_label.setStyleSheet(
            "font-size: 11px; color: #CBD5E1; background: transparent;"
        )
        titles.addWidget(self.subtitle_label)
        hl.addLayout(titles, 1)
        self.chip_label = QLabel("")
        self.chip_label.setAlignment(Qt.AlignCenter)
        self.chip_label.setMinimumHeight(26)
        hl.addWidget(self.chip_label)
        root.addWidget(self.header)

        self.stage = BoardStage()
        root.addWidget(self.stage, 1)
        self.canvas = self.stage.canvas
        self.canvas.set_drawing_enabled(False)
        self.canvas.set_field_style(False)

    # -------------------------------------------------------------- content
    def show_board(
        self,
        image_bytes: bytes,
        page: object,
        image_rect: object,
        task_num: object,
        title: object,
        strokes: object,
        frozen: bool,
    ) -> None:
        """Полное состояние доски: новое задание, картинка и все штрихи."""
        pixmap = QPixmap()
        if image_bytes:
            pixmap.loadFromData(bytes(image_bytes))
        if not pixmap.isNull():
            self._pixmap = pixmap
        image_size = self._pixmap.size() if not self._pixmap.isNull() else None
        self._page = parse_board_page(page, image_size)
        self._image_rect = parse_board_rect(image_rect, self._page, image_size)
        try:
            self._task_num = int(task_num or 0)
        except (TypeError, ValueError):
            self._task_num = 0
        self._title_text = str(title or "").strip()
        coord = (int(self._page.width()), int(self._page.height()))
        self.canvas.set_pixmap(
            self._pixmap if not self._pixmap.isNull() else None, compact=False
        )
        self.canvas.set_page(self._page, self._image_rect)
        self.canvas.set_strokes(clean_board_strokes(strokes), coord)
        self.canvas.set_drawing_enabled(False)
        self.canvas.set_field_style(False)
        self.stage.set_aspect(self._page.width(), self._page.height())
        self._active = True
        self._frozen = bool(frozen)
        self._apply_flags()
        self._refresh_header()
        self._show_now()

    def apply_update(
        self,
        strokes: object,
        *,
        base_count: object = None,
        append: bool = False,
        frozen: object = None,
    ) -> bool:
        """Штрихи, пришедшие после полного показа, и/или режим «Замри».

        Возвращает ``True``, если хвост не удалось дописать (разошёлся счёт
        штрихов): тогда ученик просит у учителя полное состояние доски.
        """
        need_full = False
        if not self._active:
            return False
        if strokes is not None:
            cleaned = clean_board_strokes(strokes)
            coord = (int(self._page.width()), int(self._page.height()))
            if append:
                try:
                    base = int(base_count) if base_count is not None else -1
                except (TypeError, ValueError):
                    base = -1
                if base >= 0 and len(self.canvas.strokes()) == base and cleaned:
                    self.canvas.append_strokes(cleaned, coord)
                elif cleaned:
                    # Хвост пришёл, но счёт разошёлся: дописывать его нельзя —
                    # на доске осталась бы дырка. Просим полное состояние.
                    need_full = True
            else:
                self.canvas.set_strokes(cleaned, coord)
        if frozen is not None:
            self.set_frozen(bool(frozen))
        return need_full

    def set_frozen(self, frozen: bool) -> None:
        """«Замри»: полный экран поверх всех окон вместо окна-подсказки."""
        frozen = bool(frozen)
        if not self._active:
            self._frozen = frozen
            return
        if frozen == self._frozen and self.isVisible():
            return
        self._frozen = frozen
        self._apply_flags()
        self._refresh_header()
        self._show_now()

    def dismiss(self) -> None:
        """Учитель выключил показ или связь пропала: убираем доску."""
        self._active = False
        self._frozen = False
        self._raise_timer.stop()
        self.hide()

    # --------------------------------------------------------------- window
    def _apply_flags(self) -> None:
        flags = (
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.NoDropShadowWindowHint
        )
        if not self._frozen:
            # В обычном режиме доска не мешает работать: клики проходят
            # сквозь неё, окно не забирает фокус и клавиатуру.
            flags |= Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        # Атрибут прозрачности для мыши ставим только после пересоздания окна:
        # если он включён в момент setWindowFlags, Qt сохраняет у окна флаг
        # WindowTransparentForInput, и «Замри» перестаёт блокировать клики.
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not self._frozen)
        self.setAttribute(Qt.WA_ShowWithoutActivating, not self._frozen)

    def _show_now(self) -> None:
        if not self._active:
            return
        if self._frozen:
            rect = _screen_rect()
            if not rect.isEmpty():
                self.setGeometry(rect)
            self.showFullScreen()
            self.raise_()
            self.activateWindow()
            self.setFocus(Qt.OtherFocusReason)
        else:
            self._place_windowed()
            self.show()
            self.raise_()
        self._raise_timer.start()

    def _place_windowed(self) -> None:
        avail = _available_rect()
        page = self._page
        aspect = page.width() / max(1.0, page.height())
        height = int(avail.height() * 0.82)
        width = int(round(height * aspect))
        max_width = int(avail.width() * 0.86)
        if width > max_width:
            width = max_width
            height = int(round(width / aspect))
        width = max(360, min(avail.width(), width))
        height = max(260, min(avail.height(), height))
        x = avail.x() + (avail.width() - width) // 2
        y = avail.y() + (avail.height() - height) // 2
        self.setGeometry(x, y, width, height)

    def _keep_on_top(self) -> None:
        if not self._active or not self.isVisible():
            return
        if self._frozen:
            rect = _screen_rect()
            if not rect.isEmpty() and self.geometry() != rect:
                self.setGeometry(rect)
            self.raise_()
        else:
            self.raise_()

    def _refresh_header(self) -> None:
        task = f"Задание №{self._task_num}" if self._task_num else "Задание"
        if self._frozen:
            self.header.setStyleSheet(
                "QFrame#studentBoardHeader { background-color: #991B1B;"
                " border-bottom: 1px solid #7F1D1D; }"
            )
            self.title_label.setText("Идёт объяснение · экран заблокирован")
            self.subtitle_label.setText(
                "Смотрите на доску. Управление компьютером приостановлено."
            )
            self.chip_label.setText("ЗАМРИ")
            self.chip_label.setStyleSheet(
                "padding: 3px 12px; border-radius: 10px; font-size: 11px;"
                " font-weight: 800; background: #FEE2E2; color: #991B1B;"
            )
        else:
            self.header.setStyleSheet(
                "QFrame#studentBoardHeader { background-color: #0F172A;"
                " border-bottom: 1px solid #1E293B; }"
            )
            title = self._title_text or f"Решить вместе · {task}"
            self.title_label.setText(title)
            self.subtitle_label.setText(
                "Доска учителя. Можно продолжать работу — доска не блокирует экран."
            )
            self.chip_label.setText("ПОКАЗ")
            self.chip_label.setStyleSheet(
                "padding: 3px 12px; border-radius: 10px; font-size: 11px;"
                " font-weight: 800; background: #1E3A8A; color: #DBEAFE;"
            )

    # --------------------------------------------------------------- events
    def closeEvent(self, event) -> None:  # noqa: N802
        # Доску закрывает только учитель (или выход из программы). Пока идёт
        # показ, системное закрытие и Alt+F4 не должны её убрать.
        if self._active:
            event.ignore()
            return
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        event.accept()


__all__ = [
    "BoardStage",
    "MAX_BOARD_STROKES",
    "MAX_IMAGE_BYTES",
    "StudentBoardWindow",
    "clean_board_strokes",
    "image_payload",
    "page_for_image",
    "parse_board_page",
    "parse_board_rect",
    "strokes_meta",
    "task_number_for_path",
    "task_short_name",
]
