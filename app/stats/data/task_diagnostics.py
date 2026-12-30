"""Диагностика самих заданий по истории тестов.

Для каждой картинки задания собираем: сколько раз её решали, долю верных
ответов, среднее время и самые частые неверные ответы. По этим числам
видно задания, которые стоит проверить (похоже на неверный эталон или
непонятную формулировку) и что разобрать на следующем уроке.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from app.core import test_history_repo
from app.core.answer_text import normalize_answer
from app.core.tasks_repository import get_answer_map
from app.stats.data.task_slots import default_task_count, task_count_for_records

#: Порог, с которого одинаковый неверный ответ считается подозрительным.
SUSPICIOUS_WRONG_SHARE = 0.35
#: Сколько попыток нужно, чтобы делать выводы по заданию.
MIN_ATTEMPTS = 5


@dataclass(frozen=True)
class WrongAnswer:
    """Самый частый неверный ответ и сколько раз его дали."""

    text: str
    count: int


@dataclass(frozen=True)
class TaskDiagnostic:
    """Одна картинка задания и её статистика за период."""

    image: str
    number: int | None
    attempts: int
    solved: int
    total_seconds: float
    correct_answer: str
    wrong_answers: tuple[WrongAnswer, ...]
    #: Последняя работа, в которой встречалась картинка: чтобы по двойному
    #: клику открыть черновик ученика и разобрать задание.
    sample_test: dict | None = None
    sample_index: int = 0

    @property
    def title(self) -> str:
        if self.number is None:
            return self.image or "Без номера"
        return f"№{self.number}"

    @property
    def file_name(self) -> str:
        return self.image or "—"

    @property
    def percent(self) -> int:
        if self.attempts <= 0:
            return 0
        return round(self.solved * 100 / self.attempts)

    @property
    def average_seconds(self) -> float:
        return self.total_seconds / self.attempts if self.attempts else 0.0

    @property
    def top_wrong(self) -> WrongAnswer | None:
        return self.wrong_answers[0] if self.wrong_answers else None

    @property
    def top_wrong_share(self) -> float:
        if not self.attempts or not self.wrong_answers:
            return 0.0
        return self.wrong_answers[0].count / self.attempts

    @property
    def flag(self) -> str:
        if self.attempts <= 0:
            return "Нет попыток"
        if not self.correct_answer:
            return "Нет эталона"
        if self.attempts >= MIN_ATTEMPTS and self.solved == 0:
            return "Все решают неверно"
        if (
            self.attempts >= MIN_ATTEMPTS
            and self.percent <= 50
            and self.top_wrong_share >= SUSPICIOUS_WRONG_SHARE
        ):
            return "Проверить эталон"
        if self.attempts >= MIN_ATTEMPTS and self.percent < 20:
            return "Разобрать на уроке"
        if self.attempts >= 10 and self.percent >= 95:
            return "Слишком лёгкое"
        return "Норма"

    @property
    def severity(self) -> int:
        """Порядок в таблице: сначала то, что требует внимания."""
        return {
            "Все решают неверно": 0,
            "Нет эталона": 0,
            "Проверить эталон": 1,
            "Разобрать на уроке": 2,
            "Слишком лёгкое": 4,
            "Норма": 5,
            "Нет попыток": 6,
        }.get(self.flag, 5)

    @property
    def advice(self) -> str:
        """Короткий вывод для учителя."""
        wrong = self.top_wrong
        if self.attempts <= 0:
            return "За период задание не встречалось в работах."
        if not self.correct_answer:
            return "В редакторе заданий не указан правильный ответ — проверьте эталон."
        if self.flag == "Все решают неверно":
            return (
                "Ни один ученик не решил задание. Проверьте условие и "
                "правильный ответ: возможно, эталон ошибочный."
            )
        if self.flag == "Проверить эталон" and wrong is not None:
            return (
                f"Ответ «{wrong.text}» дали {wrong.count} раз, но он не совпал "
                "с эталоном. Стоит проверить правильный ответ и формулировку."
            )
        if self.flag == "Разобрать на уроке":
            return (
                f"Верно решают только {self.percent}% попыток. "
                "Разобрать на следующем уроке."
            )
        if self.flag == "Слишком лёгкое":
            return "Почти все решают верно — задание можно давать реже."
        if wrong is not None:
            return f"Частая ошибка: «{wrong.text}» ({wrong.count} раз)."
        return "Задание в пределах нормы."


def parse_time(raw: object) -> float:
    """Время из записи теста: «1.34» — это 1 минута 34 секунды."""
    text = str(raw or "").strip().replace(",", ".")
    if not text:
        return 0.0
    if ":" in text:
        minutes_text, _, seconds_text = text.partition(":")
        try:
            return int(minutes_text or 0) * 60 + int(seconds_text or 0)
        except ValueError:
            return 0.0
    whole, _, fraction = text.partition(".")
    try:
        minutes = int(whole or 0)
    except ValueError:
        return 0.0
    seconds = 0
    if fraction:
        try:
            seconds = int(fraction[:2].ljust(2, "0"))
        except ValueError:
            seconds = 0
    return float(minutes * 60 + min(seconds, 59))


def _slot_number(key: str, slot: dict) -> int | None:
    try:
        value = int(slot.get("task_number") or 0)
        if value > 0:
            return value
    except (TypeError, ValueError):
        pass
    try:
        return int(str(key).strip())
    except (TypeError, ValueError):
        return None


def load_task_diagnostics(
    db_path: str,
    base_path: str,
    klass: str | None,
    date_from: date,
    date_to: date,
    *,
    academic_year: str | None = None,
) -> list[TaskDiagnostic]:
    """Собирает статистику по каждой картинке задания за период."""
    raw_records = list(
        test_history_repo.iter_records(
            db_path,
            klass=klass,
            date_from=date_from.isoformat(),
            date_to=date_to.isoformat(),
            academic_year=academic_year or None,
        )
    )
    if not raw_records:
        return []

    try:
        answers_map = get_answer_map(base_path)
    except Exception:  # noqa: BLE001 — диагностика не должна падать
        answers_map = {}

    default_tasks = task_count_for_records(raw_records, default_task_count())
    groups: dict[str, dict] = {}

    for record in raw_records:
        tasks = record.get("tasks") if isinstance(record.get("tasks"), dict) else {}
        if not tasks:
            continue
        record_total = int(record.get("total_score") or 0)
        record_tasks = len(tasks) or default_tasks
        for key, slot in tasks.items():
            if not isinstance(slot, dict):
                continue
            image = str(slot.get("image") or "").strip()
            if not image:
                # Пустые слоты старых записей: задания в них нет, и проверить
                # нечего — не засоряем диагностику строками «Без эталона».
                continue
            number = _slot_number(str(key), slot)
            group_key = image
            group = groups.setdefault(
                group_key,
                {
                    "image": image,
                    "number": number,
                    "attempts": 0,
                    "solved": 0,
                    "seconds": 0.0,
                    "wrong": Counter(),
                    "wrong_raw": defaultdict(Counter),
                    "sample": None,
                    "sample_sort": "",
                    "sample_index": 0,
                },
            )
            stamp = (
                f"{str(record.get('test_date') or '')}|"
                f"{int(record.get('id') or 0):010d}"
            )
            if stamp >= group["sample_sort"]:
                group["sample_sort"] = stamp
                group["sample"] = {
                    "test_id": int(record.get("id") or 0) or None,
                    "student_id": int(record.get("student_id") or 0) or None,
                    "student_name": " ".join(
                        part
                        for part in (
                            str(record.get("lname") or "").strip(),
                            str(record.get("fname") or "").strip(),
                            str(record.get("och") or "").strip(),
                        )
                        if part
                    ),
                    "klass": str(record.get("klass") or klass or ""),
                    "variant_num": str(record.get("id") or ""),
                    "test_date": str(record.get("test_date") or ""),
                    "total_score": int(record.get("total_score") or 0),
                    "grade": int(record.get("grade") or 0),
                    "tasks": tasks,
                }
                try:
                    group["sample_index"] = int(str(key).strip())
                except (TypeError, ValueError):
                    group["sample_index"] = 0
            group["attempts"] += 1
            group["seconds"] += parse_time(slot.get("time"))
            is_solved = False
            try:
                is_solved = int(slot.get("is_solved", 0) or 0) == 1
            except (TypeError, ValueError):
                is_solved = False
            if is_solved:
                group["solved"] += 1
                continue
            answer = str(slot.get("answer") or "").strip()
            if not answer:
                continue
            normalized = normalize_answer(answer)
            if not normalized:
                continue
            group["wrong"][normalized] += 1
            group["wrong_raw"][normalized][answer] += 1

    diagnostics: list[TaskDiagnostic] = []
    for group_key, group in groups.items():
        image = group["image"]
        correct = ""
        if image:
            correct = str(
                answers_map.get(image)
                or answers_map.get(image.replace("\\", "/"))
                or ""
            ).strip()
        wrong_answers = tuple(
            WrongAnswer(
                text=(
                    group["wrong_raw"][normalized].most_common(1)[0][0]
                    if group["wrong_raw"][normalized]
                    else normalized
                ),
                count=count,
            )
            for normalized, count in group["wrong"].most_common(5)
        )
        diagnostics.append(
            TaskDiagnostic(
                image=image or str(group_key),
                number=group["number"],
                attempts=group["attempts"],
                solved=group["solved"],
                total_seconds=group["seconds"],
                correct_answer=correct,
                wrong_answers=wrong_answers,
                sample_test=group["sample"],
                sample_index=int(group["sample_index"] or 0),
            )
        )

    diagnostics.sort(
        key=lambda item: (
            item.severity,
            item.percent if item.attempts else 101,
            -(item.number or 0),
        )
    )
    return diagnostics


def lesson_focus(diagnostics: list[TaskDiagnostic], limit: int = 3) -> list[TaskDiagnostic]:
    """Задания, которые стоит объяснить на следующем уроке."""
    weak = [
        item
        for item in diagnostics
        if item.attempts >= MIN_ATTEMPTS and item.percent < 70
    ]
    weak.sort(key=lambda item: (item.percent, -(item.number or 0)))
    return weak[:limit]


def format_seconds(value: float) -> str:
    """Секунды в «1:34» для таблицы."""
    total = max(0, int(round(value)))
    return f"{total // 60}:{total % 60:02d}"


__all__ = [
    "MIN_ATTEMPTS",
    "TaskDiagnostic",
    "WrongAnswer",
    "format_seconds",
    "lesson_focus",
    "load_task_diagnostics",
    "parse_time",
]
