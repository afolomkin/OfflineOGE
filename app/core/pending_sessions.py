"""Отложенные тесты: по отдельному файлу на ученика вместо общего JSON.

Раньше все отложенные сессии лежали в одном ``active_sessions.json``.
На школьной сетевой папке файл вырос до десятка мегабайт, и каждый старт
теста читал и разбирал его целиком — отсюда задержка в несколько секунд.

Теперь сессия ученика хранится в маленьком файле
``<данные>/pending_sessions/<hash>.json``. Общий файл не удаляется:
при первом обращении сессии из него один раз переносятся в новое
хранилище, а сам файл остаётся для совместимости со старыми версиями
программы (они продолжают им пользоваться).

Запись атомарная (временный файл + переименование с повторами), поэтому
читатель никогда не увидит недописанный JSON, а два компьютера не затирают
сессии друг друга, как это было с общим файлом.
"""

from __future__ import annotations

import hashlib
import json
import os
import time

DIRNAME = "pending_sessions"
LEGACY_FILENAME = "active_sessions.json"
MARKER_FILENAME = "_migrated.json"

#: Какие каталоги уже проверяли на миграцию в этом запуске программы.
_checked: set[str] = set()


def sessions_dir(base_path: str) -> str:
    return os.path.join(base_path, DIRNAME)


def _session_name(key: str) -> str:
    digest = hashlib.sha1(str(key).encode("utf-8")).hexdigest()
    return f"{digest}.json"


def session_path(base_path: str, key: str) -> str:
    return os.path.join(sessions_dir(base_path), _session_name(key))


def _read_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_json(path: str, payload: dict) -> bool:
    """Атомарно пишет JSON, повторяя переименование на медленной сети."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = f"{path}.{os.getpid()}.tmp"
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
        for attempt in range(3):
            try:
                os.replace(temporary, path)
                return True
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    except (OSError, ValueError) as exc:
        print(f"[sessions] не удалось записать {path}: {exc}")
        try:
            os.remove(f"{path}.{os.getpid()}.tmp")
        except OSError:
            pass
        return False
    return False


def _legacy_path(base_path: str) -> str:
    return os.path.join(base_path, LEGACY_FILENAME)


def _ensure_migrated(base_path: str) -> None:
    """Переносит сессии из общего JSON, если он изменился.

    Проверка дешёвая (одна запись метаданных файла), поэтому её можно
    делать при каждом запуске программы: если общий файл не менялся,
    чтения десятков мегабайт не будет.
    """
    if not base_path or base_path in _checked:
        return
    _checked.add(base_path)

    legacy = _legacy_path(base_path)
    try:
        stat = os.stat(legacy)
    except OSError:
        return

    marker = _read_json(os.path.join(sessions_dir(base_path), MARKER_FILENAME)) or {}
    if (
        marker.get("legacy_mtime_ns") == stat.st_mtime_ns
        and marker.get("legacy_size") == stat.st_size
    ):
        return

    data = _read_json(legacy) or {}
    migrated = 0
    for key, session in data.items():
        if not isinstance(session, dict):
            continue
        path = session_path(base_path, key)
        if os.path.exists(path):
            continue
        if _write_json(path, {"key": key, "session": session}):
            migrated += 1

    _write_json(
        os.path.join(sessions_dir(base_path), MARKER_FILENAME),
        {
            "legacy_mtime_ns": stat.st_mtime_ns,
            "legacy_size": stat.st_size,
            "migrated_at": time.time(),
            "migrated": migrated,
        },
    )
    if migrated:
        print(f"[sessions] перенесено отложенных тестов: {migrated}")


def load_session(base_path: str, key: str) -> dict | None:
    """Отложенная сессия ученика или ``None``."""
    if not base_path or not key:
        return None
    _ensure_migrated(base_path)
    data = _read_json(session_path(base_path, key))
    if not data:
        return None
    session = data.get("session")
    return session if isinstance(session, dict) else None


def save_session(base_path: str, key: str, session: dict) -> bool:
    if not base_path or not key:
        return False
    _ensure_migrated(base_path)
    return _write_json(
        session_path(base_path, key),
        {"key": key, "saved_at": time.time(), "session": session},
    )


def delete_session(base_path: str, key: str) -> None:
    if not base_path or not key:
        return
    try:
        os.remove(session_path(base_path, key))
    except OSError:
        pass


def load_all(base_path: str) -> dict[str, dict]:
    """Все отложенные сессии: ``{ключ ученика: данные}``."""
    if not base_path:
        return {}
    _ensure_migrated(base_path)
    directory = sessions_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return {}

    sessions: dict[str, dict] = {}
    for name in names:
        if not name.endswith(".json") or name == MARKER_FILENAME:
            continue
        data = _read_json(os.path.join(directory, name))
        if not data:
            continue
        session = data.get("session")
        key = str(data.get("key") or "")
        if key and isinstance(session, dict):
            sessions[key] = session
    return sessions


def save_all(base_path: str, sessions: dict[str, dict]) -> None:
    """Полная замена набора сессий (совместимость со старым API)."""
    if not base_path:
        return
    _ensure_migrated(base_path)
    wanted = {
        str(key): session
        for key, session in (sessions or {}).items()
        if isinstance(session, dict)
    }
    for key, session in wanted.items():
        save_session(base_path, key, session)

    directory = sessions_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return
    keep = {_session_name(key) for key in wanted}
    for name in names:
        if not name.endswith(".json") or name == MARKER_FILENAME:
            continue
        if name in keep:
            continue
        data = _read_json(os.path.join(directory, name))
        if data and str(data.get("key") or ""):
            # Удаляем только сессии, которых нет в новом наборе.
            try:
                os.remove(os.path.join(directory, name))
            except OSError:
                pass


__all__ = [
    "DIRNAME",
    "LEGACY_FILENAME",
    "delete_session",
    "load_all",
    "load_session",
    "save_all",
    "save_session",
    "session_path",
    "sessions_dir",
]
