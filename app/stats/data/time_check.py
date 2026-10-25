"""Данные для раздела «Проверка времени».

Повторяет выборку legacy-окна ``app/editors/time_check.py``: время
решения каждого задания (из ``tasks[i].time``) по записям класса
за период, отсортировано по фамилии.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from app.core import test_history_repo
from app.stats.data.task_slots import task_count_for_records


@dataclass(frozen=True)
class TimeCheckRow:
    """Один тест: время по заданиям и отметки о решении."""

    test_id: int
    fio: str
    grade: int
    record_date: date
    times: tuple[float, ...]
    solved: tuple[bool, ...]
    total: int
    theory_total: int

    @property
    def correct_time_sum(self) -> float:
        """Суммарное время только по верным заданиям (как в legacy)."""
        return sum(
            time
            for time, solved in zip(self.times, self.solved)
            if solved
        )


def _parse_time(raw: str) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def load_time_check(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> list[TimeCheckRow]:
    """Записи класса за период с временем по каждому заданию."""
    raw_records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from.isoformat(),
            date_to=date_to.isoformat(),
            academic_year=academic_year or None,
        )
    )
    num_tasks = task_count_for_records(raw_records, task_count)
    rows: list[TimeCheckRow] = []
    for record in raw_records:
        try:
            record_date = datetime.strptime(
                str(record.get("test_date", "")).strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        times = []
        solved = []
        for index in range(num_tasks):
            task = tasks.get(str(index + 1)) or {}
            times.append(_parse_time(task.get("time", "")))
            try:
                solved.append(int(task.get("is_solved", 0) or 0) == 1)
            except (TypeError, ValueError):
                solved.append(False)

        rows.append(
            TimeCheckRow(
                test_id=int(record.get("id") or 0),
                fio=(
                    f"{str(record.get('lname', '')).strip()} "
                    f"{str(record.get('fname', '')).strip()}"
                ).strip(),
                grade=int(record.get("grade") or 0),
                record_date=record_date,
                times=tuple(times),
                solved=tuple(solved),
                total=int(record.get("total_score") or 0),
                theory_total=int(record.get("theory_total") or 0),
            )
        )

    rows.sort(key=lambda row: row.fio)
    return rows


__all__ = ["TimeCheckRow", "load_time_check"]
