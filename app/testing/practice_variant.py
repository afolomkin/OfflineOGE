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
from app.core.tasks_repository import (
    get_task_filenames_by_level,
    get_task_filenames_by_level_and_active,
)
from app.testing.adaptive_variant import (
    _drop_recent,
    _recent_keys,
    _score_task,
    load_task_skills,
)

PRACTICE_TASK_COUNT = 3
#: Сколько лучших кандидатов перемешиваем: слабые задания выбираются
#: случайно, чтобы одна и та же тренировка не повторялась.
_TOP_POOL = 12


def _rank_candidates(
    base_path: str,
    level: int,
    task_num: int,
    db_path: str,
    student_skills: dict,
    level_files_by_number: dict[int, list[str]] | None = None,
    active_names: set[str] | None = None,
    recent: set[str] = frozenset(),
) -> list[str]:
    """Физические пути заданий номера, отсортированные «слабые первыми».

    ``active_names`` — имена файлов активных заданий: запасной путь берёт
    файлы прямо из папки, поэтому выключенные задания отсеиваются здесь.
    ``None`` — фильтр не применяется.

    ``recent`` — имена файлов из последних попыток ученика. Они исключаются
    мягко: если после фильтра от позиции ничего не осталось, берётся
    исходный набор.
    """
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
    names = level_names or [
        name for name in by_name if active_names is None or name in active_names
    ]
    if recent:
        filtered = _drop_recent(names, _recent_keys(recent))
        if filtered:
            names = filtered
    task_ids = [f"{task_num}/{name}" for name in names]
    skills = load_task_skills(db_path, task_ids)

    shuffled = list(names)
    # Перемешиваем до сортировки: сортировка устойчивая, поэтому при равных
    # баллах порядок не скатывается к алфавитному.
    random.shuffle(shuffled)
    scored: list[tuple[float, str]] = []
    for name in shuffled:
        score, _ = _score_task(
            skills.get(f"{task_num}/{name}", []), student_skills
        )
        scored.append((score, name))
    scored.sort(key=lambda item: -item[0])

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
    recent: set[str] = frozenset(),
) -> list[str]:
    """Собирает ``count`` заданий по указанным номерам.

    Номера перебираются по кругу, пока не наберётся нужное количество
    уникальных файлов. Если заданий не хватает — возвращает меньше.
    ``recent`` — имена файлов из последних попыток: исключаются мягко,
    с откатом к полному списку позиции.
    """
    count = int(count)
    if count <= 0:
        return []

    types = [int(number) for number in task_types if int(number) > 0]
    types = list(dict.fromkeys(types))
    if not types:
        return []

    db_path = db_path or os.path.join(base_path, "database.db")
    # Одно чтение ``tasks`` вместо двух: задания по уровню и активные имена
    # нужны из одной и той же таблицы, второй проход только тратил время.
    level_files_by_number, active_names = get_task_filenames_by_level_and_active(
        base_path, level
    )
    pools = {
        task_num: _rank_candidates(
            base_path,
            level,
            task_num,
            db_path,
            student_skills,
            level_files_by_number,
            active_names,
            recent,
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
