"""Точка входа Flet-варианта OfflineOGE.

Минимальный аналог ``app/main.py``:

1. Прочитать ``set.txt`` (путь к рабочей папке).
2. Поднять диапазон дат для графиков из таблицы ``settings`` базы
   ``database.db`` (через существующий ``app.core.settings_repo``).
3. Запустить ``flet.app(target=...)`` — нативное окно (``FLET_APP``).

В Phase 0 на Flet перенесено только главное окно. Кнопки
«Тестирование», «Статистика», «Администратор» пока показывают
сообщение-заглушку — старый tk-UI запускается отдельным
``python start.py`` (не сломан).

Запуск:

    python start_flet.py
    # или эквивалентно
    python -m fapp.main
"""
from __future__ import annotations

import os
import sys

import flet as ft

from app.core import settings_repo  # type: ignore[import-untyped]

from fapp import router
from fapp.state import state
from fapp.theme import Theme


VERS = "Версия 3.2.9-050526 · Flet"


def _read_filepath() -> str:
    """Читает рабочий каталог из ``set.txt`` (как в ``app/main.py``)."""
    try:
        with open("set.txt", "r", encoding="utf-8") as fp:
            return fp.read().strip()
    except FileNotFoundError:
        return ""


def _bootstrap_state() -> None:
    """Заполняет ``fapp.state.state`` тем же набором значений, что
    ``app/main.py`` записывает в ``app._state``."""
    state.vers = VERS
    state.filepath = _read_filepath()

    if state.filepath:
        try:
            start, end = settings_repo.get_date_range(
                state.filepath,
                default_start="2022-09-01",
                default_end="2026-12-31",
            )
            state.graph_start_date = start
            state.graph_end_date = end
        except Exception as exc:  # pragma: no cover — не валим приложение из-за БД
            print(f"[fapp] Не удалось прочитать диапазон дат графиков: {exc}", file=sys.stderr)


def _flet_target(page: ft.Page) -> None:
    """Корневая функция Flet-приложения. Конфигурирует страницу и
    отдаёт управление роутеру (``fapp.router``).

    NB: ``page.window.center()`` намеренно не вызываем — в новых версиях
    Flet (>=0.25 / встроенный flutter-engine) это уже корутина, и из
    синхронного target её дёргать нельзя (``RuntimeWarning: coroutine
    'Window.center' was never awaited``). Размер окна задаём явно, а
    позиционированием пусть управляет WM — это поведение совпадает с
    Этапом 0 до маршрутизации.
    """
    # Базовая конфигурация страницы — выставляем ДО роутера, чтобы даже
    # при сбое в render() пользователь видел корректный фон и размеры
    # окна, а не дефолтное «flet» окно с серой заливкой.
    #
    # ``page.title = ""`` + ``title_bar_hidden = True`` — убираем native
    # title bar Flutter Linux. Это ровно то поведение, что было в
    # старом tk-UI через ``_state.nachalo.overrideredirect(True)``.
    # Перетаскивание окна делает ``ft.WindowDragArea`` поверх
    # info-баннера в ``fapp.views.main_view``; кнопки свернуть/закрыть —
    # тоже там.
    page.title = ""
    page.bgcolor = Theme.BG_BASE
    page.padding = 0
    try:
        page.window.width = 1440
        page.window.height = 900
        page.window.min_width = 1100
        page.window.min_height = 700
        page.window.title_bar_hidden = True
        page.window.title_bar_buttons_hidden = True
    except Exception as exc:  # pragma: no cover — нестрашно, окно просто откроется в дефолте
        print(f"[fapp.main] window props warning: {exc}", file=sys.stderr)
    router.install(page)


def main() -> None:
    """Точка входа: bootstrap → ``ft.app(...)``."""
    _bootstrap_state()
    if not state.filepath:
        print(
            "[fapp] Внимание: файл set.txt не найден или пуст. "
            "Главное окно запустится, но графики и БД будут недоступны.",
            file=sys.stderr,
        )
    elif not os.path.isdir(state.filepath):
        print(
            f"[fapp] Внимание: рабочий каталог '{state.filepath}' не существует. "
            "Графики и БД будут недоступны.",
            file=sys.stderr,
        )

    ft.app(target=_flet_target, view=ft.AppView.FLET_APP)


if __name__ == "__main__":
    main()
