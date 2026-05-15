from __future__ import annotations

import os
import sqlite3

import flet as ft

from app.core.tasks_repository import list_tasks, format_tasks_text, replace_tasks_from_text
from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar

ROW_HEIGHT = 44
_TASKS_CACHE_KEY = "_admin_tasks_with_ids_cache"
_INITIAL_ROWS = 100


def _safe_update(control: ft.Control) -> None:
    try:
        control.page
    except Exception:
        return
    try:
        control.update()
    except Exception as exc:
        print(f"[fapp.admin.task_list] update skipped: {exc}")


def _load_tasks_with_ids(filepath: str) -> list[dict]:
    cached = state.extra.get(_TASKS_CACHE_KEY)
    if isinstance(cached, dict) and cached.get("filepath") == filepath:
        tasks = cached.get("tasks")
        if isinstance(tasks, list):
            return tasks
    tasks = list_tasks(filepath)
    if not tasks:
        return tasks
    db_path = os.path.join(filepath, "database.db")
    conn = sqlite3.connect(db_path)
    try:
        id_rows = conn.execute("SELECT id, image_path FROM tasks ORDER BY id").fetchall()
    finally:
        conn.close()
    id_map = {row[1]: row[0] for row in id_rows}
    for t in tasks:
        t["id"] = id_map.get(t["image_path"], 0)
    state.extra[_TASKS_CACHE_KEY] = {"filepath": filepath, "tasks": tasks}
    return tasks


def _invalidate_tasks_cache() -> None:
    state.extra.pop(_TASKS_CACHE_KEY, None)


def _show_image_preview(page: ft.Page, image_path: str) -> None:
    full = os.path.join(state.filepath, image_path)
    if not os.path.isfile(full):
        show_snackbar(page, f"Файл не найден: {full}", bgcolor=Theme.DANGER)
        return
    dialog = ft.AlertDialog(
        modal=True,
        shape=ft.RoundedRectangleBorder(radius=14),
        bgcolor=Theme.BG_PANEL,
        title=ft.Row(
            [
                ft.Icon(icons.IMAGE, size=22, color=Theme.PRIMARY),
                ft.Text(image_path, size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            content=ft.Image(src=full, fit=ft.BoxFit.CONTAIN),
            width=700, height=500,
            bgcolor=Theme.BG_CARD, border_radius=8,
        ),
        actions=[
            ft.FilledButton(
                content=ft.Text("Закрыть", color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, shape=ft.RoundedRectangleBorder(radius=8)),
                on_click=lambda _e: close_dialog(page, dialog),
            )
        ],
    )
    dialog.on_dismiss = lambda _e: close_dialog(page, dialog)
    open_dialog(page, dialog)


def _open_text_editor(page: ft.Page, on_saved) -> None:
    try:
        text = format_tasks_text(state.filepath)
    except Exception as exc:
        show_snackbar(page, f"Не удалось загрузить текст: {exc}", bgcolor=Theme.DANGER)
        return
    editor = ft.TextField(
        value=text,
        multiline=True,
        min_lines=20,
        max_lines=40,
        text_size=Theme.SIZE_SMALL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        border_radius=8,
        text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_SMALL),
    )
    dialog = ft.AlertDialog(
        modal=True,
        shape=ft.RoundedRectangleBorder(radius=14),
        bgcolor=Theme.BG_PANEL,
        title=ft.Row(
            [
                ft.Icon(icons.EDIT_NOTE, size=22, color=Theme.PRIMARY),
                ft.Text("Редактор таблицы tasks", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                ft.Container(expand=True),
                ft.Text(f"Строк: {len(text.splitlines())}", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text("Формат: image_path answer level reference_level (по одной строке на задание)",
                            size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                    ft.Container(height=6),
                    editor,
                ],
                spacing=0, tight=True,
            ),
            width=760, height=520,
            padding=ft.padding.only(top=4),
        ),
    )

    def _save_text_editor() -> None:
        new_text = editor.value or ""
        try:
            replace_tasks_from_text(state.filepath, new_text)
        except Exception as exc:
            show_snackbar(page, f"Ошибка сохранения: {exc}", bgcolor=Theme.DANGER)
            return
        _invalidate_tasks_cache()
        close_dialog(page, dialog)
        show_snackbar(page, "Таблица tasks сохранена", bgcolor=Theme.SUCCESS)
        on_saved()

    dialog.actions = [
        ft.OutlinedButton(
            content=ft.Text("Отмена", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY),
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8), side=ft.BorderSide(1, Theme.BORDER_STRONG)),
            on_click=lambda _e: close_dialog(page, dialog),
        ),
        ft.FilledButton(
            content=ft.Text("Сохранить изменения", color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, shape=ft.RoundedRectangleBorder(radius=8)),
            on_click=lambda _e: _save_text_editor(),
        ),
    ]
    dialog.on_dismiss = lambda _e: close_dialog(page, dialog)
    open_dialog(page, dialog)


def build_task_list(page: ft.Page) -> ft.Control:
    if not state.filepath:
        return ft.Container(
            content=ft.Column(
                [
                    ft.Icon(icons.ASSIGNMENT, size=48, color=Theme.TEXT_MUTED),
                    ft.Text("Список заданий", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                    ft.Text("Сначала выберите рабочий каталог.", size=Theme.SIZE_NORMAL, color=Theme.TEXT_MUTED),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
                expand=True,
            ),
            expand=True,
            bgcolor=Theme.BG_PANEL,
        )

    all_tasks = _load_tasks_with_ids(state.filepath)
    filter_num: str = "__all__"

    title = ft.Text("Список заданий", size=28, weight=ft.FontWeight.W_700, color=Theme.TEXT_PRIMARY)
    counter = ft.Text(f"Всего заданий: {len(all_tasks)}", size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY)

    filter_dd = ft.Dropdown(
        label="Номер задания",
        value=filter_num,
        options=[ft.DropdownOption(key="__all__", text="Все")]
        + [ft.DropdownOption(key=str(i), text=str(i)) for i in range(1, 11)],
        width=170,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        label_style=ft.TextStyle(color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL),
        text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
    )

    def _filtered() -> list[dict]:
        if filter_num == "__all__":
            return list(all_tasks)
        prefix = f"{filter_num}/"
        return [t for t in all_tasks if t["image_path"].startswith(prefix)]

    list_view = ft.ListView(controls=[], expand=True, spacing=0, padding=0, item_extent=ROW_HEIGHT)
    empty_state = ft.Container(
        content=ft.Column(
            [
                ft.Icon(icons.SEARCH, size=48, color=Theme.TEXT_MUTED),
                ft.Text("Задания не найдены", size=Theme.SIZE_LARGE, weight=ft.FontWeight.W_600, color=Theme.TEXT_SECONDARY),
                ft.Text("Измените фильтр номера задания.", size=Theme.SIZE_NORMAL, color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8, tight=True,
        ),
        alignment=ft.Alignment.CENTER,
        expand=True, visible=False, padding=ft.padding.all(40),
    )

    def _cell(text: str, width: int, *, color: str = Theme.TEXT_PRIMARY, weight: ft.FontWeight | None = None) -> ft.Container:
        return ft.Container(
            content=ft.Text(text, size=Theme.SIZE_NORMAL, color=color, weight=weight,
                          no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
            width=width, padding=ft.padding.symmetric(horizontal=10, vertical=6),
            alignment=ft.Alignment.CENTER_LEFT,
        )

    def _header(label: str, width: int) -> ft.Container:
        return ft.Container(
            content=ft.Text(label.upper(), size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY,
                          weight=ft.FontWeight.BOLD, no_wrap=True),
            width=width, padding=ft.padding.symmetric(horizontal=10, vertical=8),
            alignment=ft.Alignment.CENTER_LEFT,
        )

    header_row = ft.Container(
        content=ft.Row(
            [_header("ID", 60), _header("Путь к файлу", 340), _header("Ответ", 180), _header("Уровень", 80), _header("Эталон", 80)],
            spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    def _hover_row(e: ft.ControlEvent, c: ft.Container) -> None:
        hovering = isinstance(e.data, str) and e.data.strip().lower() == "true" if isinstance(e.data, str) else bool(e.data)
        c.bgcolor = Theme.BG_HOVER if hovering else Theme.BG_PANEL
        _safe_update(c)

    def _row_for(task: dict) -> ft.Control:
        level = task["level"]
        ref_level = task["reference_level"]
        level_color = Theme.DANGER if level != ref_level else Theme.TEXT_SECONDARY
        row = ft.Container(
            content=ft.Row(
                [_cell(str(task["id"]), 60, color=Theme.TEXT_TERTIARY, weight=ft.FontWeight.W_500),
                 _cell(task["image_path"], 340),
                 _cell(task["answer"], 180, weight=ft.FontWeight.W_500),
                 _cell(str(level), 80, color=level_color),
                 _cell(str(ref_level), 80, color=Theme.TEXT_MUTED)],
                spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            height=ROW_HEIGHT, bgcolor=Theme.BG_PANEL,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            on_click=lambda _e, fp=task["image_path"]: _show_image_preview(page, fp),
            ink=True,
        )
        row.on_hover = lambda e, c=row: _hover_row(e, c)
        return row

    def _render_tasks(tasks: list[dict], *, reload: bool) -> None:
        nonlocal all_tasks
        all_tasks = tasks
        visible = _filtered()
        list_view.controls = [_row_for(task) for task in visible[:_INITIAL_ROWS]]
        shown = len(visible)
        total = len(all_tasks)
        rendered = len(list_view.controls)
        if filter_num == "__all__":
            counter.value = f"Всего заданий: {total} · показано: {rendered}"
        else:
            counter.value = f"Задание №{filter_num}: показано {rendered} из {shown} (всего {total})"
        empty_state.visible = shown == 0
        list_view.visible = shown > 0
        if reload:
            _safe_update(counter)
            _safe_update(list_view)
            _safe_update(empty_state)

    def _refresh() -> None:
        _invalidate_tasks_cache()
        _render_tasks(_load_tasks_with_ids(state.filepath), reload=True)

    def _on_filter(e: ft.ControlEvent) -> None:
        nonlocal filter_num
        filter_num = e.control.value or "__all__"
        _render_tasks(all_tasks, reload=True)

    filter_dd.on_change = _on_filter
    filter_dd.on_select = _on_filter

    refresh_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(icons.REFRESH, size=18), ft.Text("Обновить", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL)], spacing=6, tight=True),
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10), side=ft.BorderSide(1, Theme.BORDER_STRONG), color=Theme.TEXT_SECONDARY, overlay_color=Theme.BG_HOVER),
        on_click=lambda _e: _refresh(),
    )
    editor_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(icons.EDIT_NOTE, size=18), ft.Text("Текстовый редактор", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL)], spacing=6, tight=True),
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10), side=ft.BorderSide(1, Theme.BORDER_STRONG), color=Theme.TEXT_SECONDARY, overlay_color=Theme.BG_HOVER),
        on_click=lambda _e: _open_text_editor(page, _refresh),
    )

    table_card = ft.Container(
        content=ft.Column([header_row, list_view, empty_state], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=14,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        expand=True,
    )

    body = ft.Column(
        [
            ft.Container(
                content=ft.Row(
                    [ft.Column([title, counter], tight=True, expand=True), editor_btn, filter_dd, refresh_btn],
                    spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.padding.only(left=24, right=24, top=24, bottom=18),
            ),
            ft.Container(content=table_card, padding=ft.padding.symmetric(horizontal=22), expand=True),
            ft.Container(height=22),
        ],
        spacing=0, expand=True,
    )

    _render_tasks(all_tasks, reload=False)
    return ft.Container(content=body, expand=True, bgcolor=Theme.BG_BASE)
