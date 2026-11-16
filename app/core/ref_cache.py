"""Кэш редко меняющихся справочных выборок из базы.

Ключ — (абсолютный путь к файлу базы, имя набора). Свежесть проверяется по
``os.stat`` файла: mtime_ns и размер. TTL по времени не используется
намеренно: на сетевой папке часы клиента и сервера расходятся, и кэш начал
бы врать вместо того, чтобы просто перечитать изменившийся файл.

Потокобезопасность: словарь защищён ``threading.Lock``. Загрузка идёт вне
блокировки; при одновременном промахе два потока могут прочитать набор
дважды, но в словарь попадёт один результат — данные от этого не ломаются.
"""

from __future__ import annotations

import copy
import os
import threading
from typing import Any, Callable

#: (путь к базе, имя набора) -> (отпечаток файла, значение)
_entries: dict[tuple[str, str], tuple[tuple[int, ...], Any]] = {}
_lock = threading.Lock()

#: Файлы рядом с базой, которые меняются раньше самой базы.
_SIDE_SUFFIXES = ("-wal", "-journal")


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
    return (os.path.abspath(os.fspath(db_path)), name)


def get(db_path, name: str, loader: Callable[[], Any]) -> Any:
    """Возвращает набор из кэша; ``loader()`` зовётся только при промахе.

    Отдаётся глубокая копия: вызывающие правят полученные списки и словари
    под себя (например, экран учеников), и кэш не должен зависеть от этого.
    """
    key = _key(db_path, name)
    stamp = _stamp(key[0])
    if stamp is None:
        # Файла нет — проверять свежесть не по чему, кэш не используем.
        return loader()
    with _lock:
        entry = _entries.get(key)
        if entry is not None and entry[0] == stamp:
            return copy.deepcopy(entry[1])
    value = loader()
    with _lock:
        # Наборы по тому же файлу, снятые при прежнем отпечатке, уже никогда
        # не совпадут: файл изменился. Иначе каждый вариант теста оставлял бы
        # в памяти свой снимок `task_skills` до конца работы программы.
        stale = [
            other
            for other, (other_stamp, _value) in _entries.items()
            if other[0] == key[0] and other_stamp != stamp
        ]
        for other in stale:
            _entries.pop(other, None)
        _entries[key] = (stamp, value)
    return copy.deepcopy(value)


def invalidate(db_path=None, name: str | None = None) -> None:
    """Сбрасывает наборы: все, только по файлу, по имени или по паре."""
    path = os.path.abspath(os.fspath(db_path)) if db_path is not None else None
    with _lock:
        stale = [
            key
            for key in _entries
            if (path is None or key[0] == path) and (name is None or key[1] == name)
        ]
        for key in stale:
            _entries.pop(key, None)