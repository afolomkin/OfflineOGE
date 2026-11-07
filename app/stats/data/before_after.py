"""Данные для отчёта «До / после по заданиям».

Точка отсчёта — дата контрольной. Берутся обычные тесты за одинаковое
число дней до и после неё, и по каждому номеру задания сравнивается
доля верных ответов. Так видно, какие номера подтянулись после
разбора, а какие просели.

Контрольная в день отсчёта в сравнение не входит: это сама точка,
а не «до» или «после».
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.stats.data.report_utils import (
    class_records,
    collect_task_stats,
    fio_from_mapping,
    parse_day,
    plural_ru,
    record_tasks,
)


@dataclass(frozen=True)
class TaskDiff:
    """Изменение по одному номеру задания."""

    number: int
    before_solved: int
    before_attempts: int
    after_solved: int
    after_attempts: int

    @property
    def before_percent(self) -> int:
        if self.before_attempts <= 0:
            return 0
        return round(self.before_solved * 100 / self.before_attempts)

    @property
    def after_percent(self) -> int:
        if self.after_attempts <= 0:
            return 0
        return round(self.after_solved * 100 / self.after_attempts)

    @property
    def delta(self) -> int | None:
        if self.before_attempts <= 0 or self.after_attempts <= 0:
            return None
        return self.after_percent - self.before_percent


@dataclass(frozen=True)
class StudentDiff:
    """Изменение по ученику (все задания суммарно)."""

    student_id: int
    fio: str
    before_solved: int
    before_attempts: int
    after_solved: int
    after_attempts: int

    @property
    def before_percent(self) -> int:
        if self.before_attempts <= 0:
            return 0
        return round(self.before_solved * 100 / self.before_attempts)

    @property
    def after_percent(self) -> int:
        if self.after_attempts <= 0:
            return 0
        return round(self.after_solved * 100 / self.after_attempts)

    @property
    def delta(self) -> int | None:
        if self.before_attempts <= 0 or self.after_attempts <= 0:
            return None
        return self.after_percent - self.before_percent


@dataclass(frozen=True)
class BeforeAfterReport:
    """Готовый отчёт «до / после»."""

    klass: str
    pivot: date
    window_days: int
    before_from: date
    before_to: date
    after_from: date
    after_to: date
    before_tests: int
    after_tests: int
    before_students: int
    after_students: int
    tasks: tuple[TaskDiff, ...]
    students: tuple[StudentDiff, ...]
    conclusions: tuple[str, ...]

    @property
    def improved_tasks(self) -> tuple[TaskDiff, ...]:
        return tuple(
            task
            for task in sorted(
                (item for item in self.tasks if (item.delta or 0) > 0),
                key=lambda item: (-(item.delta or 0), item.number),
            )
        )

    @property
    def worsened_tasks(self) -> tuple[TaskDiff, ...]:
        return tuple(
            task
            for task in sorted(
                (item for item in self.tasks if (item.delta or 0) < 0),
                key=lambda item: ((item.delta or 0), item.number),
            )
        )

    @property
    def before_percent(self) -> int:
        solved = sum(task.before_solved for task in self.tasks)
        attempts = sum(task.before_attempts for task in self.tasks)
        return round(solved * 100 / attempts) if attempts else 0

    @property
    def after_percent(self) -> int:
        solved = sum(task.after_solved for task in self.tasks)
        attempts = sum(task.after_attempts for task in self.tasks)
        return round(solved * 100 / attempts) if attempts else 0

    @property
    def delta_points(self) -> int | None:
        if not self.tasks:
            return None
        if not any(task.before_attempts for task in self.tasks):
            return None
        if not any(task.after_attempts for task in self.tasks):
            return None
        return self.after_percent - self.before_percent

    @property
    def improved_students(self) -> int:
        return sum(1 for row in self.students if (row.delta or 0) > 0)

    @property
    def worsened_students(self) -> int:
        return sum(1 for row in self.students if (row.delta or 0) < 0)


def _student_totals(
    records, day_from: date, day_to: date
) -> dict[int, dict[str, int]]:
    totals: dict[int, dict[str, int]] = {}
    for record in records:
        record_day = parse_day(record.get("test_date"))
        if record_day is None or not (day_from <= record_day <= day_to):
            continue
        student_id = int(record.get("student_id") or 0)
        if student_id <= 0:
            continue
        item = totals.setdefault(
            student_id, {"solved": 0, "attempts": 0}
        )
        for slot in record_tasks(record).values():
            if not isinstance(slot, dict):
                continue
            item["attempts"] += 1
            try:
                if int(slot.get("is_solved", 0) or 0):
                    item["solved"] += 1
            except (TypeError, ValueError):
                continue
    return totals


def load_before_after(
    db_path: str,
    klass: str,
    pivot: date,
    *,
    window_days: int = 14,
    academic_year: str | None = None,
) -> BeforeAfterReport:
    """Сравнивает задания до и после контрольной ``pivot``."""
    window_days = max(1, int(window_days))
    before_from = pivot - timedelta(days=window_days)
    before_to = pivot - timedelta(days=1)
    after_from = pivot + timedelta(days=1)
    after_to = pivot + timedelta(days=window_days)

    empty = BeforeAfterReport(
        klass=klass,
        pivot=pivot,
        window_days=window_days,
        before_from=before_from,
        before_to=before_to,
        after_from=after_from,
        after_to=after_to,
        before_tests=0,
        after_tests=0,
        before_students=0,
        after_students=0,
        tasks=(),
        students=(),
        conclusions=(),
    )
    if not klass:
        return empty

    records = class_records(db_path, klass, academic_year=academic_year)
    before = [
        record
        for record in records
        if (day := parse_day(record.get("test_date"))) is not None
        and before_from <= day <= before_to
    ]
    after = [
        record
        for record in records
        if (day := parse_day(record.get("test_date"))) is not None
        and after_from <= day <= after_to
    ]

    before_stats = collect_task_stats(before)
    after_stats = collect_task_stats(after)
    numbers = sorted(set(before_stats) | set(after_stats))
    tasks = tuple(
        TaskDiff(
            number=number,
            before_solved=before_stats.get(number, {}).get("solved", 0),
            before_attempts=before_stats.get(number, {}).get("attempts", 0),
            after_solved=after_stats.get(number, {}).get("solved", 0),
            after_attempts=after_stats.get(number, {}).get("attempts", 0),
        )
        for number in numbers
    )

    before_totals = _student_totals(records, before_from, before_to)
    after_totals = _student_totals(records, after_from, after_to)
    by_id = {
        int(record.get("student_id") or 0): fio_from_mapping(record)
        for record in records
        if int(record.get("student_id") or 0) > 0
    }
    students: list[StudentDiff] = []
    for student_id in sorted(set(before_totals) | set(after_totals)):
        item_before = before_totals.get(student_id, {"solved": 0, "attempts": 0})
        item_after = after_totals.get(student_id, {"solved": 0, "attempts": 0})
        if not item_before["attempts"] and not item_after["attempts"]:
            continue
        students.append(
            StudentDiff(
                student_id=student_id,
                fio=by_id.get(student_id, ""),
                before_solved=item_before["solved"],
                before_attempts=item_before["attempts"],
                after_solved=item_after["solved"],
                after_attempts=item_after["attempts"],
            )
        )
    students.sort(
        key=lambda row: (
            row.delta is None,
            -(row.delta if row.delta is not None else 0),
            row.fio,
        )
    )

    report = BeforeAfterReport(
        klass=klass,
        pivot=pivot,
        window_days=window_days,
        before_from=before_from,
        before_to=before_to,
        after_from=after_from,
        after_to=after_to,
        before_tests=len(before),
        after_tests=len(after),
        before_students=len(before_totals),
        after_students=len(after_totals),
        tasks=tasks,
        students=tuple(students),
        conclusions=(),
    )
    return replace(report, conclusions=_conclusions(report))


def _conclusions(report: BeforeAfterReport) -> tuple[str, ...]:
    if report.before_tests == 0 and report.after_tests == 0:
        return (
            "В выбранных окнах нет обычных тестов — сравнивать нечего.",
            "Увеличьте окно или выберите другую контрольную.",
        )
    lines = [
        f"До контрольной — {report.before_tests} "
        f"{plural_ru(report.before_tests, 'работа', 'работы', 'работ')} у "
        f"{report.before_students} "
        f"{plural_ru(report.before_students, 'ученика', 'учеников', 'учеников')}, "
        f"после — {report.after_tests} "
        f"{plural_ru(report.after_tests, 'работа', 'работы', 'работ')} у "
        f"{report.after_students} "
        f"{plural_ru(report.after_students, 'ученика', 'учеников', 'учеников')}.",
    ]
    delta = report.delta_points
    if delta is None:
        lines.append(
            "С одной стороны не хватает данных: нужны тесты и до, и после "
            "выбранной даты."
        )
        return tuple(lines)

    sign = "+" if delta > 0 else ""
    lines.append(
        f"Доля верных ответов: до {report.before_percent}%, после "
        f"{report.after_percent}% ({sign}{delta} п.п.)."
    )
    improved = report.improved_tasks[:3]
    if improved:
        parts = ", ".join(
            f"№{task.number} ({task.delta:+d} п.п.)" for task in improved
        )
        lines.append(f"Больше всего выросли задания {parts}.")
    worsened = report.worsened_tasks[:3]
    if worsened:
        parts = ", ".join(
            f"№{task.number} ({task.delta:+d} п.п.)" for task in worsened
        )
        lines.append(f"Просели задания {parts}.")
    if any(row.delta is not None for row in report.students):
        lines.append(
            f"Ученики: выросли — {report.improved_students}, "
            f"снизились — {report.worsened_students}."
        )
    return tuple(lines)


__all__ = [
    "BeforeAfterReport",
    "StudentDiff",
    "TaskDiff",
    "load_before_after",
]
