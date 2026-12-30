"""Прямой локальный WebSocket-транспорт «Монитора класса».

Учитель поднимает :class:`LanMonitorServer` (порт в локальной сети), ученик
сам подключается исходящим соединением через :class:`LanMonitorClient` по
адресу и ключу из файла-приглашения ``<данные>/remote/monitor.json``.
Пакеты шифруются и подписываются тем же способом, что и в онлайн-помощи
(:mod:`app.core.online_assist`), только ключ выводится из случайного ключа
канала, а не из 6-значного кода.
"""

from __future__ import annotations

import time
import warnings
from typing import Any

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QAbstractSocket, QHostAddress
from PySide6.QtWebSockets import QWebSocket, QWebSocketServer

from app.core import lan_monitor, online_assist
from app.version import APP_VERSION

_CONNECTED = QAbstractSocket.ConnectedState
_WS_SIGNALS = (
    "binaryMessageReceived",
    "connected",
    "disconnected",
    "errorOccurred",
    "sslErrors",
)


def _safe_disconnect(ws: QWebSocket) -> None:
    """Отключает сигналы сокета, чтобы удалённый объект не дёргал слоты."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for name in _WS_SIGNALS:
            signal = getattr(ws, name, None)
            if signal is None:
                continue
            try:
                signal.disconnect()
            except Exception:  # noqa: BLE001 — сигнал мог быть не подключён
                pass


class LanMonitorServer(QObject):
    """Слушающий сервер учителя: держит все подключения учеников."""

    student_connected = Signal(str, dict)  # instance_id, meta
    student_disconnected = Signal(str)  # instance_id
    frame_received = Signal(str, dict, bytes)  # instance_id, meta, JPEG
    packet_received = Signal(str, str, dict, bytes)  # id, type, meta, binary
    state_changed = Signal(str)

    HELLO_TIMEOUT_MS = 5000
    MAX_BAD_PACKETS = 4

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server: QWebSocketServer | None = None
        self._running = False
        self._port = 0
        self._token = ""
        self._enc_key = b""
        self._mac_key = b""
        self._viewer_name = ""
        #: Экземпляр самого учителя: его компьютер не подключаем к своему же
        #: серверу, иначе доска «Решить вместе» показалась бы поверх пульта.
        self.self_instance_id = ""
        self._last_error = ""
        #: ws -> {"instance_id": str, "timer": QTimer, "bad": int, "meta": dict}
        self._connections: dict[Any, dict] = {}
        self._by_instance: dict[str, Any] = {}
        #: Последняя запрошенная конфигурация кадров для каждого ученика.
        self._configs: dict[str, dict] = {}

    # ----------------------------------------------------------- properties
    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def port(self) -> int:
        return self._port

    @property
    def token(self) -> str:
        return self._token

    @property
    def last_error(self) -> str:
        return self._last_error

    def is_connected(self, instance_id: str) -> bool:
        ws = self._by_instance.get(str(instance_id or ""))
        if ws is None:
            return False
        conn = self._connections.get(ws)
        return bool(conn is not None and ws.state() == _CONNECTED)

    def connected_ids(self) -> list[str]:
        return [key for key in list(self._by_instance) if self.is_connected(key)]

    # ------------------------------------------------------------- lifecycle
    def start(
        self,
        port: int = lan_monitor.DEFAULT_PORT,
        viewer: str = "",
    ) -> bool:
        """Поднимает сервер; при занятом порте пробует следующие и свободный."""
        self.stop()
        self._last_error = ""
        self._viewer_name = str(viewer or "").strip()
        token = lan_monitor.new_token()
        try:
            enc_key, mac_key = lan_monitor.derive_keys(token)
        except ValueError as exc:
            self._last_error = str(exc)
            self.state_changed.emit(self._last_error)
            return False

        candidates: list[int] = []
        base = int(port or 0)
        if base > 0:
            for offset in range(lan_monitor.PORT_ATTEMPTS):
                candidate = base + offset
                if candidate <= 65535:
                    candidates.append(candidate)
        candidates.append(0)

        server: QWebSocketServer | None = None
        last_error = ""
        for candidate in candidates:
            candidate_server = QWebSocketServer(
                "OfflineOGE-Monitor",
                QWebSocketServer.NonSecureMode,
                self,
            )
            if candidate_server.listen(QHostAddress.AnyIPv4, candidate):
                server = candidate_server
                break
            last_error = candidate_server.errorString() or "не удалось занять порт"
            candidate_server.deleteLater()
        if server is None:
            self._last_error = last_error or "не удалось открыть порт"
            self.state_changed.emit(f"Прямой канал недоступен: {self._last_error}")
            return False

        self._server = server
        self._port = int(server.serverPort())
        self._token = token
        self._enc_key = enc_key
        self._mac_key = mac_key
        self._running = True
        server.newConnection.connect(self._on_new_connection)
        self.state_changed.emit(f"Прямой канал слушает порт {self._port}")
        return True

    def stop(self) -> None:
        """Закрывает все соединения и освобождает порт."""
        was_running = self._running
        self._running = False
        # Прощальный пакет — best-effort, чтобы ученики сразу спрятали накладку.
        for ws in list(self._connections):
            try:
                self._send_ws(ws, "bye", {})
            except Exception:  # noqa: BLE001 — при закрытии это неважно
                pass
        for ws in list(self._connections):
            self._drop_connection(ws, notify=False)
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.close()
            except Exception:  # noqa: BLE001
                pass
            server.deleteLater()
        self._configs.clear()
        self._enc_key = b""
        self._mac_key = b""
        self._token = ""
        self._port = 0
        if was_running:
            self.state_changed.emit("stopped")

    # ----------------------------------------------------------- connections
    def _on_new_connection(self) -> None:
        server = self._server
        if server is None or not self._running:
            return
        while server.hasPendingConnections():
            ws = server.nextPendingConnection()
            if ws is None:
                break
            try:
                ws.setMaxAllowedIncomingMessageSize(online_assist.MAX_PACKET_BYTES)
            except Exception:  # noqa: BLE001 — старый Qt может не знать метода
                pass
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(self.HELLO_TIMEOUT_MS)
            # Подключаем методы самого сервера без лямбд: при уничтожении
            # окна Qt сам разорвёт эти связи и не вызовет слот у мёртвого
            # объекта. Конкретный сокет/таймер узнаём через sender().
            timer.timeout.connect(self._on_hello_timeout)
            self._connections[ws] = {
                "instance_id": "",
                "timer": timer,
                "bad": 0,
                "meta": {},
            }
            ws.binaryMessageReceived.connect(self._on_any_binary)
            ws.disconnected.connect(self._on_any_disconnected)
            timer.start()

    def _on_any_binary(self, data: QByteArray) -> None:
        ws = self.sender()
        if isinstance(ws, QWebSocket):
            self._on_binary(ws, data)

    def _on_any_disconnected(self) -> None:
        ws = self.sender()
        if isinstance(ws, QWebSocket):
            self._drop_connection(ws, "closed")

    def _on_hello_timeout(self) -> None:
        timer = self.sender()
        for ws, conn in list(self._connections.items()):
            if conn.get("timer") is timer:
                self._drop_connection(ws, "timeout")
                return

    def _on_binary(self, ws: QWebSocket, data: QByteArray) -> None:
        conn = self._connections.get(ws)
        if conn is None or not self._running:
            return
        opened = online_assist.open_packet(
            self._enc_key, self._mac_key, bytes(data)
        )
        if opened is None:
            conn["bad"] = int(conn.get("bad") or 0) + 1
            # Соединение без успешного hello не ждём несколько пакетов:
            # чужой ключ закрываем сразу, чтобы ученик быстро получил отказ.
            if not conn.get("instance_id") or conn["bad"] >= self.MAX_BAD_PACKETS:
                self._drop_connection(ws, "bad")
            return
        msg_type, meta, binary = opened
        instance_id = str(conn.get("instance_id") or "")

        if not instance_id:
            if msg_type != "hello":
                return
            new_id = lan_monitor.safe_instance_id(meta.get("instance_id"))
            if not new_id:
                self._drop_connection(ws, "no-id")
                return
            if self.self_instance_id and new_id == self.self_instance_id:
                # Компьютер учителя подключился к своему же серверу —
                # он не ученик: экран не нужен, доска не должна появляться.
                self._drop_connection(ws, "self")
                return
            old_ws = self._by_instance.get(new_id)
            if old_ws is not None and old_ws is not ws:
                # Новый экземпляр с тем же id заменил старый: не показываем
                # учителю промежуточное «отключился», сразу придёт connected.
                self._drop_connection(old_ws, "replaced", notify=False)
            conn["instance_id"] = new_id
            conn["meta"] = dict(meta)
            timer = conn.get("timer")
            if timer is not None:
                timer.stop()
            self._by_instance[new_id] = ws
            self.student_connected.emit(new_id, dict(meta))
            self._send_ws(
                ws,
                "welcome",
                {"viewer": self._viewer_name, "version": APP_VERSION},
            )
            self._send_config(new_id, force=True)
            return

        if msg_type == "hello":
            conn["meta"] = dict(meta)
            return
        if msg_type == "bye":
            self._drop_connection(ws, "bye")
            return
        if msg_type == "frame":
            self.frame_received.emit(instance_id, meta, binary)
            return
        self.packet_received.emit(instance_id, msg_type, meta, binary)

    def _drop_connection(self, ws: QWebSocket, reason: str = "", *, notify: bool = True) -> None:
        conn = self._connections.pop(ws, None)
        if conn is None:
            return
        timer = conn.get("timer")
        if timer is not None:
            try:
                timer.stop()
                timer.deleteLater()
            except RuntimeError:
                pass
        instance_id = str(conn.get("instance_id") or "")
        if instance_id and self._by_instance.get(instance_id) is ws:
            self._by_instance.pop(instance_id, None)
            if notify and self._running:
                self.student_disconnected.emit(instance_id)
        try:
            if ws.state() == _CONNECTED:
                ws.close()
            ws.abort()
        except Exception:  # noqa: BLE001
            pass
        ws.deleteLater()

    # --------------------------------------------------------------- sending
    def _send_ws(
        self,
        ws: QWebSocket,
        msg_type: str,
        meta: dict | None = None,
        binary: bytes = b"",
    ) -> bool:
        if ws is None or ws.state() != _CONNECTED:
            return False
        blob = online_assist.seal_packet(
            self._enc_key, self._mac_key, msg_type, meta or {}, binary or b""
        )
        try:
            ws.sendBinaryMessage(QByteArray(blob))
            return True
        except Exception:  # noqa: BLE001
            return False

    def send(
        self,
        instance_id: str,
        msg_type: str,
        meta: dict | None = None,
        binary: bytes = b"",
    ) -> bool:
        """Отправляет пакет конкретному ученику; ``False`` — он не на связи."""
        ws = self._by_instance.get(str(instance_id or ""))
        if ws is None or not self._running:
            return False
        return self._send_ws(ws, msg_type, meta, binary)

    def broadcast(
        self,
        msg_type: str,
        meta: dict | None = None,
        binary: bytes = b"",
    ) -> int:
        """Шлёт пакет всем подключённым ученикам; возвращает число доставок.

        Нужно для «Решить вместе с классом»: доска учителя уходит всему
        классу одним вызовом. Сбой на одном соединении не мешает остальным.
        """
        if not self._running:
            return 0
        sent = 0
        for instance_id in self.connected_ids():
            ws = self._by_instance.get(instance_id)
            if ws is not None and self._send_ws(ws, msg_type, meta, binary):
                sent += 1
        return sent

    def set_config(
        self,
        instance_id: str,
        config: dict,
        *,
        force: bool = True,
    ) -> bool:
        """Запоминает и отправляет ученику параметры потока кадров."""
        clean = lan_monitor.normalize_config(config)
        self._configs[str(instance_id or "")] = clean
        return self._send_config(str(instance_id or ""), force=force)

    def _send_config(self, instance_id: str, *, force: bool = False) -> bool:
        config = dict(
            self._configs.get(instance_id) or lan_monitor.grid_config()
        )
        config["force"] = bool(force)
        return self.send(instance_id, "config", config)


class LanMonitorClient(QObject):
    """Исходящее подключение ученика к серверу учителя."""

    connected = Signal(dict)  # welcome meta
    disconnected = Signal()
    failed = Signal(str)
    packet_received = Signal(str, dict, bytes)  # type, meta, binary

    CONNECT_TIMEOUT_MS = 5000
    HEAVY_BACKLOG_LIMIT = 256 * 1024

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ws: QWebSocket | None = None
        self._enc_key = b""
        self._mac_key = b""
        self._local_info: dict = {}
        self._paired = False
        self._connecting = False
        self._last_error = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    # ----------------------------------------------------------- properties
    @property
    def is_paired(self) -> bool:
        return bool(
            self._paired
            and self._ws is not None
            and self._ws.state() == _CONNECTED
        )

    @property
    def is_active(self) -> bool:
        return self._ws is not None

    def can_send_heavy(self) -> bool:
        if not self.is_paired or self._ws is None:
            return False
        return int(self._ws.bytesToWrite()) < self.HEAVY_BACKLOG_LIMIT

    # ------------------------------------------------------------- lifecycle
    def connect_to(
        self,
        host: str,
        port: int,
        token: str,
        local_info: dict | None = None,
    ) -> bool:
        self.stop(silent=True)
        host = str(host or "").strip()
        try:
            port_number = int(port)
            enc_key, mac_key = lan_monitor.derive_keys(token)
        except (TypeError, ValueError):
            self.failed.emit("Некорректный адрес или ключ канала")
            return False
        if not host or not (1 <= port_number <= 65535):
            self.failed.emit("Некорректный адрес сервера учителя")
            return False

        self._enc_key = enc_key
        self._mac_key = mac_key
        self._local_info = dict(local_info or {})
        self._last_error = ""
        ws = QWebSocket()
        try:
            ws.setMaxAllowedIncomingMessageSize(online_assist.MAX_PACKET_BYTES)
        except Exception:  # noqa: BLE001 — старый Qt может не знать метода
            pass
        ws.binaryMessageReceived.connect(self._on_binary)
        ws.connected.connect(self._on_connected)
        ws.disconnected.connect(self._on_disconnected)
        ws.errorOccurred.connect(self._on_error)
        self._ws = ws
        self._connecting = True
        self._paired = False
        self._timer.start(self.CONNECT_TIMEOUT_MS)
        ws.open(QUrl(f"ws://{host}:{port_number}"))
        return True

    def stop(self, *, silent: bool = False) -> None:
        was_paired = self._paired
        if not silent and self._ws is not None and self._ws.state() == _CONNECTED:
            try:
                blob = online_assist.seal_packet(
                    self._enc_key, self._mac_key, "bye", {}
                )
                self._ws.sendBinaryMessage(QByteArray(blob))
                self._ws.flush()
            except Exception:  # noqa: BLE001
                pass
        self._cleanup_socket()
        if was_paired and not silent:
            self.disconnected.emit()

    def send(self, msg_type: str, meta: dict | None = None, binary: bytes = b"") -> bool:
        if not self.is_paired or self._ws is None:
            return False
        try:
            blob = online_assist.seal_packet(
                self._enc_key, self._mac_key, msg_type, meta or {}, binary or b""
            )
            self._ws.sendBinaryMessage(QByteArray(blob))
            return True
        except Exception:  # noqa: BLE001
            return False

    # -------------------------------------------------------------- callbacks
    def _on_connected(self) -> None:
        if self._ws is None:
            return
        self._connecting = False
        # Теперь ждём подтверждение (welcome) с тем же таймаутом.
        self._timer.start(self.CONNECT_TIMEOUT_MS)
        info = dict(self._local_info)
        blob = online_assist.seal_packet(self._enc_key, self._mac_key, "hello", info)
        try:
            self._ws.sendBinaryMessage(QByteArray(blob))
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc) or "ошибка отправки"

    def _on_binary(self, data: QByteArray) -> None:
        if self._ws is None:
            return
        opened = online_assist.open_packet(self._enc_key, self._mac_key, bytes(data))
        if opened is None:
            return
        msg_type, meta, binary = opened
        if msg_type == "welcome":
            first = not self._paired
            self._paired = True
            self._timer.stop()
            if first:
                self.connected.emit(dict(meta))
            return
        if msg_type == "bye":
            was_paired = self._paired
            self._cleanup_socket()
            if was_paired:
                self.disconnected.emit()
            return
        if not self._paired:
            return
        self.packet_received.emit(msg_type, meta, binary)

    def _on_error(self, _error) -> None:
        if self._ws is not None:
            self._last_error = self._ws.errorString() or "ошибка сети"

    def _on_timeout(self) -> None:
        if self._ws is None:
            return
        if self._paired:
            return
        self._last_error = "Компьютер учителя не ответил"
        self._fail(self._last_error)

    def _on_disconnected(self) -> None:
        if self._ws is None:
            return
        was_paired = self._paired
        error = self._last_error or "Соединение закрыто"
        self._cleanup_socket()
        if was_paired:
            self.disconnected.emit()
        else:
            self.failed.emit(error)

    def _fail(self, reason: str) -> None:
        self._cleanup_socket()
        self.failed.emit(reason)

    def _cleanup_socket(self) -> None:
        self._timer.stop()
        self._paired = False
        self._connecting = False
        ws = self._ws
        self._ws = None
        if ws is None:
            return
        _safe_disconnect(ws)
        try:
            if ws.state() == _CONNECTED:
                ws.close()
            ws.abort()
        except Exception:  # noqa: BLE001
            pass
        ws.deleteLater()


__all__ = ["LanMonitorClient", "LanMonitorServer"]
