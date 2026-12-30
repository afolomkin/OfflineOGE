"""«Монитор класса»: окно учителя с сеткой экранов всех учеников.

Аналог Veyon для локальной сети:

* окно поднимает :class:`LanMonitorServer` на компьютере учителя и кладёт в
  общую папку данных приглашение ``<данные>/remote/monitor.json``;
* ученики (версии 4.4.0+) сами подключаются к учителю и присылают кадры
  всего рабочего стола: мелкие и редкие для сетки, крупные и частые — для
  того, кого учитель открыл крупно;
* нажатие на миниатюру сразу открывает увеличенный экран, а справа остаётся
  живая лента всех остальных компьютеров;
* в увеличенном экране можно развернуть его во весь экран и включить
  управление мышью, колесом и клавиатурой (``SendInput`` на стороне ученика);
* для старых версий и как запасной путь остаётся файловый просмотр через
  общую папку :class:`RemoteViewWindow` — он открывается кнопкой «Через общую
  папку» или нажатием на компьютер со старой версией.

Сетевые пакеты шифруются и подписываются ключом из приглашения. Сам ключ
никогда не показывается в интерфейсе и не пишется в журнал.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime

from PySide6.QtCore import (
    QEvent,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import computer_names, lan_monitor, presence, remote_assist
from app.core.action_log import log_action
from app.ui_qt.admin.class_broadcast import ClassBroadcastWindow
from app.ui_qt.admin.remote_view import RemoteViewWindow
from app.ui_qt.design.widgets import (
    Card,
    empty_state,
    fit_window_to_screen,
    make_button,
    page_background,
    restyle_button,
)
from app.ui_qt.lan_transport import LanMonitorServer
from app.ui_qt.stats.single_flight import SingleFlightLoader
from app.ui_qt.theme import Theme
from app.version import APP_VERSION

#: Сколько секунд без новых кадров считаем кадр устаревшим.
STALE_FRAME_SECONDS = 6.0
#: Максимум колонок в сетке миниатюр.
MAX_GRID_COLUMNS = 6
#: Минимальная ширина миниатюры в сетке.
MIN_TILE_WIDTH = 240
#: Высота полосы с именем под кадром.
GRID_INFO_HEIGHT = 48
COMPACT_INFO_HEIGHT = 38
COMPACT_TILE_HEIGHT = 158

_FALLBACK_HINT = (
    "Медленный запасной способ через общую папку: около одного кадра в "
    "секунду. Работает для версий "
    f"{remote_assist.MIN_CLIENT_VERSION}+, если прямой канал недоступен."
)


# --------------------------------------------------------------------- helpers
#: Порядок, в котором отпускаем кнопки мыши при выходе из управления.
_BUTTON_ORDER = ("left", "right", "middle")


def _button_name(btn: Qt.MouseButton) -> str:
    if btn == Qt.RightButton:
        return "right"
    if btn == Qt.MiddleButton:
        return "middle"
    return "left"


def _modifiers_mask(mods: Qt.KeyboardModifiers) -> int:
    mask = 0
    if mods & Qt.ShiftModifier:
        mask |= 1
    if mods & Qt.ControlModifier:
        mask |= 2
    if mods & Qt.AltModifier:
        mask |= 4
    return mask


def _supports_smb(version: object) -> bool:
    """Умеет ли сборка ученика отдавать кадры через общую папку."""
    parts = lan_monitor.version_tuple(version)
    if not parts:
        return False
    return parts >= lan_monitor.version_tuple(remote_assist.MIN_CLIENT_VERSION)


def _load_directory_entries(
    base_path: str,
) -> tuple[list[presence.PresenceEntry], dict[str, str]]:
    """Читает присутствие и имена ПК в фоновом потоке (без блокировки окна)."""
    if not base_path:
        return [], {}
    try:
        entries = presence.collapse_by_computer(
            presence.read_entries(base_path)
        )
    except Exception as exc:  # noqa: BLE001 — список просто останется прежним
        print(f"[lan-monitor] не удалось прочитать присутствие: {exc}")
        entries = []
    names: dict[str, str] = {}
    try:
        if os.path.exists(computer_names.cache_path(base_path)):
            names = computer_names.cached_names(base_path)
        else:
            names = computer_names.load_names(base_path)
    except Exception:  # noqa: BLE001 — имена необязательны
        names = {}
    return list(entries), names


def _elide(text: str, font: QFont, width: int) -> str:
    if width <= 0:
        return ""
    metrics = QFontMetrics(font)
    return metrics.elidedText(str(text or ""), Qt.ElideRight, width)


# ------------------------------------------------------------------ grid tile
class _MonitorTile(QFrame):
    """Миниатюра экрана одного компьютера в сетке или в боковой ленте."""

    clicked = Signal(str)
    double_clicked = Signal(str)

    def __init__(
        self,
        instance_id: str,
        *,
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.instance_id = instance_id
        self.compact = compact
        self._hover = False
        self._selected = False
        self._image = QImage()
        self._pixmap = QPixmap()
        self._pixmap_key: tuple | None = None
        self._frame_at = 0.0
        self._info: dict = {}
        self._connected = False
        self._supports_lan = False
        self._version = ""
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if compact:
            self.setFixedHeight(COMPACT_TILE_HEIGHT)
        else:
            self.setMinimumHeight(170)
        self.setAttribute(Qt.WA_Hover, True)

    # --------------------------------------------------------------- data API
    def apply(
        self,
        info: dict,
        *,
        image: QImage | None,
        frame_at: float,
        selected: bool,
    ) -> None:
        self._info = dict(info or {})
        self._connected = bool(info.get("connected"))
        self._supports_lan = bool(info.get("supports_lan"))
        self._version = str(info.get("version") or "")
        if image is not None and not image.isNull():
            self._image = image
            self._frame_at = float(frame_at or 0.0)
        elif self._image.isNull():
            self._image = QImage()
            self._frame_at = 0.0
        self._selected = bool(selected)
        self._update_tooltip()
        self.update()

    def set_frame(self, image: QImage, frame_at: float) -> None:
        if image is None or image.isNull():
            return
        self._image = image
        self._frame_at = float(frame_at or 0.0)
        self.update()

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if self._selected != selected:
            self._selected = selected
            self.update()

    def _update_tooltip(self) -> None:
        info = self._info
        connected = bool(info.get("connected"))
        parts = [str(info.get("shown") or info.get("computer") or "компьютер")]
        second = str(info.get("student") or info.get("username") or "")
        if second:
            parts.append(second)
        user = str(info.get("username") or "")
        if user and user != second:
            parts.append(f"пользователь {user}")
        version = str(info.get("version") or "")
        parts.append(f"версия {version}" if version else "версия не определена")
        if connected:
            parts.append("прямой канал работает")
        elif info.get("supports_lan"):
            parts.append(f"нет подключения к прямому каналу (порт {info.get('port') or '—'})")
        else:
            parts.append("версия не поддерживает прямой канал")
        if info.get("supports_smb"):
            parts.append("нажмите — открыть (для старой версии через общую папку)")
        elif info.get("supports_lan"):
            parts.append("нажмите — открыть крупно")
        else:
            parts.append("обновите программу на этом компьютере")
        self.setToolTip("\n".join(parts))

    # ----------------------------------------------------------- mouse events
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            # Открываем экран на отпускании кнопки: случайное движение мышью
            # или прокрутка списка с зажатой кнопкой не должны переключать вид.
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit(self.instance_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit(self.instance_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    # ---------------------------------------------------------------- helpers
    def _scaled_pixmap(self, target: QSize) -> QPixmap:
        key = (self._image.cacheKey(), target.width(), target.height())
        if self._pixmap_key != key or self._pixmap.isNull():
            scaled = self._image.scaled(
                target, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self._pixmap = QPixmap.fromImage(scaled)
            self._pixmap_key = key
        return self._pixmap

    def _placeholder_text(self) -> tuple[str, str]:
        if self._connected:
            return "Ожидание кадра…", ""
        if self._supports_lan:
            return "Нет подключения", "к прямому каналу"
        version = self._version or "?"
        return "Прямой канал", f"не поддерживается (версия {version})"

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        rect = QRectF(self.rect())
        outer = rect.adjusted(1.2, 1.2, -1.2, -1.2)
        radius = 10.0 if not self.compact else 8.0
        clip = QPainterPath()
        clip.addRoundedRect(outer, radius, radius)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(self.rect(), QColor(Theme.BG_PANEL))

        info_h = COMPACT_INFO_HEIGHT if self.compact else GRID_INFO_HEIGHT
        image_h = max(20, self.height() - info_h)
        image_rect = QRect(0, 0, self.width(), image_h)

        now = time.monotonic()
        age = (now - self._frame_at) if self._frame_at > 0 else 1e9
        has_image = not self._image.isNull()
        recent = self._connected and has_image and age <= STALE_FRAME_SECONDS

        # Кадр или заглушка на тёмном фоне.
        painter.fillRect(image_rect, QColor("#0B1220"))
        if has_image:
            target = self._image.size().scaled(
                image_rect.size(), Qt.KeepAspectRatio
            )
            if target.width() > 0 and target.height() > 0:
                pixmap = self._scaled_pixmap(target)
                x = image_rect.x() + (image_rect.width() - target.width()) // 2
                y = image_rect.y() + (image_rect.height() - target.height()) // 2
                painter.drawPixmap(x, y, pixmap)
        if not has_image:
            line1, line2 = self._placeholder_text()
            font1 = QFont(self.font())
            font1.setPixelSize(11 if self.compact else 13)
            font1.setBold(True)
            painter.setFont(font1)
            painter.setPen(QColor("#CBD5E1"))
            if line2:
                font2 = QFont(self.font())
                font2.setPixelSize(9 if self.compact else 10)
                painter.setFont(font2)
                painter.setPen(QColor("#94A3B8"))
                full = f"{line1}\n{line2}"
                painter.drawText(image_rect, Qt.AlignCenter, full)
            else:
                painter.drawText(image_rect, Qt.AlignCenter, line1)
        elif self._connected and not recent:
            # Связь есть, но кадры давно не обновлялись — приглушаем картинку.
            painter.fillRect(image_rect, QColor(15, 23, 42, 110))
            painter.setPen(QColor("#FDE68A"))
            font = QFont(self.font())
            font.setPixelSize(10 if self.compact else 12)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                image_rect.adjusted(8, 8, -8, -8),
                Qt.AlignCenter,
                "Кадр не обновляется…",
            )
        elif not self._connected:
            # Последний кадр остался с прошлой сессии — затемняем.
            painter.fillRect(image_rect, QColor(15, 23, 42, 135))

        # Чип состояния в левом верхнем углу кадра.
        chip_font = QFont(self.font())
        chip_font.setPixelSize(8 if self.compact else 9)
        chip_font.setBold(True)
        painter.setFont(chip_font)
        if self._connected and has_image and recent:
            chip_text, chip_bg = "НА СВЯЗИ", QColor(22, 163, 74, 235)
        elif self._connected:
            chip_text, chip_bg = "НЕТ КАДРОВ", QColor(217, 119, 6, 235)
        elif self._supports_lan:
            chip_text, chip_bg = "НЕТ КАНАЛА", QColor(71, 85, 105, 235)
        else:
            chip_text, chip_bg = "СТАРАЯ ВЕРСИЯ", QColor(100, 116, 139, 225)
        metrics = QFontMetrics(chip_font)
        chip_w = metrics.horizontalAdvance(chip_text) + 14
        chip_h = 18 if not self.compact else 16
        chip_rect = QRectF(7, 7, chip_w, chip_h)
        painter.setPen(Qt.NoPen)
        painter.setBrush(chip_bg)
        painter.drawRoundedRect(chip_rect, 5, 5)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(chip_rect, Qt.AlignCenter, chip_text)

        # Полоса с именем и учеником.
        info_rect = QRect(0, image_h, self.width(), info_h)
        painter.fillRect(info_rect, QColor(Theme.BG_PANEL))
        painter.setPen(QPen(QColor(Theme.DIVIDER), 1))
        painter.drawLine(0, image_h, self.width(), image_h)

        shown = str(self._info.get("shown") or self._info.get("computer") or "компьютер")
        second_bits = [
            str(self._info.get("student") or "").strip(),
            str(self._info.get("username") or "").strip(),
        ]
        second = " • ".join(bit for bit in second_bits if bit) or "ученик не выбран"
        left = 10 if not self.compact else 8
        text_w = max(20, self.width() - left * 2)

        title_font = QFont(self.font())
        title_font.setPixelSize(11 if self.compact else 13)
        title_font.setBold(True)
        title = _elide(shown, title_font, text_w)
        sub_font = QFont(self.font())
        sub_font.setPixelSize(9 if self.compact else 10)
        subtitle = _elide(second, sub_font, text_w)

        if self.compact:
            painter.setFont(title_font)
            painter.setPen(QColor(Theme.TEXT_PRIMARY))
            painter.drawText(
                QRect(left, image_h + 3, text_w, 17),
                Qt.AlignLeft | Qt.AlignVCenter,
                title,
            )
            painter.setFont(sub_font)
            painter.setPen(QColor(Theme.TEXT_TERTIARY))
            painter.drawText(
                QRect(left, image_h + 19, text_w, 15),
                Qt.AlignLeft | Qt.AlignVCenter,
                subtitle,
            )
        else:
            painter.setFont(title_font)
            painter.setPen(QColor(Theme.TEXT_PRIMARY))
            painter.drawText(
                QRect(left, image_h + 4, text_w, 21),
                Qt.AlignLeft | Qt.AlignVCenter,
                title,
            )
            painter.setFont(sub_font)
            painter.setPen(QColor(Theme.TEXT_TERTIARY))
            painter.drawText(
                QRect(left, image_h + 24, text_w, 18),
                Qt.AlignLeft | Qt.AlignVCenter,
                subtitle,
            )
        painter.restore()

        # Рамка: выбранный — синий, наведение — светло-синий.
        painter.setBrush(Qt.NoBrush)
        if self._selected:
            pen = QPen(QColor(Theme.PRIMARY), 2.6)
        elif self._hover:
            pen = QPen(QColor("#60A5FA"), 2.0)
        else:
            pen = QPen(QColor(Theme.BORDER), 1.0)
        painter.setPen(pen)
        painter.drawRoundedRect(outer.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


# ---------------------------------------------------------------- focus canvas
class _FocusCanvas(QWidget):
    """Увеличенный экран ученика: просмотр и, по кнопке, удалённое управление."""

    remote_mouse = Signal(dict)
    remote_wheel = Signal(dict)
    remote_key = Signal(dict)
    control_release_requested = Signal()

    MOVE_THROTTLE_S = 0.04

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Состояние задаём до включения mouseTracking: setMouseTracking()
        # может сразу прислать событие, и event()/paintEvent() уже смотрят
        # на эти поля.
        self._image = QImage()
        self._scaled_pixmap = QPixmap()
        self._scaled_size: QSize | None = None
        self._placeholder = "Выберите компьютер в сетке"
        self._control_on = False
        self._pressed_buttons: set[str] = set()
        self._last_pos: tuple[float, float] | None = None
        self._last_move_emit = 0.0
        self.setMinimumSize(560, 320)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    # --------------------------------------------------------------- state API
    def has_image(self) -> bool:
        return not self._image.isNull()

    def set_image(self, image: QImage) -> None:
        self._image = image
        # Каждый кадр — новый QImage: сбрасываем увеличенную копию, иначе на
        # экране навсегда останется первый кадр (размер холста не меняется).
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        self.update()

    def clear_image(self) -> None:
        self._image = QImage()
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        self._pressed_buttons.clear()
        self._last_pos = None
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = str(text or "")
        self.update()

    def set_control_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._control_on:
            return
        if not enabled:
            # Отпускаем все зажатые кнопки, если управление выключили посреди
            # перетаскивания, иначе на компьютере ученика кнопка «залипнет».
            if self._pressed_buttons and self._last_pos is not None:
                for button in _BUTTON_ORDER:
                    if button not in self._pressed_buttons:
                        continue
                    self.remote_mouse.emit(
                        {
                            "action": "release",
                            "x": self._last_pos[0],
                            "y": self._last_pos[1],
                            "btn": button,
                            "mods": 0,
                        }
                    )
            self._pressed_buttons.clear()
            self._last_pos = None
            self.setCursor(Qt.ArrowCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
            self.setFocus(Qt.OtherFocusReason)
        self._control_on = enabled
        self.update()

    def is_control_enabled(self) -> bool:
        return self._control_on

    # ---------------------------------------------------------------- geometry
    def _image_rect(self) -> QRect:
        if self._image.isNull():
            return QRect()
        size = self._image.size().scaled(self.size(), Qt.KeepAspectRatio)
        x = (self.width() - size.width()) // 2
        y = (self.height() - size.height()) // 2
        return QRect(x, y, size.width(), size.height())

    def _normalized(
        self, point, *, clamp: bool = False
    ) -> tuple[float, float] | None:
        rect = self._image_rect()
        if rect.isEmpty():
            return None
        if not clamp and not rect.contains(point):
            return None
        nx = (point.x() - rect.x()) / max(1, rect.width())
        ny = (point.y() - rect.y()) / max(1, rect.height())
        if clamp:
            nx = max(0.0, min(1.0, nx))
            ny = max(0.0, min(1.0, ny))
        return (round(nx, 4), round(ny, 4))

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._scaled_pixmap = QPixmap()
        self._scaled_size = None
        super().resizeEvent(event)

    # ------------------------------------------------------------- interaction
    def event(self, event) -> bool:  # noqa: N802
        if getattr(self, "_control_on", False):
            etype = event.type()
            if etype == QEvent.ShortcutOverride:
                event.accept()
                return True
            if etype in (QEvent.KeyPress, QEvent.KeyRelease):
                key = event.key()
                if key in (Qt.Key_Tab, Qt.Key_Backtab):
                    if etype == QEvent.KeyPress:
                        self._emit_key(event)
                    event.accept()
                    return True
        return super().event(event)

    def _emit_key(self, event) -> None:
        self.remote_key.emit(
            {
                "action": "press",
                "key": int(event.key()),
                "text": event.text(),
                "mods": _modifiers_mask(event.modifiers()),
            }
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._control_on:
            return
        self.setFocus(Qt.MouseFocusReason)
        pos = event.position().toPoint()
        pt = self._normalized(pos)
        if pt is None:
            return
        button = _button_name(event.button())
        self._pressed_buttons.add(button)
        self._last_pos = pt
        self.remote_mouse.emit(
            {
                "action": "press",
                "x": pt[0],
                "y": pt[1],
                "btn": button,
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if not self._control_on:
            return
        pos = event.position().toPoint()
        pt = self._normalized(pos)
        if pt is None:
            return
        button = _button_name(event.button())
        # Qt присылает второй нажим как doubleClick вместо обычного press.
        # Отправляем именно press, а следующий mouseRelease — release: на
        # ученике получаются ровно два клика без лишнего «отпускания».
        self._pressed_buttons.add(button)
        self._last_pos = pt
        self.remote_mouse.emit(
            {
                "action": "press",
                "x": pt[0],
                "y": pt[1],
                "btn": button,
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._control_on:
            return
        pos = event.position().toPoint()
        # При перетаскивании курсор может выйти за картинку — ограничиваем
        # координаты краем экрана, чтобы кнопка мыши не «застряла».
        pt = self._normalized(pos, clamp=bool(self._pressed_buttons))
        if pt is None:
            return
        self._last_pos = pt
        now = time.monotonic()
        if now - self._last_move_emit < self.MOVE_THROTTLE_S:
            return
        self._last_move_emit = now
        held = next(
            (name for name in _BUTTON_ORDER if name in self._pressed_buttons),
            "left",
        )
        self.remote_mouse.emit(
            {
                "action": "move",
                "x": pt[0],
                "y": pt[1],
                "btn": held,
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if not self._control_on:
            return
        button = _button_name(event.button())
        if button not in self._pressed_buttons:
            return
        pos = event.position().toPoint()
        pt = self._normalized(pos, clamp=True)
        self._pressed_buttons.discard(button)
        if pt is None:
            pt = self._last_pos
        if pt is None:
            return
        self._last_pos = pt
        self.remote_mouse.emit(
            {
                "action": "release",
                "x": pt[0],
                "y": pt[1],
                "btn": button,
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if not self._control_on:
            return
        pt = self._normalized(event.position().toPoint())
        if pt is None:
            return
        delta = event.angleDelta()
        self.remote_wheel.emit(
            {
                "x": pt[0],
                "y": pt[1],
                "dx": int(delta.x()),
                "dy": int(delta.y()),
                "mods": _modifiers_mask(event.modifiers()),
            }
        )
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self._control_on:
            event.ignore()
            return
        if event.key() == Qt.Key_Escape:
            # Esc — безопасный выход из управления; ученику он не отправляется.
            self.control_release_requested.emit()
            event.accept()
            return
        self._emit_key(event)
        event.accept()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if self._control_on:
            event.accept()
            return
        event.ignore()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0B1220"))

        rect = self._image_rect()
        if self._image.isNull() or rect.isEmpty():
            painter.setPen(QColor("#CBD5E1"))
            font = QFont(self.font())
            font.setPixelSize(14)
            painter.setFont(font)
            painter.drawText(
                self.rect().adjusted(36, 36, -36, -36),
                Qt.AlignCenter | Qt.TextWordWrap,
                self._placeholder,
            )
        else:
            target = rect.size()
            if self._scaled_pixmap.isNull() or self._scaled_size != target:
                scaled = self._image.scaled(
                    target, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
                )
                self._scaled_pixmap = QPixmap.fromImage(scaled)
                self._scaled_size = target
            painter.drawPixmap(rect.topLeft(), self._scaled_pixmap)

        if self._control_on:
            # Рамка и плашка, чтобы учитель всегда видел: ввод уходит ученику.
            pen = QPen(QColor(Theme.WARNING), 4)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.rect().adjusted(2, 2, -2, -2))
            text = "УПРАВЛЕНИЕ ВКЛЮЧЕНО  •  Esc — выйти"
            font = QFont(self.font())
            font.setPixelSize(11)
            font.setBold(True)
            painter.setFont(font)
            metrics = QFontMetrics(font)
            width = metrics.horizontalAdvance(text) + 22
            badge = QRectF(self.width() - width - 16, 16, width, 26)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(249, 115, 22, 240))
            painter.drawRoundedRect(badge, 6, 6)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(badge, Qt.AlignCenter, text)


# ------------------------------------------------------------------- scrolling
class _GridScroll(QScrollArea):
    resized = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.resized.emit()


# ---------------------------------------------------------------- main window
class LanMonitorWindow(QDialog):
    """Окно «Монитор класса»: сетка миниатюр и увеличенный экран ученика."""

    REFRESH_MS = 3000
    STALE_TICK_MS = 1500

    def __init__(
        self,
        base_path: str | None = None,
        parent: QWidget | None = None,
        *,
        initial_instance_id: str = "",
    ) -> None:
        super().__init__(parent)
        self.base_path = str(
            base_path or getattr(_state, "filepath", "") or ""
        )
        self._viewer_name = f"{presence.computer_name()} / {presence.current_user()}"
        #: Экземпляр этого компьютера. Его не показываем в сетке и не
        #: подключаем к собственному серверу: иначе учитель видел бы доску
        #: «Решить вместе» поверх своего же пульта.
        self._self_instance_id = ""
        try:
            widget = self.parentWidget()
            while widget is not None:
                value = getattr(widget, "_presence_instance", "")
                if value:
                    self._self_instance_id = str(value)
                    break
                widget = widget.parentWidget()
        except Exception:
            self._self_instance_id = ""
        self._closing = False

        self._entries: list[presence.PresenceEntry] = []
        self._known_entries: dict[str, presence.PresenceEntry] = {}
        self._names: dict[str, str] = {}
        self._connected_meta: dict[str, dict] = {}
        self._images: dict[str, QImage] = {}
        self._last_frame_at: dict[str, float] = {}
        self._cards_list: list[dict] = []
        self._card_cache: dict[str, dict] = {}
        self._cards_sig: tuple = ()

        self._grid_tiles: dict[str, _MonitorTile] = {}
        self._sidebar_tiles: dict[str, _MonitorTile] = {}
        self._grid_layout_sig: tuple | None = None
        self._in_relayout = False
        self._selected_id = ""
        self._focus_id = ""
        self._pending_initial_focus = str(initial_instance_id or "")
        self._control_on = False
        # Короткая пауза после открытия ученика из сетки: второй клик
        # двойного нажатия не должен случайно выбрать другого ученика в ленте.
        self._sidebar_click_guard_until = 0.0
        self._focus_fullscreen = False
        self._restore_maximized = False
        self._restore_geometry: QRect | None = None
        self._focus_frames = 0
        self._focus_started = 0.0
        self._focus_frame_info: tuple[int, int, int] | None = None
        self._focus_stamp = ""
        self._fallback_window: RemoteViewWindow | None = None
        self._broadcast_window: ClassBroadcastWindow | None = None
        self._endpoint_ok = False
        self._endpoint_checked = False
        self._loaded_once = False

        # Приглашение учителя и список присутствия обновляются независимо:
        # медленное чтение общей папки (presence) не должно задерживать
        # перезапись monitor.json, иначе ученики решат, что монитор закрыт.
        self._endpoint_lock = threading.Lock()
        self._loader = SingleFlightLoader(self)  # присутствие и имена ПК
        self._endpoint_loader = SingleFlightLoader(self)  # monitor.json
        self._refresh_seq = 0
        self._endpoint_seq = 0

        self._server = LanMonitorServer(self)
        self._server.self_instance_id = self._self_instance_id
        self._server.student_connected.connect(self._on_student_connected)
        self._server.student_disconnected.connect(self._on_student_disconnected)
        self._server.frame_received.connect(self._on_frame_received)
        self._server.state_changed.connect(self._on_server_state)

        self.setWindowTitle("Монитор класса — OfflineOGE")
        page_background(self)
        self.resize(1320, 840)
        self.setMinimumSize(900, 560)
        fit_window_to_screen(self, min_size=(760, 500))

        self._build_ui()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(self.REFRESH_MS)
        self._refresh_timer.timeout.connect(self._refresh)

        self._endpoint_timer = QTimer(self)
        self._endpoint_timer.setInterval(
            int(lan_monitor.ENDPOINT_REFRESH_SECONDS * 1000)
        )
        self._endpoint_timer.timeout.connect(self._refresh_endpoint)

        self._stale_timer = QTimer(self)
        self._stale_timer.setInterval(self.STALE_TICK_MS)
        self._stale_timer.timeout.connect(self._on_stale_tick)

        started = self._server.start(
            port=lan_monitor.DEFAULT_PORT, viewer=self._viewer_name
        )
        if not started:
            print(
                "[lan-monitor] прямой канал не запущен: "
                f"{self._server.last_error or 'неизвестная ошибка'}"
            )
        self._update_header()
        self._refresh_endpoint()
        self._refresh()

    # ---------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Шапка с динамической подписью и общими кнопками.
        self.header_card = Card(margins=(18, 12, 18, 12), spacing=0)
        header = self.header_card
        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        self.title_label = QLabel("Монитор класса")
        self.title_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        titles.addWidget(self.title_label)
        self.subtitle_label = QLabel("")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        titles.addWidget(self.subtitle_label)
        header_row.addLayout(titles, 1)

        self.broadcast_btn = make_button(
            "Решить вместе", "primary", "fa5s.chalkboard-teacher"
        )
        self.broadcast_btn.setToolTip(
            "Открыть общий холст: доска учителя на экранах всех учеников "
            "и кнопка «Замри»"
        )
        self.broadcast_btn.clicked.connect(self._open_broadcast)
        header_row.addWidget(self.broadcast_btn)

        self.refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        self.refresh_btn.clicked.connect(self._refresh_all)
        header_row.addWidget(self.refresh_btn)
        close_btn = make_button("Закрыть", "secondary", "fa5s.times")
        close_btn.clicked.connect(self.close)
        header_row.addWidget(close_btn)
        header.body.addLayout(header_row)
        root.addWidget(self.header_card)

        self._pages = QWidget(self)
        pages_layout = QVBoxLayout(self._pages)
        pages_layout.setContentsMargins(0, 0, 0, 0)
        pages_layout.setSpacing(0)
        self._grid_page = self._build_grid_page()
        self._focus_page = self._build_focus_page()
        pages_layout.addWidget(self._grid_page)
        pages_layout.addWidget(self._focus_page)
        root.addWidget(self._pages, 1)
        self._show_grid_page()

    def _build_grid_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.grid_scroll = _GridScroll(page)
        self.grid_container = QWidget(self.grid_scroll)
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 2, 2, 2)
        self.grid_layout.setSpacing(10)
        self.grid_layout.setAlignment(Qt.AlignTop)
        self.grid_scroll.setWidget(self.grid_container)
        self.grid_scroll.resized.connect(self._relayout_grid)
        layout.addWidget(self.grid_scroll, 1)

        self.empty_label = empty_state(
            "Пока никто не подключён",
            "Откройте программу на компьютерах учеников (версия "
            f"{lan_monitor.LAN_MONITOR_MIN_VERSION}+). Они появятся здесь "
            "сами в течение нескольких секунд. Нажмите на появившуюся "
            "миниатюру, чтобы открыть экран крупно и включить управление. "
            "Для старых версий нажатие на компьютер откроет просмотр через "
            "общую папку.",
        )
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label, 1)
        self.empty_label.hide()
        return page

    def _build_focus_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.back_btn = make_button("Все экраны", "secondary", "fa5s.th-large", height=34)
        self.back_btn.setToolTip(
            "Вернуться ко всем экранам компьютеров (Esc)"
        )
        self.back_btn.clicked.connect(self._exit_focus)
        toolbar.addWidget(self.back_btn)

        self.focus_title = QLabel("")
        self.focus_title.setStyleSheet(
            f"font-size: 15px; font-weight: 700; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        self.focus_title.setTextInteractionFlags(Qt.NoTextInteraction)
        self.focus_title.setMinimumWidth(0)
        self.focus_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        toolbar.addWidget(self.focus_title, 1)

        self.focus_chip = QLabel("")
        self.focus_chip.setAlignment(Qt.AlignCenter)
        self.focus_chip.setMinimumHeight(26)
        toolbar.addWidget(self.focus_chip)

        self.control_btn = make_button(
            "Управление", "primary", "fa5s.mouse-pointer", height=34
        )
        self.control_btn.setToolTip(
            "Включить управление мышью, колесом и клавиатурой ученика"
        )
        self.control_btn.clicked.connect(self._toggle_control)
        toolbar.addWidget(self.control_btn)

        self.fullscreen_btn = make_button(
            "Во весь экран", "secondary", "fa5s.expand", height=34
        )
        self.fullscreen_btn.setToolTip(
            "Развернуть экран ученика на весь монитор; Esc — выйти"
        )
        self.fullscreen_btn.clicked.connect(self._toggle_fullscreen)
        toolbar.addWidget(self.fullscreen_btn)

        self.fallback_btn = make_button(
            "Через общую папку", "secondary", "fa5s.folder-open", height=34
        )
        self.fallback_btn.setToolTip(_FALLBACK_HINT)
        self.fallback_btn.clicked.connect(self._open_fallback_for_focus)
        toolbar.addWidget(self.fallback_btn)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Horizontal, page)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(7)

        self.canvas = _FocusCanvas(splitter)
        self.canvas.remote_mouse.connect(self._send_mouse)
        self.canvas.remote_wheel.connect(self._send_wheel)
        self.canvas.remote_key.connect(self._send_key)
        self.canvas.control_release_requested.connect(self._release_control)
        splitter.addWidget(self.canvas)

        side_card = Card(margins=(10, 10, 10, 10), spacing=6)
        side_head = QLabel("Все компьютеры")
        side_head.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: 700;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        side_card.body.addWidget(side_head)
        side_hint = QLabel("Нажмите на миниатюру, чтобы переключиться. Экраны продолжают обновляться.")
        side_hint.setWordWrap(True)
        side_hint.setStyleSheet(
            f"font-size: 10px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        side_card.body.addWidget(side_hint)

        self.side_scroll = _GridScroll(side_card)
        self.side_container = QWidget(self.side_scroll)
        self.side_layout = QVBoxLayout(self.side_container)
        self.side_layout.setContentsMargins(0, 0, 0, 0)
        self.side_layout.setSpacing(8)
        self.side_layout.setAlignment(Qt.AlignTop)
        self.side_layout.addStretch(1)
        self.side_scroll.setWidget(self.side_container)
        side_card.body.addWidget(self.side_scroll, 1)
        side_card.setMinimumWidth(260)
        side_card.setMaximumWidth(360)
        splitter.addWidget(side_card)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([920, 300])
        layout.addWidget(splitter, 1)

        self.focus_status = QLabel("")
        self.focus_status.setWordWrap(True)
        self.focus_status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(self.focus_status)
        return page

    # ------------------------------------------------------------ page helpers
    def _show_grid_page(self) -> None:
        if self._focus_fullscreen:
            self._set_fullscreen(False)
        self._grid_page.show()
        self._focus_page.hide()

    def _show_focus_page(self) -> None:
        self._grid_page.hide()
        self._focus_page.show()

    # --------------------------------------------------------------- fullscreen
    def _toggle_fullscreen(self) -> None:
        self._set_fullscreen(not self._focus_fullscreen)

    def _set_fullscreen(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._focus_fullscreen:
            return
        if enabled:
            if not self._focus_id:
                return
            self._restore_maximized = self.isMaximized()
            self._restore_geometry = self.geometry()
            self._focus_fullscreen = True
            self.header_card.hide()
            self.fullscreen_btn.setText("Обычный размер")
            self.fullscreen_btn.setToolTip("Вернуть окно монитора к обычному размеру")
            self.showFullScreen()
        else:
            self._focus_fullscreen = False
            self.fullscreen_btn.setText("Во весь экран")
            self.fullscreen_btn.setToolTip(
                "Развернуть экран ученика на весь монитор; Esc — выйти"
            )
            self.header_card.show()
            if self._restore_maximized:
                self.showMaximized()
            else:
                self.showNormal()
                if self._restore_geometry is not None:
                    self.setGeometry(self._restore_geometry)
            self._restore_maximized = False
            self._restore_geometry = None
        self.canvas.setFocus(Qt.OtherFocusReason)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            if self._control_on:
                self._set_control(False)
                event.accept()
                return
            if self._focus_fullscreen:
                self._set_fullscreen(False)
                event.accept()
                return
            if self._focus_id:
                self._exit_focus()
                event.accept()
                return
        super().keyPressEvent(event)

    # ------------------------------------------------- «Решить вместе с классом»
    def _open_broadcast(self) -> None:
        """Открывает общий холст учителя для всего класса."""
        window = self._broadcast_window
        if window is not None:
            try:
                if window.isVisible():
                    window.raise_()
                    window.activateWindow()
                    return
            except RuntimeError:
                self._broadcast_window = None
        if not self._server.is_running:
            QMessageBox.information(
                self,
                "Решить вместе с классом",
                "Прямой канал «Монитора класса» не запущен. Проверьте, что "
                "ученики подключены, и попробуйте снова.",
            )
            return
        self._broadcast_window = ClassBroadcastWindow(
            self._server, self.base_path, self
        )
        self._broadcast_window.show()
        self._broadcast_window.raise_()
        self._broadcast_window.activateWindow()

    # ----------------------------------------------------------------- refresh
    def _refresh_all(self) -> None:
        """Кнопка «Обновить»: и приглашение, и список присутствия."""
        self._refresh_endpoint()
        self._refresh()

    def _refresh_endpoint(self) -> None:
        """Перезаписывает приглашение учителя, не дожидаясь чтения presence."""
        if self._closing or not self.base_path or not self._server.is_running:
            self._update_header()
            return
        if self._endpoint_loader.is_busy:
            return
        self._endpoint_seq += 1
        path = self.base_path
        payload = {
            "host": lan_monitor.local_ipv4(),
            "port": self._server.port,
            "token": self._server.token,
            "viewer": self._viewer_name,
            "version": APP_VERSION,
            "protocol": 1,
            "owner": self._self_instance_id,
        }
        key = (path, self._endpoint_seq, self._server.token)

        def loader() -> bool:
            # Замок и повторная проверка _closing убирают гонку с закрытием
            # окна: старая фоновая запись не вернёт приглашение уже после
            # того, как окно удалило свой monitor.json.
            with self._endpoint_lock:
                if self._closing:
                    return False
                return lan_monitor.write_endpoint(path, payload)

        self._endpoint_loader.submit(
            key, loader, self._on_endpoint_written, self._on_endpoint_error
        )

    def _on_endpoint_written(self, ok: object) -> None:
        if self._closing:
            return
        self._endpoint_checked = True
        self._endpoint_ok = bool(ok) if self._server.is_running else False
        self._update_header()

    def _on_endpoint_error(self, exc: Exception) -> None:
        if self._closing:
            return
        self._endpoint_checked = True
        self._endpoint_ok = False
        print(f"[lan-monitor] не удалось записать приглашение: {exc}")
        self._update_header()

    def _refresh(self) -> None:
        """Обновляет список присутствия (в фоне, без блокировки интерфейса)."""
        if self._closing or not self.base_path:
            self._update_header()
            return
        if self._loader.is_busy:
            return
        self._refresh_seq += 1
        path = self.base_path
        key = (path, self._refresh_seq)

        def loader() -> tuple[
            list[presence.PresenceEntry], dict[str, str]
        ]:
            return _load_directory_entries(path)

        self._loader.submit(
            key, loader, self._on_snapshot, self._on_snapshot_error
        )

    def _on_snapshot(
        self,
        snapshot: tuple[list[presence.PresenceEntry], dict[str, str]],
    ) -> None:
        if self._closing or not isinstance(snapshot, tuple) or len(snapshot) != 2:
            return
        entries, names = snapshot
        self._loaded_once = True
        self._names = dict(names or {})
        self._entries = list(entries or [])
        self._known_entries = {
            entry.instance_id: entry
            for entry in self._entries
            if getattr(entry, "instance_id", "")
        }

        alive = (
            set(self._known_entries)
            | set(self._connected_meta)
            | set(self._server.connected_ids())
        )
        if self._focus_id:
            alive.add(self._focus_id)
        for instance_id in list(self._images):
            if instance_id not in alive:
                self._images.pop(instance_id, None)
                self._last_frame_at.pop(instance_id, None)

        self._rebuild_cards()
        self._update_header()
        if self._focus_id:
            self._refresh_focus_status()

        pending = self._pending_initial_focus
        if pending:
            self._pending_initial_focus = ""
            if pending in self._card_cache:
                self._activate_card(pending)

    def _on_snapshot_error(self, exc: Exception) -> None:
        if self._closing:
            return
        self._loaded_once = True
        print(f"[lan-monitor] не удалось обновить список: {exc}")
        self._update_header()

    def _on_server_state(self, _text: str) -> None:
        if self._closing:
            return
        self._update_header()

    # -------------------------------------------------------------- card model
    def _card_info(self, instance_id: str) -> dict:
        entry = self._known_entries.get(instance_id)
        meta = self._connected_meta.get(instance_id) or {}
        connected = self._server.is_connected(instance_id)
        computer = str(
            (entry.computer_name if entry is not None else "")
            or meta.get("computer")
            or ""
        )
        username = str(
            (entry.username if entry is not None else "") or meta.get("user") or ""
        )
        student = str(
            (entry.student if entry is not None else "")
            or meta.get("student")
            or ""
        )
        section = str(entry.section if entry is not None else "")
        version = str(
            (entry.version if entry is not None else "") or meta.get("version") or ""
        )
        shown = (
            computer_names.lookup(self._names, computer)
            or computer
            or "компьютер"
        )
        allow_control = bool(meta.get("allow_control", True))
        return {
            "id": instance_id,
            "computer": computer,
            "shown": shown,
            "username": username,
            "student": student,
            "section": section,
            "version": version,
            "connected": connected,
            "allow_control": allow_control,
            "supports_lan": lan_monitor.supports_lan_monitor(version),
            "supports_smb": _supports_smb(version),
            "port": self._server.port,
            "entry": entry,
            "meta": dict(meta),
        }

    def _ordered_ids(self) -> list[str]:
        ids = set(self._known_entries) | set(self._connected_meta)
        if self._self_instance_id:
            ids.discard(self._self_instance_id)
        keys: list[tuple] = []
        for instance_id in ids:
            info = self._card_info(instance_id)
            keys.append(
                (
                    str(info["shown"]).casefold(),
                    str(info["computer"]).casefold(),
                    str(info["username"]).casefold(),
                    instance_id,
                )
            )
        keys.sort()
        return [key[-1] for key in keys]

    def _rebuild_cards(self) -> None:
        ordered = self._ordered_ids()
        self._cards_list = [self._card_info(instance_id) for instance_id in ordered]
        self._card_cache = {card["id"]: card for card in self._cards_list}
        signature = tuple(
            (
                card["id"],
                card["shown"],
                card["student"],
                card["username"],
                card["version"],
                card["connected"],
                card["allow_control"],
                card["supports_lan"],
                card["supports_smb"],
            )
            for card in self._cards_list
        )
        if signature == self._cards_sig:
            self._sync_selection()
            self._update_empty_state()
            return
        self._cards_sig = signature

        # --- сетка
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
        for tile in self._grid_tiles.values():
            tile.setParent(None)
            tile.deleteLater()
        self._grid_tiles.clear()
        for card in self._cards_list:
            instance_id = card["id"]
            tile = _MonitorTile(instance_id, compact=False, parent=self.grid_container)
            tile.apply(
                card,
                image=self._images.get(instance_id),
                frame_at=self._last_frame_at.get(instance_id, 0.0),
                selected=(instance_id == self._selected_id),
            )
            tile.clicked.connect(self._on_grid_clicked)
            self._grid_tiles[instance_id] = tile
        self._grid_layout_sig = None
        self._relayout_grid(force=True)

        # --- боковая лента в увеличенном просмотре
        while self.side_layout.count():
            item = self.side_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
        for tile in self._sidebar_tiles.values():
            tile.setParent(None)
            tile.deleteLater()
        self._sidebar_tiles.clear()
        for card in self._cards_list:
            instance_id = card["id"]
            tile = _MonitorTile(instance_id, compact=True, parent=self.side_container)
            tile.apply(
                card,
                image=self._images.get(instance_id),
                frame_at=self._last_frame_at.get(instance_id, 0.0),
                selected=(instance_id == self._focus_id),
            )
            tile.clicked.connect(self._on_sidebar_clicked)
            tile.double_clicked.connect(self._on_sidebar_clicked)
            self.side_layout.addWidget(tile)
            self._sidebar_tiles[instance_id] = tile
        self.side_layout.addStretch(1)
        self._update_empty_state()

    def _update_empty_state(self) -> None:
        has_cards = bool(self._cards_list)
        self.grid_scroll.setVisible(has_cards)
        self.empty_label.setVisible(not has_cards)

    def _sync_selection(self) -> None:
        for instance_id, tile in self._grid_tiles.items():
            tile.set_selected(instance_id == self._selected_id)
        for instance_id, tile in self._sidebar_tiles.items():
            tile.set_selected(instance_id == self._focus_id)

    def _relayout_grid(self, force: bool = False) -> None:
        if self._in_relayout or not self._grid_tiles or self._closing:
            return
        width = int(self.grid_scroll.viewport().width())
        if width < 80:
            return
        spacing = max(6, int(self.grid_layout.spacing()))
        columns = max(
            1,
            min(
                MAX_GRID_COLUMNS,
                (width + spacing) // (MIN_TILE_WIDTH + spacing),
            ),
        )
        tile_width = max(150, (width - spacing * (columns - 1)) // columns)
        tile_height = max(
            170,
            min(380, int(tile_width * 9 / 16) + GRID_INFO_HEIGHT),
        )
        signature = (columns, tile_height)
        if not force and signature == self._grid_layout_sig:
            return
        self._in_relayout = True
        try:
            self._grid_layout_sig = signature
            while self.grid_layout.count():
                item = self.grid_layout.takeAt(0)
                if item is not None and item.widget() is not None:
                    # Виджеты остаются в self._grid_tiles и будут добавлены снова.
                    pass
            ordered = [
                card["id"]
                for card in self._cards_list
                if card["id"] in self._grid_tiles
            ]
            for index, instance_id in enumerate(ordered):
                tile = self._grid_tiles[instance_id]
                tile.setFixedHeight(tile_height)
                self.grid_layout.addWidget(
                    tile, index // columns, index % columns
                )
            for column in range(MAX_GRID_COLUMNS):
                self.grid_layout.setColumnStretch(
                    column, 1 if column < columns else 0
                )
            self.grid_layout.invalidate()
        finally:
            self._in_relayout = False

    def _update_header(self) -> None:
        online = sum(1 for card in self._cards_list if card.get("connected"))
        total = len(self._cards_list)
        if not self.base_path:
            parts = ["Не выбрана папка данных — монитор не может найти учеников."]
        elif self._server.is_running:
            parts = [
                f"Прямой канал: порт {self._server.port}",
                f"на связи {online} из {total}",
            ]
            if self._endpoint_checked and not self._endpoint_ok:
                parts.append(
                    "общая папка недоступна — приглашение не записано"
                )
            parts.append("нажмите на экран — откроется крупно")
        else:
            error = self._server.last_error or "неизвестная ошибка"
            parts = [
                f"Прямой канал не запущен: {error}",
                "доступен только просмотр через общую папку",
            ]
        self.subtitle_label.setText(" • ".join(parts))

    # ------------------------------------------------------- channel callbacks
    def _on_student_connected(self, instance_id: str, meta: dict) -> None:
        if self._closing:
            return
        instance_id = str(instance_id or "")
        if not instance_id:
            return
        self._connected_meta[instance_id] = dict(meta or {})
        if self._focus_id == instance_id:
            self._focus_frames = 0
            self._focus_started = time.monotonic()
            self._focus_frame_info = None
            self._focus_stamp = ""
            self.canvas.clear_image()
            self._server.set_config(
                instance_id, lan_monitor.focus_config(), force=True
            )
        self._rebuild_cards()
        self._update_header()
        if self._focus_id == instance_id:
            self._refresh_focus_placeholder()
            self._refresh_focus_status()

    def _on_student_disconnected(self, instance_id: str) -> None:
        if self._closing:
            return
        instance_id = str(instance_id or "")
        self._connected_meta.pop(instance_id, None)
        # Следующее подключение этого ученика должно начаться с лёгкой
        # сетки, даже если он отключился, пока был открыт крупно.
        if instance_id:
            self._server.set_config(
                instance_id, lan_monitor.grid_config(), force=False
            )
        if self._focus_id == instance_id:
            self._set_control(False, log=False)
            self._focus_frames = 0
            self._focus_frame_info = None
            self._focus_stamp = ""
            self.canvas.clear_image()
        self._rebuild_cards()
        self._update_header()
        if self._focus_id == instance_id:
            self._refresh_focus_placeholder()
            self._refresh_focus_status()

    def _on_frame_received(self, instance_id: str, _meta: dict, binary: bytes) -> None:
        if self._closing or not binary:
            return
        image = QImage.fromData(bytes(binary))
        if image.isNull():
            return
        now = time.monotonic()
        self._images[instance_id] = image
        self._last_frame_at[instance_id] = now
        tile = self._grid_tiles.get(instance_id)
        if tile is not None:
            tile.set_frame(image, now)
        side_tile = self._sidebar_tiles.get(instance_id)
        if side_tile is not None:
            side_tile.set_frame(image, now)
        if instance_id == self._focus_id:
            self._focus_frames += 1
            if self._focus_started <= 0.0:
                self._focus_started = now
            self._focus_frame_info = (
                int(image.width()),
                int(image.height()),
                max(1, len(binary) // 1024),
            )
            self._focus_stamp = datetime.now().strftime("%H:%M:%S")
            self.canvas.set_image(image)
            self._refresh_focus_status()

    def _on_stale_tick(self) -> None:
        if self._closing:
            return
        for tile in self._grid_tiles.values():
            tile.update()
        for tile in self._sidebar_tiles.values():
            tile.update()
        if self._focus_id:
            self._refresh_focus_status()

    # ------------------------------------------------------ grid/focus actions
    def _on_grid_clicked(self, instance_id: str) -> None:
        if self._closing:
            return
        self._selected_id = instance_id
        self._sync_selection()
        # Если учитель по привычке сделает двойное нажатие, второе нажатие
        # уже окажется на ленте справа — не даём ему переключить ученика.
        self._sidebar_click_guard_until = time.monotonic() + 0.5
        self._activate_card(instance_id)

    def _on_sidebar_clicked(self, instance_id: str) -> None:
        if self._closing:
            return
        if time.monotonic() < self._sidebar_click_guard_until:
            return
        if instance_id and instance_id != self._focus_id:
            self._enter_focus(instance_id)

    def _activate_card(self, instance_id: str) -> None:
        info = self._card_cache.get(instance_id) or self._card_info(instance_id)
        if not info:
            return
        if not info["connected"] and not info["supports_lan"]:
            if info["supports_smb"]:
                # Старая версия: сразу открываем привычный просмотр через SMB.
                self._open_fallback(instance_id)
                return
        self._enter_focus(instance_id)

    def _enter_focus(self, instance_id: str) -> None:
        if self._closing or not instance_id:
            return
        if instance_id != self._focus_id:
            self._set_control(False, log=False)
            previous = self._focus_id
            self._focus_id = instance_id
            if previous:
                # set_config запоминает режим даже без связи: если ученик
                # переподключится, он сразу получит лёгкую сетку.
                self._server.set_config(
                    previous, lan_monitor.grid_config(), force=True
                )
            if self._server.is_connected(instance_id):
                self._server.set_config(
                    instance_id, lan_monitor.focus_config(), force=True
                )
            self._focus_frames = 0
            self._focus_started = time.monotonic()
            self._focus_frame_info = None
            self._focus_stamp = ""
            self.canvas.clear_image()
            self._selected_id = instance_id
            self._sync_selection()
            self._refresh_focus_placeholder()
            self._show_focus_page()
            self._refresh_focus_status()
            self.canvas.setFocus(Qt.OtherFocusReason)
        else:
            self._selected_id = instance_id
            self._sync_selection()
            self._show_focus_page()
            self._refresh_focus_status()

    def _exit_focus(self) -> None:
        if self._closing or not self._focus_id:
            self._show_grid_page()
            return
        self._set_control(False, log=False)
        self._set_fullscreen(False)
        previous = self._focus_id
        self._focus_id = ""
        self.canvas.clear_image()
        self._server.set_config(previous, lan_monitor.grid_config(), force=True)
        self._focus_frames = 0
        self._focus_frame_info = None
        self._focus_stamp = ""
        self._sync_selection()
        self._show_grid_page()

    def _refresh_focus_placeholder(self) -> None:
        info = self._card_cache.get(self._focus_id) or self._card_info(self._focus_id)
        if not info:
            self.canvas.set_placeholder("Компьютер не найден в списке.")
            return
        if info["connected"]:
            self.canvas.set_placeholder("Ученик на связи. Ожидание первого кадра…")
            return
        if info["supports_lan"]:
            text = (
                "Ученик ещё не подключился к прямому каналу.\n"
                f"Версия {info['version'] or '?'} • порт {self._server.port}\n\n"
                "Проверьте брандмауэр на этом компьютере (входящее правило для "
                "порта) или откройте просмотр кнопкой «Через общую папку»."
            )
        elif info["supports_smb"]:
            text = (
                f"Версия {info['version'] or '?'} не поддерживает прямой канал.\n"
                "Нажмите «Через общую папку» — откроется медленный просмотр (SMB)."
            )
        else:
            text = (
                f"Версия {info['version'] or '?'} слишком старая: ей нужен "
                f"выпуск {lan_monitor.LAN_MONITOR_MIN_VERSION}+ для прямого "
                "канала или "
                f"{remote_assist.MIN_CLIENT_VERSION}+ для просмотра через "
                "общую папку. Обновите OfflineOGE на компьютере ученика."
            )
        self.canvas.set_placeholder(text)

    def _refresh_focus_status(self) -> None:
        if not self._focus_id:
            return
        info = self._card_cache.get(self._focus_id) or self._card_info(self._focus_id)
        if not info:
            return
        connected = bool(info["connected"])
        shown = str(info["shown"])
        student = str(info["student"] or info["username"] or "ученик не выбран")
        self.focus_title.setText(f"{shown} — {student}")

        if connected:
            chip_text = "Прямой канал"
            chip_style = (
                f"padding: 3px 10px; border-radius: 10px; font-size: 11px;"
                f" font-weight: 700; background: {Theme.SUCCESS_LIGHT};"
                f" color: #166534;"
            )
        elif info["supports_lan"]:
            chip_text = "Ожидание"
            chip_style = (
                f"padding: 3px 10px; border-radius: 10px; font-size: 11px;"
                f" font-weight: 700; background: {Theme.WARNING_LIGHT};"
                f" color: #9A3412;"
            )
        else:
            chip_text = "Нет прямого канала"
            chip_style = (
                f"padding: 3px 10px; border-radius: 10px; font-size: 11px;"
                f" font-weight: 700; background: {Theme.BG_CARD};"
                f" color: {Theme.TEXT_TERTIARY};"
            )
        self.focus_chip.setText(chip_text)
        self.focus_chip.setStyleSheet(chip_style)

        self.fallback_btn.setEnabled(bool(info["supports_smb"]))
        if info["supports_smb"]:
            self.fallback_btn.setToolTip(_FALLBACK_HINT)
        elif info["supports_lan"]:
            self.fallback_btn.setToolTip(
                "Просмотр через общую папку доступен с версии "
                f"{remote_assist.MIN_CLIENT_VERSION}+."
            )
        else:
            self.fallback_btn.setToolTip(_FALLBACK_HINT)

        allowed = bool(info["allow_control"])
        if connected and allowed:
            self.control_btn.setEnabled(True)
            if self._control_on:
                restyle_button(self.control_btn, "danger")
                self.control_btn.setText("Остановить управление")
                self.control_btn.setToolTip(
                    "Выключить удалённое управление (или нажмите Esc на холсте)"
                )
            else:
                restyle_button(self.control_btn, "primary")
                self.control_btn.setText("Управление")
                self.control_btn.setToolTip(
                    "Включить управление мышью, колесом и клавиатурой ученика"
                )
        else:
            self.control_btn.setEnabled(False)
            restyle_button(self.control_btn, "secondary")
            self.control_btn.setText("Управление")
            self.control_btn.setToolTip(
                "Ученик запретил удалённое управление"
                if connected
                else "Управление станет доступно после подключения ученика"
            )

        if not connected:
            self._refresh_focus_placeholder()
            if not info["supports_lan"]:
                if info["supports_smb"]:
                    text = (
                        f"Версия {info['version'] or '?'} не поддерживает прямой "
                        "канал. Нажмите «Через общую папку» — откроется медленный "
                        "просмотр (SMB)."
                    )
                else:
                    text = (
                        f"Версия {info['version'] or '?'} слишком старая. Нужна "
                        f"{lan_monitor.LAN_MONITOR_MIN_VERSION}+ для прямого "
                        f"канала или {remote_assist.MIN_CLIENT_VERSION}+ для "
                        "общей папки. Обновите программу на компьютере ученика."
                    )
            else:
                text = (
                    f"Ученик не подключён к прямому каналу (версия "
                    f"{info['version'] or '?'}). Ждём подключения… Если не "
                    f"подключается — проверьте брандмауэр (порт "
                    f"{self._server.port}) или откройте «Через общую папку»."
                )
        elif self._focus_frames <= 0:
            text = "Ученик на связи. Ожидание первого кадра…"
        else:
            elapsed = max(0.5, time.monotonic() - self._focus_started)
            fps = self._focus_frames / elapsed
            width, height, kb = self._focus_frame_info or (0, 0, 0)
            if self._control_on:
                mode = "Управление включено — Esc, чтобы выйти"
            elif not allowed:
                mode = "Просмотр (ученик запретил управление)"
            else:
                mode = "Просмотр"
            text = (
                f"Кадр {self._focus_stamp or '—'} • {width}×{height} • "
                f"{kb} КБ • ~{fps:.0f} кадр/с • {mode}"
            )
        self.focus_status.setText(text)

    # -------------------------------------------------------- remote control
    def _toggle_control(self) -> None:
        self._set_control(not self._control_on)

    def _release_control(self) -> None:
        self._set_control(False)

    def _set_control(self, enabled: bool, *, log: bool = True) -> None:
        enabled = bool(enabled)
        if enabled:
            if not self._focus_id:
                return
            info = self._card_cache.get(self._focus_id) or self._card_info(self._focus_id)
            if not info or not info["connected"] or not info["allow_control"]:
                self._refresh_focus_status()
                return
            if self._control_on:
                return
            answer = QMessageBox.question(
                self,
                "Удалённое управление",
                f"Включить управление компьютером {info['shown']}?\n\n"
                "Клики, колесо мыши и нажатия клавиш будут выполняться на "
                "компьютере ученика.\n\n"
                "Выйти из режима управления: Esc на холсте или кнопка "
                "«Остановить управление».",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
            self._control_on = True
            self.canvas.set_control_enabled(True)
            self.canvas.setFocus(Qt.OtherFocusReason)
            if log:
                log_action(
                    "Монитор класса: включено удалённое управление — "
                    f"{info['shown']} ({info['student'] or info['username'] or 'ученик не выбран'})"
                )
        else:
            if not self._control_on:
                self.canvas.set_control_enabled(False)
                self._refresh_focus_status()
                return
            info = self._card_cache.get(self._focus_id) or self._card_info(self._focus_id)
            self.canvas.set_control_enabled(False)
            self._control_on = False
            if log and info:
                log_action(
                    "Монитор класса: выключено удалённое управление — "
                    f"{info['shown']}"
                )
        self._refresh_focus_status()

    def _send_mouse(self, payload: dict) -> None:
        if (
            not self._control_on
            or not self._focus_id
            or not self._server.is_connected(self._focus_id)
        ):
            return
        self._server.send(self._focus_id, "mouse", payload)

    def _send_wheel(self, payload: dict) -> None:
        if (
            not self._control_on
            or not self._focus_id
            or not self._server.is_connected(self._focus_id)
        ):
            return
        self._server.send(self._focus_id, "wheel", payload)

    def _send_key(self, payload: dict) -> None:
        if (
            not self._control_on
            or not self._focus_id
            or not self._server.is_connected(self._focus_id)
        ):
            return
        self._server.send(self._focus_id, "key", payload)

    # ------------------------------------------------------- SMB fallback path
    def _open_fallback_for_focus(self) -> None:
        if self._focus_id:
            self._open_fallback(self._focus_id)

    def _entry_for_fallback(
        self, instance_id: str
    ) -> presence.PresenceEntry | None:
        entry = self._known_entries.get(instance_id)
        if entry is not None:
            return entry
        meta = self._connected_meta.get(instance_id) or {}
        if not meta and not self._card_cache.get(instance_id):
            return None
        now = time.time()
        return presence.PresenceEntry(
            instance_id=instance_id,
            computer_name=str(meta.get("computer") or ""),
            username=str(meta.get("user") or ""),
            started_at=now,
            updated_at=now,
            student=str(meta.get("student") or ""),
            section="",
            version=str(meta.get("version") or ""),
        )

    def _open_fallback(self, instance_id: str) -> None:
        if self._closing or not self.base_path:
            return
        info = self._card_cache.get(instance_id) or self._card_info(instance_id)
        if not info or not info["supports_smb"]:
            return
        entry = self._entry_for_fallback(instance_id)
        if entry is None:
            return
        if self._fallback_window is not None:
            try:
                if (
                    self._fallback_window.isVisible()
                    and getattr(self._fallback_window, "instance_id", "") == instance_id
                ):
                    self._fallback_window.show()
                    self._fallback_window.raise_()
                    self._fallback_window.activateWindow()
                    return
                self._fallback_window.close()
            except RuntimeError:
                # Окно уже закрыто пользователем и удалено (WA_DeleteOnClose).
                pass
            self._fallback_window = None
        try:
            window = RemoteViewWindow(entry, self.base_path, self)
        except Exception as exc:  # noqa: BLE001 — запасной путь не должен ронять монитор
            QMessageBox.warning(
                self,
                "Просмотр через общую папку",
                f"Не удалось открыть окно просмотра: {exc}",
            )
            return
        # Не подключаем destroyed к общему полю: старое окно может быть
        # удалено уже после открытия нового и сбросило бы ссылку на него.
        # Устаревшую ссылку ловит RuntimeError при следующем обращении.
        window.setAttribute(Qt.WA_DeleteOnClose, True)
        self._fallback_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    # --------------------------------------------------------- window events
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._closing:
            self._refresh_timer.start()
            self._endpoint_timer.start()
            self._stale_timer.start()
            self._refresh_endpoint()
            self._refresh()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._closing:
            super().closeEvent(event)
            return
        self._closing = True
        self._refresh_timer.stop()
        self._endpoint_timer.stop()
        self._stale_timer.stop()
        if self._control_on:
            self.canvas.set_control_enabled(False)
            self._control_on = False
        self._loader.close()
        self._endpoint_loader.close()

        # Доска класса закрывается до остановки сервера, чтобы успеть
        # отправить ученикам команду «спрятать доску».
        broadcast = self._broadcast_window
        self._broadcast_window = None
        if broadcast is not None:
            try:
                broadcast.close()
            except RuntimeError:
                pass

        # Забираем ключ до остановки сервера: он нужен только для удаления
        # своего приглашения (сам ключ нигде не печатается).
        token = self._server.token
        self._server.stop()

        fallback = self._fallback_window
        self._fallback_window = None
        if fallback is not None:
            try:
                fallback.close()
            except Exception:  # noqa: BLE001
                pass

        if self.base_path and token:
            base_path = self.base_path

            def cleanup_endpoint() -> None:
                # Тот же замок, что и у фоновой записи: удаление выполняется
                # строго после неё, поэтому приглашение не «воскреснет».
                with self._endpoint_lock:
                    lan_monitor.remove_endpoint(base_path, token)

            threading.Thread(
                target=cleanup_endpoint,
                name="lan-monitor-endpoint-cleanup",
                daemon=True,
            ).start()
        log_action("Монитор класса: окно закрыто")
        super().closeEvent(event)


__all__ = ["LanMonitorWindow"]
