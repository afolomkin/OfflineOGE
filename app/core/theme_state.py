"""Тема оформления: локальный выбор и назначения администратора.

Раньше тема хранилась в общей ``database.db`` под ключом ``ui_theme``. Из-за
этого смена темы на одном компьютере перекрашивала все копии программы в
сети. Теперь выбор пользователя живёт в его профиле Windows
(``%LOCALAPPDATA%/OfflineOGE/ui_theme.json``), а администратор может
назначить тему конкретному компьютеру или сразу всем.

Назначения администратора лежат в общей базе в таблице
``theme_overrides``::

    theme_overrides (
        target     TEXT PRIMARY KEY,  -- имя компьютера или "*" (все)
        mode       TEXT NOT NULL,     -- light / dark / pink / winter
        locked     INTEGER NOT NULL,  -- 1 — пользователь не может менять
        updated_at TEXT NOT NULL
    )

При старте программа берёт сначала точное назначение для своего имени,
затем общее (``"*"``), и только потом локальный файл. Если администратор
не запретил изменение, пользователь может выбрать свою тему: она сохранится
локально и будет учитываться до следующего назначения администратора.

Таблица создаётся при первом назначении. Чтение никогда не создаёт её и не
мешает работе, если она ещё не появилась.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from app.core import db_pool
from app.core.app_paths import atomic_write_text

LOCAL_VERSION = 1
LOCAL_FILENAME = "ui_theme.json"

ALL_TARGET = "*"
DEFAULT_MODE = "light"
VALID_MODES = {"light", "dark", "pink", "winter"}

MODE_LABELS = {
    "light": "Светлая",
    "dark": "Тёмная",
    "pink": "Розовая",
    "winter": "Зимняя",
}

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS theme_overrides (
    target     TEXT PRIMARY KEY,
    mode       TEXT NOT NULL,
    locked     INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class EffectiveTheme:
    """Что должна показывать эта копия программы."""

    mode: str = DEFAULT_MODE
    locked: bool = False
    #: ``"local"`` — выбор пользователя, ``"admin"`` — назначение администратора.
    source: str = "local"
    #: К какому назначению относится тема (имя компьютера или ``"*"``).
    target: str = ""
    #: Метка назначения: нужна, чтобы отличить новое назначение от старого.
    updated_at: str = ""


def normalize_mode(mode: str | None) -> str:
    """Приводит значение к ``light``/``dark``/``pink``/``winter``."""
    value = str(mode or "").strip().lower()
    if value in {"dark", "тёмная", "темная", "night"}:
        return "dark"
    if value in {"pink", "розовая", "розовый", "rose"}:
        return "pink"
    if value in {"winter", "зимняя", "зимняя тема", "frozen", "frost"}:
        return "winter"
    return "light"


def mode_label(mode: str | None) -> str:
    return MODE_LABELS.get(normalize_mode(mode), MODE_LABELS[DEFAULT_MODE])


def _cache_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or ""
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "OfflineOGE")


def local_path() -> str:
    """Путь к локальному файлу темы этого пользователя Windows."""
    return os.path.join(_cache_dir(), LOCAL_FILENAME)


def _read_local_payload() -> dict:
    try:
        with open(local_path(), "r", encoding="utf-8") as stream:
            payload = json.load(stream)
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("version") != LOCAL_VERSION:
        return {}
    return payload


def local_mode(default: str = DEFAULT_MODE) -> str:
    """Тема, сохранённая локально (без учёта назначений администратора)."""
    return normalize_mode(_read_local_payload().get("mode") or default)


def set_local_mode(mode: str, *, ack: str | None = None) -> bool:
    """Сохраняет локальный выбор темы.

    ``ack`` — метка назначения администратора, которое пользователь уже
    видел и consciously меняет. Если метка совпадает, при следующем старте
    локальный выбор остаётся в силе; новое назначение администратора снова
    перекроет его.
    """
    payload = _read_local_payload()
    payload["version"] = LOCAL_VERSION
    payload["mode"] = normalize_mode(mode)
    if ack is not None:
        payload["ack"] = str(ack)
    else:
        payload.setdefault("ack", "")
    try:
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        atomic_write_text(local_path(), text)
    except Exception:  # noqa: BLE001 — тема не важнее запуска
        return False
    return True


def current_computer() -> str:
    """Настоящее имя этого компьютера (как в heartbeat)."""
    try:
        from app.core import presence

        return presence.computer_name()
    except Exception:  # noqa: BLE001
        return ""


def _database_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db") if base_path else ""


def _override_from_row(row) -> dict:
    return {
        "target": str(row[0] or "").strip(),
        "mode": normalize_mode(row[1]),
        "locked": bool(row[2]),
        "updated_at": str(row[3] or ""),
    }


def load_override(base_path: str, target: str) -> dict | None:
    """Точное назначение для ``target``; ``None`` — назначения нет."""
    target = str(target or "").strip()
    db_path = _database_path(base_path)
    if not target or not db_path or not os.path.isfile(db_path):
        return None
    connection = None
    try:
        connection = db_pool.open_read_connection(db_path, timeout=1.0)
        row = connection.execute(
            "SELECT target, mode, locked, updated_at "
            "FROM theme_overrides WHERE target = ?",
            (target,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass
    return None if row is None else _override_from_row(row)


def load_effective_override(
    base_path: str, computer: str | None = None
) -> dict | None:
    """Назначение для компьютера: сначала точное, затем общее ``"*"``."""
    name = str(computer or "").strip() or current_computer()
    if not name or name == ALL_TARGET:
        return load_override(base_path, ALL_TARGET)
    db_path = _database_path(base_path)
    if not db_path or not os.path.isfile(db_path):
        return None
    connection = None
    try:
        connection = db_pool.open_read_connection(db_path, timeout=1.0)
        rows = connection.execute(
            "SELECT target, mode, locked, updated_at "
            "FROM theme_overrides WHERE target IN (?, ?)",
            (name, ALL_TARGET),
        ).fetchall()
    except sqlite3.Error:
        return None
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass
    by_target = {
        str(row[0] or "").strip(): _override_from_row(row)
        for row in rows
        if str(row[0] or "").strip()
    }
    return by_target.get(name) or by_target.get(ALL_TARGET)


def list_overrides(base_path: str) -> dict[str, dict]:
    """Все назначения администратора: ``{target: {...}}``."""
    db_path = _database_path(base_path)
    if not db_path or not os.path.isfile(db_path):
        return {}
    connection = None
    try:
        connection = db_pool.open_read_connection(db_path, timeout=1.0)
        rows = connection.execute(
            "SELECT target, mode, locked, updated_at FROM theme_overrides"
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass
    return {
        str(row[0] or "").strip(): _override_from_row(row)
        for row in rows
        if str(row[0] or "").strip()
    }


def set_override(
    base_path: str, target: str, mode: str, locked: bool
) -> str:
    """Создаёт или обновляет назначение. Возвращает метку времени."""
    target = str(target or "").strip()
    if not target:
        raise ValueError("Не указан компьютер для назначения темы.")
    db_path = _database_path(base_path)
    if not db_path or not os.path.isfile(db_path):
        raise sqlite3.OperationalError("нет файла базы данных")
    mode = normalize_mode(mode)
    updated_at = datetime.now().isoformat(timespec="microseconds")
    connection = sqlite3.connect(db_path, timeout=15)
    try:
        connection.execute(TABLE_SQL)
        connection.execute(
            "INSERT INTO theme_overrides (target, mode, locked, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(target) DO UPDATE SET "
            "mode = excluded.mode, locked = excluded.locked, "
            "updated_at = excluded.updated_at",
            (target, mode, 1 if locked else 0, updated_at),
        )
        connection.commit()
    finally:
        connection.close()
    return updated_at


def clear_override(base_path: str, target: str) -> bool:
    """Удаляет назначение. ``False`` — база недоступна или записи не было."""
    target = str(target or "").strip()
    db_path = _database_path(base_path)
    if not target or not db_path or not os.path.isfile(db_path):
        return False
    connection = sqlite3.connect(db_path, timeout=15)
    try:
        connection.execute(TABLE_SQL)
        cursor = connection.execute(
            "DELETE FROM theme_overrides WHERE target = ?", (target,)
        )
        connection.commit()
        return bool(cursor.rowcount)
    finally:
        connection.close()


def known_computers(base_path: str) -> list[str]:
    """Компьютеры, которым можно назначить тему.

    Берём текущий компьютер, отметки «кто онлайн», сохранённые имена и уже
    существующие назначения. База имён читается из локальной копии, чтобы
    экран админки не ждал сетевую папку лишний раз.
    """
    current = current_computer()
    if not base_path:
        return [current] if current else []
    names: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        text = str(value or "").strip()
        if not text:
            return
        key = text.casefold()
        if key in seen:
            return
        seen.add(key)
        names.append(text)

    add(current)
    try:
        from app.core import presence

        for entry in presence.read_entries(base_path, include_stale=True):
            add(entry.computer_name)
    except Exception:  # noqa: BLE001 — список не важнее открытия экрана
        pass
    try:
        from app.core import computer_names

        for raw in computer_names.cached_names(base_path):
            add(raw)
    except Exception:  # noqa: BLE001
        pass
    for target in list_overrides(base_path):
        if target != ALL_TARGET:
            add(target)
    return sorted(names, key=str.casefold)


def effective(
    base_path: str, computer: str | None = None
) -> EffectiveTheme:
    """Какая тема должна быть активна на этом компьютере."""
    if base_path and not os.path.exists(local_path()):
        # Первый запуск обновлённой программы: переносим старую общую
        # настройку в локальный файл, чтобы тема не «прыгнула».
        mode = DEFAULT_MODE
        try:
            from app.core import settings_repo

            mode = settings_repo.get_setting(base_path, "ui_theme", DEFAULT_MODE)
        except Exception:  # noqa: BLE001
            pass
        set_local_mode(mode)

    payload = _read_local_payload()
    mode = normalize_mode(payload.get("mode") or DEFAULT_MODE)
    ack = str(payload.get("ack") or "")

    override = load_effective_override(base_path, computer)
    if override is None:
        return EffectiveTheme(mode=mode)

    if override["locked"]:
        return EffectiveTheme(
            mode=override["mode"],
            locked=True,
            source="admin",
            target=override["target"],
            updated_at=override["updated_at"],
        )
    if ack and ack == override["updated_at"]:
        # Пользователь уже видел это назначение и выбрал свою тему.
        return EffectiveTheme(
            mode=mode,
            target=override["target"],
            updated_at=override["updated_at"],
        )

    return EffectiveTheme(
        mode=override["mode"],
        locked=False,
        source="admin",
        target=override["target"],
        updated_at=override["updated_at"],
    )


__all__ = [
    "ALL_TARGET",
    "DEFAULT_MODE",
    "EffectiveTheme",
    "LOCAL_FILENAME",
    "LOCAL_VERSION",
    "MODE_LABELS",
    "TABLE_SQL",
    "VALID_MODES",
    "clear_override",
    "current_computer",
    "effective",
    "known_computers",
    "list_overrides",
    "load_effective_override",
    "load_override",
    "local_mode",
    "local_path",
    "mode_label",
    "normalize_mode",
    "set_local_mode",
    "set_override",
]
