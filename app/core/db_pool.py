"""Пул соединений SQLite: одно соединение на поток."""
from __future__ import annotations

import os
import sqlite3
import threading
import weakref
from dataclasses import dataclass


@dataclass
class _ConnectionEntry:
    """Соединение потока вместе с владельцем и текущим таймаутом.

    ``owner`` — слабая ссылка на создавший поток: ``threading.get_ident()``
    переиспользуется после смерти потока, поэтому по одному ident нельзя
    определить, что соединение ещё чужое-живое, а не досталось новому потоку.
    """

    filepath: str
    connection: sqlite3.Connection
    timeout: float = -1.0
    owner: weakref.ref | None = None


_connections: dict[int, _ConnectionEntry] = {}
_lock = threading.Lock()


def _normalize_path(filepath: str) -> str:
    return os.path.abspath(filepath)


def _close_entry(thread_id: int, entry: _ConnectionEntry) -> None:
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
    _connections.pop(thread_id, None)


def _owned_by_current_thread(entry: _ConnectionEntry) -> bool:
    """Соединение создано живым текущим потоком, а не прежним владельцем ident."""
    owner = entry.owner() if entry.owner is not None else None
    return owner is not None and owner is threading.current_thread()


#: Обычный таймаут: записи, где лучше подождать освобождения базы.
DEFAULT_TIMEOUT = 15.0

#: Таймаут для экранных чтений. На сетевой папке заблокированная база
#: заставляет ждать полный ``busy_timeout`` (и ещё столько же на Windows),
#: поэтому окна читают с коротким таймаутом и быстро сообщают о занятости,
#: вместо того чтобы «думать» минуту.
READ_TIMEOUT = 2.0

#: Таймаут для чтений, которые нельзя просто пропустить (списки учеников).
SCREEN_TIMEOUT = 3.0


def _apply_timeout(connection: sqlite3.Connection, timeout: float) -> None:
    try:
        connection.execute(f"PRAGMA busy_timeout = {int(max(0.0, timeout) * 1000)}")
    except sqlite3.Error:
        pass


def get_connection(
    filepath: str, *, timeout: float = DEFAULT_TIMEOUT
) -> sqlite3.Connection:
    """Соединение из пула с нужным таймаутом ожидания блокировки.

    Соединение переиспользуется в пределах потока, поэтому ``timeout``
    применяется к каждому вызову: экранные чтения просят короткий таймаут
    и быстро сообщают о занятости, записи ждут дольше.

    Перед выдачей незавершённая транзакция откатывается: если между
    ``execute`` и ``commit`` было исключение, следующий ``commit()`` иначе
    зафиксировал бы чужую работу. Соединение умершего потока закрывается:
    ``ident`` переиспользуется, и новому потоку иначе достался бы чужой
    ``Connection`` с ошибкой «SQLite objects created in a thread...».
    """
    db_path = _normalize_path(filepath)
    thread_id = threading.get_ident()
    with _lock:
        entry = _connections.get(thread_id)
        if entry is not None and not _owned_by_current_thread(entry):
            _close_entry(thread_id, entry)
            entry = None
        if entry is not None and entry.filepath == db_path:
            try:
                if entry.connection.in_transaction:
                    entry.connection.rollback()
            except sqlite3.Error:
                _close_entry(thread_id, entry)
                entry = None
            else:
                if entry.timeout != timeout:
                    _apply_timeout(entry.connection, timeout)
                    entry.timeout = timeout
                return entry.connection
        if entry is not None:
            _close_entry(thread_id, entry)
        connection = sqlite3.connect(db_path, timeout=timeout)
        _connections[thread_id] = _ConnectionEntry(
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
    uri = f"file:{db_path.replace(os.sep, '/')}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=timeout)


def close_connection(filepath: str | None = None) -> None:
    """Закрывает соединение текущего потока (или только для ``filepath``)."""
    thread_id = threading.get_ident()
    db_path = _normalize_path(filepath) if filepath else None
    with _lock:
        entry = _connections.get(thread_id)
        if entry is None:
            return
        if db_path is not None and entry.filepath != db_path:
            return
        _close_entry(thread_id, entry)


def close_thread_connection() -> None:
    """Закрывает соединение текущего потока.

    Обёртка для фоновых потоков: вызывать в ``finally``, чтобы соединение
    не осталось в пуле после завершения потока.
    """
    close_connection()
