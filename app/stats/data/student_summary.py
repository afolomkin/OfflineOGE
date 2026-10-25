"""Данные для раздела «Индивидуальный анализ» (статистика ученика).

Повторяет выборку legacy-панели ``app/stats/student_summary.py``:
записи одного ученика (или класса) за два сравниваемых периода.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from app.core import test_history_repo
from app.stats.data.task_slots import task_count_for_records


@dataclass(frozen=True)
class StudentSummaryRecord:
    """Один тест: результат и время по каждому заданию."""

    test_id: int
    klass: str
    fio: str
    record_date: date
    grade: int
    scores: tuple[int, ...]
    times: tuple[str, ...]
    total: int
    theory_total: int

    @property
    def has_zero(self) -> bool:
        return 0 in self.scores


@dataclass(frozen=True)
class StudentSummaryData:
    """Записи за объединённый период и за каждый из двух периодов."""

    combined: list[StudentSummaryRecord] = field(default_factory=list)
    period1: list[StudentSummaryRecord] = field(default_factory=list)
    period2: list[StudentSummaryRecord] = field(default_factory=list)

    def correct_incorrect(
        self, records: list[StudentSummaryRecord]
    ) -> tuple[list[int], list[int]]:
        """Верные/неверные попытки по каждому заданию (для гистограммы)."""
        num_tasks = max((len(record.scores) for record in records), default=0)
        correct = [0] * num_tasks
        incorrect = [0] * num_tasks
        for record in records:
            for index in range(num_tasks):
                try:
                    if record.scores[index] == 1:
                        correct[index] += 1
                    else:
                        incorrect[index] += 1
                except IndexError:
                    incorrect[index] += 1
        return correct, incorrect


def load_student_summary(
    db_path: str,
    klass: str | None,
    fio_filter: str | None,
    period1: tuple[date, date],
    period2: tuple[date, date],
    *,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> StudentSummaryData:
    """Записи ученика/класса за объединение двух периодов с разбивкой.

    ``fio_filter`` — подстрока «Фамилия Имя Отчество» (любая часть может
    быть пустой); совпадение регистронезависимое, как в legacy-панели.
    """
    start1, end1 = period1
    start2, end2 = period2
    combined_start = min(start1, start2)
    combined_end = max(end1, end2)
    needle = (fio_filter or "").strip().lower()

    raw_records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass or None,
            date_from=combined_start.isoformat(),
            date_to=combined_end.isoformat(),
            academic_year=academic_year or None,
        )
    )
    num_tasks = task_count_for_records(raw_records, task_count)
    result = StudentSummaryData()
    for record in raw_records:
        try:
            record_date = datetime.strptime(
                str(record.get("test_date", "")).strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue

        fio = " ".join(
            part
            for part in (
                str(record.get("lname", "")).strip(),
                str(record.get("fname", "")).strip(),
                str(record.get("och", "")).strip(),
            )
            if part
        )
        if needle and needle not in fio.lower():
            continue

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        scores = []
        times = []
        for index in range(num_tasks):
            task = tasks.get(str(index + 1)) or {}
            try:
                scores.append(1 if int(task.get("is_solved", 0) or 0) == 1 else 0)
            except (TypeError, ValueError):
                scores.append(0)
            times.append(str(task.get("time", "") or ""))

        item = StudentSummaryRecord(
            test_id=int(record.get("id") or 0),
            klass=str(record.get("klass", "") or ""),
            fio=fio,
            record_date=record_date,
            grade=int(record.get("grade") or 0),
            scores=tuple(scores),
            times=tuple(times),
            total=int(record.get("total_score") or 0),
            theory_total=int(record.get("theory_total") or 0),
        )

        result.combined.append(item)
        if start1 <= record_date <= end1:
            result.period1.append(item)
        if start2 <= record_date <= end2:
            result.period2.append(item)

    result.combined.sort(key=lambda item: (item.fio, item.record_date))
    return result


__all__ = [
    "StudentSummaryData",
    "StudentSummaryRecord",
    "load_student_summary",
]
