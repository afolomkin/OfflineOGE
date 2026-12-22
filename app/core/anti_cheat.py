"""Флаги самостоятельности выполнения теста.

Модуль ничего не пишет в базу: он собирает компактный отчёт по уже
посчитанным данным теста. Вызывающий код сохраняет результат в колонку
``test_history.anti_cheat`` (JSON), а интерфейс показывает расшифровку.

Проверки намеренно мягкие: это не обвинение, а повод посмотреть работу
внимательнее. Полностью запретить переключение окон средствами Qt нельзя,
поэтому уходы из окна только считаются и отмечаются — в целом по тесту и
по каждому заданию отдельно.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.skill_rules import task_number as slot_task_number

#: Верный ответ быстрее этого порога считается «слишком быстрым».
FAST_ANSWER_SECONDS = 10.0

#: Время меньше этого порога считаем не измеренным, а не «мгновенным»:
#: иначе ответы, введённые без переключения задания, давали бы ложные флаги.
MIN_MEASURED_SECONDS = 1.0

#: Уход из окна дольше этого времени подсвечивается отдельно.
LONG_FOCUS_AWAY_SECONDS = 60.0

#: Со скольких уходов в одном задании оно считается требующим внимания.
FOCUS_TASK_ATTENTION_COUNT = 2


def _plural_ru(count: int, one: str, few: str, many: str) -> str:
    """Русская форма слова для числа (1 раз, 2 раза, 5 раз)."""
    value = abs(int(count))
    if value % 10 == 1 and value % 100 != 11:
        return one
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


def _task_list(numbers: list[int], limit: int = 6) -> str:
    """«№3, №7 и ещё 4» — компактный список номеров заданий."""
    unique = sorted({int(n) for n in numbers})
    if not unique:
        return ""
    shown = [f"№{n}" for n in unique[:limit]]
    text = ", ".join(shown)
    rest = len(unique) - len(shown)
    if rest > 0:
        text += f" и ещё {rest}"
    return text


def _parse_minutes(value: Any) -> float | None:
    """Разбирает время задания формата ``"3.05"`` (3 мин 05 с) в секунды."""
    text = str(value or "").strip()
    if not text or "." not in text:
        return None
    minutes, _, seconds = text.partition(".")
    try:
        return max(0.0, int(minutes) * 60 + int(seconds))
    except (TypeError, ValueError):
        return None


def _task_seconds(
    index: int,
    slot: dict,
    per_task_seconds: list[float] | None,
) -> float | None:
    if per_task_seconds and 0 <= index < len(per_task_seconds):
        try:
            return max(0.0, float(per_task_seconds[index]))
        except (TypeError, ValueError):
            pass
    return _parse_minutes(slot.get("time"))


def _seconds_text(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, rest = divmod(total, 60)
    if minutes:
        return f"{minutes} мин {rest} с"
    return f"{rest} с"


def format_duration(seconds: float) -> str:
    """Длительность для интерфейса: «2 мин 05 с» или «15 с»."""
    return _seconds_text(seconds)


def normalize_focus_tasks(raw: Any) -> list[dict]:
    """Приводит уходы по заданиям к списку ``{"task", "count", "seconds"}``.

    Принимает словарь ``{номер: {"count": ..., "seconds": ...}}`` (так уходы
    копятся во время теста), готовый список таких словарей (так они лежат в
    JSON-отчёте) либо простой словарь ``{номер: количество}``. Дубликаты
    складываются, результат отсортирован по номеру задания.
    """
    if isinstance(raw, dict):
        items = list(raw.items())
    elif isinstance(raw, (list, tuple)):
        items = [
            (slot.get("task"), slot)
            for slot in raw
            if isinstance(slot, dict)
        ]
    else:
        return []

    merged: dict[int, dict] = {}
    for raw_task, raw_slot in items:
        try:
            task = int(raw_task)
        except (TypeError, ValueError):
            continue
        if task <= 0:
            continue
        if isinstance(raw_slot, dict):
            try:
                count = int(raw_slot.get("count", 0) or 0)
            except (TypeError, ValueError):
                count = 0
            try:
                seconds = float(raw_slot.get("seconds", 0) or 0)
            except (TypeError, ValueError):
                seconds = 0.0
        else:
            try:
                count = int(raw_slot or 0)
            except (TypeError, ValueError):
                count = 0
            seconds = 0.0
        if count <= 0 and seconds <= 0:
            continue
        slot = merged.setdefault(task, {"task": task, "count": 0, "seconds": 0.0})
        slot["count"] += max(0, count)
        slot["seconds"] = round(slot["seconds"] + max(0.0, seconds), 1)

    return [merged[task] for task in sorted(merged)]


def build_report(
    *,
    tasks_payload: dict | None,
    per_task_seconds: list[float] | None = None,
    duration_seconds: float = 0.0,
    duration_minutes: int = 0,
    theory_used: dict | None = None,
    focus_lost_count: int = 0,
    focus_away_seconds: float = 0.0,
    focus_by_task: dict | list | None = None,
) -> dict:
    """Собирает отчёт о признаках, которые стоит проверить учителю."""
    tasks = tasks_payload if isinstance(tasks_payload, dict) else {}

    fast_answers: list[int] = []
    theory_tasks: set[int] = set()

    for slot_index, (raw_key, raw_slot) in enumerate(tasks.items()):
        slot = raw_slot if isinstance(raw_slot, dict) else {}
        number = slot_task_number(raw_key, slot)
        if number is None:
            continue

        try:
            theory_count = int(slot.get("theory_used", 0) or 0)
        except (TypeError, ValueError):
            theory_count = 0
        if theory_count > 0:
            theory_tasks.add(number)

        if not int(slot.get("is_solved", 0) or 0):
            continue
        # per_task_seconds индексируется позицией слота в варианте, а не
        # номером задания: в разминке/тренировке они не совпадают.
        seconds = _task_seconds(slot_index, slot, per_task_seconds)
        if (
            seconds is not None
            and MIN_MEASURED_SECONDS <= seconds < FAST_ANSWER_SECONDS
        ):
            fast_answers.append(number)

    if isinstance(theory_used, dict):
        for raw_key, value in theory_used.items():
            try:
                number = int(raw_key)
                count = int(value or 0)
            except (TypeError, ValueError):
                continue
            if count > 0:
                theory_tasks.add(number)

    limit_seconds = int(duration_minutes or 0) * 60
    overtime = bool(limit_seconds and duration_seconds > limit_seconds)

    return {
        "fast_answers": sorted(fast_answers),
        "fast_answer_seconds": FAST_ANSWER_SECONDS,
        "theory_tasks": sorted(theory_tasks),
        "focus_lost_count": max(0, int(focus_lost_count or 0)),
        "focus_away_seconds": round(max(0.0, float(focus_away_seconds or 0)), 1),
        "focus_tasks": normalize_focus_tasks(focus_by_task),
        "elapsed_seconds": round(max(0.0, float(duration_seconds or 0)), 1),
        "time_limit_seconds": limit_seconds,
        "overtime": overtime,
    }


def has_flags(report: dict | None) -> bool:
    """Есть ли в отчёте хоть один повод для проверки."""
    if not isinstance(report, dict) or not report:
        return False
    if report.get("fast_answers") or report.get("theory_tasks"):
        return True
    if int(report.get("focus_lost_count", 0) or 0) > 0:
        return True
    return bool(report.get("overtime"))


def describe(report: dict | None) -> list[str]:
    """Расшифровка флагов для карточки результата и админки."""
    if not isinstance(report, dict) or not report:
        return []

    lines: list[str] = []

    fast = report.get("fast_answers") or []
    if fast:
        seconds = int(report.get("fast_answer_seconds", FAST_ANSWER_SECONDS) or 10)
        lines.append(
            f"Быстрые верные ответы (меньше {seconds} с): {_task_list(fast)}"
        )

    theory = report.get("theory_tasks") or []
    if theory:
        lines.append(f"Открывалась теория: {_task_list(theory)}")

    count = int(report.get("focus_lost_count", 0) or 0)
    if count > 0:
        away = float(report.get("focus_away_seconds", 0) or 0)
        word = _plural_ru(count, "раз", "раза", "раз")
        text = f"Уходы из окна теста: {count} {word}"
        if away > 0:
            text += f" (всего {_seconds_text(away)})"
            if away >= LONG_FOCUS_AWAY_SECONDS:
                text += ", долгое отсутствие"
        lines.append(text)

    focus_tasks = normalize_focus_tasks(report.get("focus_tasks"))
    if focus_tasks:
        parts: list[str] = []
        attention: list[int] = []
        for slot in focus_tasks[:8]:
            number = int(slot["task"])
            task_count = int(slot["count"])
            seconds = float(slot["seconds"])
            part = f"№{number} — {task_count} {_plural_ru(task_count, 'раз', 'раза', 'раз')}"
            if seconds > 0:
                part += f" ({_seconds_text(seconds)})"
            parts.append(part)
            if (
                task_count >= FOCUS_TASK_ATTENTION_COUNT
                or seconds >= LONG_FOCUS_AWAY_SECONDS
            ):
                attention.append(number)
        line = "Уходы по заданиям: " + ", ".join(parts)
        if len(focus_tasks) > len(parts):
            line += f" и ещё {len(focus_tasks) - len(parts)}"
        lines.append(line)
        if attention:
            lines.append(
                f"Посмотрите задания: {_task_list(attention)} "
                "(больше уходов или долгое отсутствие)"
            )

    if report.get("overtime"):
        limit = int(report.get("time_limit_seconds", 0) or 0)
        elapsed = float(report.get("elapsed_seconds", 0) or 0)
        lines.append(
            f"Время вышло: {_seconds_text(elapsed)} при лимите {_seconds_text(limit)}"
        )

    return lines


def to_json(report: dict | None) -> str:
    """Сериализует отчёт для хранения в ``test_history.anti_cheat``."""
    if not isinstance(report, dict) or not report:
        return ""
    return json.dumps(report, ensure_ascii=False, separators=(",", ":"))


def parse(raw: Any) -> dict:
    """Читает отчёт из JSON-строки; при ошибке возвращает пустой словарь."""
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}
