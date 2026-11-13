"""Снимок профиля ученика для кабинета «Мой прогресс».

Модуль только читает базу: XP, освоенность навыков, цели недели, достижения и
последние тесты считаются из ``test_history`` и ``students.skills``. Поэтому
одинаковый результат получается и на компьютере ученика, и после импорта
результата учителем — отдельной синхронизации наград не нужно.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import quote

from app import _state
from app.core import cabinet_rewards, settings_repo

# Порог освоенности совпадает с app/testing/adaptive_variant.MASTERED_THRESHOLD.
MASTERED_THRESHOLD = 0.85

XP_PER_SOLVED = 10
XP_PER_TEST = 5
XP_PER_MASTERED = 40
XP_PER_PERFECT = 25

LEVEL_BASE_XP = 150
LEVEL_STEP_XP = 75

GOAL_WEEK_TASKS = 15
GOAL_WEEK_TESTS = 3
GOAL_WEAK_TASKS = 3

#: Рейтинг прироста сравнивает последние тесты ученика с предыдущими.
#: Берём немного тестов, чтобы рейтинг обновлялся за 2–4 недели при обычном
#: темпе 1–2 теста в неделю, и не требовал «частых» проверок.
GROWTH_SAMPLE_TESTS = 6
GROWTH_MIN_TESTS = 2
GROWTH_RELIABLE_TESTS = 4

_LEVEL_TITLES = (
    (2, "Новичок"),
    (4, "Ученик"),
    (6, "Практик"),
    (9, "Знаток"),
    (13, "Эксперт"),
)


@dataclass(frozen=True)
class SkillItem:
    """Микронавык номера задания и его освоенность у ученика."""

    skill_id: int
    name: str
    value: float
    priority: str = ""

    @property
    def percent(self) -> int:
        return max(0, min(100, int(round(self.value * 100))))

    @property
    def started(self) -> bool:
        return self.value > 0.0

    @property
    def mastered(self) -> bool:
        return self.value >= MASTERED_THRESHOLD

    @property
    def marker(self) -> str:
        """Символ для подсказки: освоен / в процессе / не начат."""
        if self.mastered:
            return "✓"
        if self.started:
            return "•"
        return "○"


@dataclass(frozen=True)
class SkillGroup:
    """Освоенность одного номера задания по всем его микронавыкам.

    ``value`` — среднее по *всем* микронавыкам номера из справочника
    ``skills``. Невстреченный навык считается нулём, иначе карта показывала
    бы 100% при частично сформированном наборе.

    ``mastered`` — задание освоено только тогда, когда освоен каждый его
    микронавык (≥ ``MASTERED_THRESHOLD``). Среднего недостаточно: 8 из 9
    навыков по 100% и один не начатый всё ещё не полный набор.
    """

    task_type: int
    value: float
    items: tuple[SkillItem, ...] = ()

    @property
    def percent(self) -> int:
        return max(0, min(100, int(round(self.value * 100))))

    @property
    def skill_count(self) -> int:
        return len(self.items)

    @property
    def mastered_count(self) -> int:
        return sum(1 for item in self.items if item.mastered)

    @property
    def started_count(self) -> int:
        return sum(1 for item in self.items if item.started)

    @property
    def mastered(self) -> bool:
        return bool(self.items) and all(item.mastered for item in self.items)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.items if item.name)


@dataclass(frozen=True)
class Goal:
    key: str
    title: str
    done: int
    target: int
    hint: str = ""
    #: Что засчитывается в цель: ``solved``, ``tests`` или пусто (по ключу).
    kind: str = ""

    @property
    def percent(self) -> int:
        if self.target <= 0:
            return 100
        return max(0, min(100, int(round(self.done * 100 / self.target))))

    @property
    def complete(self) -> bool:
        return self.done >= self.target


@dataclass(frozen=True)
class Badge:
    key: str
    title: str
    description: str
    icon: str
    earned: bool


@dataclass(frozen=True)
class TestSummary:
    test_id: int
    date: str
    score: int
    total: int
    grade: int
    duration: str


@dataclass(frozen=True)
class GrowthInfo:
    """Прирост ученика по последним тестам и место в классе.

    ``score`` — изменение доли решённых заданий в процентных пунктах:
    сравниваются последние тесты с предыдущими. Частота тестов не важна:
    ученик с двумя тестами в месяц участвует наравне с тем, кто проходит
    тест каждую неделю.
    """

    score: int
    place: int
    rated: int
    class_size: int
    tests: int
    total_tests: int
    reliable: bool
    first_date: str = ""
    last_date: str = ""

    @property
    def has_place(self) -> bool:
        return self.place > 0

    @property
    def score_text(self) -> str:
        if not self.has_place:
            return "—"
        if self.score > 0:
            return f"+{self.score}%"
        if self.score < 0:
            return f"−{abs(self.score)}%"
        return "0%"


@dataclass
class StudentProfile:
    student_id: int
    klass: str
    lname: str
    fname: str
    och: str
    task_level: int
    plant_stage: int
    #: Имя растения и оформление горшка из настроек кабинета.
    plant_name: str = ""
    plant_pot: str = cabinet_rewards.DEFAULT_POT
    #: Сырые освоенности микронавыков: {skill_id: 0..1}.
    raw_skills: dict[int, float] = field(default_factory=dict)

    xp: int = 0
    xp_level: int = 1
    xp_title: str = "Новичок"
    xp_into: int = 0
    xp_need: int = LEVEL_BASE_XP

    solved_total: int = 0
    tests_total: int = 0
    avg_score: float = 0.0
    best_score: int = 0
    perfect_tests: int = 0

    mastered_count: int = 0
    skills_total: int = 0
    skills: list[SkillGroup] = field(default_factory=list)

    week_solved: int = 0
    week_tests: int = 0
    streak_weeks: int = 0

    goals: list[Goal] = field(default_factory=list)
    badges: list[Badge] = field(default_factory=list)
    recent_tests: list[TestSummary] = field(default_factory=list)

    last_test_date: str = ""
    unread_messages: int = 0

    #: Прирост по последним тестам и место в классе (если есть с чем сравнить).
    growth: GrowthInfo | None = None

    @property
    def fio(self) -> str:
        return " ".join(part for part in (self.lname, self.fname, self.och) if part)

    @property
    def short_name(self) -> str:
        parts = [self.lname]
        if self.fname:
            parts.append(f"{self.fname[0]}.")
        if self.och:
            parts.append(f"{self.och[0]}.")
        return " ".join(parts)

    @property
    def initials(self) -> str:
        letters = [self.fname[:1], self.lname[:1]]
        return "".join(part.upper() for part in letters if part) or "?"

    @property
    def xp_percent(self) -> int:
        if self.xp_need <= 0:
            return 100
        return max(0, min(100, int(round(self.xp_into * 100 / self.xp_need))))

    @property
    def xp_left(self) -> int:
        return max(0, self.xp_need - self.xp_into)


# --------------------------------------------------------------------- levels
def xp_for_next_level(level: int) -> int:
    """Сколько XP нужно, чтобы подняться с ``level`` на следующий."""
    return LEVEL_BASE_XP + max(0, int(level) - 1) * LEVEL_STEP_XP


def level_from_xp(xp: int) -> tuple[int, int, int]:
    """Возвращает (уровень, XP внутри уровня, XP до следующего)."""
    level = 1
    rest = max(0, int(xp))
    while level < 99 and rest >= xp_for_next_level(level):
        rest -= xp_for_next_level(level)
        level += 1
    return level, rest, xp_for_next_level(level)


def level_title(level: int) -> str:
    for limit, title in _LEVEL_TITLES:
        if level <= limit:
            return title
    return "Мастер"


# --------------------------------------------------------------------- helpers
def _connect_readonly(db_path: str) -> sqlite3.Connection | None:
    if not os.path.exists(db_path):
        return None
    path = os.path.abspath(db_path).replace(os.sep, "/")
    uri = f"file:{quote(path, safe='/:')}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=3)
    except sqlite3.Error:
        try:
            conn = sqlite3.connect(db_path, timeout=3)
        except sqlite3.Error:
            return None
    conn.row_factory = sqlite3.Row
    return conn


_STUDENT_SQL = (
    "SELECT id AS id, COALESCE(klass, '') AS klass, lname AS lname, "
    "fname AS fname, COALESCE(och, '') AS och, "
    "COALESCE(level, 0) AS level, COALESCE(plant_stage, 0) AS plant_stage, "
    "COALESCE(skills, '{}') AS skills FROM students"
)


def _fetch_student_row(conn: sqlite3.Connection, student_id: int):
    """Строка ученика по id с запасным полным сканом.

    В старых базах встречается повреждённый B-tree (Rowid out of order):
    поиск по первичному ключу не находит существующего ученика, хотя полный
    скан таблицы его видит. Тогда кабинет ошибочно писал бы «ученик не найден».
    """
    try:
        row = conn.execute(f"{_STUDENT_SQL} WHERE id = ?", (student_id,)).fetchone()
    except sqlite3.Error:
        row = None
    if row is not None:
        return row
    try:
        for candidate in conn.execute(_STUDENT_SQL):
            if int(candidate["id"]) == int(student_id):
                return candidate
    except sqlite3.Error:
        return None
    return None


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _parse_date(raw: str) -> date | None:
    text = str(raw or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _iso_week(day: date) -> tuple[int, int]:
    iso = day.isocalendar()
    return int(iso[0]), int(iso[1])


def _tasks_of(row) -> dict:
    try:
        data = json.loads(row["tasks"] or "{}")
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


def _streak_weeks(test_dates: list[date], today: date) -> int:
    if not test_dates:
        return 0
    weeks = {_iso_week(day) for day in test_dates}
    cursor = today
    if _iso_week(cursor) not in weeks:
        cursor -= timedelta(days=7)
    count = 0
    while _iso_week(cursor) in weeks and count < 200:
        count += 1
        cursor -= timedelta(days=7)
    return count


def _badges(
    *,
    tests_total: int,
    solved_total: int,
    perfect_tests: int,
    mastered_count: int,
    streak_weeks: int,
    week_solved: int,
) -> list[Badge]:
    defs = [
        ("first_test", "Первый шаг", "Пройти первый тест", "fa5s.flag-checkered", tests_total >= 1),
        ("tests_5", "Пять тестов", "Пройти 5 тестов", "fa5s.medal", tests_total >= 5),
        ("tests_10", "Десять тестов", "Пройти 10 тестов", "fa5s.award", tests_total >= 10),
        ("tests_25", "Двадцать пять", "Пройти 25 тестов", "fa5s.trophy", tests_total >= 25),
        ("solved_50", "Пятьдесят задач", "Решить 50 заданий", "fa5s.tasks", solved_total >= 50),
        ("solved_100", "Сто задач", "Решить 100 заданий", "fa5s.layer-group", solved_total >= 100),
        ("solved_250", "Двести пятьдесят", "Решить 250 заданий", "fa5s.mountain", solved_total >= 250),
        ("perfect", "Без ошибок", "Сдать тест без ошибок", "fa5s.star", perfect_tests >= 1),
        ("skill_1", "Навык освоен", "Довести навык до 85%", "fa5s.graduation-cap", mastered_count >= 1),
        ("skill_3", "Три навыка", "Освоить 3 навыка", "fa5s.brain", mastered_count >= 3),
        ("streak_3", "Не сдаваться", "Заниматься 3 недели подряд", "fa5s.fire", streak_weeks >= 3),
        ("week_15", "Ударная неделя", "Решить 15 заданий за неделю", "fa5s.bolt", week_solved >= GOAL_WEEK_TASKS),
    ]
    return [
        Badge(key=key, title=title, description=desc, icon=icon, earned=bool(earned))
        for key, title, desc, icon, earned in defs
    ]


# ----------------------------------------------------------------------- main
def load_profile(
    student_id: int,
    filepath: str,
    *,
    today: date | None = None,
    with_growth: bool = True,
    academic_year: str | None = None,
) -> StudentProfile | None:
    """Собирает профиль ученика. Возвращает ``None``, если ученика нет.

    ``with_growth=False`` пропускает расчёт места в классе: он нужен кабинету
    и карточке, но не отчётам, которым важны только достижения или навыки.

    ``academic_year`` ограничивает рейтинг прироста текущим учебным годом.
    По умолчанию берётся значение из «Настройка → Год и школа».
    """
    if academic_year is None:
        academic_year = settings_repo.get_current_academic_year(filepath)
        if not academic_year:
            academic_year = str(getattr(_state, "current_academic_year", "") or "")
    academic_year = academic_year.strip()

    db_path = os.path.join(filepath, "database.db")
    conn = _connect_readonly(db_path)
    if conn is None:
        return None
    try:
        row = _fetch_student_row(conn, int(student_id))
        if row is None:
            return None

        profile = StudentProfile(
            student_id=int(row["id"]),
            klass=row["klass"] or "",
            lname=row["lname"] or "",
            fname=row["fname"] or "",
            och=row["och"] or "",
            task_level=int(row["level"] or 0),
            plant_stage=int(row["plant_stage"] or 0),
        )

        prefs = cabinet_rewards.load_prefs(filepath)
        personal = cabinet_rewards.student_prefs(prefs, profile.student_id)
        profile.plant_name = personal["plant_name"]
        profile.plant_pot = personal["pot"]

        try:
            raw_skills = json.loads(row["skills"] or "{}")
        except (ValueError, TypeError):
            raw_skills = {}
        if not isinstance(raw_skills, dict):
            raw_skills = {}
        student_skills: dict[int, float] = {}
        for key, value in raw_skills.items():
            try:
                student_skills[int(key)] = _clamp(value)
            except (TypeError, ValueError):
                continue

        profile.raw_skills = dict(student_skills)
        profile.skills, profile.mastered_count, profile.skills_total = _skill_groups(
            conn, student_skills
        )

        tests = _load_tests(conn, int(student_id), today or date.today())
        profile.recent_tests = tests["recent"]
        profile.tests_total = tests["count"]
        profile.solved_total = tests["solved"]
        profile.perfect_tests = tests["perfect"]
        profile.best_score = tests["best"]
        profile.avg_score = tests["avg"]
        profile.last_test_date = tests["last_date"]
        profile.week_solved = tests["week_solved"]
        profile.week_tests = tests["week_tests"]

        profile.streak_weeks = _streak_weeks(tests["dates"], today or date.today())
        if with_growth:
            profile.growth = _class_growth(
                conn, profile.student_id, profile.klass, academic_year
            )

        profile.xp = (
            profile.solved_total * XP_PER_SOLVED
            + profile.tests_total * XP_PER_TEST
            + profile.mastered_count * XP_PER_MASTERED
            + profile.perfect_tests * XP_PER_PERFECT
        )
        level, into, need = level_from_xp(profile.xp)
        profile.xp_level = level
        profile.xp_title = level_title(level)
        profile.xp_into = into
        profile.xp_need = need

        profile.goals = _build_goals(conn, tests, profile.skills)
        class_goal = _class_goal(
            conn, prefs, profile.klass, today or date.today()
        )
        if class_goal is not None:
            profile.goals.append(class_goal)
        profile.badges = _badges(
            tests_total=profile.tests_total,
            solved_total=profile.solved_total,
            perfect_tests=profile.perfect_tests,
            mastered_count=profile.mastered_count,
            streak_weeks=profile.streak_weeks,
            week_solved=profile.week_solved,
        )
        profile.badges.extend(_manual_badges(prefs, profile.student_id))
        profile.unread_messages = _unread_messages(conn, int(student_id))
        return profile
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _skill_groups(
    conn: sqlite3.Connection, student_skills: dict[int, float]
) -> tuple[list[SkillGroup], int, int]:
    try:
        rows = conn.execute(
            "SELECT skill_id, task_type, skill_name, COALESCE(priority, '') AS priority "
            "FROM skills ORDER BY task_type, skill_id"
        ).fetchall()
    except sqlite3.Error:
        rows = []

    if not student_skills:
        # У нового ученика ещё нет ни одного навыка: не показываем карту из
        # нулей и не назначаем «слабое задание». Общий справочник при этом
        # нужен для счётчика «освоено X из Y».
        total = sum(1 for row in rows if int(row["task_type"] or 0) > 0)
        return [], 0, total

    by_type: dict[int, list[SkillItem]] = {}
    for row in rows:
        skill_id = int(row["skill_id"])
        task_type = int(row["task_type"] or 0)
        if task_type <= 0:
            continue
        by_type.setdefault(task_type, []).append(
            SkillItem(
                skill_id=skill_id,
                name=row["skill_name"] or "",
                # Невстреченный микронавык — это 0, а не пропуск в знаменателе.
                value=_clamp(student_skills.get(skill_id, 0.0)),
                priority=row["priority"] or "",
            )
        )

    groups: list[SkillGroup] = []
    mastered = 0
    total = 0
    for task_type in sorted(by_type):
        items = by_type[task_type]
        total += len(items)
        mastered += sum(1 for item in items if item.mastered)
        value = sum(item.value for item in items) / len(items)
        groups.append(
            SkillGroup(
                task_type=task_type,
                value=_clamp(value),
                items=tuple(items),
            )
        )

    return groups, mastered, total


def _load_tests(conn: sqlite3.Connection, student_id: int, today: date) -> dict:
    empty = {
        "count": 0,
        "solved": 0,
        "perfect": 0,
        "best": 0,
        "avg": 0.0,
        "last_date": "",
        "week_solved": 0,
        "week_tests": 0,
        "dates": [],
        "recent": [],
        "week_items": [],
    }
    try:
        rows = conn.execute(
            "SELECT id AS id, test_date AS test_date, "
            "COALESCE(duration, '') AS duration, "
            "COALESCE(total_score, 0) AS total_score, "
            "COALESCE(grade, 0) AS grade, "
            "COALESCE(tasks, '{}') AS tasks "
            "FROM test_history WHERE student_id = ? AND COALESCE(blocked, 0) = 0 "
            "ORDER BY test_date, id",
            (student_id,),
        ).fetchall()
    except sqlite3.Error:
        return empty
    if not rows:
        return empty

    week_start = _week_start(today)

    solved = 0
    perfect = 0
    best = 0
    total_score_sum = 0
    dates: list[date] = []
    week_solved = 0
    week_tests = 0
    week_items: list[tuple[int, str]] = []
    recent: list[TestSummary] = []

    for row in rows:
        tasks = _tasks_of(row)
        score = int(row[3] or 0)
        total = len(tasks)
        task_solved = sum(1 for item in tasks.values() if int(item.get("is_solved") or 0))
        solved += task_solved
        total_score_sum += score
        best = max(best, score)
        if total and score >= total:
            perfect += 1

        test_date = _parse_date(row["test_date"])
        if test_date is not None:
            dates.append(test_date)

        recent.append(
            TestSummary(
                test_id=int(row["id"]),
                date=str(row["test_date"] or ""),
                score=score,
                total=total,
                grade=int(row["grade"] or 0),
                duration=str(row[2] or ""),
            )
        )

        in_week = test_date is not None and week_start <= test_date <= today
        if in_week:
            week_tests += 1
            week_solved += task_solved
            for number, item in tasks.items():
                if int(item.get("is_solved") or 0) and item.get("image"):
                    try:
                        week_items.append((int(number), str(item["image"])))
                    except (TypeError, ValueError):
                        continue

    recent = list(reversed(recent[-5:]))
    return {
        "count": len(rows),
        "solved": solved,
        "perfect": perfect,
        "best": best,
        "avg": total_score_sum / len(rows) if rows else 0.0,
        "last_date": str(rows[-1]["test_date"] or ""),
        "week_solved": week_solved,
        "week_tests": week_tests,
        "dates": dates,
        "recent": recent,
        "week_items": week_items,
    }


def _test_accuracy(tasks: dict) -> float | None:
    """Доля решённых заданий теста. ``None``, если заданий нет."""
    if not isinstance(tasks, dict) or not tasks:
        return None
    solved = 0
    total = 0
    for item in tasks.values():
        if not isinstance(item, dict):
            continue
        total += 1
        try:
            if int(item.get("is_solved") or 0):
                solved += 1
        except (TypeError, ValueError):
            continue
    return solved / total if total else None


def _growth_histories(
    conn: sqlite3.Connection,
    student_ids: list[int],
    academic_year: str = "",
) -> dict[int, list[tuple[date | None, float]]]:
    """История точности тестов по ученикам за учебный год, от старых к новым."""
    result: dict[int, list[tuple[date | None, float]]] = {
        int(sid): [] for sid in student_ids
    }
    if not student_ids:
        return result
    chunk = 400
    for start in range(0, len(student_ids), chunk):
        part = [int(sid) for sid in student_ids[start : start + chunk]]
        placeholders = ",".join("?" for _ in part)
        params: list = list(part)
        year_filter = ""
        if academic_year:
            year_filter = (
                "AND COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ? "
            )
            params.append(academic_year)
        try:
            rows = conn.execute(
                "SELECT th.student_id AS student_id, th.test_date AS test_date, "
                "COALESCE(th.tasks, '{}') AS tasks "
                "FROM test_history th "
                "LEFT JOIN students s ON s.id = th.student_id "
                f"WHERE COALESCE(th.blocked, 0) = 0 AND th.student_id IN ({placeholders}) "
                f"{year_filter}"
                "ORDER BY th.test_date, th.id",
                params,
            ).fetchall()
        except sqlite3.Error:
            continue
        for row in rows:
            accuracy = _test_accuracy(_tasks_of(row))
            if accuracy is None:
                continue
            result.setdefault(int(row["student_id"]), []).append(
                (_parse_date(row["test_date"]), accuracy)
            )
    return result


def _growth_sample(
    history: list[tuple[date | None, float]],
) -> tuple[int, int, str, str] | None:
    """(прирост в п.п., сколько тестов, первая дата, последняя дата)."""
    if len(history) < GROWTH_MIN_TESTS:
        return None
    sample = history[-GROWTH_SAMPLE_TESTS:]
    half = len(sample) // 2
    if half < 1:
        return None
    older = sample[:half]
    newer = sample[-half:]
    base = sum(value for _, value in older) / half
    recent = sum(value for _, value in newer) / half
    score = max(-100, min(100, int(round((recent - base) * 100))))
    dates = [day for day, _ in sample if day is not None]
    first_date = dates[0].isoformat() if dates else ""
    last_date = dates[-1].isoformat() if dates else ""
    return score, len(sample), first_date, last_date


def _class_growth(
    conn: sqlite3.Connection,
    student_id: int,
    klass: str,
    academic_year: str = "",
) -> GrowthInfo | None:
    """Место ученика в классе по приросту точности между тестами.

    Рейтинг не зависит от количества тестов: сравниваются последние тесты
    ученика с его же предыдущими. Поэтому 1–2 теста в неделю — нормальный
    темп, а не штраф. Практика (``blocked=1``) в расчёт не попадает.

    Если задан ``academic_year``, в рейтинг входят только ученики этого
    учебного года и только их тесты за этот год, а не вся история.
    """
    name = str(klass or "").strip()
    if not name:
        return None

    roster_sql = (
        "SELECT id AS id FROM students "
        "WHERE TRIM(COALESCE(klass, '')) = ?"
    )
    roster_params: list = [name]
    if academic_year:
        roster_sql += " AND academic_year = ?"
        roster_params.append(academic_year)
    try:
        rows = conn.execute(roster_sql, roster_params).fetchall()
    except sqlite3.Error:
        return None

    ids = [int(row["id"]) for row in rows]
    if not ids:
        ids = [int(student_id)]
    elif int(student_id) not in ids:
        ids.append(int(student_id))

    histories = _growth_histories(conn, ids, academic_year)
    samples: dict[int, tuple[int, int, str, str]] = {}
    for sid in ids:
        sample = _growth_sample(histories.get(sid, []))
        if sample is not None:
            samples[sid] = sample

    total_tests = len(histories.get(int(student_id), []))
    if int(student_id) not in samples:
        return GrowthInfo(
            score=0,
            place=0,
            rated=len(samples),
            class_size=len(ids),
            tests=0,
            total_tests=total_tests,
            reliable=False,
        )

    ordered = sorted(
        samples, key=lambda sid: (-samples[sid][0], sid)
    )
    place = 0
    previous_score: int | None = None
    for index, sid in enumerate(ordered, start=1):
        score = samples[sid][0]
        if previous_score is None or score != previous_score:
            place = index
            previous_score = score
        if sid == int(student_id):
            break

    score, tests, first_date, last_date = samples[int(student_id)]
    return GrowthInfo(
        score=score,
        place=place,
        rated=len(samples),
        class_size=len(ids),
        tests=tests,
        total_tests=total_tests,
        reliable=tests >= GROWTH_RELIABLE_TESTS,
        first_date=first_date,
        last_date=last_date,
    )


def _count_week_types(
    conn: sqlite3.Connection, items: list[tuple[int, str]]
) -> dict[int, int]:
    """Сколько решённых за неделю заданий относится к каждому номеру."""
    if not items:
        return {}
    task_ids = [f"{number}/{image}" for number, image in items]
    unique = list(dict.fromkeys(task_ids))
    mapping: dict[str, set[int]] = {}
    chunk = 400
    for start in range(0, len(unique), chunk):
        part = unique[start : start + chunk]
        placeholders = ",".join("?" for _ in part)
        try:
            rows = conn.execute(
                f"SELECT ts.task_id AS task_id, s.task_type AS task_type "
                f"FROM task_skills ts JOIN skills s ON s.skill_id = ts.skill_id "
                f"WHERE ts.task_id IN ({placeholders})",
                part,
            ).fetchall()
        except sqlite3.Error:
            return {}
        for row in rows:
            mapping.setdefault(str(row["task_id"]), set()).add(int(row["task_type"] or 0))

    counts: dict[int, int] = {}
    for task_id in task_ids:
        for task_type in mapping.get(task_id, ()):
            if task_type > 0:
                counts[task_type] = counts.get(task_type, 0) + 1
    return counts


def _build_goals(
    conn: sqlite3.Connection,
    tests: dict,
    groups: list[SkillGroup],
) -> list[Goal]:
    goals = [
        Goal(
            key="week_tasks",
            title=f"Решить {GOAL_WEEK_TASKS} заданий",
            done=int(tests.get("week_solved", 0)),
            target=GOAL_WEEK_TASKS,
            hint="за неделю",
        ),
        Goal(
            key="week_tests",
            title=f"Пройти {GOAL_WEEK_TESTS} теста",
            done=int(tests.get("week_tests", 0)),
            target=GOAL_WEEK_TESTS,
            hint="за неделю",
        ),
    ]

    weak = min(groups, key=lambda item: item.value) if groups else None
    if weak is None:
        goals.append(
            Goal(
                key="weak",
                title="Потренировать слабое задание",
                done=min(int(tests.get("week_solved", 0)), GOAL_WEAK_TASKS),
                target=GOAL_WEAK_TASKS,
                hint="начни с любого",
            )
        )
        return goals

    counts = _count_week_types(conn, tests.get("week_items", []))
    goals.append(
        Goal(
            key="weak",
            title=f"Решить {GOAL_WEAK_TASKS} задания №{weak.task_type}",
            done=int(counts.get(weak.task_type, 0)),
            target=GOAL_WEAK_TASKS,
            hint=(
                f"слабое место: {weak.percent}% · освоено "
                f"{weak.mastered_count} из {weak.skill_count}"
            ),
        )
    )
    return goals


def _class_week_stats(
    conn: sqlite3.Connection, klass: str, today: date
) -> dict[str, int]:
    """Сколько заданий и тестов сделал весь класс за текущую неделю."""
    stats = {"solved": 0, "tests": 0}
    week_start = _week_start(today)
    try:
        rows = conn.execute(
            "SELECT COALESCE(th.tasks, '{}') FROM test_history th "
            "JOIN students s ON s.id = th.student_id "
            "WHERE COALESCE(s.klass, '') = ? AND COALESCE(th.blocked, 0) = 0 "
            "AND th.test_date >= ? AND th.test_date <= ?",
            (klass, week_start.isoformat(), today.isoformat()),
        ).fetchall()
    except sqlite3.Error:
        return stats

    for row in rows:
        stats["tests"] += 1
        tasks = _tasks_of({"tasks": row[0]})
        for item in tasks.values():
            if not isinstance(item, dict):
                continue
            try:
                solved = int(item.get("is_solved") or 0)
            except (TypeError, ValueError):
                solved = 0
            if solved:
                stats["solved"] += 1
    return stats


def _class_goal(
    conn: sqlite3.Connection,
    prefs: dict,
    klass: str,
    today: date,
) -> Goal | None:
    """Общая цель класса из настроек кабинета (если учитель её задал)."""
    name = str(klass or "").strip()
    if not name:
        return None
    entry = (prefs.get("classes") or {}).get(name)
    if not isinstance(entry, dict):
        return None
    try:
        target = int(entry.get("target") or 0)
    except (TypeError, ValueError):
        return None
    if target <= 0:
        return None

    metric = "tests" if entry.get("metric") == "tests" else "solved"
    stats = _class_week_stats(conn, name, today)
    title = str(entry.get("title") or "").strip()
    if not title:
        if metric == "tests":
            title = f"Класс: пройти {target} тестов за неделю"
        else:
            title = f"Класс: решить {target} заданий за неделю"
    return Goal(
        key="class_goal",
        title=title,
        done=int(stats.get(metric, 0)),
        target=target,
        hint=f"общая цель класса {name}",
        kind=metric,
    )


def _manual_badges(prefs: dict, student_id: int) -> list[Badge]:
    """Достижения, которые учитель выдал вручную."""
    personal = cabinet_rewards.student_prefs(prefs, student_id)
    result: list[Badge] = []
    for key in personal["manual_badges"]:
        meta = cabinet_rewards.MANUAL_BY_KEY.get(key)
        if meta is None:
            continue
        result.append(
            Badge(
                key=f"manual:{key}",
                title=meta.title,
                description=meta.description,
                icon=meta.icon,
                earned=True,
            )
        )
    return result


def _unread_messages(conn: sqlite3.Connection, student_id: int) -> int:
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM messages "
            "WHERE student_id = ? AND COALESCE(is_read, 0) = 0 AND sender_type = 'teacher'",
            (student_id,),
        ).fetchone()
    except sqlite3.Error:
        return 0
    return int(row[0]) if row else 0
