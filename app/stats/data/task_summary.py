"""Данные для раздела «Статистика по заданиям».

Повторяет выборку legacy-панели ``app/stats/task_summary.py``: записи
класса за период с результатом 0/1 по каждому заданию.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from app.core import ref_cache, test_history_repo
from app.stats.data.task_slots import default_task_count, task_count_for_records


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
    task_count: int | None = None,
) -> list[TaskRecord]:
    """Записи тестов за период; класс и даты можно не фильтровать (None)."""
    raw_records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
            academic_year=academic_year or None,
        )
    )
    num_tasks = task_count_for_records(raw_records, task_count)
    records: list[TaskRecord] = []
    for record in raw_records:
        try:
            record_date = datetime.strptime(
                str(record.get("test_date", "")).strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        results = []
        for index in range(num_tasks):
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


def load_task_records_cached(
    db_path: str,
    klass: str | None,
    date_from: date | None,
    date_to: date | None,
    *,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> list[TaskRecord]:
    """Как :func:`load_task_records`, но с кэшем на время работы окна.

    Три вкладки страницы «Статистика по заданиям» запрашивают одну и ту же
    выборку класса за период; без кэша каждая вкладка заново читала всю
    историю. Свежесть проверяет ``ref_cache``: отпечаток файла базы по
    mtime и размеру. Число заданий профиля входит в ключ: смена профиля
    меняет длину ``results``, а файл базы при этом не трогается, и по
    отпечатку такую правку не увидеть.
    """
    base = task_count if task_count and task_count > 0 else default_task_count()
    name = (
        f"task_records:{klass or ''}:"
        f"{date_from.isoformat() if date_from else ''}:"
        f"{date_to.isoformat() if date_to else ''}:"
        f"{academic_year or ''}:{base}"
    )
    return ref_cache.get(
        db_path,
        name,
        lambda: load_task_records(
            db_path,
            klass,
            date_from,
            date_to,
            academic_year=academic_year,
            task_count=task_count,
        ),
    )


__all__ = ["TaskRecord", "load_task_records", "load_task_records_cached"]
