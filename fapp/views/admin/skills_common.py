"""Shared Flet helpers for admin skill report panels."""
from __future__ import annotations

import csv
import asyncio
import inspect
import os
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any, Callable

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar


_PANEL_SHADOW = ft.BoxShadow(
    spread_radius=-10,
    blur_radius=28,
    color=ft.Colors.with_opacity(0.12, "#0F172A"),
    offset=ft.Offset(0, 18),
)


def database_path() -> str:
    return os.path.join(state.filepath, "database.db") if state.filepath else ""


def panel_shell(
    title: str,
    subtitle: str,
    *,
    icon: str,
    actions: Sequence[ft.Control] = (),
    body: ft.Control,
) -> ft.Container:
    return ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Container(
                                content=ft.Icon(icon, size=24, color=Theme.PRIMARY),
                                width=44,
                                height=44,
                                alignment=ft.Alignment.CENTER,
                                bgcolor=Theme.PRIMARY_LIGHT,
                                border_radius=14,
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        title,
                                        size=Theme.SIZE_XXLARGE,
                                        weight=ft.FontWeight.W_700,
                                        color=Theme.TEXT_PRIMARY,
                                    ),
                                    ft.Text(
                                        subtitle,
                                        size=Theme.SIZE_SMALL,
                                        color=Theme.TEXT_TERTIARY,
                                    ),
                                ],
                                spacing=2,
                                tight=True,
                                expand=True,
                            ),
                            *actions,
                        ],
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.padding.only(left=24, right=24, top=24, bottom=18),
                ),
                ft.Container(
                    content=body,
                    padding=ft.padding.only(left=22, right=22, bottom=22),
                    expand=True,
                ),
            ],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


def card(content: ft.Control, *, padding: int = 16, expand: bool = False) -> ft.Container:
    return ft.Container(
        content=content,
        padding=ft.padding.all(padding),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=18,
        shadow=_PANEL_SHADOW,
        expand=expand,
    )


def placeholder(text: str, *, title: str = "Пока нечего показать") -> ft.Container:
    return ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    title,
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
        border_radius=14,
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(40),
        expand=True,
    )


def option(key: str, text: str | None = None) -> ft.DropdownOption:
    return ft.DropdownOption(
        key=key,
        text=text or key,
        style=ft.ButtonStyle(
            color=Theme.TEXT_PRIMARY,
            bgcolor=Theme.BG_PANEL,
            overlay_color=Theme.BG_HOVER,
            text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
        ),
    )


def dropdown(
    label: str,
    *,
    width: int,
    value: str | None = None,
    options: Sequence[ft.DropdownOption] = (),
    on_select: Any = None,
) -> ft.Dropdown:
    return ft.Dropdown(
        label=label,
        value=value,
        options=list(options),
        width=width,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER_STRONG,
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        label_style=ft.TextStyle(color=Theme.TEXT_SECONDARY, size=Theme.SIZE_SMALL),
        text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
        on_select=on_select,
    )


def textfield(
    label: str,
    *,
    width: int,
    value: str = "",
    on_change: Any = None,
    keyboard_type: ft.KeyboardType | None = None,
) -> ft.TextField:
    return ft.TextField(
        label=label,
        value=value,
        width=width,
        keyboard_type=keyboard_type,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER_STRONG,
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        label_style=ft.TextStyle(color=Theme.TEXT_SECONDARY, size=Theme.SIZE_SMALL),
        on_change=on_change,
    )


def primary_button(text: str, on_click: Callable) -> ft.FilledButton:
    return ft.FilledButton(
        content=ft.Text(
            text,
            color=Theme.TEXT_ON_PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        on_click=on_click,
        style=ft.ButtonStyle(
            bgcolor=Theme.PRIMARY,
            color=Theme.TEXT_ON_PRIMARY,
            overlay_color=Theme.PRIMARY_HOVER,
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
    )


def secondary_button(text: str, on_click: Callable) -> ft.OutlinedButton:
    return ft.OutlinedButton(
        content=ft.Text(
            text,
            color=Theme.PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        on_click=on_click,
        style=ft.ButtonStyle(
            color=Theme.PRIMARY,
            side=ft.BorderSide(1, Theme.PRIMARY),
            overlay_color=Theme.PRIMARY_LIGHT,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
    )


def header_cell(label: str, width: int, *, expand: int = 0) -> ft.Container:
    return ft.Container(
        content=ft.Text(
            label.upper(),
            size=Theme.SIZE_SMALL,
            color=Theme.TEXT_TERTIARY,
            weight=ft.FontWeight.BOLD,
            no_wrap=True,
        ),
        width=None if expand else width,
        expand=expand if expand else None,
        padding=ft.padding.symmetric(horizontal=12, vertical=10),
        alignment=ft.Alignment.CENTER_LEFT,
    )


def body_cell(
    content: ft.Control | str,
    width: int,
    *,
    expand: int = 0,
    align: ft.Alignment = ft.Alignment.CENTER_LEFT,
) -> ft.Container:
    if isinstance(content, str):
        content = ft.Text(
            content,
            color=Theme.TEXT_PRIMARY,
            size=Theme.SIZE_NORMAL,
            no_wrap=True,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
    return ft.Container(
        content=content,
        width=None if expand else width,
        expand=expand if expand else None,
        padding=ft.padding.symmetric(horizontal=12, vertical=0),
        alignment=align,
    )


def sort_key(value: Any) -> tuple[int, float | str]:
    try:
        return (0, float(value))
    except (TypeError, ValueError):
        return (1, str(value or "").lower())


def heat_color(value: int, max_value: int) -> str:
    if value <= 0:
        return Theme.DANGER_LIGHT
    if max_value <= 0:
        return Theme.WARNING_LIGHT
    ratio = min(value / max_value, 1.0)
    if ratio < 0.5:
        r = int(254 * (1 - ratio * 2) + 254 * ratio * 2)
        g = int(215 * (1 - ratio * 2) + 240 * ratio * 2)
        b = int(170 * (1 - ratio * 2) + 138 * ratio * 2)
    else:
        r = int(254 * (1 - (ratio - 0.5) * 2) + 134 * (ratio - 0.5) * 2)
        g = int(240 * (1 - (ratio - 0.5) * 2) + 239 * (ratio - 0.5) * 2)
        b = int(138 * (1 - (ratio - 0.5) * 2) + 172 * (ratio - 0.5) * 2)
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def fetch_task_ids(db_path: str, skill_id: int) -> list[str]:
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT task_id
            FROM task_skills
            WHERE skill_id = ?
            ORDER BY task_id
            """,
            (skill_id,),
        ).fetchall()
    return [str(row[0]) for row in rows]


def open_task_images_dialog(
    page: ft.Page,
    *,
    db_path: str,
    skill_id: int,
    skill_name: str,
) -> None:
    try:
        task_ids = fetch_task_ids(db_path, skill_id)
    except Exception as exc:
        show_snackbar(page, f"Ошибка загрузки заданий: {exc}", bgcolor=Theme.DANGER)
        return

    controls: list[ft.Control] = []
    if not task_ids:
        controls.append(placeholder("Для этого навыка нет привязанных заданий."))
    for task_id in task_ids:
        task_path = os.path.join(state.filepath, task_id)
        if os.path.isfile(task_path):
            visual: ft.Control = ft.Image(src=task_path, fit=ft.BoxFit.CONTAIN)
        else:
            visual = ft.Text(
                "Файл не найден",
                color=Theme.DANGER,
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.W_600,
            )
        controls.append(
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            task_id,
                            color=Theme.TEXT_SECONDARY,
                            size=Theme.SIZE_SMALL,
                            weight=ft.FontWeight.W_600,
                        ),
                        visual,
                    ],
                    spacing=8,
                    tight=True,
                ),
                bgcolor=Theme.BG_PANEL,
                border=ft.border.all(1, Theme.BORDER),
                border_radius=12,
                padding=ft.padding.all(10),
            )
        )

    dlg = ft.AlertDialog(
        modal=True,
        bgcolor=Theme.BG_PANEL,
        shape=ft.RoundedRectangleBorder(radius=14),
        title=ft.Row(
            [
                ft.Icon(icons.ASSIGNMENT, color=Theme.PRIMARY, size=22),
                ft.Text(
                    f"Навык: {skill_name} (ID: {skill_id})",
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.BOLD,
                    size=Theme.SIZE_LARGE,
                ),
                ft.Text(
                    f"Заданий: {len(task_ids)}",
                    color=Theme.TEXT_TERTIARY,
                    size=Theme.SIZE_SMALL,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            width=920,
            height=620,
            content=ft.ListView(controls=controls, spacing=12, padding=0),
        ),
        actions=[ft.FilledButton("Закрыть", on_click=lambda _e: close_dialog(page, dlg))],
    )
    dlg.on_dismiss = lambda _e: close_dialog(page, dlg)
    open_dialog(page, dlg)


def export_csv(
    page: ft.Page,
    *,
    rows: Iterable[Sequence[Any]],
    headers: Sequence[str],
    file_name: str,
) -> None:
    rows_list = list(rows)
    if not rows_list:
        show_snackbar(page, "Нет данных для экспорта.", bgcolor=Theme.WARNING)
        return
    saved = {"done": False}

    def _save_path(path: str | None) -> None:
        if not path or saved["done"]:
            return
        saved["done"] = True
        if not path.lower().endswith(".csv"):
            path = path + ".csv"
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as fp:
                writer = csv.writer(fp)
                writer.writerow(headers)
                writer.writerows(rows_list)
            show_snackbar(page, f"Сохранено: {path}", bgcolor=Theme.SUCCESS)
        except Exception as exc:
            show_snackbar(page, f"Ошибка записи CSV: {exc}", bgcolor=Theme.DANGER)

    async def _pick_and_save() -> None:
        picker = ft.FilePicker()
        picker.on_result = lambda e: _save_path(e.path)
        if picker not in page.overlay:
            page.overlay.append(picker)
        page.update()
        await asyncio.sleep(0)
        result = await picker.save_file(
            dialog_title="Сохранить CSV",
            file_name=file_name,
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["csv"],
        )
        _save_path(result)

    try:
        page.run_task(_pick_and_save)
    except Exception:
        picker = ft.FilePicker()
        picker.on_result = lambda e: _save_path(e.path)
        if picker not in page.overlay:
            page.overlay.append(picker)
        page.update()
        result = picker.save_file(
            dialog_title="Сохранить CSV",
            file_name=file_name,
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["csv"],
        )
        if inspect.isawaitable(result):
            show_snackbar(page, "Диалог сохранения недоступен.", bgcolor=Theme.WARNING)
        else:
            _save_path(result)


def timestamped_csv_name(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
