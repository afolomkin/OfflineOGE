"""Главное окно приложения на Flet (роут ``/``).

Зеркало ``app/_main_body.main()``: тёмный сайдбар слева (логотип +
кнопки «Тестирование» / «Статистика» / «Администратор» / «Выход»),
правая панель с графиком решаемости.

«Статистика» с Этапа 1.0 открывает Flet-вью ``/stats`` (см.
``fapp.views.stats_view``). Остальные пункты пока показывают
snackbar-заглушку — старый tk-UI остаётся доступен через
``python start.py``.
"""
from __future__ import annotations

import os
import sys

import flet as ft

from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.about_dialog import show_about
from fapp.views.charts_panel import build_charts_panel


def build_main_view(page: ft.Page) -> ft.View:
    """Возвращает Flet-View ``/`` (главный экран)."""

    # NB: title и размеры окна выставляются в `fapp.main._flet_target`
    # ДО роутинга, чтобы корректное окно гарантировалось даже при
    # ошибке здесь. Дублируем title только для случая «build_main_view
    # вызвали в обход main()» (в тестах/sandbox).
    page.title = f"Оффлайн ОГЭ — {state.vers}" if state.vers else "Оффлайн ОГЭ"

    logo_path = os.path.join(state.filepath, "logo.png") if state.filepath else ""
    if logo_path and os.path.exists(logo_path):
        logo_widget: ft.Control = ft.Image(
            src=logo_path,
            width=180,
            height=180,
            fit=ft.BoxFit.CONTAIN,
        )
    else:
        logo_widget = ft.Container(width=180, height=180)

    logo_block = ft.Container(
        content=ft.Column(
            [
                logo_widget,
                ft.Text(
                    "Оффлайн ОГЭ",
                    size=Theme.SIZE_XLARGE,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.SIDEBAR_TEXT,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=4,
        ),
        on_click=lambda _e: show_about(page),
        ink=True,
        padding=ft.padding.symmetric(vertical=14),
    )

    def sidebar_button(label: str, on_click) -> ft.Control:
        return ft.Container(
            content=ft.Text(
                f"  {label}",
                size=Theme.SIZE_LARGE,
                color=Theme.SIDEBAR_TEXT,
                weight=ft.FontWeight.W_500,
            ),
            padding=ft.padding.symmetric(horizontal=20, vertical=14),
            bgcolor=Theme.SIDEBAR,
            on_click=on_click,
            ink=True,
            on_hover=_make_hover_handler(),
        )

    snack_msg = (
        "Этот раздел переедет на Flet в следующем PR. "
        "Используйте классический запуск `python start.py` для полного UI."
    )

    def stub_handler(_e: ft.ControlEvent) -> None:
        show_snackbar(page, snack_msg, bgcolor=Theme.PRIMARY)

    def open_stats(_e: ft.ControlEvent) -> None:
        page.go("/stats")

    def exit_handler(_e: ft.ControlEvent) -> None:
        # ``page.window.close()`` в новых версиях Flet — корутина и при
        # синхронном вызове только пишет RuntimeWarning. Достаточно
        # завершить процесс — Flutter-окно закроется вместе с ним.
        sys.exit(0)

    sidebar = ft.Container(
        content=ft.Column(
            [
                logo_block,
                ft.Container(height=8),
                sidebar_button("Тестирование", stub_handler),
                sidebar_button("Статистика", open_stats),
                sidebar_button("Администратор", stub_handler),
                ft.Container(expand=True),
                sidebar_button("Выход", exit_handler),
            ],
            spacing=2,
            expand=True,
        ),
        width=320,
        bgcolor=Theme.SIDEBAR,
        padding=ft.padding.only(top=8, bottom=8),
    )

    right_panel = build_charts_panel()

    layout = ft.Row(
        [sidebar, right_panel],
        expand=True,
        spacing=0,
        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
    )

    # Оборачиваем layout в Container с явным `expand=True`. В новых
    # сборках Flet (Flutter-embedder ≥ 0.27 / 1.x) `ft.View` рендерит
    # свои `controls` через внутренний Column, который НЕ пробрасывает
    # `expand` дочерним элементам автоматически — без этой обёртки
    # `Row(expand=True)` получает 0 высоты, и окно остаётся пустым.
    return ft.View(
        route="/",
        controls=[ft.Container(content=layout, expand=True)],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_BASE,
    )


def _make_hover_handler():
    """Возвращает обработчик ``on_hover`` для кнопки сайдбара —
    подсвечивает фон при наведении (имитация ``CTkButton``)."""

    def on_hover(e: ft.HoverEvent) -> None:
        container: ft.Container = e.control  # type: ignore[assignment]
        container.bgcolor = Theme.SIDEBAR_HOVER if e.data == "true" else Theme.SIDEBAR
        container.update()

    return on_hover
