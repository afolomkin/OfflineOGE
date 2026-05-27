"""Кэш students (таблица малая, нужна всем). test_history — per-query с SQL-фильтром.

Убираем глобальный кэш test_history: каждый график сам запрашивает
данные с ``iter_records(db_path, date_from, date_to)`` — SQL-фильтр
+ ``json.loads`` только для нужного диапазона дат, без выгребания
всей таблицы при старте.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import date


@dataclass
class CachedStudent:
    id: int
    klass: str
    lname: str
    fname: str
    och: str
    avg: float
    level: int
    skills_raw: str  # JSON blob
    academic_year: str = ""
    school: str = ""


# ---------------------------------------------------------------------------
# students cache (маленькая таблица, кэшируем всегда)
# ---------------------------------------------------------------------------

_Students: list[CachedStudent] | None = None
_LoadedAt: float = 0.0
_Lock = threading.Lock()
_TTL = 86400


def invalidate() -> None:
    """Сброс кэша студентов (после редактирования БД)."""
    global _Students, _LoadedAt
    with _Lock:
        _Students = None
        _LoadedAt = 0.0


def get_cached_students_if_loaded() -> list[CachedStudent] | None:
    """Возвращает уже прогретый кэш без синхронного чтения БД."""
    now = time.monotonic()
    if _Students is not None and (now - _LoadedAt) < _TTL:
        return _Students
    return None


def get_students(filepath: str) -> list[CachedStudent]:
    """Возвращает список всех учеников (кэшируется)."""
    global _Students, _LoadedAt
    now = time.monotonic()
    if _Students is not None and (now - _LoadedAt) < _TTL:
        return _Students
    with _Lock:
        if _Students is not None and (now - _LoadedAt) < _TTL:
            return _Students
        db_path = os.path.join(filepath, "database.db") if filepath else ""
        _Students = _load_students(db_path)
        _LoadedAt = time.monotonic()
        return _Students or []


def _load_students(db_path: str) -> list[CachedStudent]:
    out: list[CachedStudent] = []
    if not db_path or not os.path.exists(db_path):
        return out
    try:
        conn = sqlite3.connect(db_path)
        try:
            rows = conn.execute(
                "SELECT id, COALESCE(klass,''), COALESCE(lname,''), "
                "COALESCE(fname,''), COALESCE(och,''), "
                "COALESCE(avg,0.0), COALESCE(level,0), COALESCE(skills,''), "
                "COALESCE(academic_year,''), COALESCE(school,'') "
                "FROM students ORDER BY klass, lname, fname"
            ).fetchall()
        except sqlite3.OperationalError:
            # fallback — старый формат БД
            rows = conn.execute(
                "SELECT id, COALESCE(klass,''), COALESCE(lname,''), "
                "COALESCE(fname,''), COALESCE(och,''), "
                "COALESCE(avg,0.0), COALESCE(level,0), COALESCE(skills,'') "
                "FROM students ORDER BY klass, lname, fname"
            ).fetchall()
            # дополняем пустыми значениями для новых колонок
            rows = [tuple(row) + ("", "") for row in rows]
        finally:
            conn.close()
    except sqlite3.Error:
        return out
    for row in rows:
        out.append(CachedStudent(
            id=int(row[0]),
            klass=str(row[1] or ""),
            lname=str(row[2] or ""),
            fname=str(row[3] or ""),
            och=str(row[4] or ""),
            avg=float(row[5]) if row[5] is not None else 0.0,
            level=int(row[6]) if row[6] is not None else 0,
            skills_raw=str(row[7] or ""),
            academic_year=str(row[8]) if len(row) > 8 else "",
            school=str(row[9]) if len(row) > 9 else "",
        ))
    return out
