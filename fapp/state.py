"""Разделяемое состояние Flet-приложения.

Аналог ``app/_state.py``, но без tk/ctk объектов. Здесь живёт только то,
что нужно нескольким View'ам одновременно: путь к рабочему каталогу,
версия, диапазон дат для графиков и т. п.

Ничего, специфичного для tkinter, сюда не помещаем — Flet-объекты
хранятся в локальных замыканиях view-функций или на ``page.session``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AppState:
    """Состояние Flet-приложения, передаваемое во все View."""

    vers: str = ""
    filepath: str = ""  # рабочий каталог (содержит database.db, logo.png, ...)
    organization_name: str = ""  # кэш get_setting("organization_name")
    task_count: int = 0         # кэш count_tasks()
    graph_start_date: str = ""
    graph_end_date: str = ""
    current_academic_year: str = ""
    current_school: str = ""

    # Контейнеры для будущих экранов; заполняются по мере миграции.
    extra: dict[str, Any] = field(default_factory=dict)


# Глобальный экземпляр — единый источник истины. Заполняется в ``fapp/main.py``
# до запуска ``ft.app(...)``.
state = AppState()
