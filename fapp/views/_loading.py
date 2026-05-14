"""Лёгкие индикаторы загрузки для Flet UI."""
from __future__ import annotations

import flet as ft

from fapp.theme import Theme


def loading_panel(
    title: str = "Загрузка...",
    subtitle: str = "Подождите несколько секунд.",
) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.ProgressRing(width=34, height=34, stroke_width=3, color=Theme.PRIMARY),
                ft.Text(
                    title,
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    subtitle,
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=10,
        ),
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(32),
        expand=True,
    )


def skeleton_lines(count: int = 4) -> ft.Control:
    return ft.Column(
        [
            ft.Container(
                height=14,
                width=220 if i == 0 else 320,
                border_radius=999,
                bgcolor=Theme.BG_SUBTLE,
                animate_opacity=ft.Animation(700, ft.AnimationCurve.EASE_IN_OUT),
                opacity=0.65,
            )
            for i in range(count)
        ],
        spacing=12,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )
