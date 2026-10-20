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
                raw = fp.read().strip()
            if raw and not os.path.isabs(raw):
                raw = os.path.normpath(os.path.join(os.path.dirname(st), raw))
            return raw or ""
        except FileNotFoundError:
            return ""
    try:
        with open("set.txt", "r", encoding="utf-8") as fp:
            raw = fp.read().strip()
        if raw and not os.path.isabs(raw):
            raw = os.path.normpath(os.path.join(os.getcwd(), raw))
        return raw or ""
    except FileNotFoundError:
        return ""


def _ensure_db_schema(db_path: str) -> None:
    """Добавляет новые колонки в таблицу students, если их нет."""
    if not db_path or not os.path.exists(db_path):
        return
    try:
        import sqlite3
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("PRAGMA table_info(students)")
        existing_cols = {row[1] for row in c.fetchall()}
        if "academic_year" not in existing_cols:
            c.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
        if "school" not in existing_cols:
            c.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[fapp] schema migration: {e}")


def _bootstrap_state() -> None:
    """Заполняет ``fapp.state.state`` тем же набором значений, что
    ``app/main.py`` записывает в ``app._state``."""
    state.vers = VERS
    state.filepath = _read_filepath()
    if state.filepath:
        _ensure_db_schema(os.path.join(state.filepath, "database.db"))
        from fapp.services.db import get_setting
        state.organization_name = (
            get_setting(state.filepath, "organization_name", "") or ""
        ).strip()
        state.current_academic_year = (
            get_setting(state.filepath, "current_academic_year", "") or ""
        ).strip()
        state.current_school = (
            get_setting(state.filepath, "current_school", "") or ""
        ).strip()

        if state.current_academic_year:
            try:
                from app.core.settings_repo import academic_year_to_date_range
                _ay_start, _ay_end = academic_year_to_date_range(state.current_academic_year)
                state.graph_start_date = _ay_start
                state.graph_end_date = _ay_end
            except Exception:
                pass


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
