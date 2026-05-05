"""Маршрутизация Flet-приложения OfflineOGE.

Использует штатный механизм ``ft.View`` + ``page.go(route)``. Каждый
экран — отдельный View с собственным ``route``. Сюда добавляем все
новые вью по мере миграции:

* ``/`` — главное окно (``fapp.views.main_view``)
* ``/stats`` — хаб «Статистика» (``fapp.views.stats_view``)

Стек View'ов мы всегда выстраиваем **сверху вниз**: корневой ``/``
обязательно лежит в основании, любой sub-route — поверх. Это
каноничный паттерн Flet routing, и он избавляет нас от ошибки
``embedder.cc 'FlutterEngineRemoveView' returned 'kInvalidArguments'``,
которая возникает в новых сборках Flet, если попытаться удалить
implicit view (например, очисткой ``page.views`` в момент, когда
sub-view уже не на стеке).
"""
from __future__ import annotations

import flet as ft

from fapp.views.main_view import build_main_view
from fapp.views.stats_view import build_stats_view


def install(page: ft.Page) -> None:
    """Регистрирует обработчики маршрутов на ``page`` и переходит на ``/``."""

    def on_route_change(_e: ft.RouteChangeEvent) -> None:
        route = page.route or "/"
        # Каноничный Flet-паттерн: всегда первым кладём `/`, и только
        # потом — sub-view. Так стек никогда не оказывается пустым,
        # и Flutter-embedder не пытается удалить implicit view.
        page.views.clear()
        page.views.append(build_main_view(page))
        if route == "/stats":
            page.views.append(build_stats_view(page))
        page.update()

    def on_view_pop(_e: ft.ViewPopEvent) -> None:
        # Системный «back» (Esc/жест/закрытие модалки): снимаем верхний
        # View и переходим на роут оставшегося — обычно это `/`.
        if len(page.views) > 1:
            page.views.pop()
        top_view = page.views[-1] if page.views else None
        target_route = top_view.route if top_view and top_view.route else "/"
        page.go(target_route)

    page.on_route_change = on_route_change
    page.on_view_pop = on_view_pop
    page.go("/")
