"""Точка входа Flet-варианта OfflineOGE.

Минимальный аналог ``app/main.py``:

1. Прочитать ``set.txt`` (путь к рабочей папке).
2. Запустить ``flet.app(target=...)`` — нативное окно (``FLET_APP``).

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
import threading

import flet as ft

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
        from fapp.services.db import get_setting
        state.organization_name = (
            get_setting(state.filepath, "organization_name", "") or ""
        ).strip()
        # Фоновая предзагрузка ДО ft.app() — даёт фору 200-800 мс,
        # пока Flutter-движок стартует. Прогреваем data_cache,
        # task_count, flet_charts и тяжёлые модули stats/admin.
        threading.Thread(target=_early_preload, daemon=True).start()


def _early_preload() -> None:
    """Предзагрузка: students + main/testing/stats/admin caches."""
    fp = state.filepath
    if not fp:
        return
    from fapp.services import data_cache
    data_cache.get_students(fp)
    if not state.task_count:
        try:
            from app.core.tasks_repository import count_tasks
            state.task_count = max(0, int(count_tasks(fp)))
        except Exception:
            pass
    try:
        import flet_charts  # noqa: F401
    except Exception:
        pass
    try:
        from fapp.services.stats import get_main_dashboard_stats
        get_main_dashboard_stats(fp)
    except Exception:
        pass
    # Прогрев импорта test_history_repo (используется в gather_solutions_statistics)
    try:
        from app.core import test_history_repo  # noqa: F401
        test_history_repo.iter_records  # ensure loaded
    except Exception:
        pass
    try:
        from fapp.views.testing.services import _get_task_cache
        _get_task_cache(fp)
    except Exception:
        pass
    try:
        from fapp.views.testing.services import get_sessions
        state.extra["testing_sessions"] = get_sessions(fp)
        state.extra["testing_sessions_path"] = fp
    except Exception:
        pass
    try:
        from app.core.tasks_repository import get_answer_map
        get_answer_map(fp)
    except Exception:
        pass
    for module_name in (
        "fapp.views.stats.class_summary",
        "fapp.views.stats.task_summary",
        "fapp.views.stats.class_dynamics",
        "fapp.views.stats.student_summary",
        "fapp.views.stats.theory_analysis",
        "fapp.views.stats.theory_graph",
        "fapp.views.stats.student_skills",
        "fapp.views.stats.class_skills",
        "fapp.views.stats.time_check",
        "fapp.views.admin.records_panel",
        "fapp.views.admin.users_panel",
        "fapp.views.admin.dynamics",
        "fapp.views.admin.analytics",
        "fapp.views.admin.theory_report",
        "fapp.views.admin.task_list",
        "fapp.views.admin.task_add",
        "fapp.views.admin.task_errors",
        "fapp.views.admin.skills_panel",
        "fapp.views.admin.usage_report",
        "fapp.views.admin.low_coverage",
        "fapp.views.admin.messages_panel",
        "fapp.views.admin.skill_labeler",
        "fapp.views.admin.level_recalc",
        "fapp.views.admin.level_reset",
        "fapp.views.admin.settings_panel",
    ):
        try:
            __import__(module_name)
        except Exception:
            pass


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
