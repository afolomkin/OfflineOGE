"""Placeholder для ещё не мигрированных подэкранов «Статистики».

Вместо пустого экрана показываем человеку, какой раздел он открыл и
куда пока пойти за полным функционалом (`python start.py`). Всегда
живёт в одном месте — когда панель будет переписана на Flet, она
просто перестанет звать ``build_stub_panel`` и станет полноценной.
"""
from __future__ import annotations

import flet as ft

from fapp import icons
from fapp.theme import Theme


def build_stub_panel(title: str, description: str = "") -> ft.Control:
    """Возвращает контейнер с надписью «В разработке»."""
    body = ft.Column(
        [
            ft.Icon(
                icon=icons.CONSTRUCTION,
                size=64,
                color=Theme.PRIMARY,
            ),
            ft.Text(
                title,
                size=Theme.SIZE_XLARGE,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Text(
                description or "Этот раздел будет перенесён на Flet в одном из следующих PR.",
                size=Theme.SIZE_NORMAL,
                color=Theme.TEXT_SECONDARY,
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Container(height=8),
            ft.Container(
                content=ft.Text(
                    "Полный функционал доступен в классическом UI: python start.py",
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_TERTIARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                bgcolor=Theme.BG_SUBTLE,
                padding=ft.padding.symmetric(horizontal=16, vertical=10),
                border_radius=8,
                border=ft.border.all(1, Theme.BORDER),
            ),
        ],
        spacing=12,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        tight=True,
    )
    return ft.Container(
        content=body,
        alignment=ft.Alignment.CENTER,
        bgcolor=Theme.BG_PANEL,
        expand=True,
        padding=ft.padding.all(40),
    )
