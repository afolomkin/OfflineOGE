"""Данные для раздела «Статистика класса».

Повторяет выборку legacy-панели ``app/stats/class_summary.py``: записи
класса за период с разбивкой по заданиям, плюс данные журнала
(ученики класса × даты периода). Оценка берётся из записи (её уже
посчитала программа тестирования по настраиваемой шкале).
"""

from __future__ import annotations

import os
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

from app.core import spaced_repetition, test_history_repo
from app.core.data_manager import read_students_from_db
from app.core.db_pool import READ_TIMEOUT, open_read_connection
from app.stats.data.task_slots import task_count_for_records


@dataclass(frozen=True)
class ClassSummaryRecord:
    """Одна строка таблицы «Статистика класса» (один тест ученика)."""

    test_id: int
    student_id: int
    klass: str
    fio: str
    record_date: date
    grade: int
    scores: tuple[str, ...]
    total: int
    theory_total: int
    tasks: dict
    is_exam: bool

    @property
    def has_zero(self) -> bool:
        return "0" in self.scores


@dataclass(frozen=True)
class ClassStudentOverview:
    """Строка сводки по ученику: тесты, средний балл, повторы и западающее."""

    student_id: int
    fio: str
    is_exam: bool
    tests_count: int
    avg_grade: float
    due: tuple[spaced_repetition.DueSkill, ...]
    weak: tuple[spaced_repetition.WeakTask, ...]

    @property
    def due_count(self) -> int:
        return len(self.due)

    @property
    def due_task_types(self) -> tuple[int, ...]:
        return tuple(dict.fromkeys(item.task_type for item in self.due))

    @property
    def weak_task_types(self) -> tuple[int, ...]:
        return tuple(item.task_type for item in self.weak)


@dataclass(frozen=True)
class JournalRow:
    """Строка журнала: оценки ученика по датам периода."""

    fio: str
    grades: dict[date, list[int]]
    is_exam: bool


@dataclass(frozen=True)
class JournalData:
    """Журнал класса: все даты периода и строки учеников."""

    dates: tuple[date, ...]
    rows: tuple[JournalRow, ...]


def _exam_keys(db_path: str, academic_year: str | None = None) -> set:
    """Ключи учеников, сдающих ОГЭ (три варианта ключа, как в legacy)."""
    keys: set = set()
    try:
        for student in read_students_from_db(
            db_path, academic_year=academic_year or None
        ):
            if int(student.get("is_exam", 0) or 0) != 1:
                continue
            klass = str(student.get("klass", "") or "").strip().lower()
            lname = str(student.get("lname", "") or "").strip().lower()
            fname = str(student.get("fname", "") or "").strip().lower()
            och = str(student.get("och", "") or "").strip().lower()
            keys.add(f"{lname} {fname} {och}".strip())
            keys.add(f"{lname} {fname}".strip())
            keys.add((klass, lname, fname))
    except Exception as exc:  # БД может быть недоступна — просто без пометок
        print(f"[class_summary] error loading students: {exc}")
    return keys


def _is_exam_student(fio: str, klass: str, keys: set) -> bool:
    parts = [part.strip().lower() for part in fio.split()]
    if len(parts) >= 2:
        if (klass.strip().lower(), parts[0], parts[1]) in keys:
            return True
        if f"{parts[0]} {parts[1]}" in keys:
            return True
    return " ".join(parts) in keys


def load_class_summary(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    only_exam: bool = False,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> list[ClassSummaryRecord]:
    """Записи класса за период, отсортированные по (ФИО, дата)."""
    exam_keys = _exam_keys(db_path, academic_year)
    raw_records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from.isoformat(),
            date_to=date_to.isoformat(),
            academic_year=academic_year or None,
        )
    )
    num_tasks = task_count_for_records(raw_records, task_count)
    records: list[ClassSummaryRecord] = []

    for record in raw_records:
        record_date = _parse_iso_date(record.get("test_date"))
        if record_date is None:
            continue

        fio = " ".join(
            part
            for part in (
                str(record.get("lname", "")).strip(),
                str(record.get("fname", "")).strip(),
                str(record.get("och", "")).strip(),
            )
            if part
        )
        is_exam = _is_exam_student(fio, klass, exam_keys)
        if only_exam and not is_exam:
            continue

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        scores = []
        for index in range(num_tasks):
            task = tasks.get(str(index + 1)) or {}
            try:
                scores.append(str(int(task.get("is_solved", 0) or 0)))
            except (TypeError, ValueError):
                scores.append("0")

        records.append(
            ClassSummaryRecord(
                test_id=int(record.get("id") or 0),
                student_id=int(record.get("student_id") or 0),
                klass=klass,
                fio=fio,
                record_date=record_date,
                grade=int(record.get("grade") or 0),
                scores=tuple(scores),
                total=int(record.get("total_score") or 0),
                theory_total=int(record.get("theory_total") or 0),
                tasks=tasks,
                is_exam=is_exam,
            )
        )

    records.sort(key=lambda item: (item.fio, item.record_date))
    return records


def _load_students_skills(db_path: str, ids: list[int]) -> dict[int, str]:
    """JSON ``students.skills`` для списка id одним чтением на чанк."""
    if not ids:
        return {}
    try:
        conn = open_read_connection(db_path, timeout=READ_TIMEOUT)
    except sqlite3.Error:
        return {}
    result: dict[int, str] = {}
    try:
        for start in range(0, len(ids), 400):
            part = ids[start : start + 400]
            placeholders = ",".join("?" for _ in part)
            try:
                rows = conn.execute(
                    f"SELECT id, COALESCE(skills, '{{}}') FROM students "
                    f"WHERE id IN ({placeholders})",
                    part,
                ).fetchall()
            except sqlite3.Error:
                continue
            for student_id, raw in rows:
                result[int(student_id)] = raw or "{}"
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass
    return result


def load_student_overview(
    db_path: str,
    klass: str,
    *,
    academic_year: str | None = None,
    today: date | None = None,
    weak_limit: int = 3,
) -> list[ClassStudentOverview]:
    """Сводка по ученикам класса: тесты, средний балл, повторы, западающее.

    Учитывается учебный год (если задан): тесты, средний балл и навыки — за
    него; повторения по расписанию считаются по той же истории. Период
    страницы «Статистика класса» на сводку не влияет.
    """
    today = today or date.today()
    if not db_path or not os.path.isfile(db_path) or not klass:
        return []
    exam_keys = _exam_keys(db_path, academic_year)
    try:
        students = read_students_from_db(
            db_path, academic_year=academic_year or None
        )
    except Exception:
        students = []
    students = [
        student
        for student in students
        if str(student.get("klass", "") or "").strip() == klass
    ]
    if not students:
        return []

    ids = [int(student.get("id") or 0) for student in students]
    ids = [student_id for student_id in ids if student_id > 0]
    skills_by_id = _load_students_skills(db_path, ids)

    records_by_student: dict[int, list[dict]] = {}
    for record in spaced_repetition.load_records_readonly(
        db_path,
        klass=klass,
        academic_year=academic_year or None,
    ):
        student_id = int(record.get("student_id") or 0)
        records_by_student.setdefault(student_id, []).append(record)

    task_skills_map = spaced_repetition.load_task_skills_map(db_path)
    skills_meta = spaced_repetition.load_skills_meta(db_path)

    overview: list[ClassStudentOverview] = []
    for student in students:
        student_id = int(student.get("id") or 0)
        lname = str(student.get("lname", "") or "").strip()
        fname = str(student.get("fname", "") or "").strip()
        och = str(student.get("och", "") or "").strip()
        fio = " ".join(part for part in (lname, fname, och) if part)
        if not fio:
            continue
        records = records_by_student.get(student_id, [])
        tests = [record for record in records if not record.get("blocked")]
        grades: list[int] = []
        for record in tests:
            try:
                grade = int(record.get("grade") or 0)
            except (TypeError, ValueError):
                grade = 0
            if grade > 0:
                grades.append(grade)
        avg_grade = sum(grades) / len(grades) if grades else 0.0

        if records and task_skills_map:
            schedule = spaced_repetition.build_schedule(records, task_skills_map)
            due = spaced_repetition.due_skills(schedule, skills_meta, today)
        else:
            due = []

        if academic_year:
            values = spaced_repetition.skills_from_records(records, task_skills_map)
        else:
            values = spaced_repetition.parse_skill_values(
                skills_by_id.get(student_id, "{}")
            )
        weak = spaced_repetition.weak_tasks_from_skills(
            values, skills_meta, limit=weak_limit
        )
        is_exam = bool(int(student.get("is_exam", 0) or 0)) or _is_exam_student(
            fio, klass, exam_keys
        )
        overview.append(
            ClassStudentOverview(
                student_id=student_id,
                fio=fio,
                is_exam=is_exam,
                tests_count=len(tests),
                avg_grade=avg_grade,
                due=tuple(due),
                weak=weak,
            )
        )
    overview.sort(key=lambda item: item.fio)
    return overview


def class_weak_tasks(
    overview: list[ClassStudentOverview], limit: int = 3
) -> list[tuple[int, int]]:
    """Западающие номера класса: ``[(номер, сколько учеников)]``.

    Первыми — номера, которые западают у большего числа учеников; при
    равенстве — более срочные (средняя срочность микронавыков выше).
    """
    counts: Counter = Counter()
    urgency: dict[int, float] = {}
    for item in overview:
        for entry in item.weak:
            counts[entry.task_type] += 1
            urgency.setdefault(entry.task_type, []).append(entry.urgency)
    ordered = sorted(
        counts.items(),
        key=lambda pair: (
            -pair[1],
            -(sum(urgency.get(pair[0], [0.0])) / max(1, len(urgency.get(pair[0], [])))),
            pair[0],
        ),
    )
    return ordered[: max(0, int(limit))]


def class_due_summary(
    overview: list[ClassStudentOverview],
) -> tuple[int, tuple[int, ...]]:
    """Сколько учеников имеют созревшие повторы и какие номера."""
    students_with_due = 0
    counts: Counter = Counter()
    for item in overview:
        if item.due:
            students_with_due += 1
        for task_type in item.due_task_types:
            counts[task_type] += 1
    ordered = tuple(
        task_type
        for task_type, _count in sorted(
            counts.items(), key=lambda pair: (-pair[1], pair[0])
        )
    )
    return students_with_due, ordered


def load_journal(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
) -> JournalData:
    """Журнал класса: все ученики класса × даты, когда были оценки.

    Строки включают и учеников без записей за период (как в legacy),
    оценки собираются из записей test_history. Колонками идут только те
    даты, когда хотя бы один ученик получил хотя бы одну оценку, — пустые
    дни периода в журнале не показываются.
    """
    exam_keys = _exam_keys(db_path, academic_year)
    grades_by_fio: dict[str, dict[date, list[int]]] = {}
    for record in test_history_repo.iter_records(
        db_path,
        klass=klass,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        academic_year=academic_year or None,
    ):
        record_date = _parse_iso_date(record.get("test_date"))
        if record_date is None:
            continue
        fio = " ".join(
            part
            for part in (
                str(record.get("lname", "")).strip(),
                str(record.get("fname", "")).strip(),
                str(record.get("och", "")).strip(),
            )
            if part
        )
        grades_by_fio.setdefault(fio, {}).setdefault(record_date, []).append(
            int(record.get("grade") or 0)
        )

    # Колонки — только дни с реальными оценками (0 = оценки нет).
    dates = sorted(
        {
            record_date
            for grades in grades_by_fio.values()
            for record_date, values in grades.items()
            if any(value > 0 for value in values)
        }
    )

    # Ученики класса из таблицы students — чтобы журнал был полным.
    try:
        students = read_students_from_db(db_path, academic_year=academic_year or None)
    except Exception:
        students = []
    all_fio = set(grades_by_fio)
    for student in students:
        if str(student.get("klass", "") or "").strip() == klass:
            fio = " ".join(
                part
                for part in (
                    str(student.get("lname", "") or "").strip(),
                    str(student.get("fname", "") or "").strip(),
                    str(student.get("och", "") or "").strip(),
                )
                if part
            )
            if fio:
                all_fio.add(fio)

    rows = tuple(
        sorted(
            (
                JournalRow(
                    fio=fio,
                    grades=grades_by_fio.get(fio, {}),
                    is_exam=_is_exam_student(fio, klass, exam_keys),
                )
                for fio in all_fio
            ),
            key=lambda row: row.fio,
        )
    )
    return JournalData(dates=tuple(dates), rows=rows)


def _parse_iso_date(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


__all__ = [
    "ClassStudentOverview",
    "ClassSummaryRecord",
    "JournalData",
    "JournalRow",
    "class_due_summary",
    "class_weak_tasks",
    "load_class_summary",
    "load_journal",
    "load_student_overview",
]
