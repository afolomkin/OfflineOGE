"""Состояние базы: размеры, счётчики, целостность и осиротевшие записи.

Используется страницей админки «Здоровье базы». Всё чтение — только
``SELECT``; единственная запись — :func:`delete_orphan_tests`, которую
вызывает учитель вручную после подтверждения (перед ней страница делает
резервную копию).
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

from app.core import db_guard
from app.core.backup import check_integrity
from app.core.db_pool import sqlite_uri


@dataclass(frozen=True)
class CountItem:
    """Счётчик строк таблицы для сводки."""

    title: str
    table: str
    count: int


@dataclass(frozen=True)
class OrphanTest:
    """Запись теста, у которой нет ученика."""

    id: int
    student_id: int
    test_date: str


@dataclass(frozen=True)
class DuplicateGroup:
    """Ученики с одинаковыми ФИО, классом и учебным годом."""

    fio: str
    klass: str
    academic_year: str
    ids: tuple[int, ...]

    @property
    def count(self) -> int:
        return len(self.ids)


@dataclass(frozen=True)
class HealthReport:
    database_size: int = 0
    drafts_size: int = 0
    logs_size: int = 0
    counts: tuple[CountItem, ...] = ()
    orphan_count: int = 0
    orphan_examples: tuple[OrphanTest, ...] = ()
    duplicates: tuple[DuplicateGroup, ...] = ()
    integrity_ok: bool = True
    integrity_message: str = ""
    schema_version: int = 0
    error: str = ""


def _database_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db")


def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _connect(base_path: str) -> sqlite3.Connection | None:
    path = _database_path(base_path)
    if not base_path or not os.path.isfile(path):
        return None
    try:
        return sqlite3.connect(sqlite_uri(path), uri=True, timeout=0.5)
    except sqlite3.Error:
        return None


def _count(conn: sqlite3.Connection, table: str, where: str = "") -> int:
    try:
        suffix = f" WHERE {where}" if where else ""
        row = conn.execute(f"SELECT COUNT(*) FROM {table}{suffix}").fetchone()
    except sqlite3.Error:
        return 0
    return int(row[0]) if row else 0


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    try:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone() is not None
    except sqlite3.Error:
        return False


def count_items(conn: sqlite3.Connection) -> tuple[CountItem, ...]:
    """Основные счётчики: что и сколько лежит в базе."""
    items: list[CountItem] = []
    if _table_exists(conn, "students"):
        items.append(CountItem("Ученики", "students", _count(conn, "students")))
    if _table_exists(conn, "test_history"):
        items.append(
            CountItem(
                "Тесты",
                "test_history",
                _count(conn, "test_history", "blocked = 0"),
            )
        )
        items.append(
            CountItem(
                "Тренировки",
                "test_history",
                _count(conn, "test_history", "blocked = 1"),
            )
        )
    if _table_exists(conn, "tasks"):
        items.append(CountItem("Задания", "tasks", _count(conn, "tasks")))
    if _table_exists(conn, "skills"):
        items.append(CountItem("Навыки", "skills", _count(conn, "skills")))
    if _table_exists(conn, "messages"):
        items.append(CountItem("Сообщения", "messages", _count(conn, "messages")))
    return tuple(items)


def log_counts(base_path: str, fallback: sqlite3.Connection | None = None) -> tuple[CountItem, ...]:
    """Счётчики журнала и ошибок — из ``logs.db``, иначе из старой базы.

    ``fallback`` — открытое соединение с ``database.db``: до переноса журнал
    лежал там, и страница «Здоровье базы» должна показывать его и в старой
    папке.
    """
    from app.core import log_repo

    conn = None
    path = log_repo.get_logs_db_path(base_path)
    if os.path.isfile(path):
        try:
            conn = sqlite3.connect(sqlite_uri(path, mode="ro"), uri=True, timeout=0.5)
        except sqlite3.Error:
            conn = None
    owned = conn is not None
    if conn is None:
        conn = fallback
    if conn is None:
        return ()
    items: list[CountItem] = []
    try:
        if _table_exists(conn, "app_log"):
            items.append(CountItem("Записи журнала", "app_log", _count(conn, "app_log")))
        if _table_exists(conn, "task_mistakes"):
            items.append(
                CountItem(
                    "Ошибки учеников",
                    "task_mistakes",
                    _count(conn, "task_mistakes"),
                )
            )
    finally:
        if owned:
            conn.close()
    return tuple(items)


def orphan_count(conn: sqlite3.Connection) -> int:
    """Сколько записей ``test_history`` ссылаются на несуществующего ученика."""
    if not (_table_exists(conn, "test_history") and _table_exists(conn, "students")):
        return 0
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM test_history t "
            "LEFT JOIN students s ON s.id = t.student_id "
            "WHERE s.id IS NULL"
        ).fetchone()
    except sqlite3.Error:
        return 0
    return int(row[0]) if row else 0


def orphan_tests(conn: sqlite3.Connection, limit: int = 200) -> tuple[OrphanTest, ...]:
    """Примеры осиротевших записей, новые сверху."""
    if not (_table_exists(conn, "test_history") and _table_exists(conn, "students")):
        return ()
    try:
        rows = conn.execute(
            "SELECT t.id, t.student_id, COALESCE(t.test_date, '') "
            "FROM test_history t "
            "LEFT JOIN students s ON s.id = t.student_id "
            "WHERE s.id IS NULL "
            "ORDER BY t.test_date DESC, t.id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    except sqlite3.Error:
        return ()
    return tuple(
        OrphanTest(id=int(row[0]), student_id=int(row[1]), test_date=str(row[2]))
        for row in rows
    )


def duplicate_students(conn: sqlite3.Connection) -> tuple[DuplicateGroup, ...]:
    """Возможные дубликаты: одинаковые ФИО, класс и учебный год."""
    if not _table_exists(conn, "students"):
        return ()
    try:
        rows = conn.execute(
            "SELECT lname, fname, COALESCE(och, ''), COALESCE(klass, ''), "
            "COALESCE(academic_year, ''), GROUP_CONCAT(id) "
            "FROM students "
            "GROUP BY lname, fname, COALESCE(och, ''), COALESCE(klass, ''), "
            "COALESCE(academic_year, '') "
            "HAVING COUNT(*) > 1 "
            "ORDER BY COUNT(*) DESC, lname"
        ).fetchall()
    except sqlite3.Error:
        return ()
    groups: list[DuplicateGroup] = []
    for row in rows:
        ids = tuple(int(part) for part in str(row[5]).split(",") if part.strip())
        groups.append(
            DuplicateGroup(
                fio=" ".join(part for part in (row[0], row[1], row[2]) if part),
                klass=str(row[3]),
                academic_year=str(row[4]),
                ids=ids,
            )
        )
    return tuple(groups)


def schema_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("PRAGMA user_version").fetchone()
    except sqlite3.Error:
        return 0
    return int(row[0]) if row else 0


def build_report(base_path: str, *, orphan_limit: int = 200) -> HealthReport:
    """Полный снимок состояния базы. Никогда не бросает исключений."""
    database = _database_path(base_path)
    drafts = os.path.join(base_path, "drafts.db")
    logs = os.path.join(base_path, "logs.db")
    if not base_path or not os.path.isfile(database):
        return HealthReport(
            integrity_ok=False,
            integrity_message="файл базы не найден",
            error="база не найдена",
        )

    conn = _connect(base_path)
    if conn is None:
        return HealthReport(
            integrity_ok=False,
            integrity_message="не удалось открыть базу",
            error="не удалось открыть базу",
        )
    # Быстрая проверка «база вообще читается»: на занятой базе каждый
    # следующий SELECT ждал бы свой таймаут, и страница открывалась бы
    # десятки секунд — ровно тогда, когда она нужнее всего.
    try:
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
    except sqlite3.Error as exc:
        conn.close()
        return HealthReport(
            database_size=_file_size(database),
            drafts_size=_file_size(drafts),
            logs_size=_file_size(logs),
            integrity_ok=False,
            integrity_message=f"база не читается: {exc}",
            error=f"база не читается: {exc}",
        )
    try:
        counts = count_items(conn) + log_counts(base_path, conn)
        orphans = orphan_count(conn)
        examples = orphan_tests(conn, limit=orphan_limit)
        duplicates = duplicate_students(conn)
        version = schema_version(conn)
    finally:
        conn.close()

    intact, message = check_integrity(base_path)
    return HealthReport(
        database_size=_file_size(database),
        drafts_size=_file_size(drafts),
        logs_size=_file_size(logs),
        counts=counts,
        orphan_count=orphans,
        orphan_examples=examples,
        duplicates=duplicates,
        integrity_ok=intact,
        integrity_message=message,
        schema_version=version,
    )


def delete_orphan_tests(base_path: str) -> int:
    """Удаляет записи ``test_history`` без ученика. Возвращает число строк.

    Вызывать только после подтверждения: перед удалением страница делает
    резервную копию базы.
    """
    path = _database_path(base_path)
    if not os.path.isfile(path):
        return 0
    conn = sqlite3.connect(path, timeout=3)
    try:
        # Удаление может быть массовым и законно долгим на большой базе:
        # сторож не должен принять это за зависание.
        with db_guard.long_operation("удаление записей без ученика"):
            cur = conn.execute(
                "DELETE FROM test_history "
                "WHERE student_id NOT IN (SELECT id FROM students)"
            )
            conn.commit()
            return cur.rowcount or 0
    finally:
        conn.close()


__all__ = [
    "CountItem",
    "DuplicateGroup",
    "HealthReport",
    "OrphanTest",
    "build_report",
    "delete_orphan_tests",
]
