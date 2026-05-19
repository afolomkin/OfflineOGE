"""Сбор статистики для главного окна Flet.

Все функции UI-нейтральны. Используют SQL-агрегаты для test_history
(без загрузки всех записей) и data_cache для students (малая таблица).
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fapp.services import data_cache


# --------------------------------------------------------------------- helpers

def _db_path(filepath: str) -> str:
    return os.path.join(filepath, "database.db") if filepath else ""


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except Exception:
        return None


def _fmt_date(d: date) -> str:
    return d.strftime("%Y-%m-%d")


# --------------------------------------------------------------- ax1: solutions

def gather_solutions_statistics(
    base_path: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[int], list[float]]:
    """Возвращает (номера заданий 1..10, % решённых) за интервал."""
    solved_count = [0] * 10
    total_count = [0] * 10

    db = _db_path(base_path)
    if not db or not os.path.exists(db):
        return list(range(1, 11)), [0.0] * 10

    from app.core.test_history_repo import iter_records
    try:
        df = _fmt_date(date_from) if date_from else None
        dt = _fmt_date(date_to) if date_to else None
        for rec in iter_records(db, date_from=df, date_to=dt):
            tasks = rec.get("tasks") or {}
            for i in range(1, 11):
                slot = tasks.get(str(i)) or tasks.get(i) or {}
                if not isinstance(slot, dict):
                    continue
                val = slot.get("is_solved")
                if val is None:
                    continue
                try:
                    v = 1 if int(val) == 1 else 0
                    total_count[i - 1] += 1
                    if v == 1:
                        solved_count[i - 1] += 1
                except (TypeError, ValueError):
                    pass
    except Exception:
        pass

    percentages = [
        round((solved_count[i] / total_count[i]) * 100, 1) if total_count[i] > 0 else 0.0
        for i in range(10)
    ]
    return list(range(1, 11)), percentages


def gather_default_periods() -> tuple[date, date, date, date]:
    today = datetime.now().date()
    start_60 = today - timedelta(days=60)
    start_30 = today - timedelta(days=30)
    return start_60, start_30, start_30, today


# --------------------------------------------------------------- info banner

@dataclass(frozen=True)
class TopBarStats:
    task_count: int
    top_student_name: str
    top_student_tests: int
    total_tests: int


def compute_top_bar_stats(filepath: str) -> TopBarStats:
    """Считает четыре числа для info-полоски через SQL-агрегаты (без JSON)."""
    task_count = 0
    total_tests = 0
    top_student_name = "Нет данных"
    top_student_tests = 0

    db = _db_path(filepath)
    if not db or not os.path.exists(db):
        return TopBarStats(0, "Нет данных", 0, 0)

    try:
        conn = sqlite3.connect(db)
        try:
            task_count = max(0, int(
                conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            ))
            total_tests = int(
                conn.execute("SELECT COUNT(*) FROM test_history").fetchone()[0]
            )
            row = conn.execute("""
                SELECT TRIM(COALESCE(s.lname,'') || ' ' || COALESCE(s.fname,'')),
                       COUNT(*) as cnt
                FROM test_history th
                LEFT JOIN students s ON s.id = th.student_id
                WHERE s.lname IS NOT NULL AND s.lname != ''
                GROUP BY th.student_id
                ORDER BY cnt DESC
                LIMIT 1
            """).fetchone()
            if row and row[0]:
                top_student_name = row[0]
                top_student_tests = int(row[1])
        finally:
            conn.close()
    except Exception:
        pass

    return TopBarStats(task_count, top_student_name, top_student_tests, total_tests)

# ----------------------------------------------------- students for ax2/ax5

@dataclass(frozen=True)
class StudentSnapshot:
    name: str
    klass: str
    avg: float
    count: int
    level: int
    score: float


def _test_counts_for_period(filepath: str, date_from: date | None, date_to: date | None) -> dict[int, int]:
    """Словарь {student_id: count} за период через SQL."""
    db = _db_path(filepath)
    if not db or not os.path.exists(db):
        return {}
    clauses = ["1=1"]
    params: list[str] = []
    if date_from:
        clauses.append("th.test_date >= ?")
        params.append(_fmt_date(date_from))
    if date_to:
        clauses.append("th.test_date <= ?")
        params.append(_fmt_date(date_to))
    sql = f"""
        SELECT th.student_id, COUNT(*) as cnt
        FROM test_history th
        WHERE {' AND '.join(clauses)}
        GROUP BY th.student_id
    """
    try:
        conn = sqlite3.connect(db)
        try:
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()
    except Exception:
        return {}
    return {int(r[0]): int(r[1]) for r in rows}


def _build_student_snapshots(
    filepath: str,
    date_from: date | None,
    date_to: date | None,
) -> list[StudentSnapshot]:
    """Строит ``StudentSnapshot`` через SQL COUNT + кэш students."""
    students = data_cache.get_students(filepath)
    if not students:
        return []

    test_counts = _test_counts_for_period(filepath, date_from, date_to)

    raw: list[dict] = []
    for s in students:
        cnt = test_counts.get(s.id, 0)
        short_name = f"{s.lname} {s.fname}".strip()
        raw.append({
            "name": short_name,
            "klass": s.klass,
            "avg": s.avg,
            "count": cnt,
            "level": s.level,
        })

    if not raw:
        return []

    max_level = max((s["level"] for s in raw), default=2)
    max_count = max((s["count"] for s in raw), default=1)
    max_avg = max((s["avg"] for s in raw), default=5.0)

    snapshots = []
    for s in raw:
        level_norm = s["level"] / max_level if max_level > 0 else 0.0
        count_norm = s["count"] / max_count if max_count > 0 else 0.0
        avg_norm = s["avg"] / max_avg if max_avg > 0 else 0.0
        score = level_norm * 0.5 + count_norm * 0.25 + avg_norm * 0.25
        snapshots.append(StudentSnapshot(
            name=s["name"],
            klass=s["klass"],
            avg=round(s["avg"], 2),
            count=s["count"],
            level=s["level"],
            score=round(score, 4),
        ))
    return snapshots


# ax2 -----------------------------------------------------------------------

def gather_top_students_by_rating(
    filepath: str,
    date_from: date | None = None,
    date_to: date | None = None,
    *,
    top_n: int = 5,
) -> list[StudentSnapshot]:
    snapshots = _build_student_snapshots(filepath, date_from, date_to)
    snapshots.sort(key=lambda s: s.score, reverse=True)
    return snapshots[:top_n]


# ax5 -----------------------------------------------------------------------

def gather_top_students_by_avg(
    filepath: str,
    date_from: date | None = None,
    date_to: date | None = None,
    *,
    top_n: int = 5,
) -> list[StudentSnapshot]:
    snapshots = _build_student_snapshots(filepath, date_from, date_to)
    snapshots.sort(key=lambda s: s.avg, reverse=True)
    return snapshots[:top_n]


# ------------------------------------------------------------- main dashboard

@dataclass(frozen=True)
class MainDashboardStats:
    top_bar: TopBarStats
    solutions: tuple[list[int], list[float], list[float], date, date, date, date]
    top_rating: list[StudentSnapshot]
    class_averages: list[tuple[str, float]]
    class_test_counts: list[tuple[str, int]]
    class_skills: list[tuple[str, float]]
    top_avg: list[StudentSnapshot]
    testing_dynamics: list[tuple[str, int]]
    class_theory_usage: list[tuple[str, int]]


def _graph_range() -> tuple[date | None, date | None]:
    from fapp.state import state

    return _parse_date(state.graph_start_date), _parse_date(state.graph_end_date)


def compute_main_dashboard_stats(filepath: str) -> MainDashboardStats:
    start_60, end_60, start_30, end_30 = gather_default_periods()
    tasks_left, percent_left = gather_solutions_statistics(filepath, start_60, end_60)
    _, percent_right = gather_solutions_statistics(filepath, start_30, end_30)
    graph_start, graph_end = _graph_range()
    return MainDashboardStats(
        top_bar=compute_top_bar_stats(filepath),
        solutions=(tasks_left, percent_left, percent_right, start_60, end_60, start_30, end_30),
        top_rating=gather_top_students_by_rating(filepath, graph_start, graph_end),
        class_averages=gather_class_averages(filepath),
        class_test_counts=gather_class_test_counts(filepath, graph_start, graph_end),
        class_skills=gather_class_skills(filepath),
        top_avg=gather_top_students_by_avg(filepath, graph_start, graph_end),
        testing_dynamics=gather_testing_dynamics(filepath, days=30, step=3),
        class_theory_usage=gather_class_theory_usage(filepath, days=30),
    )


def get_cached_main_dashboard_stats(filepath: str) -> MainDashboardStats | None:
    from fapp.state import state

    if not filepath:
        return None
    key = (filepath, state.graph_start_date, state.graph_end_date)
    if state.extra.get("main_dashboard_stats_key") == key:
        cached = state.extra.get("main_dashboard_stats")
        if isinstance(cached, MainDashboardStats):
            return cached
    return None


def get_main_dashboard_stats(filepath: str) -> MainDashboardStats:
    from fapp.state import state

    cached = get_cached_main_dashboard_stats(filepath)
    if cached is not None:
        return cached
    stats = compute_main_dashboard_stats(filepath)
    state.extra["main_dashboard_stats"] = stats
    state.extra["main_dashboard_stats_key"] = (
        filepath,
        state.graph_start_date,
        state.graph_end_date,
    )
    state.extra["top_bar_stats"] = stats.top_bar
    return stats


# ax3 ----------------------------------------------------- class averages

def gather_class_averages(filepath: str) -> list[tuple[str, float]]:
    """Средний балл по каждому классу (из students)."""
    class_scores: dict[str, list[float]] = defaultdict(list)
    try:
        for s in data_cache.get_students(filepath):
            if s.klass:
                class_scores[s.klass].append(s.avg)
    except Exception:
        pass
    averages = {
        cls: round(sum(scores) / len(scores), 2)
        for cls, scores in class_scores.items()
    }
    return [(cls, averages[cls]) for cls in sorted(averages.keys())]


def gather_class_test_counts(
    filepath: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[tuple[str, int]]:
    """Кол-во тестов по классам за период через SQL INNER JOIN."""
    db = _db_path(filepath)
    if not db or not os.path.exists(db):
        return []
    clauses = ["s.klass IS NOT NULL AND s.klass != ''"]
    params: list[str] = []
    if date_from:
        clauses.append("th.test_date >= ?")
        params.append(_fmt_date(date_from))
    if date_to:
        clauses.append("th.test_date <= ?")
        params.append(_fmt_date(date_to))
    sql = f"""
        SELECT s.klass, COUNT(*) as cnt
        FROM test_history th
        INNER JOIN students s ON s.id = th.student_id
        WHERE {' AND '.join(clauses)}
        GROUP BY s.klass
        ORDER BY s.klass
    """
    try:
        conn = sqlite3.connect(db)
        try:
            return [(str(r[0]), int(r[1])) for r in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()
    except Exception:
        return []


# ax4 -------------------------------------------------------- class skills

def gather_class_skills(filepath: str) -> list[tuple[str, float]]:
    """Средний % прогресса по навыкам в каждом классе (из students)."""
    class_totals: dict[str, list[float]] = defaultdict(list)
    try:
        for s in data_cache.get_students(filepath):
            if not s.klass or not s.skills_raw:
                continue
            try:
                skills_data = json.loads(s.skills_raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(skills_data, dict):
                continue
            active = [float(v) for v in skills_data.values() if isinstance(v, (int, float)) and v > 0]
            if not active:
                continue
            class_totals[s.klass].append(sum(active) / len(active) * 100)
    except Exception:
        pass
    return [
        (cls, round(sum(values) / len(values), 1))
        for cls, values in sorted(class_totals.items())
    ]


# ax6 ------------------------------------------------- testing dynamics

def gather_testing_dynamics(
    filepath: str,
    *,
    days: int = 30,
    step: int = 3,
) -> list[tuple[str, int]]:
    """Кол-во тестов по датам за последние ``days`` дней через SQL."""
    today = datetime.now().date()
    month_ago = today - timedelta(days=days - 1)

    db = _db_path(filepath)
    daily: dict[str, int] = {}
    if db and os.path.exists(db):
        try:
            conn = sqlite3.connect(db)
            try:
                rows = conn.execute(
                    "SELECT test_date, COUNT(*) FROM test_history "
                    "WHERE test_date >= ? AND test_date <= ? "
                    "GROUP BY test_date ORDER BY test_date",
                    (_fmt_date(month_ago), _fmt_date(today)),
                ).fetchall()
                for date_str, cnt in rows:
                    daily[date_str] = int(cnt)
            finally:
                conn.close()
        except Exception:
            pass

    out = []
    for i in range(0, days, step):
        d = month_ago + timedelta(days=i)
        label = d.strftime("%d.%m")
        date_key = _fmt_date(d)
        out.append((label, daily.get(date_key, 0)))
    return out


def gather_class_theory_usage(
    filepath: str,
    *,
    days: int = 30,
) -> list[tuple[str, int]]:
    """Сколько раз открыта теория по классам за последние ``days`` дней (SQL)."""
    today = datetime.now().date()
    month_ago = today - timedelta(days=days - 1)

    db = _db_path(filepath)
    if not db or not os.path.exists(db):
        return []
    try:
        conn = sqlite3.connect(db)
        try:
            rows = conn.execute("""
                SELECT s.klass, SUM(th.theory_total)
                FROM test_history th
                INNER JOIN students s ON s.id = th.student_id
                WHERE th.test_date >= ? AND th.test_date <= ?
                  AND s.klass IS NOT NULL AND s.klass != ''
                GROUP BY s.klass
                ORDER BY s.klass
            """, (_fmt_date(month_ago), _fmt_date(today))).fetchall()
            return [(str(r[0]), int(r[1])) for r in rows]
        finally:
            conn.close()
    except Exception:
        return []
