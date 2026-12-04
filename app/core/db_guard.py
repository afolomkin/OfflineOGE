"""Защита общей базы от «вечной» блокировки и подсказки по её снятию.

На школьной сетевой папке SQLite иногда зависает внутри ``commit()``:
клиент держит монопольную блокировку ``database.db``, а все остальные
получают ``database is locked``. Операционная система снимает блокировку
только вместе с процессом-владельцем, поэтому одна зависшая копия
программы может остановить весь класс.

Модуль решает три задачи.

0. **Замок записи.** Перед первой пишущей инструкцией копия программы
   занимает файл-аренду ``locks/write.lock`` (см. :mod:`app.core.write_lock`).
   Если замок держит другая копия, транзакция не начинается вовсе:
   вызывающий получает ``DbBusy`` и уходит в очередь, вместо того чтобы
   ждать сетевую блокировку SQLite весь ``busy_timeout``.

1. **Сторож записи.** Все соединения ``sqlite3`` оборачиваются так, чтобы
   запоминать начало записи в базу. Фоновый поток следит за ними: долгая
   запись попадает в журнал сторожа, в журнал ошибок приложения и
   сообщается пользователю. Сначала сторож мягко вызывает ``interrupt()``
   и продолжает ждать. Если инструкция или ``commit`` стоят в сетевом
   вызове дольше :data:`COMMIT_HANG_EXIT_SECONDS`, процесс завершается:
   иначе дескриптор держит базу и никто не может писать. Журнал ведётся
   локально и копируется в ``<папка данных>/locks/watchdog_<ПК>.log``,
   чтобы причину зависания было видно с другого компьютера.

2. **Диагностика.** :func:`probe_lock` за короткое время проверяет, можно
   ли взять блокировку записи, и возвращает сведения о файлах базы. Это
   использует страница «Здоровье базы», чтобы показать, свободна ли база и
   какие копии программы, вероятно, зависли.

Законно долгую операцию оборачивают в :func:`long_operation` или в пару
:func:`begin_long_operation` / :func:`end_long_operation`: пока блок
активен, сторож не прерывает запрос и не показывает предупреждений.

Настройка (переменные окружения, читаются один раз при запуске):

``OFFLINEOGE_DB_WATCHDOG=0``
    Полностью отключить сторож (полезно при отладке).
``OFFLINEOGE_DB_WATCHDOG=log``
    Только писать предупреждения, не прерывать запрос и не показывать
    сообщений пользователю.
``OFFLINEOGE_DB_WATCHDOG_SECONDS=90``
    Через сколько секунд незавершённой записи считать её зависшей.

Модуль не меняет режим журнала и не трогает данные: он только читает
состояние базы и мягко сигналит о долгой записи.
"""

from __future__ import annotations

import os
import queue
import socket
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from app.core import write_lease, write_lock
from app.core.db_pool import sqlite_uri

#: Через сколько секунд запись считается зависшей.
DEFAULT_STUCK_SECONDS = 60.0

#: За сколько секунд до порога предупредить в журнале и в интерфейсе.
WARN_AFTER_SECONDS = 20.0

#: Минимальный интервал между повторными ``interrupt()`` одной отметки,
#: чтобы мягкое вмешательство не превращалось в поток прерываний.
INTERRUPT_RETRY_SECONDS = 30.0

#: Если письменная транзакция молчит (на соединении ничего не выполняется)
#: дольше этого времени — это клинч: пишем в журнал ошибок приложения.
CLINCH_SECONDS = 180.0

#: Через сколько секунд инструкция или ``commit``, которые всё ещё
#: выполняются, считаются намертво зависшими в сетевом вызове. Такой вызов
#: нельзя ни прервать, ни откатить: соединение держит базу эксклюзивно и
#: блокирует все копии программы, а ``interrupt()`` не помогает, потому что
#: поток стоит в ядре, а не в виртуальной машине SQLite. Единственный
#: способ отпустить базу — завершить процесс: ОС закроет дескриптор, а
#: незавершённый журнал SQLite откатит при следующем открытии.
#: Законно долгие операции исключены: они идут внутри ``long_operation``.
COMMIT_HANG_EXIT_SECONDS = 180.0

#: Код возврата при аварийном завершении зависшей записи.
HUNG_WRITE_EXIT_CODE = 9

#: Через сколько секунд молчащая операция внутри :func:`long_operation`
#: всё же оставляет тихую отметку в журнале сторожа.
LONG_OPERATION_NOTE_SECONDS = 600.0

#: Сколько ждать блокировку SQLite, когда замок записи уже наш (мс).
#: Живая копия в базу не лезет, поэтому долгое ожидание означает
#: осиротевшую сессию Samba: лучше быстро отказаться и уйти в очередь.
GATE_BUSY_TIMEOUT_MS = 2500.0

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
    #: Когда на этом соединении в последний раз начиналась или заканчивалась
    #: инструкция. Растущая пауза отличает зависание от долгого импорта:
    #: пока инструкции идут, вмешиваться нельзя.
    last_active: float = 0.0
    #: Момент последнего ``interrupt()``: повтор не чаще, чем раз в
    #: :data:`INTERRUPT_RETRY_SECONDS`.
    last_interrupt: float = 0.0
    #: Клинч уже записан в журнал ошибок — повторно не пишем.
    clinch_logged: bool = False
    #: Тихая отметка о долгой операции внутри :func:`long_operation`.
    long_logged: bool = False
    #: Сколько инструкций прямо сейчас выполняется на этом соединении.
    #: Пока счётчик больше нуля, отметка «живая», даже если ``BEGIN
    #: IMMEDIATE`` ещё ждёт блокировку и ``in_transaction`` равно False.
    active: int = 0


_marks: dict[int, _WriteMark] = {}
_marks_lock = threading.Lock()
_watchdog_thread: threading.Thread | None = None
_installed = False
_enabled = True
_intervene = True
_stuck_seconds = DEFAULT_STUCK_SECONDS
_real_connect = sqlite3.connect

#: Пока счётчик больше нуля, идёт :func:`long_operation` без привязки к
#: соединению: сторож не прерывает запрос и не показывает предупреждений.
_long_operations = 0
#: То же, но для конкретных соединений: ``id(connection) -> глубина``.
_long_connections: dict[int, int] = {}

#: Куда показывать сообщение пользователю: ``callback(title, message)``.
_notifier: Callable[[str, str], None] | None = None

#: Папка данных для общего журнала сторожа. Появляется после
#: :func:`set_lease_base`; до этого сторож пишет только локально.
_shared_log_base = ""

#: Очередь копии журнала на шаре. Запись в SMB может зависнуть надолго —
#: именно в той ситуации, которую сторож и расследует, поэтому сетевой
#: ввод-вывод выполняет отдельный daemon-поток, а не сам сторож.
_shared_log_queue: "queue.Queue[str]" = queue.Queue(maxsize=200)
_shared_log_thread: threading.Thread | None = None
_shared_log_thread_lock = threading.Lock()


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
# Журнал сторожа (локальный файл + копия на общей шаре)
# --------------------------------------------------------------------------- #
def log_path() -> str:
    """Путь к локальному журналу сторожа."""
    return os.path.join(tempfile.gettempdir(), _LOG_FILENAME)


def _shared_log_path() -> str:
    """Журнал на общей шаре: свой файл у каждого ПК, чтобы не мешали."""
    if not _shared_log_base:
        return ""
    directory = write_lock.locks_dir(_shared_log_base)
    host = socket.gethostname() or "pc"
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in host)[:32]
    return os.path.join(directory, f"watchdog_{safe}.log")


def _shared_log_worker() -> None:
    """Пишет строки на шару, не задерживая сторож при зависшем SMB."""
    while True:
        line = _shared_log_queue.get()
        try:
            shared = _shared_log_path()
            if not shared:
                continue
            # Файла ещё может не быть: журнал заводится при первом событии.
            try:
                size = os.path.getsize(shared)
            except OSError:
                size = 0
            if size >= 1_000_000:
                continue
            os.makedirs(os.path.dirname(shared), exist_ok=True)
            with open(shared, "a", encoding="utf-8") as stream:
                stream.write(line)
        except OSError:
            pass
        finally:
            _shared_log_queue.task_done()


def _queue_shared_log(line: str) -> None:
    """Ставит строку в очередь общей копии журнала."""
    global _shared_log_thread
    if not _shared_log_base:
        return
    with _shared_log_thread_lock:
        thread = _shared_log_thread
        if thread is None or not thread.is_alive():
            thread = threading.Thread(
                target=_shared_log_worker,
                name="db-watchdog-shared-log",
                daemon=True,
            )
            _shared_log_thread = thread
            thread.start()
    try:
        _shared_log_queue.put_nowait(line)
    except queue.Full:
        # Сеть зависла и очередь переполнилась: важнее не блокировать
        # сторож, чем сохранить каждую строку. Локальный журнал остаётся.
        pass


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
    # Копия на шаре: если ПК завис, администратор увидит причину с другого
    # компьютера, а не только в %TEMP% зависшей машины.
    _queue_shared_log(line)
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
    created = False
    with _marks_lock:
        current = _marks.get(key)
        if current is not None and current.connection is connection:
            # Отметка уже есть: транзакция идёт, либо её поставил
            # track_write до BEGIN IMMEDIATE. Замок записи уже наш,
            # второй раз его не занимаем.
            if not _in_transaction(connection):
                now = time.monotonic()
                current.started = now
                current.last_active = now
                current.label = _short_label(label)
                current.warned = False
                current.reported = False
                current.clinch_logged = False
                current.long_logged = False
        else:
            current = _WriteMark(
                connection=connection,
                label=_short_label(label),
                started=time.monotonic(),
            )
            current.last_active = current.started
            _marks[key] = current
            created = True
    if created:
        # Замок записи: пока его держит другая копия, транзакцию не начинаем.
        # Иначе SQLite сам встанет в ожидание сетевой блокировки на весь
        # busy_timeout, и урок «зависнет». Вызывающий получит DbBusy и уйдёт
        # в очередь (результат теста сохранится локально).
        if not _gate_acquire(connection, label):
            with _marks_lock:
                if _marks.get(key) is current:
                    del _marks[key]
            raise _busy_error()
        # Заявка «кто пишет» — вне замка: это запись файла на сетевой диск,
        # и держать на ней замок отметок нельзя.
        _lease_start(label)
    else:
        # Первая настоящая операция уточняет «BEGIN IMMEDIATE» в заявке.
        _lease_touch(label)
    return current


def _start_activity(mark: _WriteMark | None) -> None:
    if mark is None:
        return
    with _marks_lock:
        mark.active += 1
        mark.last_active = time.monotonic()


def _end_activity(mark: _WriteMark | None) -> None:
    if mark is None:
        return
    with _marks_lock:
        if mark.active > 0:
            mark.active -= 1
        mark.last_active = time.monotonic()


def _unmark(connection: sqlite3.Connection) -> None:
    key = id(connection)
    removed = False
    with _marks_lock:
        current = _marks.get(key)
        if current is not None and current.connection is connection:
            del _marks[key]
            removed = True
    if removed:
        _gate_release(connection)
        _lease_sync()


def _set_busy_timeout(connection: sqlite3.Connection, milliseconds: float) -> None:
    """Меняет ``busy_timeout`` соединения, не трогая данные."""
    try:
        connection.execute(f"PRAGMA busy_timeout = {int(milliseconds)}")
    except sqlite3.Error:
        pass


def _gate_acquire(connection: sqlite3.Connection, label: str) -> bool:
    """Занимает замок записи. Ошибка самого замка не должна мешать записи.

    Когда замок наш, ждать блокировку SQLite долго не нужно: живая копия
    в базу не лезет. Если же блокировка всё-таки висит, это осиротевшая
    сессия Samba — лучше отказаться за пару секунд и уйти в очередь, чем
    стоять весь ``busy_timeout``.
    """
    try:
        acquired = write_lock.acquire(label)
    except Exception:  # noqa: BLE001 — замок не важнее записи в базу
        return True
    if acquired and write_lock.is_enabled():
        previous = getattr(connection, "db_guard_timeout", None)
        if previous is not None:
            _set_busy_timeout(connection, GATE_BUSY_TIMEOUT_MS)
            try:
                connection.db_guard_gate_timeout = previous
            except Exception:  # noqa: BLE001 — атрибут не критичен
                pass
    return acquired


def _gate_release(connection: sqlite3.Connection | None = None) -> None:
    if connection is not None:
        previous = getattr(connection, "db_guard_gate_timeout", None)
        if previous is not None:
            try:
                del connection.db_guard_gate_timeout
            except Exception:  # noqa: BLE001 — атрибут не критичен
                pass
            _set_busy_timeout(connection, float(previous) * 1000.0)
    try:
        write_lock.release()
    except Exception:  # noqa: BLE001 — замок не важнее записи в базу
        pass


def _gate_sync(depth: int) -> None:
    try:
        write_lock.sync_depth(depth)
    except Exception:  # noqa: BLE001 — замок не важнее записи в базу
        pass


def _busy_error() -> Exception:
    """``DbBusy`` с именем того, кто держит замок: понятнее, чем «locked»."""
    from app.core.schema import DbBusy

    holder = ""
    try:
        holder = write_lock.describe_holder()
    except Exception:  # noqa: BLE001 — сообщение не должно падать
        pass
    detail = f" ({holder})" if holder else ""
    return DbBusy(
        "database is locked: запись в базу занята другой копией программы"
        f"{detail}. Повторите через пару секунд — запись уйдёт в очередь."
    )


def _lease_start(label: str) -> None:
    """Оставляет заявку «кто пишет» на время транзакции (см. write_lease)."""
    try:
        write_lease.start(label)
    except Exception:  # noqa: BLE001 — диагностика не должна мешать записи
        pass


def _lease_touch(label: str) -> None:
    """Уточняет операцию в уже открытой заявке."""
    try:
        write_lease.touch(label)
    except Exception:  # noqa: BLE001 — диагностика не должна мешать записи
        pass


def _lease_sync() -> None:
    """Приводит заявку к фактическому числу активных записей.

    Счётчик заявки растёт в :func:`_lease_start`, а снижается только здесь:
    по числу отметок сторожа. Так заявка не «зависает» навсегда, если
    сторож сам убрал устаревшую отметку (транзакция завершилась без
    ``commit``/``rollback`` на нашем пути).
    """
    with _marks_lock:
        depth = len(_marks)
    # Сначала приводим замок записи: отметки могли исчезнуть без
    # commit/rollback (сторож убрал устаревшую), и держать замок нельзя.
    _gate_sync(depth)
    try:
        write_lease.sync_depth(depth)
    except Exception:  # noqa: BLE001 — диагностика не должна мешать записи
        pass


def set_lease_base(base_path: str, *, version: str = "") -> None:
    """Указывает папку данных для заявок «кто пишет».

    Вызывается после чтения ``set.txt``: сторож ставится ещё до него и
    папки данных в этот момент не знает.
    """
    global _shared_log_base
    _shared_log_base = str(base_path or "")
    try:
        write_lease.configure(base_path, version=version)
        write_lock.configure(base_path, version=version)
    except Exception:  # noqa: BLE001 — диагностика не должна мешать запуску
        pass


def _in_transaction(connection: sqlite3.Connection) -> bool:
    """Безопасно читает ``in_transaction`` (в т. ч. из другого потока)."""
    try:
        return bool(connection.in_transaction)
    except sqlite3.Error:
        return False


def _mark_for(connection: sqlite3.Connection) -> _WriteMark | None:
    """Отметка записи для этого соединения (или ``None``)."""
    key = id(connection)
    with _marks_lock:
        current = _marks.get(key)
    if current is not None and current.connection is connection:
        return current
    return None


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
# Длительные операции и сообщения пользователю
# --------------------------------------------------------------------------- #
def _suppressed_locked(connection: sqlite3.Connection) -> bool:
    """Активен ли для соединения блок :func:`long_operation` (под ``_marks_lock``)."""
    return _long_operations > 0 or id(connection) in _long_connections


def begin_long_operation(
    label: str = "", *, connection: sqlite3.Connection | None = None
) -> None:
    """Объявляет начало законно долгой операции.

    Пока операция не завершена, сторож не прерывает запрос и не показывает
    предупреждений. Без ``connection`` подавление действует на все
    соединения процесса — так удобно оборачивать функции, которые сами
    открывают соединение внутри. С ``connection`` — только на указанное
    соединение.
    """
    global _long_operations
    with _marks_lock:
        if connection is None:
            _long_operations += 1
        else:
            key = id(connection)
            _long_connections[key] = _long_connections.get(key, 0) + 1
    if label:
        _log(f"длительная операция начата: {label}")


def end_long_operation(*, connection: sqlite3.Connection | None = None) -> None:
    """Завершает операцию, начатую :func:`begin_long_operation`."""
    global _long_operations
    with _marks_lock:
        if connection is None:
            if _long_operations > 0:
                _long_operations -= 1
        else:
            key = id(connection)
            depth = _long_connections.get(key, 0)
            if depth <= 1:
                _long_connections.pop(key, None)
            else:
                _long_connections[key] = depth - 1


@contextmanager
def long_operation(label: str, *, connection: sqlite3.Connection | None = None):
    """Область законно долгой операции: импорт учеников, сохранение списка.

    Пока блок активен, сторож не вызывает ``interrupt()`` и не показывает
    предупреждений, чтобы не оборвать полезную работу. По завершении (в том
    числе при исключении) защита возвращается.

    Пример::

        with db_guard.long_operation("импорт учеников"):
            import_students(path)
    """
    begin_long_operation(label, connection=connection)
    try:
        yield
    finally:
        end_long_operation(connection=connection)


def is_long_operation_active() -> bool:
    """Идёт ли сейчас хотя бы одна операция внутри :func:`long_operation`."""
    with _marks_lock:
        return _long_operations > 0 or bool(_long_connections)


def set_notifier(callback: Callable[[str, str], None] | None) -> None:
    """Регистрирует показ сообщения пользователю: ``callback(title, message)``.

    Callback вызывается из фонового потока сторожа, поэтому он сам должен
    перекладывать показ в поток интерфейса. ``None`` отключает показ.
    """
    global _notifier
    _notifier = callback


def _notify_user(title: str, message: str) -> None:
    """Пишет сообщение в журнал ошибок и передаёт его в интерфейс."""
    try:
        from app.core import error_log

        error_log.write(f"{title}: {message}")
    except Exception:  # noqa: BLE001 — журнал не должен мешать сторожу
        pass
    callback = _notifier
    if callback is None:
        return
    try:
        callback(title, message)
    except Exception:  # noqa: BLE001 — чужой callback не должен ронять поток
        pass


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
        # Пока commit не вернулся, соединение ещё держит блокировку SQLite —
        # даже если in_transaction уже стало False (SQLite сбрасывает
        # autocommit раньше, чем допишет страницы и журнал на шаре). Отметка
        # должна оставаться «живой»: иначе сторож снимет её и отпустит
        # write.lock ровно в тот момент, когда база заблокирована на самом
        # деле, и остальные копии получат database is locked.
        mark = _mark_for(self)
        _start_activity(mark)
        try:
            super().commit()
        finally:
            _end_activity(mark)
        # При ошибке отметку не снимаем: транзакция могла остаться открытой,
        # и сторож должен иметь возможность её заметить.
        _unmark(self)

    def rollback(self):
        # rollback тоже может ждать диск/сеть, пока в журнале есть страницы.
        mark = _mark_for(self)
        _start_activity(mark)
        try:
            super().rollback()
        finally:
            _end_activity(mark)
        _unmark(self)

    def close(self):
        # close() неявно откатывает открытую транзакцию, поэтому тоже
        # считается работой с базой, пока не вернулся.
        mark = _mark_for(self)
        _start_activity(mark)
        try:
            super().close()
        finally:
            _end_activity(mark)
            _unmark(self)


def _guarded_connect(*args, **kwargs):
    """``sqlite3.connect`` с фабрикой отслеживаемых соединений."""
    if "factory" not in kwargs:
        kwargs["factory"] = _TrackedConnection
    connection = _real_connect(*args, **kwargs)
    # Запоминаем штатный таймаут: пока держим замок записи, он временно
    # сокращается, а после commit/rollback возвращается прежний.
    try:
        connection.db_guard_timeout = float(kwargs.get("timeout", 5.0))
    except Exception:  # noqa: BLE001 — атрибут не критичен
        pass
    return connection


# --------------------------------------------------------------------------- #
# Фоновый сторож
# --------------------------------------------------------------------------- #
def _watchdog_loop(
    stuck_seconds: float, warn_seconds: float, intervene: bool
) -> None:
    """Сторож не должен умирать: сбой итерации — запись и продолжение."""
    while True:
        try:
            _watchdog_tick(stuck_seconds, warn_seconds, intervene)
        except Exception as exc:  # noqa: BLE001 — работа важнее диагностики
            _log(f"сбой сторожа: {exc!r} — продолжаю работу")
            time.sleep(1.0)


def _watchdog_tick(
    stuck_seconds: float, warn_seconds: float, intervene: bool
) -> None:
    time.sleep(1.0)
    now = time.monotonic()
    warnings: list[tuple[_WriteMark, float]] = []
    stuck: list[tuple[_WriteMark, float]] = []
    clinches: list[tuple[_WriteMark, float]] = []
    long_notes: list[tuple[_WriteMark, float]] = []
    interrupts: list[tuple[_WriteMark, float]] = []
    exits: list[tuple[_WriteMark, float]] = []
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
            if _suppressed_locked(mark.connection):
                # Идёт long_operation: работу не прерываем и не
                # предупреждаем. Совсем долгая пауза всё же оставит
                # тихий след в журнале сторожа.
                if (
                    age >= LONG_OPERATION_NOTE_SECONDS
                    and not mark.long_logged
                ):
                    mark.long_logged = True
                    long_notes.append((mark, age))
                continue
            idle = now - mark.last_active
            busy = mark.active > 0
            if busy and idle >= COMMIT_HANG_EXIT_SECONDS:
                # Инструкция или commit выполняются, но на соединении
                # давно ничего не менялось: поток стоит в сетевом
                # вызове, база захвачена эксклюзивно и никого не
                # пускает. Прервать такой вызов нельзя — остаётся
                # завершить процесс и отпустить дескриптор.
                exits.append((mark, idle))
                continue
            if not busy and idle >= COMMIT_HANG_EXIT_SECONDS:
                # Инструкция уже не выполняется, но отметка записи не
                # снята 180 с: поток висит в commit()/rollback() или в
                # сетевом вызове вокруг них. ``interrupt()`` такой вызов
                # не будит, а открытая транзакция держит базу. Это тот же
                # клинч, что и выше, поэтому завершаемся так же.
                exits.append((mark, idle))
                continue
            if age >= warn_seconds and not mark.warned:
                mark.warned = True
                warnings.append((mark, age))
            if age >= stuck_seconds and not mark.reported:
                mark.reported = True
                stuck.append((mark, age))
            if idle >= CLINCH_SECONDS and not mark.clinch_logged:
                mark.clinch_logged = True
                clinches.append((mark, age))
            # Мягкое вмешательство — только когда на соединении давно
            # ничего не выполняется: активный долгий запрос не трогаем,
            # а зависший commit (active == 0) видно по растущей паузе.
            if (
                not busy
                and idle >= warn_seconds
                and age >= stuck_seconds
                and now - mark.last_interrupt >= INTERRUPT_RETRY_SECONDS
            ):
                mark.last_interrupt = now
                interrupts.append((mark, age))
    if exits and intervene:
        # Последняя мера. Сначала снимаем заявки, чтобы другие копии
        # не ждали TTL, затем завершаем процесс: ОС закроет дескриптор
        # базы, и сервер отпустит её блокировку.
        for mark, idle_seconds in exits:
            _log(
                f"запись не двигается {idle_seconds:.0f} с — завершаю "
                f"программу, чтобы отпустить базу: {mark.label}"
            )
        try:
            write_lock.sync_depth(0)
        except Exception:  # noqa: BLE001 — завершаемся в любом случае
            pass
        try:
            write_lease.sync_depth(0)
        except Exception:  # noqa: BLE001 — завершаемся в любом случае
            pass
        try:
            print("[db_watchdog] аварийное завершение из-за зависшей записи")
        except Exception:  # noqa: BLE001
            pass
        os._exit(HUNG_WRITE_EXIT_CODE)
    # Отметки могли исчезнуть (завершённые или устаревшие): держим
    # заявку «кто пишет» в согласии с их фактическим числом.
    _lease_sync()
    # Журнал, сообщения и interrupt — вне блокировки, чтобы не
    # задерживать завершающие commit/rollback из рабочих потоков.
    for mark, age in warnings:
        _log(f"запись длится {age:.0f} с: {mark.label}")
    for mark, age in long_notes:
        _log(f"длительная операция всё ещё идёт {age:.0f} с: {mark.label}")
    for mark, age in stuck:
        _log(
            f"ЗАВИСЛА запись {age:.0f} с: {mark.label}. "
            f"Если она не очнётся за {COMMIT_HANG_EXIT_SECONDS:.0f} с, "
            "программа завершится, чтобы отпустить базу."
        )
    for mark, age in clinches:
        _log(f"клинч: письменная транзакция молчит {age:.0f} с: {mark.label}")
    if not intervene:
        # Режим «только журнал»: интерфейс не беспокоим и запрос не рвём.
        return
    for mark, age in warnings:
        _notify_user(
            "Долгая запись в базу",
            f"Операция «{mark.label}» выполняется {age:.0f} с. "
            "Программа продолжает ждать.",
        )
    for mark, age in stuck:
        _notify_user(
            "Запись в базу зависла",
            f"Операция «{mark.label}» не завершается {age:.0f} с. "
            "Если базу удерживает другая копия программы, закройте её "
            "или перезагрузите тот компьютер. Если не отпустит — через "
            f"{COMMIT_HANG_EXIT_SECONDS:.0f} с программа закроется сама, "
            "чтобы не блокировать базу.",
        )
    for mark, age in clinches:
        _notify_user(
            "База, похоже, удерживается",
            f"Письменная транзакция не двигается {age:.0f} с: "
            f"«{mark.label}». Сохраните работу и проверьте «Здоровье "
            "базы»: если запись не очнётся, программа закроется сама.",
        )
    for mark, age in interrupts:
        try:
            mark.connection.interrupt()
        except sqlite3.Error:
            pass
        _log(f"мягко прерываю запись {age:.0f} с: {mark.label}")


def install(
    *,
    stuck_seconds: float | None = None,
    notifier: Callable[[str, str], None] | None = None,
) -> None:
    """Ставит обёртку на ``sqlite3.connect`` и запускает сторож.

    Вызывать как можно раньше — до первого соединения с базой.
    Повторный вызов ничего не делает. ``notifier`` — функция показа
    сообщений пользователю (см. :func:`set_notifier`).
    """
    global _installed, _enabled, _intervene, _stuck_seconds
    global _watchdog_thread
    if _installed:
        return
    _installed = True

    # Папка данных может быть уже известна (set.txt): заявки «кто пишет»
    # нужны и на старте, до чтения настроек в main_qt.
    try:
        from app.core.app_paths import read_set_txt

        folder = read_set_txt()
        if folder:
            set_lease_base(folder)
    except Exception:  # noqa: BLE001 — диагностика не должна мешать запуску
        pass

    if notifier is not None:
        set_notifier(notifier)

    raw_mode = os.environ.get("OFFLINEOGE_DB_WATCHDOG", "").strip().lower()
    if raw_mode in ("0", "off", "false", "no", "none"):
        _enabled = False
        _log("сторож отключён переменной OFFLINEOGE_DB_WATCHDOG")
        return
    _intervene = raw_mode != "log"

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
        args=(_stuck_seconds, min(WARN_AFTER_SECONDS, _stuck_seconds / 2), _intervene),
        name="db-watchdog",
        daemon=True,
    )
    _watchdog_thread.start()
    mode = "мягкое вмешательство" if _intervene else "только журнал"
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


def _probe_write(database: str, *, timeout: float) -> tuple[bool, str]:
    """Одна короткая попытка записи. ``(True, "")`` — база свободна.

    Нужна, когда файл-замок ``write.lock`` занят: сам по себе он ничего не
    доказывает. Если ``BEGIN IMMEDIATE`` проходит, живого писателя нет, а
    замок остался от убитой копии или от smbd на сервере.
    """
    connection = None
    wait = max(0.05, float(timeout))
    try:
        connection = _real_connect(database, timeout=wait)
        connection.execute("PRAGMA busy_timeout = %d" % int(wait * 1000))
        connection.execute("BEGIN IMMEDIATE")
        connection.rollback()
        return True, ""
    except sqlite3.Error as exc:
        return False, str(exc)
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass


def probe_lock(
    base_path: str, *, timeout: float = 1.5, write: bool = True
) -> LockStatus:
    """Проверяет, можно ли сейчас взять блокировку записи.

    Открывает отдельное соединение, делает ``BEGIN IMMEDIATE`` и сразу
    ``ROLLBACK``. Это не меняет данные, но честно показывает, свободна ли
    база для записи. Никогда не бросает исключений.

    ``write=False`` — проба только на чтение (``SELECT`` из
    ``sqlite_master``): блокировку записи она не берёт. Так проверяют базу
    при старте ученических копий: десятки компьютеров, одновременно взявшие
    ``BEGIN IMMEDIATE`` «для проверки», сами блокируют друг друга и
    переводят приложение в безопасный режим. Читатель упирается только в
    зависший ``commit`` (монопольная блокировка), а это и есть «база занята».

    Живой замок записи — не приговор: соседняя копия может завершать обычную
    короткую транзакцию. Поэтому в пределах ``timeout`` проба ждёт, пока
    замок исчезнет, и только потом сообщает о занятости. Иначе одновременный
    старт нескольких компьютеров давал ложную полосу «база занята».
    """
    database = os.path.join(base_path or "", "database.db")
    journal = database + "-journal"
    modified, size = _file_info(database)
    journal_modified, _ = _file_info(journal)
    started = time.monotonic()
    deadline = started + max(0.1, float(timeout))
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

    # Замок записи знает владельца. Если его держит живая копия, даём ей
    # короткое время завершить транзакцию, не трогая SQLite: иначе проба
    # мгновенно объявляет базу занятой и включает безопасный режим.
    try:
        gate = write_lock.status(base_path)
    except Exception:  # noqa: BLE001 — диагностика не должна падать
        gate = None
    if gate is not None and gate.locked:
        if not gate.stale:
            lock_path = os.path.join(
                write_lock.locks_dir(base_path), write_lock.LOCK_FILENAME
            )
            while time.monotonic() < deadline:
                if not os.path.exists(lock_path):
                    break
                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
            try:
                gate = write_lock.status(base_path)
            except Exception:  # noqa: BLE001 — диагностика не должна падать
                gate = None
        if gate is not None and gate.locked:
            # Файл-замок мог остаться от убитой копии или от smbd на
            # сервере: в этом случае он держит всех в безопасном режиме,
            # хотя база свободна. Проверяем саму базу, а не только файл.
            writable, message = _probe_write(
                database,
                timeout=max(0.1, min(0.5, deadline - time.monotonic())),
            )
            if writable:
                write_lock.clear_stale(base_path, gate.holder)
            else:
                holder_text = write_lock.describe_holder(gate)
                return LockStatus(
                    locked=True,
                    waited=time.monotonic() - started,
                    error=(
                        f"пишет {holder_text}"
                        if holder_text
                        else (message or "база занята записью")
                    ),
                    database_modified=modified,
                    journal_exists=os.path.exists(journal),
                    journal_modified=journal_modified,
                    database_size=size,
                )

    remaining = max(0.1, deadline - time.monotonic())
    connection = None
    try:
        connection = _real_connect(database, timeout=remaining)
        connection.execute("PRAGMA busy_timeout = %d" % int(remaining * 1000))
        if write:
            connection.execute("BEGIN IMMEDIATE")
            connection.rollback()
        else:
            connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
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
                sqlite_uri(database), uri=True, timeout=0.5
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
    "CLINCH_SECONDS",
    "DEFAULT_STUCK_SECONDS",
    "INTERRUPT_RETRY_SECONDS",
    "LockStatus",
    "active_writes",
    "begin_long_operation",
    "end_long_operation",
    "install",
    "is_installed",
    "is_long_operation_active",
    "log_path",
    "long_operation",
    "probe_lock",
    "recent_events",
    "set_lease_base",
    "set_notifier",
    "stuck_seconds",
    "track_write",
]
