"""Аренда единственного писателя общей базы.

SQLite на сетевой папке плохо переносит конкуренцию: пока одна копия
фиксирует транзакцию, остальные получают ``database is locked``. Ещё хуже,
если писатель завис посреди записи — блокировку держит файловый сервер, и
снять её может только сервер.

Поэтому результаты тестов больше не пишутся из каждой копии напрямую.
Копии складывают задания в общую папку ``<данные>/inbox``, а применяет их
ровно один процесс — владелец этой аренды. Аренда, как и ``write.lock``,
является временной: heartbeat обновляется каждые несколько секунд, а если
владелец исчез, через :data:`LEASE_TTL_SECONDS` её забирает следующая
копия. Так школа не остаётся без писателя, если учительский ПК выключили.

Модуль намеренно не бросает исключений наружу: файловые операции на SMB
могут зависнуть, и вызывающий код должен просто остаться в очереди.
"""

from __future__ import annotations

import atexit
import json
import os
import socket
import threading
import time
import uuid
from dataclasses import dataclass

from app.core import write_lock

#: Имя файла аренды в ``<данные>/locks``.
LOCK_FILENAME = "writer.lock"

#: Префикс heartbeat-файла владельца: ``whb.<token>``.
HEARTBEAT_PREFIX = "whb."

#: Префикс файла-пробы «текущее время сервера»: ``.wnow.<token>``.
PROBE_PREFIX = ".wnow."

#: Через сколько секунд молчания аренда считается брошенной.
LEASE_TTL_SECONDS = 30.0

#: Как часто владелец обновляет heartbeat.
HEARTBEAT_SECONDS = 5.0

#: Таймаут одной файловой операции с арендой. Сам захват идёт в фоне,
#: поэтому здесь можно подождать чуть дольше, чем в ``write.lock``.
IO_TIMEOUT_SECONDS = 2.0

#: Ограничение длины описания в файле аренды.
MAX_LABEL = 160


@dataclass(frozen=True)
class Holder:
    """Кто сейчас является писателем."""

    token: str
    computer_name: str
    username: str
    pid: int
    version: str = ""
    label: str = ""

    def display_name(self) -> str:
        name = self.computer_name or "неизвестный ПК"
        if self.username:
            name += f" / {self.username}"
        return name


_base_path = ""
_version = ""
_token = ""
_held = False
_lost = False
_last_ok = 0.0

_state_lock = threading.RLock()
_heartbeat_stop = threading.Event()
_heartbeat_thread: threading.Thread | None = None
_atexit_registered = False


def _computer_name() -> str:
    try:
        return socket.gethostname() or ""
    except Exception:  # noqa: BLE001 — имя компьютера не критично
        return ""


def _current_user() -> str:
    try:
        import getpass

        return getpass.getuser()
    except Exception:  # noqa: BLE001 — имя пользователя не критично
        return ""


def _new_token() -> str:
    host = _computer_name() or "pc"
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in host)[:32]
    return f"{safe}_{os.getpid()}_{uuid.uuid4().hex[:10]}"


def _locks_dir() -> str:
    return os.path.join(_base_path or "", write_lock.LOCK_DIRNAME)


def _lock_path() -> str:
    return os.path.join(_locks_dir(), LOCK_FILENAME)


def _heartbeat_path(token: str) -> str:
    return os.path.join(_locks_dir(), f"{HEARTBEAT_PREFIX}{token}")


def _probe_path() -> str:
    return os.path.join(_locks_dir(), f"{PROBE_PREFIX}{_token}")


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _server_now() -> float:
    """Текущее время по часам сервера (файл-проба в папке замков)."""
    try:
        with open(_probe_path(), "a", encoding="ascii") as stream:
            stream.write(".")
        value = _mtime(_probe_path())
        return value if value > 0 else time.time()
    except OSError:
        return time.time()


def _read_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _holder_from_data(data: dict) -> Holder | None:
    try:
        return Holder(
            token=str(data.get("token") or ""),
            computer_name=str(data.get("computer_name") or ""),
            username=str(data.get("username") or ""),
            pid=int(data.get("pid") or 0),
            version=str(data.get("version") or ""),
            label=str(data.get("label") or ""),
        )
    except (TypeError, ValueError):
        return None


def _read_holder() -> Holder | None:
    holder = _holder_from_data(_read_json(_lock_path()) or {})
    return holder if holder is not None and holder.token else None


_observed_token = ""
_observed_mtime = 0.0
_observed_at = 0.0


def _holder_age(holder: Holder) -> float:
    """Сколько секунд владелец не подавал признаков жизни (по серверу)."""
    global _observed_token, _observed_mtime, _observed_at
    lease_m = _mtime(_lock_path())
    beat_m = _mtime(_heartbeat_path(holder.token))
    last = max(lease_m, beat_m)
    if last <= 0:
        return LEASE_TTL_SECONDS + 1.0
    now_mono = time.monotonic()
    if holder.token == _observed_token:
        if last > _observed_mtime:
            # Владелец обновил heartbeat на сервере с прошлой проверки —
            # он точно жив, писать пробу .wnow.* на SMB не нужно.
            _observed_mtime = last
            _observed_at = now_mono
            return 0.0
        if (now_mono - _observed_at) < LEASE_TTL_SECONDS:
            return now_mono - _observed_at
    else:
        _observed_token = holder.token
        _observed_mtime = last
        _observed_at = now_mono
    return max(0.0, _server_now() - last)


def _payload() -> dict:
    return {
        "token": _token,
        "computer_name": _computer_name(),
        "username": _current_user(),
        "pid": os.getpid(),
        "version": _version,
        "started_at": time.time(),
        "label": "писатель базы",
    }


def _create_holder(path: str) -> bool:
    text = json.dumps(_payload(), ensure_ascii=False)
    try:
        # O_EXCL делает захват атомарным даже на SMB-шаре.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    except OSError:
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    except OSError:
        try:
            os.remove(path)
        except OSError:
            pass
        return False
    return True


def _steal_holder() -> bool:
    """Забирает просроченную аренду атомарной подменой файла.

    Удалять замок и создавать заново нельзя: два перехватчика могут
    удалить замок друг друга. ``os.replace`` оставляет ровно один файл,
    после чего проверяем, чей токен в нём оказался.
    """
    path = _lock_path()
    temporary = f"{path}.{_token}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(_payload(), stream, ensure_ascii=False)
        os.replace(temporary, path)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        return False
    # Даём возможному второму перехватчику проявиться.
    time.sleep(0.05)
    holder = _read_holder()
    return holder is not None and holder.token == _token


def _beat() -> bool:
    """Продлевает аренду. Возвращает ``True``, если файл удалось обновить."""
    if not _held:
        return False
    try:
        with open(_heartbeat_path(_token), "a", encoding="ascii") as stream:
            stream.write(".")
    except OSError:
        return False
    return True


def _heartbeat_loop() -> None:
    global _last_ok, _lost
    while not _heartbeat_stop.wait(HEARTBEAT_SECONDS):
        if _beat():
            _last_ok = time.monotonic()
            _lost = False
        elif _last_ok and (time.monotonic() - _last_ok) > LEASE_TTL_SECONDS:
            # Сеть пропала надолго: лучше уйти в очередь, чем считать себя
            # писателем, когда аренду уже мог забрать другой ПК.
            _lost = True


def _start_heartbeat() -> None:
    global _heartbeat_thread, _last_ok, _lost
    _heartbeat_stop.clear()
    _last_ok = time.monotonic()
    _lost = False
    if _heartbeat_thread is not None and _heartbeat_thread.is_alive():
        return
    _heartbeat_thread = threading.Thread(
        target=_heartbeat_loop, name="db-writer-heartbeat", daemon=True
    )
    _heartbeat_thread.start()


def configure(base_path: str, *, version: str = "") -> None:
    """Задаёт папку данных. Вызывается после чтения ``set.txt``."""
    global _base_path, _version, _token
    with _state_lock:
        _base_path = base_path or ""
        _version = version or _version
        if not _token:
            _token = _new_token()


def try_acquire() -> bool:
    """Пытается стать писателем. Возвращает ``True``, если аренда наша."""
    global _held, _lost, _last_ok
    with _state_lock:
        if _held and not _lost:
            if _beat():
                _last_ok = time.monotonic()
                return True
            if _last_ok and (time.monotonic() - _last_ok) <= LEASE_TTL_SECONDS:
                return True
            _held = False

        if not _base_path:
            return False
        try:
            os.makedirs(_locks_dir(), exist_ok=True)
        except OSError:
            return False

        holder = _read_holder()
        if holder is not None:
            age = _holder_age(holder)
            if age <= LEASE_TTL_SECONDS:
                return False
            if not _steal_holder():
                return False
        else:
            # Пустой или полузаписанный файл: смотрим только на его время.
            if _mtime(_lock_path()) > 0:
                age = max(0.0, _server_now() - _mtime(_lock_path()))
                if age <= LEASE_TTL_SECONDS:
                    return False
                if not _steal_holder():
                    return False
            elif not _create_holder(_lock_path()):
                return False

        # Проверяем, что в файле действительно наш токен: на SMB возможны
        # гонки двух перехватчиков, и второй не должен считать себя хозяином.
        current = _read_holder()
        if current is None or current.token != _token:
            return False

        _held = True
        _lost = False
        _last_ok = time.monotonic()
        _start_heartbeat()
        return True


def release() -> None:
    """Отпускает аренду, если она наша."""
    global _held, _lost
    with _state_lock:
        if not _held:
            return
        _held = False
        _lost = False
        _heartbeat_stop.set()
        try:
            os.remove(_heartbeat_path(_token))
        except OSError:
            pass
        holder = _read_holder()
        if holder is not None and holder.token == _token:
            try:
                os.remove(_lock_path())
            except OSError:
                pass
        try:
            os.remove(_probe_path())
        except OSError:
            pass


def is_writer() -> bool:
    """Является ли этот процесс текущим писателем."""
    if not _held or _lost:
        return False
    if _last_ok and (time.monotonic() - _last_ok) > LEASE_TTL_SECONDS:
        return False
    return True


def status() -> Holder | None:
    """Текущий владелец аренды для диагностики."""
    return _read_holder()


def cleanup_old(base_path: str, *, now: float | None = None) -> int:
    """Убирает heartbeat и пробы от давно закрытых запусков (старше суток).

    Аренды этого модуля никто не снимал при аварийном завершении, и в
    ``locks/`` копились сотни файлов ``whb.*`` и ``.wnow.*`` от всех
    компьютеров школы. Сами по себе они никому не мешают (живость аренды
    проверяется по времени, а не по наличию файла), но папка данных растёт
    без предела и путает диагностику «кто держит базу».
    """
    directory = os.path.join(base_path or "", write_lock.LOCK_DIRNAME)
    try:
        names = os.listdir(directory)
    except OSError:
        return 0
    moment = time.time() if now is None else now
    removed = 0
    for name in names:
        if not (name.startswith(HEARTBEAT_PREFIX) or name.startswith(PROBE_PREFIX)):
            continue
        path = os.path.join(directory, name)
        try:
            if moment - _mtime(path) <= 24 * 60 * 60:
                continue
            os.remove(path)
            removed += 1
        except OSError:
            continue
    return removed


def holder_age() -> float:
    """Сколько секунд владелец не подавал признаков жизни (0 — нет)."""
    holder = _read_holder()
    return _holder_age(holder) if holder is not None else 0.0


def _release_at_exit() -> None:
    try:
        release()
    except Exception:  # noqa: BLE001 — выход не должен срываться
        pass


def _register_atexit() -> None:
    global _atexit_registered
    if _atexit_registered:
        return
    _atexit_registered = True
    atexit.register(_release_at_exit)


_register_atexit()

__all__ = [
    "Holder",
    "LEASE_TTL_SECONDS",
    "cleanup_old",
    "configure",
    "holder_age",
    "is_writer",
    "release",
    "status",
    "try_acquire",
]
