"""Разведочное исследование переноса микронавыков по истории тестов.

Модуль общий для CLI-скрипта ``tools/research_skill_transfer.py`` и раздела
«Перенос навыков» в панели администратора. Он только читает базу
(``mode=ro``) и не меняет ни ``database.db``, ни данные приложения.

Что считается
-------------
1. Восстановление траектории микронавыков по ``test_history`` тем же правилом,
   что и при сохранении теста: решённое задание даёт +0.2 (или +0.15 с теорией),
   не выше 1.0. Сверка с сохранённым ``students.skills`` выводится в отчёт.
2. Кросс-секционный этап: матрица совместной встречаемости навыков в заданиях
   и корреляции между итоговыми навыками учеников (сырые и частичные — с
   поправкой на общую успеваемость).
3. Продольный этап для пар-кандидатов, которые не встречаются в одном задании:
   линейная вероятностная модель с фиксированными эффектами ученика и задания
   и кластерными ошибками по ученику. Проверяется, связан ли предыдущий опыт
   решения заданий на навык A (без B) с успехом в заданиях на навык B (без A)
   в последующих тестах.

Запуск::

    python tools/research_skill_transfer.py --year 2025-2026
    python tools/research_skill_transfer.py --year 2026-2027 --min-attempts 5
"""

from __future__ import annotations

import argparse
import collections
import csv
import itertools
import json
import math
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.core.db_pool import sqlite_uri
from app.core.skill_rules import skill_step, task_number as slot_task_number

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = ROOT / "fle13112026" / "database.db"

#: Пороговые значения по умолчанию (совпадают с CLI и отчётом).
DEFAULT_MIN_ATTEMPTS = 5
DEFAULT_MIN_STUDENTS = 20
DEFAULT_MAX_PAIRS = 40
DEFAULT_MIN_OBS = 60
DEFAULT_MIN_MODEL_STUDENTS = 10


# ---------------------------------------------------------------------------
# Загрузка и восстановление навыков
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Attempt:
    """Одна попытка задания внутри теста."""

    task_id: str
    solved: bool
    theory_used: bool
    skills: frozenset[int]


@dataclass
class StudyData:
    year: str
    db_path: Path
    skills: dict[int, dict[str, Any]]
    task_skills: dict[str, dict[int, float]]
    students: dict[int, dict[str, Any]]
    timeline: dict[int, list[list[Attempt]]]
    state_final: dict[int, dict[int, float]]
    attempts_total: dict[int, int]
    solved_total: dict[int, int]
    tests_count: dict[int, int]


def open_readonly(db_path: Path) -> sqlite3.Connection:
    """Открыть SQLite строго на чтение (включая сетевые UNC-пути)."""
    connection = sqlite3.connect(
        sqlite_uri(str(db_path), mode="ro"),
        uri=True,
        timeout=5.0,
    )
    connection.row_factory = sqlite3.Row
    return connection


def available_years(db_path: Path | str) -> list[tuple[str, int]]:
    """Учебные годы с непустыми тестами: ``[(год, число тестов), ...]``.

    Список отсортирован от новых к старым. Нужен для выбора года в админке.
    """
    path = Path(db_path)
    if not path.is_file():
        return []
    connection = open_readonly(path)
    try:
        rows = connection.execute(
            "SELECT academic_year, COUNT(*) AS tests "
            "FROM test_history "
            "WHERE blocked = 0 "
            "AND academic_year IS NOT NULL "
            "AND TRIM(academic_year) != '' "
            "GROUP BY academic_year "
            "ORDER BY academic_year DESC"
        ).fetchall()
    finally:
        connection.close()
    return [(str(row["academic_year"]), int(row["tests"])) for row in rows]


def _parse_tasks(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def load_study_data(db_path: Path, year: str) -> StudyData:
    connection = open_readonly(db_path)
    try:
        skills = {
            int(row["skill_id"]): {
                "skill_id": int(row["skill_id"]),
                "task_type": int(row["task_type"] or 0),
                "skill_name": str(row["skill_name"] or ""),
                "priority": str(row["priority"] or ""),
            }
            for row in connection.execute(
                "SELECT skill_id, task_type, skill_name, priority FROM skills"
            )
        }
        task_skills: dict[str, dict[int, float]] = collections.defaultdict(dict)
        for row in connection.execute(
            "SELECT task_id, skill_id, weight FROM task_skills"
        ):
            task_skills[str(row["task_id"])][int(row["skill_id"])] = float(
                row["weight"] or 0.0
            )
        students = {
            int(row["id"]): dict(row)
            for row in connection.execute(
                "SELECT id, lname, fname, och, avg, level, skills, klass, "
                "academic_year FROM students"
            )
        }
        history = connection.execute(
            "SELECT id, student_id, test_date, tasks, blocked "
            "FROM test_history "
            "WHERE blocked = 0 AND academic_year = ? "
            "ORDER BY student_id, test_date, id",
            (year,),
        ).fetchall()
    finally:
        connection.close()

    timeline: dict[int, list[list[Attempt]]] = collections.defaultdict(list)
    state_final: dict[int, dict[int, float]] = collections.defaultdict(dict)
    attempts_total: collections.Counter[int] = collections.Counter()
    solved_total: collections.Counter[int] = collections.Counter()
    tests_count: collections.Counter[int] = collections.Counter()

    for row in history:
        student_id = int(row["student_id"])
        tests_count[student_id] += 1
        test_attempts: list[Attempt] = []
        for number, item in _parse_tasks(row["tasks"]).items():
            if not isinstance(item, dict):
                continue
            task_num = slot_task_number(number, item)
            if task_num is None:
                continue
            image = str(item.get("image") or "")
            task_id = f"{task_num}/{image}"
            links = frozenset(task_skills.get(task_id, {}))
            solved = bool(item.get("is_solved"))
            theory_used = bool(item.get("theory_used"))
            test_attempts.append(
                Attempt(
                    task_id=task_id,
                    solved=solved,
                    theory_used=theory_used,
                    skills=links,
                )
            )
            attempts_total[student_id] += 1
            solved_total[student_id] += int(solved)
            if not solved:
                continue
            delta = skill_step(theory_used)
            state = state_final[student_id]
            for skill_id in links:
                state[skill_id] = round(
                    min(1.0, state.get(skill_id, 0.0) + delta), 2
                )
        timeline[student_id].append(test_attempts)

    return StudyData(
        year=year,
        db_path=db_path,
        skills=skills,
        task_skills=dict(task_skills),
        students=students,
        timeline=dict(timeline),
        state_final=dict(state_final),
        attempts_total=dict(attempts_total),
        solved_total=dict(solved_total),
        tests_count=dict(tests_count),
    )


# ---------------------------------------------------------------------------
# Математические помощники
# ---------------------------------------------------------------------------


def _pearson(x: np.ndarray, y: np.ndarray) -> float | None:
    if len(x) < 3 or float(x.std()) < 1e-9 or float(y.std()) < 1e-9:
        return None
    value = float(np.corrcoef(x, y)[0, 1])
    return value if math.isfinite(value) else None


def _residualize(x: np.ndarray, control: np.ndarray) -> np.ndarray:
    design = np.column_stack([np.ones(len(control)), control])
    beta, _residuals, _rank, _singular = np.linalg.lstsq(design, x, rcond=None)
    return x - design @ beta


def _partial_corr(
    x: np.ndarray, y: np.ndarray, control: np.ndarray
) -> float | None:
    return _pearson(_residualize(x, control), _residualize(y, control))


def _normal_p_two_sided(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def _finite_diff_p(r: float, n: int) -> float | None:
    """Приблизительная двусторонняя p для корреляции через z Фишера."""
    if n <= 3 or abs(r) >= 1.0:
        return None
    z = math.atanh(r) * math.sqrt(n - 3)
    return _normal_p_two_sided(z)


def _bh_fdr(p_values: list[float]) -> list[float]:
    """Поправка Benjamini–Hochberg (q-values)."""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda index: p_values[index])
    q_values = [1.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        index = order[rank - 1]
        value = min(running, p_values[index] * m / rank)
        running = value
        q_values[index] = value
    return q_values


def _fmt(value: float | None, digits: int = 2, signed: bool = False) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    return f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"


def _short(text: str, limit: int = 54) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------------------
# Сверка восстановления с сохранёнными навыками
# ---------------------------------------------------------------------------


def reconstruction_check(data: StudyData) -> dict[str, Any]:
    mismatched_students = 0
    compared_students = 0
    same_year_compared = 0
    same_year_mismatched = 0
    exact_values = 0
    close_values = 0
    total_values = 0
    diffs: list[float] = []

    for student_id, final_state in data.state_final.items():
        row = data.students.get(student_id, {})
        try:
            stored_raw = json.loads(row.get("skills") or "{}")
        except (TypeError, json.JSONDecodeError):
            stored_raw = {}
        if not isinstance(stored_raw, dict) or not stored_raw:
            continue
        stored = {int(key): float(value) for key, value in stored_raw.items()}
        if not final_state and not stored:
            continue
        compared_students += 1
        keys = set(stored) | set(final_state)
        student_diffs = [
            abs(stored.get(key, 0.0) - float(final_state.get(key, 0.0)))
            for key in keys
        ]
        diffs.extend(student_diffs)
        total_values += len(student_diffs)
        exact_values += sum(1 for value in student_diffs if value < 1e-6)
        close_values += sum(1 for value in student_diffs if value <= 0.051)
        if max(student_diffs, default=0.0) > 0.051:
            mismatched_students += 1
        if str(row.get("academic_year") or "") == data.year:
            same_year_compared += 1
            if max(student_diffs, default=0.0) > 0.051:
                same_year_mismatched += 1

    return {
        "compared_students": compared_students,
        "mismatched_students": mismatched_students,
        "same_year_students": same_year_compared,
        "same_year_mismatched": same_year_mismatched,
        "values": total_values,
        "exact_share": exact_values / total_values if total_values else None,
        "close_share": close_values / total_values if total_values else None,
        "mean_abs_diff": float(np.mean(diffs)) if diffs else None,
    }


# ---------------------------------------------------------------------------
# Кросс-секционный этап
# ---------------------------------------------------------------------------


def build_cooccurrence(
    data: StudyData,
) -> tuple[dict[tuple[int, int], int], dict[int, int]]:
    task_counts: collections.Counter[int] = collections.Counter()
    pair_counts: collections.Counter[tuple[int, int]] = collections.Counter()
    for links in data.task_skills.values():
        skills = sorted(links)
        for skill_id in skills:
            task_counts[skill_id] += 1
        for left, right in itertools.combinations(skills, 2):
            pair_counts[(left, right)] += 1
    return dict(pair_counts), dict(task_counts)


def cross_section(
    data: StudyData,
    min_attempts: int,
    min_students: int,
) -> dict[str, Any]:
    active = sorted(
        student_id
        for student_id, attempts in data.attempts_total.items()
        if attempts >= min_attempts
    )
    included = sorted(
        skill_id
        for skill_id in data.skills
        if sum(
            1
            for student_id in active
            if data.state_final.get(student_id, {}).get(skill_id, 0.0) > 0.0
        )
        >= min_students
    )
    cooc, task_counts = build_cooccurrence(data)

    rate = np.array(
        [
            data.solved_total[student_id] / data.attempts_total[student_id]
            for student_id in active
        ],
        dtype=float,
    )
    avg_values = []
    for student_id in active:
        try:
            avg_values.append(float(data.students[student_id].get("avg") or 0.0))
        except (TypeError, ValueError):
            avg_values.append(0.0)
    avg_control = np.array(avg_values, dtype=float)

    matrix = {
        skill_id: np.array(
            [
                data.state_final.get(student_id, {}).get(skill_id, 0.0)
                for student_id in active
            ],
            dtype=float,
        )
        for skill_id in included
    }
    nonzero_students = {
        skill_id: int(np.sum(matrix[skill_id] > 0.0)) for skill_id in included
    }

    pair_rows: list[dict[str, Any]] = []
    for left, right in itertools.combinations(included, 2):
        x = matrix[left]
        y = matrix[right]
        raw_r = _pearson(x, y)
        if raw_r is None:
            continue
        partial_r = _partial_corr(x, y, rate)
        partial_avg = _partial_corr(x, y, avg_control)
        shared = cooc.get((left, right), 0)
        smaller = min(task_counts.get(left, 0), task_counts.get(right, 0))
        union = max(task_counts.get(left, 0) + task_counts.get(right, 0) - shared, 1)
        pair_rows.append(
            {
                "skill_a": left,
                "skill_b": right,
                "type_a": data.skills[left]["task_type"],
                "type_b": data.skills[right]["task_type"],
                "name_a": data.skills[left]["skill_name"],
                "name_b": data.skills[right]["skill_name"],
                "n_students_a": nonzero_students[left],
                "n_students_b": nonzero_students[right],
                "cooc_tasks": shared,
                "cooc_overlap": shared / smaller if smaller else 0.0,
                "cooc_jaccard": shared / union,
                "raw_r": raw_r,
                "partial_r": partial_r,
                "partial_r_avg": partial_avg,
                "p_raw": _finite_diff_p(raw_r, len(active)),
                "novel_pair": shared == 0,
            }
        )

    pair_rows.sort(
        key=lambda row: abs(row["partial_r"] or 0.0), reverse=True
    )

    # Агрегация по номерам заданий (типам 1–10)
    type_ids: dict[int, list[int]] = collections.defaultdict(list)
    for skill_id, info in data.skills.items():
        type_ids[int(info["task_type"])].append(skill_id)
    type_names = sorted(type_ids)
    type_scores: dict[int, np.ndarray] = {}
    for type_id in type_names:
        per_student = []
        for student_id in active:
            state = data.state_final.get(student_id, {})
            ids = type_ids[type_id]
            per_student.append(
                sum(state.get(skill_id, 0.0) for skill_id in ids) / max(len(ids), 1)
            )
        type_scores[type_id] = np.array(per_student, dtype=float)
    type_rows: list[dict[str, Any]] = []
    for left, right in itertools.combinations(type_names, 2):
        x = type_scores[left]
        y = type_scores[right]
        raw_r = _pearson(x, y)
        if raw_r is None:
            continue
        type_rows.append(
            {
                "type_a": left,
                "type_b": right,
                "n_skills_a": len(type_ids[left]),
                "n_skills_b": len(type_ids[right]),
                "raw_r": raw_r,
                "partial_r": _partial_corr(x, y, rate),
                "partial_r_avg": _partial_corr(x, y, avg_control),
            }
        )

    skill_rows = []
    for skill_id in sorted(data.skills):
        info = data.skills[skill_id]
        values = [
            data.state_final.get(student_id, {}).get(skill_id, 0.0)
            for student_id in active
        ]
        attempts = 0
        solved = 0
        for student_id in active:
            for test in data.timeline.get(student_id, []):
                for attempt in test:
                    if skill_id in attempt.skills:
                        attempts += 1
                        solved += int(attempt.solved)
        skill_rows.append(
            {
                "skill_id": skill_id,
                "task_type": info["task_type"],
                "name": info["skill_name"],
                "priority": info["priority"],
                "included": skill_id in included,
                "tasks_in_bank": task_counts.get(skill_id, 0),
                "year_attempts": attempts,
                "year_solved_rate": solved / attempts if attempts else None,
                "active_students_nonzero": nonzero_students.get(skill_id, 0),
                "mean_mastery_final": float(np.mean(values)) if values else 0.0,
            }
        )

    raw_values = [row["raw_r"] for row in pair_rows]
    partial_values = [
        row["partial_r"] for row in pair_rows if row["partial_r"] is not None
    ]
    novel_rows = [row for row in pair_rows if row["novel_pair"]]
    stats = {
        "active_students": len(active),
        "included_skills": len(included),
        "pairs": len(pair_rows),
        "novel_pairs": len(novel_rows),
        "raw_mean": float(np.mean(raw_values)) if raw_values else None,
        "raw_median": float(np.median(raw_values)) if raw_values else None,
        "raw_gt_05": sum(1 for value in raw_values if abs(value) > 0.5),
        "partial_mean": float(np.mean(partial_values)) if partial_values else None,
        "partial_median": (
            float(np.median(partial_values)) if partial_values else None
        ),
        "partial_gt_05": sum(
            1 for value in partial_values if abs(value) > 0.5
        ),
        "rate_avg_corr": _pearson(rate, avg_control),
        "ceiling_share": (
            float(
                np.mean(
                    [
                        value >= 0.999
                        for student_id in active
                        for value in data.state_final.get(student_id, {}).values()
                    ]
                )
            )
            if active
            else None
        ),
        "active_attempts_median": (
            float(np.median([data.attempts_total[s] for s in active]))
            if active
            else None
        ),
        "active_tests_median": (
            float(np.median([data.tests_count[s] for s in active]))
            if active
            else None
        ),
    }
    return {
        "active": active,
        "included": included,
        "pair_rows": pair_rows,
        "novel_rows": novel_rows,
        "type_rows": type_rows,
        "skill_rows": skill_rows,
        "stats": stats,
        "cooc": cooc,
        "task_counts": task_counts,
    }


# ---------------------------------------------------------------------------
# Продольный этап
# ---------------------------------------------------------------------------


def directed_test(
    data: StudyData,
    active: list[int],
    skill_a: int,
    skill_b: int,
    min_obs: int = 60,
    min_students: int = 10,
) -> dict[str, Any]:
    """LPM с FE ученика и задания для направления A -> B."""
    events: list[tuple[Any, ...]] = []
    for student_id in active:
        a_solved = a_attempts = 0
        b_solved = b_attempts = 0
        total_solved = total_attempts = 0
        for test in data.timeline.get(student_id, []):
            for attempt in test:
                if skill_b in attempt.skills and skill_a not in attempt.skills:
                    events.append(
                        (
                            student_id,
                            attempt.task_id,
                            1.0 if attempt.solved else 0.0,
                            a_solved,
                            a_attempts,
                            b_solved,
                            b_attempts,
                            total_solved,
                            total_attempts,
                        )
                    )
            for attempt in test:
                total_attempts += 1
                total_solved += int(attempt.solved)
                if skill_a in attempt.skills and skill_b not in attempt.skills:
                    a_attempts += 1
                    a_solved += int(attempt.solved)
                if skill_b in attempt.skills and skill_a not in attempt.skills:
                    b_attempts += 1
                    b_solved += int(attempt.solved)

    result: dict[str, Any] = {
        "skill_a": skill_a,
        "skill_b": skill_b,
        "n_obs": len(events),
        "n_students": len({row[0] for row in events}),
        "n_tasks": len({row[1] for row in events}),
        "status": "ok",
    }
    if not events:
        result["status"] = "нет наблюдений"
        return result
    y = np.array([row[2] for row in events], dtype=float)
    result["solved_rate"] = float(y.mean())
    if len(events) < min_obs:
        result["status"] = f"мало наблюдений (<{min_obs})"
        return result
    if result["n_students"] < min_students:
        result["status"] = f"мало учеников (<{min_students})"
        return result
    if float(y.min()) == float(y.max()):
        result["status"] = "исход не варьируется"
        return result

    # Внутриученическая вариация предиктора
    varying_students = 0
    for student_id in {row[0] for row in events}:
        values = {row[3] for row in events if row[0] == student_id}
        if len(values) > 1:
            varying_students += 1
    result["students_with_variation"] = varying_students
    if varying_students == 0:
        result["status"] = "нет внутриученической вариации A"
        return result

    student_ids = sorted({row[0] for row in events})
    task_ids = sorted({row[1] for row in events})
    columns: list[np.ndarray] = [np.ones(len(events))]
    names = ["const"]
    for student_id in student_ids[1:]:
        columns.append(
            np.array(
                [1.0 if row[0] == student_id else 0.0 for row in events]
            )
        )
        names.append(f"student_{student_id}")
    for task_id in task_ids[1:]:
        columns.append(
            np.array([1.0 if row[1] == task_id else 0.0 for row in events])
        )
        names.append(f"task_{task_id}")

    feature_names = [
        "prior_a_solved",
        "prior_a_attempts",
        "prior_b_solved",
        "prior_b_attempts",
        "prior_total_solved",
        "prior_total_attempts",
    ]
    for index, name in enumerate(feature_names, start=3):
        columns.append(np.array([float(row[index]) for row in events]))
        names.append(name)
    design = np.column_stack(columns)

    rank = int(np.linalg.matrix_rank(design))
    if rank < design.shape[1]:
        # Матрица вырождена (обычно слишком мало наблюдений на число
        # параметров): решение через pinv не идентифицирует эффект, поэтому
        # не считаем β, p и q — иначе получаются «значимые» артефакты.
        result["status"] = "коллинеарность матрицы"
        return result
    beta, _residuals, _rank, _singular = np.linalg.lstsq(
        design, y, rcond=None
    )
    fitted = design @ beta
    residuals = y - fitted
    xtx_inv = np.linalg.pinv(design.T @ design)
    meat = np.zeros((design.shape[1], design.shape[1]))
    for student_id in student_ids:
        mask = np.array([row[0] == student_id for row in events])
        score = design[mask].T @ residuals[mask]
        meat += np.outer(score, score)
    n_obs, n_cols = design.shape
    n_clusters = len(student_ids)
    correction = (n_clusters / max(n_clusters - 1, 1)) * (
        (n_obs - 1) / max(n_obs - n_cols, 1)
    )
    covariance = xtx_inv @ meat @ xtx_inv * correction

    def coefficient(name: str) -> tuple[float, float, float]:
        index = names.index(name)
        value = float(beta[index])
        se = math.sqrt(max(float(covariance[index, index]), 0.0))
        z = value / se if se > 0 else 0.0
        return value, se, _normal_p_two_sided(z)

    beta_a, se_a, p_a = coefficient("prior_a_solved")
    beta_b, _se_b, p_b = coefficient("prior_b_solved")
    beta_total, _se_total, p_total = coefficient("prior_total_solved")
    result.update(
        {
            "beta_a": beta_a,
            "se_a": se_a,
            "z_a": beta_a / se_a if se_a > 0 else 0.0,
            "p_a": p_a,
            "beta_b": beta_b,
            "p_b": p_b,
            "beta_total": beta_total,
            "p_total": p_total,
        }
    )
    return result


def longitudinal_stage(
    data: StudyData,
    active: list[int],
    candidates: list[dict[str, Any]],
    min_obs: int,
    min_students: int,
    progress=None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, pair in enumerate(candidates):
        left, right = pair["skill_a"], pair["skill_b"]
        for skill_a, skill_b in ((left, right), (right, left)):
            outcome = directed_test(
                data,
                active,
                skill_a,
                skill_b,
                min_obs=min_obs,
                min_students=min_students,
            )
            outcome.update(
                {
                    "direction": (
                        f"{skill_a}->{skill_b}"
                    ),
                    "type_a": data.skills[skill_a]["task_type"],
                    "type_b": data.skills[skill_b]["task_type"],
                    "name_a": data.skills[skill_a]["skill_name"],
                    "name_b": data.skills[skill_b]["skill_name"],
                    "pair_partial_r": pair["partial_r"],
                    "pair_raw_r": pair["raw_r"],
                }
            )
            rows.append(outcome)
        if progress is not None and (
            index % 5 == 4 or index == len(candidates) - 1
        ):
            progress(f"Продольная проверка пар: {index + 1} из {len(candidates)}…")
    p_indices = [
        index for index, row in enumerate(rows) if row.get("p_a") is not None
    ]
    q_values = _bh_fdr([rows[index]["p_a"] for index in p_indices])
    for index, q_value in zip(p_indices, q_values):
        rows[index]["q_a"] = q_value
    rows.sort(
        key=lambda row: (
            row.get("p_a") is None,
            row.get("p_a", 1.0),
        )
    )
    return rows


# ---------------------------------------------------------------------------
# Запись результатов
# ---------------------------------------------------------------------------


def write_csv(
    path: Path,
    rows: list[dict[str, Any]],
    fieldnames: list[str],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _long_row_text(row: dict[str, Any]) -> list[str]:
    direction = f"{row['skill_a']} → {row['skill_b']}"
    beta = row.get("beta_a")
    se = row.get("se_a")
    p = row.get("p_a")
    q = row.get("q_a")
    if beta is None:
        return [
            direction,
            f"{row['type_a']}→{row['type_b']}",
            f"{_short(row['name_a'], 30)} → {_short(row['name_b'], 30)}",
            str(row["n_obs"]),
            str(row["n_students"]),
            "—",
            "—",
            "—",
            "—",
        ]
    return [
        direction,
        f"{row['type_a']}→{row['type_b']}",
        f"{_short(row['name_a'], 30)} → {_short(row['name_b'], 30)}",
        str(row["n_obs"]),
        str(row["n_students"]),
        f"{beta * 100:+.2f}",
        f"±{se * 100:.2f}",
        f"{p:.3g}" if p is not None else "—",
        f"{q:.3g}" if q is not None else "—",
    ]


def build_report(
    data: StudyData,
    cross: dict[str, Any],
    reconstruction: dict[str, Any],
    candidates: list[dict[str, Any]],
    longitudinal: list[dict[str, Any]],
    out_dir: Path,
    min_attempts: int,
    min_students: int,
    max_pairs: int,
) -> str:
    stats = cross["stats"]
    pairs = cross["pair_rows"]
    novel = cross["novel_rows"]

    mechanical = sorted(
        [row for row in pairs if row["cooc_overlap"] >= 0.8],
        key=lambda row: row["raw_r"],
        reverse=True,
    )[:8]
    top_candidates = sorted(
        candidates,
        key=lambda row: abs(row["partial_r"] or 0.0),
        reverse=True,
    )[:15]
    valid_long = [row for row in longitudinal if row.get("p_a") is not None]
    top_long = valid_long[:15]
    nominal = [
        row for row in valid_long if row.get("p_a", 1.0) < 0.05
    ]
    fdr_10 = [row for row in valid_long if row.get("q_a", 1.0) < 0.10]
    skipped = [row for row in longitudinal if row.get("p_a") is None]

    lines: list[str] = []
    lines.append("# Перенос микронавыков: разведочный отчёт")
    lines.append("")
    lines.append(f"- Учебный год: **{data.year}**")
    lines.append(f"- База: `{data.db_path}` (только чтение)")
    lines.append(
        "- Дата расчёта: "
        + datetime.now().strftime("%Y-%m-%d %H:%M")
    )
    lines.append(
        f"- Порог активности: ≥{min_attempts} попыток; "
        f"порог включения навыка: ≥{min_students} учеников с ненулевым навыком"
    )
    lines.append("")

    lines.append("## 1. Данные года")
    lines.append("")
    lines.append("| Показатель | Значение |")
    lines.append("|---|---|")
    lines.append(f"| Тестов | {sum(data.tests_count.values())} |")
    lines.append(f"| Учеников с тестами | {len(data.timeline)} |")
    lines.append(f"| Активных учеников | {stats['active_students']} |")
    lines.append(
        f"| Попыток заданий | {sum(data.attempts_total.values())} |"
    )
    solved_all = sum(data.solved_total.values())
    attempts_all = sum(data.attempts_total.values())
    lines.append(
        f"| Доля решённых заданий | "
        f"{(solved_all / attempts_all if attempts_all else 0):.1%} |"
    )
    lines.append(f"| Навыков в справочнике | {len(data.skills)} |")
    lines.append(
        f"| Навыков в `task_skills` / связей | "
        f"{len({s for t in data.task_skills.values() for s in t})} / "
        f"{sum(len(t) for t in data.task_skills.values())} |"
    )
    lines.append(
        f"| Навыков включено в анализ | {stats['included_skills']} |"
    )
    lines.append(
        f"| Медиана тестов / попыток на активного ученика | "
        f"{stats['active_tests_median']:.0f} / "
        f"{stats['active_attempts_median']:.0f} |"
    )
    lines.append(
        f"| Доля ненулевых значений навыков на потолке (1.0) | "
        f"{(stats['ceiling_share'] or 0):.1%} |"
    )
    lines.append("")

    if reconstruction["compared_students"]:
        lines.append("**Сверка восстановления `students.skills` по `test_history`:**")
        lines.append("")
        lines.append(
            f"- сравнено учеников: {reconstruction['compared_students']}, "
            f"из них расхождение >0.05: {reconstruction['mismatched_students']};"
        )
        lines.append(
            f"- совпало точно: "
            f"{(reconstruction['exact_share'] or 0):.1%} значений, "
            f"в пределах 0.05: "
            f"{(reconstruction['close_share'] or 0):.1%}, "
            f"среднее |Δ| = "
            f"{(reconstruction['mean_abs_diff'] or 0):.3f};"
        )
        lines.append(
            f"- только ученики со строкой учебного года {data.year}: "
            f"{reconstruction['same_year_students']} чел., "
            f"расхождение >0.05 у "
            f"{reconstruction['same_year_mismatched']}."
        )
        lines.append(
            "  Часть расхождений — следствие правок/удалений записей истории; "
            "поэтому дальше используется восстановленная по истории траектория."
        )
        lines.append("")

    lines.append("## 2. Кросс-секционный этап")
    lines.append("")
    lines.append(
        "Сырые корреляции — по итоговым значениям навыков активных учеников. "
        "Частичная корреляция — остаток после линейной поправки на общую "
        "долю решённых заданий ученика в этом году. Совместная встречаемость — "
        "доля заданий банка с навыком, которые также содержат второй навык "
        "(нормировка на меньшее множество заданий)."
    )
    lines.append("")
    lines.append(
        f"- Пар навыков: {stats['pairs']}, из них без общих заданий: "
        f"{stats['novel_pairs']}."
    )
    lines.append(
        f"- Сырые r: среднее {_fmt(stats['raw_mean'], 3, True)}, "
        f"медиана {_fmt(stats['raw_median'], 3, True)}, "
        f"|r|>0.5: {stats['raw_gt_05']} пар."
    )
    lines.append(
        f"- Частичные r: среднее {_fmt(stats['partial_mean'], 3, True)}, "
        f"медиана {_fmt(stats['partial_median'], 3, True)}, "
        f"|r|>0.5: {stats['partial_gt_05']} пар."
    )
    lines.append(
        f"- Корреляция «общая доля решённых» и `students.avg`: "
        f"{_fmt(stats['rate_avg_corr'], 3, True)}."
    )
    lines.append("")

    lines.append("### 2.1. Механическая связь (навыки в одних и тех же заданиях)")
    lines.append("")
    lines.append(
        "Такие пары растут вместе просто потому, что решённое задание "
        "поднимает сразу оба навыка."
    )
    lines.append("")
    lines.append("| Пара (тип) | Совместных заданий | Доля | r |")
    lines.append("|---|---:|---:|---:|")
    for row in mechanical:
        lines.append(
            f"| {row['skill_a']}–{row['skill_b']} "
            f"(T{row['type_a']}–T{row['type_b']}): "
            f"{_short(row['name_a'], 28)} ↔ {_short(row['name_b'], 28)} | "
            f"{row['cooc_tasks']} | {row['cooc_overlap']:.0%} | "
            f"{row['raw_r']:+.2f} |"
        )
    lines.append("")

    lines.append("### 2.2. Пары-кандидаты без совместных заданий")
    lines.append("")
    lines.append(
        "Пары, у которых `cooc_tasks = 0`, отсортированы по |частичной r|. "
        "Это только гипотезы для продольной проверки: часть корреляции может "
        "отражать общую подготовленность, потолок 1.0 и отбор заданий."
    )
    lines.append("")
    lines.append("| Пара | Типы | r | частичная r | r по avg |")
    lines.append("|---|---|---:|---:|---:|")
    for row in top_candidates:
        lines.append(
            f"| {row['skill_a']}–{row['skill_b']}: "
            f"{_short(row['name_a'], 30)} ↔ {_short(row['name_b'], 30)} | "
            f"T{row['type_a']}–T{row['type_b']} | "
            f"{row['raw_r']:+.2f} | {row['partial_r']:+.2f} | "
            f"{_fmt(row.get('partial_r_avg'), 2, True)} |"
        )
    lines.append("")

    lines.append("## 3. Продольная проверка пар-кандидатов")
    lines.append("")
    lines.append(
        f"Для каждой из {len(candidates)} пар-кандидатов (лимит {max_pairs}) "
        "проверены оба направления A → B и B → A. Модель: "
        "линейная вероятность решения задания на B (без A) "
        "= фиксированные эффекты ученика + фиксированные эффекты задания + "
        "β·(число ранее решённых заданий на A без B) + контроль числа попыток "
        "на A, решённых/попыток на B и общего числа решённых/попыток. "
        "Ошибки кластеризованы по ученику. β>0 означает, что при прочих "
        "равных больше сформированный A связан с более высоким шансом решить "
        "задание на B."
    )
    lines.append("")
    lines.append(
        f"- Проверено направлений: {len(longitudinal)}; "
        f"модель оценена: {len(valid_long)}; пропущено: {len(skipped)}."
    )
    lines.append(
        f"- Номинально p<0.05: {len(nominal)}; q<0.10 (BH FDR): {len(fdr_10)}. "
        f"При {len(valid_long)} проверках примерно "
        f"{0.05 * len(valid_long):.1f} ложных срабатываний на уровне p<0.05 "
        "ожидаемы случайно."
    )
    if valid_long:
        best = valid_long[0]
        if best.get("p_a") is not None and best["p_a"] < 0.05:
            lines.append(
                f"- Лучшее номинальное направление "
                f"({best['skill_a']} → {best['skill_b']}) имеет "
                f"β={best['beta_a'] * 100:+.2f} п.п. и p={best['p_a']:.3g}, "
                f"но после поправки на множественные сравнения q="
                f"{best.get('q_a', 1.0):.3g}; уверенного переноса среди "
                "лидеров кросс-секции не видно."
            )
    lines.append("")

    lines.append("### 3.1. Топ оценённых направлений (по p)")
    lines.append("")
    lines.append(
        "| Направление | Типы | Навыки | n | учеников | β, п.п. за задание A | SE | p | q |"
    )
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for row in top_long:
        cells = _long_row_text(row)
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    if not top_long:
        lines.append("Оценённых моделей нет.")
        lines.append("")

    lines.append("### 3.2. Как закончились лидеры кросс-секции")
    lines.append("")
    lines.append(
        "Для наглядности — результаты обоих направлений для топ-5 пар "
        "по частичной корреляции:"
    )
    lines.append("")
    lines.append(
        "| Направление | n | учеников | β, п.п. | p | q | статус |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---|")
    leader_pairs = [
        (row["skill_a"], row["skill_b"]) for row in top_candidates[:5]
    ]
    for left, right in leader_pairs:
        for skill_a, skill_b in ((left, right), (right, left)):
            for row in longitudinal:
                if row["skill_a"] == skill_a and row["skill_b"] == skill_b:
                    beta = row.get("beta_a")
                    lines.append(
                        f"| {skill_a} → {skill_b}: "
                        f"{_short(row['name_a'], 22)} → "
                        f"{_short(row['name_b'], 22)} | "
                        f"{row['n_obs']} | {row['n_students']} | "
                        f"{(f'{beta * 100:+.2f}' if beta is not None else '—')} | "
                        f"{_fmt(row.get('p_a'), 3) if row.get('p_a') is not None else '—'} | "
                        f"{_fmt(row.get('q_a'), 3) if row.get('q_a') is not None else '—'} | "
                        f"{row['status']} |"
                    )
                    break
    lines.append("")
    if skipped:
        lines.append("Пропущенные направления (первые 10):")
        lines.append("")
        for row in skipped[:10]:
            lines.append(
                f"- {row['skill_a']} → {row['skill_b']}: "
                f"{row['status']} (n={row['n_obs']}, "
                f"учеников={row['n_students']})"
            )
        lines.append("")

    lines.append("## 4. Ограничения и следующий шаг")
    lines.append("")
    lines.append(
        "- Это разведочный анализ: p и q — ориентиры для отбора гипотез, "
        "а не подтверждение причинного влияния."
    )
    lines.append(
        "- `skills` — детерминированный счётчик решённых заданий; "
        "совместные задания и общий рост автоматически создают корреляции."
    )
    lines.append(
        "- Адаптивный подбор заданий зависит от текущих навыков, поэтому "
        "оценки продольной модели могут быть смещены отбором; фиксированные "
        "эффекты задания и ученика сглаживают, но не убирают это полностью."
    )
    lines.append(
        "- Для подтверждения стоит заранее зафиксировать 2–3 пары и проверить "
        "их на 2026–2027 (или на отложенной части 2025–2026), а также "
        "добавить в логирование снимки навыков до/после теста и параметры "
        "адаптивного выбора."
    )
    lines.append("")
    lines.append("## Файлы")
    lines.append("")
    try:
        shown_dir = out_dir.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        shown_dir = str(out_dir)
    lines.append(f"- `{shown_dir}/pairs_cross_section.csv` — все пары навыков")
    lines.append(f"- `{shown_dir}/longitudinal.csv` — продольные модели")
    lines.append(f"- `{shown_dir}/task_type_correlations.csv` — типы заданий")
    lines.append(f"- `{shown_dir}/skill_stats.csv` — сводка по навыкам")
    lines.append(f"- `{shown_dir}/summary.json` — машинная сводка")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Сводка, полный расчёт и запись артефактов
# ---------------------------------------------------------------------------


def build_summary(
    data: StudyData,
    cross: dict[str, Any],
    reconstruction: dict[str, Any],
    candidates: list[dict[str, Any]],
    longitudinal: list[dict[str, Any]],
    *,
    year: str,
    db_path: Path,
    min_attempts: int,
    min_students: int,
    max_pairs: int,
) -> dict[str, Any]:
    """Машинная сводка расчёта (она же ``summary.json``)."""
    return {
        "year": year,
        "db": str(db_path),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "min_attempts": min_attempts,
        "min_students": min_students,
        "max_pairs": max_pairs,
        "reconstruction": reconstruction,
        "stats": cross["stats"],
        "candidates": len(candidates),
        "longitudinal_total": len(longitudinal),
        "longitudinal_valid": sum(
            1 for row in longitudinal if row.get("p_a") is not None
        ),
        "longitudinal_p_lt_005": sum(
            1
            for row in longitudinal
            if row.get("p_a") is not None and row["p_a"] < 0.05
        ),
        "longitudinal_q_lt_010": sum(
            1
            for row in longitudinal
            if row.get("q_a") is not None and row["q_a"] < 0.10
        ),
    }


def run_analysis(
    db_path: Path | str,
    year: str,
    *,
    min_attempts: int = DEFAULT_MIN_ATTEMPTS,
    min_students: int = DEFAULT_MIN_STUDENTS,
    max_pairs: int = DEFAULT_MAX_PAIRS,
    min_obs: int = DEFAULT_MIN_OBS,
    min_model_students: int = DEFAULT_MIN_MODEL_STUDENTS,
    progress=None,
) -> dict[str, Any]:
    """Полный расчёт для одного учебного года.

    Возвращает словарь с ``data``, ``reconstruction``, ``cross``,
    ``candidates``, ``longitudinal``, ``summary`` и параметрами расчёта.
    База только читается; результат можно передавать в :func:`write_artifacts`.
    """
    path = Path(db_path)
    if progress is not None:
        progress("Загрузка истории тестов…")
    data = load_study_data(path, year)
    if not data.timeline:
        raise ValueError(f"Нет записей test_history за {year}")
    if progress is not None:
        progress("Сверка восстановления навыков…")
    reconstruction = reconstruction_check(data)
    if progress is not None:
        progress("Кросс-секционный анализ пар навыков…")
    cross = cross_section(data, min_attempts, min_students)
    candidates = sorted(
        cross["novel_rows"],
        key=lambda row: abs(row["partial_r"] or 0.0),
        reverse=True,
    )[:max_pairs]
    if progress is not None:
        if candidates:
            progress(f"Продольная проверка пар: 0 из {len(candidates)}…")
        else:
            progress("Продольная проверка пар…")
    longitudinal = longitudinal_stage(
        data,
        cross["active"],
        candidates,
        min_obs=min_obs,
        min_students=min_model_students,
        progress=progress,
    )
    summary = build_summary(
        data,
        cross,
        reconstruction,
        candidates,
        longitudinal,
        year=year,
        db_path=path,
        min_attempts=min_attempts,
        min_students=min_students,
        max_pairs=max_pairs,
    )
    return {
        "year": year,
        "db_path": path,
        "data": data,
        "reconstruction": reconstruction,
        "cross": cross,
        "candidates": candidates,
        "longitudinal": longitudinal,
        "summary": summary,
        "params": {
            "min_attempts": min_attempts,
            "min_students": min_students,
            "max_pairs": max_pairs,
            "min_obs": min_obs,
            "min_model_students": min_model_students,
        },
    }


def write_artifacts(result: dict[str, Any], out_dir: Path | str) -> Path:
    """Записывает CSV, ``report.md`` и ``summary.json`` в ``out_dir``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    data = result["data"]
    cross = result["cross"]
    candidates = result["candidates"]
    longitudinal = result["longitudinal"]
    reconstruction = result["reconstruction"]
    params = result["params"]

    pair_fields = [
        "skill_a",
        "skill_b",
        "type_a",
        "type_b",
        "name_a",
        "name_b",
        "n_students_a",
        "n_students_b",
        "cooc_tasks",
        "cooc_overlap",
        "cooc_jaccard",
        "raw_r",
        "partial_r",
        "partial_r_avg",
        "p_raw",
        "novel_pair",
    ]
    write_csv(out / "pairs_cross_section.csv", cross["pair_rows"], pair_fields)
    write_csv(
        out / "task_type_correlations.csv",
        cross["type_rows"],
        [
            "type_a",
            "type_b",
            "n_skills_a",
            "n_skills_b",
            "raw_r",
            "partial_r",
            "partial_r_avg",
        ],
    )
    write_csv(
        out / "skill_stats.csv",
        cross["skill_rows"],
        [
            "skill_id",
            "task_type",
            "name",
            "priority",
            "included",
            "tasks_in_bank",
            "year_attempts",
            "year_solved_rate",
            "active_students_nonzero",
            "mean_mastery_final",
        ],
    )
    write_csv(
        out / "longitudinal.csv",
        longitudinal,
        [
            "skill_a",
            "skill_b",
            "direction",
            "type_a",
            "type_b",
            "name_a",
            "name_b",
            "pair_partial_r",
            "pair_raw_r",
            "n_obs",
            "n_students",
            "n_tasks",
            "solved_rate",
            "students_with_variation",
            "status",
            "beta_a",
            "se_a",
            "z_a",
            "p_a",
            "q_a",
            "beta_b",
            "p_b",
            "beta_total",
            "p_total",
        ],
    )
    report = build_report(
        data,
        cross,
        reconstruction,
        candidates,
        longitudinal,
        out,
        params["min_attempts"],
        params["min_students"],
        params["max_pairs"],
    )
    (out / "report.md").write_text(report, encoding="utf-8")
    (out / "summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return out


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Разведочное исследование переноса микронавыков"
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--year", default="2025-2026")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Папка результатов (по умолчанию output/skill_transfer/<year>)",
    )
    parser.add_argument("--min-attempts", type=int, default=5)
    parser.add_argument("--min-students", type=int, default=20)
    parser.add_argument("--max-pairs", type=int, default=40)
    parser.add_argument("--min-obs", type=int, default=60)
    parser.add_argument("--min-model-students", type=int, default=10)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.db.is_file():
        print(f"База не найдена: {args.db}", file=sys.stderr)
        return 1
    out_dir = args.out or (ROOT / "output" / "skill_transfer" / args.year)

    try:
        result = run_analysis(
            args.db,
            args.year,
            min_attempts=args.min_attempts,
            min_students=args.min_students,
            max_pairs=args.max_pairs,
            min_obs=args.min_obs,
            min_model_students=args.min_model_students,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    write_artifacts(result, out_dir)

    data = result["data"]
    cross = result["cross"]
    longitudinal = result["longitudinal"]
    print(f"Готово: {out_dir}")
    print(
        f"Тестов: {sum(data.tests_count.values())}, "
        f"учеников: {len(data.timeline)}, "
        f"активных: {cross['stats']['active_students']}, "
        f"навыков в анализе: {cross['stats']['included_skills']}"
    )
    print(
        f"Пар: {cross['stats']['pairs']}, новых: {cross['stats']['novel_pairs']}, "
        f"кандидатов: {len(result['candidates'])}, "
        f"продольных моделей: {len(longitudinal)}"
    )
    print(f"Отчёт: {out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
