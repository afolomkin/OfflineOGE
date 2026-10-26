"""Общие помощники для динамического числа заданий в статистике."""

from __future__ import annotations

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
        for key in tasks:
            try:
                count = max(count, int(key))
            except (TypeError, ValueError):
                continue
    return count
