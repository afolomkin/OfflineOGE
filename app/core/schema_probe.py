"""Отпечаток файла базы для кэша «схема этой базы уже проверена».

Репозитории кэшировали положительный результат проверки схемы до конца работы
процесса. Пока поверх рабочей базы не кладут другую, это верно; но учитель
может восстановить базу из ``backup/`` или перезаписать папку данных копией со
старой схемой без перезапуска приложения — и тогда кэш продолжает считать
схему готовой, а чтения падают на ``no such column`` (``active``,
``finished_at``/``blocked``, ``erased_strokes_json``, отсутствующие таблицы
``app_log``/``task_mistakes``).

Признак самой записи (mtime, размер) для сброса кэша не годится: база меняется
при каждом сохранении, и кэш сбрасывался бы на каждое чтение — вернулись бы
те самые проверки, ради которых кэш и появился. Поэтому отпечаток берётся из
содержимого файла:

* ``schema cookie`` — то же поле, которое отдаёт ``PRAGMA schema_version``
  (смещение 40 в заголовке SQLite). SQLite меняет его только при изменении
  схемы, поэтому обычные записи отпечаток не трогают, а откат схемы — трогает;
* ``(st_dev, st_ino)`` — замена файла целиком. Это закрывает случай, который
  cookie пропускает (две базы с совпавшим номером схемы). Обратный случай тоже
  реален: ``shutil.copy2`` поверх файла сохраняет inode (проверено), поэтому
  одного inode мало — нужны оба признака.

``-wal``/``-journal`` в отпечаток не входят: журнал создаётся и удаляется при
каждой записи, и отпечаток менялся бы постоянно. Приложение держит базу в
режиме DELETE (см. ``app.core.db_pragma``), поэтому заголовок файла всегда
соответствует закоммиченной схеме.

Стоимость отпечатка — один ``os.fstat`` и одно чтение 44 байт; SQL-запросов он
не добавляет, поэтому на нормальном пути число обращений к базе не растёт.
"""

from __future__ import annotations

import os
import time


#: Смещение поля schema cookie в заголовке файла SQLite.
_SCHEMA_COOKIE_OFFSET = 40

#: Первые 16 байт любого файла SQLite.
_SQLITE_MAGIC = b"SQLite format 3\x00"

#: Сколько байт заголовка нужно прочитать: магия + schema cookie.
_HEADER_BYTES = _SCHEMA_COOKIE_OFFSET + 4

#: Сколько секунд доверять уже подтверждённому отпечатку без повторного
#: ``open() + read(44) + fstat()`` по SMB. Подмена файла из бэкапа обнаружится
#: не позже этого интервала (а при явном ``forget()`` — сразу).
_FRESH_TTL_SECONDS = 5.0


def schema_fingerprint(db_path: str) -> tuple[int, int, int] | None:
    """Отпечаток файла базы или ``None``, если файл нельзя опознать.

    ``None`` означает «не знаю»: вызывающий код обязан проверить схему заново
    и не имеет права считать её уже проверенной.
    """
    if not db_path:
        return None
    try:
        with open(db_path, "rb") as handle:
            header = handle.read(_HEADER_BYTES)
            info = os.fstat(handle.fileno())
    except OSError:
        return None
    if len(header) < _HEADER_BYTES or header[:16] != _SQLITE_MAGIC:
        return None
    cookie = int.from_bytes(header[_SCHEMA_COOKIE_OFFSET:_HEADER_BYTES], "big")
    return (info.st_dev, info.st_ino, cookie)


class SchemaCache:
    """Кэш «схема этой базы уже проверена» с отпечатком файла в ключе.

    Методы принимают путь, а не готовый ключ: приведение к абсолютному виду и
    снятие отпечатка живут здесь, чтобы модули не повторяли одно и то же.
    """

    def __init__(self) -> None:
        self._entries: dict[str, tuple[int, int, int]] = {}
        self._checked_at: dict[str, float] = {}

    def is_fresh(self, db_path: str) -> bool:
        """Проверена ли схема у файла, который лежит по этому пути сейчас."""
        key = os.path.abspath(db_path) if db_path else ""
        if not key:
            return False
        cached = self._entries.get(key)
        if cached is None:
            return False
        now = time.monotonic()
        checked = self._checked_at.get(key, 0.0)
        if checked and (now - checked) < _FRESH_TTL_SECONDS:
            return True
        stamp = schema_fingerprint(key)
        if stamp is not None and cached == stamp:
            self._checked_at[key] = now
            return True
        self._checked_at.pop(key, None)
        return False

    def remember(self, db_path: str) -> None:
        """Помечает схему этой базы проверенной.

        Отпечаток снимается в момент записи, а не берётся от вызывающего: если
        файл подменили прямо во время проверки, в кэш попадёт отпечаток нового
        файла и следующая проверка выполнится по нему заново.
        """
        key = os.path.abspath(db_path) if db_path else ""
        if not key:
            return
        stamp = schema_fingerprint(key)
        if stamp is not None:
            self._entries[key] = stamp
            self._checked_at[key] = time.monotonic()

    def forget(self, db_path: str) -> None:
        """Сбрасывает отметку: следующая проверка схемы выполнится заново."""
        key = os.path.abspath(db_path) if db_path else ""
        if key:
            self._entries.pop(key, None)
            self._checked_at.pop(key, None)
