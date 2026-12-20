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
    _growth_events,
    _is_clean_test,
    _load_message_stats,
    _parse_date,
    _skills_from_mapping,
    _solved_skill_items,
    _task_skill_map,
    _streak_weeks,
    _tasks_of,
    _test_accuracy,
    _week_start,
)
from app.core.test_history_repo import _PRACTICE_SQL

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
    conn: sqlite3.Connection,
    student_ids: list[int] | None,
    academic_year: str = "",
) -> dict[int, list]:
    """Строки ``test_history`` по ученикам, от старых тестов к новым.

    ``academic_year`` отбрасывает прошлые годы: ученик остаётся той же
    строкой ``students`` после перевода в следующий класс.
    """
    groups: dict[int, list] = {}
    base = (
        "SELECT th.student_id AS student_id, th.test_date AS test_date, "
        "COALESCE(th.duration, '') AS duration, "
        "COALESCE(th.total_score, 0) AS total_score, "
        "COALESCE(th.grade, 0) AS grade, COALESCE(th.tasks, '{}') AS tasks, "
        "COALESCE(th.anti_cheat, '') AS anti_cheat, "
        f"({_PRACTICE_SQL}) AS is_practice "
        "FROM test_history th "
        "LEFT JOIN students s ON s.id = th.student_id "
        "WHERE (COALESCE(th.blocked, 0) = 0 OR "
        f"{_PRACTICE_SQL})"
    )
    year_sql = ""
    if academic_year:
        year_sql = (
            " AND COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ?"
        )
    if student_ids is None:
        try:
            rows = conn.execute(
                f"{base}{year_sql} ORDER BY th.test_date, th.id",
                [academic_year] if academic_year else [],
            ).fetchall()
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
        params: list = [academic_year] if academic_year else []
        params.extend(part)
        try:
            rows = conn.execute(
                f"{base}{year_sql} AND th.student_id IN ({placeholders}) "
                f"ORDER BY th.test_date, th.id",
                params,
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
    """``students.skills`` -> {skill_id: 0..1}.

    Запасной путь для отчёта без учебного года: накопленные за все годы
    значения. С годом навыки восстанавливаются из тестов этого года.
    """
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


def _test_stats(rows: list, today: date) -> dict:
    """Метрики тестов ученика: объём, качество, неделя и регулярность.

    Тренировки (``blocked=1`` с 1–9 заданиями) дают решённые задания,
    навыки и недельный объём, но не считаются тестами и не влияют на
    качество: «идеальный тест», античит и прирост точности — только тесты.
    """
    tests = 0
    practice_count = 0
    solved = 0
    perfect = 0
    week_solved = 0
    week_tests = 0
    week_practices = 0
    clean_tests = 0
    total_tasks = 0
    theory_tasks = 0
    week_start = _week_start(today)
    dates: list[date] = []
    accuracies: list[float] = []
    for row in rows:
        is_practice = bool(row["is_practice"])
        tasks = _tasks_of(row)
        score = int(row["total_score"] or 0)
        total = len(tasks)
        task_solved = sum(
            1 for item in tasks.values() if int(item.get("is_solved") or 0)
        )
        solved += task_solved
        total_tasks += total
        if is_practice:
            practice_count += 1
        else:
            tests += 1
            if total and score >= total:
                perfect += 1
            if _is_clean_test(tasks, row["anti_cheat"]):
                clean_tests += 1
            accuracy = _test_accuracy(tasks)
            if accuracy is not None:
                accuracies.append(accuracy)
        for item in tasks.values():
            if not isinstance(item, dict):
                continue
            try:
                used_theory = int(item.get("theory_used") or 0) > 0
            except (TypeError, ValueError):
                continue
            if used_theory and str(item.get("answer") or "").strip():
                theory_tasks += 1
        test_date = _parse_date(row["test_date"])
        if test_date is not None:
            dates.append(test_date)
            if week_start <= test_date <= today:
                week_solved += task_solved
                if is_practice:
                    week_practices += 1
                else:
                    week_tests += 1
    return {
        "tests": tests,
        "practice_count": practice_count,
        "solved": solved,
        "perfect": perfect,
        "week_solved": week_solved,
        "week_tests": week_tests,
        "week_practices": week_practices,
        "dates": dates,
        "clean_tests": clean_tests,
        "growth_events": _growth_events(accuracies),
        "total_tasks": total_tasks,
        "theory_tasks": theory_tasks,
        "active_days": len(set(dates)),
        "active_weeks": len({(d.isocalendar()[0], d.isocalendar()[1]) for d in dates}),
    }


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
    academic_year: str | None = None,
) -> dict[int, dict]:
    """Профильные данные всех учеников за фиксированное число запросов.

    Возвращает ``{student_id: {...}}`` с теми полями, которые нужны отчётам:
    ФИО, класс, достижения и счётчики, из которых они считаются. Значения
    совпадают с ``load_profile(...)`` при тех же ``today`` и
    ``academic_year``. Ученики, которых нет в базе, в результат не попадают.

    ``student_ids=None`` — считать всех учеников базы.
    ``academic_year`` ограничивает тесты и навыки одним учебным годом;
    без него считается вся история, как раньше.
    """
    day = today or date.today()
    academic_year = (academic_year or "").strip()
    try:
        # Найденные пасхалки хранятся не в базе тестов, а в cabinet_prefs.
        # Читаем один раз на весь батч, чтобы достижения совпадали с
        # одиночным профилем.
        prefs = cabinet_rewards.load_prefs(filepath)
    except Exception:  # noqa: BLE001 — отчёт важнее пасхалок
        prefs = {}
    conn = _connect_readonly(db_path)
    if conn is None:
        return {}
    try:
        student_rows = _load_students(conn, student_ids)
        skill_refs = _load_skill_refs(conn)
        test_rows = _load_test_rows(conn, student_ids, academic_year)
        unread = _load_unread_counts(conn, student_ids)
        message_stats = _load_message_stats(conn, student_ids, academic_year)
        year_skills: dict[int, dict[int, float]] = {}
        if academic_year:
            items_by_student: dict[int, list[tuple[str, bool]]] = {}
            all_items: list[tuple[str, bool]] = []
            for sid, rows in test_rows.items():
                items: list[tuple[str, bool]] = []
                for row in rows:
                    items.extend(_solved_skill_items(_tasks_of(row)))
                items_by_student[sid] = items
                all_items.extend(items)
            mapping = _task_skill_map(conn, [task_id for task_id, _ in all_items])
            for sid, items in items_by_student.items():
                year_skills[sid] = _skills_from_mapping(items, mapping)
    finally:
        conn.close()

    result: dict[int, dict] = {}
    for row in student_rows:
        student_id = int(row["id"])
        lname = str(row["lname"] or "")
        fname = str(row["fname"] or "")
        och = str(row["och"] or "")
        student_skills = (
            year_skills.get(student_id, {})
            if academic_year
            else _parse_student_skills(row["skills"])
        )

        stats = _test_stats(test_rows.get(student_id, []), day)
        streak_weeks = _streak_weeks(stats["dates"], day)
        mastered_count = _mastered_count(skill_refs, student_skills)
        messages = message_stats.get(
            student_id, {"sent": 0, "replies": 0, "questions": 0}
        )

        badges = _badges(
            tests_total=stats["tests"],
            solved_total=stats["solved"],
            perfect_tests=stats["perfect"],
            mastered_count=mastered_count,
            streak_weeks=streak_weeks,
            week_solved=stats["week_solved"],
            week_tests=stats["week_tests"],
            messages_sent=int(messages["sent"]),
            replies_sent=int(messages["replies"]),
            questions_asked=int(messages["questions"]),
            practice_count=int(stats.get("practice_count", 0)),
            clean_tests=stats["clean_tests"],
            growth_events=stats["growth_events"],
            theory_tasks=stats["theory_tasks"],
            active_days=stats["active_days"],
            active_weeks=stats["active_weeks"],
            total_tasks=stats["total_tasks"],
            found_eggs=cabinet_rewards.student_prefs(
                prefs, student_id
            ).get("eggs")
            or [],
        )

        result[student_id] = {
            "student_id": student_id,
            "klass": row["klass"] or "",
            "lname": lname,
            "fname": fname,
            "och": och,
            "fio": " ".join(part for part in (lname, fname, och) if part),
            "tests_total": stats["tests"],
            "solved_total": stats["solved"],
            "perfect_tests": stats["perfect"],
            "mastered_count": mastered_count,
            "streak_weeks": streak_weeks,
            "week_solved": stats["week_solved"],
            "unread_messages": unread.get(student_id, 0),
            "badges": badges,
        }
    return result


__all__ = ["load_profiles_batch"]
