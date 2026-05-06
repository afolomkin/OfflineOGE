"""Динамика оценок класса (Flet-порт ``app.stats.class_dynamics``).

Логика:

1. Пользователь выбирает класс и период (две даты).
2. Из ``test_history`` (legacy lines) собираются записи учеников этого
   класса, в указанном диапазоне.
3. На каждого ученика рисуется одна линия с динамикой балла —
   нативный ``flet_charts.LineChart`` (без matplotlib).

В отличие от старой версии, рендер делается на стороне Flutter:
несколько графиков вертикально, со скроллом — быстрее и легче по
памяти, чем PNG из matplotlib.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime

import flet as ft
import flet_charts as fc

from fapp.services import db as db_helpers
from fapp.state import state
from fapp.theme import Theme
from fapp.views.stats._form import (
    empty_option,
    primary_button,
    styled_dropdown,
    styled_option,
    styled_textfield,
)

try:  # переиспользуем готовый парсер legacy-таблицы test_history
    from app.core import test_history_repo  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    test_history_repo = None  # type: ignore[assignment]


# Палитра линий — повторяет старую matplotlib-версию для зрительной
# непрерывности при поэтапной миграции.
_LINE_COLORS = [
    "#3498DB",
    "#E74C3C",
    "#2ECC71",
    "#F39C12",
    "#9B59B6",
    "#1ABC9C",
    "#E67E22",
    "#34495E",
    "#16A085",
    "#C0392B",
]


@dataclass
class _StudentSeries:
    name: str
    points: list[tuple[date, int]]  # (date, score)

    def avg(self) -> float:
        return sum(p[1] for p in self.points) / max(len(self.points), 1)


def build_class_dynamics_panel(page: ft.Page) -> ft.Control:
    """Собирает всю панель «Динамика класса»."""

    classes = db_helpers.load_class_list(state.filepath) or []
    today = date.today()
    first_of_month = today.replace(day=1)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=140,
    )

    start_field = styled_textfield(
        label="С",
        value=first_of_month.isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )
    end_field = styled_textfield(
        label="По",
        value=today.isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )

    # Контейнер, в который рендерим результат
    result_holder = ft.Column(
        [_placeholder("Выберите класс и период, нажмите «Показать».")],
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=12,
    )

    def on_show(_e: ft.ControlEvent) -> None:
        sel_class = (class_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_result(result_holder, _placeholder("Не выбран класс."))
            return
        try:
            start_d = datetime.strptime(start_field.value or "", "%Y-%m-%d").date()
            end_d = datetime.strptime(end_field.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_result(
                result_holder,
                _placeholder("Некорректный формат даты. Используйте YYYY-MM-DD."),
            )
            return

        series = _load_series(state.filepath, sel_class, start_d, end_d)
        if not series:
            _set_result(
                result_holder,
                _placeholder(
                    f"Нет данных для класса {sel_class} за выбранный период."
                ),
            )
            return

        period_label = (
            f"{start_d.strftime('%d.%m.%Y')} — {end_d.strftime('%d.%m.%Y')}"
        )
        header = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        f"Динамика оценок: {sel_class} класс ({period_label})",
                        size=Theme.SIZE_XLARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_PRIMARY,
                    ),
                    ft.Text(
                        f"Учеников: {len(series)}",
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                ],
                spacing=4,
                tight=True,
            ),
            padding=ft.padding.symmetric(horizontal=4, vertical=8),
        )

        rendered = [header]
        for idx, s in enumerate(series):
            rendered.append(_build_student_chart(s, _LINE_COLORS[idx % len(_LINE_COLORS)]))

        _set_result(result_holder, *rendered)

    show_btn = primary_button("Показать", on_show)

    filter_bar = ft.Container(
        content=ft.Row(
            [class_dropdown, start_field, end_field, show_btn],
            spacing=12,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column(
            [filter_bar, result_holder],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


def _set_result(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    holder.update()


def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.Text("Пока нечего показать", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY, text_align=ft.TextAlign.CENTER),
                ft.Text(text, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY, text_align=ft.TextAlign.CENTER),
            ],
            spacing=6,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=10,
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(40),
    )


def _load_series(
    filepath: str,
    selected_class: str,
    start_d: date,
    end_d: date,
) -> list[_StudentSeries]:
    """Читает test_history и собирает серии (по ученику) для выбранного
    класса/периода. Логика 1:1 с ``ClassDynamicsPanel._show_dynamics``."""

    if test_history_repo is None or not filepath:
        return []
    db_path = os.path.join(filepath, "database.db")
    if not os.path.exists(db_path):
        return []

    by_student: dict[str, list[tuple[date, int]]] = {}
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) < 49:
                continue
            class_name = parts[3].strip()
            if class_name != selected_class:
                continue
            try:
                record_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
            except ValueError:
                continue
            if record_date < start_d or record_date > end_d:
                continue
            full_name = f"{parts[4].strip()} {parts[5].strip()}".strip()
            try:
                score = int(parts[37].strip())
            except (ValueError, IndexError):
                score = 0
            by_student.setdefault(full_name, []).append((record_date, score))
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] class_dynamics load error: {exc}")
        return []

    series: list[_StudentSeries] = []
    for name in sorted(by_student.keys()):
        points = sorted(by_student[name], key=lambda p: p[0])
        series.append(_StudentSeries(name=name, points=points))
    return series


def _build_student_chart(s: _StudentSeries, color: str) -> ft.Control:
    """Рисует один LineChart на ученика."""

    if not s.points:
        return ft.Container()

    avg = s.avg()
    avg_grade = db_helpers.calculate_grade(int(round(avg)))

    points = [
        fc.LineChartDataPoint(x=i, y=score, tooltip=f"{d.strftime('%d.%m')}: {score}")
        for i, (d, score) in enumerate(s.points)
    ]
    line = fc.LineChartData(
        points=points,
        stroke_width=3,
        color=color,
        curved=False,
        below_line_bgcolor=ft.Colors.with_opacity(0.15, color),
        below_line_cutoff_y=0,
    )
    chart = fc.LineChart(
        data_series=[line],
        border=ft.border.all(1, Theme.BORDER),
        horizontal_grid_lines=fc.ChartGridLines(color=Theme.DIVIDER, width=1, dash_pattern=[3, 3]),
        left_axis=fc.ChartAxis(
            label_size=36,
            title=ft.Text("Балл", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=18,
        ),
        bottom_axis=fc.ChartAxis(
            labels=[
                fc.ChartAxisLabel(
                    value=i,
                    label=ft.Text(d.strftime("%d.%m"), size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
                )
                for i, (d, _) in enumerate(s.points)
            ],
            label_size=24,
        ),
        min_y=0,
        max_y=12,
        min_x=-0.2,
        max_x=max(len(s.points) - 0.8, 1),
        expand=False,
        height=240,
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    f"{s.name}  ·  ср. балл: {avg:.1f}  ·  ср. оценка: {avg_grade}",
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                ),
                chart,
            ],
            spacing=8,
            tight=True,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=8,
    )
