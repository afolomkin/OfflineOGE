"""Данные для раздела «Динамика класса».

Повторяет выборку legacy-панели `app/stats/class_dynamics.py`: записи
выбранного класса за период, сгруппированные по «Фамилия Имя» и
отсортированные по дате. Оценка по баллам здесь не считается — это
делает UI через ``Utils.calculate_grade`` (шкала настраивается в БД).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from app.core import test_history_repo


@dataclass(frozen=True)
class DynamicsPoint:
    """Одна запись теста ученика."""

    record_date: date
    score: int
    variant_id: int


@dataclass(frozen=True)
class StudentDynamics:
    """Все записи одного ученика за период (по возрастанию даты)."""

    name: str
    points: tuple[DynamicsPoint, ...]

    @property
    def average_score(self) -> float:
        if not self.points:
            return 0.0
        return sum(point.score for point in self.points) / len(self.points)

    @property
    def max_score(self) -> int:
        return max((point.score for point in self.points), default=0)


def parse_iso_date(value) -> date | None:
    """Разбирает дату ``YYYY-MM-DD``; некорректные значения пропускает."""
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def load_class_dynamics(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
) -> list[StudentDynamics]:
    """Возвращает динамику класса за период.

    Пустой список означает «нет данных» (в том числе если базы или
    таблицы ``test_history`` нет — ``iter_records`` это переживает).
    """
    records = test_history_repo.iter_records(
        db_path,
        klass=klass,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        academic_year=academic_year or None,
    )

    buckets: dict[str, list[DynamicsPoint]] = {}
    for record in records:
        record_date = parse_iso_date(record.get("test_date"))
        if record_date is None:
            continue

        # Как в legacy-панели: подпись «Фамилия Имя» без отчества.
        name = f"{record.get('lname', '')} {record.get('fname', '')}"
        buckets.setdefault(name, []).append(
            DynamicsPoint(
                record_date=record_date,
                score=int(record.get("total_score") or 0),
                variant_id=int(record.get("id") or 0),
            )
        )

    result = []
    for name in sorted(buckets):
        points = sorted(
            buckets[name], key=lambda point: (point.record_date, point.variant_id)
        )
        result.append(StudentDynamics(name=name, points=tuple(points)))
    return result


__all__ = [
    "DynamicsPoint",
    "StudentDynamics",
    "load_class_dynamics",
    "parse_iso_date",
]
