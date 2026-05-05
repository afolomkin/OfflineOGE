"""Главное окно приложения на Flet (роут ``/``).

Зеркало ``app/_main_body.main()`` — но переписано под Flet:

* **Слева** — тёмный сайдбар (Fluent navigation rail): кликабельный
  логотип + три раздела (Тестирование / Статистика / Администратор)
  + footer с названием организации + кнопка «Выход».

  Каждая кнопка раздела — это контейнер с тонкой левой полоской-
  индикатором (4 px). При наведении полоска и фон плавно подсвечиваются;
  при клике полоска коротко вспыхивает оранжевым (то же поведение, что
  старый ``ind.configure(bg=menu_indicator_color)`` + ``after(180, ...)``
  в ``app/_main_body.py``).

* **Справа** — сводка статистики: 2×3 сетка «карточек», по одной на
  каждый из 6 подграфов старого ``MainPanel``. Сейчас живая только
  верхняя левая (``Решаемость 60 дней`` через ``ft.BarChart``); остальные
  пять — стилизованные placeholder-карточки с иконкой и подписью
  «Скоро будет». Реальные графики появятся в следующем PR
  (matplotlib→PNG bridge либо нативные ft-чарты).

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
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.about_dialog import show_about
from fapp.views.charts_panel import build_charts_panel


# ----------------------------------------------------------------------- sidebar

SIDEBAR_WIDTH = 320
LOGO_SIZE = 180
INDICATOR_WIDTH = 4
BUTTON_VPAD = 14
BUTTON_HPAD = 20
BUTTON_FLASH_MS = 220


def _build_logo(page: ft.Page) -> ft.Control:
    """Кликабельный логотип + название «Оффлайн ОГЭ» в шапке сайдбара.

    Картинка ``logo.png`` грузится из ``state.filepath``; если файла
    нет — место остаётся пустым (показываем только текст), чтобы
    пользователь сразу видел, что приложение запустилось.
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
        # Запасной кружок-плейсхолдер, чтобы вертикальный ритм сайдбара
        # не «прыгал» при отсутствующей картинке.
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

    return ft.Container(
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
                ft.Text(
                    state.vers or "",
                    size=Theme.SIZE_SMALL,
                    color=Theme.SIDEBAR_TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                )
                if state.vers
                else ft.Container(height=0),
            ],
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

    Индикатор и фон подсвечиваются при наведении (через ``on_hover``);
    при клике индикатор коротко вспыхивает ``WARNING``-цветом и через
    ``BUTTON_FLASH_MS`` мс возвращается в исходное состояние — то же
    поведение, что было в ``app/_main_body.py``.
    """
    indicator = ft.Container(
        width=INDICATOR_WIDTH,
        bgcolor=Theme.SIDEBAR,
        # анимация смены цвета — хороший fluent-вкус
        animate=ft.Animation(duration=160, curve=ft.AnimationCurve.EASE_OUT),
    )

    label_text = ft.Text(
        label,
        size=Theme.SIZE_LARGE,
        color=Theme.SIDEBAR_TEXT,
        weight=ft.FontWeight.W_500,
    )

    # NB: ft.Icon в новых версиях Flet принимает иконку как первый
    # позиционный аргумент `icon=`, а не `name=` (был в 0.21–0.24).
    # Передаём позиционно — это совместимо с обеими версиями.
    icon_widget = ft.Icon(
        icon,
        size=Theme.SIZE_XLARGE,
        color=Theme.SIDEBAR_TEXT,
    )

    body = ft.Container(
        content=ft.Row(
            [icon_widget, label_text],
            spacing=14,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=BUTTON_HPAD, vertical=BUTTON_VPAD),
        bgcolor=Theme.SIDEBAR,
        animate=ft.Animation(duration=160, curve=ft.AnimationCurve.EASE_OUT),
        expand=True,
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

    def _on_hover(e: ft.HoverEvent) -> None:
        hovering = e.data == "true"
        body.bgcolor = Theme.SIDEBAR_HOVER if hovering else Theme.SIDEBAR
        # Индикатор подсвечивается blue при наведении (не warning),
        # warning — только мгновенный flash при клике.
        indicator.bgcolor = Theme.SIDEBAR_INDICATOR if hovering else Theme.SIDEBAR
        body.update()
        indicator.update()

    button = ft.Container(
        content=ft.Row(
            [indicator, body],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
        on_click=_on_click,
        on_hover=_on_hover,
        ink=True,
        bgcolor=Theme.SIDEBAR,
    )
    return button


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

    Включает: логотип / 3 раздела / spacer / организация / Выход.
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


# ----------------------------------------------------------------------- right grid

def _chart_card(
    title: str,
    icon: str,
    body: ft.Control,
    *,
    accent: str = Theme.PRIMARY,
) -> ft.Control:
    """Карточка-обёртка для каждого подграфа правой панели.

    Состоит из шапки (иконка + заголовок, цвет ``accent``) и тела
    (``body``). Применяется и к живым графикам, и к placeholder'ам —
    благодаря этому 6 ячеек выглядят однотипно, симметрично и
    «гармонично», даже пока 5 из них в разработке.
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
    оставшихся — placeholder-карточки в едином стиле, чтобы общая
    компоновка читалась как «целая» панель статистики, а не «один
    график плюс четыре пустых места».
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

    grid = ft.Column(
        [row_of(0), row_of(3)],
        spacing=14,
        expand=True,
    )

    title = ft.Text(
        "Сводная статистика",
        size=Theme.SIZE_XLARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )

    subtitle = ft.Text(
        "6 показателей, которые раньше жили в `app/ui/main_panel.py`. "
        "Топ-левый — нативный Flet BarChart; остальные сейчас placeholder.",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_TERTIARY,
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Container(content=title, padding=ft.padding.only(bottom=2)),
                ft.Container(content=subtitle, padding=ft.padding.only(bottom=14)),
                grid,
            ],
            spacing=0,
            expand=True,
        ),
        padding=ft.padding.all(20),
        bgcolor=Theme.BG_BASE,
        expand=True,
    )


# ----------------------------------------------------------------------- view

def build_main_view(page: ft.Page) -> ft.View:
    """Возвращает Flet-View ``/`` (главный экран)."""

    # NB: title и размеры окна выставляются в `fapp.main._flet_target`
    # ДО роутинга, чтобы корректное окно гарантировалось даже при
    # ошибке здесь. Дублируем title только для случая «build_main_view
    # вызвали в обход main()» (в тестах/sandbox).
    page.title = f"Оффлайн ОГЭ — {state.vers}" if state.vers else "Оффлайн ОГЭ"

    sidebar = _build_sidebar(page)
    right_panel = _build_charts_grid()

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
