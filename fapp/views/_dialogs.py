"""Кросс-версионные обёртки для диалогов и snackbar Flet.

В flet 0.21–0.24 был ``page.show_dialog(...)`` / ``page.pop_dialog()``.
В flet 0.25+ их переименовали в ``page.open(...)`` / ``page.close(...)``.
В ещё более новых сборках на Flutter-engine оба ломаются по-разному в
зависимости от платформы, и единственный безусловно-работающий путь —
``page.overlay.append(...)`` + ``dialog.open = True``.

Здесь — единое место, чтобы остальной код мог писать
``open_dialog(page, dialog)`` / ``close_dialog(page, dialog)`` и не
думать о версии Flet.
"""
from __future__ import annotations

import flet as ft


def open_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    """Открывает ``ft.AlertDialog`` на странице, не падая на разных версиях Flet."""
    # 1) Самый универсальный путь — overlay (работает с 0.21+ и в 1.x).
    if dialog not in page.overlay:
        page.overlay.append(dialog)
    dialog.open = True
    page.update()


def close_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    """Закрывает диалог, не вызывая удалённых API."""
    dialog.open = False
    page.update()


def show_snackbar(page: ft.Page, message: str, *, bgcolor: str | None = None) -> None:
    """Показывает короткое уведомление снизу — безопасно во всех версиях."""
    bar = ft.SnackBar(content=ft.Text(message), bgcolor=bgcolor) if bgcolor else ft.SnackBar(content=ft.Text(message))
    if bar not in page.overlay:
        page.overlay.append(bar)
    bar.open = True
    page.update()
