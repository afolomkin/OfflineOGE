"""Кто сейчас работает с программой.

Каждый запущенный экземпляр раз в полминуты обновляет маленький JSON-файл
в папке данных (``<данные>/presence``). Админ-панель читает эти файлы и
показывает компьютеры, которые работают прямо сейчас.

Файлы общие для всех компьютеров, поэтому папка данных должна лежать на
сетевом диске. Записи, которые не обновлялись дольше ``STALE_AFTER_SECONDS``,
считаются завершёнными и не показываются.
"""

from __future__ import annotations

import getpass
import json
import os
import socket
import time
import uuid
from dataclasses import asdict, dataclass

PRESENCE_DIRNAME = "presence"
HEARTBEAT_INTERVAL_MS = 30_000
STALE_AFTER_SECONDS = 90
CLEANUP_AFTER_SECONDS = 24 * 60 * 60

#: Полузаписанные файлы heartbeat: ``write_entry`` пишет ``<id>.json.tmp`` и
#: переименовывает его в ``<id>.json``. Если программу выключили в этот
#: момент, временный файл остаётся навсегда, поэтому чистим его раньше
#: обычных записей и показываем в подсчёте «призраков».
TEMP_SUFFIX = ".json.tmp"
TEMP_CLEANUP_AFTER_SECONDS = 6 * 60 * 60


@dataclass
class PresenceEntry:
    """Одна работающая копия программы."""

    instance_id: str
    computer_name: str
    username: str
    started_at: float
    updated_at: float
    student: str = ""
    section: str = ""
    #: Версия программы на этом компьютере (пусто у старых сборок).
    version: str = ""
    #: Состояние удалённого просмотра: папка данных, видит ли запрос, ошибки.
    remote_state: str = ""
    #: Время последнего heartbeat по часам файлового сервера. Заполняется
    #: при чтении; в JSON не пишется и нужно для колонки «Активность».
    heartbeat_at: float = 0.0


def presence_dir(base_path: str) -> str:
    return os.path.join(base_path, PRESENCE_DIRNAME)


def new_instance_id() -> str:
    """Уникальный идентификатор запуска, пригодный для имени файла."""
    host = socket.gethostname() or "pc"
    safe_host = "".join(
        char if char.isalnum() or char in "-_" else "_" for char in host
    )[:40]
    return f"{safe_host}_{os.getpid()}_{uuid.uuid4().hex[:8]}"


def current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return ""


def computer_name() -> str:
    try:
        return socket.gethostname() or ""
    except Exception:
        return ""


def write_entry(base_path: str, entry: PresenceEntry) -> bool:
    """Атомарно записывает heartbeat. ``False`` — нет доступа к папке."""
    directory = presence_dir(base_path)
    try:
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, f"{entry.instance_id}.json")
        temporary = path + ".tmp"
        payload = asdict(entry)
        # Служебное поле чтения не должно попадать в общий JSON.
        payload.pop("heartbeat_at", None)
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
        os.replace(temporary, path)
        return True
    except OSError as exc:
        print(f"[presence] не удалось записать отметку активности: {exc}")
        return False


def remove_entry(base_path: str, instance_id: str) -> None:
    try:
        os.remove(os.path.join(presence_dir(base_path), f"{instance_id}.json"))
    except OSError:
        pass


def _entry_from_data(data: dict) -> PresenceEntry | None:
    try:
        return PresenceEntry(
            instance_id=str(data["instance_id"]),
            computer_name=str(data.get("computer_name") or ""),
            username=str(data.get("username") or ""),
            started_at=float(data.get("started_at") or 0),
            updated_at=float(data.get("updated_at") or 0),
            student=str(data.get("student") or ""),
            section=str(data.get("section") or ""),
            version=str(data.get("version") or ""),
            remote_state=str(data.get("remote_state") or ""),
        )
    except (KeyError, TypeError, ValueError):
        return None


def read_entries(
    base_path: str,
    *,
    now: float | None = None,
    include_stale: bool = False,
) -> list[PresenceEntry]:
    """Активные записи, отсортированные по имени компьютера."""
    directory = presence_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return []

    moment = time.time() if now is None else now
    entries: list[PresenceEntry] = []
    for name in names:
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        try:
            with open(path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
        except (OSError, ValueError):
            continue
        entry = _entry_from_data(data)
        if entry is None:
            continue
        try:
            heartbeat_at = os.path.getmtime(path)
        except OSError:
            heartbeat_at = 0.0
        if heartbeat_at:
            entry.heartbeat_at = heartbeat_at
        if not include_stale:
            # Время изменения файла ставит сервер/сетевая папка, поэтому оно
            # не зависит от часов клиента. По нему и проверяем свежесть:
            # ``min(updated_at, mtime)`` оставлял «призраков» навсегда, если
            # часы компьютера уходили вперёд.
            age = moment - (heartbeat_at or entry.updated_at)
            if age > STALE_AFTER_SECONDS:
                continue
        entries.append(entry)

    entries.sort(key=lambda item: (item.computer_name.lower(), item.username.lower()))
    return entries


def _entry_score(entry: PresenceEntry) -> tuple[int, int, float]:
    """Насколько запись важна для одной и той же копии на компьютере.

    Если на ПК запущено несколько экземпляров, в списке нужен один —
    с активным тестом или, если теста нет, с последней активностью.
    """
    section = (entry.section or "").strip().lower()
    if section == "testing":
        rank = 4
    elif section == "profile":
        rank = 3
    elif section in ("admin", "stats"):
        rank = 2
    elif section == "home":
        rank = 1
    else:
        rank = 0
    return (
        rank,
        1 if entry.student else 0,
        entry.heartbeat_at or entry.updated_at,
    )


def collapse_by_computer(entries: list[PresenceEntry]) -> list[PresenceEntry]:
    """Оставляет одну запись на компьютер и пользователя Windows.

    Разные ученики за одним компьютером под разными учётными записями
    остаются отдельными строками. Дубли одного пользователя (несколько
    запущенных копий программы) схлопываются в самую содержательную:
    тест > кабинет > админка/статистика > главная.
    """
    best: dict[tuple[str, str], PresenceEntry] = {}
    for entry in entries:
        key = (
            (entry.computer_name or "").strip().lower(),
            (entry.username or "").strip().lower(),
        )
        current = best.get(key)
        if current is None or _entry_score(entry) > _entry_score(current):
            best[key] = entry
    result = list(best.values())
    result.sort(key=lambda item: (item.computer_name.lower(), item.username.lower()))
    return result


def cleanup_old(base_path: str, *, now: float | None = None) -> int:
    """Удаляет отметки, которые не обновлялись больше суток.

    Заодно убирает полузаписанные ``*.json.tmp`` старше
    :data:`TEMP_CLEANUP_AFTER_SECONDS`. Число удалённых файлов пишется в
    журнал действий: уборка общая для всех компьютеров, и её причину потом
    видно в «Журнале действий».
    """
    directory = presence_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return 0

    moment = time.time() if now is None else now
    removed = 0
    removed_temp = 0
    for name in names:
        # Порядок важен: ``.json.tmp`` оканчивается и на ``.json``.
        if name.endswith(TEMP_SUFFIX):
            limit = TEMP_CLEANUP_AFTER_SECONDS
        elif name.endswith(".json"):
            limit = CLEANUP_AFTER_SECONDS
        else:
            continue
        path = os.path.join(directory, name)
        try:
            if moment - os.path.getmtime(path) <= limit:
                continue
            os.remove(path)
            removed += 1
            if name.endswith(TEMP_SUFFIX):
                removed_temp += 1
        except OSError:
            continue
    if removed:
        _log_cleanup(base_path, removed, removed_temp)
    return removed


def _log_cleanup(base_path: str, removed: int, removed_temp: int) -> None:
    """Пишет в журнал действий, сколько отметок убрано и сколько из них — мусор."""
    try:
        from app.core.log_repo import append_log

        detail = f"Уборка «presence»: удалено {removed} отметок"
        if removed_temp:
            detail += f", из них полузаписанных {removed_temp}"
        append_log(base_path, detail)
    except Exception:  # noqa: BLE001 — журнал не должен мешать уборке
        pass


def count_ghosts(base_path: str, *, now: float | None = None) -> int:
    """Сколько в папке присутствия «призраков».

    Призраками считаем всё, что не является живой отметкой:

    * полузаписанные ``*.json.tmp`` (любого возраста — это мусор);
    * ``*.json`` старше :data:`CLEANUP_AFTER_SECONDS` (просроченные);
    * ``*.json``, которые не читаются как запись отметки.

    Нужно странице админки: молча удалять чужой файл нельзя, а показать
    «здесь мусор» — можно.
    """
    directory = presence_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return 0

    moment = time.time() if now is None else now
    ghosts = 0
    for name in names:
        path = os.path.join(directory, name)
        if name.endswith(TEMP_SUFFIX):
            ghosts += 1
            continue
        if not name.endswith(".json"):
            continue
        try:
            age = moment - os.path.getmtime(path)
        except OSError:
            continue
        if age > CLEANUP_AFTER_SECONDS:
            ghosts += 1
            continue
        data = _read_json(path)
        if data is None or _entry_from_data(data) is None:
            ghosts += 1
    return ghosts


def _read_json(path: str) -> dict | None:
    """Читает JSON-файл отметки; ``None`` — файл битый или не объект."""
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


__all__ = [
    "CLEANUP_AFTER_SECONDS",
    "HEARTBEAT_INTERVAL_MS",
    "PRESENCE_DIRNAME",
    "STALE_AFTER_SECONDS",
    "TEMP_CLEANUP_AFTER_SECONDS",
    "TEMP_SUFFIX",
    "PresenceEntry",
    "cleanup_old",
    "collapse_by_computer",
    "computer_name",
    "count_ghosts",
    "current_user",
    "new_instance_id",
    "presence_dir",
    "read_entries",
    "remove_entry",
    "write_entry",
]
