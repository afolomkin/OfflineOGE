"""About-модалка ('Оффлайн ОГЭ' — авторы и описание)."""
from __future__ import annotations

import os

import flet as ft

from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog


AUTHORS = ["Синицын В.", "Сарычев С.", "Фоломкин А.И."]
DESCRIPTION = (
    "Адаптивная система персонализированной\n"
    "подготовки к ОГЭ по информатике"
)


def build_about_dialog(page: ft.Page) -> ft.AlertDialog:
    """Создаёт ``ft.AlertDialog`` с информацией о приложении."""

    logo_path = os.path.join(state.filepath, "logo.png") if state.filepath else ""
    logo_widget: ft.Control
    if logo_path and os.path.exists(logo_path):
        logo_widget = ft.Image(src=logo_path, width=120, height=120, fit=ft.BoxFit.CONTAIN)
    else:
        logo_widget = ft.Container(width=120, height=120)

    authors_column = ft.Column(
        [
            ft.Text(
                "Авторы:",
                size=Theme.SIZE_LARGE,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
            ),
            *[
                ft.Text(name, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY)
                for name in AUTHORS
            ],
        ],
        spacing=4,
        tight=True,
    )

    body = ft.Column(
        [
            ft.Container(
                content=ft.Text(
                    DESCRIPTION,
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_SECONDARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                padding=ft.padding.only(bottom=12),
            ),
            ft.Row(
                [logo_widget, ft.Container(width=24), authors_column],
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Container(height=8),
            ft.Text(
                state.vers,
                size=Theme.SIZE_SMALL,
                color=Theme.TEXT_MUTED,
                text_align=ft.TextAlign.CENTER,
            ),
        ],
        tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )

    dialog: ft.AlertDialog  # forward-ref, заполняется ниже

    def _on_close(_e: ft.ControlEvent) -> None:
        close_dialog(page, dialog)

    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text(
            "Оффлайн ОГЭ",
            size=Theme.SIZE_XLARGE,
            weight=ft.FontWeight.BOLD,
            color=Theme.PRIMARY,
        ),
        content=ft.Container(content=body, width=520),
        actions=[
            ft.FilledButton(
                "Закрыть",
                on_click=_on_close,
                style=ft.ButtonStyle(
                    bgcolor=Theme.PRIMARY,
                    color=Theme.TEXT_ON_PRIMARY,
                ),
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.CENTER,
        bgcolor=Theme.BG_PANEL,
        on_dismiss=_on_close,
    )
    return dialog


def show_about(page: ft.Page) -> None:
    """Открывает About-диалог поверх страницы (через ``page.overlay``)."""
    open_dialog(page, build_about_dialog(page))
