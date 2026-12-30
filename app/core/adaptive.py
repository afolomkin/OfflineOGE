"""Автоматическая корректировка динамических уровней заданий.

После завершения теста задания, которые были в варианте, проверяются по
накопленной истории решений за текущий учебный год. Уровень — это
сложность задания (0 — лёгкое, 2 — сложное): если задание решают почти
все, оно слишком лёгкое и уровень понижается, если почти никто — слишком
сложное и уровень повышается.

Правило совпадает с ручной «Корректировкой уровней»: порог 85 %.
"""

from __future__ import annotations

import os

from app.core import test_history_repo
from app.core.tasks_repository import list_tasks, update_task_levels_batch

# Не меняем уровень задания после одной случайной попытки.
MIN_ATTEMPTS = 3
LEVEL_CHANGE_RATIO = 0.85
MIN_LEVEL = 0
MAX_LEVEL = 2


def _index_tasks(tasks):
    """Строит индексы заданий по полному пути и по имени файла."""
    by_path = {}
    by_basename = {}
    for task in tasks:
        path = str(task.get("image_path") or "").replace("\\", "/")
        if not path:
            continue
        by_path[path] = task
        by_basename.setdefault(os.path.basename(path), []).append(task)
    return by_path, by_basename


def _resolve_task(task_number, image, by_path, by_basename):
    """Находит задание в банке по номеру и имени файла из истории теста."""
    image = str(image or "").strip().replace("\\", "/")
    if not image:
        return None

    candidates = []
    if "/" in image:
        candidates.append(image)
    candidates.append(f"{task_number}/{image}")

    for key in candidates:
        task = by_path.get(key)
        if task is not None:
            return task

    basename = os.path.basename(image)
    matches = by_basename.get(basename, [])
    if len(matches) == 1:
        return matches[0]

    prefix = f"{task_number}/"
    matches = [
        task
        for task in matches
        if str(task.get("image_path") or "").startswith(prefix)
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def _as_solved(value):
    """Приводит значение ``is_solved`` из истории к bool."""
    try:
        return int(value) == 1
    except (TypeError, ValueError):
        return bool(value)


def recalculate_task_levels_after_test(
    base_path,
    task_results,
    *,
    academic_year="",
    min_attempts=MIN_ATTEMPTS,
):
    """Пересчитывает уровни заданий, которые были в завершённом тесте.

    ``task_results`` — список ``(task_number, image_name, is_solved)``.
    Учитываются все решения этих заданий в истории за указанный учебный год.
    Возвращает список изменений для журнала.
    """
    if not task_results:
        return []

    db_path = os.path.join(base_path, "database.db")
    if not os.path.exists(db_path):
        return []

    try:
        tasks = list_tasks(base_path)
    except Exception:
        return []
    if not tasks:
        return []

    by_path, by_basename = _index_tasks(tasks)
    target_paths = set()
    for task_number, image, _ in task_results:
        task = _resolve_task(task_number, image, by_path, by_basename)
        if task is not None:
            target_paths.add(str(task.get("image_path") or ""))
    if not target_paths:
        return []

    records = list(
        test_history_repo.iter_records(
            db_path,
            academic_year=academic_year or None,
        )
    )

    stats = {}
    for record in records:
        record_tasks = record.get("tasks") or {}
        if not isinstance(record_tasks, dict):
            continue
        for task_number, slot in record_tasks.items():
            if not isinstance(slot, dict):
                continue
            image = slot.get("image")
            if not image:
                continue
            task = _resolve_task(task_number, image, by_path, by_basename)
            if task is None:
                continue
            image_path = str(task.get("image_path") or "")
            if image_path not in target_paths:
                continue

            bucket = stats.setdefault(
                image_path,
                {
                    "task": task,
                    "solved": 0,
                    "unsolved": 0,
                },
            )
            if _as_solved(slot.get("is_solved", 0)):
                bucket["solved"] += 1
            else:
                bucket["unsolved"] += 1

    changes = []
    pending_updates: list[tuple[str, int]] = []
    for image_path, bucket in stats.items():
        total = bucket["solved"] + bucket["unsolved"]
        if total < max(1, int(min_attempts)):
            continue

        task = bucket["task"]
        old_level = int(task.get("level", 0) or 0)
        new_level = old_level
        bad_ratio = bucket["unsolved"] / total
        good_ratio = bucket["solved"] / total

        # Решают почти все — задание слишком лёгкое, сложность понижаем.
        # Почти никто не решает — слишком сложное, сложность повышаем.
        if good_ratio > LEVEL_CHANGE_RATIO and old_level > MIN_LEVEL:
            new_level = old_level - 1
        elif bad_ratio > LEVEL_CHANGE_RATIO and old_level < MAX_LEVEL:
            new_level = old_level + 1

        if new_level == old_level:
            continue

        pending_updates.append((image_path, new_level))
        changes.append(
            {
                "image_path": image_path,
                "old_level": old_level,
                "new_level": new_level,
                "solved": bucket["solved"],
                "total": total,
            }
        )

    if pending_updates:
        try:
            update_task_levels_batch(base_path, pending_updates)
        except Exception:
            return []

    return changes
