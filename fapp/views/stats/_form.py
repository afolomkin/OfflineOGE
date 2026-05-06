"""Стилизованные обёртки над ``ft.Dropdown`` / ``ft.TextField`` /
``ft.FilledButton`` для панелей хаба «Статистика».

Зачем: дефолтная Material-палитра Flet рисует label, текст подсказки и
рамку фокуса голубым на белом — на наших светлых панелях это почти
невидимо («голубой на белом»). Здесь собран один источник правды для
цвета текста, рамки, label и кнопок, который используют все стат-панели.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Optional

import flet as ft

from fapp.theme import Theme


def _label_style() -> ft.TextStyle:
    return ft.TextStyle(
        color=Theme.TEXT_SECONDARY,
        size=Theme.SIZE_SMALL,
        weight=ft.FontWeight.W_500,
    )


# Стиль самих пунктов выпадающего меню. Без него ``ft.DropdownOption(text=...)``
# рисуется тем же primary-цветом, что и label закрытого дропдауна — т.е. почти
# белым на белом, и пользователь физически не видит варианты выбора.
_OPTION_STYLE = ft.ButtonStyle(
    color=Theme.TEXT_PRIMARY,
    bgcolor=Theme.BG_PANEL,
    overlay_color=Theme.BG_HOVER,
    text_style=ft.TextStyle(
        color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL,
    ),
)


def styled_option(key: str, text: Optional[str] = None) -> ft.DropdownOption:
    """``ft.DropdownOption`` с тёмным текстом — единственный способ
    переопределить дефолтный голубой цвет пунктов в меню."""
    return ft.DropdownOption(key=key, text=text or key, style=_OPTION_STYLE)


def styled_options(keys: list[str]) -> list[ft.DropdownOption]:
    """Удобная пакетная обёртка."""
    return [styled_option(k) for k in keys]


def empty_option(text: str = "Нет данных") -> ft.DropdownOption:
    """Единый стиль пустого пункта для Dropdown."""
    return styled_option("", text)


def _ensure_option_style(opt: ft.DropdownOption) -> ft.DropdownOption:
    """Если у пункта нет явного ``style``, ставим наш ``_OPTION_STYLE``.

    Возвращаем тот же объект — Flet это допускает, и так мы не плодим
    лишних копий на каждом перерендере.
    """
    if opt.style is None:
        opt.style = _OPTION_STYLE
    return opt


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

    Дополнительно: всем переданным ``DropdownOption`` без явного ``style``
    выставляем ``_OPTION_STYLE`` (тёмный текст). Это лечит ситуацию, когда
    варианты в открытом меню рисуются почти белым на белом.
    """
    styled_opts = [_ensure_option_style(o) for o in (options or [])]
    return ft.Dropdown(
        label=label,
        value=value,
        options=styled_opts,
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
        ),
    )


def success_button(text: str, on_click: Callable) -> ft.FilledButton:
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
        ),
    )
