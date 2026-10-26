"""Данные для разделов «Анализ использования теории» и «График теории».

Повторяет выборку legacy-панелей ``app/stats/theory.py``: количество
открытий теории (theory_total) по ученикам за два периода и по дням.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from collections import defaultdict

from app.core import test_history_repo


@dataclass(frozen=True)
class TheoryStudentRow:
    """Использование теории одним учеником за два периода."""

    fio: str
    period1: int
    period2: int

    @property
    def change(self) -> int:
        return self.period2 - self.period1


@dataclass(frozen=True)
class TheorySummary:
    """Сводка по классу за два периода."""

    rows: list[TheoryStudentRow] = field(default_factory=list)

    @property
    def total_p1(self) -> int:
        return sum(row.period1 for row in self.rows)

    @property
    def total_p2(self) -> int:
        return sum(row.period2 for row in self.rows)

    @property
    def growth_count(self) -> int:
        return sum(1 for row in self.rows if row.change > 0)

    @property
    def decline_count(self) -> int:
        return sum(1 for row in self.rows if row.change < 0)


@dataclass(frozen=True)
class TheoryDailyPoint:
    """Данные одного дня: сколько тестов с теорией и без."""

    record_date: date
    no_hints: int
    used_count: int
    used_sum: int


def load_theory_summary(
    db_path: str,
    klass: str,
    period1: tuple[date, date],
    period2: tuple[date, date],
    *,
    academic_year: str | None = None,
) -> TheorySummary:
    """Открытия теории по ученикам («Фамилия Имя») за два периода.

    Запись, попавшая в оба периода, относится к первому (как в legacy).
    """
    buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"period1": 0, "period2": 0}
    )
    start1, end1 = period1
    start2, end2 = period2

    for record in test_history_repo.iter_records(
        db_path,
        klass=klass,
        date_from=min(start1, start2).isoformat(),
        date_to=max(end1, end2).isoformat(),
        academic_year=academic_year or None,
    ):
        try:
            record_date = datetime.strptime(
                str(record.get("test_date", "")).strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue

        fio = f"{str(record.get('lname', '')).strip()} {str(record.get('fname', '')).strip()}"
        theory_count = int(record.get("theory_total") or 0)

        if start1 <= record_date <= end1:
            buckets[fio]["period1"] += theory_count
        elif start2 <= record_date <= end2:
            buckets[fio]["period2"] += theory_count

    rows = [
        TheoryStudentRow(fio=fio, period1=data["period1"], period2=data["period2"])
        for fio, data in sorted(buckets.items())
    ]
    return TheorySummary(rows=rows)


def load_theory_daily(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
) -> list[TheoryDailyPoint]:
    """По дням периода: тесты без теории и с теорией (кол-во и сумма)."""
    no_hints: dict[date, int] = defaultdict(int)
    used_count: dict[date, int] = defaultdict(int)
    used_sum: dict[date, int] = defaultdict(int)

    for record in test_history_repo.iter_records(
        db_path,
        klass=klass,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        academic_year=academic_year or None,
    ):
        try:
            record_date = datetime.strptime(
                str(record.get("test_date", "")).strip(), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue
        if not (date_from <= record_date <= date_to):
            continue

        hints = int(record.get("theory_total") or 0)
        if hints == 0:
            no_hints[record_date] += 1
        else:
            used_count[record_date] += 1
            used_sum[record_date] += hints

    dates = sorted(set(no_hints) | set(used_count))
    return [
        TheoryDailyPoint(
            record_date=day,
            no_hints=no_hints.get(day, 0),
            used_count=used_count.get(day, 0),
            used_sum=used_sum.get(day, 0),
        )
        for day in dates
    ]


__all__ = [
    "TheoryDailyPoint",
    "TheoryStudentRow",
    "TheorySummary",
    "load_theory_daily",
    "load_theory_summary",
]
