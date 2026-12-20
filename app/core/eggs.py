"""Пасхалки программы: реестр, флаги оформления и найденные достижения.

Пасхалка — маленькая необязательная шалость: щелчок по звезде на ёлке,
по горшку растения, по гирлянде, по Деду Морозу в углу, по уху кошки
Ириски в кабинете или по мешку на экране результата. Ни одна из них не
меняет ответы, оценки и журнал: это только рисование и счётчик щелчков.

Включение хранится в таблице ``settings`` под ключами ``ui_egg_<key>`` и
переключается в «Администратор → Оформление → Новогоднее». Найденные
пасхалки записываются по ученику в ``cabinet_prefs`` (см.
:mod:`app.core.cabinet_rewards`), а в профиле за них выдаются обычные
достижения — названия подсказывают, где искать.

Модуль ничего не рисует: только данные и чтение/запись флагов.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core import cabinet_rewards, settings_repo

#: Префикс ключей в таблице ``settings``.
SETTING_PREFIX = "ui_egg_"

#: По умолчанию все пасхалки включены: это часть оформления, а не настройка
#: дисциплины. Учитель может выключить любую в «Оформлении».
DEFAULT_ENABLED = True


@dataclass(frozen=True)
class Egg:
    """Одна пасхалка.

    ``title`` — название достижения (оно же подсказка ученику),
    ``hint`` — что именно сделать, ``badge`` — выдаётся ли за неё награда.
    """

    key: str
    title: str
    icon: str
    hint: str
    badge: bool = True


#: Порядок совпадает с порядком пунктов в «Оформлении».
EGGS = (
    Egg(
        "tree_star",
        "Звезда на макушке",
        "fa5s.star",
        "В кабинете «Мой прогресс» есть ёлка достижений. Нажми на звезду "
        "на её макушке несколько раз.",
    ),
    Egg(
        "pot",
        "Зелёный друг",
        "fa5s.seedling",
        "В кабинете «Мой прогресс» есть сад растений. Пощёлкай по горшку "
        "с растениями — он это любит.",
    ),
    Egg(
        "garland",
        "Электрик",
        "fa5s.plug",
        "На главной странице по верхнему краю окна висит гирлянда. "
        "Пощёлкай по её лампочкам.",
    ),
    Egg(
        "santa",
        "Дед Мороз в углу",
        "fa5s.snowflake",
        "На странице «Тестирование» в правом верхнем углу карточки сидит "
        "Дед Мороз. Пощёлкай по нему.",
    ),
    Egg(
        "cat",
        "Кошка Ириска",
        "fa5s.cat",
        "В окне «Мой прогресс» выбери класс и ФИО: в правом нижнем углу "
        "появится крошечное ухо. Щёлкни по нему — и Ириска выйдет целиком.",
    ),
    Egg(
        "grinch",
        "Мешок Гринча",
        "fa5s.shopping-bag",
        "На экране результата теста рядом с оценкой стоит мешок. "
        "Загляни в него.",
    ),
    Egg(
        "snowman",
        "Снеговик-дворник",
        "fa5s.broom",
        "В «Администратор → Оформление → Новогоднее» подметает снеговик. "
        "Награды нет: это просто украшение для учителя.",
        badge=False,
    ),
)

EGG_BY_KEY = {egg.key: egg for egg in EGGS}
EGG_KEYS = tuple(egg.key for egg in EGGS)
BADGE_EGGS = tuple(egg for egg in EGGS if egg.badge)

DEFAULT_SNOWMAN = True


def setting_key(key: str) -> str:
    """Ключ настройки пасхалки в таблице ``settings``."""
    return f"{SETTING_PREFIX}{key}"


def _as_enabled(value: object, default: bool = DEFAULT_ENABLED) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return default
    return text not in ("0", "false", "off", "no", "нет", "выкл")


def load_enabled(filepath: str, key: str) -> bool:
    """Включена ли пасхалка; при ошибке — значение по умолчанию."""
    if key not in EGG_BY_KEY:
        return DEFAULT_ENABLED
    default = DEFAULT_SNOWMAN if key == "snowman" else DEFAULT_ENABLED
    try:
        raw = settings_repo.get_setting(filepath, setting_key(key), None)
    except Exception:  # noqa: BLE001 — украшение не важнее запуска
        return default
    return _as_enabled(raw, default)


def save_enabled(filepath: str, key: str, enabled: bool) -> bool:
    """Сохраняет флаг пасхалки и возвращает записанное значение."""
    if key not in EGG_BY_KEY:
        return False
    value = bool(enabled)
    settings_repo.set_setting(filepath, setting_key(key), "1" if value else "0")
    return value


def save_enabled_map(filepath: str, values: dict[str, bool]) -> None:
    """Сохраняет флаги нескольких пасхалок одной транзакцией.

    На сетевой папке отдельный ``commit`` на каждый ключ заметно дороже,
    поэтому «Оформление» пишет все семь флагов одним пакетом.
    """
    payload: dict[str, str] = {}
    for key, enabled in (values or {}).items():
        if key in EGG_BY_KEY:
            payload[setting_key(key)] = "1" if bool(enabled) else "0"
    if payload:
        settings_repo.set_settings(filepath, payload)


def enabled_map(filepath: str) -> dict[str, bool]:
    """Флаги всех пасхалок: ``{key: включена}``."""
    return {egg.key: load_enabled(filepath, egg.key) for egg in EGGS}


def found_eggs(filepath: str, student_id: int) -> list[str]:
    """Найденные учеником пасхалки (только известные ключи)."""
    try:
        prefs = cabinet_rewards.load_prefs(filepath)
        personal = cabinet_rewards.student_prefs(prefs, int(student_id))
    except Exception:  # noqa: BLE001 — профиль важнее пасхалок
        return []
    return [key for key in personal.get("eggs", []) if key in EGG_BY_KEY]


def mark_found(filepath: str, student_id: int, key: str) -> bool:
    """Отмечает пасхалку найденной. ``True`` — если это новая находка."""
    if key not in EGG_BY_KEY:
        return False
    try:
        return cabinet_rewards.add_egg(filepath, int(student_id), key)
    except Exception:  # noqa: BLE001 — не роняем тест из-за достижения
        return False


__all__ = [
    "BADGE_EGGS",
    "DEFAULT_ENABLED",
    "DEFAULT_SNOWMAN",
    "EGGS",
    "EGG_BY_KEY",
    "EGG_KEYS",
    "Egg",
    "SETTING_PREFIX",
    "enabled_map",
    "found_eggs",
    "load_enabled",
    "mark_found",
    "save_enabled",
    "save_enabled_map",
    "setting_key",
]
