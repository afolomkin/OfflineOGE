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

NB: в новых сборках Flet (Flutter-embedder ≥ 0.27 / 1.x) первичный
``page.go("/")`` **может не триггерить** ``on_route_change``, если
``page.route`` уже равен ``"/"``. Поэтому первичный render мы вызываем
**напрямую**, не полагаясь на ``page.go`` — иначе окно так и
останется пустым с дефолтным заголовком «flet».
"""
from __future__ import annotations

import sys
import threading
import time
import traceback

import flet as ft

from fapp.theme import Theme
from fapp.views._loading import loading_panel


def _warm_matplotlib() -> None:
    """Фоновый прогрев matplotlib — чтобы первый заход в
    статистику/админку не ждал 1–3 с на импорт."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: F401
        from matplotlib.figure import Figure  # noqa: F401
    except Exception:
        pass


def _fallback_view(error: BaseException) -> ft.View:
    """View-заглушка с трассировкой, если рендер главного экрана упал.

    Лучше показать пользователю сам Python-traceback в окне, чем
    оставить пустую серую заливку без единой подсказки.
    """
    tb = "".join(traceback.format_exception(error)).rstrip()
    return ft.View(
        route="/__error__",
        controls=[
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            "Не удалось построить главный экран",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                            color=Theme.DANGER_HOVER,
                        ),
                        ft.Text(
                            "Скопируйте текст ниже и пришлите его в чат:",
                            size=14,
                            color=Theme.TEXT_SECONDARY,
                        ),
                        ft.Container(
                            content=ft.Text(
                                tb,
                                size=12,
                                color=Theme.TEXT_PRIMARY,
                                selectable=True,
                                # font_family removed (unsupported in Flet 0.84+)
                            ),
                            padding=ft.padding.all(12),
                            bgcolor=Theme.BG_CARD,
                            border_radius=6,
                        ),
                    ],
                    spacing=12,
                    scroll=ft.ScrollMode.AUTO,
                ),
                padding=ft.padding.all(24),
                expand=True,
            ),
        ],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_PANEL,
    )


def _route_loading_view(route: str, title: str) -> ft.View:
    return ft.View(
        route=route,
        controls=[
            ft.Container(
                content=loading_panel(title, "Готовим экран на слабом ПК."),
                bgcolor=Theme.BG_BASE,
                expand=True,
            )
        ],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_BASE,
    )


def install(page: ft.Page) -> None:
    """Регистрирует обработчики маршрутов на ``page`` и сразу рендерит ``page.route``."""

    def render(route: str | None) -> None:
        t0 = time.perf_counter()
        active = (route or page.route or "/") or "/"
        print(f"[fapp.router] render route={active!r}", file=sys.stderr)
        try:
            from fapp.views.main_view import build_main_view

            page.views.clear()
            page.views.append(build_main_view(page))
            if active == "/testing":
                page.views.append(_route_loading_view("/testing", "Загрузка тестирования..."))
                page.update()
                from fapp.views.testing_view import build_testing_view

                page.views.pop()
                page.views.append(build_testing_view(page))
            elif active == "/stats":
                page.views.append(_route_loading_view("/stats", "Открываем статистику..."))
                page.update()
                from fapp.views.stats_view import build_stats_view

                page.views.pop()
                page.views.append(build_stats_view(page))
            elif active == "/admin":
                page.views.append(_route_loading_view("/admin", "Открываем админ-панель..."))
                page.update()
                from fapp.views.admin import build_admin_view

                page.views.pop()
                page.views.append(build_admin_view(page))
        except Exception as exc:  # pragma: no cover — диагностика на проде
            traceback.print_exc()
            page.views.clear()
            page.views.append(_fallback_view(exc))
        page.update()
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"[perf] render {active}: {elapsed:.0f}ms", file=sys.stderr)

    def on_route_change(_e: object) -> None:
        # В разных версиях Flet `_e` может быть либо строкой, либо
        # объектом события — берём актуальный route напрямую с page.
        render(page.route)

    def on_view_pop(_e: object) -> None:
        # Системный «back»: снимаем верхний View и идём на роут оставшегося.
        if len(page.views) > 1:
            page.views.pop()
        top_view = page.views[-1] if page.views else None
        target_route = (top_view.route if top_view and top_view.route else "/") or "/"
        page.go(target_route)

    page.on_route_change = on_route_change
    page.on_view_pop = on_view_pop

    # Первичный рендер — НЕ через `page.go("/")`. В новых сборках Flet
    # этот вызов не триггерит `on_route_change`, если `page.route` уже
    # равен "/", и окно остаётся пустым. Поэтому рисуем напрямую.
    render(page.route or "/")

    # Фоновый прогрев matplotlib (после отрисовки интерфейса).
    threading.Thread(target=_warm_matplotlib, daemon=True).start()
