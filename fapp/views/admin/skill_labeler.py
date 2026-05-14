"""Admin Flet panel: skill labeler — assign skills to task images."""
from __future__ import annotations

import os
import sqlite3
from typing import Any, Callable

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.admin import skills_common as ui


_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".bmp")
_WEIGHT_MAP = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
_PRIORITY_VALUES = ["низкий", "средний", "высокий"]
_DEFAULT_PRIORITY = "средний"
_ROW_HEIGHT = 40


def _db_path() -> str:
    return os.path.join(state.filepath, "database.db") if state.filepath else ""


def _task_id(task_type: str, filename: str) -> str:
    return f"{task_type}/{filename}"


def _weight_to_category(weight: float) -> str:
    if weight < 0.4:
        return "низкий"
    if weight < 0.7:
        return "средний"
    return "высокий"


def _category_to_weight(cat: str) -> float:
    return _WEIGHT_MAP.get(cat, 0.6)


def _list_task_images(task_type: str) -> tuple[str, list[str] | None, str | None]:
    base = state.filepath
    path = os.path.normpath(os.path.join(base, task_type))
    if not os.path.isdir(path):
        return path, None, f"Папка не найдена: {path}"
    try:
        entries = os.listdir(path)
    except OSError as exc:
        return path, None, f"Не удалось прочитать папку:\n{path}\n\n{exc}"
    images = sorted(f for f in entries if f.lower().endswith(_IMAGE_EXTENSIONS))
    return path, images, None


def _table_header() -> ft.Control:
    return ft.Container(
        content=ft.Row(
            [
                ui.header_cell("ID", 60),
                ui.header_cell("Название навыка", 400, expand=1),
                ui.header_cell("Приоритет", 130),
            ],
            spacing=0,
        ),
        height=40,
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )


def _skill_row(
    skill_id: int,
    skill_name: str,
    priority: str,
    selected: bool,
    on_click: Callable[[], None],
) -> ft.Container:
    bg = Theme.BG_ACTIVE if selected else Theme.BG_PANEL
    return ft.Container(
        content=ft.Row(
            [
                ui.body_cell(str(skill_id), 60),
                ui.body_cell(skill_name, 400, expand=1),
                ui.body_cell(priority, 130),
            ],
            spacing=0,
        ),
        height=_ROW_HEIGHT,
        bgcolor=bg,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
        on_click=lambda _e: on_click(),
        ink=True,
        data={"skill_id": skill_id, "selected": False},
    )


def build_skill_labeler_panel(page: ft.Page) -> ft.Control:
    db_path = _db_path()
    if not state.filepath or not os.path.exists(db_path):
        return ui.panel_shell(
            "Редактор навыков",
            "Назначение навыков заданиям",
            icon=icons.EDIT_NOTE,
            body=ui.placeholder("Сначала выберите рабочий каталог с database.db."),
        )

    def _close(d: ft.AlertDialog) -> None:
        close_dialog(page, d)

    # ---- state ----
    ctx: dict[str, Any] = {
        "current_type": "1",
        "current_file": None,
        "task_files": [],
        "file_index": -1,
        "unsaved": False,
        "selected_skill_id": None,
        "rows_data": [],
    }

    # ---- widget refs ----
    type_dd = ui.dropdown("Тип", width=90, value="1",
        options=[ui.option(str(i)) for i in range(1, 11)])
    file_dd = ui.dropdown("Файл", width=320)
    status_text = ft.Text("Нет файла", size=Theme.SIZE_SMALL, color=Theme.TEXT_MUTED)
    table_holder = ft.Container(expand=True)
    preview: ft.Container
    add_btn: ft.FilledButton
    delete_btn: ft.OutlinedButton
    manage_btn: ft.OutlinedButton

    # ---- helpers ----

    def _get_conn() -> sqlite3.Connection:
        return sqlite3.connect(db_path)

    def _load_task_files() -> None:
        task_type = ctx["current_type"]
        path, images, error = _list_task_images(task_type)
        ctx["task_files"] = images or []
        ctx["current_file"] = None
        ctx["file_index"] = -1
        file_dd.value = None
        file_dd.options = [ui.option(f) for f in ctx["task_files"]]
        if ctx["task_files"]:
            file_dd.value = ctx["task_files"][0]
            _on_file_select()
        else:
            _clear_preview(error or "Нет изображений в папке")
        status_text.value = f"Файлов: {len(ctx['task_files'])}"
        page.update()

    def _clear_preview(msg: str | None = None) -> None:
        preview.content = ft.Container(
            content=ft.Column(
                [
                    ft.Container(expand=True),
                    ft.Text(
                        msg or "Выберите задание",
                        color=Theme.TEXT_MUTED,
                        text_align=ft.TextAlign.CENTER,
                        size=Theme.SIZE_NORMAL,
                    ),
                    ft.Container(expand=True),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            alignment=ft.Alignment.CENTER,
            expand=True,
        )
        preview.bgcolor = Theme.BG_CARD
        preview.border = ft.border.all(1, Theme.BORDER)

    def _show_image(filename: str) -> None:
        path = os.path.join(state.filepath, ctx["current_type"], filename)
        if not os.path.isfile(path):
            _clear_preview("Файл не найден")
            return
        preview.content = ft.Image(
            src=path,
            fit=ft.BoxFit.CONTAIN,
            width=900,
            height=450,
        )
        preview.bgcolor = Theme.BG_CARD
        preview.border = ft.border.all(1, Theme.BORDER)

    def _load_task_skills() -> None:
        filename = ctx["current_file"]
        task_type = ctx["current_type"]
        if not filename:
            _render_table([])
            return
        tid = _task_id(task_type, filename)
        conn = _get_conn()
        try:
            rows = conn.execute(
                """
                SELECT s.skill_id, s.skill_name, ts.weight
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id = ?
                ORDER BY s.skill_name
                """,
                (tid,),
            ).fetchall()
        finally:
            conn.close()
        data = []
        for skill_id, skill_name, weight in rows:
            cat = _weight_to_category(weight)
            data.append({"skill_id": skill_id, "skill_name": skill_name, "priority": cat})
        _render_table(data)
        ctx["unsaved"] = False

    def _render_table(data: list[dict[str, Any]]) -> None:
        ctx["rows_data"] = data
        ctx["selected_skill_id"] = None
        controls: list[ft.Control] = [_table_header()]
        for row in data:
            sid = row["skill_id"]
            controls.append(
                _skill_row(
                    sid,
                    row["skill_name"],
                    row["priority"],
                    selected=False,
                    on_click=lambda sid=sid: _select_skill(sid),
                )
            )
        if not data:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Нет навыков для этого задания",
                        color=Theme.TEXT_MUTED,
                        text_align=ft.TextAlign.CENTER,
                        size=Theme.SIZE_NORMAL,
                    ),
                    padding=ft.padding.all(24),
                    alignment=ft.Alignment.CENTER,
                )
            )
        table_holder.content = ft.Container(
            content=ft.ListView(controls, spacing=0, padding=0, expand=True),
            border=ft.border.all(1, Theme.BORDER),
            border_radius=14,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            expand=True,
        )
        delete_btn.disabled = True
        _update_status()
        page.update()

    def _select_skill(skill_id: int) -> None:
        ctx["selected_skill_id"] = skill_id
        controls: list[ft.Control] = [_table_header()]
        for row in ctx["rows_data"]:
            sid = row["skill_id"]
            selected = sid == skill_id
            controls.append(
                _skill_row(
                    sid,
                    row["skill_name"],
                    row["priority"],
                    selected=selected,
                    on_click=lambda sid=sid: _select_skill(sid),
                )
            )
        if not ctx["rows_data"]:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Нет навыков для этого задания",
                        color=Theme.TEXT_MUTED,
                        text_align=ft.TextAlign.CENTER,
                        size=Theme.SIZE_NORMAL,
                    ),
                    padding=ft.padding.all(24),
                    alignment=ft.Alignment.CENTER,
                )
            )
        table_holder.content = ft.Container(
            content=ft.ListView(controls, spacing=0, padding=0, expand=True),
            border=ft.border.all(1, Theme.BORDER),
            border_radius=14,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            expand=True,
        )
        delete_btn.disabled = False
        page.update()

    def _on_file_select() -> None:
        if ctx["unsaved"]:
            _save(quiet=True)
        filename = file_dd.value
        if not filename:
            return
        ctx["current_file"] = filename
        try:
            ctx["file_index"] = ctx["task_files"].index(filename)
        except ValueError:
            ctx["file_index"] = -1
        _show_image(filename)
        _load_task_skills()
        auto_copy = ctx.get("auto_copy", False)
        if auto_copy and ctx["file_index"] > 0:
            _copy_from_prev(quiet=True)

    def _save(quiet: bool = False) -> None:
        filename = ctx["current_file"]
        task_type = ctx["current_type"]
        if not filename:
            return
        tid = _task_id(task_type, filename)
        conn = _get_conn()
        try:
            conn.execute("DELETE FROM task_skills WHERE task_id = ?", (tid,))
            for row in ctx["rows_data"]:
                weight = _category_to_weight(row["priority"])
                conn.execute(
                    "INSERT INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
                    (tid, row["skill_id"], weight),
                )
            conn.commit()
        finally:
            conn.close()
        ctx["unsaved"] = False
        if not quiet:
            show_snackbar(page, "Навыки сохранены", bgcolor=Theme.SUCCESS)
        _update_status()

    def _copy_from_prev(quiet: bool = False) -> None:
        filename = ctx["current_file"]
        task_type = ctx["current_type"]
        idx = ctx["file_index"]
        if not filename or idx <= 0:
            return
        prev_file = ctx["task_files"][idx - 1]
        prev_tid = _task_id(task_type, prev_file)
        conn = _get_conn()
        try:
            rows = conn.execute(
                """
                SELECT s.skill_id, s.skill_name, ts.weight
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id = ?
                ORDER BY s.skill_name
                """,
                (prev_tid,),
            ).fetchall()
        finally:
            conn.close()
        if not rows:
            if not quiet:
                show_snackbar(page, "У предыдущего файла нет навыков", bgcolor=Theme.WARNING)
            return
        data = []
        for skill_id, skill_name, weight in rows:
            cat = _weight_to_category(weight)
            data.append({"skill_id": skill_id, "skill_name": skill_name, "priority": cat})
        _render_table(data)
        ctx["unsaved"] = True
        if not quiet:
            show_snackbar(page, f"Скопировано из {prev_file}", bgcolor=Theme.SUCCESS)

    def _update_status() -> None:
        filename = ctx["current_file"]
        task_type = ctx["current_type"]
        total = len(ctx["task_files"])
        idx = ctx["file_index"] + 1
        count = len(ctx["rows_data"])
        if filename:
            status_text.value = (
                f"📁 {filename} | Файл {idx}/{total} | Навыков: {count}"
            )
        else:
            status_text.value = "Нет файла"
        if ctx["unsaved"]:
            status_text.value += " *"

    # ---- type dropdown handler ----
    def _on_type_change(_e: ft.ControlEvent | None = None) -> None:
        ctx["current_type"] = type_dd.value or "1"
        _load_task_files()

    type_dd.on_select = _on_type_change
    file_dd.on_select = lambda _e: _on_file_select()

    # ---- nav handlers ----
    def _prev_file() -> None:
        idx = ctx["file_index"]
        if idx > 0 and ctx["task_files"]:
            file_dd.value = ctx["task_files"][idx - 1]
            _on_file_select()

    def _next_file() -> None:
        idx = ctx["file_index"]
        files = ctx["task_files"]
        if 0 <= idx < len(files) - 1:
            file_dd.value = files[idx + 1]
            _on_file_select()

    prev_btn = ft.IconButton(
        icon=icons.ARROW_BACK,
        tooltip="Назад (Ctrl+Left)",
        on_click=lambda _e: _prev_file(),
        icon_size=22,
        style=ft.ButtonStyle(color=Theme.TEXT_SECONDARY),
    )
    next_btn = ft.IconButton(
        icon=icons.ARROW_FORWARD,
        tooltip="Вперёд (Ctrl+Right)",
        on_click=lambda _e: _next_file(),
        icon_size=22,
        style=ft.ButtonStyle(color=Theme.TEXT_SECONDARY),
    )

    # ---- save / copy handlers ----
    save_btn = ft.FilledTonalButton(
        content=ft.Row(
            [ft.Icon(icons.SAVE, size=18), ft.Text("Сохранить", weight=ft.FontWeight.W_600)],
            spacing=6,
        ),
        on_click=lambda _e: _save(quiet=False),
        style=ft.ButtonStyle(
            bgcolor=Theme.PRIMARY_LIGHT,
            color=Theme.PRIMARY,
            overlay_color=Theme.BG_HOVER,
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
    )

    copy_btn = ft.OutlinedButton(
        content=ft.Row(
            [ft.Icon(icons.REFRESH, size=18), ft.Text("Копировать с предыдущего", weight=ft.FontWeight.W_500)],
            spacing=6,
        ),
        on_click=lambda _e: _copy_from_prev(quiet=False),
        style=ft.ButtonStyle(
            color=Theme.TEXT_SECONDARY,
            side=ft.BorderSide(1, Theme.BORDER_STRONG),
            overlay_color=Theme.BG_HOVER,
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
    )

    auto_cb = ft.Checkbox(
        label="Автокопировать",
        value=False,
        on_change=lambda e: ctx.update({"auto_copy": e.control.value}),
        check_color=Theme.PRIMARY,
        label_style=ft.TextStyle(size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY),
    )

    # ---- toolbar ----
    toolbar = ft.Container(
        content=ft.Row(
            [
                ft.Icon(icons.EDIT_NOTE, size=22, color=Theme.PRIMARY),
                type_dd,
                file_dd,
                prev_btn,
                next_btn,
                ft.VerticalDivider(width=1, thickness=1, color=Theme.DIVIDER),
                save_btn,
                copy_btn,
                auto_cb,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            scroll=ft.ScrollMode.AUTO,
        ),
        padding=ft.padding.symmetric(horizontal=4, vertical=6),
    )

    # ---- image preview ----
    preview = ft.Container(
        content=ft.Column(
            [
                ft.Container(expand=True),
                ft.Text(
                    "Выберите задание",
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                    size=Theme.SIZE_NORMAL,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        height=450,
        bgcolor=Theme.BG_CARD,
        border_radius=12,
        border=ft.border.all(1, Theme.BORDER),
        expand=True,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        alignment=ft.Alignment.CENTER,
    )

    # ---- add / delete / manage skill buttons ----
    add_btn = ui.primary_button("Добавить навык", lambda _e: _open_add_dialog())
    delete_btn = ui.secondary_button("Удалить", lambda _e: _delete_selected())
    delete_btn.disabled = True
    manage_btn = ui.secondary_button("Справочник навыков", lambda _e: _open_manage_dialog())

    skill_controls = ft.Container(
        content=ft.Row(
            [
                ft.Text("Навыки задания", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY, expand=True),
                add_btn,
                delete_btn,
                manage_btn,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(vertical=8),
    )

    # ---- skills table ----
    _render_table([])

    # ---- dialogs ----

    def _open_add_dialog() -> None:
        if not ctx["current_file"]:
            show_snackbar(page, "Сначала выберите файл", bgcolor=Theme.WARNING)
            return
        task_type = ctx["current_type"]
        conn = _get_conn()
        try:
            all_skills = conn.execute(
                "SELECT skill_id, skill_name, priority FROM skills WHERE task_type = ? ORDER BY skill_name",
                (task_type,),
            ).fetchall()
        finally:
            conn.close()

        existing_ids = {row["skill_id"] for row in ctx["rows_data"]}
        checkboxes: dict[int, tuple[ft.Checkbox, ft.Dropdown, str]] = {}

        def _build_add_dialog_body() -> ft.Control:
            controls: list[ft.Control] = []
            if not all_skills:
                controls.append(
                    ft.Text("Нет навыков. Создайте новый.", color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER)
                )
            for skill_id, skill_name, priority in all_skills:
                cb = ft.Checkbox(label="", value=False, check_color=Theme.PRIMARY)
                prio_dd = ft.Dropdown(
                    value=priority or _DEFAULT_PRIORITY,
                    options=[ft.DropdownOption(key=p) for p in _PRIORITY_VALUES],
                    width=130,
                    text_size=Theme.SIZE_SMALL,
                    dense=True,
                )
                row = ft.Container(
                    content=ft.Row(
                        [
                            cb,
                            ft.Text(skill_name, size=Theme.SIZE_NORMAL, color=Theme.TEXT_PRIMARY, expand=True),
                            prio_dd,
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.padding.symmetric(vertical=3, horizontal=4),
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                )
                row.on_click = lambda _e, c=cb: c.__setattr__("value", not c.value) or page.update()
                controls.append(row)
                checkboxes[skill_id] = (cb, prio_dd, skill_name)
            return ft.Column(controls, spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)

        body = ft.Container(content=_build_add_dialog_body(), height=400, expand=True)

        def _select_all(val: bool) -> None:
            for cb, _, _ in checkboxes.values():
                cb.value = val
            page.update()

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Row(
                [
                    ft.Icon(icons.ADD, color=Theme.PRIMARY, size=22),
                    ft.Text("Добавить навыки", weight=ft.FontWeight.BOLD, size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY, expand=True),
                    ft.TextButton("Все", on_click=lambda _e: _select_all(True)),
                    ft.TextButton("Снять все", on_click=lambda _e: _select_all(False)),
                    ft.TextButton("+ Новый", on_click=lambda _e: _open_new_skill_dialog(dlg, task_type)),
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=body,
            actions=[
                ft.TextButton("Отмена", on_click=lambda _e: _close(dlg)),
                ft.FilledButton("Добавить", on_click=lambda _e: _do_add_skills(dlg, checkboxes, existing_ids)),
            ],
        )
        dlg.on_dismiss = lambda _e: _close(dlg)
        open_dialog(page, dlg)

    def _do_add_skills(
        dlg: ft.AlertDialog,
        checkboxes: dict[int, tuple[ft.Checkbox, ft.Dropdown, str]],
        existing: set[int],
    ) -> None:
        added = 0
        for skill_id, (cb, prio_dd, name) in checkboxes.items():
            if cb.value and skill_id not in existing:
                ctx["rows_data"].append({
                    "skill_id": skill_id,
                    "skill_name": name,
                    "priority": prio_dd.value or _DEFAULT_PRIORITY,
                })
                existing.add(skill_id)
                added += 1
        if added > 0:
            ctx["unsaved"] = True
            _render_table(ctx["rows_data"])
            show_snackbar(page, f"Добавлено: {added}", bgcolor=Theme.SUCCESS)
            dlg.open = False
            page.update()
        else:
            show_snackbar(page, "Ничего не добавлено", bgcolor=Theme.WARNING)

    def _open_new_skill_dialog(parent_dlg: ft.AlertDialog, task_type: str) -> None:
        name_field = ft.TextField(
            label="Название навыка",
            width=400,
            text_size=Theme.SIZE_NORMAL,
            border_radius=10,
            autofocus=True,
        )
        prio_dd = ft.Dropdown(
            label="Приоритет",
            value=_DEFAULT_PRIORITY,
            options=[ft.DropdownOption(key=p) for p in _PRIORITY_VALUES],
            width=200,
            text_size=Theme.SIZE_NORMAL,
        )

        def _submit() -> None:
            name = name_field.value.strip() if name_field.value else ""
            if not name:
                show_snackbar(page, "Введите название навыка", bgcolor=Theme.WARNING)
                return
            conn = _get_conn()
            try:
                existing = conn.execute(
                    "SELECT skill_id FROM skills WHERE task_type = ? AND skill_name = ?",
                    (task_type, name),
                ).fetchone()
                if existing:
                    show_snackbar(page, "Навык с таким названием уже существует", bgcolor=Theme.DANGER)
                    return
                conn.execute(
                    "INSERT INTO skills (task_type, skill_name, priority) VALUES (?, ?, ?)",
                    (task_type, name, prio_dd.value or _DEFAULT_PRIORITY),
                )
                conn.commit()
            finally:
                conn.close()
            new_dlg.open = False
            page.update()
            parent_dlg.open = False
            page.update()
            _open_add_dialog()
            show_snackbar(page, f"Навык «{name}» создан", bgcolor=Theme.SUCCESS)

        new_dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Row(
                [ft.Icon(icons.ADD, color=Theme.PRIMARY, size=22), ft.Text("Новый навык", weight=ft.FontWeight.BOLD, size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY)],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                content=ft.Column(
                    [name_field, ft.Container(height=8), prio_dd],
                    tight=True,
                    spacing=4,
                ),
                padding=ft.padding.all(4),
            ),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _e: _close(new_dlg)),
                ft.FilledButton("Создать", on_click=lambda _e: _submit()),
            ],
        )
        new_dlg.on_dismiss = lambda _e: _close(new_dlg)
        open_dialog(page, new_dlg)

    def _delete_selected() -> None:
        sid = ctx["selected_skill_id"]
        if sid is None:
            return
        if sid not in {row["skill_id"] for row in ctx["rows_data"]}:
            return

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Text("Подтверждение", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
            content=ft.Text("Удалить навык из задания? Навык останется в справочнике.", color=Theme.TEXT_SECONDARY),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _e: _close(dlg)),
                ft.FilledButton("Удалить", on_click=lambda _e: _do_delete(dlg), style=ft.ButtonStyle(bgcolor=Theme.DANGER, color=Theme.TEXT_ON_PRIMARY)),
            ],
        )

        def _do_delete(d: ft.AlertDialog) -> None:
            close_dialog(page, d)
            ctx["rows_data"] = [row for row in ctx["rows_data"] if row["skill_id"] != sid]
            ctx["unsaved"] = True
            _render_table(ctx["rows_data"])
            show_snackbar(page, "Навык удалён из задания", bgcolor=Theme.SUCCESS)

        dlg.on_dismiss = lambda _e: _close(dlg)
        open_dialog(page, dlg)

    def _open_manage_dialog() -> None:
        task_type = ctx["current_type"]
        conn = _get_conn()
        try:
            rows = conn.execute(
                """
                SELECT s.skill_id, s.skill_name, s.priority,
                    (SELECT COUNT(*) FROM task_skills ts WHERE ts.skill_id = s.skill_id)
                FROM skills s
                WHERE s.task_type = ?
                ORDER BY s.skill_name
                """,
                (task_type,),
            ).fetchall()
        finally:
            conn.close()

        manage_table = ft.Container(expand=True)
        selected_id: list[int | None] = [None]

        def _refresh_manage() -> None:
            conn2 = _get_conn()
            try:
                data = conn2.execute(
                    """
                    SELECT s.skill_id, s.skill_name, s.priority,
                        (SELECT COUNT(*) FROM task_skills ts WHERE ts.skill_id = s.skill_id)
                    FROM skills s
                    WHERE s.task_type = ?
                    ORDER BY s.skill_name
                    """,
                    (task_type,),
                ).fetchall()
            finally:
                conn2.close()
            selected_id[0] = None
            controls: list[ft.Control] = [
                ft.Container(
                    content=ft.Row(
                        [
                            ui.header_cell("ID", 60),
                            ui.header_cell("Название", 300, expand=1),
                            ui.header_cell("Приоритет", 120),
                            ui.header_cell("В заданиях", 100),
                        ],
                        spacing=0,
                    ),
                    height=40,
                    bgcolor=Theme.BG_SUBTLE,
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
                )
            ]
            for skill_id, sname, sprio, usage in data:
                controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ui.body_cell(str(skill_id), 60),
                                ui.body_cell(sname, 300, expand=1),
                                ui.body_cell(sprio or _DEFAULT_PRIORITY, 120),
                                ui.body_cell(str(usage), 100),
                            ],
                            spacing=0,
                        ),
                        height=_ROW_HEIGHT,
                        bgcolor=Theme.BG_ACTIVE if skill_id == selected_id[0] else Theme.BG_PANEL,
                        border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                        on_click=lambda _e, sid=skill_id: _select_manage_row(sid),
                        ink=True,
                    )
                )
            if not data:
                controls.append(
                    ft.Container(
                        content=ft.Text("Нет навыков", color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER, size=Theme.SIZE_NORMAL),
                        padding=ft.padding.all(24),
                        alignment=ft.Alignment.CENTER,
                    )
                )
            manage_table.content = ft.Container(
                content=ft.ListView(controls, spacing=0, padding=0),
                border=ft.border.all(1, Theme.BORDER),
                border_radius=14,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                expand=True,
            )
            page.update()

        def _select_manage_row(sid: int) -> None:
            selected_id[0] = sid
            _refresh_manage()

        def _edit_skill() -> None:
            sid = selected_id[0]
            if sid is None:
                show_snackbar(page, "Выберите навык", bgcolor=Theme.WARNING)
                return
            conn3 = _get_conn()
            try:
                row = conn3.execute(
                    "SELECT skill_name, priority FROM skills WHERE skill_id = ?", (sid,)
                ).fetchone()
            finally:
                conn3.close()
            if not row:
                return
            old_name, old_prio = row

            name_field = ft.TextField(
                label="Название навыка", value=old_name, width=400,
                text_size=Theme.SIZE_NORMAL, border_radius=10, autofocus=True,
            )
            prio_dd = ft.Dropdown(
                label="Приоритет", value=old_prio or _DEFAULT_PRIORITY,
                options=[ft.DropdownOption(key=p) for p in _PRIORITY_VALUES],
                width=200, text_size=Theme.SIZE_NORMAL,
            )

            def _do_edit() -> None:
                new_name = name_field.value.strip() if name_field.value else ""
                if not new_name:
                    show_snackbar(page, "Введите название", bgcolor=Theme.WARNING)
                    return
                conn4 = _get_conn()
                try:
                    dup = conn4.execute(
                        "SELECT skill_id FROM skills WHERE task_type = ? AND skill_name = ? AND skill_id != ?",
                        (task_type, new_name, sid),
                    ).fetchone()
                    if dup:
                        show_snackbar(page, "Навык с таким названием уже существует", bgcolor=Theme.DANGER)
                        return
                    conn4.execute(
                        "UPDATE skills SET skill_name = ?, priority = ? WHERE skill_id = ?",
                        (new_name, prio_dd.value or _DEFAULT_PRIORITY, sid),
                    )
                    conn4.commit()
                finally:
                    conn4.close()
                edit_dlg.open = False
                page.update()
                _refresh_manage()
                _load_task_skills()
                show_snackbar(page, "Навык обновлён", bgcolor=Theme.SUCCESS)

            edit_dlg = ft.AlertDialog(
                modal=True,
                bgcolor=Theme.BG_PANEL,
                shape=ft.RoundedRectangleBorder(radius=14),
                title=ft.Row(
                    [ft.Icon(icons.EDIT, color=Theme.PRIMARY, size=22), ft.Text("Изменить навык", weight=ft.FontWeight.BOLD, size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY)],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                content=ft.Container(
                    content=ft.Column([name_field, ft.Container(height=8), prio_dd], tight=True, spacing=4),
                    padding=ft.padding.all(4),
                ),
                actions=[
                    ft.TextButton("Отмена", on_click=lambda _e: _close(edit_dlg)),
                    ft.FilledButton("Сохранить", on_click=lambda _e: _do_edit()),
                ],
            )
            edit_dlg.on_dismiss = lambda _e: _close(edit_dlg)
            open_dialog(page, edit_dlg)

        def _delete_skill_from_ref() -> None:
            sid = selected_id[0]
            if sid is None:
                show_snackbar(page, "Выберите навык", bgcolor=Theme.WARNING)
                return

            dlg = ft.AlertDialog(
                modal=True,
                bgcolor=Theme.BG_PANEL,
                shape=ft.RoundedRectangleBorder(radius=14),
                title=ft.Text("Подтверждение", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                content=ft.Text("Удалить навык из справочника? Он будет отвязан от всех заданий.", color=Theme.TEXT_SECONDARY),
                actions=[
                    ft.TextButton("Отмена", on_click=lambda _e: _close(dlg)),
                    ft.FilledButton("Удалить", on_click=lambda _e: _do_delete(dlg), style=ft.ButtonStyle(bgcolor=Theme.DANGER, color=Theme.TEXT_ON_PRIMARY)),
                ],
            )

            def _do_delete(d: ft.AlertDialog) -> None:
                close_dialog(page, d)
                conn5 = _get_conn()
                try:
                    conn5.execute("DELETE FROM task_skills WHERE skill_id = ?", (sid,))
                    conn5.execute("DELETE FROM skills WHERE skill_id = ?", (sid,))
                    conn5.commit()
                finally:
                    conn5.close()
                _refresh_manage()
                _load_task_skills()
                show_snackbar(page, "Навык удалён", bgcolor=Theme.SUCCESS)

            open_dialog(page, dlg)

        def _create_skill_in_ref() -> None:
            name_field = ft.TextField(
                label="Название навыка", width=400,
                text_size=Theme.SIZE_NORMAL, border_radius=10, autofocus=True,
            )
            prio_dd = ft.Dropdown(
                label="Приоритет", value=_DEFAULT_PRIORITY,
                options=[ft.DropdownOption(key=p) for p in _PRIORITY_VALUES],
                width=200, text_size=Theme.SIZE_NORMAL,
            )

            def _do_create() -> None:
                nv = name_field.value.strip() if name_field.value else ""
                if not nv:
                    show_snackbar(page, "Введите название", bgcolor=Theme.WARNING)
                    return
                conn6 = _get_conn()
                try:
                    dup = conn6.execute(
                        "SELECT skill_id FROM skills WHERE task_type = ? AND skill_name = ?",
                        (task_type, nv),
                    ).fetchone()
                    if dup:
                        show_snackbar(page, "Уже существует", bgcolor=Theme.DANGER)
                        return
                    conn6.execute(
                        "INSERT INTO skills (task_type, skill_name, priority) VALUES (?, ?, ?)",
                        (task_type, nv, prio_dd.value or _DEFAULT_PRIORITY),
                    )
                    conn6.commit()
                finally:
                    conn6.close()
                create_dlg.open = False
                page.update()
                _refresh_manage()
                show_snackbar(page, f"Навык «{nv}» создан", bgcolor=Theme.SUCCESS)

            create_dlg = ft.AlertDialog(
                modal=True,
                bgcolor=Theme.BG_PANEL,
                shape=ft.RoundedRectangleBorder(radius=14),
                title=ft.Row(
                    [ft.Icon(icons.ADD, color=Theme.PRIMARY, size=22), ft.Text("Новый навык", weight=ft.FontWeight.BOLD, size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY)],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                content=ft.Container(
                    content=ft.Column([name_field, ft.Container(height=8), prio_dd], tight=True, spacing=4),
                    padding=ft.padding.all(4),
                ),
                actions=[
                    ft.TextButton("Отмена", on_click=lambda _e: _close(create_dlg)),
                    ft.FilledButton("Создать", on_click=lambda _e: _do_create()),
                ],
            )
            create_dlg.on_dismiss = lambda _e: _close(create_dlg)
            open_dialog(page, create_dlg)

        _refresh_manage()

        manage_dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Row(
                [
                    ft.Icon(icons.FILTER_LIST, color=Theme.PRIMARY, size=22),
                    ft.Text(f"Справочник навыков — задание № {task_type}", weight=ft.FontWeight.BOLD, size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY, expand=True),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.Text("Все навыки для этого типа задания. Двойной клик — редактировать.", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY, expand=True),
                                    ft.FilledTonalButton("+ Создать", on_click=lambda _e: _create_skill_in_ref(), style=ft.ButtonStyle(bgcolor=Theme.PRIMARY_LIGHT, color=Theme.PRIMARY)),
                                    ft.OutlinedButton("✏ Изменить", on_click=lambda _e: _edit_skill()),
                                    ft.OutlinedButton("🗑 Удалить", on_click=lambda _e: _delete_skill_from_ref()),
                                ],
                                spacing=6,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            padding=ft.padding.only(bottom=8),
                        ),
                        manage_table,
                    ],
                    spacing=0,
                    expand=True,
                ),
                width=680,
                height=460,
                padding=0,
            ),
            actions=[
                ft.FilledButton("Закрыть", on_click=lambda _e: _close(manage_dlg)),
            ],
        )
        manage_dlg.on_dismiss = lambda _e: _close(manage_dlg)
        open_dialog(page, manage_dlg)

    # ---- edit priority on double-click (via row click) ----
    # We handle priority editing through the row click + a button or
    # we can use the existing _select_skill + a dedicated "edit priority" action.
    # For simplicity, add an "edit priority" button that opens on the selected row.

    def _edit_priority() -> None:
        sid = ctx["selected_skill_id"]
        if sid is None:
            show_snackbar(page, "Выберите навык", bgcolor=Theme.WARNING)
            return
        row_data = next((r for r in ctx["rows_data"] if r["skill_id"] == sid), None)
        if not row_data:
            return

        prio_dd = ft.Dropdown(
            label="Приоритет",
            value=row_data["priority"],
            options=[ft.DropdownOption(key=p) for p in _PRIORITY_VALUES],
            width=250,
            text_size=Theme.SIZE_NORMAL,
        )

        def _save_priority() -> None:
            row_data["priority"] = prio_dd.value or _DEFAULT_PRIORITY
            ctx["unsaved"] = True
            _render_table(ctx["rows_data"])
            prio_dlg.open = False
            page.update()
            show_snackbar(page, "Приоритет изменён", bgcolor=Theme.SUCCESS)

        prio_dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Row(
                [ft.Icon(icons.INFO_OUTLINE, color=Theme.PRIMARY, size=22), ft.Text(f"Приоритет: {row_data['skill_name']}", weight=ft.FontWeight.BOLD, size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY)],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                content=prio_dd,
                padding=ft.padding.all(8),
            ),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _e: _close(prio_dlg)),
                ft.FilledButton("Сохранить", on_click=lambda _e: _save_priority()),
            ],
        )
        prio_dlg.on_dismiss = lambda _e: _close(prio_dlg)
        open_dialog(page, prio_dlg)

    edit_prio_btn = ui.secondary_button("Изменить приоритет", lambda _e: _edit_priority())

    # ---- layout ----
    body = ft.Column(
        [
            toolbar,
            preview,
            ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                skill_controls,
                                edit_prio_btn,
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        table_holder,
                    ],
                    spacing=4,
                    expand=True,
                ),
                expand=True,
            ),
            ft.Container(
                content=status_text,
                padding=ft.padding.symmetric(horizontal=12, vertical=8),
                bgcolor=Theme.BG_CARD,
                border_radius=8,
                border=ft.border.all(1, Theme.BORDER),
            ),
        ],
        spacing=8,
        expand=True,
        scroll=ft.ScrollMode.AUTO,
    )

    result = ui.panel_shell(
        "Редактор навыков",
        "Назначение навыков заданиям",
        icon=icons.EDIT_NOTE,
        body=body,
    )

    # Initial load
    _load_task_files()

    return result
