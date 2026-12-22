"""Общие помощники для динамического числа заданий в статистике."""

from __future__ import annotations

from app.core.skill_rules import task_number as slot_task_number
from app.core.subject_profile import current_profile


def default_task_count() -> int:
    """Число заданий из профиля текущего предмета."""
    return current_profile().task_count


def task_count_for_records(records, default: int | None = None) -> int:
    """Максимальный номер задания в записях, но не меньше профиля."""
    count = default if default and default > 0 else default_task_count()
    for record in records:
        tasks = record.get("tasks")
        if not isinstance(tasks, dict):
            continue
        for key, slot in tasks.items():
            number = slot_task_number(key, slot)
            if number is not None:
                count = max(count, number)
    return count
