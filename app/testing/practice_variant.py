"""Короткий вариант для разминки и тренировки одного номера задания.

Полный адаптивный вариант собирает по одному заданию на каждую позицию
ОГЭ. Для тренировки нужно обратное: 3 задания, все по одному номеру
(срочному месту ученика) или по нескольким самым срочным номерам сразу.
Срочность учитывает и остаток до порога, и приоритет микронавыка.

Модуль не пишет в базу и не меняет состояние — только читает каталог
заданий и ``task_skills``.
"""

from __future__ import annotations

import os
import random

from app.core.task_storage import TaskStorage
from app.core.tasks_repository import (
    get_task_filenames_by_level,
    get_task_filenames_by_levels_and_active,
)
from app.testing.adaptive_variant import (
    BELOW_LEVEL_FACTORS,
    _below_level_limit,
    _below_level_relevant,
    _drop_recent,
    _present_skill_keys,
    _recent_keys,
    _score_task,
    load_task_skills,
)

PRACTICE_TASK_COUNT = 3
#: Целевая тренировка одного микронавыка: пять заданий подряд, чтобы
#: закрепить его до порога освоенности.
SKILL_PRACTICE_TASK_COUNT = 5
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
    below_files_by_number: dict[int, dict[int, list[str]]] | None = None,
    pool_size: int = _TOP_POOL,
) -> list[tuple[str, int]]:
    """Задания номера, отсортированные «слабые первыми», с их уровнем.

    ``below_files_by_number`` — задания нижних уровней: они добавляются,
    только если закрывают несформированный микронавык, и получают пониженный
    вес (``BELOW_LEVEL_FACTORS``). Лимит таких заданий проверяет вызывающий.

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
    student_level = int(level)
    if level_files_by_number is None:
        level_files_by_number = get_task_filenames_by_level(
            base_path, student_level
        )
    own_names = [
        name
        for name in level_files_by_number.get(task_num, [])
        if name in by_name
    ]
    if recent:
        filtered = _drop_recent(own_names, _recent_keys(recent))
        if filtered:
            own_names = filtered
    names: list[tuple[str, int]] = [
        (name, student_level)
        for name in (
            own_names
            or [
                name
                for name in by_name
                if active_names is None or name in active_names
            ]
        )
    ]
    seen = {name for name, _level in names}
    below: list[tuple[str, int]] = []
    for file_level, by_number in (below_files_by_number or {}).items():
        file_level = int(file_level)
        file_names = [
            name for name in by_number.get(task_num, []) if name in by_name
        ]
        if recent:
            filtered = _drop_recent(file_names, _recent_keys(recent))
            if filtered:
                file_names = filtered
        for name in file_names:
            if name in seen:
                continue
            below.append((name, file_level))
            seen.add(name)

    skills = load_task_skills(
        db_path,
        [f"{task_num}/{name}" for name, _level in names + below],
    )
    present = _present_skill_keys(student_skills)
    # Навыки, у которых есть задания на ближайшем нижнем уровне: спуск ещё
    # на уровень ниже для них не нужен — сначала пробуем ступеньку поменьше.
    immediate_level = student_level - 1
    skills_at_immediate: set[int] = set()
    for name, file_level in below:
        if file_level == immediate_level:
            for skill_id, _weight, _priority in skills.get(
                f"{task_num}/{name}", []
            ):
                skills_at_immediate.add(skill_id)
    for name, file_level in below:
        task_skills = skills.get(f"{task_num}/{name}", [])
        relevant = task_skills
        if student_level - file_level > 1 and skills_at_immediate:
            relevant = [
                entry
                for entry in task_skills
                if entry[0] not in skills_at_immediate
            ]
        if _below_level_relevant(relevant, student_skills, present):
            names.append((name, file_level))

    shuffled = list(names)
    # Перемешиваем до сортировки: сортировка устойчивая, поэтому при равных
    # баллах порядок не скатывается к алфавитному.
    random.shuffle(shuffled)
    scored: list[tuple[float, str, int]] = []
    for name, name_level in shuffled:
        score, _ = _score_task(
            skills.get(f"{task_num}/{name}", []), student_skills
        )
        if name_level != student_level:
            step = student_level - name_level
            score *= BELOW_LEVEL_FACTORS.get(step, 0.5)
        scored.append((score, name, name_level))
    scored.sort(key=lambda item: -item[0])

    top = scored[: min(len(scored), max(1, int(pool_size)))]
    result = [(by_name[name], name_level) for _, name, name_level in top]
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

    Для несформированных микронавыков допускаются задания на уровень ниже
    (не больше ``_below_level_limit`` штук на тренировку): сначала закрываем
    пробел на посильной сложности, потом возвращаемся на свой уровень.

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
    student_level = int(level)
    extra_levels = tuple(range(student_level - 1, -1, -1))
    # Одно чтение ``tasks`` на все уровни: свой — для отбора, нижние — для
    # добивания несформированных микронавыков.
    grouped, active_names = get_task_filenames_by_levels_and_active(
        base_path, (student_level, *extra_levels)
    )
    level_files_by_number = grouped.get(student_level, {})
    below_files_by_number = {
        value: grouped.get(value, {}) for value in extra_levels
    }
    pools = {
        task_num: _rank_candidates(
            base_path,
            student_level,
            task_num,
            db_path,
            student_skills,
            level_files_by_number,
            active_names,
            recent,
            below_files_by_number,
        )
        for task_num in types
    }

    max_below = _below_level_limit(count)
    below_used = 0
    selected: list[str] = []
    used: set[str] = set()
    while len(selected) < count:
        progressed = False
        for task_num in types:
            for path, name_level in pools.get(task_num, []):
                if path in used:
                    continue
                if name_level != student_level and below_used >= max_below:
                    continue
                used.add(path)
                selected.append(path)
                if name_level != student_level:
                    below_used += 1
                progressed = True
                break
            if len(selected) >= count:
                break
        if not progressed:
            break
    return selected


def build_skill_practice(
    base_path: str,
    level: int,
    student_skills: dict,
    task_type: int,
    skill_id: int,
    *,
    db_path: str | None = None,
    count: int = SKILL_PRACTICE_TASK_COUNT,
    recent: set[str] = frozenset(),
) -> list[str]:
    """Собирает тренировку на один микронавык.

    Задания берутся только из номера ``task_type``: каждый микронавык
    принадлежит одному номеру, поэтому позиция в тесте не размывается.
    Сначала идут задания, где навык действительно встречается, затем —
    остальные задания номера как запас, если таких набралось меньше
    ``count``. Так слабый навык получает пять попыток подряд, а не одну.

    ``recent`` исключается мягко, как в :func:`build_practice_images`.
    """
    task_num = int(task_type)
    skill_id = int(skill_id)
    count = int(count)
    if task_num <= 0 or skill_id <= 0 or count <= 0:
        return []

    db_path = db_path or os.path.join(base_path, "database.db")
    ranked = _rank_candidates(
        base_path,
        int(level),
        task_num,
        db_path,
        student_skills,
        recent=recent,
        pool_size=max(_TOP_POOL, count * 6),
    )
    if not ranked:
        return []

    def name_of(path: str) -> str:
        return os.path.basename(str(path).replace("\\", "/"))

    skills = load_task_skills(
        db_path, [f"{task_num}/{name_of(path)}" for path, _level in ranked]
    )
    matching: list[str] = []
    others: list[str] = []
    for path, _level in ranked:
        ids = {
            entry[0]
            for entry in skills.get(f"{task_num}/{name_of(path)}", ())
        }
        if skill_id in ids:
            matching.append(path)
        else:
            others.append(path)

    selected = matching[:count]
    if len(selected) < count:
        selected.extend(others[: count - len(selected)])
    return selected


__all__ = [
    "PRACTICE_TASK_COUNT",
    "SKILL_PRACTICE_TASK_COUNT",
    "build_practice_images",
    "build_skill_practice",
]
