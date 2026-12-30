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
        blocked       INTEGER NOT NULL DEFAULT 0, -- не учитывать в статистике
        FOREIGN KEY (student_id) REFERENCES students(id)
    )

Поле ``tasks`` хранит словарь по номерам заданий, например::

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
from datetime import datetime
from typing import Iterable, Iterator

from app.core import schema_probe
from app.core.skill_rules import (
    skill_step,
    task_number as slot_task_number,
    theory_used as slot_theory_used,
)
from app.core.db_pool import (
    READ_TIMEOUT,
    SCREEN_TIMEOUT,
    close_connection,
    get_connection,
    open_read_connection,
    sqlite_uri,
)


VARIANT_ID_MIN = 100_000
VARIANT_ID_MAX = 99_999_999
LEGACY_FIELD_COUNT = 53
LEGACY_EXTRA_TASKS_FIELD = 53  # JSON с заданиями 11+ (не влезают в 53 поля)


#: Число заданий 1..10 с непустым файлом. Тренировка из кабинета
#: отличается от заблокированного полного теста числом заполненных
#: заданий (1..9 против 10) — так же, как это считает админка в Python.
_FILLED_TASKS_SQL = (
    "(CASE WHEN json_valid(th.tasks) THEN ("
    "SELECT COUNT(*) FROM json_each(th.tasks) AS jt "
    "WHERE CAST(jt.key AS INTEGER) BETWEEN 1 AND 10 "
    "AND COALESCE(json_extract(jt.value, '$.image'), '') <> ''"
    ") ELSE 0 END)"
)

#: Тренировка: помечена заблокированной, но заданий меньше десяти.
_PRACTICE_SQL = (
    f"(COALESCE(th.blocked, 0) = 1 AND {_FILLED_TASKS_SQL} BETWEEN 1 AND 9)"
)

#: Проблемная запись: не тренировка и (заблокирована или оценка «2»).
_PROBLEM_SQL = (
    f"(NOT {_PRACTICE_SQL} AND (COALESCE(th.blocked, 0) = 1 "
    f"OR CAST(COALESCE(th.grade, 0) AS TEXT) = '2'))"
)


def is_practice_record(record: dict) -> bool:
    """Тренировка в уже разобранной записи ``test_history``.

    Повторяет :data:`_PRACTICE_SQL` в Python: заблокированная запись с 1–9
    заполненными заданиями 1..10. Нужна отчётам, которые читают
    ``iter_records(include_blocked=True)`` и не могут использовать SQL-
    выражение по алиасу ``th``.
    """
    if not record.get("blocked"):
        return False
    tasks = record.get("tasks")
    if not isinstance(tasks, dict):
        return False
    filled = 0
    for key, item in tasks.items():
        try:
            number = int(key)
        except (TypeError, ValueError):
            continue
        if not 1 <= number <= 10 or not isinstance(item, dict):
            continue
        if str(item.get("image") or "").strip():
            filled += 1
    return 1 <= filled <= 9

#: Порядок решения вариантов: сверху только что сданные. id варианта
#: случайный, поэтому опорой служит момент сдачи; у старых записей без
#: него — дата теста. Совпадает с ключом сортировки админки.
_EDITOR_ORDER_SQL = (
    " ORDER BY COALESCE(NULLIF(th.finished_at, ''), th.test_date || 'T00:00:00')"
    " DESC, CAST(th.id AS TEXT) DESC"
)


def _connect(db_path: str) -> sqlite3.Connection:
    return get_connection(db_path)


#: Базы, в которых наличие и колонки ``test_history`` уже проверены. Проверка
#: делает два запроса (sqlite_master + PRAGMA table_info) и вызывалась при
#: каждом чтении истории — на сетевой базе это лишние сетевые запросы на каждый
#: экран; поэтому положительный результат кэшируется. Ключ — отпечаток файла
#: (:mod:`app.core.schema_probe`): если поверх базы положили копию со старой
#: схемой, отпечаток не совпадёт, проверка выполнится заново и колонки
#: до-мигрируются.
_schema_checked = schema_probe.SchemaCache()


def _reset_connection(db_path: str) -> None:
    """Закрывает соединение и снимает отметку о проверенной схеме.

    Разовый сбой запроса (блокировка, подмена файла, откат схемы) не должен
    оставлять модуль с ложным «схема проверена» до перезапуска приложения:
    следующая попытка проверит схему заново и до-мигрирует.
    """
    close_connection(db_path)
    _schema_checked.forget(db_path)


def _backfill_finished_at(c: sqlite3.Cursor, db_path: str = "") -> None:
    """Заливает момент сдачи старым записям по журналу действий.

    Повторяет одноимённый шаг ``app.core.schema``: в ``app_log`` каждая сдача
    оставила строку «Тест завершён: … вариант №<id>» со временем. Журнал
    короче истории, поэтому у самых старых записей время остаётся пустым — они
    встают по дате (это уже умеет сортировка записей). Журнал живёт в
    ``logs.db``, но у старых папок читается из ``database.db``.
    """
    if not db_path:
        return
    try:
        from app.core import log_repo

        stamps = log_repo.finished_at_stamps(os.path.dirname(db_path))
    except Exception:
        return
    for variant_id, stamp in stamps.items():
        try:
            c.execute(
                "UPDATE test_history SET finished_at = ? "
                "WHERE id = ? AND COALESCE(finished_at, '') = ''",
                (stamp, variant_id),
            )
        except sqlite3.Error:
            continue


def _table_exists(conn: sqlite3.Connection, db_path: str | None = None) -> bool:
    """Проверяет наличие таблицы ``test_history`` в базе."""
    if db_path and _schema_checked.is_fresh(db_path):
        return True
    c = conn.cursor()
    c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='test_history'"
    )
    exists = c.fetchone() is not None
    if exists:
        try:
            c.execute("PRAGMA table_info(test_history)")
            cols = {row[1] for row in c.fetchall()}
            changed = False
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
                changed = True
            if "blocked" not in cols:
                c.execute(
                    "ALTER TABLE test_history ADD COLUMN blocked INTEGER NOT NULL DEFAULT 0"
                )
                changed = True
            if "anti_cheat" not in cols:
                c.execute(
                    "ALTER TABLE test_history ADD COLUMN anti_cheat TEXT NOT NULL DEFAULT ''"
                )
                changed = True
            if "client_uid" not in cols:
                # Ключ записи, созданной на компьютере: по нему очередь
                # сохранения понимает, что результат уже вставлен, и не
                # делает дубль после сетевого сбоя.
                c.execute(
                    "ALTER TABLE test_history ADD COLUMN client_uid TEXT NOT NULL DEFAULT ''"
                )
                c.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "idx_test_history_client_uid ON test_history(client_uid) "
                    "WHERE client_uid <> ''"
                )
                changed = True
            if "finished_at" not in cols:
                # Момент сдачи: без него записи нельзя выстроить по порядку
                # решения (id варианта случайный). Колонку добавляет и
                # ``app.core.schema``, но тот заливает её из журнала только у
                # колонки, которую добавил сам, — а база со старой схемой,
                # подложенная без перезапуска, до ``ensure_full_schema`` не
                # дойдёт. Поэтому до-мигрируем здесь и сразу заливаем.
                c.execute(
                    "ALTER TABLE test_history ADD COLUMN finished_at TEXT NOT NULL DEFAULT ''"
                )
                _backfill_finished_at(c, db_path)
                changed = True
            if changed:
                conn.commit()
        except sqlite3.Error:
            pass
        else:
            if db_path:
                _schema_checked.remember(db_path)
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


def resolve_student_id(
    db_path: str, klass: str, lname: str, fname: str, och: str
) -> int:
    """id ученика по ФИО и классу или 0 (публичная обёртка)."""
    if not os.path.exists(db_path):
        return 0
    conn = _connect(db_path)
    try:
        return _resolve_student_id(conn, klass, lname, fname, och)
    except sqlite3.Error:
        _reset_connection(db_path)
        return 0


def ensure_student(
    db_path: str,
    klass: str,
    lname: str,
    fname: str,
    och: str,
    academic_year: str = "",
) -> int:
    """id ученика; если такого в базе нет — добавляет его.

    Нужно импорту офлайн-результатов: без записи в ``students`` у
    ``test_history`` не будет ни ФИО, ни класса (они берутся по JOIN).
    """
    if not lname and not fname:
        return 0
    conn = _connect(db_path)
    try:
        student_id = _resolve_student_id(conn, klass, lname, fname, och)
        if student_id:
            return student_id
        c = conn.cursor()
        c.execute(
            "INSERT INTO students (klass, lname, fname, och, avg, level, skills,"
            " academic_year, school, is_exam) VALUES (?, ?, ?, ?, 0, 0, '{}', ?, '', 0)",
            (klass or "", lname or "", fname or "", och or "", academic_year or ""),
        )
        conn.commit()
        return int(c.lastrowid or 0)
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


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
    blocked: bool = False,
    anti_cheat: str = "",
    client_uid: str = "",
    finished_at: str = "",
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
        if not _table_exists(conn, db_path):
            raise RuntimeError(
                "Таблица test_history отсутствует. Запустите "
                ".any_files/add_scripts/migrate_statistic_to_db.py для её создания."
            )
        c = conn.cursor()

        # Момент сдачи: без него записи нельзя выстроить по порядку решения
        # (id варианта случайный, test_date — только дата).
        if not finished_at:
            finished_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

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
                    "computer_name, tasks, academic_year, blocked, anti_cheat, "
                    "client_uid, finished_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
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
                        1 if blocked else 0,
                        anti_cheat or "",
                        client_uid or "",
                        finished_at,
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


def find_by_client_uid(db_path: str, client_uid: str) -> int | None:
    """id записи, созданной на этом компьютере (ключ из очереди сохранения)."""
    if not client_uid:
        return None
    if not os.path.exists(db_path):
        return None
    conn = _connect(db_path)
    if not _table_exists(conn, db_path):
        return None
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id FROM test_history WHERE client_uid = ? LIMIT 1",
        (client_uid,),
    )
    row = cursor.fetchone()
    return int(row[0]) if row else None


def get_record(db_path: str, test_id: int) -> dict | None:
    """Одна запись истории теста по id — для окна разбора из «Переписки».

    Возвращает тот же набор полей, что :func:`iter_records`: задачи, балл,
    оценку, ФИО и класс ученика из JOIN. ``None`` — записи нет.
    """
    try:
        rid = int(test_id)
    except (TypeError, ValueError):
        return None
    if rid <= 0 or not os.path.exists(db_path):
        return None
    conn = _connect(db_path)
    try:
        if not _table_exists(conn, db_path):
            return None
        row = conn.execute(
            "SELECT th.id, th.student_id, th.test_date, th.duration, "
            "th.total_score, th.grade, th.theory_total, th.computer_name, "
            "th.tasks, COALESCE(s.klass,''), COALESCE(s.lname,''), "
            "COALESCE(s.fname,''), COALESCE(s.och,''), "
            "COALESCE(NULLIF(th.academic_year, ''), s.academic_year, ''), "
            "COALESCE(th.blocked, 0), COALESCE(th.anti_cheat, ''), "
            "COALESCE(th.finished_at, '') "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id "
            "WHERE th.id = ?",
            (rid,),
        ).fetchone()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return _row_to_record(row) if row is not None else None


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
        blocked,
        flags_json,
        finished_at,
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
        "blocked": bool(blocked),
        "anti_cheat": flags_json or "",
        "finished_at": finished_at or "",
    }


def iter_records(
    db_path: str,
    *,
    klass: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    academic_year: str | None = None,
    student_id: int | None = None,
    include_blocked: bool = False,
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
        if not _table_exists(conn, db_path):
            return iter(())
        c = conn.cursor()

        sql = (
            "SELECT th.id, th.student_id, th.test_date, th.duration, "
            "th.total_score, th.grade, th.theory_total, th.computer_name, "
            "th.tasks, COALESCE(s.klass,''), COALESCE(s.lname,''), "
            "COALESCE(s.fname,''), COALESCE(s.och,''), "
            "COALESCE(NULLIF(th.academic_year, ''), s.academic_year, ''), "
            "COALESCE(th.blocked, 0), COALESCE(th.anti_cheat, ''), "
            "COALESCE(th.finished_at, '') "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id"
        )
        where_sql, params = _records_where(
            klass=klass,
            date_from=date_from,
            date_to=date_to,
            academic_year=academic_year,
            student_id=student_id,
            include_blocked=include_blocked,
        )
        sql += where_sql
        sql += " ORDER BY th.test_date, th.id"

        c.execute(sql, params)
        rows = c.fetchall()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise

    return (_row_to_record(row) for row in rows)


def _records_where(
    *,
    klass: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    academic_year: str | None = None,
    student_id: int | None = None,
    include_blocked: bool = False,
    exclude_practice: bool = False,
    only_problem: bool = False,
) -> tuple[str, list]:
    """Собирает ``WHERE`` для чтения ``test_history`` вместе с параметрами.

    Общий для :func:`iter_records` и :func:`iter_records_page`, чтобы SQL
    фильтрации не разошёлся между полным чтением и постраничным.
    """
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
    if student_id is not None:
        where.append("th.student_id = ?")
        params.append(int(student_id))
    if not include_blocked:
        where.append("COALESCE(th.blocked, 0) = 0")
    if exclude_practice:
        where.append(f"NOT {_PRACTICE_SQL}")
    if only_problem:
        where.append(_PROBLEM_SQL)
    return (" WHERE " + " AND ".join(where) if where else "", params)


#: Заголовок выборки записей для страницы админки «Записи».
_EDITOR_SELECT_SQL = (
    "SELECT th.id, th.student_id, th.test_date, th.duration, "
    "th.total_score, th.grade, th.theory_total, th.computer_name, "
    "th.tasks, COALESCE(s.klass,''), COALESCE(s.lname,''), "
    "COALESCE(s.fname,''), COALESCE(s.och,''), "
    "COALESCE(NULLIF(th.academic_year, ''), s.academic_year, ''), "
    "COALESCE(th.blocked, 0), COALESCE(th.anti_cheat, ''), "
    "COALESCE(th.finished_at, '') "
    "FROM test_history th "
    "LEFT JOIN students s ON s.id = th.student_id"
)


def iter_records_page(
    db_path: str,
    *,
    limit: int,
    offset: int,
    klass: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    academic_year: str | None = None,
    student_id: int | None = None,
    include_blocked: bool = True,
    exclude_practice: bool = False,
    only_problem: bool = False,
) -> tuple[list[tuple[list[str], str]], int, float, int]:
    """Страница записей для админки «Записи» без чтения всей таблицы.

    Возвращает ``(строки, всего, средний_балл, проблемных)``:

    * ``строки`` — список ``(поля в формате statistic.txt, момент сдачи)``,
      как у :func:`iter_editor_rows`;
    * ``всего`` — число записей под фильтр (``COUNT(*)`` без LIMIT);
    * ``средний_балл`` и ``проблемных`` — сводка по всему фильтру, а не
      по странице (заменяет пересчёт по полному списку в памяти).

    Порядок строк совпадает с сортировкой списка в админке: по моменту
    сдачи (или дате) и id варианта по убыванию.
    """
    limit = max(0, int(limit))
    offset = max(0, int(offset))
    if not os.path.exists(db_path):
        return [], 0, 0.0, 0
    conn = _connect(db_path)
    try:
        if not _table_exists(conn, db_path):
            return [], 0, 0.0, 0
        where_sql, params = _records_where(
            klass=klass,
            date_from=date_from,
            date_to=date_to,
            academic_year=academic_year,
            student_id=student_id,
            include_blocked=include_blocked,
            exclude_practice=exclude_practice,
            only_problem=only_problem,
        )
        rows = conn.execute(
            _EDITOR_SELECT_SQL + where_sql + _EDITOR_ORDER_SQL + " LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        total, avg_total, problem_count = conn.execute(
            "SELECT COUNT(*), "
            "COALESCE(AVG(CAST(COALESCE(th.total_score, 0) AS INTEGER)), 0), "
            f"COALESCE(SUM(CASE WHEN {_PROBLEM_SQL} THEN 1 ELSE 0 END), 0) "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id"
            + where_sql,
            params,
        ).fetchone()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise

    page: list[tuple[list[str], str]] = []
    for row in rows:
        record = _row_to_record(row)
        page.append((_legacy_fields(record), str(record.get("finished_at") or "")))
    return page, int(total or 0), float(avg_total or 0), int(problem_count or 0)


def distinct_computer_names(db_path: str) -> list[str]:
    """Отсортированные непустые имена компьютеров из ``test_history``.

    Нужны для стабильных цветов строк: список имён должен быть одинаковым
    на любой странице, а страница теперь отдаёт лишь её записи.
    """
    if not os.path.exists(db_path):
        return []
    conn = _connect(db_path)
    try:
        if not _table_exists(conn, db_path):
            return []
        rows = conn.execute(
            "SELECT DISTINCT COALESCE(computer_name, '') FROM test_history "
            "WHERE COALESCE(computer_name, '') <> '' ORDER BY 1"
        ).fetchall()
        return [row[0] for row in rows]
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def distinct_year_sources(db_path: str) -> list[tuple[str, str]]:
    """Уникальные ``(test_date, учебный год)`` для списка годов в фильтре.

    Год может быть не заполнен в записи — тогда админка выводит его из
    даты; поэтому для восстановления списка годов нужны обе колонки.
    """
    if not os.path.exists(db_path):
        return []
    conn = _connect(db_path)
    try:
        if not _table_exists(conn, db_path):
            return []
        rows = conn.execute(
            "SELECT DISTINCT COALESCE(th.test_date, ''), "
            "COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id"
        ).fetchall()
        return [(row[0], row[1]) for row in rows]
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def recent_task_filenames(
    db_path: str, student_id: int, limit: int = 3, *, connection=None
) -> set[str]:
    """Имена файлов заданий из последних попыток ученика.

    Нужны для антиповтора: подбор варианта исключает недавние задания.
    ``tasks`` в ``test_history`` — JSON вида ``{"1": {"image": "1_1.jpg"}}``,
    поэтому значение может быть полным путём; возвращаются только имена.

    ``connection`` — готовое соединение вызывающего. Своё соединение
    открывается в режиме only-read и не выполняет миграций схемы.
    """
    if not db_path or not os.path.isfile(db_path) or not student_id:
        return set()
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 3
    if limit == 0:
        return set()

    own_connection = connection is None
    try:
        if own_connection:
            uri = sqlite_uri(db_path)
            conn = sqlite3.connect(uri, uri=True, timeout=READ_TIMEOUT)
        else:
            conn = connection
        try:
            found = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='test_history'"
            ).fetchone()
            if not found:
                return set()
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(test_history)")
            }
            order = []
            if "finished_at" in columns:
                order.append("COALESCE(finished_at, '') DESC")
            if "test_date" in columns:
                order.append("COALESCE(test_date, '') DESC")
            order.append("id DESC")
            rows = conn.execute(
                "SELECT tasks FROM test_history WHERE student_id = ? ORDER BY "
                + ", ".join(order)
                + " LIMIT ?",
                (int(student_id), limit),
            ).fetchall()
        finally:
            if own_connection:
                conn.close()
    except sqlite3.Error:
        return set()

    filenames: set[str] = set()
    for (payload,) in rows:
        try:
            tasks = json.loads(payload) if payload else {}
        except (TypeError, ValueError):
            continue
        if not isinstance(tasks, dict):
            continue
        for task in tasks.values():
            if not isinstance(task, dict):
                continue
            image = task.get("image")
            if isinstance(image, str) and image.strip():
                filename = os.path.basename(image.strip().replace("\\", "/"))
                if filename:
                    filenames.add(filename)
    return filenames


def get_anti_cheat(db_path: str, test_id: int) -> dict:
    """Флаги самостоятельности конкретного теста.

    Возвращает пустой словарь, если колонки ещё нет, запись не найдена
    или JSON повреждён — админка не должна падать из-за старых строк.
    """
    if not os.path.exists(db_path) or not test_id:
        return {}
    conn = _connect(db_path)
    try:
        if not _table_exists(conn, db_path):
            return {}
        row = conn.execute(
            "SELECT COALESCE(anti_cheat, '') FROM test_history WHERE id = ?",
            (int(test_id),),
        ).fetchone()
    except sqlite3.Error:
        _reset_connection(db_path)
        return {}
    if not row or not row[0]:
        return {}
    try:
        value = json.loads(row[0])
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def iter_chart_rows(
    db_path: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[tuple]:
    """Лёгкие строки для графиков главного экрана.

    Возвращает ``(test_date, tasks_json, theory_total, klass, lname, fname,
    och, student_id)`` — только то, что нужно графикам. Полные записи
    (:func:`iter_records`) тянут ещё ``duration``, ``computer_name``,
    ``anti_cheat`` и ``academic_year`` и разбирают лишний JSON; на сетевой
    базе это заметная часть времени открытия главного экрана.
    """
    if not os.path.exists(db_path):
        return []
    # Только чтение: открытие пишущего соединения выполняет PRAGMA
    # journal_mode/optimize, которым нужна блокировка записи. Если в этот
    # момент результат теста пишет соседняя копия, графики получали
    # «database is locked», хотя прочитать базу было можно.
    conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
    try:
        if not _table_exists(conn, db_path):
            return []
        sql = (
            "SELECT th.test_date, th.tasks, COALESCE(th.theory_total, 0), "
            "COALESCE(s.klass,''), COALESCE(s.lname,''), "
            "COALESCE(s.fname,''), COALESCE(s.och,''), th.student_id "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id "
            "WHERE COALESCE(th.blocked, 0) = 0"
        )
        params: list = []
        if date_from is not None:
            sql += " AND th.test_date >= ?"
            params.append(date_from)
        if date_to is not None:
            sql += " AND th.test_date <= ?"
            params.append(date_to)
        sql += " ORDER BY th.test_date, th.id"
        return conn.execute(sql, params).fetchall()
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass


def count_records(db_path: str, *, include_blocked: bool = False) -> int:
    """Число записей ``test_history`` без чтения и разбора JSON задач."""
    if not os.path.exists(db_path):
        return 0
    # Это экранное чтение: не открываем пишущее соединение и не выполняем
    # PRAGMA, которым нужна блокировка записи соседней копии.
    conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
    try:
        if not _table_exists(conn, db_path):
            return 0
        sql = "SELECT COUNT(*) FROM test_history"
        if not include_blocked:
            sql += " WHERE COALESCE(blocked, 0) = 0"
        return int(conn.execute(sql).fetchone()[0])
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass


def _legacy_fields(record: dict) -> list[str]:
    """Поля записи в формате ``variant/statistic.txt``: 53 базовых поля.

    Если есть задания 11+, добавляется 54-е поле с JSON. Возвращает список,
    чтобы редактор записей мог работать с полями без склейки и повторного
    ``split("|")``.
    """
    tasks = record.get("tasks") or {}

    slots: list[dict] = []
    for i in range(1, 11):
        slot = tasks.get(str(i)) or tasks.get(i) or {}
        slots.append(slot if isinstance(slot, dict) else {})

    def text(value) -> str:
        return "" if value is None else str(value)

    images = [text(slot.get("image")) for slot in slots]
    answers = [text(slot.get("answer")) for slot in slots]
    bally = [text(slot.get("is_solved", "0")) or "0" for slot in slots]
    times = [
        f"{i}-{slot.get('time', '0.00')}" for i, slot in enumerate(slots, start=1)
    ]

    theory_used_tasks = []
    for i, slot in enumerate(slots, start=1):
        try:
            count = int(slot.get("theory_used", 0) or 0)
        except (TypeError, ValueError):
            count = 0
        number = slot_task_number(str(i), slot) or i
        theory_used_tasks.extend([str(number)] * max(0, count))

    extra_tasks = {}
    for key, slot in tasks.items():
        if not isinstance(slot, dict):
            continue
        number = slot_task_number(key, slot)
        if number is not None and number > 10:
            extra_tasks[str(number)] = slot

    record_id = str(record.get("id", ""))
    if record.get("blocked") and record_id and not record_id.startswith("#"):
        record_id = "#" + record_id

    parts = [
        record_id,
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
    if extra_tasks:
        # "|" — разделитель полей; экранируем его валидной JSON-последовательностью.
        parts.append(
            json.dumps(extra_tasks, ensure_ascii=False, separators=(",", ":")).replace(
                "|", "\\u007c"
            )
        )
    return parts


def _format_legacy_line(record: dict) -> str:
    """Преобразует словарь записи в строку формата
    ``variant/statistic.txt``: 53 поля, разделённых ``|``.

    Сохраняется обратная совместимость со всеми существующими парсерами,
    которые читают строки по индексам полей.
    """
    return "|".join(_legacy_fields(record))


def iter_legacy_lines(
    db_path: str,
    academic_year: str | None = None,
    *,
    include_blocked: bool = False,
) -> Iterator[str]:
    """Слой совместимости: возвращает строки в формате старого
    ``variant/statistic.txt`` — для парсеров, которые ещё не переведены
    на работу со словарями.

    По умолчанию заблокированные записи не отдаются: они не должны
    попадать в статистику. Редактору записей нужны все записи, поэтому
    он передаёт ``include_blocked=True``.
    """
    for record in iter_records(
        db_path, academic_year=academic_year, include_blocked=include_blocked
    ):
        yield _format_legacy_line(record)


def iter_editor_rows(
    db_path: str,
    *,
    include_blocked: bool = False,
) -> Iterator[tuple[list[str], str]]:
    """Поля записи и момент сдачи — для списка в админке.

    Редактору записей нужен порядок решения вариантов, а он живёт в
    ``finished_at``; в legacy-поля это значение не попадает, чтобы не
    ломать разбор строк по индексам.
    """
    for record in iter_records(db_path, include_blocked=include_blocked):
        yield _legacy_fields(record), str(record.get("finished_at") or "")


def iter_legacy_rows(
    db_path: str,
    academic_year: str | None = None,
    *,
    include_blocked: bool = False,
) -> Iterator[list[str]]:
    """Как :func:`iter_legacy_lines`, но отдаёт список полей записи.

    Нужен редактору записей: ему важны отдельные поля, а не строка с ``|``,
    поэтому лишняя склейка и обратный ``split`` не выполняются.
    """
    for record in iter_records(
        db_path, academic_year=academic_year, include_blocked=include_blocked
    ):
        yield _legacy_fields(record)


def read_legacy_lines(
    db_path: str,
    academic_year: str | None = None,
    *,
    include_blocked: bool = False,
) -> list:
    """Удобная обёртка над :func:`iter_legacy_lines`, возвращающая список."""
    return list(
        iter_legacy_lines(
            db_path, academic_year=academic_year, include_blocked=include_blocked
        )
    )


def _parse_legacy_line(parts: list) -> dict | None:
    """Парсит строку из старого ``statistic.txt`` (split по ``|``).

    Возвращает словарь, готовый к подаче в :func:`insert_test_record`,
    или ``None``, если строку нельзя распарсить.
    """
    if len(parts) < 49:
        return None
    raw_id = str(parts[0]).strip()
    blocked = raw_id.startswith("#")
    try:
        variant_id = int(raw_id.lstrip("#").strip())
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

    if len(parts) > LEGACY_EXTRA_TASKS_FIELD:
        try:
            extra = json.loads(parts[LEGACY_EXTRA_TASKS_FIELD])
        except (TypeError, ValueError):
            extra = None
        if isinstance(extra, dict):
            for key, slot in extra.items():
                try:
                    number = int(key)
                except (TypeError, ValueError):
                    continue
                if number > 10 and isinstance(slot, dict):
                    tasks[str(number)] = slot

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
        "blocked": blocked,
    }


def used_variant_ids(db_path: str) -> set:
    """Возвращает множество уже занятых идентификаторов вариантов.

    Если таблицы нет — возвращает пустое множество (без создания схемы).
    """
    if not os.path.exists(db_path):
        return set()
    # Короткий таймаут: это чтение по нажатию кнопки, ждать занятую базу
    # полминуты нельзя — интерфейс сообщит о занятости сразу.
    conn = get_connection(db_path, timeout=READ_TIMEOUT)
    try:
        if not _table_exists(conn, db_path):
            return set()
        c = conn.cursor()
        c.execute("SELECT id FROM test_history")
        return {int(row[0]) for row in c.fetchall() if row[0] is not None}
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def is_variant_used(db_path: str, variant_id: int) -> bool:
    """Проверяет, есть ли ``variant_id`` в ``test_history`` без загрузки всей таблицы."""
    if not os.path.isfile(db_path):
        return False
    from app.core.db_pool import open_read_connection

    conn = open_read_connection(db_path, timeout=READ_TIMEOUT)
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='test_history' LIMIT 1"
        ).fetchone()
        if not has_table:
            return False
        row = conn.execute(
            "SELECT 1 FROM test_history WHERE id = ? LIMIT 1",
            (int(variant_id),),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def get_max_rowid(db_path: str) -> int:
    """Возвращает максимальный ``rowid`` таблицы ``test_history``."""
    if not os.path.exists(db_path):
        return 0
    conn = _connect(db_path)
    try:
        if not _table_exists(conn, db_path):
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
        if not _table_exists(conn, db_path):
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


def _next_variant_id(used: set[int]) -> int:
    """Подбирает свободный id варианта, не пересекаясь с ``used``."""
    for _ in range(1000):
        candidate = random.randint(VARIANT_ID_MIN, VARIANT_ID_MAX)
        if candidate not in used:
            return candidate
    return max(used, default=VARIANT_ID_MIN - 1) + 1


def save_legacy_lines(db_path: str, lines: Iterable) -> int:
    """Сохраняет историю из набора строк/списков старого формата.

    В отличие от прежней реализации не делает ``DELETE FROM test_history``:
    существующие записи обновляются адресно по ``id``, отсутствующие в
    наборе удаляются, новые вставляются. Блокировка записи хранится в
    колонке ``blocked``, а не в текстовом префиксе ``#``.

    Строки, которые не удалось разобрать, но у которых читается числовой
    ``id``, сохраняются без изменений — это защищает от молчаливой потери
    данных при неожиданном формате.

    Возвращает количество вставленных записей.
    """
    conn = _connect(db_path)
    inserted = 0
    deleted_ids: set[int] = set()
    try:
        if not _table_exists(conn, db_path):
            raise RuntimeError(
                "Таблица test_history отсутствует. Запустите "
                ".any_files/add_scripts/migrate_statistic_to_db.py для её создания."
            )
        c = conn.cursor()

        old_records: dict[int, dict] = {}
        try:
            c.execute(
                "SELECT id, student_id, tasks, academic_year, COALESCE(blocked, 0) "
                "FROM test_history"
            )
            for r in c.fetchall():
                old_records[int(r[0])] = {
                    "student_id": int(r[1]) if r[1] else 0,
                    "tasks_json": r[2] or "{}",
                    "academic_year": r[3] or "",
                    "blocked": bool(r[4]),
                }
        except sqlite3.Error:
            old_records = {}

        parsed_entries: list[dict] = []
        preserved_ids: set[int] = set()
        seen_ids: set[int] = set()
        for entry in lines:
            if isinstance(entry, str):
                parts = [p.strip() for p in entry.strip().split("|")]
            else:
                parts = [str(p).strip() for p in entry]
            if not parts or not parts[0]:
                continue
            parsed = _parse_legacy_line(parts)
            if parsed is None:
                raw_id = str(parts[0]).lstrip("#").strip()
                if raw_id.isdigit():
                    preserved_ids.add(int(raw_id))
                continue
            new_id = int(parsed["id"])
            if new_id in seen_ids:
                new_id = _next_variant_id(set(old_records) | seen_ids)
                parsed["id"] = new_id
            seen_ids.add(new_id)
            parsed_entries.append(parsed)

        # Кэши на время импорта: ФИО и учебный год ученика не меняются внутри
        # save_legacy_lines, поэтому запрос на каждую строку заменяется одним
        # запросом на ученика.
        student_id_cache: dict[tuple, int] = {}
        student_year_cache: dict[int, str] = {}

        for parsed in parsed_entries:
            new_id = int(parsed["id"])
            old = old_records.get(new_id)
            student_key = (
                parsed["klass"], parsed["lname"],
                parsed["fname"], parsed["och"],
            )
            if student_key in student_id_cache:
                student_id = student_id_cache[student_key]
            else:
                student_id = _resolve_student_id(
                    conn, parsed["klass"], parsed["lname"],
                    parsed["fname"], parsed["och"],
                )
                student_id_cache[student_key] = student_id
            if not student_id and old:
                student_id = old["student_id"]

            ay = str(parsed.get("academic_year") or "")
            if not ay and old:
                ay = old["academic_year"]
            if not ay and student_id:
                if student_id not in student_year_cache:
                    try:
                        c.execute(
                            "SELECT academic_year FROM students WHERE id = ?",
                            (student_id,),
                        )
                        srow = c.fetchone()
                        student_year_cache[student_id] = (
                            str(srow[0]) if srow and srow[0] else ""
                        )
                    except sqlite3.Error:
                        student_year_cache[student_id] = ""
                ay = student_year_cache[student_id]

            payload = json.dumps(parsed["tasks"], ensure_ascii=False)
            blocked = 1 if parsed.get("blocked") else 0
            if old is None:
                c.execute(
                    "INSERT INTO test_history (id, student_id, test_date, "
                    "duration, total_score, grade, theory_total, "
                    "computer_name, tasks, academic_year, blocked) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        new_id,
                        student_id,
                        parsed["test_date"],
                        parsed["duration"],
                        parsed["total_score"],
                        parsed["grade"],
                        parsed["theory_total"],
                        parsed["computer_name"],
                        payload,
                        ay or "",
                        blocked,
                    ),
                )
                inserted += 1
            else:
                c.execute(
                    "UPDATE test_history SET student_id=?, test_date=?, "
                    "duration=?, total_score=?, grade=?, theory_total=?, "
                    "computer_name=?, tasks=?, academic_year=?, blocked=? "
                    "WHERE id=?",
                    (
                        student_id,
                        parsed["test_date"],
                        parsed["duration"],
                        parsed["total_score"],
                        parsed["grade"],
                        parsed["theory_total"],
                        parsed["computer_name"],
                        payload,
                        ay or "",
                        blocked,
                        new_id,
                    ),
                )

        deleted_ids = set(old_records) - seen_ids - preserved_ids
        for vid in deleted_ids:
            old = old_records[vid]
            if old["student_id"] and old["tasks_json"]:
                try:
                    tasks = json.loads(old["tasks_json"])
                except json.JSONDecodeError:
                    tasks = {}
                _decrease_skills_for_tasks(conn, old["student_id"], tasks)
            c.execute("DELETE FROM test_history WHERE id = ?", (vid,))

        conn.commit()
    except sqlite3.Error:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        _reset_connection(db_path)
        raise

    # Черновики удалённых вариантов чистим после успешного коммита.
    try:
        from app.core import drafts_repo
        for vid in deleted_ids:
            drafts_repo.delete_drafts_for_test(os.path.dirname(db_path), vid)
        drafts_repo.cleanup_orphan_drafts(os.path.dirname(db_path))
    except Exception as ex:
        print(f"[test_history_repo] Error cleaning up orphan drafts: {ex}")
    return inserted


def replace_all_from_legacy_lines(db_path: str, lines: Iterable) -> int:
    """Совместимая обёртка над :func:`save_legacy_lines`.

    Исторически функция перезаписывала таблицу целиком. Теперь сохранение
    адресное: это исключает потерю блокированных и нераспознанных записей.
    """
    return save_legacy_lines(db_path, lines)


# Потолок числа параметров в SQLite до 3.32 — 999; чанк по 500 укладывается
# в любой сборке и держит запрос коротким для сетевой базы.
_TASK_SKILL_CHUNK = 500


def _load_task_skill_map(conn: sqlite3.Connection, task_ids: Iterable[str]) -> dict:
    """Словарь ``{task_id: [skill_id, ...]}`` одним запросом на чанк.

    Раньше на каждое задание шёл отдельный SELECT: удаление записи с 10
    заданиями и импорт легаси-строк давали по запросу на задание.
    """
    unique_ids = list(dict.fromkeys(task_ids))
    skills_by_task: dict[str, list] = {}
    if not unique_ids:
        return skills_by_task
    c = conn.cursor()
    for start in range(0, len(unique_ids), _TASK_SKILL_CHUNK):
        chunk = unique_ids[start : start + _TASK_SKILL_CHUNK]
        placeholders = ",".join("?" for _ in chunk)
        c.execute(
            f"SELECT task_id, skill_id FROM task_skills "
            f"WHERE task_id IN ({placeholders})",
            chunk,
        )
        for task_id, skill_id in c.fetchall():
            skills_by_task.setdefault(str(task_id), []).append(skill_id)
    return skills_by_task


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
    # task_id нужны только для решённых заданий с картинкой — собираем их
    # заранее и читаем навыки одним запросом на чанк.
    solved_task_ids = []
    for task_num, task_data in tasks.items():
        if not isinstance(task_data, dict):
            continue
        if not task_data.get("is_solved", 0):
            continue
        image = task_data.get("image", "")
        if not image:
            continue
        number = slot_task_number(task_num, task_data)
        if number is None:
            continue
        solved_task_ids.append(f"{number}/{image}")
    skills_by_task = _load_task_skill_map(conn, solved_task_ids)

    for task_num, task_data in tasks.items():
        if not isinstance(task_data, dict):
            continue
        is_solved = task_data.get("is_solved", 0)
        if not is_solved:
            continue
        theory_used = slot_theory_used(task_data)
        image = task_data.get("image", "")
        if not image:
            continue
        number = slot_task_number(task_num, task_data)
        if number is None:
            continue
        task_id = f"{number}/{image}"
        skill_rows = skills_by_task.get(task_id)
        if not skill_rows:
            continue

        delta = skill_step(theory_used)
        seen: set = set()
        for skill_id in skill_rows:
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
        if not _table_exists(conn, db_path):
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
    "is_practice_record",
    "iter_records",
    "iter_records_page",
    "iter_legacy_lines",
    "read_legacy_lines",
    "recent_task_filenames",
    "save_legacy_lines",
    "replace_all_from_legacy_lines",
    "used_variant_ids",
    "get_max_rowid",
    "existing_classes",
    "distinct_computer_names",
    "distinct_year_sources",
    "VARIANT_ID_MIN",
    "VARIANT_ID_MAX",
]
