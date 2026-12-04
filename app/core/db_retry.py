"""Повтор чтения, если база занята короткой записью другой копии.

На общей папке писатель периодически берёт исключительную блокировку на
время своего ``commit``. Экранные чтения намеренно короткие (2–3 с), чтобы
интерфейс не «думал» минуту при занятой базе, но модальная ошибка
«database is locked» из-за чужого ``commit`` мешает работе: данные целы,
нужно просто подождать.

``read_with_retry`` повторяет именно чтение: бюджет небольшой, паузы
короткие. Ошибки, не связанные с блокировкой, пробрасываются сразу.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Callable, TypeVar

T = TypeVar("T")

#: Сколько всего ждать занятую базу, секунд.
RETRY_BUDGET_SECONDS = 8.0

#: Пауза между попытками, секунд.
RETRY_PAUSE_SECONDS = 0.4


def is_locked_error(exc: BaseException) -> bool:
    """Похоже ли исключение на «база занята другой копией»."""
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    text = str(exc).lower()
    return "locked" in text or "busy" in text


def read_with_retry(
    call: Callable[[], T],
    *,
    budget: float = RETRY_BUDGET_SECONDS,
    pause: float = RETRY_PAUSE_SECONDS,
) -> T:
    """Выполняет чтение, повторяя его, пока база занята чужим ``commit``."""
    deadline = time.monotonic() + max(0.0, budget)
    while True:
        try:
            return call()
        except sqlite3.OperationalError as exc:
            if not is_locked_error(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(pause)


__all__ = ["is_locked_error", "read_with_retry"]
