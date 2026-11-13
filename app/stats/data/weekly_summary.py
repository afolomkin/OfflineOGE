"""Данные для «Сводки класса за неделю».

Неделя — календарная, с понедельника по воскресенье. Сводка отвечает
на вопросы «что было на этой неделе»: сколько работ, кто писал, как
распределились результаты, какие задания западают и кто не писал
вообще. Для сравнения средних баллов задаются два произвольных периода
с датами «от» и «до».
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.stats.data.report_utils import (
    class_records,
    collect_task_stats,
    fio_from_mapping,
    load_class_students,
    mean,
    parse_day,
    plural_ru,
    record_percent,
)
from app.stats.data.task_slots import task_count_for_records

WEAK_PERCENT = 70
STRONG_PERCENT = 85


@dataclass(frozen=True)
class WeekDay:
    """Итог одного дня недели."""

    day: date
    tests: int
    students: int
    average_score: float
    average_grade: float
    percent: int

    @property
    def has_data(self) -> bool:
        return self.tests > 0


@dataclass(frozen=True)
class WeekStudent:
    """Ученик и его результаты за неделю."""

    student_id: int
    fio: str
    tests: int
    average_score: float
    average_grade: float
    percent: int
    is_exam: bool


@dataclass(frozen=True)
class ScoreComparisonRow:
    """Средний балл ученика в двух периодах."""

    student_id: int
    fio: str
    is_exam: bool
    first_score: float
    second_score: float
    first_tests: int
    second_tests: int

    @property
    def delta(self) -> float:
        return self.second_score - self.first_score

    @property
    def trend(self) -> str:
        """``up`` / ``down`` / ``same`` / ``none`` — по среднему баллу.

        ``none`` означает, что ученик не писал работы ни в одном периоде:
        в таблице у него остаются нули, но сравнивать нечего.
        """
        if self.first_tests == 0 and self.second_tests == 0:
            return "none"
        if self.delta > 0.049:
            return "up"
        if self.delta < -0.049:
            return "down"
        return "same"


@dataclass(frozen=True)
class ScoreComparison:
    """Сравнение средних баллов класса за два произвольных периода."""

    klass: str
    first_start: date
    first_end: date
    second_start: date
    second_end: date
    rows: tuple[ScoreComparisonRow, ...]

    @property
    def students_total(self) -> int:
        return len(self.rows)

    @property
    def improved(self) -> int:
        return sum(1 for row in self.rows if row.trend == "up")

    @property
    def declined(self) -> int:
        return sum(1 for row in self.rows if row.trend == "down")

    @property
    def unchanged(self) -> int:
        return sum(1 for row in self.rows if row.trend == "same")

    @property
    def without_works(self) -> int:
        return sum(1 for row in self.rows if row.trend == "none")


@dataclass(frozen=True)
class WeekTask:
    """Итог по одному номеру задания."""

    number: int
    solved: int
    attempts: int

    @property
    def percent(self) -> int:
        return round(self.solved * 100 / self.attempts) if self.attempts else 0


@dataclass(frozen=True)
class WeeklySummary:
    """Готовая сводка недели."""

    klass: str
    week_start: date
    week_end: date
    students_total: int
    students_tested: int
    tests_total: int
    task_total: int
    average_score: float
    average_grade: float
    average_percent: int
    days: tuple[WeekDay, ...]
    rows: tuple[WeekStudent, ...]
    missing: tuple[WeekStudent, ...]
    tasks: tuple[WeekTask, ...]
    previous_tests: int
    previous_percent: int | None
    conclusions: tuple[str, ...]

    @property
    def tested_percent(self) -> int:
        if self.students_total <= 0:
            return 0
        return round(self.students_tested * 100 / self.students_total)

    @property
    def delta_points(self) -> int | None:
        if self.previous_percent is None:
            return None
        return self.average_percent - self.previous_percent

    @property
    def weak_tasks(self) -> tuple[WeekTask, ...]:
        return tuple(
            task
            for task in sorted(
                self.tasks, key=lambda item: (item.percent, item.number)
            )
            if task.percent < WEAK_PERCENT
        )[:3]

    @property
    def strong_tasks(self) -> tuple[WeekTask, ...]:
        return tuple(
            task
            for task in sorted(
                self.tasks, key=lambda item: (-item.percent, item.number)
            )
            if task.percent >= STRONG_PERCENT
        )[:3]

    @property
    def best_day(self) -> WeekDay | None:
        active = [day for day in self.days if day.has_data]
        if not active:
            return None
        return max(active, key=lambda day: (day.average_score, day.tests))


def week_bounds(day: date) -> tuple[date, date]:
    """Понедельник и воскресенье недели, в которую попадает ``day``."""
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def load_weekly_summary(
    db_path: str,
    klass: str,
    day: date,
    *,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> WeeklySummary:
    """Собирает сводку класса за неделю, содержащую ``day``."""
    week_start, week_end = week_bounds(day)
    empty = WeeklySummary(
        klass=klass,
        week_start=week_start,
        week_end=week_end,
        students_total=0,
        students_tested=0,
        tests_total=0,
        task_total=0,
        average_score=0.0,
        average_grade=0.0,
        average_percent=0,
        days=(),
        rows=(),
        missing=(),
        tasks=(),
        previous_tests=0,
        previous_percent=None,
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
    all_records = class_records(
        db_path, klass, academic_year=academic_year
    )

    previous_start = week_start - timedelta(days=7)
    previous_end = week_start - timedelta(days=1)

    current: list[dict] = []
    previous: list[dict] = []
    for record in all_records:
        record_day = parse_day(record.get("test_date"))
        if record_day is None:
            continue
        if week_start <= record_day <= week_end:
            current.append(record)
        elif previous_start <= record_day <= previous_end:
            previous.append(record)

    task_total = task_count_for_records(current + previous, task_count)

    # --- по дням ------------------------------------------------------- #
    per_day: dict[date, list[dict]] = {
        week_start + timedelta(days=offset): []
        for offset in range(7)
    }
    for record in current:
        record_day = parse_day(record.get("test_date"))
        if record_day in per_day:
            per_day[record_day].append(record)

    days: list[WeekDay] = []
    for record_day in sorted(per_day):
        items = per_day[record_day]
        scores = [int(record.get("total_score") or 0) for record in items]
        grades = [
            int(record.get("grade") or 0)
            for record in items
            if int(record.get("grade") or 0) > 0
        ]
        days.append(
            WeekDay(
                day=record_day,
                tests=len(items),
                students=len({int(record.get("student_id") or 0) for record in items}),
                average_score=mean(scores),
                average_grade=mean(grades),
                percent=round(mean(record_percent(record, task_total) for record in items)),
            )
        )

    # --- по ученикам --------------------------------------------------- #
    per_student: dict[int, dict] = {
        student_id: {"tests": 0, "scores": [], "grades": [], "percents": []}
        for student_id in by_id
    }
    for record in current:
        student_id = int(record.get("student_id") or 0)
        stats = per_student.get(student_id)
        if stats is None:
            continue
        stats["tests"] += 1
        stats["scores"].append(int(record.get("total_score") or 0))
        grade = int(record.get("grade") or 0)
        if grade > 0:
            stats["grades"].append(grade)
        stats["percents"].append(record_percent(record, task_total))

    rows: list[WeekStudent] = []
    missing: list[WeekStudent] = []
    for student_id, student in by_id.items():
        stats = per_student[student_id]
        row = WeekStudent(
            student_id=student_id,
            fio=fio_from_mapping(student),
            tests=int(stats["tests"]),
            average_score=mean(stats["scores"]),
            average_grade=mean(stats["grades"]),
            percent=round(mean(stats["percents"])),
            is_exam=bool(int(student.get("is_exam", 0) or 0)),
        )
        if row.tests:
            rows.append(row)
        else:
            missing.append(row)
    rows.sort(key=lambda row: (-row.percent, -row.average_score, row.fio))
    missing.sort(key=lambda row: row.fio)

    # --- по заданиям --------------------------------------------------- #
    task_stats = collect_task_stats(current)
    tasks = tuple(
        WeekTask(number=number, solved=item["solved"], attempts=item["attempts"])
        for number, item in sorted(task_stats.items())
        if item["attempts"] > 0
    )

    previous_percent = (
        round(mean(record_percent(record, task_total) for record in previous))
        if previous
        else None
    )

    summary = WeeklySummary(
        klass=klass,
        week_start=week_start,
        week_end=week_end,
        students_total=len(by_id),
        students_tested=len(rows),
        tests_total=len(current),
        task_total=task_total,
        average_score=mean([int(record.get("total_score") or 0) for record in current]),
        average_grade=mean(
            [
                int(record.get("grade") or 0)
                for record in current
                if int(record.get("grade") or 0) > 0
            ]
        ),
        average_percent=round(
            mean(record_percent(record, task_total) for record in current)
        ),
        days=tuple(days),
        rows=tuple(rows),
        missing=tuple(missing),
        tasks=tasks,
        previous_tests=len(previous),
        previous_percent=previous_percent,
        conclusions=(),
    )
    return replace(summary, conclusions=_conclusions(summary))


def load_score_comparison(
    db_path: str,
    klass: str,
    first_start: date,
    first_end: date,
    second_start: date,
    second_end: date,
    *,
    academic_year: str | None = None,
) -> ScoreComparison:
    """Сравнивает средние баллы учеников класса за два периода.

    Границы периодов задаются явно и включаются в диапазон. Если границы
    перепутаны, они меняются местами. Ученики без работ за период остаются
    в таблице со средним баллом ``0.0``.
    """
    if first_start > first_end:
        first_start, first_end = first_end, first_start
    if second_start > second_end:
        second_start, second_end = second_end, second_start

    empty = ScoreComparison(
        klass=klass,
        first_start=first_start,
        first_end=first_end,
        second_start=second_start,
        second_end=second_end,
        rows=(),
    )
    if not klass:
        return empty

    students = load_class_students(db_path, klass, academic_year)
    by_id = {
        int(student.get("id") or 0): student
        for student in students
        if int(student.get("id") or 0) > 0
    }
    if not by_id:
        return empty

    first_tests = {student_id: 0 for student_id in by_id}
    second_tests = {student_id: 0 for student_id in by_id}
    first_scores: dict[int, list[int]] = {student_id: [] for student_id in by_id}
    second_scores: dict[int, list[int]] = {student_id: [] for student_id in by_id}
    for record in class_records(
        db_path, klass, academic_year=academic_year
    ):
        student_id = int(record.get("student_id") or 0)
        if student_id not in by_id:
            continue
        record_day = parse_day(record.get("test_date"))
        if record_day is None:
            continue
        score = int(record.get("total_score") or 0)
        if first_start <= record_day <= first_end:
            first_tests[student_id] += 1
            first_scores[student_id].append(score)
        if second_start <= record_day <= second_end:
            second_tests[student_id] += 1
            second_scores[student_id].append(score)

    rows: list[ScoreComparisonRow] = []
    for student_id, student in by_id.items():
        first_values = first_scores[student_id]
        second_values = second_scores[student_id]
        rows.append(
            ScoreComparisonRow(
                student_id=student_id,
                fio=fio_from_mapping(student),
                is_exam=bool(int(student.get("is_exam", 0) or 0)),
                first_score=mean(first_values) if first_values else 0.0,
                second_score=mean(second_values) if second_values else 0.0,
                first_tests=first_tests[student_id],
                second_tests=second_tests[student_id],
            )
        )
    rows.sort(key=lambda row: (row.fio, row.student_id))
    return replace(empty, rows=tuple(rows))


def _conclusions(summary: WeeklySummary) -> tuple[str, ...]:
    """Короткие тезисы для учителя."""
    lines: list[str] = []
    if summary.students_total == 0:
        return ("В выбранном классе нет учеников.",)

    score_text = f"{summary.average_score:.1f}".replace(".", ",")
    grade_text = f"{summary.average_grade:.1f}".replace(".", ",")
    lines.append(
        f"За неделю {summary.tests_total} "
        f"{plural_ru(summary.tests_total, 'работа', 'работы', 'работ')}, писали "
        f"{summary.students_tested} из {summary.students_total} учеников "
        f"({summary.tested_percent}%)."
    )
    if summary.tests_total:
        lines.append(
            f"Средний балл — {score_text} из {max(1, summary.task_total)}, "
            f"средняя оценка — {grade_text}."
        )
    else:
        lines.append("За эту неделю проверочных работ не было.")

    best = summary.best_day
    if best is not None:
        best_text = f"{best.average_score:.1f}".replace(".", ",")
        lines.append(
            f"Лучший день — {best.day.strftime('%d.%m')}: {best.tests} "
            f"{plural_ru(best.tests, 'работа', 'работы', 'работ')}, "
            f"средний балл {best_text}."
        )

    weak = summary.weak_tasks
    if weak:
        numbers = ", ".join(f"№{task.number}" for task in weak)
        lines.append(
            f"Требуют повторения задания {numbers} — верно решают "
            f"{weak[0].percent}% попыток."
        )
    strong = summary.strong_tasks
    if strong:
        numbers = ", ".join(f"№{task.number}" for task in strong)
        lines.append(f"Уверенно получаются задания {numbers}.")

    delta = summary.delta_points
    if delta is not None:
        if delta > 0:
            lines.append(
                f"По сравнению с прошлой неделей результат вырос на {delta} п.п."
            )
        elif delta < 0:
            lines.append(
                f"По сравнению с прошлой неделей результат снизился "
                f"на {abs(delta)} п.п."
            )
        else:
            lines.append("По сравнению с прошлой неделей результат не изменился.")
    elif summary.previous_tests == 0:
        lines.append("На прошлой неделе работ не было — сравнивать не с чем.")

    if summary.missing:
        count = len(summary.missing)
        lines.append(
            f"Не писали на неделе — {count} "
            f"{plural_ru(count, 'ученик', 'ученика', 'учеников')}."
        )
    return tuple(lines)


__all__ = [
    "ScoreComparison",
    "ScoreComparisonRow",
    "WeekDay",
    "WeekStudent",
    "WeekTask",
    "WeeklySummary",
    "load_score_comparison",
    "load_weekly_summary",
    "week_bounds",
]
