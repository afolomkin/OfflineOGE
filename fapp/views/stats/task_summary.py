"""«Статистика по заданиям» — Flet-порт ``app.stats.task_summary.TaskSummaryPanel``.

Три вкладки:

1. **Карта проблем** — heatmap «дата × задание №», концентрация ошибок.
   Рендерим через matplotlib (Agg) → PNG → ``ft.Image``.
2. **По ученику** — для выбранного ученика и нескольких заданий рисуем
   столбики «верно / ошибка» по датам (нативный ``flet_charts.BarChart``,
   без matplotlib — быстрее и легче).
3. **Рост класса** — линейный график «дата → средний балл по 10
   заданиям». Тоже на ``flet_charts.LineChart``.

Не тянем зависимость на ``scipy.ndimage`` (легаси использует
``gaussian_filter`` для размытия heatmap'ы) — matplotlib умеет
сглаживать сам через ``imshow(interpolation='gaussian')``, без
дополнительных пакетов.
"""
from __future__ import annotations

import io
import os
from datetime import date, datetime, timedelta

import flet as ft
import flet_charts as fc

from fapp.services import db as db_helpers
from fapp.state import state
from fapp.theme import Theme
from fapp.views._loading import loading_panel
from fapp.views.stats._form import (
    empty_option,
    primary_button,
    styled_dropdown,
    styled_option,
    styled_textfield,
)


def _mpl():
    if _mpl.cache is None:
        import matplotlib
        matplotlib.use("Agg")
        import numpy as np
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        _mpl.cache = (Figure, FigureCanvasAgg, np)
    return _mpl.cache

_mpl.cache = None

try:
    from app.core import test_history_repo  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    test_history_repo = None  # type: ignore[assignment]

try:
    from app.core.data_manager import read_students_from_db  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    read_students_from_db = None  # type: ignore[assignment]


def build_task_summary_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-вариант панели «Статистика по заданиям»."""

    if not state.filepath or test_history_repo is None:
        return _placeholder(
            "Не задан рабочий каталог (set.txt) или модуль test_history_repo недоступен."
        )

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    classes = db_helpers.load_class_list(state.filepath) or []

    # Используем самописный сегментный переключатель вместо ``ft.Tabs`` —
    # API ``ft.Tabs`` / ``ft.TabBar`` сильно различается между версиями
    # Flet (0.25 vs 0.84+), а простая Row-кнопок-переключателей даёт ровно
    # то же UX и при этом стабильна на любом релизе.
    panels: list[tuple[str, ft.Control]] = [
        ("Карта проблем", _build_heatmap_tab(page, db_path, classes)),
        ("По ученику", _build_student_tab(page, db_path, classes)),
        ("Рост класса", _build_growth_tab(page, db_path, classes)),
    ]
    tab_holder = ft.Container(content=panels[0][1], expand=True)

    tab_buttons: list[ft.Container] = []
    state_idx = {"i": 0}

    def _select(i: int) -> None:
        state_idx["i"] = i
        for idx, btn in enumerate(tab_buttons):
            active = idx == i
            btn.bgcolor = Theme.PRIMARY if active else Theme.BG_PANEL
            btn.content.color = (  # type: ignore[union-attr]
                Theme.TEXT_ON_PRIMARY if active else Theme.TEXT_PRIMARY
            )
            try:
                btn.update()
            except Exception:
                pass
        tab_holder.content = panels[i][1]
        try:
            tab_holder.update()
        except Exception:
            pass

    for i, (label, _panel) in enumerate(panels):
        is_first = i == 0
        btn = ft.Container(
            content=ft.Text(
                label,
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.W_600,
                color=Theme.TEXT_ON_PRIMARY if is_first else Theme.TEXT_PRIMARY,
                text_align=ft.TextAlign.CENTER,
            ),
            bgcolor=Theme.PRIMARY if is_first else Theme.BG_PANEL,
            border=ft.border.all(1, Theme.PRIMARY),
            padding=ft.padding.symmetric(horizontal=18, vertical=10),
            on_click=lambda _e, ix=i: _select(ix),
            ink=True,
        )
        tab_buttons.append(btn)

    tab_bar = ft.Container(
        content=ft.Row(tab_buttons, spacing=0, wrap=False),
        padding=ft.padding.symmetric(horizontal=12, vertical=10),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column([tab_bar, tab_holder], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


# ----------------------------------------------------------------- HEATMAP

def _build_heatmap_tab(
    page: ft.Page, db_path: str, classes: list[str],
) -> ft.Control:
    today = date.today()
    month_ago = today - timedelta(days=30)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=120,
    )
    start_field = styled_textfield(
        label="С", value=month_ago.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )
    end_field = styled_textfield(
        label="По", value=today.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )

    plot_holder = ft.Column(
        [_placeholder("Заполните фильтры и нажмите «Построить карту».")],
        expand=True,
        spacing=8,
    )

    def draw(_e: ft.ControlEvent | None = None) -> None:
        sel_class = (class_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_holder(plot_holder, _placeholder("Не выбран класс."))
            return
        try:
            start_d = datetime.strptime(start_field.value or "", "%Y-%m-%d").date()
            end_d = datetime.strptime(end_field.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_holder(plot_holder, _placeholder("Некорректный формат даты (YYYY-MM-DD)."))
            return

        _set_holder(plot_holder, loading_panel("Строим карту...", "Считаем ошибки и рендерим heatmap."))
        records = _load_simple_records(db_path, sel_class, start_d, end_d)
        if not records:
            _set_holder(plot_holder, _placeholder("Нет данных за выбранный период."))
            return

        png = _render_heatmap_png(sel_class, records)
        _set_holder(
            plot_holder,
            ft.Container(
                content=ft.Image(src=png, fit=ft.BoxFit.CONTAIN),
                alignment=ft.Alignment.CENTER,
                padding=ft.padding.all(8),
                expand=True,
            ),
        )

    draw_btn = primary_button("Построить карту", draw)

    bar = ft.Container(
        content=ft.Row(
            [class_dropdown, start_field, end_field, draw_btn],
            spacing=12,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Column(
        [bar, plot_holder],
        spacing=0,
        expand=True,
    )


def _render_heatmap_png(selected_class: str, records: list[dict]) -> bytes:
    """Возвращает PNG-байты heatmap'ы.

    Без ``scipy.ndimage`` — сглаживание делает сам matplotlib через
    ``imshow(interpolation='gaussian')``.
    """
    Figure, FigureCanvasAgg, np = _mpl()

    daily: dict[date, list[list[int]]] = {}
    for rec in records:
        scores = [int(rec["tasks"].get(i, 0) or 0) for i in range(1, 11)]
        daily.setdefault(rec["date"], []).append(scores)

    sorted_dates = sorted(daily.keys())
    matrix = []
    for d in sorted_dates:
        day_avg = np.mean(daily[d], axis=0)
        matrix.append(1 - day_avg)
    data_array = np.array(matrix)

    if len(matrix) < 5:
        # Раздуваем по высоте: для 1–4 дат смотреть как «полоски» неудобно.
        data_array = np.repeat(data_array, 3, axis=0)
        display_dates = []
        for d in sorted_dates:
            display_dates.extend([d.strftime("%d.%m"), "", ""])
    else:
        display_dates = [d.strftime("%d.%m") for d in sorted_dates]

    fig = Figure(figsize=(10, 6), dpi=90)
    ax = fig.add_subplot(111)
    fig.patch.set_facecolor("white")

    im = ax.imshow(
        data_array,
        aspect="auto",
        cmap="YlOrRd",
        interpolation="gaussian",
    )

    ax.set_xticks(range(10))
    ax.set_xticklabels([f"#{i + 1}" for i in range(10)])
    ax.set_yticks(range(len(display_dates)))
    ax.set_yticklabels(display_dates, fontsize=8)
    ax.set_title(f"Карта ошибок: {selected_class}")
    fig.colorbar(im, ax=ax, label="Концентрация ошибок")
    fig.tight_layout()

    buf = io.BytesIO()
    canvas = FigureCanvasAgg(fig)
    canvas.print_png(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- BY STUDENT

def _build_student_tab(
    page: ft.Page, db_path: str, classes: list[str],
) -> ft.Control:
    today = date.today()
    month_ago = today - timedelta(days=30)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=140,
    )
    student_dropdown = styled_dropdown(
        label="Ученик",
        value=None,
        options=[empty_option("Сначала выберите класс")],
        width=260,
    )
    tasks_field = styled_textfield(
        label="Задания (через запятую)",
        value="",
        width=240,
        hint_text="Напр.: 1, 5, 8 (пусто — все)",
    )
    start_field = styled_textfield(
        label="С", value=month_ago.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )
    end_field = styled_textfield(
        label="По", value=today.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )

    result_holder = ft.Column(
        [_placeholder("Выберите ученика, задания и период.")],
        expand=True,
        spacing=8,
    )

    def _refresh_students(_e: ft.ControlEvent | None = None) -> None:
        cls = (class_dropdown.value or "").strip()
        names: list[str] = []
        if read_students_from_db is not None and cls:
            try:
                for s in read_students_from_db(db_path):
                    if (s.get("klass") or "").strip() == cls:
                        names.append(
                            f"{s['lname']} {s['fname']} {s['och']}".strip()
                        )
            except Exception as exc:  # pragma: no cover — best-effort
                print(f"[fapp] task_summary student load error: {exc}")
        names = sorted(set(names))
        student_dropdown.options = (
            [styled_option(n) for n in names]
            or [empty_option("Нет учеников в классе")]
        )
        student_dropdown.value = names[0] if names else None
        try:
            student_dropdown.update()
        except Exception:
            pass

    class_dropdown.on_select = _refresh_students
    _refresh_students()

    def draw(_e: ft.ControlEvent | None = None) -> None:
        sel_class = (class_dropdown.value or "").strip()
        sel_student = (student_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_holder(result_holder, _placeholder("Не выбран класс."))
            return
        if not sel_student:
            _set_holder(result_holder, _placeholder("Не выбран ученик."))
            return
        try:
            start_d = datetime.strptime(start_field.value or "", "%Y-%m-%d").date()
            end_d = datetime.strptime(end_field.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_holder(result_holder, _placeholder("Некорректный формат даты."))
            return

        targets = _parse_tasks(tasks_field.value or "")

        records = _load_simple_records(db_path, sel_class, start_d, end_d)
        student_records = [r for r in records if r["fio"] == sel_student]
        if not student_records:
            _set_holder(
                result_holder,
                _placeholder(f"Нет данных по ученику «{sel_student}» за выбранный период."),
            )
            return

        cards: list[ft.Control] = []
        for task_num in targets:
            chart = _build_per_task_bar_chart(student_records, task_num)
            if chart is None:
                continue
            cards.append(chart)

        if not cards:
            _set_holder(
                result_holder,
                _placeholder("Нет попыток по выбранным заданиям за период."),
            )
            return

        _set_holder(result_holder, ft.Column(cards, spacing=12, scroll=ft.ScrollMode.AUTO))

    draw_btn = primary_button("Построить графики", draw)

    bar = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [class_dropdown, student_dropdown],
                    spacing=12,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [tasks_field, start_field, end_field, draw_btn],
                    spacing=12,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ],
            spacing=8,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Column(
        [bar, result_holder],
        spacing=0,
        expand=True,
    )


def _parse_tasks(text: str) -> list[int]:
    """Парсит «1, 5, 8» → [1, 5, 8]; пустой ввод → все 1..10."""
    if not text.strip():
        return list(range(1, 11))
    out: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if part.isdigit():
            n = int(part)
            if 1 <= n <= 10:
                out.append(n)
    return out or list(range(1, 11))


def _build_per_task_bar_chart(records: list[dict], task_num: int) -> ft.Control | None:
    """Карточка «Задание №N»: ось X — даты, столбик 1.0 (зелёный/красный)
    в зависимости от среднего результата за день.

    Это упрощение легаси (там тот же логический подход), которое легко
    рисуется на ``flet_charts.BarChart`` без matplotlib.
    """
    by_date: dict[date, list[int]] = {}
    for r in records:
        d = r["date"]
        val = int(r["tasks"].get(task_num, 0) or 0)
        by_date.setdefault(d, []).append(val)
    if not by_date:
        return None

    sorted_dates = sorted(by_date.keys())
    bars: list[fc.BarChartGroup] = []
    for i, d in enumerate(sorted_dates):
        vals = by_date[d]
        avg = sum(vals) / len(vals) if vals else 0
        color = Theme.SUCCESS if avg >= 0.5 else Theme.DANGER
        bars.append(
            fc.BarChartGroup(
                x=i,
                rods=[
                    fc.BarChartRod(
                        from_y=0,
                        to_y=1.0,
                        width=22,
                        color=color,
                        border_radius=2,
                        tooltip=f"{d.strftime('%d.%m')} · попыток: {len(vals)} · ср.: {avg:.2f}",
                    )
                ],
            )
        )

    chart = fc.BarChart(
        groups=bars,
        border=ft.border.all(1, Theme.BORDER),
        horizontal_grid_lines=fc.ChartGridLines(
            color=Theme.DIVIDER, width=1, dash_pattern=[3, 3],
        ),
        bottom_axis=fc.ChartAxis(
            labels=[
                fc.ChartAxisLabel(
                    value=i,
                    label=ft.Text(
                        sorted_dates[i].strftime("%d.%m"),
                        size=Theme.SIZE_SMALL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                )
                for i in range(len(sorted_dates))
            ],
            label_size=24,
        ),
        left_axis=fc.ChartAxis(label_size=30),
        max_y=1.1,
        min_y=0,
        height=180,
        expand=False,
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    f"Задание №{task_num}",
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                ),
                chart,
            ],
            spacing=6,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=8,
    )


# ------------------------------------------------------------------- GROWTH

def _build_growth_tab(
    page: ft.Page, db_path: str, classes: list[str],
) -> ft.Control:
    today = date.today()
    month_ago = today - timedelta(days=30)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=140,
    )
    start_field = styled_textfield(
        label="С", value=month_ago.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )
    end_field = styled_textfield(
        label="По", value=today.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )

    plot_holder = ft.Column(
        [_placeholder("Выберите класс и период.")],
        expand=True,
        spacing=8,
    )

    def draw(_e: ft.ControlEvent | None = None) -> None:
        sel_class = (class_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_holder(plot_holder, _placeholder("Не выбран класс."))
            return
        try:
            start_d = datetime.strptime(start_field.value or "", "%Y-%m-%d").date()
            end_d = datetime.strptime(end_field.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_holder(plot_holder, _placeholder("Некорректный формат даты."))
            return
        records = _load_simple_records(db_path, sel_class, start_d, end_d)
        if not records:
            _set_holder(plot_holder, _placeholder("Нет данных за выбранный период."))
            return

        # Средний балл по 10 заданиям за день.
        by_date: dict[date, list[int]] = {}
        for r in records:
            tot = sum(int(r["tasks"].get(i, 0) or 0) for i in range(1, 11))
            by_date.setdefault(r["date"], []).append(tot)
        sorted_dates = sorted(by_date.keys())
        avgs = [sum(by_date[d]) / len(by_date[d]) for d in sorted_dates]

        points = [
            fc.LineChartDataPoint(
                x=i,
                y=avgs[i],
                tooltip=f"{sorted_dates[i].strftime('%d.%m')}: {avgs[i]:.2f}",
            )
            for i in range(len(sorted_dates))
        ]
        line = fc.LineChartData(
            points=points,
            stroke_width=3,
            color=Theme.SUCCESS,
            curved=False,
            below_line_bgcolor=ft.Colors.with_opacity(0.18, Theme.SUCCESS),
            below_line_cutoff_y=0,
        )
        chart = fc.LineChart(
            data_series=[line],
            border=ft.border.all(1, Theme.BORDER),
            horizontal_grid_lines=fc.ChartGridLines(
                color=Theme.DIVIDER, width=1, dash_pattern=[3, 3],
            ),
            left_axis=fc.ChartAxis(
                title=ft.Text("Средний балл", size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
                title_size=18,
                label_size=36,
            ),
            bottom_axis=fc.ChartAxis(
                labels=[
                    fc.ChartAxisLabel(
                        value=i,
                        label=ft.Text(
                            sorted_dates[i].strftime("%d.%m"),
                            size=Theme.SIZE_SMALL,
                            color=Theme.TEXT_SECONDARY,
                        ),
                    )
                    for i in range(len(sorted_dates))
                ],
                label_size=24,
            ),
            min_y=0,
            max_y=11,
            min_x=-0.2,
            max_x=max(len(sorted_dates) - 0.8, 1),
            height=300,
            expand=False,
        )
        _set_holder(
            plot_holder,
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            f"Рост класса: {sel_class}",
                            size=Theme.SIZE_LARGE,
                            weight=ft.FontWeight.BOLD,
                            color=Theme.TEXT_PRIMARY,
                        ),
                        chart,
                    ],
                    spacing=8,
                ),
                padding=ft.padding.all(12),
                bgcolor=Theme.BG_PANEL,
                border=ft.border.all(1, Theme.BORDER),
                border_radius=8,
            ),
        )

    draw_btn = primary_button("Показать рост", draw)

    bar = ft.Container(
        content=ft.Row(
            [class_dropdown, start_field, end_field, draw_btn],
            spacing=12,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Column(
        [bar, plot_holder],
        spacing=0,
        expand=True,
    )


# ----------------------------------------------------------------- shared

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


def _set_holder(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    try:
        holder.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp] task_summary holder update skipped: {exc}")


def _load_simple_records(
    db_path: str,
    selected_class: str,
    start_d: date,
    end_d: date,
) -> list[dict]:
    """Список словарей ``{date, fio, tasks: {1..10: int}}``.

    Используем ``iter_records`` с SQL-фильтром по классу/диапазону
    (этап 1.7) — никаких полнотабличных проходов.
    """
    if test_history_repo is None:
        return []
    out: list[dict] = []
    try:
        for rec in test_history_repo.iter_records(
            db_path,
            klass=selected_class,
            date_from=start_d.isoformat(),
            date_to=end_d.isoformat(),
        ):
            try:
                rec_date = datetime.strptime(rec.get("test_date", ""), "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            tasks: dict[int, int] = {}
            for i in range(1, 11):
                slot = (rec.get("tasks") or {}).get(str(i)) or {}
                if not isinstance(slot, dict):
                    slot = {}
                try:
                    tasks[i] = int(slot.get("is_solved", 0) or 0)
                except (TypeError, ValueError):
                    tasks[i] = 0
            out.append(
                {
                    "date": rec_date,
                    "fio": f"{rec.get('lname', '')} {rec.get('fname', '')} {rec.get('och', '')}".strip(),
                    "tasks": tasks,
                }
            )
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] task_summary load error: {exc}")
    return out
