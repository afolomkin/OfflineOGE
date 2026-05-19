"""Панель «Записи» — CRUD для ``test_history`` в стиле Win11 Fluent / iOS.

Новая (этап 1.10) реализация полностью переписана с нуля: бизнес-логика
(чтение, фильтрация, сохранение, каскад) живёт в
``fapp.services.admin``, здесь — только чистый Flet-UI.

Архитектура UI:

* **Шапка** (Header) — крупный заголовок «Управление записями»,
  итоговый счётчик (``X из Y``) и панель управления: iOS-like строка
  поиска (по ФИО/классу/варианту) с иконкой лупы, ``ft.Dropdown`` фильтр
  по классу и пара полей «Период с / по» (дата YYYY-MM-DD), плюс
  «Сбросить» и «Обновить».

* **Таблица** — собирается через ``ft.ListView`` (виртуализированный
  список), а не ``ft.DataTable``: дешевле на 1000+ записях, и каждую
  строку можно стилизовать как ``ft.Container`` с ``on_hover`` (мягкая
  заливка ``Theme.BG_HOVER``) и нижним бордером ``Theme.DIVIDER``.

* Колонки: «Дата», «Ученик», «Класс», «Вариант», «Балл» (бейдж),
  «Время», «Действия» (карандаш-edit + корзина-delete). Иконки
  ненавязчивые ``Theme.TEXT_MUTED``, при наведении подсвечиваются
  ``Theme.PRIMARY`` / ``Theme.DANGER``. У «подозрительных» (``#variant``)
  записей текст приглушён ``Theme.TEXT_TERTIARY`` и колонка «Балл»
  получает striped-вид.

* **Модалка редактирования** — кастомный ``ft.AlertDialog`` со
  скруглением 14 px, аккуратной формой по 7 мета-полям + 10 баллам
  (0/1) в виде сегментной полоски. Сохранение пересчитывает
  ``total/grade`` и (если поменялись баллы) предлагает каскадный
  диалог по соседям с тем же ``image+answer``. Все диалоги
  открываются через ``open_dialog`` из ``fapp.views._dialogs``.

* **Модалка удаления** — короткое подтверждение «Удалить запись?»
  с DANGER-кнопкой; повторное «Подозрительная» делает запись
  blocked/unblocked без полного удаления.
"""
from __future__ import annotations

from typing import Callable

import flet as ft

from fapp import icons
from fapp.services import admin as admin_svc
from fapp.services.stats import invalidate_main_dashboard_cache
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.stats_view import invalidate_stats_panel_cache

# ----------------------------------------------------------------- constants

_ALL_CLASSES_OPTION = "__all__"
_ROW_HEIGHT = 40

# Ленивая пагинация (этап «исправление долгой загрузки записей»).
# Первый чанк ``_PAGE_SIZE`` рендерится синхронно при ``_refresh()``,
# далее — по клику «Показать ещё» или автоматически при скролле к
# концу таблицы. На 200+ записях это устраняет «фриз» UI: вместо
# построения всех ``ft.Container``-строк сразу мы строим ~50 и
# догружаем остальные пачками по ``_NEXT_PAGE_SIZE``.
#
# ``_SCROLL_LOAD_THRESHOLD`` — доля прокрученной высоты, при которой
# срабатывает автодогрузка (0.85 = когда пользователь долистал до
# 85 % текущей видимой области). ``_SCROLL_THROTTLE_MS`` — троттл
# ``on_scroll``-событий: события в Flet 0.84+ прилетают пачками, и
# без троттла каждая пачка дёргала бы ``body.update()`` (см.
# исторический баг в ``stats/time_check.py``, этап 1.7.1). Связка
# «100 мс throttle + ``_is_loading_more``-guard» гарантирует ровно
# один реальный вызов ``_append_page()`` на событие скролла.
_PAGE_SIZE = 50
_NEXT_PAGE_SIZE = 100
_SCROLL_LOAD_THRESHOLD = 0.85
_SCROLL_THROTTLE_MS = 100
_RECORDS_CACHE_KEY = "_admin_records_cache"

# Колонки таблицы: (key, label, width, alignment).
_COL_DATE = ("date", "Дата", 110, ft.Alignment.CENTER_LEFT)
_COL_STUDENT = ("student", "Ученик", 240, ft.Alignment.CENTER_LEFT)
_COL_KLASS = ("klass", "Класс", 80, ft.Alignment.CENTER)
_COL_VARIANT = ("variant", "Вариант", 110, ft.Alignment.CENTER_LEFT)
_COL_SCORE = ("score", "Балл", 110, ft.Alignment.CENTER)
_COL_DURATION = ("duration", "Время", 90, ft.Alignment.CENTER)
_COL_ACTIONS = ("actions", "Действия", 110, ft.Alignment.CENTER_RIGHT)

_COLUMNS = [
    _COL_DATE,
    _COL_STUDENT,
    _COL_KLASS,
    _COL_VARIANT,
    _COL_SCORE,
    _COL_DURATION,
    _COL_ACTIONS,
]

_TABLE_ROW_HOVER = Theme.BG_HOVER
_TABLE_ROW_SELECTED = Theme.PRIMARY_LIGHT
_COMPUTER_PALETTE = [
    "#E8F0FE", "#E6F7ED", "#FFF3E0", "#F3E8FF", "#FCE4EC",
    "#E0F7FA", "#FFF8E1", "#E8EAF6", "#F1F8E9", "#FBE9E7",
    "#E8E8E8", "#E3F2FD", "#F9FBE7", "#EDE7F6", "#F1F0E8",
]
_PANEL_SHADOW = ft.BoxShadow(
    spread_radius=-10,
    blur_radius=28,
    color=ft.Colors.with_opacity(0.12, Theme.SHADOW_COLOR),
    offset=ft.Offset(0, 18),
)


def _metric_card(label: str, value: str, icon: str, color: str) -> ft.Container:
    return ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    content=ft.Icon(icon, size=18, color=color),
                    width=38,
                    height=38,
                    alignment=ft.Alignment.CENTER,
                    bgcolor=ft.Colors.with_opacity(0.12, color),
                    border_radius=12,
                ),
                ft.Column(
                    [
                        ft.Text(
                            label,
                            size=Theme.SIZE_SMALL,
                            color=Theme.TEXT_TERTIARY,
                            weight=ft.FontWeight.W_600,
                        ),
                        ft.Text(
                            value,
                            size=Theme.SIZE_XLARGE,
                            color=Theme.TEXT_PRIMARY,
                            weight=ft.FontWeight.W_700,
                        ),
                    ],
                    spacing=1,
                    tight=True,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            tight=True,
        ),
        padding=ft.padding.symmetric(horizontal=14, vertical=12),
        bgcolor=ft.Colors.with_opacity(0.78, Theme.BG_PANEL),
        border=ft.border.all(1, ft.Colors.with_opacity(0.78, Theme.BORDER)),
        border_radius=18,
    )


# ----------------------------------------------------------- shared helpers


def _safe_update(control: ft.Control) -> None:
    try:
        control.page
    except Exception:
        return
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin.records] update skipped: {exc}")


def _hover_state(e: ft.ControlEvent) -> bool:
    if isinstance(e.data, bool):
        return e.data
    if isinstance(e.data, str):
        return e.data.strip().lower() == "true"
    return bool(e.data)


def _grade_badge(grade: int, total: int) -> ft.Control:
    """Цветной бейдж с оценкой 2..5 + сумма за 10 заданий мелко справа.

    Цвет фона задаёт отношение к тесту: ``5`` — SUCCESS, ``4`` — INFO,
    ``3`` — WARNING, ``2`` — DANGER, прочее — серый. Это уголок с одного
    взгляда отличает «отличников» от «подозрительных».
    """
    palette = {
        5: (Theme.SUCCESS_LIGHT, Theme.SUCCESS),
        4: (Theme.PRIMARY_LIGHT, Theme.PRIMARY),
        3: (Theme.WARNING_LIGHT, Theme.WARNING_HOVER),
        2: (Theme.DANGER_LIGHT, Theme.DANGER),
    }
    bg, fg = palette.get(grade, (Theme.BG_HOVER, Theme.TEXT_TERTIARY))
    label = str(grade) if grade else "—"
    return ft.Row(
        [
            ft.Container(
                content=ft.Text(
                    label,
                    color=fg,
                    weight=ft.FontWeight.BOLD,
                    size=11,
                ),
                bgcolor=bg,
                width=22,
                height=18,
                alignment=ft.Alignment.CENTER,
                border_radius=4,
            ),
            ft.Text(
                f"{total}/10",
                color=Theme.TEXT_TERTIARY,
                size=9,
            ),
        ],
        spacing=4,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


# ---------------------------------------------------------- search textfield


def _build_search_field(on_change: Callable[[ft.ControlEvent], None]) -> ft.TextField:
    """iOS-like строка поиска: лёгкий фон, скругление, иконка лупы."""
    return ft.TextField(
        prefix_icon=icons.SEARCH,
        hint_text="Поиск по ФИО, классу или варианту…",
        hint_style=ft.TextStyle(color=Theme.TEXT_MUTED, size=Theme.SIZE_NORMAL),
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_SUBTLE,
        fill_color=Theme.BG_SUBTLE,
        filled=True,
        border_color="transparent",
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        content_padding=ft.padding.symmetric(horizontal=12, vertical=10),
        on_change=on_change,
        expand=True,
    )


def _build_class_dropdown(
    classes: list[str], on_select: Callable[[ft.ControlEvent], None]
) -> ft.Dropdown:
    """Дропдаун фильтра по классу. ``on_select`` — Flet 0.84+ event."""
    options = [
        ft.DropdownOption(key=_ALL_CLASSES_OPTION, text="Все классы"),
    ] + [ft.DropdownOption(key=k, text=k) for k in classes]
    return ft.Dropdown(
        label="Класс",
        value=_ALL_CLASSES_OPTION,
        options=options,
        width=140,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        label_style=ft.TextStyle(
            color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL,
        ),
        text_style=ft.TextStyle(
            color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL,
        ),
        on_select=on_select,
    )


def _build_date_field(label: str, on_change: Callable) -> ft.TextField:
    """Поле даты в формате YYYY-MM-DD (лексикографическое сравнение)."""
    return ft.TextField(
        label=label,
        hint_text="ГГГГ-ММ-ДД",
        prefix_icon=icons.CALENDAR_TODAY,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        width=180,
        label_style=ft.TextStyle(
            color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL,
        ),
        hint_style=ft.TextStyle(color=Theme.TEXT_MUTED, size=Theme.SIZE_SMALL),
        content_padding=ft.padding.symmetric(horizontal=10, vertical=10),
        on_change=on_change,
    )


# ---------------------------------------------------------- table builders


def _header_cell(label: str, width: int, align: ft.Alignment) -> ft.Container:
    return ft.Container(
        content=ft.Text(
            label.upper(),
            size=10,
            color=Theme.TEXT_TERTIARY,
            weight=ft.FontWeight.BOLD,
        ),
        width=width,
        padding=ft.padding.symmetric(horizontal=10, vertical=6),
        alignment=align,
    )


def _data_cell(content: ft.Control, width: int, align: ft.Alignment) -> ft.Container:
    return ft.Container(
        content=content,
        width=width,
        padding=ft.padding.symmetric(horizontal=10, vertical=4),
        alignment=align,
    )


def _build_action_icon(
    icon: str,
    *,
    base_color: str,
    hover_color: str,
    tooltip: str,
    on_click: Callable[[ft.ControlEvent], None],
) -> ft.Container:
    """IconButton-as-Container с явной hover-анимацией (стабильнее в 0.84+).

    ``ft.IconButton`` с ``style.color`` иногда не реагирует на hover;
    собранный «руками» Container даёт нам полный контроль над
    цветом иконки + фоном на hover.
    """
    icon_widget = ft.Icon(icon, size=14, color=base_color)
    container = ft.Container(
        content=icon_widget,
        width=26,
        height=26,
        alignment=ft.Alignment.CENTER,
        border_radius=8,
        bgcolor="transparent",
        tooltip=tooltip,
        on_click=on_click,
        ink=True,
        animate=ft.Animation(
            duration=140, curve=ft.AnimationCurve.EASE_OUT
        ),
    )

    def _on_hover(e: ft.ControlEvent) -> None:
        hovering = _hover_state(e)
        icon_widget.color = hover_color if hovering else base_color
        container.bgcolor = (
            ft.Colors.with_opacity(0.08, hover_color) if hovering else "transparent"
        )
        _safe_update(container)

    container.on_hover = _on_hover
    return container


# --------------------------------------------------------- editor modal form


def _editor_field(
    label: str,
    value: str,
    *,
    width: int = 200,
    hint: str = "",
    on_change: Callable[[ft.ControlEvent], None] | None = None,
) -> ft.TextField:
    return ft.TextField(
        label=label,
        value=value,
        hint_text=hint,
        width=width,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_PANEL,
        fill_color=Theme.BG_PANEL,
        filled=True,
        border_color=Theme.BORDER,
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        content_padding=ft.padding.symmetric(horizontal=12, vertical=10),
        label_style=ft.TextStyle(
            color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL,
        ),
        hint_style=ft.TextStyle(color=Theme.TEXT_MUTED, size=Theme.SIZE_SMALL),
        on_change=on_change,
    )


def _score_chip(
    task_num: int,
    initial: int,
) -> ft.Container:
    """Чип балла за задание: клик переключает 0↔1.

    Состояние «решено» = ``data["score"] == 1`` хранится в
    ``Container.data``; visual обновляем в ``_render``. Цвет фона:
    SUCCESS (зелёный) для 1, BG_HOVER (нейтральный) для 0 — Apple-like
    «лампочка» теста.
    """
    chip = ft.Container(
        width=44,
        height=44,
        border_radius=12,
        ink=True,
        animate=ft.Animation(duration=140, curve=ft.AnimationCurve.EASE_OUT),
        data={"task_num": task_num, "score": int(bool(initial))},
        tooltip=f"Задание {task_num}: 0/1",
    )
    label = ft.Text(
        str(task_num),
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_TERTIARY,
        weight=ft.FontWeight.W_500,
    )
    icon = ft.Icon(icons.CHECK, size=14, color=Theme.TEXT_ON_PRIMARY)
    chip.content = ft.Column(
        [icon, label],
        spacing=0,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER,
        tight=True,
    )

    def _render(c: ft.Container) -> None:
        score = c.data["score"] if isinstance(c.data, dict) else 0
        if score == 1:
            c.bgcolor = Theme.SUCCESS
            c.border = ft.border.all(1, Theme.SUCCESS_HOVER)
            icon.visible = True
            icon.color = Theme.TEXT_ON_PRIMARY
            label.color = Theme.TEXT_ON_PRIMARY
            label.weight = ft.FontWeight.BOLD
        else:
            c.bgcolor = Theme.BG_HOVER
            c.border = ft.border.all(1, Theme.BORDER)
            icon.visible = False
            label.color = Theme.TEXT_TERTIARY
            label.weight = ft.FontWeight.W_500

    def _on_click(_e: ft.ControlEvent) -> None:
        if not isinstance(chip.data, dict):
            return
        chip.data["score"] = 0 if chip.data["score"] == 1 else 1
        _render(chip)
        _safe_update(chip)

    chip.on_click = _on_click
    _render(chip)
    return chip


# ------------------------------------------------------------------- panel


def build_records_panel(page: ft.Page) -> ft.Control:
    """Собирает панель «Записи» (CRUD для ``test_history``)."""
    db_path = admin_svc.db_path_for(state.filepath)

    # ---- состояние панели (живёт в замыкании) -----------------------
    cached_records = state.extra.get(_RECORDS_CACHE_KEY)
    if isinstance(cached_records, dict) and cached_records.get("db_path") == db_path:
        cached_rows = cached_records.get("records")
        records: list[list[str]] = (
            list(cached_rows)
            if isinstance(cached_rows, list)
            else admin_svc.read_records(db_path)
        )
    else:
        records = admin_svc.read_records(db_path)
        state.extra[_RECORDS_CACHE_KEY] = {"db_path": db_path, "records": records}
    classes: list[str] = admin_svc.collect_classes(records)
    filtered_indices: list[int] = list(range(len(records)))
    # ``ordered_indices`` — индексы в порядке отображения (новые сверху).
    # Хранится отдельно от ``filtered_indices``, чтобы ``_append_page``
    # знал, какие именно строки достраивать после очередного скролла.
    ordered_indices: list[int] = []
    # Сколько строк уже вставлено в ``list_view.controls``. Сбрасывается
    # в ``_refresh()`` при смене фильтров; растёт в ``_append_page()``.
    displayed_count: int = 0
    # Guard от повторных ``on_scroll``-срабатываний пока чанк ещё не
    # дорендерился. См. комментарий у ``_SCROLL_THROTTLE_MS``.
    is_loading_more: bool = False
    selected_idx: int = -1

    # row containers, ключ = orig_idx; нужны для обновления подсветки
    # выбранной строки без полного пересоздания ListView.
    row_refs: dict[int, ft.Container] = {}
    computer_colors: dict[str, str] = {}

    # ---- header controls --------------------------------------------
    title = ft.Text(
        "Управление записями",
        size=28,
        weight=ft.FontWeight.W_700,
        color=Theme.TEXT_PRIMARY,
    )
    counter = ft.Text(
        "",
        size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_TERTIARY,
    )

    # ---- list view --------------------------------------------------
    # ``item_extent`` фиксирует высоту строки на стороне Flutter —
    # ListView пропускает per-item measure pass и рендерит только
    # видимое окно (огромный выигрыш CPU на 1000+ записях; такой же
    # приём используется в ``stats/time_check.py``).
    #
    # ``on_scroll`` + ``scroll_interval=100`` дают throttled-события,
    # на которых сидит автодогрузка следующего чанка (``_on_scroll``).
    list_view = ft.ListView(
        controls=[],
        expand=True,
        spacing=0,
        padding=0,
        item_extent=_ROW_HEIGHT,
        cache_extent=_ROW_HEIGHT * 4,
        scroll_interval=_SCROLL_THROTTLE_MS,
    )

    # Индикатор подгрузки следующего чанка — компактный CircularProgress
    # (Flet ``ProgressRing``) поверх таблицы. Видна только пока
    # ``_append_page()`` работает; в обычном состоянии скрыта.
    loading_bar = ft.Container(
        content=ft.ProgressRing(
            width=22,
            height=22,
            stroke_width=2.4,
            color=Theme.PRIMARY,
        ),
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.symmetric(vertical=6),
        visible=False,
    )

    # «Показать ещё»-футер: текст-статус + кнопка. Управляется
    # ``_refresh_footer``; кликом по кнопке запускается ``_append_page``,
    # тот же метод вызывается и из ``_on_scroll``. Двойной вход не
    # страшен — ``is_loading_more`` guard сериализует вызовы.
    more_status = ft.Text(
        "",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_MUTED,
    )
    more_btn = ft.OutlinedButton(
        content=ft.Text(
            "Показать ещё",
            color=Theme.PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        style=ft.ButtonStyle(
            side=ft.BorderSide(1, Theme.PRIMARY),
            overlay_color=Theme.PRIMARY_LIGHT,
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
        visible=False,
    )
    footer = ft.Container(
        content=ft.Row(
            [more_btn, more_status],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=16, vertical=10),
        alignment=ft.Alignment.CENTER_LEFT,
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(top=ft.BorderSide(1, Theme.DIVIDER)),
        visible=False,
    )
    empty_state = ft.Container(
        content=ft.Column(
            [
                ft.Icon(
                    icons.SEARCH,
                    size=48,
                    color=Theme.TEXT_MUTED,
                ),
                ft.Text(
                    "Записи не найдены",
                    size=Theme.SIZE_LARGE,
                    weight=ft.FontWeight.W_500,
                    color=Theme.TEXT_SECONDARY,
                ),
                ft.Text(
                    "Попробуйте изменить условия поиска или фильтры.",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_MUTED,
                ),
            ],
            spacing=8,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            tight=True,
        ),
        alignment=ft.Alignment.CENTER,
        visible=False,
        padding=ft.padding.all(40),
    )

    def _row_apply_state(row: ft.Container, selected: bool, hovering: bool) -> None:
        if selected:
            row.bgcolor = _TABLE_ROW_SELECTED
        elif hovering:
            row.bgcolor = _TABLE_ROW_HOVER
        else:
            row_data = row.data if isinstance(row.data, dict) else {}
            row.bgcolor = row_data.get("comp_color") or Theme.BG_PANEL

    def _build_row(summary: admin_svc.RecordSummary) -> ft.Container:
        comp_color = computer_colors.get(summary.computer_name or "")
        base_bg = comp_color if comp_color else Theme.BG_PANEL
        # Дата
        date_text = ft.Text(
            summary.date or "—",
            size=11,
            color=Theme.TEXT_PRIMARY if not summary.is_blocked else Theme.TEXT_TERTIARY,
            weight=ft.FontWeight.W_500,
        )

        # Ученик: «Фамилия Имя» крупно + класс мелко (двухстрочная ячейка)
        full_name = summary.student_full_name or "—"
        student_block = ft.Column(
            [
                ft.Text(
                    full_name,
                    size=11,
                    color=(
                        Theme.TEXT_PRIMARY
                        if not summary.is_blocked
                        else Theme.TEXT_TERTIARY
                    ),
                    weight=ft.FontWeight.W_500,
                    no_wrap=True,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
                ft.Text(
                    summary.computer_name or "",
                    size=9,
                    color=Theme.TEXT_MUTED,
                    no_wrap=True,
                    overflow=ft.TextOverflow.ELLIPSIS,
                ),
            ],
            spacing=0,
            tight=True,
        )

        klass_chip = ft.Container(
            content=ft.Text(
                summary.klass or "—",
                size=10,
                color=Theme.TEXT_SECONDARY,
                weight=ft.FontWeight.W_600,
            ),
            bgcolor=Theme.BG_SUBTLE,
            border=ft.border.all(1, Theme.BORDER),
            border_radius=4,
            padding=ft.padding.symmetric(horizontal=6, vertical=1),
        )

        variant_text = ft.Row(
            [
                (
                    ft.Icon(icons.WARNING_AMBER, size=12, color=Theme.WARNING)
                    if summary.is_blocked
                    else ft.Container(width=0, height=0)
                ),
                ft.Text(
                    summary.variant or "—",
                    size=11,
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.W_500,
                    selectable=True,
                ),
            ],
            spacing=3,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        score_badge = _grade_badge(summary.grade, summary.total_score)

        duration_text = ft.Text(
            summary.duration or "—",
            size=11,
            color=Theme.TEXT_SECONDARY,
        )

        # Действия: иконки edit/delete с явным hover-цветом.
        edit_btn = _build_action_icon(
            icons.EDIT,
            base_color=Theme.TEXT_MUTED,
            hover_color=Theme.PRIMARY,
            tooltip="Редактировать",
            on_click=lambda _e, idx=summary.orig_idx: _on_edit(idx),
        )
        delete_btn = _build_action_icon(
            icons.DELETE_OUTLINE,
            base_color=Theme.TEXT_MUTED,
            hover_color=Theme.DANGER,
            tooltip="Удалить",
            on_click=lambda _e, idx=summary.orig_idx: _on_delete(idx),
        )
        actions = ft.Row(
            [edit_btn, delete_btn],
            spacing=4,
            alignment=ft.MainAxisAlignment.END,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        cells = [
            _data_cell(date_text, _COL_DATE[2], _COL_DATE[3]),
            _data_cell(student_block, _COL_STUDENT[2], _COL_STUDENT[3]),
            _data_cell(klass_chip, _COL_KLASS[2], _COL_KLASS[3]),
            _data_cell(variant_text, _COL_VARIANT[2], _COL_VARIANT[3]),
            _data_cell(score_badge, _COL_SCORE[2], _COL_SCORE[3]),
            _data_cell(duration_text, _COL_DURATION[2], _COL_DURATION[3]),
            _data_cell(actions, _COL_ACTIONS[2], _COL_ACTIONS[3]),
        ]
        row = ft.Container(
            content=ft.Row(
                cells,
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            height=_ROW_HEIGHT,
            bgcolor=base_bg,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            on_click=lambda _e, idx=summary.orig_idx: _on_select(idx),
            animate=ft.Animation(
                duration=120, curve=ft.AnimationCurve.EASE_OUT
            ),
            data={"orig_idx": summary.orig_idx, "selected": False, "comp_color": comp_color},
        )

        def _on_hover(e: ft.ControlEvent) -> None:
            hovering = _hover_state(e)
            data = row.data if isinstance(row.data, dict) else {}
            _row_apply_state(row, bool(data.get("selected")), hovering)
            _safe_update(row)

        row.on_hover = _on_hover
        return row

    # ---- header table (sticky) --------------------------------------
    header_row = ft.Container(
        content=ft.Row(
            [_header_cell(label, width, align) for (_k, label, width, align) in _COLUMNS],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    # ---- refresh logic ----------------------------------------------
    def _current_criteria() -> admin_svc.FilterCriteria:
        klass_value = class_filter.value or ""
        if klass_value == _ALL_CLASSES_OPTION:
            klass_value = ""
        return admin_svc.normalize_criteria(
            query=search_field.value or "",
            klass=klass_value,
            date_from=date_from_field.value or "",
            date_to=date_to_field.value or "",
        )

    def _refresh_footer() -> None:
        """Обновляет статус «X из Y» и видимость кнопки «Показать ещё»."""
        total = len(ordered_indices)
        shown = displayed_count
        if total == 0:
            footer.visible = False
            more_btn.visible = False
            more_status.value = ""
        elif shown >= total:
            # Все строки уже отрендерены — кнопка прячется, текст
            # уточняет финальное число (на больших выборках это полезный
            # «якорь» подсказывающий, что данные подгружены целиком).
            footer.visible = total > _PAGE_SIZE
            more_btn.visible = False
            more_status.value = f"Показаны все {total} записей"
        else:
            footer.visible = True
            more_btn.visible = True
            remaining = total - shown
            next_n = min(_NEXT_PAGE_SIZE, remaining)
            more_btn.content = ft.Text(
                f"Показать ещё {next_n}",
                color=Theme.PRIMARY,
                weight=ft.FontWeight.W_600,
                size=Theme.SIZE_NORMAL,
            )
            more_status.value = f"Показано {shown} из {total}"
        _safe_update(footer)
        _safe_update(more_btn)
        _safe_update(more_status)

    def _append_page(chunk_size: int) -> None:
        """Достраивает следующие ``chunk_size`` строк в ``list_view``.

        Вызывается из ``_on_more`` (клик по «Показать ещё»), из
        ``_on_scroll`` (автодогрузка по скроллу), и в самом конце
        ``_refresh()``. Защищён ``is_loading_more``-флагом — несколько
        одновременных вызовов сериализуются в один реальный.
        """
        nonlocal displayed_count, is_loading_more
        total = len(ordered_indices)
        if displayed_count >= total or is_loading_more:
            return
        is_loading_more = True
        loading_bar.visible = True
        _safe_update(loading_bar)
        try:
            end_idx = min(displayed_count + chunk_size, total)
            new_rows: list[ft.Container] = []
            for i in range(displayed_count, end_idx):
                orig_idx = ordered_indices[i]
                summary = admin_svc.summarize(records[orig_idx], orig_idx)
                row = _build_row(summary)
                row_refs[orig_idx] = row
                new_rows.append(row)
            list_view.controls.extend(new_rows)
            displayed_count = end_idx
            _safe_update(list_view)
            _refresh_footer()
        finally:
            loading_bar.visible = False
            is_loading_more = False
            _safe_update(loading_bar)

    def _on_more(_e: ft.ControlEvent) -> None:
        _append_page(_NEXT_PAGE_SIZE)

    more_btn.on_click = _on_more

    def _on_scroll(e: ft.ControlEvent) -> None:
        """Автодогрузка при достижении ~85 % текущей видимой области.

        Flet 0.84+ присылает события пачками — мы:
        1. дросселируем их на стороне Flet (``on_scroll_interval=100``);
        2. на нашей стороне ставим ``is_loading_more``-guard, чтобы
           ``_append_page()`` точно не запускался параллельно.
        """
        if is_loading_more or displayed_count >= len(ordered_indices):
            return
        try:
            pixels = float(getattr(e, "pixels", 0) or 0)
            max_extent = float(getattr(e, "max_scroll_extent", 0) or 0)
        except (TypeError, ValueError):
            return
        if max_extent <= 0:
            return
        if pixels >= _SCROLL_LOAD_THRESHOLD * max_extent:
            _append_page(_NEXT_PAGE_SIZE)

    list_view.on_scroll = _on_scroll

    def _refresh() -> None:
        """Полная пересборка таблицы: пересчитываем фильтры и рендерим
        первый чанк ``_PAGE_SIZE``. Остальное догружается лениво."""
        nonlocal filtered_indices, ordered_indices, displayed_count
        nonlocal is_loading_more
        criteria = _current_criteria()
        filtered_indices = admin_svc.filter_records(records, criteria)
        # Новые сверху — как в tk-версии.
        ordered_indices = list(reversed(filtered_indices))

        computer_colors.clear()
        seen: set[str] = set()
        palette_idx = 0
        for idx in ordered_indices:
            comp = admin_svc.get_field(records[idx], admin_svc.IDX_COMPUTER, "").strip()
            if comp and comp not in seen:
                seen.add(comp)
                computer_colors[comp] = _COMPUTER_PALETTE[palette_idx % len(_COMPUTER_PALETTE)]
                palette_idx += 1

        list_view.controls = []
        row_refs.clear()
        displayed_count = 0
        is_loading_more = False

        total = len(records)
        shown = len(filtered_indices)
        if not records:
            counter.value = "Нет записей"
        elif shown == total:
            counter.value = f"Всего записей: {total}"
        else:
            counter.value = f"Показано: {shown} из {total}"

        empty_state.visible = shown == 0
        list_view.visible = shown > 0
        empty_state.expand = shown == 0
        list_view.expand = shown > 0

        _safe_update(counter)
        _safe_update(list_view)
        _safe_update(empty_state)

        if shown > 0:
            _append_page(_PAGE_SIZE)
        else:
            _refresh_footer()

    # ---- delete -----------------------------------------------------
    def _on_delete(orig_idx: int) -> None:
        if orig_idx < 0 or orig_idx >= len(records):
            return
        summary = admin_svc.summarize(records[orig_idx], orig_idx)
        student = summary.student_full_name or summary.variant or "запись"
        _show_confirm_delete(orig_idx, student)

    def _show_confirm_delete(orig_idx: int, label: str) -> None:
        dialog = ft.AlertDialog(
            modal=True,
            shape=ft.RoundedRectangleBorder(radius=14),
            bgcolor=Theme.BG_PANEL,
            title=ft.Row(
                [
                    ft.Icon(icons.WARNING_AMBER, size=22, color=Theme.DANGER),
                    ft.Text(
                        "Удалить запись?",
                        size=Theme.SIZE_LARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_PRIMARY,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                content=ft.Text(
                    f"Запись «{label}» будет удалена из test_history. "
                    "Действие нельзя отменить.",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_SECONDARY,
                ),
                width=420,
                bgcolor=Theme.BG_PANEL,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text(
                        "Отмена",
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                    on_click=lambda _e: _finish(False),
                ),
                ft.FilledButton(
                    content=ft.Text(
                        "Удалить",
                        color=Theme.TEXT_ON_PRIMARY,
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    style=ft.ButtonStyle(
                        bgcolor=Theme.DANGER,
                        color=Theme.TEXT_ON_PRIMARY,
                        overlay_color=Theme.DANGER_HOVER,
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                    on_click=lambda _e: _finish(True),
                ),
            ],
        )

        def _finish(do_delete: bool) -> None:
            if not do_delete:
                close_dialog(page, dialog)
                return
            close_dialog(page, dialog)
            _do_delete(orig_idx)
            try:
                page.update()
            except Exception:
                pass

        dialog.on_dismiss = lambda _e: _finish(False)
        open_dialog(page, dialog)

    def _do_delete(orig_idx: int) -> None:
        nonlocal selected_idx
        if orig_idx < 0 or orig_idx >= len(records):
            return
        from app.core.test_history_repo import delete_record

        record = records[orig_idx]
        variant_raw = admin_svc.get_field(record, admin_svc.IDX_VARIANT, "0")
        variant_id = int(variant_raw.lstrip("#"))
        del records[orig_idx]
        if selected_idx == orig_idx:
            selected_idx = -1
        try:
            delete_record(db_path, variant_id)
            _invalidate_stats_and_records_cache()
        except Exception as exc:
            show_snackbar(
                page,
                f"Не удалось удалить: {exc}",
                bgcolor=Theme.DANGER,
            )
            records[:] = admin_svc.read_records(db_path)
            _refresh()
            return
        _rebuild_classes()
        _refresh()
        show_snackbar(page, "Запись удалена", bgcolor=Theme.SUCCESS)

    # ---- edit modal -------------------------------------------------
    def _on_edit(orig_idx: int) -> None:
        if orig_idx < 0 or orig_idx >= len(records):
            return
        _show_edit_dialog(orig_idx)

    def _show_edit_dialog(orig_idx: int) -> None:
        record = records[orig_idx]
        # Полный редактор — все поля legacy-формата, по которым пользователь
        # может править запись вручную (как в tk-версии ``app/admin/panel.py``):
        # 7 мета + переключатель «подозрительная» + 10 файлов заданий + 10
        # ответов ученика + 10 чипов баллов + 10 времён + теория. Сохранение
        # пересчитывает ``total``/``grade`` и (если изменились баллы) предлагает
        # каскадный диалог по соседям с тем же ``image+answer``.

        meta_variant = _editor_field(
            "Вариант",
            admin_svc.variant_id(record),
            width=140,
            hint="100000-99999999",
        )
        meta_date = _editor_field(
            "Дата",
            admin_svc.get_field(record, admin_svc.IDX_DATE),
            width=160,
            hint="YYYY-MM-DD",
        )
        meta_duration = _editor_field(
            "Время",
            admin_svc.get_field(record, admin_svc.IDX_DURATION),
            width=120,
            hint="MM:SS",
        )
        meta_klass = _editor_field(
            "Класс",
            admin_svc.get_field(record, admin_svc.IDX_KLASS),
            width=120,
        )
        meta_lname = _editor_field(
            "Фамилия",
            admin_svc.get_field(record, admin_svc.IDX_LNAME),
            width=200,
        )
        meta_fname = _editor_field(
            "Имя",
            admin_svc.get_field(record, admin_svc.IDX_FNAME),
            width=180,
        )
        meta_och = _editor_field(
            "Отчество",
            admin_svc.get_field(record, admin_svc.IDX_OCH),
            width=200,
        )
        meta_computer = _editor_field(
            "Компьютер",
            admin_svc.get_field(record, admin_svc.IDX_COMPUTER),
            width=200,
        )

        is_currently_blocked = admin_svc.is_blocked(record)
        blocked_switch = ft.Switch(
            label="Помечена как подозрительная (исключается из статистики)",
            value=is_currently_blocked,
            active_color=Theme.WARNING,
            label_text_style=ft.TextStyle(
                color=Theme.TEXT_SECONDARY, size=Theme.SIZE_SMALL,
            ),
        )

        # 10 файлов заданий (поля 7..16). Полный путь к картинке варианта —
        # обычно длинный, поэтому растягиваем поле по ширине секции.
        image_fields: list[ft.TextField] = []
        for n in range(1, 11):
            image_fields.append(
                _editor_field(
                    f"Задание {n}",
                    admin_svc.get_field(
                        record, admin_svc.IDX_IMAGES.start + (n - 1)
                    ),
                    width=320,
                    hint="путь к файлу",
                )
            )

        # 10 ответов ученика (поля 17..26).
        answer_fields: list[ft.TextField] = []
        for n in range(1, 11):
            answer_fields.append(
                _editor_field(
                    f"Ответ {n}",
                    admin_svc.get_field(
                        record, admin_svc.IDX_ANSWERS.start + (n - 1)
                    ),
                    width=130,
                )
            )

        # 10 чипов баллов 0/1
        score_chips: list[ft.Container] = []
        for n in range(1, 11):
            initial = 0
            try:
                initial = int(
                    admin_svc.get_field(
                        record, admin_svc.IDX_SCORES.start + (n - 1), "0"
                    )
                )
            except (TypeError, ValueError):
                initial = 0
            score_chips.append(_score_chip(n, initial))

        # 10 значений времени (поля 38..47). Формат «<n>-<m>.<ss>» — см.
        # ``test_history_repo._format_legacy_line``; правим как plain text.
        time_fields: list[ft.TextField] = []
        for n in range(1, 11):
            time_fields.append(
                _editor_field(
                    f"Время {n}",
                    admin_svc.get_field(
                        record, admin_svc.IDX_TIMES.start + (n - 1)
                    ),
                    width=130,
                    hint=f"{n}-0.00",
                )
            )

        # Теория (поля 50..51): суммарное количество просмотров и список
        # задач (csv номеров), где была открыта теория.
        theory_total_field = _editor_field(
            "Теория (всего)",
            admin_svc.get_field(record, admin_svc.IDX_THEORY_TOTAL),
            width=160,
            hint="0",
        )
        theory_used_field = _editor_field(
            "Теория по заданиям",
            admin_svc.get_field(record, admin_svc.IDX_THEORY_USED),
            width=420,
            hint="напр. 1,3,3,7",
        )

        def _section_label(text: str) -> ft.Text:
            return ft.Text(
                text,
                size=Theme.SIZE_SMALL,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_TERTIARY,
            )

        def _grid_rows(controls: list[ft.Control], per_row: int) -> list[ft.Row]:
            rows: list[ft.Row] = []
            for i in range(0, len(controls), per_row):
                rows.append(
                    ft.Row(
                        controls[i : i + per_row],
                        spacing=10,
                        wrap=True,
                    )
                )
            return rows

        meta_block = ft.Column(
            [
                _section_label("Информация о записи"),
                ft.Row(
                    [meta_variant, meta_date, meta_duration],
                    spacing=10,
                    wrap=True,
                ),
                ft.Row(
                    [meta_klass, meta_lname, meta_fname],
                    spacing=10,
                    wrap=True,
                ),
                ft.Row(
                    [meta_och, meta_computer],
                    spacing=10,
                    wrap=True,
                ),
                blocked_switch,
            ],
            spacing=10,
            tight=True,
        )

        files_block = ft.Column(
            [_section_label("Файлы заданий"), *_grid_rows(image_fields, 2)],
            spacing=8,
            tight=True,
        )

        answers_block = ft.Column(
            [_section_label("Ответы ученика"), *_grid_rows(answer_fields, 5)],
            spacing=8,
            tight=True,
        )

        scores_block = ft.Column(
            [
                _section_label("Баллы за задания"),
                ft.Row(score_chips, spacing=6, wrap=True),
            ],
            spacing=8,
            tight=True,
        )

        times_block = ft.Column(
            [_section_label("Время на задание"), *_grid_rows(time_fields, 5)],
            spacing=8,
            tight=True,
        )

        theory_block = ft.Column(
            [
                _section_label("Теория"),
                ft.Row(
                    [theory_total_field, theory_used_field],
                    spacing=10,
                    wrap=True,
                ),
            ],
            spacing=8,
            tight=True,
        )

        # Сначала создаём диалог (без actions), чтобы _close/_save могли
        # ссылаться на ``dialog`` через прямой захват в замыкании, без
        # хрупкой пары ``Optional[...]`` + ``assert``. Actions подвешиваем
        # сразу после; ``on_dismiss`` ловит ESC/клик по scrim — на случай
        # если по какой-то причине кнопка «Отмена» не сработает.
        dialog = ft.AlertDialog(
            modal=True,
            shape=ft.RoundedRectangleBorder(radius=14),
            bgcolor=Theme.BG_PANEL,
            title=ft.Row(
                [
                    ft.Icon(icons.EDIT, size=22, color=Theme.PRIMARY),
                    ft.Text(
                        "Редактирование записи",
                        size=Theme.SIZE_LARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_PRIMARY,
                    ),
                ],
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                content=ft.Column(
                    [
                        meta_block,
                        ft.Divider(height=8, color=Theme.DIVIDER),
                        files_block,
                        ft.Divider(height=8, color=Theme.DIVIDER),
                        answers_block,
                        ft.Divider(height=8, color=Theme.DIVIDER),
                        scores_block,
                        ft.Divider(height=8, color=Theme.DIVIDER),
                        times_block,
                        ft.Divider(height=8, color=Theme.DIVIDER),
                        theory_block,
                    ],
                    spacing=12,
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                ),
                width=760,
                height=520,
                padding=ft.padding.only(top=4, right=4),
                bgcolor=Theme.BG_PANEL,
            ),
        )

        def _close(_e: ft.ControlEvent | None = None) -> None:
            close_dialog(page, dialog)

        def _save(_e: ft.ControlEvent | None = None) -> None:
            # Собираем правки без мутации оригинала, пока не убедимся, что
            # всё ОК; запоминаем «до» для каскад-диффа.
            edited = list(record)
            admin_svc.ensure_field(edited, admin_svc.IDX_THEORY_USED)

            # 1. variant + блокировка
            new_variant = (meta_variant.value or "").strip().lstrip("#")
            if blocked_switch.value:
                edited[admin_svc.IDX_VARIANT] = "#" + new_variant
            else:
                edited[admin_svc.IDX_VARIANT] = new_variant

            # 2. мета-поля
            edited[admin_svc.IDX_DATE] = (meta_date.value or "").strip()
            edited[admin_svc.IDX_DURATION] = (meta_duration.value or "").strip()
            edited[admin_svc.IDX_KLASS] = (meta_klass.value or "").strip()
            edited[admin_svc.IDX_LNAME] = (meta_lname.value or "").strip()
            edited[admin_svc.IDX_FNAME] = (meta_fname.value or "").strip()
            edited[admin_svc.IDX_OCH] = (meta_och.value or "").strip()
            edited[admin_svc.IDX_COMPUTER] = (meta_computer.value or "").strip()

            # 3. файлы заданий и ответы ученика
            for n, fld in enumerate(image_fields, start=1):
                idx = admin_svc.IDX_IMAGES.start + (n - 1)
                edited[idx] = (fld.value or "").strip()
            for n, fld in enumerate(answer_fields, start=1):
                idx = admin_svc.IDX_ANSWERS.start + (n - 1)
                edited[idx] = (fld.value or "").strip()

            # 4. баллы 0/1
            for chip in score_chips:
                if not isinstance(chip.data, dict):
                    continue
                task_num = int(chip.data["task_num"])
                score = int(chip.data["score"])
                idx = admin_svc.IDX_SCORES.start + (task_num - 1)
                edited[idx] = str(score)

            # 5. времена на задание
            for n, fld in enumerate(time_fields, start=1):
                idx = admin_svc.IDX_TIMES.start + (n - 1)
                edited[idx] = (fld.value or "").strip()

            # 6. теория
            edited[admin_svc.IDX_THEORY_TOTAL] = (
                theory_total_field.value or ""
            ).strip()
            edited[admin_svc.IDX_THEORY_USED] = (
                theory_used_field.value or ""
            ).strip()

            # 7. пересчёт total/grade
            admin_svc.recalculate_totals(edited)

            # 8. каскад
            score_changes = admin_svc.detect_score_changes(record, edited)
            cascade = admin_svc.find_cascade_matches(records, orig_idx, score_changes)

            # 9. применяем правку к оригиналу
            records[orig_idx] = edited
            _close()

            if cascade:
                _show_cascade_dialog(cascade, len(score_changes))
            else:
                try:
                    admin_svc.save_records(db_path, records)
                    _invalidate_stats_and_records_cache()
                    show_snackbar(page, "Запись сохранена", bgcolor=Theme.SUCCESS)
                except Exception as exc:
                    show_snackbar(
                        page,
                        f"Не удалось сохранить: {exc}",
                        bgcolor=Theme.DANGER,
                    )
                    # перечитаем с диска
                    records[:] = admin_svc.read_records(db_path)
            _rebuild_classes()
            _refresh()

        dialog.on_dismiss = _close
        dialog.actions = [
            ft.TextButton(
                content=ft.Text(
                    "Отмена",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_SECONDARY,
                ),
                on_click=_close,
            ),
            ft.FilledButton(
                content=ft.Row(
                    [
                        ft.Icon(
                            icons.SAVE, size=16, color=Theme.TEXT_ON_PRIMARY
                        ),
                        ft.Text(
                            "Сохранить",
                            color=Theme.TEXT_ON_PRIMARY,
                            weight=ft.FontWeight.W_600,
                            size=Theme.SIZE_NORMAL,
                        ),
                    ],
                    spacing=6,
                    tight=True,
                ),
                style=ft.ButtonStyle(
                    bgcolor=Theme.PRIMARY,
                    color=Theme.TEXT_ON_PRIMARY,
                    overlay_color=Theme.PRIMARY_HOVER,
                    shape=ft.RoundedRectangleBorder(radius=8),
                ),
                on_click=_save,
            ),
        ]
        open_dialog(page, dialog)

    def _show_cascade_dialog(
        matches: list[admin_svc.CascadeMatch], change_count: int
    ) -> None:
        """Спрашивает: применить ли изменение баллов ко всем найденным записям."""
        rows: list[ft.Control] = []
        for m in matches:
            ch_text = ", ".join(f"Зад.{c['num']}→{c['val']}" for c in m.changes)
            rows.append(
                ft.Container(
                    content=ft.Row(
                        [
                            _data_cell(
                                ft.Text(
                                    m.student_name or "—",
                                    size=Theme.SIZE_NORMAL,
                                    color=Theme.TEXT_PRIMARY,
                                ),
                                240,
                                ft.Alignment.CENTER_LEFT,
                            ),
                            _data_cell(
                                ft.Text(
                                    m.klass or "—",
                                    size=Theme.SIZE_NORMAL,
                                    color=Theme.TEXT_SECONDARY,
                                ),
                                80,
                                ft.Alignment.CENTER,
                            ),
                            _data_cell(
                                ft.Text(
                                    m.date or "—",
                                    size=Theme.SIZE_NORMAL,
                                    color=Theme.TEXT_SECONDARY,
                                ),
                                120,
                                ft.Alignment.CENTER_LEFT,
                            ),
                            _data_cell(
                                ft.Text(
                                    ch_text,
                                    size=Theme.SIZE_SMALL,
                                    color=Theme.PRIMARY,
                                    weight=ft.FontWeight.W_500,
                                ),
                                240,
                                ft.Alignment.CENTER_LEFT,
                            ),
                        ],
                        spacing=0,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                    height=42,
                )
            )

        cascade_list = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Row(
                            [
                                _header_cell("Ученик", 240, ft.Alignment.CENTER_LEFT),
                                _header_cell("Класс", 80, ft.Alignment.CENTER),
                                _header_cell("Дата", 120, ft.Alignment.CENTER_LEFT),
                                _header_cell("Изменения", 240, ft.Alignment.CENTER_LEFT),
                            ],
                            spacing=0,
                        ),
                        bgcolor=Theme.BG_SUBTLE,
                        border=ft.border.only(
                            bottom=ft.BorderSide(1, Theme.BORDER)
                        ),
                    ),
                    ft.Container(
                        content=ft.ListView(
                            controls=rows,
                            spacing=0,
                            padding=0,
                            expand=True,
                        ),
                        expand=True,
                    ),
                ],
                spacing=0,
                expand=True,
            ),
            bgcolor=Theme.BG_PANEL,
            border=ft.border.all(1, Theme.BORDER),
            border_radius=10,
            height=240,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
        )

        def _close(apply_all: bool) -> None:
            close_dialog(page, dialog)
            if apply_all:
                admin_svc.apply_cascade(matches)
                show_snackbar(
                    page,
                    f"Каскад применён к {len(matches)} записи(ям)",
                    bgcolor=Theme.SUCCESS,
                )
            try:
                admin_svc.save_records(db_path, records)
                _invalidate_stats_and_records_cache()
            except Exception as exc:
                show_snackbar(
                    page,
                    f"Не удалось сохранить: {exc}",
                    bgcolor=Theme.DANGER,
                )
                records[:] = admin_svc.read_records(db_path)
            _rebuild_classes()
            _refresh()

        dialog = ft.AlertDialog(
            modal=True,
            shape=ft.RoundedRectangleBorder(radius=14),
            bgcolor=Theme.BG_PANEL,
            title=ft.Text(
                f"Найдено {len(matches)} совпадений по ответам",
                size=Theme.SIZE_LARGE,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
            ),
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            f"Вы изменили {change_count} балл(а/ов). "
                            "Применить изменение ко всем записям с теми же ответами?",
                            size=Theme.SIZE_NORMAL,
                            color=Theme.TEXT_SECONDARY,
                        ),
                        cascade_list,
                    ],
                    spacing=12,
                    tight=True,
                ),
                width=760,
            ),
            actions=[
                ft.OutlinedButton(
                    content=ft.Text(
                        "Только текущая",
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    style=ft.ButtonStyle(
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                    on_click=lambda _e: _close(False),
                ),
                ft.FilledButton(
                    content=ft.Text(
                        "Применить ко всем",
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
                    on_click=lambda _e: _close(True),
                ),
            ],
        )
        dialog.on_dismiss = lambda _e: _close(False)
        open_dialog(page, dialog)

    # ---- toolbar wiring ---------------------------------------------
    def _on_search_change(_e: ft.ControlEvent) -> None:
        _refresh()

    def _on_class_change(_e: ft.ControlEvent) -> None:
        _refresh()

    def _on_date_change(_e: ft.ControlEvent) -> None:
        _refresh()

    def _on_reset(_e: ft.ControlEvent) -> None:
        search_field.value = ""
        class_filter.value = _ALL_CLASSES_OPTION
        date_from_field.value = ""
        date_to_field.value = ""
        for ctl in (search_field, class_filter, date_from_field, date_to_field):
            _safe_update(ctl)
        _refresh()

    def _on_reload(_e: ft.ControlEvent) -> None:
        records[:] = admin_svc.read_records(db_path)
        state.extra[_RECORDS_CACHE_KEY] = {"db_path": db_path, "records": records}
        _rebuild_classes()
        _refresh()
        show_snackbar(
            page,
            f"Обновлено: {len(records)} записей",
            bgcolor=Theme.PRIMARY,
        )

    def _rebuild_classes() -> None:
        nonlocal classes
        classes = admin_svc.collect_classes(records)
        # Подменяем options на лету; value сохраняем, если он ещё валиден.
        new_options = [
            ft.DropdownOption(key=_ALL_CLASSES_OPTION, text="Все классы"),
        ] + [ft.DropdownOption(key=k, text=k) for k in classes]
        class_filter.options = new_options
        if class_filter.value not in {_ALL_CLASSES_OPTION, *classes}:
            class_filter.value = _ALL_CLASSES_OPTION
        _safe_update(class_filter)

    search_field = _build_search_field(_on_search_change)
    class_filter = _build_class_dropdown(classes, _on_class_change)
    date_from_field = _build_date_field("С даты", _on_date_change)
    date_to_field = _build_date_field("По дату", _on_date_change)

    reset_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.CLOSE, size=16),
                ft.Text(
                    "Сбросить",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=10),
            color=Theme.TEXT_SECONDARY,
        ),
        tooltip="Сбросить все фильтры",
        on_click=_on_reset,
    )
    reload_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.REFRESH, size=16, color=Theme.PRIMARY),
                ft.Text(
                    "Обновить",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                    color=Theme.PRIMARY,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=10),
            side=ft.BorderSide(1, Theme.PRIMARY),
            overlay_color=Theme.PRIMARY_LIGHT,
        ),
        tooltip="Перечитать записи из БД",
        on_click=_on_reload,
    )

    # ---- layout -----------------------------------------------------
    title_row = ft.Row(
        [
            ft.Column(
                [title, counter],
                spacing=2,
                tight=True,
                expand=True,
            ),
            ft.Container(expand=True),
            _metric_card(
                "В базе",
                str(len(records)),
                icons.TABLE_CHART,
                Theme.PRIMARY,
            ),
            _metric_card(
                "Классов",
                str(len(classes)),
                icons.SCHOOL,
                Theme.ADMIN_ACCENT_ALT,
            ),
            reload_btn,
        ],
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    filters_row = ft.Row(
        [
            ft.Container(content=search_field, width=320),
            class_filter,
            date_from_field,
            date_to_field,
            reset_btn,
        ],
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        wrap=True,
        run_spacing=10,
    )

    header = ft.Container(
        content=ft.Column(
            [title_row, filters_row],
            spacing=18,
        ),
        padding=ft.padding.only(left=24, right=24, top=24, bottom=18),
    )

    # ---- detail panel (bottom) ---------------------------------------
    detail_content = ft.Column(spacing=6, scroll=ft.ScrollMode.AUTO, expand=True)
    detail_placeholder = ft.Container(
        content=ft.Column(
            [
                ft.Container(expand=True),
                ft.Icon(icons.INFO_OUTLINE, size=36, color=Theme.TEXT_MUTED),
                ft.Text(
                    "Выберите запись из таблицы",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_MUTED,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Container(expand=True),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        expand=True,
    )
    detail_box = ft.Container(
        content=detail_placeholder,
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=18,
        margin=ft.margin.only(left=22, right=22, bottom=22),
        shadow=_PANEL_SHADOW,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        expand=True,
        visible=False,
    )

    # ---- select handler — заполняет detail ---------------------------
    def _on_select(orig_idx: int) -> None:
        nonlocal selected_idx
        prev = row_refs.get(selected_idx)
        if prev is not None and isinstance(prev.data, dict):
            prev.data["selected"] = False
            _row_apply_state(prev, False, False)
            _safe_update(prev)
        selected_idx = orig_idx
        new_row = row_refs.get(orig_idx)
        if new_row is not None and isinstance(new_row.data, dict):
            new_row.data["selected"] = True
            _row_apply_state(new_row, True, False)
            _safe_update(new_row)

        if orig_idx < 0 or orig_idx >= len(records):
            return
        _fill_detail(records[orig_idx], orig_idx)

    def _fill_detail(record: list[str], orig_idx: int) -> None:
        summary = admin_svc.summarize(record, orig_idx)
        detail_content.controls.clear()

        def _lab(text: str) -> ft.Text:
            return ft.Text(text, size=10, color=Theme.TEXT_TERTIARY, weight=ft.FontWeight.BOLD)

        def _val(text: str) -> ft.Text:
            return ft.Text(text or "—", size=11, color=Theme.TEXT_PRIMARY, selectable=True)

        meta = ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Column([_lab("Ученик"), _val(summary.student_full_name)], spacing=1),
                    ft.Column([_lab("Класс"), _val(summary.klass)], spacing=1),
                    ft.Column([_lab("Компьютер"), _val(summary.computer_name)], spacing=1),
                ], spacing=20),
                ft.Row([
                    ft.Column([_lab("Вариант"), _val(summary.variant)], spacing=1),
                    ft.Column([_lab("Дата"), _val(summary.date)], spacing=1),
                    ft.Column([_lab("Время"), _val(summary.duration)], spacing=1),
                    ft.Column([_lab("Балл"), _val(f"{summary.total_score}/10 — {summary.grade}")], spacing=1),
                ], spacing=20),
            ], spacing=8),
            padding=ft.padding.all(14),
            bgcolor=Theme.BG_SUBTLE,
            border_radius=10,
        )

        tasks = ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [ft.Text(f"№{n}", size=9, color=Theme.TEXT_TERTIARY, width=18, text_align=ft.TextAlign.CENTER),
                         ft.Text(admin_svc.get_field(record, admin_svc.IDX_SCORES.start + n - 1, "—"), size=11, color=Theme.SUCCESS if admin_svc.get_field(record, admin_svc.IDX_SCORES.start + n - 1, "0") == "1" else Theme.DANGER, selectable=True, width=16, text_align=ft.TextAlign.CENTER),
                         ft.Text(admin_svc.get_field(record, admin_svc.IDX_ANSWERS.start + n - 1, ""), size=10, color=Theme.TEXT_SECONDARY, selectable=True, expand=True)],
                        spacing=4,
                    ) for n in range(1, 11)
                ],
                spacing=2,
            ),
            padding=ft.padding.only(left=14, right=14, top=8, bottom=8),
        )

        detail_content.controls = [meta, tasks]
        detail_box.content = detail_content
        detail_box.visible = True
        _safe_update(detail_box)

    # ---- split layout ------------------------------------------------
    top_card = ft.Container(
        content=ft.Column(
            [header_row, loading_bar, list_view, empty_state, footer],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=18,
        margin=ft.margin.only(left=22, right=22, top=0, bottom=0),
        shadow=_PANEL_SHADOW,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        expand=True,
    )

    body = ft.Column(
        [top_card, ft.Divider(height=1, color=Theme.DIVIDER), detail_box],
        spacing=0,
        expand=True,
    )

    panel = ft.Container(
        content=ft.Column(
            [header, body],
            spacing=0,
            expand=True,
        ),
        expand=True,
        bgcolor=Theme.BG_BASE,
    )

    # Первичный рендер.
    _refresh()
    return panel


def _invalidate_stats_and_records_cache() -> None:
    from fapp.views.admin.admin_view import invalidate_admin_panel

    state.extra.pop(_RECORDS_CACHE_KEY, None)
    invalidate_main_dashboard_cache()
    invalidate_stats_panel_cache()
    invalidate_admin_panel("records")
