"""Файловый протокол удалённого наблюдения за экраном.

Обмен идёт через общую папку данных, как и heartbeat-файлы присутствия:

``<данные>/remote/<instance_id>/``
    ``session.json`` — запрос администратора на просмотр;
    ``ack.json``    — отметка ученика «запрос получен» (с версией программы);
    ``frame.jpg``   — последний кадр экрана ученика;
    ``strokes.json``— рисунок администратора поверх кадра;
    ``command.json``— команда администратора (например, «закрыть программу»).

Файлы маленькие и обновляются не чаще одного раза в секунду, поэтому
сетевая папка не страдает. Запись выполняется атомарно (tmp + replace),
чтобы читатель никогда не увидел недописанный JSON или кадр.
"""

from __future__ import annotations

import json
import os
import time
import uuid

REMOTE_DIRNAME = "remote"
DEFAULT_INTERVAL_MS = 1000
DEFAULT_MAX_WIDTH = 1024
DEFAULT_QUALITY = 50
SESSION_TTL_SECONDS = 20

#: Команда администратора «закрыть программу ученика». Отправляется отдельным
#: файлом, чтобы её не затирало обновление ``session.json`` каждые 5 секунд.
COMMAND_FILENAME = "command.json"
COMMAND_QUIT = "quit"
#: Команда живёт недолго: если ученик не прочитал её (программа висела),
#: старый файл не должен закрыть программу при следующем запуске.
COMMAND_TTL_SECONDS = 120

#: Первая версия, которая умеет читать ``command.json`` и закрываться.
COMMAND_MIN_VERSION = "4.1.44"

#: Первая версия программы, которая умеет присылать кадры экрана.
#: Нужна, чтобы админка не предупреждала о «старой» сборке зря.
MIN_CLIENT_VERSION = "4.0.7"


def remote_dir(base_path: str) -> str:
    return os.path.join(base_path, REMOTE_DIRNAME)


def instance_dir(base_path: str, instance_id: str) -> str:
    safe = "".join(
        char if char.isalnum() or char in "-_." else "_" for char in str(instance_id)
    )[:120]
    return os.path.join(remote_dir(base_path), safe or "unknown")


def session_path(base_path: str, instance_id: str) -> str:
    return os.path.join(instance_dir(base_path, instance_id), "session.json")


def frame_path(base_path: str, instance_id: str) -> str:
    return os.path.join(instance_dir(base_path, instance_id), "frame.jpg")


def strokes_path(base_path: str, instance_id: str) -> str:
    return os.path.join(instance_dir(base_path, instance_id), "strokes.json")


def ack_path(base_path: str, instance_id: str) -> str:
    return os.path.join(instance_dir(base_path, instance_id), "ack.json")


def client_path(base_path: str, instance_id: str) -> str:
    """Состояние программы ученика: что она видит и какие кадры шлёт."""
    return os.path.join(instance_dir(base_path, instance_id), "client.json")


def command_path(base_path: str, instance_id: str) -> str:
    """Команда администратора программе ученика (например, «закрыть»)."""
    return os.path.join(instance_dir(base_path, instance_id), COMMAND_FILENAME)


def _atomic_write(path: str, data: bytes) -> bool:
    """Атомарная запись с повторами: на общей папке файл может быть занят."""
    temporary = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(temporary, "wb") as stream:
            stream.write(data)
        for attempt in range(3):
            try:
                os.replace(temporary, path)
                return True
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    except OSError as exc:
        print(f"[remote] не удалось записать {path}: {exc}")
        try:
            os.remove(temporary)
        except OSError:
            pass
        return False
    return False


def write_json(path: str, payload: dict) -> bool:
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError):
        return False
    return _atomic_write(path, data)


def read_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def write_session(
    base_path: str,
    instance_id: str,
    *,
    viewer: str = "",
    interval_ms: int = DEFAULT_INTERVAL_MS,
    max_width: int = DEFAULT_MAX_WIDTH,
    quality: int = DEFAULT_QUALITY,
) -> bool:
    now = time.time()
    return write_json(
        session_path(base_path, instance_id),
        {
            "active": True,
            "viewer": viewer,
            "started_at": now,
            "expires_at": now + SESSION_TTL_SECONDS,
            "interval_ms": max(500, int(interval_ms)),
            "max_width": max(320, int(max_width)),
            "quality": max(20, min(90, int(quality))),
        },
    )


def read_session(base_path: str, instance_id: str) -> dict | None:
    data = read_json(session_path(base_path, instance_id))
    if data is None:
        return None
    try:
        if float(data.get("expires_at") or 0) < time.time():
            return None
    except (TypeError, ValueError):
        return None
    return data if data.get("active", True) else None


def session_mtime(base_path: str, instance_id: str) -> float:
    """Время изменения файла запроса (0 — файла нет)."""
    try:
        return os.path.getmtime(session_path(base_path, instance_id))
    except OSError:
        return 0.0


def stop_session(base_path: str, instance_id: str, *, remove_files: bool = True) -> None:
    """Завершает просмотр и убирает кадры с общей папки."""
    directory = instance_dir(base_path, instance_id)
    names = ["session.json"]
    if remove_files:
        names += ["frame.jpg", "strokes.json", "ack.json", "client.json"]
    for name in names:
        try:
            os.remove(os.path.join(directory, name))
        except OSError:
            pass
    if not remove_files:
        return
    # Недописанные временные файлы могли остаться после сбоя сети.
    try:
        leftovers = os.listdir(directory)
    except OSError:
        return
    for name in leftovers:
        if not name.endswith(".tmp"):
            continue
        try:
            os.remove(os.path.join(directory, name))
        except OSError:
            pass


def write_frame(base_path: str, instance_id: str, data: bytes) -> bool:
    return _atomic_write(frame_path(base_path, instance_id), data)


def write_ack(base_path: str, instance_id: str, info: dict) -> bool:
    """Отметка «запрос получен» — чтобы админ видел, что программа ответила."""
    payload = dict(info or {})
    payload["updated_at"] = time.time()
    return write_json(ack_path(base_path, instance_id), payload)


def read_ack(base_path: str, instance_id: str) -> dict | None:
    return read_json(ack_path(base_path, instance_id))


def write_client(base_path: str, instance_id: str, info: dict) -> bool:
    """Отчёт программы ученика: видит ли она запрос и что мешает кадрам."""
    payload = dict(info or {})
    payload["updated_at"] = time.time()
    return write_json(client_path(base_path, instance_id), payload)


def read_client(base_path: str, instance_id: str) -> dict | None:
    return read_json(client_path(base_path, instance_id))


def write_strokes(base_path: str, instance_id: str, strokes: list[dict]) -> bool:
    return write_json(
        strokes_path(base_path, instance_id),
        {"updated_at": time.time(), "strokes": strokes},
    )


def read_strokes(base_path: str, instance_id: str) -> list[dict]:
    data = read_json(strokes_path(base_path, instance_id)) or {}
    strokes = data.get("strokes")
    return strokes if isinstance(strokes, list) else []


def write_command(
    base_path: str,
    instance_id: str,
    command: str,
    *,
    viewer: str = "",
    ttl_seconds: int = COMMAND_TTL_SECONDS,
) -> bool:
    """Кладёт команду программе ученика: ``quit`` — закрыть приложение.

    Пишется отдельным файлом: ``session.json`` администратор переписывает
    каждые несколько секунд, и общая команда в нём терялась бы.
    """
    name = str(command or "").strip().lower()
    if not base_path or not instance_id or not name:
        return False
    now = time.time()
    return write_json(
        command_path(base_path, instance_id),
        {
            "id": uuid.uuid4().hex,
            "command": name,
            "viewer": str(viewer or "").strip(),
            "created_at": now,
            "expires_at": now + max(30, int(ttl_seconds)),
        },
    )


def read_command(base_path: str, instance_id: str) -> dict | None:
    """Живая команда администратора; просроченная или битая — ``None``."""
    data = read_json(command_path(base_path, instance_id))
    if data is None:
        return None
    try:
        if float(data.get("expires_at") or 0) < time.time():
            return None
    except (TypeError, ValueError):
        return None
    command = str(data.get("command") or "").strip()
    return data if command else None


def clear_command(base_path: str, instance_id: str) -> None:
    """Убирает файл команды после выполнения, чтобы она не сработала снова."""
    try:
        os.remove(command_path(base_path, instance_id))
    except OSError:
        pass


__all__ = [
    "DEFAULT_INTERVAL_MS",
    "DEFAULT_MAX_WIDTH",
    "DEFAULT_QUALITY",
    "COMMAND_FILENAME",
    "COMMAND_MIN_VERSION",
    "COMMAND_QUIT",
    "COMMAND_TTL_SECONDS",
    "MIN_CLIENT_VERSION",
    "REMOTE_DIRNAME",
    "SESSION_TTL_SECONDS",
    "ack_path",
    "clear_command",
    "client_path",
    "command_path",
    "frame_path",
    "instance_dir",
    "read_ack",
    "read_client",
    "read_command",
    "read_session",
    "read_strokes",
    "remote_dir",
    "session_mtime",
    "session_path",
    "stop_session",
    "strokes_path",
    "write_ack",
    "write_client",
    "write_command",
    "write_frame",
    "write_json",
    "write_session",
    "write_strokes",
]
