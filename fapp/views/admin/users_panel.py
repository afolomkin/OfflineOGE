"""Панель «Пользователи» админ-окна (Flet-аналог ``StudentsEditorWindow``).

Из tk-версии (`app/editors/students_editor.py`) перенесено:

* загрузка из таблицы ``students`` через ``read_students_from_db``;
* редактируемая таблица: 6 столбцов (Класс, Фамилия, Имя, Отчество,
  Средний балл, Уровень) + read-only ID + столбец «Удалить»;
* фильтр по классу — клиентский, без перезаписи источника;
* диалог «Добавить запись» (5 полей: Класс/Фамилия/Имя/Отчество/Средний
  балл);
* атомарное сохранение в БД: ``UPDATE`` для существующих ``id``,
  ``INSERT`` для новых, ``DELETE`` для отсутствующих;
* «Сбросить изменения» — перечитать данные из БД, отбросив правки;
* «Пересчитать ср. балл» — UI-нейтральный аналог ``Utils.pere_stat``:
  по ``test_history`` считаем сумму/количество баллов на ученика и
  пишем средний обратно в ``students.avg``. Перед расчётом просим
  сохраниться, чтобы не потерять локальные правки.

Поля, которые умеет редактировать tk-версия: те же. Поле ``skills`` мы
не показываем (как и в оригинале) — оно служебное и заполняется
``SkillLabeler``.
"""
from __future__ import annotations

import os
import sqlite3

import flet as ft

from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar


# Ширины колонок DataTable. Подобраны так, чтобы на 1024 пикселях
# (минимум, на котором живёт остальной fapp) умещались все 8 столбцов
# без горизонтального скролла.
_COL_WIDTHS = {
    "klass": 90,
    "lname": 160,
    "fname": 140,
    "och": 160,
    "avg": 100,
    "level": 90,
}


def _safe_update(control: ft.Control) -> None:
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin.users] update skipped: {exc}")


def _parse_float(value: str, default: float = 0.0) -> float:
    try:
        return float(str(value).replace(",", ".").strip() or default)
    except (TypeError, ValueError):
        return default


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(str(value).strip() or default)
    except (TypeError, ValueError):
        return default


def _recompute_avg_in_db(db_path: str) -> tuple[int, int]:
    """UI-нейтральный аналог ``Utils.pere_stat``.

    Перебирает строки ``test_history`` и считает на каждого ученика
    среднее по полю «Оценка» (индекс 48 — десятичная оценка 2..5).
    Возвращает ``(updated, total_students)`` — сколько средних баллов
    обновили и сколько всего учеников было найдено.

    Никаких ``messagebox`` — все сообщения наверху бросает вызывающий код
    через ``show_snackbar``.
    """
    students = read_students_from_db(db_path)
    if not students:
        return (0, 0)

    student_index: dict[str, dict] = {
        f"{s['klass']} {s['lname']} {s['fname']} {s['och']}": s for s in students
    }
    sums: dict[str, dict[str, float]] = {
        key: {"sum": 0.0, "count": 0} for key in student_index
    }

    try:
        statistic_data = test_history_repo.read_legacy_lines(db_path)
    except Exception as exc:
        print(f"[fapp.admin.users] read_legacy_lines failed: {exc}")
        statistic_data = []

    for stat_line in statistic_data:
        fields = stat_line.strip().split("|")
        if len(fields) < 49:
            continue
        student_key = (
            f"{fields[3].strip()} {fields[4].strip()} "
            f"{fields[5].strip()} {fields[6].strip()}"
        )
        if student_key not in sums:
            continue
        try:
            mark = float(fields[48])
        except (TypeError, ValueError):
            continue
        sums[student_key]["sum"] += mark
        sums[student_key]["count"] += 1

    updated = 0
    try:
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            for key, totals in sums.items():
                avg_mark = (
                    round(totals["sum"] / totals["count"], 2)
                    if totals["count"] > 0
                    else 3.0
                )
                cur.execute(
                    "UPDATE students SET avg = ? WHERE id = ?",
                    (avg_mark, student_index[key]["id"]),
                )
                updated += cur.rowcount
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        print(f"[fapp.admin.users] avg update failed: {exc}")
    return (updated, len(student_index))


def build_users_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-панель «Пользователи»."""
    db_path = os.path.join(state.filepath or "", "database.db")

    # Источник правды: список словарей. У новых записей ``id`` = None,
    # у удалённых добавляется ключ ``_deleted=True`` (мы их прячем,
    # но помним, чтобы при сохранении выкинуть из таблицы students).
    state_holder: dict[str, object] = {
        "rows": [],  # list[dict] — все строки (включая удалённые с _deleted)
        "edited": False,
        "filter_klass": "",
    }

    # ---------------------------------------------------------------- header
    title_text = ft.Text(
        "Пользователи",
        size=Theme.SIZE_XLARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )
    counter_text = ft.Text(
        "",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_TERTIARY,
    )

    # ---------------------------------------------------------------- toolbar
    add_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.PERSON, size=18),
                ft.Text(
                    "Добавить запись",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
    )
    save_btn = ft.ElevatedButton(
        content=ft.Row(
            [
                ft.Icon(icons.SAVE, color=Theme.TEXT_ON_PRIMARY, size=18),
                ft.Text(
                    "Сохранить изменения",
                    color=Theme.TEXT_ON_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            bgcolor=Theme.SUCCESS,
            color=Theme.TEXT_ON_PRIMARY,
        ),
        disabled=True,
    )
    reset_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.REFRESH, size=18),
                ft.Text(
                    "Сбросить изменения",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        disabled=True,
    )
    recalc_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.AUTO_FIX_NORMAL, size=18),
                ft.Text(
                    "Пересчитать ср. балл",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
    )

    action_bar = ft.Container(
        content=ft.Row(
            [add_btn, save_btn, reset_btn, ft.Container(expand=True), recalc_btn],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_PANEL,
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    # ---------------------------------------------------------------- filter
    klass_filter = ft.TextField(
        label="Фильтр по классу",
        text_size=Theme.SIZE_NORMAL,
        dense=True,
        width=220,
        color=Theme.TEXT_PRIMARY,
    )

    def _on_filter_change(_e: ft.ControlEvent) -> None:
        state_holder["filter_klass"] = (klass_filter.value or "").strip().lower()
        _refresh_table()

    klass_filter.on_change = _on_filter_change

    filter_bar = ft.Container(
        content=ft.Row(
            [
                ft.Text(
                    "Фильтр:",
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.W_500,
                    color=Theme.TEXT_SECONDARY,
                ),
                klass_filter,
                ft.Container(expand=True),
                counter_text,
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_PANEL,
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    # ---------------------------------------------------------------- table
    data_table = ft.DataTable(
        columns=[
            ft.DataColumn(
                ft.Text("Класс", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("Фамилия", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("Имя", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("Отчество", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("Ср. балл", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("Уровень", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("ID", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
            ft.DataColumn(
                ft.Text("", size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD)
            ),
        ],
        rows=[],
        column_spacing=8,
        heading_row_height=32,
        data_row_min_height=44,
        data_row_max_height=52,
        horizontal_lines=ft.BorderSide(0.5, Theme.DIVIDER),
        vertical_lines=ft.BorderSide(0.5, Theme.DIVIDER),
        divider_thickness=0.5,
    )
    table_container = ft.Container(
        content=ft.Column(
            [data_table],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=6,
        padding=ft.padding.all(2),
        expand=True,
    )

    # ---------------------------------------------------------------- helpers
    def _mark_dirty() -> None:
        state_holder["edited"] = True
        save_btn.disabled = False
        reset_btn.disabled = False
        _safe_update(save_btn)
        _safe_update(reset_btn)

    def _make_cell_field(row: dict, key: str, *, width: float, numeric: bool = False) -> ft.TextField:
        """``ft.TextField`` для ячейки таблицы.

        Значения держим в исходном dict — на ``on_change`` пишем туда же,
        чтобы не плодить параллельный массив. Для числовых полей мы
        ничего не валидируем по ходу набора (как и в tk-версии): валидация
        лежит на ``_on_save``.
        """
        tf = ft.TextField(
            value=str(row.get(key, "") if row.get(key) is not None else ""),
            text_size=Theme.SIZE_SMALL,
            dense=True,
            width=width,
            content_padding=ft.padding.symmetric(horizontal=6, vertical=2),
            color=Theme.TEXT_PRIMARY,
            border=ft.InputBorder.UNDERLINE,
            keyboard_type=(
                ft.KeyboardType.NUMBER if numeric else ft.KeyboardType.TEXT
            ),
        )

        def _on_change(e: ft.ControlEvent) -> None:
            row[key] = e.control.value or ""
            _mark_dirty()

        tf.on_change = _on_change
        return tf

    def _make_delete_button(row: dict) -> ft.Control:
        def _on_click(_e: ft.ControlEvent) -> None:
            row["_deleted"] = True
            _mark_dirty()
            _refresh_table()

        return ft.IconButton(
            icon=icons.DELETE_OUTLINE,
            icon_color=Theme.DANGER,
            icon_size=18,
            tooltip="Удалить запись",
            on_click=_on_click,
        )

    def _refresh_table() -> None:
        rows_src = state_holder["rows"]
        if not isinstance(rows_src, list):
            rows_src = []
        filter_klass = str(state_holder.get("filter_klass") or "").strip().lower()

        table_rows: list[ft.DataRow] = []
        visible_count = 0
        for row in rows_src:
            if row.get("_deleted"):
                continue
            klass = str(row.get("klass", "") or "")
            if filter_klass and filter_klass not in klass.lower():
                continue
            visible_count += 1
            cells = [
                ft.DataCell(
                    _make_cell_field(row, "klass", width=_COL_WIDTHS["klass"])
                ),
                ft.DataCell(
                    _make_cell_field(row, "lname", width=_COL_WIDTHS["lname"])
                ),
                ft.DataCell(
                    _make_cell_field(row, "fname", width=_COL_WIDTHS["fname"])
                ),
                ft.DataCell(
                    _make_cell_field(row, "och", width=_COL_WIDTHS["och"])
                ),
                ft.DataCell(
                    _make_cell_field(
                        row, "avg", width=_COL_WIDTHS["avg"], numeric=True
                    )
                ),
                ft.DataCell(
                    _make_cell_field(
                        row, "level", width=_COL_WIDTHS["level"], numeric=True
                    )
                ),
                ft.DataCell(
                    ft.Text(
                        str(row.get("id") or "—"),
                        size=Theme.SIZE_SMALL,
                        color=(
                            Theme.TEXT_TERTIARY if row.get("id") else Theme.SUCCESS
                        ),
                    )
                ),
                ft.DataCell(_make_delete_button(row)),
            ]
            table_rows.append(ft.DataRow(cells=cells))
        data_table.rows = table_rows
        # Количество скрытых через фильтр (для счётчика).
        total_alive = sum(1 for r in rows_src if not r.get("_deleted"))
        if filter_klass:
            counter_text.value = (
                f"Показано: {visible_count} из {total_alive}"
                f" (фильтр: «{filter_klass}»)"
            )
        else:
            counter_text.value = f"Всего записей: {total_alive}"
        _safe_update(data_table)
        _safe_update(counter_text)

    def _load_from_db() -> None:
        try:
            students = read_students_from_db(db_path)
        except Exception as exc:
            print(f"[fapp.admin.users] read_students_from_db failed: {exc}")
            students = []
        # Делаем копии: каждая строка — отдельный mutable dict.
        state_holder["rows"] = [
            {
                "klass": s["klass"],
                "lname": s["lname"],
                "fname": s["fname"],
                "och": s["och"],
                "avg": str(s["avg"]),
                "level": str(s["level"]),
                "id": s["id"],
            }
            for s in students
        ]
        state_holder["edited"] = False
        save_btn.disabled = True
        reset_btn.disabled = True
        _safe_update(save_btn)
        _safe_update(reset_btn)

    # ---------------------------------------------------------------- save
    def _on_save(_e: ft.ControlEvent) -> None:
        rows = state_holder["rows"]
        if not isinstance(rows, list):
            return
        if not os.path.exists(db_path):
            show_snackbar(
                page,
                f"БД не найдена: {db_path}",
                bgcolor=Theme.DANGER,
            )
            return
        try:
            conn = sqlite3.connect(db_path)
            try:
                cur = conn.cursor()
                existing_ids = {
                    int(r[0]) for r in cur.execute("SELECT id FROM students").fetchall()
                }
                seen_ids: set[int] = set()
                for row in rows:
                    if row.get("_deleted"):
                        continue
                    klass = str(row.get("klass", "") or "").strip()
                    lname = str(row.get("lname", "") or "").strip()
                    fname = str(row.get("fname", "") or "").strip()
                    och = str(row.get("och", "") or "").strip()
                    avg = _parse_float(str(row.get("avg", 0)), 0.0)
                    level = _parse_int(str(row.get("level", 0)), 0)
                    raw_id = row.get("id")
                    if raw_id is None or str(raw_id).strip() == "":
                        cur.execute(
                            "INSERT INTO students "
                            "(klass, lname, fname, och, avg, level, skills) "
                            "VALUES (?, ?, ?, ?, ?, ?, '{}')",
                            (klass, lname, fname, och, avg, level),
                        )
                        new_id = int(cur.lastrowid or 0)
                        if new_id:
                            row["id"] = new_id
                            seen_ids.add(new_id)
                    else:
                        sid = int(raw_id)
                        seen_ids.add(sid)
                        if sid in existing_ids:
                            cur.execute(
                                "UPDATE students "
                                "SET klass=?, lname=?, fname=?, och=?, avg=?, level=? "
                                "WHERE id=?",
                                (klass, lname, fname, och, avg, level, sid),
                            )
                        else:
                            cur.execute(
                                "INSERT INTO students "
                                "(id, klass, lname, fname, och, avg, level, skills) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, '{}')",
                                (sid, klass, lname, fname, och, avg, level),
                            )
                # Удаляем то, чего больше нет в локальной таблице
                # (включая помеченные _deleted — у них id остаётся в Python,
                # но в seen_ids мы их не положили).
                removed_ids = existing_ids - seen_ids
                for sid in removed_ids:
                    cur.execute("DELETE FROM students WHERE id=?", (sid,))
                conn.commit()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            show_snackbar(
                page,
                f"Не удалось сохранить: {exc}",
                bgcolor=Theme.DANGER,
            )
            return

        # Чистим _deleted-маркеры и приводим состояние в порядок.
        state_holder["rows"] = [r for r in rows if not r.get("_deleted")]
        state_holder["edited"] = False
        save_btn.disabled = True
        reset_btn.disabled = True
        _safe_update(save_btn)
        _safe_update(reset_btn)
        _refresh_table()
        show_snackbar(
            page,
            "Данные учеников сохранены в database.db",
            bgcolor=Theme.SUCCESS,
        )

    # ---------------------------------------------------------------- reset
    def _on_reset(_e: ft.ControlEvent) -> None:
        _load_from_db()
        _refresh_table()
        show_snackbar(page, "Изменения отменены", bgcolor=Theme.PRIMARY)

    # ---------------------------------------------------------------- recalc
    def _on_recalc(_e: ft.ControlEvent) -> None:
        if state_holder.get("edited"):
            show_snackbar(
                page,
                "Сначала сохраните или отмените изменения",
                bgcolor=Theme.WARNING,
            )
            return
        if not os.path.exists(db_path):
            show_snackbar(
                page,
                f"БД не найдена: {db_path}",
                bgcolor=Theme.DANGER,
            )
            return
        try:
            updated, total = _recompute_avg_in_db(db_path)
        except Exception as exc:
            show_snackbar(
                page,
                f"Не удалось пересчитать средний балл: {exc}",
                bgcolor=Theme.DANGER,
            )
            return
        _load_from_db()
        _refresh_table()
        show_snackbar(
            page,
            f"Средний балл пересчитан: {updated}/{total} учеников",
            bgcolor=Theme.SUCCESS,
        )

    # ---------------------------------------------------------------- add
    def _show_add_dialog(_e: ft.ControlEvent) -> None:
        klass_inp = ft.TextField(label="Класс", text_size=Theme.SIZE_NORMAL, width=320)
        lname_inp = ft.TextField(label="Фамилия", text_size=Theme.SIZE_NORMAL, width=320)
        fname_inp = ft.TextField(label="Имя", text_size=Theme.SIZE_NORMAL, width=320)
        och_inp = ft.TextField(label="Отчество", text_size=Theme.SIZE_NORMAL, width=320)
        avg_inp = ft.TextField(
            label="Средний балл",
            text_size=Theme.SIZE_NORMAL,
            width=320,
            keyboard_type=ft.KeyboardType.NUMBER,
        )
        error_text = ft.Text("", color=Theme.DANGER, size=Theme.SIZE_SMALL)

        dialog: ft.AlertDialog | None = None

        def _do_add(_evt: ft.ControlEvent | None = None) -> None:
            klass = (klass_inp.value or "").strip()
            lname = (lname_inp.value or "").strip()
            fname = (fname_inp.value or "").strip()
            och = (och_inp.value or "").strip()
            avg = (avg_inp.value or "").strip()
            if not all([klass, lname, fname, och, avg]):
                error_text.value = "Все поля должны быть заполнены"
                _safe_update(error_text)
                return
            new_row: dict = {
                "klass": klass,
                "lname": lname,
                "fname": fname,
                "och": och,
                "avg": avg,
                "level": "0",
                "id": None,  # появится после save
            }
            rows = state_holder["rows"]
            if isinstance(rows, list):
                rows.append(new_row)
            assert dialog is not None
            close_dialog(page, dialog)
            _mark_dirty()
            _refresh_table()

        def _do_cancel(_evt: ft.ControlEvent) -> None:
            assert dialog is not None
            close_dialog(page, dialog)

        avg_inp.on_submit = _do_add

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                "Добавить нового ученика",
                size=Theme.SIZE_LARGE,
                weight=ft.FontWeight.BOLD,
            ),
            content=ft.Container(
                content=ft.Column(
                    [klass_inp, lname_inp, fname_inp, och_inp, avg_inp, error_text],
                    spacing=10,
                    tight=True,
                ),
                width=360,
            ),
            actions=[
                ft.OutlinedButton(
                    content=ft.Text(
                        "Отмена",
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    on_click=_do_cancel,
                ),
                ft.ElevatedButton(
                    content=ft.Text(
                        "Добавить",
                        color=Theme.TEXT_ON_PRIMARY,
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    style=ft.ButtonStyle(
                        bgcolor=Theme.PRIMARY,
                        color=Theme.TEXT_ON_PRIMARY,
                    ),
                    on_click=_do_add,
                ),
            ],
        )
        open_dialog(page, dialog)

    add_btn.on_click = _show_add_dialog
    save_btn.on_click = _on_save
    reset_btn.on_click = _on_reset
    recalc_btn.on_click = _on_recalc

    # ---------------------------------------------------------------- layout
    _load_from_db()
    _refresh_table()

    body = ft.Column(
        [
            ft.Container(
                content=ft.Column(
                    [title_text],
                    spacing=2,
                    tight=True,
                ),
                padding=ft.padding.symmetric(horizontal=12, vertical=8),
                bgcolor=Theme.BG_PANEL,
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
            ),
            action_bar,
            filter_bar,
            ft.Container(
                content=table_container,
                padding=ft.padding.symmetric(horizontal=8, vertical=4),
                expand=True,
            ),
        ],
        spacing=0,
        expand=True,
    )

    return ft.Container(content=body, expand=True, bgcolor=Theme.BG_BASE)
