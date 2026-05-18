"""Хаб «Статистика» на Flet (зеркало ``app.stats.hub.StatisticsHubWindow``).

Слева — узкий вертикальный сайдбар с 9 пунктами меню; справа — область
контента, которая меняется по клику. После Этапа 1.0 + текущего PR все
9 панелей переехали на Flet и больше не зависят от ``app/stats/`` UI:

* «Статистика класса» (``stats.class_summary``)
* «Статистика по заданиям» (``stats.task_summary``)
* «Динамика класса» (``stats.class_dynamics``)
* «Индивидуальный анализ» (``stats.student_summary``)
* «Анализ использования теории» (``stats.theory_analysis``)
* «График использования теории» (``stats.theory_graph``)
* «Навыки ученика» (``stats.student_skills``)
* «Навыки класса» (``stats.class_skills``)
* «Проверка времени» (``stats.time_check``)

Реализация всех панелей идёт через единые помощники:
``stats._form`` (стилизованные дропдауны/кнопки), ``fapp.services.db``
(чтение settings/database), ``fapp.theme.Theme`` (цвета/шрифты).
Тяжёлые матплот-визуализации (heatmap, теория-графики) рендерятся в
PNG и встраиваются как ``ft.Image`` — нативные Flet-чарты используются
везде, где это возможно (LineChart/BarChart).
"""
from __future__ import annotations

import asyncio
from importlib import import_module
from dataclasses import dataclass

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._loading import loading_panel

# Explicit imports for PyInstaller: import_module() calls are invisible
# to the static analyser, so these modules would be missing from the exe.
import fapp.views.stats.class_summary as _hi_class_summary  # noqa: F401
import fapp.views.stats.task_summary as _hi_task_summary  # noqa: F401
import fapp.views.stats.class_dynamics as _hi_class_dynamics  # noqa: F401
import fapp.views.stats.student_summary as _hi_student_summary  # noqa: F401
import fapp.views.stats.theory_analysis as _hi_theory_analysis  # noqa: F401
import fapp.views.stats.theory_graph as _hi_theory_graph  # noqa: F401
import fapp.views.stats.student_skills as _hi_student_skills  # noqa: F401
import fapp.views.stats.class_skills as _hi_class_skills  # noqa: F401
import fapp.views.stats.time_check as _hi_time_check  # noqa: F401


STATS_MENU_HOVER_BG = Theme.BORDER


@dataclass(frozen=True)
class _MenuItem:
    """Один пункт левого меню «Статистики»."""

    key: str
    label: str
    icon: str
    hint: str
    module: str
    builder_name: str

    def build(self, page: ft.Page) -> ft.Control:
        module = import_module(self.module)
        builder = getattr(module, self.builder_name)
        return builder(page)


_PANEL_CACHE_KEY = "_stats_panel_cache"
_PREFETCHED_KEY = "_stats_prefetched_keys"
_BUILDING_KEY = "_stats_building_keys"


def _panel_cache() -> dict[str, ft.Control]:
    cache = state.extra.get(_PANEL_CACHE_KEY)
    if isinstance(cache, dict):
        return cache
    cache = {}
    state.extra[_PANEL_CACHE_KEY] = cache
    return cache


def invalidate_stats_panel_cache() -> None:
    state.extra.pop(_PANEL_CACHE_KEY, None)
    state.extra.pop(_PREFETCHED_KEY, None)
    state.extra.pop(_BUILDING_KEY, None)


def _menu_items() -> list[_MenuItem]:
    """Возвращает список пунктов в порядке, как в старом ``hub.py``."""
    return [
        _MenuItem(
            key="class_summary",
            label="Статистика класса",
            icon=icons.SCHOOL,
            hint="таблица, оценки, журнал и CSV",
            module="fapp.views.stats.class_summary",
            builder_name="build_class_summary_panel",
        ),
        _MenuItem(
            key="task_summary",
            label="Статистика по заданиям",
            icon=icons.BAR_CHART,
            hint="карта проблем, ученик, рост класса",
            module="fapp.views.stats.task_summary",
            builder_name="build_task_summary_panel",
        ),
        _MenuItem(
            key="class_dynamics",
            label="Динамика класса",
            icon=icons.TIMELINE,
            hint="динамика оценок по ученикам",
            module="fapp.views.stats.class_dynamics",
            builder_name="build_class_dynamics_panel",
        ),
        _MenuItem(
            key="student_summary",
            label="Индивидуальный анализ",
            icon=icons.EMOJI_EVENTS,
            hint="сравнение периодов ученика",
            module="fapp.views.stats.student_summary",
            builder_name="build_student_summary_panel",
        ),
        _MenuItem(
            key="theory_analysis",
            label="Анализ использования теории",
            icon=icons.PSYCHOLOGY,
            hint="П1 vs П2 по открытиям теории",
            module="fapp.views.stats.theory_analysis",
            builder_name="build_theory_analysis_panel",
        ),
        _MenuItem(
            key="theory_graph",
            label="График использования теории",
            icon=icons.TIMELINE,
            hint="графики по классам и периодам",
            module="fapp.views.stats.theory_graph",
            builder_name="build_theory_graph_panel",
        ),
        _MenuItem(
            key="student_skills",
            label="Навыки ученика",
            icon=icons.PSYCHOLOGY,
            hint="таблица и диаграмма навыков",
            module="fapp.views.stats.student_skills",
            builder_name="build_student_skills_panel",
        ),
        _MenuItem(
            key="class_skills",
            label="Навыки класса",
            icon=icons.SCHOOL,
            hint="сводка навыков и сортировка",
            module="fapp.views.stats.class_skills",
            builder_name="build_class_skills_panel",
        ),
        _MenuItem(
            key="time_check",
            label="Проверка времени",
            icon=icons.STAR_OUTLINE,
            hint="быстрые решения и подозрительные ответы",
            module="fapp.views.stats.time_check",
            builder_name="build_time_check_panel",
        ),
    ]


def build_stats_view(page: ft.Page) -> ft.View:
    """Собирает Flet-View ``/stats`` целиком."""

    items = _menu_items()
    content_holder = ft.Container(
        expand=True,
        bgcolor=Theme.BG_PANEL,
        border_radius=12,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )

    button_refs: list[ft.Container] = []
    def select(item: _MenuItem) -> None:
        for btn in button_refs:
            if isinstance(btn.data, dict):
                btn.data["active"] = btn.data.get("key") == item.key
            _apply_button_state(btn, _is_active_button(btn), False)
            _safe_update(btn)
        active_title.value = item.label
        active_hint.value = item.hint
        cached = _panel_cache().get(item.key)
        content_holder.content = cached or loading_panel(
            "Загрузка раздела...",
            f"Готовим «{item.label}».",
        )
        _safe_update(content_holder)
        _safe_update(active_header)
        if cached is not None:
            _start_prefetch(page, items, skip_key=item.key)
            return
        try:
            page.run_task(_load_stats_panel, item, content_holder, page, items)
        except Exception:
            content_holder.content = item.build(page)
            _safe_update(content_holder)
            _safe_update(active_header)

    active_title = ft.Text(
        items[0].label,
        size=Theme.SIZE_LARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )
    active_hint = ft.Text(
        items[0].hint,
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_SECONDARY,
    )
    active_header = ft.Container(
        content=ft.Column(
            [active_title, active_hint],
            spacing=0,
            tight=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=10,
        padding=ft.padding.symmetric(horizontal=18, vertical=8),
    )

    def make_button(item: _MenuItem) -> ft.Container:
        is_first = item.key == items[0].key
        btn = ft.Container(
            content=ft.Row(
                [
                    ft.Container(
                        width=5,
                        height=52,
                        bgcolor=Theme.PRIMARY if is_first else Theme.BG_PANEL,
                        border_radius=ft.border_radius.only(
                            top_right=4,
                            bottom_right=4,
                        ),
                    ),
                    ft.Container(
                        content=ft.Icon(
                            item.icon,
                            size=20,
                            color=Theme.PRIMARY if is_first else Theme.TEXT_TERTIARY,
                        ),
                        padding=ft.padding.only(left=12, right=10),
                    ),
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Text(
                                    item.label,
                                    size=Theme.SIZE_NORMAL,
                                    color=Theme.TEXT_PRIMARY,
                                    weight=ft.FontWeight.W_600 if is_first else ft.FontWeight.W_500,
                                ),
                                ft.Text(
                                    item.hint,
                                    size=Theme.SIZE_SMALL,
                                    color=Theme.TEXT_TERTIARY,
                                    no_wrap=True,
                                ),
                            ],
                            spacing=1,
                            tight=True,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.symmetric(vertical=8),
                        expand=True,
                    ),
                ],
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            height=58,
            bgcolor=Theme.PRIMARY_LIGHT if is_first else Theme.BG_PANEL,
            border_radius=8,
            margin=ft.margin.symmetric(horizontal=8, vertical=2),
            data={"key": item.key, "active": is_first},
            on_click=lambda _e, it=item: select(it),
            on_hover=_hover_handler,
            ink=True,
            animate=ft.Animation(duration=120, curve=ft.AnimationCurve.EASE_OUT),
        )
        return btn

    button_refs = [make_button(it) for it in items]

    def go_back(_e: ft.ControlEvent) -> None:
        page.go("/")

    sidebar = ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                "Статистика",
                                size=Theme.SIZE_XLARGE,
                                weight=ft.FontWeight.BOLD,
                                color=Theme.TEXT_PRIMARY,
                            ),
                            ft.Text(
                                "Все отчёты в одном месте",
                                size=Theme.SIZE_SMALL,
                                color=Theme.TEXT_TERTIARY,
                            ),
                        ],
                        spacing=2,
                        tight=True,
                    ),
                    padding=ft.padding.symmetric(horizontal=18, vertical=18),
                ),
                ft.Column(button_refs, spacing=0, expand=False),
                ft.Container(expand=True),
                _back_button(go_back),
            ],
            spacing=0,
            expand=True,
        ),
        width=320,
        bgcolor=Theme.BG_PANEL,
        border=ft.border.only(right=ft.BorderSide(1, Theme.BORDER)),
    )

    content_holder.content = loading_panel(
        "Загрузка статистики...",
        f"Готовим «{items[0].label}».",
    )
    content_area = ft.Container(
        content=ft.Column(
            [active_header, content_holder],
            spacing=8,
            expand=True,
        ),
        expand=True,
        padding=ft.padding.all(8),
        bgcolor=Theme.BG_BASE,
    )
    try:
        page.run_task(_load_initial_stats_panel, items[0], content_holder, page, items)
    except Exception:
        content_holder.content = items[0].build(page)

    # Оборачиваем Row в Container(expand=True) — в новых Flet/Flutter
    # без этого вложенный Row не получает высоты от View.
    return ft.View(
        route="/stats",
        controls=[
            ft.Container(
                content=ft.Row(
                    [sidebar, content_area],
                    spacing=0,
                    expand=True,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
                expand=True,
            )
        ],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_BASE,
    )


def _hover_handler(e: ft.HoverEvent) -> None:
    container: ft.Container = e.control  # type: ignore[assignment]
    is_hovering = _hover_state(e)
    _apply_button_state(container, _is_active_button(container), is_hovering)
    _safe_update(container)


def _apply_button_state(
    container: ft.Container,
    is_active: bool,
    is_hovering: bool,
) -> None:
    container.bgcolor = STATS_MENU_HOVER_BG if is_hovering else (
        Theme.PRIMARY_LIGHT if is_active else Theme.BG_PANEL
    )
    if not isinstance(container.content, ft.Row) or len(container.content.controls) < 3:
        return
    indicator = container.content.controls[0]
    icon_box = container.content.controls[1]
    text_box = container.content.controls[2]
    if isinstance(indicator, ft.Container):
        indicator.bgcolor = Theme.PRIMARY if is_active else container.bgcolor
    if isinstance(icon_box, ft.Container) and isinstance(icon_box.content, ft.Icon):
        icon_box.content.color = Theme.PRIMARY if is_active else Theme.TEXT_TERTIARY
    if isinstance(text_box, ft.Container) and isinstance(text_box.content, ft.Column):
        title = text_box.content.controls[0]
        hint = text_box.content.controls[1]
        if isinstance(title, ft.Text):
            title.weight = ft.FontWeight.W_600 if is_active else ft.FontWeight.W_500
        if isinstance(hint, ft.Text):
            hint.color = Theme.TEXT_SECONDARY if is_active else Theme.TEXT_TERTIARY


def _back_button(go_back) -> ft.Container:
    return ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    width=5,
                    height=52,
                    bgcolor=Theme.BG_PANEL,
                    border_radius=ft.border_radius.only(top_right=4, bottom_right=4),
                ),
                ft.Container(
                    content=ft.Icon(
                        icons.LOGOUT,
                        size=20,
                        color=Theme.TEXT_TERTIARY,
                    ),
                    padding=ft.padding.only(left=12, right=10),
                ),
                ft.Text(
                    "На главную",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    expand=True,
                ),
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        height=58,
        bgcolor=Theme.BG_PANEL,
        border_radius=8,
        margin=ft.margin.only(left=8, right=8, bottom=16, top=8),
        data={"key": "back", "active": False},
        on_click=go_back,
        on_hover=_hover_handler,
        ink=True,
        animate=ft.Animation(duration=120, curve=ft.AnimationCurve.EASE_OUT),
    )


def _hover_state(e: ft.ControlEvent) -> bool:
    if isinstance(e.data, bool):
        return e.data
    if isinstance(e.data, str):
        return e.data.strip().lower() == "true"
    return bool(e.data)


def _is_active_button(container: ft.Container) -> bool:
    return isinstance(container.data, dict) and container.data.get("active") is True


def _safe_update(control: ft.Control) -> None:
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp] stats view update skipped: {exc}")


async def _load_initial_stats_panel(
    item: _MenuItem,
    content_holder: ft.Container,
    page: ft.Page,
    items: list[_MenuItem],
) -> None:
    content_holder.content = await _build_or_get_panel(item, page)
    _safe_update(content_holder)
    _start_prefetch(page, items, skip_key=item.key)


async def _load_stats_panel(
    item: _MenuItem,
    content_holder: ft.Container,
    page: ft.Page,
    items: list[_MenuItem],
) -> None:
    content_holder.content = await _build_or_get_panel(item, page)
    _safe_update(content_holder)
    _start_prefetch(page, items, skip_key=item.key)


async def _build_or_get_panel(item: _MenuItem, page: ft.Page) -> ft.Control:
    cache = _panel_cache()
    cached = cache.get(item.key)
    if cached is not None:
        return cached
    panel = await asyncio.to_thread(item.build, page)
    cache[item.key] = panel
    return panel


async def _prefetch_panel(item: _MenuItem, page: ft.Page) -> None:
    building = state.extra.setdefault(_BUILDING_KEY, set())
    prefetched = state.extra.setdefault(_PREFETCHED_KEY, set())
    if not isinstance(building, set) or not isinstance(prefetched, set):
        return
    if item.key in building or item.key in prefetched or item.key in _panel_cache():
        return
    building.add(item.key)
    try:
        _panel_cache()[item.key] = await asyncio.to_thread(item.build, page)
        prefetched.add(item.key)
    except Exception as exc:
        print(f"[fapp] stats prefetch skipped for {item.key}: {exc}")
    finally:
        building.discard(item.key)


async def _prefetch_stats_panels(
    page: ft.Page,
    items: list[_MenuItem],
    skip_key: str,
) -> None:
    for item in items:
        if item.key == skip_key:
            continue
        await _prefetch_panel(item, page)
        await asyncio.sleep(0)


def _start_prefetch(page: ft.Page, items: list[_MenuItem], *, skip_key: str) -> None:
    try:
        page.run_task(_prefetch_stats_panels, page, items, skip_key)
    except Exception as exc:
        print(f"[fapp] stats prefetch start skipped: {exc}")
