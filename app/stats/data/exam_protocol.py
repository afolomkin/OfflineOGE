"""Данные для отчёта «Протокол контрольной».

Контрольная — это тесты одного класса за одну дату. Отчёт показывает
матрицу «ученик × задание», итоговые баллы и типичные ошибки, чтобы
учитель видел не только средний балл, но и какие номера просели.

Ученик в один день мог пройти несколько тестов (пересдача). В протокол
попадает лучшая попытка: выше балл, при равенстве — больший id.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

from app.core import test_history_repo
from app.stats.data.task_slots import task_count_for_records


@dataclass(frozen=True)
class ProtocolRow:
    """Строка протокола — один ученик."""

    test_id: int
    student_id: int
    fio: str
    grade: int
    total: int
    duration: str
    theory_total: int
    scores: tuple[int, ...]

    @property
    def task_total(self) -> int:
        return len(self.scores)


@dataclass(frozen=True)
class TaskStat:
    """Итог по одному номеру задания."""

    number: int
    solved: int
    total: int

    @property
    def percent(self) -> int:
        if self.total <= 0:
            return 0
        return round(self.solved * 100 / self.total)

    @property
    def failed(self) -> int:
        return max(0, self.total - self.solved)


@dataclass(frozen=True)
class ExamProtocol:
    """Готовый протокол контрольной."""

    klass: str
    test_date: str
    rows: tuple[ProtocolRow, ...]
    tasks: tuple[TaskStat, ...]
    num_tasks: int

    @property
    def students(self) -> int:
        return len(self.rows)

    @property
    def average_score(self) -> float:
        if not self.rows:
            return 0.0
        return sum(row.total for row in self.rows) / len(self.rows)

    @property
    def average_grade(self) -> float:
        if not self.rows:
            return 0.0
        return sum(row.grade for row in self.rows) / len(self.rows)

    @property
    def failed_students(self) -> int:
        return sum(1 for row in self.rows if row.grade and row.grade <= 2)

    @property
    def weakest_tasks(self) -> tuple[TaskStat, ...]:
        return tuple(sorted(self.tasks, key=lambda item: (item.percent, item.number)))


def _fio(record: dict) -> str:
    return " ".join(
        part
        for part in (
            str(record.get("lname", "")).strip(),
            str(record.get("fname", "")).strip(),
            str(record.get("och", "")).strip(),
        )
        if part
    )


def _parse_day(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def available_dates(
    db_path: str,
    klass: str,
    *,
    academic_year: str | None = None,
    limit: int = 120,
) -> list[str]:
    """Даты, за которые у класса есть тесты, новые сверху."""
    if not klass:
        return []
    dates: set[str] = set()
    try:
        records: Iterable[dict] = test_history_repo.iter_records(
            db_path, klass=klass, academic_year=academic_year or None
        )
        for record in records:
            value = str(record.get("test_date", "") or "").strip()
            if _parse_day(value) is not None:
                dates.add(value)
    except Exception as exc:  # noqa: BLE001 — отчёт не должен ронять окно
        print(f"[exam_protocol] dates: {exc}")
        return []
    return sorted(dates, reverse=True)[:limit]


def load_protocol(
    db_path: str,
    klass: str,
    day: str | date,
    *,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> ExamProtocol:
    """Собирает протокол контрольной для класса и даты."""
    day_text = day.isoformat() if isinstance(day, date) else str(day or "").strip()
    if not _parse_day(day_text):
        return ExamProtocol(klass=klass, test_date=day_text, rows=(), tasks=(), num_tasks=0)

    try:
        raw = list(
            test_history_repo.iter_records(
                db_path,
                klass=klass,
                date_from=day_text,
                date_to=day_text,
                academic_year=academic_year or None,
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[exam_protocol] load: {exc}")
        raw = []

    num_tasks = task_count_for_records(raw, task_count)

    # Один ученик — одна строка: лучшая попытка за день.
    best: dict[int, dict] = {}
    for record in raw:
        student_id = int(record.get("student_id") or 0)
        if student_id <= 0:
            continue
        current = best.get(student_id)
        if current is None:
            best[student_id] = record
            continue
        current_key = (int(current.get("total_score") or 0), int(current.get("id") or 0))
        record_key = (int(record.get("total_score") or 0), int(record.get("id") or 0))
        if record_key > current_key:
            best[student_id] = record

    rows: list[ProtocolRow] = []
    for record in best.values():
        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        scores: list[int] = []
        for index in range(num_tasks):
            slot = tasks.get(str(index + 1)) or {}
            try:
                scores.append(1 if int(slot.get("is_solved", 0) or 0) else 0)
            except (TypeError, ValueError):
                scores.append(0)
        rows.append(
            ProtocolRow(
                test_id=int(record.get("id") or 0),
                student_id=int(record.get("student_id") or 0),
                fio=_fio(record),
                grade=int(record.get("grade") or 0),
                total=int(record.get("total_score") or 0),
                duration=str(record.get("duration") or ""),
                theory_total=int(record.get("theory_total") or 0),
                scores=tuple(scores),
            )
        )
    rows.sort(key=lambda row: row.fio)

    tasks: list[TaskStat] = []
    for index in range(num_tasks):
        solved = sum(row.scores[index] for row in rows)
        tasks.append(
            TaskStat(number=index + 1, solved=solved, total=len(rows))
        )

    return ExamProtocol(
        klass=klass,
        test_date=day_text,
        rows=tuple(rows),
        tasks=tuple(tasks),
        num_tasks=num_tasks,
    )


def failed_names(protocol: ExamProtocol, number: int, limit: int = 6) -> list[str]:
    """ФИО учеников, не решивших задание ``number``."""
    index = int(number) - 1
    if index < 0:
        return []
    names = [
        row.fio
        for row in protocol.rows
        if index < len(row.scores) and not row.scores[index]
    ]
    if len(names) <= limit:
        return names
    return names[:limit] + [f"…и ещё {len(names) - limit}"]


__all__ = [
    "ExamProtocol",
    "ProtocolRow",
    "TaskStat",
    "available_dates",
    "failed_names",
    "load_protocol",
]
