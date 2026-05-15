from __future__ import annotations

import os
import random
import sqlite3

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar

_WEIGHT_MAP = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
_PRIORITY_VALUES = ["низкий", "средний", "высокий"]


def _safe_update(control: ft.Control) -> None:
    try:
        control.page
    except Exception:
        return
    try:
        control.update()
    except Exception as exc:
        print(f"[fapp.admin.task_add] update skipped: {exc}")


def _db_path() -> str:
    return os.path.join(state.filepath, "database.db") if state.filepath else ""


def _load_skills_for_type(db_path: str, task_type: str) -> list[dict]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT skill_id, skill_name, priority FROM skills WHERE task_type = ? ORDER BY skill_name",
            (task_type,),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"skill_id": row[0], "skill_name": row[1], "priority": row[2] or "средний"}
        for row in rows
    ]


def build_task_add(page: ft.Page) -> ft.Control:
    if not state.filepath:
        return ft.Container(
            content=ft.Column(
                [
                    ft.Icon(icons.INFO_OUTLINE, size=48, color=Theme.TEXT_MUTED),
                    ft.Text(
                        "Добавить задание",
                        size=Theme.SIZE_LARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_PRIMARY,
                    ),
                    ft.Text(
                        "Сначала выберите рабочий каталог в настройках.",
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_MUTED,
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                alignment=ft.MainAxisAlignment.CENTER,
                expand=True,
            ),
            expand=True,
            bgcolor=Theme.BG_PANEL,
        )

    db_path = _db_path()
    task_type: str = "1"
    current_file: str | None = None

    task_num_dd = ft.Dropdown(
        label="Номер задания",
        value=task_type,
        options=[ft.DropdownOption(key=str(i), text=str(i)) for i in range(1, 11)],
        width=140,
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

    prefix_field = ft.TextField(
        label="Префикс",
        hint_text="Напр., zadanie_5",
        expand=True,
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

    answer_field = ft.TextField(
        label="Ответ",
        expand=True,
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
    )

    level_dd = ft.Dropdown(
        label="Сложность",
        value="0",
        options=[
            ft.DropdownOption(key="0", text="0 — лёгкий"),
            ft.DropdownOption(key="1", text="1 — средний"),
            ft.DropdownOption(key="2", text="2 — сложный"),
        ],
        width=140,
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

    preview_container = ft.Container(
        content=ft.Column(
            [
                ft.Container(expand=True),
                ft.Icon(icons.IMAGE, size=48, color=Theme.TEXT_MUTED),
                ft.Container(height=8),
                ft.Text(
                    "Вставьте изображение из буфера обмена",
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                    size=Theme.SIZE_NORMAL,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        expand=True,
        bgcolor=Theme.BG_CARD,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=10,
        alignment=ft.Alignment.CENTER,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )

    status_text = ft.Text("", size=Theme.SIZE_SMALL, weight=ft.FontWeight.W_600)

    # ---- Навыки ----
    available_list = ft.ListView(spacing=0, padding=0, expand=True)
    selected_list = ft.ListView(spacing=0, padding=0, expand=True)
    selected_skills: list[dict] = []
    available_skills: list[dict] = []

    available_header = ft.Container(
        content=ft.Text(
            "Доступные",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.W_600,
            color=Theme.TEXT_SECONDARY,
        ),
        padding=ft.padding.symmetric(horizontal=14, vertical=10),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )
    selected_header = ft.Container(
        content=ft.Text(
            "Выбраны",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.W_600,
            color=Theme.TEXT_SECONDARY,
        ),
        padding=ft.padding.symmetric(horizontal=14, vertical=10),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    def _rebuild_available() -> None:
        controls: list[ft.Control] = []
        for sk in available_skills:
            sid = sk["skill_id"]
            controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(
                                sk["skill_name"],
                                size=Theme.SIZE_NORMAL,
                                color=Theme.TEXT_PRIMARY,
                                expand=True,
                                max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Icon(icons.ADD, size=20, color=Theme.PRIMARY),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    padding=ft.padding.symmetric(horizontal=12, vertical=12),
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                    on_click=lambda _e, sk_id=sid: _add_skill(sk_id),
                    ink=True,
                    data=sk,
                )
            )
        if not controls:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Нет доступных",
                        color=Theme.TEXT_MUTED,
                        text_align=ft.TextAlign.CENTER,
                        size=Theme.SIZE_NORMAL,
                    ),
                    padding=ft.padding.all(24),
                    alignment=ft.Alignment.CENTER,
                )
            )
        available_list.controls = controls
        _safe_update(available_list)

    def _rebuild_selected() -> None:
        controls: list[ft.Control] = []
        for sk in selected_skills:
            sid = sk["skill_id"]
            row_sk = sk
            priority_dd = ft.Dropdown(
                value=row_sk["priority"],
                options=[
                    ft.DropdownOption(key=v, text=v.capitalize())
                    for v in _PRIORITY_VALUES
                ],
                width=100,
                text_size=Theme.SIZE_SMALL,
                color=Theme.TEXT_PRIMARY,
                bgcolor="transparent",
                filled=False,
                border_color=Theme.BORDER,
                focused_border_color=Theme.PRIMARY,
                border_width=1,
                border_radius=8,
                dense=True,
                content_padding=ft.padding.symmetric(horizontal=8, vertical=4),
            )
            priority_dd.on_change = lambda e, sk_id=sid: _update_priority(
                sk_id, e.control.value
            )
            controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.IconButton(
                                icon=icons.CLOSE,
                                icon_color=Theme.DANGER_HOVER,
                                icon_size=18,
                                padding=0,
                                width=28,
                                height=28,
                                on_click=lambda _e, sk_id=sid: _remove_skill(sk_id),
                                tooltip="Убрать",
                            ),
                            ft.Text(
                                row_sk["skill_name"],
                                size=Theme.SIZE_NORMAL,
                                color=Theme.TEXT_PRIMARY,
                                expand=True,
                                max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            priority_dd,
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.padding.symmetric(horizontal=12, vertical=8),
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                    data={"skill_id": sid, "priority_dd": priority_dd},
                )
            )
        if not controls:
            controls.append(
                ft.Container(
                    content=ft.Text(
                        "Ничего не выбрано",
                        color=Theme.TEXT_MUTED,
                        text_align=ft.TextAlign.CENTER,
                        size=Theme.SIZE_NORMAL,
                    ),
                    padding=ft.padding.all(24),
                    alignment=ft.Alignment.CENTER,
                )
            )
        selected_list.controls = controls
        _safe_update(selected_list)

    def _add_skill(skill_id: int) -> None:
        sk = next((s for s in available_skills if s["skill_id"] == skill_id), None)
        if sk and sk not in selected_skills:
            selected_skills.append(dict(sk))
            available_skills.remove(sk)
            _rebuild_available()
            _rebuild_selected()

    def _remove_skill(skill_id: int) -> None:
        sk = next((s for s in selected_skills if s["skill_id"] == skill_id), None)
        if sk:
            selected_skills.remove(sk)
            available_skills.append(sk)
            available_skills.sort(key=lambda x: x["skill_name"])
            _rebuild_available()
            _rebuild_selected()

    def _update_priority(skill_id: int, value: str) -> None:
        sk = next((s for s in selected_skills if s["skill_id"] == skill_id), None)
        if sk:
            sk["priority"] = value

    def _rebuild_skills_panels(task_num: str) -> None:
        nonlocal available_skills, selected_skills
        selected_skills = []
        if not os.path.exists(db_path):
            available_skills = []
            _rebuild_available()
            _rebuild_selected()
            return
        all_skills = _load_skills_for_type(db_path, task_num)
        available_skills = list(all_skills)
        _rebuild_available()
        _rebuild_selected()

    skills_panel = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "Навыки задания",
                            size=Theme.SIZE_LARGE,
                            weight=ft.FontWeight.BOLD,
                            color=Theme.TEXT_PRIMARY,
                            expand=True,
                        ),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Container(height=4),
                ft.Row(
                    [
                        ft.Container(
                            content=ft.Column(
                                [available_header, available_list],
                                spacing=0,
                                expand=True,
                            ),
                            bgcolor=Theme.BG_CARD,
                            border=ft.border.all(
                                1, ft.Colors.with_opacity(0.75, Theme.BORDER)
                            ),
                            border_radius=10,
                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                            expand=True,
                        ),
                        ft.Container(width=12),
                        ft.Container(
                            content=ft.Column(
                                [selected_header, selected_list], spacing=0, expand=True
                            ),
                            bgcolor=Theme.BG_CARD,
                            border=ft.border.all(
                                1, ft.Colors.with_opacity(0.75, Theme.BORDER)
                            ),
                            border_radius=10,
                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                            expand=True,
                        ),
                    ],
                    spacing=0,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    expand=True,
                ),
            ],
            spacing=12,
            expand=True,
        ),
        padding=ft.padding.all(20),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=14,
        expand=True,
    )

    # ---- Вставка из буфера ----
    def _paste_from_clipboard(_e) -> None:
        try:
            from PIL import Image, ImageGrab
        except ImportError:
            status_text.value = (
                "Не установлен Pillow (PIL). Выполните: pip install Pillow"
            )
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return
        im = ImageGrab.grabclipboard()
        if im is None:
            status_text.value = "Буфер обмена пуст или не содержит изображение"
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return
        prefix = (prefix_field.value or "").strip() or "task"
        safe_prefix = (
            "".join(c for c in prefix if c.isalnum() or c in "-_")[:20] or "task"
        )
        filename = f"{safe_prefix}_{random.randint(1000000, 9999999)}.jpg"
        task_dir = os.path.join(state.filepath, task_type)
        os.makedirs(task_dir, exist_ok=True)
        save_path = os.path.join(task_dir, filename)
        try:
            im.convert("L").save(save_path, "JPEG", quality=95)
        except Exception as exc:
            status_text.value = f"Не удалось сохранить: {exc}"
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return
        nonlocal current_file
        current_file = filename
        preview_container.content = ft.Image(
            src=save_path, fit=ft.BoxFit.CONTAIN, expand=True
        )
        preview_container.bgcolor = Theme.BG_CARD
        preview_container.border = ft.border.all(1, Theme.BORDER)
        _safe_update(preview_container)
        show_snackbar(page, f"Изображение вставлено: {filename}", bgcolor=Theme.SUCCESS)

    paste_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.ATTACH_FILE, size=18, color=Theme.TEXT_PRIMARY),
                ft.Text(
                    "Вставить изображение",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_PRIMARY,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=10),
            side=ft.BorderSide(1, Theme.BORDER_STRONG),
            bgcolor="transparent",
            overlay_color=Theme.BG_HOVER,
        ),
        on_click=_paste_from_clipboard,
        height=46,
    )

    # ---- Смена задания ----
    def _on_task_num_change(e: ft.ControlEvent) -> None:
        nonlocal task_type, current_file
        task_type = e.control.value or "1"
        current_file = None
        preview_container.content = ft.Column(
            [
                ft.Container(expand=True),
                ft.Icon(icons.IMAGE, size=48, color=Theme.TEXT_MUTED),
                ft.Container(height=8),
                ft.Text(
                    "Вставьте изображение из буфера обмена",
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                    size=Theme.SIZE_NORMAL,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
        )
        preview_container.bgcolor = Theme.BG_CARD
        preview_container.border = ft.border.all(1, Theme.BORDER)
        _safe_update(preview_container)
        _rebuild_skills_panels(task_type)
        status_text.value = ""
        _safe_update(status_text)

    task_num_dd.on_change = _on_task_num_change
    task_num_dd.on_select = _on_task_num_change

    # ---- Сохранение ----
    def _on_save(_e: ft.ControlEvent) -> None:
        nonlocal current_file
        status_text.value = ""

        if not state.filepath:
            status_text.value = "Не выбран рабочий каталог."
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return

        image_path = current_file or ""
        if not image_path:
            status_text.value = "Сначала вставьте изображение."
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return

        image_path_full = f"{task_type}/{image_path}"
        answer = (answer_field.value or "").strip()
        level = int(level_dd.value or "0")

        if not answer:
            status_text.value = "Введите ответ."
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return

        try:
            from app.core.tasks_repository import upsert_task

            upsert_task(state.filepath, image_path_full, answer, level)
            from fapp.views.testing.services import invalidate_task_cache
            invalidate_task_cache(state.filepath)
        except Exception as exc:
            status_text.value = f"Не удалось сохранить: {exc}"
            status_text.color = Theme.DANGER
            _safe_update(status_text)
            return

        if os.path.exists(db_path):
            conn = sqlite3.connect(db_path)
            try:
                conn.execute(
                    "DELETE FROM task_skills WHERE task_id = ?", (image_path_full,)
                )
                for sk in selected_skills:
                    weight = _WEIGHT_MAP.get(sk["priority"], 0.6)
                    conn.execute(
                        "INSERT OR IGNORE INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
                        (image_path_full, sk["skill_id"], weight),
                    )
                conn.commit()
            except sqlite3.Error as exc:
                status_text.value = f"Ошибка сохранения навыков: {exc}"
                status_text.color = Theme.DANGER
                _safe_update(status_text)
                return
            finally:
                conn.close()

        status_text.value = f"Задание «{image_path_full}» сохранено."
        status_text.color = Theme.SUCCESS
        answer_field.value = ""
        _safe_update(status_text)
        _safe_update(answer_field)

    save_btn = ft.FilledButton(
        content=ft.Row(
            [
                ft.Icon(icons.SAVE, color=Theme.TEXT_ON_PRIMARY, size=18),
                ft.Text(
                    "Сохранить",
                    color=Theme.TEXT_ON_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            bgcolor=Theme.PRIMARY,
            color=Theme.TEXT_ON_PRIMARY,
            overlay_color=Theme.PRIMARY_HOVER,
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
        on_click=_on_save,
        height=40,
    )

    form_fields = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text(
                            "Параметры задания",
                            size=Theme.SIZE_LARGE,
                            weight=ft.FontWeight.BOLD,
                            color=Theme.TEXT_PRIMARY,
                            expand=True,
                        ),
                        save_btn,
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Container(height=4),
                ft.Row([task_num_dd, level_dd, answer_field], spacing=16),
                ft.Row(
                    [prefix_field, paste_btn],
                    spacing=16,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                preview_container,
                status_text,
            ],
            spacing=16,
            expand=True,
        ),
        padding=ft.padding.all(20),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=14,
        expand=True,
    )

    body = ft.Container(
        content=ft.Row(
            [form_fields, skills_panel],
            spacing=20,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        ),
        padding=ft.padding.all(24),
        expand=True,
        bgcolor=Theme.BG_BASE,
    )

    _rebuild_skills_panels(task_type)
    return body
