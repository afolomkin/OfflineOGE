"""Данные для отчёта «Сравнение классов и лет».

Отчёт отвечает на три вопроса сразу:

* как классы отличаются по среднему результату — и что изменилось
  к прошлому учебному году;
* на каких номерах заданий классы ошибаются чаще — и стало ли лучше;
* какие микронавыки освоены — и где прирост.

Все доли нормированы на количество попыток: средний процент — на
записи тестов, ошибки по заданию — на попытки именно по этому
номеру, навыки — на учеников, у которых навык начат. Поэтому класс
с 7 работами и класс с 382 работами сравниваются честно.

Модуль только читает базу и ничего в неё не пишет.
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date

from app.core import test_history_repo
from app.stats.data.report_utils import collect_task_stats, mean, record_percent
from app.stats.data.task_slots import task_count_for_records

# Порог «навык освоен» — общий с кабинетом и картой навыков.
SKILL_MASTERED = 0.85


# ---------------------------------------------------------------------- #
# Учебные годы
# ---------------------------------------------------------------------- #

def academic_year_for(day: date | None = None) -> str:
    """Учебный год для даты: сентябрь–август.

    ``2026-11-10`` → ``2026-2027``, ``2026-03-01`` → ``2025-2026``.
    """
    day = day or date.today()
    start = day.year if day.month >= 9 else day.year - 1
    return f"{start}-{start + 1}"


def previous_academic_year(year: str) -> str:
    """Предыдущий учебный год: ``2026-2027`` → ``2025-2026``."""
    try:
        start = int(str(year or "").split("-")[0])
    except (TypeError, ValueError):
        return ""
    return f"{start - 1}-{start}"


def available_years(db_path: str) -> list[str]:
    """Все учебные годы, которые есть в базе (сначала свежие)."""
    years: set[str] = set()
    if not os.path.exists(db_path):
        return []
    try:
        from app.core.db_pool import read_connection

        with read_connection(db_path, timeout=15) as conn:
            for table in ("students", "test_history"):
                try:
                    rows = conn.execute(
                        f"SELECT DISTINCT academic_year FROM {table}"  # noqa: S608
                    ).fetchall()
                except sqlite3.Error:
                    continue
                for (value,) in rows:
                    text = str(value or "").strip()
                    if text:
                        years.add(text)
    except sqlite3.Error as exc:  # noqa: BLE001 — отчёт не должен падать
        print(f"[class_year_compare] years: {exc}")
    return sorted(years, reverse=True)


# ---------------------------------------------------------------------- #
# Структуры данных
# ---------------------------------------------------------------------- #

@dataclass(frozen=True)
class SkillStat:
    """Один микронавык в одном классе за один год."""

    skill_id: str
    name: str
    task_type: int
    students: int
    average: float
    mastered: int

    @property
    def average_percent(self) -> int:
        return round(self.average * 100)

    @property
    def mastered_percent(self) -> int:
        return round(self.mastered * 100 / self.students) if self.students else 0


@dataclass(frozen=True)
class YearClassStats:
    """Итоги одного класса за один учебный год."""

    klass: str
    academic_year: str
    students_total: int
    students_tested: int
    attempts: int
    task_attempts: int
    task_solved: int
    average_score: float
    average_percent: float
    average_grade: float
    tasks: dict[int, dict[str, int]]
    skills: dict[str, SkillStat]
    skill_students: int
    skill_pairs: int
    skill_average: float
    skill_mastered_share: float

    @property
    def has_data(self) -> bool:
        return bool(self.attempts or self.students_total or self.skill_pairs)

    @property
    def error_percent(self) -> int | None:
        """Доля ошибок по всем заданиям, нормированная на попытки."""
        if self.task_attempts <= 0:
            return None
        return round(
            (self.task_attempts - self.task_solved) * 100 / self.task_attempts
        )

    @property
    def skill_percent(self) -> int | None:
        if self.skill_pairs <= 0:
            return None
        return round(self.skill_average * 100)


@dataclass(frozen=True)
class ClassYearRow:
    """Один класс: текущий год рядом с прошлым."""

    klass: str
    current: YearClassStats
    previous: YearClassStats

    @property
    def delta_percent(self) -> int | None:
        if self.current.attempts <= 0 or self.previous.attempts <= 0:
            return None
        return round(self.current.average_percent - self.previous.average_percent)

    @property
    def delta_score(self) -> float | None:
        if self.current.attempts <= 0 or self.previous.attempts <= 0:
            return None
        return self.current.average_score - self.previous.average_score

    @property
    def delta_error(self) -> int | None:
        """Изменение доли ошибок: минус — стало лучше."""
        current = self.current.error_percent
        previous = self.previous.error_percent
        if current is None or previous is None:
            return None
        return current - previous

    @property
    def delta_skills(self) -> int | None:
        current = self.current.skill_percent
        previous = self.previous.skill_percent
        if current is None or previous is None:
            return None
        return current - previous

    @property
    def delta_mastered(self) -> int | None:
        if self.current.skill_pairs <= 0 or self.previous.skill_pairs <= 0:
            return None
        return round(
            (self.current.skill_mastered_share - self.previous.skill_mastered_share)
            * 100
        )


@dataclass(frozen=True)
class TaskCompareCell:
    """Ошибки по одному заданию в одном классе: сейчас и год назад."""

    klass: str
    error_percent: int | None
    previous_percent: int | None
    attempts: int
    previous_attempts: int
    solved: int = 0
    previous_solved: int = 0

    @property
    def delta(self) -> int | None:
        if self.error_percent is None or self.previous_percent is None:
            return None
        return self.error_percent - self.previous_percent


@dataclass(frozen=True)
class TaskCompareRow:
    number: int
    cells: tuple[TaskCompareCell, ...]


@dataclass(frozen=True)
class SkillCompareCell:
    """Сформированность одного навыка в классе: сейчас и год назад."""

    klass: str
    percent: int | None
    previous_percent: int | None
    students: int
    previous_students: int

    @property
    def delta(self) -> int | None:
        if self.percent is None or self.previous_percent is None:
            return None
        return self.percent - self.previous_percent


@dataclass(frozen=True)
class SkillCompareRow:
    skill_id: str
    skill_name: str
    task_type: int
    cells: tuple[SkillCompareCell, ...]


@dataclass(frozen=True)
class ClassYearCompare:
    """Готовое сравнение классов и учебных годов."""

    current_year: str
    previous_year: str
    classes: tuple[str, ...]
    active_classes: tuple[str, ...]
    rows: tuple[ClassYearRow, ...]
    tasks: tuple[TaskCompareRow, ...]
    skills: tuple[SkillCompareRow, ...]
    task_count: int

    @property
    def total_attempts(self) -> int:
        return sum(row.current.attempts for row in self.rows)

    @property
    def total_attempts_previous(self) -> int:
        return sum(row.previous.attempts for row in self.rows)

    @property
    def best_class(self) -> ClassYearRow | None:
        active = [row for row in self.rows if row.current.attempts > 0]
        if not active:
            return None
        return max(active, key=lambda row: (row.current.average_percent, row.klass))

    @property
    def best_delta(self) -> ClassYearRow | None:
        active = [row for row in self.rows if row.delta_percent is not None]
        if not active:
            return None
        return max(active, key=lambda row: (row.delta_percent or 0, row.klass))


# ---------------------------------------------------------------------- #
# Сбор данных
# ---------------------------------------------------------------------- #

def _load_catalog(db_path: str) -> dict[str, tuple[str, int]]:
    """Каталог навыков: skill_id → (название, номер задания)."""
    catalog: dict[str, tuple[str, int]] = {}
    if not os.path.exists(db_path):
        return catalog
    try:
        from app.core.db_pool import read_connection

        with read_connection(db_path, timeout=15) as conn:
            rows = conn.execute(
                "SELECT skill_id, skill_name, task_type FROM skills"
            ).fetchall()
    except sqlite3.Error as exc:  # noqa: BLE001
        print(f"[class_year_compare] skills catalog: {exc}")
        return catalog
    for skill_id, name, task_type in rows:
        try:
            number = int(task_type or 0)
        except (TypeError, ValueError):
            number = 0
        catalog[str(skill_id)] = (str(name or f"Навык {skill_id}"), number)
    return catalog


def _load_student_skills(
    db_path: str, year: str
) -> dict[str, list[dict[str, float]]]:
    """Навыки учеников по классам: только начатые (значение > 0).

    ``students.skills`` копится за все годы, поэтому для отчёта по учебному
    году значения восстанавливаются из тестов этого года.
    """
    grouped: dict[str, list[dict[str, float]]] = {}
    if not year or not os.path.exists(db_path):
        return grouped
    try:
        from app.core.db_pool import read_connection

        with read_connection(db_path, timeout=15) as conn:
            rows = conn.execute(
                "SELECT id, COALESCE(klass, '') FROM students "
                "WHERE academic_year = ? AND COALESCE(klass, '') <> ''",
                (year,),
            ).fetchall()
    except sqlite3.Error as exc:  # noqa: BLE001
        print(f"[class_year_compare] student skills {year}: {exc}")
        return grouped

    from app.stats.data.skills import _year_skills

    year_skills = _year_skills(db_path, year)
    for student_id, klass in rows:
        values: dict[str, float] = {}
        raw = year_skills.get(int(student_id), {})
        if isinstance(raw, dict):
            for key, value in raw.items():
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                if number > 0:
                    values[str(key)] = min(1.0, number)
        grouped.setdefault(str(klass or "").strip(), []).append(values)
    return grouped


def _records_by_class(db_path: str, year: str) -> dict[str, list[dict]]:
    """Записи учебного года по классам — одно чтение на год.

    Отчёт сравнивает каждый класс с прошлым годом; чтение истории на каждую
    пару (класс, год) перечитывало таблицу десятки раз. Здесь год читается
    один раз, а строки раскладываются по классам.
    """
    grouped: dict[str, list[dict]] = {}
    if not year:
        return grouped
    try:
        for record in test_history_repo.iter_records(db_path, academic_year=year):
            klass = str(record.get("klass") or "")
            grouped.setdefault(klass, []).append(record)
    except Exception as exc:  # noqa: BLE001 — отчёт не должен ронять окно
        print(f"[class_year_compare] records {year}: {exc}")
        return {}
    return grouped


def _skill_totals(
    per_student: list[dict[str, float]],
    catalog: dict[str, tuple[str, int]],
) -> tuple[dict[str, SkillStat], int, int, float, float]:
    """Сводка навыков класса: по навыкам и общие доли."""
    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    mastered: dict[str, int] = {}
    for values in per_student:
        for skill_id, value in values.items():
            sums[skill_id] = sums.get(skill_id, 0.0) + value
            counts[skill_id] = counts.get(skill_id, 0) + 1
            if value >= SKILL_MASTERED:
                mastered[skill_id] = mastered.get(skill_id, 0) + 1

    stats: dict[str, SkillStat] = {}
    for skill_id, total in sums.items():
        students = counts.get(skill_id, 0)
        if students <= 0:
            continue
        name, task_type = catalog.get(skill_id, (f"Навык {skill_id}", 0))
        stats[skill_id] = SkillStat(
            skill_id=skill_id,
            name=name,
            task_type=task_type,
            students=students,
            average=total / students,
            mastered=mastered.get(skill_id, 0),
        )

    pairs = sum(counts.values())
    skill_students = sum(1 for values in per_student if values)
    if pairs <= 0:
        return stats, skill_students, 0, 0.0, 0.0
    average = sum(sums.values()) / pairs
    mastered_share = sum(mastered.values()) / pairs
    return stats, skill_students, pairs, average, mastered_share


def _year_stats(
    db_path: str,
    klass: str,
    year: str,
    *,
    records: list[dict],
    per_student: list[dict[str, float]],
    catalog: dict[str, tuple[str, int]],
    task_count: int,
) -> YearClassStats:
    skills, skill_students, skill_pairs, skill_average, mastered_share = _skill_totals(
        per_student, catalog
    )
    task_stats = collect_task_stats(records)
    grades = [
        int(record.get("grade") or 0)
        for record in records
        if int(record.get("grade") or 0) > 0
    ]
    return YearClassStats(
        klass=klass,
        academic_year=year,
        students_total=len(per_student),
        students_tested=len(
            {
                int(record.get("student_id") or 0)
                for record in records
                if int(record.get("student_id") or 0) > 0
            }
        ),
        attempts=len(records),
        task_attempts=sum(item["attempts"] for item in task_stats.values()),
        task_solved=sum(item["solved"] for item in task_stats.values()),
        average_score=mean(int(record.get("total_score") or 0) for record in records),
        average_percent=mean(
            record_percent(record, task_count) for record in records
        ),
        average_grade=mean(grades),
        tasks=task_stats,
        skills=skills,
        skill_students=skill_students,
        skill_pairs=skill_pairs,
        skill_average=skill_average,
        skill_mastered_share=mastered_share,
    )


def _class_key(klass: str):
    """Порядок классов: 9а, 9б, 9в, затем 8-е и остальные."""
    text = str(klass or "").strip()
    match = re.match(r"(\d+)", text)
    number = int(match.group(1)) if match else 0
    return (-number, text.lower())


def _class_list(
    db_path: str,
    years: tuple[str, ...],
    grouped: dict[str, list[dict[str, float]]],
) -> list[str]:
    classes = {klass for klass in grouped if klass}
    for year in years:
        if not year:
            continue
        try:
            classes.update(
                test_history_repo.existing_classes(db_path, academic_year=year)
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[class_year_compare] classes {year}: {exc}")
    return sorted((klass for klass in classes if klass), key=_class_key)


def _skill_key(skill_id: str, name: str, task_type: int):
    try:
        number = int(skill_id)
        tail = (0, number, "")
    except (TypeError, ValueError):
        tail = (1, 0, skill_id)
    return (task_type, *tail, name)


def load_class_year_compare(
    db_path: str,
    current_year: str,
    previous_year: str,
    *,
    classes: list[str] | tuple[str, ...] | None = None,
    only_ninth: bool = False,
    task_count: int | None = None,
) -> ClassYearCompare:
    """Собирает сравнение классов за два учебных года.

    ``classes`` ограничивает набор классов (по умолчанию — все, что
    встречаются в списках учеников или в записях тестов).
    ``only_ninth`` оставляет только девятые классы.
    """
    current_year = str(current_year or "").strip()
    previous_year = str(previous_year or "").strip()
    catalog = _load_catalog(db_path)

    current_skills = _load_student_skills(db_path, current_year)
    previous_skills = _load_student_skills(db_path, previous_year)

    if classes:
        names = sorted({str(item).strip() for item in classes if str(item).strip()},
                       key=_class_key)
    else:
        merged = dict(current_skills)
        for klass, rows in previous_skills.items():
            merged.setdefault(klass, [])
            merged[klass] = merged[klass] + rows
        names = _class_list(db_path, (current_year, previous_year), merged)
    if only_ninth:
        names = [klass for klass in names if klass.replace(" ", "").startswith("9")]

    # История читается один раз на учебный год, а не заново на каждую пару
    # (класс, год); строки раскладываются по классам здесь же. Записи нужны
    # и для итогов класса, и для матриц заданий и навыков.
    by_year: dict[str, dict[str, list[dict]]] = {}
    for year in dict.fromkeys((current_year, previous_year)):
        if year:
            by_year[year] = _records_by_class(db_path, year)

    records: dict[tuple[str, str], list[dict]] = {}
    for klass in names:
        for year in (current_year, previous_year):
            if year:
                records[(klass, year)] = by_year.get(year, {}).get(klass, [])

    all_records = [record for rows in records.values() for record in rows]
    task_total = task_count_for_records(all_records, task_count)

    rows: list[ClassYearRow] = []
    for klass in names:
        current = _year_stats(
            db_path,
            klass,
            current_year,
            records=records.get((klass, current_year), []),
            per_student=current_skills.get(klass, []),
            catalog=catalog,
            task_count=task_total,
        )
        previous = _year_stats(
            db_path,
            klass,
            previous_year,
            records=records.get((klass, previous_year), []),
            per_student=previous_skills.get(klass, []),
            catalog=catalog,
            task_count=task_total,
        )
        rows.append(ClassYearRow(klass=klass, current=current, previous=previous))

    # Классы с результатами: по ним строим широкие таблицы заданий и
    # навыков, чтобы пустые классы не растягивали их на десятки колонок.
    active_rows = [
        row
        for row in rows
        if row.current.attempts
        or row.previous.attempts
        or row.current.skill_pairs
        or row.previous.skill_pairs
    ]

    # Матрица заданий: объединение номеров, по каждому — ошибки и попытки.
    numbers = sorted(
        {
            number
            for row in rows
            for stats in (row.current.tasks, row.previous.tasks)
            for number in stats
        }
    )
    task_rows: list[TaskCompareRow] = []
    for number in numbers:
        cells: list[TaskCompareCell] = []
        for row in active_rows:
            now = row.current.tasks.get(number, {})
            before = row.previous.tasks.get(number, {})
            now_attempts = int(now.get("attempts") or 0)
            before_attempts = int(before.get("attempts") or 0)
            cells.append(
                TaskCompareCell(
                    klass=row.klass,
                    error_percent=(
                        round(
                            (now_attempts - int(now.get("solved") or 0))
                            * 100
                            / now_attempts
                        )
                        if now_attempts
                        else None
                    ),
                    previous_percent=(
                        round(
                            (before_attempts - int(before.get("solved") or 0))
                            * 100
                            / before_attempts
                        )
                        if before_attempts
                        else None
                    ),
                    attempts=now_attempts,
                    previous_attempts=before_attempts,
                    solved=int(now.get("solved") or 0),
                    previous_solved=int(before.get("solved") or 0),
                )
            )
        task_rows.append(TaskCompareRow(number=number, cells=tuple(cells)))

    # Матрица навыков: объединение навыков, у которых есть данные.
    skill_ids = {
        skill_id
        for row in rows
        for stats in (row.current.skills, row.previous.skills)
        for skill_id in stats
    }
    skill_catalog = dict(catalog)
    for row in rows:
        for stats in (row.current.skills, row.previous.skills):
            for skill_id, stat in stats.items():
                skill_catalog.setdefault(skill_id, (stat.name, stat.task_type))
    skill_rows: list[SkillCompareRow] = []
    for skill_id in sorted(
        skill_ids,
        key=lambda sid: _skill_key(
            sid, skill_catalog.get(sid, (sid, 0))[0], skill_catalog.get(sid, (sid, 0))[1]
        ),
    ):
        cells = []
        for row in active_rows:
            now = row.current.skills.get(skill_id)
            before = row.previous.skills.get(skill_id)
            cells.append(
                SkillCompareCell(
                    klass=row.klass,
                    percent=now.average_percent if now else None,
                    previous_percent=before.average_percent if before else None,
                    students=now.students if now else 0,
                    previous_students=before.students if before else 0,
                )
            )
        name, task_type = skill_catalog.get(skill_id, (f"Навык {skill_id}", 0))
        skill_rows.append(
            SkillCompareRow(
                skill_id=skill_id,
                skill_name=name,
                task_type=task_type,
                cells=tuple(cells),
            )
        )

    return ClassYearCompare(
        current_year=current_year,
        previous_year=previous_year,
        classes=tuple(row.klass for row in rows),
        active_classes=tuple(row.klass for row in active_rows),
        rows=tuple(rows),
        tasks=tuple(task_rows),
        skills=tuple(skill_rows),
        task_count=task_total,
    )


__all__ = [
    "ClassYearCompare",
    "ClassYearRow",
    "SkillCompareCell",
    "SkillCompareRow",
    "SkillStat",
    "TaskCompareCell",
    "TaskCompareRow",
    "YearClassStats",
    "academic_year_for",
    "available_years",
    "load_class_year_compare",
    "previous_academic_year",
]
