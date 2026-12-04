"""Замок записи в общую базу: пишет одна копия программы, остальные ждут.

SQLite на сетевой папке держит блокировку записи на стороне файлового
сервера. Пока один компьютер фиксирует транзакцию, остальные получают
``database is locked``; если писатель пропал из сети, блокировку за его
сессией продолжает держать сервер. Клиент не может ни узнать владельца
блокировки, ни снять её.

Поэтому копии программы договариваются сами: перед записью занимают
файл-замок ``locks/write.lock`` в папке данных, а после ``commit`` /
``rollback`` отпускают его. Замок — это **аренда**: в файле лежит токен
процесса, рядом обновляется heartbeat. Если владелец исчез, его аренда
истекает через :data:`LEASE_TTL_SECONDS` секунд, и замок забирает
следующий желающий.

Что важно для школьной сети:

* **Возраст аренды считается по часам сервера.** Часы на компьютерах
  бывают сбиты, поэтому и время замка, и «сейчас» берутся из времени
  изменения файлов на шаре, а не из ``time.time()`` клиента.
* **Захват атомарен:** ``O_CREAT | O_EXCL`` на Samba — это создание
  файла «только если его нет». Гонки «проверил — создал» не будет.
* **Перехват просроченной аренды** идёт через ``os.replace`` и повторную
  проверку токена. Два одновременных перехватчика не опасны: SQLite всё
  равно сериализует записи, а вторая копия получит ``locked`` и уйдёт в
  очередь результатов.
* **Сеть может «моргнуть».** Любая файловая операция выполняется в
  отдельном потоке с таймаутом :data:`IO_TIMEOUT_SECONDS`; зависший
  вызов не блокирует урок, а считается «замок занят».
* **Сбой не оставляет вечный замок.** Если процесс умер, heartbeat
  перестал обновляться, аренда истекает и её забирает другой компьютер.

Модуль не бросает исключений наружу: :func:`acquire` возвращает ``True``
или ``False``, а решение «подождать / уйти в очередь» принимает
вызывающий код (:mod:`app.core.db_guard`).

Диагностика для админки — :func:`status`: кто держит замок, сколько
секунд, не просрочен ли он.
"""

from __future__ import annotations

import atexit
import json
import os
import random
import threading
import time
import uuid
from dataclasses import dataclass

#: Подпапка папки данных, где лежит замок и его heartbeat.
LOCK_DIRNAME = "locks"

#: Имя файла замка.
LOCK_FILENAME = "write.lock"

#: Префикс heartbeat-файла владельца: ``hb.<token>``.
HEARTBEAT_PREFIX = "hb."

#: Префикс файла-пробы «текущее время сервера»: ``.now.<token>``.
PROBE_PREFIX = ".now."

#: Через сколько секунд молчания аренда считается брошенной.
#:
#: На школьной шаре один только ``fsync`` при commit может идти дольше
#: десяти секунд: канал 100 Мбит делят база, обновление программы и копии
#: базы. Прежние 6 секунд приводили к тому, что замок «перехватывали» у
#: живого писателя, и две копии одновременно лезли в SQLite. 45 секунд —
#: это девять пропущенных heartbeat: перехват остаётся возможным, но
#: только после настоящей потери связи, а не после одной медленной записи.
LEASE_TTL_SECONDS = 45.0

#: Предельный возраст замка независимо от heartbeat.
#:
#: Heartbeat обновляет отдельный поток. Если сам поток «залип» (например,
#: завис на сетевом вызове) или процесс убит так, что файл успели
#: обновить в последний момент, замок может выглядеть живым бесконечно.
#: Школьная запись длится секунды, поэтому замок старше пяти минут —
#: заведомо зависший, и его можно считать просроченным.
MAX_LEASE_SECONDS = 300.0

#: Сколько ждать замок, прежде чем вернуть ``False`` (уйти в очередь).
ACQUIRE_BUDGET_SECONDS = 1.0

#: Таймаут одной файловой операции: зависший SMB не должен держать урок.
IO_TIMEOUT_SECONDS = 2.0

#: Отдельный, более щедрый таймаут heartbeat: он идёт в фоновом потоке,
#: и «моргнувшая» шара не должна объявлять аренду потерянной.
HEARTBEAT_TIMEOUT_SECONDS = 8.0

#: Как часто владелец обновляет heartbeat.
HEARTBEAT_SECONDS = 5.0

#: Пауза перед перехватом: второй замер возраста должен подтвердить,
#: что владелец действительно молчит (на SMB время файла «прыгает»).
STEAL_CONFIRM_SECONDS = 0.5

#: Пауза между попытками захвата (случайная, чтобы копии не бились в такт).
POLL_MIN_SECONDS = 0.03
POLL_MAX_SECONDS = 0.09

#: Пауза после перехвата: даёт второму перехватчику проявиться до записи.
STEAL_SETTLE_SECONDS = 0.04

#: Ограничение длины описания операции в замке.
MAX_LABEL = 200

#: Сколько одновременных зависших файловых операций допускаем.
MAX_PENDING_IO = 4


@dataclass(frozen=True)
class Holder:
    """Кто держит замок записи."""

    token: str
    computer_name: str
    username: str
    pid: int
    label: str
    started_at: float
    version: str = ""

    def display_name(self) -> str:
        name = self.computer_name or "неизвестный ПК"
        if self.username:
            name += f" / {self.username}"
        return name


@dataclass(frozen=True)
class GateStatus:
    """Состояние замка для страницы «Здоровье базы»."""

    enabled: bool
    locked: bool
    holder: Holder | None
    age: float
    stale: bool
    held_by_me: bool
    error: str = ""
    #: Сколько секунд существует сам замок (не зависит от heartbeat).
    lease_age: float = 0.0


# --------------------------------------------------------------------------- #
# Состояние процесса
# --------------------------------------------------------------------------- #
_base_path = ""
_token = ""
_version = ""
_enabled = False

#: Сколько записей сейчас считают, что держат замок (счётчик, не мьютекс).
_depth = 0
_held = False
_lost = False

_state_lock = threading.Lock()
#: Сериализует только сам захват, а не транзакцию.
_acquire_lock = threading.Lock()

_heartbeat_stop = threading.Event()
_heartbeat_thread: threading.Thread | None = None
_heartbeat_started = False

#: Ограничитель зависших файловых операций.
_io_slots = threading.BoundedSemaphore(MAX_PENDING_IO)

_atexit_registered = False


# --------------------------------------------------------------------------- #
# Мелкие помощники
# --------------------------------------------------------------------------- #
def _computer_name() -> str:
    try:
        import socket

        return socket.gethostname() or ""
    except Exception:  # noqa: BLE001 — имя компьютера не критично
        return ""


def _current_user() -> str:
    try:
        import getpass

        return getpass.getuser()
    except Exception:  # noqa: BLE001 — имя пользователя не критично
        return ""


def _short_label(label: str) -> str:
    text = " ".join(str(label or "").split())
    return text if len(text) <= MAX_LABEL else text[: MAX_LABEL - 1] + "…"


def _new_token() -> str:
    import socket

    host = socket.gethostname() or "pc"
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in host)[:32]
    return f"{safe}_{os.getpid()}_{uuid.uuid4().hex[:10]}"


def locks_dir(base_path: str | None = None) -> str:
    """Папка замков внутри папки данных."""
    root = _base_path if base_path is None else base_path
    return os.path.join(root or "", LOCK_DIRNAME)


def _lock_path() -> str:
    return os.path.join(locks_dir(), LOCK_FILENAME)


def _heartbeat_path(token: str) -> str:
    return os.path.join(locks_dir(), f"{HEARTBEAT_PREFIX}{token}")


def _probe_path() -> str:
    return os.path.join(locks_dir(), f"{PROBE_PREFIX}{_token}")


# --------------------------------------------------------------------------- #
# Файловые операции с таймаутом
# --------------------------------------------------------------------------- #
def _ensure_dir(path: str) -> bool:
    """Создаёт папку замков. Возвращает ``True``, если она доступна."""
    os.makedirs(path, exist_ok=True)
    return os.path.isdir(path)


def _run_io(func, *args, timeout: float = IO_TIMEOUT_SECONDS, default=None):
    """Выполняет файловую операцию в отдельном потоке с таймаутом.

    ``os.open`` на «моргнувшей» шаре может висеть десятки секунд в ядре
    Windows. Ждать его в потоке интерфейса нельзя, поэтому операция уходит
    в демон-поток, а мы ждём не дольше ``timeout``. Зависший поток
    освободит слот, когда всё-таки завершится; число таких потоков
    ограничено :data:`MAX_PENDING_IO`.
    """
    if not _io_slots.acquire(blocking=False):
        return default
    box: dict = {}

    def worker() -> None:
        try:
            box["value"] = func(*args)
        except BaseException as exc:  # noqa: BLE001 — вернём как «не вышло»
            box["error"] = exc
        finally:
            _io_slots.release()

    thread = threading.Thread(target=worker, name="db-write-lock-io", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return default
    if "error" in box:
        return default
    return box.get("value", default)


# --------------------------------------------------------------------------- #
# Чтение замка
# --------------------------------------------------------------------------- #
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
            label=str(data.get("label") or ""),
            started_at=float(data.get("started_at") or 0.0),
            version=str(data.get("version") or ""),
        )
    except (TypeError, ValueError):
        return None


def _read_holder_file(path: str | None = None) -> Holder | None:
    data = _read_json(path or _lock_path())
    if data is None:
        return None
    holder = _holder_from_data(data)
    if holder is None or not holder.token:
        return None
    return holder


def _read_token() -> str:
    holder = _read_holder_file()
    return holder.token if holder is not None else ""


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _server_now_in(directory: str, token: str) -> float:
    """Текущее время по часам сервера для конкретной папки замков."""
    probe = os.path.join(directory, f"{PROBE_PREFIX}{token or 'probe'}")
    try:
        with open(probe, "a", encoding="ascii") as stream:
            stream.write(".")
    except OSError:
        return time.time()
    return _mtime(probe)


def _server_now() -> float:
    """Текущее время по часам сервера.

    ``os.utime`` здесь не годится: он отправляет на сервер время клиента,
    а часы на компьютерах бывают сбиты. Поэтому в файл-пробу дописывается
    байт — время изменения такого файла ставит сам сервер.
    """
    return _server_now_in(locks_dir(), _token)


def _holder_age(holder: Holder) -> float:
    """Сколько секунд владелец не подавал признаков жизни (по серверу)."""
    lease_m = _mtime(_lock_path())
    beat_m = _mtime(_heartbeat_path(holder.token))
    last = max(lease_m, beat_m)
    if last <= 0:
        return LEASE_TTL_SECONDS + 1.0
    return max(0.0, _server_now() - last)


# --------------------------------------------------------------------------- #
# Захват и освобождение (внутри одного файлового потока)
# --------------------------------------------------------------------------- #
def _payload(label: str) -> dict:
    return {
        "token": _token,
        "computer_name": _computer_name(),
        "username": _current_user(),
        "pid": os.getpid(),
        "label": _short_label(label),
        "started_at": time.time(),
        "version": _version,
    }


def _write_heartbeat() -> None:
    path = _heartbeat_path(_token)
    try:
        with open(path, "a", encoding="ascii") as stream:
            stream.write(".")
    except OSError:
        pass


def _create_lock(label: str) -> bool:
    """Пробует создать замок «только если его нет»."""
    path = _lock_path()
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    except OSError:
        return False
    try:
        payload = json.dumps(_payload(label), ensure_ascii=False).encode("utf-8")
        os.write(descriptor, payload)
    except OSError:
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            os.remove(path)
        except OSError:
            pass
        return False
    os.close(descriptor)
    _write_heartbeat()
    return True


def _steal_lock(label: str) -> bool:
    """Забирает просроченный замок через атомарную подмену файла."""
    path = _lock_path()
    temporary = f"{path}.{_token}.tmp"
    try:
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(_payload(label), stream, ensure_ascii=False)
        os.replace(temporary, path)
    except OSError:
        try:
            os.remove(temporary)
        except OSError:
            pass
        return False
    # Даём возможному второму перехватчику проявиться и проверяем, чей
    # замок остался в файле.
    time.sleep(STEAL_SETTLE_SECONDS)
    if _read_token() != _token:
        return False
    _write_heartbeat()
    return True


def _stale_confirmed(holder: Holder | None) -> bool:
    """Дважды подтверждает, что аренда просрочена, и только потом даёт перехват.

    На SMB время изменения файла может «прыгать»: один замер легко принять
    за смерть владельца. Живой писатель, у которого просто затянулся commit,
    не должен терять замок — иначе две копии одновременно полезут в SQLite.
    """
    if not _expired(holder):
        return False

    time.sleep(STEAL_CONFIRM_SECONDS)
    current = _read_holder_file()
    return _expired(current)


def _expired(holder: Holder | None) -> bool:
    """Просрочен ли замок: молчит дольше TTL или существует дольше предела."""
    if holder is not None and _holder_age(holder) > LEASE_TTL_SECONDS:
        return True
    created = _mtime(_lock_path())
    if created <= 0:
        return True
    age = _server_now() - created
    if holder is None:
        # Файл есть, но владельца прочитать нельзя (полузапись): хватает TTL.
        return age > LEASE_TTL_SECONDS
    # Время создания замка ставит сервер, поэтому его можно сравнивать с
    # серверными часами даже на другой копии.
    return age > MAX_LEASE_SECONDS


def _attempt(label: str, budget: float) -> bool:
    """Цикл попыток захвата: создать, дождаться, перехватить просроченный."""
    deadline = time.monotonic() + max(0.0, budget)
    while True:
        if _create_lock(label):
            return True

        holder = _read_holder_file()
        if holder is None:
            # Полузаписанный или пустой файл: смотрим только на его время.
            if _stale_confirmed(None) and _steal_lock(label):
                return True
        elif _stale_confirmed(holder):
            if _steal_lock(label):
                return True

        if time.monotonic() >= deadline:
            return False
        time.sleep(random.uniform(POLL_MIN_SECONDS, POLL_MAX_SECONDS))


def _release_file() -> None:
    """Снимает замок и heartbeat, только если замок всё ещё наш."""
    if _read_token() == _token:
        # На Windows удаление не проходит, пока файл кто-то читает
        # (у Python нет FILE_SHARE_DELETE). Пара повторов закрывает
        # короткое окно, вместо того чтобы оставлять аренду на TTL.
        for attempt in range(3):
            try:
                os.remove(_lock_path())
                break
            except FileNotFoundError:
                break
            except OSError:
                if attempt < 2:
                    time.sleep(0.02)
    try:
        os.remove(_heartbeat_path(_token))
    except OSError:
        pass
    # Файл-проба растёт по байту за проверку; чистим, когда надоест.
    try:
        probe = _probe_path()
        if os.path.getsize(probe) > 4096:
            os.remove(probe)
    except OSError:
        pass


def _touch() -> bool:
    """Heartbeat владельца. ``False`` — замок уже не наш."""
    if _read_token() != _token:
        return False
    path = _heartbeat_path(_token)
    try:
        with open(path, "a", encoding="ascii") as stream:
            stream.write(".")
        if os.path.getsize(path) > 4096:
            with open(path, "w", encoding="ascii") as stream:
                stream.write(".")
    except OSError:
        return False
    return True


# --------------------------------------------------------------------------- #
# Фоновый heartbeat
# --------------------------------------------------------------------------- #
def _heartbeat_loop() -> None:
    while not _heartbeat_stop.wait(HEARTBEAT_SECONDS):
        with _state_lock:
            if _depth <= 0 or not _held:
                continue
            token = _token
        alive = _run_io(_touch, timeout=HEARTBEAT_TIMEOUT_SECONDS, default=False)
        if alive:
            with _state_lock:
                if _token == token:
                    _lost = False
            continue
        # Отличаем «замок перехватили» от «сеть моргнула»: если файл замка
        # всё ещё наш, аренда не потеряна. Иначе одна медленная запись на
        # загруженной шаре объявляла бы замок чужим, и копия продолжала бы
        # писать, считая себя никем.
        ours = _run_io(_read_token, timeout=IO_TIMEOUT_SECONDS, default=token)
        with _state_lock:
            if _token == token:
                _lost = ours != token


def _start_heartbeat() -> None:
    global _heartbeat_thread, _heartbeat_started
    if _heartbeat_started:
        return
    _heartbeat_started = True
    _heartbeat_stop.clear()
    _heartbeat_thread = threading.Thread(
        target=_heartbeat_loop, name="db-write-lock-heartbeat", daemon=True
    )
    _heartbeat_thread.start()


def _stop_heartbeat() -> None:
    global _heartbeat_thread, _heartbeat_started
    if not _heartbeat_started:
        return
    _heartbeat_started = False
    _heartbeat_stop.set()
    thread = _heartbeat_thread
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(0.2)
    _heartbeat_thread = None


# --------------------------------------------------------------------------- #
# Публичный API
# --------------------------------------------------------------------------- #
def configure(base_path: str, *, version: str = "") -> None:
    """Включает замок для папки данных.

    Повторный вызов с тем же путём ничего не делает. Если папку ``locks``
    создать нельзя (шара только для чтения), замок отключается: программа
    продолжит работать как раньше, без него.
    """
    global _base_path, _token, _version, _enabled, _atexit_registered

    path = os.path.abspath(base_path) if base_path else ""
    if not path:
        return
    with _state_lock:
        if _base_path == path and _enabled:
            if version:
                _version = version
            return
    if _base_path and _base_path != path:
        reset()
    _base_path = path
    _token = _new_token()
    _version = version

    created = _run_io(
        _ensure_dir, locks_dir(path), timeout=IO_TIMEOUT_SECONDS, default=False
    )
    _enabled = bool(created)

    if _enabled and not _atexit_registered:
        _atexit_registered = True
        atexit.register(_atexit_cleanup)


def reset() -> None:
    """Забывает папку данных и снимает замок, если он наш."""
    global _base_path, _token, _version, _enabled, _depth, _held, _lost
    _stop_heartbeat()
    with _state_lock:
        was_held = _held
        _depth = 0
        _held = False
        _lost = False
    if was_held:
        _run_io(_release_file, timeout=IO_TIMEOUT_SECONDS, default=None)
    _base_path = ""
    _token = ""
    _version = ""
    _enabled = False


def acquire(label: str = "", *, timeout: float | None = None) -> bool:
    """Занимает замок записи.

    ``True`` — можно писать (и нужно вызвать :func:`release`).
    ``False`` — замок занят другой копией; вызывающий уходит в очередь.
    """
    global _depth, _held, _lost

    if not _enabled or not _base_path:
        return True

    budget = ACQUIRE_BUDGET_SECONDS if timeout is None else max(0.0, float(timeout))
    with _acquire_lock:
        with _state_lock:
            if _depth > 0:
                # Этот процесс уже держит замок: вторая запись в нём
                # сериализуется обычными блокировками SQLite, без сети.
                # Но если heartbeat увидел чужой токен, замок больше не наш
                # и новую запись начинать нельзя.
                if _lost:
                    return False
                _depth += 1
                return True

        acquired = _run_io(
            _attempt,
            label,
            budget,
            timeout=budget + IO_TIMEOUT_SECONDS,
            default=False,
        )
        if not acquired:
            return False

        with _state_lock:
            _depth = 1
            _held = True
            _lost = False
        _start_heartbeat()
        return True


def release() -> None:
    """Отпускает замок (парный вызов к :func:`acquire`)."""
    global _depth, _held
    if not _enabled:
        return
    with _state_lock:
        if _depth <= 0:
            return
        _depth -= 1
        last = _depth == 0
        if last:
            _held = False
    if last:
        _run_io(_release_file, timeout=IO_TIMEOUT_SECONDS, default=None)


def sync_depth(count: int) -> None:
    """Приводит счётчик к числу реально активных записей (только вниз).

    Нужен сторожу ``db_guard``: если отметка записи исчезла без
    ``commit``/``rollback``, замок нельзя держать вечно.
    """
    global _depth, _held
    if not _enabled:
        return
    with _state_lock:
        if count >= _depth:
            return
        _depth = max(0, int(count))
        last = _depth == 0
        if last:
            _held = False
    if last:
        _run_io(_release_file, timeout=IO_TIMEOUT_SECONDS, default=None)


def lost() -> bool:
    """Потерян ли замок (heartbeat увидел чужой токен)."""
    with _state_lock:
        return bool(_lost)


def held_by_me() -> bool:
    with _state_lock:
        return bool(_held)


def is_enabled() -> bool:
    return bool(_enabled)


def status(base_path: str | None = None) -> GateStatus:
    """Состояние замка для диагностики. Никогда не бросает исключений."""
    root = _base_path if base_path is None else os.path.abspath(base_path)
    if not root:
        return GateStatus(False, False, None, 0.0, False, False, "папка данных неизвестна")
    path = os.path.join(locks_dir(root), LOCK_FILENAME)
    holder = _read_holder_file(path)
    if holder is None:
        return GateStatus(True, False, None, 0.0, False, False)
    directory = locks_dir(root)
    try:
        lease_m = _mtime(path)
        beat_m = _mtime(os.path.join(directory, f"{HEARTBEAT_PREFIX}{holder.token}"))
        # Возраст считаем по часам сервера: у диагностики на другом ПК
        # локальное время может отличаться на годы.
        now = _server_now_in(directory, _token or "status")
        age = max(0.0, now - max(lease_m, beat_m))
        lease_age = max(0.0, now - lease_m)
    except OSError:
        age = 0.0
        lease_age = 0.0
    return GateStatus(
        True,
        True,
        holder,
        age,
        age > LEASE_TTL_SECONDS or lease_age > MAX_LEASE_SECONDS,
        holder.token == _token,
        "",
        lease_age,
    )


def clear_stale(base_path: str, holder: Holder | None = None) -> bool:
    """Снимает файл-замок, который уже не защищает базу.

    Вызывается только после успешной пробы ``BEGIN IMMEDIATE``: если
    SQLite принимает запись, значит живого писателя нет, а файл-замок
    остался от убитой копии или от smbd на сервере. Без этого клиенты
    стоят в безопасном режиме, хотя база свободна.

    Токен сверяется перед удалением: свежий замок, появившийся между
    проверкой и удалением, не снимается.
    """
    directory = locks_dir(base_path)
    path = os.path.join(directory, LOCK_FILENAME)
    current = _read_holder_file(path)
    token = current.token if current is not None else ""
    if holder is not None and token != holder.token:
        return False
    try:
        os.remove(path)
    except OSError:
        return False
    if token:
        try:
            os.remove(os.path.join(directory, f"{HEARTBEAT_PREFIX}{token}"))
        except OSError:
            pass
    return True


def describe_holder(status_value: GateStatus | None = None) -> str:
    """Короткая строка для сообщения «база занята»."""
    state = status() if status_value is None else status_value
    if not state.locked or state.holder is None:
        return ""
    text = state.holder.display_name()
    if state.age >= 1.0:
        text += f", {state.age:.0f} с"
    if state.stale:
        text += ", не отвечает"
    return text


def cleanup_old(base_path: str, *, now: float | None = None) -> int:
    """Убирает heartbeat и пробы от давно закрытых запусков (старше суток)."""
    directory = locks_dir(base_path)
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
            if moment - os.path.getmtime(path) <= 24 * 60 * 60:
                continue
            os.remove(path)
            removed += 1
        except OSError:
            continue
    return removed


def _atexit_cleanup() -> None:
    """Снимает замок при штатном выходе, не задерживая закрытие программы."""
    with _state_lock:
        held = _held
    if not held:
        return
    worker = threading.Thread(target=_release_file, name="db-write-lock-exit", daemon=True)
    worker.start()
    worker.join(1.0)


__all__ = [
    "ACQUIRE_BUDGET_SECONDS",
    "LEASE_TTL_SECONDS",
    "MAX_LEASE_SECONDS",
    "GateStatus",
    "Holder",
    "acquire",
    "cleanup_old",
    "clear_stale",
    "configure",
    "describe_holder",
    "held_by_me",
    "is_enabled",
    "locks_dir",
    "lost",
    "release",
    "reset",
    "status",
    "sync_depth",
]
