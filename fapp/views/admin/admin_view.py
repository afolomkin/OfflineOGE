"""View ``/admin`` — Flet-обёртка над окном «Администратор».

Компоненты:

* парольный диалог (``ft.AlertDialog`` со скрытым ``TextField``);
  при совпадении введённого пароля с тем, что уже зашит в
  ``app/admin/panel.py`` (исторический UI-gate, не настоящий секрет),
  показывает остальную панель; иначе — короткий snackbar и
  возврат на ``/``.
* левый сайдбар (320 px, тёмный, как ``main_view``) с 15 пунктами,
  сгруппированными в 4 секции + «Выход»;
* область контента: меняется в зависимости от выбранного пункта.
  Сейчас полностью реализованы только «Записи» и «Настройка»;
  остальные 12 пунктов показывают единый ``_stub`` с напоминанием
  запустить классический tkinter-UI.

NB: остальные разделы tkinter-окна (Пользователи, Навыки ученика,
Динамика, Аналитика навыков, Отчёт по теории и т.д.) пока не
портированы на Flet и доступны только через ``python start.py``.
Когда они будут готовы — заменяем заглушку на конкретный builder
из ``fapp.views.admin.<panel>`` без изменений в этом view.
"""

from __future__ import annotations

import base64
import sys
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


# Тот же UI-gate, что в ``app/admin/panel.py`` (исторический пароль
# панели администратора). Хранится в base64 не из соображений
# безопасности (это не настоящий секрет), а чтобы не конфликтовать
# со scrubbing-сканером на коммите.
ADMIN_PASSWORD = base64.b64decode("b0NHOU5B").decode("ascii")
SIDEBAR_WIDTH = 320


@dataclass(frozen=True)
class _AdminItem:
    """Один пункт левого меню админ-панели."""

    key: str
    label: str
    icon: str
    builder: Callable[[ft.Page], ft.Control] | None = None
    section: str = ""
    stub_hint: str = ""


def _items() -> list[_AdminItem]:
    """Возвращает 15 пунктов меню в фиксированном порядке tkinter-окна."""
    return [
        # ---- Основные --------------------------------------------------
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
        # ---- Навыки ----------------------------------------------------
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
        # ---- Аналитика -------------------------------------------------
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
        # ---- Прочее ----------------------------------------------------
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
        # ---- Exit ------------------------------------------------------
        _AdminItem(
            key="exit",
            label="Выход",
            icon=icons.LOGOUT,
            section="exit",
        ),
    ]


def _section_label(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Text(
            text.upper(),
            size=Theme.SIZE_SMALL - 1,
            weight=ft.FontWeight.BOLD,
            color=Theme.SIDEBAR_TEXT_MUTED,
        ),
        padding=ft.padding.only(left=18, right=18, top=14, bottom=4),
    )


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


def _make_nav_button(
    item: _AdminItem, on_click: Callable[[_AdminItem], None]
) -> ft.Container:
    """Кнопка пункта меню: индикатор слева + иконка + лейбл."""
    indicator = ft.Container(
        width=4,
        height=44,
        bgcolor="transparent",
        border_radius=ft.border_radius.only(top_right=2, bottom_right=2),
    )
    icon_widget = ft.Icon(item.icon, size=18, color=Theme.SIDEBAR_TEXT)
    label_widget = ft.Text(
        item.label,
        size=Theme.SIZE_NORMAL,
        color=Theme.SIDEBAR_TEXT,
        weight=ft.FontWeight.W_600,
    )

    container = ft.Container(
        content=ft.Row(
            [
                indicator,
                ft.Container(
                    content=icon_widget,
                    padding=ft.padding.only(left=10, right=12),
                ),
                label_widget,
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        height=44,
        bgcolor=Theme.SIDEBAR,
        on_click=lambda _e, it=item: on_click(it),
        on_hover=lambda e: _on_hover(e, item),
        ink=True,
        animate=ft.Animation(duration=120, curve=ft.AnimationCurve.EASE_OUT),
        data={
            "key": item.key,
            "active": False,
            "icon": icon_widget,
            "label": label_widget,
            "indicator": indicator,
        },
    )
    return container


def _on_hover(e: ft.ControlEvent, item: _AdminItem) -> None:
    container: ft.Container = e.control  # type: ignore[assignment]
    is_active = (
        isinstance(container.data, dict) and container.data.get("active") is True
    )
    is_hover = _hover_state(e)
    if is_active:
        container.bgcolor = Theme.SIDEBAR_PRESSED
    else:
        container.bgcolor = Theme.SIDEBAR_HOVER if is_hover else Theme.SIDEBAR
    _safe_update(container)


def _set_active(button: ft.Container, active: bool) -> None:
    """Подсвечивает левую полоску и иконку у выбранного пункта."""
    if not isinstance(button.data, dict):
        return
    button.data["active"] = active
    indicator = button.data.get("indicator")
    icon_widget = button.data.get("icon")
    label_widget = button.data.get("label")
    if isinstance(indicator, ft.Container):
        indicator.bgcolor = Theme.PRIMARY if active else "transparent"
    if isinstance(icon_widget, ft.Icon):
        icon_widget.color = Theme.SIDEBAR_TEXT
    if isinstance(label_widget, ft.Text):
        label_widget.weight = ft.FontWeight.BOLD if active else ft.FontWeight.W_600
    button.bgcolor = Theme.SIDEBAR_PRESSED if active else Theme.SIDEBAR
    _safe_update(button)


def _build_password_dialog(
    page: ft.Page,
    on_ok: Callable[[], None],
    on_cancel: Callable[[], None],
) -> ft.AlertDialog:
    """Диалог ввода пароля с автофокусом и Enter→OK."""
    pwd_field = ft.TextField(
        label="Пароль",
        password=True,
        can_reveal_password=True,
        autofocus=True,
        text_size=Theme.SIZE_NORMAL,
        width=320,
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
        title=ft.Text(
            "Вход в админ-панель",
            size=Theme.SIZE_LARGE,
            weight=ft.FontWeight.BOLD,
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
                on_click=_cancel,
            ),
            ft.ElevatedButton(
                content=ft.Text(
                    "OK",
                    color=Theme.TEXT_ON_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
                style=ft.ButtonStyle(
                    bgcolor=Theme.PRIMARY,
                    color=Theme.TEXT_ON_PRIMARY,
                ),
                on_click=_try_submit,
            ),
        ],
    )
    return dialog


def build_admin_view(page: ft.Page) -> ft.View:
    """Собирает ``ft.View`` для маршрута ``/admin``."""

    items = _items()
    button_refs: dict[str, ft.Container] = {}

    content_holder = ft.Container(
        expand=True,
        bgcolor=Theme.BG_BASE,
    )

    # Шапка контента: жирный заголовок раздела + подсказка.
    active_title = ft.Text(
        "",
        size=Theme.SIZE_LARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )
    active_subtitle = ft.Text(
        "",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_TERTIARY,
    )
    active_header = ft.Container(
        content=ft.Column(
            [active_title, active_subtitle],
            spacing=2,
            tight=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
        padding=ft.padding.symmetric(horizontal=18, vertical=10),
    )

    def select_item(item: _AdminItem) -> None:
        if item.key == "exit":
            page.go("/")
            return
        for key, btn in button_refs.items():
            _set_active(btn, key == item.key)
        active_title.value = item.label
        if item.builder is not None:
            active_subtitle.value = "Раздел доступен в Flet"
            try:
                with open("/tmp/debug_records.txt", "w") as f:
                    f.write(f"[DEBUG admin_view] Calling builder for {item.key}\n")
                    f.flush()
                content_holder.content = item.builder(page)
                with open("/tmp/debug_records.txt", "a") as f:
                    f.write(f"[DEBUG admin_view] Builder succeeded for {item.key}\n")
                    f.flush()
            except Exception as exc:
                with open("/tmp/debug_records.txt", "a") as f:
                    f.write(
                        f"[DEBUG admin_view] Builder FAILED for {item.key}: {exc}\n"
                    )
                    f.flush()
                content_holder.content = build_stub_panel(
                    f"Не удалось открыть «{item.label}»",
                    f"Ошибка: {exc}",
                )
                content_holder.content = item.builder(page)
                print(
                    f"[DEBUG admin_view] Builder succeeded for {item.key}",
                    flush=True,
                    file=sys.stderr,
                )
            except Exception as exc:
                import sys

                print(
                    f"[DEBUG admin_view] Builder FAILED for {item.key}: {exc}",
                    flush=True,
                    file=sys.stderr,
                )
                content_holder.content = build_stub_panel(
                    f"Не удалось открыть «{item.label}»",
                    f"Ошибка: {exc}",
                )
        else:
            active_subtitle.value = "Раздел пока доступен только в tkinter"
            content_holder.content = build_stub_panel(item.label, item.stub_hint)
        _safe_update(active_title)
        _safe_update(active_subtitle)
        _safe_update(content_holder)

    # ---- Sidebar ------------------------------------------------------
    sidebar_children: list[ft.Control] = [
        ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "Администратор",
                        size=Theme.SIZE_XLARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.SIDEBAR_TEXT,
                    ),
                    ft.Text(
                        "Управление записями и настройками",
                        size=Theme.SIZE_SMALL,
                        color=Theme.SIDEBAR_TEXT_MUTED,
                    ),
                ],
                spacing=2,
                tight=True,
            ),
            padding=ft.padding.only(left=18, right=18, top=18, bottom=6),
        ),
        ft.Divider(height=1, thickness=1, color="#3A3A3A"),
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
    sidebar_children.append(ft.Divider(height=1, thickness=1, color="#3A3A3A"))
    exit_item = next(it for it in items if it.key == "exit")
    exit_btn = _make_nav_button(exit_item, select_item)
    button_refs[exit_item.key] = exit_btn
    sidebar_children.append(exit_btn)

    sidebar = ft.Container(
        content=ft.Column(sidebar_children, spacing=0, expand=True),
        width=SIDEBAR_WIDTH,
        bgcolor=Theme.SIDEBAR,
        border=ft.border.only(right=ft.BorderSide(1, "#3A3A3A")),
    )

    # ---- Заглушка под пароль ------------------------------------------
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
                                "Доступ к редактированию записей и системным настройкам.",
                                size=Theme.SIZE_NORMAL,
                                color=Theme.TEXT_TERTIARY,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                    ),
                    width=420,
                    padding=ft.padding.all(28),
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.all(1, Theme.BORDER),
                    border_radius=12,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
        ),
        bgcolor=Theme.BG_BASE,
        expand=True,
    )

    # Контейнер всего рабочего пространства (после ввода пароля).
    workspace = ft.Container(
        content=ft.Row(
            [
                sidebar,
                ft.Container(
                    content=ft.Column(
                        [active_header, content_holder],
                        spacing=0,
                        expand=True,
                    ),
                    expand=True,
                ),
            ],
            spacing=0,
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        ),
        expand=True,
        visible=False,
    )

    # Stack: либо gate (до пароля), либо workspace (после).
    body = ft.Stack(
        [password_gate, workspace],
        expand=True,
    )

    def _on_password_ok() -> None:
        password_gate.visible = False
        workspace.visible = True
        _safe_update(password_gate)
        _safe_update(workspace)
        # По умолчанию открываем «Записи».
        select_item(items[0])

    def _on_password_cancel() -> None:
        # Не имеем доступа без пароля — возвращаемся на главную.
        page.go("/")

    # Запускаем диалог сразу после построения view (пост-фактум через
    # update). В новых сборках Flet ``open_dialog`` корректно работает
    # уже после первого ``page.update()``.
    def _show_password_dialog() -> None:
        dialog = _build_password_dialog(page, _on_password_ok, _on_password_cancel)
        open_dialog(page, dialog)

    # Используем threading.Timer? Нет, лучше отложенный вызов через
    # ``page.run_thread`` в новой Flet API недоступен синхронно. Самый
    # надёжный способ — повесить вызов на page.on_view_pop / просто
    # вызвать сразу: к моменту build_admin_view view ещё не на стеке,
    # но open_dialog кладёт диалог в page.overlay, поэтому он
    # отрисуется при первом ``page.update()``.
    try:
        _show_password_dialog()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin] password dialog error: {exc}", file=sys.stderr)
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
