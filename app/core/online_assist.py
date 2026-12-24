"""Протокол удалённой помощи через интернет по 6-значному коду.

Модуль не зависит от Qt и сторонних пакетов: использует только стандартную
библиотеку Python (``hashlib``, ``hmac``, ``zlib``, ``secrets``, ``struct``).

Что здесь живёт:
* генерация и разбор 6-значного кода сессии (``482-915``);
* вывод ключей шифрования, подписи и скрытого идентификатора комнаты из кода;
* сжатие (zlib), шифрование (поточный шифр на BLAKE2b в режиме счётчика) и
  проверка целостности (HMAC-SHA256) каждого пакета — публичный брокер не
  видит ни содержимого экрана, ни команд управления;
* нарезка и сборка крупных пакетов по кускам (32 КБ), чтобы кадры экрана
  стабильно проходили через любые публичные MQTT/WebSocket-брокеры;
* минимальный кодек пакетов MQTT v3.1.1 поверх бинарного WebSocket.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
import zlib
from typing import Any


@dataclass(frozen=True)
class RelayEndpoint:
    """Описание одного публичного MQTT-ретранслятора."""

    name: str
    kind: str  # "wss" | "ws" | "ssl" | "tcp"
    target: str
    username: str = ""
    password: str = ""


#: Разнородный пул ретрансляторов (разные облака, порт 443, WS без TLS SNI, сырой TCP/SSL).
#: Оба клиента опрашивают пул параллельно и автоматически выбирают общий живой канал.
DEFAULT_RELAYS: tuple[RelayEndpoint, ...] = (
    RelayEndpoint(
        "shiftr:443",
        "wss",
        "wss://public.cloud.shiftr.io:443",
        "public",
        "public",
    ),
    RelayEndpoint("mosquitto-ws:8080", "ws", "ws://test.mosquitto.org:8080"),
    RelayEndpoint("mosquitto-ssl:8883", "ssl", "test.mosquitto.org:8883"),
    RelayEndpoint(
        "shiftr-tcp:1883",
        "tcp",
        "public.cloud.shiftr.io:1883",
        "public",
        "public",
    ),
    RelayEndpoint("mosquitto-wss:8081", "wss", "wss://test.mosquitto.org:8081"),
    RelayEndpoint("emqx-tcp:1883", "tcp", "broker.emqx.io:1883"),
    RelayEndpoint("emqx-ws:8083", "ws", "ws://broker.emqx.io:8083/mqtt"),
    RelayEndpoint("emqx-wss:8084", "wss", "wss://broker.emqx.io:8084/mqtt"),
)

#: Обратная совместимость со старым списком URL.
DEFAULT_WSS_BROKERS: tuple[str, ...] = tuple(
    r.target for r in DEFAULT_RELAYS if r.kind in ("wss", "ws")
)

CODE_DIGITS = 6
PBKDF2_ITERATIONS = 20_000
_KDF_SALT = b"OfflineOGE-OnlineAssist-v1-2026"
_TOPIC_SALT = b"OfflineOGE-OnlineTopic-v1-2026"

PACKET_MAGIC = b"OG1"
CHUNK_MAGIC = b"OGC1"
CHUNK_SIZE = 20 * 1024
MAX_PACKET_BYTES = 2 * 1024 * 1024
ASSEMBLER_TTL_S = 15.0

# Типы пакетов MQTT v3.1.1 (верхние 4 бита первого байта).
MQTT_CONNECT = 1
MQTT_CONNACK = 2
MQTT_PUBLISH = 3
MQTT_SUBSCRIBE = 8
MQTT_SUBACK = 9
MQTT_PINGREQ = 12
MQTT_PINGRESP = 13
MQTT_DISCONNECT = 14


# ----------------------------------------------------------------- 6-digit code
def generate_code() -> str:
    """Генерирует случайный 6-значный код (строка из 6 цифр, например ``'482915'``)."""
    # Избегаем 000000 и совсем простых повторов.
    while True:
        value = f"{secrets.randbelow(1_000_000):06d}"
        if len(set(value)) >= 2:
            return value


def normalize_code(raw: Any) -> str:
    """Извлекает 6 цифр из пользовательского ввода; иначе пустая строка."""
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return digits if len(digits) == CODE_DIGITS else ""


def format_code(code: str) -> str:
    """Форматирует код для показа на экране: ``'482-915'``."""
    clean = normalize_code(code)
    if not clean:
        return str(code or "").strip()
    return f"{clean[:3]}-{clean[3:]}"


# ------------------------------------------------------------- crypto & framing
def derive_session_keys(code: str) -> tuple[bytes, bytes, str]:
    """Возвращает ``(enc_key, mac_key, room_id)`` для 6-значного кода."""
    clean = normalize_code(code)
    if not clean:
        raise ValueError("Ожидается 6-значный код сессии")
    material = hashlib.pbkdf2_hmac(
        "sha256",
        clean.encode("ascii"),
        _KDF_SALT,
        PBKDF2_ITERATIONS,
        dklen=64,
    )
    enc_key = material[:32]
    mac_key = material[32:64]
    room_id = hashlib.sha256(_TOPIC_SALT + clean.encode("ascii")).hexdigest()[:22]
    return enc_key, mac_key, room_id


def topic_for(room_id: str, direction: str) -> str:
    """MQTT-топик комнаты: ``s2t`` (ученик → учитель) или ``t2s`` (учитель → ученик)."""
    return f"oge/oa1/{room_id}/{direction}"


def _xor_keystream(enc_key: bytes, nonce: bytes, payload: bytes) -> bytes:
    """Быстрый поточный шифр на блоках BLAKE2b (64 байта на счётчик) + XOR."""
    if not payload:
        return b""
    total = len(payload)
    blocks = (total + 63) // 64
    stream_parts = [
        hashlib.blake2b(
            nonce + struct.pack("<I", counter),
            key=enc_key,
            digest_size=64,
        ).digest()
        for counter in range(blocks)
    ]
    keystream = b"".join(stream_parts)[:total]
    p_int = int.from_bytes(payload, "big")
    k_int = int.from_bytes(keystream, "big")
    return (p_int ^ k_int).to_bytes(total, "big")


def seal_packet(
    enc_key: bytes,
    mac_key: bytes,
    msg_type: str,
    meta: dict[str, Any] | None = None,
    binary: bytes = b"",
) -> bytes:
    """Упаковывает, сжимает, шифрует и подписывает сообщение."""
    header_obj = {"t": str(msg_type), "m": meta or {}}
    header_bytes = json.dumps(
        header_obj, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    raw = struct.pack(">I", len(header_bytes)) + header_bytes + bytes(binary or b"")
    # JPEG уже сжат — для крупных бинарных кадров не тратим CPU на тяжёлый уровень.
    level = 1 if len(binary) > 8192 else 6
    compressed = zlib.compress(raw, level=level)
    nonce = os.urandom(16)
    ciphertext = _xor_keystream(enc_key, nonce, compressed)
    body = PACKET_MAGIC + nonce + ciphertext
    tag = hmac.new(mac_key, body, hashlib.sha256).digest()[:16]
    return body + tag


def open_packet(
    enc_key: bytes,
    mac_key: bytes,
    blob: bytes,
) -> tuple[str, dict[str, Any], bytes] | None:
    """Проверяет подпись, расшифровывает и распаковывает сообщение."""
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        return None
    data = bytes(blob)
    min_len = len(PACKET_MAGIC) + 16 + 16
    if len(data) < min_len or len(data) > MAX_PACKET_BYTES:
        return None
    if not data.startswith(PACKET_MAGIC):
        return None
    body, tag = data[:-16], data[-16:]
    expected = hmac.new(mac_key, body, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected):
        return None
    nonce = body[len(PACKET_MAGIC) : len(PACKET_MAGIC) + 16]
    ciphertext = body[len(PACKET_MAGIC) + 16 :]
    compressed = _xor_keystream(enc_key, nonce, ciphertext)
    try:
        raw = zlib.decompress(compressed)
    except zlib.error:
        return None
    if len(raw) < 4 or len(raw) > MAX_PACKET_BYTES:
        return None
    (header_len,) = struct.unpack(">I", raw[:4])
    if header_len <= 0 or 4 + header_len > len(raw):
        return None
    try:
        header_obj = json.loads(raw[4 : 4 + header_len].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(header_obj, dict):
        return None
    msg_type = str(header_obj.get("t") or "")
    meta = header_obj.get("m")
    if not msg_type or not isinstance(meta, dict):
        return None
    binary = raw[4 + header_len :]
    return msg_type, meta, binary


# --------------------------------------------------------- chunking / assembly
def split_chunks(blob: bytes, msg_id: int, chunk_size: int = CHUNK_SIZE) -> list[bytes]:
    """Режет зашифрованный пакет на части для безопасной пересылки через MQTT."""
    if len(blob) <= chunk_size:
        return [blob]
    parts: list[bytes] = []
    slices = [blob[i : i + chunk_size] for i in range(0, len(blob), chunk_size)]
    total = len(slices)
    uid = msg_id & 0xFFFFFFFF
    for idx, part in enumerate(slices):
        header = CHUNK_MAGIC + struct.pack(">IHH", uid, idx, total)
        parts.append(header + part)
    return parts


class PacketAssembler:
    """Собирает разрезанные пакеты обратно в цельный зашифрованный блок."""

    def __init__(self) -> None:
        self._pending: dict[int, tuple[float, int, dict[int, bytes]]] = {}

    def clear(self) -> None:
        self._pending.clear()

    def feed(self, frame: bytes) -> bytes | None:
        data = bytes(frame)
        if not data.startswith(CHUNK_MAGIC):
            return data
        header_size = len(CHUNK_MAGIC) + 8
        if len(data) <= header_size:
            return None
        uid, idx, total = struct.unpack(
            ">IHH", data[len(CHUNK_MAGIC) : header_size]
        )
        if total == 0 or total > 128 or idx >= total:
            return None
        now = time.monotonic()
        self._cleanup(now)
        entry = self._pending.get(uid)
        if entry is None or entry[1] != total:
            parts: dict[int, bytes] = {}
            self._pending[uid] = (now, total, parts)
        else:
            parts = entry[2]
        parts[idx] = data[header_size:]
        if len(parts) < total:
            return None
        self._pending.pop(uid, None)
        assembled = b"".join(parts[i] for i in range(total))
        if len(assembled) > MAX_PACKET_BYTES:
            return None
        return assembled

    def _cleanup(self, now: float) -> None:
        if not self._pending:
            return
        expired = [
            uid
            for uid, (created, _total, _parts) in self._pending.items()
            if now - created > ASSEMBLER_TTL_S
        ]
        for uid in expired:
            self._pending.pop(uid, None)


# ------------------------------------------------------------ MQTT v3.1.1 wire
def _encode_varint(length: int) -> bytes:
    out = bytearray()
    while True:
        encoded = length % 128
        length //= 128
        if length > 0:
            encoded |= 0x80
        out.append(encoded)
        if length == 0:
            break
    return bytes(out)


def _encode_utf8(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack(">H", len(raw)) + raw


def mqtt_connect_packet(
    client_id: str,
    keepalive: int = 25,
    username: str = "",
    password: str = "",
) -> bytes:
    """Формирует пакет MQTT CONNECT (v3.1.1, Clean Session, опциональный логин)."""
    flags = 0x02  # Clean Session
    payload_parts = [_encode_utf8(client_id)]
    if username:
        flags |= 0x80
        payload_parts.append(_encode_utf8(username))
        if password:
            flags |= 0x40
            payload_parts.append(_encode_utf8(password))
    var_header = (
        _encode_utf8("MQTT")
        + bytes([0x04])  # Protocol Level 4 = MQTT 3.1.1
        + bytes([flags])
        + struct.pack(">H", max(10, int(keepalive)))
    )
    body = var_header + b"".join(payload_parts)
    return bytes([MQTT_CONNECT << 4]) + _encode_varint(len(body)) + body


def mqtt_subscribe_packet(packet_id: int, topic: str) -> bytes:
    """Формирует пакет MQTT SUBSCRIBE (QoS 0)."""
    var_header = struct.pack(">H", packet_id & 0xFFFF or 1)
    payload = _encode_utf8(topic) + bytes([0x00])  # QoS 0
    body = var_header + payload
    return bytes([(MQTT_SUBSCRIBE << 4) | 0x02]) + _encode_varint(len(body)) + body


def mqtt_publish_packet(topic: str, payload: bytes) -> bytes:
    """Формирует пакет MQTT PUBLISH (QoS 0, retain=0)."""
    body = _encode_utf8(topic) + bytes(payload)
    return bytes([MQTT_PUBLISH << 4]) + _encode_varint(len(body)) + body


def mqtt_pingreq_packet() -> bytes:
    return bytes([MQTT_PINGREQ << 4, 0x00])


def mqtt_disconnect_packet() -> bytes:
    return bytes([MQTT_DISCONNECT << 4, 0x00])


class MqttStreamParser:
    """Потоковый разбор входящих бинарных кадров MQTT v3.1.1."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def clear(self) -> None:
        self._buf.clear()

    def feed(self, chunk: bytes) -> list[tuple[int, str, bytes]]:
        """Возвращает список ``(packet_type, topic, payload)``."""
        if chunk:
            self._buf.extend(chunk)
        events: list[tuple[int, str, bytes]] = []
        while len(self._buf) >= 2:
            first = self._buf[0]
            pkt_type = (first >> 4) & 0x0F
            flags = first & 0x0F

            multiplier = 1
            rem_len = 0
            idx = 1
            complete_len = False
            while idx < len(self._buf):
                encoded = self._buf[idx]
                rem_len += (encoded & 0x7F) * multiplier
                idx += 1
                if (encoded & 0x80) == 0:
                    complete_len = True
                    break
                multiplier *= 128
                if multiplier > 128 * 128 * 128:
                    # Битый поток — сбрасываем буфер.
                    self._buf.clear()
                    return events
            if not complete_len:
                break
            total_size = idx + rem_len
            if len(self._buf) < total_size:
                break

            body = bytes(self._buf[idx:total_size])
            del self._buf[:total_size]

            if pkt_type == MQTT_PUBLISH:
                if len(body) < 2:
                    continue
                (topic_len,) = struct.unpack(">H", body[:2])
                pos = 2 + topic_len
                if pos > len(body):
                    continue
                topic = body[2:pos].decode("utf-8", errors="replace")
                qos = (flags >> 1) & 0x03
                if qos > 0:
                    if pos + 2 > len(body):
                        continue
                    pos += 2  # Packet Identifier для QoS 1/2
                events.append((pkt_type, topic, body[pos:]))
            else:
                events.append((pkt_type, "", body))
        return events


__all__ = [
    "CHUNK_SIZE",
    "CODE_DIGITS",
    "DEFAULT_RELAYS",
    "DEFAULT_WSS_BROKERS",
    "MQTT_CONNACK",
    "MQTT_PINGRESP",
    "MQTT_PUBLISH",
    "MQTT_SUBACK",
    "MqttStreamParser",
    "PacketAssembler",
    "RelayEndpoint",
    "derive_session_keys",
    "format_code",
    "generate_code",
    "mqtt_connect_packet",
    "mqtt_disconnect_packet",
    "mqtt_pingreq_packet",
    "mqtt_publish_packet",
    "mqtt_subscribe_packet",
    "normalize_code",
    "open_packet",
    "seal_packet",
    "split_chunks",
    "topic_for",
]
