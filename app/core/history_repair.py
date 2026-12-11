"""Починка записей истории, сохранённых старыми копиями без ученика.

Старые копии программы могли записать результат с ``student_id = 0``: если
база была занята в момент начала теста, ученик не находился, и запись
показывалась в истории как «Без имени». Обновить программу на всех
компьютерах сразу не всегда возможно, поэтому записи чинятся на стороне
сервера.

Источники имени, в порядке надёжности:

* ``drafts.db`` — полное ФИО и класс, сохранённые вместе с черновиками;
* ``app_log`` — строка «Тест завершён: ФИО (класс), вариант №…» (в старых
  базах журнал лежит в ``database.db``, в новых — в ``logs.db``).

Запись исправляется только если имя однозначно указывает на одного ученика.
Сомнительные случаи остаются нетронутыми: лучше показать «Без имени», чем
приписать чужую работу.
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass

#: Сколько записей разбираем за один запуск: починка не должна надолго
#: занимать базу на старте.
BATCH = 200

#: Вариант в строке журнала: «…, вариант №8092748, …».
_VARIANT_RE = re.compile(r"вариант\s*№\s*(\d+)", re.IGNORECASE)

#: «Тест завершён: Иванов Иван (9а), вариант №…».
_NAME_BEFORE_RE = re.compile(r":\s*(.+?)\s*\(([^)]*)\)")

#: «Формирую вариант №… для ученика Иванов Иван (9а), заданий: 10».
_NAME_AFTER_RE = re.compile(r"для ученика\s+(.+?)\s*\(([^)]*)\)", re.IGNORECASE)


@dataclass(frozen=True)
class RepairedRecord:
    """Одна исправленная запись."""

    test_id: int
    student_id: int
    fio: str
    klass: str


def _connect_read(path: str, timeout: float) -> sqlite3.Connection | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        # Обычное соединение только для чтения: режим ``ro`` не даёт случайно
        # изменить чужую базу и не создаёт файл, если его нет.
        from app.core.db_pool import sqlite_uri

        return sqlite3.connect(sqlite_uri(path, mode="ro"), uri=True, timeout=timeout)
    except sqlite3.Error:
        return None


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    try:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone() is not None
    except sqlite3.Error:
        return False


def _log_db_paths(base_path: str) -> list[str]:
    """Где искать ``app_log``: сначала ``logs.db``, затем старая база."""
    paths = [os.path.join(base_path, "logs.db"), os.path.join(base_path, "database.db")]
    seen: set[str] = set()
    result: list[str] = []
    for path in paths:
        key = os.path.normcase(os.path.abspath(path))
        if key in seen:
            continue
        seen.add(key)
        if os.path.isfile(path):
            result.append(path)
    return result


def _normalize_klass(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def _students_for_name(
    conn: sqlite3.Connection, name: str, klass: str, academic_year: str = ""
) -> set[int]:
    """id учеников, которым однозначно соответствует имя.

    Возвращает пустое множество, если подходящих учеников несколько: такую
    запись нельзя исправлять автоматически.
    """
    parts = str(name or "").split()
    if not parts:
        return set()
    lname = parts[0]
    fname = parts[1] if len(parts) > 1 else ""
    och = " ".join(parts[2:]) if len(parts) > 2 else ""
    if not fname:
        return set()
    try:
        rows = conn.execute(
            "SELECT id, COALESCE(klass, ''), COALESCE(academic_year, '') "
            "FROM students WHERE lname = ? AND fname = ? AND COALESCE(och, '') = ?",
            (lname, fname, och),
        ).fetchall()
    except sqlite3.Error:
        return set()
    if not rows:
        return set()

    wanted_klass = _normalize_klass(klass)
    wanted_year = str(academic_year or "").strip()

    def filtered(require_klass: bool, require_year: bool) -> list[tuple]:
        result = []
        for row in rows:
            if require_klass and wanted_klass and _normalize_klass(row[1]) != wanted_klass:
                continue
            if require_year and wanted_year and str(row[2] or "").strip() != wanted_year:
                continue
            result.append(row)
        return result

    # Класс и год сужают выбор; если данных о них нет — берём всех.
    candidates = filtered(True, True)
    if not candidates:
        candidates = filtered(True, False)
    if not candidates:
        candidates = filtered(False, False)
    # Разные id при одинаковом ФИО — неоднозначность, не чиним.
    return {int(row[0]) for row in candidates} if len(candidates) == 1 else set()


def _parse_log_action(action: str) -> tuple[str, str] | None:
    """ФИО и класс из строки журнала."""
    text = str(action or "")
    match = _NAME_AFTER_RE.search(text)
    if match is None:
        match = _NAME_BEFORE_RE.search(text)
    if match is None:
        return None
    name = match.group(1).strip()
    klass = match.group(2).strip()
    if not name:
        return None
    return name, klass


def _draft_candidates(
    test_id: int, drafts_conn: sqlite3.Connection | None
) -> list[tuple[str, str]]:
    if drafts_conn is None or not _table_exists(drafts_conn, "test_drafts"):
        return []
    try:
        rows = drafts_conn.execute(
            "SELECT DISTINCT student_name, COALESCE(klass, '') "
            "FROM test_drafts WHERE test_id = ?",
            (int(test_id),),
        ).fetchall()
    except sqlite3.Error:
        return []
    return [(str(row[0] or "").strip(), str(row[1] or "").strip()) for row in rows]


def _build_log_index(
    target_ids: set[int], log_paths: list[str], timeout: float
) -> dict[int, list[tuple[str, str]]]:
    """За один проход по каждому файлу журнала собирает кандидатов для всех target_ids."""
    index: dict[int, list[tuple[str, str]]] = {}
    if not target_ids:
        return index
    for path in log_paths:
        conn = _connect_read(path, timeout)
        if conn is None:
            continue
        try:
            if not _table_exists(conn, "app_log"):
                continue
            rows = conn.execute(
                "SELECT action FROM app_log WHERE action LIKE '%№%' ORDER BY id"
            ).fetchall()
        except sqlite3.Error:
            rows = []
        finally:
            conn.close()
        for row in rows:
            action = str(row[0] or "")
            match = _VARIANT_RE.search(action)
            if not match:
                continue
            try:
                tid = int(match.group(1))
            except (TypeError, ValueError):
                continue
            if tid not in target_ids:
                continue
            parsed = _parse_log_action(action)
            if parsed is not None:
                index.setdefault(tid, []).append(parsed)
    return index


def _resolve_student(
    conn: sqlite3.Connection,
    test_id: int,
    academic_year: str,
    drafts_conn: sqlite3.Connection | None,
    log_index: dict[int, list[tuple[str, str]]],
) -> tuple[int, str, str] | None:
    """id ученика и его ФИО/класс, если запись определяется однозначно."""
    sources: list[set[int]] = []
    details: dict[int, tuple[str, str]] = {}

    for name, klass in _draft_candidates(test_id, drafts_conn):
        ids = _students_for_name(conn, name, klass, academic_year)
        if ids:
            sources.append(ids)
            for student_id in ids:
                details.setdefault(student_id, (name, klass))

    for name, klass in log_index.get(int(test_id), ()):
        ids = _students_for_name(conn, name, klass, academic_year)
        if ids:
            sources.append(ids)

    if not sources:
        return None
    # Пересечение источников: если черновики и журнал указывают на разных
    # учеников, доверять нельзя.
    common = set.intersection(*sources) if len(sources) > 1 else sources[0]
    if len(common) != 1:
        return None
    student_id = next(iter(common))
    if not details.get(student_id):
        row = conn.execute(
            "SELECT lname, fname, och, COALESCE(klass, '') FROM students WHERE id = ?",
            (student_id,),
        ).fetchone()
        if row is None:
            return None
        details[student_id] = (
            " ".join(part for part in (row[0], row[1], row[2]) if part),
            str(row[3] or ""),
        )
    fio, klass = details[student_id]
    return student_id, fio, klass


def _orphan_records(conn: sqlite3.Connection, limit: int) -> list[tuple[int, str, str]]:
    try:
        rows = conn.execute(
            "SELECT t.id, COALESCE(t.academic_year, ''), "
            "COALESCE(t.finished_at, '') "
            "FROM test_history t LEFT JOIN students s ON s.id = t.student_id "
            "WHERE s.id IS NULL ORDER BY t.id LIMIT ?",
            (int(limit),),
        ).fetchall()
    except sqlite3.Error:
        return []
    return [(int(row[0]), str(row[1]), str(row[2])) for row in rows]


def repair_missing_students(
    base_path: str,
    *,
    timeout: float = 3.0,
    limit: int = BATCH,
    refresh_progress: bool = True,
) -> list[RepairedRecord]:
    """Проставляет ``student_id`` записям, потерявшим ученика.

    ``timeout`` — сколько ждать занятую базу. При занятости функция просто
    возвращает пустой список: следующий запуск попробует снова. Ошибки не
    пробрасываются — починка не должна мешать запуску или сохранению
    результатов.
    """
    db_path = os.path.join(base_path, "database.db")
    if not base_path or not os.path.isfile(db_path):
        return []

    drafts_path = os.path.join(base_path, "drafts.db")
    log_paths = _log_db_paths(base_path)

    try:
        conn = sqlite3.connect(db_path, timeout=timeout)
    except sqlite3.Error:
        return []
    try:
        from app.core.db_pragma import apply_open_pragmas

        apply_open_pragmas(conn, db_path)
    except sqlite3.Error:
        pass
    drafts_conn = _connect_read(drafts_path, timeout)
    repaired: list[RepairedRecord] = []
    try:
        conn.row_factory = sqlite3.Row
        orphans = _orphan_records(conn, limit)
        if not orphans:
            return []
        log_index = _build_log_index(
            {test_id for test_id, _, _ in orphans}, log_paths, timeout
        )
        resolved: list[tuple[int, int, str, str]] = []
        for test_id, academic_year, _finished in orphans:
            found = _resolve_student(
                conn, test_id, academic_year, drafts_conn, log_index
            )
            if found is not None:
                student_id, fio, klass = found
                resolved.append((test_id, student_id, fio, klass))
        if not resolved:
            return []

        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error:
            return []
        try:
            for test_id, student_id, _fio, _klass in resolved:
                cur = conn.execute(
                    "UPDATE test_history SET student_id = ? "
                    "WHERE id = ? AND COALESCE(student_id, 0) = 0",
                    (student_id, test_id),
                )
                if cur.rowcount == 1:
                    repaired.append(
                        RepairedRecord(test_id, student_id, _fio, _klass)
                    )
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            return []
    finally:
        if drafts_conn is not None:
            drafts_conn.close()
        conn.close()

    if not repaired:
        return []

    # Черновики — вторая база: связь с учеником восстанавливаем отдельной
    # транзакцией, потеря этого шага не отменяет уже исправленную историю.
    try:
        drafts_write = sqlite3.connect(drafts_path, timeout=timeout)
        try:
            drafts_write.execute("BEGIN IMMEDIATE")
            for item in repaired:
                drafts_write.execute(
                    "UPDATE test_drafts SET student_id = ? "
                    "WHERE test_id = ? AND COALESCE(student_id, 0) = 0",
                    (item.student_id, item.test_id),
                )
            drafts_write.commit()
        finally:
            drafts_write.close()
    except sqlite3.Error:
        pass

    if refresh_progress:
        # Производные avg/level ученика: сам тест уже принадлежит ему.
        # Баллы и оценки в test_history не пересчитываются.
        try:
            from app.core.utils import Utils

            utils = Utils(base_path)
            for student_id in {item.student_id for item in repaired}:
                utils.refresh_student_progress(student_id)
        except Exception:
            pass

    return repaired


__all__ = ["BATCH", "RepairedRecord", "repair_missing_students"]
