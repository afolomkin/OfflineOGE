"""Admin Flet panel: micro-skill usage report."""
from __future__ import annotations

import os
import sqlite3
from typing import Any

import flet as ft

from fapp import icons
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.admin import skills_common as ui


_HEADERS = ("ID навыка", "Название", "Тип задания", "Приоритет", "Кол-во использований")
_ROW_HEIGHT = 50


def build_usage_report(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    table_holder = ft.Container(expand=True)
    state: dict[str, Any] = {"rows": [], "sort": "usage_count", "asc": True}

    def _fetch_rows() -> list[dict]:
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute(
                """
                SELECT s.skill_id, s.skill_name, s.task_type, s.priority,
                       COUNT(ts.task_id) as usage_count
                FROM skills s
                LEFT JOIN task_skills ts ON s.skill_id = ts.skill_id
                GROUP BY s.skill_id, s.skill_name, s.task_type, s.priority
                ORDER BY usage_count ASC, s.skill_id ASC
                """
            ).fetchall()
        return [
            {
                "skill_id": int(skill_id),
                "skill_name": str(skill_name or ""),
                "task_type": task_type if task_type is not None else "-",
                "priority": priority or "-",
                "usage_count": int(usage_count or 0),
            }
            for skill_id, skill_name, task_type, priority, usage_count in rows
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

    def _render_table() -> None:
        rows = list(state["rows"])
        rows.sort(
            key=lambda row: ui.sort_key(row.get(str(state["sort"]))),
            reverse=not bool(state["asc"]),
        )
        if not rows:
            table_holder.content = ui.placeholder("Нет данных о навыках в базе.")
            page.update()
            return

        max_count = max((row["usage_count"] for row in rows), default=1) or 1
        controls: list[ft.Control] = [
            ft.Container(
                content=ft.Row(
                    [
                        _sort_header("skill_id", "ID", 80),
                        _sort_header("task_type", "Тип задания", 130),
                        _sort_header("skill_name", "Название навыка", 440, expand=3),
                        _sort_header("usage_count", "Кол-во использований", 210),
                    ],
                    spacing=0,
                ),
                height=44,
                bgcolor=Theme.BG_SUBTLE,
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
            )
        ]
        for row in rows:
            bg = ui.heat_color(int(row["usage_count"]), max_count)
            controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ui.body_cell(str(row["skill_id"]), 80),
                            ui.body_cell(str(row["task_type"]), 130),
                            ui.body_cell(str(row["skill_name"]), 440, expand=3),
                            ui.body_cell(str(row["usage_count"]), 210),
                        ],
                        spacing=0,
                    ),
                    height=_ROW_HEIGHT,
                    bgcolor=bg,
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

    def _export(_e: ft.ControlEvent | None = None) -> None:
        if not state["rows"]:
            show_snackbar(page, "Сначала загрузите отчёт.", bgcolor=Theme.WARNING)
            return
        ui.export_csv(
            page,
            headers=_HEADERS,
            rows=[
                (
                    row["skill_id"],
                    row["skill_name"],
                    row["task_type"],
                    row["priority"],
                    row["usage_count"],
                )
                for row in state["rows"]
            ],
            file_name=ui.timestamped_csv_name("skills_usage_report"),
        )

    actions = [
        ui.secondary_button("Экспорт CSV", _export),
        ui.primary_button("Обновить", _refresh),
    ]
    _refresh(None)
    return ui.panel_shell(
        "Отчёт по использованию микронавыков",
        "Чем чаще навык привязан к заданиям, тем зеленее строка",
        icon=icons.INSIGHTS,
        actions=actions,
        body=table_holder,
    )
