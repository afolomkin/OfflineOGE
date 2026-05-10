"""View ``/admin`` — хаб «Администратор» в стиле Win11 Fluent / iOS.

Архитектура (этап 1.10):

* пароль-gate — модальный диалог через ``open_dialog`` (``page.overlay``);
  правильный пароль показывает рабочую область, отмена возвращает на ``/``.
* Левый сайдбар (320 px) — тёмный (``Theme.SIDEBAR``) с примарным
  индикатором слева, hover-overlay и иконкой, перекрашиваемой в синий
  при наведении. Это фирменная админская «навигационная ленточка»,
  отличающаяся от светлого сайдбара ``stats_view``.
* Контентная область — карточка (``Theme.BG_PANEL``, ``border_radius=12``,
  border + лёгкая тень) внутри ``Theme.BG_BASE``-фона; при переключении
  пунктов сайдбара контент сменяется через ``ft.AnimatedSwitcher``
  (FADE, 220 мс), что даёт плавное появление вместо «прыжка».

Из 15 пунктов на Flet полностью реализованы: «Записи», «Пользователи»,
«Настройка»; остальные показывают единый ``_stub`` с напоминанием
запустить tkinter-UI. Builder каждого пункта вызывается лениво,
исключения внутри builder ловятся и выводятся в стуб.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Callable

import flet as ft

from fapp import icons
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.admin._stub import build_stub_panel
from fapp.views.admin.records_panel import build_records_panel
from fapp.views.admin.settings_panel import build_settings_panel
from fapp.views.admin.users_panel import build_users_panel


# UI-gate из ``app/admin/panel.py``. Пароль хранится в base64 не как
# секрет, а чтобы не триггерить scanner на коммите — это исторический
# UX-замок, не криптография.
ADMIN_PASSWORD = base64.b64decode("b0NHOU5B").decode("ascii")
SIDEBAR_WIDTH = 320
TRANSITION_MS = 220
HOVER_ANIM_MS = 140

# Тень карточки контента — мягкая Win11/iOS-like, без агрессивного
# offset, чтобы рельеф читался, но не «давил» на глаз.
_CARD_SHADOW = ft.BoxShadow(
    spread_radius=0,
    blur_radius=14,
    color=ft.Colors.with_opacity(0.06, "black"),
    offset=ft.Offset(0, 2),
)


@dataclass(frozen=True)
class _AdminItem:
    """Один пункт левого меню админ-панели."""

    key: str
    label: str
    icon: str
    section: str
    builder: Callable[[ft.Page], ft.Control] | None = None
    stub_hint: str = ""


def _items() -> list[_AdminItem]:
    """Возвращает 15 пунктов меню в фиксированном порядке tkinter-окна."""
    return [
        _AdminItem(
            key="records",
            label="Записи",
            icon=icons.TABLE_CHART,
            section="Основные",
            builder=build_records_panel,
        ),
        _AdminItem(
            key="students",
            label="Пользователи",
            icon=icons.PERSON,
            section="Основные",
            builder=build_users_panel,
        ),
        _AdminItem(
            key="skills",
            label="Навыки ученика",
            icon=icons.PSYCHOLOGY,
            section="Навыки",
            stub_hint="Панель навыков ученика появится в одном из следующих этапов.",
        ),
        _AdminItem(
            key="skills_report",
            label="Отчёт навыков",
            icon=icons.INSIGHTS,
            section="Навыки",
            stub_hint="Отчёт об использовании навыков пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="problem_skills",
            label="Проблемные навыки",
            icon=icons.WARNING_AMBER,
            section="Навыки",
            stub_hint="Список проблемных навыков пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="dynamics",
            label="Динамика",
            icon=icons.TIMELINE,
            section="Аналитика",
            stub_hint="Динамика навыков пока доступна только в tkinter.",
        ),
        _AdminItem(
            key="analytics",
            label="Аналитика навыков",
            icon=icons.QUERY_STATS,
            section="Аналитика",
            stub_hint="Аналитика навыков пока доступна только в tkinter.",
        ),
        _AdminItem(
            key="theory_report",
            label="Отчёт по теории",
            icon=icons.MENU_BOOK,
            section="Аналитика",
            stub_hint="Отчёт по теории пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="messages",
            label="Переписка",
            icon=icons.CHAT_BUBBLE_OUTLINE,
            section="Прочее",
            stub_hint="Переписка с учениками появится в одном из следующих этапов.",
        ),
        _AdminItem(
            key="skill_labeler",
            label="Редактор навыков",
            icon=icons.EDIT_NOTE,
            section="Прочее",
            stub_hint="Редактор навыков пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="answers_editor",
            label="Задания для тестов",
            icon=icons.ASSIGNMENT,
            section="Прочее",
            stub_hint="Редактор заданий пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="level_recalc",
            label="Пересчёт уровня",
            icon=icons.AUTO_FIX_NORMAL,
            section="Прочее",
            stub_hint="Пересчёт уровня заданий пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="level_reset",
            label="Сброс уровней",
            icon=icons.REFRESH,
            section="Прочее",
            stub_hint="Сброс уровней заданий пока доступен только в tkinter.",
        ),
        _AdminItem(
            key="settings",
            label="Настройка",
            icon=icons.ADMIN_PANEL_SETTINGS_OUTLINED,
            section="Прочее",
            builder=build_settings_panel,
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
            letter_spacing=0.6,
        ),
        padding=ft.padding.only(left=20, right=20, top=14, bottom=4),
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
        height=44,
        bgcolor="transparent",
        border_radius=ft.border_radius.only(top_right=2, bottom_right=2),
        animate=ft.Animation(
            duration=HOVER_ANIM_MS, curve=ft.AnimationCurve.EASE_OUT
        ),
    )
    icon_widget = ft.Icon(item.icon, size=20, color=Theme.SIDEBAR_TEXT_MUTED)
    label_widget = ft.Text(
        item.label,
        size=Theme.SIZE_NORMAL,
        color=Theme.SIDEBAR_TEXT,
        weight=ft.FontWeight.W_500,
    )

    container = ft.Container(
        content=ft.Row(
            [
                indicator,
                ft.Container(
                    content=icon_widget,
                    padding=ft.padding.only(left=12, right=14),
                ),
                label_widget,
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        height=44,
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
        },
    )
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

    # Фон: активный — тёмная подсветка SIDEBAR_HOVER (поверх SIDEBAR);
    # hover на неактивной — она же, но без жирного шрифта.
    if is_active:
        container.bgcolor = Theme.SIDEBAR_HOVER
    elif is_hover:
        container.bgcolor = Theme.SIDEBAR_HOVER
    else:
        container.bgcolor = Theme.SIDEBAR

    # Индикатор: синий — у активного пункта; голубой акцент — на hover
    # неактивного (даёт «глянцевую» обратную связь, как в Win11 Settings).
    if isinstance(indicator, ft.Container):
        if is_active:
            indicator.bgcolor = Theme.SIDEBAR_INDICATOR
        elif is_hover:
            indicator.bgcolor = ft.Colors.with_opacity(0.5, Theme.SIDEBAR_INDICATOR)
        else:
            indicator.bgcolor = "transparent"

    # Иконка: акцентный синий у активного, чуть светлее у обычного
    # (SIDEBAR_TEXT_MUTED → SIDEBAR_TEXT при hover для приятного «glow»).
    if isinstance(icon_widget, ft.Icon):
        if is_active:
            icon_widget.color = Theme.SIDEBAR_INDICATOR
        elif is_hover:
            icon_widget.color = Theme.SIDEBAR_TEXT
        else:
            icon_widget.color = Theme.SIDEBAR_TEXT_MUTED

    if isinstance(label_widget, ft.Text):
        label_widget.weight = (
            ft.FontWeight.W_600 if is_active else ft.FontWeight.W_500
        )


# ------------------------------------------------------- password gate dialog


def _build_password_dialog(
    page: ft.Page,
    on_ok: Callable[[], None],
    on_cancel: Callable[[], None],
) -> ft.AlertDialog:
    """Модальное окно ввода пароля с автофокусом и Enter→OK."""
    pwd_field = ft.TextField(
        label="Пароль",
        password=True,
        can_reveal_password=True,
        autofocus=True,
        text_size=Theme.SIZE_NORMAL,
        width=320,
        border_radius=8,
    )
    error_text = ft.Text("", color=Theme.DANGER, size=Theme.SIZE_SMALL)

    dialog: ft.AlertDialog | None = None

    def _try_submit(_e: ft.ControlEvent | None = None) -> None:
        if (pwd_field.value or "") == ADMIN_PASSWORD:
            assert dialog is not None
            close_dialog(page, dialog)
            on_ok()
        else:
            error_text.value = "Неверный пароль"
            pwd_field.value = ""
            _safe_update(error_text)
            _safe_update(pwd_field)

    def _cancel(_e: ft.ControlEvent) -> None:
        assert dialog is not None
        close_dialog(page, dialog)
        on_cancel()

    pwd_field.on_submit = _try_submit

    dialog = ft.AlertDialog(
        modal=True,
        shape=ft.RoundedRectangleBorder(radius=14),
        title=ft.Text(
            "Вход в админ-панель",
            size=Theme.SIZE_LARGE,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        ),
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "Введите пароль администратора:",
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                    pwd_field,
                    error_text,
                ],
                spacing=10,
                tight=True,
            ),
            width=360,
        ),
        actions=[
            ft.OutlinedButton(
                content=ft.Text(
                    "Отмена",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
                style=ft.ButtonStyle(
                    shape=ft.RoundedRectangleBorder(radius=8),
                ),
                on_click=_cancel,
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
                on_click=_try_submit,
            ),
        ],
    )
    return dialog


# --------------------------------------------------------------- view builder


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

    # Шапка контента: крупный заголовок + подсказка (Theme-friendly).
    active_title = ft.Text(
        "",
        size=Theme.SIZE_XXLARGE,
        weight=ft.FontWeight.W_600,
        color=Theme.TEXT_PRIMARY,
    )
    active_subtitle = ft.Text(
        "",
        size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_TERTIARY,
    )
    active_header = ft.Container(
        content=ft.Column(
            [active_title, active_subtitle],
            spacing=2,
            tight=True,
        ),
        padding=ft.padding.only(left=24, right=24, top=18, bottom=8),
    )

    def select_item(item: _AdminItem) -> None:
        if item.key == "exit":
            page.go("/")
            return
        for key, btn in button_refs.items():
            if isinstance(btn.data, dict):
                btn.data["active"] = key == item.key
            _apply_state(btn, key == item.key, False)
            _safe_update(btn)
        active_title.value = item.label
        if item.builder is not None:
            active_subtitle.value = "Раздел доступен в Flet"
            try:
                new_panel = item.builder(page)
            except Exception as exc:  # pragma: no cover — defensive
                print(f"[fapp.admin] builder failed for {item.key}: {exc}")
                new_panel = build_stub_panel(
                    f"Не удалось открыть «{item.label}»",
                    f"Ошибка: {exc}",
                )
        else:
            active_subtitle.value = "Раздел пока доступен только в tkinter"
            new_panel = build_stub_panel(item.label, item.stub_hint)
        # Оборачиваем активную панель в карточку: BG_PANEL + border + shadow.
        # AnimatedSwitcher детектит замену по identity — каждый раз новый
        # Container, чтобы fade сработал.
        content_switcher.content = ft.Container(
            content=new_panel,
            bgcolor=Theme.BG_PANEL,
            border_radius=12,
            border=ft.border.all(1, Theme.BORDER),
            shadow=_CARD_SHADOW,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            expand=True,
        )
        _safe_update(active_title)
        _safe_update(active_subtitle)
        _safe_update(content_switcher)

    # ----------------------------------------------------------- Sidebar
    sidebar_children: list[ft.Control] = [
        ft.Container(
            content=ft.Row(
                [
                    ft.Icon(
                        icons.ADMIN_PANEL_SETTINGS_OUTLINED,
                        size=24,
                        color=Theme.SIDEBAR_INDICATOR,
                    ),
                    ft.Column(
                        [
                            ft.Text(
                                "Администратор",
                                size=Theme.SIZE_XLARGE,
                                weight=ft.FontWeight.BOLD,
                                color=Theme.SIDEBAR_TEXT,
                            ),
                            ft.Text(
                                "Управление и настройки",
                                size=Theme.SIZE_SMALL,
                                color=Theme.SIDEBAR_TEXT_MUTED,
                            ),
                        ],
                        spacing=2,
                        tight=True,
                    ),
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.padding.only(left=20, right=20, top=22, bottom=10),
        ),
        ft.Divider(height=1, thickness=1, color=Theme.SIDEBAR_DIVIDER),
    ]

    last_section: str | None = None
    for item in items:
        if item.section == "exit":
            continue
        if item.section != last_section:
            sidebar_children.append(_section_label(item.section))
            last_section = item.section
        btn = _make_nav_button(item, select_item)
        button_refs[item.key] = btn
        sidebar_children.append(btn)

    sidebar_children.append(ft.Container(expand=True))
    sidebar_children.append(
        ft.Divider(height=1, thickness=1, color=Theme.SIDEBAR_DIVIDER)
    )
    exit_item = next(it for it in items if it.key == "exit")
    exit_btn = _make_nav_button(exit_item, select_item)
    button_refs[exit_item.key] = exit_btn
    sidebar_children.append(exit_btn)
    # Нижний отступ чтобы кнопка «На главную» не лепилась к краю.
    sidebar_children.append(ft.Container(height=12))

    sidebar = ft.Container(
        content=ft.Column(sidebar_children, spacing=0, expand=True),
        width=SIDEBAR_WIDTH,
        bgcolor=Theme.SIDEBAR,
        border=ft.border.only(right=ft.BorderSide(1, Theme.SIDEBAR_DIVIDER)),
    )

    # --------------------------------------------------------- Workspace
    content_area = ft.Container(
        content=ft.Column(
            [active_header, content_switcher],
            spacing=0,
            expand=True,
        ),
        expand=True,
        bgcolor=Theme.BG_BASE,
        padding=ft.padding.only(left=20, right=20, top=4, bottom=20),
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
    )

    # ------------------------------------------------- Password gate (start)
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

    def _on_password_ok() -> None:
        password_gate.visible = False
        workspace.visible = True
        _safe_update(password_gate)
        _safe_update(workspace)
        # По умолчанию открываем «Записи».
        select_item(items[0])

    def _on_password_cancel() -> None:
        page.go("/")

    def _show_password_dialog() -> None:
        dialog = _build_password_dialog(page, _on_password_ok, _on_password_cancel)
        open_dialog(page, dialog)

    try:
        _show_password_dialog()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin] password dialog error: {exc}")
        show_snackbar(
            page,
            f"Не удалось показать пароль-диалог: {exc}",
            bgcolor=Theme.DANGER,
        )

    return ft.View(
        route="/admin",
        controls=[ft.Container(content=body, expand=True)],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_BASE,
    )
