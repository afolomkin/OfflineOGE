"""Auto-split from start.py (classes: DataManager)."""

import os
import sqlite3

from app import _state
from app.core import ref_cache, test_history_repo
from app.core.db_pool import SCREEN_TIMEOUT, open_read_connection


STUDENTS_DF_COLUMNS = [
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Средний балл",
    "Уровень",
]


def _select_student_rows(cursor, academic_year):
    """Строки students с откатом на старые схемы таблицы.

    Новый формат содержит ``academic_year``, ``school`` и ``is_exam``; если
    база старая, запрос пробуется без них.
    """
    where = " WHERE COALESCE(klass, '') <> ''"
    params: list[str] = []
    if academic_year:
        where = " WHERE academic_year = ? AND COALESCE(klass, '') <> ''"
        params.append(academic_year)
    tail = where + " ORDER BY klass, lname, fname"
    variants = (
        (
            "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
            "COALESCE(avg, 0.0), COALESCE(level, 0), id, "
            "COALESCE(academic_year, ''), COALESCE(school, ''), "
            "COALESCE(is_exam, 0) FROM students" + tail,
            params,
        ),
        (
            "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
            "COALESCE(avg, 0.0), COALESCE(level, 0), id, "
            "COALESCE(academic_year, ''), COALESCE(school, '') FROM students" + tail,
            params,
        ),
        # Старый формат: колонки года и школы отсутствуют, фильтр по году
        # невозможен — отдаём всех учеников, как было до миграции.
        (
            "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
            "COALESCE(avg, 0.0), COALESCE(level, 0), id FROM students"
            " WHERE COALESCE(klass, '') <> '' ORDER BY klass, lname, fname",
            [],
        ),
    )
    last_error: sqlite3.OperationalError | None = None
    for sql, sql_params in variants:
        try:
            cursor.execute(sql, sql_params)
        except sqlite3.OperationalError as exc:
            # Занятость базы не лечится другим набором колонок: три попытки
            # лишь утраивали ожидание. Откат на старую схему нужен только
            # для ошибок «no such column».
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise
            last_error = exc
            continue
        return cursor.fetchall()
    raise last_error


def _query_students(db_path, academic_year=None):
    """Читает students и приводит строки к словарям.

    Исключения не глушит: неудачное чтение не должно попасть в кэш как
    «пустой список учеников», иначе занятая база оставила бы экран пустым
    до следующего изменения файла.
    """
    # Читаем отдельным соединением mode=ro: оно не выполняет пишущие
    # PRAGMA при открытии и не упирается в блокировку соседней копии.
    # Таймаут короткий — занятая база не должна подвешивать список.
    conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
    try:
        rows = _select_student_rows(conn.cursor(), academic_year)
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass

    return [
        {
            "klass": row[0] or "",
            "lname": row[1] or "",
            "fname": row[2] or "",
            "och": row[3] or "",
            "avg": float(row[4]) if row[4] is not None else 0.0,
            "level": int(row[5]) if row[5] is not None else 0,
            "id": int(row[6]),
            "academic_year": row[7] if len(row) > 7 else "",
            "school": row[8] if len(row) > 8 else "",
            "is_exam": int(row[9]) if len(row) > 9 and row[9] is not None else 0,
        }
        for row in rows
    ]


def read_students_from_db(db_path, academic_year=None, *, raise_on_error=False):
    """Возвращает список словарей с данными учеников из таблицы students.

    Каждый словарь содержит ключи: ``klass``, ``lname``, ``fname``, ``och``,
    ``avg``, ``level``, ``id``, ``academic_year``, ``school``.

    Если ``academic_year`` задан — возвращаются только ученики этого года.
    Если ``academic_year`` пуст или None — все ученики (для обратной совместимости).

    ``raise_on_error`` нужен экранам, которые умеют повторить чтение: иначе
    занятая база превращается в пустой список и не отличается от «учеников нет».
    """
    if not os.path.exists(db_path):
        return []
    try:
        # students меняются только из редактора учеников, поэтому набор
        # читается один раз и переиспользуется, пока файл базы не изменился.
        # Кэш отдаёт копию: правки своего списка одним экраном не должны
        # протекать в данные другого.
        return ref_cache.get(
            db_path,
            f"students:{academic_year or ''}",
            lambda: _query_students(db_path, academic_year),
        )
    except Exception as e:
        print(f"Ошибка при чтении students из database.db: {e}")
        if raise_on_error:
            raise
        return []


class DataManager:
    """Класс для централизованной загрузки и кэширования данных."""

    def __init__(self, base_path):
        """Запоминает корень данных, от которого считаются все пути."""
        self.base_path = base_path
        self._students_df = None
        self._stats_df = None

    def get_students(self, force_reload=False):
        """Возвращает учеников из таблицы students в DataFrame с кэшированием."""
        import pandas as pd

        if self._students_df is None or force_reload:
            db_path = os.path.join(self.base_path, "database.db")
            try:
                students = read_students_from_db(db_path)
                if students:
                    self._students_df = pd.DataFrame(
                        [
                            [
                                s["klass"],
                                s["lname"],
                                s["fname"],
                                s["och"],
                                s["avg"],
                                s["level"],
                            ]
                            for s in students
                        ],
                        columns=STUDENTS_DF_COLUMNS,
                    )
                else:
                    self._students_df = pd.DataFrame(columns=STUDENTS_DF_COLUMNS)
            except Exception as e:
                print(f"Ошибка при чтении students из database.db: {e}")
                self._students_df = pd.DataFrame(columns=STUDENTS_DF_COLUMNS)
        return self._students_df

    def get_statistics(self, force_reload=False):
        """Возвращает test_history в DataFrame с кэшированием."""
        import pandas as pd

        if self._stats_df is None or force_reload:
            try:
                db_path = os.path.join(self.base_path, "database.db")
                lines = test_history_repo.read_legacy_lines(db_path)
                if not lines:
                    self._stats_df = pd.DataFrame()
                else:
                    rows = [line.split("|") for line in lines]
                    num_columns = max(len(r) for r in rows)
                    rows = [r + [""] * (num_columns - len(r)) for r in rows]
                    self._stats_df = pd.DataFrame(
                        rows,
                        columns=[f"col_{i}" for i in range(num_columns)],
                    )
            except Exception as e:
                print(f"Ошибка при чтении test_history: {e}")
                self._stats_df = pd.DataFrame()
        return self._stats_df
