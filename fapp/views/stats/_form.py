"""Стилизованные обёртки над ``ft.Dropdown`` / ``ft.TextField`` /
``ft.FilledButton`` для панелей хаба «Статистика».

Зачем: дефолтная Material-палитра Flet рисует label, текст подсказки и
рамку фокуса голубым на белом — на наших светлых панелях это почти
невидимо («голубой на белом»). Здесь собран один источник правды для
цвета текста, рамки, label и кнопок, который используют все стат-панели.
"""
from __future__ import annotations

from typing import Optional

import flet as ft

from fapp.theme import Theme


def _label_style() -> ft.TextStyle:
    return ft.TextStyle(
        color=Theme.TEXT_SECONDARY,
        size=Theme.SIZE_SMALL,
        weight=ft.FontWeight.W_500,
    )


def styled_dropdown(
    *,
    label: str,
    value: Optional[str] = None,
    options: Optional[list[ft.DropdownOption]] = None,
    width: Optional[float] = 160,
    on_select=None,
) -> ft.Dropdown:
    """Дропдаун с тёмным текстом, серыми рамками и видимым label.

    NB: в Flet 0.84+ событие выбора у ``ft.Dropdown`` называется
    ``on_select`` (не ``on_change`` как у ``TextField``). Если назначить
    несуществующий ``on_change``, никакого падения не будет — но
    обработчик молча не сработает. Поэтому здесь принимаем правильное
    имя и пробрасываем его в нативный конструктор.
    """
    return ft.Dropdown(
        label=label,
        value=value,
        options=options or [],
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
        label_style=_label_style(),
        text_style=ft.TextStyle(
            color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL,
        ),
        hint_style=ft.TextStyle(
            color=Theme.TEXT_MUTED, size=Theme.SIZE_NORMAL,
        ),
        on_select=on_select,
    )


def styled_textfield(
    *,
    label: str,
    value: str = "",
    width: Optional[float] = 140,
    hint_text: Optional[str] = None,
) -> ft.TextField:
    """TextField с тёмным текстом и серыми рамками."""
    return ft.TextField(
        label=label,
        value=value,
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
        label_style=_label_style(),
        text_style=ft.TextStyle(
            color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL,
        ),
        hint_text=hint_text,
        hint_style=ft.TextStyle(
            color=Theme.TEXT_MUTED, size=Theme.SIZE_NORMAL,
        ),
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


def success_button(text: str, on_click) -> ft.FilledButton:
    return ft.FilledButton(
        content=ft.Text(
            text,
            color=Theme.TEXT_ON_PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        on_click=on_click,
        style=ft.ButtonStyle(
            bgcolor=Theme.SUCCESS,
            color=Theme.TEXT_ON_PRIMARY,
            overlay_color=Theme.SUCCESS_HOVER,
        ),
    )
