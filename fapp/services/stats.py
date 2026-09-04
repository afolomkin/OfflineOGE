"""Сбор статистики для главного окна Flet.

Все функции UI-нейтральны. Используют SQL-агрегаты для test_history
(без загрузки всех записей) и data_cache для students (малая таблица).
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fapp.services import data_cache
from fapp.services.db_pool import close_connection, get_connection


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


def _date_filter_clause(
    column_name: str,
    date_from: date | None,
    date_to: date | None,
) -> tuple[list[str], list[str]]:
    clauses: list[str] = []
    params: list[str] = []
    if date_from:
        clauses.append(f"{column_name} >= ?")
        params.append(_fmt_date(date_from))
    if date_to:
        clauses.append(f"{column_name} <= ?")
        params.append(_fmt_date(date_to))
    return clauses, params


def _get_data_version(filepath: str) -> int:
    db = _db_path(filepath)
    if not db or not os.path.exists(db):
        return 0
    try:
        from app.core.test_history_repo import get_max_rowid

        return get_max_rowid(db)
    except Exception:
        close_connection(db)
        return 0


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

    clauses, params = _date_filter_clause("test_date", date_from, date_to)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    select_parts: list[str] = []
    for i in range(1, 11):
        path = f'$."{i}".is_solved'
        select_parts.append(
            f"COUNT(json_extract(tasks, '{path}')) AS total_{i}"
        )
        select_parts.append(
            f"SUM(CASE WHEN CAST(json_extract(tasks, '{path}') AS INTEGER) = 1 "
            f"THEN 1 ELSE 0 END) AS solved_{i}"
        )
    sql = f"SELECT {', '.join(select_parts)} FROM test_history {where}"
    try:
        conn = get_connection(db)
        row = conn.execute(sql, params).fetchone()
        if row:
            for i in range(10):
                total_count[i] = int(row[i * 2] or 0)
                solved_count[i] = int(row[i * 2 + 1] or 0)
    except Exception:
        close_connection(db)
        pass

    percentages = [
        round((solved_count[i] / total_count[i]) * 100, 1) if total_count[i] > 0 else 0.0
        for i in range(10)
    ]
    return list(range(1, 11)), percentages


def gather_default_periods() -> tuple[date, date, date, date]:
    from fapp.state import state
    today = datetime.now().date()
    fs = _parse_date(state.graph_start_date)
    fe = _parse_date(state.graph_end_date)
    if fs and fe:
        mid = fs + (fe - fs) / 2
        return fs, mid, mid, fe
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
        from fapp.state import state
        graph_start = _parse_date(state.graph_start_date)
        graph_end = _parse_date(state.graph_end_date)

        conn = get_connection(db)
        task_count = max(0, int(
            conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        ))

        total_tests = int(
            conn.execute("SELECT COUNT(*) FROM test_history").fetchone()[0]
        )

        date_clauses, date_params = _date_filter_clause("th.test_date", graph_start, graph_end)
        where_sql = f"WHERE {' AND '.join(date_clauses)}" if date_clauses else ""

        row = conn.execute(f"""
            SELECT TRIM(COALESCE(s.lname,'') || ' ' || COALESCE(s.fname,'')),
                   COUNT(*) as cnt
            FROM test_history th
            LEFT JOIN students s ON s.id = th.student_id
            {where_sql}
            {"AND" if where_sql else "WHERE"} s.lname IS NOT NULL AND s.lname != ''
            GROUP BY th.student_id
            ORDER BY cnt DESC
            LIMIT 1
        """, date_params).fetchone()
        if row and row[0]:
            top_student_name = row[0]
            top_student_tests = int(row[1])
    except Exception:
        close_connection(db)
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
    clauses, params = _date_filter_clause("th.test_date", date_from, date_to)
    if not clauses:
        clauses.append("1=1")
    sql = f"""
        SELECT th.student_id, COUNT(*) as cnt
        FROM test_history th
        WHERE {' AND '.join(clauses)}
        GROUP BY th.student_id
    """
    try:
        conn = get_connection(db)
        rows = conn.execute(sql, params).fetchall()
    except Exception:
        close_connection(db)
        return {}
    return {int(r[0]): int(r[1]) for r in rows}


def _student_snapshots_from_counts(
    students: list[data_cache.CachedStudent],
    test_counts: dict[int, int],
) -> list[StudentSnapshot]:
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
    return _student_snapshots_from_counts(students, test_counts)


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
    graph_start, graph_end = _graph_range()
    task_count = 0
    total_tests = 0
    top_student_name = "Нет данных"
    top_student_tests = 0
    solution_totals_60 = [0] * 10
    solution_solved_60 = [0] * 10
    solution_totals_30 = [0] * 10
    solution_solved_30 = [0] * 10
    graph_student_counts: dict[int, int] = {}
    class_test_counts: dict[str, int] = {}
    daily_counts: dict[str, int] = {}
    class_theory_usage: dict[str, int] = {}

    today = datetime.now().date()
    dynamics_start = graph_start if graph_start else (today - timedelta(days=29))
    db = _db_path(filepath)
    if db and os.path.exists(db):
        try:
            conn = get_connection(db)
            task_count = max(0, int(
                conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            ))
            rows = conn.execute(
                """
                SELECT th.student_id, th.test_date, th.theory_total, th.tasks,
                       COALESCE(s.klass,''), COALESCE(s.lname,''), COALESCE(s.fname,'')
                FROM test_history th
                LEFT JOIN students s ON s.id = th.student_id
                """
            ).fetchall()
            total_tests = len(rows)
            student_total_counts: dict[int, int] = {}
            student_names: dict[int, str] = {}
            for student_id, test_date_raw, theory_total, tasks_raw, klass, lname, fname in rows:
                student_id_int = int(student_id or 0)
                test_date = _parse_date(str(test_date_raw or ""))
                klass_text = str(klass or "")
                lname_text = str(lname or "")
                fname_text = str(fname or "")
                if lname_text:
                    student_total_counts[student_id_int] = (
                        student_total_counts.get(student_id_int, 0) + 1
                    )
                    student_names[student_id_int] = (
                        f"{lname_text} {fname_text}".strip()
                    )
                if graph_start and (test_date is None or test_date < graph_start):
                    in_graph_range = False
                elif graph_end and (test_date is None or test_date > graph_end):
                    in_graph_range = False
                else:
                    in_graph_range = True
                if in_graph_range:
                    graph_student_counts[student_id_int] = (
                        graph_student_counts.get(student_id_int, 0) + 1
                    )
                    if klass_text:
                        class_test_counts[klass_text] = class_test_counts.get(klass_text, 0) + 1
                if test_date is not None and dynamics_start <= test_date <= today:
                    date_key = _fmt_date(test_date)
                    daily_counts[date_key] = daily_counts.get(date_key, 0) + 1
                    if klass_text:
                        class_theory_usage[klass_text] = (
                            class_theory_usage.get(klass_text, 0) + int(theory_total or 0)
                        )
                if test_date is not None and (
                    start_60 <= test_date <= end_60
                    or start_30 <= test_date <= end_30
                ):
                    try:
                        tasks = json.loads(tasks_raw) if tasks_raw else {}
                    except (json.JSONDecodeError, TypeError):
                        tasks = {}
                    if isinstance(tasks, dict):
                        for i in range(1, 11):
                            slot = tasks.get(str(i)) or tasks.get(i) or {}
                            if not isinstance(slot, dict) or "is_solved" not in slot:
                                continue
                            try:
                                is_solved = int(slot.get("is_solved") or 0) == 1
                            except (TypeError, ValueError):
                                is_solved = False
                            if start_60 <= test_date <= end_60:
                                solution_totals_60[i - 1] += 1
                                if is_solved:
                                    solution_solved_60[i - 1] += 1
                            if start_30 <= test_date <= end_30:
                                solution_totals_30[i - 1] += 1
                                if is_solved:
                                    solution_solved_30[i - 1] += 1
            if graph_student_counts:
                top_student_id, top_student_tests = max(
                    graph_student_counts.items(),
                    key=lambda item: item[1],
                )
                top_student_name = student_names.get(top_student_id) or "Нет данных"
        except Exception:
            close_connection(db)

    students = data_cache.get_students(filepath)
    active_ids = set(graph_student_counts.keys())
    snapshots = _student_snapshots_from_counts(students, graph_student_counts)
    top_rating = sorted(snapshots, key=lambda s: s.score, reverse=True)[:5]
    top_avg = sorted(snapshots, key=lambda s: s.avg, reverse=True)[:5]
    percent_left = [
        round((solution_solved_60[i] / solution_totals_60[i]) * 100, 1)
        if solution_totals_60[i] > 0 else 0.0
        for i in range(10)
    ]
    percent_right = [
        round((solution_solved_30[i] / solution_totals_30[i]) * 100, 1)
        if solution_totals_30[i] > 0 else 0.0
        for i in range(10)
    ]
    dynamics = []
    for i in range(0, 30, 3):
        d = dynamics_start + timedelta(days=i)
        dynamics.append((d.strftime("%d.%m"), daily_counts.get(_fmt_date(d), 0)))
    return MainDashboardStats(
        top_bar=TopBarStats(task_count, top_student_name, top_student_tests, total_tests),
        solutions=(list(range(1, 11)), percent_left, percent_right, start_60, end_60, start_30, end_30),
        top_rating=top_rating,
        class_averages=gather_class_averages(filepath, active_ids),
        class_test_counts=[(cls, class_test_counts[cls]) for cls in sorted(class_test_counts)],
        class_skills=gather_class_skills(filepath, active_ids),
        top_avg=top_avg,
        testing_dynamics=dynamics,
        class_theory_usage=[
            (cls, class_theory_usage[cls]) for cls in sorted(class_theory_usage)
        ],
    )


def get_cached_main_dashboard_stats(filepath: str) -> MainDashboardStats | None:
    from fapp.state import state

    if not filepath:
        return None
    key = (
        filepath,
        state.graph_start_date,
        state.graph_end_date,
        _get_data_version(filepath),
    )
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
        _get_data_version(filepath),
    )
    state.extra["top_bar_stats"] = stats.top_bar
    return stats


def invalidate_main_dashboard_cache() -> None:
    from fapp.state import state

    state.extra.pop("main_dashboard_stats", None)
    state.extra.pop("main_dashboard_stats_key", None)
    state.extra.pop("top_bar_stats", None)


# ax3 ----------------------------------------------------- class averages

def gather_class_averages(filepath: str, active_ids: set[int] | None = None) -> list[tuple[str, float]]:
    """Средний балл по каждому классу (из students)."""
    class_scores: dict[str, list[float]] = defaultdict(list)
    try:
        for s in data_cache.get_students(filepath):
            if active_ids is not None and s.id not in active_ids:
                continue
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
        conn = get_connection(db)
        return [(str(r[0]), int(r[1])) for r in conn.execute(sql, params).fetchall()]
    except Exception:
        close_connection(db)
        return []


# ax4 -------------------------------------------------------- class skills

def gather_class_skills(filepath: str, active_ids: set[int] | None = None) -> list[tuple[str, float]]:
    """Средний % прогресса по навыкам в каждом классе (из students)."""
    class_totals: dict[str, list[float]] = defaultdict(list)
    try:
        for s in data_cache.get_students(filepath):
            if active_ids is not None and s.id not in active_ids:
                continue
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
    """Кол-во тестов по датам за период графиков через SQL."""
    from fapp.state import state
    today = datetime.now().date()
    dyn_start = _parse_date(state.graph_start_date) or (today - timedelta(days=days - 1))
    dyn_end = _parse_date(state.graph_end_date) or today
    total_days = (dyn_end - dyn_start).days + 1
    step = max(1, total_days // 10)

    db = _db_path(filepath)
    daily: dict[str, int] = {}
    if db and os.path.exists(db):
        try:
            conn = get_connection(db)
            rows = conn.execute(
                "SELECT test_date, COUNT(*) FROM test_history "
                "WHERE test_date >= ? AND test_date <= ? "
                "GROUP BY test_date ORDER BY test_date",
                (_fmt_date(dyn_start), _fmt_date(dyn_end)),
            ).fetchall()
            for date_str, cnt in rows:
                daily[date_str] = int(cnt)
        except Exception:
            close_connection(db)
            pass

    out = []
    for i in range(0, total_days, step):
        d = dyn_start + timedelta(days=i)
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
        conn = get_connection(db)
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
    except Exception:
        close_connection(db)
        return []
