"""Данные для отчёта «Эффект тренировок».

Тренировка — короткий вариант из кабинета ученика: 3 задания, запись
сохраняется с ``blocked=1`` и в обычную статистику не попадает. Отчёт
сравнивает, как ученик решал те же номера заданий в обычных тестах
до первой тренировки и после последней.

Окно сравнения задаётся в днях. Если с одной стороны нет ни одной
попытки, ученик попадает в таблицу, но в средний прирост не входит —
иначе «эффект» считался бы по пустоте.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.core.subject_profile import current_profile
from app.stats.data.report_utils import (
    class_records,
    fio_from_mapping,
    load_class_students,
    mean,
    parse_day,
    plural_ru,
    record_tasks,
    task_type_from_image,
)


@dataclass(frozen=True)
class TrainingTask:
    """Эффект по одному номеру задания (сумма по ученикам)."""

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
class TrainingStudent:
    """Тренировки одного ученика и результат до/после."""

    student_id: int
    fio: str
    practices: int
    numbers: tuple[int, ...]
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

    @property
    def status(self) -> str:
        if not self.numbers:
            return "нет заданий"
        if self.before_attempts <= 0 and self.after_attempts <= 0:
            return "нет данных"
        if self.before_attempts <= 0:
            return "нет «до»"
        if self.after_attempts <= 0:
            return "нет «после»"
        return "ок"

    @property
    def has_data(self) -> bool:
        return self.status == "ок"


@dataclass(frozen=True)
class TrainingReport:
    """Готовый отчёт об эффекте тренировок."""

    klass: str
    date_from: date
    date_to: date
    window_days: int
    students_total: int
    practices_total: int
    students: tuple[TrainingStudent, ...]
    tasks: tuple[TrainingTask, ...]
    conclusions: tuple[str, ...]

    @property
    def students_with_practice(self) -> int:
        return len(self.students)

    @property
    def students_with_data(self) -> int:
        return sum(1 for student in self.students if student.has_data)

    @property
    def average_delta(self) -> int | None:
        values = [
            student.delta
            for student in self.students
            if student.has_data and student.delta is not None
        ]
        if not values:
            return None
        return round(mean(values))

    @property
    def improved(self) -> int:
        return sum(
            1
            for student in self.students
            if student.has_data and (student.delta or 0) > 0
        )

    @property
    def worsened(self) -> int:
        return sum(
            1
            for student in self.students
            if student.has_data and (student.delta or 0) < 0
        )


def _is_practice(record: dict, task_count: int) -> bool:
    """Тренировка = заблокированная запись с неполным набором заданий."""
    if not record.get("blocked"):
        return False
    return 0 < len(record_tasks(record)) < max(1, task_count)


def _practice_numbers(record: dict) -> set[int]:
    numbers: set[int] = set()
    for slot in record_tasks(record).values():
        if not isinstance(slot, dict):
            continue
        number = task_type_from_image(slot.get("image"))
        if number:
            numbers.add(number)
    return numbers


def _task_result(
    record: dict, numbers: set[int]
) -> tuple[int, int]:
    """(решено, попыток) по указанным номерам в одной записи."""
    solved = 0
    attempts = 0
    for key, slot in record_tasks(record).items():
        try:
            number = int(key)
        except (TypeError, ValueError):
            continue
        if number not in numbers or not isinstance(slot, dict):
            continue
        attempts += 1
        try:
            if int(slot.get("is_solved", 0) or 0):
                solved += 1
        except (TypeError, ValueError):
            continue
    return solved, attempts


def load_training_report(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    window_days: int = 30,
    academic_year: str | None = None,
) -> TrainingReport:
    """Собирает эффект тренировок класса за период."""
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    window_days = max(1, int(window_days))
    empty = TrainingReport(
        klass=klass,
        date_from=date_from,
        date_to=date_to,
        window_days=window_days,
        students_total=0,
        practices_total=0,
        students=(),
        tasks=(),
        conclusions=(),
    )
    if not klass:
        return empty

    students = load_class_students(db_path, klass, academic_year)
    by_id = {
        int(student.get("id") or 0): student
        for student in students
        if int(student.get("id") or 0) > 0
    }
    task_count = max(1, current_profile().task_count)
    records = class_records(
        db_path, klass, academic_year=academic_year, include_blocked=True
    )

    practices: dict[int, list[dict]] = {}
    regular: dict[int, list[dict]] = {}
    practices_total = 0
    for record in records:
        record_day = parse_day(record.get("test_date"))
        if record_day is None:
            continue
        student_id = int(record.get("student_id") or 0)
        if _is_practice(record, task_count):
            if date_from <= record_day <= date_to:
                practices.setdefault(student_id, []).append(record)
                practices_total += 1
        elif not record.get("blocked"):
            regular.setdefault(student_id, []).append(record)

    rows: list[TrainingStudent] = []
    task_totals: dict[int, dict[str, int]] = {}
    for student_id, student_practices in practices.items():
        days = [
            day
            for day in (
                parse_day(record.get("test_date")) for record in student_practices
            )
            if day is not None
        ]
        if not days:
            continue
        first_day = min(days)
        last_day = max(days)
        numbers: set[int] = set()
        for record in student_practices:
            numbers.update(_practice_numbers(record))

        before_from = first_day - timedelta(days=window_days)
        before_to = first_day - timedelta(days=1)
        after_from = last_day + timedelta(days=1)
        after_to = last_day + timedelta(days=window_days)

        before_solved = before_attempts = 0
        after_solved = after_attempts = 0
        for record in regular.get(student_id, []):
            record_day = parse_day(record.get("test_date"))
            if record_day is None:
                continue
            if before_from <= record_day <= before_to:
                solved, attempts = _task_result(record, numbers)
                before_solved += solved
                before_attempts += attempts
            elif after_from <= record_day <= after_to:
                solved, attempts = _task_result(record, numbers)
                after_solved += solved
                after_attempts += attempts

        for number in numbers:
            item = task_totals.setdefault(
                number, {"bs": 0, "ba": 0, "as": 0, "aa": 0}
            )
            records = regular.get(student_id, [])
            before = _task_result_for_number(
                records, number, before_from, before_to
            )
            after = _task_result_for_number(
                records, number, after_from, after_to
            )
            item["bs"] += before[0]
            item["ba"] += before[1]
            item["as"] += after[0]
            item["aa"] += after[1]

        rows.append(
            TrainingStudent(
                student_id=student_id,
                fio=fio_from_mapping(by_id.get(student_id, {})),
                practices=len(student_practices),
                numbers=tuple(sorted(numbers)),
                before_solved=before_solved,
                before_attempts=before_attempts,
                after_solved=after_solved,
                after_attempts=after_attempts,
            )
        )

    rows.sort(
        key=lambda row: (
            not row.has_data,
            -(row.delta if row.delta is not None else -999),
            row.fio,
        )
    )
    tasks = tuple(
        TrainingTask(
            number=number,
            before_solved=item["bs"],
            before_attempts=item["ba"],
            after_solved=item["as"],
            after_attempts=item["aa"],
        )
        for number, item in sorted(task_totals.items())
    )

    report = TrainingReport(
        klass=klass,
        date_from=date_from,
        date_to=date_to,
        window_days=window_days,
        students_total=len(by_id),
        practices_total=practices_total,
        students=tuple(rows),
        tasks=tasks,
        conclusions=(),
    )
    return replace(report, conclusions=_conclusions(report))


def _task_result_for_number(
    records: list[dict], number: int, day_from: date, day_to: date
) -> tuple[int, int]:
    """(решено, попыток) по одному номеру за отрезок времени."""
    solved = attempts = 0
    for record in records:
        record_day = parse_day(record.get("test_date"))
        if record_day is None or not (day_from <= record_day <= day_to):
            continue
        slot = record_tasks(record).get(str(number))
        if not isinstance(slot, dict):
            continue
        attempts += 1
        try:
            if int(slot.get("is_solved", 0) or 0):
                solved += 1
        except (TypeError, ValueError):
            continue
    return solved, attempts


def _conclusions(report: TrainingReport) -> tuple[str, ...]:
    lines: list[str] = []
    if report.students_total == 0:
        return ("В выбранном классе нет учеников.",)
    if report.practices_total == 0:
        return (
            "За выбранный период тренировок нет.",
            "Тренировки запускаются из кабинета ученика и сохраняются "
            "отдельно от проверочных работ.",
        )

    lines.append(
        f"Тренировок за период — {report.practices_total} у "
        f"{report.students_with_practice} "
        f"{plural_ru(report.students_with_practice, 'ученика', 'учеников', 'учеников')}."
    )
    average = report.average_delta
    if average is None:
        lines.append(
            "Недостаточно обычных тестов до и после тренировок, чтобы "
            "измерить эффект. Нужны работы с теми же номерами заданий."
        )
    else:
        sign = "+" if average > 0 else ""
        lines.append(
            f"Средний прирост по заданиям — {sign}{average} п.п. "
            f"(учтено {report.students_with_data} "
            f"{plural_ru(report.students_with_data, 'ученик', 'ученика', 'учеников')})."
        )
        lines.append(
            f"Выросли — {report.improved}, снизились — {report.worsened}."
        )
        scored = [task for task in report.tasks if task.delta is not None]
        if scored:
            best = max(scored, key=lambda task: (task.delta, -task.number))
            worst = min(scored, key=lambda task: (task.delta, task.number))
            if best.delta is not None and best.delta > 0:
                lines.append(
                    f"Лучший эффект — задание №{best.number} "
                    f"({best.before_percent}% → {best.after_percent}%, "
                    f"+{best.delta} п.п.)."
                )
            if worst.delta is not None and worst.delta < 0:
                lines.append(
                    f"Хуже стало с заданием №{worst.number} "
                    f"({worst.before_percent}% → {worst.after_percent}%, "
                    f"{worst.delta} п.п.)."
                )
    return tuple(lines)


__all__ = [
    "TrainingReport",
    "TrainingStudent",
    "TrainingTask",
    "load_training_report",
]
