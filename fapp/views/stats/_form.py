"""Совместимый импорт стилизованных Flet-компонентов для статистики."""

from __future__ import annotations

import flet as ft

from fapp.theme import Theme
from fapp.views._components import (
    empty_option,
    secondary_button,
    styled_dropdown,
    styled_option,
    styled_options,
    styled_textfield,
    success_button,
)


def primary_button(text: str, on_click) -> ft.FilledButton:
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
        ),
    )
