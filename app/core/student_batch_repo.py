"""Батч-чтение профилей учеников для отчётов.

Отчёт «Достижения учеников» раньше поднимал профиль каждого ученика
отдельно (``load_profile`` на 344 ученика — порядка 3000 запросов и десятки
секунд на сетевой папке). Здесь те же самые значения собираются
фиксированным числом запросов: агрегаты берутся одним сканом ``test_history``
и ``students``, а JSON ``test_history.tasks`` и ``students.skills``
разбирается в Python по уже прочитанным строкам. Считать в SQL именно
достижения нельзя: число решённых заданий и «идеальный тест» зависят от
разбора JSON-поля ``tasks``, а не от готовой колонки.

Семантика намеренно повторяет helper-ы из ``student_profile_repo``
(``_badges``, ``_streak_weeks``, ``_tasks_of`` и т.д.) — импортируем их
напрямую, чтобы значения достижений совпадали с одиночным профилем
до последнего поля.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from app.core import cabinet_rewards
from app.core.student_profile_repo import (
    MASTERED_THRESHOLD,
    _badges,
    _clamp,
    _connect_readonly,
    _manual_badges,
    _parse_date,
    _streak_weeks,
    _tasks_of,
    _week_start,
)

#: Сколько id кладём в один ``IN ()``: SQLite ограничен 999 параметрами.
_ID_CHUNK = 500


def _load_students(conn: sqlite3.Connection, student_ids: list[int] | None) -> list:
    """Строки учеников со ``skills``. ``None`` — все ученики базы."""
    columns = (
        "SELECT id AS id, COALESCE(klass, '') AS klass, lname AS lname, "
        "fname AS fname, COALESCE(och, '') AS och, "
        "COALESCE(skills, '{}') AS skills FROM students"
    )
    if student_ids is None:
        try:
            return conn.execute(columns).fetchall()
        except sqlite3.Error:
            return []
    if not student_ids:
        return []
    rows: list = []
    ids = [int(sid) for sid in student_ids]
    for start in range(0, len(ids), _ID_CHUNK):
        part = ids[start : start + _ID_CHUNK]
        placeholders = ",".join("?" for _ in part)
        try:
            rows.extend(
                conn.execute(
                    f"{columns} WHERE id IN ({placeholders})", part
                ).fetchall()
            )
        except sqlite3.Error:
            # Один сбойный чанк не должен обнулять отчёт целиком.
            continue
    return rows


def _load_skill_refs(conn: sqlite3.Connection) -> list[tuple[int, int]]:
    """(skill_id, task_type) справочника ``skills`` с номером задания > 0.

    Список, а не словарь: ``_skill_groups`` считает освоенным каждый
    микронавык-запись, поэтому одна запись справочника — один возможный балл.
    """
    try:
        rows = conn.execute(
            "SELECT skill_id, task_type FROM skills"
        ).fetchall()
    except sqlite3.Error:
        return []
    refs: list[tuple[int, int]] = []
    for row in rows:
        task_type = int(row["task_type"] or 0)
        if task_type > 0:
            refs.append((int(row["skill_id"]), task_type))
    return refs


def _load_test_rows(
    conn: sqlite3.Connection, student_ids: list[int] | None
) -> dict[int, list]:
    """Строки ``test_history`` по ученикам, от старых тестов к новым."""
    groups: dict[int, list] = {}
    base = (
        "SELECT student_id AS student_id, test_date AS test_date, "
        "COALESCE(duration, '') AS duration, "
        "COALESCE(total_score, 0) AS total_score, "
        "COALESCE(grade, 0) AS grade, COALESCE(tasks, '{}') AS tasks "
        "FROM test_history WHERE COALESCE(blocked, 0) = 0"
    )
    if student_ids is None:
        try:
            rows = conn.execute(f"{base} ORDER BY test_date, id").fetchall()
        except sqlite3.Error:
            return groups
        for row in rows:
            groups.setdefault(int(row["student_id"]), []).append(row)
        return groups
    if not student_ids:
        return groups
    ids = [int(sid) for sid in student_ids]
    for start in range(0, len(ids), _ID_CHUNK):
        part = ids[start : start + _ID_CHUNK]
        placeholders = ",".join("?" for _ in part)
        try:
            rows = conn.execute(
                f"{base} AND student_id IN ({placeholders}) ORDER BY test_date, id",
                part,
            ).fetchall()
        except sqlite3.Error:
            continue
        for row in rows:
            groups.setdefault(int(row["student_id"]), []).append(row)
    return groups


def _load_unread_counts(
    conn: sqlite3.Connection, student_ids: list[int] | None
) -> dict[int, int]:
    """Непрочитанные сообщения от учителя, посчитанные одним GROUP BY."""
    counts: dict[int, int] = {}
    base = (
        "SELECT student_id AS student_id, COUNT(*) AS cnt FROM messages "
        "WHERE COALESCE(is_read, 0) = 0 AND sender_type = 'teacher'"
    )
    if student_ids is None:
        try:
            rows = conn.execute(f"{base} GROUP BY student_id").fetchall()
        except sqlite3.Error:
            return counts
        for row in rows:
            counts[int(row["student_id"])] = int(row["cnt"])
        return counts
    if not student_ids:
        return counts
    ids = [int(sid) for sid in student_ids]
    for start in range(0, len(ids), _ID_CHUNK):
        part = ids[start : start + _ID_CHUNK]
        placeholders = ",".join("?" for _ in part)
        try:
            rows = conn.execute(
                f"{base} AND student_id IN ({placeholders}) GROUP BY student_id",
                part,
            ).fetchall()
        except sqlite3.Error:
            continue
        for row in rows:
            counts[int(row["student_id"])] = int(row["cnt"])
    return counts


def _parse_student_skills(raw) -> dict[int, float]:
    """``students.skills`` -> {skill_id: 0..1} ровно как в load_profile."""
    try:
        data = json.loads(raw or "{}")
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    result: dict[int, float] = {}
    for key, value in data.items():
        try:
            result[int(key)] = _clamp(value)
        except (TypeError, ValueError):
            continue
    return result


def _test_stats(rows: list, today: date) -> tuple[int, int, int, int, list[date]]:
    """(всего, решено, идеальных, решено за неделю, даты) как в _load_tests."""
    solved = 0
    perfect = 0
    week_solved = 0
    week_start = _week_start(today)
    dates: list[date] = []
    for row in rows:
        tasks = _tasks_of(row)
        score = int(row["total_score"] or 0)
        total = len(tasks)
        task_solved = sum(
            1 for item in tasks.values() if int(item.get("is_solved") or 0)
        )
        solved += task_solved
        if total and score >= total:
            perfect += 1
        test_date = _parse_date(row["test_date"])
        if test_date is not None:
            dates.append(test_date)
            if week_start <= test_date <= today:
                week_solved += task_solved
    return len(rows), solved, perfect, week_solved, dates


def _mastered_count(
    skill_refs: list[tuple[int, int]], student_skills: dict[int, float]
) -> int:
    """Сколько микронавыков доведено до порога освоенности.

    Невстреченный навык справочника — ноль, поэтому знаменатель фиксирован
    и совпадает с ``_skill_groups``.
    """
    if not student_skills:
        return 0
    return sum(
        1
        for skill_id, _task_type in skill_refs
        if student_skills.get(skill_id, 0.0) >= MASTERED_THRESHOLD
    )


def load_profiles_batch(
    db_path: str,
    filepath: str,
    student_ids: list[int] | None = None,
    *,
    today: date | None = None,
) -> dict[int, dict]:
    """Профильные данные всех учеников за фиксированное число запросов.

    Возвращает ``{student_id: {...}}`` с теми полями, которые нужны отчётам:
    ФИО, класс, достижения (включая ручные) и счётчики, из которых они
    считаются. Значения совпадают с ``load_profile(...)`` при том же
    ``today``. Ученики, которых нет в базе, в результат не попадают.

    ``student_ids=None`` — считать всех учеников базы.
    """
    day = today or date.today()
    conn = _connect_readonly(db_path)
    if conn is None:
        return {}
    try:
        student_rows = _load_students(conn, student_ids)
        skill_refs = _load_skill_refs(conn)
        test_rows = _load_test_rows(conn, student_ids)
        unread = _load_unread_counts(conn, student_ids)
    finally:
        conn.close()

    # Настройки кабинета читаются один раз, а не на каждого ученика:
    # ручные достижения лежат там же, в одном JSON-ключе.
    prefs = cabinet_rewards.load_prefs(filepath)

    result: dict[int, dict] = {}
    for row in student_rows:
        student_id = int(row["id"])
        lname = str(row["lname"] or "")
        fname = str(row["fname"] or "")
        och = str(row["och"] or "")
        student_skills = _parse_student_skills(row["skills"])

        tests_total, solved_total, perfect_tests, week_solved, dates = _test_stats(
            test_rows.get(student_id, []), day
        )
        streak_weeks = _streak_weeks(dates, day)
        mastered_count = _mastered_count(skill_refs, student_skills)

        badges = _badges(
            tests_total=tests_total,
            solved_total=solved_total,
            perfect_tests=perfect_tests,
            mastered_count=mastered_count,
            streak_weeks=streak_weeks,
            week_solved=week_solved,
        )
        badges.extend(_manual_badges(prefs, student_id))

        result[student_id] = {
            "student_id": student_id,
            "klass": row["klass"] or "",
            "lname": lname,
            "fname": fname,
            "och": och,
            "fio": " ".join(part for part in (lname, fname, och) if part),
            "tests_total": tests_total,
            "solved_total": solved_total,
            "perfect_tests": perfect_tests,
            "mastered_count": mastered_count,
            "streak_weeks": streak_weeks,
            "week_solved": week_solved,
            "unread_messages": unread.get(student_id, 0),
            "badges": badges,
        }
    return result


__all__ = ["load_profiles_batch"]
