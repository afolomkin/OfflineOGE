"""Повторение по расписанию (spaced repetition) по микронавыкам ученика.

Очередь повторения не хранится отдельной таблицей: она восстанавливается
из истории ``test_history`` (обычные тесты и тренировки с ``blocked=1``),
поэтому уже накопленные ошибки сразу попадают в расписание.

Правила:

* ошибка по микронавыку ставит его в очередь на следующий день;
* верное задание с этим микронавыком переводит интервал
  ``1 → 3 → 7 → 14 → 30`` дней;
* после успешного 30-дневного интервала навык выходит из очереди до
  следующей ошибки;
* повторная ошибка сбрасывает интервал на 1 день.

Модуль только читает базу (``mode=ro``) и ничего не пишет.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core import test_history_repo
from app.core.db_pool import READ_TIMEOUT, open_read_connection
from app.core.skill_priority import priority_coefficient, skill_urgency
from app.core.skill_rules import (
    skill_step,
    task_number as slot_task_number,
    theory_used as slot_theory_used,
)

#: Интервалы повторения в днях: после ошибки → 1 день, затем 3, 7, 14, 30.
REPETITION_STEPS = (1, 3, 7, 14, 30)
#: Порог освоенности совпадает с кабинетом и подбором варианта.
MASTERED_THRESHOLD = 0.85


@dataclass(frozen=True)
class SkillMeta:
    """Строка справочника ``skills``."""

    skill_id: int
    task_type: int
    name: str
    priority: str = ""


@dataclass(frozen=True)
class SkillSchedule:
    """Микронавык в очереди повторения (ещё не выпущен)."""

    skill_id: int
    task_type: int
    stage: int
    due_date: date
    last_date: date


@dataclass(frozen=True)
class DueSkill:
    """Созревшее повторение: ``due_date`` уже наступила."""

    skill_id: int
    task_type: int
    skill_name: str
    priority: str
    due_date: date
    interval_days: int
    stage: int

    def overdue_days(self, today: date) -> int:
        return max(0, (today - self.due_date).days)


@dataclass(frozen=True)
class StudentRepetition:
    """Итог по одному ученику: созревшие повторы и размер очереди."""

    due: tuple[DueSkill, ...] = ()
    in_queue: int = 0

    @property
    def due_count(self) -> int:
        return len(self.due)

    @property
    def due_task_types(self) -> tuple[int, ...]:
        return tuple(dict.fromkeys(item.task_type for item in self.due))


@dataclass(frozen=True)
class WeakSkill:
    """Слабый микронавык для подсказки в таблице учителя."""

    skill_id: int
    name: str
    percent: int


@dataclass(frozen=True)
class WeakTask:
    """Западающий номер задания: средняя освоенность и срочность."""

    task_type: int
    percent: int
    urgency: float
    skills: tuple[WeakSkill, ...] = ()


def _priority(priority: str) -> float:
    try:
        return priority_coefficient(priority)
    except Exception:
        return 1.0


# ------------------------------------------------------------------ records
def _record_date(record: dict) -> date | None:
    for raw in (
        str(record.get("finished_at") or "").strip(),
        str(record.get("test_date") or "").strip(),
    ):
        if len(raw) < 10:
            continue
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
    return None


def _record_order(record: dict) -> tuple:
    return (
        _record_date(record) or date.min,
        str(record.get("finished_at") or ""),
        int(record.get("id") or 0),
    )


def _slot_skill_ids(number, item: dict, task_skills_map: dict) -> tuple[str, tuple[int, ...]]:
    """``(task_id, skill_ids)`` слота задания или пустой кортеж."""
    image = str(item.get("image") or "").strip()
    if not image:
        return "", ()
    task_num = slot_task_number(number, item)
    if not task_num:
        return "", ()
    name = os.path.basename(image.replace("\\", "/"))
    task_id = f"{task_num}/{name}"
    return task_id, tuple(task_skills_map.get(task_id, ()))


def _is_counted_record(record: dict) -> bool:
    """Обычный тест или тренировка; заблокированный полный тест не в счёт."""
    if not record.get("blocked"):
        return True
    return test_history_repo.is_practice_record(record)


# ----------------------------------------------------------------- schedule
def build_schedule(
    records: list[dict], task_skills_map: dict[str, list[int] | tuple[int, ...]]
) -> dict[int, SkillSchedule]:
    """Восстанавливает очередь повторения по истории ученика.

    ``records`` — записи ``test_history`` (в любом порядке, с ``blocked`` и
    ``tasks``). Возвращает ``skill_id -> SkillSchedule`` для навыков, которые
    ещё в очереди (не выпущены после последнего интервала).
    """
    if not records or not task_skills_map:
        return {}
    countable = [
        record
        for record in records
        if isinstance(record, dict)
        and _is_counted_record(record)
        and _record_date(record) is not None
    ]
    countable.sort(key=_record_order)

    # skill_id -> (stage, due_date, task_type, last_date)
    state: dict[int, tuple[int, date, int, date]] = {}
    steps = REPETITION_STEPS
    for record in countable:
        record_date = _record_date(record)
        tasks = record.get("tasks")
        if record_date is None or not isinstance(tasks, dict):
            continue
        for number, item in tasks.items():
            if not isinstance(item, dict):
                continue
            task_id, skill_ids = _slot_skill_ids(number, item, task_skills_map)
            if not skill_ids:
                continue
            try:
                solved = int(item.get("is_solved") or 0) == 1
            except (TypeError, ValueError):
                solved = bool(item.get("is_solved"))
            task_type = slot_task_number(number, item) or 0
            for skill_id in skill_ids:
                if not solved:
                    state[skill_id] = (
                        0,
                        record_date + timedelta(days=steps[0]),
                        task_type,
                        record_date,
                    )
                elif skill_id in state:
                    stage, _due, old_type, _last = state[skill_id]
                    next_stage = stage + 1
                    if next_stage >= len(steps):
                        del state[skill_id]
                    else:
                        state[skill_id] = (
                            next_stage,
                            record_date + timedelta(days=steps[next_stage]),
                            task_type or old_type,
                            record_date,
                        )
    return {
        skill_id: SkillSchedule(
            skill_id=skill_id,
            task_type=task_type,
            stage=stage,
            due_date=due_date,
            last_date=last_date,
        )
        for skill_id, (stage, due_date, task_type, last_date) in state.items()
    }


def due_skills(
    schedule: dict[int, SkillSchedule],
    skills_meta: dict[int, SkillMeta],
    today: date,
) -> list[DueSkill]:
    """Созревшие навыки: дата повторения наступила; самые просроченные первыми."""
    result: list[DueSkill] = []
    for skill_id, item in schedule.items():
        if item.due_date > today:
            continue
        meta = skills_meta.get(skill_id)
        task_type = meta.task_type if meta and meta.task_type > 0 else item.task_type
        result.append(
            DueSkill(
                skill_id=skill_id,
                task_type=task_type,
                skill_name=meta.name if meta else "",
                priority=meta.priority if meta else "",
                due_date=item.due_date,
                interval_days=REPETITION_STEPS[item.stage],
                stage=item.stage,
            )
        )
    result.sort(
        key=lambda entry: (
            entry.due_date,
            -_priority(entry.priority),
            entry.task_type,
            entry.skill_id,
        )
    )
    return result


# --------------------------------------------------------------- read-only
def load_skills_meta(db_path: str) -> dict[int, SkillMeta]:
    """Справочник микронавыков ``skill_id -> SkillMeta``."""
    if not db_path or not os.path.isfile(db_path):
        return {}
    try:
        conn = open_read_connection(db_path, timeout=READ_TIMEOUT)
    except sqlite3.Error:
        return {}
    try:
        rows = conn.execute(
            "SELECT skill_id, COALESCE(task_type, 0), "
            "COALESCE(skill_name, ''), COALESCE(priority, '') FROM skills"
        ).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    meta: dict[int, SkillMeta] = {}
    for row in rows:
        try:
            skill_id = int(row[0])
        except (TypeError, ValueError):
            continue
        meta[skill_id] = SkillMeta(
            skill_id=skill_id,
            task_type=int(row[1] or 0),
            name=str(row[2] or ""),
            priority=str(row[3] or ""),
        )
    return meta


def load_task_skills_map(db_path: str) -> dict[str, tuple[int, ...]]:
    """``task_id ("номер/файл") -> skill_ids`` из таблицы ``task_skills``."""
    if not db_path or not os.path.isfile(db_path):
        return {}
    try:
        conn = open_read_connection(db_path, timeout=READ_TIMEOUT)
    except sqlite3.Error:
        return {}
    try:
        rows = conn.execute("SELECT task_id, skill_id FROM task_skills").fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    mapping: dict[str, list[int]] = {}
    for task_id, skill_id in rows:
        if not task_id or skill_id is None:
            continue
        try:
            mapping.setdefault(str(task_id), []).append(int(skill_id))
        except (TypeError, ValueError):
            continue
    return {key: tuple(dict.fromkeys(value)) for key, value in mapping.items()}


def load_records_readonly(
    db_path: str,
    *,
    student_id: int | None = None,
    klass: str | None = None,
    academic_year: str | None = None,
) -> list[dict]:
    """История ``test_history`` только на чтение (``mode=ro``), с тренировками.

    В отличие от :func:`test_history_repo.iter_records` не открывает
    изменяемое соединение и ничего не до-мигрирует. Старые схемы без
    ``blocked`` / ``academic_year`` / ``finished_at`` читаются с значениями
    по умолчанию.
    """
    if not db_path or not os.path.isfile(db_path):
        return []
    try:
        conn = open_read_connection(db_path, timeout=READ_TIMEOUT)
    except sqlite3.Error:
        return []
    try:
        history_cols = {
            str(row[1]) for row in conn.execute("PRAGMA table_info(test_history)")
        }
        if not history_cols:
            return []
        student_cols: set[str] = set()
        try:
            student_cols = {
                str(row[1]) for row in conn.execute("PRAGMA table_info(students)")
            }
        except sqlite3.Error:
            student_cols = set()

        def col(table: str, name: str, default: str = "''") -> str:
            present = history_cols if table == "th" else student_cols
            if name in present:
                return f"{table}.{name}"
            return default

        th_ay = col("th", "academic_year")
        s_ay = col("s", "academic_year")
        blocked = f"COALESCE({col('th', 'blocked', '0')}, 0)"
        finished = f"COALESCE({col('th', 'finished_at')}, '')"
        effective_ay = f"COALESCE(NULLIF({th_ay}, ''), {s_ay}, '')"
        where: list[str] = []
        params: list = []
        if student_id is not None:
            where.append("th.student_id = ?")
            params.append(int(student_id))
        if klass is not None:
            where.append("COALESCE(s.klass, '') = ?")
            params.append(str(klass))
        if academic_year is not None:
            where.append(f"{effective_ay} = ?")
            params.append(str(academic_year))
        where_sql = (" WHERE " + " AND ".join(where)) if where else ""

        sql = (
            "SELECT th.id, th.student_id, "
            f"COALESCE({col('th', 'test_date')}, ''), "
            f"COALESCE({col('th', 'grade', '0')}, 0), "
            f"COALESCE({col('th', 'tasks')}, '{{}}'), "
            f"{effective_ay}, {blocked}, {finished}, "
            f"COALESCE({col('s', 'klass')}, '') "
            "FROM test_history th LEFT JOIN students s ON s.id = th.student_id"
            + where_sql
            + " ORDER BY COALESCE(NULLIF(" + finished + ", ''), "
            + "COALESCE(" + col("th", "test_date") + ", '') || 'T00:00:00'), "
            "th.id"
        )
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error:
        return []
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass

    records: list[dict] = []
    for rid, sid, test_date, grade, tasks_json, ay, is_blocked, finish, s_klass in rows:
        try:
            tasks = json.loads(tasks_json) if tasks_json else {}
        except (TypeError, ValueError):
            tasks = {}
        try:
            grade_value = int(grade or 0)
        except (TypeError, ValueError):
            grade_value = 0
        try:
            blocked_value = bool(int(is_blocked or 0))
        except (TypeError, ValueError):
            blocked_value = bool(is_blocked)
        records.append(
            {
                "id": int(rid or 0),
                "student_id": int(sid or 0),
                "klass": str(s_klass or ""),
                "test_date": str(test_date or ""),
                "grade": grade_value,
                "tasks": tasks if isinstance(tasks, dict) else {},
                "academic_year": str(ay or ""),
                "blocked": blocked_value,
                "finished_at": str(finish or ""),
            }
        )
    return records


def load_student_records(
    db_path: str, student_id: int, academic_year: str = ""
) -> list[dict]:
    """История ученика (включая тренировки) в хронологическом порядке."""
    if not student_id:
        return []
    return load_records_readonly(
        db_path,
        student_id=int(student_id),
        academic_year=(academic_year or None),
    )


def student_repetition(
    db_path: str,
    student_id: int,
    *,
    today: date | None = None,
    academic_year: str = "",
    records: list[dict] | None = None,
    task_skills_map: dict[str, tuple[int, ...]] | None = None,
    skills_meta: dict[int, SkillMeta] | None = None,
) -> StudentRepetition:
    """Очередь повторения ученика: созревшие навыки и размер очереди."""
    if not student_id:
        return StudentRepetition()
    today = today or date.today()
    if records is None:
        records = load_student_records(db_path, student_id, academic_year)
    if not records:
        return StudentRepetition()
    if task_skills_map is None:
        task_skills_map = load_task_skills_map(db_path)
    if not task_skills_map:
        return StudentRepetition()
    if skills_meta is None:
        skills_meta = load_skills_meta(db_path)
    schedule = build_schedule(records, task_skills_map)
    return StudentRepetition(
        due=tuple(due_skills(schedule, skills_meta, today)),
        in_queue=len(schedule),
    )


# ------------------------------------------------------------------- skills
def skills_from_records(
    records: list[dict], task_skills_map: dict[str, tuple[int, ...] | list[int]]
) -> dict[int, float]:
    """Микронавыки по решённым заданиям за период (как в кабинете)."""
    skills: dict[int, float] = {}
    for record in records:
        if not isinstance(record, dict) or not _is_counted_record(record):
            continue
        tasks = record.get("tasks")
        if not isinstance(tasks, dict):
            continue
        for number, item in tasks.items():
            if not isinstance(item, dict):
                continue
            try:
                if not int(item.get("is_solved") or 0):
                    continue
            except (TypeError, ValueError):
                continue
            _task_id, skill_ids = _slot_skill_ids(number, item, task_skills_map)
            if not skill_ids:
                continue
            step = skill_step(slot_theory_used(item))
            for skill_id in skill_ids:
                skills[skill_id] = round(
                    min(1.0, skills.get(skill_id, 0.0) + step), 2
                )
    return skills


def parse_skill_values(raw) -> dict[int, float]:
    """JSON ``students.skills`` (строка или словарь) → ``{skill_id: 0..1}``."""
    if isinstance(raw, dict):
        data = raw
    else:
        try:
            data = json.loads(raw or "{}")
        except (TypeError, ValueError):
            return {}
    if not isinstance(data, dict):
        return {}
    values: dict[int, float] = {}
    for key, value in data.items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        try:
            values[int(key)] = max(0.0, min(1.0, number))
        except (TypeError, ValueError):
            continue
    return values


def weak_tasks_from_skills(
    skill_values: dict[int, float],
    skills_meta: dict[int, SkillMeta],
    *,
    limit: int = 3,
    mastered_threshold: float = MASTERED_THRESHOLD,
) -> tuple[WeakTask, ...]:
    """Западающие номера заданий: самые срочные несформированные микронавыки.

    Логика совпадает с картой навыков кабинета: средняя освоенность номера
    по всем его микронавыкам (невстреченный — ноль), номер освоен только
    когда освоены все микронавыки; срочность номера — максимум по навыкам
    с поправкой на приоритет.
    """
    if not skill_values or not skills_meta or limit <= 0:
        return ()
    # Ключи могут прийти строками (JSON ``students.skills``) — приводим к int.
    normalized: dict[int, float] = {}
    for key, value in dict(skill_values).items():
        try:
            normalized[int(key)] = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            continue
    skill_values = normalized
    by_type: dict[int, list[tuple[SkillMeta, float]]] = {}
    for meta in skills_meta.values():
        if meta.task_type <= 0:
            continue
        by_type.setdefault(meta.task_type, []).append(
            (meta, float(skill_values.get(meta.skill_id, 0.0)))
        )

    ranked: list[tuple[float, float, int, tuple[WeakSkill, ...]]] = []
    for task_type, entries in by_type.items():
        if not entries:
            continue
        value = sum(item for _meta, item in entries) / len(entries)
        if all(item >= mastered_threshold for _meta, item in entries):
            continue
        urgency = 0.0
        weak_skills: list[tuple[float, int, str, float]] = []
        for meta, item in entries:
            if item >= mastered_threshold:
                continue
            urgency = max(urgency, skill_urgency(item, meta.priority))
            weak_skills.append(
                (skill_urgency(item, meta.priority), meta.skill_id, meta.name, item)
            )
        if urgency <= 0.0:
            continue
        weak_skills.sort(key=lambda entry: (-entry[0], entry[2]))
        ranked.append(
            (
                urgency,
                value,
                task_type,
                tuple(
                    WeakSkill(
                        skill_id=skill_id,
                        name=name,
                        percent=max(0, min(100, int(round(item * 100)))),
                    )
                    for _u, skill_id, name, item in weak_skills[:3]
                ),
            )
        )
    ranked.sort(key=lambda entry: (-entry[0], entry[1], entry[2]))
    return tuple(
        WeakTask(
            task_type=task_type,
            percent=max(0, min(100, int(round(value * 100)))),
            urgency=urgency,
            skills=skills,
        )
        for urgency, value, task_type, skills in ranked[: int(limit)]
    )


__all__ = [
    "MASTERED_THRESHOLD",
    "REPETITION_STEPS",
    "DueSkill",
    "SkillMeta",
    "SkillSchedule",
    "StudentRepetition",
    "WeakSkill",
    "WeakTask",
    "build_schedule",
    "due_skills",
    "load_records_readonly",
    "load_skills_meta",
    "load_student_records",
    "load_task_skills_map",
    "parse_skill_values",
    "skills_from_records",
    "student_repetition",
    "weak_tasks_from_skills",
]
