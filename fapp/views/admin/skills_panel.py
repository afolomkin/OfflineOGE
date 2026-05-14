"""Admin Flet panel: student micro-skill report."""
from __future__ import annotations

import os
import json
import sqlite3
from typing import Any

import flet as ft
from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.admin import skills_common as ui

try:
    from app.skills.reports import SkillReports  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — legacy tk deps can be unavailable
    SkillReports = None  # type: ignore[assignment]


_STATUS_COLORS = {
    "Освоен": (Theme.BADGE_MASTERED_BG, Theme.BADGE_MASTERED_FG),
    "В процессе": (Theme.BADGE_PROGRESS_BG, Theme.BADGE_PROGRESS_FG),
    "Не начат": (Theme.BADGE_NOT_STARTED_BG, Theme.BADGE_NOT_STARTED_FG),
    "mastered": (Theme.BADGE_MASTERED_BG, Theme.BADGE_MASTERED_FG),
    "in_progress": (Theme.BADGE_PROGRESS_BG, Theme.BADGE_PROGRESS_FG),
    "not_started": (Theme.BADGE_NOT_STARTED_BG, Theme.BADGE_NOT_STARTED_FG),
}
_STATUS_LABELS = {
    "mastered": "Освоен",
    "in_progress": "В процессе",
    "not_started": "Не начат",
}
_STATUS_OPTIONS = ["Все", "Освоен", "В процессе", "Не начат"]
_ROW_HEIGHT = 50


def build_skills_panel(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    if not state.filepath or not os.path.exists(db_path):
        return ui.panel_shell(
            "Навыки ученика",
            "Индивидуальный отчёт по микронавыкам",
            icon=icons.PSYCHOLOGY,
            body=ui.placeholder("Сначала выберите рабочий каталог с database.db."),
        )

    try:
        all_classes = _read_classes(db_path) or {}
    except Exception as exc:
        return ui.panel_shell(
            "Навыки ученика",
            "Индивидуальный отчёт по микронавыкам",
            icon=icons.PSYCHOLOGY,
            body=ui.placeholder(f"Не удалось прочитать учеников: {exc}"),
        )

    report_area = ft.Container(expand=True)
    current: dict[str, Any] = {
        "data": None,
        "mode": "table",
        "task": "Все",
        "status": "Все",
    }

    classes = sorted(all_classes.keys())
    class_dd = ui.dropdown(
        "Класс",
        width=120,
        value=classes[0] if classes else None,
        options=[ui.option(x) for x in classes],
    )
    surname_dd = ui.dropdown("Фамилия", width=190)
    name_dd = ui.dropdown("Имя", width=170)
    patr_dd = ui.dropdown("Отчество", width=190)

    def _update_surnames(_e: ft.ControlEvent | None = None) -> None:
        surnames = sorted(all_classes.get(class_dd.value or "", {}).keys())
        surname_dd.options = [ui.option(x) for x in surnames]
        surname_dd.value = surnames[0] if len(surnames) == 1 else None
        name_dd.options = []
        name_dd.value = None
        patr_dd.options = []
        patr_dd.value = None
        if surname_dd.value:
            _update_names(None, update=False)
        page.update()

    def _update_names(
        _e: ft.ControlEvent | None = None,
        *,
        update: bool = True,
    ) -> None:
        entries = all_classes.get(class_dd.value or "", {}).get(surname_dd.value or "", [])
        names = sorted({entry[0] for entry in entries})
        name_dd.options = [ui.option(x) for x in names]
        name_dd.value = names[0] if len(names) == 1 else None
        patr_dd.options = []
        patr_dd.value = None
        if name_dd.value:
            _update_patrs(None, update=False)
        if update:
            page.update()

    def _update_patrs(
        _e: ft.ControlEvent | None = None,
        *,
        update: bool = True,
    ) -> None:
        entries = all_classes.get(class_dd.value or "", {}).get(surname_dd.value or "", [])
        patrs = sorted({entry[1] for entry in entries if entry[0] == (name_dd.value or "")})
        patr_dd.options = [ui.option(x) for x in patrs]
        patr_dd.value = patrs[0] if len(patrs) == 1 else None
        if update:
            page.update()

    class_dd.on_select = _update_surnames
    surname_dd.on_select = _update_names
    name_dd.on_select = _update_patrs

    def _selected_student_id() -> int | None:
        entries = all_classes.get(class_dd.value or "", {}).get(surname_dd.value or "", [])
        return next(
            (
                int(eid)
                for fname, och, eid in entries
                if fname == (name_dd.value or "") and och == (patr_dd.value or "")
            ),
            None,
        )

    def _show_report(_e: ft.ControlEvent | None = None) -> None:
        student_id = _selected_student_id()
        if student_id is None:
            show_snackbar(page, "Выберите ученика полностью.", bgcolor=Theme.WARNING)
            return
        try:
            data = _get_report_data(student_id, db_path)
        except Exception as exc:
            show_snackbar(page, f"Не удалось загрузить отчёт: {exc}", bgcolor=Theme.DANGER)
            return
        if not data:
            report_area.content = ui.placeholder("Данные навыков не найдены.")
            page.update()
            return
        current.update({"data": data, "mode": "table", "task": "Все", "status": "Все"})
        _render_report()

    def _status_label(status: str) -> str:
        return _STATUS_LABELS.get(status, status)

    def _render_report() -> None:
        data = current["data"]
        if not isinstance(data, dict):
            return
        skills_dict: dict = data.get("skills", {})
        task_types = sorted({str(v.get("task_type", "")) for v in skills_dict.values()})
        task_filter = ui.dropdown(
            "Задание",
            width=130,
            value=str(current["task"]),
            options=[ui.option("Все")] + [ui.option(x) for x in task_types],
        )
        status_filter = ui.dropdown(
            "Статус",
            width=170,
            value=str(current["status"]),
            options=[ui.option(x) for x in _STATUS_OPTIONS],
        )
        table_holder = ft.Container(expand=True)
        summary = ft.Text(size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY)
        graphs_holder = ft.Container(visible=False, expand=True)
        filter_row = ft.Container(
            content=ft.Row([task_filter, status_filter], spacing=12),
            padding=ft.padding.symmetric(horizontal=14, vertical=10),
            bgcolor=Theme.BG_CARD,
        )
        summary_box = ft.Container(
            content=summary,
            padding=ft.padding.symmetric(horizontal=14, vertical=10),
        )
        sort_state: dict[str, Any] = {"key": "task_type", "asc": True}

        def _filtered() -> list[dict]:
            rows = []
            for sk in skills_dict.values():
                status = _status_label(str(sk.get("status", "")))
                if current["task"] != "Все" and str(sk.get("task_type", "")) != current["task"]:
                    continue
                if current["status"] != "Все" and status != current["status"]:
                    continue
                rows.append(sk)
            key = str(sort_state["key"])
            rows.sort(key=lambda item: ui.sort_key(item.get(key)), reverse=not bool(sort_state["asc"]))
            return rows

        def _set_sort(key: str) -> None:
            if sort_state["key"] == key:
                sort_state["asc"] = not bool(sort_state["asc"])
            else:
                sort_state.update({"key": key, "asc": True})
            _populate()

        def _populate(_e: ft.ControlEvent | None = None) -> None:
            current["task"] = task_filter.value or "Все"
            current["status"] = status_filter.value or "Все"
            rows = _filtered()
            header = ft.Container(
                content=ft.Row(
                    [
                        _sort_header("task_type", "Задание", 90),
                        _sort_header("skill_name", "Навык", 360, expand=2),
                        _sort_header("priority", "Приоритет", 130),
                        _sort_header("percent", "Прогресс", 120),
                        _sort_header("status", "Статус", 150),
                    ],
                    spacing=0,
                ),
                height=44,
                bgcolor=Theme.BG_SUBTLE,
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
            )
            row_controls = [header]
            for sk in rows:
                status = _status_label(str(sk.get("status", "")))
                bg, fg = _STATUS_COLORS.get(status, (Theme.BG_PANEL, Theme.TEXT_PRIMARY))
                row_controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ui.body_cell(str(sk.get("task_type", "—")), 90),
                                ui.body_cell(str(sk.get("skill_name", "—")), 360, expand=2),
                                ui.body_cell(str(sk.get("priority", "—")), 130),
                                ui.body_cell(f"{float(sk.get('percent') or 0):.0f}%", 120),
                                ui.body_cell(status, 150),
                            ],
                            spacing=0,
                        ),
                        height=_ROW_HEIGHT,
                        bgcolor=bg,
                        border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                    )
                )
            table_holder.content = ft.Container(
                content=ft.ListView(row_controls, spacing=0, padding=0, expand=True),
                border=ft.border.all(1, Theme.BORDER),
                border_radius=14,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                expand=True,
            )
            total = len(skills_dict)
            mastered = sum(1 for s in skills_dict.values() if _status_label(str(s.get("status", ""))) == "Освоен")
            progress = sum(1 for s in skills_dict.values() if _status_label(str(s.get("status", ""))) == "В процессе")
            summary.value = (
                f"Показано: {len(rows)} из {total} | "
                f"Освоено: {mastered} В процессе: {progress} Не начато: {total - mastered - progress}"
            )
            page.update()

        def _sort_header(key: str, label: str, width: int, *, expand: int = 0) -> ft.Container:
            arrow = ""
            if sort_state["key"] == key:
                arrow = " ▲" if sort_state["asc"] else " ▼"
            cell = ui.header_cell(label + arrow, width, expand=expand)
            cell.on_click = lambda _e, k=key: _set_sort(k)
            cell.ink = True
            return cell

        def _build_graphs() -> ft.Control:
            from fapp.views.stats._radar import group_skills_by_task_type, render_skill_radar_png
            cards = []
            tasks = group_skills_by_task_type(skills_dict.values())
            for task_type in sorted(tasks.keys(), key=lambda x: ui.sort_key(x)):
                skills = [s for s in tasks[task_type] if float(s.get("percent") or 0) > 0]
                if not skills:
                    continue
                try:
                    png = render_skill_radar_png(task_type=task_type, skills=skills)
                except Exception as exc:
                    cards.append(ft.Text(f"Ошибка графика {task_type}: {exc}", color=Theme.DANGER))
                    continue
                cards.append(
                    ft.Container(
                        content=ft.Image(src=png, fit=ft.BoxFit.CONTAIN),
                        alignment=ft.Alignment.CENTER,
                        padding=ft.padding.all(8),
                    )
                )
            return ft.ListView(cards or [ui.placeholder("Нет навыков с прогрессом выше 0%.")], spacing=12, padding=0)

        toggle_btn = ui.primary_button("Графики", lambda _e: _toggle())

        def _toggle() -> None:
            if current["mode"] == "table":
                current["mode"] = "graphs"
                toggle_btn.content.value = "К таблице"
                filter_row.visible = False
                table_holder.visible = False
                summary_box.visible = False
                graphs_holder.visible = True
                graphs_holder.content = _build_graphs()
            else:
                current["mode"] = "table"
                toggle_btn.content.value = "Графики"
                filter_row.visible = True
                table_holder.visible = True
                summary_box.visible = True
                graphs_holder.visible = False
            page.update()

        task_filter.on_select = _populate
        status_filter.on_select = _populate
        report_area.content = ui.card(
            ft.Column(
                [
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Text(
                                    f"{data['lname']} {data['fname']} {data['och']}",
                                    size=Theme.SIZE_LARGE,
                                    weight=ft.FontWeight.BOLD,
                                    color=Theme.TEXT_PRIMARY,
                                    expand=True,
                                ),
                                toggle_btn,
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.only(bottom=10),
                    ),
                    filter_row,
                    table_holder,
                    summary_box,
                    graphs_holder,
                ],
                spacing=0,
                expand=True,
            ),
            padding=0,
            expand=True,
        )
        _populate()

    filter_card = ui.card(
        ft.Row(
            [class_dd, surname_dd, name_dd, patr_dd, ui.primary_button("Показать отчёт", _show_report)],
            spacing=12,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
    )
    report_area.content = ui.placeholder("Выберите ученика и нажмите «Показать отчёт».")
    _update_surnames(None)
    body = ft.Column([filter_card, report_area], spacing=18, expand=True)
    return ui.panel_shell(
        "Навыки ученика",
        "Индивидуальный отчёт по микронавыкам и radar-графики по заданиям",
        icon=icons.PSYCHOLOGY,
        body=body,
    )


def _read_classes(db_path: str) -> dict:
    if SkillReports is not None:
        return SkillReports(state.filepath)._read_classes(db_path) or {}
    classes: dict[str, dict[str, list[tuple[str, str, int]]]] = {}
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, COALESCE(klass, ''), lname, fname, COALESCE(och, '')
            FROM students
            ORDER BY klass, lname, fname, och
            """
        ).fetchall()
    for sid, klass, lname, fname, och in rows:
        if not klass or not lname:
            continue
        classes.setdefault(str(klass), {}).setdefault(str(lname), []).append(
            (str(fname or ""), str(och or ""), int(sid))
        )
    return classes


def _get_report_data(student_id: int, db_path: str) -> dict | None:
    if SkillReports is not None:
        return SkillReports(state.filepath)._get_report_data(student_id, db_path)
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT id, lname, fname, och, avg, level, skills FROM students WHERE id=?",
            (student_id,),
        ).fetchone()
        if not row:
            return None
        meta_rows = conn.execute(
            "SELECT skill_id, skill_name, task_type, priority FROM skills"
        ).fetchall()
    sid, lname, fname, och, avg, level, skills_json = row
    try:
        raw_skills = json.loads(skills_json or "{}")
    except json.JSONDecodeError:
        raw_skills = {}
    meta = {
        str(skill_id): {
            "skill_name": skill_name,
            "task_type": task_type,
            "priority": priority,
        }
        for skill_id, skill_name, task_type, priority in meta_rows
    }
    enriched = {}
    for skill_id, value in raw_skills.items():
        value = float(value or 0.0)
        skill_meta = meta.get(
            str(skill_id),
            {"skill_name": f"Навык {skill_id}", "task_type": 0, "priority": "средний"},
        )
        status = "Освоен" if value >= 0.85 else ("В процессе" if value >= 0.4 else "Не начат")
        enriched[str(skill_id)] = {
            "value": value,
            "percent": round(value * 100, 1),
            "status": status,
            **skill_meta,
        }
    for skill_id, skill_meta in meta.items():
        if skill_id not in enriched:
            enriched[skill_id] = {
                "value": 0.0,
                "percent": 0.0,
                "status": "Не начат",
                **skill_meta,
            }
    return {
        "id": sid,
        "lname": lname,
        "fname": fname,
        "och": och,
        "avg": avg,
        "level": level,
        "skills": enriched,
    }
