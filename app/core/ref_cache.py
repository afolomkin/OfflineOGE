"""Кэш редко меняющихся справочных выборок из базы.

Ключ — (канонический путь к файлу базы, имя набора). Свежесть определяется
двумя признаками сразу:

* ``PRAGMA data_version`` на отдельном читающем соединении. SQLite меняет
  значение, когда изменения зафиксировала другая связь — в том числе другой
  процесс или другой компьютер на сетевой папке. Признак не опирается на
  метку времени файла: клиент SMB кэширует атрибуты, а ``UPDATE`` без смены
  размера по ``mtime`` не виден, и второй компьютер продолжал бы показывать
  старое ФИО или уровень ученика;
* отпечаток файла (``mtime_ns`` + размер + ``-wal``/``-journal``) — страховка
  на случай, когда проверяющее соединение открыть не удалось, и на изменение
  файла мимо SQLite.

Явный :func:`invalidate` нужен собственной записи процесса: она не меняет
``data_version`` того же соединения, но в момент записи сбросить снимок
дешевле, чем дожидаться, пока свежесть заметит чужая фиксация.

TTL по времени не используется намеренно: на сетевой папке часы клиента и
сервера расходятся, и кэш начал бы врать вместо того, чтобы просто перечитать
изменившийся файл.

Потокобезопасность: словарь кэша и таблица проверяющих соединений защищены
каждый своим ``threading.Lock``. Загрузка идёт вне блокировки; при
одновременном промахе два потока могут прочитать набор дважды, но в словарь
попадёт один результат — данные от этого не ломаются.
"""

from __future__ import annotations

import copy
import itertools
import os
import sqlite3
import threading
import weakref
from dataclasses import dataclass
from typing import Any, Callable

from app.core import db_pool

#: (путь к базе, имя набора) -> (токен свежести, отпечаток файла, значение)
_entries: dict[tuple[str, str], tuple[Any, tuple[int, ...], Any]] = {}
_lock = threading.Lock()

#: Файлы рядом с базой, которые меняются раньше самой базы.
_SIDE_SUFFIXES = ("-wal", "-journal")


@dataclass
class _ProbeConnection:
    """Читающее соединение для ``PRAGMA data_version`` и его владелец.

    ``epoch`` растёт при каждом открытии: после переоткрытия прежнее значение
    ``data_version`` не должно случайно совпасть с сохранённым токеном кэша.
    """

    connection: sqlite3.Connection
    epoch: int
    owner: weakref.ref | None = None


#: (ident потока, путь базы) -> проверяющее соединение. Отдельно от пула:
#: ``db_pool.get_connection`` откатывает незавершённую транзакцию вызывающего,
#: а проверка свежести вмешиваться в чужую транзакцию не должна.
_probes: dict[tuple[int, str], _ProbeConnection] = {}
_probe_lock = threading.Lock()
_epoch = itertools.count(1)


def _stamp(db_path: str) -> tuple[int, ...] | None:
    """Отпечаток файла базы или ``None``, если файла нет.

    Журнал и WAL входят в отпечаток: в режиме WAL запись сначала попадает в
    ``-wal``, и mtime самой базы до checkpoint не меняется.
    """
    try:
        stat = os.stat(db_path)
    except OSError:
        return None
    parts = [stat.st_mtime_ns, stat.st_size]
    for suffix in _SIDE_SUFFIXES:
        try:
            side = os.stat(db_path + suffix)
        except OSError:
            parts.extend((-1, -1))
        else:
            parts.extend((side.st_mtime_ns, side.st_size))
    return tuple(parts)


def _key(db_path, name: str) -> tuple[str, str]:
    # realpath, а не abspath: ключом должен быть тот же путь, что отдаёт
    # ``PRAGMA database_list`` для соединения из пула, иначе запись и чтение
    # одного файла через разные ярлыки каталога разошлись бы по разным наборам.
    return (os.path.realpath(os.fspath(db_path)), name)


def _probe_owned(entry: _ProbeConnection) -> bool:
    """Соединение создано живым текущим потоком, а не прежним владельцем ident."""
    owner = entry.owner() if entry.owner is not None else None
    return owner is not None and owner is threading.current_thread()


def _drop_probe(key: tuple[int, str]) -> None:
    """Закрывает и забывает проверяющее соединение (вызывать под ``_probe_lock``)."""
    entry = _probes.pop(key, None)
    if entry is not None:
        try:
            entry.connection.close()
        except sqlite3.Error:
            pass


def close_thread_probes() -> None:
    """Закрывает проверяющие соединения текущего потока (для worker-потоков)."""
    thread_id = threading.get_ident()
    with _probe_lock:
        for key in [key for key in _probes if key[0] == thread_id]:
            _drop_probe(key)


def _probe_token(path: str) -> tuple[int, int] | None:
    """Токен свежести по ``PRAGMA data_version`` или ``None`` при любом сбое.

    Сбой проверки не должен ломать чтение: ``None`` означает «свежесть
    неизвестна», и :func:`get` прочитает набор напрямую, а не отдаст ошибку
    экрану (список учеников на этом пути превратился бы в пустой).
    """
    try:
        return _probe_token_impl(path)
    except Exception:
        return None


def _probe_token_impl(path: str) -> tuple[int, int] | None:
    """Открывает и переиспользует проверяющее соединение, читает ``data_version``.

    Соединение открывается только для чтения и живёт до первого сбоя.
    ``data_version`` меняет чужая фиксация — по нему видно изменение, которое
    метка времени файла на сетевой папке скрывает. Чтение идёт по уже
    открытому соединению, страницы базы не читаются.
    """
    thread_id = threading.get_ident()
    key = (thread_id, path)
    with _probe_lock:
        # Соединения, доставшиеся от умершего потока с этим же ident, закрываем:
        # ``ident`` переиспользуется, и новому потоку досталось бы чужое
        # соединение с ошибкой «SQLite objects created in a thread...».
        for other in [k for k in _probes if k[0] == thread_id]:
            if not _probe_owned(_probes[other]):
                _drop_probe(other)
        entry = _probes.get(key)
        if entry is None:
            try:
                connection = db_pool.open_read_connection(path)
            except (sqlite3.Error, OSError):
                return None
            entry = _ProbeConnection(
                connection, next(_epoch), weakref.ref(threading.current_thread())
            )
            _probes[key] = entry
    try:
        row = entry.connection.execute("PRAGMA data_version").fetchone()
    except sqlite3.Error:
        with _probe_lock:
            if _probes.get(key) is entry:
                _drop_probe(key)
        return None
    if not row:
        return None
    return (entry.epoch, int(row[0]))


def get(
    db_path,
    name: str,
    loader: Callable[[], Any],
    probe: Callable[[], Any] | None = None,
) -> Any:
    """Возвращает набор из кэша; ``loader()`` зовётся только при промахе.

    ``probe`` — необязательный вызываемый без аргументов: возвращает
    токен свежести набора (значение, сравнимое на равенство) и вызывается на
    каждом обращении. По умолчанию берётся токен ``PRAGMA data_version``;
    если проверяющее соединение недоступно, кэш не используется и набор
    читается напрямую.

    Отдаётся глубокая копия: вызывающие правят полученные списки и словари
    под себя (например, экран учеников), и кэш не должен зависеть от этого.
    """
    key = _key(db_path, name)
    path = key[0]
    token = probe() if probe is not None else _probe_token(path)
    if token is None:
        # Проверить свежесть нечем — читаем напрямую, кэш не используем.
        return loader()
    stamp = _stamp(path)
    if stamp is None:
        # Файла нет — проверять свежесть не по чему, кэш не используем.
        return loader()
    with _lock:
        entry = _entries.get(key)
        if entry is not None and entry[0] == token and entry[1] == stamp:
            return copy.deepcopy(entry[2])
    value = loader()
    with _lock:
        # Наборы по тому же файлу, снятые при прежнем токене или отпечатке,
        # уже никогда не совпадут: файл изменился. Иначе каждый вариант теста
        # оставлял бы в памяти свой снимок `task_skills` до конца работы.
        stale = [
            other
            for other, (other_token, other_stamp, _value) in _entries.items()
            if other[0] == path and (other_token != token or other_stamp != stamp)
        ]
        for other in stale:
            _entries.pop(other, None)
        _entries[key] = (token, stamp, value)
    return copy.deepcopy(value)


def invalidate(db_path=None, name: str | None = None) -> None:
    """Сбрасывает наборы: все, только по файлу, по имени или по паре.

    Вызывается из точек записи: собственная фиксация не меняет ``data_version``
    того же соединения, и без сброса кэш отдавал бы старое значение до
    следующей чужой фиксации. Проверяющие соединения не трогаются: их
    ``data_version`` от сброса снимка не зависит.
    """
    path = os.path.realpath(os.fspath(db_path)) if db_path is not None else None
    with _lock:
        stale = [
            key
            for key in _entries
            if (path is None or key[0] == path) and (name is None or key[1] == name)
        ]
        for key in stale:
            _entries.pop(key, None)
