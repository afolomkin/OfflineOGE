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
    recent_key,
)

PRACTICE_TASK_COUNT = 3
#: Целевая тренировка одного микронавыка: пять заданий подряд, чтобы
#: закрепить его до порога освоенности.
SKILL_PRACTICE_TASK_COUNT = 5
#: Вариант для отработки с классом: разные микронавыки, уровни 0..2.
REVIEW_VARIANT_TASK_COUNT = 5
#: Уровни сложности заданий в каталоге.
TASK_LEVELS = (0, 1, 2)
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


def _due_fields(entry) -> tuple[int, int]:
    """``(skill_id, task_type)`` из объекта DueSkill или пары/словаря."""
    if isinstance(entry, dict):
        return int(entry.get("skill_id") or 0), int(entry.get("task_type") or 0)
    if isinstance(entry, (tuple, list)):
        return int(entry[0] or 0), int(entry[1] or 0)
    return int(getattr(entry, "skill_id", 0) or 0), int(
        getattr(entry, "task_type", 0) or 0
    )


def build_repetition_images(
    base_path: str,
    level: int,
    student_skills: dict,
    due_skills,
    *,
    db_path: str | None = None,
    count: int = PRACTICE_TASK_COUNT,
    recent: set[str] = frozenset(),
) -> list[str]:
    """Задания под созревшие микронавыки: по одному на каждый повтор.

    ``due_skills`` — список :class:`app.core.spaced_repetition.DueSkill` (или
    пар ``(skill_id, task_type)``) в порядке срочности. Для каждого навыка
    берётся задание его номера, где этот микронавык действительно есть:
    сначала свой уровень ученика, затем уровни ниже; недавние файлы
    исключаются мягко.
    """
    count = int(count)
    if count <= 0 or not due_skills:
        return []
    db_path = db_path or os.path.join(base_path, "database.db")
    student_level = max(0, int(level))
    levels = tuple(range(student_level, -1, -1))
    grouped, active_names = get_task_filenames_by_levels_and_active(
        base_path, levels
    )
    storage = TaskStorage(base_path)
    recent_keys = _recent_keys(recent)

    due = []
    seen_skills: set[int] = set()
    for entry in due_skills:
        skill_id, task_type = _due_fields(entry)
        if skill_id <= 0 or task_type <= 0 or skill_id in seen_skills:
            continue
        seen_skills.add(skill_id)
        due.append((skill_id, task_type))
    if not due:
        return []

    # Все кандидаты нужных номеров по уровням — одним чтением навыков.
    names_by_level: dict[tuple[int, int], list[str]] = {}
    candidate_ids: list[str] = []
    for _skill_id, task_type in due:
        for lvl in levels:
            names = list(grouped.get(lvl, {}).get(task_type, []) or [])
            if not names:
                # Запасной путь, когда таблица tasks пуста: файлы из папки.
                if lvl == student_level:
                    names = [
                        name
                        for name, _full in storage.task_files(task_type)
                        if active_names is None or name in active_names
                    ]
            names_by_level[(task_type, lvl)] = names
            for name in names:
                candidate_ids.append(f"{task_type}/{name}")
    skills_map = (
        load_task_skills(db_path, list(dict.fromkeys(candidate_ids)))
        if candidate_ids
        else {}
    )

    def skill_ids_of(task_type: int, name: str) -> set[int]:
        return {
            int(entry[0])
            for entry in skills_map.get(f"{task_type}/{name}", ())
        }

    selected: list[str] = []
    used_keys: set[str] = set()
    covered: set[int] = set()
    for skill_id, task_type in due:
        if len(selected) >= count:
            break
        if skill_id in covered:
            continue
        found = ""
        found_name = ""
        # Сначала свежие (не из последних попыток) на всех уровнях, затем
        # откат к недавним: повторение не должно пропадать из-за фильтра.
        for only_fresh in (True, False):
            for lvl in levels:
                names = names_by_level.get((task_type, lvl), [])
                for name in names:
                    if only_fresh and recent_key(name) in recent_keys:
                        continue
                    if recent_key(name) in used_keys:
                        continue
                    if skill_id not in skill_ids_of(task_type, name):
                        continue
                    full = storage.resolve_abs(f"{task_type}/{name}")
                    if full and os.path.isfile(full):
                        found = full
                        found_name = name
                        break
                if found:
                    break
            if found:
                break
        if not found:
            continue
        selected.append(found)
        used_keys.add(recent_key(found_name))
        covered.add(skill_id)
        covered.update(skill_ids_of(task_type, found_name))
    return selected


def build_warmup_images(
    base_path: str,
    level: int,
    student_skills: dict,
    due_skills,
    urgent_task_types: list[int] | tuple[int, ...],
    *,
    db_path: str | None = None,
    count: int = PRACTICE_TASK_COUNT,
    recent: set[str] = frozenset(),
) -> list[str]:
    """Разминка: сначала повторения по расписанию, затем добор по срочным номерам."""
    db_path = db_path or os.path.join(base_path, "database.db")
    count = int(count)
    if count <= 0:
        return []
    chosen = build_repetition_images(
        base_path,
        level,
        student_skills,
        due_skills,
        db_path=db_path,
        count=count,
        recent=recent,
    )
    if len(chosen) >= count:
        return chosen[:count]

    # Одинаковые имена в разных номерах (2/b.jpg и 3/b.jpg) — разные задания,
    # поэтому добор сверяется по полному пути, а не по основе имени.
    chosen_keys = {(os.path.basename(os.path.dirname(path)), recent_key(path)) for path in chosen}
    extra = build_practice_images(
        base_path,
        level,
        student_skills,
        list(urgent_task_types),
        db_path=db_path,
        count=count + len(chosen),
        recent=set(recent) | set(chosen),
    )
    for path in extra:
        key = (os.path.basename(os.path.dirname(path)), recent_key(path))
        if path in chosen or key in chosen_keys:
            continue
        chosen.append(path)
        chosen_keys.add(key)
        if len(chosen) >= count:
            break
    return chosen[:count]


def build_review_variant(
    base_path: str,
    task_types: list[int] | tuple[int, ...],
    *,
    count: int = REVIEW_VARIANT_TASK_COUNT,
    db_path: str | None = None,
) -> list[str]:
    """Вариант для отработки с классом: разные микронавыки, уровни 0..2.

    Задания берутся только из указанных (западающих) номеров. На каждом
    шаге предпочитается ещё не встречавшийся микронавык, уровень, который
    реже всего выбран (0 → 1 → 2), и номер, который реже брали. Если
    уникальных микронавыков не хватает, добираются оставшиеся задания.
    """
    count = int(count)
    types = list(dict.fromkeys(int(n) for n in task_types if int(n) > 0))
    if count <= 0 or not types:
        return []
    db_path = db_path or os.path.join(base_path, "database.db")
    storage = TaskStorage(base_path)
    grouped, active_names = get_task_filenames_by_levels_and_active(
        base_path, TASK_LEVELS
    )

    raw: list[tuple[str, int, int]] = []
    seen: set[str] = set()
    for task_type in types:
        has_rows = False
        for lvl in TASK_LEVELS:
            for name in grouped.get(lvl, {}).get(task_type, []) or []:
                has_rows = True
                key = f"{task_type}/{name}"
                if key not in seen:
                    seen.add(key)
                    raw.append((key, task_type, int(lvl)))
        if not has_rows:
            # Таблица tasks пуста — берём файлы из папки номера.
            for name, _full in storage.task_files(task_type):
                if active_names is not None and name not in active_names:
                    continue
                key = f"{task_type}/{name}"
                if key not in seen:
                    seen.add(key)
                    raw.append((key, task_type, 1))
    if not raw:
        return []
    skills_map = load_task_skills(db_path, [item[0] for item in raw])
    candidates: list[tuple[str, int, int, tuple[str, ...]]] = []
    for key, task_type, lvl in raw:
        full = storage.resolve_abs(key)
        if not full or not os.path.isfile(full):
            continue
        skill_ids = tuple(str(entry[0]) for entry in skills_map.get(key, ()))
        candidates.append((key, task_type, lvl, skill_ids))
    if not candidates:
        return []

    full_paths: dict[str, str] = {}
    selected: list[tuple[str, int, int, tuple[str, ...]]] = []
    used: set[str] = set()
    covered: set[str] = set()
    level_count = {lvl: 0 for lvl in TASK_LEVELS}
    type_count = {task_type: 0 for task_type in types}
    while len(selected) < count:
        remaining = [item for item in candidates if item[0] not in used]
        if not remaining:
            break

        def tier_of(item) -> int:
            """0 — навыки новые и без пересечений; 3 — только пересечения."""
            skill_ids = item[3]
            if not skill_ids:
                return 1
            if not any(skill in covered for skill in skill_ids):
                return 0
            if any(skill not in covered for skill in skill_ids):
                return 2
            return 3

        def sort_key(item):
            key, task_type, lvl, skill_ids = item
            new_skills = sum(1 for skill in skill_ids if skill not in covered)
            return (
                tier_of(item),
                level_count[lvl],
                type_count[task_type],
                -new_skills,
                lvl,
                key,
            )

        best = min(remaining, key=sort_key)
        key, task_type, lvl, skill_ids = best
        full = full_paths.get(key)
        if full is None:
            full = storage.resolve_abs(key)
            full_paths[key] = full or ""
        if not full:
            used.add(key)
            continue
        used.add(key)
        selected.append(best)
        level_count[lvl] += 1
        type_count[task_type] += 1
        covered.update(skill_ids)
    return [full_paths[item[0]] or storage.resolve_abs(item[0]) for item in selected]


__all__ = [
    "PRACTICE_TASK_COUNT",
    "REVIEW_VARIANT_TASK_COUNT",
    "SKILL_PRACTICE_TASK_COUNT",
    "TASK_LEVELS",
    "build_practice_images",
    "build_repetition_images",
    "build_review_variant",
    "build_skill_practice",
    "build_warmup_images",
]
