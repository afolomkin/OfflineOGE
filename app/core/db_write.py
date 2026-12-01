"""Запись в общую базу с повтором и ответом на вопрос «кто её держит».

На школьной шаре запись упирается в чужую блокировку по трём причинам, и
только одна из них требует вмешательства человека:

* соседняя копия заканчивает обычный ``commit`` — это секунды, помогает пауза;
* только что закрытая копия оставила аренду ``locks/write.lock`` — аренда
  истекает сама через :data:`~app.core.write_lock.LEASE_TTL_SECONDS`, значит
  достаточно подождать и повторить;
* компьютер, начавший запись, завис или пропал из сети — его сессию SMB
  держит файловый сервер, и снять её с клиента нельзя.

В первых двух случаях запись должна пройти сама, а в третьем сообщение
обязано называть вероятного держателя: «database is locked» без имени
отправляет учителя искать проблему на своей машине, где её нет.
"""

from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager

from app.core import write_lease, write_lock
from app.core.db_pool import DEFAULT_TIMEOUT, get_connection

#: Паузы перед повторами, секунд. Всего попыток — на одну больше.
#:
#: Первая пауза короткая: чаще всего мешает чужой ``commit``. Последняя
#: длиннее аренды замка записи
#: (:data:`~app.core.write_lock.LEASE_TTL_SECONDS`), иначе повтор упрётся в
#: ту же аренду, которую копия, упавшая при закрытии, уже не обновляет.
RETRY_DELAYS = (0.4, 1.2, 2.0, 45.0)

#: Через сколько секунд после успешного retry писать в журнал сторожа.
_SLOW_HINT_SECONDS = 5.0


@contextmanager
def transaction(db_file: str, *, timeout: float | None = None):
    """Транзакция на соединении из пула: ``commit`` при успехе, откат при ошибке.

    Откат обязателен: соединение остаётся в пуле, и незавершённая транзакция
    придержала бы блокировку SQLite — следующая запись (в том числе из другой
    копии программы) получила бы «database is locked» на пустом месте.
    """
    conn = get_connection(
        db_file, timeout=DEFAULT_TIMEOUT if timeout is None else timeout
    )
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def is_busy(exc: BaseException) -> bool:
    """Похоже ли исключение на «база занята другой копией»."""
    if isinstance(exc, sqlite3.OperationalError):
        text = str(exc).lower()
        return "locked" in text or "busy" in text or "занят" in text
    return False


def _age_text(seconds: float) -> str:
    if seconds < 1.0:
        return "меньше секунды"
    if seconds < 90.0:
        return f"{seconds:.0f} с"
    return f"{seconds / 60.0:.0f} мин"


def _gate_text(base_path: str) -> tuple[str, bool]:
    """Что известно про замок записи: (строка, держит ли его эта копия)."""
    try:
        state = write_lock.status(base_path or None)
    except Exception:  # noqa: BLE001 — диагностика не должна падать
        return "", False
    if not state.locked or state.holder is None:
        return "", False
    if state.held_by_me:
        return "эта копия программы", True
    text = state.holder.display_name()
    if state.holder.label:
        text += f", операция: {state.holder.label}"
    if state.age >= 1.0:
        text += f", {_age_text(state.age)}"
    if state.stale:
        text += ", не отвечает"
    return text, False


def _writers_text(base_path: str) -> tuple[str, bool]:
    """Что известно про заявки ``writers/``: (строка, все ли они наши).

    Заявку оставляет каждая копия перед записью, поэтому зависшая копия
    видна здесь по замершему времени. Свою заявку называть «держателем»
    нельзя: это та же программа, которая сейчас ждёт.
    """
    if not base_path:
        return "", False
    try:
        entries = write_lease.read_entries(base_path)
    except Exception:  # noqa: BLE001 — диагностика не должна падать
        return "", False
    if not entries:
        return "", False

    lease = write_lease.current()
    own_id = lease.instance_id if lease is not None else ""
    moment = time.time()
    parts = []
    mine_only = True
    for entry in entries:
        if own_id and entry.instance_id == own_id:
            continue
        mine_only = False
        if len(parts) >= 3:
            # Остальные нужны только чтобы понять, есть ли чужие заявки.
            continue
        if entry.stale(moment):
            state = f"не отвечает {_age_text(entry.age(moment))}"
        else:
            state = f"пишет {_age_text(entry.duration)}"
        text = f"{entry.display_name()} — {state}"
        if entry.label:
            text += f", операция: {entry.label}"
        parts.append(text)
    if not parts:
        return ("эта копия программы", True) if mine_only else ("", False)
    return "; ".join(parts), False


def _collect(base_path: str) -> tuple[str, bool]:
    """Общая сводка «кто держит базу» и признак «это мы сами»."""
    gate, gate_mine = _gate_text(base_path)
    writers, writers_mine = _writers_text(base_path)
    parts: list[str] = []
    for part in (gate, writers):
        if part and part not in parts:
            parts.append(part)
    if not parts:
        return "", False
    if len(parts) == 1:
        return parts[0], gate_mine or writers_mine
    return f"{parts[0]}; заявки: {parts[1]}", False


def describe_holder(base_path: str = "") -> str:
    """Кто, по нашим данным, держит базу (пустая строка — данных нет).

    ``base_path`` — папка данных: из неё читаются заявки ``writers/``.
    Без пути остаётся только замок записи, настроенный на эту папку при
    старте программы.
    """
    return _collect(base_path)[0]


def explain(exc: BaseException, base_path: str = "") -> str:
    """Текст ошибки для пользователя: что случилось и кто мешает.

    Для ошибок не про занятость возвращается исходное сообщение: подменять
    его нельзя, иначе настоящая причина (нет таблицы, нет файла) потеряется.
    """
    text = str(exc).strip() or "база занята"
    if not is_busy(exc):
        return text
    holder, mine = _collect(base_path)
    if mine:
        return (
            f"{text}\n\nЗамок держит эта копия программы: её другая запись "
            "ещё не завершилась.\nПодождите несколько секунд и повторите — "
            "запись должна закончиться сама."
        )
    if holder:
        return (
            f"{text}\n\nСейчас в базу пишет: {holder}.\n"
            "Если этой копии программы на экране уже нет, закройте её на том "
            "компьютере или перезагрузите его — тогда блокировка снимется."
        )
    return (
        f"{text}\n\nЗаявок на запись нет: блокировку могла оставить копия "
        "старой версии программы, антивирус или служба файлового сервера.\n"
        "Подождите несколько секунд и повторите — обычно блокировка "
        "исчезает сама."
    )


def write_with_retry(
    action,
    *,
    base_path: str = "",
    delays: tuple[float, ...] = RETRY_DELAYS,
    on_wait=None,
):
    """Выполняет ``action`` и повторяет её, пока база занята.

    Повторяются только ошибки занятости: настоящая ошибка (нет таблицы,
    нарушено ограничение) должна дойти до вызывающего кода сразу, иначе
    пользователь получит «попробуйте ещё раз» вместо причины.

    ``on_wait(номер, пауза, ошибка)`` вызывается перед каждой паузой: так
    интерфейс успевает показать, что программа не зависла.
    """
    attempts = len(delays) + 1
    for attempt in range(attempts):
        started = time.monotonic()
        try:
            result = action()
        except Exception as exc:  # noqa: BLE001 — решаем по типу ошибки
            if attempt >= attempts - 1 or not is_busy(exc):
                raise
            pause = delays[attempt]
            if on_wait is not None:
                try:
                    on_wait(attempt + 1, pause, exc)
                except Exception:  # noqa: BLE001 — обратный вызов не главный
                    pass
            time.sleep(pause)
            continue
        waited = time.monotonic() - started
        if attempt and waited >= _SLOW_HINT_SECONDS:
            _log_retry_success(attempt, waited)
        return result
    # Цикл либо вернул результат, либо бросил исключение на последней попытке.
    raise RuntimeError("write_with_retry: повторы закончились без результата")


def _log_retry_success(attempt: int, waited: float) -> None:
    """Тихий след в журнале: запись прошла, но ждала дольше обычного."""
    try:
        from app.core import db_guard

        db_guard._log(  # noqa: SLF001 — тот же журнал, что у сторожа
            f"запись прошла с {attempt}-й попытки за {waited:.0f} с ожидания базы"
        )
    except Exception:  # noqa: BLE001 — журнал не важнее записи
        pass


def data_dir_of(db_file: str) -> str:
    """Папка данных по пути к базе (рядом лежат ``locks/`` и ``writers/``)."""
    return os.path.dirname(os.path.abspath(db_file)) if db_file else ""


__all__ = [
    "RETRY_DELAYS",
    "data_dir_of",
    "describe_holder",
    "explain",
    "is_busy",
    "transaction",
    "write_with_retry",
]
