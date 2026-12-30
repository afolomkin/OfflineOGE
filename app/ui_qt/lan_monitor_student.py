"""«Монитор класса»: сторона ученика.

Пока учитель держит открытым окно монитора, в общей папке данных лежит
маленькое приглашение ``<данные>/remote/monitor.json``. Этот контроллер
замечает его (опрос в отдельном потоке, чтобы сетевая папка не подвешивала
интерфейс), сам подключается исходящим соединением к компьютеру учителя и
отправляет кадры всего рабочего стола: редко и мелко для сетки миниатюр,
крупнее и чаще — когда учитель открыл экран ученика на весь размер.

Дополнительно ученик принимает от учителя:
* рисунок пером и лазерную указку — прозрачным слоем поверх рабочего стола;
* управление мышью, колесом и клавиатурой (``SendInput`` Windows);
* команду «закрыть программу» (как в файловом удалённом просмотре).

Если прямого канала нет, приглашение не появится или соединение не
установится — тогда продолжает работать старый файловый просмотр.
"""

from __future__ import annotations

import atexit
import ctypes
import os
import sys
import time
import zlib
from typing import Any

from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QObject,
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
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from app import _state
from app.core import desktop_input, lan_monitor, presence, remote_assist
from app.ui_qt.class_board import StudentBoardWindow
from app.ui_qt.lan_transport import LanMonitorClient
from app.version import APP_VERSION

#: Потоки, которые не успели завершиться при выходе (зависшая сетевая папка).
#: Ссылки держим сами: уничтожение работающего QThread роняет процесс.
_DETACHED_THREADS: list[tuple[QThread, QObject]] = []


def _terminate_detached() -> None:
    for thread, _worker in _DETACHED_THREADS:
        try:
            if thread.isRunning():
                thread.terminate()
                thread.wait(300)
        except RuntimeError:
            pass
    _DETACHED_THREADS.clear()


atexit.register(_terminate_detached)


def _student_label(main_window: QWidget) -> str:
    """Подпись ученика из активного теста или профиля (как в онлайн-помощи)."""
    label = ""
    active_test = getattr(main_window, "_active_test", None)
    session = getattr(active_test, "session", None) if active_test is not None else None
    if session is not None:
        parts = [
            getattr(session, "klass", ""),
            getattr(session, "lname", ""),
            getattr(session, "fname", ""),
        ]
        label = " ".join(str(part).strip() for part in parts if part)
    if not label:
        label = " ".join(
            part
            for part in (
                str(getattr(_state, "class_var", "") or "").strip(),
                str(getattr(_state, "surname_var", "") or "").strip(),
                str(getattr(_state, "name_var", "") or "").strip(),
            )
            if part
        )
    return label


def _clean_strokes(strokes: object) -> list[dict]:
    """Проверенные штрихи: без мусора и без бесконечных списков точек."""
    if not isinstance(strokes, list):
        return []
    result: list[dict] = []
    for item in strokes[:400]:
        if not isinstance(item, dict):
            continue
        raw_points = item.get("points")
        if not isinstance(raw_points, (list, tuple)):
            continue
        points: list[tuple[float, float]] = []
        for point in raw_points[:4000]:
            try:
                x = float(point[0])
                y = float(point[1])
            except (TypeError, ValueError, IndexError):
                continue
            if x != x or y != y:  # NaN
                continue
            points.append((x, y))
        if not points:
            continue
        try:
            width = float(item.get("width") or 3.2)
        except (TypeError, ValueError):
            width = 3.2
        color = str(item.get("color") or "#EF4444")[:32]
        result.append(
            {
                "color": color,
                "width": max(1.0, min(24.0, width)),
                "points": points,
            }
        )
    return result


class DesktopOverlay(QWidget):
    """Прозрачный слой поверх всего рабочего стола: пометки и указка учителя."""

    LASER_TTL_S = 1.6

    def __init__(self) -> None:
        super().__init__(None)
        self.setProperty("_oge_lan_overlay", True)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.NoDropShadowWindowHint
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._strokes: list[dict] = []
        self._laser: tuple[float, float] | None = None
        self._laser_at = 0.0
        self._capture_excluded = False
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(250)
        self._fade_timer.timeout.connect(self._check_laser_expiry)

    # --------------------------------------------------------------- API
    def set_strokes(self, strokes: object) -> None:
        self._strokes = _clean_strokes(strokes)
        self._sync_visibility()

    def set_laser(self, point: tuple[float, float] | None) -> None:
        if point is None:
            self._laser = None
            self._fade_timer.stop()
        else:
            try:
                self._laser = (
                    max(0.0, min(1.0, float(point[0]))),
                    max(0.0, min(1.0, float(point[1]))),
                )
            except (TypeError, ValueError, IndexError):
                self._laser = None
                self._fade_timer.stop()
            else:
                self._laser_at = time.monotonic()
                if not self._fade_timer.isActive():
                    self._fade_timer.start()
        self._sync_visibility()

    def clear_all(self) -> None:
        self._strokes = []
        self._laser = None
        self._fade_timer.stop()
        self.hide()

    # ----------------------------------------------------------- internals
    def _check_laser_expiry(self) -> None:
        if self._laser is None:
            self._fade_timer.stop()
            return
        if time.monotonic() - self._laser_at >= self.LASER_TTL_S:
            self._laser = None
            self._fade_timer.stop()
            self._sync_visibility()

    def _apply_capture_exclusion(self) -> None:
        """Просит Windows не включать накладку в снимки экрана (Win10 2004+)."""
        if self._capture_excluded or sys.platform != "win32":
            return
        self._capture_excluded = True
        try:
            user32 = ctypes.windll.user32
            user32.SetWindowDisplayAffinity.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint,
            ]
            user32.SetWindowDisplayAffinity.restype = ctypes.c_int
            ok = user32.SetWindowDisplayAffinity(
                ctypes.c_void_p(int(self.winId())), 0x00000011
            )
            # На Windows старше 10 2004 код 0x11 не поддерживается: не
            # считаем попытку успешной и повторим после показа окна.
            if ok:
                self._capture_excluded = True
        except Exception:  # noqa: BLE001 — на старых Windows просто не исключим
            pass

    def _primary_rect(self) -> QRect:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QRect()
        return screen.geometry()

    def _sync_visibility(self) -> None:
        has_content = bool(self._strokes) or (self._laser is not None)
        rect = self._primary_rect()
        if not has_content or rect.isEmpty():
            self.hide()
            return
        if self.geometry() != rect:
            self.setGeometry(rect)
        if not self.isVisible():
            self.show()
        # Настройку исключения из захвата применяем уже к показанному окну:
        # до show() часть систем не принимает SetWindowDisplayAffinity.
        self._apply_capture_exclusion()
        self.raise_()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.transparent)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if not self._strokes and self._laser is None:
            return

        painter.setRenderHint(QPainter.Antialiasing, True)
        width_scale = max(0.6, self.width() / 1280.0)
        for stroke in self._strokes:
            points = stroke.get("points") or ()
            if not points:
                continue
            color = QColor(str(stroke.get("color") or "#EF4444"))
            if not color.isValid():
                color = QColor("#EF4444")
            pen = QPen(color)
            pen.setWidthF(max(1.8, float(stroke.get("width") or 3.2) * width_scale))
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)

            if len(points) == 1:
                painter.drawPoint(
                    QPointF(points[0][0] * self.width(), points[0][1] * self.height())
                )
                continue

            path = QPainterPath()
            first = True
            for point in points:
                x = float(point[0]) * self.width()
                y = float(point[1]) * self.height()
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


class _LanEncodeWorker(QObject):
    """Сжатие кадра всего экрана в JPEG вне главного потока Qt."""

    encoded = Signal(bytes, int, int, bool, int)  # raw, w, h, skipped, seq

    KEEPALIVE_S = 3.5

    def __init__(self) -> None:
        super().__init__()
        self._last_digest: int | None = None
        self._last_sent_at = 0.0

    @Slot()
    def reset_cache(self) -> None:
        self._last_digest = None
        self._last_sent_at = 0.0

    @Slot(object, int, int, str, int)
    def encode(
        self,
        image: QImage,
        max_width: int,
        quality: int,
        _mode: str,
        seq: int,
    ) -> None:
        if not isinstance(image, QImage) or image.isNull():
            self.encoded.emit(b"", 0, 0, True, seq)
            return
        orig_w, orig_h = int(image.width()), int(image.height())
        thumb = image.scaled(
            64, 36, Qt.IgnoreAspectRatio, Qt.FastTransformation
        ).convertToFormat(QImage.Format_Grayscale8)
        digest = zlib.crc32(bytes(thumb.constBits()))
        now = time.monotonic()
        if digest == self._last_digest and now - self._last_sent_at < self.KEEPALIVE_S:
            self.encoded.emit(b"", orig_w, orig_h, True, seq)
            return
        if image.width() > max_width:
            image = image.scaledToWidth(max_width, Qt.FastTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        try:
            ok = image.save(buffer, "JPEG", int(quality))
            raw = bytes(buffer.data()) if ok else b""
        finally:
            buffer.close()
        if raw:
            self._last_digest = digest
            self._last_sent_at = now
        self.encoded.emit(raw, orig_w, orig_h, not bool(raw), seq)


class _EndpointWorker(QObject):
    """Опрос файла-приглашения учителя в фоновом потоке (SMB не блокирует GUI)."""

    endpoint_read = Signal(object)  # dict | None

    def __init__(self) -> None:
        super().__init__()
        self._mtime = 0.0
        self._changed_at = 0.0
        self._cached: dict | None = None

    def _reset(self) -> None:
        self._mtime = 0.0
        self._changed_at = 0.0
        self._cached = None

    @Slot(str)
    def poll(self, base_path: str) -> None:
        if not base_path:
            self._reset()
            self.endpoint_read.emit(None)
            return
        path = lan_monitor.monitor_path(base_path)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            self._reset()
            self.endpoint_read.emit(None)
            return
        now = time.monotonic()
        if mtime != self._mtime:
            self._mtime = mtime
            self._changed_at = now
            cached = lan_monitor.read_endpoint(base_path)
            if cached is None:
                # Файл могли переписывать прямо сейчас — попробуем ещё раз
                # на следующем такте, не считая это изменением навсегда.
                self._mtime = 0.0
                self._cached = None
                self.endpoint_read.emit(None)
                return
            self._cached = cached
        data = self._cached
        if data is None or now - self._changed_at > lan_monitor.ENDPOINT_STALE_SECONDS:
            self.endpoint_read.emit(None)
            return
        self.endpoint_read.emit(dict(data))

    @Slot()
    def finish(self) -> None:
        QThread.currentThread().quit()


class LanMonitorStudent(QObject):
    """Ученик: замечает монитор учителя и отдаёт кадры рабочего стола."""

    #: Учитель попросил завершить программу (строка — кто именно).
    shutdown_requested = Signal(str)
    status_changed = Signal(str, str)

    POLL_MS = 1500
    RETRY_S = 4.0

    _poll_now = Signal(str)
    _encode_now = Signal(object, int, int, str, int)
    _reset_encoder_now = Signal()
    _finish_ep_now = Signal()

    def __init__(self, main_window: QWidget) -> None:
        super().__init__(main_window)
        self.main_window = main_window
        self.base_path = getattr(_state, "filepath", "") or ""
        self.instance_id = str(getattr(main_window, "_presence_instance", "") or "")
        self._enabled = True
        self._closing = False
        self._overlay = DesktopOverlay()
        self._board = StudentBoardWindow()
        self._client = LanMonitorClient(self)
        self._client.connected.connect(self._on_connected)
        self._client.disconnected.connect(self._on_disconnected)
        self._client.failed.connect(self._on_failed)
        self._client.packet_received.connect(self._on_packet)

        self._desired: dict | None = None
        self._desired_key: tuple = ()
        self._retry_at = 0.0
        self._poll_pending = False
        self._last_status: tuple[str, str] = ("", "")

        self._mode = "grid"
        self._max_width = lan_monitor.GRID_MAX_WIDTH
        self._quality = lan_monitor.GRID_QUALITY
        self._interval_ms = lan_monitor.GRID_INTERVAL_MS
        self._encode_pending = False
        self._encode_seq = 0
        self._pending_seq: int | None = None
        self._allow_control = True
        self._quitting = False
        self._frames_sent = 0
        self._last_error = ""

        # Поток кодирования кадров: QImage -> JPEG.
        self._encoder_thread: QThread | None = QThread()
        self._encoder_thread.setObjectName("lan-monitor-encoder")
        self._encoder: _LanEncodeWorker | None = _LanEncodeWorker()
        self._encoder.moveToThread(self._encoder_thread)
        self._encode_now.connect(self._encoder.encode, Qt.QueuedConnection)
        self._reset_encoder_now.connect(self._encoder.reset_cache, Qt.QueuedConnection)
        self._encoder.encoded.connect(self._on_encoded)
        self._encoder_thread.start()

        # Поток опроса приглашения в общей папке.
        self._ep_thread: QThread | None = QThread()
        self._ep_thread.setObjectName("lan-monitor-discovery")
        self._ep_worker: _EndpointWorker | None = _EndpointWorker()
        self._ep_worker.moveToThread(self._ep_thread)
        self._poll_now.connect(self._ep_worker.poll, Qt.QueuedConnection)
        self._finish_ep_now.connect(self._ep_worker.finish, Qt.QueuedConnection)
        self._ep_worker.endpoint_read.connect(self._on_endpoint)
        self._ep_thread.start()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self.POLL_MS)
        self._poll_timer.timeout.connect(self._poll_tick)
        self._poll_timer.start()

        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(self._interval_ms)
        self._capture_timer.timeout.connect(self._on_capture_tick)

        self._poll_tick()

    # ------------------------------------------------------------- lifecycle
    def shutdown(self) -> None:
        """Полное завершение при выходе из приложения."""
        if self._closing:
            return
        self._closing = True
        self._enabled = False
        self._poll_timer.stop()
        self._capture_timer.stop()
        self._overlay.clear_all()
        self._overlay.close()
        try:
            self._board.dismiss()
            self._board.close()
        except Exception:  # noqa: BLE001 — выход не должен падать из-за окна
            pass
        try:
            self._client.stop(silent=True)
        except Exception:  # noqa: BLE001
            pass

        thread = self._encoder_thread
        worker = self._encoder
        self._encoder_thread = None
        self._encoder = None
        if thread is not None:
            thread.quit()
            stopped = thread.wait(1500)
            if not stopped:
                thread.terminate()
                stopped = thread.wait(300)
            if not stopped:
                thread.setParent(None)
                if worker is not None:
                    _DETACHED_THREADS.append((thread, worker))

        thread = self._ep_thread
        worker = self._ep_worker
        self._ep_thread = None
        self._ep_worker = None
        if thread is not None:
            try:
                self._finish_ep_now.emit()
            except RuntimeError:
                pass
            stopped = thread.wait(1500)
            if not stopped:
                thread.quit()
                stopped = thread.wait(300)
            if not stopped:
                thread.terminate()
                stopped = thread.wait(300)
            if not stopped:
                thread.setParent(None)
                if worker is not None:
                    _DETACHED_THREADS.append((thread, worker))

    # ------------------------------------------------------- discovery (SMB)
    def _poll_tick(self) -> None:
        if not self._enabled or self._closing:
            return
        current = getattr(_state, "filepath", "") or ""
        if current:
            self.base_path = current
        if not self.base_path or self._poll_pending:
            return
        self._poll_pending = True
        self._poll_now.emit(self.base_path)

    def _on_endpoint(self, endpoint) -> None:
        self._poll_pending = False
        if not self._enabled or self._closing:
            return
        desired: dict | None = None
        if isinstance(endpoint, dict):
            host = str(endpoint.get("host") or "").strip()
            token = str(endpoint.get("token") or "").strip()
            try:
                port = int(endpoint.get("port") or 0)
            except (TypeError, ValueError):
                port = 0
            if host and token and 1 <= port <= 65535:
                desired = {"host": host, "port": port, "token": token}
        if (
            desired is not None
            and self.instance_id
            and str(endpoint.get("owner") or "") == self.instance_id
        ):
            # Это приглашение нашего же «Монитора класса»: компьютер учителя
            # не ученик. Иначе доска показалась бы поверх собственного пульта.
            desired = None
        if desired is None:
            was_active = self._client.is_active
            self._desired = None
            self._desired_key = ()
            self._retry_at = 0.0
            if was_active:
                # Учитель закрыл монитор: приглашение исчезло. Молча
                # отключаемся, чтобы не писать «связь потеряна».
                self._client.stop(silent=True)
            self._teardown_stream()
            if was_active:
                self._set_status("idle", "Монитор учителя закрыт")
            return

        key = (desired["host"], desired["port"], desired["token"])
        if key != self._desired_key:
            self._desired_key = key
            self._desired = desired
            self._retry_at = 0.0
            if self._client.is_active:
                self._client.stop(silent=True)
            self._teardown_stream()
            self._try_connect()
            return
        if not self._client.is_active and time.monotonic() >= self._retry_at:
            self._try_connect()

    def _try_connect(self) -> None:
        if (
            not self._enabled
            or self._closing
            or self._client.is_active
            or self._desired is None
        ):
            return
        now = time.monotonic()
        if now < self._retry_at:
            return
        if not self.instance_id:
            self._retry_at = now + self.RETRY_S
            return
        ok = self._client.connect_to(
            self._desired["host"],
            self._desired["port"],
            self._desired["token"],
            self._local_info(),
        )
        if not ok:
            self._retry_at = now + self.RETRY_S

    def _local_info(self) -> dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "computer": presence.computer_name(),
            "user": presence.current_user(),
            "student": _student_label(self.main_window),
            "version": APP_VERSION,
            "allow_control": self._allow_control,
        }

    # ------------------------------------------------------ channel events
    def _on_connected(self, _meta: dict) -> None:
        self._retry_at = 0.0
        self._last_error = ""
        self._quitting = False
        self._frames_sent = 0
        self._mode = "grid"
        self._max_width = lan_monitor.GRID_MAX_WIDTH
        self._quality = lan_monitor.GRID_QUALITY
        self._interval_ms = lan_monitor.GRID_INTERVAL_MS
        self._capture_timer.setInterval(self._interval_ms)
        self._pending_seq = None
        self._encode_pending = False
        self._encode_seq += 1
        self._reset_encoder_now.emit()
        self._capture_timer.start()
        self._set_status("paired", "Подключено к учителю")

    def _on_disconnected(self) -> None:
        self._teardown_stream()
        self._retry_at = time.monotonic() + self.RETRY_S
        self._set_status("disconnected", "Связь с учителем потеряна")

    def _on_failed(self, reason: str) -> None:
        self._last_error = str(reason or "нет связи")
        self._retry_at = time.monotonic() + self.RETRY_S
        self._set_status("failed", self._last_error)

    def _teardown_stream(self) -> None:
        self._capture_timer.stop()
        self._overlay.clear_all()
        try:
            # Связь с учителем пропала — доска и блокировка не должны
            # остаться на экране ученика навсегда.
            self._board.dismiss()
        except Exception:  # noqa: BLE001
            pass
        self._pending_seq = None
        self._encode_pending = False
        self._encode_seq += 1

    def _set_status(self, state: str, text: str) -> None:
        key = (state, text)
        if key == self._last_status:
            return
        self._last_status = key
        self.status_changed.emit(state, text)

    # ---------------------------------------------------------- config/frames
    def _apply_config(self, meta: dict) -> None:
        config = lan_monitor.normalize_config(meta)
        self._mode = config["mode"]
        self._max_width = int(config["max_width"])
        self._quality = int(config["quality"])
        self._interval_ms = int(config["interval_ms"])
        self._capture_timer.setInterval(self._interval_ms)
        self._pending_seq = None
        self._encode_pending = False
        self._encode_seq += 1
        self._reset_encoder_now.emit()
        if self._client.is_paired:
            if not self._capture_timer.isActive():
                self._capture_timer.start()
            self._capture_tick()

    def _on_capture_tick(self) -> None:
        self._capture_tick()

    def _capture_tick(self) -> None:
        if not self._enabled or self._closing:
            return
        if not self._client.is_paired or self._encode_pending:
            return
        if not self._client.can_send_heavy():
            return
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        try:
            # Снимок всего рабочего стола (первичный монитор), а не только окна.
            pixmap = screen.grabWindow(0)
        except Exception:  # noqa: BLE001 — сбой захвата не должен ронять ученика
            return
        if pixmap.isNull():
            return
        image = pixmap.toImage()
        if image.isNull():
            return
        self._encode_seq += 1
        seq = self._encode_seq
        self._encode_pending = True
        self._pending_seq = seq
        self._encode_now.emit(
            image, self._max_width, self._quality, self._mode, seq
        )

    def _on_encoded(
        self, raw: bytes, orig_w: int, orig_h: int, skipped: bool, seq: int
    ) -> None:
        if seq != self._pending_seq:
            return  # результат от старой сессии или старых параметров
        self._encode_pending = False
        if skipped or not raw or not self._client.is_paired:
            return
        if not self._client.can_send_heavy():
            return
        if self._client.send(
            "frame",
            {"w": int(orig_w), "h": int(orig_h), "mode": self._mode},
            raw,
        ):
            self._frames_sent += 1

    # ------------------------------------------------- «Решить вместе с классом»
    def _handle_board(self, meta: dict, binary: bytes) -> None:
        """Доска учителя и режим «Замри» на экране ученика."""
        action = str(meta.get("action") or "").strip().lower()
        if action == "hide":
            self._board.dismiss()
            return
        if action == "show":
            self._board.show_board(
                binary or b"",
                meta.get("page"),
                meta.get("image_rect"),
                meta.get("task"),
                meta.get("title"),
                meta.get("strokes"),
                bool(meta.get("frozen")),
            )
            return
        if action == "update":
            need_full = self._board.apply_update(
                meta.get("strokes"),
                base_count=meta.get("base"),
                append=bool(meta.get("append")),
                frozen=meta.get("frozen"),
            )
            if need_full and self._client.is_paired:
                # Счёт штрихов разошёлся — просим у учителя полную доску.
                self._client.send("board_sync", {})
            return
        if action == "freeze":
            self._board.set_frozen(bool(meta.get("frozen")))

    # ---------------------------------------------------- commands from teacher
    def _on_packet(self, msg_type: str, meta: dict, _binary: bytes) -> None:
        if not isinstance(meta, dict):
            meta = {}
        if msg_type == "board":
            self._handle_board(meta, _binary)
            return
        if msg_type == "config":
            self._apply_config(meta)
            return
        if msg_type == "request_frame":
            self._reset_encoder_now.emit()
            self._pending_seq = None
            self._encode_pending = False
            self._encode_seq += 1
            if self._client.is_paired:
                self._capture_tick()
            return
        if msg_type == "strokes":
            strokes = meta.get("strokes")
            self._overlay.set_strokes(strokes if isinstance(strokes, list) else [])
            return
        if msg_type == "laser":
            point = meta.get("point")
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                try:
                    self._overlay.set_laser((float(point[0]), float(point[1])))
                except (TypeError, ValueError):
                    self._overlay.set_laser(None)
            else:
                self._overlay.set_laser(None)
            return
        if msg_type == "command":
            # Команда «закрыть программу» не зависит от разрешения на ввод.
            command = str(meta.get("command") or "").strip().lower()
            if command == remote_assist.COMMAND_QUIT and not self._quitting:
                self._quitting = True
                viewer = str(meta.get("viewer") or "").strip()
                self._teardown_stream()
                try:
                    self._client.stop(silent=True)
                except Exception:  # noqa: BLE001
                    pass
                self._desired = None
                self._desired_key = ()
                self.shutdown_requested.emit(viewer)
            return
        if not self._allow_control:
            return
        if msg_type == "mouse":
            desktop_input.handle_mouse(meta)
        elif msg_type == "wheel":
            desktop_input.handle_wheel(meta)
        elif msg_type == "key":
            desktop_input.handle_key(meta)


__all__ = ["DesktopOverlay", "LanMonitorStudent"]
