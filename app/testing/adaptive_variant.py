"""Подбор адаптивного варианта под уровень и микронавыки ученика."""

from __future__ import annotations

import hashlib
import os
import random
import sqlite3
from dataclasses import dataclass

from app.core import ref_cache
from app.core.skill_priority import priority_coefficient as _priority_coefficient
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import (
    get_task_filenames_by_levels_and_active,
)


MASTERED_THRESHOLD = 0.85
#: «Почти освоенный» навык: от этой границы до порога. Такие навыки
#: закрепляем в первую очередь — один-два решённых задания доводят их
#: до 85%, и мотивация растёт быстрее, чем от новых слабых тем.
FOCUS_SKILL_MIN = 0.6
#: Сколько почти освоенных навыков резервируем в каждом варианте. Каждый
#: навык принадлежит одному номеру задания, поэтому это разные позиции.
FOCUS_SKILL_LIMIT = 2
#: Не больше какой доли варианта можно отдать заданиям ниже уровня ученика
#: (делитель, но не больше ``BELOW_LEVEL_MAX`` позиций).
BELOW_LEVEL_SHARE_DIVISOR = 4
BELOW_LEVEL_MAX = 3
#: Множители веса задания за шаг вниз от уровня ученика: спуск допустим, но
#: задание своего уровня при прочих равных выигрывает.
BELOW_LEVEL_FACTORS = {1: 0.8, 2: 0.6}
MIN_TASK_WEIGHT = 0.1
MAX_SCORE_SHARE = 0.65
AVG_SCORE_SHARE = 0.35
COVERAGE_BONUS = 0.35
TARGET_POOL_SHARE = 0.55
#: Минимальный размер пула случайного выбора: если порог оставил меньше,
#: берём лучшие по весу, иначе выбор вырождается в единственный вариант.
MIN_TARGET_POOL = 4
#: Навыки, срочность которых отличается не более чем на эту величину, считаются
#: равнозначными: их порядок перемешивается. Иначе разница 0.92 и 0.91
#: детерминированно отдаёт позицию №1 одному семейству заданий.
TARGET_SKILL_TOLERANCE = 0.05
SQL_CHUNK_SIZE = 500


@dataclass(frozen=True)
class _Candidate:
    """Кандидат на позицию варианта."""

    task_num: int
    filepath: str
    filename: str
    base_score: float
    weak_skills: tuple[tuple[int, float], ...]
    #: Уровень задания: не совпадает с уровнем ученика у «ступеньки вниз».
    task_level: int = 0


def _as_float(value, default: float = 0.0) -> float:
    """Безопасно приводит значение из JSON/SQLite к float."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _skill_value(student_skills: dict, skill_id: int) -> float:
    """Возвращает сформированность навыка в диапазоне 0..1."""
    value = _as_float(student_skills.get(str(skill_id), 0.0), 0.0)
    return min(1.0, max(0.0, value))


def _connection_db_path(connection) -> str | None:
    """Путь к основному файлу открытого соединения (схема ``main``).

    Кэш обязан проверяться по тому файлу, который реально читает соединение:
    вызывающий может открыть его на копию базы, и mtime аргумента ``db_path``
    тогда ничего не говорит о свежести данных.
    """
    if connection is None:
        return None
    try:
        rows = connection.execute("PRAGMA database_list").fetchall()
    except sqlite3.Error:
        return None
    for row in rows:
        if len(row) >= 3 and str(row[1]) == "main" and row[2]:
            return str(row[2])
    return None


def _task_skills_cache_name(unique_ids: list[str]) -> str:
    """Имя набора в кэше: сам список заданий задаёт результат выборки."""
    digest = hashlib.sha1("\n".join(sorted(unique_ids)).encode("utf-8")).hexdigest()
    return f"task_skills:{digest}"


def _query_task_skills(db_path, unique_ids: list[str], connection):
    """Читает навыки заданий чанками; исключения не глушит (не кэшируются)."""
    result: dict[str, list[tuple[int, float, str]]] = {}
    own_connection = connection is None
    if own_connection:
        from app.core.db_pool import open_read_connection

        conn = open_read_connection(db_path, timeout=5.0)
    else:
        conn = connection
    try:
        cursor = conn.cursor()
        for start in range(0, len(unique_ids), SQL_CHUNK_SIZE):
            chunk = unique_ids[start : start + SQL_CHUNK_SIZE]
            placeholders = ",".join("?" for _ in chunk)
            cursor.execute(
                f"""
                SELECT ts.task_id, ts.skill_id, ts.weight, s.priority
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id IN ({placeholders})
                """,
                chunk,
            )
            for task_id, skill_id, weight, priority in cursor.fetchall():
                result.setdefault(str(task_id), []).append(
                    (
                        int(skill_id),
                        _as_float(weight, 0.0),
                        str(priority or ""),
                    )
                )
    finally:
        if own_connection:
            conn.close()
    return result


def load_task_skills(
    db_path: str,
    task_ids: list[str] | tuple[str, ...],
    *,
    connection=None,
) -> dict[str, list[tuple[int, float, str]]]:
    """Загружает навыки заданий одним или несколькими SQL-запросами.

    Ключом результата является полный ``task_id`` вида ``"4/4_12.jpg"``.
    ``connection`` — готовое соединение вызывающего: тогда новое соединение
    с файлом базы не открывается (на сетевой папке это заметно дороже).

    Набор переиспользуется, пока не изменился файл базы: ``task_skills``
    правятся только в редакторе навыков, а подбор варианта читает их на
    каждый запуск.
    """
    unique_ids = list(dict.fromkeys(task_ids))
    if not os.path.exists(db_path) or not unique_ids:
        return {}

    try:
        return ref_cache.get(
            _connection_db_path(connection) or db_path,
            _task_skills_cache_name(unique_ids),
            lambda: _query_task_skills(db_path, unique_ids, connection),
        )
    except sqlite3.Error as ex:
        print(f"Ошибка загрузки навыков заданий: {ex}")
        return {}


def load_skill_priorities(db_path: str, *, connection=None) -> dict[int, str]:
    """Приоритеты микронавыков: ``{skill_id: 'высокий'}`` и т.п.

    Нужен там, где навык выбирают без задания: «почти освоенные» навыки и
    номер задания для разминки. Читается один небольшой справочник ``skills``
    и кэшируется так же, как ``task_skills``.
    """
    if not os.path.exists(db_path):
        return {}

    def load() -> dict[int, str]:
        own_connection = connection is None
        if own_connection:
            from app.core.db_pool import open_read_connection

            conn = open_read_connection(db_path, timeout=5.0)
        else:
            conn = connection
        try:
            rows = conn.execute("SELECT skill_id, priority FROM skills").fetchall()
            return {int(skill_id): str(priority or "") for skill_id, priority in rows}
        finally:
            if own_connection:
                conn.close()

    try:
        return ref_cache.get(
            _connection_db_path(connection) or db_path,
            "skill_priorities",
            load,
        )
    except sqlite3.Error as ex:
        print(f"Ошибка загрузки приоритетов навыков: {ex}")
        return {}


def recent_key(filename: str) -> str:
    """Ключ сравнения имён заданий: без пути, расширения и регистра.

    В истории встречаются ``2_10.jpg``, а в папках заданий — ``2_10.png``:
    расширение зависит от версии каталога, поэтому антиповтор сравнивает
    основы имён, а не полные имена файлов.
    """
    name = os.path.basename(str(filename or "").replace("\\", "/"))
    stem, _ext = os.path.splitext(name)
    return (stem or name).lower()


def _recent_keys(recent) -> set[str]:
    """Нормализует набор недавних имён к ключам :func:`recent_key`."""
    return {recent_key(name) for name in recent or () if name}


def _drop_recent(items, recent_keys: set[str], key=None) -> list:
    """Элементы, которых нет среди недавних (пустой результат — откат)."""
    to_key = key or recent_key
    return [item for item in items if to_key(item) not in recent_keys]


def _score_task(
    task_skills: list[tuple[int, float, str]], student_skills: dict
) -> tuple[float, tuple[tuple[int, float], ...]]:
    """Считает вес задания по несформированным навыкам.

    Используется смесь максимума и среднего: задача с одним сильным слабым
    навыком не проигрывает только из-за наличия в ней других, уже освоенных
    навыков.
    """
    weak_skills: list[tuple[int, float]] = []
    for skill_id, skill_weight, priority in task_skills:
        value = _skill_value(student_skills, skill_id)
        if value >= MASTERED_THRESHOLD:
            continue
        weight = max(0.0, _as_float(skill_weight, 0.0))
        score = (1.0 - value) * weight * _priority_coefficient(priority)
        if score > 0:
            weak_skills.append((skill_id, score))

    if not weak_skills:
        return MIN_TASK_WEIGHT, ()

    scores = [score for _, score in weak_skills]
    mixed_score = MAX_SCORE_SHARE * max(scores) + AVG_SCORE_SHARE * (
        sum(scores) / len(scores)
    )
    return max(MIN_TASK_WEIGHT, mixed_score), tuple(weak_skills)


def _present_skill_keys(student_skills: dict) -> set[str]:
    """Ключи навыков, которые уже есть в профиле ученика (встречались)."""
    return {str(key) for key in student_skills or ()}


def _focus_skill_ids(
    student_skills: dict, priorities: dict[int, str] | None = None
) -> list[int]:
    """Почти освоенные навыки: ближайшие к порогу, не больше лимита.

    Первыми идут навыки с высоким приоритетом, внутри приоритета — более
    близкие к 85%. Так важный навык получает закрепление раньше, чем менее
    важный, даже если тот освоен чуть хуже.

    Отбор идёт только по уже встреченным навыкам: не начатый навык — это
    новая тема, а не «ещё чуть-чуть до освоения».
    """
    priorities = priorities or {}
    candidates: list[tuple[float, int]] = []
    for key, raw in (student_skills or {}).items():
        try:
            skill_id = int(key)
            value = _as_float(raw, 0.0)
        except (TypeError, ValueError):
            continue
        if FOCUS_SKILL_MIN <= value < MASTERED_THRESHOLD:
            candidates.append((value, skill_id))
    candidates.sort(
        key=lambda item: (
            -_priority_coefficient(priorities.get(item[1], "")),
            -item[0],
            item[1],
        )
    )
    return [skill_id for _value, skill_id in candidates[:FOCUS_SKILL_LIMIT]]


def _below_level_relevant(
    task_skills, student_skills: dict, present_skills: set[str]
) -> bool:
    """Стоит ли брать задание ниже уровня ради его микронавыка.

    Подходят только встреченные навыки (есть в профиле), приоритет не ниже
    среднего и сформированность ниже порога. Низкий приоритет не повод
    снижать сложность, а невстреченный навык — это новая тема, а не пробел.
    """
    for skill_id, skill_weight, priority in task_skills:
        if str(skill_id) not in present_skills:
            continue
        if _priority_coefficient(priority) < 1.0:
            continue
        if _as_float(skill_weight, 0.0) <= 0:
            continue
        if _skill_value(student_skills, skill_id) < MASTERED_THRESHOLD:
            return True
    return False


def _below_level_limit(task_count: int) -> int:
    """Сколько позиций варианта можно отдать заданиям ниже уровня."""
    if task_count <= 1:
        return 0
    return min(BELOW_LEVEL_MAX, max(1, task_count // BELOW_LEVEL_SHARE_DIVISOR))


def _load_positions(
    base_path: str,
    level: int,
    db_path: str,
    student_skills: dict,
    task_count: int,
    connection=None,
    recent: set[str] = frozenset(),
    extra_levels: tuple[int, ...] = (),
    focus_skills: set[int] = frozenset(),
) -> dict[int, tuple[str, list[_Candidate], list[str]]]:
    """Готовит кандидатов по каждой позиции варианта.

    ``level`` — уровень ученика. ``extra_levels`` — уровни ниже него: их
    задания допускаются, только если закрывают несформированный микронавык,
    и получают пониженный вес (``BELOW_LEVEL_FACTORS``), чтобы не вытеснять
    задания своего уровня.

    ``recent`` — имена файлов из последних попыток ученика: кандидаты с
    такими именами исключаются. Фильтр мягкий: если у позиции после него не
    осталось кандидатов, остаётся исходный список — позиция не выпадает.
    Кандидаты с навыками из ``focus_skills`` не исключаются: почти
    освоенный навык нужно закрепить, даже если такое задание уже было.
    """
    student_level = int(level)
    extra = tuple(
        int(value) for value in extra_levels if int(value) < student_level
    )
    recent_keys = _recent_keys(recent)
    present_skills = _present_skill_keys(student_skills)
    # Одно чтение ``tasks`` на все выборки: свой уровень для отбора, нижние
    # уровни для добивания микронавыков и активные имена для резервного
    # выбора из папки (оно идёт мимо уровня, поэтому выключенные задания
    # приходится отсеивать отдельно).
    grouped, active_names = get_task_filenames_by_levels_and_active(
        base_path, (student_level, *extra), connection=connection
    )
    own_files = grouped.get(student_level, {})
    below_files = {value: grouped.get(value, {}) for value in extra}

    storage = TaskStorage(base_path, task_numbers=range(1, task_count + 1))
    raw_positions: list[
        tuple[int, str, list[str], dict[int, list[str]], list[str], dict[str, str]]
    ] = []
    task_ids: list[str] = []

    for task_num in range(1, task_count + 1):
        entries = storage.task_files(task_num)
        if active_names is not None:
            entries = [
                (name, full) for name, full in entries if name in active_names
            ]
        all_files = [name for name, _full in entries]
        files_by_name = {name: full for name, full in entries}
        all_files_set = set(all_files)

        own_names = [
            name for name in own_files.get(task_num, []) if name in all_files_set
        ]
        below_names: dict[int, list[str]] = {}
        for file_level, by_number in below_files.items():
            names = [
                name for name in by_number.get(task_num, []) if name in all_files_set
            ]
            if names:
                below_names[file_level] = names
                task_ids.extend(f"{task_num}/{name}" for name in names)
        task_ids.extend(f"{task_num}/{name}" for name in own_names)

        raw_positions.append(
            (
                task_num,
                storage.existing_task_dir(task_num),
                own_names,
                below_names,
                all_files,
                files_by_name,
            )
        )

    skills_by_task = load_task_skills(db_path, task_ids, connection=connection)

    # Навыки, у которых есть задания на ближайшем нижнем уровне: спуск ещё
    # на уровень ниже для них не нужен — сначала пробуем ступеньку поменьше.
    immediate_level = student_level - 1
    skills_at_immediate: set[int] = set()
    if immediate_level in below_files:
        for task_num, _directory, _own, below_names, _all, _by_name in raw_positions:
            for filename in below_names.get(immediate_level, ()):
                for skill_id, _weight, _priority in skills_by_task.get(
                    f"{task_num}/{filename}", []
                ):
                    skills_at_immediate.add(skill_id)

    positions: dict[int, tuple[str, list[_Candidate], list[str]]] = {}

    for (
        task_num,
        directory,
        own_names,
        below_names,
        all_files,
        files_by_name,
    ) in raw_positions:
        candidates: list[_Candidate] = []
        for filename in own_names:
            task_id = f"{task_num}/{filename}"
            base_score, weak_skills = _score_task(
                skills_by_task.get(task_id, []), student_skills
            )
            candidates.append(
                _Candidate(
                    task_num=task_num,
                    filepath=files_by_name[filename],
                    filename=filename,
                    base_score=base_score,
                    weak_skills=weak_skills,
                    task_level=student_level,
                )
            )

        for file_level, names in below_names.items():
            step = student_level - file_level
            factor = BELOW_LEVEL_FACTORS.get(step, 0.5)
            for filename in names:
                task_id = f"{task_num}/{filename}"
                task_skills = skills_by_task.get(task_id, [])
                relevant = task_skills
                if step > 1 and skills_at_immediate:
                    # Спуск через ступень оправдан, только если навык не
                    # закрывается заданием ближайшего нижнего уровня.
                    relevant = [
                        entry
                        for entry in task_skills
                        if entry[0] not in skills_at_immediate
                    ]
                if not _below_level_relevant(
                    relevant, student_skills, present_skills
                ):
                    continue
                base_score, weak_skills = _score_task(task_skills, student_skills)
                candidates.append(
                    _Candidate(
                        task_num=task_num,
                        filepath=files_by_name[filename],
                        filename=filename,
                        base_score=base_score * factor,
                        weak_skills=weak_skills,
                        task_level=file_level,
                    )
                )

        if recent_keys:
            filtered = _drop_recent(
                candidates, recent_keys, key=lambda item: recent_key(item.filename)
            )
            if focus_skills:
                # Почти освоенный навык закрепляем даже знакомым заданием:
                # это не «повтор ради повтора», а короткий путь к 85%.
                filtered.extend(
                    candidate
                    for candidate in candidates
                    if candidate not in filtered
                    and any(
                        skill_id in focus_skills
                        for skill_id, _score in candidate.weak_skills
                    )
                )
            if filtered:
                candidates = filtered
            fallback_files = _drop_recent(all_files, recent_keys)
            if fallback_files:
                all_files = fallback_files
        positions[task_num] = (directory, candidates, all_files)

    return positions


def _uncovered_score(candidate: _Candidate, covered: set[int]) -> float:
    """Максимальный вес ещё не покрытого навыка в задании."""
    return max(
        (score for skill_id, score in candidate.weak_skills if skill_id not in covered),
        default=0.0,
    )


def _rank_target_skills(
    positions: dict[int, tuple[str, list[_Candidate], list[str]]],
) -> list[int]:
    """Ранжирует слабые навыки по максимальной срочности среди кандидатов.

    Навыки с почти одинаковой срочностью перемешиваются. Без этого разница
    в сотые доли (например, 0.92 у объёма и 0.91 у вычеркивания) навсегда
    закрепляла позицию №1 за одним семейством: более срочный навык забирал
    позицию, а второй навык той же позиции уже не мог быть выбран.
    """
    urgency: dict[int, float] = {}
    for _, candidates, _ in positions.values():
        for candidate in candidates:
            for skill_id, score in candidate.weak_skills:
                urgency[skill_id] = max(urgency.get(skill_id, 0.0), score)

    ordered = sorted(urgency.items(), key=lambda item: (-item[1], item[0]))
    groups: list[list[tuple[int, float]]] = []
    for skill_id, score in ordered:
        if groups and groups[-1][0][1] - score <= TARGET_SKILL_TOLERANCE:
            groups[-1].append((skill_id, score))
        else:
            groups.append([(skill_id, score)])

    ranked: list[int] = []
    for group in groups:
        random.shuffle(group)
        ranked.extend(skill_id for skill_id, _ in group)
    return ranked


def _pick_for_target(
    target_skill: int,
    positions: dict[int, tuple[str, list[_Candidate], list[str]]],
    selected: dict[int, _Candidate],
    covered: set[int],
    *,
    level: int,
    below_left: int,
) -> _Candidate | None:
    """Выбирает задание под конкретный ещё не покрытый навык.

    Среди близких по весу кандидатов сохраняется случайность, чтобы один и
    тот же ученик не получал одинаковый вариант при каждом запуске.
    ``below_left`` — сколько ещё заданий ниже уровня ученика можно взять:
    когда лимит исчерпан, ступенька вниз не рассматривается.
    """
    scored: list[tuple[float, _Candidate]] = []

    for task_num in sorted(positions):
        if task_num in selected:
            continue
        for candidate in positions[task_num][1]:
            if candidate.task_level != level and below_left <= 0:
                continue
            if not any(
                skill_id == target_skill for skill_id, _ in candidate.weak_skills
            ):
                continue
            score = candidate.base_score + COVERAGE_BONUS * _uncovered_score(
                candidate, covered
            )
            scored.append((score, candidate))

    if not scored:
        return None

    # Навык, который есть ровно в одном задании, намертво закреплял позицию:
    # позиция 8 всегда получала один и тот же файл. Такой навык отдаём общему
    # взвешенному добору, где выбор идёт по всему пулу уровня.
    if len({candidate.filename for _, candidate in scored}) < 2:
        return None

    max_score = max(score for score, _ in scored)
    threshold = max(MIN_TASK_WEIGHT, max_score * TARGET_POOL_SHARE)
    pool = [
        (candidate, score)
        for score, candidate in scored
        if score >= threshold
    ]
    if MIN_TARGET_POOL and len(pool) < MIN_TARGET_POOL:
        # Порог оставил слишком узкий пул — берём лучшие по весу, чтобы
        # random.choices выбирал не из единственного кандидата.
        best = sorted(scored, key=lambda item: (-item[0], item[1].filename))
        pool = [(candidate, score) for score, candidate in best[:MIN_TARGET_POOL]]
    candidates = [candidate for candidate, _ in pool]
    weights = [score for _, score in pool]
    return random.choices(candidates, weights=weights, k=1)[0]


def _pick_weighted(
    candidates: list[_Candidate], covered: set[int]
) -> _Candidate | None:
    """Взвешенный выбор среди оставшихся кандидатов с бонусом за покрытие."""
    if not candidates:
        return None

    weights = [
        max(
            MIN_TASK_WEIGHT,
            candidate.base_score
            + COVERAGE_BONUS * _uncovered_score(candidate, covered),
        )
        for candidate in candidates
    ]
    return random.choices(candidates, weights=weights, k=1)[0]


def build_adaptive_variant(
    base_path: str,
    level: int,
    student_skills: dict,
    db_path: str | None = None,
    task_count: int | None = None,
    *,
    connection=None,
    recent: set[str] = frozenset(),
) -> list[str]:
    """Собирает список изображений варианта под уровень и слабые навыки.

    Сначала закрепляются почти освоенные микронавыки (0.6…порог): до двух
    штук на вариант, даже если их задания уже встречались. Первыми идут
    навыки с высоким приоритетом, внутри приоритета — ближайшие к порогу.
    Затем задания назначаются под самые срочные слабые навыки, а оставшиеся
    позиции добираются взвешенно. Если для позиции нет заданий нужного
    уровня, используется прежний резервный выбор из активных файлов позиции.

    Несформированный микронавык важнее ярлыка сложности: если под него есть
    задание на уровень ниже, оно тоже участвует в отборе — но не больше
    ``_below_level_limit`` позиций на вариант и с пониженным весом, чтобы не
    превратить вариант в набор лёгких заданий.

    ``recent`` — имена файлов из последних попыток ученика: они исключаются
    из кандидатов позиции, но только мягко. Если после фильтра у позиции не
    осталось кандидатов, используется исходный список — позиция не выпадает.
    """
    if task_count is None:
        task_count = current_profile().task_count
    task_count = int(task_count)
    if task_count <= 0:
        return []

    student_level = int(level)
    # Уровни ниже — по одному шагу: L2 видит L1 и L0, L1 видит L0.
    extra_levels = tuple(range(student_level - 1, -1, -1))
    below_left = _below_level_limit(task_count) if extra_levels else 0

    db_path = db_path or os.path.join(base_path, "database.db")
    storage = TaskStorage(base_path, task_numbers=range(1, task_count + 1))
    focus_ids = _focus_skill_ids(
        student_skills,
        load_skill_priorities(db_path, connection=connection),
    )
    positions = _load_positions(
        base_path,
        student_level,
        db_path,
        student_skills,
        task_count,
        connection=connection,
        recent=recent,
        extra_levels=extra_levels,
        focus_skills=set(focus_ids),
    )

    selected: dict[int, _Candidate] = {}
    covered: set[int] = set()

    # Сначала закрепляем почти освоенные навыки: два задания под них дают
    # заметный прирост и не отнимают остальные позиции (навык живёт в одном
    # номере задания, поэтому позиции разные).
    for target_skill in focus_ids:
        if len(selected) >= task_count:
            break
        candidate = _pick_for_target(
            target_skill,
            positions,
            selected,
            covered,
            level=student_level,
            below_left=below_left,
        )
        if candidate is None:
            continue
        selected[candidate.task_num] = candidate
        covered.update(skill_id for skill_id, _ in candidate.weak_skills)
        if candidate.task_level != student_level:
            below_left -= 1

    for target_skill in _rank_target_skills(positions):
        if len(selected) >= task_count:
            break
        if target_skill in covered:
            continue
        candidate = _pick_for_target(
            target_skill,
            positions,
            selected,
            covered,
            level=student_level,
            below_left=below_left,
        )
        if candidate is None:
            continue
        selected[candidate.task_num] = candidate
        covered.update(skill_id for skill_id, _ in candidate.weak_skills)
        if candidate.task_level != student_level:
            below_left -= 1

    for task_num in range(1, task_count + 1):
        if task_num in selected:
            continue

        directory, candidates, all_files = positions[task_num]
        if candidates:
            pool = [
                candidate
                for candidate in candidates
                if candidate.task_level == student_level or below_left > 0
            ]
            candidate = _pick_weighted(pool, covered)
            if candidate is not None:
                selected[task_num] = candidate
                covered.update(skill_id for skill_id, _ in candidate.weak_skills)
                if candidate.task_level != student_level:
                    below_left -= 1
                continue

        if all_files:
            filename = random.choice(all_files)
            selected[task_num] = _Candidate(
                task_num=task_num,
                filepath=(
                    storage.resolve_abs(f"{task_num}/{filename}")
                    or os.path.join(directory, filename)
                ),
                filename=filename,
                base_score=MIN_TASK_WEIGHT,
                weak_skills=(),
                task_level=student_level,
            )

    return [
        selected[task_num].filepath
        for task_num in range(1, task_count + 1)
        if task_num in selected
    ]
