"""Панель «Пользователи» админ-окна.

Flet-аналог ``StudentsEditorWindow`` из ``app/editors/students_editor.py``:
читает и пишет таблицу ``students``, добавляет/редактирует/удаляет учеников,
фильтрует список и умеет пересчитывать средний балл по ``test_history``.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import os
import sqlite3

import flet as ft

from app.core import test_history_repo
from fapp import icons
from fapp.services import data_cache
from fapp.services.stats import invalidate_main_dashboard_cache
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.stats_view import invalidate_stats_panel_cache


_ALL_CLASSES_OPTION = "__all__"
_ROW_HEIGHT = 52
_TABLE_ROW_HOVER = Theme.BG_HOVER
_TABLE_ROW_SELECTED = Theme.PRIMARY_LIGHT

_COL_CLASS = (72, 0)
_COL_STUDENT = (260, 2)
_COL_AVG = (70, 0)
_COL_LEVEL = (70, 0)
_COL_ID = (80, 0)
_COL_ACTIONS = (104, 0)
_PANEL_SHADOW = ft.BoxShadow(
    spread_radius=-10,
    blur_radius=28,
    color=ft.Colors.with_opacity(0.12, Theme.SHADOW_COLOR),
    offset=ft.Offset(0, 18),
)
_SOFT_SHADOW = ft.BoxShadow(
    spread_radius=-8,
    blur_radius=22,
    color=ft.Colors.with_opacity(0.10, Theme.SHADOW_COLOR),
    offset=ft.Offset(0, 12),
)


def _metric_card(
    label: str, value: str | ft.Control, icon: str, color: str
) -> ft.Container:
    value_control: ft.Control
    if isinstance(value, str):
        value_control = ft.Text(
            value,
            size=Theme.SIZE_XLARGE,
            color=Theme.TEXT_PRIMARY,
            weight=ft.FontWeight.W_700,
        )
    else:
        value_control = value
    return ft.Container(
        content=ft.Row(
            [
                ft.Container(
                    content=ft.Icon(icon, size=18, color=color),
                    width=42,
                    height=42,
                    alignment=ft.Alignment.CENTER,
                    bgcolor=ft.Colors.with_opacity(0.13, color),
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
                        value_control,
                    ],
                    spacing=1,
                    tight=True,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            tight=True,
        ),
        padding=ft.padding.symmetric(horizontal=16, vertical=14),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.82, Theme.BORDER)),
        border_radius=18,
        shadow=_SOFT_SHADOW,
    )


@dataclass
class StudentRow:
    id: int | None
    klass: str
    lname: str
    fname: str
    och: str
    avg: float
    level: int

    @property
    def full_name(self) -> str:
        return " ".join(part for part in [self.lname, self.fname, self.och] if part)


def _safe_update(control: ft.Control) -> None:
    try:
        control.page
    except Exception:
        return
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin.users] update skipped: {exc}")


def _parse_float(value: str) -> float | None:
    try:
        return float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _parse_int(value: str) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _format_avg(value: float) -> str:
    text = f"{value:.2f}"
    return text.rstrip("0").rstrip(".")


def _avg_badge_colors(value: float) -> tuple[str, str]:
    if value >= 4.5:
        return Theme.SUCCESS_LIGHT, Theme.SUCCESS
    if value >= 3.5:
        return Theme.WARNING_LIGHT, Theme.WARNING
    return Theme.DANGER_LIGHT, Theme.DANGER


def _db_path() -> str:
    return os.path.join(state.filepath or "", "database.db")


def _load_students(db_path: str) -> list[StudentRow]:
    if not db_path or not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, COALESCE(klass, ''), lname, fname, COALESCE(och, ''), "
            "COALESCE(avg, 0.0), COALESCE(level, 0) "
            "FROM students ORDER BY klass, lname, fname"
        ).fetchall()
    finally:
        conn.close()
    return [
        StudentRow(
            id=int(row[0]),
            klass=str(row[1] or ""),
            lname=str(row[2] or ""),
            fname=str(row[3] or ""),
            och=str(row[4] or ""),
            avg=float(row[5] or 0.0),
            level=int(row[6] or 0),
        )
        for row in rows
    ]


def _upsert_student(db_path: str, student: StudentRow) -> int:
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        if student.id is None:
            cur.execute(
                "INSERT INTO students (klass, lname, fname, och, avg, level, skills) "
                "VALUES (?, ?, ?, ?, ?, ?, '{}')",
                (
                    student.klass,
                    student.lname,
                    student.fname,
                    student.och,
                    student.avg,
                    student.level,
                ),
            )
            new_id = int(cur.lastrowid or 0)
        else:
            new_id = int(student.id)
            cur.execute(
                "UPDATE students "
                "SET klass=?, lname=?, fname=?, och=?, avg=?, level=? "
                "WHERE id=?",
                (
                    student.klass,
                    student.lname,
                    student.fname,
                    student.och,
                    student.avg,
                    student.level,
                    new_id,
                ),
            )
            if cur.rowcount == 0:
                cur.execute(
                    "INSERT INTO students "
                    "(id, klass, lname, fname, och, avg, level, skills) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, '{}')",
                    (
                        new_id,
                        student.klass,
                        student.lname,
                        student.fname,
                        student.och,
                        student.avg,
                        student.level,
                    ),
                )
        conn.commit()
        return new_id
    finally:
        conn.close()


def _delete_student(db_path: str, student_id: int) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DELETE FROM students WHERE id=?", (student_id,))
        conn.commit()
    finally:
        conn.close()


def _recompute_avg_in_db(db_path: str) -> tuple[int, int]:
    students = _load_students(db_path)
    if not students:
        return (0, 0)

    index = {f"{s.klass} {s.lname} {s.fname} {s.och}": s for s in students}
    totals = {key: {"sum": 0.0, "count": 0} for key in index}

    for stat_line in test_history_repo.read_legacy_lines(db_path):
        fields = stat_line.strip().split("|")
        if len(fields) < 49:
            continue
        key = (
            f"{fields[3].strip()} {fields[4].strip()} "
            f"{fields[5].strip()} {fields[6].strip()}"
        )
        if key not in totals:
            continue
        mark = _parse_float(fields[48])
        if mark is None:
            continue
        totals[key]["sum"] += mark
        totals[key]["count"] += 1

    updated = 0
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        for key, total in totals.items():
            avg_mark = (
                round(total["sum"] / total["count"], 2)
                if total["count"] > 0
                else 3.0
            )
            cur.execute(
                "UPDATE students SET avg = ? WHERE id = ?",
                (avg_mark, index[key].id),
            )
            updated += cur.rowcount
        conn.commit()
    finally:
        conn.close()


def _invalidate_student_dependent_cache() -> None:
    from fapp.views.admin.admin_view import invalidate_admin_panel

    data_cache.invalidate()
    invalidate_main_dashboard_cache()
    invalidate_stats_panel_cache()
    for key in (
        "students",
        "records",
        "dynamics",
        "analytics",
        "skills",
        "skills_report",
        "problem_skills",
        "level_recalc",
        "level_reset",
    ):
        invalidate_admin_panel(key)
    return (updated, len(index))


def _classes(students: list[StudentRow]) -> list[str]:
    return sorted({s.klass for s in students if s.klass})


def _text_cell(
    text: str,
    *,
    color: str = Theme.TEXT_PRIMARY,
    weight: ft.FontWeight | None = None,
    size: int = Theme.SIZE_NORMAL,
) -> ft.Text:
    return ft.Text(
        text,
        color=color,
        weight=weight,
        size=size,
        no_wrap=True,
        overflow=ft.TextOverflow.ELLIPSIS,
    )


def _data_cell(
    content: ft.Control,
    width: int,
    expand: int = 0,
    *,
    align: ft.Alignment = ft.Alignment.CENTER_LEFT,
) -> ft.Container:
    return ft.Container(
        content=content,
        width=None if expand else width,
        expand=expand if expand else None,
        padding=ft.padding.symmetric(horizontal=8, vertical=0),
        alignment=align,
    )


def _header_cell(
    label: str,
    width: int,
    expand: int = 0,
    *,
    align: ft.Alignment,
) -> ft.Container:
    return _data_cell(
        ft.Text(
            label.upper(),
            size=Theme.SIZE_SMALL,
            color=Theme.TEXT_TERTIARY,
            weight=ft.FontWeight.BOLD,
            no_wrap=True,
        ),
        width,
        expand,
        align=align,
    )


def _dialog_field(
    label: str,
    *,
    width: int,
    value: str = "",
    keyboard_type: ft.KeyboardType | None = None,
    autofocus: bool = False,
    borderless: bool = False,
) -> ft.TextField:
    return ft.TextField(
        label=label,
        width=width,
        value=value,
        keyboard_type=keyboard_type,
        autofocus=autofocus,
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor="transparent" if borderless else Theme.BG_SUBTLE,
        fill_color="transparent" if borderless else Theme.BG_SUBTLE,
        filled=not borderless,
        border_color="transparent" if borderless else Theme.BORDER,
        focused_border_color="transparent" if borderless else Theme.PRIMARY,
        border_width=0 if borderless else 1,
        focused_border_width=0 if borderless else 2,
        border_radius=10,
        label_style=ft.TextStyle(color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL),
        content_padding=ft.padding.symmetric(horizontal=12, vertical=10),
    )


def _action_icon(
    icon: str,
    *,
    base_color: str,
    hover_color: str,
    tooltip: str,
    on_click,
) -> ft.Container:
    icon_widget = ft.Icon(icon, size=18, color=base_color)
    button = ft.Container(
        content=icon_widget,
        width=32,
        height=32,
        alignment=ft.Alignment.CENTER,
        border_radius=10,
        bgcolor="transparent",
        tooltip=tooltip,
        on_click=on_click,
        ink=True,
        animate=ft.Animation(duration=140, curve=ft.AnimationCurve.EASE_OUT),
    )

    def _hover(e: ft.ControlEvent) -> None:
        hovering = e.data == "true"
        icon_widget.color = hover_color if hovering else base_color
        button.bgcolor = (
            ft.Colors.with_opacity(0.08, hover_color) if hovering else "transparent"
        )
        _safe_update(button)

    button.on_hover = _hover
    return button


def _build_search_field(on_change) -> ft.TextField:
    return ft.TextField(
        prefix_icon=icons.SEARCH,
        hint_text="Поиск по ФИО, классу или ID…",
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
        width=320,
        on_change=on_change,
    )


def _build_class_dropdown(classes: list[str], on_select) -> ft.Dropdown:
    dropdown = ft.Dropdown(
        label="Класс",
        value=_ALL_CLASSES_OPTION,
        options=[
            ft.DropdownOption(key=_ALL_CLASSES_OPTION, text="Все классы"),
            *[ft.DropdownOption(key=klass, text=klass) for klass in classes],
        ],
        width=150,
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
        label_style=ft.TextStyle(color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL),
        text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
    )
    dropdown.on_select = on_select
    dropdown.on_change = on_select
    return dropdown


def build_users_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-панель «Пользователи»."""
    db_path = _db_path()
    students: list[StudentRow] = []
    selected_id: int | None = None
    row_refs: dict[int, ft.Container] = {}
    filters = {"query": "", "klass": _ALL_CLASSES_OPTION}

    title_text = ft.Text(
        "Пользователи",
        size=28,
        weight=ft.FontWeight.W_700,
        color=Theme.TEXT_PRIMARY,
    )
    subtitle_text = ft.Text(
        "Редактор таблицы students: класс, ФИО, средний балл и уровень",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_TERTIARY,
    )
    counter_text = ft.Text("", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY)
    student_metric = ft.Text(
        "0",
        size=Theme.SIZE_XLARGE,
        color=Theme.TEXT_PRIMARY,
        weight=ft.FontWeight.W_700,
    )
    class_metric = ft.Text(
        "0",
        size=Theme.SIZE_XLARGE,
        color=Theme.TEXT_PRIMARY,
        weight=ft.FontWeight.W_700,
    )

    list_view = ft.ListView(controls=[], expand=True, spacing=0, padding=0)
    empty_state = ft.Container(
        content=ft.Column(
            [
                ft.Icon(icons.PERSON, size=48, color=Theme.TEXT_MUTED),
                ft.Text(
                    "Ученики не найдены",
                    size=Theme.SIZE_LARGE,
                    weight=ft.FontWeight.W_600,
                    color=Theme.TEXT_SECONDARY,
                ),
                ft.Text(
                    "Измените поиск, фильтр класса или добавьте нового ученика.",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_TERTIARY,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
            tight=True,
        ),
        alignment=ft.Alignment.CENTER,
        expand=True,
        visible=False,
        padding=ft.padding.all(40),
    )

    def _row_apply_state(row: ft.Container, selected: bool, hovering: bool) -> None:
        if selected:
            row.bgcolor = _TABLE_ROW_SELECTED
        elif hovering:
            row.bgcolor = _TABLE_ROW_HOVER
        else:
            row.bgcolor = Theme.BG_PANEL

    async def _refresh_after_mount() -> None:
        for _ in range(8):
            await asyncio.sleep(0.05)
            try:
                class_filter.page
            except Exception:
                continue
            _refresh_class_options()
            _refresh_table()
            return

    def _schedule_refresh_after_mount() -> None:
        try:
            page.run_task(_refresh_after_mount)
        except Exception as exc:
            print(f"[fapp.admin.users] deferred refresh skipped: {exc}")

    def _refresh_class_options() -> None:
        class_values = _classes(students)
        class_metric.value = str(len(class_values))
        class_filter.options = [
            ft.DropdownOption(key=_ALL_CLASSES_OPTION, text="Все классы"),
            *[ft.DropdownOption(key=klass, text=klass) for klass in class_values],
        ]
        if filters["klass"] not in [_ALL_CLASSES_OPTION, *class_values]:
            filters["klass"] = _ALL_CLASSES_OPTION
            class_filter.value = _ALL_CLASSES_OPTION
        _safe_update(class_filter)
        _safe_update(class_metric)

    def _visible_students() -> list[StudentRow]:
        query = filters["query"].strip().lower()
        klass = filters["klass"]
        result: list[StudentRow] = []
        for student in students:
            if klass != _ALL_CLASSES_OPTION and student.klass != klass:
                continue
            haystack = " ".join(
                [
                    student.klass,
                    student.lname,
                    student.fname,
                    student.och,
                    str(student.id or ""),
                ]
            ).lower()
            if query and query not in haystack:
                continue
            result.append(student)
        return result

    def _select(student_id: int | None) -> None:
        nonlocal selected_id
        old_id = selected_id
        selected_id = student_id
        for sid in {old_id, selected_id}:
            if sid is None or sid not in row_refs:
                continue
            row = row_refs[sid]
            data = row.data or {}
            data["selected"] = sid == selected_id
            row.data = data
            _row_apply_state(row, bool(data["selected"]), bool(data.get("hover")))
            _safe_update(row)

    def _build_avg_badge(student: StudentRow) -> ft.Container:
        bg, fg = _avg_badge_colors(student.avg)
        return ft.Container(
            content=ft.Text(
                _format_avg(student.avg),
                size=Theme.SIZE_SMALL,
                weight=ft.FontWeight.BOLD,
                color=fg,
            ),
            bgcolor=ft.Colors.with_opacity(0.10, fg),
            border=ft.border.all(0.5, ft.Colors.with_opacity(0.25, fg)),
            border_radius=4,
            padding=ft.padding.symmetric(horizontal=6, vertical=1),
            alignment=ft.Alignment.CENTER,
        )

    def _build_row(student: StudentRow) -> ft.Container:
        sid = int(student.id or 0)
        name_block = ft.Column(
            [
                _text_cell(
                    student.full_name or "—",
                    weight=ft.FontWeight.W_600,
                    color=Theme.TEXT_PRIMARY,
                ),
                _text_cell(
                    f"ID {student.id}" if student.id is not None else "Новая запись",
                    color=Theme.TEXT_MUTED,
                    size=Theme.SIZE_SMALL,
                ),
            ],
            spacing=1,
            tight=True,
        )
        class_chip = ft.Container(
            content=_text_cell(
                student.klass or "—",
                color=Theme.TEXT_SECONDARY,
                weight=ft.FontWeight.W_700,
                size=Theme.SIZE_NORMAL,
            ),
            bgcolor=ft.Colors.with_opacity(0.09, Theme.PRIMARY),
            border_radius=6,
            padding=ft.padding.symmetric(horizontal=8, vertical=2),
        )
        level_chip = ft.Container(
            content=_text_cell(
                str(student.level),
                color=Theme.TEXT_SECONDARY,
                weight=ft.FontWeight.W_600,
            ),
            border_radius=6,
            padding=ft.padding.symmetric(horizontal=6, vertical=2),
        )
        edit_btn = _action_icon(
            icons.EDIT,
            base_color=Theme.TEXT_MUTED,
            hover_color=Theme.PRIMARY,
            tooltip="Редактировать",
            on_click=lambda _e, item=student: _show_student_dialog(item),
        )
        delete_btn = _action_icon(
            icons.DELETE_OUTLINE,
            base_color=Theme.TEXT_MUTED,
            hover_color=Theme.DANGER,
            tooltip="Удалить",
            on_click=lambda _e, item=student: _show_delete_dialog(item),
        )
        actions = ft.Row(
            [edit_btn, delete_btn],
            spacing=4,
            alignment=ft.MainAxisAlignment.END,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        row = ft.Container(
            content=ft.Row(
                [
                    _data_cell(class_chip, *_COL_CLASS),
                    _data_cell(name_block, *_COL_STUDENT),
                    _data_cell(_build_avg_badge(student), *_COL_AVG),
                    _data_cell(level_chip, *_COL_LEVEL, align=ft.Alignment.CENTER),
                    _data_cell(
                        _text_cell(str(student.id or "—"), color=Theme.TEXT_TERTIARY),
                        *_COL_ID,
                    ),
                    _data_cell(actions, *_COL_ACTIONS, align=ft.Alignment.CENTER_RIGHT),
                ],
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            height=_ROW_HEIGHT,
            bgcolor=Theme.BG_PANEL,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            padding=ft.padding.symmetric(vertical=2),
            on_click=lambda _e, item_id=sid: _select(item_id),
            animate=ft.Animation(duration=120, curve=ft.AnimationCurve.EASE_OUT),
            data={"selected": sid == selected_id, "hover": False},
        )

        def _hover(e: ft.ControlEvent) -> None:
            data = row.data or {}
            data["hover"] = e.data == "true"
            row.data = data
            _row_apply_state(row, bool(data.get("selected")), bool(data["hover"]))
            _safe_update(row)

        row.on_hover = _hover
        _row_apply_state(row, sid == selected_id, False)
        row_refs[sid] = row
        return row

    def _refresh_table() -> None:
        row_refs.clear()
        visible = _visible_students()
        list_view.controls = [_build_row(student) for student in visible]
        shown = len(visible)
        total = len(students)
        if filters["query"] or filters["klass"] != _ALL_CLASSES_OPTION:
            counter_text.value = f"Показано: {shown} из {total}"
            student_metric.value = str(shown)
        else:
            counter_text.value = f"Всего учеников: {total}"
            student_metric.value = str(total)
        empty_state.visible = shown == 0
        list_view.visible = shown > 0
        empty_state.expand = shown == 0
        list_view.expand = shown > 0
        _safe_update(counter_text)
        _safe_update(student_metric)
        _safe_update(list_view)
        _safe_update(empty_state)

    def _load_from_db() -> None:
        nonlocal students, selected_id
        if not db_path or not os.path.exists(db_path):
            students = []
            selected_id = None
            show_snackbar(page, f"БД не найдена: {db_path}", bgcolor=Theme.DANGER)
            _refresh_class_options()
            _refresh_table()
            return
        try:
            students = _load_students(db_path)
            if selected_id not in {s.id for s in students}:
                selected_id = None
        except Exception as exc:
            students = []
            selected_id = None
            show_snackbar(
                page,
                f"Не удалось прочитать students: {exc}",
                bgcolor=Theme.DANGER,
            )
        _refresh_class_options()
        _refresh_table()

    def _on_search(e: ft.ControlEvent) -> None:
        filters["query"] = e.control.value or ""
        _refresh_table()

    def _on_class_select(e: ft.ControlEvent) -> None:
        filters["klass"] = e.control.value or _ALL_CLASSES_OPTION
        _refresh_table()

    def _on_reload(_e: ft.ControlEvent) -> None:
        _load_from_db()
        show_snackbar(page, "Список учеников обновлён", bgcolor=Theme.PRIMARY)

    def _on_recalc(_e: ft.ControlEvent) -> None:
        if not db_path or not os.path.exists(db_path):
            show_snackbar(page, f"БД не найдена: {db_path}", bgcolor=Theme.DANGER)
            return
        try:
            updated, total = _recompute_avg_in_db(db_path)
            _invalidate_student_dependent_cache()
        except Exception as exc:
            show_snackbar(
                page,
                f"Не удалось пересчитать средний балл: {exc}",
                bgcolor=Theme.DANGER,
            )
            return
        _load_from_db()
        show_snackbar(
            page,
            f"Средний балл пересчитан: {updated}/{total} учеников",
            bgcolor=Theme.SUCCESS,
        )

    def _show_student_dialog(student: StudentRow | None = None) -> None:
        is_edit = student is not None
        klass_inp = _dialog_field(
            "Класс",
            width=188,
            value=student.klass if student else "",
            autofocus=True,
        )
        lname_inp = _dialog_field(
            "Фамилия", width=188, value=student.lname if student else ""
        )
        fname_inp = _dialog_field(
            "Имя", width=188, value=student.fname if student else ""
        )
        och_inp = _dialog_field(
            "Отчество", width=188, value=student.och if student else ""
        )
        avg_value = _format_avg(student.avg) if student else "0.0"
        level_value = str(student.level) if student else "0"
        error_text = ft.Text("", color=Theme.DANGER, size=Theme.SIZE_SMALL)
        dialog_body = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "Основные данные",
                        size=Theme.SIZE_SMALL,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_TERTIARY,
                    ),
                    ft.Row([klass_inp, lname_inp], spacing=12),
                    ft.Row([fname_inp, och_inp], spacing=12),
                    ft.Row([
                        ft.Text(f"Ср. балл: {avg_value}", size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY),
                        ft.Text(f"Уровень: {level_value}", size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY),
                    ], spacing=24),
                    error_text,
                ],
                spacing=10,
                tight=True,
            ),
            width=388,
            padding=ft.padding.only(top=6),
        )
        dialog: ft.AlertDialog

        def _close_student_dialog() -> None:
            close_dialog(page, dialog)

        def _save(_evt: ft.ControlEvent | None = None) -> None:
            klass = (klass_inp.value or "").strip()
            lname = (lname_inp.value or "").strip()
            fname = (fname_inp.value or "").strip()
            och = (och_inp.value or "").strip()
            avg = _parse_float(avg_value)
            level = _parse_int(level_value)
            if not all([klass, lname, fname, och]) or avg is None or level is None:
                error_text.value = "Заполните ФИО/класс и проверьте числа"
                _safe_update(error_text)
                return
            payload = StudentRow(
                id=student.id if student else None,
                klass=klass,
                lname=lname,
                fname=fname,
                och=och,
                avg=avg,
                level=level,
            )
            try:
                payload.id = _upsert_student(db_path, payload)
                _invalidate_student_dependent_cache()
            except Exception as exc:
                error_text.value = f"Не удалось сохранить: {exc}"
                _safe_update(error_text)
                return
            if is_edit:
                for idx, item in enumerate(students):
                    if item.id == payload.id:
                        students[idx] = payload
                        break
            else:
                students.append(payload)
            _close_student_dialog()
            _refresh_class_options()
            _select(payload.id)
            _refresh_table()
            show_snackbar(
                page,
                "Ученик сохранён" if is_edit else "Ученик добавлен",
                bgcolor=Theme.SUCCESS,
            )

        def _cancel(_evt: ft.ControlEvent) -> None:
            _close_student_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            shape=ft.RoundedRectangleBorder(radius=18),
            bgcolor=Theme.BG_PANEL,
            title=ft.Row(
                [
                    ft.Container(
                        content=ft.Icon(icons.PERSON, size=20, color=Theme.PRIMARY),
                        width=38,
                        height=38,
                        alignment=ft.Alignment.CENTER,
                        bgcolor=Theme.PRIMARY_LIGHT,
                        border_radius=12,
                    ),
                    ft.Text(
                        "Редактировать ученика" if is_edit else "Добавить ученика",
                        size=Theme.SIZE_XLARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_PRIMARY,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=dialog_body,
            actions=[
                ft.OutlinedButton(
                    content=ft.Text(
                        "Отмена",
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                    style=ft.ButtonStyle(
                        shape=ft.RoundedRectangleBorder(radius=10),
                        side=ft.BorderSide(1, Theme.BORDER_STRONG),
                    ),
                    on_click=_cancel,
                ),
                ft.FilledButton(
                    content=ft.Text(
                        "Сохранить",
                        color=Theme.TEXT_ON_PRIMARY,
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    style=ft.ButtonStyle(
                        bgcolor=Theme.PRIMARY,
                        color=Theme.TEXT_ON_PRIMARY,
                        overlay_color=Theme.PRIMARY_HOVER,
                        shape=ft.RoundedRectangleBorder(radius=10),
                    ),
                    on_click=_save,
                ),
            ],
            on_dismiss=lambda _e=None: close_dialog(page, dialog),
        )
        open_dialog(page, dialog)

    def _show_delete_dialog(student: StudentRow) -> None:
        if student.id is None:
            return
        dialog: ft.AlertDialog | None = None

        def _close(do_delete: bool) -> None:
            assert dialog is not None
            close_dialog(page, dialog)
            if do_delete:
                _do_delete(student)

        dialog = ft.AlertDialog(
            modal=True,
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Row(
                [
                    ft.Icon(icons.WARNING_AMBER, size=22, color=Theme.DANGER),
                    ft.Text(
                        "Удалить ученика?",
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
                    f"Ученик «{student.full_name}» будет удалён из таблицы students. "
                    "История тестов не удаляется.",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_SECONDARY,
                ),
                width=420,
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text(
                        "Отмена",
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                        color=Theme.TEXT_SECONDARY,
                    ),
                    on_click=lambda _e: _close(False),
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
                    on_click=lambda _e: _close(True),
                ),
            ],
        )
        dialog.on_dismiss = lambda _e: _close(False)
        open_dialog(page, dialog)

    def _do_delete(student: StudentRow) -> None:
        try:
            _delete_student(db_path, int(student.id or 0))
            _invalidate_student_dependent_cache()
        except Exception as exc:
            show_snackbar(page, f"Не удалось удалить: {exc}", bgcolor=Theme.DANGER)
            return
        students[:] = [item for item in students if item.id != student.id]
        if selected_id == student.id:
            _select(None)
        _refresh_class_options()
        _refresh_table()
        show_snackbar(page, "Ученик удалён", bgcolor=Theme.SUCCESS)

    search_field = _build_search_field(_on_search)
    class_filter = _build_class_dropdown([], _on_class_select)
    add_btn_style = ft.ButtonStyle(
        bgcolor=Theme.PRIMARY,
        color=Theme.TEXT_ON_PRIMARY,
        overlay_color=Theme.PRIMARY_HOVER,
        shape=ft.RoundedRectangleBorder(radius=10),
    )
    outline_btn_style = ft.ButtonStyle(
        shape=ft.RoundedRectangleBorder(radius=10),
        side=ft.BorderSide(1, Theme.BORDER_STRONG),
        color=Theme.TEXT_SECONDARY,
        overlay_color=Theme.BG_HOVER,
    )
    add_btn = ft.FilledButton(
        content=ft.Row(
            [
                ft.Icon(icons.PERSON, color=Theme.TEXT_ON_PRIMARY, size=18),
                ft.Text(
                    "Добавить",
                    color=Theme.TEXT_ON_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=add_btn_style,
        on_click=lambda _e: _show_student_dialog(None),
    )
    reload_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.REFRESH, size=18),
                ft.Text("Обновить", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            ],
            spacing=6,
            tight=True,
        ),
        style=outline_btn_style,
        on_click=_on_reload,
    )
    recalc_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.AUTO_FIX_NORMAL, size=18),
                ft.Text(
                    "Пересчитать ср. балл",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=outline_btn_style,
        on_click=_on_recalc,
    )

    header_row = ft.Container(
        content=ft.Row(
            [
                _header_cell("Класс", *_COL_CLASS, align=ft.Alignment.CENTER_LEFT),
                _header_cell("Ученик", *_COL_STUDENT, align=ft.Alignment.CENTER_LEFT),
                _header_cell("Ср. балл", *_COL_AVG, align=ft.Alignment.CENTER_LEFT),
                _header_cell(
                    "Уровень",
                    *_COL_LEVEL,
                    align=ft.Alignment.CENTER,
                ),
                _header_cell("ID", *_COL_ID, align=ft.Alignment.CENTER_LEFT),
                _header_cell(
                    "Действия",
                    *_COL_ACTIONS,
                    align=ft.Alignment.CENTER_RIGHT,
                ),
            ],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        height=44,
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )
    table_card = ft.Container(
        content=ft.Column([header_row, list_view, empty_state], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=18,
        margin=ft.margin.only(left=22, right=22, bottom=22),
        shadow=_PANEL_SHADOW,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        expand=True,
    )

    controls_card = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        search_field,
                        class_filter,
                        ft.Container(expand=True),
                    ],
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Row(
                    [add_btn, reload_btn, ft.Container(expand=True), recalc_btn],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ],
            spacing=10,
        ),
        bgcolor=Theme.BG_PANEL,
        padding=ft.padding.all(16),
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=18,
        shadow=_SOFT_SHADOW,
        margin=ft.margin.only(left=22, right=22, bottom=18),
    )

    body = ft.Column(
        [
            ft.Container(
                content=ft.Row(
                    [
                        ft.Column(
                            [title_text, subtitle_text, counter_text],
                            spacing=3,
                            tight=True,
                            expand=True,
                        ),
                        _metric_card(
                            "Ученики",
                            student_metric,
                            icons.PERSON,
                            Theme.PRIMARY,
                        ),
                        _metric_card(
                            "Классы",
                            class_metric,
                            icons.SCHOOL,
                            Theme.ADMIN_ACCENT_ALT,
                        ),
                    ],
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.padding.only(left=24, right=24, top=24, bottom=18),
            ),
            controls_card,
            ft.Container(
                content=table_card,
                expand=True,
            ),
        ],
        spacing=0,
        expand=True,
    )

    _load_from_db()
    _schedule_refresh_after_mount()
    return ft.Container(content=body, expand=True, bgcolor=Theme.BG_BASE)
