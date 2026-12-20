"""Настройки кабинета: имя растения, горшок, достижения и цель класса.

Всё хранится в таблице ``settings`` под одним ключом ``cabinet_prefs`` в
формате JSON. Это не меняет схему базы и работает на старых базах: если
ключа ещё нет, кабинет показывает значения по умолчанию.

Ключ общий для ученика и учителя:

``{"students": {"3": {"plant_name": "Боб", "pot": "mint",
                      "eggs": ["tree_star"]}},
   "classes": {"9а": {"metric": "solved", "target": 100,
                       "title": "Решить 100 заданий"}}}``

Поле ``manual_badges`` осталось только в старых настройках: ручные награды
больше не выдаются и не показываются, но сохранённые ключи не удаляются.

Поле ``eggs`` — найденные учеником пасхалки (см. :mod:`app.core.eggs`).
Оно хранится здесь, а не в таблице достижений, потому что пасхалка — это
не учебный результат, и её нельзя потерять при пересчёте профиля.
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
    """Старое ручное достижение (совместимость сохранённых настроек)."""

    key: str
    title: str
    description: str
    icon: str


# Достижения больше не выдаются вручную: учитель их не отмечает, а профиль
# считает награды автоматически. Список оставлен только для того, чтобы
# старые ключи в ``cabinet_prefs`` не терялись при сохранении растения.
MANUAL_BADGES = (
    ManualBadge(
        "help",
        "Помощь другу",
        "Что сделать: объяснить однокласснику ход решения, найти ошибку "
        "или проверить его ответ. Проверка: в программе не фиксируется — "
        "переписки ученик–ученик нет, достижение отмечает учитель по наблюдению.",
        "fa5s.hands-helping",
    ),
    ManualBadge(
        "perseverance",
        "Настойчивость",
        "Что сделать: после теста с ошибками пройти «Разминку · 3 задания» "
        "или решить задание, которое раньше не получалось. Проверка: «Записи» "
        "с включённым пунктом «Показывать тренировки» и повторные попытки в тестах.",
        "fa5s.mountain",
    ),
    ManualBadge(
        "curiosity",
        "Почемучка",
        "Что сделать: задать учителю вопрос по теме в кабинете «Мой прогресс»: "
        "«Почта» → «Чат с учителем». Проверка: сообщение ученика в разделе "
        "«Сообщения» админки.",
        "fa5s.search",
    ),
    ManualBadge(
        "teamwork",
        "Командная работа",
        "Что сделать: внести вклад в общую цель класса — решить задания или "
        "пройти тест, которые идут в цель этой недели. Проверка: цель класса "
        "в кабинете и записи тестов ученика за неделю.",
        "fa5s.users",
    ),
    ManualBadge(
        "growth",
        "Рост",
        "Что сделать: улучшить результат в следующем тесте — решить больше "
        "заданий или поднять точность. Проверка: «Последние тесты» в профиле "
        "и блок «Твой прирост».",
        "fa5s.chart-line",
    ),
    ManualBadge(
        "focus",
        "Собранность",
        "Что сделать: пройти тест без пустых ответов и без предупреждений "
        "античита — проверить ответы перед завершением. Проверка: запись теста "
        "в «Записях»: заполненные задания и отчёт античита.",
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


#: Пасхалок немного и ключи короткие: ограничение защищает настройки от
#: случайного мусора, если в базе окажется что-то постороннее.
MAX_EGGS = 24
EGG_KEY_MAX = 32


def _clean_eggs(value) -> list[str]:
    """Приводит список найденных пасхалок к аккуратному виду."""
    if not isinstance(value, (list, tuple, set)):
        return []
    result: list[str] = []
    for key in value:
        key = str(key or "").strip()[:EGG_KEY_MAX]
        if key and key not in result:
            result.append(key)
        if len(result) >= MAX_EGGS:
            break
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
                "eggs": _clean_eggs(item.get("eggs")),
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
        {"plant_name": "", "pot": DEFAULT_POT, "manual_badges": [], "eggs": []},
    )


def student_prefs(prefs: dict, student_id: int) -> dict:
    """Возвращает копию настроек одного ученика (без создания записи)."""
    raw = (prefs.get("students") or {}).get(str(int(student_id)))
    if not isinstance(raw, dict):
        return {
            "plant_name": "",
            "pot": DEFAULT_POT,
            "manual_badges": [],
            "eggs": [],
        }
    return {
        "plant_name": _clean_plant_name(raw.get("plant_name")),
        "pot": _clean_pot(raw.get("pot")),
        "manual_badges": _clean_manual_badges(raw.get("manual_badges")),
        "eggs": _clean_eggs(raw.get("eggs")),
    }


def add_egg(filepath: str, student_id: int, key: str) -> bool:
    """Запоминает найденную пасхалку. ``True`` — если она новая.

    Пасхалки не дают XP и не влияют на тесты, поэтому запись дешёвая:
    один ключ ``cabinet_prefs``, как и у растения.
    """
    key = str(key or "").strip()[:EGG_KEY_MAX]
    if not key:
        return False
    prefs = load_prefs(filepath)
    entry = _student_entry(prefs, student_id)
    found = _clean_eggs(entry.get("eggs"))
    if key in found:
        return False
    found.append(key)
    entry["eggs"] = found
    save_prefs(filepath, prefs)
    return True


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
    "add_egg",
    "class_goal",
    "load_prefs",
    "save_prefs",
    "set_class_goal",
    "set_manual_badges",
    "set_plant",
    "student_prefs",
]
