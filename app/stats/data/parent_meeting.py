"""Данные для «Сводки к родительскому собранию».

Одна страница про класс за выбранный период: сколько учеников прошли
тесты, средний балл и оценка, распределение оценок, какие задания
западают, кто не проходил тесты и готовые выводы для выступления.

Считаются только незаблокированные тесты (``blocked = 0``) — обычные
проверочные работы, без тренировок. Период задаётся вручную; для
сравнения берётся такой же отрезок времени непосредственно перед ним.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from app.core.skill_rules import task_number as slot_task_number
from app.stats.data.task_diagnostics import parse_time
from app.stats.data.task_slots import task_count_for_records

# Пороговые значения для вывода «западает / получается».
WEAK_PERCENT = 70
STRONG_PERCENT = 85


@dataclass(frozen=True)
class MeetingStudent:
    """Ученик класса и его результаты за период."""

    student_id: int
    fio: str
    tests: int
    average_score: float
    average_grade: float
    average_percent: int
    last_date: str
    days_since: int | None
    is_exam: bool

    @property
    def never_tested(self) -> bool:
        return not self.last_date

    @property
    def status(self) -> str:
        if self.tests > 0:
            return "активен"
        if self.never_tested:
            return "ни разу"
        return "нет тестов"

    @property
    def idle_text(self) -> str:
        if self.never_tested:
            return "—"
        return f"{self.days_since or 0} дн."


@dataclass(frozen=True)
class MeetingTask:
    """Итог по одному номеру задания за период."""

    number: int
    solved: int
    attempts: int

    @property
    def percent(self) -> int:
        if self.attempts <= 0:
            return 0
        return round(self.solved * 100 / self.attempts)

    @property
    def failed(self) -> int:
        return max(0, self.attempts - self.solved)


@dataclass(frozen=True)
class StudentTaskResult:
    """Итог ученика по одному номеру задания."""

    number: int
    image: str
    attempts: int
    solved: int
    total_seconds: float

    @property
    def percent(self) -> int:
        if self.attempts <= 0:
            return 0
        return round(self.solved * 100 / self.attempts)

    @property
    def average_seconds(self) -> float:
        return self.total_seconds / self.attempts if self.attempts else 0.0


@dataclass(frozen=True)
class StudentParentReport:
    """Персональная сводка для родителей одного ученика."""

    fio: str
    klass: str
    date_from: date
    date_to: date
    task_total: int
    tests: int
    average_score: float
    average_grade: float
    average_percent: int
    last_date: str
    trend_points: int | None
    tasks: tuple[StudentTaskResult, ...]
    conclusions: tuple[str, ...]

    @property
    def weak_tasks(self) -> tuple[StudentTaskResult, ...]:
        return tuple(
            sorted(
                (task for task in self.tasks if task.percent < WEAK_PERCENT),
                key=lambda item: (item.percent, item.number),
            )[:5]
        )

    @property
    def strong_tasks(self) -> tuple[StudentTaskResult, ...]:
        return tuple(
            sorted(
                (task for task in self.tasks if task.percent >= STRONG_PERCENT),
                key=lambda item: (-item.percent, item.number),
            )[:3]
        )


@dataclass(frozen=True)
class ParentMeetingReport:
    """Готовые данные сводки."""

    klass: str
    date_from: date
    date_to: date
    students_total: int
    students_tested: int
    tests_total: int
    task_total: int
    average_score: float
    average_grade: float
    average_percent: int
    grade_counts: tuple[tuple[int, int], ...]
    rows: tuple[MeetingStudent, ...]
    tasks: tuple[MeetingTask, ...]
    missing: tuple[MeetingStudent, ...]
    conclusions: tuple[str, ...]
    trend_points: int | None

    @property
    def tested_percent(self) -> int:
        if self.students_total <= 0:
            return 0
        return round(self.students_tested * 100 / self.students_total)

    @property
    def weak_tasks(self) -> tuple[MeetingTask, ...]:
        """Задания, которые решают верно меньше чем в 70% попыток."""
        return tuple(
            task
            for task in sorted(
                self.tasks, key=lambda item: (item.percent, item.number)
            )
            if task.percent < WEAK_PERCENT
        )[:5]

    @property
    def strong_tasks(self) -> tuple[MeetingTask, ...]:
        """Задания, которые решают верно не меньше чем в 85% попыток."""
        return tuple(
            task
            for task in sorted(
                self.tasks, key=lambda item: (-item.percent, item.number)
            )
            if task.percent >= STRONG_PERCENT
        )[:3]


def _fio(student: dict) -> str:
    return " ".join(
        part
        for part in (
            str(student.get("lname", "")).strip(),
            str(student.get("fname", "")).strip(),
            str(student.get("och", "")).strip(),
        )
        if part
    )


def _parse_day(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _task_totals(record: dict, default_tasks: int) -> tuple[int, int]:
    """(решено, всего заданий) в одной записи теста."""
    tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
    total = len(tasks) or default_tasks
    score = int(record.get("total_score") or 0)
    return max(0, score), max(1, total)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def load_report(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
    today: date | None = None,
) -> ParentMeetingReport:
    """Собирает сводку по классу за период."""
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    today = today or date.today()
    empty = ParentMeetingReport(
        klass=klass,
        date_from=date_from,
        date_to=date_to,
        students_total=0,
        students_tested=0,
        tests_total=0,
        task_total=0,
        average_score=0.0,
        average_grade=0.0,
        average_percent=0,
        grade_counts=tuple((grade, 0) for grade in (5, 4, 3, 2)),
        rows=(),
        tasks=(),
        missing=(),
        conclusions=(),
        trend_points=None,
    )
    if not klass:
        return empty

    try:
        students = [
            student
            for student in read_students_from_db(
                db_path, academic_year=academic_year or None
            )
            if str(student.get("klass", "") or "").strip() == klass
        ]
    except Exception as exc:  # noqa: BLE001 — отчёт не должен ронять окно
        print(f"[parent_meeting] students: {exc}")
        students = []
    by_id = {
        int(student.get("id") or 0): student
        for student in students
        if int(student.get("id") or 0) > 0
    }

    try:
        all_records = list(
            test_history_repo.iter_records(
                db_path, klass=klass, academic_year=academic_year or None
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[parent_meeting] records: {exc}")
        all_records = []

    span = (date_to - date_from).days + 1
    previous_to = date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=span - 1)

    current: list[dict] = []
    previous: list[dict] = []
    last_seen: dict[int, str] = {}
    for record in all_records:
        day = _parse_day(record.get("test_date"))
        if day is None:
            continue
        student_id = int(record.get("student_id") or 0)
        if student_id > 0:
            text = day.isoformat()
            if text > last_seen.get(student_id, ""):
                last_seen[student_id] = text
        if date_from <= day <= date_to:
            current.append(record)
        elif previous_from <= day <= previous_to:
            previous.append(record)

    default_tasks = task_count_for_records(all_records)
    task_total = task_count_for_records(current, default_tasks)

    # --- по ученикам -------------------------------------------------- #
    per_student: dict[int, dict] = {
        student_id: {"tests": 0, "scores": [], "grades": [], "percents": []}
        for student_id in by_id
    }
    grade_counts = {grade: 0 for grade in (5, 4, 3, 2)}
    for record in current:
        student_id = int(record.get("student_id") or 0)
        stats = per_student.get(student_id)
        solved, total = _task_totals(record, task_total)
        grade = int(record.get("grade") or 0)
        if grade in grade_counts:
            grade_counts[grade] += 1
        if stats is None:
            continue
        stats["tests"] += 1
        stats["scores"].append(solved)
        if grade > 0:
            stats["grades"].append(grade)
        stats["percents"].append(solved * 100 / total)

    rows: list[MeetingStudent] = []
    for student_id, student in by_id.items():
        stats = per_student[student_id]
        last_date = last_seen.get(student_id, "")
        last_day = _parse_day(last_date)
        rows.append(
            MeetingStudent(
                student_id=student_id,
                fio=_fio(student),
                tests=int(stats["tests"]),
                average_score=_mean(stats["scores"]),
                average_grade=_mean(stats["grades"]),
                average_percent=round(_mean(stats["percents"])),
                last_date=last_date,
                days_since=(today - last_day).days if last_day is not None else None,
                is_exam=bool(int(student.get("is_exam", 0) or 0)),
            )
        )
    rows.sort(key=lambda row: row.fio)
    missing = tuple(row for row in rows if row.tests == 0)

    # --- по заданиям --------------------------------------------------- #
    task_stats: dict[int, dict] = {}
    for record in current:
        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        for key, slot in tasks.items():
            if not isinstance(slot, dict):
                continue
            number = slot_task_number(key, slot)
            if number is None:
                continue
            item = task_stats.setdefault(number, {"solved": 0, "attempts": 0})
            item["attempts"] += 1
            try:
                item["solved"] += 1 if int(slot.get("is_solved", 0) or 0) else 0
            except (TypeError, ValueError):
                continue
    tasks = tuple(
        MeetingTask(number=number, solved=item["solved"], attempts=item["attempts"])
        for number, item in sorted(task_stats.items())
        if item["attempts"] > 0
    )

    # --- средние и сравнение с прошлым периодом ------------------------ #
    scores = [int(record.get("total_score") or 0) for record in current]
    grades = [
        int(record.get("grade") or 0)
        for record in current
        if int(record.get("grade") or 0) > 0
    ]
    percents = [
        solved * 100 / total
        for solved, total in (
            _task_totals(record, task_total) for record in current
        )
    ]
    previous_percents = [
        solved * 100 / total
        for solved, total in (
            _task_totals(record, task_total) for record in previous
        )
    ]
    trend_points = (
        round(_mean(percents) - _mean(previous_percents))
        if previous_percents and percents
        else None
    )

    report = ParentMeetingReport(
        klass=klass,
        date_from=date_from,
        date_to=date_to,
        students_total=len(by_id),
        students_tested=sum(1 for row in rows if row.tests > 0),
        tests_total=len(current),
        task_total=task_total,
        average_score=_mean([float(value) for value in scores]),
        average_grade=_mean([float(value) for value in grades]),
        average_percent=round(_mean(percents)),
        grade_counts=tuple((grade, grade_counts[grade]) for grade in (5, 4, 3, 2)),
        rows=tuple(rows),
        tasks=tasks,
        missing=missing,
        conclusions=(),
        trend_points=trend_points,
    )
    return replace(report, conclusions=_conclusions(report))


def load_student_reports(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
    today: date | None = None,
) -> list[StudentParentReport]:
    """Персональные сводки по каждому ученику класса за период.

    Нужны для пачки PDF «каждому родителю»: одна страница про ребёнка,
    его задания и что делать дома.
    """
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    today = today or date.today()
    if not klass:
        return []

    try:
        students = [
            student
            for student in read_students_from_db(
                db_path, academic_year=academic_year or None
            )
            if str(student.get("klass", "") or "").strip() == klass
        ]
    except Exception as exc:  # noqa: BLE001
        print(f"[parent_meeting] students: {exc}")
        return []
    by_id = {
        int(student.get("id") or 0): student
        for student in students
        if int(student.get("id") or 0) > 0
    }
    if not by_id:
        return []

    try:
        all_records = list(
            test_history_repo.iter_records(
                db_path, klass=klass, academic_year=academic_year or None
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[parent_meeting] records: {exc}")
        all_records = []

    span = (date_to - date_from).days + 1
    previous_to = date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=span - 1)

    current: dict[int, list[dict]] = {}
    previous: dict[int, list[dict]] = {}
    last_seen: dict[int, str] = {}
    for record in all_records:
        day = _parse_day(record.get("test_date"))
        if day is None:
            continue
        student_id = int(record.get("student_id") or 0)
        if student_id <= 0:
            continue
        text = day.isoformat()
        if text > last_seen.get(student_id, ""):
            last_seen[student_id] = text
        if date_from <= day <= date_to:
            current.setdefault(student_id, []).append(record)
        elif previous_from <= day <= previous_to:
            previous.setdefault(student_id, []).append(record)

    default_tasks = task_count_for_records(all_records)
    task_total = task_count_for_records(
        [record for records in current.values() for record in records],
        default_tasks,
    )

    reports: list[StudentParentReport] = []
    for student_id, student in by_id.items():
        records = current.get(student_id, [])
        previous_records = previous.get(student_id, [])

        scores: list[float] = []
        grades: list[float] = []
        percents: list[float] = []
        for record in records:
            solved, total = _task_totals(record, task_total)
            scores.append(float(solved))
            grade = int(record.get("grade") or 0)
            if grade > 0:
                grades.append(float(grade))
            percents.append(solved * 100 / total)

        previous_percents = [
            solved * 100 / total
            for solved, total in (
                _task_totals(record, task_total) for record in previous_records
            )
        ]
        trend_points = (
            round(_mean(percents) - _mean(previous_percents))
            if percents and previous_percents
            else None
        )

        task_stats: dict[int, dict] = {}
        for record in records:
            tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
            for key, slot in tasks.items():
                if not isinstance(slot, dict):
                    continue
                number = slot_task_number(key, slot)
                if number is None:
                    continue
                item = task_stats.setdefault(
                    int(number),
                    {
                        "image": str(slot.get("image") or ""),
                        "attempts": 0,
                        "solved": 0,
                        "seconds": 0.0,
                    },
                )
                item["attempts"] += 1
                item["seconds"] += parse_time(slot.get("time"))
                try:
                    item["solved"] += 1 if int(slot.get("is_solved", 0) or 0) else 0
                except (TypeError, ValueError):
                    pass

        task_results = tuple(
            StudentTaskResult(
                number=number,
                image=item["image"],
                attempts=item["attempts"],
                solved=item["solved"],
                total_seconds=item["seconds"],
            )
            for number, item in sorted(task_stats.items())
            if item["attempts"] > 0
        )

        last_date = last_seen.get(student_id, "")
        report = StudentParentReport(
            fio=_fio(student),
            klass=klass,
            date_from=date_from,
            date_to=date_to,
            task_total=task_total,
            tests=len(records),
            average_score=_mean(scores),
            average_grade=_mean(grades),
            average_percent=round(_mean(percents)),
            last_date=last_date,
            trend_points=trend_points,
            tasks=task_results,
            conclusions=(),
        )
        reports.append(replace(report, conclusions=_student_conclusions(report)))

    reports.sort(key=lambda item: item.fio)
    return reports


def _student_conclusions(report: StudentParentReport) -> tuple[str, ...]:
    """Короткие выводы для родителей по одному ученику."""
    lines: list[str] = []
    if report.tests <= 0:
        lines.append(
            "За выбранный период проверочных работ нет — оценивать "
            "динамику пока не по чему."
        )
        lines.append(
            "Стоит обсудить с учителем, когда ребёнок сможет пройти "
            "ближайший вариант, и начать с коротких тренировок."
        )
        return tuple(lines)

    lines.append(
        f"Пройдено работ: {report.tests}. Средний балл — "
        f"{report.average_score:.1f} из {report.task_total}, "
        f"средняя оценка — {report.average_grade:.1f}."
    )
    if report.average_percent >= 85:
        lines.append(
            "Результат стабильно высокий: ученик уверенно справляется "
            "с большинством заданий."
        )
    elif report.average_percent >= 70:
        lines.append(
            "Результат хороший. Основная задача — не терять баллы на "
            "знакомых заданиях и разобрать единичные ошибки."
        )
    elif report.average_percent >= 50:
        lines.append(
            "Результат средний: базовые задания получаются, но часть "
            "тем требует отработки."
        )
    else:
        lines.append(
            "Результат пока ниже желаемого. Важно начинать с простых "
            "заданий и закреплять каждый разобранный тип."
        )

    weak = report.weak_tasks
    if weak:
        names = ", ".join(
            f"№{task.number} ({task.percent}%)" for task in weak
        )
        lines.append(f"Требуют отработки задания: {names}.")
    else:
        lines.append(
            "Заданий, которые стабильно западают, за период не выявлено."
        )

    strong = report.strong_tasks
    if strong:
        names = ", ".join(f"№{task.number}" for task in strong)
        lines.append(f"Лучше всего получаются задания: {names}.")

    if report.trend_points is not None:
        if report.trend_points > 0:
            lines.append(
                f"По сравнению с предыдущим периодом результат вырос "
                f"на {report.trend_points} п.п."
            )
        elif report.trend_points < 0:
            lines.append(
                f"По сравнению с предыдущим периодом результат снизился "
                f"на {abs(report.trend_points)} п.п."
            )
        else:
            lines.append("Результат держится на уровне предыдущего периода.")

    lines.append(
        "Дома достаточно 15–20 минут: разобрать одну ошибку из работы, "
        "затем решить похожее задание и проверить ответ."
    )
    return tuple(lines)


def _conclusions(report: ParentMeetingReport) -> tuple[str, ...]:
    """Короткие тезисы, которые можно прочитать на собрании."""
    lines: list[str] = []
    if report.students_total == 0:
        return ("В выбранном классе нет учеников.",)

    lines.append(
        f"Тесты за период прошли {report.students_tested} из "
        f"{report.students_total} учеников ({report.tested_percent}%)."
    )
    if report.tests_total:
        lines.append(
            f"Всего проверочных работ — {report.tests_total}, средний балл — "
            f"{report.average_score:.1f} из {report.task_total}, средняя "
            f"оценка — {report.average_grade:.1f}."
        )
    else:
        lines.append("За выбранный период проверочных работ не было.")

    if report.trend_points is not None:
        if report.trend_points > 0:
            lines.append(
                f"По сравнению с предыдущим периодом результат вырос "
                f"на {report.trend_points} п.п."
            )
        elif report.trend_points < 0:
            lines.append(
                f"По сравнению с предыдущим периодом результат снизился "
                f"на {abs(report.trend_points)} п.п."
            )
        else:
            lines.append("По сравнению с предыдущим периодом результат не изменился.")

    weak = report.weak_tasks
    if weak:
        numbers = ", ".join(f"№{task.number}" for task in weak[:3])
        lines.append(
            f"Требуют повторения задания {numbers} — их решают верно "
            f"только {weak[0].percent}% попыток."
        )
    strong = report.strong_tasks
    if strong:
        numbers = ", ".join(f"№{task.number}" for task in strong)
        lines.append(f"Уверенно получаются задания {numbers}.")

    twos = dict(report.grade_counts).get(2, 0)
    if twos:
        share = round(twos * 100 / report.tests_total) if report.tests_total else 0
        lines.append(f"Оценок «2» — {twos} ({share}% работ).")

    if report.missing:
        never = sum(1 for row in report.missing if row.never_tested)
        text = f"Без проверочных работ за период — {len(report.missing)} учеников"
        if never:
            text += f", из них {never} не проходили тесты ни разу"
        lines.append(text + ".")

    return tuple(lines)


__all__ = [
    "MeetingStudent",
    "MeetingTask",
    "ParentMeetingReport",
    "StudentParentReport",
    "StudentTaskResult",
    "load_report",
    "load_student_reports",
]
