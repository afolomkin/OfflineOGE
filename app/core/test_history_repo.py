"""Хранилище истории тестов в таблице ``test_history`` базы ``database.db``.

Заменяет файл ``variant/statistic.txt`` единым источником истины в SQLite.

Этот модуль умеет только читать и писать в уже существующую таблицу.
Создание схемы и миграция из ``variant/statistic.txt`` делаются вручную
скриптом ``.any_files/add_scripts/migrate_statistic_to_db.py`` — в коде
приложения нет точки, где таблица создавалась бы автоматически.

Структура таблицы::

    test_history (
        id            INTEGER PRIMARY KEY,        -- случайный 6-8-значный
                                                  -- номер варианта; при
                                                  -- коллизии перегенерируется
        student_id    INTEGER NOT NULL,
        test_date     TEXT NOT NULL,              -- "YYYY-MM-DD"
        duration      TEXT,                       -- "MM:SS"
        total_score   INTEGER DEFAULT 0,          -- 0..10 правильных
        grade         INTEGER DEFAULT 0,          -- 2..5
        theory_total  INTEGER DEFAULT 0,
        computer_name TEXT,
        tasks         TEXT NOT NULL DEFAULT '{}', -- JSON, ключ — номер задания
        FOREIGN KEY (student_id) REFERENCES students(id)
    )

Поле ``tasks`` хранит словарь по 10 заданиям, например::

    {
      "1":  {"image": "1_1.jpg",  "answer": "бай",
             "is_solved": 0, "time": "1.34", "theory_used": 0},
      ...
      "10": {"image": "10_12.jpg", "answer": "5",
             "is_solved": 1, "time": "2.48", "theory_used": 1}
    }
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
from typing import Iterable, Iterator

from app.core.db_pool import close_connection, get_connection


VARIANT_ID_MIN = 100_000
VARIANT_ID_MAX = 99_999_999
LEGACY_FIELD_COUNT = 53


def _connect(db_path: str) -> sqlite3.Connection:
    return get_connection(db_path)


def _reset_connection(db_path: str) -> None:
    close_connection(db_path)


def _table_exists(conn: sqlite3.Connection) -> bool:
    """Проверяет наличие таблицы ``test_history`` в базе."""
    c = conn.cursor()
    c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='test_history'"
    )
    exists = c.fetchone() is not None
    if exists:
        try:
            c.execute("PRAGMA table_info(test_history)")
            cols = {row[1] for row in c.fetchall()}
            if "academic_year" not in cols:
                c.execute("ALTER TABLE test_history ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
                c.execute("""
                    UPDATE test_history 
                    SET academic_year = COALESCE(
                        (SELECT students.academic_year FROM students WHERE students.id = test_history.student_id),
                        ''
                    )
                    WHERE academic_year = '' OR academic_year IS NULL
                """)
                conn.commit()
        except sqlite3.Error:
            pass
    return exists


def _resolve_student_id(conn: sqlite3.Connection, klass: str, lname: str,
                       fname: str, och: str) -> int:
    """Возвращает id ученика по ФИО + классу или 0, если не найден."""
    c = conn.cursor()
    c.execute(
        "SELECT id FROM students "
        "WHERE COALESCE(klass,'')=? AND lname=? AND fname=? AND COALESCE(och,'')=?",
        (klass or "", lname or "", fname or "", och or ""),
    )
    row = c.fetchone()
    return int(row[0]) if row else 0


def insert_test_record(
    db_path: str,
    *,
    student_id: int,
    test_date: str,
    duration: str,
    total_score: int,
    grade: int,
    theory_total: int,
    computer_name: str,
    tasks: dict,
    explicit_id: int | None = None,
    academic_year: str = "",
    connection: sqlite3.Connection | None = None,
) -> int:
    """Вставляет запись о тесте.

    ``id`` варианта генерируется случайно в диапазоне
    [``VARIANT_ID_MIN``..``VARIANT_ID_MAX``]; при коллизии (``IntegrityError``
    по уникальному PRIMARY KEY) генерация повторяется.

    Если передан ``explicit_id`` — пытается использовать его, при коллизии
    также перегенерируется.

    Возвращает выбранный ``id``. Если таблицы ``test_history`` в базе нет
    (например, миграция ещё не была запущена), возбуждает
    ``RuntimeError`` — приложение не создаёт таблицу автоматически.
    """
    payload = json.dumps(tasks, ensure_ascii=False)
    conn = connection if connection is not None else _connect(db_path)
    should_commit = connection is None
    try:
        if not _table_exists(conn):
            raise RuntimeError(
                "Таблица test_history отсутствует. Запустите "
                ".any_files/add_scripts/migrate_statistic_to_db.py для её создания."
            )
        c = conn.cursor()

        if not academic_year and student_id:
            try:
                c.execute("SELECT academic_year FROM students WHERE id = ?", (int(student_id),))
                srow = c.fetchone()
                if srow and srow[0]:
                    academic_year = str(srow[0])
            except sqlite3.Error:
                pass

        candidate = explicit_id if explicit_id else random.randint(
            VARIANT_ID_MIN, VARIANT_ID_MAX
        )
        for _ in range(1000):
            try:
                c.execute(
                    "INSERT INTO test_history (id, student_id, test_date, "
                    "duration, total_score, grade, theory_total, "
                    "computer_name, tasks, academic_year) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        candidate,
                        int(student_id or 0),
                        test_date or "",
                        duration or "",
                        int(total_score or 0),
                        int(grade or 0),
                        int(theory_total or 0),
                        computer_name or "",
                        payload,
                        str(academic_year or ""),
                    ),
                )
                if should_commit:
                    conn.commit()
                return candidate
            except sqlite3.IntegrityError:
                candidate = random.randint(VARIANT_ID_MIN, VARIANT_ID_MAX)
        raise RuntimeError("Не удалось подобрать уникальный id для test_history")
    except sqlite3.Error:
        if should_commit:
            _reset_connection(db_path)
        raise


def _row_to_record(row: tuple) -> dict:
    (
        rid,
        student_id,
        test_date,
        duration,
        total_score,
        grade,
        theory_total,
        computer_name,
        tasks_json,
        klass,
        lname,
        fname,
        och,
        academic_year,
    ) = row
    try:
        tasks = json.loads(tasks_json) if tasks_json else {}
    except (TypeError, ValueError):
        tasks = {}
    return {
        "id": int(rid),
        "student_id": int(student_id) if student_id is not None else 0,
        "klass": klass or "",
        "lname": lname or "",
        "fname": fname or "",
        "och": och or "",
        "test_date": test_date or "",
        "duration": duration or "",
        "total_score": int(total_score) if total_score is not None else 0,
        "grade": int(grade) if grade is not None else 0,
        "theory_total": int(theory_total) if theory_total is not None else 0,
        "computer_name": computer_name or "",
        "tasks": tasks if isinstance(tasks, dict) else {},
        "academic_year": academic_year or "",
    }


def iter_records(
    db_path: str,
    *,
    klass: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    academic_year: str | None = None,
) -> Iterator[dict]:
    """Итерирует записи как словари (с подстановкой ФИО/класса из ``students``).

    Если базы или таблицы ``test_history`` нет — возвращает пустой итератор.

    Опциональные фильтры ``klass`` / ``date_from`` / ``date_to`` применяются
    в SQL — это критично для производительности «Проверки времени» на
    больших БД (этап 1.7): без них пришлось бы вычитывать всю таблицу,
    парсить JSON задач для каждой строки и фильтровать в Python.
    Индексы ``idx_test_history_date`` и поиск по primary key students
    позволяют SQLite проложить эффективный план.
    """
    if not os.path.exists(db_path):
        return iter(())
    conn = _connect(db_path)
    try:
        if not _table_exists(conn):
            return iter(())
        c = conn.cursor()

        sql = (
            "SELECT th.id, th.student_id, th.test_date, th.duration, "
            "th.total_score, th.grade, th.theory_total, th.computer_name, "
            "th.tasks, COALESCE(s.klass,''), COALESCE(s.lname,''), "
            "COALESCE(s.fname,''), COALESCE(s.och,''), "
            "COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id"
        )
        where: list[str] = []
        params: list = []
        if klass is not None:
            where.append("COALESCE(s.klass,'') = ?")
            params.append(klass)
        if date_from is not None:
            where.append("th.test_date >= ?")
            params.append(date_from)
        if date_to is not None:
            where.append("th.test_date <= ?")
            params.append(date_to)
        if academic_year is not None:
            where.append("COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ?")
            params.append(academic_year)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY th.test_date, th.id"

        c.execute(sql, params)
        rows = c.fetchall()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise

    return (_row_to_record(row) for row in rows)


def _format_legacy_line(record: dict) -> str:
    """Преобразует словарь записи в строку формата
    ``variant/statistic.txt``: 53 поля, разделённых ``|``.

    Сохраняется обратная совместимость со всеми существующими парсерами,
    которые читают строки по индексам полей.
    """
    tasks = record.get("tasks") or {}

    def task_field(num: int, key: str, default: str = "") -> str:
        slot = tasks.get(str(num)) or tasks.get(num) or {}
        if not isinstance(slot, dict):
            return default
        value = slot.get(key, default)
        return "" if value is None else str(value)

    images = [task_field(i, "image") for i in range(1, 11)]
    answers = [task_field(i, "answer") for i in range(1, 11)]
    bally = [task_field(i, "is_solved", "0") or "0" for i in range(1, 11)]
    times = []
    for i in range(1, 11):
        slot = tasks.get(str(i)) or tasks.get(i) or {}
        t = slot.get("time", "0.00") if isinstance(slot, dict) else "0.00"
        times.append(f"{i}-{t}")

    theory_used_tasks = []
    for i in range(1, 11):
        slot = tasks.get(str(i)) or tasks.get(i) or {}
        if isinstance(slot, dict):
            try:
                count = int(slot.get("theory_used", 0) or 0)
            except (TypeError, ValueError):
                count = 0
            theory_used_tasks.extend([str(i)] * max(0, count))

    parts = [
        str(record.get("id", "")),
        str(record.get("duration", "")),
        str(record.get("test_date", "")),
        str(record.get("klass", "")),
        str(record.get("lname", "")),
        str(record.get("fname", "")),
        str(record.get("och", "")),
        *images,
        *answers,
        *bally,
        str(record.get("total_score", 0) or 0),
        *times,
        str(record.get("grade", 0) or 0),
        str(record.get("computer_name", "")),
        str(record.get("theory_total", 0) or 0),
        ",".join(theory_used_tasks),
        str(record.get("academic_year", "")),
    ]
    assert len(parts) == LEGACY_FIELD_COUNT, len(parts)
    return "|".join(parts)


def iter_legacy_lines(db_path: str, academic_year: str | None = None) -> Iterator[str]:
    """Слой совместимости: возвращает строки в формате старого
    ``variant/statistic.txt`` — для парсеров, которые ещё не переведены
    на работу со словарями."""
    for record in iter_records(db_path, academic_year=academic_year):
        yield _format_legacy_line(record)


def read_legacy_lines(db_path: str, academic_year: str | None = None) -> list:
    """Удобная обёртка над :func:`iter_legacy_lines`, возвращающая список."""
    return list(iter_legacy_lines(db_path, academic_year=academic_year))


def _parse_legacy_line(parts: list) -> dict | None:
    """Парсит строку из старого ``statistic.txt`` (split по ``|``).

    Возвращает словарь, готовый к подаче в :func:`insert_test_record`,
    или ``None``, если строку нельзя распарсить.
    """
    if len(parts) < 49:
        return None
    if parts[0].startswith("#"):
        return None
    try:
        variant_id = int(parts[0].strip())
    except (TypeError, ValueError):
        return None

    test_date = parts[2].strip()
    klass = parts[3].strip()
    lname = parts[4].strip()
    fname = parts[5].strip()
    och = parts[6].strip()
    duration = parts[1].strip()

    tasks: dict[str, dict] = {}
    for i in range(10):
        image = parts[7 + i].strip() if 7 + i < len(parts) else ""
        answer = parts[17 + i].strip() if 17 + i < len(parts) else ""
        try:
            is_solved = int(parts[27 + i].strip()) if 27 + i < len(parts) else 0
        except (TypeError, ValueError):
            is_solved = 0
        time_field = parts[38 + i].strip() if 38 + i < len(parts) else ""
        time_value = ""
        if "-" in time_field:
            time_value = time_field.split("-", 1)[1]
        elif time_field:
            time_value = time_field
        tasks[str(i + 1)] = {
            "image": image,
            "answer": answer,
            "is_solved": 1 if is_solved == 1 else 0,
            "time": time_value,
            "theory_used": 0,
        }

    try:
        total_score = int(parts[37].strip())
    except (TypeError, ValueError, IndexError):
        total_score = 0
    try:
        grade = int(parts[48].strip())
    except (TypeError, ValueError, IndexError):
        grade = 0
    computer_name = parts[49].strip() if len(parts) > 49 else ""
    try:
        theory_total = int(parts[50].strip())
    except (TypeError, ValueError, IndexError):
        theory_total = 0

    if len(parts) > 51:
        theory_field = parts[51].strip()
        if theory_field:
            for token in theory_field.replace(";", ",").replace(" ", ",").split(","):
                token = token.strip()
                if token.isdigit():
                    n = int(token)
                    if 1 <= n <= 10 and str(n) in tasks:
                        slot = tasks[str(n)]
                        try:
                            prev = int(slot.get("theory_used", 0) or 0)
                        except (TypeError, ValueError):
                            prev = 0
                        slot["theory_used"] = prev + 1

    academic_year = parts[52].strip() if len(parts) > 52 else ""

    return {
        "id": variant_id,
        "klass": klass,
        "lname": lname,
        "fname": fname,
        "och": och,
        "test_date": test_date,
        "duration": duration,
        "total_score": total_score,
        "grade": grade,
        "theory_total": theory_total,
        "computer_name": computer_name,
        "tasks": tasks,
        "academic_year": academic_year,
    }


def used_variant_ids(db_path: str) -> set:
    """Возвращает множество уже занятых идентификаторов вариантов.

    Если таблицы нет — возвращает пустое множество (без создания схемы).
    """
    if not os.path.exists(db_path):
        return set()
    conn = _connect(db_path)
    try:
        if not _table_exists(conn):
            return set()
        c = conn.cursor()
        c.execute("SELECT id FROM test_history")
        return {int(row[0]) for row in c.fetchall() if row[0] is not None}
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def get_max_rowid(db_path: str) -> int:
    """Возвращает максимальный ``rowid`` таблицы ``test_history``."""
    if not os.path.exists(db_path):
        return 0
    conn = _connect(db_path)
    try:
        if not _table_exists(conn):
            return 0
        row = conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM test_history").fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def existing_classes(db_path: str, academic_year: str | None = None) -> list:
    """Список классов, для которых есть записи в test_history.

    Если таблицы нет — возвращает пустой список (без создания схемы).
    """
    if not os.path.exists(db_path):
        return []
    conn = _connect(db_path)
    try:
        if not _table_exists(conn):
            return []
        c = conn.cursor()
        sql = (
            "SELECT DISTINCT COALESCE(s.klass,'') AS kl "
            "FROM test_history th LEFT JOIN students s ON s.id=th.student_id "
            "WHERE COALESCE(s.klass,'') <> ''"
        )
        params: list = []
        if academic_year is not None:
            sql += " AND COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ?"
            params.append(academic_year)
        sql += " ORDER BY kl"
        c.execute(sql, params)
        return [row[0] for row in c.fetchall() if row[0]]
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def replace_all_from_legacy_lines(db_path: str, lines: Iterable) -> int:
    """Перезаписывает таблицу ``test_history`` из набора строк/списков
    в формате старого ``statistic.txt``.

    Используется редактором записей в админ-панели: он работает с
    ``self.records`` как со списком списков полей и при сохранении
    хочет атомарно заменить все строки. Чтобы сохранить эту семантику
    и не переписывать UI редактора, реализуем замену здесь.

    Принимает либо список ``list[str]`` (полей), либо ``list[str]``-строк
    с разделителем ``|``. Возвращает количество вставленных записей.

    Если таблицы ``test_history`` нет — возбуждает ``RuntimeError``: редактор
    не должен неявно создавать схему. Сначала выполните
    ``.any_files/add_scripts/migrate_statistic_to_db.py``.
    """
    conn = _connect(db_path)
    inserted = 0
    try:
        if not _table_exists(conn):
            raise RuntimeError(
                "Таблица test_history отсутствует. Запустите "
                ".any_files/add_scripts/migrate_statistic_to_db.py для её создания."
            )
        c = conn.cursor()

        old_records: dict[int, tuple[int, str, str]] = {}
        try:
            c.execute("SELECT id, student_id, tasks, academic_year FROM test_history")
            for r in c.fetchall():
                old_records[int(r[0])] = (int(r[1]) if r[1] else 0, r[2] or "{}", r[3] or "")
        except sqlite3.Error:
            old_records = {}

        c.execute("DELETE FROM test_history")
        seen_ids: set = set()
        for entry in lines:
            if isinstance(entry, str):
                parts = [p.strip() for p in entry.strip().split("|")]
            else:
                parts = [str(p).strip() for p in entry]
            if not parts or not parts[0]:
                continue
            parsed = _parse_legacy_line(parts)
            if parsed is None:
                continue
            new_id = parsed["id"]
            while new_id in seen_ids:
                new_id = random.randint(VARIANT_ID_MIN, VARIANT_ID_MAX)
            seen_ids.add(new_id)
            student_id = _resolve_student_id(
                conn, parsed["klass"], parsed["lname"],
                parsed["fname"], parsed["och"],
            )

            ay = parsed.get("academic_year", "")
            if not ay and new_id in old_records:
                ay = old_records[new_id][2]
            if not ay and student_id:
                try:
                    c.execute("SELECT academic_year FROM students WHERE id = ?", (student_id,))
                    srow = c.fetchone()
                    if srow and srow[0]:
                        ay = srow[0]
                except sqlite3.Error:
                    pass

            c.execute(
                "INSERT INTO test_history (id, student_id, test_date, "
                "duration, total_score, grade, theory_total, "
                "computer_name, tasks, academic_year) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    new_id,
                    student_id,
                    parsed["test_date"],
                    parsed["duration"],
                    parsed["total_score"],
                    parsed["grade"],
                    parsed["theory_total"],
                    parsed["computer_name"],
                    json.dumps(parsed["tasks"], ensure_ascii=False),
                    ay or "",
                ),
            )
            inserted += 1
        deleted_ids = set(old_records.keys()) - seen_ids
        for vid in deleted_ids:
            student_id, tasks_json, _ = old_records[vid]
            if student_id and tasks_json:
                try:
                    tasks = json.loads(tasks_json)
                except json.JSONDecodeError:
                    tasks = {}
                _decrease_skills_for_tasks(conn, student_id, tasks)
        conn.commit()

        # Удаляем черновики для удалённых вариантов
        try:
            from app.core import drafts_repo
            drafts_repo.cleanup_orphan_drafts(os.path.dirname(db_path))
        except Exception as ex:
            print(f"[test_history_repo] Error cleaning up orphan drafts: {ex}")
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return inserted


def _decrease_skills_for_tasks(conn: sqlite3.Connection, student_id: int,
                                tasks: dict) -> None:
    if not student_id or not tasks:
        return
    c = conn.cursor()
    c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
    row = c.fetchone()
    if not row or not row[0]:
        return
    try:
        student_skills = json.loads(row[0])
    except json.JSONDecodeError:
        student_skills = {}
    if not student_skills:
        return

    updated = False
    for task_num, task_data in tasks.items():
        if not isinstance(task_data, dict):
            continue
        is_solved = task_data.get("is_solved", 0)
        if not is_solved:
            continue
        theory_used = bool(task_data.get("theory_used", 0))
        image = task_data.get("image", "")
        if not image:
            continue
        task_id = f"{task_num}/{image}"
        c.execute("SELECT skill_id FROM task_skills WHERE task_id = ?", (task_id,))
        skill_rows = c.fetchall()
        if not skill_rows:
            continue

        delta = 0.15 if theory_used else 0.2
        seen: set = set()
        for (skill_id,) in skill_rows:
            skill_key = str(skill_id)
            if skill_key in seen:
                continue
            seen.add(skill_key)
            current = student_skills.get(skill_key, 0.0)
            new_val = round(max(0.0, current - delta), 2)
            if abs(new_val - current) > 0.001:
                student_skills[skill_key] = new_val
                updated = True

    if updated:
        skills_json = json.dumps(student_skills, ensure_ascii=False)
        c.execute(
            "UPDATE students SET skills = ? WHERE id = ?",
            (skills_json, student_id),
        )


def delete_record(db_path: str, variant_id: int) -> bool:
    """Удаляет одну запись из ``test_history`` по ``id`` (= variant).

    Перед удалением откатывает прирост навыков, связанный с заданиями
    этого варианта (см. :func:`_decrease_skills_for_tasks`).

    Возвращает ``True``, если запись была удалена.
    """
    conn = _connect(db_path)
    try:
        if not _table_exists(conn):
            return False
        c = conn.cursor()
        c.execute(
            "SELECT student_id, tasks FROM test_history WHERE id = ?",
            (variant_id,),
        )
        row = c.fetchone()
        if row:
            student_id, tasks_json = row
            if tasks_json:
                try:
                    tasks = json.loads(tasks_json)
                except json.JSONDecodeError:
                    tasks = {}
                _decrease_skills_for_tasks(conn, student_id, tasks)
        c.execute("DELETE FROM test_history WHERE id = ?", (variant_id,))
        conn.commit()

        # Удаляем черновики для удалённого варианта
        try:
            from app.core import drafts_repo
            drafts_repo.delete_drafts_for_test(os.path.dirname(db_path), variant_id)
        except Exception as ex:
            print(f"[test_history_repo] Error deleting drafts for test {variant_id}: {ex}")

        return c.rowcount > 0
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


__all__ = [
    "delete_record",
    "insert_test_record",
    "iter_records",
    "iter_legacy_lines",
    "read_legacy_lines",
    "replace_all_from_legacy_lines",
    "used_variant_ids",
    "get_max_rowid",
    "existing_classes",
    "VARIANT_ID_MIN",
    "VARIANT_ID_MAX",
]
