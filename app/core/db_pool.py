"""Пул соединений SQLite: по одному соединению на пару (поток, файл базы)."""
from __future__ import annotations

import os
import sqlite3
import threading
import weakref
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import quote

from app.core.db_pragma import (
    apply_open_pragmas,
    apply_read_pragmas,
)


@dataclass
class _ConnectionEntry:
    """Соединение потока с конкретной базой вместе с владельцем и таймаутом.

    ``owner`` — слабая ссылка на создавший поток: ``threading.get_ident()``
    переиспользуется после смерти потока, поэтому по одному ident нельзя
    определить, что соединение ещё чужое-живое, а не досталось новому потоку.
    """

    filepath: str
    connection: sqlite3.Connection
    timeout: float = -1.0
    owner: weakref.ref | None = None


#: Ключ — ``(ident потока, realpath базы)``. Без пути в ключе два разных
#: каталога данных в одном потоке отбирали бы соединение друг у друга, а
#: возврат к прежней папке переоткрывал базу заново.
_connections: dict[tuple[int, str], _ConnectionEntry] = {}
_lock = threading.Lock()


def _normalize_path(filepath: str) -> str:
    # realpath: одна и та же база, открытая по относительному пути, по
    # абсолютному и через ярлык каталога, должна попадать в один ключ.
    return os.path.realpath(filepath)


def sqlite_uri(filepath: str, *, mode: str = "ro") -> str:
    """``file:``-URI для ``sqlite3.connect(..., uri=True)``, включая UNC-пути.

    SQLite не принимает непустой authority в ``file:``-URI и падает с
    ``invalid uri authority`` на сетевом пути ``\\\\сервер\\папка\\база.db``.
    Поэтому такой путь превращается в ``file:////сервер/папка/база.db``:
    лишние две косые черты оставляют authority пустым, а путь начинается
    с ``//`` — Windows читает его как UNC. Локальный путь получает
    привычный вид ``file:///C:/папка/база.db``.
    """
    path = os.path.abspath(filepath).replace(os.sep, "/")
    encoded = quote(path, safe="/:")
    if path.startswith("//"):
        base = f"file://{encoded}"
    else:
        base = f"file:///{encoded.lstrip('/')}"
    return f"{base}?mode={mode}" if mode else base


def _close_entry(key: tuple[int, str], entry: _ConnectionEntry) -> None:
    """Откатывает незавершённую транзакцию, закрывает соединение и забывает его."""
    try:
        if entry.connection.in_transaction:
            entry.connection.rollback()
    except sqlite3.Error:
        pass
    try:
        entry.connection.close()
    except sqlite3.Error:
        pass
    _connections.pop(key, None)


def _owned_by_current_thread(entry: _ConnectionEntry) -> bool:
    """Соединение создано живым текущим потоком, а не прежним владельцем ident."""
    owner = entry.owner() if entry.owner is not None else None
    return owner is not None and owner is threading.current_thread()


def _purge_dead_thread_entries(thread_id: int) -> None:
    """Закрывает соединения, доставшиеся от умершего потока с этим же ident."""
    for key in [key for key in _connections if key[0] == thread_id]:
        entry = _connections[key]
        if not _owned_by_current_thread(entry):
            _close_entry(key, entry)


#: Обычный таймаут: записи, где лучше подождать освобождения базы.
DEFAULT_TIMEOUT = 15.0

#: Таймаут для экранных чтений. На сетевой папке заблокированная база
#: заставляет ждать полный ``busy_timeout`` (и ещё столько же на Windows),
#: поэтому окна читают с коротким таймаутом и быстро сообщают о занятости,
#: вместо того чтобы «думать» минуту.
READ_TIMEOUT = 2.0

#: Таймаут для чтений, которые нельзя просто пропустить (списки учеников).
SCREEN_TIMEOUT = 3.0

#: Значения не сводятся к одному: 15 с — «дождаться записи», 3 с — «дождаться
#: чтения, которое нельзя пропустить», 2 с — «не ждать, быстро сообщить о
#: занятости». Сведение стёрло бы границу между «пропустить» и «дождаться»;
#: отдельные значения вне пула (лог-экран — 10 с, сообщения — 5 с) заданы
#: вызывающими модулями и здесь не видны.

#: Потолок таймаута в «безопасном режиме»: база занята, ждать 15 с на каждый
#: экран бессмысленно — приложение должно открыться и показать диагностику.
DEGRADED_TIMEOUT = 1.0

#: Включён ли безопасный режим (устанавливается при старте).
_degraded = False


def set_degraded(value: bool) -> None:
    """Включает/выключает безопасный режим с короткими таймаутами."""
    global _degraded
    _degraded = bool(value)


def is_degraded() -> bool:
    return _degraded


def _effective_timeout(timeout: float) -> float:
    """Таймаут с учётом безопасного режима."""
    if _degraded:
        return min(float(timeout), DEGRADED_TIMEOUT)
    return float(timeout)


def _apply_timeout(connection: sqlite3.Connection, timeout: float) -> None:
    try:
        connection.execute(f"PRAGMA busy_timeout = {int(max(0.0, timeout) * 1000)}")
    except sqlite3.Error:
        pass


def get_connection(
    filepath: str, *, timeout: float = DEFAULT_TIMEOUT
) -> sqlite3.Connection:
    """Соединение из пула с нужным таймаутом ожидания блокировки.

    Соединение переиспользуется в пределах потока и пути к базе, поэтому
    ``timeout`` применяется к каждому вызову: экранные чтения просят короткий
    таймаут и быстро сообщают о занятости, записи ждут дольше.

    Перед выдачей незавершённая транзакция откатывается: если между
    ``execute`` и ``commit`` было исключение, следующий ``commit()`` иначе
    зафиксировал бы чужую работу. Соединение умершего потока закрывается:
    ``ident`` переиспользуется, и новому потоку иначе достался бы чужой
    ``Connection`` с ошибкой «SQLite objects created in a thread...».
    """
    db_path = _normalize_path(filepath)
    timeout = _effective_timeout(timeout)
    thread_id = threading.get_ident()
    with _lock:
        _purge_dead_thread_entries(thread_id)
        key = (thread_id, db_path)
        entry = _connections.get(key)
        if entry is not None:
            try:
                if entry.connection.in_transaction:
                    entry.connection.rollback()
            except sqlite3.Error:
                _close_entry(key, entry)
            else:
                if entry.timeout != timeout:
                    # Только при реальной смене значения: частые вызовы с одним
                    # таймаутом не должны каждый раз дёргать PRAGMA busy_timeout.
                    _apply_timeout(entry.connection, timeout)
                    entry.timeout = timeout
                return entry.connection
        connection = sqlite3.connect(
            db_path,
            timeout=timeout,
            # Транзакция записи начинается сразу с BEGIN IMMEDIATE, а не
            # «как получится»: блокировка берётся в начале работы, а не в
            # момент commit. На сетевой базе это важно — иначе две копии
            # программы могут одновременно прочитать данные, а потом одна
            # из них не сможет обновить запись и получит «database is
            # locked» уже на подтверждении.
            isolation_level="IMMEDIATE",
        )
        # Настройки файла и кэша — один раз на соединение, сразу после
        # открытия. Необязательные PRAGMA не должны ждать чужую блокировку
        # полным таймаутом: иначе открытие писательского соединения на
        # занятой базе «висело» десятки секунд ещё до первого запроса.
        try:
            connection.execute("PRAGMA busy_timeout = 100")
            apply_open_pragmas(connection, db_path)
        finally:
            try:
                connection.execute(
                    f"PRAGMA busy_timeout = {int(max(0.0, timeout) * 1000)}"
                )
            except sqlite3.Error:
                pass
        _connections[(thread_id, db_path)] = _ConnectionEntry(
            db_path,
            connection,
            timeout,
            weakref.ref(threading.current_thread()),
        )
        return connection


def open_read_connection(
    filepath: str, *, timeout: float = READ_TIMEOUT
) -> sqlite3.Connection:
    """Соединение ``mode=ro`` с коротким таймаутом для экранных чтений.

    Соединение не кэшируется: его нужно закрыть после использования.
    Отдельный путь нужен для операций, которые не должны ждать общий
    ``busy_timeout`` пула (15 с) и не пишут в базу.
    """
    db_path = _normalize_path(filepath)
    if not os.path.isfile(db_path):
        raise sqlite3.OperationalError(f"нет файла базы: {db_path}")
    uri = sqlite_uri(db_path)
    timeout = _effective_timeout(timeout)
    connection = sqlite3.connect(uri, uri=True, timeout=timeout)
    # Режим журнала и optimize пропущены: запись в базу здесь запрещена.
    # Необязательные PRAGMA кэша не должны ждать чужую блокировку полным
    # таймаутом каждый: на занятой базе четыре PRAGMA давали 9 секунд
    # ожидания до первого полезного чтения. Само чтение ниже снова получает
    # полный таймаут.
    try:
        connection.execute("PRAGMA busy_timeout = 100")
        apply_read_pragmas(connection, db_path)
    finally:
        try:
            connection.execute(f"PRAGMA busy_timeout = {int(max(0.0, timeout) * 1000)}")
        except sqlite3.Error:
            pass
    return connection


@contextmanager
def read_connection(filepath: str, *, timeout: float = READ_TIMEOUT):
    """Короткое read-only соединение; всегда закрывается после использования."""
    connection = open_read_connection(filepath, timeout=timeout)
    try:
        yield connection
    finally:
        try:
            connection.close()
        except sqlite3.Error:
            pass


def close_connection(filepath: str | None = None) -> None:
    """Закрывает соединения текущего потока.

    Без аргумента — все соединения потока (все базы), с ``filepath`` — только
    базу по этому пути: остальные папки данных продолжают работать.
    """
    thread_id = threading.get_ident()
    with _lock:
        if filepath:
            keys = [(thread_id, _normalize_path(filepath))]
        else:
            keys = [key for key in _connections if key[0] == thread_id]
        for key in keys:
            entry = _connections.get(key)
            if entry is not None:
                _close_entry(key, entry)


def close_thread_connection() -> None:
    """Закрывает соединения текущего потока.

    Обёртка для фоновых потоков: вызывать в ``finally``, чтобы соединение
    не осталось в пуле после завершения потока.
    """
    close_connection()


def close_thread_resources() -> None:
    """Закрывает пул-соединения и пробы ref_cache текущего потока."""
    try:
        from app.core import ref_cache

        ref_cache.close_thread_probes()
    except Exception:
        pass
    try:
        close_thread_connection()
    except Exception:
        pass
