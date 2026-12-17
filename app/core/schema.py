"""Полная схема ``database.db`` и безопасные миграции колонок.

Существующие базы проходят только через ``CREATE ... IF NOT EXISTS`` и
добавление недостающих колонок — данные не пересоздаются. Новые базы
получают все таблицы, которые использует приложение.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time

#: 2 — добавлена колонка test_history.finished_at (момент сдачи);
#: 3 — добавлена колонка tasks.active (задание участвует в тестах).
#: 4 — добавлена колонка messages.review_test_id (ссылка на разбор теста).
#: Под индексы версию не поднимаем: быстрый путь ``ensure_full_schema`` уже
#: сверяет их имена по ``sqlite_master``, поэтому недособранная база уйдёт в
#: полную миграцию сама, а готовая не заплатит ни одного лишнего запроса.
SCHEMA_VERSION = 4

#: Сколько ждать быструю проверку схемы. Если база занята, ждать 15 секунд
#: на каждую таблицу бессмысленно: приложение должно открыться и показать
#: «база занята», а миграцию можно повторить позже.
FAST_PROBE_TIMEOUT = 1.0


class DbBusy(sqlite3.OperationalError):
    """База занята другой копией: миграцию сейчас выполнять нельзя.

    Наследуется от ``sqlite3.OperationalError`` намеренно: старые вызовы,
    которые ловят ``sqlite3.Error``, продолжают работать, а вызывающий код
    может отличить занятость от настоящей ошибки схемы.
    """

_MAIN_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lname TEXT NOT NULL,
        fname TEXT NOT NULL,
        och TEXT,
        avg REAL DEFAULT 0.0,
        level INTEGER DEFAULT 0,
        skills TEXT DEFAULT '{}',
        klass TEXT NOT NULL DEFAULT '',
        academic_year TEXT NOT NULL DEFAULT '',
        school TEXT NOT NULL DEFAULT '',
        plant_stage INTEGER NOT NULL DEFAULT 0,
        is_exam INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_type INTEGER NOT NULL,
        skill_name TEXT UNIQUE NOT NULL,
        priority TEXT DEFAULT 'средний',
        reference_priority TEXT DEFAULT 'средний'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS task_skills (
        task_id TEXT NOT NULL,
        skill_id INTEGER NOT NULL,
        weight REAL NOT NULL,
        PRIMARY KEY (task_id, skill_id),
        FOREIGN KEY (skill_id) REFERENCES skills (skill_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS messages (
        message_id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_type TEXT NOT NULL,
        sender_id INTEGER,
        student_id INTEGER NOT NULL,
        message_text TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        task_image TEXT,
        reply_to_message_id INTEGER,
        review_test_id INTEGER
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        image_path TEXT NOT NULL UNIQUE,
        answer TEXT NOT NULL DEFAULT '',
        level INTEGER NOT NULL DEFAULT 0,
        reference_level INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS computer_names (
        computer_name TEXT PRIMARY KEY,
        display_name  TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS test_history (
        id INTEGER PRIMARY KEY,
        student_id INTEGER NOT NULL,
        test_date TEXT NOT NULL,
        duration TEXT,
        total_score INTEGER DEFAULT 0,
        grade INTEGER DEFAULT 0,
        theory_total INTEGER DEFAULT 0,
        computer_name TEXT,
        tasks TEXT NOT NULL DEFAULT '{}',
        academic_year TEXT NOT NULL DEFAULT '',
        blocked INTEGER NOT NULL DEFAULT 0,
        anti_cheat TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (student_id) REFERENCES students(id)
    )
    """,
)

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_messages_student ON messages(student_id)",
    "CREATE INDEX IF NOT EXISTS idx_messages_unread ON messages(student_id, is_read)",
    # Не уникальный: в старых базах встречаются повторяющиеся image_path.
    # Уникальный индекс тогда не создаётся, а проверка готовности схемы
    # снова и снова запускает полную миграцию — на сетевой папке это
    # заканчивается зависшей записью и «база заблокирована» у всего класса.
    # Для поиска достаточно обычного индекса.
    "CREATE INDEX IF NOT EXISTS idx_tasks_image_path ON tasks(image_path)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_active ON tasks(active)",
    "CREATE INDEX IF NOT EXISTS idx_test_history_student ON test_history(student_id)",
    "CREATE INDEX IF NOT EXISTS idx_test_history_date ON test_history(test_date)",
    # Поиск ученика идёт как COALESCE(klass,'')/COALESCE(och,'')=? — SQLite
    # сопоставляет выражение с индексом текстуально, поэтому индексируются
    # сами выражения, а не колонки. Порядок такой, чтобы префикс
    # (lname, fname, och) обслуживал ещё и импорт без класса.
    "CREATE INDEX IF NOT EXISTS idx_students_lname_fname_och_klass "
    "ON students(lname, fname, COALESCE(och, ''), COALESCE(klass, ''))",
    # Отчёты по навыкам джойнят task_skills по skill_id, а первичный ключ
    # покрывает только (task_id, skill_id).
    "CREATE INDEX IF NOT EXISTS idx_task_skills_skill_id "
    "ON task_skills(skill_id)",
    # Последние работы ученика сортируются по выражениям
    # COALESCE(finished_at,'')/COALESCE(test_date,''): индекс по выражениям
    # отдаёт порядок сразу и убирает temp b-tree из сортировки.
    "CREATE INDEX IF NOT EXISTS idx_test_history_student_finished_at "
    "ON test_history(student_id, COALESCE(finished_at, ''), COALESCE(test_date, ''))",
    # Чат: выборка последних сообщений ученика по времени.
    "CREATE INDEX IF NOT EXISTS idx_messages_student_timestamp "
    "ON messages(student_id, timestamp)",
    # Справочник навыков: фильтр по типу задания и сортировка по названию.
    "CREATE INDEX IF NOT EXISTS idx_skills_task_type_skill_name "
    "ON skills(task_type, skill_name)",
    # Списки классов и учеников за учебный год.
    "CREATE INDEX IF NOT EXISTS idx_students_year_klass "
    "ON students(academic_year, klass)",
    # Фильтры записей по компьютеру и подсчёт заблокированных попыток.
    "CREATE INDEX IF NOT EXISTS idx_test_history_computer_name "
    "ON test_history(computer_name)",
    "CREATE INDEX IF NOT EXISTS idx_test_history_blocked_student "
    "ON test_history(blocked, student_id)",
)


def _index_names() -> tuple[str, ...]:
    """Имена индексов из ``_INDEXES`` для проверки готовности схемы."""
    names: list[str] = []
    for statement in _INDEXES:
        match = re.search(r"INDEX\s+IF\s+NOT\s+EXISTS\s+(\w+)", statement, re.I)
        if match:
            names.append(match.group(1))
    return tuple(names)


#: Имена индексов в том же порядке, что и ``_INDEXES``.
_INDEX_NAMES = _index_names()


def _missing_indexes(conn: sqlite3.Connection) -> set[str]:
    """Каких индексов из ``_INDEXES`` нет в ``sqlite_master``."""
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        ).fetchall()
    }
    return {name for name in _INDEX_NAMES if name not in existing}


def ensure_indexes(conn: sqlite3.Connection) -> tuple[list[str], list[str]]:
    """Создаёт недостающие индексы из ``_INDEXES``, ничего не удаляя.

    Идемпотентна: присутствие проверяется одним запросом к ``sqlite_master``,
    поэтому повторный вызов на готовой базе — одно чтение и ни одной записи.
    Возвращает ``(созданные, уже существующие)``. Коммит остаётся вызывающему:
    внутри миграции индексы должны попасть в ту же транзакцию.
    """
    existing = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        ).fetchall()
    }
    created: list[str] = []
    present: list[str] = []
    for name, statement in zip(_INDEX_NAMES, _INDEXES):
        if name in existing:
            present.append(name)
            continue
        try:
            conn.execute(statement)
        except sqlite3.IntegrityError as exc:
            # Индекс (обычно уникальный) не создаётся из-за дублей в данных.
            # Не глотаем молча: база остаётся без индекса, и это видно в журнале.
            print(f"[schema] индекс {name} не создан: {exc}")
            continue
        created.append(name)
    return created, present


_STUDENTS_COLUMNS = {
    "klass": "TEXT NOT NULL DEFAULT ''",
    "academic_year": "TEXT NOT NULL DEFAULT ''",
    "school": "TEXT NOT NULL DEFAULT ''",
    "plant_stage": "INTEGER NOT NULL DEFAULT 0",
    "is_exam": "INTEGER NOT NULL DEFAULT 0",
    "skills": "TEXT DEFAULT '{}'",
}

_TEST_HISTORY_COLUMNS = {
    "duration": "TEXT",
    "total_score": "INTEGER DEFAULT 0",
    "grade": "INTEGER DEFAULT 0",
    "theory_total": "INTEGER DEFAULT 0",
    "computer_name": "TEXT",
    "tasks": "TEXT NOT NULL DEFAULT '{}'",
    "academic_year": "TEXT NOT NULL DEFAULT ''",
    "blocked": "INTEGER NOT NULL DEFAULT 0",
    "anti_cheat": "TEXT NOT NULL DEFAULT ''",
    # Момент сдачи ("YYYY-MM-DDTHH:MM:SS"). Нужен, чтобы записи выстраивались
    # по порядку решения, а не по номеру варианта: id варианта случайный.
    "finished_at": "TEXT NOT NULL DEFAULT ''",
}

_TASKS_COLUMNS = {
    "answer": "TEXT NOT NULL DEFAULT ''",
    "level": "INTEGER NOT NULL DEFAULT 0",
    "reference_level": "INTEGER NOT NULL DEFAULT 0",
    # 1 — задание может попасть в вариант, 0 — выключено в редакторе.
    "active": "INTEGER NOT NULL DEFAULT 1",
}


def database_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_columns(
    conn: sqlite3.Connection, table: str, required: dict[str, str]
) -> set[str]:
    """Добавляет недостающие колонки и возвращает их имена."""
    existing = _columns(conn, table)
    added: set[str] = set()
    for name, definition in required.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            added.add(name)
    return added


def _backfill_finished_at(conn: sqlite3.Connection, base_path: str) -> None:
    """Проставляет момент сдачи старым записям по журналу действий.

    В ``app_log`` каждая сдача оставила строку «Тест завершён: … вариант
    №<id>» со временем. Журнал короче истории тестов, поэтому у старых
    записей время остаётся пустым — они встают по дате. Журнал теперь в
    отдельной ``logs.db``, но у старых папок читается из ``database.db``.
    """
    from app.core import log_repo

    try:
        stamps = log_repo.finished_at_stamps(base_path)
    except Exception:
        return
    for variant_id, stamp in stamps.items():
        try:
            conn.execute(
                "UPDATE test_history SET finished_at = ? "
                "WHERE id = ? AND COALESCE(finished_at, '') = ''",
                (stamp, variant_id),
            )
        except sqlite3.Error:
            continue


def _is_busy_error(exc: BaseException) -> bool:
    """Похоже ли исключение SQLite на занятую базу."""
    text = str(exc).lower()
    return "locked" in text or "заблокирован" in text


def ensure_full_schema(base_path: str, *, timeout: float = 15.0) -> str:
    """Создаёт/дополняет ``database.db`` и возвращает путь к ней.

    ``DbBusy`` — база занята другой копией: полную миграцию не начинаем,
    иначе каждый ``CREATE TABLE IF NOT EXISTS`` ждёт весь ``timeout``.

    Вся миграция идёт одной транзакцией ``BEGIN IMMEDIATE``: при сбое
    откатываются и изменения схемы, и ``user_version``. База не остаётся
    наполовину обновлённой, поэтому следующая попытка начинает с чистого
    состояния, а не повторяет половину работы.
    """
    os.makedirs(base_path, exist_ok=True)
    db_path = database_path(base_path)
    # Быстрый путь для сетевой папки: если схема уже актуальна, не выполняем
    # ни CREATE TABLE, ни ALTER, ни PRAGMA-запись — только читаем
    # user_version и проверяем наличие индексов. Одного user_version мало:
    # индексы могли появиться в более новой версии программы.
    #
    # Если версия схемы уже актуальна, но индексов не хватает, чиним только
    # индексы. Полную миграцию в этом случае запускать нельзя: один индекс,
    # который не создаётся (например, из-за дублей), иначе заставляет каждую
    # копию при каждом запуске выполнять десятки CREATE/ALTER и надолго
    # занимать сетевую базу.
    if os.path.exists(db_path):
        probe = None
        try:
            probe = sqlite3.connect(db_path, timeout=min(timeout, FAST_PROBE_TIMEOUT))
            try:
                version = int(probe.execute("PRAGMA user_version").fetchone()[0])
                missing = _missing_indexes(probe)
                if version >= SCHEMA_VERSION:
                    if not missing:
                        return db_path
                    try:
                        probe.execute("BEGIN IMMEDIATE")
                    except sqlite3.OperationalError as exc:
                        if _is_busy_error(exc):
                            raise DbBusy(str(exc)) from exc
                        raise
                    try:
                        ensure_indexes(probe)
                        probe.commit()
                    except sqlite3.OperationalError as exc:
                        if _is_busy_error(exc):
                            raise DbBusy(str(exc)) from exc
                        print(f"[schema] индексы не обновлены: {exc}")
                    finally:
                        try:
                            probe.rollback()
                        except sqlite3.Error:
                            pass
                    return db_path
                # Схема устарела. Миграция ниже сама возьмёт блокировку
                # записи и дождётся соседнюю копию: предварительная проба
                # ``BEGIN IMMEDIATE`` с коротким таймаутом обрывала запуск,
                # если другая копия как раз завершала миграцию.
            finally:
                probe.close()
        except sqlite3.OperationalError as exc:
            if _is_busy_error(exc):
                raise DbBusy(str(exc)) from exc
        except (sqlite3.Error, TypeError, ValueError):
            pass

    started = time.monotonic()
    before_version = 0
    conn = sqlite3.connect(db_path, timeout=timeout, isolation_level=None)
    try:
        try:
            # Одна явная транзакция на всю миграцию: DDL и обновления данных
            # либо применяются все вместе, либо откатываются. Так сбой на
            # середине не оставляет базу с наполовину новой схемой и старым
            # ``user_version`` — именно это раньше заставляло миграцию
            # повторяться при каждом запуске.
            conn.execute("BEGIN IMMEDIATE")
            before_version = int(
                conn.execute("PRAGMA user_version").fetchone()[0]
            )
            # Пока ждали блокировку, соседняя копия могла уже обновить схему.
            # Повторно проверяем версию под записью: тогда полная миграция не
            # выполняется второй раз и блокировка отпускается сразу.
            if before_version >= SCHEMA_VERSION:
                conn.execute("ROLLBACK")
                print(
                    f"[schema] миграцию выполнила другая копия: "
                    f"версия {before_version}"
                )
                return db_path

            for statement in _MAIN_SCHEMA:
                conn.execute(statement)

            students_added = _add_columns(conn, "students", _STUDENTS_COLUMNS)
            if "plant_stage" in students_added:
                conn.execute(
                    """
                    UPDATE students SET plant_stage = (
                        SELECT CASE WHEN COUNT(*) > 28 THEN 28 ELSE COUNT(*) END
                        FROM test_history
                        WHERE test_history.student_id = students.id
                        AND test_history.grade > 2
                    )
                    """
                )

            history_added = _add_columns(conn, "test_history", _TEST_HISTORY_COLUMNS)
            if "finished_at" in history_added:
                _backfill_finished_at(conn, base_path)
            if "academic_year" in history_added:
                conn.execute(
                    """
                    UPDATE test_history
                    SET academic_year = COALESCE(
                        (SELECT students.academic_year FROM students
                         WHERE students.id = test_history.student_id),
                        ''
                    )
                    WHERE academic_year = '' OR academic_year IS NULL
                    """
                )

            _add_columns(conn, "tasks", _TASKS_COLUMNS)
            _add_columns(
                conn,
                "messages",
                {
                    "task_image": "TEXT",
                    "reply_to_message_id": "INTEGER",
                    "review_test_id": "INTEGER",
                },
            )

            # Индексы создаёт общая идемпотентная функция: её же зовёт
            # tools/ensure_indexes.py на живой базе без полной миграции.
            ensure_indexes(conn)

            # Версию поднимаем только после индексов: при их отсутствии
            # быстрый путь на следующем запуске снова пойдёт полной миграцией.
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
    except sqlite3.OperationalError as exc:
        if _is_busy_error(exc):
            raise DbBusy(str(exc)) from exc
        raise
    finally:
        conn.close()
    print(
        f"[schema] миграция {before_version}→{SCHEMA_VERSION}: "
        f"{time.monotonic() - started:.1f} с"
    )
    return db_path


def schema_version(base_path: str) -> int:
    """Версия схемы из ``PRAGMA user_version`` (0 для старых баз)."""
    db_path = database_path(base_path)
    if not os.path.isfile(db_path):
        return 0
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()
