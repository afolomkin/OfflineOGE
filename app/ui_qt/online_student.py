"""Удалённая помощь через интернет: сторона ученика.

Ученик открывает компактное окно «Онлайн-помощь», получает 6-значный код
(например, ``482-915``) и сообщает его учителю.

После подключения учитель:
* видит текущее окно OfflineOGE ученика (включая все штрихи ученика на
  черновике, ответы и открытые диалоги);
* рисует подсказки поверх окна и подсвечивает элементы лазерной указкой;
* при включённом флаге «Разрешить управление» может кликать, прокручивать
  и вводить текст строго внутри окон OfflineOGE (без доступа к рабочему
  столу Windows ученика).
"""

from __future__ import annotations

import time
import zlib
from typing import Any

from PySide6.QtCore import (
    QBuffer,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QThread,
    QTimer,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import online_assist, presence
from app.ui_qt.design.widgets import Card, make_button, tint
from app.ui_qt.online_transport import OnlinePeerChannel
from app.ui_qt.theme import Theme
from app.version import APP_VERSION


def _qt_button(name: str) -> Qt.MouseButton:
    key = str(name or "left").lower()
    if key == "right":
        return Qt.RightButton
    if key == "middle":
        return Qt.MiddleButton
    return Qt.LeftButton


def _qt_modifiers(mask: int) -> Qt.KeyboardModifiers:
    mods = Qt.NoModifier
    if mask & 1:
        mods |= Qt.ShiftModifier
    if mask & 2:
        mods |= Qt.ControlModifier
    if mask & 4:
        mods |= Qt.AltModifier
    return mods


class OnlineTeacherOverlay(QWidget):
    """Прозрачный слой поверх окна ученика: штрихи учителя и лазерная указка."""

    LASER_TTL_S = 1.6

    def __init__(self) -> None:
        super().__init__(None)
        self.setProperty("_oge_online_ignore", True)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._target: QWidget | None = None
        self._strokes: list[dict] = []
        self._laser: tuple[float, float] | None = None
        self._laser_at = 0.0

        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(250)
        self._fade_timer.timeout.connect(self._check_laser_expiry)

    def set_target(self, target: QWidget | None) -> None:
        if target is self._target:
            self.refresh_geometry()
            return
        self._target = target
        self._sync_visibility()

    def set_strokes(self, strokes: list[dict]) -> None:
        self._strokes = strokes if isinstance(strokes, list) else []
        self._sync_visibility()

    def set_laser(self, point: tuple[float, float] | None) -> None:
        if point is None:
            self._laser = None
            self._fade_timer.stop()
        else:
            self._laser = (
                max(0.0, min(1.0, float(point[0]))),
                max(0.0, min(1.0, float(point[1]))),
            )
            self._laser_at = time.monotonic()
            if not self._fade_timer.isActive():
                self._fade_timer.start()
        self._sync_visibility()

    def clear_all(self) -> None:
        self._strokes = []
        self._laser = None
        self._fade_timer.stop()
        self.hide()

    def _check_laser_expiry(self) -> None:
        if self._laser is None:
            self._fade_timer.stop()
            return
        if time.monotonic() - self._laser_at >= self.LASER_TTL_S:
            self._laser = None
            self._fade_timer.stop()
            self._sync_visibility()

    def _sync_visibility(self) -> None:
        has_content = bool(self._strokes) or (self._laser is not None)
        if not has_content or self._target is None or not self._target.isVisible():
            self.hide()
            return
        self.refresh_geometry()
        self.show()
        self.raise_()
        self.update()

    def refresh_geometry(self) -> None:
        target = self._target
        if target is None or not target.isVisible():
            self.hide()
            return
        top_left = target.mapToGlobal(QPoint(0, 0))
        rect = QRect(top_left.x(), top_left.y(), target.width(), target.height())
        if self.geometry() != rect:
            self.setGeometry(rect)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.transparent)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.setRenderHint(QPainter.Antialiasing, True)

        width_scale = max(0.6, self.width() / 1280.0)
        for stroke in self._strokes:
            if not isinstance(stroke, dict):
                continue
            points = stroke.get("points") or []
            if not points:
                continue
            color = QColor(str(stroke.get("color") or "#EF4444"))
            if not color.isValid():
                color = QColor("#EF4444")
            pen = QPen(color)
            try:
                pen.setWidthF(
                    max(1.8, float(stroke.get("width") or 3.2) * width_scale)
                )
            except (TypeError, ValueError):
                pen.setWidthF(3.2)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)

            if len(points) == 1:
                px = float(points[0][0]) * self.width()
                py = float(points[0][1]) * self.height()
                painter.drawPoint(QPointF(px, py))
                continue

            path = QPainterPath()
            first = True
            for pt in points:
                try:
                    x = float(pt[0]) * self.width()
                    y = float(pt[1]) * self.height()
                except (TypeError, ValueError, IndexError):
                    continue
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
            if not first:
                painter.drawPath(path)

        if self._laser is not None:
            lx = self._laser[0] * self.width()
            ly = self._laser[1] * self.height()
            radius = max(14.0, 20.0 * width_scale)
            grad = QRadialGradient(QPointF(lx, ly), radius)
            grad.setColorAt(0.0, QColor(239, 68, 68, 245))
            grad.setColorAt(0.35, QColor(239, 68, 68, 175))
            grad.setColorAt(1.0, QColor(239, 68, 68, 0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(lx, ly), radius, radius)
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawEllipse(QPointF(lx, ly), 3.2, 3.2)


class _FrameEncodeWorker(QObject):
    """Сжатие QImage в JPEG вне главного потока Qt."""

    encoded = Signal(bytes, int, int, bool)

    KEEPALIVE_S = 3.5

    def __init__(self) -> None:
        super().__init__()
        self._last_digest: int | None = None
        self._last_sent_at = 0.0

    @Slot()
    def reset_cache(self) -> None:
        self._last_digest = None
        self._last_sent_at = 0.0

    @Slot(object, int, int, bool, int, int)
    def encode(
        self,
        image: QImage,
        max_width: int,
        quality: int,
        force: bool,
        orig_w: int,
        orig_h: int,
    ) -> None:
        if not isinstance(image, QImage) or image.isNull():
            self.encoded.emit(b"", orig_w, orig_h, True)
            return
        thumb = image.scaled(
            64, 36, Qt.IgnoreAspectRatio, Qt.FastTransformation
        ).convertToFormat(QImage.Format_Grayscale8)
        digest = zlib.crc32(bytes(thumb.constBits()))
        now = time.monotonic()
        if (
            not force
            and digest == self._last_digest
            and now - self._last_sent_at < self.KEEPALIVE_S
        ):
            self.encoded.emit(b"", orig_w, orig_h, True)
            return

        if image.width() > max_width:
            image = image.scaledToWidth(max_width, Qt.FastTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        try:
            ok = image.save(buf, "JPEG", quality)
            raw = bytes(buf.data()) if ok else b""
        finally:
            buf.close()
        if raw:
            self._last_digest = digest
            self._last_sent_at = now
        self.encoded.emit(raw, orig_w, orig_h, False)


class OnlineStudentSession(QObject):
    """Управляет интернет-сеансом помощи на стороне ученика."""

    status_changed = Signal(str, str)  # (state, message)
    active_changed = Signal(bool)

    CAPTURE_MS = 260
    FAST_CAPTURE_MS = 55
    MAX_WIDTH = 1080
    JPEG_QUALITY = 48

    _encode_now = Signal(object, int, int, bool, int, int)
    _reset_encoder_now = Signal()

    def __init__(self, main_window: QWidget) -> None:
        super().__init__(main_window)
        self.main_window = main_window
        self._code = online_assist.generate_code()
        self._allow_control = True
        self._state = "stopped"
        self._status_text = "Сеанс не запущен"
        self._teacher_name = ""

        self._encode_pending = False
        self._force_next_frame = False
        self._grabbed_widget: QWidget | None = None
        self._pressed_buttons = Qt.NoButton
        self._focused_widget: QWidget | None = None
        self._hooked_canvas = None
        self._dialog: OnlineStudentDialog | None = None

        self._overlay = OnlineTeacherOverlay()
        self._channel = OnlinePeerChannel("student", self)
        self._channel.state_changed.connect(self._on_channel_state)
        self._channel.peer_connected.connect(self._on_peer_connected)
        self._channel.peer_disconnected.connect(self._on_peer_disconnected)
        self._channel.packet_received.connect(self._on_packet)

        self._thread: QThread | None = QThread()
        self._thread.setObjectName("online-assist-encoder")
        self._encoder: _FrameEncodeWorker | None = _FrameEncodeWorker()
        self._encoder.moveToThread(self._thread)
        self._encode_now.connect(self._encoder.encode, Qt.QueuedConnection)
        self._reset_encoder_now.connect(
            self._encoder.reset_cache, Qt.QueuedConnection
        )
        self._encoder.encoded.connect(self._on_frame_encoded)
        self._thread.start()

        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(self.CAPTURE_MS)
        self._capture_timer.timeout.connect(self._capture_tick)

        self._fast_timer = QTimer(self)
        self._fast_timer.setSingleShot(True)
        self._fast_timer.setInterval(self.FAST_CAPTURE_MS)
        self._fast_timer.timeout.connect(self._fast_capture)

    # --------------------------------------------------------------- public API
    @property
    def code(self) -> str:
        return self._code

    @property
    def is_running(self) -> bool:
        return self._channel.is_running

    @property
    def is_paired(self) -> bool:
        return self._channel.is_paired

    @property
    def allow_control(self) -> bool:
        return self._allow_control

    @property
    def state(self) -> str:
        return self._state

    @property
    def status_text(self) -> str:
        return self._status_text

    def regenerate_code(self) -> str:
        was_running = self.is_running
        self._code = online_assist.generate_code()
        if was_running:
            self.start()
        return self._code

    def set_allow_control(self, allowed: bool) -> None:
        self._allow_control = bool(allowed)
        if not self._allow_control:
            self._grabbed_widget = None
            self._pressed_buttons = Qt.NoButton
        if self._channel.is_paired:
            self._channel.send_packet(
                "meta", self._student_info()
            )

    def start(self, *, direct_host: str = "") -> None:
        self._overlay.clear_all()
        self._reset_encoder_now.emit()
        self._force_next_frame = True
        info = self._student_info()
        clean_host = str(direct_host or "").strip()
        if clean_host:
            self._channel.start_direct_client(self._code, clean_host, info)
        else:
            self._channel.start_relay(self._code, info)
        self.active_changed.emit(True)

    def stop(self) -> None:
        self._capture_timer.stop()
        self._fast_timer.stop()
        self._grabbed_widget = None
        self._pressed_buttons = Qt.NoButton
        self._overlay.clear_all()
        self._channel.stop()
        self._set_status("stopped", "Сеанс не запущен")
        self.active_changed.emit(False)

    def shutdown(self) -> None:
        """Полное завершение при выходе из приложения."""
        self.stop()
        self._overlay.close()
        if self._dialog is not None:
            self._dialog.close()
            self._dialog = None
        thread = self._thread
        if thread is not None:
            thread.quit()
            if not thread.wait(1500):
                thread.terminate()
                thread.wait(300)
        self._thread = None
        self._encoder = None

    def show_dialog(self, parent: QWidget | None = None) -> OnlineStudentDialog:
        if self._dialog is None:
            self._dialog = OnlineStudentDialog(self, parent or self.main_window)
        if not self.is_running:
            self.start()
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()
        return self._dialog

    def notify_content_changed(self) -> None:
        """Вызывается при штрихах ученика на холсте для мгновенной отправки."""
        if self._channel.is_paired and not self._fast_timer.isActive():
            self._force_next_frame = True
            self._fast_timer.start()

    # ----------------------------------------------------------------- helpers
    def _student_info(self) -> dict[str, Any]:
        student_label = ""
        active_test = getattr(self.main_window, "_active_test", None)
        if active_test is not None and getattr(active_test, "session", None):
            sess = active_test.session
            parts = [sess.klass, sess.lname, sess.fname]
            student_label = " ".join(str(p).strip() for p in parts if p)
        if not student_label:
            lname = str(getattr(_state, "surname_var", "") or "").strip()
            fname = str(getattr(_state, "name_var", "") or "").strip()
            klass = str(getattr(_state, "class_var", "") or "").strip()
            student_label = " ".join(p for p in (klass, lname, fname) if p)
        return {
            "computer": presence.computer_name(),
            "user": presence.current_user(),
            "student": student_label,
            "version": APP_VERSION,
            "allow_control": self._allow_control,
        }

    def _set_status(self, state: str, text: str) -> None:
        self._state = state
        self._status_text = text
        self.status_changed.emit(state, text)

    def _active_target(self) -> QWidget | None:
        """Возвращает текущее рабочее окно OfflineOGE (кроме служебных окон помощи)."""
        app = QApplication.instance()
        if app is not None:
            modal = app.activeModalWidget()
            if (
                modal is not None
                and modal.isVisible()
                and not modal.property("_oge_online_ignore")
            ):
                return modal
            active = app.activeWindow()
            if (
                active is not None
                and active is not self.main_window
                and active.isVisible()
                and not active.property("_oge_online_ignore")
            ):
                return active

        test_win = getattr(self.main_window, "_active_test", None)
        if test_win is not None and test_win.isVisible():
            self._ensure_canvas_hook(test_win)
            return test_win
        if self.main_window is not None and self.main_window.isVisible():
            return self.main_window
        return None

    def _ensure_canvas_hook(self, test_win: QWidget) -> None:
        canvas = getattr(test_win, "canvas", None)
        if canvas is None or canvas is self._hooked_canvas:
            return
        self._hooked_canvas = canvas
        sig = getattr(canvas, "strokes_changed", None)
        if sig is not None:
            try:
                sig.connect(self.notify_content_changed)
            except Exception:
                pass

    # ---------------------------------------------------------- channel events
    def _on_channel_state(self, state: str, text: str) -> None:
        if state == "paired" and self._teacher_name:
            via = self._channel.active_relay_name
            suffix = f" · {via}" if via else ""
            text = f"Учитель подключён ({self._teacher_name}{suffix})"
        self._set_status(state, text)

    def _on_peer_connected(self, meta: dict) -> None:
        self._teacher_name = str(meta.get("viewer") or "учитель").strip()
        via = self._channel.active_relay_name
        suffix = f" · {via}" if via else ""
        self._set_status("paired", f"Учитель подключён ({self._teacher_name}{suffix})")
        self._reset_encoder_now.emit()
        self._force_next_frame = True
        self._channel.send_packet("meta", self._student_info())
        self._capture_timer.start()
        self._capture_tick()

    def _on_peer_disconnected(self) -> None:
        self._teacher_name = ""
        self._capture_timer.stop()
        self._overlay.clear_all()
        self._grabbed_widget = None
        self._pressed_buttons = Qt.NoButton

    def _on_packet(self, msg_type: str, meta: dict, _binary: bytes) -> None:
        if msg_type == "strokes":
            strokes = meta.get("strokes")
            target = self._active_target()
            self._overlay.set_target(target)
            self._overlay.set_strokes(strokes if isinstance(strokes, list) else [])
            return
        if msg_type == "laser":
            pt = meta.get("point")
            target = self._active_target()
            self._overlay.set_target(target)
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                self._overlay.set_laser((float(pt[0]), float(pt[1])))
            else:
                self._overlay.set_laser(None)
            return
        if msg_type == "request_frame":
            self._force_next_frame = True
            self.notify_content_changed()
            return
        if not self._allow_control:
            return
        if msg_type == "mouse":
            QTimer.singleShot(0, lambda m=dict(meta): self._inject_mouse(m))
        elif msg_type == "wheel":
            QTimer.singleShot(0, lambda m=dict(meta): self._inject_wheel(m))
        elif msg_type == "key":
            QTimer.singleShot(0, lambda m=dict(meta): self._inject_key(m))

    # ----------------------------------------------------------- frame capture
    def _fast_capture(self) -> None:
        self._force_next_frame = True
        self._capture_tick()

    def _capture_tick(self) -> None:
        if not self._channel.is_paired or self._encode_pending:
            return
        if not self._channel.can_send_heavy():
            return
        target = self._active_target()
        if target is None:
            return
        test_win = getattr(self.main_window, "_active_test", None)
        if test_win is not None:
            self._ensure_canvas_hook(test_win)

        self._overlay.set_target(target)
        self._overlay.refresh_geometry()

        try:
            pixmap = target.grab()
        except Exception:
            return
        if pixmap.isNull():
            return
        image = pixmap.toImage()
        if image.isNull():
            return

        force = self._force_next_frame
        self._force_next_frame = False
        self._encode_pending = True
        self._encode_now.emit(
            image,
            self.MAX_WIDTH,
            self.JPEG_QUALITY,
            force,
            int(target.width()),
            int(target.height()),
        )

    def _on_frame_encoded(
        self, raw: bytes, orig_w: int, orig_h: int, skipped: bool
    ) -> None:
        self._encode_pending = False
        if skipped or not raw or not self._channel.is_paired:
            return
        self._channel.send_packet(
            "frame",
            {
                "w": orig_w,
                "h": orig_h,
                "allow_control": self._allow_control,
            },
            raw,
        )

    # -------------------------------------------------- sandboxed UI injection
    @staticmethod
    def _widget_alive(widget: QWidget | None) -> bool:
        if widget is None:
            return False
        try:
            return widget.isVisible()
        except RuntimeError:
            return False

    def _inject_mouse(self, meta: dict) -> None:
        target = self._active_target()
        if target is None:
            return
        try:
            nx = max(0.0, min(1.0, float(meta.get("x", 0.0))))
            ny = max(0.0, min(1.0, float(meta.get("y", 0.0))))
        except (TypeError, ValueError):
            return
        action = str(meta.get("action") or "")
        button = _qt_button(str(meta.get("btn") or "left"))
        mods = _qt_modifiers(int(meta.get("mods") or 0))

        pt = QPoint(
            int(round(nx * max(1, target.width() - 1))),
            int(round(ny * max(1, target.height() - 1))),
        )

        if action in ("move", "release") and self._widget_alive(self._grabbed_widget):
            child = self._grabbed_widget
        else:
            child = target.childAt(pt) or target

        if child is None or child.property("_oge_online_ignore"):
            return

        local_pt = child.mapFrom(target, pt)
        local_pos = QPointF(local_pt)
        scene_pos = QPointF(pt)
        global_pos = QPointF(child.mapToGlobal(local_pt))

        if action == "press":
            self._pressed_buttons |= button
            self._grabbed_widget = child
            if child.focusPolicy() != Qt.NoFocus:
                child.setFocus(Qt.MouseFocusReason)
                self._focused_widget = child
            ev_type = QEvent.MouseButtonPress
            ev_btn = button
        elif action == "dblclick":
            self._pressed_buttons |= button
            self._grabbed_widget = child
            if child.focusPolicy() != Qt.NoFocus:
                child.setFocus(Qt.MouseFocusReason)
                self._focused_widget = child
            ev_type = QEvent.MouseButtonDblClick
            ev_btn = button
        elif action == "move":
            ev_type = QEvent.MouseMove
            ev_btn = Qt.NoButton
        elif action == "release":
            ev_type = QEvent.MouseButtonRelease
            ev_btn = button
            self._pressed_buttons &= ~button
            if self._pressed_buttons == Qt.NoButton:
                self._grabbed_widget = None
        else:
            return

        ev = QMouseEvent(
            ev_type,
            local_pos,
            scene_pos,
            global_pos,
            ev_btn,
            self._pressed_buttons,
            mods,
        )
        QApplication.sendEvent(child, ev)
        if action in ("press", "release", "dblclick") or self._pressed_buttons != Qt.NoButton:
            self.notify_content_changed()

    def _inject_wheel(self, meta: dict) -> None:
        target = self._active_target()
        if target is None:
            return
        try:
            nx = max(0.0, min(1.0, float(meta.get("x", 0.5))))
            ny = max(0.0, min(1.0, float(meta.get("y", 0.5))))
            dx = int(meta.get("dx") or 0)
            dy = int(meta.get("dy") or 0)
        except (TypeError, ValueError):
            return
        mods = _qt_modifiers(int(meta.get("mods") or 0))
        pt = QPoint(
            int(round(nx * max(1, target.width() - 1))),
            int(round(ny * max(1, target.height() - 1))),
        )
        child = target.childAt(pt) or target
        if child.property("_oge_online_ignore"):
            return
        local_pt = child.mapFrom(target, pt)
        ev = QWheelEvent(
            QPointF(local_pt),
            QPointF(child.mapToGlobal(local_pt)),
            QPoint(0, 0),
            QPoint(dx, dy),
            Qt.NoButton,
            mods,
            Qt.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(child, ev)
        self.notify_content_changed()

    def _inject_key(self, meta: dict) -> None:
        target = self._active_target()
        if target is None:
            return
        action = str(meta.get("action") or "press")
        try:
            key = int(meta.get("key") or 0)
        except (TypeError, ValueError):
            key = 0
        text = str(meta.get("text") or "")
        mods = _qt_modifiers(int(meta.get("mods") or 0))

        dest = None
        if self._widget_alive(self._focused_widget) and target.isAncestorOf(
            self._focused_widget
        ):
            dest = self._focused_widget
        if dest is None:
            fw = target.focusWidget()
            dest = fw if fw is not None else target

        if action == "release":
            ev_rel = QKeyEvent(QEvent.KeyRelease, key, mods, text)
            QApplication.sendEvent(dest, ev_rel)
            return
        ev_press = QKeyEvent(QEvent.KeyPress, key, mods, text)
        QApplication.sendEvent(dest, ev_press)
        ev_rel = QKeyEvent(QEvent.KeyRelease, key, mods, text)
        QApplication.sendEvent(dest, ev_rel)
        self.notify_content_changed()


class OnlineStudentDialog(QDialog):
    """Компактное немодальное окно ученика с 6-значным кодом онлайн-помощи."""

    def __init__(
        self,
        session: OnlineStudentSession,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.setProperty("_oge_online_ignore", True)
        self.setWindowTitle("Онлайн-помощь учителя")
        self.setModal(False)
        self.setFixedWidth(430)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        title = QLabel("Удалённая помощь через интернет")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        root.addWidget(title)

        hint = QLabel(
            "Назовите этот 6-значный код учителю. Окно можно свернуть — "
            "помощь продолжит работать во время решения заданий."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_SECONDARY};"
        )
        root.addWidget(hint)

        code_card = Card(margins=(16, 14, 16, 14), spacing=10)
        code_row = QHBoxLayout()
        code_row.setSpacing(8)
        self.code_label = QLabel(online_assist.format_code(session.code))
        self.code_label.setAlignment(Qt.AlignCenter)
        self.code_label.setStyleSheet(
            f"font-size: 32px; font-weight: 800; letter-spacing: 3px;"
            f"color: {Theme.PRIMARY}; background-color: {tint(Theme.PRIMARY, 0.08)};"
            f"border: 1px solid {tint(Theme.PRIMARY, 0.28)};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 8px 14px;"
        )
        code_row.addWidget(self.code_label, 1)

        copy_btn = make_button("Копировать", "secondary", "fa5s.copy", height=38)
        copy_btn.clicked.connect(self._copy_code)
        code_row.addWidget(copy_btn)

        new_btn = make_button("", "secondary", "fa5s.sync-alt", height=38)
        new_btn.setFixedWidth(40)
        new_btn.setToolTip("Сгенерировать новый 6-значный код")
        new_btn.clicked.connect(self._new_code)
        code_row.addWidget(new_btn)
        code_card.body.addLayout(code_row)

        self.status_badge = QLabel(session.status_text)
        self.status_badge.setWordWrap(True)
        code_card.body.addWidget(self.status_badge)
        root.addWidget(code_card)

        self.control_cb = QCheckBox(
            "Разрешить учителю управлять мышью и клавиатурой в программе"
        )
        self.control_cb.setChecked(session.allow_control)
        self.control_cb.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
        )
        self.control_cb.toggled.connect(session.set_allow_control)
        root.addWidget(self.control_cb)

        direct_frame = QFrame()
        direct_layout = QHBoxLayout(direct_frame)
        direct_layout.setContentsMargins(0, 0, 0, 0)
        direct_layout.setSpacing(6)
        self.direct_input = QLineEdit()
        self.direct_input.setPlaceholderText(
            "Прямой адрес учителя IP:порт (необязательно)"
        )
        self.direct_input.setClearButtonEnabled(True)
        self.direct_input.setFixedHeight(32)
        direct_layout.addWidget(self.direct_input, 1)
        direct_btn = make_button("Подключить", "secondary", None, height=32)
        direct_btn.clicked.connect(self._reconnect_mode)
        direct_layout.addWidget(direct_btn)
        root.addWidget(direct_frame)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        hide_btn = make_button("Работать дальше", "primary", "fa5s.check")
        hide_btn.setToolTip("Скрыть это окно, оставив подключение учителя активным")
        hide_btn.clicked.connect(self.hide)
        actions.addWidget(hide_btn, 1)

        self.stop_btn = make_button(
            "Завершить сеанс", "danger", "fa5s.power-off"
        )
        self.stop_btn.clicked.connect(self._stop_and_close)
        actions.addWidget(self.stop_btn)
        root.addLayout(actions)

        session.status_changed.connect(self._apply_status)
        self._apply_status(session.state, session.status_text)

    def _copy_code(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(online_assist.format_code(self.session.code))
        self.status_badge.setText(
            f"Код {online_assist.format_code(self.session.code)} скопирован в буфер обмена"
        )

    def _new_code(self) -> None:
        code = self.session.regenerate_code()
        self.code_label.setText(online_assist.format_code(code))

    def _reconnect_mode(self) -> None:
        host = self.direct_input.text().strip()
        self.session.start(direct_host=host)

    def _stop_and_close(self) -> None:
        self.session.stop()
        self.hide()

    def _apply_status(self, state: str, text: str) -> None:
        self.code_label.setText(online_assist.format_code(self.session.code))
        if state == "paired":
            color, bg = Theme.SUCCESS_DARK, tint(Theme.SUCCESS, 0.14)
        elif state == "error":
            color, bg = Theme.DANGER, tint(Theme.DANGER, 0.14)
        elif state in ("connecting", "waiting"):
            color, bg = Theme.PRIMARY, tint(Theme.PRIMARY, 0.10)
        else:
            color, bg = Theme.TEXT_SECONDARY, Theme.BG_PANEL
        self.status_badge.setText(text)
        self.status_badge.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
            f"color: {color}; background-color: {bg};"
            f"border-radius: {Theme.RADIUS_SM}px; padding: 6px 10px;"
        )


__all__ = [
    "OnlineStudentDialog",
    "OnlineStudentSession",
    "OnlineTeacherOverlay",
]
