"""Прямой локальный канал «Монитор класса» (аналог Veyon).

Учитель открывает окно монитора, поднимает ``QWebSocketServer`` на своём
компьютере и кладёт в общую папку данных маленькое приглашение
``<данные>/remote/monitor.json``: адрес, порт и случайный ключ канала.
Программа ученика замечает файл (опрос в фоновом потоке), сама подключается
исходящим соединением к учителю и шлёт кадры всего рабочего стола, пока
учитель не закроет монитор. Если прямой канал недоступен (старая версия,
брандмауэр, порт), учитель открывает конкретного ученика старым файловым
способом через :mod:`app.core.remote_assist`.

Модуль не зависит от Qt: только стандартная библиотека и ``remote_assist``.
Секретный ключ канала никогда не пишется в журнал и не выводится в консоль.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import socket
import threading
import time

from app.core import remote_assist

#: Имя файла-приглашения в подпапке ``remote`` общей папки данных.
MONITOR_FILENAME = "monitor.json"

#: Основной TCP-порт учителя. Если занят — берём следующий или свободный.
DEFAULT_PORT = 47200
PORT_ATTEMPTS = 8

#: Приглашение переписывается учителем раз в 3 секунды и считается мёртвым,
#: если файл не менялся дольше 12 секунд (без опоры на часы компьютеров).
ENDPOINT_REFRESH_SECONDS = 3
ENDPOINT_STALE_SECONDS = 12
ENDPOINT_TTL_SECONDS = 15

#: Первая версия программы, умеющая прямой канал монитора.
LAN_MONITOR_MIN_VERSION = "4.4.0"

#: Параметры потока кадров. Сетка — маленькие редкие кадры, фокус — крупнее и чаще.
GRID_MAX_WIDTH = 480
GRID_QUALITY = 38
GRID_INTERVAL_MS = 400

FOCUS_MAX_WIDTH = 1400
FOCUS_QUALITY = 55
FOCUS_INTERVAL_MS = 120

#: Ограничения, чтобы пакет из сети не мог попросить невозможных значений.
MIN_MAX_WIDTH = 160
MAX_MAX_WIDTH = 3840
MIN_QUALITY = 20
MAX_QUALITY = 85
MIN_INTERVAL_MS = 80
MAX_INTERVAL_MS = 5000

_KDF_SALT = b"OfflineOGE-LanMonitor-v1-2026"
KDF_ITERATIONS = 20_000
_TOKEN_MIN_LEN = 16
_TOKEN_MAX_LEN = 128
_MAX_INSTANCE_ID = 120

#: Сериализует запись и удаление приглашения внутри процесса: закрытое окно
#: не должно удалить monitor.json, который уже переписало новое окно.
_ENDPOINT_LOCK = threading.RLock()


# ------------------------------------------------------------------ endpoints
def monitor_path(base_path: str) -> str:
    """Путь к файлу-приглашению учителя в общей папке данных."""
    return os.path.join(remote_assist.remote_dir(base_path), MONITOR_FILENAME)


def new_token() -> str:
    """Случайный ключ канала (не для вывода в журнал)."""
    return secrets.token_hex(24)


def derive_keys(token: str) -> tuple[bytes, bytes]:
    """Ключи шифрования и подписи пакетов из общего ключа канала."""
    raw = str(token or "").encode("utf-8")
    if len(raw) < _TOKEN_MIN_LEN or len(raw) > _TOKEN_MAX_LEN:
        raise ValueError("Некорректный ключ канала")
    material = hashlib.pbkdf2_hmac(
        "sha256", raw, _KDF_SALT, KDF_ITERATIONS, dklen=64
    )
    return material[:32], material[32:]


def safe_instance_id(value: object) -> str:
    """Идентификатор экземпляра программы, пригодный для словарей и логов."""
    clean = str(value or "").strip()
    if not clean or len(clean) > _MAX_INSTANCE_ID:
        return ""
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.:")
    if any(char not in allowed for char in clean):
        return ""
    return clean


def write_endpoint(base_path: str, payload: dict) -> bool:
    """Атомарно пишет приглашение учителя; ``False`` — папка недоступна."""
    if not base_path:
        return False
    data = dict(payload or {})
    now = time.time()
    data.setdefault("updated_at", now)
    data["expires_at"] = now + ENDPOINT_TTL_SECONDS
    path = monitor_path(base_path)
    with _ENDPOINT_LOCK:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return remote_assist.write_json(path, data)


def read_endpoint(base_path: str) -> dict | None:
    """Читает и проверяет приглашение; ``None`` — файла нет или он битый."""
    if not base_path:
        return None
    data = remote_assist.read_json(monitor_path(base_path))
    if not isinstance(data, dict):
        return None
    host = str(data.get("host") or "").strip()
    token = str(data.get("token") or "").strip()
    try:
        port = int(data.get("port") or 0)
    except (TypeError, ValueError):
        return None
    if not host or len(token) < _TOKEN_MIN_LEN or not (1 <= port <= 65535):
        return None
    return data


def remove_endpoint(base_path: str, token: str = "") -> None:
    """Убирает приглашение (только своё, если передан ключ)."""
    if not base_path:
        return
    path = monitor_path(base_path)
    # Чтение токена и удаление — под одним замком, иначе между ними новое
    # окно успело бы записать своё приглашение, и мы снесли бы уже его.
    with _ENDPOINT_LOCK:
        if token:
            current = remote_assist.read_json(path)
            if isinstance(current, dict) and str(current.get("token") or "") != str(token):
                return  # файл уже переписан другим учителем — не трогаем
        try:
            os.remove(path)
        except OSError:
            pass


# ------------------------------------------------------------------- versions
def version_tuple(value: object) -> tuple[int, ...]:
    """``'4.4.0'`` → ``(4, 4, 0)``; пустая/битая строка → ``()``."""
    parts: list[int] = []
    for chunk in str(value or "").replace(",", ".").split("."):
        digits = "".join(char for char in chunk.strip() if char.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def supports_lan_monitor(version: object) -> bool:
    """Умеет ли сборка ученика работать с прямым каналом монитора."""
    parts = version_tuple(version)
    if not parts:
        return False
    return parts >= version_tuple(LAN_MONITOR_MIN_VERSION)


# ------------------------------------------------------------------- profiles
def grid_config() -> dict:
    """Параметры кадров для миниатюр в сетке."""
    return {
        "mode": "grid",
        "max_width": GRID_MAX_WIDTH,
        "quality": GRID_QUALITY,
        "interval_ms": GRID_INTERVAL_MS,
    }


def focus_config() -> dict:
    """Параметры кадров для увеличенного экрана одного ученика."""
    return {
        "mode": "focus",
        "max_width": FOCUS_MAX_WIDTH,
        "quality": FOCUS_QUALITY,
        "interval_ms": FOCUS_INTERVAL_MS,
    }


def normalize_config(config: object) -> dict:
    """Приводит присланные параметры к безопасным границам."""
    data = config if isinstance(config, dict) else {}
    mode = str(data.get("mode") or "grid").strip().lower()
    if mode not in ("grid", "focus"):
        mode = "grid"
    defaults = grid_config() if mode == "grid" else focus_config()

    def _int(key: str, low: int, high: int) -> int:
        try:
            value = int(data.get(key, defaults[key]))
        except (TypeError, ValueError):
            value = int(defaults[key])
        return max(low, min(high, value))

    return {
        "mode": mode,
        "max_width": _int("max_width", MIN_MAX_WIDTH, MAX_MAX_WIDTH),
        "quality": _int("quality", MIN_QUALITY, MAX_QUALITY),
        "interval_ms": _int("interval_ms", MIN_INTERVAL_MS, MAX_INTERVAL_MS),
    }


# ----------------------------------------------------------------- networking
def local_ipv4() -> str:
    """Адрес этого компьютера в локальной сети (без отправки пакетов)."""
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("10.255.255.255", 1))
            address = probe.getsockname()[0]
        finally:
            probe.close()
        if address and not address.startswith("127."):
            return address
    except OSError:
        pass
    try:
        address = socket.gethostbyname(socket.gethostname())
        if address:
            return address
    except OSError:
        pass
    return "127.0.0.1"


__all__ = [
    "DEFAULT_PORT",
    "ENDPOINT_REFRESH_SECONDS",
    "ENDPOINT_STALE_SECONDS",
    "ENDPOINT_TTL_SECONDS",
    "FOCUS_INTERVAL_MS",
    "FOCUS_MAX_WIDTH",
    "FOCUS_QUALITY",
    "GRID_INTERVAL_MS",
    "GRID_MAX_WIDTH",
    "GRID_QUALITY",
    "LAN_MONITOR_MIN_VERSION",
    "MAX_INTERVAL_MS",
    "MAX_MAX_WIDTH",
    "MAX_QUALITY",
    "MIN_INTERVAL_MS",
    "MIN_MAX_WIDTH",
    "MIN_QUALITY",
    "MONITOR_FILENAME",
    "PORT_ATTEMPTS",
    "derive_keys",
    "focus_config",
    "grid_config",
    "local_ipv4",
    "monitor_path",
    "new_token",
    "normalize_config",
    "read_endpoint",
    "remove_endpoint",
    "safe_instance_id",
    "supports_lan_monitor",
    "version_tuple",
    "write_endpoint",
]
