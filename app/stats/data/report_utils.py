"""Общие помощники новых отчётов «Учителю».

Здесь собрано то, что повторяется в сводках: ФИО из записи, разбор даты,
средние значения, доля решённого и подсчёт результатов по заданиям.
Ничего не пишет в базу — только читает уже загруженные записи.
"""

from __future__ import annotations

from datetime import date, datetime

from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from app.core.skill_rules import task_number as slot_task_number


def fio_from_mapping(source: dict) -> str:
    """ФИО из записи ``test_history`` или строки ``students``."""
    return " ".join(
        part
        for part in (
            str(source.get("lname", "")).strip(),
            str(source.get("fname", "")).strip(),
            str(source.get("och", "")).strip(),
        )
        if part
    )


def parse_day(value) -> date | None:
    """Дата из ``YYYY-MM-DD``; ``None`` для пустого или битого значения."""
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def plural_ru(count: int, one: str, few: str, many: str) -> str:
    """Русская форма слова для числа: 1 работа, 2 работы, 5 работ."""
    value = abs(int(count)) % 100
    if 11 <= value <= 14:
        return many
    value %= 10
    if value == 1:
        return one
    if 2 <= value <= 4:
        return few
    return many


def record_tasks(record: dict) -> dict:
    tasks = record.get("tasks")
    return tasks if isinstance(tasks, dict) else {}


def record_progress(record: dict, task_total: int) -> tuple[int, int]:
    """(решено, всего заданий) в одной записи теста."""
    tasks = record_tasks(record)
    total = len(tasks) or max(1, int(task_total or 1))
    return max(0, int(record.get("total_score") or 0)), total


def record_percent(record: dict, task_total: int) -> float:
    solved, total = record_progress(record, task_total)
    return solved * 100 / total if total else 0.0


def load_class_students(
    db_path: str, klass: str, academic_year: str | None = None
) -> list[dict]:
    """Ученики класса из таблицы ``students``."""
    try:
        students = read_students_from_db(
            db_path, academic_year=academic_year or None
        )
    except Exception as exc:  # noqa: BLE001 — отчёт не должен ронять окно
        print(f"[report_utils] students: {exc}")
        return []
    return [
        student
        for student in students
        if str(student.get("klass", "") or "").strip() == klass
    ]


def collect_task_stats(records) -> dict[int, dict[str, int]]:
    """Счётчики «решено / попыток» по номерам заданий."""
    stats: dict[int, dict[str, int]] = {}
    for record in records:
        for key, slot in record_tasks(record).items():
            if not isinstance(slot, dict):
                continue
            number = slot_task_number(key, slot)
            if number is None:
                continue
            item = stats.setdefault(number, {"solved": 0, "attempts": 0})
            item["attempts"] += 1
            try:
                if int(slot.get("is_solved", 0) or 0):
                    item["solved"] += 1
            except (TypeError, ValueError):
                continue
    return stats


def task_type_from_image(image) -> int | None:
    """Номер задания из имени файла ``8_12.jpg`` → 8.

    Тренировка пишет задания в позициях 1..3, поэтому фактический номер
    приходится восстанавливать по имени изображения.
    """
    import os

    name = os.path.basename(str(image or "").strip())
    prefix = name.split("_", 1)[0]
    return int(prefix) if prefix.isdigit() else None


def class_records(
    db_path: str,
    klass: str,
    *,
    academic_year: str | None = None,
    include_blocked: bool = False,
) -> list[dict]:
    """Все записи класса (для отчётов, которые сами режут период)."""
    if not klass:
        return []
    try:
        return list(
            test_history_repo.iter_records(
                db_path,
                klass=klass,
                academic_year=academic_year or None,
                include_blocked=include_blocked,
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[report_utils] records: {exc}")
        return []


__all__ = [
    "class_records",
    "collect_task_stats",
    "fio_from_mapping",
    "load_class_students",
    "mean",
    "parse_day",
    "plural_ru",
    "record_percent",
    "record_progress",
    "record_tasks",
    "task_type_from_image",
]
