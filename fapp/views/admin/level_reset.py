from __future__ import annotations

import flet as ft

from app.core.tasks_repository import (
    list_tasks_with_level_diff,
    reset_all_levels_to_reference,
)
from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar

_LEVEL_NAMES = {0: "лёгкий", 1: "средний", 2: "сложный"}


def _fmt_level(level: int) -> str:
    name = _LEVEL_NAMES.get(level)
    return f"{level} ({name})" if name else str(level)


def _build_list_card(
    title: str,
    subtitle: str,
    tasks: list[dict],
    accent: str,
    accent_light: str,
    empty_text: str,
) -> ft.Control:
    rows = []
    for task in tasks:
        rows.append(
            ft.Container(
                content=ft.Row(
                    [
                        ft.Text(
                            task["image_path"],
                            size=Theme.SIZE_SMALL,
                            color=Theme.TEXT_PRIMARY,
                            expand=True,
                            font_family=Theme.FONT_FAMILY_MONO,
                        ),
                        ft.Container(
                            content=ft.Text(
                                _fmt_level(int(task["level"])),
                                size=Theme.SIZE_SMALL,
                                color=accent,
                                weight=ft.FontWeight.BOLD,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            width=100,
                        ),
                        ft.Text(
                            "→",
                            size=Theme.SIZE_NORMAL,
                            color=Theme.TEXT_TERTIARY,
                            text_align=ft.TextAlign.CENTER,
                            width=20,
                        ),
                        ft.Container(
                            content=ft.Text(
                                _fmt_level(int(task["reference_level"])),
                                size=Theme.SIZE_SMALL,
                                color=Theme.SUCCESS,
                                weight=ft.FontWeight.BOLD,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            width=100,
                        ),
                    ],
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.padding.symmetric(vertical=5, horizontal=8),
                border=ft.border.only(
                    bottom=ft.BorderSide(1, ft.Colors.with_opacity(0.06, Theme.TEXT_PRIMARY))
                ),
            )
        )

    body = (
        ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        empty_text,
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_TERTIARY,
                        italic=True,
                    ),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            ),
            padding=ft.padding.all(24),
        )
        if not tasks
        else ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text("Задание", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY, weight=ft.FontWeight.BOLD, expand=True),
                            ft.Container(content=ft.Text("Текущий", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER), width=100),
                            ft.Container(content=ft.Text("", width=20)),
                            ft.Container(content=ft.Text("Эталонный", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER), width=100),
                        ],
                        spacing=4,
                    ),
                    padding=ft.padding.symmetric(vertical=5, horizontal=8),
                    border=ft.border.only(
                        bottom=ft.BorderSide(1, Theme.BORDER)
                    ),
                ),
                ft.Container(
                    content=ft.Column(
                        rows,
                        spacing=0,
                        scroll=ft.ScrollMode.AUTO,
                        expand=True,
                    ),
                    expand=True,
                ),
            ],
            spacing=0,
            expand=True,
        )
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Container(
                                width=4,
                                height=28,
                                bgcolor=accent,
                                border_radius=2,
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        title,
                                        size=Theme.SIZE_LARGE,
                                        weight=ft.FontWeight.BOLD,
                                        color=Theme.TEXT_PRIMARY,
                                    ),
                                    ft.Text(
                                        subtitle,
                                        size=Theme.SIZE_SMALL,
                                        color=Theme.TEXT_TERTIARY,
                                    ),
                                ],
                                spacing=1,
                                expand=True,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    str(len(tasks)),
                                    size=Theme.SIZE_XXLARGE,
                                    weight=ft.FontWeight.BOLD,
                                    color=accent,
                                ),
                                padding=ft.padding.only(right=8),
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.padding.all(12),
                    bgcolor=accent_light,
                    border_radius=ft.border_radius.only(top_left=8, top_right=8),
                ),
                body,
            ],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=8,
        expand=True,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
    )


def build_level_reset_panel(page: ft.Page) -> ft.Control:
    try:
        tasks = list_tasks_with_level_diff(state.filepath)
    except Exception as exc:
        show_snackbar(page, f"Ошибка чтения заданий: {exc}", bgcolor=Theme.DANGER)
        tasks = []

    raised = []
    lowered = []
    for task in tasks:
        level = int(task["level"])
        ref = int(task["reference_level"])
        if level > ref:
            raised.append(task)
        elif level < ref:
            lowered.append(task)

    raised.sort(key=lambda t: t["image_path"])
    lowered.sort(key=lambda t: t["image_path"])

    total_changes = len(raised) + len(lowered)

    def _on_cancel(_e: ft.ControlEvent) -> None:
        page.go("/admin")

    def _on_confirm_reset(_e: ft.ControlEvent) -> None:
        dlg = ft.AlertDialog(
            title=ft.Text("Подтверждение сброса", weight=ft.FontWeight.BOLD),
            content=ft.Text(
                f"Уровень будет сброшен у {total_changes} заданий "
                f"({len(raised)} повышенных и {len(lowered)} пониженных).\n\n"
                "Действие необратимо. Продолжить?"
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("Отмена", weight=ft.FontWeight.W_600),
                    on_click=lambda e: _close_dlg(dlg),
                ),
                ft.FilledButton(
                    content=ft.Text("Сбросить", weight=ft.FontWeight.W_600),
                    style=ft.ButtonStyle(bgcolor=Theme.DANGER),
                    on_click=lambda e: _do_reset(dlg),
                ),
            ],
            on_dismiss=lambda _e=None: _close_dlg(dlg),
        )
        open_dialog(page, dlg)

    def _close_dlg(dlg: ft.AlertDialog) -> None:
        close_dialog(page, dlg)

    def _do_reset(dlg: ft.AlertDialog) -> None:
        try:
            changed = reset_all_levels_to_reference(state.filepath)
            from fapp.views.testing.services import invalidate_task_cache
            invalidate_task_cache(state.filepath)
            _close_dlg(dlg)
            show_snackbar(
                page,
                f"Уровни заданий сброшены к эталонным. Изменено: {changed}.",
                bgcolor=Theme.SUCCESS,
            )
            page.go("/admin")
        except Exception as exc:
            _close_dlg(dlg)
            show_snackbar(page, f"Ошибка сброса: {exc}", bgcolor=Theme.DANGER)

    body = (
        ft.Container(
            content=ft.Column(
                [
                    ft.Container(expand=True),
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Icon(icons.CHECK_CIRCLE, size=64, color=Theme.SUCCESS),
                                ft.Text(
                                    "Все уровни заданий уже совпадают с эталонными",
                                    size=Theme.SIZE_XLARGE,
                                    weight=ft.FontWeight.BOLD,
                                    color=Theme.TEXT_PRIMARY,
                                    text_align=ft.TextAlign.CENTER,
                                ),
                                ft.Text(
                                    "Сбрасывать нечего — банк заданий в эталонном состоянии.",
                                    size=Theme.SIZE_NORMAL,
                                    color=Theme.TEXT_TERTIARY,
                                    text_align=ft.TextAlign.CENTER,
                                ),
                            ],
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=8,
                        ),
                        padding=ft.padding.all(48),
                    ),
                    ft.Container(expand=True),
                ],
                expand=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            expand=True,
        )
        if total_changes == 0
        else ft.Row(
            [
                _build_list_card(
                    "Повышенные",
                    "текущий уровень выше эталонного",
                    raised,
                    Theme.DANGER,
                    Theme.DANGER_LIGHT,
                    "Нет заданий, у которых уровень был повышен.",
                ),
                ft.Container(width=12),
                _build_list_card(
                    "Пониженные",
                    "текущий уровень ниже эталонного",
                    lowered,
                    Theme.SUCCESS,
                    Theme.SUCCESS_LIGHT,
                    "Нет заданий, у которых уровень был понижен.",
                ),
            ],
            expand=True,
            spacing=0,
        )
    )

    hint_text = (
        "Нажмите «Сбросить уровни», чтобы вернуть все показанные задания "
        "к эталонным значениям."
        if total_changes
        else "Изменений нет — кнопка сброса недоступна."
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Column(
                                        [
                                            ft.Text(
                                                "Сброс уровней заданий",
                                                size=Theme.SIZE_XXLARGE,
                                                weight=ft.FontWeight.BOLD,
                                                color=Theme.TEXT_PRIMARY,
                                            ),
                                            ft.Text(
                                                "Возврат текущего уровня сложности к эталонному",
                                                size=Theme.SIZE_NORMAL,
                                                color=Theme.TEXT_TERTIARY,
                                            ),
                                        ],
                                        spacing=2,
                                        expand=True,
                                    ),
                                    ft.Container(
                                        content=ft.Row(
                                            [
                                                _chip(
                                                    f"Повышенных: {len(raised)}",
                                                    Theme.DANGER,
                                                ),
                                                _chip(
                                                    f"Пониженных: {len(lowered)}",
                                                    Theme.SUCCESS,
                                                ),
                                                _chip(
                                                    f"Всего изменений: {total_changes}",
                                                    Theme.PRIMARY,
                                                ),
                                            ],
                                            spacing=8,
                                        ),
                                    ),
                                ],
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    "Ниже показано, какие задания изменили уровень относительно "
                                    "эталонного. После сброса все эти задания вернутся к исходным "
                                    "значениям сложности.",
                                    size=Theme.SIZE_SMALL,
                                    color=Theme.TEXT_TERTIARY,
                                ),
                                padding=ft.padding.only(top=4),
                            ),
                        ],
                        spacing=4,
                    ),
                    padding=ft.padding.all(20),
                    bgcolor=Theme.PRIMARY,
                    border_radius=ft.border_radius.only(top_left=12, top_right=12),
                ),
                ft.Container(
                    content=body,
                    expand=True,
                    padding=ft.padding.all(16),
                    bgcolor=Theme.BG_PANEL,
                    border_radius=ft.border_radius.only(bottom_left=12, bottom_right=12),
                ),
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(
                                hint_text,
                                size=Theme.SIZE_SMALL,
                                color=Theme.TEXT_TERTIARY,
                                expand=True,
                            ),
                            ft.OutlinedButton(
                                content=ft.Text("Отмена", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                                style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
                                on_click=_on_cancel,
                            ),
                            ft.FilledButton(
                                content=ft.Text(
                                    f"Сбросить уровни ({total_changes})",
                                    weight=ft.FontWeight.W_600,
                                    size=Theme.SIZE_NORMAL,
                                ),
                                style=ft.ButtonStyle(
                                    bgcolor=Theme.DANGER if total_changes > 0 else Theme.BORDER,
                                    shape=ft.RoundedRectangleBorder(radius=8),
                                ),
                                on_click=_on_confirm_reset,
                                disabled=total_changes == 0,
                            ),
                        ],
                        spacing=8,
                    ),
                    padding=ft.padding.all(16),
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.only(top=ft.BorderSide(1, Theme.BORDER)),
                    border_radius=ft.border_radius.only(bottom_left=12, bottom_right=12),
                ),
            ],
            spacing=0,
            expand=True,
        ),
        expand=True,
    )


def _chip(text: str, color: str) -> ft.Control:
    return ft.Container(
        content=ft.Text(
            text,
            size=Theme.SIZE_SMALL,
            weight=ft.FontWeight.BOLD,
            color=color,
        ),
        padding=ft.padding.symmetric(horizontal=12, vertical=4),
        bgcolor=ft.Colors.with_opacity(0.10, color),
        border_radius=12,
    )
