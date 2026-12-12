"""Общие фильтры раздела «Статистика».

Период берётся из «Администратор → Настройки → Год и школа →
Период вывода данных». Классы по умолчанию выбираются с приоритетом
девятого класса: сначала 9а, затем любой класс, начинающийся с 9,
иначе первый доступный.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app import _state


def _parse_admin_date(value) -> datetime.date | None:
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def admin_period() -> tuple[datetime.date, datetime.date]:
    """Период вывода данных из админ-настроек.

    Если настройки пусты или некорректны, возвращается текущий месяц —
    такой же безопасный запасной вариант, как в остальных разделах.
    """
    today = datetime.now().date()
    fallback_start = today.replace(day=1)
    fallback_end = today

    start = _parse_admin_date(getattr(_state, "GRAPH_START_DATE", ""))
    end = _parse_admin_date(getattr(_state, "GRAPH_END_DATE", ""))
    if start is None or end is None or start > end:
        return fallback_start, fallback_end
    return start, end


def admin_period_iso() -> tuple[str | None, str | None]:
    """Период из админ-настроек в формате ISO для SQL-фильтров.

    Если граница не задана или задана неверно, она не применяется.
    Если заданы обе границы и начало позже конца, фильтр не применяется.
    """
    start = _parse_admin_date(getattr(_state, "GRAPH_START_DATE", ""))
    end = _parse_admin_date(getattr(_state, "GRAPH_END_DATE", ""))
    if start is not None and end is not None and start > end:
        return None, None
    return (
        start.isoformat() if start is not None else None,
        end.isoformat() if end is not None else None,
    )


def current_academic_year() -> str:
    """Текущий учебный год из админ-настроек (``YYYY-YYYY``).

    Пустая строка означает, что год не задан: в этом случае отчёты
    фильтруются только по периоду вывода данных.
    """
    return str(getattr(_state, "current_academic_year", "") or "").strip()


def split_admin_period() -> tuple[
    tuple[datetime.date, datetime.date],
    tuple[datetime.date, datetime.date],
]:
    """Две половины периода из админ-настроек.

    Нужны разделам, которые сравнивают два периода. Обе половины лежат
    внутри настроенного периода и вместе покрывают его.
    """
    start, end = admin_period()
    if start >= end:
        return (start, end), (start, end)

    middle = start + timedelta(days=(end - start).days // 2)
    second_start = middle + timedelta(days=1)
    if second_start > end:
        second_start = end
    return (start, middle), (second_start, end)


_LAST_CLASS: str = ""
_LAST_PERIOD: tuple[str, object, object] | None = None


def remember_class(klass: str) -> None:
    """Запоминает выбранный класс в памяти сессии (без обращений к БД)."""
    global _LAST_CLASS
    text = str(klass or "").strip()
    if text and text not in ("Нет данных", "Все", "Все классы"):
        _LAST_CLASS = text


def remembered_class() -> str:
    """Последний выбранный учителем класс в текущей сессии."""
    return _LAST_CLASS


def remember_period(key: str, start, end) -> None:
    """Запоминает выбранный период отчётов в памяти сессии."""
    global _LAST_PERIOD
    if key:
        _LAST_PERIOD = (str(key), start, end)


def remembered_period():
    """Последний выбранный период ``(key, start, end)`` или ``None``."""
    return _LAST_PERIOD


def pick_default_class(classes) -> str:
    """Выбрать класс по умолчанию: последний выбранный, затем 9а, 9*, иначе первый."""
    values = []
    for value in classes or []:
        text = str(value or "").strip()
        if text and text != "Нет данных" and text not in values:
            values.append(text)
    if not values:
        return ""

    if _LAST_CLASS and _LAST_CLASS in values:
        return _LAST_CLASS

    def normalized(value: str) -> str:
        return value.replace(" ", "").lower()

    for value in values:
        if normalized(value).startswith(("9а", "9a")):
            return value
    for value in values:
        if normalized(value).startswith("9"):
            return value
    return values[0]


def set_default_class(combobox, classes) -> str:
    """Установить класс по умолчанию в ttk/CTk-комбобокс."""
    selected = pick_default_class(classes)
    if selected:
        try:
            combobox.set(selected)
        except Exception:
            pass
    return selected
