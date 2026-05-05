"""«Проверка времени» — Flet-порт ``app.editors.time_check.TimeCheckWindow``.

Таблица решений учеников выбранного класса за указанный период с
выделением заданий, решённых **быстрее** заданного порога:

* **Зелёный фон** — задание решено быстро и верно (подозрительно).
* **Розовый фон** — задание решено быстро и неверно.
* Без выделения — обычные ячейки.

Чтение источника совпадает с легаси-окном:
``test_history_repo.read_legacy_lines`` → формат ``|``-разделённых строк
с фиксированной разметкой колонок.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from typing import Optional

import flet as ft

from fapp.services import db as db_helpers
from fapp.state import state
from fapp.theme import Theme

try:
    from app.core import test_history_repo  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    test_history_repo = None  # type: ignore[assignment]


# Ширины колонок таблицы (повторяет старый widths из time_check.py)
_COL_WIDTHS = [40, 90, 240, 60, 90] + [50] * 10 + [90, 60, 60]
_HEADERS = (
    ["№", "Вариант", "Фамилия Имя", "Оценка", "Дата"]
    + [str(i) for i in range(1, 11)]
    + ["Общее время", "Сумма", "Теория"]
)

# Цветовая раскраска ячеек заданий
_BG_FAST_WRONG = "#E6B0AA"  # быстро + неверно
_BG_FAST_RIGHT = Theme.DANGER  # быстро + верно (подозрительно)
_FG_FAST = "#FFFFFF"


def build_time_check_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-вариант панели «Проверка времени»."""

    if not state.filepath or test_history_repo is None:
        return _placeholder("Не задан рабочий каталог (set.txt) или модуль test_history_repo недоступен.")

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    classes = db_helpers.load_class_list(state.filepath) or []
    today = date.today()
    month_ago = today - timedelta(days=30)

    class_dropdown = ft.Dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[ft.DropdownOption(key=c, text=c) for c in classes]
        or [ft.DropdownOption(key="", text="Нет данных")],
        width=120,
        text_size=Theme.SIZE_NORMAL,
    )
    start_field = ft.TextField(
        label="С", value=month_ago.isoformat(),
        width=140, text_size=Theme.SIZE_NORMAL, hint_text="YYYY-MM-DD",
    )
    end_field = ft.TextField(
        label="ПО", value=today.isoformat(),
        width=140, text_size=Theme.SIZE_NORMAL, hint_text="YYYY-MM-DD",
    )
    threshold_field = ft.TextField(
        label="Порог (мин)", value="1.0",
        width=120, text_size=Theme.SIZE_NORMAL,
    )

    legend = ft.Row(
        [
            _legend_box(_BG_FAST_RIGHT, _FG_FAST, "быстро верно"),
            _legend_box(_BG_FAST_WRONG, "#000000", "быстро неверно"),
        ],
        spacing=18,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    result_holder = ft.Column(
        [_placeholder("Заполните фильтры и нажмите «Показать таблицу».")],
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=8,
    )

    def show(_e: ft.ControlEvent) -> None:
        sel_class = (class_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_result(result_holder, _placeholder("Не выбран класс."))
            return
        try:
            start_d = datetime.strptime(start_field.value or "", "%Y-%m-%d").date()
            end_d = datetime.strptime(end_field.value or "", "%Y-%m-%d").date()
            threshold = float(threshold_field.value or "1.0")
        except ValueError:
            _set_result(
                result_holder,
                _placeholder("Проверьте формат даты (YYYY-MM-DD) и числовой порог."),
            )
            return

        rows = _load_rows(db_path, sel_class, start_d, end_d)
        if not rows:
            _set_result(
                result_holder,
                _placeholder(f"Нет записей для класса {sel_class} в выбранный период."),
            )
            return

        table = _build_table(rows, threshold)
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
        # Двунаправленный скролл для широкой таблицы (10+ колонок).
        scroll_row = ft.Row(
            [table],
            scroll=ft.ScrollMode.AUTO,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )
        _set_result(result_holder, header, scroll_row)

    show_btn = ft.FilledButton(
        content=ft.Text("Показать таблицу"),
        on_click=show,
        style=ft.ButtonStyle(bgcolor=Theme.SUCCESS, color=Theme.TEXT_ON_PRIMARY),
    )

    filter_bar = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [class_dropdown, start_field, end_field, threshold_field, show_btn],
                    spacing=12,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                legend,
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


def _legend_box(bg: str, fg: str, text: str) -> ft.Control:
    return ft.Row(
        [
            ft.Container(width=14, height=14, bgcolor=bg, border_radius=2),
            ft.Text(text, size=Theme.SIZE_SMALL, color=fg if fg == "#000000" else Theme.TEXT_PRIMARY),
        ],
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Text(text, size=Theme.SIZE_LARGE, color=Theme.TEXT_MUTED),
        bgcolor=Theme.BG_PANEL,
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(40),
    )


def _set_result(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    holder.update()


def _load_rows(
    db_path: str,
    selected_class: str,
    start_d: date,
    end_d: date,
) -> list[dict]:
    """Возвращает уже отфильтрованные/распарсенные строки из ``test_history``.

    Структура каждого элемента совпадает с тем, что в старом UI
    рисовалось в Treeview:

    ::

        {
          "variant": ..., "fio": ..., "grade": ..., "date": ...,
          "tasks": [(value_str, value_float, is_wrong), ...],
          "total_score": ..., "theory": ...,
        }
    """
    out: list[dict] = []
    try:
        lines = test_history_repo.read_legacy_lines(db_path)
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] time_check load error: {exc}")
        return []
    lines.sort(key=lambda x: x.split("|")[4] if len(x.split("|")) > 4 else "")

    for line in lines:
        data = line.strip().split("|")
        if len(data) < 50 or data[0].startswith("#"):
            continue
        if data[3].strip() != selected_class:
            continue
        try:
            rec_date = datetime.strptime(data[2].strip(), "%Y-%m-%d").date()
        except Exception:
            continue
        if not (start_d <= rec_date <= end_d):
            continue

        tasks: list[tuple[str, float, bool]] = []
        for i in range(10):
            time_field = data[38 + i]
            val_str = time_field.split("-")[-1] if "-" in time_field else "0"
            try:
                val_float = float(val_str)
            except Exception:
                val_float = 0.0
            is_wrong = data[27 + i].strip() != "1"
            tasks.append((val_str, val_float, is_wrong))

        out.append(
            {
                "variant": data[0].strip(),
                "fio": f"{data[4]} {data[5]}".strip(),
                "grade": data[48],
                "date": data[2],
                "tasks": tasks,
                "total_score": data[37],
                "theory": data[50] if len(data) > 50 else "0",
            }
        )
    return out


def _build_table(rows: list[dict], threshold: float) -> ft.Control:
    """Рисует основную таблицу — собственный grid через ``Container``ы."""

    cells_per_row: list[list[ft.Control]] = []

    # Шапка
    header_row = [
        _cell(text=h, bg=Theme.PRIMARY, fg=Theme.TEXT_ON_PRIMARY, width=_COL_WIDTHS[i], bold=True)
        for i, h in enumerate(_HEADERS)
    ]
    cells_per_row.append(header_row)

    # Данные
    for idx, rec in enumerate(rows, start=1):
        bg_row = Theme.BG_PANEL if idx % 2 == 0 else Theme.BG_HOVER

        line_cells: list[ft.Control] = []
        for col_idx, txt in enumerate([str(idx), rec["variant"], rec["fio"], rec["grade"], rec["date"]]):
            line_cells.append(_cell(text=str(txt), bg=bg_row, fg=Theme.TEXT_PRIMARY, width=_COL_WIDTHS[col_idx]))

        total_time_sum = 0.0
        for i in range(10):
            val_str, val_float, is_wrong = rec["tasks"][i]
            is_too_fast = (val_float < threshold) and (val_float > 0)

            if is_wrong and is_too_fast:
                cell_bg, cell_fg, bold = _BG_FAST_WRONG, "#000000", True
            elif is_too_fast:  # быстро + верно
                cell_bg, cell_fg, bold = _BG_FAST_RIGHT, _FG_FAST, True
            else:
                cell_bg, cell_fg, bold = bg_row, Theme.TEXT_PRIMARY, False

            if not is_wrong:
                total_time_sum += val_float

            line_cells.append(_cell(text=val_str, bg=cell_bg, fg=cell_fg, width=_COL_WIDTHS[5 + i], bold=bold))

        line_cells.append(
            _cell(
                text=f"{total_time_sum:.2f}",
                bg=bg_row,
                fg=Theme.TEXT_PRIMARY,
                width=_COL_WIDTHS[15],
                bold=True,
            )
        )
        line_cells.append(_cell(text=str(rec["total_score"]), bg=bg_row, fg=Theme.TEXT_PRIMARY, width=_COL_WIDTHS[16]))
        line_cells.append(_cell(text=str(rec["theory"]), bg=bg_row, fg=Theme.TEXT_PRIMARY, width=_COL_WIDTHS[17]))

        cells_per_row.append(line_cells)

    return ft.Column(
        [
            ft.Row(line, spacing=0, vertical_alignment=ft.CrossAxisAlignment.STRETCH)
            for line in cells_per_row
        ],
        spacing=0,
        tight=True,
    )


def _cell(
    *,
    text: str,
    bg: str,
    fg: str,
    width: float,
    bold: bool = False,
) -> ft.Control:
    return ft.Container(
        content=ft.Text(
            text,
            size=Theme.SIZE_SMALL,
            color=fg,
            weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL,
            text_align=ft.TextAlign.CENTER,
            no_wrap=True,
        ),
        width=width,
        height=28,
        bgcolor=bg,
        alignment=ft.Alignment.CENTER,
        border=ft.border.all(1, Theme.DIVIDER),
        padding=ft.padding.symmetric(horizontal=4, vertical=2),
    )
