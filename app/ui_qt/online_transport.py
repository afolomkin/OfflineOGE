"""Qt-транспорт удалённой помощи через интернет (веерный мульти-радар + прямой WS).

Единый класс :class:`OnlinePeerChannel` скрывает способ доставки:
* **веерный режим ретрансляторов (по умолчанию)** — оба компьютера параллельно
  подключаются сразу к пулу разнородных MQTT-каналов (:data:`DEFAULT_RELAYS`:
  порт ``443`` ``wss://``, ``ws://`` без TLS SNI, сырой ``TCP 1883`` и ``SSL 8883``
  на разных облаках). Учитель автоматически захватывает первый общий двусторонний
  канал, который не режется провайдерами обеих сторон, а лишние соединения
  закрываются. На транспорте отключена строгая проверка подмены SSL-сертификата
  (``QSslSocket.VerifyNone``), чтобы домашние антивирусы (Kaspersky / Dr.Web)
  не рвали связь; безопасность обеспечивается сквозным шифрованием пакетов
  ``PBKDF2 + BLAKE2b + HMAC-SHA256`` по 6-значному коду;
* **прямой режим (опционально)** — учитель поднимает ``QWebSocketServer``
  на своём ПК (если есть «белый» IP, туннель или общая сеть), а ученик
  подключается напрямую по ``ws://host:port`` с тем же 6-значным кодом.
"""

from __future__ import annotations

import secrets
import time
import warnings
from typing import Any

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import (
    QHostAddress,
    QNetworkRequest,
    QSslConfiguration,
    QSslSocket,
    QTcpSocket,
)
from PySide6.QtWebSockets import QWebSocket, QWebSocketServer

from app.core import online_assist
from app.core.network_guard import NetworkGuard


class _RelayLink(QObject):
    """Одно MQTT-соединение поверх QWebSocket (ws/wss) или QTcpSocket/QSslSocket (tcp/ssl)."""

    suback_ready = Signal(object)  # self
    publish_received = Signal(object, str, bytes)  # (self, topic, payload)
    link_closed = Signal(object, str)  # (self, reason)

    def __init__(
        self,
        endpoint: online_assist.RelayEndpoint,
        role: str,
        in_topic: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.endpoint = endpoint
        self.role = role
        self.in_topic = in_topic
        self.ready = False
        self._closed = False
        self._parser = online_assist.MqttStreamParser()
        self._assembler = online_assist.PacketAssembler()
        self._ws: QWebSocket | None = None
        self._tcp: QTcpSocket | None = None

    def open_link(self) -> None:
        self.close_link()
        self._closed = False
        self.ready = False
        self._parser.clear()
        self._assembler.clear()

        kind = self.endpoint.kind
        if kind in ("ws", "wss"):
            ws = QWebSocket()
            if kind == "wss":
                cfg = QSslConfiguration.defaultConfiguration()
                cfg.setPeerVerifyMode(QSslSocket.VerifyNone)
                ws.setSslConfiguration(cfg)
                ws.sslErrors.connect(lambda _errs, w=ws: w.ignoreSslErrors())
            ws.connected.connect(self._on_transport_connected)
            ws.disconnected.connect(self._on_transport_disconnected)
            ws.binaryMessageReceived.connect(self._on_ws_binary)
            ws.errorOccurred.connect(self._on_ws_error)
            self._ws = ws

            req = QNetworkRequest(QUrl(self.endpoint.target))
            req.setRawHeader(b"Sec-WebSocket-Protocol", b"mqtt")
            ws.open(req)
            return

        host, _, port_str = self.endpoint.target.partition(":")
        port = int(port_str or 1883)
        if kind == "ssl":
            ssl_sock = QSslSocket(self)
            ssl_sock.setPeerVerifyMode(QSslSocket.VerifyNone)
            ssl_sock.sslErrors.connect(lambda _errs, s=ssl_sock: s.ignoreSslErrors())
            ssl_sock.encrypted.connect(self._on_transport_connected)
            sock: QTcpSocket = ssl_sock
        else:
            sock = QTcpSocket(self)
            sock.connected.connect(self._on_transport_connected)

        sock.disconnected.connect(self._on_transport_disconnected)
        sock.readyRead.connect(self._on_tcp_ready_read)
        sock.errorOccurred.connect(self._on_tcp_error)
        self._tcp = sock

        if kind == "ssl":
            assert isinstance(sock, QSslSocket)
            sock.connectToHostEncrypted(host, port)
        else:
            sock.connectToHost(host, port)

    def close_link(self) -> None:
        self._closed = True
        self.ready = False
        self._parser.clear()
        self._assembler.clear()

        ws = self._ws
        self._ws = None
        if ws is not None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                for sig_name in (
                    "connected",
                    "disconnected",
                    "binaryMessageReceived",
                    "errorOccurred",
                    "sslErrors",
                ):
                    try:
                        getattr(ws, sig_name).disconnect()
                    except Exception:
                        pass
            try:
                if ws.isValid():
                    ws.sendBinaryMessage(
                        QByteArray(online_assist.mqtt_disconnect_packet())
                    )
                ws.abort()
            except Exception:
                pass
            ws.deleteLater()

        tcp = self._tcp
        self._tcp = None
        if tcp is not None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                for sig_name in (
                    "connected",
                    "encrypted",
                    "disconnected",
                    "readyRead",
                    "errorOccurred",
                    "sslErrors",
                ):
                    if hasattr(tcp, sig_name):
                        try:
                            getattr(tcp, sig_name).disconnect()
                        except Exception:
                            pass
            try:
                if tcp.state() == QTcpSocket.ConnectedState:
                    tcp.write(online_assist.mqtt_disconnect_packet())
                    tcp.flush()
                tcp.abort()
            except Exception:
                pass
            tcp.deleteLater()

    def bytes_to_write(self) -> int:
        if self._ws is not None:
            return int(self._ws.bytesToWrite())
        if self._tcp is not None:
            return int(self._tcp.bytesToWrite())
        return 0

    def send_raw_mqtt(self, packet: bytes) -> bool:
        if self._closed:
            return False
        if self._ws is not None:
            self._ws.sendBinaryMessage(QByteArray(packet))
            return True
        if self._tcp is not None and self._tcp.state() == QTcpSocket.ConnectedState:
            self._tcp.write(packet)
            return True
        return False

    def send_ping(self) -> None:
        if self.ready:
            self.send_raw_mqtt(online_assist.mqtt_pingreq_packet())

    def publish_blob(self, topic: str, blob: bytes, seq: int) -> bool:
        if not self.ready:
            return False
        for chunk in online_assist.split_chunks(blob, seq):
            if not self.send_raw_mqtt(
                online_assist.mqtt_publish_packet(topic, chunk)
            ):
                return False
        return True

    # -------------------------------------------------------------- callbacks
    def _on_transport_connected(self) -> None:
        if self._closed:
            return
        client_id = f"oge_{self.role[0]}_{secrets.token_hex(6)}"
        pkt = online_assist.mqtt_connect_packet(
            client_id,
            keepalive=25,
            username=self.endpoint.username,
            password=self.endpoint.password,
        )
        self.send_raw_mqtt(pkt)

    def _on_ws_binary(self, data: QByteArray) -> None:
        if not self._closed:
            self._consume_bytes(bytes(data))

    def _on_tcp_ready_read(self) -> None:
        if not self._closed and self._tcp is not None:
            self._consume_bytes(bytes(self._tcp.readAll()))

    def _consume_bytes(self, raw: bytes) -> None:
        for pkt_type, topic, payload in self._parser.feed(raw):
            if pkt_type == online_assist.MQTT_CONNACK:
                if len(payload) >= 2 and payload[1] != 0:
                    self._fail(f"отказ брокера ({payload[1]})")
                    return
                self.send_raw_mqtt(
                    online_assist.mqtt_subscribe_packet(1, self.in_topic)
                )
            elif pkt_type == online_assist.MQTT_SUBACK:
                if not self.ready:
                    self.ready = True
                    self.suback_ready.emit(self)
            elif pkt_type == online_assist.MQTT_PUBLISH:
                if topic == self.in_topic:
                    assembled = self._assembler.feed(payload)
                    if assembled is not None:
                        self.publish_received.emit(self, topic, assembled)

    def _on_transport_disconnected(self) -> None:
        if not self._closed:
            self._fail("соединение закрыто")

    def _on_ws_error(self, _err) -> None:
        if not self._closed:
            msg = self._ws.errorString() if self._ws is not None else "ошибка WS"
            self._fail(msg)

    def _on_tcp_error(self, _err) -> None:
        if not self._closed:
            msg = self._tcp.errorString() if self._tcp is not None else "ошибка TCP"
            self._fail(msg)

    def _fail(self, reason: str) -> None:
        if self._closed:
            return
        self.close_link()
        self.link_closed.emit(self, reason)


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

    CONNECT_CHECK_MS = 5500
    RETRY_DEAD_LINKS_MS = 6500
    MQTT_PING_MS = 18_000
    HELLO_INTERVAL_MS = 1400
    PEER_STALE_S = 10.0
    HEAVY_BACKLOG_LIMIT = 96 * 1024

    BATCHABLE_TYPES = frozenset({"mouse", "wheel", "key", "laser"})
    MIN_SMALL_GAP_S = 0.03

    def __init__(
        self,
        role: str,
        parent: QObject | None = None,
        *,
        relays: tuple[online_assist.RelayEndpoint, ...] | list[online_assist.RelayEndpoint] | None = None,
    ) -> None:
        super().__init__(parent)
        if role not in ("student", "teacher"):
            raise ValueError("role must be 'student' or 'teacher'")
        self.role = role
        self._relays = tuple(relays or online_assist.DEFAULT_RELAYS)
        self._links: list[_RelayLink] = []
        self._active_link: _RelayLink | None = None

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
        self._msg_seq = 0
        self._last_small_sent = 0.0
        self._batch_queue: list[tuple[str, dict[str, Any]]] = []

        self._ws: QWebSocket | None = None
        self._server: QWebSocketServer | None = None

        self._connect_timer = QTimer(self)
        self._connect_timer.setSingleShot(True)
        self._connect_timer.timeout.connect(self._on_connect_check)

        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(self.RETRY_DEAD_LINKS_MS)
        self._retry_timer.timeout.connect(self._retry_unready_links)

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

    @property
    def active_relay_name(self) -> str:
        if self._active_link is not None:
            return self._active_link.endpoint.name
        return "прямой канал" if self._mode != "relay" else ""

    def ready_relay_count(self) -> int:
        return sum(1 for link in self._links if link.ready)

    def server_port(self) -> int:
        if self._server is not None and self._server.isListening():
            return int(self._server.serverPort())
        return 0

    def can_send_heavy(self) -> bool:
        """Можно ли отправлять очередной кадр, не забивая буфер сокета."""
        if not self._running or not self._paired:
            return False
        if self._mode == "relay":
            if self._active_link is None or not self._active_link.ready:
                return False
            return self._active_link.bytes_to_write() < self.HEAVY_BACKLOG_LIMIT
        if not self._transport_ready or self._ws is None:
            return False
        return int(self._ws.bytesToWrite()) < self.HEAVY_BACKLOG_LIMIT

    # ---------------------------------------------------------------- lifecycle
    def start_relay(
        self,
        code: str,
        local_info: dict[str, Any] | None = None,
    ) -> None:
        """Запускает параллельный поиск общего ретранслятора по 6-значному коду."""
        self.stop(silent=True)
        self._setup_keys(code, local_info)
        self._mode = "relay"
        self._running = True
        self._open_all_relays()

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
        if was_running:
            try:
                self._transmit_raw("bye", {}, b"")
            except Exception:
                pass
        self._running = False
        self._transport_ready = False
        self._paired = False
        self._active_link = None
        self._connect_timer.stop()
        self._retry_timer.stop()
        self._ping_timer.stop()
        self._hello_timer.stop()
        self._batch_timer.stop()
        self._batch_queue.clear()
        self._close_all_relays()
        self._close_direct_socket()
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
    def send_packet(
        self,
        msg_type: str,
        meta: dict[str, Any] | None = None,
        binary: bytes = b"",
    ) -> bool:
        """Шифрует и отправляет пакет собеседнику (с микро-склейкой пачек для MQTT)."""
        if not self._running:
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
        if not self._running:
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
        *,
        via_link: _RelayLink | None = None,
        broadcast_ready: bool = False,
    ) -> bool:
        if not self._running:
            return False
        blob = online_assist.seal_packet(
            self._enc_key, self._mac_key, msg_type, meta, binary
        )
        self._msg_seq = (self._msg_seq + 1) & 0xFFFFFFFF

        if self._mode == "relay":
            if via_link is not None:
                return via_link.publish_blob(self._out_topic, blob, self._msg_seq)
            if broadcast_ready:
                sent_any = False
                for link in list(self._links):
                    if link.ready and link.publish_blob(
                        self._out_topic, blob, self._msg_seq
                    ):
                        sent_any = True
                return sent_any
            if self._active_link is not None and self._active_link.ready:
                return self._active_link.publish_blob(
                    self._out_topic, blob, self._msg_seq
                )
            return False

        if not self._transport_ready or self._ws is None:
            return False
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

    # ---------------------------------------------- multi-radar relay pool
    def _open_all_relays(self) -> None:
        self._close_all_relays()
        self._active_link = None
        self._transport_ready = False
        total = len(self._relays)
        self.state_changed.emit(
            "connecting",
            f"Поиск рабочих каналов связи (0/{total})…",
        )
        for ep in self._relays:
            link = _RelayLink(ep, self.role, self._in_topic, self)
            link.suback_ready.connect(self._on_relay_link_ready)
            link.publish_received.connect(self._on_relay_link_publish)
            link.link_closed.connect(self._on_relay_link_closed)
            self._links.append(link)
            link.open_link()

        self._connect_timer.start(self.CONNECT_CHECK_MS)
        self._retry_timer.start()
        self._ping_timer.start()
        self._hello_timer.start()

    def _close_all_relays(self) -> None:
        links = self._links
        self._links = []
        self._active_link = None
        for link in links:
            link.close_link()
            link.deleteLater()

    def _lock_active_link(self, chosen: _RelayLink) -> None:
        """Фиксирует выбранный общий канал и закрывает резервные соединения."""
        self._active_link = chosen
        self._retry_timer.stop()
        for link in list(self._links):
            if link is not chosen:
                link.close_link()

    def _reopen_radar(self, status_text: str) -> None:
        """Переоткрывает все каналы радара при обрыве активного канала."""
        if not self._running or self._mode != "relay":
            return
        self._paired = False
        self._active_link = None
        self.state_changed.emit("waiting", status_text)
        for link in self._links:
            if not link.ready:
                link.open_link()
        self._retry_timer.start()
        self._connect_timer.start(self.CONNECT_CHECK_MS)
        self._send_hello()

    def _emit_waiting_status(self) -> None:
        if not self._running or self._paired or self._mode != "relay":
            return
        ready = self.ready_relay_count()
        total = len(self._links)
        if ready <= 0:
            return
        who = "учителя" if self.role == "student" else "ученика"
        names = ", ".join(
            link.endpoint.name for link in self._links if link.ready
        )[:56]
        self.state_changed.emit(
            "waiting",
            f"Каналов открыто: {ready}/{total} ({names}) · ждём {who} по коду "
            f"{online_assist.format_code(self._code)}",
        )

    def _on_relay_link_ready(self, link: _RelayLink) -> None:
        if not self._running or self._mode != "relay":
            return
        if self._paired and self._active_link is not None and link is not self._active_link:
            link.close_link()
            return
        self._transport_ready = True
        self._connect_timer.stop()
        self._emit_waiting_status()
        # Сразу отправляем приветствие в только что открывшийся канал.
        self._transmit_raw("hello", self._local_info, b"", via_link=link)

    def _on_relay_link_publish(
        self, link: _RelayLink, _topic: str, blob: bytes
    ) -> None:
        if not self._running or self._mode != "relay":
            return
        if self._active_link is not None and link is not self._active_link:
            return
        self._handle_sealed_blob(blob, source_link=link)

    def _on_relay_link_closed(self, link: _RelayLink, _reason: str) -> None:
        if not self._running or self._mode != "relay":
            return
        if self._active_link is link:
            was_paired = self._paired
            self._paired = False
            self._active_link = None
            if was_paired:
                self.peer_disconnected.emit()
            self._reopen_radar("Активный канал оборвался, переключаемся на резервный…")
            return
        if not self._paired:
            self._transport_ready = self.ready_relay_count() > 0
            self._emit_waiting_status()

    def _retry_unready_links(self) -> None:
        if not self._running or self._mode != "relay" or self._paired:
            return
        for link in self._links:
            if not link.ready:
                link.open_link()

    def _on_connect_check(self) -> None:
        if not self._running:
            return
        if self._mode == "relay":
            if self.ready_relay_count() > 0 or self._paired:
                return
            fw_blocked = False
            try:
                fw_blocked = NetworkGuard._rule_exists(NetworkGuard.RULE_BLOCK)
            except Exception:
                fw_blocked = False
            if fw_blocked:
                self.state_changed.emit(
                    "error",
                    "Все каналы заблокированы правилом брандмауэра OGE_BlockInternet "
                    "(отключите «Блокировать интернет» в настройках программы).",
                )
            else:
                self.state_changed.emit(
                    "error",
                    f"Ни один из {len(self._links)} каналов не отвечает — проверьте интернет, "
                    "антивирус или используйте «Прямой сервер».",
                )
        elif not self._transport_ready:
            self.state_changed.emit(
                "error", "Не удалось подключиться по прямому адресу (таймаут)"
            )

    # --------------------------------------------------------- direct WebSocket
    def _close_direct_socket(self) -> None:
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
                "sslErrors",
            ):
                if hasattr(ws, sig_name):
                    try:
                        getattr(ws, sig_name).disconnect()
                    except Exception:
                        pass
        try:
            ws.abort()
        except Exception:
            pass
        ws.deleteLater()

    def _open_direct_socket(self, url: str) -> None:
        self._transport_ready = False
        self._close_direct_socket()
        self.state_changed.emit("connecting", f"Прямое подключение к {url}…")
        ws = QWebSocket()
        if url.startswith("wss://"):
            cfg = QSslConfiguration.defaultConfiguration()
            cfg.setPeerVerifyMode(QSslSocket.VerifyNone)
            ws.setSslConfiguration(cfg)
            ws.sslErrors.connect(lambda _errs, w=ws: w.ignoreSslErrors())
        ws.connected.connect(self._on_direct_connected)
        ws.disconnected.connect(self._on_direct_disconnected)
        ws.binaryMessageReceived.connect(self._on_direct_binary)
        ws.errorOccurred.connect(self._on_direct_error)
        self._ws = ws
        self._connect_timer.start(self.CONNECT_CHECK_MS)
        ws.open(QUrl(url))

    def _on_server_new_connection(self) -> None:
        if self._server is None or not self._running:
            return
        incoming = self._server.nextPendingConnection()
        if incoming is None:
            return
        self._close_direct_socket()
        incoming.disconnected.connect(self._on_direct_disconnected)
        incoming.binaryMessageReceived.connect(self._on_direct_binary)
        incoming.errorOccurred.connect(self._on_direct_error)
        self._ws = incoming
        self._transport_ready = True
        self._send_hello()

    def _on_direct_connected(self) -> None:
        self._connect_timer.stop()
        self._transport_ready = True
        self._hello_timer.start()
        self.state_changed.emit(
            "waiting", "Соединение открыто, проверяем код сессии…"
        )
        self._send_hello()

    def _on_direct_binary(self, data: QByteArray) -> None:
        if self._running:
            self._handle_sealed_blob(bytes(data), source_link=None)

    def _on_direct_disconnected(self) -> None:
        if not self._running:
            return
        was_paired = self._paired
        self._transport_ready = False
        self._paired = False
        if was_paired:
            self.peer_disconnected.emit()
        if self._mode == "direct_server":
            self.state_changed.emit(
                "waiting",
                f"Клиент отключился · сервер ждёт на порту {self._direct_port}",
            )
        else:
            self.state_changed.emit("error", "Прямое соединение разорвано")

    def _on_direct_error(self, _err) -> None:
        if not self._running or self._mode != "direct_client":
            return
        self._connect_timer.stop()
        err_text = self._ws.errorString() if self._ws is not None else "ошибка сети"
        self.state_changed.emit("error", f"Ошибка прямого подключения: {err_text}")

    # ---------------------------------------------------- protocol & keepalives
    def _handle_sealed_blob(
        self,
        blob: bytes,
        *,
        source_link: _RelayLink | None = None,
    ) -> None:
        opened = online_assist.open_packet(self._enc_key, self._mac_key, blob)
        if opened is None:
            return
        msg_type, meta, binary = opened
        self._peer_last_seen = time.monotonic()

        if msg_type == "bye":
            was_paired = self._paired
            self._paired = False
            if was_paired:
                self.peer_disconnected.emit()
            who = "Учитель" if self.role == "student" else "Ученик"
            if self._mode == "relay":
                self._reopen_radar(f"{who} отключился · ждём повторного входа…")
            else:
                self.state_changed.emit(
                    "waiting", f"{who} отключился · ждём повторного входа…"
                )
            return

        # Асимметричный выбор общего ретранслятора без гонки:
        # 1) Учитель (leader) фиксирует первый живой канал, откуда пришёл пакет
        #    ученика, и шлёт ответ с маркером ``lock=True`` только в этот канал.
        # 2) Ученик отвечает на ``hello`` в том же канале, но закрывает остальные
        #    каналы только тогда, когда получил подтверждённый пакет с ``lock=True``
        #    (или рабочий пакет) от учителя именно в этом канале.
        if self._mode == "relay" and source_link is not None:
            if self.role == "teacher":
                if self._active_link is None:
                    self._lock_active_link(source_link)
                reply_info = dict(self._local_info)
                reply_info["lock"] = True
                reply_info["relay"] = source_link.endpoint.name
                if msg_type == "hello":
                    self._transmit_raw(
                        "welcome", reply_info, b"", via_link=source_link
                    )
            else:
                # role == "student"
                is_locked_by_teacher = bool(meta.get("lock")) or msg_type not in (
                    "hello",
                    "welcome",
                )
                if is_locked_by_teacher and self._active_link is None:
                    self._lock_active_link(source_link)
                if msg_type == "hello":
                    self._transmit_raw(
                        "welcome", self._local_info, b"", via_link=source_link
                    )
                if not is_locked_by_teacher and self._active_link is None:
                    # Ждём пакет с lock=True от учителя, чтобы оба точно встали
                    # на один и тот же брокер.
                    return

        if msg_type in ("hello", "welcome"):
            if self._mode != "relay" and msg_type == "hello":
                self._transmit_raw("welcome", self._local_info, b"")
            if not self._paired:
                self._paired = True
                via = f" ({self.active_relay_name})" if self.active_relay_name else ""
                self.state_changed.emit("paired", f"Подключено{via}")
                self.peer_connected.emit(meta)
            return

        if msg_type == "keepalive":
            if not self._paired:
                self._paired = True
                via = f" ({self.active_relay_name})" if self.active_relay_name else ""
                self.state_changed.emit("paired", f"Подключено{via}")
                self.peer_connected.emit(meta)
            return

        if not self._paired:
            self._paired = True
            via = f" ({self.active_relay_name})" if self.active_relay_name else ""
            self.state_changed.emit("paired", f"Подключено{via}")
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
        if not self._running:
            return
        if self._mode == "relay":
            if self._active_link is not None and self._active_link.ready:
                info = dict(self._local_info)
                if self.role == "teacher":
                    info["lock"] = True
                self._transmit_raw("hello", info, b"", via_link=self._active_link)
            else:
                self._transmit_raw(
                    "hello", self._local_info, b"", broadcast_ready=True
                )
        elif self._transport_ready:
            self._transmit_raw("hello", self._local_info, b"")

    def _on_ping_tick(self) -> None:
        if not self._running or self._mode != "relay":
            return
        if self._active_link is not None:
            self._active_link.send_ping()
        else:
            for link in self._links:
                link.send_ping()

    def _on_hello_tick(self) -> None:
        if not self._running:
            return
        now = time.monotonic()
        if not self._paired:
            self._send_hello()
            return

        if self._peer_last_seen > 0 and now - self._peer_last_seen > self.PEER_STALE_S:
            was_paired = self._paired
            self._paired = False
            if was_paired:
                self.peer_disconnected.emit()
            if self._mode == "relay":
                self._reopen_radar("Связь прервалась, ищем живой канал…")
            else:
                self.state_changed.emit(
                    "waiting", "Связь прервалась, пытаемся восстановить…"
                )
                self._send_hello()
            return

        info = dict(self._local_info)
        if self.role == "teacher":
            info["lock"] = True
        self.send_packet("keepalive", info)


__all__ = ["OnlinePeerChannel"]
