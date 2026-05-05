"""Сбор статистики для главного окна Flet.

Все функции UI-нейтральны (без tkinter/matplotlib) — повторяют логику
``app/ui/main_panel.py`` (старый MainPanel), но возвращают чистые
данные, которые отрисовываются Flet-графиками в
``fapp/views/main_charts.py``.

Источники данных идентичны старому UI, чтобы значения были один-в-один:

* ``app.core.test_history_repo.iter_legacy_lines`` — построчное чтение
  ``test_history`` (то же, что ``MainPanel`` использует напрямую).
* ``app.core.tasks_repository.count_tasks`` — счётчик банка заданий.
* ``students``-таблицу читаем точечно через ``sqlite3``, чтобы не тащить
  ``app.core.data_manager`` (тот пулит ``tk`` через ``app._deps``).

Любая ошибка БД глушится (best-effort) — UI должен показать «нет данных»,
а не падать. Так же ведёт себя оригинальный ``MainPanel``.
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core import test_history_repo  # noqa: E402  (re-use core)
from app.core.tasks_repository import count_tasks  # noqa: E402  (re-use core)


# --------------------------------------------------------------------- helpers

def _db_path(filepath: str) -> str:
    """Возвращает путь к ``database.db``; пустая строка если ``filepath`` пуст."""
    return os.path.join(filepath, "database.db") if filepath else ""


def _parse_date(value: str | None) -> date | None:
    """Парсит ``YYYY-MM-DD`` в ``date`` или возвращает ``None`` при ошибке."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except Exception:
        return None


# --------------------------------------------------------------- ax1: solutions

def gather_solutions_statistics(
    base_path: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[int], list[float]]:
    """Возвращает (номера заданий 1..10, % решённых) за интервал.

    ``base_path`` — рабочий каталог приложения (там лежит ``database.db``).
    Если ``date_from`` / ``date_to`` заданы, учитываются только записи
    с датой в этом диапазоне (включительно).
    """
    db_path = _db_path(base_path)
    solved_count = [0] * 10
    total_count = [0] * 10

    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) <= 37:
                continue
            if parts[0].startswith("#"):
                continue

            if date_from or date_to:
                try:
                    record_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                except Exception:
                    continue
                if date_from and record_date < date_from:
                    continue
                if date_to and record_date > date_to:
                    continue

            answers = parts[27:37]
            for i, answer in enumerate(answers):
                if answer.strip():
                    total_count[i] += 1
                if answer == "1":
                    solved_count[i] += 1
    except Exception:
        pass

    percentages: list[float] = []
    for i in range(10):
        if total_count[i] > 0:
            percentages.append(round((solved_count[i] / total_count[i]) * 100, 1))
        else:
            percentages.append(0.0)

    return list(range(1, 11)), percentages


def gather_default_periods() -> tuple[date, date, date, date]:
    """Возвращает (start_60, end_60, start_30, end_30) — два соседних
    периода по 30 дней, заканчивающихся сегодня. Совпадает с поведением
    старого ``MainPanel`` (последние 30 дней vs. предыдущие 30 дней)."""
    today = datetime.now().date()
    start_60 = today - timedelta(days=60)
    start_30 = today - timedelta(days=30)
    return start_60, start_30, start_30, today


# --------------------------------------------------------------- info banner

@dataclass(frozen=True)
class TopBarStats:
    """Снимок данных для info-баннера главного экрана.

    Повторяет строку ``info_text`` из старого ``app/ui/main_panel.py``
    (строка ~587):
        «Заданий в тренажёре: N. Самый трудолюбивый: ФИ (M шт). Тестов
         пройдено: K. Версия V.»

    Все поля считаются один раз при сборке UI; перерисовываются на
    смене данных через явный пересчёт (UI-слою решать когда).
    """

    task_count: int
    """Сколько заданий в таблице ``tasks`` (минус 1, как в старом UI —
    исторически tasks хранит «нулевую» запись-шаблон)."""

    top_student_name: str
    """ФИ самого трудолюбивого ученика (``«Имя Фамилия»``); либо
    ``«Нет данных»``, если истории нет."""

    top_student_tests: int
    """Сколько тестов прошёл top-student. ``0``, если данных нет."""

    total_tests: int
    """Всего пройдённых тестов (без `#`-закомментированных строк)."""


def compute_top_bar_stats(filepath: str) -> TopBarStats:
    """Считает четыре числа для info-полоски главного экрана.

    Аналог блока в ``MainPanel.__init__`` (строки ~135-148, 525-535,
    540-573, 587), упакованного в одну функцию без tkinter / matplotlib.
    Любая ошибка БД → возвращаем разумный дефолт, чтобы UI не падал.
    """
    db_path = _db_path(filepath)

    # --- 1) количество заданий в таблице tasks --------------------
    task_count = 0
    try:
        if filepath:
            # ``count_tasks`` сама ленится, если БД нет — создаст пустую
            # таблицу. В старом ``MainPanel`` тут было ``count_f - 1`` —
            # это легаси из ещё более ранней версии, где задания читались
            # из текстового файла ``Otvet.txt`` с одной служебной строкой
            # сверху. После миграции на таблицу ``tasks`` (commit ea67726)
            # никаких служебных строк нет — каждая запись это реальное
            # задание, поэтому вычитание -1 даёт заниженный (а на пустой
            # БД — отрицательный) результат. Берём count_tasks как есть.
            task_count = max(0, int(count_tasks(filepath)))
    except Exception:
        task_count = 0

    # --- 2) самый трудолюбивый + всего тестов ---------------------
    test_counts: Counter[str] = Counter()
    total_tests = 0
    try:
        if db_path and os.path.exists(db_path):
            for line in test_history_repo.iter_legacy_lines(db_path):
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("#"):
                    continue
                total_tests += 1

                parts = stripped.split("|")
                if len(parts) <= 6:
                    continue
                full_name_key = (
                    f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"
                ).strip()
                if full_name_key:
                    test_counts[full_name_key] += 1
    except Exception:
        pass

    top_name = "Нет данных"
    top_count = 0
    if test_counts:
        try:
            most_common_key, most_common_value = max(
                test_counts.items(), key=lambda kv: kv[1]
            )
            parts = most_common_key.split()
            top_name = (
                f"{parts[0]} {parts[1]}" if len(parts) >= 2 else most_common_key
            )
            top_count = int(most_common_value)
        except Exception:
            top_name = "Нет данных"
            top_count = 0

    return TopBarStats(
        task_count=task_count,
        top_student_name=top_name,
        top_student_tests=top_count,
        total_tests=total_tests,
    )


# ----------------------------------------------------- students for ax2/ax5

@dataclass(frozen=True)
class StudentSnapshot:
    """Срез данных по ученику для рейтинговых графиков (ax2 / ax5).

    Поля 1:1 повторяют ключи словаря, который старый ``MainPanel``
    собирает из ``read_students_from_db`` + ``test_counts``.
    """

    name: str          # ``«Фамилия Имя»`` (короткая форма для подписей)
    klass: str         # класс, например ``«9А»``
    avg: float         # средний балл (``students.avg``)
    count: int         # сколько тестов прошёл за период фильтра
    level: int         # уровень (``students.level``)
    score: float       # комплексный рейтинг (см. ``compute_complex_score``)


def _read_students(filepath: str) -> list[dict]:
    """Читает таблицу ``students`` напрямую через sqlite3.

    Возвращает список словарей с теми же ключами, что
    ``app.core.data_manager.read_students_from_db``. Дублируем здесь,
    чтобы fapp оставался автономным от ``app/`` (тот тянет ``tk``).
    """
    db_path = _db_path(filepath)
    if not db_path or not os.path.exists(db_path):
        return []
    try:
        conn = sqlite3.connect(db_path)
        try:
            rows = conn.execute(
                "SELECT COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
                "COALESCE(avg, 0.0), COALESCE(level, 0), id "
                "FROM students ORDER BY klass, lname, fname"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []

    return [
        {
            "klass": row[0] or "",
            "lname": row[1] or "",
            "fname": row[2] or "",
            "och": row[3] or "",
            "avg": float(row[4]) if row[4] is not None else 0.0,
            "level": int(row[5]) if row[5] is not None else 0,
            "id": int(row[6]),
        }
        for row in rows
    ]


def _count_tests_per_student(
    filepath: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Counter[str]:
    """Сколько тестов прошёл каждый ученик (ключ = ``«Lname Fname Och»``).

    Фильтр по датам — как в ``MainPanel`` (по полю ``parts[2]`` в legacy
    строке ``test_history``).
    """
    db_path = _db_path(filepath)
    counts: Counter[str] = Counter()
    if not db_path or not os.path.exists(db_path):
        return counts

    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) <= 6:
                continue
            if parts[0].startswith("#"):
                continue

            if date_from or date_to:
                try:
                    record_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                except Exception:
                    continue
                if date_from and record_date < date_from:
                    continue
                if date_to and record_date > date_to:
                    continue

            full_name_key = (
                f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}"
            ).strip()
            if full_name_key:
                counts[full_name_key] += 1
    except Exception:
        pass
    return counts


def _build_student_snapshots(
    filepath: str,
    date_from: date | None,
    date_to: date | None,
) -> list[StudentSnapshot]:
    """Строит полный список ``StudentSnapshot`` с уже посчитанным
    комплексным рейтингом — затем берётся top-N в ax2/ax5.

    Формула рейтинга 1:1 как в ``app/ui/main_panel.py`` (строка ~189):
        score = level/max_level * 0.5
              + count/max_count * 0.25
              + avg/max_avg     * 0.25
    """
    students = _read_students(filepath)
    if not students:
        return []

    test_counts = _count_tests_per_student(filepath, date_from, date_to)

    raw: list[dict] = []
    for s in students:
        full_name_key = f"{s['lname']} {s['fname']} {s['och']}".strip()
        short_name = f"{s['lname']} {s['fname']}".strip()
        cnt = test_counts.get(full_name_key, 0)
        raw.append(
            {
                "name": short_name,
                "klass": s["klass"],
                "avg": float(s["avg"]),
                "count": cnt,
                "level": int(s["level"]),
            }
        )

    max_level = max((s["level"] for s in raw), default=2)
    max_count = max((s["count"] for s in raw), default=1)
    max_avg = max((s["avg"] for s in raw), default=5.0)

    snapshots: list[StudentSnapshot] = []
    for s in raw:
        level_norm = s["level"] / max_level if max_level > 0 else 0.0
        count_norm = s["count"] / max_count if max_count > 0 else 0.0
        avg_norm = s["avg"] / max_avg if max_avg > 0 else 0.0
        score = level_norm * 0.5 + count_norm * 0.25 + avg_norm * 0.25
        snapshots.append(
            StudentSnapshot(
                name=s["name"],
                klass=s["klass"],
                avg=round(s["avg"], 2),
                count=s["count"],
                level=s["level"],
                score=round(score, 4),
            )
        )
    return snapshots


# ax2 -----------------------------------------------------------------------

def gather_top_students_by_rating(
    filepath: str,
    date_from: date | None = None,
    date_to: date | None = None,
    *,
    top_n: int = 5,
) -> list[StudentSnapshot]:
    """Топ-N учеников по комплексному рейтингу.

    Аналог графика ax2 из старого ``MainPanel``. Фильтр дат влияет
    только на компонент ``count`` (количество пройденных тестов за
    период) — остальные поля живут в ``students``.
    """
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
    """Топ-N учеников по среднему баллу (поле ``students.avg``).

    Аналог графика ax5. Сортировка идёт по ``avg`` (он у каждого ученика
    глобальный, без учёта периода), но колонка ``count`` (для подписи
    «(N шт)» в подписи) — отфильтрованная тем же диапазоном, что и
    ``ax2``: ``MainPanel`` использует один общий ``test_counts`` для
    обоих графиков.
    """
    snapshots = _build_student_snapshots(filepath, date_from, date_to)
    snapshots.sort(key=lambda s: s.avg, reverse=True)
    return snapshots[:top_n]


# ax3 ----------------------------------------------------- class averages

def gather_class_averages(filepath: str) -> list[tuple[str, float]]:
    """Средний балл по каждому классу (отсортировано по имени класса).

    Аналог ``Utils.collect_class_averages`` (без tk-зависимостей).
    """
    db_path = _db_path(filepath)
    if not db_path or not os.path.exists(db_path):
        return []

    class_scores: dict[str, list[float]] = defaultdict(list)
    try:
        conn = sqlite3.connect(db_path)
        try:
            rows = conn.execute(
                "SELECT COALESCE(klass, ''), COALESCE(avg, 0.0) FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []

    for class_name, avg in rows:
        class_scores[class_name].append(float(avg))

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
    """Сколько тестов прошёл каждый класс за период (отсортировано по классу).

    Учитываются только тесты учеников, реально присутствующих в таблице
    ``students`` — ровно как в ``Utils.collect_class_test_counts``.
    """
    db_path = _db_path(filepath)
    if not db_path or not os.path.exists(db_path):
        return []

    try:
        conn = sqlite3.connect(db_path)
        try:
            valid_ids = {row[0] for row in conn.execute("SELECT id FROM students").fetchall()}
            rows = conn.execute(
                "SELECT id, COALESCE(klass, ''), lname, fname, COALESCE(och, '') FROM students"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []

    if not valid_ids:
        return []

    student_id_map: dict[str, int] = {}
    for sid, class_name, lname, fname, och in rows:
        key = f"{class_name}|{lname}|{fname}|{och}"
        student_id_map[key] = int(sid)

    class_counts: dict[str, int] = {}
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) <= 6:
                continue
            if parts[0].startswith("#"):
                continue

            if date_from or date_to:
                try:
                    record_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                except Exception:
                    continue
                if date_from and record_date < date_from:
                    continue
                if date_to and record_date > date_to:
                    continue

            class_name = parts[3].strip()
            lname = parts[4].strip()
            fname = parts[5].strip()
            och = parts[6].strip()
            key = f"{class_name}|{lname}|{fname}|{och}"
            sid = student_id_map.get(key)
            if sid in valid_ids and class_name:
                class_counts[class_name] = class_counts.get(class_name, 0) + 1
    except Exception:
        pass

    return [(cls, class_counts[cls]) for cls in sorted(class_counts.keys())]


# ax4 -------------------------------------------------------- class skills

def gather_class_skills(filepath: str) -> list[tuple[str, float]]:
    """Средний % прогресса по навыкам в каждом классе.

    Аналог графика ax4 из ``MainPanel``: для каждого ученика читаем
    ``students.skills`` (JSON ``{skill_id: progress 0..1}``), берём
    активные (``progress > 0``), считаем средний прогресс ученика *
    100, затем усредняем по классу. Учеников без активных навыков
    в среднем по классу не учитываем (как в оригинале).
    """
    db_path = _db_path(filepath)
    if not db_path or not os.path.exists(db_path):
        return []

    try:
        conn = sqlite3.connect(db_path)
        try:
            rows = conn.execute(
                "SELECT COALESCE(klass, ''), COALESCE(skills, '') FROM students "
                "WHERE klass IS NOT NULL AND TRIM(klass) <> ''"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []

    class_totals: dict[str, list[float]] = defaultdict(list)
    for class_name, skills_raw in rows:
        if not skills_raw:
            continue
        try:
            skills_data = json.loads(skills_raw)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(skills_data, dict):
            continue
        active = [float(v) for v in skills_data.values() if isinstance(v, (int, float)) and v > 0]
        if not active:
            continue
        class_totals[class_name].append(sum(active) / len(active) * 100)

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
    """Кол-во пройденных тестов по датам за последние ``days`` дней,
    выборка с шагом ``step`` (10 точек по умолчанию: 0,3,6,…,27).

    Метки дат — ``«дд.мм»`` (как в старом ``MainPanel``: график рисуется
    через подвыборку, а не сплошной осью).
    """
    db_path = _db_path(filepath)
    if not db_path or not os.path.exists(db_path):
        return [
            (
                (datetime.now().date() - timedelta(days=days - 1) + timedelta(days=i)).strftime("%d.%m"),
                0,
            )
            for i in range(0, days, step)
        ]

    today = datetime.now().date()
    month_ago = today - timedelta(days=days - 1)

    daily: dict[str, int] = {}
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) <= 50:
                continue
            if parts[0].startswith("#"):
                continue
            try:
                test_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
            except Exception:
                continue
            if not (month_ago <= test_date <= today):
                continue
            label = test_date.strftime("%d.%m")
            daily[label] = daily.get(label, 0) + 1
    except Exception:
        pass

    out: list[tuple[str, int]] = []
    for i in range(0, days, step):
        d = month_ago + timedelta(days=i)
        label = d.strftime("%d.%m")
        out.append((label, daily.get(label, 0)))
    return out


def gather_class_theory_usage(
    filepath: str,
    *,
    days: int = 30,
) -> list[tuple[str, int]]:
    """Сколько раз была открыта теория в каждом классе за последние
    ``days`` дней (поле ``parts[50]`` в legacy ``test_history``).

    Аналог нижнего подграфика ax6 из ``MainPanel``.
    """
    db_path = _db_path(filepath)
    if not db_path or not os.path.exists(db_path):
        return []

    today = datetime.now().date()
    month_ago = today - timedelta(days=days - 1)

    class_theory: dict[str, int] = {}
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) <= 50:
                continue
            if parts[0].startswith("#"):
                continue
            try:
                test_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
            except Exception:
                continue
            if not (month_ago <= test_date <= today):
                continue
            class_name = parts[3].strip()
            theory_str = parts[50].strip()
            if not theory_str.isdigit():
                continue
            class_theory[class_name] = class_theory.get(class_name, 0) + int(theory_str)
    except Exception:
        pass

    return [(cls, class_theory[cls]) for cls in sorted(class_theory.keys())]
