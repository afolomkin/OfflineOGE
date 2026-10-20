"""Стилизованная заглушка для разделов администратора, ещё не переехавших на Flet.

Используется в ``admin_view.py`` для пунктов сайдбара, которые в
tkinter-версии открывают отдельные ``Toplevel``-окна
(``StudentsEditorWindow``, ``SkillLabeler``, ``AnswersEditorDialog`` и т.д.).
До тех пор, пока эти модули не мигрируют на Flet, мы показываем единый
визуально согласованный плейсхолдер с пояснением.
"""
from __future__ import annotations

import flet as ft

from fapp import icons
from fapp.theme import Theme


def build_stub_panel(title: str, hint: str) -> ft.Control:
    """Возвращает карточку-плейсхолдер для не-мигрированных разделов."""
    return ft.Container(
        content=ft.Column(
            [
                ft.Container(expand=True),
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Icon(
                                icons.CONSTRUCTION,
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
                                hint or "Этот раздел будет доступен позже.",
                                size=Theme.SIZE_NORMAL,
                                color=Theme.TEXT_TERTIARY,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            ft.Container(height=8),
                            ft.Text(
                                "Запустите `python start.py` для классического "
                                "tkinter-интерфейса этого раздела.",
                                size=Theme.SIZE_SMALL,
                                color=Theme.TEXT_MUTED,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=10,
                        tight=True,
                    ),
                    padding=ft.padding.all(32),
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.all(1, Theme.BORDER),
                    border_radius=12,
                    width=520,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
        ),
        expand=True,
        bgcolor=Theme.BG_BASE,
        padding=ft.padding.all(24),
    )
