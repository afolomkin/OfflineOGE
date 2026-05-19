"""Главное окно приложения на Flet (роут ``/``).

Зеркало ``app/_main_body.main()`` + ``app/ui/main_panel.py``, но
переписано под Flet:

* **Native title bar скрыт** (``page.window.title_bar_hidden = True``) —
  как в старом tk-UI через ``overrideredirect(True)``. Перетаскивание
  окна делается через ``ft.WindowDragArea`` поверх info-баннера;
  свернуть/развернуть/закрыть — три ``IconButton`` справа в нём.

* **Слева** — тёмный сайдбар (Fluent navigation rail): кликабельный
  логотип + три раздела (Тестирование / Статистика / Администратор)
  + footer с названием организации + кнопка «Выход». Каждая кнопка
  имеет тонкую полоску-индикатор слева; при наведении плавно
  подсвечивается, при клике коротко вспыхивает оранжевым (то же
  поведение, что в старом ``app/_main_body.py`` через
  ``ind.configure(bg=...)`` + ``after(180, ...)``).

* **Сверху справа** — info-баннер с агрегатами:
  «Заданий в тренажёре: N. Самый трудолюбивый: ФИ (M шт). Тестов
  пройдено: K. Версия V.» — точная копия ``info_label`` из
  ``app/ui/main_panel.py`` строки 587. Числа считает
  ``fapp.services.stats.compute_top_bar_stats`` (UI-нейтрально,
  без tkinter).

* **Справа снизу** — сводка статистики: 2×3 сетка карточек, по одной
  на каждый из 6 подграфов старого ``MainPanel``. Сейчас живая только
  верхняя левая («Решаемость заданий» через ``ft.BarChart``); остальные
  пять — стилизованные placeholder-карточки.

Все маршруты:

* «Статистика» → ``/stats`` (Flet hub, см. ``fapp.views.stats_view``).
* «Тестирование» / «Администратор» → snackbar-заглушка («запустите
  ``python start.py``» — старый tk-UI всё ещё доступен).
* «Выход» → ``sys.exit(0)``.
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from typing import Callable

import flet as ft

from fapp import icons
from fapp.services.stats import (
    get_cached_main_dashboard_stats,
    get_main_dashboard_stats,
    compute_top_bar_stats,
)
from fapp.state import state
from fapp.theme import Theme
from fapp.views._loading import skeleton_lines
from fapp.views.about_dialog import show_about

# Счётчик перестроений главной вью — для отмены старых асинхронных задач
# при навигации (пользователь ушёл со страницы, пока грузились графики).
_view_build_id: int = 0


def _run_page_task(page: ft.Page, handler, *args, **kwargs) -> None:
    try:
        page.run_task(handler, *args, **kwargs)
    except Exception:
        try:
            asyncio.create_task(handler(*args, **kwargs))
        except RuntimeError:
            pass


def _safe_page_update(page: ft.Page) -> None:
    try:
        page.update()
    except Exception:
        pass


# ----------------------------------------------------------------------- sidebar

SIDEBAR_WIDTH = 320
LOGO_SIZE = 180
INDICATOR_WIDTH = 4
BUTTON_HEIGHT = 52  # явная высота — без неё в новых Flet кнопка схлопывается
BUTTON_HPAD = 20
BUTTON_FLASH_MS = 220
HOVER_ANIM_MS = 220  # длительность ховер-перехода (Win11-«fluent» 200-250 мс)

TOP_BAR_HEIGHT = 40


def _hover_state(e: ft.ControlEvent) -> bool:
    """Достаём ``hovering``-флаг из ``HoverEvent`` совместимо с двумя API.

    * **Flet ≤ 0.24**: ``e.data`` — строка ``"true"`` / ``"false"``.
    * **Flet ≥ 0.27 / 1.x**: ``e.data`` — bool ``True`` / ``False``
      (см. ``flet/controls/material/text_button.py``: «The ``data``
      property of the event handler argument is ``True`` when cursor
      enters and ``False`` when it exits»).

    Без этой нормализации ``e.data == "true"`` на новых Flet
    **всегда False**, и ховер визуально не срабатывает — ровно та
    регрессия, которую видно у пользователя на скрине Этапа 1.3.1.
    """
    if isinstance(e.data, bool):
        return e.data
    if isinstance(e.data, str):
        return e.data.strip().lower() == "true"
    return bool(e.data)


def _build_logo(page: ft.Page) -> ft.Control:
    """Кликабельный логотип + название «Оффлайн ОГЭ» в шапке сайдбара.

    Картинка ``logo.png`` грузится из ``state.filepath``; если файла
    нет — рисуем кружок-плейсхолдер, чтобы вертикальный ритм сайдбара
    не «прыгал».

    Лого + подпись центрированы по горизонтали через внешний ``Row`` с
    ``MainAxisAlignment.CENTER`` — без этого контейнер берёт натуральную
    ширину лого (180 px) и визуально съезжает в левый край 320-пиксельного
    сайдбара и смотрится «слева» относительно кнопок (баг этапа 1.3.2,
    жалоба пользователя). Версию под лого больше не пишем — она уже есть
    в info-полосе сверху.
    """
    logo_path = os.path.join(state.filepath, "logo.png") if state.filepath else ""
    if logo_path and os.path.exists(logo_path):
        logo_widget: ft.Control = ft.Image(
            src=logo_path,
            width=LOGO_SIZE,
            height=LOGO_SIZE,
            fit=ft.BoxFit.CONTAIN,
        )
    else:
        logo_widget = ft.Container(
            width=LOGO_SIZE,
            height=LOGO_SIZE,
            border_radius=LOGO_SIZE // 2,
            bgcolor=Theme.SIDEBAR_HOVER,
            content=ft.Text(
                "ОГЭ",
                size=Theme.SIZE_XXLARGE,
                weight=ft.FontWeight.BOLD,
                color=Theme.SIDEBAR_TEXT,
                text_align=ft.TextAlign.CENTER,
            ),
            alignment=ft.Alignment.CENTER,
        )

    clickable = ft.Container(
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
            tight=True,
        ),
        on_click=lambda _e: show_about(page),
        ink=True,
        padding=ft.padding.symmetric(vertical=14, horizontal=10),
        tooltip="О программе",
        border_radius=8,
    )

    # Row растягивается на всю ширину сайдбара и центрирует кликабельный
    # блок с лого+подписью по MainAxis (горизонталь) — этого достаточно и в
    # старых, и в новых Flet, даже если родительский Column по дефолту
    # лево-выравнивает детей (CrossAxisAlignment.START).
    return ft.Row(
        [clickable],
        alignment=ft.MainAxisAlignment.CENTER,
    )


def _sidebar_button(
    page: ft.Page,
    icon: str,
    label: str,
    on_click: Callable[[ft.ControlEvent], None],
) -> ft.Control:
    """Кнопка раздела сайдбара с indicator-полоской слева.

    Высота кнопки задаётся **явно** (``BUTTON_HEIGHT``): без этого в
    новых Flet (Flutter ≥ 0.27) Container/Row внутри Column схлопываются
    до 0 px высоты, и кнопки становятся невидимыми. Индикатор
    подсвечивается ``SIDEBAR_INDICATOR`` при наведении и **коротко
    вспыхивает ``WARNING``** (220 мс) при клике — то же поведение,
    что было в ``app/_main_body.py``.
    """
    indicator = ft.Container(
        width=INDICATOR_WIDTH,
        bgcolor=Theme.SIDEBAR,
        # Анимация смены цвета — приятный fluent-вкус.
        animate=ft.Animation(
            duration=HOVER_ANIM_MS, curve=ft.AnimationCurve.EASE_OUT
        ),
    )

    # NB: ft.Icon в новых Flet принимает иконку как позиционный аргумент
    # (``icon=``), а не ``name=`` (был в 0.21–0.24). Передаём позиционно —
    # совместимо с обеими версиями.
    icon_widget = ft.Icon(
        icon,
        size=Theme.SIZE_XLARGE,
        color=Theme.SIDEBAR_TEXT,
    )

    label_text = ft.Text(
        label,
        size=Theme.SIZE_LARGE,
        color=Theme.SIDEBAR_TEXT,
        weight=ft.FontWeight.W_500,
    )

    body = ft.Container(
        content=ft.Row(
            [icon_widget, label_text],
            spacing=14,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.only(left=BUTTON_HPAD, right=BUTTON_HPAD),
        bgcolor=Theme.SIDEBAR,
        animate=ft.Animation(
            duration=HOVER_ANIM_MS, curve=ft.AnimationCurve.EASE_OUT
        ),
        expand=True,
        # Текст центрируем по вертикали через alignment, без vertical=padding.
        alignment=ft.Alignment.CENTER_LEFT,
    )

    def _flash_indicator() -> None:
        """Подсвечивает индикатор оранжевым на ``BUTTON_FLASH_MS`` мс."""
        try:
            indicator.bgcolor = Theme.WARNING
            indicator.update()
        except Exception:
            return

        def reset() -> None:
            time.sleep(BUTTON_FLASH_MS / 1000)
            try:
                indicator.bgcolor = Theme.SIDEBAR
                indicator.update()
            except Exception:
                pass

        threading.Thread(target=reset, daemon=True).start()

    def _on_click(e: ft.ControlEvent) -> None:
        _flash_indicator()
        on_click(e)

    def _on_hover(e: ft.ControlEvent) -> None:
        hovering = _hover_state(e)
        # Body: мягкий Win11-style ``#3D3D3D`` overlay поверх базового
        # ``#2B2B2B`` — заметно, но не «кричит» как полная заливка blue.
        body.bgcolor = Theme.SIDEBAR_HOVER if hovering else Theme.SIDEBAR
        # Indicator: синий акцент при наведении (он же ``warning``-flash
        # при клике — оранжевый, см. ``_flash_indicator``).
        indicator.bgcolor = Theme.SIDEBAR_INDICATOR if hovering else Theme.SIDEBAR
        # Иконка слегка перекрашивается в синий при наведении — даёт
        # тот самый «fluent»-glow, который пользователь видел в Win11/Chrome.
        try:
            icon_widget.color = Theme.PRIMARY if hovering else Theme.SIDEBAR_TEXT
            icon_widget.update()
        except Exception:
            pass
        body.update()
        indicator.update()

    return ft.Container(
        # Явная высота — без неё кнопка схлопывается до 0 в новых Flet.
        height=BUTTON_HEIGHT,
        content=ft.Row(
            [indicator, body],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
        on_click=_on_click,
        on_hover=_on_hover,
        ink=True,
        bgcolor=Theme.SIDEBAR,
    )


def _build_organization_footer() -> ft.Control:
    """Подпись с названием организации в самом низу сайдбара.

    Если ``organization_name`` не задан в БД ``settings`` — отдаём
    «пустой» Container, чтобы вертикальный отступ всё равно работал.
    """
    org_name = state.organization_name
    if not org_name:
        return ft.Container(height=0)
    return ft.Container(
        content=ft.Text(
            org_name,
            size=Theme.SIZE_SMALL,
            color=Theme.SIDEBAR_TEXT_MUTED,
            text_align=ft.TextAlign.CENTER,
            max_lines=3,
            overflow=ft.TextOverflow.ELLIPSIS,
        ),
        padding=ft.padding.symmetric(horizontal=12, vertical=10),
        alignment=ft.Alignment.CENTER,
    )


def _build_sidebar(page: ft.Page) -> ft.Control:
    """Собирает левый навигационный рельс главного окна.

    Структура: логотип / разделитель / 3 раздела / spacer / организация /
    разделитель / Выход.
    """

    def open_stats(_e: ft.ControlEvent) -> None:
        page.go("/stats")

    def open_testing(_e: ft.ControlEvent) -> None:
        page.go("/testing")

    def open_admin(_e: ft.ControlEvent) -> None:
        page.go("/admin")

    def exit_handler(_e: ft.ControlEvent) -> None:
        # ``page.window.close()`` в новых версиях Flet — корутина и при
        # синхронном вызове только пишет RuntimeWarning. Достаточно
        # завершить процесс — Flutter-окно закроется вместе с ним.
        sys.exit(0)

    items: list[ft.Control] = [
        _build_logo(page),
        ft.Divider(height=1, thickness=1, color=Theme.DARK_DIVIDER),
        ft.Container(height=8),
        _sidebar_button(page, icons.PLAY_CIRCLE_OUTLINE, "Тестирование", open_testing),
        _sidebar_button(page, icons.QUERY_STATS, "Статистика", open_stats),
        _sidebar_button(
            page, icons.ADMIN_PANEL_SETTINGS_OUTLINED, "Администратор", open_admin
        ),
        ft.Container(expand=True),
        _build_organization_footer(),
        ft.Divider(height=1, thickness=1, color=Theme.DARK_DIVIDER),
        _sidebar_button(page, icons.LOGOUT, "Выход", exit_handler),
    ]

    return ft.Container(
        content=ft.Column(
            items,
            spacing=2,
            expand=True,
        ),
        width=SIDEBAR_WIDTH,
        bgcolor=Theme.SIDEBAR,
        padding=ft.padding.only(top=8, bottom=8),
    )


# ----------------------------------------------------------------------- top bar

def _window_button(
    icon: str,
    tooltip: str,
    on_click: Callable[[ft.ControlEvent], None],
    *,
    danger: bool = False,
) -> ft.Control:
    """Тонкая иконочная кнопка для управления окном (свернуть/закрыть).

    Имитация Windows-style title-bar buttons: 46×TOP_BAR_HEIGHT,
    подсветка фона при наведении (красная для «закрыть», серая
    для «свернуть/развернуть»).
    """
    hover_bg = Theme.DANGER if danger else Theme.DARK_HOVER

    def _on_hover(e: ft.ControlEvent) -> None:
        cont: ft.Container = e.control  # type: ignore[assignment]
        cont.bgcolor = hover_bg if _hover_state(e) else "transparent"
        cont.update()

    return ft.Container(
        content=ft.Icon(icon, size=Theme.SIZE_NORMAL, color=Theme.SIDEBAR_TEXT),
        width=46,
        height=TOP_BAR_HEIGHT,
        alignment=ft.Alignment.CENTER,
        on_click=on_click,
        on_hover=_on_hover,
        bgcolor="transparent",
        animate=ft.Animation(duration=120, curve=ft.AnimationCurve.EASE_OUT),
        tooltip=tooltip,
    )


def _build_top_bar(page: ft.Page) -> ft.Control:
    """Тёмная info-полоска поверх правой панели + кастомные window-кнопки.

    Зеркало ``info_label`` из ``app/ui/main_panel.py`` (строка 587),
    но дополнительно служит «title bar» для окна (мы скрываем native
    title-bar). Делится на три зоны:

    * ``WindowDragArea`` со статистикой (большая часть полосы) — за неё
      пользователь тащит окно.
    * Свернуть / Развернуть-восстановить / Закрыть — справа.
    """
    info_label = ft.Text(
        "Загружаем сводку...",
        size=Theme.SIZE_SMALL,
        color=Theme.SIDEBAR_TEXT,
        weight=ft.FontWeight.W_500,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
        expand=True,
    )

    build_id = _view_build_id

    async def load_top_bar_stats() -> None:
        await asyncio.sleep(0.05)
        if build_id != _view_build_id:
            return
        cached = get_cached_main_dashboard_stats(state.filepath)
        if cached is not None:
            stats = cached.top_bar
        else:
            stats = await asyncio.to_thread(compute_top_bar_stats, state.filepath)
            state.extra["top_bar_stats"] = stats
        task_count = state.task_count or stats.task_count
        info_label.value = (
            f"Заданий в тренажёре: {task_count}. "
            f"Самый трудолюбивый: {stats.top_student_name} "
            f"({stats.top_student_tests} шт). "
            f"Тестов пройдено: {stats.total_tests}. "
            f"{state.vers}".strip()
        )
        try:
            info_label.update()
        except Exception:
            pass

    _run_page_task(page, load_top_bar_stats)

    drag_zone = ft.WindowDragArea(
        content=ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        icons.DASHBOARD,
                        size=Theme.SIZE_NORMAL,
                        color=Theme.PRIMARY,
                    ),
                    info_label,
                ],
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                expand=True,
            ),
            padding=ft.padding.symmetric(horizontal=16),
            height=TOP_BAR_HEIGHT,
            bgcolor=Theme.SIDEBAR,
        ),
        expand=True,
    )

    def minimize(_e: ft.ControlEvent) -> None:
        try:
            page.window.minimized = True
            page.update()
        except Exception:
            pass

    # «Развернуть/восстановить» — переключатель `maximized`.
    def toggle_max(_e: ft.ControlEvent) -> None:
        try:
            page.window.maximized = not bool(getattr(page.window, "maximized", False))
            page.update()
        except Exception:
            pass

    def close_app(_e: ft.ControlEvent) -> None:
        sys.exit(0)

    controls = ft.Row(
        [
            _window_button(icons.REMOVE, "Свернуть", minimize),
            _window_button(icons.CROP_SQUARE, "Развернуть/восстановить", toggle_max),
            _window_button(icons.CLOSE, "Закрыть", close_app, danger=True),
        ],
        spacing=0,
    )

    return ft.Container(
        content=ft.Row(
            [drag_zone, controls],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
        height=TOP_BAR_HEIGHT,
        bgcolor=Theme.SIDEBAR,
    )


# ----------------------------------------------------------------------- right grid

def _chart_card(
    title: str,
    icon: str,
    body: ft.Control,
    *,
    accent: str = Theme.PRIMARY,
) -> ft.Control:
    """Карточка-обёртка для каждого подграфа правой панели.

    Состоит из шапки (иконка + заголовок) и тела (``body``). Применяется
    и к живым графикам, и к placeholder'ам — благодаря этому 6 ячеек
    выглядят однотипно, симметрично и «гармонично».
    """
    header = ft.Container(
        content=ft.Row(
            [
                ft.Icon(icon, color=accent, size=Theme.SIZE_LARGE),
                ft.Text(
                    title,
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=14, vertical=10),
        bgcolor=Theme.PRIMARY_LIGHT,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column(
            [
                header,
                ft.Container(content=body, expand=True, padding=10),
            ],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border_radius=10,
        border=ft.border.all(1, Theme.BORDER),
        shadow=ft.BoxShadow(
            spread_radius=0,
            blur_radius=8,
            color="#1F00000F",  # ~6 % чёрного
            offset=ft.Offset(0, 2),
        ),
        expand=True,
    )


def _loading_chart() -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.ProgressRing(width=26, height=26, stroke_width=3, color=Theme.PRIMARY),
                ft.Text(
                    "Загрузка графика...",
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                ),
                skeleton_lines(3),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=10,
        ),
        alignment=ft.Alignment.CENTER,
        expand=True,
    )


def _warming_chart() -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                skeleton_lines(4),
                ft.Text(
                    "Готовим данные...",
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
        expand=True,
    )


def _no_data_chart() -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.Icon(icons.INSIGHTS, size=36, color=Theme.TEXT_MUTED),
                ft.Text(
                    "Ошибка загрузки",
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=8,
        ),
        alignment=ft.Alignment.CENTER,
        expand=True,
    )


def _build_charts_grid(page: ft.Page) -> ft.Control:
    """Собирает 2×3 сетку карточек правой панели.

    Все 6 ячеек — живые графики (см. ``fapp.views.main_charts``).
    Логика 1:1 с оригинальным «Старым MainPanel» (``ax1``..``ax6``),
    но отрисовка нативная через ``flet_charts``.
    """
    state.extra.pop("main_dashboard_stats", None)
    state.extra.pop("main_dashboard_stats_key", None)
    cached_dashboard = get_cached_main_dashboard_stats(state.filepath)
    initial_chart = _loading_chart if cached_dashboard is not None else _warming_chart
    chart_slots = [ft.Container(content=initial_chart(), expand=True) for _ in range(6)]

    cells: list[ft.Control] = [
        _chart_card(
            "Решаемость заданий",
            icons.BAR_CHART,
            chart_slots[0],
            accent=Theme.PRIMARY,
        ),
        _chart_card(
            "Топ учеников (рейтинг)",
            icons.EMOJI_EVENTS,
            chart_slots[1],
            accent=Theme.SUCCESS,
        ),
        _chart_card(
            "Средний балл / тесты по классам",
            icons.SCHOOL,
            chart_slots[2],
            accent=Theme.INFO,
        ),
        _chart_card(
            "Навыки по классам",
            icons.PSYCHOLOGY,
            chart_slots[3],
            accent=Theme.PRIMARY,
        ),
        _chart_card(
            "Топ учеников (средний балл)",
            icons.STAR_OUTLINE,
            chart_slots[4],
            accent=Theme.WARNING,
        ),
        _chart_card(
            "Динамика тестирования / теория",
            icons.TIMELINE,
            chart_slots[5],
            accent=Theme.INFO,
        ),
    ]

    def row_of(start: int) -> ft.Control:
        return ft.Row(
            [
                ft.Container(content=cells[start], expand=True),
                ft.Container(content=cells[start + 1], expand=True),
                ft.Container(content=cells[start + 2], expand=True),
            ],
            spacing=14,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        )

    grid = ft.Container(
        content=ft.Column(
            [row_of(0), row_of(3)],
            spacing=14,
            expand=True,
        ),
        padding=ft.padding.all(20),
        bgcolor=Theme.BG_BASE,
        expand=True,
    )

    build_id = _view_build_id

    async def load_charts() -> None:
        if cached_dashboard is None and state.filepath:
            try:
                await asyncio.to_thread(get_main_dashboard_stats, state.filepath)
            except Exception:
                pass
        await asyncio.sleep(0)
        if build_id != _view_build_id:
            return
        from fapp.views.main_charts import (
            build_class_averages_chart,
            build_class_skills_chart,
            build_dynamics_chart,
            build_solutions_chart,
            build_top_avg_chart,
            build_top_rating_chart,
        )
        builders = [
            build_solutions_chart,
            build_top_rating_chart,
            build_class_averages_chart,
            build_class_skills_chart,
            build_top_avg_chart,
            build_dynamics_chart,
        ]

        async def build_one(slot, builder):
            if build_id != _view_build_id:
                return
            try:
                result = await asyncio.to_thread(builder)
                slot.content = result
            except Exception:
                slot.content = _no_data_chart()
            if build_id == _view_build_id:
                _safe_page_update(page)

        await asyncio.gather(*[build_one(s, b) for s, b in zip(chart_slots, builders)])

    _run_page_task(page, load_charts)
    return grid


def _build_right_panel(page: ft.Page) -> ft.Control:
    """Правая часть главного окна: info-полоса + сетка графиков."""
    return ft.Column(
        [
            _build_top_bar(page),
            _build_charts_grid(page),
        ],
        spacing=0,
        expand=True,
    )


# ----------------------------------------------------------------------- view

def build_main_view(page: ft.Page) -> ft.View:
    """Возвращает Flet-View ``/`` (главный экран)."""
    global _view_build_id
    _view_build_id += 1

    # NB: title и размеры окна выставляются в `fapp.main._flet_target`
    # ДО роутинга; native title bar там же скрывается. Здесь дублируем
    # пустой title и (best-effort) ещё раз hide title bar — на случай,
    # если build_main_view вызвали в обход main()/тестов.
    page.title = ""
    try:
        page.window.title_bar_hidden = True
        page.window.title_bar_buttons_hidden = True
    except Exception:
        pass

    sidebar = _build_sidebar(page)
    right_panel = _build_right_panel(page)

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
