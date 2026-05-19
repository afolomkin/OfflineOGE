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

import sys
import traceback

import flet as ft

from fapp.theme import Theme


def open_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    """Открывает ``ft.AlertDialog`` на странице, не падая на разных версиях Flet."""
    if dialog not in page.overlay:
        page.overlay.append(dialog)
    dialog.open = True
    _safe_page_update(page, "open_dialog")


def close_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    """Закрывает диалог любым доступным способом."""
    # 1 — page.close (flet >= 0.25)
    try:
        if hasattr(page, "close") and callable(page.close):
            page.close(dialog)
            return
    except Exception:
        pass
    # 2 — dialog.open = False + page.update
    try:
        dialog.open = False
    except Exception:
        pass
    try:
        _safe_page_update(page, "close_dialog")
    except Exception:
        pass
    # 3 — page.dialog = None (flet < 0.25)
    try:
        page.dialog = None
        _safe_page_update(page, "close_dialog_v3")
        return
    except Exception:
        pass
    # 4 — удалить из overlay вручную
    try:
        while dialog in page.overlay:
            page.overlay.remove(dialog)
    except Exception:
        pass
    try:
        _safe_page_update(page, "close_dialog_v4")
    except Exception:
        pass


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
                    bgcolor=Theme.TEXT_ON_PRIMARY if bgcolor else Theme.SNACKBAR_DEFAULT,
                    border_radius=99,
                ),
                ft.Text(
                    message,
                    color=Theme.TEXT_ON_PRIMARY if bgcolor else None,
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
    _safe_page_update(page, "show_snackbar")


def _safe_page_update(page: ft.Page, context: str = "page_update") -> bool:
    try:
        page.update()
        return True
    except Exception as exc:  # pragma: no cover — defensive
        print(
            f"[fapp] page update skipped in {context}: "
            f"{type(exc).__name__}: {exc}; route={page.route!r}; "
            f"overlay={len(page.overlay)}",
            file=sys.stderr,
        )
        traceback.print_exc()
        return False
