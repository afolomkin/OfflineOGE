"""Точка входа Flet-варианта OfflineOGE.

Минимальный аналог ``app/main.py``:

1. Прочитать ``set.txt`` (путь к рабочей папке).
2. Запустить ``flet.app(target=...)`` — нативное окно (``FLET_APP``).

Запуск:

    python start_flet.py
    # или эквивалентно
    python -m fapp.main
"""
from __future__ import annotations

import os
import sys

import flet as ft

from fapp import router
from fapp.state import state
from fapp.theme import Theme
from fapp._startup_loader import StartupLoader


VERS = "Версия 3.2.9-050526 · Flet"


def _read_filepath() -> str:
    """Читает рабочий каталог из ``set.txt``."""
    if getattr(sys, "frozen", False):
        st = os.path.join(os.path.dirname(sys.executable), "set.txt")
        try:
            with open(st, "r", encoding="utf-8") as fp:
                return fp.read().strip()
        except FileNotFoundError:
            return ""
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
        from fapp.services.db import get_setting
        state.organization_name = (
            get_setting(state.filepath, "organization_name", "") or ""
        ).strip()


def _flet_target(page: ft.Page) -> None:
    """Корневая функция Flet-приложения. Конфигурирует страницу,
    показывает экран загрузки, запускает асинхронную предзагрузку
    и отдаёт управление роутеру (``fapp.router``).

    NB: ``page.window.center()`` может быть корутиной в Flet >=0.25,
    поэтому обёрнут в try/except — если версия не поддерживает,
    окно просто откроется с заданными размерами.
    """
    page.title = "OfflineOGE"
    page.bgcolor = Theme.BG_BASE
    page.padding = 0
    try:
        page.window.width = 420
        page.window.height = 300
        page.window.resizable = False
        page.window.icon = ".any_files\\pictures\\logo.png"
        page.window.center()
    except Exception as exc:
        print(f"[fapp.main] window props warning: {exc}", file=sys.stderr)

    logo_path = ".any_files\\pictures\\logo.png"
    loader = StartupLoader(page, logo_src=logo_path)
    loader.show()
    page.run_task(_async_startup, page, loader)


async def _async_startup(page: ft.Page, loader: StartupLoader) -> None:
    """Асинхронный bootstrap: предзагрузка модулей → роутер."""
    await loader.run_async()
    try:
        page.title = ""
        page.window.maximized = True
        page.window.resizable = True
        page.window.min_width = 1100
        page.window.min_height = 700
        page.window.title_bar_hidden = True
        page.window.title_bar_buttons_hidden = True
        page.update()
    except Exception:
        pass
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
