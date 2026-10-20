"""Экран загрузки при старте Flet-приложения OfflineOGE.

Выполняет предварительный импорт всех основных модулей и прогрев
кэша БД с визуальным индикатором прогресса (0–100 %, имена модулей).
"""
from __future__ import annotations

import asyncio

import flet as ft

from fapp.state import state
from fapp.theme import Theme

__all__ = ["StartupLoader", "PRELOAD_STEPS"]

# (import_path, display_text, cumulative_weight)
# weight — доля прогресса 0..1 к концу шага (строго возрастает до 1.0)
PRELOAD_STEPS: list[tuple[str, str, float]] = [
    # --- Лёгкие библиотеки ---
    ("flet_charts", "Графические компоненты", 0.02),
    ("app.core.tasks_repository", "Модуль заданий", 0.04),
    ("app.core.test_history_repo", "История тестов", 0.06),
    ("fapp.services.data_cache", "Кэш данных", 0.07),
    ("fapp.services.db", "База данных", 0.08),
    ("fapp.services.stats", "Статистика", 0.09),
    ("fapp.views.testing.services", "Сервисы тестирования", 0.10),
    ("fapp.views.main_view", "Главный экран", 0.16),
    ("fapp.views.testing_view", "Экран тестирования", 0.22),
    ("fapp.views.stats_view", "Экран статистики", 0.27),
    ("fapp.views.admin", "Экран администратора", 0.32),
    # --- Экраны статистики (29 шт.) ---
    ("fapp.views.stats.class_summary", "Статистика: сводка по классам", 0.34),
    ("fapp.views.stats.task_summary", "Статистика: задания", 0.35),
    ("fapp.views.stats.class_dynamics", "Статистика: динамика классов", 0.36),
    ("fapp.views.stats.student_summary", "Статистика: ученики", 0.37),
    ("fapp.views.stats.theory_analysis", "Статистика: анализ теории", 0.38),
    ("fapp.views.stats.theory_graph", "Статистика: графики теории", 0.39),
    ("fapp.views.stats.student_skills", "Статистика: навыки учеников", 0.40),
    ("fapp.views.stats.class_skills", "Статистика: навыки классов", 0.41),
    ("fapp.views.stats.time_check", "Статистика: контроль времени", 0.42),
    # --- Экраны администратора ---
    ("fapp.views.admin.records_panel", "Админ: записи", 0.44),
    ("fapp.views.admin.users_panel", "Админ: пользователи", 0.46),
    ("fapp.views.admin.dynamics", "Админ: динамика", 0.48),
    ("fapp.views.admin.analytics", "Админ: аналитика", 0.50),
    ("fapp.views.admin.theory_report", "Админ: отчёт по теории", 0.52),
    ("fapp.views.admin.task_list", "Админ: список заданий", 0.54),
    ("fapp.views.admin.task_add", "Админ: добавление заданий", 0.55),
    ("fapp.views.admin.task_errors", "Админ: ошибки заданий", 0.56),
    ("fapp.views.admin.skills_panel", "Админ: панель навыков", 0.57),
    ("fapp.views.admin.usage_report", "Админ: отчёт об использовании", 0.58),
    ("fapp.views.admin.low_coverage", "Админ: низкое покрытие", 0.59),
    ("fapp.views.admin.messages_panel", "Админ: сообщения", 0.60),
    ("fapp.views.admin.skill_labeler", "Админ: разметка навыков", 0.61),
    ("fapp.views.admin.level_recalc", "Админ: пересчёт уровней", 0.62),
    ("fapp.views.admin.level_reset", "Админ: сброс уровней", 0.63),
    ("fapp.views.admin.settings_panel", "Админ: настройки", 0.64),
    # --- Matplotlib + PIL ---
    ("matplotlib", "Matplotlib (движок)", 0.75),
    ("matplotlib.figure", "Matplotlib: Figure", 0.78),
    ("matplotlib.backends.backend_agg", "Matplotlib: Agg-рендер", 0.81),
    ("fapp.services.chart_renderer", "Рендер графиков", 0.83),
    ("PIL.Image", "PIL: Image", 0.87),
    ("PIL.ImageTk", "PIL: ImageTk", 0.90),
    # --- Прогрев кэша БД (только если есть рабочий каталог) ---
    ("__cache_students__", "Загрузка списка учеников…", 0.92),
    ("__cache_tasks__", "Загрузка количества заданий…", 0.93),
    ("__cache_dashboard__", "Загрузка данных главного дашборда…", 0.95),
    ("__cache_sessions__", "Загрузка сессий тестирования…", 0.97),
    ("__cache_answer_map__", "Загрузка карты ответов…", 0.99),
    ("__cache_task_cache__", "Прогрев кэша заданий…", 1.00),
]


class StartupLoader:
    """Отображает экран загрузки и выполняет предварительный импорт
    всех основных модулей с визуальным прогрессом.

    Использование::

        loader = StartupLoader(page)
        await loader.run_async()
        router.install(page)
    """

    def __init__(self, page: ft.Page, logo_src: str = "") -> None:
        self._page = page
        self._logo_src = logo_src
        self._progress = ft.ProgressBar(
            width=320,
            value=0,
            color=Theme.PRIMARY,
            bgcolor=Theme.BG_CARD,
        )
        self._status = ft.Text(
            "Загрузка…",
            size=14,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        )
        self._module_label = ft.Text(
            "",
            size=12,
            color=Theme.TEXT_SECONDARY,
        )

    # ----------------------------------------------------------------

    def _build_loading_card(self) -> ft.Container:
        items: list[ft.Control] = []
        if self._logo_src:
            items.append(ft.Image(src=self._logo_src, width=48, height=48))
            items.append(ft.Container(height=12))
        items.append(ft.ProgressRing(width=32, height=32, stroke_width=3, color=Theme.PRIMARY))
        items.append(ft.Container(height=16))
        items.append(self._status)
        items.append(ft.Container(height=12))
        items.append(ft.Container(content=self._progress, width=320))
        items.append(ft.Container(height=6))
        items.append(self._module_label)
        return ft.Container(
            content=ft.Column(items,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=0,
                tight=True,
            ),
            padding=ft.padding.all(24),
            bgcolor=Theme.BG_PANEL,
            border_radius=10,
            width=360,
        )

    def show(self) -> None:
        """Показывает компактный диалог загрузки поверх пустой страницы."""
        self._page.views.clear()
        self._page.views.append(ft.View(
            route="/__loading__",
            controls=[self._build_loading_card()],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            vertical_alignment=ft.MainAxisAlignment.CENTER,
            padding=0,
        ))
        self._page.update()

    def update(self, status: str, module_label: str, progress: float) -> None:
        """Обновляет текст и прогресс-бар."""
        self._status.value = status
        self._module_label.value = module_label
        self._progress.value = progress
        self._page.update()

    # ----------------------------------------------------------------

    async def run_async(self) -> None:
        """Асинхронный запуск цепочки предзагрузки с обновлением UI."""
        await asyncio.sleep(0)

        fp = state.filepath

        for import_path, display, weight in PRELOAD_STEPS:
            pct = int(weight * 100)
            self.update(f"Загрузка… {pct}%", display, weight)
            await asyncio.sleep(0)

            if import_path.startswith("__cache_"):
                self._run_cache_step(import_path, fp)
            else:
                self._run_import(import_path)

        self.update("Готово", "Запуск приложения…", 1.0)
        await asyncio.sleep(0)

    # --------------------------------------------------------- private

    @staticmethod
    def _run_import(import_path: str) -> None:
        """Импортирует модуль по полному пути.

        Для ``matplotlib`` дополнительно вызывает ``use("Agg")``,
        чтобы не тянуть GUI-бэкенд.
        """
        try:
            mod = __import__(import_path)
            if import_path == "matplotlib":
                mod.use("Agg")
        except Exception:
            pass

    @staticmethod
    def _run_cache_step(step: str, fp: str) -> None:
        """Выполняет шаг прогрева кэша БД (один запрос)."""
        if not fp:
            return
        try:
            if step == "__cache_students__":
                from fapp.services import data_cache
                data_cache.get_students(fp)
            elif step == "__cache_tasks__":
                from app.core.tasks_repository import count_tasks
                state.task_count = max(0, int(count_tasks(fp)))
            elif step == "__cache_dashboard__":
                from fapp.services.stats import get_main_dashboard_stats
                get_main_dashboard_stats(fp)
            elif step == "__cache_sessions__":
                from fapp.views.testing.services import get_sessions
                state.extra["testing_sessions"] = get_sessions(fp)
                state.extra["testing_sessions_path"] = fp
            elif step == "__cache_answer_map__":
                from app.core.tasks_repository import get_answer_map
                get_answer_map(fp)
            elif step == "__cache_task_cache__":
                from fapp.views.testing.services import _get_task_cache
                _get_task_cache(fp)
        except Exception:
            pass
