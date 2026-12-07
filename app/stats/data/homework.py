"""Доменные помощники для домашней работы и вариантов по навыкам.

Портировано из легаси-панелей ``app/skills/student_panel.py`` и
``app/stats/error_analysis.py``: поиск картинки задания, автоподбор
навыков для ДЗ, список заданий навыка, сборка варианта для группы.
"""

from __future__ import annotations

import os
import random
import sqlite3

from app.core.db_pool import READ_TIMEOUT, SCREEN_TIMEOUT, read_connection
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import active_task_filenames
from app.stats.data.skills import SkillInfo

PRIORITY_ORDER = {
    "высокий": 1, "высокая": 1, "high": 1,
    "средний": 2, "средняя": 2, "medium": 2,
    "низкий": 3, "низкая": 3, "low": 3,
}


def _active_names(db_path: str) -> set[str] | None:
    """Имена файлов активных заданий или ``None``, если база недоступна.

    ``None`` означает «фильтр не применять»: на битой или ещё не
    заполненной базе поиск по папке должен работать по-старому.
    """
    if not os.path.isfile(db_path):
        return None
    try:
        # Вспомогательное чтение: при занятости лучше сразу отдать None.
        with read_connection(db_path, timeout=READ_TIMEOUT) as conn:
            return active_task_filenames(db_path, connection=conn)
    except sqlite3.Error:
        return None


def find_task_image(
    filepath: str,
    db_path: str,
    task_type: int,
    skill_id: str | None = None,
    custom_task_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Картинка задания: вручную выбранная → по навыку из БД → первая в папке.

    Возвращает ``(rel_path, full_path)``; rel_path вида ``1/1_1.jpg``.
    """
    # 1. Задача, выбранная учителем вручную.
    storage = TaskStorage(filepath)
    if custom_task_id:
        normalized = str(custom_task_id).replace("\\", "/").lstrip("/")
        full = storage.resolve_abs(normalized)
        if full:
            return normalized, full

    # 2. По навыку из таблицы task_skills (по весу).
    if skill_id:
        try:
            # Вспомогательное чтение: при занятости уходим к fallback из папки.
            with read_connection(db_path, timeout=READ_TIMEOUT) as conn:
                rows = conn.execute(
                    "SELECT ts.task_id FROM task_skills ts "
                    "LEFT JOIN tasks t ON t.image_path = ts.task_id "
                    "WHERE ts.skill_id = ? AND COALESCE(t.active, 1) = 1 "
                    "ORDER BY ts.weight DESC",
                    (int(skill_id),),
                ).fetchall()
            for (task_id,) in rows:
                if task_id:
                    normalized = str(task_id).replace("\\", "/").lstrip("/")
                    full = storage.resolve_abs(normalized)
                    if full:
                        return normalized, full
        except Exception:
            pass

    # 3. Первая картинка в папке задания (только активные задания).
    active_names = _active_names(db_path)
    entries = [
        (name, full)
        for name, full in storage.task_files(task_type)
        if active_names is None or name in active_names
    ]
    files_by_name = {name: full for name, full in entries}
    for candidate in (f"{task_type}_1.jpg", f"{task_type}_1.png", f"{task_type}_2.jpg"):
        if candidate in files_by_name:
            return f"{task_type}/{candidate}", files_by_name[candidate]
    if entries:
        _logical, full = entries[0]
        return f"{task_type}/{os.path.basename(full)}", full
    return None, None


def default_homework_skills(skills: dict[str, SkillInfo]) -> list[str]:
    """Автоподбор ДЗ: по одному навыку на задание (не освоенные).

    Приоритет: высокий → средний → низкий; среди равных — с меньшим
    прогрессом. Освоенные (100%) не включаются.
    """
    by_task: dict[int, list[tuple[str, SkillInfo]]] = {}
    for skill_id, skill in skills.items():
        if float(skill.percent) >= 100.0:
            continue
        by_task.setdefault(skill.task_type, []).append((str(skill_id), skill))

    picked: list[str] = []
    for task_type in sorted(by_task.keys()):
        candidates = by_task[task_type]
        if not candidates:
            continue
        candidates.sort(
            key=lambda item: (
                PRIORITY_ORDER.get(
                    str(item[1].priority).lower().strip(), 4
                ),
                float(item[1].percent),
                item[0],
            )
        )
        picked.append(candidates[0][0])
    return picked


def load_skill_tasks(db_path: str, skill_id: str) -> list[dict]:
    """Задания навыка: task_id, уровень, ответ и связанные навыки."""
    # Задания навыка для экрана: короткий экранный таймаут.
    sid = int(skill_id)
    with read_connection(db_path, timeout=SCREEN_TIMEOUT) as conn:
        rows = conn.execute(
            "SELECT DISTINCT ts.task_id, t.level, t.answer "
            "FROM task_skills ts "
            "LEFT JOIN tasks t ON ts.task_id = t.image_path "
            "WHERE ts.skill_id = ? AND COALESCE(t.active, 1) = 1 "
            "ORDER BY ts.task_id",
            (sid,),
        ).fetchall()
        if not rows:
            return []
        rel_rows = conn.execute(
            "SELECT ts.task_id, s.skill_id, s.skill_name, s.task_type "
            "FROM skills s JOIN task_skills ts ON s.skill_id = ts.skill_id "
            "WHERE ts.task_id IN ("
            "SELECT DISTINCT ts2.task_id FROM task_skills ts2 "
            "LEFT JOIN tasks t2 ON ts2.task_id = t2.image_path "
            "WHERE ts2.skill_id = ? AND COALESCE(t2.active, 1) = 1"
            ") ORDER BY s.skill_id",
            (sid,),
        ).fetchall()
    related_by_task: dict[str, list[dict]] = {}
    for task_id, rel_id, rel_name, rel_type in rel_rows:
        related_by_task.setdefault(str(task_id), []).append(
            {"id": rel_id, "name": rel_name, "type": rel_type}
        )
    result = []
    for task_id, level, answer in rows:
        key = str(task_id)
        result.append(
            {
                "task_id": key,
                "level": int(level) if level is not None else 0,
                "answer": str(answer or ""),
                "skills": related_by_task.get(key, []),
            }
        )
    return result


def build_group_variant(
    filepath: str, db_path: str, problem_sids: list[str]
) -> list[str]:
    """Собрать вариант по проблемным навыкам группы.

    Для каждой позиции профиля берётся случайное задание из связанных с
    навыками; недостающие добираются случайными из папок позиций.
    Возвращает полные пути к изображениям.
    """
    task_numbers = tuple(current_profile().task_numbers())
    storage = TaskStorage(filepath, task_numbers=task_numbers)
    active_names = _active_names(db_path)
    candidates_by_pos: dict[str, list[str]] = {
        str(i): [] for i in task_numbers
    }
    try:
        # Вспомогательное чтение: при занятости собираем вариант без базы.
        with read_connection(db_path, timeout=READ_TIMEOUT) as conn:
            placeholders = ",".join("?" for _ in problem_sids)
            rows = conn.execute(
                f"SELECT DISTINCT ts.task_id FROM task_skills ts "
                f"LEFT JOIN tasks t ON ts.task_id = t.image_path "
                f"WHERE ts.skill_id IN ({placeholders}) "
                f"AND COALESCE(t.active, 1) = 1",
                problem_sids,
            ).fetchall()
        for (task_id,) in rows:
            pos = str(task_id).split("/")[0]
            if pos in candidates_by_pos:
                candidates_by_pos[pos].append(str(task_id))
    except sqlite3.Error:
        pass

    images: list[str] = []
    for pos in task_numbers:
        candidates = candidates_by_pos.get(str(pos), [])
        if candidates:
            chosen = random.choice(candidates)
            full = storage.resolve_abs(chosen)
            if full:
                images.append(full)
                continue
        fallback = _pick_random_task(storage, pos, active_names)
        if fallback:
            images.append(fallback)

    while len(images) < len(task_numbers):
        fallback = _pick_random_task(storage, len(images) + 1, active_names)
        if not fallback:
            break
        images.append(fallback)
    return images[: len(task_numbers)]


def _pick_random_task(
    storage: TaskStorage,
    pos: int,
    active_names: set[str] | None = None,
) -> str | None:
    """Случайный файл позиции среди активных заданий."""
    files = [
        full
        for name, full in storage.task_files(pos)
        if (active_names is None or name in active_names)
        and full.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".bmp"))
    ]
    if files:
        return random.choice(files)
    return None


__all__ = [
    "build_group_variant",
    "default_homework_skills",
    "find_task_image",
    "load_skill_tasks",
]
