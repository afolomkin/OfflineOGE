"""Данные для отчёта «Эффект тренировок».

Тренировка — короткий вариант из кабинета ученика: 3 задания, запись
сохраняется с ``blocked=1`` и в обычную статистику не попадает. Отчёт
сравнивает, как ученик решал те же номера заданий в обычных тестах
до первой тренировки и после последней.

Кроме результатов по заданиям отчёт восстанавливает микронавыки: по
решённым заданиям накапливается тот же шаг, что и при сохранении теста
(``+0,2`` за задание, ``+0,15`` с теорией, не выше ``1,0``). Сравниваются
значения до первой тренировки и после последней с окном наблюдения.

Окно сравнения задаётся в днях. Если с одной стороны нет ни одной
попытки, ученик попадает в таблицу, но в средний прирост не входит —
иначе «эффект» считался бы по пустоте.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.core.db_pool import SCREEN_TIMEOUT, open_read_connection
from app.core.skill_rules import (
    task_number as slot_task_number,
    theory_used as slot_theory_used,
)
from app.core.student_profile_repo import _skills_from_mapping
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
class TrainingSkill:
    """Микронавык тренированных заданий: средние значения до и после."""

    skill_id: int
    skill_name: str
    task_type: int
    before_percent: int
    after_percent: int
    students: int

    @property
    def delta(self) -> int:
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
    before_skills: dict[int, float]
    after_skills: dict[int, float]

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

    @property
    def skill_ids(self) -> set[int]:
        """Навыки, которые были у ученика до или появились после."""
        return set(self.before_skills) | set(self.after_skills)

    @property
    def skill_delta(self) -> int | None:
        """Средний прирост микронавыков в процентных пунктах."""
        ids = self.skill_ids
        if not ids:
            return None
        total = sum(
            self.after_skills.get(skill_id, 0.0)
            - self.before_skills.get(skill_id, 0.0)
            for skill_id in ids
        )
        return round(total * 100 / len(ids))

    @property
    def skills_gained(self) -> int:
        """Сколько микронавыков выросло после тренировок."""
        return sum(
            1
            for skill_id in self.skill_ids
            if self.after_skills.get(skill_id, 0.0)
            > self.before_skills.get(skill_id, 0.0)
        )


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
    skills: tuple[TrainingSkill, ...]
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

    @property
    def students_with_skills(self) -> int:
        return sum(
            1 for student in self.students if student.skill_delta is not None
        )

    @property
    def average_skill_delta(self) -> int | None:
        values = [
            student.skill_delta
            for student in self.students
            if student.skill_delta is not None
        ]
        return round(mean(values)) if values else None


def _is_practice(record: dict, task_count: int) -> bool:
    """Тренировка = заблокированная запись с неполным набором заданий."""
    if not record.get("blocked"):
        return False
    return 0 < len(record_tasks(record)) < max(1, task_count)


def _load_skill_data(
    db_path: str,
) -> tuple[dict[str, list[int]], dict[str, list[str]], dict[int, tuple[str, int]]]:
    """Каталог навыков и расположение заданий одним чтением.

    ``task_skills`` хранит настоящий путь задания (``9/имя.png``), а
    тренировка пишет задание в позицию 1..3. Поэтому карта по имени файла
    нужна, чтобы восстановить и номер задания, и его микронавыки.
    """
    if not os.path.isfile(db_path):
        return {}, {}, {}
    conn = None
    try:
        conn = open_read_connection(db_path, timeout=SCREEN_TIMEOUT)
        task_rows = conn.execute("SELECT image_path FROM tasks").fetchall()
        skill_rows = conn.execute(
            "SELECT task_id, skill_id FROM task_skills"
        ).fetchall()
        meta_rows = conn.execute(
            "SELECT skill_id, skill_name, task_type FROM skills"
        ).fetchall()
    except sqlite3.Error as exc:  # noqa: BLE001 — отчёт не должен падать
        print(f"[training_effect] навыки: {exc}")
        return {}, {}, {}
    finally:
        if conn is not None:
            conn.close()

    mapping: dict[str, list[int]] = {}
    for task_id, skill_id in skill_rows:
        try:
            mapping.setdefault(str(task_id), []).append(int(skill_id))
        except (TypeError, ValueError):
            continue

    by_name: dict[str, list[str]] = {}
    for (path,) in task_rows:
        task_id = str(path or "").strip()
        if not task_id:
            continue
        by_name.setdefault(os.path.basename(task_id), []).append(task_id)

    meta: dict[int, tuple[str, int]] = {}
    for skill_id, name, task_type in meta_rows:
        try:
            meta[int(skill_id)] = (
                str(name or f"Навык {skill_id}"),
                int(task_type or 0),
            )
        except (TypeError, ValueError):
            continue
    return mapping, by_name, meta


def _task_id_for_slot(
    key: str, slot, by_name: dict[str, list[str]]
) -> str:
    """Настоящий ``task_id`` задания: ``9/имя.png`` вместо позиции 1..3."""
    if not isinstance(slot, dict):
        return ""
    name = os.path.basename(str(slot.get("image") or "").strip())
    if not name:
        return ""
    raw = slot.get("task_number")
    if raw is not None:
        try:
            explicit = int(raw)
        except (TypeError, ValueError):
            explicit = 0
        if explicit > 0:
            return f"{explicit}/{name}"
    try:
        number = int(key)
    except (TypeError, ValueError):
        number = 0
    direct = f"{number}/{name}" if number else name
    candidates = by_name.get(name) or []
    if direct in candidates:
        return direct
    if candidates:
        return candidates[0]
    return direct


def _slot_number(key: str, slot, by_name: dict[str, list[str]]) -> int | None:
    """Номер задания по файлу; позиция в тренировке не совпадает с номером."""
    if isinstance(slot, dict):
        raw = slot.get("task_number")
        if raw is not None:
            try:
                explicit = int(raw)
            except (TypeError, ValueError):
                explicit = 0
            if explicit > 0:
                return explicit
        image = slot.get("image")
    else:
        image = slot
    name = os.path.basename(str(image or "").strip())
    numbers: set[int] = set()
    for task_id in by_name.get(name) or []:
        prefix = str(task_id).split("/", 1)[0]
        if prefix.isdigit():
            numbers.add(int(prefix))
    if not numbers:
        return task_type_from_image(image)
    try:
        position = int(key)
    except (TypeError, ValueError):
        position = 0
    if position in numbers:
        return position
    return min(numbers)


def _practice_numbers(
    record: dict, by_name: dict[str, list[str]] = {}
) -> set[int]:
    numbers: set[int] = set()
    for key, slot in record_tasks(record).items():
        if not isinstance(slot, dict):
            continue
        number = _slot_number(str(key), slot, by_name)
        if number:
            numbers.add(number)
    return numbers


def _skill_items(
    record: dict, by_name: dict[str, list[str]]
) -> list[tuple[str, bool]]:
    """Решённые задания записи как ``(task_id, была ли теория)``."""
    items: list[tuple[str, bool]] = []
    for key, slot in record_tasks(record).items():
        if not isinstance(slot, dict):
            continue
        try:
            if not int(slot.get("is_solved") or 0):
                continue
        except (TypeError, ValueError):
            continue
        task_id = _task_id_for_slot(str(key), slot, by_name)
        if not task_id:
            continue
        items.append((task_id, slot_theory_used(slot)))
    return items


def _record_moment(record: dict) -> str:
    """Момент сдачи ``YYYY-MM-DDTHH:MM:SS`` (или пустая строка)."""
    return str(record.get("finished_at") or "").strip()


def _is_before_first(
    record: dict, first_day: date, first_moment: str
) -> bool:
    """Запись строго до первой тренировки периода."""
    day = parse_day(record.get("test_date"))
    if day is None or day > first_day:
        return False
    if day < first_day:
        return True
    moment = _record_moment(record)
    if moment and first_moment:
        return moment < first_moment
    # Без времени у одной из записей порядок внутри дня неизвестен:
    # считаем её «до», чтобы не приписать тренировке чужой прирост.
    return True


def _is_through(record: dict, cutoff_day: date) -> bool:
    day = parse_day(record.get("test_date"))
    return day is not None and day <= cutoff_day


def _accumulate_skills(
    records: list[dict],
    predicate,
    mapping: dict[str, list[int]],
    by_name: dict[str, list[str]],
) -> dict[int, float]:
    """Накапливает микронавыки по записям, подходящим под условие."""
    items: list[tuple[str, bool]] = []
    for record in records:
        if predicate(record):
            items.extend(_skill_items(record, by_name))
    return _skills_from_mapping(items, mapping) if items else {}


def _task_result(
    record: dict, numbers: set[int]
) -> tuple[int, int]:
    """(решено, попыток) по указанным номерам в одной записи."""
    solved = 0
    attempts = 0
    for key, slot in record_tasks(record).items():
        if not isinstance(slot, dict):
            continue
        number = slot_task_number(key, slot)
        if number is None or number not in numbers:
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
        skills=(),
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

    mapping, by_name, skill_meta = _load_skill_data(db_path)

    # Для навыков нужны и тренировки, и обычные тесты: blocked-тесты без
    # полного набора заданий — это тренировки, их вклад тоже учитывается.
    skill_records: dict[int, list[dict]] = {}
    for record in records:
        student_id = int(record.get("student_id") or 0)
        if record.get("blocked") and not _is_practice(record, task_count):
            continue
        skill_records.setdefault(student_id, []).append(record)

    rows: list[TrainingStudent] = []
    task_totals: dict[int, dict[str, int]] = {}
    skill_totals: dict[int, dict[str, float]] = {}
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
        focus_skills: set[int] = set()
        for record in student_practices:
            numbers.update(_practice_numbers(record, by_name))
            for key, slot in record_tasks(record).items():
                if not isinstance(slot, dict):
                    continue
                task_id = _task_id_for_slot(
                    str(key), slot, by_name
                )
                for skill_id in mapping.get(task_id, ()):
                    focus_skills.add(int(skill_id))

        before_from = first_day - timedelta(days=window_days)
        before_to = first_day - timedelta(days=1)
        after_from = last_day + timedelta(days=1)
        after_to = last_day + timedelta(days=window_days)
        cutoff_day = last_day + timedelta(days=window_days)
        first_moment = min(
            (
                _record_moment(record)
                for record in student_practices
                if parse_day(record.get("test_date")) == first_day
                and _record_moment(record)
            ),
            default="",
        )

        regular_records = regular.get(student_id, [])
        before_solved = before_attempts = 0
        after_solved = after_attempts = 0
        for record in regular_records:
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
            before = _task_result_for_number(
                regular_records, number, before_from, before_to
            )
            after = _task_result_for_number(
                regular_records, number, after_from, after_to
            )
            item["bs"] += before[0]
            item["ba"] += before[1]
            item["as"] += after[0]
            item["aa"] += after[1]

        student_records = skill_records.get(student_id, [])
        before_skills = _accumulate_skills(
            student_records,
            lambda record: _is_before_first(record, first_day, first_moment),
            mapping,
            by_name,
        )
        after_skills = _accumulate_skills(
            student_records,
            lambda record: _is_through(record, cutoff_day),
            mapping,
            by_name,
        )
        before_skills = {
            skill_id: value
            for skill_id, value in before_skills.items()
            if skill_id in focus_skills
        }
        after_skills = {
            skill_id: value
            for skill_id, value in after_skills.items()
            if skill_id in focus_skills
        }
        for skill_id in focus_skills:
            before_value = before_skills.get(skill_id)
            after_value = after_skills.get(skill_id)
            if before_value is None and after_value is None:
                continue
            item = skill_totals.setdefault(
                skill_id, {"before": 0.0, "after": 0.0, "students": 0}
            )
            item["before"] += before_value or 0.0
            item["after"] += after_value or 0.0
            item["students"] += 1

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
                before_skills=before_skills,
                after_skills=after_skills,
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
    skills: list[TrainingSkill] = []
    for skill_id, item in sorted(
        skill_totals.items(),
        key=lambda pair: (
            -(pair[1]["after"] - pair[1]["before"]),
            pair[0],
        ),
    ):
        count = int(item["students"])
        if count <= 0:
            continue
        name, task_type = skill_meta.get(skill_id, (f"Навык {skill_id}", 0))
        skills.append(
            TrainingSkill(
                skill_id=skill_id,
                skill_name=name,
                task_type=task_type,
                before_percent=round(item["before"] * 100 / count),
                after_percent=round(item["after"] * 100 / count),
                students=count,
            )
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
        skills=tuple(skills),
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
        for key, slot in record_tasks(record).items():
            if not isinstance(slot, dict):
                continue
            if slot_task_number(key, slot) != number:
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
    skill_average = report.average_skill_delta
    if skill_average is not None:
        skill_sign = "+" if skill_average > 0 else ""
        lines.append(
            f"Средний прирост микронавыков — "
            f"{skill_sign}{skill_average} п.п. "
            f"(учтено {report.students_with_skills} "
            f"{plural_ru(report.students_with_skills, 'ученик', 'ученика', 'учеников')})."
        )
        best_skill = report.skills[0] if report.skills else None
        if best_skill is not None and best_skill.delta > 0:
            lines.append(
                f"Быстрее всего рос навык «{best_skill.skill_name}» "
                f"({best_skill.before_percent}% → "
                f"{best_skill.after_percent}%, "
                f"+{best_skill.delta} п.п.)."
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
    "TrainingSkill",
    "TrainingStudent",
    "TrainingTask",
    "load_training_report",
]
