"""Данные для «Сравнения классов».

Один период — все классы рядом: сколько учеников, сколько работ,
средний балл, оценка и доля решённого. Дополнительно строится матрица
«задание × класс», чтобы видеть, где один класс проседает, а другой
уже освоил номер. Для каждого класса считается изменение к такому же
предыдущему отрезку времени.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from app.stats.data.report_utils import (
    collect_task_stats,
    mean,
    record_percent,
)
from app.stats.data.task_slots import task_count_for_records


@dataclass(frozen=True)
class ClassRow:
    """Итог одного класса за период."""

    klass: str
    students_total: int
    students_tested: int
    tests_total: int
    average_score: float
    average_grade: float
    percent: int
    previous_percent: int | None

    @property
    def tested_percent(self) -> int:
        if self.students_total <= 0:
            return 0
        return round(self.students_tested * 100 / self.students_total)

    @property
    def delta_points(self) -> int | None:
        if self.previous_percent is None:
            return None
        return self.percent - self.previous_percent


@dataclass(frozen=True)
class CompareTask:
    """Строка матрицы: номер задания и проценты по классам."""

    number: int
    values: tuple[int | None, ...]


@dataclass(frozen=True)
class ClassCompare:
    """Готовое сравнение классов."""

    date_from: date
    date_to: date
    classes: tuple[ClassRow, ...]
    tasks: tuple[CompareTask, ...]

    @property
    def total_tests(self) -> int:
        return sum(row.tests_total for row in self.classes)

    @property
    def total_students(self) -> int:
        return sum(row.students_total for row in self.classes)

    @property
    def average_percent(self) -> int:
        return round(mean([row.percent for row in self.classes if row.tests_total]))

    @property
    def best_class(self) -> ClassRow | None:
        active = [row for row in self.classes if row.tests_total]
        if not active:
            return None
        return max(active, key=lambda row: (row.percent, row.average_score))


def _load_students_by_class(
    db_path: str, academic_year: str | None
) -> dict[str, list[dict]]:
    try:
        students = read_students_from_db(
            db_path, academic_year=academic_year or None
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[class_compare] students: {exc}")
        return {}
    grouped: dict[str, list[dict]] = {}
    for student in students:
        klass = str(student.get("klass", "") or "").strip()
        if klass:
            grouped.setdefault(klass, []).append(student)
    return grouped


def _available_classes(
    db_path: str, academic_year: str | None, grouped: dict[str, list[dict]]
) -> list[str]:
    classes = set(grouped)
    try:
        classes.update(
            test_history_repo.existing_classes(
                db_path, academic_year=academic_year or None
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[class_compare] classes: {exc}")
    return sorted(klass for klass in classes if klass)


def load_class_compare(
    db_path: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> ClassCompare:
    """Сравнивает все классы за период и такой же предыдущий отрезок."""
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    span = (date_to - date_from).days + 1
    previous_to = date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=span - 1)

    grouped = _load_students_by_class(db_path, academic_year)
    classes = _available_classes(db_path, academic_year, grouped)

    rows: list[ClassRow] = []
    task_by_class: dict[str, dict[int, dict[str, int]]] = {}
    for klass in classes:
        try:
            current = list(
                test_history_repo.iter_records(
                    db_path,
                    klass=klass,
                    date_from=date_from.isoformat(),
                    date_to=date_to.isoformat(),
                    academic_year=academic_year or None,
                )
            )
            previous = list(
                test_history_repo.iter_records(
                    db_path,
                    klass=klass,
                    date_from=previous_from.isoformat(),
                    date_to=previous_to.isoformat(),
                    academic_year=academic_year or None,
                )
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[class_compare] {klass}: {exc}")
            current, previous = [], []

        task_total = task_count_for_records(current + previous, task_count)
        task_by_class[klass] = collect_task_stats(current)
        grades = [
            int(record.get("grade") or 0)
            for record in current
            if int(record.get("grade") or 0) > 0
        ]
        rows.append(
            ClassRow(
                klass=klass,
                students_total=len(grouped.get(klass, [])),
                students_tested=len(
                    {
                        int(record.get("student_id") or 0)
                        for record in current
                        if int(record.get("student_id") or 0) > 0
                    }
                ),
                tests_total=len(current),
                average_score=mean(
                    [int(record.get("total_score") or 0) for record in current]
                ),
                average_grade=mean(grades),
                percent=round(
                    mean(record_percent(record, task_total) for record in current)
                ),
                previous_percent=(
                    round(mean(record_percent(record, task_total) for record in previous))
                    if previous
                    else None
                ),
            )
        )

    rows.sort(key=lambda row: (-row.percent, -row.average_score, row.klass))
    ordered = [row.klass for row in rows]

    numbers = sorted(
        {number for stats in task_by_class.values() for number in stats}
    )
    tasks: list[CompareTask] = []
    for number in numbers:
        values: list[int | None] = []
        for klass in ordered:
            item = task_by_class.get(klass, {}).get(number)
            if not item or item["attempts"] <= 0:
                values.append(None)
            else:
                values.append(round(item["solved"] * 100 / item["attempts"]))
        tasks.append(CompareTask(number=number, values=tuple(values)))

    return ClassCompare(
        date_from=date_from,
        date_to=date_to,
        classes=tuple(rows),
        tasks=tuple(tasks),
    )


__all__ = [
    "ClassCompare",
    "ClassRow",
    "CompareTask",
    "load_class_compare",
]
