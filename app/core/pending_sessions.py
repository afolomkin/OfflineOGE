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
import tempfile
import time
from dataclasses import dataclass

DIRNAME = "pending_sessions"
LEGACY_FILENAME = "active_sessions.json"
MARKER_FILENAME = "_migrated.json"

#: Какие каталоги уже проверяли на миграцию в этом запуске программы.
_checked: set[str] = set()


@dataclass(frozen=True)
class DeferredSession:
    """Отложенный тест, разобранный из JSON для списка админки.

    Это незавершённая сессия: результат ещё не попал в ``test_history``,
    поэтому в «Записях» её нет. Поля нужны только для отображения — сессия
    сама по себе остаётся на диске и никак не меняется.
    """

    key: str
    path: str
    klass: str
    student: str
    variant: str
    date: str
    saved_at: float
    answered: int
    total: int
    #: Исходная сессия из JSON: картинки, ответы, рисунки, время заданий.
    #: Используется только для чтения в разделе «Отложенные».
    session: dict

    @property
    def label(self) -> str:
        """Короткое описание: ученик, класс, вариант, дата."""
        tail = ", ".join(part for part in (self.klass, self.date) if part)
        variant = self.variant.lstrip("#")
        return (
            f"{self.student} ({tail}), вариант №{variant}"
            if tail
            else f"{self.student}, вариант №{variant}"
        )


@dataclass(frozen=True)
class LegacyStatus:
    """Судьба старого общего файла ``active_sessions.json``.

    Нужна странице админки: файл не удаляем автоматически, но должны
    показать, перенесён ли он уже и можно ли его убрать.
    """

    exists: bool
    size: int
    mtime: float
    migrated: bool
    migrated_at: float
    migrated_count: int
    sessions: int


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


def marker_path(base_path: str) -> str:
    """Путь к маркеру переноса в новом хранилище сессий."""
    return os.path.join(sessions_dir(base_path), MARKER_FILENAME)


def _session_files(base_path: str) -> int:
    """Сколько сессий уже лежит в новом хранилище (без маркера)."""
    try:
        names = os.listdir(sessions_dir(base_path))
    except OSError:
        return 0
    return sum(
        1
        for name in names
        if name.endswith(".json") and name != MARKER_FILENAME
    )


def _migrate(base_path: str, *, force: bool = False) -> int:
    """Переносит сессии из общего JSON в отдельные файлы.

    Возвращает число перенесённых. При ``force=False`` файл не читается,
    если он не менялся с прошлого переноса (сверяются размер и mtime) —
    именно поэтому десятки мегабайт не читаются на каждом запуске.
    """
    legacy = _legacy_path(base_path)
    try:
        stat = os.stat(legacy)
    except OSError:
        return 0

    marker = _read_json(marker_path(base_path)) or {}
    if (
        not force
        and marker.get("legacy_mtime_ns") == stat.st_mtime_ns
        and marker.get("legacy_size") == stat.st_size
    ):
        return 0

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
        marker_path(base_path),
        {
            "legacy_mtime_ns": stat.st_mtime_ns,
            "legacy_size": stat.st_size,
            "migrated_at": time.time(),
            "migrated": migrated,
        },
    )
    if migrated:
        print(f"[sessions] перенесено отложенных тестов: {migrated}")
    return migrated


def _ensure_migrated(base_path: str) -> None:
    """Переносит сессии из общего JSON, если он изменился.

    Проверка дешёвая (одна запись метаданных файла), поэтому её можно
    делать при каждом запуске программы: если общий файл не менялся,
    чтения десятков мегабайт не будет.
    """
    if not base_path or base_path in _checked:
        return
    _checked.add(base_path)
    _migrate(base_path)


def migrate_now(base_path: str) -> int:
    """Принудительный перенос (мимо кэша «уже проверяли»).

    Нужен перед тем, как предложить учителю убрать ``active_sessions.json``:
    убеждаемся, что все сессии действительно перенесены. Возвращает число
    перенесённых записей.
    """
    if not base_path:
        return 0
    _checked.add(base_path)
    return _migrate(base_path, force=True)


def migration_status(base_path: str) -> LegacyStatus:
    """Состояние старого файла: перенесён ли он уже и сколько там сессий."""
    legacy = _legacy_path(base_path)
    try:
        stat = os.stat(legacy)
        exists, size, mtime, mtime_ns = True, stat.st_size, stat.st_mtime, stat.st_mtime_ns
    except OSError:
        exists, size, mtime, mtime_ns = False, 0, 0.0, None

    marker = _read_json(marker_path(base_path)) or {}
    migrated = bool(
        exists
        and marker.get("legacy_size") == size
        and marker.get("legacy_mtime_ns") == mtime_ns
    )
    try:
        migrated_at = float(marker.get("migrated_at") or 0.0)
    except (TypeError, ValueError):
        migrated_at = 0.0
    try:
        migrated_count = int(marker.get("migrated") or 0)
    except (TypeError, ValueError):
        migrated_count = 0
    return LegacyStatus(
        exists=exists,
        size=size,
        mtime=mtime,
        migrated=migrated,
        migrated_at=migrated_at,
        migrated_count=migrated_count,
        sessions=_session_files(base_path),
    )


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


def session_saved_at(base_path: str, key: str) -> float:
    """``saved_at`` отложенной сессии в общей папке или 0.0, если её нет."""
    if not base_path or not key:
        return 0.0
    data = _read_json(session_path(base_path, key))
    if not data:
        return 0.0
    try:
        return float(data.get("saved_at") or 0.0)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------- local autosave
#: Автосохранение идёт на диск этого компьютера, а не в общую папку данных:
#: на SMB-шаре запись файла с рисунками каждые несколько секунд — это лишний
#: трафик и нагрузка на каталог. Отложенная сессия (``save_session``) остаётся
#: сетевой: она нужна, чтобы ученик продолжил тест на другом компьютере.
_APP_STATE_DIR = "OfflineOGE"


def _local_state_root() -> str:
    """Каталог состояния пользователя на этом компьютере."""
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return os.path.join(local, _APP_STATE_DIR, "autosave")
    else:
        home = os.path.expanduser("~")
        if home and home != "~":
            return os.path.join(home, ".local", "state", _APP_STATE_DIR, "autosave")
    return os.path.join(tempfile.gettempdir(), _APP_STATE_DIR, "autosave")


def autosave_dir() -> str:
    """Папка локальных автосохранений. Создаётся при записи, не здесь."""
    try:
        return _local_state_root()
    except (OSError, ValueError):
        return os.path.join(tempfile.gettempdir(), _APP_STATE_DIR, "autosave")


def autosave_path(key: str) -> str:
    return os.path.join(autosave_dir(), _session_name(key))


def save_autosave(key: str, payload: dict) -> bool:
    """Пишет локальную копию хода теста. Ошибка записи — это ``False``."""
    if not key or not isinstance(payload, dict):
        return False
    path = autosave_path(key)
    try:
        return _write_json(
            path, {"key": key, "saved_at": time.time(), "session": payload}
        )
    except (OSError, ValueError, TypeError) as exc:
        print(f"[sessions] автосохранение не удалось: {exc}")
        return False


def load_autosave(key: str) -> dict | None:
    """Данные локальной копии без обёртки или ``None``."""
    if not key:
        return None
    data = _read_json(autosave_path(key))
    if not data:
        return None
    session = data.get("session")
    return session if isinstance(session, dict) else None


def delete_autosave(key: str) -> None:
    if not key:
        return
    try:
        os.remove(autosave_path(key))
    except OSError:
        pass


def autosave_saved_at(key: str) -> float:
    """``saved_at`` локальной копии или 0.0, если её нет."""
    if not key:
        return 0.0
    data = _read_json(autosave_path(key))
    if not data:
        return 0.0
    try:
        return float(data.get("saved_at") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def delete_session_anywhere(base_path: str, key: str) -> None:
    """Убирает и сетевую, и локальную копию сессии ученика."""
    delete_session(base_path, key)
    delete_autosave(key)


def _split_deferred_key(key: str) -> tuple[str, str]:
    """Класс и ФИО из ключа ученика вида ``9а_Фамилия_Имя_Отчество``.

    Старые ключи бывают короче — тогда весь ключ показываем как имя, а класс
    оставляем пустым.
    """
    parts = [part.strip() for part in str(key or "").split("_") if part.strip()]
    if len(parts) >= 4:
        return parts[0], " ".join(parts[1:4])
    if len(parts) == 3:
        return "", " ".join(parts[1:3])
    return "", " ".join(parts) or "Без имени"


def list_deferred(base_path: str) -> list[DeferredSession]:
    """Отложенные тесты из JSON — только чтение, без миграции и записи.

    Админка показывает их в отдельном разделе «Отложенные» вместе с картинками
    заданий и ответами. Каждая сессия лежит в файле ``pending_sessions/*.json``;
    общий ``active_sessions.json`` намеренно не читается: он нужен только
    старым копиям программы и есть не у всех наборов данных.
    """
    if not base_path:
        return []
    directory = sessions_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return []

    result: list[DeferredSession] = []
    for name in names:
        if not name.endswith(".json") or name == MARKER_FILENAME:
            continue
        path = os.path.join(directory, name)
        data = _read_json(path)
        if not data:
            continue
        session = data.get("session")
        if not isinstance(session, dict):
            continue

        try:
            saved_at = float(data.get("saved_at") or 0.0)
        except (TypeError, ValueError):
            saved_at = 0.0
        if not saved_at:
            try:
                saved_at = os.path.getmtime(path)
            except OSError:
                saved_at = 0.0

        images = session.get("images")
        answers = session.get("answers")
        total = len(images) if isinstance(images, (list, tuple)) else 0
        answered = (
            sum(1 for answer in answers if str(answer).strip())
            if isinstance(answers, (list, tuple))
            else 0
        )

        key = str(data.get("key") or "")
        klass, student = _split_deferred_key(key)
        result.append(
            DeferredSession(
                key=key,
                path=path,
                klass=klass,
                student=student,
                variant=str(session.get("variant") or "").strip(),
                date=str(session.get("date") or "").strip(),
                saved_at=saved_at,
                answered=answered,
                total=total,
                session=session,
            )
        )

    result.sort(
        key=lambda item: (item.date, item.variant, item.student), reverse=True
    )
    return result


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
    "LegacyStatus",
    "autosave_dir",
    "autosave_path",
    "autosave_saved_at",
    "delete_autosave",
    "delete_session",
    "delete_session_anywhere",
    "DeferredSession",
    "list_deferred",
    "load_all",
    "load_autosave",
    "load_session",
    "marker_path",
    "migrate_now",
    "migration_status",
    "save_all",
    "save_autosave",
    "save_session",
    "session_path",
    "sessions_dir",
]
