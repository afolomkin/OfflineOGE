"""Шесть графиков правой панели главного окна.

Этап 1.4 миграции: оживляем 5 placeholder-карточек, добавленных на
Этапе 1.3. Логика и значения — 1:1 с старым ``app/ui/main_panel.py``
(``ax1``..``ax6``), но рисуем нативно через ``flet_charts.BarChart`` /
``LineChart`` (без matplotlib → быстрее и без PNG-конвертации).

Каждый билдер возвращает ``ft.Control`` (тело карточки), которое
``main_view._chart_card(...)`` оборачивает в шапку + рамку. Если данных
нет — отдаём «нет данных»-плейсхолдер с одинаковым стилем, чтобы
правая панель оставалась симметричной.
"""
from __future__ import annotations

import math

import flet as ft
import flet_charts as fc
from app.core import settings_repo  # type: ignore[import-untyped]

from fapp import icons
from fapp.services.stats import (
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


# ----------------------------------------------------------------- helpers

def _ensure_graph_date_range() -> None:
    if state.graph_start_date or state.graph_end_date or not state.filepath:
        return
    try:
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
    """Стандартный плейсхолдер «нет данных» в теле карточки.

    Совпадает по стилю со старыми placeholder-карточками — одинаковая
    серая иконка + текст по центру.
    """
    return ft.Column(
        [
            ft.Container(expand=True),
            ft.Icon(icons.INSIGHTS, size=36, color=Theme.TEXT_MUTED),
            ft.Text(
                message,
                size=Theme.SIZE_SMALL,
                color=Theme.TEXT_MUTED,
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Container(expand=True),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=4,
        expand=True,
    )


def _legend_dot(color: str, label: str) -> ft.Control:
    """Маленький цветной кружок + подпись (используется в ax1 над графиком)."""
    return ft.Row(
        [
            ft.Container(width=10, height=10, bgcolor=color, border_radius=2),
            ft.Text(label, size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
        ],
        spacing=6,
        tight=True,
    )


def _axis_text(value: object) -> ft.Text:
    """Сжатая ось — текст 11px, серый, без переноса (общий стиль карточек)."""
    return ft.Text(str(value), size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY)


def _grid_lines() -> fc.ChartGridLines:
    """Тонкая пунктирная сетка — общий стиль для всех графиков."""
    return fc.ChartGridLines(color=Theme.DIVIDER, width=1, dash_pattern=[3, 3])


# ----------------------------------------------------------- ax1: solutions

def _format_period(start, end) -> str:
    return f"{start.strftime('%d.%m')}–{end.strftime('%d.%m')}"


def build_solutions_chart() -> ft.Control:
    """Решаемость заданий 1..10 за два соседних 30-дневных периода.

    Аналог графика ``ax1`` из ``MainPanel``. Слева оранжевая серия
    (предыдущие 30 дней), справа синяя (последние 30 дней) — те же
    цвета, что и в matplotlib-варианте.
    """
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    _ensure_graph_date_range()
    _ensure_graph_date_range()
    start_60, end_60, start_30, end_30 = gather_default_periods()
    tasks_left, percent_left = gather_solutions_statistics(state.filepath, start_60, end_60)
    _, percent_right = gather_solutions_statistics(state.filepath, start_30, end_30)

    if not any(percent_left) and not any(percent_right):
        return _no_data("Нет данных за последние 60 дней")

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
                        width=8,
                        color=Theme.CHART_PERIOD_LEFT,
                        tooltip=f"{label_left}: {percent_left[i]}%",
                        border_radius=2,
                    ),
                    fc.BarChartRod(
                        from_y=0,
                        to_y=percent_right[i],
                        width=8,
                        color=Theme.CHART_PERIOD_RIGHT,
                        tooltip=f"{label_right}: {percent_right[i]}%",
                        border_radius=2,
                    ),
                ],
            )
        )

    chart = fc.BarChart(
        groups=groups,
        border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            label_size=32,
            title=ft.Text("Решаемость, %", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=18,
        ),
        bottom_axis=fc.ChartAxis(
            labels=[
                fc.ChartAxisLabel(value=task_no, label=_axis_text(task_no))
                for task_no in tasks_left
            ],
            label_size=22,
        ),
        horizontal_grid_lines=_grid_lines(),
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
        spacing=18,
    )

    return ft.Column(
        [
            ft.Container(content=legend, padding=ft.padding.only(bottom=4)),
            ft.Container(content=chart, expand=True),
        ],
        spacing=0,
        expand=True,
    )


# ----------------------------------------------- ax2 / ax5: ranking helpers

_RATING_BAR_COLORS = Theme.CHART_LEADERS
# Палитра для ax5 — чуть мягче (бледные пастельные тона), чтобы визуально
# отличать от рейтинговой ax2 в одном экране.
_AVG_BAR_COLORS = ["#a8c5e6", "#a3dcc1", "#ffb3b3", "#ffe89d", "#c9c4f0"]

# Геометрия топ-карточек ax2/ax5. Высота столбика — фиксированная
# (Flet/flet_charts не умеет percentage-based высоту контейнеров).
# 300 px подобрано под body-зону `_chart_card` при типовой высоте
# окна 720–800 px: ~340 px карточка − 40 px шапка − 20 px padding ≈
# 280 px, плюс ~20 px на верхнюю/нижнюю подписи. На больших окнах
# сверху останется немного пустого места — но это лучше, чем у
# короткой версии «налезть» на нижнюю подпись «1 место».
_RANKING_BAR_AREA_H = 300
_RANKING_BAR_WIDTH = 56
# Минимальная высота столбика, чтобы крайнее место (≈нулевое значение)
# всё равно было кликабельным/различимым и текст имени не схлопывался.
_RANKING_BAR_MIN_H = 28


def _ranking_panel(
    snapshots: list[StudentSnapshot],
    *,
    value_key: str,
    max_y: float,
    bar_colors: list[str],
    top_label_fn,
    tooltip_fn=None,
) -> ft.Control:
    """«matplotlib-стиль» топ-N карточка (аналог ax2/ax5 старого MainPanel).

    Каждый столбик — простой ``ft.Container`` с цветом из ``bar_colors``,
    высота пропорциональна ``getattr(s, value_key) / max_y``.

    На столбике вертикально (поворот -90°, читается снизу вверх)
    выведено ``ФИО (класс)`` одной строкой — точно как в старом
    matplotlib-варианте через ``rotation="vertical"``. Над столбиком —
    компактная подпись ``top_label_fn(s)`` (например, «Ур.5 · 15 шт» или
    «4.5 · 15 шт»). Под столбиком — позиция («1 место», «2 место», …).

    Используем самописную раскладку вместо ``flet_charts.BarChart``,
    потому что ``BarChart`` не умеет inline-метки на столбцах, а из-за
    того, что у топ-5 значения близкие (например, 0.94/0.88/0.87 для
    рейтинга), без подписей внутри столбиков график визуально
    бесполезен — пользователь жаловался именно на это после Этапа 1.4.
    """
    columns: list[ft.Control] = []
    for i, s in enumerate(snapshots):
        value = float(getattr(s, value_key))
        # max_y подобран под верх шкалы старого MainPanel (1.1 для рейтинга,
        # 5.5 для среднего балла) — гарантирует, что даже у первого
        # места есть запас сверху.
        ratio = max(0.0, min(1.0, value / max_y)) if max_y else 0.0
        bar_h = max(_RANKING_BAR_MIN_H, ratio * _RANKING_BAR_AREA_H)
        color = bar_colors[i % len(bar_colors)]

        klass = f" ({s.klass})" if s.klass else ""
        full_name = f"{s.name}{klass}"

        # Адаптивная длина строки. У `Text(size=14)` ширина символа в среднем
        # ~8 px (кириллица), межстрочного интервала здесь нет — это одна
        # строка, повёрнутая на -90°. После поворота её визуальная «высота»
        # равна натуральной ширине, поэтому ограничиваем количество
        # символов высотой столбика минус небольшие поля сверху/снизу.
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

        # Развёрнутый текст на столбике — точный аналог matplotlib
        # `rotation="vertical"` (читается снизу вверх).
        #
        # Тонкость layout'а: `rotate` в Flet — визуальный transform
        # на этапе paint, а layout проходит ДО поворота. Если положить
        # `Text` напрямую в `Container(width=56)`, родитель ограничит
        # его натуральную ширину 56 пикселями, и длинная строка вроде
        # «Кушко Матвей (9А)» будет обрезана ещё горизонтально (видно
        # как «Кушко Ма» после поворота — пользовательский баг 1.4.2).
        #
        # Поэтому Text сидит во внутреннем `Container` явной ширины
        # `text_natural_w` (по числу символов × 8 px + запас) внутри
        # `Stack`. Stack-positioned-child получает свои собственные
        # constraint'ы и не «сжимается» до ширины Stack — Text может
        # рендериться полностью. После rotate его визуальный bbox
        # становится 20 × text_natural_w, и `clip_behavior=HARD_EDGE`
        # на внешнем `bar_box` срезает хвосты, выходящие за пределы
        # столбика по высоте.
        text_natural_w = max(40, int(len(display_name) * char_px) + 16)
        text_natural_h = 20

        name_text = ft.Text(
            display_name,
            size=14,
            color="#1F1F1F",
            weight=ft.FontWeight.W_500,
            no_wrap=True,
            text_align=ft.TextAlign.CENTER,
        )

        # Inner container — задаёт явный bbox для Text (чтобы родитель
        # не cap'нул ширину), плюс держит rotate. Position в Stack
        # отрицательный по `left`, потому что центр inner должен
        # совпадать с центром bar_box (28 px по X).
        rotated_inner = ft.Container(
            width=text_natural_w,
            height=text_natural_h,
            alignment=ft.Alignment.CENTER,
            content=name_text,
            rotate=ft.Rotate(angle=-math.pi / 2, alignment=ft.Alignment.CENTER),
            left=(_RANKING_BAR_WIDTH - text_natural_w) / 2,
            top=(bar_h - text_natural_h) / 2,
        )

        bar_box = ft.Container(
            width=_RANKING_BAR_WIDTH,
            height=bar_h,
            bgcolor=color,
            border_radius=ft.BorderRadius(
                top_left=4, top_right=4, bottom_left=0, bottom_right=0
            ),
            content=ft.Stack(
                controls=[rotated_inner],
                width=_RANKING_BAR_WIDTH,
                height=bar_h,
            ),
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            tooltip=tooltip_fn(s) if tooltip_fn else None,
        )

        # Над каждым столбиком — компактная подпись (Ур./балл + кол-во).
        # В matplotlib она рисуется через `ax.text(..., bar.get_height() + 0.01)`
        # — тоесть прилипает к верху столбика, а не к верху чарта. Воссоздаём
        # это: кладём `Column(top_label, bar_box)` в bar_area, выровненное
        # по нижнему краю — тогда подпись сидит ровно над столбиком.
        bar_with_label = ft.Column(
            [
                ft.Text(
                    top_label_fn(s),
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_SECONDARY,
                    text_align=ft.TextAlign.CENTER,
                    no_wrap=True,
                ),
                bar_box,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=2,
            tight=True,
        )

        # Зона высотой `_RANKING_BAR_AREA_H` нужна, чтобы все столбики
        # стояли на одном «полу» (низе графика), как в обычном bar chart.
        # `bar_with_label` (label+bar) bottom-aligned, поэтому label
        # парит над столбиком вместо того, чтобы прилипать к верху ячейки.
        bar_area = ft.Container(
            content=bar_with_label,
            height=_RANKING_BAR_AREA_H,
            alignment=ft.Alignment.BOTTOM_CENTER,
        )

        columns.append(
            ft.Column(
                [
                    bar_area,
                    ft.Text(
                        f"{i + 1} место",
                        size=Theme.SIZE_SMALL,
                        color=Theme.TEXT_TERTIARY,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=4,
                tight=True,
            )
        )

    return ft.Container(
        content=ft.Row(
            columns,
            alignment=ft.MainAxisAlignment.SPACE_AROUND,
            vertical_alignment=ft.CrossAxisAlignment.END,
        ),
        padding=ft.padding.symmetric(horizontal=6, vertical=10),
        expand=True,
    )


# ax2 -----------------------------------------------------------------------

def build_top_rating_chart() -> ft.Control:
    """Топ-5 учеников по комплексному рейтингу (level/count/avg).

    Аналог ``ax2``. Дата-фильтр для компонента ``count`` берётся из
    ``state.graph_start_date`` / ``state.graph_end_date`` (как в старом UI).
    Имена учеников выводятся вертикально на столбиках (как в старом
    matplotlib-варианте), сверху — «Ур.N · K шт» вместо отдельной
    нумерованной подписи под графиком.
    """
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    _ensure_graph_date_range()
    snapshots = gather_top_students_by_rating(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    if not snapshots:
        return _no_data("Нет учеников в БД")

    def _top(s: StudentSnapshot) -> str:
        return f"Ур.{s.level} · {s.count} шт"

    def _tip(s: StudentSnapshot) -> str:
        klass = f" ({s.klass})" if s.klass else ""
        return (
            f"{s.name}{klass}\n"
            f"Ур.{s.level} · {s.count} тестов · ср.балл {s.avg}\n"
            f"Рейтинг {s.score:.2f}"
        )

    return _ranking_panel(
        snapshots,
        value_key="score",
        max_y=1.1,
        bar_colors=_RATING_BAR_COLORS,
        top_label_fn=_top,
        tooltip_fn=_tip,
    )


# ax5 -----------------------------------------------------------------------

def build_top_avg_chart() -> ft.Control:
    """Топ-5 учеников по среднему баллу. Аналог ``ax5``.

    Имена учеников рисуются вертикально на столбиках; сверху —
    «{avg} · {count} шт». Списка под графиком нет — вся информация
    уже на столбиках.
    """
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    _ensure_graph_date_range()
    snapshots = gather_top_students_by_avg(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    if not snapshots:
        return _no_data("Нет учеников в БД")

    def _top(s: StudentSnapshot) -> str:
        return f"{s.avg} · {s.count} шт"

    def _tip(s: StudentSnapshot) -> str:
        klass = f" ({s.klass})" if s.klass else ""
        return (
            f"{s.name}{klass}\n"
            f"Средний балл {s.avg} · {s.count} тестов · Ур.{s.level}"
        )

    return _ranking_panel(
        snapshots,
        value_key="avg",
        max_y=5.5,
        bar_colors=_AVG_BAR_COLORS,
        top_label_fn=_top,
        tooltip_fn=_tip,
    )


# ax3 ---------------------------------------------- class averages + counts

def _line_chart(
    points: list[tuple[str, float]],
    *,
    color: str,
    y_title: str,
    min_y: float | None = None,
    max_y: float | None = None,
    show_x_labels: bool = True,
) -> fc.LineChart:
    """Универсальный LineChart по списку (label, value).

    Подходит для «класс → значение» (ax3, ax4 fallback) и «дата → значение»
    (ax6) — оба случая используют целочисленный X с подписями-словами.
    """
    data = [
        fc.LineChartDataPoint(
            x=i,
            y=float(v),
            tooltip=f"{label}: {v}",
        )
        for i, (label, v) in enumerate(points)
    ]
    series = fc.LineChartData(
        points=data,
        color=color,
        stroke_width=2,
        curved=False,
        point=fc.ChartCirclePoint(color=color, radius=3, stroke_width=0),
        below_line_bgcolor=color + "33",  # ~20 % alpha — лёгкая заливка под линией
    )

    bottom = fc.ChartAxis(
        labels=[
            fc.ChartAxisLabel(value=i, label=_axis_text(label))
            for i, (label, _) in enumerate(points)
        ],
        label_size=22,
    ) if show_x_labels else fc.ChartAxis(label_size=4)

    return fc.LineChart(
        data_series=[series],
        border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            label_size=32,
            title=ft.Text(y_title, size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=14,
        ),
        bottom_axis=bottom,
        horizontal_grid_lines=_grid_lines(),
        min_x=0,
        max_x=max(0, len(points) - 1),
        min_y=min_y,
        max_y=max_y,
        interactive=True,
        expand=True,
    )


def build_class_averages_chart() -> ft.Control:
    """Средний балл по классам + Пройдено тестов по классам (стопкой).

    Совмещённый аналог ``ax3_top`` + ``ax3_bottom`` — два маленьких
    LineChart'а друг под другом в одной карточке (как в старом
    ``MainPanel``, где ``ax3.position`` тоже делилась пополам).
    """
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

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
        max_avg = max(v for _, v in avgs) if avgs else 5.0
        parts.append(
            ft.Container(
                content=_line_chart(
                    avgs,
                    color=Theme.PRIMARY,
                    y_title="Средний балл",
                    min_y=0,
                    max_y=max(5.0, round(max_avg + 0.5, 1)),
                    show_x_labels=False,
                ),
                expand=True,
            )
        )
    else:
        parts.append(ft.Container(content=_no_data("Нет средних баллов"), expand=True))

    if counts:
        max_count = max(v for _, v in counts) if counts else 1
        parts.append(
            ft.Container(
                content=_line_chart(
                    counts,
                    color=Theme.SUCCESS,
                    y_title="Тестов",
                    min_y=0,
                    max_y=max(10, int(max_count * 1.2) + 1),
                ),
                expand=True,
            )
        )
    else:
        parts.append(ft.Container(content=_no_data("Нет тестов за период"), expand=True))

    return ft.Column(parts, spacing=8, expand=True)


# ax4 ---------------------------------------------------------- class skills

def build_class_skills_chart() -> ft.Control:
    """Средний % прогресса по навыкам, по классам (BarChart).

    Аналог ``ax4`` из ``MainPanel`` — фиолетовые столбики, ось Y от 0 до
    100 %, метки X — названия классов.
    """
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    data = gather_class_skills(state.filepath)
    if not data:
        return _no_data("Нет данных о навыках")

    groups = [
        fc.BarChartGroup(
            x=i,
            rods=[
                fc.BarChartRod(
                    from_y=0,
                    to_y=value,
                    width=20,
                    color="#6366f1",
                    tooltip=f"{cls}: {value}%",
                    border_radius=2,
                )
            ],
        )
        for i, (cls, value) in enumerate(data)
    ]

    chart = fc.BarChart(
        groups=groups,
        border=ft.border.all(1, Theme.BORDER),
        left_axis=fc.ChartAxis(
            label_size=32,
            title=ft.Text("Прогресс, %", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            title_size=18,
        ),
        bottom_axis=fc.ChartAxis(
            labels=[
                fc.ChartAxisLabel(value=i, label=_axis_text(cls))
                for i, (cls, _) in enumerate(data)
            ],
            label_size=22,
        ),
        horizontal_grid_lines=_grid_lines(),
        min_y=0,
        max_y=100,
        interactive=True,
        expand=True,
    )

    return ft.Container(content=chart, expand=True)


# ax6 ------------------------------------------------- testing dynamics

def build_dynamics_chart() -> ft.Control:
    """Динамика тестирования + Использование теории по классам (стопкой).

    Совмещённый аналог ``ax6_top`` + ``ax6_bottom`` — две LineChart'ы:
    зелёная (тесты по дням за последний месяц) и синяя (теория по классам
    за тот же период). Сумма точек / диапазон дат 1:1 с матплот-вариантом.
    """
    if not state.filepath:
        return _no_data("Не задан рабочий каталог (set.txt)")

    dyn = gather_testing_dynamics(state.filepath, days=30, step=3)
    theory = gather_class_theory_usage(state.filepath, days=30)

    has_dyn = any(v for _, v in dyn)
    if not has_dyn and not theory:
        return _no_data("Нет данных за последний месяц")

    parts: list[ft.Control] = []

    if has_dyn:
        max_dyn = max(v for _, v in dyn) if dyn else 1
        parts.append(
            ft.Container(
                content=_line_chart(
                    dyn,
                    color="#10b981",  # green-500
                    y_title="Тесты",
                    min_y=0,
                    max_y=max(5, int(max_dyn * 1.25) + 1),
                ),
                expand=True,
            )
        )
    else:
        parts.append(ft.Container(content=_no_data("Нет тестов за месяц"), expand=True))

    if theory:
        max_theory = max(v for _, v in theory) if theory else 1
        parts.append(
            ft.Container(
                content=_line_chart(
                    theory,
                    color="#3b82f6",  # blue-500
                    y_title="Теория",
                    min_y=0,
                    max_y=max(5, int(max_theory * 1.25) + 1),
                ),
                expand=True,
            )
        )
    else:
        parts.append(ft.Container(content=_no_data("Нет данных о теории"), expand=True))

    return ft.Column(parts, spacing=8, expand=True)
