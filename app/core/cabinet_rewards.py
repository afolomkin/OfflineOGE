"""Настройки кабинета: имя растения, горшок, достижения и цель класса.

Всё хранится в таблице ``settings`` под одним ключом ``cabinet_prefs`` в
формате JSON. Это не меняет схему базы и работает на старых базах: если
ключа ещё нет, кабинет показывает значения по умолчанию.

Ключ общий для ученика и учителя:

``{"students": {"3": {"plant_name": "Боб", "pot": "mint",
                     "manual_badges": ["help", "growth"]}},
   "classes": {"9а": {"metric": "solved", "target": 100,
                       "title": "Решить 100 заданий"}}}``
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.core import settings_repo

PREFS_KEY = "cabinet_prefs"
DEFAULT_POT = "terra"
PLANT_NAME_MAX = 20


@dataclass(frozen=True)
class ManualBadge:
    """Достижение, которое учитель выдаёт вручную."""

    key: str
    title: str
    description: str
    icon: str


MANUAL_BADGES = (
    ManualBadge(
        "help",
        "Помощь другу",
        "Объяснил тему или помог однокласснику",
        "fa5s.hands-helping",
    ),
    ManualBadge(
        "perseverance",
        "Настойчивость",
        "Не сдался и разобрался с трудным заданием",
        "fa5s.mountain",
    ),
    ManualBadge(
        "curiosity",
        "Почемучка",
        "Задаёт вопросы и разбирается глубже",
        "fa5s.search",
    ),
    ManualBadge(
        "teamwork",
        "Командная работа",
        "Помог классу на общем деле",
        "fa5s.users",
    ),
    ManualBadge(
        "growth",
        "Рост",
        "Заметный прогресс за короткий срок",
        "fa5s.chart-line",
    ),
    ManualBadge(
        "focus",
        "Собранность",
        "Работал внимательно и без спешки",
        "fa5s.crosshairs",
    ),
)

MANUAL_BY_KEY = {badge.key: badge for badge in MANUAL_BADGES}


@dataclass(frozen=True)
class PotStyle:
    """Оформление горшка вокруг растения."""

    key: str
    title: str
    accent: str
    background: str


POTS = (
    PotStyle("terra", "Терракота", "#C2703D", "#FBEFE6"),
    PotStyle("mint", "Мята", "#0F9F8F", "#E6F7F5"),
    PotStyle("sky", "Небо", "#2563EB", "#EAF2FE"),
    PotStyle("sand", "Песок", "#B45309", "#FEF6E7"),
    PotStyle("berry", "Ягода", "#BE185D", "#FDECF5"),
)

POT_BY_KEY = {pot.key: pot for pot in POTS}


def _empty_prefs() -> dict:
    return {"students": {}, "classes": {}}


def _clean_plant_name(value) -> str:
    text = " ".join(str(value or "").split())
    return text[:PLANT_NAME_MAX]


def _clean_pot(value) -> str:
    key = str(value or "").strip()
    return key if key in POT_BY_KEY else DEFAULT_POT


def _clean_manual_badges(value) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    result: list[str] = []
    for key in value:
        key = str(key or "").strip()
        if key in MANUAL_BY_KEY and key not in result:
            result.append(key)
    return result


def _clean_prefs(raw) -> dict:
    prefs = _empty_prefs()
    if not isinstance(raw, dict):
        return prefs

    students = raw.get("students")
    if isinstance(students, dict):
        for student_id, item in students.items():
            try:
                key = str(int(student_id))
            except (TypeError, ValueError):
                continue
            if not isinstance(item, dict):
                continue
            cleaned = {
                "plant_name": _clean_plant_name(item.get("plant_name")),
                "pot": _clean_pot(item.get("pot")),
                "manual_badges": _clean_manual_badges(item.get("manual_badges")),
            }
            prefs["students"][key] = cleaned

    classes = raw.get("classes")
    if isinstance(classes, dict):
        for klass, item in classes.items():
            name = str(klass or "").strip()
            if not name or not isinstance(item, dict):
                continue
            metric = str(item.get("metric") or "solved").strip()
            if metric not in ("solved", "tests"):
                metric = "solved"
            try:
                target = int(item.get("target") or 0)
            except (TypeError, ValueError):
                target = 0
            if target <= 0:
                continue
            prefs["classes"][name] = {
                "metric": metric,
                "target": target,
                "title": " ".join(str(item.get("title") or "").split())[:80],
            }
    return prefs


def load_prefs(filepath: str) -> dict:
    """Читает настройки кабинета; при любой ошибке — пустые значения."""
    try:
        raw = settings_repo.get_setting(filepath, PREFS_KEY, None)
    except Exception:
        raw = None
    if not raw:
        return _empty_prefs()
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return _empty_prefs()
    return _clean_prefs(data)


def save_prefs(filepath: str, prefs: dict) -> None:
    """Сохраняет настройки кабинета, предварительно очистив структуру."""
    cleaned = _clean_prefs(prefs)
    settings_repo.set_setting(
        filepath, PREFS_KEY, json.dumps(cleaned, ensure_ascii=False)
    )


def _student_entry(prefs: dict, student_id: int) -> dict:
    students = prefs.setdefault("students", {})
    return students.setdefault(
        str(int(student_id)),
        {"plant_name": "", "pot": DEFAULT_POT, "manual_badges": []},
    )


def student_prefs(prefs: dict, student_id: int) -> dict:
    """Возвращает копию настроек одного ученика (без создания записи)."""
    raw = (prefs.get("students") or {}).get(str(int(student_id)))
    if not isinstance(raw, dict):
        return {"plant_name": "", "pot": DEFAULT_POT, "manual_badges": []}
    return {
        "plant_name": _clean_plant_name(raw.get("plant_name")),
        "pot": _clean_pot(raw.get("pot")),
        "manual_badges": _clean_manual_badges(raw.get("manual_badges")),
    }


def set_plant(
    filepath: str,
    student_id: int,
    *,
    name: str | None = None,
    pot: str | None = None,
) -> dict:
    """Сохраняет имя растения и/или горшок. Возвращает настройки ученика."""
    prefs = load_prefs(filepath)
    entry = _student_entry(prefs, student_id)
    if name is not None:
        entry["plant_name"] = _clean_plant_name(name)
    if pot is not None:
        entry["pot"] = _clean_pot(pot)
    save_prefs(filepath, prefs)
    return student_prefs(prefs, student_id)


def set_manual_badges(filepath: str, student_id: int, keys) -> dict:
    """Заменяет набор ручных достижений ученика."""
    prefs = load_prefs(filepath)
    entry = _student_entry(prefs, student_id)
    entry["manual_badges"] = _clean_manual_badges(keys)
    save_prefs(filepath, prefs)
    return student_prefs(prefs, student_id)


def set_class_goal(
    filepath: str,
    klass: str,
    *,
    metric: str,
    target: int,
    title: str = "",
) -> None:
    """Задаёт общую цель класса на неделю."""
    name = str(klass or "").strip()
    if not name:
        return
    metric = "tests" if str(metric).strip() == "tests" else "solved"
    try:
        target = int(target)
    except (TypeError, ValueError):
        target = 0
    prefs = load_prefs(filepath)
    classes = prefs.setdefault("classes", {})
    if target <= 0:
        classes.pop(name, None)
    else:
        classes[name] = {
            "metric": metric,
            "target": target,
            "title": " ".join(str(title or "").split())[:80],
        }
    save_prefs(filepath, prefs)


def class_goal(filepath: str, klass: str) -> dict | None:
    """Возвращает цель класса или ``None``."""
    prefs = load_prefs(filepath)
    entry = (prefs.get("classes") or {}).get(str(klass or "").strip())
    return dict(entry) if isinstance(entry, dict) else None


__all__ = [
    "DEFAULT_POT",
    "MANUAL_BADGES",
    "MANUAL_BY_KEY",
    "POTS",
    "POT_BY_KEY",
    "ManualBadge",
    "PotStyle",
    "class_goal",
    "load_prefs",
    "save_prefs",
    "set_class_goal",
    "set_manual_badges",
    "set_plant",
    "student_prefs",
]
