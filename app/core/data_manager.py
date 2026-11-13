"""Auto-split from start.py (classes: DataManager)."""

import os
import sqlite3

from app import _state
from app.core import test_history_repo
from app.core.db_pool import SCREEN_TIMEOUT, get_connection


STUDENTS_DF_COLUMNS = [
    "Класс",
    "Фамилия",
    "Имя",
    "Отчество",
    "Средний балл",
    "Уровень",
]


def read_students_from_db(db_path, academic_year=None):
    """Возвращает список словарей с данными учеников из таблицы students.

    Каждый словарь содержит ключи: ``klass``, ``lname``, ``fname``, ``och``,
    ``avg``, ``level``, ``id``, ``academic_year``, ``school``.

    Если ``academic_year`` задан — возвращаются только ученики этого года.
    Если ``academic_year`` пуст или None — все ученики (для обратной совместимости).
    """
    if not os.path.exists(db_path):
        return []
    try:
        # Соединение берём из пула: на сетевой папке открытие нового файла
        # базы заметно дороже повторного использования уже открытого.
        # Таймаут короткий — занятая база не должна подвешивать список.
        conn = get_connection(db_path, timeout=SCREEN_TIMEOUT)
        c = conn.cursor()
        try:
            base_sql = (
                "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
                "COALESCE(avg, 0.0), COALESCE(level, 0), id, "
                "COALESCE(academic_year, ''), COALESCE(school, ''), "
                "COALESCE(is_exam, 0) "
                "FROM students"
            )
            params = []
            if academic_year:
                base_sql += " WHERE academic_year = ? AND COALESCE(klass, '') <> ''"
                params.append(academic_year)
            else:
                base_sql += " WHERE COALESCE(klass, '') <> ''"
            base_sql += " ORDER BY klass, lname, fname"
            c.execute(base_sql, params)
        except sqlite3.OperationalError:
            try:
                base_sql = (
                    "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
                    "COALESCE(avg, 0.0), COALESCE(level, 0), id, "
                    "COALESCE(academic_year, ''), COALESCE(school, '') "
                    "FROM students"
                )
                params = []
                if academic_year:
                    base_sql += " WHERE academic_year = ? AND COALESCE(klass, '') <> ''"
                    params.append(academic_year)
                else:
                    base_sql += " WHERE COALESCE(klass, '') <> ''"
                base_sql += " ORDER BY klass, lname, fname"
                c.execute(base_sql, params)
            except sqlite3.OperationalError:
                # fallback — старый формат (без колонок academic_year, school, is_exam)
                base_sql = (
                    "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
                    "COALESCE(avg, 0.0), COALESCE(level, 0), id "
                    "FROM students WHERE COALESCE(klass, '') <> '' ORDER BY klass, lname, fname"
                )
                c.execute(base_sql)
        rows = c.fetchall()
        # Соединение остаётся в пуле: close() закрывал бы общий файл базы.
    except Exception as e:
        print(f"Ошибка при чтении students из database.db: {e}")
        return []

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
