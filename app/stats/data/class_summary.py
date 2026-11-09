"""Данные для раздела «Статистика класса».

Повторяет выборку legacy-панели ``app/stats/class_summary.py``: записи
класса за период с разбивкой по заданиям, плюс данные журнала
(ученики класса × даты периода). Оценка берётся из записи (её уже
посчитала программа тестирования по настраиваемой шкале).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from app.stats.data.task_slots import task_count_for_records


@dataclass(frozen=True)
class ClassSummaryRecord:
    """Одна строка таблицы «Статистика класса» (один тест ученика)."""

    test_id: int
    student_id: int
    klass: str
    fio: str
    record_date: date
    grade: int
    scores: tuple[str, ...]
    total: int
    theory_total: int
    tasks: dict
    is_exam: bool

    @property
    def has_zero(self) -> bool:
        return "0" in self.scores


@dataclass(frozen=True)
class JournalRow:
    """Строка журнала: оценки ученика по датам периода."""

    fio: str
    grades: dict[date, list[int]]
    is_exam: bool


@dataclass(frozen=True)
class JournalData:
    """Журнал класса: все даты периода и строки учеников."""

    dates: tuple[date, ...]
    rows: tuple[JournalRow, ...]


def _exam_keys(db_path: str, academic_year: str | None = None) -> set:
    """Ключи учеников, сдающих ОГЭ (три варианта ключа, как в legacy)."""
    keys: set = set()
    try:
        for student in read_students_from_db(
            db_path, academic_year=academic_year or None
        ):
            if int(student.get("is_exam", 0) or 0) != 1:
                continue
            klass = str(student.get("klass", "") or "").strip().lower()
            lname = str(student.get("lname", "") or "").strip().lower()
            fname = str(student.get("fname", "") or "").strip().lower()
            och = str(student.get("och", "") or "").strip().lower()
            keys.add(f"{lname} {fname} {och}".strip())
            keys.add(f"{lname} {fname}".strip())
            keys.add((klass, lname, fname))
    except Exception as exc:  # БД может быть недоступна — просто без пометок
        print(f"[class_summary] error loading students: {exc}")
    return keys


def _is_exam_student(fio: str, klass: str, keys: set) -> bool:
    parts = [part.strip().lower() for part in fio.split()]
    if len(parts) >= 2:
        if (klass.strip().lower(), parts[0], parts[1]) in keys:
            return True
        if f"{parts[0]} {parts[1]}" in keys:
            return True
    return " ".join(parts) in keys


def load_class_summary(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    only_exam: bool = False,
    academic_year: str | None = None,
    task_count: int | None = None,
) -> list[ClassSummaryRecord]:
    """Записи класса за период, отсортированные по (ФИО, дата)."""
    exam_keys = _exam_keys(db_path, academic_year)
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
    records: list[ClassSummaryRecord] = []

    for record in raw_records:
        record_date = _parse_iso_date(record.get("test_date"))
        if record_date is None:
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
        is_exam = _is_exam_student(fio, klass, exam_keys)
        if only_exam and not is_exam:
            continue

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        scores = []
        for index in range(num_tasks):
            task = tasks.get(str(index + 1)) or {}
            try:
                scores.append(str(int(task.get("is_solved", 0) or 0)))
            except (TypeError, ValueError):
                scores.append("0")

        records.append(
            ClassSummaryRecord(
                test_id=int(record.get("id") or 0),
                student_id=int(record.get("student_id") or 0),
                klass=klass,
                fio=fio,
                record_date=record_date,
                grade=int(record.get("grade") or 0),
                scores=tuple(scores),
                total=int(record.get("total_score") or 0),
                theory_total=int(record.get("theory_total") or 0),
                tasks=tasks,
                is_exam=is_exam,
            )
        )

    records.sort(key=lambda item: (item.fio, item.record_date))
    return records


def load_journal(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
) -> JournalData:
    """Журнал класса: все ученики класса × даты, когда были оценки.

    Строки включают и учеников без записей за период (как в legacy),
    оценки собираются из записей test_history. Колонками идут только те
    даты, когда хотя бы один ученик получил хотя бы одну оценку, — пустые
    дни периода в журнале не показываются.
    """
    exam_keys = _exam_keys(db_path, academic_year)
    grades_by_fio: dict[str, dict[date, list[int]]] = {}
    for record in test_history_repo.iter_records(
        db_path,
        klass=klass,
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        academic_year=academic_year or None,
    ):
        record_date = _parse_iso_date(record.get("test_date"))
        if record_date is None:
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
        grades_by_fio.setdefault(fio, {}).setdefault(record_date, []).append(
            int(record.get("grade") or 0)
        )

    # Колонки — только дни с реальными оценками (0 = оценки нет).
    dates = sorted(
        {
            record_date
            for grades in grades_by_fio.values()
            for record_date, values in grades.items()
            if any(value > 0 for value in values)
        }
    )

    # Ученики класса из таблицы students — чтобы журнал был полным.
    try:
        students = read_students_from_db(db_path, academic_year=academic_year or None)
    except Exception:
        students = []
    all_fio = set(grades_by_fio)
    for student in students:
        if str(student.get("klass", "") or "").strip() == klass:
            fio = " ".join(
                part
                for part in (
                    str(student.get("lname", "") or "").strip(),
                    str(student.get("fname", "") or "").strip(),
                    str(student.get("och", "") or "").strip(),
                )
                if part
            )
            if fio:
                all_fio.add(fio)

    rows = tuple(
        sorted(
            (
                JournalRow(
                    fio=fio,
                    grades=grades_by_fio.get(fio, {}),
                    is_exam=_is_exam_student(fio, klass, exam_keys),
                )
                for fio in all_fio
            ),
            key=lambda row: row.fio,
        )
    )
    return JournalData(dates=tuple(dates), rows=rows)


def _parse_iso_date(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


__all__ = [
    "ClassSummaryRecord",
    "JournalData",
    "JournalRow",
    "load_class_summary",
    "load_journal",
]
