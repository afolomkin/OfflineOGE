"""Локальный список недавних учеников на этом компьютере.

Хранится в профиле пользователя (``%LOCALAPPDATA%/OfflineOGE/recent_students.json``
или ``~/.local/share/OfflineOGE/recent_students.json``), чтобы не трогать общую
сетевую базу и показывать быстрые кнопки именно для этого рабочего места.
"""

from __future__ import annotations

import json
import os
import sys

from app.core.app_paths import atomic_write_text

LOCAL_FILENAME = "recent_students.json"
DEFAULT_LIMIT = 4


def _local_dir() -> str:
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or ""
        if root:
            return os.path.join(root, "OfflineOGE")
    xdg = os.environ.get("XDG_DATA_HOME") or ""
    if xdg:
        return os.path.join(xdg, "OfflineOGE")
    return os.path.join(os.path.expanduser("~"), ".local", "share", "OfflineOGE")


def _file_path() -> str:
    return os.path.join(_local_dir(), LOCAL_FILENAME)


def _normalize_entry(student: dict | None) -> dict | None:
    if not isinstance(student, dict):
        return None
    klass = str(student.get("klass") or "").strip()
    lname = str(student.get("lname") or "").strip()
    fname = str(student.get("fname") or "").strip()
    och = str(student.get("och") or "").strip()
    if not (klass and lname and fname):
        return None
    return {
        "klass": klass,
        "lname": lname,
        "fname": fname,
        "och": och,
    }


def _entry_key(entry: dict) -> tuple[str, str, str, str]:
    return (
        entry.get("klass", ""),
        entry.get("lname", ""),
        entry.get("fname", ""),
        entry.get("och", ""),
    )


def load_recent(limit: int = DEFAULT_LIMIT) -> list[dict]:
    """Читает список последних учеников на этом ПК (новые сначала)."""
    path = _file_path()
    try:
        with open(path, "r", encoding="utf-8") as stream:
            raw = json.load(stream)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(raw, list):
        return []
    result: list[dict] = []
    seen: set[tuple[str, str, str, str]] = set()
    for item in raw:
        entry = _normalize_entry(item)
        if entry is None:
            continue
        key = _entry_key(entry)
        if key in seen:
            continue
        seen.add(key)
        result.append(entry)
        if len(result) >= max(1, int(limit)):
            break
    return result


def remember_student(student: dict | None, limit: int = DEFAULT_LIMIT) -> None:
    """Поднимает ученика в начало списка недавних на этом ПК."""
    entry = _normalize_entry(student)
    if entry is None:
        return
    current = load_recent(limit=max(limit, 8))
    target_key = _entry_key(entry)
    updated = [entry] + [item for item in current if _entry_key(item) != target_key]
    updated = updated[: max(1, int(limit))]
    try:
        atomic_write_text(
            _file_path(),
            json.dumps(updated, ensure_ascii=False, indent=2),
        )
    except OSError:
        # Недавние — удобство, ошибка записи не должна мешать старту теста.
        pass


__all__ = ["load_recent", "remember_student"]
