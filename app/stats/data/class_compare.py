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


def _read_history(
    db_path: str,
    date_from: date,
    date_to: date,
    academic_year: str | None,
) -> list[dict]:
    """Записи всех классов за отрезок — одно чтение вместо чтения по классу."""
    try:
        return list(
            test_history_repo.iter_records(
                db_path,
                date_from=date_from.isoformat(),
                date_to=date_to.isoformat(),
                academic_year=academic_year or None,
            )
        )
    except Exception as exc:  # noqa: BLE001 — отчёт не должен ронять окно
        print(f"[class_compare] history {date_from}..{date_to}: {exc}")
        return []


def _split_records(
    records: list[dict],
    classes: list[str],
    date_from: date,
    date_to: date,
    previous_from: date,
    previous_to: date,
) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Раскладывает прочитанные записи по классам и двум отрезкам времени.

    Отрезки не пересекаются и в сумме дают прочитанный диапазон, поэтому
    каждая строка попадает ровно в один из результатов.
    """
    current: dict[str, list[dict]] = {}
    previous: dict[str, list[dict]] = {}
    current_from = date_from.isoformat()
    current_to = date_to.isoformat()
    previous_from_iso = previous_from.isoformat()
    previous_to_iso = previous_to.isoformat()
    known = set(classes)
    for record in records:
        klass = str(record.get("klass") or "")
        if klass not in known:
            continue
        day = str(record.get("test_date") or "")
        if current_from <= day <= current_to:
            current.setdefault(klass, []).append(record)
        elif previous_from_iso <= day <= previous_to_iso:
            previous.setdefault(klass, []).append(record)
    return current, previous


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

    # Одно чтение истории на весь отчёт: строки за оба периода берутся одним
    # запросом и раскладываются по классам и отрезкам времени здесь же.
    # Иначе каждый класс перечитывал всю таблицу дважды (свой период и
    # предыдущий) — на десяти классах это двадцать полных чтений.
    current_by_class, previous_by_class = _split_records(
        _read_history(db_path, previous_from, date_to, academic_year),
        classes,
        date_from,
        date_to,
        previous_from,
        previous_to,
    )

    rows: list[ClassRow] = []
    task_by_class: dict[str, dict[int, dict[str, int]]] = {}
    for klass in classes:
        current = current_by_class.get(klass, [])
        previous = previous_by_class.get(klass, [])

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
