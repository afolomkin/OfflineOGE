"""Маршрутизация Flet-приложения OfflineOGE.

Использует штатный механизм ``ft.View`` + ``page.go(route)``. Каждый
экран — отдельный View с собственным ``route``. Сюда добавляем все
новые вью по мере миграции:

* ``/`` — главное окно (``fapp.views.main_view``)
* ``/stats`` — хаб «Статистика» (``fapp.views.stats_view``)
"""
from __future__ import annotations

import flet as ft

from fapp.views.main_view import build_main_view
from fapp.views.stats_view import build_stats_view


def install(page: ft.Page) -> None:
    """Регистрирует обработчики маршрутов на ``page`` и переходит на ``/``."""

    def on_route_change(_e: ft.RouteChangeEvent) -> None:
        route = page.route or "/"
        page.views.clear()
        if route == "/stats":
            page.views.append(build_stats_view(page))
        else:
            page.views.append(build_main_view(page))
        page.update()

    def on_view_pop(_e: ft.ViewPopEvent) -> None:
        # Системный «back» (Esc/жест) — возвращаемся на корневой роут.
        if page.views:
            page.views.pop()
        page.go("/")

    page.on_route_change = on_route_change
    page.on_view_pop = on_view_pop
    page.go("/")
