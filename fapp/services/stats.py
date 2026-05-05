"""Сбор статистики решений для главного окна Flet.

Логика повторяет ``MainPanel.gather_solutions_statistics`` из
``app/ui/main_panel.py`` (старого UI), но вытащена в чистую функцию,
которую можно вызывать без tkinter.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta

from app.core import test_history_repo  # noqa: E402  (re-use core)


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
