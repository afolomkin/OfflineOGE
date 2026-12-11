"""Профиль предмета: число заданий, баллы, пороги оценок, формат ответов.

Профиль хранится в ``subject.json`` рядом с базой предмета. Если файла нет
(старые базы), значения собираются из таблицы ``settings``, чтобы поведение
оставалось прежним. Для информатики по умолчанию 10 заданий по 1 баллу.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from app.core import settings_repo

SUBJECT_PROFILE_FILENAME = "subject.json"
PROFILE_SCHEMA_VERSION = 1

#: Сколько секунд держать профиль в памяти. Настройки меняются редко,
#: а чтение профиля — это десяток запросов в ``settings``.
_PROFILE_CACHE_TTL_SECONDS = 15.0
_profile_cache: dict[str, tuple[float, "SubjectProfile"]] = {}

ANSWER_TYPES = ("short", "choice")


@dataclass(frozen=True)
class TaskSpec:
    """Одно задание варианта."""

    number: int
    max_score: int = 1
    answer_type: str = "short"


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class SubjectProfile:
    """Всё, что зависит от предмета, а не от кода."""

    name: str
    task_count: int
    max_score: int
    answer_type: str
    grade_thresholds: dict[str, int]
    duration_minutes: int
    layout: str
    tasks: tuple[TaskSpec, ...] = field(default_factory=tuple)

    def task_numbers(self) -> range:
        return range(1, self.task_count + 1)

    def task_spec(self, number: int) -> TaskSpec:
        for spec in self.tasks:
            if spec.number == number:
                return spec
        return TaskSpec(number=number, max_score=self.max_score, answer_type=self.answer_type)

    def updated(
        self,
        *,
        name: str | None = None,
        task_count: int | None = None,
        max_score: int | None = None,
        answer_type: str | None = None,
        grade_thresholds: dict[str, int] | None = None,
        duration_minutes: int | None = None,
        layout: str | None = None,
    ) -> "SubjectProfile":
        """Копия профиля с изменёнными полями (tasks пересобираются)."""
        count = self.task_count if task_count is None else max(1, int(task_count))
        score = self.max_score if max_score is None else max(1, int(max_score))
        atype = self.answer_type if answer_type is None else answer_type
        return SubjectProfile(
            name=self.name if name is None else name,
            task_count=count,
            max_score=score,
            answer_type=atype,
            grade_thresholds=(
                dict(self.grade_thresholds)
                if grade_thresholds is None
                else dict(grade_thresholds)
            ),
            duration_minutes=(
                self.duration_minutes
                if duration_minutes is None
                else max(1, int(duration_minutes))
            ),
            layout=self.layout if layout is None else layout,
            tasks=_build_tasks(count, score, atype),
        )


def default_grade_thresholds(task_count: int) -> dict[str, int]:
    """Пропорциональные пороги оценок для варианта из ``task_count`` заданий.

    Доли подобраны под прежнюю шкалу информатики (10 заданий → 4/6/9) и
    всегда строго возрастают, поэтому подходят для любого предмета.
    """
    count = max(4, int(task_count))
    g3 = max(1, round(count * 0.4))
    g4 = max(2, round(count * 0.6))
    g5 = max(3, round(count * 0.9))
    g5 = min(g5, count)
    g4 = min(g4, g5 - 1)
    g3 = min(g3, g4 - 1)
    return {
        "grade_2_min": 0,
        "grade_3_min": g3,
        "grade_4_min": g4,
        "grade_5_min": g5,
    }


def _build_tasks(
    task_count: int,
    max_score: int,
    answer_type: str,
    raw_tasks=None,
) -> tuple[TaskSpec, ...]:
    by_number: dict[int, TaskSpec] = {}
    for item in raw_tasks or []:
        if not isinstance(item, dict):
            continue
        number = _as_int(item.get("number"), 0)
        if number < 1:
            continue
        by_number[number] = TaskSpec(
            number=number,
            max_score=max(1, _as_int(item.get("max_score"), max_score)),
            answer_type=str(item.get("answer_type") or answer_type),
        )
    return tuple(
        by_number.get(
            number,
            TaskSpec(number=number, max_score=max_score, answer_type=answer_type),
        )
        for number in range(1, task_count + 1)
    )


def default_profile(base_path: str = "") -> SubjectProfile:
    """Профиль по умолчанию: информатика, 10 заданий по 1 баллу."""
    task_count = settings_repo.DEFAULT_TASK_COUNT
    thresholds = settings_repo.get_grade_thresholds(base_path or "")
    name = settings_repo.get_subject_name(base_path or "")
    return SubjectProfile(
        name=name,
        task_count=task_count,
        max_score=1,
        answer_type="short",
        grade_thresholds=dict(thresholds),
        duration_minutes=150,
        layout="tasks",
        tasks=_build_tasks(task_count, 1, "short"),
    )


def _profile_path(base_path: str) -> str:
    return os.path.join(base_path, SUBJECT_PROFILE_FILENAME)


def load_subject_profile(base_path: str = "") -> SubjectProfile:
    """Читает ``subject.json``; при отсутствии собирает профиль из settings.

    Результат кэшируется на :data:`_PROFILE_CACHE_TTL_SECONDS`: профиль —
    неизменяемый объект, а чтение запускает десяток запросов в ``settings``
    (на сетевой базе это десятки миллисекунд на каждый экран). Кэш
    сбрасывается при сохранении профиля и изменении настроек.
    """
    if not base_path:
        try:
            from app import _state
            base_path = getattr(_state, "filepath", "") or ""
        except Exception:
            base_path = ""

    key = os.path.normcase(os.path.abspath(base_path)) if base_path else ""
    if key:
        cached = _profile_cache.get(key)
        if cached is not None and time.monotonic() - cached[0] < _PROFILE_CACHE_TTL_SECONDS:
            return cached[1]

    profile = _build_subject_profile(base_path)
    if key:
        _profile_cache[key] = (time.monotonic(), profile)
    return profile


def invalidate_profile_cache(base_path: str = "") -> None:
    """Сбрасывает кэш профиля (после сохранения ``subject.json``/настроек)."""
    if base_path:
        _profile_cache.pop(os.path.normcase(os.path.abspath(base_path)), None)
    else:
        _profile_cache.clear()


def _build_subject_profile(base_path: str) -> SubjectProfile:
    raw: dict = {}
    path = _profile_path(base_path) if base_path else ""
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                raw = loaded
        except (OSError, ValueError) as exc:
            print(f"[subject_profile] не удалось прочитать {path}: {exc}")

    raw_thresholds = raw.get("grade_thresholds")
    has_all_thresholds = isinstance(raw_thresholds, dict) and all(
        key in raw_thresholds for key in settings_repo.DEFAULT_GRADE_THRESHOLDS
    )
    has_name = bool(raw.get("subject") or raw.get("name"))
    if has_name and has_all_thresholds:
        fallback_task_count = settings_repo.DEFAULT_TASK_COUNT
        fallback_max_score = 1
        fallback_answer_type = "short"
        fallback_duration = 150
        fallback_layout = "tasks"
        fallback_name = ""
        thresholds = {
            key: _as_int(raw_thresholds.get(key), default_val)
            for key, default_val in settings_repo.DEFAULT_GRADE_THRESHOLDS.items()
        }
    else:
        fallback = default_profile(base_path)
        fallback_task_count = fallback.task_count
        fallback_max_score = fallback.max_score
        fallback_answer_type = fallback.answer_type
        fallback_duration = fallback.duration_minutes
        fallback_layout = fallback.layout
        fallback_name = fallback.name
        thresholds = dict(fallback.grade_thresholds)
        if isinstance(raw_thresholds, dict):
            for key in thresholds:
                thresholds[key] = _as_int(raw_thresholds.get(key), thresholds[key])

    task_count = max(
        settings_repo.MIN_TASK_COUNT,
        min(
            settings_repo.MAX_TASK_COUNT,
            _as_int(raw.get("task_count"), fallback_task_count),
        ),
    )
    max_score = max(1, _as_int(raw.get("max_score"), fallback_max_score))
    answer_type = str(raw.get("answer_type") or fallback_answer_type)
    if answer_type not in ANSWER_TYPES:
        answer_type = fallback_answer_type

    duration = max(1, _as_int(raw.get("duration_minutes"), fallback_duration))
    layout = str(raw.get("layout") or fallback_layout)

    return SubjectProfile(
        name=str(raw.get("subject") or raw.get("name") or fallback_name),
        task_count=task_count,
        max_score=max_score,
        answer_type=answer_type,
        grade_thresholds=thresholds,
        duration_minutes=duration,
        layout=layout,
        tasks=_build_tasks(task_count, max_score, answer_type, raw.get("tasks")),
    )


def save_subject_profile(base_path: str, profile: SubjectProfile) -> str:
    """Записывает профиль в ``subject.json`` и возвращает путь к файлу."""
    data = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "subject": profile.name,
        "task_count": profile.task_count,
        "max_score": profile.max_score,
        "answer_type": profile.answer_type,
        "duration_minutes": profile.duration_minutes,
        "layout": profile.layout,
        "grade_thresholds": dict(profile.grade_thresholds),
        "tasks": [
            {
                "number": spec.number,
                "max_score": spec.max_score,
                "answer_type": spec.answer_type,
            }
            for spec in profile.tasks
        ],
    }
    path = _profile_path(base_path)
    os.makedirs(base_path, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    invalidate_profile_cache(base_path)
    return path


def current_profile() -> SubjectProfile:
    """Профиль текущего каталога данных (из ``_state`` или с диска)."""
    try:
        from app import _state
        profile = getattr(_state, "subject_profile", None)
        if profile is not None:
            return profile
        return load_subject_profile(getattr(_state, "filepath", "") or "")
    except Exception:
        return default_profile("")
