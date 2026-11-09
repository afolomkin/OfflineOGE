"""Файловый протокол удалённого наблюдения за экраном.

Обмен идёт через общую папку данных, как и heartbeat-файлы присутствия:

``<данные>/remote/<instance_id>/``
    ``session.json`` — запрос администратора на просмотр;
    ``frame.jpg``   — последний кадр экрана ученика;
    ``strokes.json``— рисунок администратора поверх кадра.

Файлы маленькие и обновляются не чаще одного раза в секунду, поэтому
сетевая папка не страдает. Запись выполняется атомарно (tmp + replace),
чтобы читатель никогда не увидел недописанный JSON или кадр.
"""

from __future__ import annotations

import json
import os
import time

REMOTE_DIRNAME = "remote"
DEFAULT_INTERVAL_MS = 1000
DEFAULT_MAX_WIDTH = 1280
DEFAULT_QUALITY = 55
SESSION_TTL_SECONDS = 20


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


def _atomic_write(path: str, data: bytes) -> bool:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = path + ".tmp"
        with open(temporary, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
        return True
    except OSError as exc:
        print(f"[remote] не удалось записать {path}: {exc}")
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
    if not data:
        return None
    try:
        if float(data.get("expires_at") or 0) < time.time():
            return None
    except (TypeError, ValueError):
        return None
    return data if data.get("active", True) else None


def stop_session(base_path: str, instance_id: str, *, remove_files: bool = True) -> None:
    """Завершает просмотр и убирает кадры с общей папки."""
    directory = instance_dir(base_path, instance_id)
    names = ["session.json"]
    if remove_files:
        names += ["frame.jpg", "strokes.json", "frame.jpg.tmp", "strokes.json.tmp"]
    for name in names:
        try:
            os.remove(os.path.join(directory, name))
        except OSError:
            pass


def write_frame(base_path: str, instance_id: str, data: bytes) -> bool:
    return _atomic_write(frame_path(base_path, instance_id), data)


def write_strokes(base_path: str, instance_id: str, strokes: list[dict]) -> bool:
    return write_json(
        strokes_path(base_path, instance_id),
        {"updated_at": time.time(), "strokes": strokes},
    )


def read_strokes(base_path: str, instance_id: str) -> list[dict]:
    data = read_json(strokes_path(base_path, instance_id)) or {}
    strokes = data.get("strokes")
    return strokes if isinstance(strokes, list) else []


__all__ = [
    "DEFAULT_INTERVAL_MS",
    "DEFAULT_MAX_WIDTH",
    "DEFAULT_QUALITY",
    "REMOTE_DIRNAME",
    "SESSION_TTL_SECONDS",
    "frame_path",
    "instance_dir",
    "read_session",
    "read_strokes",
    "remote_dir",
    "session_path",
    "stop_session",
    "strokes_path",
    "write_frame",
    "write_json",
    "write_session",
    "write_strokes",
]
