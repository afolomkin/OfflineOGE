"""Данные для отчёта «Кто выпал»: ученики без активности.

«Выпал» — ученик, у которого нет ни одного теста за последние N дней
(по умолчанию 14). Отдельно отмечаются те, кто не проходил тестов
вообще: это не то же самое, что «перестал заниматься».

Учитываются только незаблокированные тесты (``blocked = 0``), то есть
настоящие проверочные работы, а не тренировки.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core import test_history_repo
from app.core.data_manager import read_students_from_db


@dataclass(frozen=True)
class MissingStudent:
    """Один ученик и его активность."""

    student_id: int
    fio: str
    klass: str
    last_date: str
    days_since: int | None
    tests_total: int
    tests_recent: int
    average_grade: float
    is_exam: bool
    threshold_days: int

    @property
    def never_tested(self) -> bool:
        return self.tests_total == 0 or not self.last_date

    @property
    def missing(self) -> bool:
        if self.never_tested:
            return True
        return self.days_since is not None and self.days_since >= self.threshold_days

    @property
    def status(self) -> str:
        if self.never_tested:
            return "ни разу"
        if self.missing:
            return "выпал"
        return "активен"

    @property
    def idle_text(self) -> str:
        if self.never_tested:
            return "—"
        return f"{self.days_since or 0} дн."


@dataclass(frozen=True)
class MissingReport:
    """Все ученики класса с пометкой «выпал»."""

    klass: str
    threshold_days: int
    rows: tuple[MissingStudent, ...]

    @property
    def students(self) -> int:
        return len(self.rows)

    @property
    def missing_count(self) -> int:
        return sum(1 for row in self.rows if row.missing)

    @property
    def never_count(self) -> int:
        return sum(1 for row in self.rows if row.never_tested)

    @property
    def average_idle(self) -> float:
        values = [
            row.days_since
            for row in self.rows
            if row.missing and row.days_since is not None
        ]
        if not values:
            return 0.0
        return sum(values) / len(values)


def _fio(student: dict) -> str:
    return " ".join(
        part
        for part in (
            str(student.get("lname", "")).strip(),
            str(student.get("fname", "")).strip(),
            str(student.get("och", "")).strip(),
        )
        if part
    )


def _parse_day(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def load_report(
    db_path: str,
    klass: str,
    *,
    days: int = 14,
    today: date | None = None,
    academic_year: str | None = None,
) -> MissingReport:
    """Собирает список учеников класса и их последнюю активность."""
    threshold = max(1, int(days))
    today = today or date.today()
    cutoff = today - timedelta(days=threshold)

    try:
        students = read_students_from_db(db_path, academic_year=academic_year or None)
    except Exception as exc:  # noqa: BLE001
        print(f"[missing_students] students: {exc}")
        students = []

    students = [
        student
        for student in students
        if str(student.get("klass", "") or "").strip() == klass
    ]
    by_id = {
        int(student.get("id") or 0): student
        for student in students
        if int(student.get("id") or 0) > 0
    }

    stats: dict[int, dict] = {
        student_id: {"last": "", "total": 0, "recent": 0, "grade_sum": 0, "graded": 0}
        for student_id in by_id
    }

    try:
        records = test_history_repo.iter_records(
            db_path, klass=klass, academic_year=academic_year or None
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[missing_students] records: {exc}")
        records = iter(())

    for record in records:
        student_id = int(record.get("student_id") or 0)
        item = stats.get(student_id)
        if item is None:
            continue
        day = _parse_day(record.get("test_date"))
        if day is None:
            continue
        day_text = day.isoformat()
        if day_text > item["last"]:
            item["last"] = day_text
        item["total"] += 1
        if day >= cutoff:
            item["recent"] += 1
        grade = int(record.get("grade") or 0)
        if grade > 0:
            item["grade_sum"] += grade
            item["graded"] += 1

    rows: list[MissingStudent] = []
    for student_id, student in by_id.items():
        item = stats[student_id]
        last_date = item["last"]
        last_day = _parse_day(last_date)
        days_since = (today - last_day).days if last_day is not None else None
        rows.append(
            MissingStudent(
                student_id=student_id,
                fio=_fio(student),
                klass=klass,
                last_date=last_date,
                days_since=days_since,
                tests_total=item["total"],
                tests_recent=item["recent"],
                average_grade=(
                    item["grade_sum"] / item["graded"] if item["graded"] else 0.0
                ),
                is_exam=bool(int(student.get("is_exam", 0) or 0)),
                threshold_days=threshold,
            )
        )

    # Сначала те, кто не проходил тестов вообще, затем самые давние.
    rows.sort(
        key=lambda row: (
            row.last_date != "",
            -(row.days_since if row.days_since is not None else 10**6),
            row.fio,
        )
    )
    return MissingReport(klass=klass, threshold_days=threshold, rows=tuple(rows))


__all__ = ["MissingReport", "MissingStudent", "load_report"]
