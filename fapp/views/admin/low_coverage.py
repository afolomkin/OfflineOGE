"""Admin Flet panel: low-coverage micro-skills."""
from __future__ import annotations

import os
import sqlite3
from typing import Any

import flet as ft

from fapp import icons
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.admin import skills_common as ui


_HEADERS = ("Кол-во заданий", "ID навыка", "Тип задания", "Название", "Приоритет")
_DEFAULT_THRESHOLD = 5
_ROW_HEIGHT = 50


def build_low_coverage_panel(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    table_holder = ft.Container(expand=True)
    summary = ft.Text("", size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY)
    state: dict[str, Any] = {"rows": [], "display": [], "sort": "task_count", "asc": True}

    threshold_tf = ui.textfield(
        "Не более заданий:",
        width=150,
        value=str(_DEFAULT_THRESHOLD),
        keyboard_type=ft.KeyboardType.NUMBER,
    )
    only_problem = ft.Checkbox(
        label="Показывать только проблемные",
        value=True,
        label_style=ft.TextStyle(color=Theme.TEXT_SECONDARY, size=Theme.SIZE_NORMAL),
        active_color=Theme.PRIMARY,
    )

    def _threshold() -> int:
        try:
            value = int((threshold_tf.value or "").strip())
        except ValueError:
            value = _DEFAULT_THRESHOLD
        value = max(0, min(99, value))
        threshold_tf.value = str(value)
        return value

    def _fetch_rows() -> list[dict]:
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT s.skill_id, s.task_type, s.skill_name, s.priority,
                       COUNT(ts.task_id) AS task_count
                FROM skills s
                LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
                GROUP BY s.skill_id, s.task_type, s.skill_name, s.priority
                ORDER BY task_count ASC, s.task_type ASC, s.skill_id ASC
                """
            ).fetchall()
        return [
            {
                "skill_id": int(skill_id),
                "task_type": task_type if task_type is not None else "-",
                "skill_name": str(skill_name or ""),
                "priority": priority or "-",
                "task_count": int(task_count or 0),
            }
            for skill_id, task_type, skill_name, priority, task_count in rows
        ]

    def _refresh(_e: ft.ControlEvent | None = None) -> None:
        if not db_path or not os.path.exists(db_path):
            table_holder.content = ui.placeholder("Сначала выберите рабочий каталог с database.db.")
            page.update()
            return
        try:
            state["rows"] = _fetch_rows()
        except Exception as exc:
            table_holder.content = ui.placeholder(f"Ошибка загрузки данных: {exc}")
            page.update()
            return
        _render_table()

    def _set_sort(key: str) -> None:
        if state["sort"] == key:
            state["asc"] = not bool(state["asc"])
        else:
            state.update({"sort": key, "asc": True})
        _render_table()

    def _sort_header(key: str, label: str, width: int, *, expand: int = 0) -> ft.Container:
        arrow = ""
        if state["sort"] == key:
            arrow = " ▲" if state["asc"] else " ▼"
        cell = ui.header_cell(label + arrow, width, expand=expand)
        cell.on_click = lambda _e, k=key: _set_sort(k)
        cell.ink = True
        return cell

    def _row_color(task_count: int, threshold: int) -> str:
        if task_count == 0:
            return Theme.DANGER_LIGHT
        if task_count <= threshold:
            return Theme.WARNING_LIGHT
        return Theme.SUCCESS_LIGHT

    def _render_table(_e: ft.ControlEvent | None = None) -> None:
        threshold = _threshold()
        rows = list(state["rows"])
        problem_rows = [row for row in rows if int(row["task_count"]) <= threshold]
        display_rows = problem_rows if only_problem.value else rows
        display_rows.sort(
            key=lambda row: ui.sort_key(row.get(str(state["sort"]))),
            reverse=not bool(state["asc"]),
        )
        state["display"] = display_rows
        without_tasks = sum(1 for row in rows if int(row["task_count"]) == 0)
        summary.value = (
            f"Всего навыков: {len(rows)} | Без заданий: {without_tasks} | "
            f"Не более {threshold}: {len(problem_rows)}"
        )
        if not display_rows:
            table_holder.content = ui.placeholder("Проблемные микронавыки не найдены.", title="Хорошее покрытие")
            page.update()
            return
        controls: list[ft.Control] = [
            ft.Container(
                content=ft.Row(
                    [
                        _sort_header("task_count", "Кол-во заданий", 150),
                        _sort_header("skill_id", "ID", 80),
                        _sort_header("task_type", "Тип задания", 130),
                        _sort_header("skill_name", "Название навыка", 430, expand=3),
                        _sort_header("priority", "Приоритет", 140),
                    ],
                    spacing=0,
                ),
                height=44,
                bgcolor=Theme.BG_SUBTLE,
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
            )
        ]
        for row in display_rows:
            controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ui.body_cell(str(row["task_count"]), 150),
                            ui.body_cell(str(row["skill_id"]), 80),
                            ui.body_cell(str(row["task_type"]), 130),
                            ui.body_cell(str(row["skill_name"]), 430, expand=3),
                            ui.body_cell(str(row["priority"]), 140),
                        ],
                        spacing=0,
                    ),
                    height=_ROW_HEIGHT,
                    bgcolor=_row_color(int(row["task_count"]), threshold),
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                    on_click=lambda _e, r=row: ui.open_task_images_dialog(
                        page,
                        db_path=db_path,
                        skill_id=int(r["skill_id"]),
                        skill_name=str(r["skill_name"]),
                    ),
                    ink=True,
                )
            )
        table_holder.content = ui.card(
            ft.ListView(controls=controls, spacing=0, padding=0, expand=True),
            padding=0,
            expand=True,
        )
        page.update()

    threshold_tf.on_change = _render_table
    only_problem.on_change = _render_table

    def _export(_e: ft.ControlEvent | None = None) -> None:
        if not state["display"]:
            show_snackbar(page, "Нет данных для экспорта.", bgcolor=Theme.WARNING)
            return
        ui.export_csv(
            page,
            headers=_HEADERS,
            rows=[
                (
                    row["task_count"],
                    row["skill_id"],
                    row["task_type"],
                    row["skill_name"],
                    row["priority"],
                )
                for row in state["display"]
            ],
            file_name=ui.timestamped_csv_name("low_coverage_skills"),
        )

    filter_card = ui.card(
        ft.Row(
            [threshold_tf, only_problem, summary],
            spacing=16,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=14,
    )
    body = ft.Column([filter_card, table_holder], spacing=18, expand=True)
    actions = [
        ui.secondary_button("Экспорт CSV", _export),
        ui.primary_button("Обновить", _refresh),
    ]
    _refresh(None)
    return ui.panel_shell(
        "Проблемные микронавыки",
        "Навыки без заданий и с малым количеством привязок",
        icon=icons.WARNING_AMBER,
        actions=actions,
        body=body,
    )
