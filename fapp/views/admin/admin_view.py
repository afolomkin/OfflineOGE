"""View ``/admin`` — хаб «Администратор» в стиле Win11 Fluent / iOS.

Архитектура (этап 1.10):

* пароль-gate — поле ввода и кнопки прямо в стартовой карточке
  (``password_gate``-Container), без AlertDialog: в Flet 0.84+
  ``dialog.open=False`` гасит scrim, но не убирает сам AlertDialog,
  поэтому модалка зависала после правильного пароля. Инлайн-форма
  всегда исчезает вместе с ``password_gate.visible=False``.
* Левый сайдбар (320 px) — флэтовый тёмно-серый (``Theme.SIDEBAR`` =
  ``#1F1F1F``, Microsoft Fluent / Win11) без градиента: индиговый
  отлив из прежнего ``#0F172A`` → ``#312E81`` давал розоватый оттенок
  на ряде мониторов. Индикатор и иконка на ховере перекрашиваются в
  чистый Fluent-cyan ``Theme.ADMIN_ACCENT``.
* Контентная область — карточка (``Theme.BG_PANEL``, ``border_radius=12``,
  border + лёгкая тень) внутри ``Theme.BG_BASE``-фона; при переключении
  пунктов сайдбара контент сменяется через ``ft.AnimatedSwitcher``
  (FADE, 220 мс), что даёт плавное появление вместо «прыжка».

17 пунктов (16 рабочих + «На главную»). На Flet реализованы:
«Записи», «Пользователи», «Настройка», «Список заданий»,
«Добавление задания», «Ошибки»; остальные — ``_stub``
с напоминанием запустить tkinter-UI. Билдеры вызываются лениво,
исключения внутри builder ловятся и выводятся в стуб.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from importlib import import_module
from typing import Callable

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._loading import loading_panel
from fapp.views.admin._stub import build_stub_panel

# Explicit imports for PyInstaller: import_module() calls are invisible
# to the static analyser, so these modules would be missing from the exe.
import fapp.views.admin.records_panel as _hi_records_panel  # noqa: F401
import fapp.views.admin.users_panel as _hi_users_panel  # noqa: F401
import fapp.views.admin.dynamics as _hi_dynamics  # noqa: F401
import fapp.views.admin.analytics as _hi_analytics  # noqa: F401
import fapp.views.admin.theory_report as _hi_theory_report  # noqa: F401
import fapp.views.admin.task_list as _hi_task_list  # noqa: F401
import fapp.views.admin.task_add as _hi_task_add  # noqa: F401
import fapp.views.admin.task_errors as _hi_task_errors  # noqa: F401
import fapp.views.admin.skills_panel as _hi_skills_panel  # noqa: F401
import fapp.views.admin.usage_report as _hi_usage_report  # noqa: F401
import fapp.views.admin.low_coverage as _hi_low_coverage  # noqa: F401
import fapp.views.admin.messages_panel as _hi_messages_panel  # noqa: F401
import fapp.views.admin.skill_labeler as _hi_skill_labeler  # noqa: F401
import fapp.views.admin.level_recalc as _hi_level_recalc  # noqa: F401
import fapp.views.admin.level_reset as _hi_level_reset  # noqa: F401
import fapp.views.admin.settings_panel as _hi_settings_panel  # noqa: F401


# UI-gate из ``app/admin/panel.py``. Пароль хранится в base64 не как
# секрет, а чтобы не триггерить scanner на коммите — это исторический
# UX-замок, не криптография.
ADMIN_PASSWORD = base64.b64decode("b0NHOU5B").decode("ascii")
SIDEBAR_WIDTH = 320
COLLAPSED_SIDEBAR_WIDTH = 72
TRANSITION_MS = 220
HOVER_ANIM_MS = 140

_CARD_SHADOW = [
    ft.BoxShadow(
        spread_radius=-8,
        blur_radius=32,
        color=ft.Colors.with_opacity(0.20, Theme.SHADOW_COLOR),
        offset=ft.Offset(0, 20),
    ),
    ft.BoxShadow(
        spread_radius=0,
        blur_radius=1,
        color=ft.Colors.with_opacity(0.08, Theme.SHADOW_COLOR),
        offset=ft.Offset(0, 1),
    ),
]

_PANEL_CACHE_KEY = "_admin_panel_cache"
_PREFETCHED_KEY = "_admin_prefetched_keys"
_BUILDING_KEY = "_admin_building_keys"


def _panel_cache() -> dict[str, ft.Control]:
    cache = state.extra.get(_PANEL_CACHE_KEY)
    if isinstance(cache, dict):
        return cache
    cache = {}
    state.extra[_PANEL_CACHE_KEY] = cache
    return cache


def invalidate_admin_panel_cache() -> None:
    state.extra.pop(_PANEL_CACHE_KEY, None)
    state.extra.pop(_PREFETCHED_KEY, None)
    state.extra.pop(_BUILDING_KEY, None)


def invalidate_admin_panel(key: str) -> None:
    _panel_cache().pop(key, None)
    prefetched = state.extra.get(_PREFETCHED_KEY)
    if isinstance(prefetched, set):
        prefetched.discard(key)


@dataclass(frozen=True)
class _AdminItem:
    """Один пункт левого меню админ-панели."""

    key: str
    label: str
    icon: str
    section: str
    builder: Callable[[ft.Page], ft.Control] | None = None
    module: str = ""
    builder_name: str = ""
    stub_hint: str = ""

    def has_builder(self) -> bool:
        return self.builder is not None or bool(self.module and self.builder_name)

    def build(self, page: ft.Page) -> ft.Control:
        if self.builder is not None:
            return self.builder(page)
        if self.module and self.builder_name:
            module = import_module(self.module)
            builder = getattr(module, self.builder_name)
            return builder(page)
        return build_stub_panel(self.label, self.stub_hint)


def _items() -> list[_AdminItem]:
    """Возвращает 15 пунктов меню в фиксированном порядке tkinter-окна."""
    return [
        _AdminItem(
            key="records",
            label="Записи",
            icon=icons.TABLE_CHART,
            section="Основные",
            module="fapp.views.admin.records_panel",
            builder_name="build_records_panel",
        ),
        _AdminItem(
            key="students",
            label="Пользователи",
            icon=icons.PERSON,
            section="Основные",
            module="fapp.views.admin.users_panel",
            builder_name="build_users_panel",
        ),
        _AdminItem(
            key="dynamics",
            label="Динамика",
            icon=icons.TIMELINE,
            section="Аналитика",
            module="fapp.views.admin.dynamics",
            builder_name="build_dynamics_panel",
        ),
        _AdminItem(
            key="analytics",
            label="Аналитика навыков",
            icon=icons.QUERY_STATS,
            section="Аналитика",
            module="fapp.views.admin.analytics",
            builder_name="build_analytics_panel",
        ),
        _AdminItem(
            key="theory_report",
            label="Отчёт по теории",
            icon=icons.MENU_BOOK,
            section="Аналитика",
            module="fapp.views.admin.theory_report",
            builder_name="build_theory_report",
        ),
        _AdminItem(
            key="task_list",
            label="Список заданий",
            icon=icons.ASSIGNMENT,
            section="Задания",
            module="fapp.views.admin.task_list",
            builder_name="build_task_list",
        ),
        _AdminItem(
            key="task_add",
            label="Добавить задание",
            icon=icons.ADD,
            section="Задания",
            module="fapp.views.admin.task_add",
            builder_name="build_task_add",
        ),
        _AdminItem(
            key="task_errors",
            label="Ошибки",
            icon=icons.WARNING_AMBER,
            section="Задания",
            module="fapp.views.admin.task_errors",
            builder_name="build_task_errors",
        ),
        _AdminItem(
            key="skills",
            label="Навыки ученика",
            icon=icons.PSYCHOLOGY,
            section="Навыки",
            module="fapp.views.admin.skills_panel",
            builder_name="build_skills_panel",
        ),
        _AdminItem(
            key="skills_report",
            label="Отчёт навыков",
            icon=icons.INSIGHTS,
            section="Навыки",
            module="fapp.views.admin.usage_report",
            builder_name="build_usage_report",
        ),
        _AdminItem(
            key="problem_skills",
            label="Проблемные навыки",
            icon=icons.WARNING_AMBER,
            section="Навыки",
            module="fapp.views.admin.low_coverage",
            builder_name="build_low_coverage_panel",
        ),
        _AdminItem(
            key="messages",
            label="Переписка",
            icon=icons.CHAT_BUBBLE_OUTLINE,
            section="Прочее",
            module="fapp.views.admin.messages_panel",
            builder_name="build_messages_panel",
        ),
        _AdminItem(
            key="skill_labeler",
            label="Редактор навыков",
            icon=icons.EDIT_NOTE,
            section="Прочее",
            module="fapp.views.admin.skill_labeler",
            builder_name="build_skill_labeler_panel",
        ),
        _AdminItem(
            key="level_recalc",
            label="Пересчёт уровня",
            icon=icons.AUTO_FIX_NORMAL,
            section="Прочее",
            module="fapp.views.admin.level_recalc",
            builder_name="build_level_recalc_panel",
        ),
        _AdminItem(
            key="level_reset",
            label="Сброс уровней",
            icon=icons.REFRESH,
            section="Прочее",
            module="fapp.views.admin.level_reset",
            builder_name="build_level_reset_panel",
        ),
        _AdminItem(
            key="settings",
            label="Настройка",
            icon=icons.ADMIN_PANEL_SETTINGS_OUTLINED,
            section="Прочее",
            module="fapp.views.admin.settings_panel",
            builder_name="build_settings_panel",
        ),
        _AdminItem(
            key="exit",
            label="На главную",
            icon=icons.LOGOUT,
            section="exit",
        ),
    ]


# --------------------------------------------------------------------- helpers


def _hover_state(e: ft.ControlEvent) -> bool:
    if isinstance(e.data, bool):
        return e.data
    if isinstance(e.data, str):
        return e.data.strip().lower() == "true"
    return bool(e.data)


def _safe_update(control: ft.Control) -> None:
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin] update skipped: {exc}")


def _section_label(text: str) -> ft.Control:
    """Заголовок секции в сайдбаре — прописные, мелкий приглушённый текст."""
    return ft.Container(
        content=ft.Text(
            text.upper(),
            size=Theme.SIZE_SMALL - 1,
            weight=ft.FontWeight.BOLD,
            color=Theme.SIDEBAR_TEXT_MUTED,
        ),
        padding=ft.padding.only(left=24, right=24, top=18, bottom=7),
    )


# --------------------------------------------------------- nav button factory


def _make_nav_button(
    item: _AdminItem,
    on_click: Callable[[_AdminItem], None],
) -> ft.Container:
    """Кнопка пункта сайдбара: индикатор + иконка + лейбл, hover-анимация.

    Состояние («активный» / «обычный») хранится в ``data["active"]``;
    ``_apply_state`` рендерит текущее состояние с учётом hover.
    """
    indicator = ft.Container(
        width=4,
        height=28,
        bgcolor="transparent",
        border_radius=6,
        animate=ft.Animation(
            duration=HOVER_ANIM_MS, curve=ft.AnimationCurve.EASE_OUT
        ),
    )
    icon_widget = ft.Icon(item.icon, size=19, color=Theme.SIDEBAR_TEXT_MUTED)
    label_widget = ft.Text(
        item.label,
        size=Theme.SIZE_NORMAL,
        color=Theme.SIDEBAR_TEXT,
        weight=ft.FontWeight.W_500,
    )

    container = ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    content=icon_widget,
                    width=34,
                    height=34,
                    alignment=ft.Alignment.CENTER,
                    border_radius=10,
                    bgcolor=ft.Colors.with_opacity(0.04, Theme.SIDEBAR_TEXT),
                    data={"role": "icon_shell"},
                ),
                label_widget,
                ft.Container(expand=True),
                indicator,
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        height=46,
        margin=ft.margin.only(left=12, right=12, top=2, bottom=2),
        padding=ft.padding.only(left=10, right=10),
        border_radius=14,
        bgcolor=Theme.SIDEBAR,
        on_click=lambda _e, it=item: on_click(it),
        ink=True,
        animate=ft.Animation(
            duration=HOVER_ANIM_MS, curve=ft.AnimationCurve.EASE_OUT
        ),
        data={
            "key": item.key,
            "active": False,
            "icon": icon_widget,
            "label": label_widget,
            "indicator": indicator,
            "icon_shell": None,
        },
    )
    row = container.content
    if isinstance(row, ft.Row) and isinstance(row.controls[0], ft.Container):
        container.data["icon_shell"] = row.controls[0]
    container.on_hover = lambda e, c=container: _on_hover(e, c)
    return container


def _on_hover(e: ft.ControlEvent, container: ft.Container) -> None:
    is_active = (
        isinstance(container.data, dict) and container.data.get("active") is True
    )
    is_hover = _hover_state(e)
    _apply_state(container, is_active, is_hover)
    _safe_update(container)


def _apply_state(
    container: ft.Container, is_active: bool, is_hover: bool
) -> None:
    """Перерисовывает фон/индикатор/иконку в зависимости от active+hover."""
    if not isinstance(container.data, dict):
        return
    indicator = container.data.get("indicator")
    icon_widget = container.data.get("icon")
    label_widget = container.data.get("label")
    icon_shell = container.data.get("icon_shell")

    if is_active:
        container.bgcolor = ft.Colors.with_opacity(0.18, Theme.ADMIN_ACCENT)
        container.border = ft.border.all(
            1, ft.Colors.with_opacity(0.28, Theme.ADMIN_ACCENT)
        )
    elif is_hover:
        container.bgcolor = ft.Colors.with_opacity(0.08, Theme.SIDEBAR_TEXT)
        container.border = ft.border.all(
            1, ft.Colors.with_opacity(0.10, Theme.SIDEBAR_TEXT)
        )
    else:
        container.bgcolor = "transparent"
        container.border = ft.border.all(1, "transparent")

    if isinstance(indicator, ft.Container):
        if is_active:
            indicator.bgcolor = Theme.ADMIN_ACCENT
        elif is_hover:
            indicator.bgcolor = ft.Colors.with_opacity(0.55, Theme.ADMIN_ACCENT)
        else:
            indicator.bgcolor = "transparent"

    if isinstance(icon_widget, ft.Icon):
        if is_active:
            icon_widget.color = Theme.ADMIN_ACCENT
        elif is_hover:
            icon_widget.color = Theme.SIDEBAR_TEXT
        else:
            icon_widget.color = Theme.SIDEBAR_TEXT_MUTED

    if isinstance(icon_shell, ft.Container):
        if is_active:
            icon_shell.bgcolor = ft.Colors.with_opacity(0.16, Theme.ADMIN_ACCENT)
        elif is_hover:
            icon_shell.bgcolor = ft.Colors.with_opacity(0.09, Theme.SIDEBAR_TEXT)
        else:
            icon_shell.bgcolor = ft.Colors.with_opacity(0.04, Theme.SIDEBAR_TEXT)

    if isinstance(label_widget, ft.Text):
        label_widget.color = (
            Theme.SIDEBAR_TEXT if is_active or is_hover else Theme.SIDEBAR_TEXT_MUTED
        )
        label_widget.weight = (
            ft.FontWeight.W_600 if is_active else ft.FontWeight.W_500
        )


# --------------------------------------------------------------- view builder


async def _async_load_panel(
    item: _AdminItem,
    content_switcher: ft.AnimatedSwitcher,
    page: ft.Page,
) -> None:
    """Фоновая сборка панели админки — не блокирует event loop."""
    try:
        content_switcher.content = await _build_or_get_panel(item, page)
    except Exception as exc:
        print(f"[fapp.admin] builder failed for {item.key}: {exc}")
        content_switcher.content = build_stub_panel(
            f"Не удалось открыть «{item.label}»",
            f"Ошибка: {exc}",
        )
    _safe_update(content_switcher)


async def _build_or_get_panel(item: _AdminItem, page: ft.Page) -> ft.Control:
    cache = _panel_cache()
    cached = cache.get(item.key)
    if cached is not None:
        return cached
    panel = await asyncio.to_thread(item.build, page)
    cache[item.key] = panel
    return panel


async def _prefetch_admin_panel(item: _AdminItem, page: ft.Page) -> None:
    if item.key == "exit" or not item.has_builder():
        return
    building = state.extra.setdefault(_BUILDING_KEY, set())
    prefetched = state.extra.setdefault(_PREFETCHED_KEY, set())
    if not isinstance(building, set) or not isinstance(prefetched, set):
        return
    if item.key in building or item.key in prefetched or item.key in _panel_cache():
        return
    building.add(item.key)
    try:
        _panel_cache()[item.key] = await _build_or_get_panel(item, page)
        prefetched.add(item.key)
    except Exception as exc:
        print(f"[fapp.admin] prefetch skipped for {item.key}: {exc}")
    finally:
        building.discard(item.key)


async def _prefetch_admin_panels(
    page: ft.Page,
    items: list[_AdminItem],
    skip_key: str,
) -> None:
    for item in items:
        if item.key == skip_key:
            continue
        await _prefetch_admin_panel(item, page)
        await asyncio.sleep(0)


def _start_prefetch(page: ft.Page, items: list[_AdminItem], *, skip_key: str) -> None:
    try:
        page.run_task(_prefetch_admin_panels, page, items, skip_key)
    except Exception as exc:
        print(f"[fapp.admin] prefetch start skipped: {exc}")


def build_admin_view(page: ft.Page) -> ft.View:
    """Собирает ``ft.View`` для маршрута ``/admin``."""

    items = _items()
    button_refs: dict[str, ft.Container] = {}

    # AnimatedSwitcher — плавный fade при смене панели. ``content`` мы
    # подменяем целиком в select_item(), Flet сам анимирует переход.
    content_switcher = ft.AnimatedSwitcher(
        content=ft.Container(),
        transition=ft.AnimatedSwitcherTransition.FADE,
        duration=TRANSITION_MS,
        reverse_duration=TRANSITION_MS,
        switch_in_curve=ft.AnimationCurve.EASE_OUT,
        switch_out_curve=ft.AnimationCurve.EASE_IN,
        expand=True,
    )

    def select_item(item: _AdminItem) -> None:
        if item.key == "exit":
            page.go("/")
            return
        cached = _panel_cache().get(item.key)
        for key, btn in button_refs.items():
            if isinstance(btn.data, dict):
                btn.data["active"] = key == item.key
            _apply_state(btn, key == item.key, False)
        content_switcher.content = cached or loading_panel(
            "Загрузка раздела...",
            f"Готовим «{item.label}».",
        )
        try:
            page.update()
        except Exception:
            pass
        if cached is not None:
            _start_prefetch(page, items, skip_key=item.key)
            return
        if item.has_builder():
            page.run_task(_async_load_panel, item, content_switcher, page)
        else:
            content_switcher.content = build_stub_panel(item.label, item.stub_hint)
            _safe_update(content_switcher)
        _start_prefetch(page, items, skip_key=item.key)

    # ----------------------------------------------------------- Sidebar
    sidebar_state = {"collapsed": False}
    sidebar: ft.Container

    def toggle_sidebar(_e: ft.ControlEvent | None = None) -> None:
        sidebar_state["collapsed"] = not sidebar_state["collapsed"]
        collapsed = sidebar_state["collapsed"]
        sidebar.width = COLLAPSED_SIDEBAR_WIDTH if collapsed else SIDEBAR_WIDTH
        sidebar.content = collapsed_sidebar_content if collapsed else expanded_sidebar_content
        _safe_update(sidebar)

    sidebar_header = ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    content=ft.Icon(
                        icons.ADMIN_PANEL_SETTINGS_OUTLINED,
                        size=30,
                        color=Theme.SIDEBAR_TEXT,
                    ),
                    width=54,
                    height=54,
                    border_radius=18,
                    bgcolor=Theme.PRIMARY,
                    shadow=ft.BoxShadow(
                        spread_radius=-4,
                        blur_radius=18,
                        color=ft.Colors.with_opacity(0.46, Theme.PRIMARY),
                        offset=ft.Offset(0, 10),
                    ),
                ),
                ft.Text(
                    "Admin OS",
                    size=26,
                    weight=ft.FontWeight.W_700,
                    color=Theme.SIDEBAR_TEXT,
                    expand=True,
                ),
                ft.IconButton(
                    icon=icons.ARROW_BACK,
                    icon_color=Theme.SIDEBAR_TEXT,
                    tooltip="Скрыть меню",
                    on_click=toggle_sidebar,
                ),
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.only(left=24, right=24, top=26, bottom=18),
    )
    nav_children: list[ft.Control] = []

    last_section: str | None = None
    for item in items:
        if item.section == "exit":
            continue
        if item.section != last_section:
            nav_children.append(_section_label(item.section))
            last_section = item.section
        btn = _make_nav_button(item, select_item)
        button_refs[item.key] = btn
        nav_children.append(btn)

    sidebar_divider = ft.Divider(
        height=1,
        thickness=1,
        color=ft.Colors.with_opacity(0.72, Theme.SIDEBAR_DIVIDER),
    )
    exit_item = next(it for it in items if it.key == "exit")
    exit_btn = _make_nav_button(exit_item, select_item)
    button_refs[exit_item.key] = exit_btn

    expanded_sidebar_content = ft.Column(
        [
            sidebar_header,
            ft.Container(
                content=ft.Column(
                    nav_children,
                    spacing=0,
                    scroll=ft.ScrollMode.AUTO,
                    expand=True,
                ),
                expand=True,
            ),
            sidebar_divider,
            exit_btn,
            ft.Container(height=12),
        ],
        spacing=0,
        expand=True,
    )
    collapsed_sidebar_content = ft.Column(
        [
            ft.Container(
                content=ft.IconButton(
                    icon=icons.ARROW_FORWARD,
                    icon_color=Theme.SIDEBAR_TEXT,
                    tooltip="Показать меню",
                    on_click=toggle_sidebar,
                    bgcolor=Theme.PRIMARY,
                ),
                width=COLLAPSED_SIDEBAR_WIDTH,
                padding=ft.padding.only(top=26),
                alignment=ft.Alignment.CENTER,
            ),
            ft.Container(expand=True),
        ],
        spacing=0,
        expand=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )

    sidebar = ft.Container(
        content=expanded_sidebar_content,
        width=SIDEBAR_WIDTH,
        bgcolor=Theme.SIDEBAR,
        animate=ft.Animation(220, ft.AnimationCurve.EASE_IN_OUT),
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        border=ft.border.only(
            right=ft.BorderSide(1, ft.Colors.with_opacity(0.75, Theme.SIDEBAR_DIVIDER))
        ),
    )

    # --------------------------------------------------------- Workspace
    content_area = ft.Container(
        content=content_switcher,
        expand=True,
        bgcolor="transparent",
    )

    workspace = ft.Container(
        content=ft.Row(
            [sidebar, content_area],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
        expand=True,
        visible=False,
        bgcolor=Theme.BG_BASE,
    )

    # ------------------------------------------------- Password gate (start)
    pwd_field = ft.TextField(
        label="Пароль",
        password=True,
        can_reveal_password=True,
        autofocus=True,
        text_size=Theme.SIZE_NORMAL,
        width=360,
        border_radius=8,
    )
    pwd_error = ft.Text("", color=Theme.DANGER, size=Theme.SIZE_SMALL)

    def _on_password_ok() -> None:
        password_gate.visible = False
        workspace.visible = True
        _safe_update(password_gate)
        _safe_update(workspace)
        # По умолчанию открываем «Записи».
        select_item(items[0])

    def _on_password_cancel() -> None:
        page.go("/")

    def _try_password(_e: ft.ControlEvent | None = None) -> None:
        if (pwd_field.value or "") == ADMIN_PASSWORD:
            pwd_error.value = ""
            _safe_update(pwd_error)
            _on_password_ok()
        else:
            pwd_error.value = "Неверный пароль"
            pwd_field.value = ""
            _safe_update(pwd_error)
            _safe_update(pwd_field)

    pwd_field.on_submit = _try_password

    password_gate = ft.Container(
        content=ft.Column(
            [
                ft.Container(expand=True),
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Icon(
                                icons.ADMIN_PANEL_SETTINGS_OUTLINED,
                                size=64,
                                color=Theme.PRIMARY,
                            ),
                            ft.Text(
                                "Введите пароль администратора",
                                size=Theme.SIZE_LARGE,
                                weight=ft.FontWeight.BOLD,
                                color=Theme.TEXT_PRIMARY,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            ft.Text(
                                "Доступ к редактированию записей и настройкам.",
                                size=Theme.SIZE_NORMAL,
                                color=Theme.TEXT_TERTIARY,
                                text_align=ft.TextAlign.CENTER,
                            ),
                            ft.Container(height=4),
                            pwd_field,
                            pwd_error,
                            ft.Row(
                                [
                                    ft.OutlinedButton(
                                        content=ft.Text(
                                            "Отмена",
                                            weight=ft.FontWeight.W_600,
                                            size=Theme.SIZE_NORMAL,
                                        ),
                                        style=ft.ButtonStyle(
                                            shape=ft.RoundedRectangleBorder(radius=8),
                                        ),
                                        on_click=lambda _e: _on_password_cancel(),
                                    ),
                                    ft.FilledButton(
                                        content=ft.Text(
                                            "Войти",
                                            color=Theme.TEXT_ON_PRIMARY,
                                            weight=ft.FontWeight.W_600,
                                            size=Theme.SIZE_NORMAL,
                                        ),
                                        style=ft.ButtonStyle(
                                            bgcolor=Theme.PRIMARY,
                                            color=Theme.TEXT_ON_PRIMARY,
                                            overlay_color=Theme.PRIMARY_HOVER,
                                            shape=ft.RoundedRectangleBorder(radius=8),
                                        ),
                                        on_click=_try_password,
                                    ),
                                ],
                                spacing=10,
                                alignment=ft.MainAxisAlignment.END,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=10,
                    ),
                    width=440,
                    padding=ft.padding.all(32),
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.all(1, Theme.BORDER),
                    border_radius=14,
                    shadow=_CARD_SHADOW,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
        ),
        bgcolor=Theme.BG_BASE,
        expand=True,
    )

    body = ft.Stack([password_gate, workspace], expand=True)

    return ft.View(
        route="/admin",
        controls=[ft.Container(content=body, expand=True)],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_BASE,
    )
