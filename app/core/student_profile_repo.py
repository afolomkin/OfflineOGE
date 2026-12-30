"""Снимок профиля ученика для кабинета «Мой прогресс».

Модуль только читает базу: XP, освоенность навыков, цели недели,
достижения и последние тесты считаются из ``test_history``, ``messages`` и
тренировок. Накопленный JSON ``students.skills`` используется только без
учебного года; с годом навыки восстанавливаются из тестов этого года.
Поэтому одинаковый результат получается и на компьютере ученика, и после
импорта результата учителем — отдельной синхронизации наград не нужно.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from app import _state
from app.core import (
    cabinet_rewards,
    eggs as egg_registry,
    plant_progress,
    settings_repo,
    spaced_repetition,
)
from app.core.db_pool import sqlite_uri
from app.core.skill_priority import skill_urgency
from app.core.skill_rules import (
    skill_step,
    task_number as slot_task_number,
    theory_used as slot_theory_used,
)
from app.core.test_history_repo import _PRACTICE_SQL

# Порог освоенности совпадает с app/testing/adaptive_variant.MASTERED_THRESHOLD.
MASTERED_THRESHOLD = 0.85

XP_PER_SOLVED = 10
XP_PER_TEST = 5
XP_PER_MASTERED = 40
XP_PER_PERFECT = 25

LEVEL_BASE_XP = 150
LEVEL_STEP_XP = 75

GOAL_WEEK_TASKS = 15
#: Тест остаётся проверкой, поэтому цель по тестам низкая: тренировки
#: дают больше практики и не перегружают журнал.
GOAL_WEEK_TESTS = 1
GOAL_WEEK_PRACTICES = 3
GOAL_WEAK_TASKS = 3

#: Рейтинг прироста сравнивает последние тесты ученика с предыдущими.
#: Берём немного тестов, чтобы рейтинг обновлялся за 2–4 недели при обычном
#: темпе 1–2 теста в неделю, и не требовал «частых» проверок.
GROWTH_SAMPLE_TESTS = 6
GROWTH_MIN_TESTS = 2
GROWTH_RELIABLE_TESTS = 4

#: Сколько id кладём в один ``IN ()``: SQLite ограничен 999 параметрами.
_ID_CHUNK = 500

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
    def urgency(self) -> float:
        """Насколько срочно закрывать навык: остаток × приоритет.

        Освоенный навык даёт 0. Высокий приоритет увеличивает срочность в
        1.5 раза, низкий — уменьшает вдвое, поэтому важный навык обгоняет
        более слабый, но менее важный.
        """
        if self.mastered:
            return 0.0
        return skill_urgency(self.value, self.priority)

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
    def urgency(self) -> float:
        """Срочность номера: самый важный несформированный его навык.

        Номер тренируется целиком, поэтому номер с одним очень важным слабым
        навыком должен обгонять номер, у которого просто ниже средний процент:
        берём максимум по навыкам, а не среднее.
        """
        if self.mastered:
            return 0.0
        return max((item.urgency for item in self.items), default=0.0)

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
    #: Разминки и тренировки за период: в журнал не идут, но навыки и XP растят.
    practice_total: int = 0
    avg_score: float = 0.0
    best_score: int = 0
    perfect_tests: int = 0

    mastered_count: int = 0
    skills_total: int = 0
    skills: list[SkillGroup] = field(default_factory=list)

    week_solved: int = 0
    week_tests: int = 0
    week_practices: int = 0
    streak_weeks: int = 0

    goals: list[Goal] = field(default_factory=list)
    badges: list[Badge] = field(default_factory=list)
    recent_tests: list[TestSummary] = field(default_factory=list)

    last_test_date: str = ""
    unread_messages: int = 0

    #: Прирост по последним тестам и место в классе (если есть с чем сравнить).
    growth: GrowthInfo | None = None

    #: Созревшие повторения по расписанию (микронавыки из прошлых ошибок).
    due_skills: list[spaced_repetition.DueSkill] = field(default_factory=list)

    @property
    def due_count(self) -> int:
        return len(self.due_skills)

    @property
    def due_task_types(self) -> tuple[int, ...]:
        return tuple(
            dict.fromkeys(entry.task_type for entry in self.due_skills)
        )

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

    # ------------------------------------------------------------------ сад
    @property
    def plants_grown(self) -> int:
        """Сколько растений уже выращено целиком (0..4)."""
        return plant_progress.grown_count(self.plant_stage)

    @property
    def current_plant_stage(self) -> int:
        """Стадия текущего растения (0 — семечко, 6 — плоды)."""
        return plant_progress.current_stage(self.plant_stage)

    @property
    def active_plant_index(self) -> int | None:
        """Индекс текущего растения или ``None``, если сад собран."""
        return plant_progress.active_index(self.plant_stage)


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
    try:
        from app.core.db_pool import open_read_connection

        conn = open_read_connection(db_path, timeout=3)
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
    week_tests: int,
    messages_sent: int,
    replies_sent: int,
    questions_asked: int,
    practice_count: int,
    clean_tests: int,
    growth_events: int,
    theory_tasks: int,
    active_days: int,
    active_weeks: int,
    total_tasks: int,
    found_eggs: list | tuple = (),
) -> list[Badge]:
    """Собирает полный список достижений с отметкой «получено».

    Все счётчики приходят уже в границах учебного года (если он задан),
    поэтому награды за объём не тянут прошлогодние тесты.
    """
    accuracy = solved_total / total_tasks if total_tasks else 0.0
    defs = [
        # Тесты: частая серия небольших целей, чтобы награда была видна
        # уже после первых недель, а не только к концу года.
        ("first_test", "Первый шаг", "Пройти первый тест", "fa5s.flag-checkered", tests_total >= 1),
        ("tests_3", "Три теста", "Пройти 3 теста", "fa5s.flag", tests_total >= 3),
        ("tests_5", "Пять тестов", "Пройти 5 тестов", "fa5s.medal", tests_total >= 5),
        ("tests_10", "Десять тестов", "Пройти 10 тестов", "fa5s.award", tests_total >= 10),
        ("tests_15", "Пятнадцать тестов", "Пройти 15 тестов", "fa5s.ribbon", tests_total >= 15),
        ("tests_25", "Двадцать пять", "Пройти 25 тестов", "fa5s.trophy", tests_total >= 25),
        ("tests_50", "Полсотни тестов", "Пройти 50 тестов", "fa5s.crown", tests_total >= 50),
        ("tests_100", "Сто тестов", "Пройти 100 тестов", "fa5s.chess-queen", tests_total >= 100),
        # Решённые задания: основной счётчик объёма работы.
        ("solved_10", "Десять задач", "Решить 10 заданий", "fa5s.check", solved_total >= 10),
        (
            "solved_25",
            "Двадцать пять задач",
            "Решить 25 заданий",
            "fa5s.list-check",
            solved_total >= 25,
        ),
        ("solved_50", "Пятьдесят задач", "Решить 50 заданий", "fa5s.tasks", solved_total >= 50),
        (
            "solved_75",
            "Семьдесят пять задач",
            "Решить 75 заданий",
            "fa5s.clipboard-check",
            solved_total >= 75,
        ),
        ("solved_100", "Сто задач", "Решить 100 заданий", "fa5s.layer-group", solved_total >= 100),
        (
            "solved_250",
            "Двести пятьдесят",
            "Решить 250 заданий",
            "fa5s.mountain",
            solved_total >= 250,
        ),
        ("solved_500", "Пятьсот задач", "Решить 500 заданий", "fa5s.rocket", solved_total >= 500),
        (
            "solved_1000",
            "Тысяча задач",
            "Решить 1000 заданий",
            "fa5s.infinity",
            solved_total >= 1000,
        ),
        # Качество: ошибки не мешают получать награды за объём.
        ("perfect", "Без ошибок", "Сдать тест без ошибок", "fa5s.star", perfect_tests >= 1),
        (
            "perfect_3",
            "Три чистых теста",
            "Сдать 3 теста без ошибок",
            "fa5s.star-half-alt",
            perfect_tests >= 3,
        ),
        (
            "perfect_5",
            "Пять без ошибок",
            "Сдать 5 тестов без ошибок",
            "fa5s.medal",
            perfect_tests >= 5,
        ),
        (
            "perfect_10",
            "Десять без ошибок",
            "Сдать 10 тестов без ошибок",
            "fa5s.crown",
            perfect_tests >= 10,
        ),
        (
            "skill_1",
            "Навык освоен",
            "Довести навык до 85%",
            "fa5s.graduation-cap",
            mastered_count >= 1,
        ),
        ("skill_3", "Три навыка", "Освоить 3 навыка", "fa5s.brain", mastered_count >= 3),
        (
            "skill_5",
            "Пять навыков",
            "Освоить 5 навыков",
            "fa5s.project-diagram",
            mastered_count >= 5,
        ),
        ("skill_10", "Десять навыков", "Освоить 10 навыков", "fa5s.sitemap", mastered_count >= 10),
        # Регулярность.
        ("streak_3", "Не сдаваться", "Заниматься 3 недели подряд", "fa5s.fire", streak_weeks >= 3),
        (
            "streak_5",
            "Пять недель",
            "Заниматься 5 недель подряд",
            "fa5s.fire-alt",
            streak_weeks >= 5,
        ),
        (
            "streak_10",
            "Десять недель",
            "Заниматься 10 недель подряд",
            "fa5s.bolt",
            streak_weeks >= 10,
        ),
        (
            "week_15",
            "Ударная неделя",
            "Решить 15 заданий за неделю",
            "fa5s.bolt",
            week_solved >= GOAL_WEEK_TASKS,
        ),
        (
            "week_30",
            "Марафон недели",
            "Решить 30 заданий за неделю",
            "fa5s.rocket",
            week_solved >= 30,
        ),
        (
            "week_tests_3",
            "Три теста за неделю",
            "Пройти 3 теста за одну неделю",
            "fa5s.calendar-week",
            week_tests >= 3,
        ),
        # Усердие: тренировки, теория и разные дни занятий.
        (
            "perseverance",
            "Настойчивость",
            "Пройти разминку или тренировку: «Мой прогресс» → "
            "«Разминка · 3 задания» или «Потренировать» у слабого задания.",
            "fa5s.dumbbell",
            practice_count >= 1,
        ),
        (
            "practice_3",
            "Три тренировки",
            "Пройти 3 разминки или тренировки",
            "fa5s.dumbbell",
            practice_count >= 3,
        ),
        (
            "practice_10",
            "Десять тренировок",
            "Пройти 10 разминок или тренировок",
            "fa5s.dumbbell",
            practice_count >= 10,
        ),
        (
            "theory_5",
            "Теория в помощь",
            "Использовать теорию при решении 5 заданий",
            "fa5s.book-open",
            theory_tasks >= 5,
        ),
        (
            "theory_10",
            "Теория в деле",
            "Использовать теорию при решении 10 заданий",
            "fa5s.book-open",
            theory_tasks >= 10,
        ),
        (
            "theory_50",
            "Теория освоена",
            "Использовать теорию при решении 50 заданий",
            "fa5s.book",
            theory_tasks >= 50,
        ),
        (
            "active_days_10",
            "Усердие",
            "Пройти тесты в 10 разных дней учебного года",
            "fa5s.calendar-check",
            active_days >= 10,
        ),
        (
            "active_weeks_10",
            "Постоянство",
            "Заниматься в 10 разных неделях учебного года",
            "fa5s.calendar-alt",
            active_weeks >= 10,
        ),
        # Точность.
        (
            "accuracy_80",
            "Точность 80%",
            "Решить не меньше 80% заданий, если в тестах было 10+ заданий",
            "fa5s.bullseye",
            total_tasks >= 10 and accuracy >= 0.8,
        ),
        (
            "accuracy_90",
            "Точность 90%",
            "Решить не меньше 90% заданий, если в тестах было 20+ заданий",
            "fa5s.crosshairs",
            total_tasks >= 20 and accuracy >= 0.9,
        ),
        (
            "focus",
            "Собранность",
            "Пройти тест без замечаний античита: не отвлекаться, не отвечать "
            "слишком быстро, уложиться во время и заполнить все задания.",
            "fa5s.crosshairs",
            clean_tests >= 1,
        ),
        (
            "clean_3",
            "Три собранных теста",
            "Пройти 3 теста без замечаний античита",
            "fa5s.shield-alt",
            clean_tests >= 3,
        ),
        (
            "growth",
            "Рост",
            "Улучшить точность следующего теста не меньше чем на 10 "
            "процентных пунктов по сравнению с предыдущим.",
            "fa5s.chart-line",
            growth_events >= 1,
        ),
        (
            "growth_3",
            "Три рывка",
            "Улучшить точность на 10 п.п. три раза за год",
            "fa5s.chart-area",
            growth_events >= 3,
        ),
        # Общение с учителем.
        (
            "letter",
            "Письмо учителю",
            "Написать учителю в кабинете: «Мой прогресс» → «Почта» → "
            "«Чат с учителем».",
            "fa5s.envelope",
            messages_sent >= 1,
        ),
        (
            "letter_3",
            "Три письма",
            "Написать учителю 3 письма в «Почте»",
            "fa5s.envelope-open-text",
            messages_sent >= 3,
        ),
        (
            "reply",
            "Ответ учителю",
            "Ответить на письмо учителя в чате: кнопка «Ответить» под "
            "сообщением.",
            "fa5s.reply",
            replies_sent >= 1,
        ),
        (
            "reply_3",
            "Три ответа",
            "Ответить на 3 письма учителя",
            "fa5s.reply-all",
            replies_sent >= 3,
        ),
        (
            "curiosity",
            "Почемучка",
            "Задать в чате с учителем вопрос по теме — сообщение с «?».",
            "fa5s.search",
            questions_asked >= 1,
        ),
        (
            "questions_3",
            "Три вопроса",
            "Задать учителю 3 вопроса в чате",
            "fa5s.comments",
            questions_asked >= 3,
        ),
    ]
    # Пасхалки: обычные достижения, но название подсказывает, где искать.
    # Найденность хранится по ученику в cabinet_prefs, а не в истории тестов.
    found_set = {str(key) for key in found_eggs}
    for egg in egg_registry.BADGE_EGGS:
        defs.append(
            (
                f"egg_{egg.key}",
                egg.title,
                "Пасхалка. " + egg.hint,
                egg.icon,
                egg.key in found_set,
            )
        )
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

    ``academic_year`` ограничивает текущим учебным годом последние тесты,
    средний балл, достижения и навыки. По умолчанию берётся значение из
    «Настройка → Год и школа». Без года профиль считается по всей истории.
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
        stored_skills: dict[int, float] = {}
        for key, value in raw_skills.items():
            try:
                stored_skills[int(key)] = _clamp(value)
            except (TypeError, ValueError):
                continue

        tests = _load_tests(
            conn, int(student_id), today or date.today(), academic_year
        )
        # students.skills копится за все годы. Если задан учебный год, карту
        # навыков восстанавливаем из тестов этого года, иначе прошлогодние
        # значения попадают в XP, достижения и цель «слабое задание».
        student_skills = tests["skills"] if academic_year else stored_skills

        profile.raw_skills = dict(student_skills)
        profile.skills, profile.mastered_count, profile.skills_total = _skill_groups(
            conn, student_skills
        )
        # Очередь повторения восстанавливается из истории: тренировки и тесты
        # текущего учебного года. Ошибка чтения не должна ломать кабинет.
        try:
            profile.due_skills = list(
                spaced_repetition.student_repetition(
                    db_path,
                    int(student_id),
                    today=today or date.today(),
                    academic_year=academic_year,
                ).due
            )
        except Exception:
            profile.due_skills = []

        profile.recent_tests = tests["recent"]
        profile.tests_total = tests["count"]
        profile.practice_total = tests["practice_count"]
        profile.solved_total = tests["solved"]
        profile.perfect_tests = tests["perfect"]
        profile.best_score = tests["best"]
        profile.avg_score = tests["avg"]
        profile.last_test_date = tests["last_date"]
        profile.week_solved = tests["week_solved"]
        profile.week_tests = tests["week_tests"]
        profile.week_practices = tests["week_practices"]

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
        message_stats = _load_message_stats(
            conn, [int(student_id)], academic_year
        ).get(int(student_id), {"sent": 0, "replies": 0, "questions": 0})
        # Практики уже посчитаны в _load_tests: отдельный запрос по той же
        # таблице дублировал бы скан истории.
        practice_count = int(tests.get("practice_count", 0))
        profile.badges = _badges(
            tests_total=profile.tests_total,
            solved_total=profile.solved_total,
            perfect_tests=profile.perfect_tests,
            mastered_count=profile.mastered_count,
            streak_weeks=profile.streak_weeks,
            week_solved=profile.week_solved,
            week_tests=profile.week_tests,
            messages_sent=int(message_stats["sent"]),
            replies_sent=int(message_stats["replies"]),
            questions_asked=int(message_stats["questions"]),
            practice_count=practice_count,
            clean_tests=int(tests["clean_tests"]),
            growth_events=int(tests["growth_events"]),
            theory_tasks=int(tests["theory_tasks"]),
            active_days=int(tests["active_days"]),
            active_weeks=int(tests["active_weeks"]),
            total_tasks=int(tests["total_tasks"]),
            found_eggs=personal.get("eggs") or [],
        )
        profile.unread_messages = _unread_messages(conn, int(student_id))
        return profile
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def load_quick_stats(
    student_id: int,
    filepath: str,
    *,
    academic_year: str | None = None,
) -> dict:
    """Компактный счётчик «Тестов: N · Навыки: X%» для окна тестирования.

    Один SELECT по строке ученика: подзапросы считают тесты и справочник
    навыков, JSON ``skills`` разбирается в Python. Тяжёлый
    :func:`load_profile` здесь не нужен: счётчик показывается при выборе
    ученика и не должен сканировать историю и сообщения.

    ``skills`` — накопленное поле ``students.skills``: оно обновляется при
    каждом сохранении теста и тренировки, поэтому процент совпадает с
    кабинетом без пересчёта истории.
    """
    result = {
        "tests": 0,
        "skills_total": 0,
        "skills_mastered": 0,
        "skills_percent": 0,
    }
    if academic_year is None:
        academic_year = settings_repo.get_current_academic_year(filepath)
        if not academic_year:
            academic_year = str(getattr(_state, "current_academic_year", "") or "")
    academic_year = str(academic_year or "").strip()

    db_path = os.path.join(filepath, "database.db")
    conn = _connect_readonly(db_path)
    if conn is None:
        return result
    try:
        params: list = []
        year_sql = ""
        if academic_year:
            year_sql = (
                " AND COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ?"
            )
            params.append(academic_year)
        params.append(int(student_id))
        row = conn.execute(
            "SELECT "
            "(SELECT COUNT(*) FROM test_history th WHERE th.student_id = s.id "
            "AND COALESCE(th.blocked, 0) = 0"
            f"{year_sql}) AS tests, "
            "COALESCE(s.skills, '{}') AS skills, "
            "(SELECT COUNT(*) FROM skills WHERE COALESCE(task_type, 0) > 0) "
            "AS skills_total "
            "FROM students s WHERE s.id = ?",
            params,
        ).fetchone()
        if row is None:
            return result

        try:
            raw_skills = json.loads(row["skills"] or "{}")
        except (ValueError, TypeError):
            raw_skills = {}
        if not isinstance(raw_skills, dict):
            raw_skills = {}

        total = int(row["skills_total"] or 0)
        mastered = 0
        for value in raw_skills.values():
            try:
                if _clamp(value) >= MASTERED_THRESHOLD:
                    mastered += 1
            except (TypeError, ValueError):
                continue
        # В JSON могут остаться навыки, которых уже нет в справочнике:
        # счётчик не должен показывать больше 100%.
        mastered = min(mastered, total) if total else 0
        result.update(
            tests=int(row["tests"] or 0),
            skills_total=total,
            skills_mastered=mastered,
            skills_percent=int(round(mastered * 100 / total)) if total else 0,
        )
        return result
    except sqlite3.Error:
        return result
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


def _task_skill_map(
    conn: sqlite3.Connection, task_ids: list[str]
) -> dict[str, list[int]]:
    """Навыки заданий одним запросом на чанк: ``task_id`` → ``[skill_id]``."""
    mapping: dict[str, list[int]] = {}
    unique = list(dict.fromkeys(task_ids))
    for start in range(0, len(unique), 400):
        part = unique[start : start + 400]
        placeholders = ",".join("?" for _ in part)
        try:
            rows = conn.execute(
                f"SELECT task_id, skill_id FROM task_skills "
                f"WHERE task_id IN ({placeholders})",
                part,
            ).fetchall()
        except sqlite3.Error:
            continue
        for task_id, skill_id in rows:
            mapping.setdefault(str(task_id), []).append(int(skill_id))
    return mapping


def _solved_skill_items(tasks: dict) -> list[tuple[str, bool]]:
    """Решённые задания теста как ``(task_id, была ли теория)``."""
    items: list[tuple[str, bool]] = []
    for number, item in tasks.items():
        if not isinstance(item, dict):
            continue
        if not int(item.get("is_solved") or 0):
            continue
        image = str(item.get("image") or "")
        if not image:
            continue
        task_num = slot_task_number(number, item)
        if task_num is None:
            continue
        items.append(
            (f"{task_num}/{image}", slot_theory_used(item))
        )
    return items


def _skills_from_mapping(
    items: list[tuple[str, bool]], mapping: dict[str, list[int]]
) -> dict[int, float]:
    """Накапливает навыки по готовой карте ``task_id`` → ``[skill_id]``."""
    skills: dict[int, float] = {}
    for task_id, theory_used in items:
        step = skill_step(theory_used)
        for skill_id in set(mapping.get(task_id, ())):
            skills[skill_id] = round(min(1.0, skills.get(skill_id, 0.0) + step), 2)
    return skills


def _skills_from_items(
    conn: sqlite3.Connection, items: list[tuple[str, bool]]
) -> dict[int, float]:
    """Восстанавливает навыки по решённым заданиям за период.

    Шаг совпадает с сохранением теста: +0,2 за задание, +0,15 если была
    использована теория, но не выше 1,0. Так значения за учебный год не
    тянут прошлогодние накопления из ``students.skills``.
    """
    if not items:
        return {}
    mapping = _task_skill_map(conn, [task_id for task_id, _ in items])
    return _skills_from_mapping(items, mapping)


def _load_tests(
    conn: sqlite3.Connection,
    student_id: int,
    today: date,
    academic_year: str = "",
) -> dict:
    empty = {
        "count": 0,
        "practice_count": 0,
        "solved": 0,
        "perfect": 0,
        "best": 0,
        "avg": 0.0,
        "last_date": "",
        "week_solved": 0,
        "week_tests": 0,
        "week_practices": 0,
        "dates": [],
        "recent": [],
        "week_items": [],
        "skills": {},
        "clean_tests": 0,
        "growth_events": 0,
        "total_tasks": 0,
        "theory_tasks": 0,
        "active_days": 0,
        "active_weeks": 0,
    }
    sql = (
        "SELECT th.id AS id, th.test_date AS test_date, "
        "COALESCE(th.duration, '') AS duration, "
        "COALESCE(th.total_score, 0) AS total_score, "
        "COALESCE(th.grade, 0) AS grade, "
        "COALESCE(th.tasks, '{}') AS tasks, "
        "COALESCE(th.anti_cheat, '') AS anti_cheat, "
        f"({_PRACTICE_SQL}) AS is_practice "
        "FROM test_history th "
        "LEFT JOIN students s ON s.id = th.student_id "
        "WHERE th.student_id = ? "
        f"AND (COALESCE(th.blocked, 0) = 0 OR {_PRACTICE_SQL})"
    )
    params: list = [student_id]
    if academic_year:
        sql += " AND COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ?"
        params.append(academic_year)
    sql += " ORDER BY th.test_date, th.id"
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error:
        return empty
    if not rows:
        return empty

    week_start = _week_start(today)

    tests_count = 0
    practice_count = 0
    solved = 0
    perfect = 0
    best = 0
    total_score_sum = 0
    dates: list[date] = []
    week_solved = 0
    week_tests = 0
    week_practices = 0
    week_items: list[tuple[int, str]] = []
    recent: list[TestSummary] = []
    skill_items: list[tuple[str, bool]] = []
    clean_tests = 0
    total_tasks = 0
    theory_tasks = 0
    accuracies: list[float] = []
    last_test_date = ""

    for row in rows:
        is_practice = bool(row["is_practice"])
        tasks = _tasks_of(row)
        score = int(row[3] or 0)
        total = len(tasks)
        task_solved = sum(1 for item in tasks.values() if int(item.get("is_solved") or 0))
        # Решённые задания практики идут в объём, навыки и XP, но не в
        # качество тестов: оценку и средний балл формирует только тест.
        solved += task_solved
        total_tasks += total
        if is_practice:
            practice_count += 1
        else:
            tests_count += 1
            total_score_sum += score
            best = max(best, score)
            if total and score >= total:
                perfect += 1
            if _is_clean_test(tasks, row["anti_cheat"]):
                clean_tests += 1
            accuracy = _test_accuracy(tasks)
            if accuracy is not None:
                accuracies.append(accuracy)

        for item in tasks.values():
            if not isinstance(item, dict):
                continue
            try:
                used_theory = int(item.get("theory_used") or 0) > 0
            except (TypeError, ValueError):
                continue
            if used_theory and str(item.get("answer") or "").strip():
                theory_tasks += 1

        test_date = _parse_date(row["test_date"])
        if test_date is not None:
            dates.append(test_date)

        if not is_practice:
            last_test_date = str(row["test_date"] or "")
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
            week_solved += task_solved
            if is_practice:
                week_practices += 1
            else:
                week_tests += 1
            for number, item in tasks.items():
                if not isinstance(item, dict):
                    continue
                if int(item.get("is_solved") or 0) and item.get("image"):
                    task_num = slot_task_number(number, item)
                    if task_num is not None:
                        week_items.append((task_num, str(item["image"])))

        if academic_year:
            skill_items.extend(_solved_skill_items(tasks))

    recent = list(reversed(recent))
    return {
        "count": tests_count,
        "practice_count": practice_count,
        "solved": solved,
        "perfect": perfect,
        "best": best,
        "avg": total_score_sum / tests_count if tests_count else 0.0,
        "last_date": last_test_date,
        "week_solved": week_solved,
        "week_tests": week_tests,
        "week_practices": week_practices,
        "dates": dates,
        "recent": recent,
        "week_items": week_items,
        "skills": _skills_from_items(conn, skill_items) if academic_year else {},
        "clean_tests": clean_tests,
        "growth_events": _growth_events(accuracies),
        "total_tasks": total_tasks,
        "theory_tasks": theory_tasks,
        "active_days": len(set(dates)),
        "active_weeks": len({(d.isocalendar()[0], d.isocalendar()[1]) for d in dates}),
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


def _is_clean_test(tasks: dict, raw_anti_cheat) -> bool:
    """Тест прошёл без замечаний античита и с заполненными ответами."""
    if not isinstance(tasks, dict) or len(tasks) < 3:
        return False
    answers = [
        str(item.get("answer") or "")
        for item in tasks.values()
        if isinstance(item, dict)
    ]
    if len(answers) != len(tasks) or any(not answer.strip() for answer in answers):
        return False
    try:
        report = json.loads(raw_anti_cheat or "{}")
    except (TypeError, ValueError):
        return False
    if not isinstance(report, dict) or not report:
        return False
    try:
        if int(report.get("focus_lost_count") or 0) > 0:
            return False
    except (TypeError, ValueError):
        return False
    return not report.get("fast_answers") and not report.get("overtime")


def _growth_events(accuracies: list[float]) -> int:
    """Сколько раз точность выросла на 10 п.п. между соседними тестами."""
    events = 0
    previous: float | None = None
    for accuracy in accuracies:
        if previous is not None and accuracy - previous >= 0.1 - 1e-9:
            events += 1
        previous = accuracy
    return events


def _year_date_range(academic_year: str) -> tuple[str, str] | None:
    """Границы учебного года для дат сообщений или ``None``."""
    year = str(academic_year or "").strip()
    if not year:
        return None
    try:
        return settings_repo.academic_year_to_date_range(year)
    except (ValueError, IndexError, AttributeError):
        return None


def _load_message_stats(
    conn: sqlite3.Connection,
    student_ids: list[int] | None,
    academic_year: str = "",
) -> dict[int, dict[str, int]]:
    """Сообщения учеников: всего, ответы учителю и вопросы.

    Считается одним запросом (или несколькими чанками) и не зависит от
    того, прочитал ли учитель сообщение: достижение выдаётся за действие.
    """
    result: dict[int, dict[str, int]] = {}
    ids = None if student_ids is None else [int(sid) for sid in student_ids]
    if ids is not None and not ids:
        return result

    where = (
        " WHERE m.sender_type = 'student'"
        " AND (TRIM(COALESCE(m.message_text, '')) <> ''"
        " OR COALESCE(m.task_image, '') <> '')"
    )
    try:
        message_columns = {
            str(row[1]) for row in conn.execute("PRAGMA table_info(messages)")
        }
    except sqlite3.Error:
        message_columns = set()
    if "review_test_id" in message_columns:
        # Письма о решённых вариантах учителя — служебные: они не должны
        # засчитываться ученику как «отправленное сообщение» или «ответ».
        where += " AND COALESCE(m.review_test_id, 0) = 0"
    year_range = _year_date_range(academic_year)
    params: list = []
    if year_range is not None:
        where += " AND substr(m.timestamp, 1, 10) BETWEEN ? AND ?"
        params.extend(year_range)

    if ids is None:
        parts: list[list[int] | None] = [None]
    else:
        parts = [ids[start : start + _ID_CHUNK] for start in range(0, len(ids), _ID_CHUNK)]

    for part in parts:
        chunk_where = where
        chunk_params = list(params)
        if part is not None:
            placeholders = ",".join("?" for _ in part)
            chunk_where += f" AND m.student_id IN ({placeholders})"
            chunk_params.extend(part)
        sql = (
            "SELECT m.student_id AS student_id, COUNT(*) AS sent, "
            "COALESCE(SUM(CASE WHEN p.sender_type = 'teacher' THEN 1 ELSE 0 END), 0) "
            "AS replies, "
            "COALESCE(SUM(CASE WHEN instr(COALESCE(m.message_text, ''), '?') > 0 "
            "THEN 1 ELSE 0 END), 0) AS questions "
            "FROM messages m "
            "LEFT JOIN messages p ON p.message_id = m.reply_to_message_id"
            f"{chunk_where} GROUP BY m.student_id"
        )
        try:
            rows = conn.execute(sql, chunk_params).fetchall()
        except sqlite3.Error:
            # На старой базе ещё нет reply_to_message_id: считаем письма и
            # вопросы, а ответы оставляем нулевыми.
            fallback = (
                "SELECT student_id AS student_id, COUNT(*) AS sent, 0 AS replies, "
                "COALESCE(SUM(CASE WHEN instr(COALESCE(message_text, ''), '?') "
                "> 0 THEN 1 ELSE 0 END), 0) AS questions "
                "FROM messages m"
                f"{chunk_where.replace('m.', '')} GROUP BY student_id"
            )
            try:
                rows = conn.execute(fallback, chunk_params).fetchall()
            except sqlite3.Error:
                continue
        for row in rows:
            result[int(row["student_id"])] = {
                "sent": int(row["sent"] or 0),
                "replies": int(row["replies"] or 0),
                "questions": int(row["questions"] or 0),
            }
    return result


def _load_practice_counts(
    conn: sqlite3.Connection,
    student_ids: list[int] | None,
    academic_year: str = "",
) -> dict[int, int]:
    """Сколько разминок и тренировок прошёл каждый ученик."""
    result: dict[int, int] = {}
    ids = None if student_ids is None else [int(sid) for sid in student_ids]
    if ids is not None and not ids:
        return result

    where = f" WHERE {_PRACTICE_SQL}"
    params: list = []
    if academic_year:
        where += (
            " AND COALESCE(NULLIF(th.academic_year, ''), s.academic_year, '') = ?"
        )
        params.append(academic_year)

    if ids is None:
        parts: list[list[int] | None] = [None]
    else:
        parts = [ids[start : start + _ID_CHUNK] for start in range(0, len(ids), _ID_CHUNK)]

    for part in parts:
        chunk_where = where
        chunk_params = list(params)
        if part is not None:
            placeholders = ",".join("?" for _ in part)
            chunk_where += f" AND th.student_id IN ({placeholders})"
            chunk_params.extend(part)
        sql = (
            "SELECT th.student_id AS student_id, COUNT(*) AS practice_count "
            "FROM test_history th "
            "LEFT JOIN students s ON s.id = th.student_id"
            f"{chunk_where} GROUP BY th.student_id"
        )
        try:
            rows = conn.execute(sql, chunk_params).fetchall()
        except sqlite3.Error:
            continue
        for row in rows:
            result[int(row["student_id"])] = int(row["practice_count"] or 0)
    return result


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
            title=f"Пройти {GOAL_WEEK_TESTS} тест",
            done=int(tests.get("week_tests", 0)),
            target=GOAL_WEEK_TESTS,
            hint="за неделю",
        ),
        Goal(
            key="week_practices",
            title=f"Потренироваться {GOAL_WEEK_PRACTICES} раза",
            done=int(tests.get("week_practices", 0)),
            target=GOAL_WEEK_PRACTICES,
            hint="разминка или тренировка",
            kind="practices",
        ),
    ]

    weak = (
        max(groups, key=lambda item: (item.urgency, -item.value))
        if groups
        else None
    )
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
                f"в первую очередь: {weak.percent}% · освоено "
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
