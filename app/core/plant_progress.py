"""Правила роста сада: четыре растения по семь стадий.

В базе хранится только одно число — ``students.plant_stage``. Теперь это
суммарный прогресс сада от 0 до 28: семь стадий первого растения, семь
второго и так далее. Сколько растений уже выращено и на какой стадии
текущее, считается на чтении, поэтому новых записей в базу не нужно.
"""

from __future__ import annotations

#: Сколько стадий проходит одно растение.
STAGES_PER_PLANT = 7

#: Сколько растений всего в саду.
PLANTS_TOTAL = 4

#: Максимальный суммарный прогресс: 4 растения × 7 стадий.
MAX_STAGE = STAGES_PER_PLANT * PLANTS_TOTAL


def normalize_stage(value) -> int:
    """Приводит сохранённое значение к диапазону ``0..MAX_STAGE``."""
    try:
        total = int(value or 0)
    except (TypeError, ValueError):
        total = 0
    return max(0, min(MAX_STAGE, total))


def grown_count(value) -> int:
    """Сколько растений уже выращено целиком (0..4)."""
    return normalize_stage(value) // STAGES_PER_PLANT


def current_stage(value) -> int:
    """Стадия текущего растения (0 — семечко, 6 — плоды)."""
    return normalize_stage(value) % STAGES_PER_PLANT


def active_index(value) -> int | None:
    """Индекс текущего растения (0..3) или ``None``, если сад собран."""
    grown = grown_count(value)
    return grown if grown < PLANTS_TOTAL else None


def tests_left(value) -> int:
    """Сколько успешных тестов осталось до следующего растения."""
    if active_index(value) is None:
        return 0
    return STAGES_PER_PLANT - current_stage(value)


__all__ = [
    "MAX_STAGE",
    "PLANTS_TOTAL",
    "STAGES_PER_PLANT",
    "active_index",
    "current_stage",
    "grown_count",
    "normalize_stage",
    "tests_left",
]
