"""Защита общей базы от «вечной» блокировки и подсказки по её снятию.

На школьной сетевой папке SQLite иногда зависает внутри ``commit()``:
клиент держит монопольную блокировку ``database.db``, а все остальные
получают ``database is locked``. Операционная система снимает блокировку
только вместе с процессом-владельцем, поэтому одна зависшая копия
программы может остановить весь класс.

Модуль решает две задачи.

1. **Сторож записи.** Все соединения ``sqlite3`` оборачиваются так, чтобы
   запоминать начало записи в базу. Фоновый поток следит за ними: если
   запись не завершилась за ``DEFAULT_STUCK_SECONDS``, он пишет отчёт в
   локальный журнал и завершает процесс. Блокировка снимается, остальные
   компьютеры продолжают работу. Перед сдачей теста сессия сохраняется в
   ``pending_sessions``, поэтому ответы ученика не теряются.

2. **Диагностика.** :func:`probe_lock` за короткое время проверяет, можно
   ли взять блокировку записи, и возвращает сведения о файлах базы. Это
   использует страница «Здоровье базы», чтобы показать, свободна ли база и
   какие копии программы, вероятно, зависли.

Настройка (переменные окружения, читаются один раз при запуске):

``OFFLINEOGE_DB_WATCHDOG=0``
    Полностью отключить сторож (полезно при отладке).
``OFFLINEOGE_DB_WATCHDOG=log``
    Только писать предупреждения, процесс не завершать.
``OFFLINEOGE_DB_WATCHDOG_SECONDS=90``
    Через сколько секунд незавершённой записи считать её зависшей.

Модуль не меняет режим журнала и не трогает данные: он только читает
состояние базы и завершает процесс, который держит запись слишком долго.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

#: Через сколько секунд запись считается зависшей.
DEFAULT_STUCK_SECONDS = 60.0

#: За сколько секунд до завершения процесса предупредить в журнале и
#: попробовать прервать запрос.
WARN_AFTER_SECONDS = 20.0

#: Код возврата процесса, завершённого сторожем.
EXIT_CODE = 75

_LOG_FILENAME = "offlineoge_db_watchdog.log"

_WRITE_KEYWORDS = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "REPLACE",
    "CREATE",
    "DROP",
    "ALTER",
    "REINDEX",
    "ANALYZE",
    "VACUUM",
    "ATTACH",
    "DETACH",
)


@dataclass
class _WriteMark:
    """Одна незавершённая запись в базу."""

    connection: sqlite3.Connection
    label: str
    started: float
    warned: bool = False
    reported: bool = False
    #: Сколько инструкций прямо сейчас выполняется на этом соединении.
    #: Пока счётчик больше нуля, отметка «живая», даже если ``BEGIN
    #: IMMEDIATE`` ещё ждёт блокировку и ``in_transaction`` равно False.
    active: int = 0


_marks: dict[int, _WriteMark] = {}
_marks_lock = threading.Lock()
_watchdog_thread: threading.Thread | None = None
_installed = False
_enabled = True
_kill_enabled = True
_stuck_seconds = DEFAULT_STUCK_SECONDS
_real_connect = sqlite3.connect


@dataclass(frozen=True)
class LockStatus:
    """Результат короткой пробы блокировки базы."""

    locked: bool
    waited: float
    error: str = ""
    database_modified: float = 0.0
    journal_exists: bool = False
    journal_modified: float = 0.0
    journal_mode: str = ""
    database_size: int = 0


# --------------------------------------------------------------------------- #
# Журнал сторожа (локальный файл, не сетевая папка)
# --------------------------------------------------------------------------- #
def log_path() -> str:
    """Путь к локальному журналу сторожа."""
    return os.path.join(tempfile.gettempdir(), _LOG_FILENAME)


def _log(message: str) -> None:
    line = (
        f"{datetime.now().isoformat(timespec='seconds')} "
        f"[pid {os.getpid()}] {message}\n"
    )
    try:
        with open(log_path(), "a", encoding="utf-8") as stream:
            stream.write(line)
    except OSError:
        pass
    try:
        print(f"[db_watchdog] {message}")
    except Exception:
        pass


def recent_events(limit: int = 20) -> list[str]:
    """Последние строки журнала сторожа (новые в конце)."""
    try:
        with open(log_path(), "r", encoding="utf-8", errors="replace") as stream:
            lines = stream.readlines()
    except OSError:
        return []
    return [line.rstrip() for line in lines[-max(1, int(limit)):]]


# --------------------------------------------------------------------------- #
# Разбор SQL: какие операторы удерживают блокировку записи
# --------------------------------------------------------------------------- #
def _first_keyword(sql: str) -> str:
    """Первое слово инструкции, без ведущих пробелов и комментариев."""
    text = str(sql or "")
    index = 0
    length = len(text)
    while index < length:
        while index < length and text[index].isspace():
            index += 1
        if text.startswith("--", index):
            newline = text.find("\n", index)
            if newline < 0:
                return ""
            index = newline + 1
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                return ""
            index = end + 2
            continue
        break
    start = index
    while index < length and (text[index].isalpha() or text[index] == "_"):
        index += 1
    return text[start:index].upper()


def _statement_kind(sql: str) -> str:
    """``write`` / ``commit`` / ``other`` — нужна ли слежка за инструкцией."""
    keyword = _first_keyword(sql)
    if keyword in _WRITE_KEYWORDS:
        return "write"
    if keyword == "BEGIN":
        upper = str(sql or "").upper()
        if "IMMEDIATE" in upper or "EXCLUSIVE" in upper:
            return "write"
        return "other"
    if keyword in ("COMMIT", "END", "ROLLBACK"):
        return "commit"
    return "other"


def _short_label(sql: str, limit: int = 160) -> str:
    text = " ".join(str(sql or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _mark(connection: sqlite3.Connection, label: str) -> _WriteMark | None:
    if not _enabled:
        return None
    key = id(connection)
    with _marks_lock:
        current = _marks.get(key)
        # Если по этому id уже есть отметка другого соединения — заменяем.
        # Если отметка осталась от прошлой транзакции (например, commit
        # сделал контекстный менеджер ``with conn:``), начинаем отсчёт заново.
        if (
            current is None
            or current.connection is not connection
            or not _in_transaction(connection)
        ):
            current = _WriteMark(
                connection=connection,
                label=_short_label(label),
                started=time.monotonic(),
            )
            _marks[key] = current
        return current


def _start_activity(mark: _WriteMark | None) -> None:
    if mark is None:
        return
    with _marks_lock:
        mark.active += 1


def _end_activity(mark: _WriteMark | None) -> None:
    if mark is None:
        return
    with _marks_lock:
        if mark.active > 0:
            mark.active -= 1


def _unmark(connection: sqlite3.Connection) -> None:
    key = id(connection)
    with _marks_lock:
        current = _marks.get(key)
        if current is not None and current.connection is connection:
            del _marks[key]


def _in_transaction(connection: sqlite3.Connection) -> bool:
    """Безопасно читает ``in_transaction`` (в т. ч. из другого потока)."""
    try:
        return bool(connection.in_transaction)
    except sqlite3.Error:
        return False


@contextmanager
def track_write(connection: sqlite3.Connection, label: str):
    """Явно отмечает запись, начало и конец которой известны вызывающему.

    Нужен для составных операций (например, сдачи теста), где несколько
    функций пишут в одно соединение. Если ``commit`` зависнет, блок
    ``finally`` не выполнится и сторож увидит отметку.
    """
    mark = _mark(connection, label)
    _start_activity(mark)
    try:
        yield
    finally:
        _end_activity(mark)
        _unmark(connection)


def active_writes() -> list[tuple[str, float]]:
    """Текущие отметки записи: ``(метка, сколько секунд длится)``."""
    now = time.monotonic()
    with _marks_lock:
        return [
            (mark.label, max(0.0, now - mark.started))
            for mark in _marks.values()
        ]


# --------------------------------------------------------------------------- #
# Обёртка соединений sqlite3
# --------------------------------------------------------------------------- #
class _TrackedCursor(sqlite3.Cursor):
    """Курсор, который отмечает начало записи (``conn.cursor().execute``)."""

    def execute(self, sql, parameters=(), /):  # noqa: D401 - сигнатура sqlite3
        connection = self.connection
        kind = _statement_kind(sql)
        mark = (
            _mark(connection, sql)
            if kind == "write" and connection is not None
            else None
        )
        _start_activity(mark)
        try:
            result = super().execute(sql, parameters)
        except BaseException:
            if mark is not None and not _in_transaction(connection):
                _unmark(connection)
            raise
        finally:
            _end_activity(mark)
        if connection is not None:
            if kind == "commit" or (
                mark is not None and not _in_transaction(connection)
            ):
                _unmark(connection)
        return result

    def executemany(self, sql, seq_of_parameters, /):
        connection = self.connection
        kind = _statement_kind(sql)
        mark = (
            _mark(connection, sql)
            if kind == "write" and connection is not None
            else None
        )
        _start_activity(mark)
        try:
            result = super().executemany(sql, seq_of_parameters)
        except BaseException:
            if mark is not None and not _in_transaction(connection):
                _unmark(connection)
            raise
        finally:
            _end_activity(mark)
        if connection is not None:
            if kind == "commit" or (
                mark is not None and not _in_transaction(connection)
            ):
                _unmark(connection)
        return result


class _TrackedConnection(sqlite3.Connection):
    """Соединение, которое помнит незавершённые записи."""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        # Явная реализация нужна, чтобы контекстный менеджер ``with conn:``
        # прошёл через наши commit/rollback и снял отметку записи.
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return False

    def cursor(self, factory=_TrackedCursor):
        return super().cursor(factory)

    def execute(self, sql, parameters=(), /):
        kind = _statement_kind(sql)
        mark = _mark(self, sql) if kind == "write" else None
        _start_activity(mark)
        try:
            result = super().execute(sql, parameters)
        except BaseException:
            if mark is not None and not _in_transaction(self):
                _unmark(self)
            raise
        finally:
            _end_activity(mark)
        if kind == "commit" or (mark is not None and not _in_transaction(self)):
            _unmark(self)
        return result

    def executemany(self, sql, seq_of_parameters, /):
        kind = _statement_kind(sql)
        mark = _mark(self, sql) if kind == "write" else None
        _start_activity(mark)
        try:
            result = super().executemany(sql, seq_of_parameters)
        except BaseException:
            if mark is not None and not _in_transaction(self):
                _unmark(self)
            raise
        finally:
            _end_activity(mark)
        if kind == "commit" or (mark is not None and not _in_transaction(self)):
            _unmark(self)
        return result

    def executescript(self, sql_script, /):
        # Сценарий почти всегда пишет; в худшем случае отметка живёт
        # несколько миллисекунд и снимается сразу после выполнения.
        mark = _mark(self, sql_script)
        _start_activity(mark)
        try:
            result = super().executescript(sql_script)
        except BaseException:
            if not _in_transaction(self):
                _unmark(self)
            raise
        finally:
            _end_activity(mark)
        if not _in_transaction(self):
            _unmark(self)
        return result

    def commit(self):
        # При ошибке отметку не снимаем: транзакция могла остаться открытой,
        # и сторож должен иметь возможность её заметить.
        super().commit()
        _unmark(self)

    def rollback(self):
        super().rollback()
        _unmark(self)

    def close(self):
        try:
            super().close()
        finally:
            _unmark(self)


def _guarded_connect(*args, **kwargs):
    """``sqlite3.connect`` с фабрикой отслеживаемых соединений."""
    if "factory" not in kwargs:
        kwargs["factory"] = _TrackedConnection
    return _real_connect(*args, **kwargs)


# --------------------------------------------------------------------------- #
# Фоновый сторож
# --------------------------------------------------------------------------- #
def _flush_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass


def _watchdog_loop(stuck_seconds: float, warn_seconds: float, kill: bool) -> None:
    while True:
        time.sleep(1.0)
        now = time.monotonic()
        warnings: list[tuple[_WriteMark, float]] = []
        expired: list[tuple[_WriteMark, float]] = []
        with _marks_lock:
            for key, mark in list(_marks.items()):
                age = now - mark.started
                if age < 2.0:
                    # Отметка только что поставлена: транзакция могла ещё
                    # не успеть начаться, не считаем её завершённой.
                    continue
                if mark.active <= 0 and not _in_transaction(mark.connection):
                    # Ни инструкция, ни транзакция не выполняются —
                    # отметка устарела и не должна ничего блокировать.
                    if _marks.get(key) is mark:
                        del _marks[key]
                    continue
                if age >= stuck_seconds:
                    if not mark.reported:
                        mark.reported = True
                        expired.append((mark, age))
                elif age >= warn_seconds and not mark.warned:
                    mark.warned = True
                    warnings.append((mark, age))
        # Журнал и interrupt — вне блокировки, чтобы не задерживать
        # завершающие commit/rollback из рабочих потоков.
        for mark, age in warnings:
            _log(f"запись длится {age:.0f} с: {mark.label}")
            try:
                mark.connection.interrupt()
            except sqlite3.Error:
                pass
        for mark, age in expired:
            tail = (
                "Завершаю процесс, чтобы освободить базу."
                if kill
                else "Режим только журнала: процесс не завершаю."
            )
            _log(f"ЗАВИСЛА запись {age:.0f} с: {mark.label}. {tail}")
        if expired and kill:
            _flush_streams()
            os._exit(EXIT_CODE)


def install(*, stuck_seconds: float | None = None) -> None:
    """Ставит обёртку на ``sqlite3.connect`` и запускает сторож.

    Вызывать как можно раньше — до первого соединения с базой.
    Повторный вызов ничего не делает.
    """
    global _installed, _enabled, _kill_enabled, _stuck_seconds
    global _watchdog_thread
    if _installed:
        return
    _installed = True

    raw_mode = os.environ.get("OFFLINEOGE_DB_WATCHDOG", "").strip().lower()
    if raw_mode in ("0", "off", "false", "no", "none"):
        _enabled = False
        _log("сторож отключён переменной OFFLINEOGE_DB_WATCHDOG")
        return
    _kill_enabled = raw_mode != "log"

    raw_seconds = os.environ.get("OFFLINEOGE_DB_WATCHDOG_SECONDS", "").strip()
    try:
        value = float(raw_seconds) if raw_seconds else float(
            stuck_seconds if stuck_seconds is not None else DEFAULT_STUCK_SECONDS
        )
    except (TypeError, ValueError):
        value = DEFAULT_STUCK_SECONDS
    _stuck_seconds = max(5.0, value)

    sqlite3.connect = _guarded_connect
    _watchdog_thread = threading.Thread(
        target=_watchdog_loop,
        args=(_stuck_seconds, min(WARN_AFTER_SECONDS, _stuck_seconds / 2), _kill_enabled),
        name="db-watchdog",
        daemon=True,
    )
    _watchdog_thread.start()
    mode = "завершение" if _kill_enabled else "только журнал"
    _log(f"сторож запущен: порог {_stuck_seconds:.0f} с, режим — {mode}")


def is_installed() -> bool:
    return _installed


def stuck_seconds() -> float:
    return _stuck_seconds


# --------------------------------------------------------------------------- #
# Диагностика и мягкая настройка
# --------------------------------------------------------------------------- #
def _file_info(path: str) -> tuple[float, int]:
    try:
        stat = os.stat(path)
        return stat.st_mtime, stat.st_size
    except OSError:
        return 0.0, 0


def probe_lock(base_path: str, *, timeout: float = 1.5) -> LockStatus:
    """Проверяет, можно ли сейчас взять блокировку записи.

    Открывает отдельное соединение, делает ``BEGIN IMMEDIATE`` и сразу
    ``ROLLBACK``. Это не меняет данные, но честно показывает, свободна ли
    база для записи. Никогда не бросает исключений.
    """
    database = os.path.join(base_path or "", "database.db")
    journal = database + "-journal"
    modified, size = _file_info(database)
    journal_modified, _ = _file_info(journal)
    started = time.monotonic()
    locked = False
    error = ""
    if not os.path.isfile(database):
        return LockStatus(
            locked=False,
            waited=0.0,
            error="файл базы не найден",
            database_modified=modified,
            journal_exists=os.path.exists(journal),
            journal_modified=journal_modified,
            database_size=size,
        )

    connection = None
    try:
        connection = _real_connect(database, timeout=max(0.1, float(timeout)))
        connection.execute("PRAGMA busy_timeout = %d" % int(max(0.1, timeout) * 1000))
        connection.execute("BEGIN IMMEDIATE")
        connection.rollback()
        error = ""
    except sqlite3.OperationalError as exc:
        message = str(exc)
        locked = "locked" in message.lower() or "заблокирован" in message.lower()
        error = message
    except sqlite3.Error as exc:
        error = str(exc)
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass

    journal_mode = ""
    if not locked and os.path.isfile(database):
        reader = None
        try:
            reader = _real_connect(
                f"file:{database}?mode=ro", uri=True, timeout=0.5
            )
            row = reader.execute("PRAGMA journal_mode").fetchone()
            journal_mode = str(row[0]) if row else ""
        except sqlite3.Error:
            pass
        finally:
            if reader is not None:
                try:
                    reader.close()
                except sqlite3.Error:
                    pass

    return LockStatus(
        locked=locked,
        waited=time.monotonic() - started,
        error=error,
        database_modified=modified,
        journal_exists=os.path.exists(journal),
        journal_modified=journal_modified,
        journal_mode=journal_mode,
        database_size=size,
    )


__all__ = [
    "DEFAULT_STUCK_SECONDS",
    "EXIT_CODE",
    "LockStatus",
    "active_writes",
    "install",
    "is_installed",
    "log_path",
    "probe_lock",
    "recent_events",
    "stuck_seconds",
    "track_write",
]
