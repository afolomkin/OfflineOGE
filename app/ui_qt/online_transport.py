"""Qt-транспорт удалённой помощи через интернет (WSS MQTT + прямой WebSocket).

Единый класс :class:`OnlinePeerChannel` скрывает способ доставки:
* **режим брокера (по умолчанию)** — оба компьютера открывают исходящее
  соединение ``QWebSocket`` (``Sec-WebSocket-Protocol: mqtt``) к публичному
  WSS-брокеру по 6-значному коду. Настройка роутера и «белый» IP не нужны;
* **прямой режим (опционально)** — учитель поднимает ``QWebSocketServer``
  на своём ПК (если есть «белый» IP, туннель или общая сеть), а ученик
  подключается напрямую по ``ws://host:port`` с тем же 6-значным кодом.

Все пакеты шифруются и подписываются через :mod:`app.core.online_assist`.
"""

from __future__ import annotations

import secrets
import time
import warnings
from typing import Any

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QHostAddress, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket, QWebSocketServer

from app.core import online_assist


class OnlinePeerChannel(QObject):
    """Двусторонний шифрованный канал между учеником и учителем."""

    #: ``(state, human_text)``: ``connecting`` | ``waiting`` | ``paired`` | ``error`` | ``stopped``
    state_changed = Signal(str, str)
    #: Собеседник подтвердил связь; словарь с метаданными (имя, версия и т.д.).
    peer_connected = Signal(dict)
    #: Связь с собеседником прервалась.
    peer_disconnected = Signal()
    #: ``(msg_type, meta_dict, binary_payload)``
    packet_received = Signal(str, dict, bytes)

    CONNECT_TIMEOUT_MS = 5000
    MQTT_PING_MS = 18_000
    HELLO_INTERVAL_MS = 1500
    PEER_STALE_S = 10.0
    TEACHER_BROKER_PROBE_S = 5.5
    HEAVY_BACKLOG_LIMIT = 96 * 1024

    def __init__(
        self,
        role: str,
        parent: QObject | None = None,
        *,
        brokers: tuple[str, ...] | list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        if role not in ("student", "teacher"):
            raise ValueError("role must be 'student' or 'teacher'")
        self.role = role
        self._brokers = tuple(brokers or online_assist.DEFAULT_WSS_BROKERS)
        self._broker_idx = 0
        self._code = ""
        self._enc_key = b""
        self._mac_key = b""
        self._room_id = ""
        self._in_topic = ""
        self._out_topic = ""
        self._local_info: dict[str, Any] = {}

        self._mode = "relay"  # relay | direct_client | direct_server
        self._direct_target = ""
        self._direct_port = 0

        self._running = False
        self._transport_ready = False
        self._paired = False
        self._peer_last_seen = 0.0
        self._waiting_since = 0.0
        self._msg_seq = 0
        self._last_small_sent = 0.0
        self._batch_queue: list[tuple[str, dict[str, Any]]] = []

        self._ws: QWebSocket | None = None
        self._server: QWebSocketServer | None = None
        self._mqtt_parser = online_assist.MqttStreamParser()
        self._assembler = online_assist.PacketAssembler()

        self._connect_timer = QTimer(self)
        self._connect_timer.setSingleShot(True)
        self._connect_timer.timeout.connect(self._on_connect_timeout)

        self._ping_timer = QTimer(self)
        self._ping_timer.setInterval(self.MQTT_PING_MS)
        self._ping_timer.timeout.connect(self._on_ping_tick)

        self._hello_timer = QTimer(self)
        self._hello_timer.setInterval(self.HELLO_INTERVAL_MS)
        self._hello_timer.timeout.connect(self._on_hello_tick)

        self._batch_timer = QTimer(self)
        self._batch_timer.setSingleShot(True)
        self._batch_timer.setInterval(30)
        self._batch_timer.timeout.connect(self._flush_batch)

    # --------------------------------------------------------------- properties
    @property
    def code(self) -> str:
        return self._code

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paired(self) -> bool:
        return self._paired

    def server_port(self) -> int:
        if self._server is not None and self._server.isListening():
            return int(self._server.serverPort())
        return 0

    def can_send_heavy(self) -> bool:
        """Можно ли отправлять очередной кадр, не забивая буфер сокета."""
        if not self._running or not self._transport_ready or not self._paired:
            return False
        if self._ws is None:
            return False
        return int(self._ws.bytesToWrite()) < self.HEAVY_BACKLOG_LIMIT

    # ---------------------------------------------------------------- lifecycle
    def start_relay(
        self,
        code: str,
        local_info: dict[str, Any] | None = None,
    ) -> None:
        """Запускает соединение через публичные WSS MQTT-брокеры по 6-значному коду."""
        self.stop(silent=True)
        self._setup_keys(code, local_info)
        self._mode = "relay"
        self._broker_idx = 0
        self._running = True
        self._open_current_broker()

    def start_direct_client(
        self,
        code: str,
        host_port: str,
        local_info: dict[str, Any] | None = None,
    ) -> None:
        """Прямое подключение по ``ws://host:port`` с шифрованием по коду."""
        self.stop(silent=True)
        self._setup_keys(code, local_info)
        target = str(host_port or "").strip()
        if not target.startswith(("ws://", "wss://")):
            target = f"ws://{target}"
        self._mode = "direct_client"
        self._direct_target = target
        self._running = True
        self._open_direct_socket(target)

    def start_direct_server(
        self,
        code: str,
        port: int = 0,
        local_info: dict[str, Any] | None = None,
    ) -> int:
        """Поднимает прямой ``QWebSocketServer`` (для белого IP / LAN / туннеля)."""
        self.stop(silent=True)
        self._setup_keys(code, local_info)
        self._mode = "direct_server"
        server = QWebSocketServer(
            "OfflineOGE-OnlineAssist",
            QWebSocketServer.NonSecureMode,
            self,
        )
        if not server.listen(QHostAddress.AnyIPv4, max(0, int(port))):
            err = server.errorString() or "не удалось открыть порт"
            server.deleteLater()
            self.state_changed.emit("error", f"Ошибка сервера: {err}")
            return 0
        self._server = server
        self._direct_port = int(server.serverPort())
        server.newConnection.connect(self._on_server_new_connection)
        self._running = True
        self._hello_timer.start()
        self.state_changed.emit(
            "waiting",
            f"Прямой сервер слушает порт {self._direct_port} · ждём подключения по коду "
            f"{online_assist.format_code(self._code)}",
        )
        return self._direct_port

    def stop(self, *, silent: bool = False) -> None:
        was_running = self._running
        was_paired = self._paired
        if was_running and self._transport_ready:
            try:
                self.send_packet("bye", {})
            except Exception:
                pass
        self._running = False
        self._transport_ready = False
        self._paired = False
        self._connect_timer.stop()
        self._ping_timer.stop()
        self._hello_timer.stop()
        self._batch_timer.stop()
        self._batch_queue.clear()
        self._mqtt_parser.clear()
        self._assembler.clear()
        self._close_socket()
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass
            self._server.deleteLater()
            self._server = None
        if was_paired and not silent:
            self.peer_disconnected.emit()
        if was_running and not silent:
            self.state_changed.emit("stopped", "Сеанс завершён")

    # ------------------------------------------------------------------ sending
    BATCHABLE_TYPES = frozenset({"mouse", "wheel", "key", "laser"})
    MIN_SMALL_GAP_S = 0.03

    def send_packet(
        self,
        msg_type: str,
        meta: dict[str, Any] | None = None,
        binary: bytes = b"",
    ) -> bool:
        """Шифрует и отправляет пакет собеседнику (с микро-склейкой пачек для MQTT)."""
        if not self._running or not self._transport_ready or self._ws is None:
            return False
        if (
            self._mode == "relay"
            and not binary
            and msg_type in self.BATCHABLE_TYPES
        ):
            now = time.monotonic()
            if self._batch_queue or (now - self._last_small_sent < self.MIN_SMALL_GAP_S):
                self._batch_queue.append((msg_type, dict(meta or {})))
                if not self._batch_timer.isActive():
                    self._batch_timer.start()
                return True
            self._last_small_sent = now
        return self._transmit_raw(msg_type, meta, binary)

    def _flush_batch(self) -> None:
        if not self._batch_queue:
            return
        items = [{"t": t, "m": m} for t, m in self._batch_queue]
        self._batch_queue.clear()
        if not self._running or not self._transport_ready or self._ws is None:
            return
        self._last_small_sent = time.monotonic()
        if len(items) == 1:
            self._transmit_raw(items[0]["t"], items[0]["m"], b"")
        else:
            self._transmit_raw("batch", {"items": items}, b"")

    def _transmit_raw(
        self,
        msg_type: str,
        meta: dict[str, Any] | None = None,
        binary: bytes = b"",
    ) -> bool:
        if not self._running or not self._transport_ready or self._ws is None:
            return False
        blob = online_assist.seal_packet(
            self._enc_key, self._mac_key, msg_type, meta, binary
        )
        self._msg_seq = (self._msg_seq + 1) & 0xFFFFFFFF
        if self._mode == "relay":
            chunks = online_assist.split_chunks(blob, self._msg_seq)
            for chunk in chunks:
                pkt = online_assist.mqtt_publish_packet(self._out_topic, chunk)
                self._ws.sendBinaryMessage(QByteArray(pkt))
            return True
        # Прямой WebSocket не ограничен лимитом MQTT-брокеров.
        self._ws.sendBinaryMessage(QByteArray(blob))
        return True

    # ---------------------------------------------------------------- internals
    def _setup_keys(self, code: str, local_info: dict[str, Any] | None) -> None:
        clean = online_assist.normalize_code(code)
        if not clean:
            raise ValueError("Код должен состоять из 6 цифр")
        self._code = clean
        self._enc_key, self._mac_key, self._room_id = (
            online_assist.derive_session_keys(clean)
        )
        if self.role == "student":
            self._out_topic = online_assist.topic_for(self._room_id, "s2t")
            self._in_topic = online_assist.topic_for(self._room_id, "t2s")
        else:
            self._out_topic = online_assist.topic_for(self._room_id, "t2s")
            self._in_topic = online_assist.topic_for(self._room_id, "s2t")
        self._local_info = dict(local_info or {})
        self._local_info["role"] = self.role

    def _close_socket(self) -> None:
        ws = self._ws
        self._ws = None
        if ws is None:
            return
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for sig_name in (
                "connected",
                "disconnected",
                "binaryMessageReceived",
                "errorOccurred",
            ):
                try:
                    getattr(ws, sig_name).disconnect()
                except Exception:
                    pass
        try:
            if self._mode == "relay" and ws.isValid():
                ws.sendBinaryMessage(
                    QByteArray(online_assist.mqtt_disconnect_packet())
                )
            ws.abort()
        except Exception:
            pass
        ws.deleteLater()

    # --------------------------------------------------------- relay (WSS MQTT)
    def _open_current_broker(self) -> None:
        if not self._running or not self._brokers:
            return
        self._transport_ready = False
        self._mqtt_parser.clear()
        self._assembler.clear()
        self._close_socket()

        url = self._brokers[self._broker_idx % len(self._brokers)]
        host_label = QUrl(url).host() or url
        self.state_changed.emit(
            "connecting", f"Подключение к ретранслятору ({host_label})…"
        )

        ws = QWebSocket()
        ws.connected.connect(self._on_relay_ws_connected)
        ws.disconnected.connect(self._on_ws_disconnected)
        ws.binaryMessageReceived.connect(self._on_relay_ws_binary)
        ws.errorOccurred.connect(self._on_ws_error)
        self._ws = ws

        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"Sec-WebSocket-Protocol", b"mqtt")
        self._connect_timer.start(self.CONNECT_TIMEOUT_MS)
        ws.open(req)

    def _rotate_broker(self, reason: str = "") -> None:
        if not self._running or self._mode != "relay":
            return
        self._connect_timer.stop()
        self._ping_timer.stop()
        self._hello_timer.stop()
        self._batch_timer.stop()
        self._batch_queue.clear()
        self._transport_ready = False
        self._broker_idx = (self._broker_idx + 1) % max(1, len(self._brokers))
        if reason:
            self.state_changed.emit("connecting", reason)
        QTimer.singleShot(350, self, self._open_current_broker)

    def _on_relay_ws_connected(self) -> None:
        if not self._running or self._ws is None:
            return
        client_id = f"oge_{self.role[0]}_{secrets.token_hex(6)}"
        pkt = online_assist.mqtt_connect_packet(client_id, keepalive=25)
        self._ws.sendBinaryMessage(QByteArray(pkt))

    def _on_relay_ws_binary(self, data: QByteArray) -> None:
        if not self._running:
            return
        events = self._mqtt_parser.feed(bytes(data))
        for pkt_type, topic, payload in events:
            if pkt_type == online_assist.MQTT_CONNACK:
                # body[1] == 0 означает успешный вход в MQTT.
                if len(payload) >= 2 and payload[1] != 0:
                    self._rotate_broker("Брокер отклонил вход, переключаемся…")
                    return
                if self._ws is not None:
                    sub = online_assist.mqtt_subscribe_packet(1, self._in_topic)
                    self._ws.sendBinaryMessage(QByteArray(sub))
            elif pkt_type == online_assist.MQTT_SUBACK:
                self._connect_timer.stop()
                self._transport_ready = True
                self._waiting_since = time.monotonic()
                self._ping_timer.start()
                self._hello_timer.start()
                who = "учителя" if self.role == "student" else "ученика"
                self.state_changed.emit(
                    "waiting",
                    f"Канал готов · ждём {who} по коду "
                    f"{online_assist.format_code(self._code)}",
                )
                self._send_hello()
            elif pkt_type == online_assist.MQTT_PUBLISH:
                if topic == self._in_topic:
                    assembled = self._assembler.feed(payload)
                    if assembled is not None:
                        self._handle_sealed_blob(assembled)

    # --------------------------------------------------------- direct WebSocket
    def _open_direct_socket(self, url: str) -> None:
        self._transport_ready = False
        self._close_socket()
        self.state_changed.emit("connecting", f"Прямое подключение к {url}…")
        ws = QWebSocket()
        ws.connected.connect(self._on_direct_connected)
        ws.disconnected.connect(self._on_ws_disconnected)
        ws.binaryMessageReceived.connect(self._on_direct_binary)
        ws.errorOccurred.connect(self._on_ws_error)
        self._ws = ws
        self._connect_timer.start(self.CONNECT_TIMEOUT_MS)
        ws.open(QUrl(url))

    def _on_server_new_connection(self) -> None:
        if self._server is None or not self._running:
            return
        incoming = self._server.nextPendingConnection()
        if incoming is None:
            return
        self._close_socket()
        incoming.disconnected.connect(self._on_ws_disconnected)
        incoming.binaryMessageReceived.connect(self._on_direct_binary)
        incoming.errorOccurred.connect(self._on_ws_error)
        self._ws = incoming
        self._transport_ready = True
        self._waiting_since = time.monotonic()
        self._send_hello()

    def _on_direct_connected(self) -> None:
        self._connect_timer.stop()
        self._transport_ready = True
        self._waiting_since = time.monotonic()
        self._hello_timer.start()
        self.state_changed.emit(
            "waiting", "Соединение открыто, проверяем код сессии…"
        )
        self._send_hello()

    def _on_direct_binary(self, data: QByteArray) -> None:
        if not self._running:
            return
        self._handle_sealed_blob(bytes(data))

    # ---------------------------------------------------- protocol & keepalives
    def _handle_sealed_blob(self, blob: bytes) -> None:
        opened = online_assist.open_packet(self._enc_key, self._mac_key, blob)
        if opened is None:
            return
        msg_type, meta, binary = opened
        self._peer_last_seen = time.monotonic()

        if msg_type == "bye":
            if self._paired:
                self._paired = False
                self.peer_disconnected.emit()
                who = "Учитель" if self.role == "student" else "Ученик"
                self.state_changed.emit(
                    "waiting", f"{who} отключился · ждём повторного входа…"
                )
            return

        if msg_type in ("hello", "welcome"):
            was_paired = self._paired
            self._paired = True
            if msg_type == "hello":
                self.send_packet("welcome", self._local_info)
            if not was_paired:
                self.state_changed.emit("paired", "Подключено")
                self.peer_connected.emit(meta)
            return

        if msg_type == "keepalive":
            if not self._paired:
                self._paired = True
                self.state_changed.emit("paired", "Подключено")
                self.peer_connected.emit(meta)
            return

        if not self._paired:
            self._paired = True
            self.state_changed.emit("paired", "Подключено")
            self.peer_connected.emit({})
        if msg_type == "batch":
            for item in meta.get("items") or ():
                if isinstance(item, dict):
                    sub_t = str(item.get("t") or "")
                    sub_m = item.get("m")
                    if sub_t and isinstance(sub_m, dict):
                        self.packet_received.emit(sub_t, sub_m, b"")
            return
        self.packet_received.emit(msg_type, meta, binary)

    def _send_hello(self) -> None:
        if self._running and self._transport_ready:
            self.send_packet("hello", self._local_info)

    def _on_ping_tick(self) -> None:
        if not self._running or not self._transport_ready or self._ws is None:
            return
        if self._mode == "relay":
            self._ws.sendBinaryMessage(
                QByteArray(online_assist.mqtt_pingreq_packet())
            )

    def _on_hello_tick(self) -> None:
        if not self._running:
            return
        now = time.monotonic()
        if not self._transport_ready:
            return
        if not self._paired:
            # Если учитель ждёт ученика на брокере №1, а ученик из-за сбоя сети
            # оказался на резервном брокере №2 — проверяем соседний брокер.
            if (
                self._mode == "relay"
                and self.role == "teacher"
                and len(self._brokers) > 1
                and self._waiting_since > 0
                and now - self._waiting_since >= self.TEACHER_BROKER_PROBE_S
            ):
                self._rotate_broker("Проверяем резервный канал…")
                return
            self._send_hello()
            return

        if self._peer_last_seen > 0 and now - self._peer_last_seen > self.PEER_STALE_S:
            self._paired = False
            self._waiting_since = now
            self.peer_disconnected.emit()
            self.state_changed.emit(
                "waiting", "Связь прервалась, пытаемся восстановить…"
            )
            self._send_hello()
            return

        self.send_packet("keepalive", self._local_info)

    def _on_connect_timeout(self) -> None:
        if not self._running or self._transport_ready:
            return
        if self._mode == "relay":
            self._rotate_broker("Таймаут брокера, переключаемся на резервный…")
        else:
            self.state_changed.emit(
                "error", "Не удалось подключиться по прямому адресу (таймаут)"
            )

    def _on_ws_disconnected(self) -> None:
        if not self._running:
            return
        was_paired = self._paired
        self._transport_ready = False
        self._paired = False
        if was_paired:
            self.peer_disconnected.emit()
        if self._mode == "relay":
            self._rotate_broker("Соединение закрыто, переподключаемся…")
        elif self._mode == "direct_server":
            self.state_changed.emit(
                "waiting",
                f"Клиент отключился · сервер ждёт на порту {self._direct_port}",
            )
        else:
            self.state_changed.emit("error", "Прямое соединение разорвано")

    def _on_ws_error(self, _err) -> None:
        if not self._running:
            return
        err_text = self._ws.errorString() if self._ws is not None else "ошибка сети"
        if self._mode == "relay":
            self._rotate_broker(f"Сбой канала ({err_text}), переключаемся…")
        elif self._mode == "direct_client":
            self._connect_timer.stop()
            self.state_changed.emit(
                "error", f"Ошибка прямого подключения: {err_text}"
            )


__all__ = ["OnlinePeerChannel"]
