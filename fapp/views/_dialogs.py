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
    if dialog not in page.overlay:
        page.overlay.append(dialog)
    dialog.open = True
    _safe_page_update(page)


def close_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    """Закрывает диалог, не вызывая удалённых API."""
    dialog.open = False
    _safe_page_update(page)
    try:
        page.overlay.remove(dialog)
    except ValueError:
        pass
    _safe_page_update(page)


def show_snackbar(
    page: ft.Page,
    message: str,
    *,
    bgcolor: str | None = None,
    duration: int = 3500,
) -> None:
    """Показывает короткое уведомление снизу — безопасно во всех версиях."""
    bar = ft.SnackBar(
        content=ft.Row(
            [
                ft.Container(
                    width=8,
                    height=8,
                    bgcolor="#FFFFFF" if bgcolor else "#2563EB",
                    border_radius=99,
                ),
                ft.Text(
                    message,
                    color="#FFFFFF" if bgcolor else None,
                    weight=ft.FontWeight.W_600,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            tight=True,
        ),
        bgcolor=bgcolor,
        duration=duration,
        shape=ft.RoundedRectangleBorder(radius=14),
        behavior=ft.SnackBarBehavior.FLOATING,
        margin=ft.margin.only(left=24, right=24, bottom=24),
    )
    if bar not in page.overlay:
        page.overlay.append(bar)
    bar.open = True
    _safe_page_update(page)


def _safe_page_update(page: ft.Page) -> None:
    try:
        page.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp] page update skipped: {exc}")
