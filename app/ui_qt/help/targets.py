"""Окна, к которым можно привязать тему справки.

Список ведёт код, а не база: кнопка «?» создаётся в окне и спрашивает тему
по ``key``. Пока темы для окна нет, кнопка скрыта; когда учитель привяжет
тему в админке, она появится сама.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HelpTarget:
    """Окно программы, где может стоять кнопка «?»."""

    #: Ключ, который хранится в теме справки (``window_key``).
    key: str
    #: Название в списке «Окно» админки.
    title: str
    #: Где это окно, чтобы учитель узнал его в списке.
    where: str = ""


TARGETS: tuple[HelpTarget, ...] = (
    HelpTarget(
        "teacher_pick",
        "Окно «Подбор варианта»",
        "Редактор заданий → «Подбор варианта»",
    ),
    HelpTarget(
        "testing",
        "Страница «Тестирование»",
        "Боковое меню → «Тестирование»",
    ),
    HelpTarget(
        "tasks_editor",
        "Редактор заданий",
        "Администратор → «Редактор заданий»",
    ),
    HelpTarget(
        "class_stats",
        "Статистика класса",
        "Центр статистики → «Статистика класса»",
    ),
    HelpTarget(
        "teacher_tests",
        "Окно «Варианты учителя»",
        "Статистика класса → «Варианты учителя»",
    ),
    HelpTarget(
        "help_admin",
        "Раздел «Справка» администратора",
        "Администратор → «Справка»",
    ),
    HelpTarget(
        "cabinet",
        "Кабинет «Мой прогресс»",
        "Боковое меню → «Мой прогресс»",
    ),
)

_BY_KEY: dict[str, HelpTarget] = {target.key: target for target in TARGETS}


def target_by_key(window_key: str) -> HelpTarget | None:
    return _BY_KEY.get(str(window_key or ""))


def target_label(window_key: str) -> str:
    """Название окна для таблицы; пустой ключ — «Только в справке»."""
    target = target_by_key(window_key)
    if target is not None:
        return target.title
    return "Только в справке" if not window_key else str(window_key)


__all__ = ["HelpTarget", "TARGETS", "target_by_key", "target_label"]
