"""Локальный снимок настроек на случай занятой базы.

Программа умеет открываться, когда общая база занята другой копией
(«безопасный режим»). Раньше в этом режиме учебный год оставался пустым,
и графики со списками показывали все годы сразу. Снимок решает проблему:
после каждого успешного чтения настроек год и период графиков сохраняются
в профиль Windows, а в безопасном режиме берутся оттуда.

Снимок привязан к папке данных (``data_path``): если школа или папка
сменились, данные не подставляются, и год вычисляется по календарю.
"""

from __future__ import annotations

import json
import os

from app.core.app_paths import atomic_write_text

#: Версия формата: старые снимки просто игнорируются.
SNAPSHOT_VERSION = 1
SNAPSHOT_FILENAME = "settings_snapshot.json"


def _cache_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or ""
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "OfflineOGE")


def snapshot_path() -> str:
    """Путь к локальному снимку настроек этого пользователя."""
    return os.path.join(_cache_dir(), SNAPSHOT_FILENAME)


def _normalize(path: str) -> str:
    return os.path.normcase(os.path.normpath(str(path or "")))


def load_for(filepath: str) -> dict:
    """Читает снимок для конкретной папки данных. Ошибки не бросает."""
    try:
        with open(snapshot_path(), "r", encoding="utf-8") as stream:
            payload = json.load(stream)
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("version") != SNAPSHOT_VERSION:
        return {}
    if _normalize(payload.get("data_path", "")) != _normalize(filepath):
        return {}
    values = payload.get("values")
    return dict(values) if isinstance(values, dict) else {}


def save_for(filepath: str, values: dict) -> None:
    """Сохраняет снимок настроек. Сбой записи не должен мешать работе."""
    if not filepath:
        return
    try:
        payload = {
            "version": SNAPSHOT_VERSION,
            "data_path": os.path.normpath(str(filepath)),
            "values": dict(values),
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        os.makedirs(_cache_dir(), exist_ok=True)
        atomic_write_text(snapshot_path(), text)
    except Exception:  # noqa: BLE001 — снимок не важнее запуска
        pass


__all__ = ["SNAPSHOT_VERSION", "load_for", "save_for", "snapshot_path"]
