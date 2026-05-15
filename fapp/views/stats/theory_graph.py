"""«График использования теории» — Flet-порт ``app.stats.theory.TheoryGraphPanel``.

Сравнение двух периодов (П1 vs П2) для нескольких выбранных классов:

* Ось X — даты тестов внутри периода.
* Ось Y — количество учеников.
* Три ряда:
    * **«Без теории»** — в этот день ни разу не нажали «Открыть теорию».
    * **«Нажали»** — нажали хотя бы раз (учеников).
    * **«Сумма нажатий»** — общая сумма открытий теории за день
      (включается чек-боксом).

Раскладка как в легаси: матрица «классы × {П1, П2}» — каждая ячейка
своя картинка. Реализация — matplotlib (Agg) → PNG → ``ft.Image``,
ровно как ``_radar.py``.
"""
from __future__ import annotations

import io
import os
from collections import defaultdict
from datetime import date, datetime, timedelta

import flet as ft

from fapp.state import state
from fapp.theme import Theme
from fapp.views._loading import loading_panel
from fapp.views.stats._form import primary_button, styled_textfield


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


def build_theory_graph_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-вариант панели «График использования теории»."""

    if not state.filepath or test_history_repo is None:
        return _placeholder(
            "Не задан рабочий каталог (set.txt) или модуль test_history_repo недоступен."
        )

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    classes = _existing_classes(db_path)
    today = date.today()
    first_of_month = today.replace(day=1)

    class_checkboxes: list[tuple[str, ft.Checkbox]] = []
    checkbox_row_children: list[ft.Control] = [
        ft.Text(
            "Выберите классы:",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        )
    ]
    for cls in classes[:10]:
        cb = ft.Checkbox(
            label=f"{cls}",
            value=len(class_checkboxes) == 0,
            label_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
            active_color=Theme.PRIMARY,
        )
        class_checkboxes.append((cls, cb))
        checkbox_row_children.append(cb)
    if not classes:
        checkbox_row_children.append(
            ft.Text("(в test_history нет ни одного класса)", color=Theme.TEXT_MUTED)
        )

    start1_field = styled_textfield(
        label="П1 с",
        value=today.replace(month=max(1, today.month - 3), day=1).isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )
    end1_field = styled_textfield(
        label="П1 по",
        value=(first_of_month - timedelta(days=1)).isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )
    start2_field = styled_textfield(
        label="П2 с",
        value=first_of_month.isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )
    end2_field = styled_textfield(
        label="П2 по",
        value=today.isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )

    graph_type = ft.RadioGroup(
        value="smooth",
        content=ft.Row(
            [
                ft.Radio(
                    value="smooth",
                    label="Гладкие линии",
                    label_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
                    active_color=Theme.PRIMARY,
                ),
                ft.Radio(
                    value="bar",
                    label="Гистограмма",
                    label_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
                    active_color=Theme.PRIMARY,
                ),
            ],
            spacing=14,
        ),
    )
    show_sum = ft.Checkbox(
        label="Показывать сумму нажатий",
        value=True,
        label_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
        active_color=Theme.PRIMARY,
    )

    plot_holder = ft.Column(
        [_placeholder("Первый класс уже выбран. Проверьте периоды и нажмите «Построить график».")],
        expand=True,
        spacing=8,
        scroll=ft.ScrollMode.AUTO,
    )

    def draw(_e: ft.ControlEvent | None = None) -> None:
        selected = [cls for cls, cb in class_checkboxes if cb.value]
        if not selected:
            _set_holder(plot_holder, _placeholder("Выберите хотя бы один класс."))
            return
        try:
            start1 = datetime.strptime(start1_field.value or "", "%Y-%m-%d").date()
            end1 = datetime.strptime(end1_field.value or "", "%Y-%m-%d").date()
            start2 = datetime.strptime(start2_field.value or "", "%Y-%m-%d").date()
            end2 = datetime.strptime(end2_field.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_holder(plot_holder, _placeholder("Некорректный формат даты."))
            return

        _set_holder(plot_holder, loading_panel("Строим график...", "Рендерим PNG для выбранных классов."))
        png = _render_grid_png(
            db_path=db_path,
            classes=selected,
            start1=start1, end1=end1,
            start2=start2, end2=end2,
            graph_type=graph_type.value or "smooth",
            show_sum=bool(show_sum.value),
        )
        info = ft.Text(
            f"Классов: {len(selected)} · сумма {'вкл' if show_sum.value else 'выкл'}",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        )
        _set_holder(
            plot_holder,
            ft.Container(
                content=ft.Image(src=png, fit=ft.BoxFit.CONTAIN),
                alignment=ft.Alignment.CENTER,
                padding=ft.padding.all(8),
            ),
            info,
        )

    draw_btn = primary_button("Построить график", draw)

    bar = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    checkbox_row_children,
                    spacing=10,
                    scroll=ft.ScrollMode.AUTO,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [start1_field, end1_field, start2_field, end2_field],
                    spacing=10,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [graph_type, show_sum, draw_btn],
                    spacing=14,
                    scroll=ft.ScrollMode.AUTO,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ],
            spacing=10,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column([bar, plot_holder], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


# ----------------------------------------------------------------- helpers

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
        print(f"[fapp] theory_graph holder update skipped: {exc}")


def _existing_classes(db_path: str) -> list[str]:
    if test_history_repo is None:
        return []
    try:
        return list(test_history_repo.existing_classes(db_path))
    except Exception:
        return []


# ----------------------------------------------------------------- rendering

def _render_grid_png(
    *,
    db_path: str,
    classes: list[str],
    start1: date, end1: date,
    start2: date, end2: date,
    graph_type: str,
    show_sum: bool,
) -> bytes:
    """Рисует матрицу «классы × {П1, П2}» одной картинкой и
    возвращает PNG-байты.
    """
    Figure, FigureCanvasAgg, np = _mpl()
    cols = max(1, len(classes))
    fig = Figure(figsize=(5 * cols, 8.5), dpi=90)
    fig.patch.set_facecolor("white")
    axes = []
    for r in range(2):
        row_axes = []
        for c in range(cols):
            ax = fig.add_subplot(2, cols, r * cols + c + 1)
            ax.set_facecolor("#F8F9FA")
            row_axes.append(ax)
        axes.append(row_axes)

    periods = [
        (start1, end1, f"П1: {start1.strftime('%d.%m')}–{end1.strftime('%d.%m')}"),
        (start2, end2, f"П2: {start2.strftime('%d.%m')}–{end2.strftime('%d.%m')}"),
    ]

    for ci, cls in enumerate(classes):
        for ri, (sd, ed, title) in enumerate(periods):
            ax = axes[ri][ci]
            _draw_class_period(
                ax,
                db_path=db_path,
                selected_class=cls,
                start_date=sd,
                end_date=ed,
                title=f"{cls}\n{title}",
                graph_type=graph_type,
                show_sum=show_sum,
            )

    fig.tight_layout()
    buf = io.BytesIO()
    canvas = FigureCanvasAgg(fig)
    canvas.print_png(buf)
    return buf.getvalue()


def _draw_class_period(
    ax,
    *,
    db_path: str,
    selected_class: str,
    start_date: date,
    end_date: date,
    title: str,
    graph_type: str,
    show_sum: bool,
) -> None:
    """Один subplot: для класса × периода рисуем «без / нажали / сумма»."""

    _, _, np = _mpl()
    nohints: dict[date, int] = defaultdict(int)
    used_count: dict[date, int] = defaultdict(int)
    used_sum: dict[date, int] = defaultdict(int)

    if test_history_repo is not None:
        try:
            for rec in test_history_repo.iter_records(
                db_path,
                klass=selected_class,
                date_from=start_date.isoformat(),
                date_to=end_date.isoformat(),
            ):
                try:
                    rec_date = datetime.strptime(rec.get("test_date", ""), "%Y-%m-%d").date()
                except (TypeError, ValueError):
                    continue
                hints = int(rec.get("theory_total", 0) or 0)
                if hints == 0:
                    nohints[rec_date] += 1
                else:
                    used_count[rec_date] += 1
                    used_sum[rec_date] += hints
        except Exception as exc:  # pragma: no cover — best-effort
            print(f"[fapp] theory_graph load error: {exc}")

    dates = sorted(set(list(nohints) + list(used_count) + list(used_sum)))
    if not dates:
        ax.text(
            0.5, 0.5,
            "Нет данных",
            ha="center", va="center",
            transform=ax.transAxes,
            fontsize=14, fontweight="bold", color="#6C757D",
        )
        ax.set_title(title, fontsize=11)
        ax.set_xticks([])
        ax.set_yticks([])
        return

    nohints_y = [nohints[d] for d in dates]
    used_count_y = [used_count[d] for d in dates]
    used_sum_y = [used_sum[d] for d in dates]
    total_nohints = sum(nohints_y)
    total_used = sum(used_count_y)
    total_sum = sum(used_sum_y)

    x = list(range(len(dates)))
    if graph_type == "smooth":
        if total_used > 0:
            ax.plot(
                x, used_count_y,
                "o-", color="#F39C12", linewidth=2.5,
                label=f"Нажали ({total_used})",
                markersize=6,
            )
            if show_sum and total_sum > 0:
                ax.plot(
                    x, used_sum_y,
                    "s-", color="#E74C3C", linewidth=2.5,
                    label=f"Сумма ({total_sum})",
                    markersize=5,
                )
        if total_nohints > 0:
            ax.plot(
                x, nohints_y,
                "D-", color="#2ECC71", linewidth=2.5,
                label=f"Без ({total_nohints})",
                markersize=6,
            )
    else:
        width = 0.25
        x_arr = np.arange(len(dates))
        if total_used > 0:
            ax.bar(
                x_arr, used_count_y, width,
                color="#F39C12", alpha=0.85,
                label=f"Нажали ({total_used})",
            )
            if show_sum and total_sum > 0:
                ax.bar(
                    x_arr + width, used_sum_y, width,
                    color="#E74C3C", alpha=0.85,
                    label=f"Сумма ({total_sum})",
                )
        if total_nohints > 0:
            offset = width if (show_sum and total_sum > 0) else 0
            ax.bar(
                x_arr + offset, nohints_y, width,
                color="#2ECC71", alpha=0.85,
                label=f"Без ({total_nohints})",
            )

    ax.set_xticks(x)
    ax.set_xticklabels([d.strftime("%d.%m") for d in dates], rotation=45, ha="right", fontsize=8)
    ax.set_ylabel("Кол-во учеников", fontsize=9)
    ax.set_title(title, fontsize=11)
    ax.legend(fontsize=8)
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
