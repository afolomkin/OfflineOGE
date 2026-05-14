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

import flet as ft

from fapp.services import db as db_helpers
from fapp.state import state
from fapp.theme import Theme
from fapp.views.stats._form import (
    empty_option,
    styled_dropdown,
    styled_option,
    styled_textfield,
    success_button,
)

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
_BG_FAST_WRONG = Theme.HIGHLIGHT_ERROR_CELL  # быстро + неверно
_BG_FAST_RIGHT = Theme.DANGER  # быстро + верно (подозрительно)
_FG_FAST = Theme.TEXT_ON_PRIMARY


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

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=120,
    )
    start_field = styled_textfield(
        label="С", value=month_ago.isoformat(),
        width=140, hint_text="YYYY-MM-DD",
    )
    end_field = styled_textfield(
        label="ПО", value=today.isoformat(),
        width=140, hint_text="YYYY-MM-DD",
    )
    threshold_field = styled_textfield(
        label="Порог (мин)", value="1.0",
        width=120,
    )

    legend = ft.Row(
        [
            _legend_box(_BG_FAST_RIGHT, "быстро верно"),
            _legend_box(_BG_FAST_WRONG, "быстро неверно"),
        ],
        spacing=18,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    # Не вешаем scroll=AUTO на этот Column — внутри лежит свой вертикальный
    # ListView для таблицы. Два scroll=AUTO вложенных виджета в Flet дают баг
    # с unbounded constraints — виджеты не рендерятся.
    result_holder = ft.Column(
        [_placeholder("Заполните фильтры и нажмите «Показать таблицу».")],
        expand=True,
        spacing=8,
    )

    def show(_e: ft.ControlEvent) -> None:
        # Этап 1.7.1: каждый клик строит таблицу с нуля. Никаких
        # фоновых таймеров/scroll-handler'ов от предыдущей итерации
        # не остаётся — обработчик «Показать ещё» живёт на новых
        # объектах внутри ``_build_table_view``, старые объекты
        # отсоединяются вместе с подменой ``result_holder.controls``.
        try:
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
            table_view = _build_table_view(rows, threshold)
            _set_result(result_holder, header, table_view)
        except Exception as exc:  # pragma: no cover — defensive
            # Любые неожиданные ошибки показываем пользователю
            # текстом, чтобы не подвешивать остальную навигацию.
            print(f"[fapp] time_check show error: {exc}")
            _set_result(
                result_holder,
                _placeholder(f"Ошибка построения таблицы: {exc}"),
            )

    show_btn = success_button("Показать таблицу", show)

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


def _legend_box(bg: str, text: str) -> ft.Control:
    return ft.Row(
        [
            ft.Container(width=14, height=14, bgcolor=bg, border_radius=2),
            ft.Text(text, size=Theme.SIZE_SMALL, color=Theme.TEXT_PRIMARY),
        ],
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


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
    """Безопасно подменяет содержимое ``result_holder``.

    Этап 1.7.1: оборачиваем ``update()`` в try/except. Если
    пользователь увёл фокус с панели «Проверка времени» прямо во
    время операции, ``holder`` может быть уже отсоединён от страницы
    и Flet бросит assert. В прошлой ревизии такие исключения вешали
    UI намертво, потому что прилетали из обработчика клика и
    «съедали» весь event loop.
    """
    holder.controls = list(controls)
    try:
        holder.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp] time_check _set_result update skipped: {exc}")


def _load_rows(
    db_path: str,
    selected_class: str,
    start_d: date,
    end_d: date,
) -> list[dict]:
    """Возвращает уже отфильтрованные/распарсенные строки из ``test_history``.

    Этап 1.7 (оптимизация): фильтрация по классу и диапазону дат уехала
    в SQL (см. ``iter_records(..., klass=, date_from=, date_to=)``) —
    раньше мы тянули весь ``test_history`` через ``read_legacy_lines``,
    форматировали каждую запись в 52-полевую строку, а потом фильтровали
    в Python. На 25 000 записях это занимало ~1.5 с; SQL-фильтр + одна
    последующая итерация — ~0.2 с.

    Структура каждого элемента совпадает с тем, что в старом UI
    рисовалось в Treeview::

        {
          "variant": ..., "fio": ..., "grade": ..., "date": ...,
          "tasks": [(value_str, value_float, is_wrong), ...],
          "total_score": ..., "theory": ...,
        }
    """
    if test_history_repo is None:
        return []
    try:
        records = test_history_repo.iter_records(
            db_path,
            klass=selected_class,
            date_from=start_d.isoformat(),
            date_to=end_d.isoformat(),
        )
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] time_check load error: {exc}")
        return []

    out: list[dict] = []
    for rec in records:
        tasks_dict = rec.get("tasks") or {}
        tasks: list[tuple[str, float, bool]] = []
        for i in range(1, 11):
            slot = tasks_dict.get(str(i)) or tasks_dict.get(i) or {}
            if not isinstance(slot, dict):
                slot = {}
            t_raw = slot.get("time", "0") or "0"
            try:
                val_float = float(t_raw)
            except (TypeError, ValueError):
                val_float = 0.0
            val_str = str(t_raw)
            try:
                is_wrong = int(slot.get("is_solved", 0) or 0) != 1
            except (TypeError, ValueError):
                is_wrong = True
            tasks.append((val_str, val_float, is_wrong))

        out.append(
            {
                "variant": str(rec.get("id", "")),
                "fio": f"{rec.get('lname', '')} {rec.get('fname', '')}".strip(),
                "grade": str(rec.get("grade", 0) or 0),
                "date": rec.get("test_date", ""),
                "tasks": tasks,
                "total_score": str(rec.get("total_score", 0) or 0),
                "theory": str(rec.get("theory_total", 0) or 0),
            }
        )
    return out


# Этап 1.7.1: размеры чанков снижены, и докидывание привязано к
# **явной кнопке**, а не к ``ListView.on_scroll``. Причина — в Flet 0.84+
# scroll-события прилетают пачками, и при каждой пачке мы плодили
# `body.update()`. Этого было достаточно, чтобы:
# 1) нагрузить websocket / UI-цикл и подвесить навигацию;
# 2) на повторный клик по «Показать таблицу» (после смены класса)
#    наложиться поверх ещё не доехавших обновлений старого ListView,
#    из-за чего новая таблица не появлялась;
# 3) на слабых ноутбуках выгребать CPU вхолостую.
# Кнопка делает ту же дозагрузку, но строго по одному вызову на клик.
_INITIAL_CHUNK = 100
_NEXT_CHUNK = 200


def _build_table_view(rows: list[dict], threshold: float) -> ft.Control:
    """Рисует основную таблицу.

    Возвращает контейнер: «шапка → ``ListView`` со строками → футер с
    «Показать ещё» / счётчиком». Внешний горизонтальный скролл — один
    ``Row(scroll=AUTO)``; вертикальный — внутри ``ListView``.

    Архитектурные заметки:
    1. Ячейка-обычный текст — это голый ``ft.Text(width=, bgcolor=)``,
       без обёртки в ``ft.Container``. Один Text вместо «Container > Text»
       сокращает число виджетов на строку с 38 до 21 (~45 %).
    2. Подсветка «быстро/неверно» — единственный случай, когда нужен
       цветной прямоугольник на всю ячейку: для таких ставим
       ``ft.Container`` с ``bgcolor=...``.
    3. Большие выборки рендерятся чанками: первые ``_INITIAL_CHUNK``
       строк — синхронно, остальные докидываются **по клику** на
       футерной кнопке. Не используем ``on_scroll``: события из Flet
       приходят пачками, и каждая пачка вынуждает ``body.update()``,
       что подвешивало UI/навигацию (см. этап 1.7.1).
    """

    total_width = float(sum(_COL_WIDTHS))

    # Шапка — отдельный Row из плотных ячеек.
    header_row = ft.Row(
        [
            _hdr_cell(text=h, width=_COL_WIDTHS[i])
            for i, h in enumerate(_HEADERS)
        ],
        spacing=0,
        vertical_alignment=ft.CrossAxisAlignment.START,
        width=total_width,
    )

    body = ft.ListView(
        controls=[],
        spacing=0,
        expand=True,
        # ``item_extent=28`` фиксирует высоту каждой строки на стороне
        # Flutter — ``ListView`` пропускает per-item measure-pass и
        # рендерит только видимое окно. Огромный выигрыш CPU для
        # списков на 1000+ элементов на слабых ноутбуках. Совпадает с
        # ``height=28`` у каждого ``Container`` строки.
        item_extent=28,
        # ``cache_extent=200`` — буфер около видимой области, который
        # Flutter держит «горячим». 200 px ≈ 7 строк сверху и снизу.
        # Меньше — меньше памяти/CPU на инвалидацию при скролле.
        cache_extent=200,
    )

    # Футер с «Показать ещё». Содержимое заполняем после первого
    # чанка — там же сразу видно, сколько осталось.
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
    more_status = ft.Text(
        "",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_MUTED,
    )
    footer = ft.Container(
        content=ft.Row(
            [more_btn, more_status],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=8, vertical=8),
        alignment=ft.Alignment.CENTER_LEFT,
    )

    # Состояние «уже отрендерено столько-то».
    rendered = {"count": 0}

    def _build_row(idx: int, rec: dict) -> ft.Control:
        bg_row = Theme.BG_PANEL if idx % 2 == 0 else Theme.BG_HOVER
        cells: list[ft.Control] = [
            _txt_cell(str(idx), bg_row, _COL_WIDTHS[0]),
            _txt_cell(rec["variant"], bg_row, _COL_WIDTHS[1]),
            _txt_cell(rec["fio"], bg_row, _COL_WIDTHS[2], align=ft.TextAlign.LEFT),
            _txt_cell(rec["grade"], bg_row, _COL_WIDTHS[3]),
            _txt_cell(rec["date"], bg_row, _COL_WIDTHS[4]),
        ]

        total_time_sum = 0.0
        for i in range(10):
            val_str, val_float, is_wrong = rec["tasks"][i]
            is_too_fast = (val_float < threshold) and (val_float > 0)
            cell_w = _COL_WIDTHS[5 + i]

            if is_wrong and is_too_fast:
                cells.append(_hl_cell(val_str, _BG_FAST_WRONG, Theme.TEXT_PRIMARY, cell_w))
            elif is_too_fast:
                cells.append(_hl_cell(val_str, _BG_FAST_RIGHT, _FG_FAST, cell_w))
            else:
                cells.append(_txt_cell(val_str, bg_row, cell_w))

            if not is_wrong:
                total_time_sum += val_float

        cells.append(_txt_cell(f"{total_time_sum:.2f}", bg_row, _COL_WIDTHS[15], bold=True))
        cells.append(_txt_cell(str(rec["total_score"]), bg_row, _COL_WIDTHS[16]))
        cells.append(_txt_cell(str(rec["theory"]), bg_row, _COL_WIDTHS[17]))

        # Один контейнер на строку: общий фон чередующихся полос +
        # рамка снизу. Внутри Row из тонких Text-ячеек, выровненных
        # по вертикали (Text 11px в полосе 28px иначе прилипает к верху).
        return ft.Container(
            content=ft.Row(
                cells, spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                width=total_width,
            ),
            bgcolor=bg_row,
            height=28,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            width=total_width,
        )

    def _append_chunk(end_idx: int) -> None:
        """Добавляет в ``body`` строки [rendered..end_idx)."""
        start = rendered["count"]
        if start >= end_idx:
            return
        new_controls = [
            _build_row(i + 1, rows[i]) for i in range(start, end_idx)
        ]
        body.controls.extend(new_controls)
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
        # Каждый клик докидывает ровно один чанк. На вызывающей
        # стороне ничего не блокируем — рендер 200 строк ~0.1 с.
        try:
            _append_chunk(min(rendered["count"] + _NEXT_CHUNK, len(rows)))
            _refresh_footer()
            body.update()
            footer.update()
        except Exception as exc:  # pragma: no cover — defensive
            # Если контрол уже отсоединён (пользователь ушёл со
            # вкладки), ``update()`` бросит assert. Молча заглатываем,
            # чтобы не подвесить UI.
            print(f"[fapp] time_check 'more' update skipped: {exc}")

    more_btn.on_click = _on_more

    # Первый чанк — синхронно.
    _append_chunk(min(_INITIAL_CHUNK, len(rows)))
    _refresh_footer()

    table_column = ft.Column(
        [header_row, body],
        spacing=0,
        tight=False,
        expand=True,
        width=total_width,
    )

    # Внешний горизонтальный скролл. Сам ``body`` (ListView) занимает
    # всё доступное по вертикали; футер с «Показать ещё» лежит ниже
    # горизонтально-скроллируемой области, чтобы не уезжать вбок.
    h_scroll = ft.Row(
        [table_column],
        scroll=ft.ScrollMode.AUTO,
        vertical_alignment=ft.CrossAxisAlignment.START,
        expand=True,
    )

    return ft.Column(
        [h_scroll, footer],
        spacing=0,
        expand=True,
    )


def _txt_cell(
    text: str,
    bg: str,
    width: float,
    *,
    bold: bool = False,
    align: ft.TextAlign = ft.TextAlign.CENTER,
) -> ft.Control:
    """Лёгкая ячейка — без Container-обёртки.

    ``ft.Text`` сам поддерживает ``width`` и ``bgcolor`` (Flet 0.84+).
    Один виджет вместо двух — экономит ~50 % создания при рендере.
    """
    return ft.Text(
        text,
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_PRIMARY,
        weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL,
        text_align=align,
        no_wrap=True,
        width=width,
        # Сама "плашка" фона — общий ``Container`` строки. Здесь
        # ``bgcolor`` нужен только для текстового подложного цвета;
        # в практике он почти не виден из-за общего bg строки, но
        # оставляем для консистентности рендера.
        bgcolor=bg,
    )


def _hl_cell(text: str, bg: str, fg: str, width: float) -> ft.Control:
    """Подсвеченная ячейка («быстро + верно/неверно»). Заливка на всю
    ширину/высоту нужна обязательно, поэтому здесь ``Container``."""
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
    """Ячейка шапки таблицы (синий фон, белый bold-текст)."""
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
