"""Кто прямо сейчас пишет в общую базу: заявки пишущих копий.

SQLite на сетевой папке держит блокировку записи на стороне файлового
сервера. Если компьютер, который начал запись, завис или пропал из сети,
сервер продолжает держать блокировку за его сессией, а остальные копии
получают «database is locked». С клиента узнать, чья это блокировка,
нельзя: SMB не отдаёт список владельцев байтовых диапазонов.

Поэтому копия программы сама оставляет заявку: перед записью кладёт в
общую папку ``writers/<instance>.json`` запись «кто, что и когда пишет»,
обновляет её heartbeat каждые :data:`HEARTBEAT_SECONDS` секунд и убирает
через :data:`IDLE_GRACE_SECONDS` секунд после ``commit``/``rollback``.
Если компьютер завис посреди записи, файл остаётся с замороженным временем
обновления — по нему страница «Здоровье базы» и показывает вероятного
держателя блокировки.

Файлы отдельные на каждый запуск программы, а не один общий: две копии,
пишущие одновременно, не затирают заявки друг друга, и видно всю очередь.

Запись заявки никогда не мешает самой записи в базу: любые ошибки сети
глушатся, а сама заявка не входит в транзакцию SQLite.
"""

from __future__ import annotations

import atexit
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass

#: Подпапка папки данных, куда складываются заявки.
WRITERS_DIRNAME = "writers"

#: Как часто обновлять время в заявке, пока идёт запись.
HEARTBEAT_SECONDS = 10.0

#: Сколько секунд держать заявку после последней записи. Это сглаживает
#: пачку коротких записей: файл не создаётся и не удаляется на каждый
#: INSERT, а исчезает через пару секунд после последнего.
IDLE_GRACE_SECONDS = 2.0

#: Если заявка обновлялась совсем недавно, новую пачку записей можно не
#: переписывать: файл ещё свежий и уже показывает этого же писателя.
LEASE_REUSE_SECONDS = 1.5

#: После какого молчания заявку считаем зависшей.
STALE_AFTER_SECONDS = 45.0

#: Через сколько суток заявку можно удалять: это мусор от старых запусков.
KEEP_AFTER_SECONDS = 24 * 60 * 60

#: Полузаписанные файлы (``.json.tmp``) убираем раньше: они никому не нужны.
TEMP_SUFFIX = ".json.tmp"
TEMP_KEEP_AFTER_SECONDS = 6 * 60 * 60

#: Ограничение длины описания операции: длинный SQL в списке не читается.
MAX_LABEL = 200


@dataclass(frozen=True)
class WriterEntry:
    """Одна заявка на запись из общей папки."""

    instance_id: str
    computer_name: str
    username: str
    pid: int
    label: str
    started_at: float
    updated_at: float
    version: str = ""
    #: Время изменения файла по часам сервера (не клиента).
    heartbeat_at: float = 0.0

    @property
    def last_seen(self) -> float:
        """Последний признак жизни заявки: файл сервера важнее часов клиента."""
        return self.heartbeat_at or self.updated_at

    @property
    def duration(self) -> float:
        """Сколько уже длится операция (по часам того же клиента, без сдвига)."""
        if not self.started_at or not self.updated_at:
            return 0.0
        return max(0.0, self.updated_at - self.started_at)

    def age(self, now: float | None = None) -> float:
        moment = time.time() if now is None else now
        return max(0.0, moment - self.last_seen)

    def stale(self, now: float | None = None) -> bool:
        return self.age(now) > STALE_AFTER_SECONDS

    def display_name(self) -> str:
        name = self.computer_name or "неизвестный ПК"
        if self.username:
            name += f" / {self.username}"
        return name


def writers_dir(base_path: str) -> str:
    return os.path.join(base_path, WRITERS_DIRNAME)


def new_instance_id() -> str:
    """Идентификатор запуска для имени файла (латиница, цифры, ``-``/``_``)."""
    import socket

    host = socket.gethostname() or "pc"
    safe_host = "".join(
        char if char.isalnum() or char in "-_" else "_" for char in host
    )[:40]
    return f"{safe_host}_{os.getpid()}_{uuid.uuid4().hex[:8]}"


def _current_user() -> str:
    try:
        import getpass

        return getpass.getuser()
    except Exception:  # noqa: BLE001 — имя пользователя не критично
        return ""


def _computer_name() -> str:
    try:
        import socket

        return socket.gethostname() or ""
    except Exception:  # noqa: BLE001 — имя компьютера не критично
        return ""


def _short_label(label: str) -> str:
    text = " ".join(str(label or "").split())
    return text if len(text) <= MAX_LABEL else text[: MAX_LABEL - 1] + "…"


def _is_transaction_label(text: str) -> bool:
    """Служебное слово транзакции, а не полезная операция."""
    upper = str(text or "").strip().upper()
    return upper.startswith(("BEGIN", "COMMIT", "END", "ROLLBACK"))


class WriterLease:
    """Заявка текущего процесса: одна на запуск, живёт до закрытия программы."""

    def __init__(
        self,
        base_path: str,
        *,
        instance_id: str = "",
        version: str = "",
    ) -> None:
        self.base_path = base_path
        self.instance_id = instance_id or new_instance_id()
        self.version = version
        self._lock = threading.Lock()
        self._depth = 0
        self._label = ""
        self._started = 0.0
        self._wrote_at = 0.0
        self._file_exists = False
        self._idle_deadline: float | None = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._loop, name="db-write-lease", daemon=True
        )
        self._thread.start()

    # ------------------------------------------------------------------ файл
    def path(self) -> str:
        return os.path.join(
            writers_dir(self.base_path), f"{self.instance_id}.json"
        )

    def _payload(self) -> dict:
        return {
            "instance_id": self.instance_id,
            "computer_name": _computer_name(),
            "username": _current_user(),
            "pid": os.getpid(),
            "label": self._label,
            "started_at": self._started,
            "updated_at": time.time(),
            "version": self.version,
        }

    def _write(self) -> None:
        """Атомарно кладёт заявку. Ошибки сети глушим: диагностика не важнее записи."""
        path = self.path()
        temporary = path + ".tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(temporary, "w", encoding="utf-8") as stream:
                json.dump(self._payload(), stream, ensure_ascii=False)
            os.replace(temporary, path)
            self._wrote_at = time.monotonic()
            self._file_exists = True
        except OSError:
            try:
                os.remove(temporary)
            except OSError:
                pass

    def _remove(self) -> None:
        try:
            os.remove(self.path())
            self._file_exists = False
        except OSError:
            pass

    # --------------------------------------------------------------- таймер
    def _loop(self) -> None:
        """Обновляет заявку, пока идёт запись, и убирает её после паузы."""
        while not self._stop.is_set():
            with self._lock:
                active = self._depth > 0
                deadline = self._idle_deadline
            if active:
                if time.monotonic() - self._wrote_at >= HEARTBEAT_SECONDS:
                    self._write()
                self._wake.wait(HEARTBEAT_SECONDS)
                self._wake.clear()
                continue
            if deadline is None:
                self._wake.wait(HEARTBEAT_SECONDS)
                self._wake.clear()
                continue
            remaining = deadline - time.monotonic()
            if remaining > 0:
                self._wake.wait(remaining)
                self._wake.clear()
                continue
            # Пауза выдержана: записи больше нет — заявку можно убрать.
            with self._lock:
                if self._depth > 0:
                    continue
                self._idle_deadline = None
            self._remove()

    # ----------------------------------------------------------------- API
    def start(self, label: str = "") -> None:
        """Отмечает начало записи. Первую заявку пишет сразу, не откладывая."""
        text = _short_label(label)
        with self._lock:
            first = self._depth == 0
            if first:
                self._started = time.time()
                self._idle_deadline = None
                self._label = text
            elif _is_transaction_label(self._label) and not _is_transaction_label(text):
                # «BEGIN IMMEDIATE» заменится первой настоящей операцией:
                # в диагностике нужен INSERT/UPDATE, а не служебное слово.
                self._label = text
                self._wrote_at = 0.0
            self._depth += 1
        if first:
            # Первую заявку пишем сразу, не откладывая: ~5-20 мс на сетевой
            # папке. Но если файл только что обновлялся, он ещё свежий —
            # в цикле коротких записей переписывать его на каждый INSERT
            # незачем, время обновит фоновый поток.
            fresh = self._file_exists and (
                time.monotonic() - self._wrote_at <= LEASE_REUSE_SECONDS
            )
            if not fresh:
                self._write()
        self._wake.set()

    def stop(self) -> None:
        """Отмечает завершение записи; заявка исчезнет после короткой паузы."""
        with self._lock:
            if self._depth > 0:
                self._depth -= 1
            if self._depth == 0:
                self._idle_deadline = time.monotonic() + IDLE_GRACE_SECONDS
        self._wake.set()

    def touch(self, label: str) -> None:
        """Уточняет операцию, не меняя счётчик записей.

        Вызывается на каждом операторе транзакции: первая настоящая
        операция заменяет служебное «BEGIN IMMEDIATE» в заявке.
        """
        text = _short_label(label)
        changed = False
        with self._lock:
            if self._depth <= 0:
                return
            if _is_transaction_label(self._label) and not _is_transaction_label(text):
                self._label = text
                self._wrote_at = 0.0
                changed = True
        if changed:
            self._wake.set()

    def sync_depth(self, count: int) -> None:
        """Приводит счётчик к числу реально активных записей (только вниз).

        Счётчик растёт в :meth:`start`, а снижается здесь — по фактическому
        числу отметок сторожа. Так заявка не остаётся «висеть» навсегда,
        если сторож убрал устаревшую отметку сам.
        """
        with self._lock:
            if count >= self._depth:
                return
            self._depth = max(0, count)
            if self._depth == 0:
                self._idle_deadline = time.monotonic() + IDLE_GRACE_SECONDS
        self._wake.set()

    def close(self) -> None:
        """Завершает поток и убирает заявку (при выходе из программы)."""
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            # Даём потоку закончить текущую запись, иначе файл появится
            # уже после удаления.
            self._thread.join(0.5)
        self._remove()


# --------------------------------------------------------------------------- #
# Одна заявка на процесс
# --------------------------------------------------------------------------- #
_lease: WriterLease | None = None
_lease_lock = threading.Lock()
_atexit_registered = False


def _atexit_cleanup() -> None:
    """Убирает заявку при штатном выходе, не задерживая закрытие программы.

    Удаление — сетевая операция: если папка уже недоступна, она может
    висеть десятки секунд. Поэтому уборка идёт в отдельном потоке, а
    ждём её недолго. При аварийном завершении заявка останется — это и
    нужно: время в ней замрёт, и админка покажет вероятного держателя.
    """
    lease = _lease
    if lease is None:
        return
    worker = threading.Thread(
        target=lease.close, name="db-write-lease-exit", daemon=True
    )
    worker.start()
    worker.join(1.5)


def configure(
    base_path: str,
    *,
    version: str = "",
    instance_id: str = "",
) -> WriterLease | None:
    """Включает заявки для папки данных. Повторный вызов с тем же путём — no-op."""
    global _lease, _atexit_registered
    path = os.path.abspath(base_path) if base_path else ""
    if not path:
        return _lease
    with _lease_lock:
        if _lease is not None and _lease.base_path == path:
            if version:
                _lease.version = version
            return _lease
        if _lease is not None:
            _lease.close()
        _lease = WriterLease(path, instance_id=instance_id, version=version)
        if not _atexit_registered:
            _atexit_registered = True
            atexit.register(_atexit_cleanup)
    return _lease


def reset() -> None:
    """Выключает заявки (выход из программы или смена папки данных)."""
    global _lease
    with _lease_lock:
        if _lease is not None:
            _lease.close()
        _lease = None


def start(label: str = "") -> None:
    """Начало записи. Без :func:`configure` ничего не делает."""
    lease = _lease
    if lease is not None:
        lease.start(label)


def stop() -> None:
    """Конец записи."""
    lease = _lease
    if lease is not None:
        lease.stop()


def touch(label: str = "") -> None:
    """Уточняет операцию текущей записи (см. :meth:`WriterLease.touch`)."""
    lease = _lease
    if lease is not None:
        lease.touch(label)


def sync_depth(count: int) -> None:
    """Приводит счётчик заявки к числу реально активных записей."""
    lease = _lease
    if lease is not None:
        lease.sync_depth(count)


def current() -> WriterLease | None:
    return _lease


# --------------------------------------------------------------------------- #
# Чтение заявок (для админки и tools/db_lock_status.py)
# --------------------------------------------------------------------------- #
def _entry_from_data(data: dict) -> WriterEntry | None:
    try:
        return WriterEntry(
            instance_id=str(data.get("instance_id") or ""),
            computer_name=str(data.get("computer_name") or ""),
            username=str(data.get("username") or ""),
            pid=int(data.get("pid") or 0),
            label=str(data.get("label") or ""),
            started_at=float(data.get("started_at") or 0),
            updated_at=float(data.get("updated_at") or 0),
            version=str(data.get("version") or ""),
        )
    except (TypeError, ValueError):
        return None


def read_entries(
    base_path: str,
    *,
    now: float | None = None,
    include_old: bool = False,
) -> list[WriterEntry]:
    """Заявки из папки данных, свежие сверху.

    ``include_old`` оставлен для диагностики: по умолчанию мусор старше
    :data:`KEEP_AFTER_SECONDS` не показывается.
    """
    if not base_path:
        return []
    directory = writers_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return []

    moment = time.time() if now is None else now
    entries: list[WriterEntry] = []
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
            entry = WriterEntry(
                instance_id=entry.instance_id,
                computer_name=entry.computer_name,
                username=entry.username,
                pid=entry.pid,
                label=entry.label,
                started_at=entry.started_at,
                updated_at=entry.updated_at,
                version=entry.version,
                heartbeat_at=heartbeat_at,
            )
        if not include_old and entry.age(moment) > KEEP_AFTER_SECONDS:
            continue
        entries.append(entry)

    entries.sort(key=lambda item: item.last_seen, reverse=True)
    return entries


def cleanup_old(base_path: str, *, now: float | None = None) -> int:
    """Удаляет заявки и полузаписанные файлы, которым больше суток."""
    if not base_path:
        return 0
    directory = writers_dir(base_path)
    try:
        names = os.listdir(directory)
    except OSError:
        return 0

    moment = time.time() if now is None else now
    removed = 0
    for name in names:
        if name.endswith(TEMP_SUFFIX):
            limit = TEMP_KEEP_AFTER_SECONDS
        elif name.endswith(".json"):
            limit = KEEP_AFTER_SECONDS
        else:
            continue
        path = os.path.join(directory, name)
        try:
            if moment - os.path.getmtime(path) <= limit:
                continue
            os.remove(path)
            removed += 1
        except OSError:
            continue
    return removed


__all__ = [
    "KEEP_AFTER_SECONDS",
    "STALE_AFTER_SECONDS",
    "WriterEntry",
    "WriterLease",
    "cleanup_old",
    "configure",
    "current",
    "new_instance_id",
    "read_entries",
    "reset",
    "start",
    "stop",
    "sync_depth",
    "touch",
    "writers_dir",
]
