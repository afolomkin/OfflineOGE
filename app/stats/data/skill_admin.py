"""Слой данных для Qt-разделов «Динамика» и «Аналитика навыков».

Портирован из Tk-окон `app/skills/dynamics.py` и `app/skills/analytics.py`
(логика без Tk, вынесена сюда для переиспользования).
"""

from __future__ import annotations

import os

from app.core import ref_cache, test_history_repo
from app.core.db_pool import SCREEN_TIMEOUT, read_connection

#: Префикс имён наборов в общем кэше справочников. Общий, чтобы имя набора
#: нельзя было перепутать с набором другого модуля, и чтобы сброс по имени
#: ``skill_admin:*`` оставался возможным.
_CACHE_PREFIX = "skill_admin"


def _get(db_path: str, kind: str, loader):
    """Набор из общего кэша справочников под именем ``skill_admin:<kind>``.

    Свежесть проверяет :mod:`app.core.ref_cache`: ``PRAGMA data_version``
    плюс отпечаток файла. Собственный отпечаток по mtime/размеру, который был
    здесь раньше, на сетевой папке не видел ``UPDATE`` без смены размера —
    клиент SMB кэширует атрибуты, и экран «Приоритеты» показывал старые
    значения до перезапуска. Заодно :func:`ref_cache.invalidate` после записи
    в ``skills`` теперь достаёт и до этих наборов.
    """
    return ref_cache.get(db_path, f"{_CACHE_PREFIX}:{kind}", lambda: loader(db_path))


def load_task_to_skills(db_path: str) -> dict[int, list[str]]:
    """Карта «номер задания → [skill_id, …]» из task_skills."""
    return _get(db_path, "task_to_skills", _read_task_to_skills)


def _read_task_to_skills(db_path: str) -> dict[int, list[str]]:
    result: dict[int, list[str]] = {}
    try:
        # Данные для экрана: короткий экранный таймаут.
        with read_connection(db_path, timeout=SCREEN_TIMEOUT) as conn:
            cur = conn.cursor()
            cur.execute("SELECT ts.task_id, ts.skill_id FROM task_skills ts")
            rows = cur.fetchall()
        for task_id, skill_id in rows:
            try:
                task_num = int(str(task_id).split("/")[0])
            except (TypeError, ValueError):
                continue
            result.setdefault(task_num, []).append(str(skill_id))
    except Exception as exc:
        print(f"[skill_admin] ошибка чтения task_skills: {exc}")
    return result


def load_skill_names(db_path: str) -> dict[str, str]:
    """Кэшированная карта skill_id → название."""
    return _get(db_path, "skill_names", _read_skill_names)


def _read_skill_names(db_path: str) -> dict[str, str]:
    try:
        # Данные для экрана: короткий экранный таймаут.
        with read_connection(db_path, timeout=SCREEN_TIMEOUT) as conn:
            cur = conn.cursor()
            cur.execute("SELECT skill_id, skill_name FROM skills")
            names = {str(r[0]): r[1] for r in cur.fetchall()}
        return names
    except Exception:
        return {}


def load_skill_info(db_path: str) -> dict[str, dict]:
    """skill_id → {name, priority}."""
    return _get(db_path, "skill_info", _read_skill_info)


def _read_skill_info(db_path: str) -> dict[str, dict]:
    try:
        # Данные для экрана: короткий экранный таймаут.
        with read_connection(db_path, timeout=SCREEN_TIMEOUT) as conn:
            cur = conn.cursor()
            cur.execute("SELECT skill_id, skill_name, priority FROM skills")
            info = {
                str(r[0]): {"name": r[1], "priority": r[2]} for r in cur.fetchall()
            }
        return info
    except Exception:
        return {}


def load_student_tests(db_path: str) -> dict[tuple, list[dict]]:
    """Все тесты всех учеников из test_history.

    Ключ — (класс, фамилия, имя); значение — список тестов по датам:
    {date, tasks: {num: 0/1}, theory_used: set, score}.
    Свежесть набора — на :mod:`app.core.ref_cache`.
    """
    return _get(db_path, "student_tests", _read_student_tests)


def _read_student_tests(db_path: str) -> dict[tuple, list[dict]]:
    students: dict[tuple, list[dict]] = {}
    if not os.path.exists(db_path):
        return students
    try:
        for record in test_history_repo.iter_records(db_path):
            key = (
                str(record.get("klass", "")).strip(),
                str(record.get("lname", "")).strip(),
                str(record.get("fname", "")).strip(),
            )
            tasks = record.get("tasks")
            if not isinstance(tasks, dict):
                tasks = {}
            task_results: dict[int, int] = {}
            theory_used: set[int] = set()
            for task_num, slot in tasks.items():
                try:
                    number = int(task_num)
                except (TypeError, ValueError):
                    continue
                if not isinstance(slot, dict):
                    continue
                try:
                    solved = int(slot.get("is_solved", 0) or 0)
                except (TypeError, ValueError):
                    solved = 0
                task_results[number] = 1 if solved == 1 else 0
                try:
                    used = int(slot.get("theory_used", 0) or 0)
                except (TypeError, ValueError):
                    used = 0
                if used > 0:
                    theory_used.add(number)
            students.setdefault(key, []).append(
                {
                    "date": str(record.get("test_date", "")).strip(),
                    "tasks": task_results,
                    "theory_used": theory_used,
                    "score": str(record.get("total_score", 0) or 0),
                }
            )
        for key in students:
            students[key].sort(key=lambda x: x["date"])
    except Exception as exc:
        print(f"[skill_admin] ошибка чтения test_history: {exc}")
    return students


def calculate_student_skills(
    tests: list[dict], task_to_skills: dict[int, list[str]]
) -> dict[str, float]:
    """Кумулятивное освоение навыков по списку тестов (+0.2/+0.15, кап 1.0)."""
    running: dict[str, float] = {}
    for test in tests:
        theory_used = test.get("theory_used", set())
        for task_num, is_solved in test["tasks"].items():
            for skill_id in task_to_skills.get(task_num, []):
                if is_solved == 1:
                    delta = 0.15 if task_num in theory_used else 0.2
                else:
                    delta = 0.0
                current = running.get(skill_id, 0.0)
                running[skill_id] = max(0.0, min(1.0, current + delta))
    return running


def calculate_skills_timeline(
    tests: list[dict], task_to_skills: dict[int, list[str]]
) -> dict[str, list[tuple[str, float]]]:
    """Хронология освоения навыков: skill_id → [(дата, значение), …]."""
    timeline: dict[str, list[tuple[str, float]]] = {}
    running: dict[str, float] = {}
    for test in tests:
        theory_used = test.get("theory_used", set())
        for task_num, is_solved in test["tasks"].items():
            for skill_id in task_to_skills.get(task_num, []):
                if is_solved == 1:
                    delta = 0.15 if task_num in theory_used else 0.2
                else:
                    delta = 0.0
                current = running.get(skill_id, 0.0)
                running[skill_id] = max(0.0, min(1.0, current + delta))
        for sid, value in running.items():
            timeline.setdefault(sid, []).append((test["date"], round(value, 2)))
    return timeline
