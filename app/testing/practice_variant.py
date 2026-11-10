"""Короткий вариант для разминки и тренировки одного номера задания.

Полный адаптивный вариант собирает по одному заданию на каждую позицию
ОГЭ. Для тренировки нужно обратное: 3 задания, все по одному номеру
(слабому месту ученика) или по нескольким самым слабым номерам сразу.

Модуль не пишет в базу и не меняет состояние — только читает каталог
заданий и ``task_skills``.
"""

from __future__ import annotations

import os
import random

from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_task_filenames_by_level
from app.testing.adaptive_variant import _score_task, load_task_skills

PRACTICE_TASK_COUNT = 3
#: Сколько лучших кандидатов перемешиваем: слабые задания выбираются
#: случайно, чтобы одна и та же тренировка не повторялась.
_TOP_POOL = 6


def _rank_candidates(
    base_path: str,
    level: int,
    task_num: int,
    db_path: str,
    student_skills: dict,
    level_files_by_number: dict[int, list[str]] | None = None,
) -> list[str]:
    """Физические пути заданий номера, отсортированные «слабые первыми»."""
    storage = TaskStorage(base_path, task_numbers=(task_num,))
    entries = storage.task_files(task_num)
    if not entries:
        return []

    by_name = {name: full for name, full in entries}
    if level_files_by_number is None:
        level_files_by_number = get_task_filenames_by_level(base_path, level)
    level_names = [
        name
        for name in level_files_by_number.get(task_num, [])
        if name in by_name
    ]
    names = level_names or list(by_name)
    task_ids = [f"{task_num}/{name}" for name in names]
    skills = load_task_skills(db_path, task_ids)

    scored: list[tuple[float, str]] = []
    for name in names:
        score, _ = _score_task(
            skills.get(f"{task_num}/{name}", []), student_skills
        )
        scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1]))

    top = scored[: min(len(scored), _TOP_POOL)]
    result = [by_name[name] for _, name in top]
    random.shuffle(result)
    return result


def build_practice_images(
    base_path: str,
    level: int,
    student_skills: dict,
    task_types: list[int] | tuple[int, ...],
    *,
    db_path: str | None = None,
    count: int = PRACTICE_TASK_COUNT,
) -> list[str]:
    """Собирает ``count`` заданий по указанным номерам.

    Номера перебираются по кругу, пока не наберётся нужное количество
    уникальных файлов. Если заданий не хватает — возвращает меньше.
    """
    count = int(count)
    if count <= 0:
        return []

    types = [int(number) for number in task_types if int(number) > 0]
    types = list(dict.fromkeys(types))
    if not types:
        return []

    db_path = db_path or os.path.join(base_path, "database.db")
    level_files_by_number = get_task_filenames_by_level(base_path, level)
    pools = {
        task_num: _rank_candidates(
            base_path,
            level,
            task_num,
            db_path,
            student_skills,
            level_files_by_number,
        )
        for task_num in types
    }

    selected: list[str] = []
    used: set[str] = set()
    while len(selected) < count:
        progressed = False
        for task_num in types:
            for path in pools.get(task_num, []):
                if path in used:
                    continue
                used.add(path)
                selected.append(path)
                progressed = True
                break
            if len(selected) >= count:
                break
        if not progressed:
            break
    return selected


__all__ = ["PRACTICE_TASK_COUNT", "build_practice_images"]
