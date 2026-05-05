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

import os
import sys
import threading
import time
from typing import Callable

import flet as ft

from fapp.services.db import get_setting
from fapp.services.stats import compute_top_bar_stats
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.about_dialog import show_about
from fapp.views.charts_panel import build_charts_panel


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

    children: list[ft.Control] = [
        logo_widget,
        ft.Text(
            "Оффлайн ОГЭ",
            size=Theme.SIZE_XLARGE,
            weight=ft.FontWeight.BOLD,
            color=Theme.SIDEBAR_TEXT,
            text_align=ft.TextAlign.CENTER,
        ),
    ]
    if state.vers:
        children.append(
            ft.Text(
                state.vers,
                size=Theme.SIZE_SMALL,
                color=Theme.SIDEBAR_TEXT_MUTED,
                text_align=ft.TextAlign.CENTER,
            )
        )

    return ft.Container(
        content=ft.Column(
            children,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=4,
        ),
        on_click=lambda _e: show_about(page),
        ink=True,
        padding=ft.padding.symmetric(vertical=14),
        tooltip="О программе",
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
    org_name = (get_setting(state.filepath, "organization_name", "") or "").strip()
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

    snack_msg = (
        "Этот раздел переедет на Flet в следующем PR. "
        "Пока используйте классический запуск `python start.py` для полного UI."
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

    items: list[ft.Control] = [
        _build_logo(page),
        ft.Divider(height=1, thickness=1, color="#3A3A3A"),
        ft.Container(height=8),
        _sidebar_button(page, ft.Icons.PLAY_CIRCLE_OUTLINE, "Тестирование", stub_handler),
        _sidebar_button(page, ft.Icons.QUERY_STATS, "Статистика", open_stats),
        _sidebar_button(
            page, ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED, "Администратор", stub_handler
        ),
        ft.Container(expand=True),
        _build_organization_footer(),
        ft.Divider(height=1, thickness=1, color="#3A3A3A"),
        _sidebar_button(page, ft.Icons.LOGOUT, "Выход", exit_handler),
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
    hover_bg = Theme.DANGER if danger else "#3A3A3A"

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
    stats = compute_top_bar_stats(state.filepath)

    info_text = (
        f"Заданий в тренажёре: {stats.task_count}. "
        f"Самый трудолюбивый: {stats.top_student_name} "
        f"({stats.top_student_tests} шт). "
        f"Тестов пройдено: {stats.total_tests}. "
        f"{state.vers}".strip()
    )

    drag_zone = ft.WindowDragArea(
        content=ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        ft.Icons.DASHBOARD,
                        size=Theme.SIZE_NORMAL,
                        color=Theme.PRIMARY,
                    ),
                    ft.Text(
                        info_text,
                        size=Theme.SIZE_SMALL,
                        color=Theme.SIDEBAR_TEXT,
                        weight=ft.FontWeight.W_500,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        expand=True,
                    ),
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
            _window_button(ft.Icons.REMOVE, "Свернуть", minimize),
            _window_button(ft.Icons.CROP_SQUARE, "Развернуть/восстановить", toggle_max),
            _window_button(ft.Icons.CLOSE, "Закрыть", close_app, danger=True),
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


def _placeholder_body(text: str) -> ft.Control:
    """Тело placeholder-карточки: иконка стройки + текст + подсказка."""
    return ft.Column(
        [
            ft.Container(expand=True),
            ft.Icon(
                ft.Icons.CONSTRUCTION,
                size=42,
                color=Theme.TEXT_MUTED,
            ),
            ft.Text(
                text,
                size=Theme.SIZE_NORMAL,
                color=Theme.TEXT_SECONDARY,
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Text(
                "Появится в следующем PR (matplotlib → Flet).",
                size=Theme.SIZE_SMALL,
                color=Theme.TEXT_MUTED,
                italic=True,
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Container(expand=True),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=6,
        expand=True,
    )


def _build_charts_grid() -> ft.Control:
    """Собирает 2×3 сетку карточек правой панели.

    Топ-левая ячейка — живой ``BarChart`` (из ``charts_panel``); пять
    оставшихся — placeholder-карточки в едином стиле.
    """
    cells: list[ft.Control] = [
        _chart_card(
            "Решаемость заданий",
            ft.Icons.BAR_CHART,
            build_charts_panel(),
            accent=Theme.PRIMARY,
        ),
        _chart_card(
            "Топ учеников (рейтинг)",
            ft.Icons.EMOJI_EVENTS,
            _placeholder_body("Топ-5 учеников по комплексному рейтингу"),
            accent=Theme.SUCCESS,
        ),
        _chart_card(
            "Средний балл по классам",
            ft.Icons.SCHOOL,
            _placeholder_body("Средний балл по каждому классу"),
            accent=Theme.INFO,
        ),
        _chart_card(
            "Навыки по классам",
            ft.Icons.PSYCHOLOGY,
            _placeholder_body("Средний % прогресса по навыкам"),
            accent=Theme.PRIMARY,
        ),
        _chart_card(
            "Топ учеников (средний балл)",
            ft.Icons.STAR_OUTLINE,
            _placeholder_body("Топ-5 учеников по среднему баллу за тесты"),
            accent=Theme.WARNING,
        ),
        _chart_card(
            "Динамика тестирования",
            ft.Icons.TIMELINE,
            _placeholder_body("Тестов и теории по дням"),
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

    return ft.Container(
        content=ft.Column(
            [row_of(0), row_of(3)],
            spacing=14,
            expand=True,
        ),
        padding=ft.padding.all(20),
        bgcolor=Theme.BG_BASE,
        expand=True,
    )


def _build_right_panel(page: ft.Page) -> ft.Control:
    """Правая часть главного окна: info-полоса + сетка графиков."""
    return ft.Column(
        [
            _build_top_bar(page),
            _build_charts_grid(),
        ],
        spacing=0,
        expand=True,
    )


# ----------------------------------------------------------------------- view

def build_main_view(page: ft.Page) -> ft.View:
    """Возвращает Flet-View ``/`` (главный экран)."""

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
