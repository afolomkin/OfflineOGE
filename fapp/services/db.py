"""UI-нейтральные хелперы для работы с ``database.db``.

Аналог небольших методов ``app.core.utils.Utils`` (``load_class_list``,
``calculate_grade``), но без зависимостей от tkinter и без необходимости
создавать инстанс ``Utils``. Используется Flet-панелями статистики,
которым нужен только список классов / расчёт оценки.
"""
from __future__ import annotations

import os
import sqlite3
from typing import Iterable


def db_path(filepath: str) -> str:
    """Возвращает путь к ``database.db`` внутри рабочего каталога."""
    return os.path.join(filepath, "database.db") if filepath else ""


def load_class_list(filepath: str) -> list[str]:
    """Возвращает отсортированный список классов из таблицы ``students``.

    Возвращает пустой список, если БД не найдена или произошла ошибка —
    UI должен сам решить, что показать пользователю.
    """
    path = db_path(filepath)
    if not path or not os.path.exists(path):
        return []
    try:
        conn = sqlite3.connect(path)
        try:
            rows = conn.execute(
                "SELECT DISTINCT klass FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> '' "
                "ORDER BY klass"
            ).fetchall()
        finally:
            conn.close()
        return [row[0] for row in rows]
    except sqlite3.Error as exc:  # pragma: no cover — best-effort
        print(f"[fapp] load_class_list error: {exc}")
        return []


def calculate_grade(total_score: int) -> int:
    """Перевод суммы баллов 0..10 в школьную оценку 2..5.

    Совпадает с ``app.core.utils.Utils.calculate_grade``.
    """
    if total_score >= 9:
        return 5
    if total_score >= 6:
        return 4
    if total_score >= 4:
        return 3
    return 2


def chunked(seq: Iterable, size: int) -> Iterable[list]:
    """Разбивает последовательность на куски по ``size`` элементов."""
    chunk: list = []
    for item in seq:
        chunk.append(item)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk
