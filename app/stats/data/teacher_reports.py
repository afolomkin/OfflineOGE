"""Данные для разделов «Учителю»: прогресс класса, анализ ошибок,
утомляемость и паттерны решений.

Каждая функция повторяет выборку соответствующей legacy-панели из
``app/stats/``. Общая идея: из записей test_history собирается матрица
ученик × навык (связь заданий и навыков — таблица ``task_skills``).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import pdist

from app.core import test_history_repo
from app.core.db_pool import SCREEN_TIMEOUT, read_connection
from app.core.skill_rules import (
    skill_step,
    task_number as slot_task_number,
    theory_used as slot_theory_used,
)
from app.core.subject_profile import current_profile

PRIO_ORDER = {"высокий": 0, "высок": 0, "средний": 1, "сред": 1, "низкий": 2, "низк": 2}


def _load_skill_maps(db_path: str) -> tuple[dict[str, str], dict[str, list[str]]] | None:
    """(skill_id → имя) и (task_id → [skill_id]); None, если навыков нет."""
    # Карты навыков для отчёта: короткий экранный таймаут.
    with read_connection(db_path, timeout=SCREEN_TIMEOUT) as conn:
        if conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0] == 0:
            return None
        skills = {
            str(r[0]): str(r[1])
            for r in conn.execute("SELECT skill_id, skill_name FROM skills").fetchall()
        }
        task_skills: dict[str, list[str]] = defaultdict(list)
        for task_id, skill_id in conn.execute(
            "SELECT task_id, skill_id FROM task_skills"
        ).fetchall():
            task_skills[str(task_id)].append(str(skill_id))
    return skills, task_skills


# --------------------------------------------------------------------- #
# Прогресс класса (teacher_report.py)
# --------------------------------------------------------------------- #

@dataclass(frozen=True)
class WeeklyProgress:
    """Понедельная динамика сформированности навыков класса."""

    matrices: list[np.ndarray]
    students: list[str]
    skill_ids: list[str]
    skill_names: list[str]
    week_labels: list[str]
    students_per_week: list[int]
    improved_counts: list[int]


def load_weekly_progress(
    db_path: str,
    klass: str,
    date_from: str | None = None,
    date_to: str | None = None,
    *,
    academic_year: str | None = None,
) -> tuple[WeeklyProgress | None, str | None]:
    """Возвращает (данные, None) или (None, сообщение об ошибке)."""
    maps = _load_skill_maps(db_path)
    if maps is None:
        return None, "Нет навыков в базе"
    all_skills, task_skills_map = maps

    records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from,
            date_to=date_to,
            academic_year=academic_year or None,
        )
    )
    if not records:
        return None, "Нет записей тестов для этого класса за выбранный период"

    progression: dict[str, dict] = defaultdict(
        lambda: {"skills": {}, "timeline": []}
    )
    for record in records:
        fio = f"{record.get('lname', '')} {record.get('fname', '')}"
        parsed = _parse_date(record.get("test_date"))
        if parsed is None:
            continue
        iso = parsed.isocalendar()
        week_key = (iso[0], iso[1])

        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        state = progression[fio]
        for pos, task in tasks.items():
            if not isinstance(task, dict) or task.get("is_solved", 0) != 1:
                continue
            number = slot_task_number(pos, task)
            if number is None:
                continue
            image = task.get("image", "")
            task_id = f"{number}/{image}"
            delta = skill_step(slot_theory_used(task))
            for skill_id in task_skills_map.get(task_id, []):
                current = float(state["skills"].get(skill_id, 0.0))
                state["skills"][skill_id] = round(min(1.0, current + delta), 2)
        state["timeline"].append((week_key, dict(state["skills"])))

    all_weeks = sorted({w for sp in progression.values() for w, _ in sp["timeline"]})
    if not all_weeks:
        return None, "Нет временных меток"

    students = sorted(progression.keys())
    skill_ids_sorted = sorted(all_skills.keys(), key=_skill_sort_key)
    skill_ids_sorted.sort(key=lambda sid: (0, sid))

    weekly = []
    for week in all_weeks:
        matrix = np.full((len(students), len(skill_ids_sorted)), np.nan)
        for i, fio in enumerate(students):
            latest: dict = {}
            for w, snapshot in progression[fio]["timeline"]:
                if w <= week:
                    latest = snapshot
                else:
                    break
            for j, skill_id in enumerate(skill_ids_sorted):
                if skill_id in latest:
                    matrix[i, j] = latest[skill_id]
        weekly.append(matrix)

    # Оставляем только навыки, которые реально менялись.
    kept = []
    for j, skill_id in enumerate(skill_ids_sorted):
        values = np.concatenate([m[:, j] for m in weekly])
        values = values[~np.isnan(values)]
        if len(values) == 0 or values.max() - values.min() < 0.001:
            continue
        kept.append(j)
    if not kept:
        return None, "Нет изменяющихся навыков"

    skill_ids = [skill_ids_sorted[j] for j in kept]
    skill_names = [all_skills[sid] for sid in skill_ids]
    matrices = [m[:, kept] for m in weekly]

    students_per_week = []
    improved = []
    for week_idx, matrix in enumerate(matrices):
        students_per_week.append(int(np.sum(np.any(~np.isnan(matrix), axis=1))))
        if week_idx > 0:
            diff = np.nan_to_num(matrix, 0) - np.nan_to_num(matrices[week_idx - 1], 0)
            improved.append(int(np.sum(diff > 0.001)))
        else:
            improved.append(0)

    labels = []
    for year, week_num in all_weeks:
        monday = datetime.fromisocalendar(year, week_num, 1)
        sunday = datetime.fromisocalendar(year, week_num, 7)
        labels.append(f"{monday.strftime('%d.%m')}–{sunday.strftime('%d.%m')}")

    return (
        WeeklyProgress(
            matrices=matrices,
            students=students,
            skill_ids=skill_ids,
            skill_names=skill_names,
            week_labels=labels,
            students_per_week=students_per_week,
            improved_counts=improved,
        ),
        None,
    )


# --------------------------------------------------------------------- #
# Анализ ошибок (error_analysis.py)
# --------------------------------------------------------------------- #

@dataclass(frozen=True)
class ErrorCluster:
    """Группа учеников со схожими проблемными навыками."""

    id: int
    students: list[str]
    avg_error: float
    problem_skills: list[tuple[str, float, str]]


@dataclass(frozen=True)
class ErrorAnalysisData:
    matrix: np.ndarray
    students: list[str]
    skill_ids: list[str]
    skill_names: list[str]


def load_error_matrix(
    db_path: str,
    klass: str,
    date_from: str | None = None,
    date_to: str | None = None,
    *,
    academic_year: str | None = None,
) -> tuple[ErrorAnalysisData | None, str | None]:
    """Матрица «ученик × навык» с долей ошибок (попыток >= 3)."""
    maps = _load_skill_maps(db_path)
    if maps is None:
        return None, "Нет навыков в базе"
    all_skills, task_skills_map = maps

    records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from,
            date_to=date_to,
            academic_year=academic_year or None,
        )
    )
    if not records:
        return None, "Нет записей тестов для этого класса"

    attempts: dict[str, dict[str, int]] = defaultdict(dict)
    errors: dict[str, dict[str, int]] = defaultdict(dict)
    for record in records:
        fio = f"{record.get('lname', '')} {record.get('fname', '')}"
        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        for pos, task in tasks.items():
            if not isinstance(task, dict):
                continue
            number = slot_task_number(pos, task)
            if number is None:
                continue
            image = task.get("image", "")
            is_solved = task.get("is_solved", 0)
            task_id = f"{number}/{image}"
            for skill_id in task_skills_map.get(task_id, []):
                attempts[fio][skill_id] = attempts[fio].get(skill_id, 0) + 1
                if is_solved != 1:
                    errors[fio][skill_id] = errors[fio].get(skill_id, 0) + 1

    if not attempts:
        return None, "Нет данных о навыках"

    students = sorted(attempts.keys())
    skill_ids = sorted(all_skills.keys(), key=lambda s: int(s) if s.isdigit() else 0)

    matrix = np.full((len(students), len(skill_ids)), np.nan)
    for i, fio in enumerate(students):
        for j, skill_id in enumerate(skill_ids):
            if attempts[fio].get(skill_id, 0) >= 3:
                matrix[i, j] = errors[fio].get(skill_id, 0) / attempts[fio][skill_id]

    kept = []
    for j in range(len(skill_ids)):
        valid = matrix[:, j][~np.isnan(matrix[:, j])]
        if len(valid) < 2 or np.var(valid) < 0.005:
            continue
        kept.append(j)
    if not kept:
        return None, "Недостаточно вариативности в данных для кластеризации"

    filtered = matrix[:, kept].copy()
    col_means = np.nanmean(filtered, axis=0)
    nan_rows, nan_cols = np.where(np.isnan(filtered))
    filtered[nan_rows, nan_cols] = col_means[nan_cols]

    return (
        ErrorAnalysisData(
            matrix=filtered,
            students=students,
            skill_ids=[skill_ids[j] for j in kept],
            skill_names=[all_skills[skill_ids[j]] for j in kept],
        ),
        None,
    )


def cluster_students(data: ErrorAnalysisData) -> list[int]:
    """Иерархическая кластеризация методом Уорда (как в legacy)."""
    matrix = data.matrix
    n = matrix.shape[0]
    if n <= 2:
        return [0] * n
    try:
        dist = pdist(matrix, metric="euclidean")
        z = linkage(dist, method="ward")
        max_clusters = min(6, n // 2 + 1)
        if max_clusters < 2:
            return [0] * n
        last = z[-max_clusters + 1, 2] if max_clusters > 1 else z[-1, 2]
        labels = fcluster(z, t=last + 0.001, criterion="distance")
        if len(set(labels)) < 2:
            labels = fcluster(z, t=max_clusters, criterion="maxclust")
        return [int(x) - 1 for x in labels]
    except Exception:
        return [0] * n


def describe_clusters(
    data: ErrorAnalysisData, labels: list[int]
) -> list[ErrorCluster]:
    clusters: list[ErrorCluster] = []
    for cid in range(max(labels) + 1):
        indices = [i for i, label in enumerate(labels) if label == cid]
        if not indices:
            continue
        sub = data.matrix[indices, :]
        avg = np.mean(sub, axis=0)
        rates = sorted(
            zip(data.skill_names, avg, data.skill_ids), key=lambda item: -item[1]
        )
        problems = [(name, float(rate), sid) for name, rate, sid in rates if rate > 0.2]
        clusters.append(
            ErrorCluster(
                id=cid,
                students=[data.students[i] for i in indices],
                avg_error=float(np.mean(avg)),
                problem_skills=problems[:5],
            )
        )
    clusters.sort(key=lambda c: -c.avg_error)
    return [
        ErrorCluster(
            id=index,
            students=cluster.students,
            avg_error=cluster.avg_error,
            problem_skills=cluster.problem_skills,
        )
        for index, cluster in enumerate(clusters)
    ]


# --------------------------------------------------------------------- #
# Анализ утомляемости (fatigue_analysis.py)
# --------------------------------------------------------------------- #

@dataclass(frozen=True)
class FatiguePoint:
    record_date: date
    duration_minutes: float | None
    errors: int
    grade: int


def load_fatigue_data(
    db_path: str,
    klass: str,
    date_from: date,
    date_to: date,
    selected_students: set[str] | None = None,
    *,
    academic_year: str | None = None,
) -> tuple[dict[str, list[FatiguePoint]] | None, str | None]:
    """По ученику — хронология тестов (>= 2 записей)."""
    records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from.isoformat(),
            date_to=date_to.isoformat(),
            academic_year=academic_year or None,
        )
    )
    if not records:
        return None, "Нет записей за выбранный период"

    by_student: dict[str, list[FatiguePoint]] = defaultdict(list)
    for record in records:
        fio = f"{record.get('lname', '')} {record.get('fname', '')}"
        if selected_students is not None and fio not in selected_students:
            continue
        parsed = _parse_date(record.get("test_date"))
        if parsed is None:
            continue
        duration = _parse_duration(record.get("duration", ""))
        total = int(record.get("total_score", 0) or 0)
        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        task_count = len(tasks) or current_profile().task_count
        by_student[fio].append(
            FatiguePoint(
                record_date=parsed,
                duration_minutes=duration,
                errors=max(0, task_count - total),
                grade=int(record.get("grade", 0) or 0),
            )
        )

    result = {}
    for fio, points in by_student.items():
        points.sort(key=lambda point: point.record_date)
        if len(points) >= 2:
            result[fio] = points
    if not result:
        return None, "У каждого ученика меньше 2 тестов — недостаточно данных"
    return result, None


def _parse_duration(duration_str) -> float | None:
    if not duration_str:
        return None
    parts = str(duration_str).split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) + int(parts[1]) / 60
    except (ValueError, TypeError):
        pass
    return None


# --------------------------------------------------------------------- #
# Паттерны решений (pattern_analysis.py)
# --------------------------------------------------------------------- #

@dataclass(frozen=True)
class PatternIssue:
    type: str  # recurring_error | too_fast | too_slow
    pos: str
    detail: str


@dataclass(frozen=True)
class PatternResult:
    fio: str
    issues: list[PatternIssue]
    severity: int
    error_rates: dict[str, float]


def load_pattern_data(
    db_path: str,
    klass: str,
    date_from: str | None = None,
    date_to: str | None = None,
    *,
    academic_year: str | None = None,
) -> tuple[dict | None, str | None]:
    """Повторяющиеся ошибки, слишком быстрые/долгие решения."""
    records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from,
            date_to=date_to,
            academic_year=academic_year or None,
        )
    )
    if not records:
        return None, "Нет записей за выбранный период"

    attempts: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    times: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    pool: dict[str, list[float]] = defaultdict(list)

    for record in records:
        fio = f"{record.get('lname', '')} {record.get('fname', '')}"
        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        for pos, task in tasks.items():
            if not isinstance(task, dict):
                continue
            number = slot_task_number(pos, task)
            if number is None:
                continue
            pos = str(number)
            attempts[fio][pos].append(1 if task.get("is_solved", 0) == 1 else 0)
            time_value = _parse_task_time(task.get("time", ""))
            # Пустое или мусорное время парсер отдаёт как 0.0 — такие
            # записи в статистику не попадают, иначе они выглядели бы
            # как мгновенные решения.
            if time_value > 0:
                times[fio][pos].append(time_value)
                pool[pos].append(time_value)

    avg_time = {pos: float(np.mean(arr)) for pos, arr in pool.items()}
    std_time = {
        pos: float(np.std(arr)) if len(arr) > 1 else 0.0 for pos, arr in pool.items()
    }

    results: list[PatternResult] = []
    for fio in sorted(attempts.keys()):
        issues: list[PatternIssue] = []
        error_rates: dict[str, float] = {}
        positions = {str(i) for i in current_profile().task_numbers()}
        positions.update(attempts[fio])
        for pos in sorted(positions, key=lambda value: int(value) if value.isdigit() else 0):
            student_attempts = attempts[fio].get(pos, [])
            student_times = times[fio].get(pos, [])
            error_rates[pos] = (
                1 - sum(student_attempts) / len(student_attempts)
                if student_attempts
                else 0.0
            )

            if len(student_attempts) >= 2:
                solved = sum(student_attempts)
                error_rate = 1 - solved / len(student_attempts)
                if error_rate >= 0.6 and solved <= 1:
                    issues.append(
                        PatternIssue(
                            type="recurring_error",
                            pos=pos,
                            detail=(
                                f"Задание {pos}: ошибка в {error_rate * 100:.0f}% "
                                f"попыток ({solved}/{len(student_attempts)} решено)"
                            ),
                        )
                    )

            if len(student_times) >= 2 and pos in avg_time:
                avg_t = avg_time[pos]
                std_t = std_time[pos]
                for value in student_times:
                    if value <= 0.1:
                        issues.append(
                            PatternIssue(
                                type="too_fast",
                                pos=pos,
                                detail=f"Задание {pos}: подозрительно быстро ({value:.1f} мин)",
                            )
                        )
                        break
                    if std_t > 0.3 and value > avg_t + 2 * std_t:
                        issues.append(
                            PatternIssue(
                                type="too_slow",
                                pos=pos,
                                detail=(
                                    f"Задание {pos}: слишком долго ({value:.1f} мин "
                                    f"при среднем {avg_t:.1f}±{std_t:.1f})"
                                ),
                            )
                        )
                        break
                    if std_t > 0.3 and value < avg_t - 1.5 * std_t and value > 0.1:
                        issues.append(
                            PatternIssue(
                                type="too_fast",
                                pos=pos,
                                detail=(
                                    f"Задание {pos}: аномально быстро ({value:.1f} мин "
                                    f"при среднем {avg_t:.1f}±{std_t:.1f})"
                                ),
                            )
                        )
                        break

        severity = sum(
            3 if issue.type == "recurring_error" else 1 if issue.type == "too_fast" else 2
            for issue in issues
        )
        results.append(PatternResult(fio=fio, issues=issues, severity=severity, error_rates=error_rates))

    results.sort(key=lambda r: -r.severity)
    return {"results": results, "total_students": len(attempts)}, None


def _parse_task_time(time_str) -> float:
    """Время решения задания в минутах.

    В базе время хранится как ``MM.SS``: «1.59» — это 1 мин 59 с, а не
    1.59 минуты (расхождение почти в четверть). Записи без точки —
    десятичные минуты от старых версий.
    """
    if not time_str:
        return 0.0
    text = str(time_str).strip().replace(",", ".")
    if not text:
        return 0.0
    if "." in text:
        minutes, _, seconds = text.partition(".")
        try:
            return float(minutes) + float(seconds or 0) / 60
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _parse_date(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _skill_sort_key(skill_id: str):
    return int(skill_id) if skill_id.isdigit() else 0


__all__ = [
    "ErrorAnalysisData",
    "ErrorCluster",
    "FatiguePoint",
    "PatternIssue",
    "PatternResult",
    "WeeklyProgress",
    "cluster_students",
    "describe_clusters",
    "load_error_matrix",
    "load_fatigue_data",
    "load_pattern_data",
    "load_weekly_progress",
]
