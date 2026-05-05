"""Сбор статистики решений для главного окна Flet.

Логика повторяет ``MainPanel.gather_solutions_statistics`` и сводный
info-баннер из ``app/ui/main_panel.py`` (старого UI), но вытащена в
чистые функции, которые можно вызывать без tkinter.
"""
from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core import test_history_repo  # noqa: E402  (re-use core)
from app.core.tasks_repository import count_tasks  # noqa: E402  (re-use core)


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
    db_path = os.path.join(base_path, "database.db")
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
    db_path = os.path.join(filepath, "database.db") if filepath else ""

    # --- 1) количество заданий в таблице tasks --------------------
    task_count = 0
    try:
        if filepath:
            # ``count_tasks`` сама ленится, если БД нет — создаст пустую
            # таблицу. Минус 1 как в старом info-баннере.
            task_count = max(0, int(count_tasks(filepath)) - 1)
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
