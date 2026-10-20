"""«Индивидуальный анализ ученика» — Flet-порт ``app.stats.student_summary.StudentSummaryPanel``.

Функционал зеркалит легаси-окно:

* Каскадные выпадающие списки **Класс → Фамилия → Имя → Отчество**.
* Два периода (П1, П2) с независимыми датами «с/по».
* Таблица всех попыток ученика, попавших в объединённый период
  ``min(start1, start2) … max(end1, end2)``. Строки, где есть хотя бы
  один ноль среди заданий, подсвечены розовым; в заголовке колонок,
  где встречаются нули, добавляется ``*``.
* Под таблицей — стэкнутая столбчатая гистограмма «Верно / Ошибка»
  по 10 заданиям, отдельные столбики для П1 и П2 (как в легаси).
* «П1» и «П2» счётчики количества попыток над таблицей.
* Кнопка «Очистить фильтры» — сбрасывает имя/отчество/фамилию.

CSV-экспорт в этой ревизии не включаем — он уже есть в
«Статистике класса». Отдельный PR при желании добавит и сюда.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta

import flet as ft
import flet_charts as fc

from fapp.state import state
from fapp.theme import Theme
from fapp.views.stats._form import (
    empty_option,
    primary_button,
    styled_dropdown,
    styled_option,
    styled_textfield,
)

try:
    from app.core import test_history_repo  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    test_history_repo = None  # type: ignore[assignment]


_COL_WIDTHS = [40, 80, 240, 90, 60, 60] + [60] * 10 + [60, 60]
_BASE_HEADERS = (
    ["№", "Вариант", "ФИО", "Дата", "Класс", "Оценка"]
    + [f"Зад.{i}" for i in range(1, 11)]
    + ["Сумма", "Теория"]
)

_INITIAL_CHUNK = 100
_NEXT_CHUNK = 200


def build_student_summary_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-вариант панели «Индивидуальный анализ»."""

    if not state.filepath or test_history_repo is None:
        return _placeholder(
            "Не задан рабочий каталог (set.txt) или модуль test_history_repo недоступен."
        )

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    students_index = _read_students_index(db_path)
    classes = sorted(students_index.keys())

    today = date.today()
    first_of_month = today.replace(day=1)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=120,
    )
    surname_dropdown = styled_dropdown(
        label="Фамилия",
        value=None,
        options=[empty_option("Все")],
        width=180,
    )
    name_dropdown = styled_dropdown(
        label="Имя",
        value=None,
        options=[empty_option("Все")],
        width=160,
    )
    patronymic_dropdown = styled_dropdown(
        label="Отчество",
        value=None,
        options=[empty_option("Все")],
        width=180,
    )

    start1_field = styled_textfield(
        label="П1 с", value=first_of_month.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )
    end1_field = styled_textfield(
        label="П1 по", value=today.isoformat(), width=140, hint_text="YYYY-MM-DD",
    )
    start2_field = styled_textfield(
        label="П2 с",
        value=(first_of_month - timedelta(days=30)).isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )
    end2_field = styled_textfield(
        label="П2 по",
        value=(first_of_month - timedelta(days=1)).isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )

    count_p1 = ft.Text("П1: 0", size=Theme.SIZE_NORMAL, weight=ft.FontWeight.BOLD, color=Theme.TEXT_SECONDARY)
    count_p2 = ft.Text("П2: 0", size=Theme.SIZE_NORMAL, weight=ft.FontWeight.BOLD, color=Theme.TEXT_SECONDARY)

    result_holder = ft.Column(
        [_placeholder("Заполните фильтры и нажмите «Обновить».")],
        expand=True,
        spacing=8,
    )

    def _set_options(dd: ft.Dropdown, values: list[str]) -> None:
        opts = [empty_option("Все")]
        opts.extend(styled_option(v) for v in values)
        dd.options = opts
        dd.value = ""
        try:
            dd.update()
        except Exception:
            pass

    def _on_class(_e: ft.ControlEvent | None = None) -> None:
        cls = (class_dropdown.value or "").strip()
        surnames = sorted(set(s[0] for s in students_index.get(cls, [])))
        _set_options(surname_dropdown, surnames)
        _set_options(name_dropdown, [])
        _set_options(patronymic_dropdown, [])

    def _on_surname(_e: ft.ControlEvent | None = None) -> None:
        cls = (class_dropdown.value or "").strip()
        sur = (surname_dropdown.value or "").strip()
        rows = [s for s in students_index.get(cls, []) if not sur or s[0] == sur]
        names = sorted(set(s[1] for s in rows))
        patronymics = sorted(set(s[2] for s in rows))
        _set_options(name_dropdown, names)
        _set_options(patronymic_dropdown, patronymics)

    class_dropdown.on_select = _on_class
    surname_dropdown.on_select = _on_surname

    _on_class()  # init surnames

    def refresh(_e: ft.ControlEvent | None = None) -> None:
        cls = (class_dropdown.value or "").strip()
        sur = (surname_dropdown.value or "").strip()
        nm = (name_dropdown.value or "").strip()
        pat = (patronymic_dropdown.value or "").strip()
        try:
            start1 = datetime.strptime(start1_field.value or "", "%Y-%m-%d").date()
            end1 = datetime.strptime(end1_field.value or "", "%Y-%m-%d").date()
            start2 = datetime.strptime(start2_field.value or "", "%Y-%m-%d").date()
            end2 = datetime.strptime(end2_field.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_result(result_holder, _placeholder("Некорректный формат даты."))
            return

        combined_start = min(start1, start2)
        combined_end = max(end1, end2)
        rows = _load_rows(
            db_path,
            sel_class=cls or None,
            sur=sur, nm=nm, pat=pat,
            start_d=combined_start, end_d=combined_end,
        )
        period1 = [r for r in rows if start1 <= r["date"] <= end1]
        period2 = [r for r in rows if start2 <= r["date"] <= end2]

        count_p1.value = f"П1: {len(period1)}"
        count_p2.value = f"П2: {len(period2)}"
        for c in (count_p1, count_p2):
            try:
                c.update()
            except Exception:
                pass

        if not rows:
            _set_result(result_holder, _placeholder("Нет данных по указанному фильтру."))
            return

        # Звёздочки в заголовках столбцов с нулями.
        has_zero_cols = [False] * 10
        for r in rows:
            for i in range(10):
                if r["scores"][i] == "0":
                    has_zero_cols[i] = True
        headers = list(_BASE_HEADERS)
        for i in range(10):
            if has_zero_cols[i]:
                headers[6 + i] = headers[6 + i] + "*"

        table_view = _build_table_view(rows, headers)
        chart = _build_compare_chart(period1, period2)

        _set_result(result_holder, table_view, chart)

    def clear(_e: ft.ControlEvent | None = None) -> None:
        surname_dropdown.value = ""
        name_dropdown.value = ""
        patronymic_dropdown.value = ""
        for d in (surname_dropdown, name_dropdown, patronymic_dropdown):
            try:
                d.update()
            except Exception:
                pass
        refresh()

    refresh_btn = primary_button("Обновить", refresh)
    clear_btn = ft.OutlinedButton(
        content=ft.Text(
            "Очистить фильтры",
            color=Theme.PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        style=ft.ButtonStyle(
            side=ft.BorderSide(1, Theme.PRIMARY),
            overlay_color=Theme.PRIMARY_HOVER,
        ),
        on_click=clear,
    )

    filter_bar = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        class_dropdown,
                        surname_dropdown,
                        name_dropdown,
                        patronymic_dropdown,
                    ],
                    spacing=10,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [
                        start1_field, end1_field, start2_field, end2_field,
                        refresh_btn, clear_btn, count_p1, count_p2,
                    ],
                    spacing=10,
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

    return ft.Container(
        content=ft.Column([filter_bar, result_holder], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


# ------------------------------------------------------------------ helpers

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


def _set_result(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    try:
        holder.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp] student_summary update skipped: {exc}")


def _read_students_index(db_path: str) -> dict[str, list[tuple[str, str, str]]]:
    """{class -> [(lname, fname, och), ...]} — для каскадных дропдаунов."""
    try:
        from app.core.data_manager import read_students_from_db  # type: ignore[import-untyped]
    except Exception:  # pragma: no cover — defensive
        return {}
    out: dict[str, list[tuple[str, str, str]]] = {}
    try:
        for s in read_students_from_db(db_path):
            cls = (s.get("klass") or "").strip()
            if not cls:
                continue
            out.setdefault(cls, []).append(
                (s.get("lname", ""), s.get("fname", ""), s.get("och", ""))
            )
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] student_summary index error: {exc}")
    return out


def _load_rows(
    db_path: str,
    *,
    sel_class: str | None,
    sur: str,
    nm: str,
    pat: str,
    start_d: date,
    end_d: date,
) -> list[dict]:
    """Возвращает [{variant, fio, date, class, grade, scores[10], total, theory_total}]."""
    if test_history_repo is None:
        return []
    fio_filter = f"{sur} {nm} {pat}".strip().lower()
    out: list[dict] = []
    try:
        for rec in test_history_repo.iter_records(
            db_path,
            klass=sel_class if sel_class else None,
            date_from=start_d.isoformat(),
            date_to=end_d.isoformat(),
        ):
            try:
                rec_date = datetime.strptime(rec.get("test_date", ""), "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')} {rec.get('och', '')}".strip()
            if fio_filter and fio_filter not in fio.lower():
                continue
            scores: list[str] = []
            for i in range(1, 11):
                slot = (rec.get("tasks") or {}).get(str(i)) or {}
                if not isinstance(slot, dict):
                    slot = {}
                scores.append(str(slot.get("is_solved", "0") or "0"))
            out.append(
                {
                    "variant": str(rec.get("id", "")),
                    "fio": fio,
                    "date": rec_date,
                    "class": rec.get("klass", "") or "",
                    "grade": int(rec.get("grade", 0) or 0),
                    "scores": scores,
                    "total": str(rec.get("total_score", 0) or 0),
                    "theory_total": int(rec.get("theory_total", 0) or 0),
                }
            )
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] student_summary load error: {exc}")
    return out


def _build_table_view(rows: list[dict], headers: list[str]) -> ft.Control:
    """Чанковая таблица — копия паттерна ``time_check`` / ``class_summary``."""
    total_width = float(sum(_COL_WIDTHS))

    header_row = ft.Row(
        [_hdr_cell(h, _COL_WIDTHS[i]) for i, h in enumerate(headers)],
        spacing=0,
        vertical_alignment=ft.CrossAxisAlignment.START,
        width=total_width,
    )
    body = ft.ListView(controls=[], spacing=0, expand=True, item_extent=28, cache_extent=200)
    more_btn = ft.OutlinedButton(
        content=ft.Text(
            "Показать ещё", color=Theme.PRIMARY,
            weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL,
        ),
        style=ft.ButtonStyle(
            side=ft.BorderSide(1, Theme.PRIMARY),
            overlay_color=Theme.PRIMARY_HOVER,
        ),
    )
    more_status = ft.Text("", size=Theme.SIZE_SMALL, color=Theme.TEXT_MUTED)
    footer = ft.Container(
        content=ft.Row(
            [more_btn, more_status],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=8, vertical=8),
        alignment=ft.Alignment.CENTER_LEFT,
    )

    rendered = {"count": 0}

    def _build_row(idx: int, rec: dict) -> ft.Control:
        has_zero = "0" in rec["scores"]
        bg = "#FFEBEE" if has_zero else (Theme.BG_PANEL if idx % 2 == 0 else Theme.BG_HOVER)
        cells: list[ft.Control] = [
            _txt_cell(str(idx), bg, _COL_WIDTHS[0]),
            _txt_cell(rec["variant"], bg, _COL_WIDTHS[1]),
            _txt_cell(rec["fio"], bg, _COL_WIDTHS[2], align=ft.TextAlign.LEFT),
            _txt_cell(rec["date"].strftime("%Y-%m-%d"), bg, _COL_WIDTHS[3]),
            _txt_cell(rec["class"], bg, _COL_WIDTHS[4]),
            _txt_cell(str(rec["grade"]), bg, _COL_WIDTHS[5]),
        ]
        for i in range(10):
            score = rec["scores"][i]
            cell_w = _COL_WIDTHS[6 + i]
            if score == "0":
                cells.append(_hl_cell(score, "#E6B0AA", "#000000", cell_w))
            else:
                cells.append(_txt_cell(score, bg, cell_w))
        cells.append(_txt_cell(str(rec["total"]), bg, _COL_WIDTHS[16], bold=True))
        cells.append(_txt_cell(str(rec["theory_total"]), bg, _COL_WIDTHS[17]))
        return ft.Container(
            content=ft.Row(
                cells, spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                width=total_width,
            ),
            bgcolor=bg,
            height=28,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            width=total_width,
        )

    def _append_chunk(end_idx: int) -> None:
        start = rendered["count"]
        if start >= end_idx:
            return
        body.controls.extend(_build_row(i + 1, rows[i]) for i in range(start, end_idx))
        rendered["count"] = end_idx

    def _refresh_footer() -> None:
        total = len(rows)
        shown = rendered["count"]
        if shown >= total:
            more_btn.visible = False
            more_status.value = f"Показаны все {total}"
        else:
            more_btn.visible = True
            remaining = total - shown
            next_n = min(_NEXT_CHUNK, remaining)
            more_btn.content = ft.Text(
                f"Показать ещё {next_n}",
                color=Theme.PRIMARY,
                weight=ft.FontWeight.W_600,
                size=Theme.SIZE_NORMAL,
            )
            more_status.value = f"Показано {shown} из {total}"

    def _on_more(_e: ft.ControlEvent) -> None:
        try:
            _append_chunk(min(rendered["count"] + _NEXT_CHUNK, len(rows)))
            _refresh_footer()
            body.update()
            footer.update()
        except Exception as exc:  # pragma: no cover — defensive
            print(f"[fapp] student_summary 'more' update skipped: {exc}")

    more_btn.on_click = _on_more
    _append_chunk(min(_INITIAL_CHUNK, len(rows)))
    _refresh_footer()

    table_column = ft.Column(
        [header_row, body],
        spacing=0,
        tight=False,
        expand=True,
        width=total_width,
    )
    h_scroll = ft.Row(
        [table_column],
        scroll=ft.ScrollMode.AUTO,
        vertical_alignment=ft.CrossAxisAlignment.START,
        expand=True,
    )
    return ft.Container(
        content=ft.Column([h_scroll, footer], spacing=0, expand=True),
        height=380,
        expand=False,
    )


def _build_compare_chart(period1: list[dict], period2: list[dict]) -> ft.Control:
    """Стэкнутая гистограмма «верно/ошибка» для П1 и П2 (по 10 заданиям).

    Реализовано через ``flet_charts.BarChart`` со стэками. По каждому
    заданию делаем по два столбика (П1 и П2) — на каждом столбике
    «зелёная часть = верно, серая = ошибки».
    """

    def _calc(data: list[dict]) -> tuple[list[int], list[int]]:
        correct = [0] * 10
        incorrect = [0] * 10
        for r in data:
            for i in range(10):
                try:
                    score = int(r["scores"][i])
                except (ValueError, IndexError):
                    score = 0
                if score == 1:
                    correct[i] += 1
                else:
                    incorrect[i] += 1
        return correct, incorrect

    correct1, incorrect1 = _calc(period1)
    correct2, incorrect2 = _calc(period2)

    color_p1 = "#4A90E2"
    color_p2 = Theme.PRIMARY
    color_err = Theme.BORDER_STRONG

    bars: list[fc.BarChartGroup] = []
    max_y = 1
    for i in range(10):
        total1 = correct1[i] + incorrect1[i]
        total2 = correct2[i] + incorrect2[i]
        max_y = max(max_y, total1, total2)
        rod1 = fc.BarChartRod(
            from_y=0,
            to_y=total1,
            width=14,
            color=color_p1,
            border_radius=2,
            tooltip=f"Зад.{i + 1} · П1 · верно {correct1[i]} / ошиб {incorrect1[i]}",
            stack_items=[
                fc.BarChartRodStackItem(
                    from_y=0,
                    to_y=correct1[i],
                    color=color_p1,
                ),
                fc.BarChartRodStackItem(
                    from_y=correct1[i],
                    to_y=total1,
                    color=color_err,
                ),
            ],
        )
        rod2 = fc.BarChartRod(
            from_y=0,
            to_y=total2,
            width=14,
            color=color_p2,
            border_radius=2,
            tooltip=f"Зад.{i + 1} · П2 · верно {correct2[i]} / ошиб {incorrect2[i]}",
            stack_items=[
                fc.BarChartRodStackItem(
                    from_y=0,
                    to_y=correct2[i],
                    color=color_p2,
                ),
                fc.BarChartRodStackItem(
                    from_y=correct2[i],
                    to_y=total2,
                    color=color_err,
                ),
            ],
        )
        bars.append(
            fc.BarChartGroup(
                x=i,
                rods=[rod1, rod2],
                spacing=4,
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
                        f"№{i + 1}",
                        size=Theme.SIZE_SMALL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                )
                for i in range(10)
            ],
            label_size=24,
        ),
        left_axis=fc.ChartAxis(label_size=36),
        max_y=(max_y or 1) * 1.15,
        min_y=0,
        height=260,
        expand=False,
    )

    legend = ft.Row(
        [
            _legend_chip(color_p1, "П1: верно"),
            _legend_chip(color_p2, "П2: верно"),
            _legend_chip(color_err, "Ошибки"),
        ],
        spacing=14,
        wrap=True,
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Сравнение П1/П2 по заданиям",
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                ),
                chart,
                legend,
            ],
            spacing=8,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=8,
    )


def _legend_chip(color: str, text: str) -> ft.Control:
    return ft.Row(
        [
            ft.Container(width=14, height=14, bgcolor=color, border_radius=2),
            ft.Text(text, size=Theme.SIZE_SMALL, color=Theme.TEXT_PRIMARY),
        ],
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


# ----------------------------------------------------------------- cells

def _txt_cell(
    text: str,
    bg: str,
    width: float,
    *,
    bold: bool = False,
    align: ft.TextAlign = ft.TextAlign.CENTER,
) -> ft.Control:
    return ft.Text(
        text,
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_PRIMARY,
        weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL,
        text_align=align,
        no_wrap=True,
        width=width,
        bgcolor=bg,
    )


def _hl_cell(text: str, bg: str, fg: str, width: float) -> ft.Control:
    return ft.Container(
        content=ft.Text(
            text,
            size=Theme.SIZE_SMALL,
            color=fg,
            weight=ft.FontWeight.BOLD,
            text_align=ft.TextAlign.CENTER,
            no_wrap=True,
        ),
        width=width,
        height=28,
        bgcolor=bg,
        alignment=ft.Alignment.CENTER,
    )


def _hdr_cell(text: str, width: float) -> ft.Control:
    return ft.Container(
        content=ft.Text(
            text,
            size=Theme.SIZE_SMALL,
            color=Theme.TEXT_ON_PRIMARY,
            weight=ft.FontWeight.BOLD,
            text_align=ft.TextAlign.CENTER,
            no_wrap=True,
        ),
        width=width,
        height=28,
        bgcolor=Theme.PRIMARY,
        alignment=ft.Alignment.CENTER,
    )
