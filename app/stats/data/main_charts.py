"""Данные для графиков главной панели (``app/ui_qt/main_charts.py``).

Замена легаси-парсинга строк ``iter_legacy_lines`` на ``iter_records``:
те же поля (дата, класс, ФИО, результаты 0/1 по заданиям, теория),
но из структурированных записей test_history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import json

from app.core import test_history_repo
from app.stats.data.task_slots import default_task_count


@dataclass(frozen=True)
class ChartRecord:
    """Лёгкая запись теста для графиков главной панели."""

    record_date: date | None
    klass: str
    fio_full: str  # «Фамилия Имя Отчество»
    fio_short: str  # «Фамилия Имя»
    # 0/1 по заданиям; None — слот задания отсутствует в записи.
    scores: tuple[int | None, ...]
    theory_total: int
    #: id ученика из ``students``: надёжнее сопоставления по ФИО.
    student_id: int | None = None

    def in_period(self, date_from: date | None, date_to: date | None) -> bool:
        if self.record_date is None:
            return False
        if date_from and self.record_date < date_from:
            return False
        if date_to and self.record_date > date_to:
            return False
        return True


def load_chart_records(
    db_path: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ChartRecord]:
    """Записи тестов для панелей графиков (фильтр по датам опционален)."""
    raw_rows = test_history_repo.iter_chart_rows(
        db_path,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
    )
    num_tasks = default_task_count()
    prepared = []
    for test_date, tasks_json, theory_total, klass, lname, fname, och, student_id in raw_rows:
        try:
            record_date = datetime.strptime(
                str(test_date or "").strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            record_date = None

        try:
            tasks = json.loads(tasks_json) if tasks_json else {}
        except (TypeError, ValueError):
            tasks = {}
        if not isinstance(tasks, dict):
            tasks = {}
        for key in tasks:
            try:
                num_tasks = max(num_tasks, int(key))
            except (TypeError, ValueError):
                continue
        prepared.append(
            (
                record_date,
                tasks,
                str(klass or "").strip(),
                str(lname or "").strip(),
                str(fname or "").strip(),
                str(och or "").strip(),
                int(theory_total or 0),
                int(student_id) if student_id else None,
            )
        )

    result: list[ChartRecord] = []
    for record_date, tasks, klass, lname, fname, och, theory_total, student_id in prepared:
        scores: list[int | None] = []
        for index in range(num_tasks):
            slot = tasks.get(str(index + 1))
            if not isinstance(slot, dict):
                scores.append(None)
                continue
            try:
                scores.append(1 if int(slot.get("is_solved", 0) or 0) == 1 else 0)
            except (TypeError, ValueError):
                scores.append(0)

        result.append(
            ChartRecord(
                record_date=record_date,
                klass=klass,
                fio_full=" ".join(p for p in (lname, fname, och) if p).strip(),
                fio_short=f"{lname} {fname}".strip(),
                scores=tuple(scores),
                theory_total=theory_total,
                student_id=student_id,
            )
        )
    return result


def period_filter(date_from: date | None, date_to: date | None):
    """Предикат «запись в периоде» для load_chart_records(без фильтра)."""
    def predicate(record: ChartRecord) -> bool:
        return record.in_period(date_from, date_to)

    return predicate


__all__ = ["ChartRecord", "load_chart_records", "period_filter"]
