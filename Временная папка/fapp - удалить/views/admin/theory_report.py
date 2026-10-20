"""Admin Flet panel: theory usage report."""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Any

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.admin import skills_common as ui

try:
    from app.core import test_history_repo
except Exception:  # pragma: no cover
    test_history_repo = None  # type: ignore[assignment]


TASK_COUNT = 10

_ROW_HEIGHT = 44


# ------------------------------------------------------------------ data layer


def _load_data(db_path: str) -> tuple[list[dict[str, Any]], list[str], dict[str, list[str]]]:
    """Load records, classes and students_map."""
    if test_history_repo is None:
        return [], [], {}
    records = list(test_history_repo.iter_records(db_path))
    classes_set: dict[str, set[str]] = {}
    for rec in records:
        klass = rec.get("klass", "").strip()
        if not klass:
            continue
        fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
        if not fio:
            continue
        classes_set.setdefault(klass, set()).add(fio)
    classes = sorted(classes_set)
    students_map = {k: sorted(v) for k, v in classes_set.items()}
    return records, classes, students_map


def _extract_per_task_theory(rec: dict[str, Any]) -> dict[int, int]:
    tasks = rec.get("tasks") or {}
    per_task: dict[int, int] = {}
    for i in range(1, TASK_COUNT + 1):
        slot = tasks.get(str(i)) or {}
        if not isinstance(slot, dict):
            per_task[i] = 0
            continue
        try:
            per_task[i] = int(slot.get("theory_used", 0) or 0)
        except (TypeError, ValueError):
            per_task[i] = 0

    per_task_sum = sum(per_task.values())
    theory_total = int(rec.get("theory_total", 0) or 0)
    if per_task_sum == 0 and theory_total > 0:
        base, extra = divmod(theory_total, TASK_COUNT)
        for i in range(1, TASK_COUNT + 1):
            per_task[i] = base + (1 if i <= extra else 0)
    return per_task


def _record_in_period(rec: dict[str, Any], d_from: str, d_to: str) -> bool:
    try:
        rec_date = rec.get("test_date", "").strip()
        return d_from <= rec_date <= d_to
    except (ValueError, TypeError):
        return False


def _intensity_tag(value: int, max_val: int) -> str:
    if value == 0:
        return "zero"
    ratio = value / max_val if max_val else 0
    if ratio >= 0.66:
        return "high"
    if ratio >= 0.33:
        return "medium"
    return "low"


_TAG_COLORS = {
    "high": Theme.DANGER,
    "medium": Theme.WARNING,
    "low": Theme.SUCCESS,
    "zero": Theme.TEXT_MUTED,
}

_TAG_BG = {
    "high": Theme.DANGER_LIGHT,
    "medium": Theme.WARNING_LIGHT,
    "low": Theme.SUCCESS_LIGHT,
    "zero": Theme.BG_SUBTLE,
}


# ------------------------------------------------------------------ builder


def build_theory_report(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    if not state.filepath or not os.path.exists(db_path):
        return ui.panel_shell(
            "Отчёт по теории",
            "Использование теории по заданиям",
            icon=icons.MENU_BOOK,
            body=ui.placeholder("Сначала выберите рабочий каталог с database.db."),
        )

    records, classes, students_map = _load_data(db_path)

    current_tab: dict[str, str] = {"key": "class"}
    table_area = ft.Container(expand=True)
    summary_text = ft.Text("", size=Theme.SIZE_NORMAL, weight=ft.FontWeight.BOLD,
                           color=Theme.TEXT_SECONDARY)

    today = datetime.now()
    month_ago = today - timedelta(days=30)

    class_dd = ui.dropdown(
        "Класс", width=140,
        value=classes[0] if classes else None,
        options=[ui.option(x) for x in classes],
    )
    student_dd = ui.dropdown("Ученик", width=260)
    student_dd_container = ft.Container(content=student_dd, visible=False)
    date_from_tf = ui.textfield("С", width=150, value=month_ago.strftime("%Y-%m-%d"))
    date_to_tf = ui.textfield("По", width=150, value=today.strftime("%Y-%m-%d"))

    def _on_class_changed(_e: ft.ControlEvent | None = None) -> None:
        klass = class_dd.value or ""
        students = students_map.get(klass, [])
        student_dd.options = [ui.option(x) for x in students]
        student_dd.value = students[0] if students else None
        page.update()

    class_dd.on_select = _on_class_changed

    # ---- tab buttons ----
    tab_buttons: dict[str, ft.Container] = {}

    def _switch_tab(key: str) -> None:
        current_tab["key"] = key
        for k, btn in tab_buttons.items():
            is_active = k == key
            btn.bgcolor = Theme.PRIMARY if is_active else Theme.BG_HOVER
            txt = btn.content
            if isinstance(txt, ft.Text):
                txt.color = Theme.TEXT_ON_PRIMARY if is_active else Theme.TEXT_PRIMARY
        student_dd_container.visible = key == "student"
        table_area.content = None
        summary_text.value = ""
        if key == "student":
            _on_class_changed()
        page.update()

    tab_row: list[ft.Control] = []
    for key, label in (("class", "По классу"), ("student", "Индивидуально")):
        is_active = key == current_tab["key"]
        btn = ft.Container(
            content=ft.Text(
                label,
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.W_600,
                color=Theme.TEXT_ON_PRIMARY if is_active else Theme.TEXT_PRIMARY,
            ),
            bgcolor=Theme.PRIMARY if is_active else Theme.BG_HOVER,
            padding=ft.padding.symmetric(horizontal=16, vertical=8),
            border_radius=10,
            on_click=lambda _e, k=key: _switch_tab(k),
            ink=True,
        )
        tab_buttons[key] = btn
        tab_row.append(btn)

    # ---- table rendering ----
    def _build_table_rows(
        agg: dict[int, dict[str, Any]],
        is_class: bool,
    ) -> list[ft.Control]:
        if is_class:
            hdrs = ("Задание", "Всего открытий", "Уч-ков", "Сессий", "Среднее на уч-ка")
        else:
            hdrs = ("Задание", "Всего открытий", "Тестов с открытием", "Среднее на тест")

        header_row = ft.Container(
            content=ft.Row(
                [ui.header_cell(h, 160, expand=1 if i == 0 else 0) for i, h in enumerate(hdrs)],
                spacing=0,
            ),
            height=44,
            bgcolor=Theme.BG_SUBTLE,
            border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
        )

        max_total = max((d["total"] for d in agg.values()), default=1) or 1
        rows: list[ft.Control] = [header_row]

        for i in range(1, TASK_COUNT + 1):
            d = agg[i]
            tag = _intensity_tag(d["total"], max_total)
            fg = _TAG_COLORS.get(tag, Theme.TEXT_PRIMARY)
            bg = _TAG_BG.get(tag, Theme.BG_PANEL)

            if is_class:
                n_students = len(d.get("students", set()))
                avg = f"{d['total'] / n_students:.1f}" if n_students else "0"
                cells = [
                    ui.body_cell(f"Задание {i}", 160, expand=1),
                    ui.body_cell(
                        ft.Text(str(d["total"]), color=fg, size=Theme.SIZE_NORMAL,
                                weight=ft.FontWeight.BOLD),
                        160,
                    ),
                    ui.body_cell(str(n_students), 160),
                    ui.body_cell(str(d["sessions"]), 160),
                    ui.body_cell(avg, 160),
                ]
            else:
                total_sessions = d.get("_total_sessions", 0)
                avg = f"{d['total'] / total_sessions:.1f}" if total_sessions else "0"
                cells = [
                    ui.body_cell(f"Задание {i}", 160, expand=1),
                    ui.body_cell(
                        ft.Text(str(d["total"]), color=fg, size=Theme.SIZE_NORMAL,
                                weight=ft.FontWeight.BOLD),
                        160,
                    ),
                    ui.body_cell(str(d["sessions"]), 160),
                    ui.body_cell(avg, 160),
                ]

            rows.append(ft.Container(
                content=ft.Row(cells, spacing=0),
                height=_ROW_HEIGHT,
                bgcolor=bg,
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
            ))
        return rows

    def _run_report(_e: ft.ControlEvent | None = None) -> None:
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        klass = (class_dd.value or "").strip()
        if not klass:
            show_snackbar(page, "Выберите класс.", bgcolor=Theme.WARNING)
            return

        if current_tab["key"] == "class":
            _report_class(klass, d_from, d_to)
        else:
            student_fio = (student_dd.value or "").strip()
            if not student_fio:
                show_snackbar(page, "Выберите ученика.", bgcolor=Theme.WARNING)
                return
            _report_student(klass, student_fio, d_from, d_to)

    def _report_class(klass: str, d_from: str, d_to: str) -> None:
        agg: dict[int, dict[str, Any]] = {
            i: {"total": 0, "students": set(), "sessions": 0}
            for i in range(1, TASK_COUNT + 1)
        }
        total_theory = 0
        total_sessions = 0
        for rec in records:
            if rec.get("klass", "").strip() != klass:
                continue
            if not _record_in_period(rec, d_from, d_to):
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            total_sessions += 1
            total_theory += int(rec.get("theory_total", 0) or 0)
            per_task = _extract_per_task_theory(rec)
            for i in range(1, TASK_COUNT + 1):
                used = per_task[i]
                if used > 0:
                    agg[i]["total"] += used
                    agg[i]["students"].add(fio)
                    agg[i]["sessions"] += 1

        rows = _build_table_rows(agg, is_class=True)
        table_area.content = ui.card(
            ft.ListView(controls=rows, spacing=0, padding=0, expand=True),
            padding=0, expand=True,
        )
        summary_text.value = (
            f"Класс {klass}  |  Тестов: {total_sessions}  |  "
            f"Всего открытий теории: {total_theory}"
        )
        page.update()

    def _report_student(klass: str, student_fio: str, d_from: str, d_to: str) -> None:
        agg: dict[int, dict[str, Any]] = {
            i: {"total": 0, "sessions": 0}
            for i in range(1, TASK_COUNT + 1)
        }
        total_theory = 0
        total_sessions = 0
        for rec in records:
            if rec.get("klass", "").strip() != klass:
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            if fio != student_fio:
                continue
            if not _record_in_period(rec, d_from, d_to):
                continue
            total_sessions += 1
            total_theory += int(rec.get("theory_total", 0) or 0)
            per_task = _extract_per_task_theory(rec)
            for i in range(1, TASK_COUNT + 1):
                used = per_task[i]
                if used > 0:
                    agg[i]["total"] += used
                    agg[i]["sessions"] += 1

        for i in range(1, TASK_COUNT + 1):
            agg[i]["_total_sessions"] = total_sessions

        rows = _build_table_rows(agg, is_class=False)
        table_area.content = ui.card(
            ft.ListView(controls=rows, spacing=0, padding=0, expand=True),
            padding=0, expand=True,
        )
        summary_text.value = (
            f"{student_fio}  |  Тестов: {total_sessions}  |  "
            f"Всего открытий теории: {total_theory}"
        )
        page.update()

    def _export_csv(_e: ft.ControlEvent | None = None) -> None:
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        klass = (class_dd.value or "").strip()
        if not klass:
            show_snackbar(page, "Сначала выберите класс.", bgcolor=Theme.WARNING)
            return

        is_class = current_tab["key"] == "class"
        agg: dict[int, dict[str, Any]] = {
            i: {"total": 0, "students": set(), "sessions": 0}
            for i in range(1, TASK_COUNT + 1)
        }
        total_sessions = 0
        student_fio = ""
        if not is_class:
            student_fio = (student_dd.value or "").strip()

        for rec in records:
            if rec.get("klass", "").strip() != klass:
                continue
            if not is_class:
                fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
                if fio != student_fio:
                    continue
            if not _record_in_period(rec, d_from, d_to):
                continue
            total_sessions += 1
            per_task = _extract_per_task_theory(rec)
            fio_key = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            for i in range(1, TASK_COUNT + 1):
                used = per_task[i]
                if used > 0:
                    agg[i]["total"] += used
                    agg[i]["students"].add(fio_key)
                    agg[i]["sessions"] += 1

        if is_class:
            headers = ["Задание", "Всего открытий", "Уч-ков", "Сессий", "Среднее на уч-ка"]
            csv_rows = []
            for i in range(1, TASK_COUNT + 1):
                d = agg[i]
                n = len(d["students"])
                avg = f"{d['total'] / n:.1f}" if n else "0"
                csv_rows.append([f"Задание {i}", d["total"], n, d["sessions"], avg])
        else:
            headers = ["Задание", "Всего открытий", "Тестов с открытием", "Среднее на тест"]
            csv_rows = []
            for i in range(1, TASK_COUNT + 1):
                d = agg[i]
                avg = f"{d['total'] / total_sessions:.1f}" if total_sessions else "0"
                csv_rows.append([f"Задание {i}", d["total"], d["sessions"], avg])

        ui.export_csv(
            page,
            rows=csv_rows,
            headers=headers,
            file_name=ui.timestamped_csv_name("theory_report"),
        )

    show_btn = ui.primary_button("Показать", _run_report)
    csv_btn = ui.secondary_button("Экспорт CSV", _export_csv)

    def _refresh(_e: ft.ControlEvent | None = None) -> None:
        nonlocal records, classes, students_map
        records, classes, students_map = _load_data(db_path)
        class_dd.options = [ui.option(x) for x in classes]
        class_dd.value = classes[0] if classes else None
        table_area.content = None
        summary_text.value = ""
        _on_class_changed()
        page.update()
        show_snackbar(page, "Данные обновлены.", bgcolor=Theme.SUCCESS)

    refresh_btn = ui.secondary_button("Обновить", _refresh)

    return ui.panel_shell(
        "Отчёт по теории",
        "Использование теории по заданиям",
        icon=icons.MENU_BOOK,
        actions=[refresh_btn],
        body=ft.Column([
            ft.Row(tab_row, spacing=6),
            ft.Row(
                [class_dd, student_dd_container, date_from_tf, date_to_tf, show_btn, csv_btn],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                wrap=True,
            ),
            ft.Divider(height=1, color=Theme.DIVIDER),
            table_area,
            summary_text,
        ], spacing=8, expand=True),
    )
