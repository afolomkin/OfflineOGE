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

from dataclasses import dataclass
from typing import Callable

import flet as ft

from fapp.theme import Theme
from fapp.views.stats.class_dynamics import build_class_dynamics_panel
from fapp.views.stats.class_skills import build_class_skills_panel
from fapp.views.stats.class_summary import build_class_summary_panel
from fapp.views.stats.student_skills import build_student_skills_panel
from fapp.views.stats.student_summary import build_student_summary_panel
from fapp.views.stats.task_summary import build_task_summary_panel
from fapp.views.stats.theory_analysis import build_theory_analysis_panel
from fapp.views.stats.theory_graph import build_theory_graph_panel
from fapp.views.stats.time_check import build_time_check_panel


@dataclass(frozen=True)
class _MenuItem:
    """Один пункт левого меню «Статистики»."""

    key: str
    label: str
    builder: Callable[[ft.Page], ft.Control]


def _menu_items() -> list[_MenuItem]:
    """Возвращает список пунктов в порядке, как в старом ``hub.py``."""
    return [
        _MenuItem(
            key="class_summary",
            label="Статистика класса",
            builder=build_class_summary_panel,
        ),
        _MenuItem(
            key="task_summary",
            label="Статистика по заданиям",
            builder=build_task_summary_panel,
        ),
        _MenuItem(
            key="class_dynamics",
            label="Динамика класса",
            builder=build_class_dynamics_panel,
        ),
        _MenuItem(
            key="student_summary",
            label="Индивидуальный анализ",
            builder=build_student_summary_panel,
        ),
        _MenuItem(
            key="theory_analysis",
            label="Анализ использования теории",
            builder=build_theory_analysis_panel,
        ),
        _MenuItem(
            key="theory_graph",
            label="График использования теории",
            builder=build_theory_graph_panel,
        ),
        _MenuItem(
            key="student_skills",
            label="Навыки ученика",
            builder=build_student_skills_panel,
        ),
        _MenuItem(
            key="class_skills",
            label="Навыки класса",
            builder=build_class_skills_panel,
        ),
        _MenuItem(
            key="time_check",
            label="Проверка времени",
            builder=build_time_check_panel,
        ),
    ]


def build_stats_view(page: ft.Page) -> ft.View:
    """Собирает Flet-View ``/stats`` целиком."""

    items = _menu_items()
    content_holder = ft.Container(expand=True, bgcolor=Theme.BG_PANEL)

    button_refs: list[ft.Container] = []
    state_active: dict[str, str] = {"key": items[0].key}

    def select(item: _MenuItem) -> None:
        state_active["key"] = item.key
        for btn in button_refs:
            btn.bgcolor = (
                Theme.PRIMARY_LIGHT if btn.data == item.key else "#FFFFFF"
            )
            btn.update()
        content_holder.content = item.builder(page)
        content_holder.update()

    def make_button(item: _MenuItem) -> ft.Container:
        is_first = item.key == items[0].key
        btn = ft.Container(
            content=ft.Row(
                [
                    ft.Container(
                        width=4,
                        bgcolor=Theme.PRIMARY if is_first else "#FFFFFF",
                    ),
                    ft.Container(
                        content=ft.Text(
                            item.label,
                            size=Theme.SIZE_NORMAL,
                            color=Theme.TEXT_PRIMARY,
                            weight=ft.FontWeight.W_500,
                        ),
                        padding=ft.padding.symmetric(horizontal=14, vertical=14),
                        expand=True,
                    ),
                ],
                spacing=0,
            ),
            bgcolor=Theme.PRIMARY_LIGHT if is_first else "#FFFFFF",
            data=item.key,
            on_click=lambda _e, it=item: select(it),
            on_hover=_hover_handler,
            ink=True,
        )
        return btn

    button_refs = [make_button(it) for it in items]

    def go_back(_e: ft.ControlEvent) -> None:
        page.go("/")

    sidebar = ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Text(
                        "Статистика",
                        size=Theme.SIZE_XLARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_PRIMARY,
                    ),
                    padding=ft.padding.symmetric(horizontal=14, vertical=20),
                ),
                ft.Column(button_refs, spacing=0, expand=False),
                ft.Container(expand=True),
                ft.Container(
                    content=ft.FilledButton(
                        content=ft.Text("← На главную"),
                        on_click=go_back,
                        style=ft.ButtonStyle(
                            bgcolor="#FFFFFF",
                            color=Theme.TEXT_PRIMARY,
                            shape=ft.RoundedRectangleBorder(radius=0),
                            padding=ft.padding.symmetric(horizontal=14, vertical=14),
                        ),
                        width=280,
                    ),
                    padding=ft.padding.all(0),
                ),
            ],
            spacing=0,
            expand=True,
        ),
        width=280,
        bgcolor="#FFFFFF",
        border=ft.border.only(right=ft.BorderSide(1, Theme.BORDER)),
    )

    # стартовый контент = первый пункт
    content_holder.content = items[0].builder(page)

    # Оборачиваем Row в Container(expand=True) — в новых Flet/Flutter
    # без этого вложенный Row не получает высоты от View.
    return ft.View(
        route="/stats",
        controls=[
            ft.Container(
                content=ft.Row(
                    [sidebar, content_holder],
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
    # активный пункт всегда подсвечен PRIMARY_LIGHT, остальные — белые/hover
    is_hovering = e.data == "true"
    # если у пункта уже включён primary_light (он активный), не трогаем
    if container.bgcolor == Theme.PRIMARY_LIGHT:
        return
    container.bgcolor = "#F1F5F9" if is_hovering else "#FFFFFF"
    container.update()
