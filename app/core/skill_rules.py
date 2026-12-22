"""Общие правила начисления навыков и нумерации заданий в слотах.

``tasks`` в записи теста — словарь ``{позиция: слот}``. Позиция слота
всегда идёт с 1 по число заданий варианта (``"1".."N"``), но настоящий
номер задания может отличаться: в разминке, тренировке или практике
задания идут вперемешку, а один номер может встретиться несколько раз.
Поэтому новый слот хранит явный ``task_number``, а старые записи без него
разбираются по позиционному ключу — как это делали до появления поля.

Шаг навыка тоже задаётся в одном месте: решённое задание даёт ``+0.2``,
а с открытой теорией — ``+0.15`` (теория сама по себе считается навыком,
поэтому шаг не отменяется, а уменьшается). Ограничение ``1.0`` и
округление остаются на вызывающей стороне.
"""

from __future__ import annotations

from typing import Any

#: Шаг освоения микронавыка за решённое задание.
SKILL_STEP_SOLVED = 0.2
#: Шаг освоения микронавыка за решённое задание с использованной теорией.
SKILL_STEP_SOLVED_WITH_THEORY = 0.15

#: Подписи уровня освоения микронавыка: (порог, текст).
SKILL_LEVEL_LABELS = (
    (0.85, "освоен"),
    (0.60, "хорошо"),
    (0.30, "начальный"),
)


def level_label(value: float) -> str:
    """Подпись уровня освоения по значению ``0..1``."""
    for threshold, label in SKILL_LEVEL_LABELS:
        if value >= threshold:
            return label
    return "не сформирован"


def skill_step(theory_used: Any) -> float:
    """Шаг навыка за решённое задание: ``0.15`` с теорией, иначе ``0.2``."""
    return SKILL_STEP_SOLVED_WITH_THEORY if theory_used else SKILL_STEP_SOLVED


def theory_used(slot: Any) -> bool:
    """Была ли открыта теория у слота задания."""
    if not isinstance(slot, dict):
        return False
    raw = slot.get("theory_used", 0)
    try:
        return int(raw or 0) > 0
    except (TypeError, ValueError):
        return bool(raw)


def task_number(key: Any, slot: Any = None) -> int | None:
    """Настоящий номер задания слота.

    Сначала берётся явный ``slot["task_number"]`` (новые записи и
    ``tasks_payload``). Если его нет или он некорректен — позиционный ключ
    словаря, как в старых записях. ``None``, если номер определить нельзя.
    """
    if isinstance(slot, dict):
        raw = slot.get("task_number")
        if raw is not None:
            try:
                number = int(raw)
            except (TypeError, ValueError):
                number = 0
            if number > 0:
                return number
    try:
        number = int(key)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


__all__ = [
    "SKILL_STEP_SOLVED",
    "SKILL_STEP_SOLVED_WITH_THEORY",
    "SKILL_LEVEL_LABELS",
    "level_label",
    "skill_step",
    "task_number",
    "theory_used",
]
