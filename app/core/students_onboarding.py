"""Отметка «новая база создана без учеников».

Не все школы готовы отдать список учеников файлом — это нормально. База
создаётся пустой, а в её настройки кладётся отметка. При первом запуске
программы в этой школе главное окно сразу открывает окно добавления
учеников, чтобы список не искали по админке.

Отметка снимается, как только в базе появился хотя бы один ученик, — в том
числе если его добавили другим способом.
"""

from __future__ import annotations

import os

from app.core import settings_repo
from app.core.db_pool import SCREEN_TIMEOUT, read_connection

#: Ключ в таблице ``settings``: базу создали без списка учеников.
PENDING_KEY = "students_onboarding_pending"


def _database(folder: str) -> str:
    return os.path.join(folder, "database.db")


def student_count(folder: str) -> int | None:
    """Сколько учеников в базе. ``None`` — прочитать не удалось.

    ``None`` отличается от нуля: при заблокированной или недоступной базе
    окно добавления показывать нельзя, иначе оно будет всплывать при каждом
    запуске на пустом месте.
    """
    if not folder:
        return None
    database = _database(folder)
    if not os.path.isfile(database):
        return None
    try:
        with read_connection(database, timeout=SCREEN_TIMEOUT) as conn:
            row = conn.execute("SELECT COUNT(*) FROM students").fetchone()
        return int(row[0]) if row else 0
    except Exception as exc:  # noqa: BLE001 — отметка не важнее запуска
        print(f"[students_onboarding] не удалось посчитать учеников: {exc}")
        return None


def mark_pending(folder: str) -> None:
    """Запоминает, что база создана без учеников."""
    if not folder:
        return
    try:
        settings_repo.set_setting(folder, PENDING_KEY, "1")
    except Exception as exc:  # noqa: BLE001 — база уже создана
        print(f"[students_onboarding] не удалось поставить отметку: {exc}")


def clear_pending(folder: str) -> None:
    """Снимает отметку: ученики уже есть или окно показали."""
    if not folder:
        return
    try:
        settings_repo.set_setting(folder, PENDING_KEY, "")
    except Exception as exc:  # noqa: BLE001 — не критично
        print(f"[students_onboarding] не удалось снять отметку: {exc}")


def is_pending(folder: str) -> bool:
    """Нужно ли открыть окно добавления учеников при запуске.

    ``False``, если отметки нет, база уже наполнена или прочитать её сейчас
    нельзя. Если ученики уже появились, отметка снимается по пути.
    """
    if not folder:
        return False
    try:
        value = settings_repo.get_setting(folder, PENDING_KEY, "")
    except Exception as exc:  # noqa: BLE001 — настройки могут быть заняты
        print(f"[students_onboarding] не удалось прочитать отметку: {exc}")
        return False
    if str(value or "").strip() != "1":
        return False

    count = student_count(folder)
    if count is None:
        return False
    if count > 0:
        # Учеников добавили, пока отметка стояла (например, из админки).
        clear_pending(folder)
        return False
    return True
