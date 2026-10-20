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

from fapp.services import data_cache
from fapp.services.db_pool import close_connection, get_connection


def db_path(filepath: str) -> str:
    """Возвращает путь к ``database.db`` внутри рабочего каталога."""
    return os.path.join(filepath, "database.db") if filepath else ""


def load_class_list(filepath: str, academic_year: str | None = None) -> list[str]:
    """Возвращает отсортированный список классов из таблицы ``students``.

    Если ``academic_year`` задан — только классы этого учебного года.
    Возвращает пустой список, если БД не найдена или произошла ошибка —
    UI должен сам решить, что показать пользователю.
    """
    try:
        students = data_cache.get_students(filepath)
        if academic_year:
            students = [s for s in students if s.academic_year == academic_year]
        classes = sorted({s.klass for s in students if s.klass})
        if classes:
            return classes
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] load_class_list cache error: {exc}")
    path = db_path(filepath)
    if not path or not os.path.exists(path):
        return []
    try:
        conn = get_connection(path)
        try:
            sql = (
                "SELECT DISTINCT klass FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
            )
            params: list = []
            if academic_year:
                sql += " AND academic_year = ?"
                params.append(academic_year)
            sql += " ORDER BY klass"
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            # fallback — старый формат БД (без колонки academic_year)
            rows = conn.execute(
                "SELECT DISTINCT klass FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> '' "
                "ORDER BY klass"
            ).fetchall()
        return [row[0] for row in rows]
    except sqlite3.Error as exc:  # pragma: no cover — best-effort
        close_connection(path)
        print(f"[fapp] load_class_list error: {exc}")
        return []


def calculate_grade(total_score: int) -> int:
    """Перевод суммы баллов в школьную оценку 2..5.

    Совпадает с ``app.core.utils.Utils.calculate_grade``.
    """
    if total_score is None:
        return 2
    try:
        from app.core import settings_repo
        from fapp.state import state
        thresholds = settings_repo.get_grade_thresholds(getattr(state, "filepath", ""))
    except Exception:
        thresholds = {"grade_3_min": 4, "grade_4_min": 6, "grade_5_min": 9}

    min_5 = thresholds.get("grade_5_min", 9)
    min_4 = thresholds.get("grade_4_min", 6)
    min_3 = thresholds.get("grade_3_min", 4)

    if total_score >= min_5:
        return 5
    if total_score >= min_4:
        return 4
    if total_score >= min_3:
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


def get_setting(filepath: str, key: str, default: str | None = None) -> str | None:
    """Читает строковую настройку из таблицы ``settings`` БД.

    Аналог ``app.core.settings_repo.get_setting``, но без зависимостей —
    fapp должен быть автономным от ``app/``. Любая ошибка SQLite
    (нет таблицы, файла, повреждена БД) → ``default``, чтобы сбой
    БД не валил UI.

    Используется для чтения ``organization_name`` (футер сайдбара),
    ``internet_control`` и подобных глобальных флагов.
    """
    path = db_path(filepath)
    if not path or not os.path.exists(path):
        return default
    try:
        conn = get_connection(path)
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
    except sqlite3.Error:
        close_connection(path)
        return default
    if row is None or row[0] is None:
        return default
    return str(row[0])
