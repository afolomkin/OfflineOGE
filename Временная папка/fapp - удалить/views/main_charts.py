"""Шесть графиков правой панели главного окна — нативные flet_charts.

Fast-путь: Flutter/Skia рендерит графики через GPU, без matplotlib.
Данные берутся из data_cache (один SQL-запрос при старте, кэш на сессию).
"""
from __future__ import annotations

import math

import flet as ft
import flet_charts as fc

from fapp import icons
from fapp.services.stats import (
    MainDashboardStats,
    StudentSnapshot,
    gather_class_averages,
    gather_class_skills,
    gather_class_test_counts,
    gather_class_theory_usage,
    gather_default_periods,
    gather_solutions_statistics,
    gather_testing_dynamics,
    gather_top_students_by_avg,
    gather_top_students_by_rating,
    _parse_date,
)
from fapp.state import state
from fapp.theme import Theme


def _dashboard_stats() -> MainDashboardStats | None:
    from fapp.services.stats import get_cached_main_dashboard_stats

    return get_cached_main_dashboard_stats(state.filepath) if state.filepath else None


# ----------------------------------------------------------------- helpers

def _ensure_graph_date_range() -> None:
    if state.graph_start_date or state.graph_end_date or not state.filepath:
        return
    try:
        from app.core import settings_repo
        start, end = settings_repo.get_date_range(
            state.filepath,
            default_start="2022-09-01",
            default_end="2026-12-31",
        )
        state.graph_start_date = start
        state.graph_end_date = end
    except Exception:
        state.graph_start_date = "2022-09-01"
        state.graph_end_date = "2026-12-31"


def _no_data(message: str = "Нет данных") -> ft.Control:
    return ft.Column(
        [
            ft.Container(expand=True),
            ft.Icon(icons.INSIGHTS, size=36, color=Theme.TEXT_MUTED),
            ft.Text(message, size=Theme.SIZE_SMALL, color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER),
            ft.Container(expand=True),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=4,
        expand=True,
    )


def _legend_dot(color: str, label: str) -> ft.Control:
    return ft.Row(
        [
            ft.Container(width=10, height=10, bgcolor=color, border_radius=2),
            ft.Text(label, size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
        ],
        spacing=6, tight=True,
    )


def _axis_text(value: object) -> ft.Text:
    return ft.Text(str(value), size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY)


def _grid_lines() -> fc.ChartGridLines:
    return fc.ChartGridLines(color=Theme.DIVIDER, width=1, dash_pattern=[3, 3])


def _left_labels(*, min_y: float = 0, max_y: float = 100, step: int = 20) -> list[fc.ChartAxisLabel]:
    return [
        fc.ChartAxisLabel(value=float(v), label=_axis_text(str(v)))
        for v in range(int(min_y), int(max_y) + 1, step)
    ]


def _auto_left_labels(min_y: float = 0, max_y: float = 100) -> list[fc.ChartAxisLabel]:
    diff = max_y - min_y
    if diff <= 10:
        step = 1
    elif diff <= 50:
        step = 5
    else:
        step = 10
    return _left_labels(min_y=min_y, max_y=max_y, step=step)


def _darken_hex(color: str, amount: float = 0.7) -> str:
    """Возвращает более тёмный оттенок того же цвета."""
    color = color.lstrip("#")
    r, g, b = int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
    r = max(0, min(255, int(r * amount)))
    g = max(0, min(255, int(g * amount)))
    b = max(0, min(255, int(b * amount)))
    return f"#{r:02X}{g:02X}{b:02X}"


# ----------------------------------------------------------- ax1: solutions

def _format_period(start, end) -> str:
    return f"{start.strftime('%d.%m')}–{end.strftime('%d.%m')}"


def build_solutions_chart() -> ft.Control:
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")
    _ensure_graph_date_range()
    cached = _dashboard_stats()
    if cached is not None:
        tasks_left, percent_left, percent_right, start_60, end_60, start_30, end_30 = cached.solutions
    else:
        start_60, end_60, start_30, end_30 = gather_default_periods()
        tasks_left, percent_left = gather_solutions_statistics(state.filepath, start_60, end_60)
        _, percent_right = gather_solutions_statistics(state.filepath, start_30, end_30)
    if not any(percent_left) and not any(percent_right):
        return _no_data("Нет данных за последние 60 дней")

    label_left = _format_period(start_60, end_60)
    label_right = _format_period(start_30, end_30)

    groups = [
        fc.BarChartGroup(
            x=task_no,
            rods=[
                fc.BarChartRod(from_y=0, to_y=percent_left[i], width=8,
                               color=Theme.CHART_PERIOD_LEFT,
                               border_radius=2),
                fc.BarChartRod(from_y=0, to_y=percent_right[i], width=8,
                               color=Theme.CHART_PERIOD_RIGHT,
                               border_radius=2),
            ],
        )
        for i, task_no in enumerate(tasks_left)
    ]

    chart = fc.BarChart(
        groups=groups,
        border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            labels=_left_labels(),
            label_size=32,
            title=ft.Text("Решаемость, %", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=18,
        ),
        bottom_axis=fc.ChartAxis(
            labels=[fc.ChartAxisLabel(value=task_no, label=_axis_text(task_no))
                    for task_no in tasks_left],
            label_size=22,
        ),
        horizontal_grid_lines=_grid_lines(),
        max_y=100, min_y=0,
        interactive=False, expand=True,
    )

    return ft.Column([
        ft.Container(
            content=ft.Row([
                _legend_dot(Theme.CHART_PERIOD_LEFT, label_left),
                _legend_dot(Theme.CHART_PERIOD_RIGHT, label_right),
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=18),
            padding=ft.padding.only(bottom=4),
        ),
        ft.Container(content=chart, expand=True),
    ], spacing=0, expand=True)


# ----------------------------------------------- ax2 / ax5: ranking helpers

_RATING_BAR_COLORS = Theme.CHART_LEADERS
_AVG_BAR_COLORS = ["#a8c5e6", "#a3dcc1", "#ffb3b3", "#ffe89d", "#c9c4f0"]
_RANKING_BAR_AREA_H = 300
_RANKING_BAR_WIDTH = 56
_RANKING_BAR_MIN_H = 28


def _ranking_panel(
    snapshots: list[StudentSnapshot], *,
    value_key: str, max_y: float, bar_colors: list[str],
    top_label_fn,
) -> ft.Control:
    columns: list[ft.Control] = []
    for i, s in enumerate(snapshots):
        value = float(getattr(s, value_key))
        ratio = max(0.0, min(1.0, value / max_y)) if max_y else 0.0
        bar_h = max(_RANKING_BAR_MIN_H, ratio * _RANKING_BAR_AREA_H)
        color = bar_colors[i % len(bar_colors)]

        klass = f" ({s.klass})" if s.klass else ""
        full_name = f"{s.name}{klass}"
        char_px = 8.0
        margin = 16
        max_chars = max(3, int((bar_h - margin) / char_px))
        parts = s.name.split()
        if len(full_name) <= max_chars:
            display_name = full_name
        elif len(parts) >= 2 and len(f"{parts[0]} {parts[1][0]}.{klass}") <= max_chars:
            display_name = f"{parts[0]} {parts[1][0]}.{klass}"
        elif parts and len(parts[0] + klass) <= max_chars:
            display_name = parts[0] + klass
        elif parts:
            display_name = parts[0][:max_chars]
        else:
            display_name = full_name[:max_chars]

        text_natural_w = max(40, int(len(display_name) * char_px) + 16)
        text_natural_h = 20

        name_text = ft.Text(display_name, size=14, color="#1F1F1F",
                            weight=ft.FontWeight.W_500, no_wrap=True,
                            text_align=ft.TextAlign.CENTER)
        rotated_inner = ft.Container(
            width=text_natural_w, height=text_natural_h,
            alignment=ft.Alignment.CENTER, content=name_text,
            rotate=ft.Rotate(angle=-math.pi / 2, alignment=ft.Alignment.CENTER),
            left=(_RANKING_BAR_WIDTH - text_natural_w) / 2,
            top=(bar_h - text_natural_h) / 2,
        )

        bar_box = ft.Container(
            width=_RANKING_BAR_WIDTH, height=bar_h,
            gradient=ft.LinearGradient(
                begin=ft.Alignment(0, 1),
                end=ft.Alignment(0, -1),
                colors=[_darken_hex(color, 0.85), color],
            ),
            border_radius=ft.BorderRadius(top_left=4, top_right=4, bottom_left=0, bottom_right=0),
            content=ft.Stack(controls=[rotated_inner], width=_RANKING_BAR_WIDTH, height=bar_h),
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
        )

        bar_with_label = ft.Column([
            ft.Text(top_label_fn(s), size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY,
                    text_align=ft.TextAlign.CENTER, no_wrap=True),
            bar_box,
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2, tight=True)

        bar_area = ft.Container(
            content=bar_with_label, height=_RANKING_BAR_AREA_H,
            alignment=ft.Alignment.BOTTOM_CENTER,
        )

        columns.append(ft.Column([
            bar_area,
            ft.Text(f"{i + 1} место", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY,
                    text_align=ft.TextAlign.CENTER),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4, tight=True))

    return ft.Container(
        content=ft.Row(columns, alignment=ft.MainAxisAlignment.SPACE_AROUND,
                       vertical_alignment=ft.CrossAxisAlignment.END),
        padding=ft.padding.symmetric(horizontal=6, vertical=10),
        expand=True,
    )


# ax2 -----------------------------------------------------------------------

def build_top_rating_chart() -> ft.Control:
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")
    _ensure_graph_date_range()
    cached = _dashboard_stats()
    snapshots = cached.top_rating if cached is not None else gather_top_students_by_rating(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    if not snapshots:
        return _no_data("Нет учеников в БД")

    def _top(s: StudentSnapshot) -> str:
        return f"Ур.{s.level} · {s.count} шт"

    return _ranking_panel(snapshots, value_key="score", max_y=1.1,
                          bar_colors=_RATING_BAR_COLORS, top_label_fn=_top)


# ax5 -----------------------------------------------------------------------

def build_top_avg_chart() -> ft.Control:
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")
    _ensure_graph_date_range()
    cached = _dashboard_stats()
    snapshots = cached.top_avg if cached is not None else gather_top_students_by_avg(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    if not snapshots:
        return _no_data("Нет учеников в БД")

    def _top(s: StudentSnapshot) -> str:
        return f"{s.avg} · {s.count} шт"

    return _ranking_panel(snapshots, value_key="avg", max_y=5.5,
                          bar_colors=_AVG_BAR_COLORS, top_label_fn=_top)


# ax3 ---------------------------------------------- class averages + counts

def _line_chart(points: list[tuple[str, float]], *, color: str, y_title: str,
                min_y: float | None = None, max_y: float | None = None,
                show_x_labels: bool = True) -> fc.LineChart:
    data = [
        fc.LineChartDataPoint(
            x=i, y=float(v),
            selected=True,
            tooltip=fc.LineChartDataPointTooltip(
                text=str(v),
                text_style=ft.TextStyle(size=9, weight=ft.FontWeight.NORMAL, color="#1F1F1F"),
            ),
            show_tooltip=True,
        )
        for i, (label, v) in enumerate(points)
    ]
    series = fc.LineChartData(
        points=data, color=color, stroke_width=1, curved=False,
        point=fc.ChartCirclePoint(color=color, radius=3, stroke_width=0),
        selected_point=fc.ChartCirclePoint(color=color, radius=3, stroke_width=0),
        below_line_bgcolor=color + "33",
        selected_below_line=fc.ChartPointLine(width=1, color=color),
    )
    bottom = fc.ChartAxis(
        labels=[fc.ChartAxisLabel(value=i, label=_axis_text(label))
                for i, (label, _) in enumerate(points)],
        label_size=22,
    ) if show_x_labels else fc.ChartAxis(label_size=4)

    lo = min_y or 0
    hi = max_y or 100
    return fc.LineChart(
        data_series=[series],
        border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            labels=_auto_left_labels(min_y=lo, max_y=hi),
            label_size=32,
            title=ft.Text(y_title, size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=14,
        ),
        bottom_axis=bottom,
        horizontal_grid_lines=_grid_lines(),
        min_x=0, max_x=max(0, len(points) - 1),
        min_y=min_y, max_y=max_y,
        interactive=False, expand=True,
        tooltip=fc.LineChartTooltip(
            bgcolor="#00000000",
            margin=2,
            padding=ft.Padding.symmetric(vertical=1, horizontal=2),
        ),
    )


def build_class_averages_chart() -> ft.Control:
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    cached = _dashboard_stats()
    if cached is not None:
        avgs = cached.class_averages
        counts = cached.class_test_counts
    else:
        avgs = gather_class_averages(state.filepath)
        counts = gather_class_test_counts(
            state.filepath,
            _parse_date(state.graph_start_date),
            _parse_date(state.graph_end_date),
        )
    if not avgs and not counts:
        return _no_data("Нет учеников в БД")

    parts: list[ft.Control] = []
    if avgs:
        max_avg = max(v for _, v in avgs)
        parts.append(ft.Container(
            content=_line_chart(avgs, color=Theme.PRIMARY, y_title="Средний балл",
                                min_y=0, max_y=max(5.0, round(max_avg + 0.5, 1)),
                                show_x_labels=False),
            expand=True,
        ))
    else:
        parts.append(ft.Container(content=_no_data("Нет средних баллов"), expand=True))

    if counts:
        max_count = max(v for _, v in counts) if counts else 1
        parts.append(ft.Container(
            content=_line_chart(counts, color=Theme.SUCCESS, y_title="Тестов",
                                min_y=0, max_y=max(10, int(max_count * 1.2) + 1)),
            expand=True,
        ))
    else:
        parts.append(ft.Container(content=_no_data("Нет тестов за период"), expand=True))

    return ft.Column(parts, spacing=8, expand=True)


# ax4 ---------------------------------------------------------- class skills

def build_class_skills_chart() -> ft.Control:
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")
    cached = _dashboard_stats()
    data = cached.class_skills if cached is not None else gather_class_skills(state.filepath)
    if not data:
        return _no_data("Нет данных о навыках")

    _SKILLS_COLORS = ["#2563EB", "#0EA5E9", "#06B6D4", "#6366F1", "#8B5CF6", "#A855F7", "#3B82F6", "#0891B2"]
    groups = [
        fc.BarChartGroup(
            x=i,
            rods=[fc.BarChartRod(
                from_y=0, to_y=value, width=36,
                gradient=ft.LinearGradient(
                    begin=ft.Alignment(0, 1),
                    end=ft.Alignment(0, -1),
                    colors=[_SKILLS_COLORS[i % len(_SKILLS_COLORS)], "#FFFFFF4D"],
                ),
                border_radius=ft.BorderRadius(top_left=2, top_right=2, bottom_left=0, bottom_right=0),
                selected=True,
                tooltip=fc.BarChartRodTooltip(
                    text=f"{value}%",
                    text_style=ft.TextStyle(size=9, weight=ft.FontWeight.NORMAL, color="#1F1F1F"),
                ),
                show_tooltip=True,
            )],
        )
        for i, (cls, value) in enumerate(data)
    ]

    chart = fc.BarChart(
        groups=groups, border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            labels=_left_labels(),
            label_size=32,
            title=ft.Text("Прогресс, %", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=18,
        ),
        bottom_axis=fc.ChartAxis(
            labels=[fc.ChartAxisLabel(value=i, label=_axis_text(cls))
                    for i, (cls, _) in enumerate(data)],
            label_size=22,
        ),
        horizontal_grid_lines=_grid_lines(),
        min_y=0, max_y=100, interactive=False, expand=True,
        tooltip=fc.BarChartTooltip(
            bgcolor="#00000000",
            margin=2,
            padding=ft.Padding.symmetric(vertical=1, horizontal=2),
        ),
    )
    return ft.Container(content=chart, expand=True)


# ax6 ------------------------------------------------- testing dynamics

def build_dynamics_chart() -> ft.Control:
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    cached = _dashboard_stats()
    if cached is not None:
        dyn = cached.testing_dynamics
        theory = cached.class_theory_usage
    else:
        dyn = gather_testing_dynamics(state.filepath, days=30, step=3)
        theory = gather_class_theory_usage(state.filepath, days=30)
    has_dyn = any(v for _, v in dyn)
    if not has_dyn and not theory:
        return _no_data("Нет данных за последний месяц")

    parts: list[ft.Control] = []
    if has_dyn:
        max_dyn = max(v for _, v in dyn) if dyn else 1
        parts.append(ft.Container(
            content=_line_chart(dyn, color="#10b981", y_title="Тесты",
                                min_y=0, max_y=max(5, int(max_dyn * 1.25) + 1)),
            expand=True,
        ))
    else:
        parts.append(ft.Container(content=_no_data("Нет тестов за месяц"), expand=True))

    if theory:
        max_theory = max(v for _, v in theory) if theory else 1
        parts.append(ft.Container(
            content=_line_chart(theory, color="#3b82f6", y_title="Теория",
                                min_y=0, max_y=max(5, int(max_theory * 1.25) + 1)),
            expand=True,
        ))
    else:
        parts.append(ft.Container(content=_no_data("Нет данных о теории"), expand=True))

    return ft.Column(parts, spacing=8, expand=True)
