"""«Статистика класса» — Flet-порт ``app.stats.class_summary.ClassSummaryPanel``.

Логика 1:1 с легаси:

* Фильтры «класс / период» + кнопка «Обновить».
* Таблица решений за период (вариант, ФИО, оценка, дата, баллы по 10
  заданиям, сумма, теория). Строки с ``score = 0`` подсвечены розовым.
* Под таблицей — горизонтальная гистограмма «Сумма баллов по заданиям»
  (нативный ``flet_charts.BarChart``, без matplotlib).
* «Открыть журнал» — отдельный диалог с журналом класса
  (ФИО × даты → выставленные оценки, средний балл).
* «CSV» — экспорт текущей таблицы (через ``page.save_file``).

Не переносится из легаси (отдельный PR, помечено в HISTORY.md):

* «Сформировать вариант по проблемам» (PDF reportlab).
* «Подбор варианта» (PDF reportlab + многопоточная генерация).
* Двойной клик → детальный просмотр изображений ученика — заменён на
  компактную инфо-строку «нужно открывать в старом UI», т.к. требует
  доступа к файлам из ``filepath/<task_num>/<image_name>``, что в Flet
  делается через ``ft.Image(src=local_path)`` — реализовано как лёгкий
  диалог-просмотр.

Все тяжёлые расчёты вынесены в ``_aggregate``-функции — ровно как
``time_check.py`` строит ``_load_rows``, чтобы UI-код был чистым.
"""
from __future__ import annotations

import csv

import os
from datetime import date, datetime, timedelta
from typing import Iterable

import flet as ft
import flet_charts as fc

from fapp.services import db as db_helpers
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.stats._form import (
    empty_option,
    primary_button,
    secondary_button,
    styled_dropdown,
    styled_option,
    styled_textfield,
    success_button,
)

try:
    from app.core import test_history_repo  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    test_history_repo = None  # type: ignore[assignment]

try:
    from app.core.data_manager import read_students_from_db  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    read_students_from_db = None  # type: ignore[assignment]


# Колонки таблицы (повторяют легаси-Treeview).
_COL_WIDTHS = [40, 80, 240, 60, 90] + [50] * 10 + [60, 60]
_HEADERS = (
    ["№", "Вариант", "ФИО", "Оценка", "Дата"]
    + [f"Зад.{i}" for i in range(1, 11)]
    + ["Сумма", "Теория"]
)

# Чанки рендера таблицы — те же, что в ``time_check`` (этап 1.7.1).
_INITIAL_CHUNK = 100
_NEXT_CHUNK = 200


def build_class_summary_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-вариант панели «Статистика класса»."""

    if not state.filepath or test_history_repo is None:
        return _placeholder(
            "Не задан рабочий каталог (set.txt) или модуль test_history_repo недоступен."
        )

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    classes = db_helpers.load_class_list(state.filepath) or []
    today = date.today()
    first_of_month = today.replace(day=1)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=120,
    )
    start_field = styled_textfield(
        label="Период с",
        value=first_of_month.isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )
    end_field = styled_textfield(
        label="по",
        value=today.isoformat(),
        width=140,
        hint_text="YYYY-MM-DD",
    )

    count_label = ft.Text(
        "Учеников: 0",
        size=Theme.SIZE_NORMAL,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_SECONDARY,
    )

    result_holder = ft.Column(
        [_placeholder("Заполните фильтры и нажмите «Обновить».")],
        expand=True,
        spacing=8,
    )

    # Состояние «текущая выборка» — для CSV-экспорта и журнала.
    state_local: dict[str, object] = {
        "rows": [],
        "selected_class": "",
        "start_d": first_of_month,
        "end_d": today,
    }

    def refresh(_e: ft.ControlEvent | None = None) -> None:
        sel_class = (class_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_result(result_holder, _placeholder("Не выбран класс."))
            count_label.value = "Учеников: 0"
            _safe_update(count_label)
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

        rows = _load_rows(db_path, sel_class, start_d, end_d)
        state_local["rows"] = rows
        state_local["selected_class"] = sel_class
        state_local["start_d"] = start_d
        state_local["end_d"] = end_d
        count_label.value = f"Учеников: {len(rows)}"
        _safe_update(count_label)

        if not rows:
            _set_result(
                result_holder,
                _placeholder(f"Нет данных для класса {sel_class} за выбранный период."),
            )
            return

        period_label = (
            f"{start_d.strftime('%d.%m.%Y')} — {end_d.strftime('%d.%m.%Y')}"
        )
        header = ft.Container(
            content=ft.Text(
                f"Класс {sel_class} · {period_label} · записей: {len(rows)}",
                size=Theme.SIZE_LARGE,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
            ),
            padding=ft.padding.symmetric(horizontal=4, vertical=6),
        )
        table_view = _build_table_view(page, rows, db_path)
        chart = _build_task_sums_chart(rows)

        _set_result(result_holder, header, table_view, chart)

    refresh_btn = primary_button("Обновить", refresh)
    journal_btn = success_button(
        "Открыть журнал",
        lambda _e: _open_journal_dialog(
            page=page,
            db_path=db_path,
            rows=state_local["rows"],  # type: ignore[arg-type]
            selected_class=str(state_local["selected_class"]),
            start_d=state_local["start_d"],  # type: ignore[arg-type]
            end_d=state_local["end_d"],  # type: ignore[arg-type]
        ),
    )
    csv_btn = ft.OutlinedButton(
        content=ft.Text(
            "CSV",
            color=Theme.PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        style=ft.ButtonStyle(
            side=ft.BorderSide(1, Theme.PRIMARY),
            overlay_color=Theme.PRIMARY_HOVER,
        ),
        on_click=lambda _e: _export_csv(page, state_local["rows"]),  # type: ignore[arg-type]
    )

    pdf_btn1 = _stub_button(
        page,
        "Сформировать вариант по проблемам",
        "Генерация PDF-варианта пока работает только в старом UI (python start.py).",
    )
    pdf_btn2 = _stub_button(
        page,
        "Подбор варианта",
        "Пакетная генерация PDF пока работает только в старом UI (python start.py).",
    )

    filter_bar = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [class_dropdown, start_field, end_field, refresh_btn, journal_btn, count_label],
                    spacing=12,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [csv_btn, pdf_btn1, pdf_btn2],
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


# ----------------------------------------------------------------- helpers UI

def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Пока нечего показать",
                    size=Theme.SIZE_LARGE,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    text,
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_SECONDARY,
                    text_align=ft.TextAlign.CENTER,
                ),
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
    _safe_update(holder)


def _safe_update(control: ft.Control) -> None:
    """``update()`` с защитой от отсоединённых контролов (см. time_check 1.7.1)."""
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp] class_summary update skipped: {exc}")


def _stub_button(page: ft.Page, text: str, message: str) -> ft.Control:
    """Кнопка-заглушка: показывает Snackbar с пояснением."""

    def _show(_e: ft.ControlEvent) -> None:
        show_snackbar(page, message, bgcolor=Theme.WARNING, duration=4000)

    return secondary_button(text, _show)


# ----------------------------------------------------------------- data load

def _load_rows(
    db_path: str,
    selected_class: str,
    start_d: date,
    end_d: date,
) -> list[dict]:
    """Читает ``test_history`` и возвращает список структур для таблицы.

    Каждый элемент::

        {
          "variant": "...", "fio": "...", "grade": int, "date": date,
          "scores": ["1","0",...], "total": "9",
          "theory_total": int,
          "images": [...], "answers": [...],
        }

    Парсинг 1:1 с ``ClassSummaryPanel._refresh_data``: те же индексы
    столбцов в legacy-строке (``data[0]`` — variant, ``data[2]`` — дата,
    ``data[3]`` — class, ``data[4..6]`` — фамилия/имя/отчество,
    ``data[7..16]`` — изображения, ``data[17..26]`` — ответы,
    ``data[27..36]`` — баллы по 10 заданиям, ``data[37]`` — сумма,
    ``data[38..47]`` — время по заданиям, ``data[48]`` — оценка,
    ``data[50]`` — теория). Используем ``iter_records`` + SQL-фильтр,
    чтобы не читать всю таблицу: тот же путь, что в ``time_check.py``
    (этап 1.7).
    """
    if test_history_repo is None:
        return []

    out: list[dict] = []
    try:
        records = test_history_repo.iter_records(
            db_path,
            klass=selected_class,
            date_from=start_d.isoformat(),
            date_to=end_d.isoformat(),
        )
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] class_summary load error: {exc}")
        return []

    for rec in records:
        try:
            rec_date = datetime.strptime(rec.get("test_date", ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        tasks = rec.get("tasks") or {}
        scores: list[str] = []
        images: list[str] = []
        answers: list[str] = []
        for i in range(1, 11):
            slot = tasks.get(str(i)) or tasks.get(i) or {}
            if not isinstance(slot, dict):
                slot = {}
            scores.append(str(slot.get("is_solved", "0") or "0"))
            images.append(str(slot.get("image", "") or ""))
            answers.append(str(slot.get("answer", "-") or "-"))
        out.append(
            {
                "variant": str(rec.get("id", "")),
                "fio": f"{rec.get('lname', '')} {rec.get('fname', '')} {rec.get('och', '')}".strip(),
                "grade": int(rec.get("grade", 0) or 0),
                "date": rec_date,
                "scores": scores,
                "total": str(rec.get("total_score", 0) or 0),
                "theory_total": int(rec.get("theory_total", 0) or 0),
                "images": images,
                "answers": answers,
            }
        )

    out.sort(key=lambda x: (x["fio"], x["date"]))
    return out


# ----------------------------------------------------------------- table view

def _build_table_view(page: ft.Page, rows: list[dict], db_path: str) -> ft.Control:
    """Собирает таблицу + горизонтальный скролл + чанковый рендер.

    Архитектурно повторяет ``time_check._build_table_view`` (этап 1.7.1),
    только с другим набором колонок и подсветкой ``score == 0``.
    """
    total_width = float(sum(_COL_WIDTHS))

    header_row = ft.Row(
        [_hdr_cell(h, _COL_WIDTHS[i]) for i, h in enumerate(_HEADERS)],
        spacing=0,
        vertical_alignment=ft.CrossAxisAlignment.START,
        width=total_width,
    )

    body = ft.ListView(
        controls=[],
        spacing=0,
        expand=True,
        item_extent=28,
        cache_extent=200,
    )

    more_btn = ft.OutlinedButton(
        content=ft.Text(
            "Показать ещё",
            color=Theme.PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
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
        bg_row = (
            Theme.HIGHLIGHT_ERROR_BG if has_zero else (Theme.BG_PANEL if idx % 2 == 0 else Theme.BG_HOVER)
        )
        cells: list[ft.Control] = [
            _txt_cell(str(idx), bg_row, _COL_WIDTHS[0]),
            _txt_cell(rec["variant"], bg_row, _COL_WIDTHS[1]),
            _txt_cell(rec["fio"], bg_row, _COL_WIDTHS[2], align=ft.TextAlign.LEFT),
            _txt_cell(str(rec["grade"]), bg_row, _COL_WIDTHS[3]),
            _txt_cell(rec["date"].strftime("%Y-%m-%d"), bg_row, _COL_WIDTHS[4]),
        ]
        for i in range(10):
            score = rec["scores"][i]
            cell_w = _COL_WIDTHS[5 + i]
            if score == "0":
                cells.append(_hl_cell(score, Theme.HIGHLIGHT_ERROR_CELL, Theme.TEXT_PRIMARY, cell_w))
            else:
                cells.append(_txt_cell(score, bg_row, cell_w))
        cells.append(_txt_cell(str(rec["total"]), bg_row, _COL_WIDTHS[15], bold=True))
        cells.append(_txt_cell(str(rec["theory_total"]), bg_row, _COL_WIDTHS[16]))

        return ft.Container(
            content=ft.Row(
                cells,
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                width=total_width,
            ),
            bgcolor=bg_row,
            height=28,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            width=total_width,
            on_click=lambda _e, r=rec: _open_student_detail(page, r, db_path),
            ink=True,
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
            print(f"[fapp] class_summary 'more' update skipped: {exc}")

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
        height=420,
        expand=False,
    )


# ----------------------------------------------------------- task sums chart

def _build_task_sums_chart(rows: list[dict]) -> ft.Control:
    """Горизонтальная гистограмма «Сумма баллов по заданиям» — нативный
    ``flet_charts.BarChart`` (без matplotlib).
    """
    sums = [0] * 10
    for r in rows:
        for i in range(10):
            try:
                sums[i] += int(r["scores"][i])
            except (ValueError, IndexError):
                pass

    max_y = max(sums + [1])

    bars = [
        fc.BarChartGroup(
            x=i,
            rods=[
                fc.BarChartRod(
                    from_y=0,
                    to_y=sums[i],
                    width=22,
                    color=Theme.PRIMARY,
                    border_radius=2,
                    tooltip=f"Зад.{i + 1}: {sums[i]}",
                )
            ],
        )
        for i in range(10)
    ]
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
        max_y=max_y * 1.15,
        min_y=0,
        height=200,
        expand=False,
    )
    return ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Сумма баллов по заданиям",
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


# ----------------------------------------------------------------- detail dlg

def _open_student_detail(page: ft.Page, rec: dict, db_path: str) -> None:
    """Диалог: для каждого задания — мини-картинка + ответ + балл.

    Мини-копия легаси-окна ``_on_tree_double_click``: 10 секций
    «Задание N» в скроллируемой колонке. Изображения берём прямо из
    файловой системы (``ft.Image(src=...)``) — Flet умеет читать
    локальные пути.
    """
    base_dir = state.filepath
    sections: list[ft.Control] = []
    for i in range(10):
        img_name = rec["images"][i]
        score = rec["scores"][i]
        ans = rec["answers"][i]
        path = os.path.join(base_dir, str(i + 1), img_name) if img_name else ""
        ans_color = Theme.SUCCESS if score == "1" else Theme.DANGER

        section_children: list[ft.Control] = [
            ft.Text(
                f"Задание {i + 1}",
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
            )
        ]
        if path and os.path.exists(path):
            section_children.append(
                ft.Image(
                    src=path,
                    height=240,
                    fit=ft.BoxFit.CONTAIN,
                )
            )
        else:
            section_children.append(
                ft.Text(
                    "(изображение недоступно)",
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_MUTED,
                )
            )
        section_children.append(
            ft.Text(
                f"Ответ: {ans} · Балл: {score}",
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.BOLD,
                color=ans_color,
            )
        )
        sections.append(
            ft.Container(
                content=ft.Column(section_children, spacing=4, tight=True),
                padding=ft.padding.all(8),
                bgcolor=Theme.BG_SUBTLE,
                border_radius=6,
            )
        )

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(
            f"{rec['fio']} · Вариант {rec['variant']} · Оценка {rec['grade']} · Теория {rec['theory_total']}",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        ),
        content=ft.Container(
            content=ft.Column(sections, spacing=10, scroll=ft.ScrollMode.AUTO),
            width=720,
            height=560,
        ),
        actions=[
            ft.TextButton(
                content=ft.Text("Закрыть", color=Theme.PRIMARY),
                on_click=lambda _e: close_dialog(page, dlg),
            )
        ],
    )
    dlg.on_dismiss = lambda _e: close_dialog(page, dlg)
    open_dialog(page, dlg)


# ----------------------------------------------------------------- journal

def _open_journal_dialog(
    *,
    page: ft.Page,
    db_path: str,
    rows: Iterable[dict],
    selected_class: str,
    start_d: date,
    end_d: date,
) -> None:
    """Журнал класса: ФИО × даты → выставленные оценки + средняя."""

    if not selected_class:
        show_snackbar(page, "Сначала выберите класс.", bgcolor=Theme.WARNING)
        return
    if not rows:
        show_snackbar(page, "Сначала нажмите «Обновить».", bgcolor=Theme.WARNING)
        return

    # Список всех учеников класса (даже без оценок) — из таблицы students.
    journal: dict[str, dict[date, list[int]]] = {}
    if read_students_from_db is not None:
        try:
            for s in read_students_from_db(db_path):
                if (s.get("klass") or "").strip() == selected_class:
                    fio = f"{s['lname']} {s['fname']} {s['och']}".strip()
                    journal.setdefault(fio, {})
        except Exception as exc:  # pragma: no cover — best-effort
            print(f"[fapp] journal students load error: {exc}")

    for r in rows:
        if not (start_d <= r["date"] <= end_d):
            continue
        journal.setdefault(r["fio"], {}).setdefault(r["date"], []).append(int(r["grade"]))

    if not journal:
        show_snackbar(page, "Нет данных для журнала.", bgcolor=Theme.WARNING)
        return

    # Все даты в диапазоне.
    all_dates: list[date] = []
    cur = start_d
    while cur <= end_d:
        all_dates.append(cur)
        cur += timedelta(days=1)

    # День недели урока — из легаси (8 класс — четверг, 9 класс — вторник).
    lesson_dow: int | None = None
    if "8" in selected_class:
        lesson_dow = 3  # четверг (datetime.weekday: понедельник=0)
    elif "9" in selected_class:
        lesson_dow = 1  # вторник

    col_w_fio = 240.0
    col_w_avg = 60.0
    col_w_date = 56.0

    def _hdr(text: str, width: float, *, accent: bool = False) -> ft.Control:
        return ft.Container(
            content=ft.Text(
                text,
                size=Theme.SIZE_SMALL,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_ON_PRIMARY,
                text_align=ft.TextAlign.CENTER,
            ),
            width=width,
            height=32,
            bgcolor=Theme.PRIMARY_PRESSED if accent else Theme.PRIMARY,
            alignment=ft.Alignment.CENTER,
        )

    header_cells: list[ft.Control] = [_hdr("ФИО", col_w_fio)]
    for d in all_dates:
        is_lesson = lesson_dow is not None and d.weekday() == lesson_dow
        text = d.strftime("%d.%m") + (" *" if is_lesson else "")
        header_cells.append(_hdr(text, col_w_date, accent=is_lesson))
    header_cells.append(_hdr("Ср.", col_w_avg))
    total_w = col_w_fio + col_w_date * len(all_dates) + col_w_avg
    header_row = ft.Row(header_cells, spacing=0, width=total_w)

    body_rows: list[ft.Control] = []
    sorted_students = sorted(journal.keys())
    for idx, student in enumerate(sorted_students):
        student_grades = journal[student]
        bg = Theme.BG_PANEL if idx % 2 == 0 else Theme.HIGHLIGHT_ALT_ROW
        cells: list[ft.Control] = [
            ft.Container(
                content=ft.Text(
                    student,
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_PRIMARY,
                    no_wrap=False,
                ),
                width=col_w_fio,
                bgcolor=bg,
                padding=ft.padding.symmetric(horizontal=6, vertical=4),
            )
        ]
        sum_grades = 0
        n_grades = 0
        for d in all_dates:
            grades = student_grades.get(d, [])
            text = ", ".join(str(g) for g in grades) if grades else ""
            cells.append(
                ft.Container(
                    content=ft.Text(
                        text,
                        size=Theme.SIZE_SMALL,
                        color=Theme.TEXT_PRIMARY,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    width=col_w_date,
                    bgcolor=bg,
                    padding=ft.padding.symmetric(horizontal=2, vertical=4),
                )
            )
            for g in grades:
                try:
                    sum_grades += int(g)
                    n_grades += 1
                except Exception:
                    pass
        avg_text = f"{sum_grades / n_grades:.2f}" if n_grades else "-"
        is_few = n_grades < 2
        cells.append(
            ft.Container(
                content=ft.Text(
                    avg_text,
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.BOLD,
                    text_align=ft.TextAlign.CENTER,
                ),
                width=col_w_avg,
                bgcolor=Theme.HIGHLIGHT_FEW_BG if is_few else bg,
                padding=ft.padding.symmetric(horizontal=2, vertical=4),
            )
        )
        body_rows.append(
            ft.Container(
                content=ft.Row(cells, spacing=0, width=total_w),
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            )
        )

    body_column = ft.Column(
        [header_row] + body_rows,
        spacing=0,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )

    h_scroll = ft.Row(
        [body_column],
        scroll=ft.ScrollMode.AUTO,
        vertical_alignment=ft.CrossAxisAlignment.START,
        expand=True,
    )

    period_label = f"{start_d.strftime('%d.%m')} — {end_d.strftime('%d.%m')}"
    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(
            f"Журнал: {selected_class} ({period_label})",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        ),
        content=ft.Container(
            content=h_scroll,
            width=1100,
            height=600,
        ),
        actions=[
            ft.TextButton(
                content=ft.Text("Закрыть", color=Theme.PRIMARY),
                on_click=lambda _e: close_dialog(page, dlg),
            )
        ],
    )
    dlg.on_dismiss = lambda _e: close_dialog(page, dlg)
    open_dialog(page, dlg)


# ----------------------------------------------------------------- CSV

def _export_csv(page: ft.Page, rows: list[dict]) -> None:
    """Записывает текущую выборку в CSV (utf-8-sig, для Excel).

    Используем стандартный диалог сохранения через ``ft.FilePicker``.
    Если рендер ``FilePicker`` ещё не подцеплен к странице — добавляем
    его на лету.
    """
    if not rows:
        show_snackbar(page, "Сначала загрузите данные.", bgcolor=Theme.WARNING)
        return

    def _save_path(path: str | None) -> None:
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path = path + ".csv"
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(_HEADERS)
                for idx, r in enumerate(rows, 1):
                    row = [
                        idx,
                        r["variant"],
                        r["fio"],
                        r["grade"],
                        r["date"].strftime("%Y-%m-%d"),
                    ] + r["scores"] + [r["total"], r["theory_total"]]
                    w.writerow(row)
            show_snackbar(page, f"Сохранено: {path}", bgcolor=Theme.SUCCESS)
        except Exception as exc:  # pragma: no cover — best-effort
            show_snackbar(page, f"Ошибка записи CSV: {exc}", bgcolor=Theme.DANGER)

    import threading

    def _pick_and_save() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            path = filedialog.asksaveasfilename(
                title="Сохранить таблицу как CSV",
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
                initialfile="class_summary.csv",
            )
            root.destroy()
            _save_path(path or None)
        except Exception as exc:
            show_snackbar(page, f"Ошибка диалога сохранения: {exc}", bgcolor=Theme.DANGER)

    threading.Thread(target=_pick_and_save, daemon=True).start()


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
