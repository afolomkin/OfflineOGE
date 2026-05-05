"""Правая часть главного окна — нативный график решаемости.

Phase 0 ставит сюда **один** ``ft.BarChart`` — сравнение решаемости
заданий 1..10 за два соседних 30-дневных периода (как левый верхний
график старого ``MainPanel``). Остальные пять подграфов
(``ax2``..``ax6``) переедут в следующих этапах миграции.

Идея: ``ft.BarChart`` нативный → отрисовка через Flutter, без
matplotlib и без PNG, → быстрее и легче по памяти.
"""
from __future__ import annotations

import flet as ft
import flet_charts as fc

from fapp.services.stats import gather_default_periods, gather_solutions_statistics
from fapp.state import state
from fapp.theme import Theme


def _format_period(start, end) -> str:
    return f"{start.strftime('%d.%m')}–{end.strftime('%d.%m')}"


def build_charts_panel() -> ft.Control:
    """Собирает правую часть главного окна: заголовок + BarChart."""

    if not state.filepath:
        return _placeholder("Не задан рабочий каталог (set.txt)")

    start_60, end_60, start_30, end_30 = gather_default_periods()
    tasks_left, percent_left = gather_solutions_statistics(state.filepath, start_60, end_60)
    _, percent_right = gather_solutions_statistics(state.filepath, start_30, end_30)

    label_left = _format_period(start_60, end_60)
    label_right = _format_period(start_30, end_30)

    groups: list[fc.BarChartGroup] = []
    for i, task_no in enumerate(tasks_left):
        groups.append(
            fc.BarChartGroup(
                x=task_no,
                rods=[
                    fc.BarChartRod(
                        from_y=0,
                        to_y=percent_left[i],
                        width=10,
                        color=Theme.CHART_PERIOD_LEFT,
                        tooltip=f"{label_left}: {percent_left[i]}%",
                        border_radius=2,
                    ),
                    fc.BarChartRod(
                        from_y=0,
                        to_y=percent_right[i],
                        width=10,
                        color=Theme.CHART_PERIOD_RIGHT,
                        tooltip=f"{label_right}: {percent_right[i]}%",
                        border_radius=2,
                    ),
                ],
            )
        )

    bar_chart = fc.BarChart(
        groups=groups,
        border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            label_size=40,
            title=ft.Text("Решаемость, %", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=18,
        ),
        bottom_axis=fc.ChartAxis(
            labels=[
                fc.ChartAxisLabel(
                    value=task_no,
                    label=ft.Text(str(task_no), size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
                )
                for task_no in tasks_left
            ],
            label_size=24,
        ),
        horizontal_grid_lines=fc.ChartGridLines(color=Theme.DIVIDER, width=1, dash_pattern=[3, 3]),
        max_y=100,
        min_y=0,
        interactive=True,
        expand=True,
    )

    legend = ft.Row(
        [
            _legend_dot(Theme.CHART_PERIOD_LEFT, label_left),
            _legend_dot(Theme.CHART_PERIOD_RIGHT, label_right),
        ],
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=24,
    )

    title = ft.Text(
        "Решаемость заданий за последние 60 дней",
        size=Theme.SIZE_LARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )

    placeholder_note = ft.Container(
        content=ft.Text(
            "Остальные графики (лидеры, динамика класса, теория, навыки) "
            "появятся в следующих этапах миграции на Flet.",
            size=Theme.SIZE_SMALL,
            color=Theme.TEXT_MUTED,
            italic=True,
            text_align=ft.TextAlign.CENTER,
        ),
        padding=ft.padding.symmetric(vertical=8),
    )

    return ft.Container(
        content=ft.Column(
            [
                title,
                ft.Container(content=legend, padding=ft.padding.only(top=4, bottom=8)),
                ft.Container(content=bar_chart, expand=True, padding=8),
                placeholder_note,
            ],
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        padding=20,
        expand=True,
    )


def _legend_dot(color: str, text: str) -> ft.Control:
    return ft.Row(
        [
            ft.Container(width=12, height=12, bgcolor=color, border_radius=2),
            ft.Text(text, size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
        ],
        spacing=6,
        tight=True,
    )


def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Text(text, size=Theme.SIZE_LARGE, color=Theme.TEXT_MUTED),
        bgcolor=Theme.BG_PANEL,
        alignment=ft.Alignment.CENTER,
        expand=True,
    )
