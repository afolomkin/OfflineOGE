"""Данные для раздела «Статистика по заданиям».

Повторяет выборку legacy-панели ``app/stats/task_summary.py``: записи
класса за период с результатом 0/1 по каждому из 10 заданий.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from app.core import test_history_repo

NUM_TASKS = 10


@dataclass(frozen=True)
class TaskRecord:
    """Один тест ученика: результат 0/1 по каждому заданию."""

    record_date: date
    klass: str
    fio: str
    results: tuple[int, ...]

    @property
    def total(self) -> int:
        return sum(self.results)


def load_task_records(
    db_path: str,
    klass: str | None,
    date_from: date | None,
    date_to: date | None,
    *,
    academic_year: str | None = None,
) -> list[TaskRecord]:
    """Записи тестов за период; класс и даты можно не фильтровать (None)."""
    records: list[TaskRecord] = []
    for record in test_history_repo.iter_records(
        db_path,
        klass=klass,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
        academic_year=academic_year or None,
    ):
        try:
            record_date = datetime.strptime(
                str(record.get("test_date", "")).strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        results = []
        for index in range(NUM_TASKS):
            task = tasks.get(str(index + 1)) or {}
            try:
                value = int(task.get("is_solved", 0) or 0)
            except (TypeError, ValueError):
                value = 0
            results.append(1 if value == 1 else 0)

        fio = " ".join(
            part
            for part in (
                str(record.get("lname", "")).strip(),
                str(record.get("fname", "")).strip(),
                str(record.get("och", "")).strip(),
            )
            if part
        )
        records.append(
            TaskRecord(
                record_date=record_date,
                klass=str(record.get("klass", "") or ""),
                fio=fio,
                results=tuple(results),
            )
        )
    records.sort(key=lambda item: item.record_date)
    return records


__all__ = ["NUM_TASKS", "TaskRecord", "load_task_records"]
