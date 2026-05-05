"""Навыки ученика — Flet-порт ``app.skills.student_panel.StudentSkillsPanel``.

Порядок работы:

1. Пользователь выбирает класс → фамилию → имя → отчество (4 каскадных
   Dropdown'а) — данные читаются через ``app.skills.reports.SkillReports``
   (тот же источник, что и старый UI, поэтому отчёты идентичны).
2. Кнопка «Показать отчёт» загружает данные навыков ученика и рисует
   таблицу: «Задание | Навык | Приоритет | Прогресс | Статус».
3. Над таблицей — два фильтра (по заданию и по статусу), внизу —
   сводка «Освоено / В процессе / Не начато».
"""
from __future__ import annotations

import os
from typing import Optional

import flet as ft

from fapp.theme import Theme
from fapp.state import state

try:
    from app.skills.reports import SkillReports  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    SkillReports = None  # type: ignore[assignment]


_STATUS_COLORS = {
    "Освоен": ("#D1FAE5", "#065F46"),
    "В процессе": ("#FEF3C7", "#92400E"),
    "Не начат": ("#FEE2E2", "#991B1B"),
}
_STATUS_OPTIONS = ["Все", "Освоен", "В процессе", "Не начат"]


def build_student_skills_panel(page: ft.Page) -> ft.Control:
    """Собирает и возвращает контейнер со всей панелью."""

    if SkillReports is None or not state.filepath:
        return _placeholder("Не задан рабочий каталог (set.txt) или недоступен модуль skills.")

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    manager = SkillReports(state.filepath)
    all_classes = manager._read_classes(db_path) or {}

    if not all_classes:
        return _placeholder("В таблице students нет учеников.")

    # ---- состояние локального view ----------------------------------------
    state_holder: dict[str, object] = {
        "report_data": None,
        "task_filter": "Все",
        "status_filter": "Все",
    }

    # ---- 4 каскадных Dropdown ----------------------------------------------
    class_dropdown = ft.Dropdown(
        label="Класс",
        value=sorted(all_classes.keys())[0],
        options=[ft.DropdownOption(key=k, text=k) for k in sorted(all_classes.keys())],
        width=120,
        text_size=Theme.SIZE_NORMAL,
    )
    surname_dropdown = ft.Dropdown(
        label="Фамилия",
        options=[],
        width=180,
        text_size=Theme.SIZE_NORMAL,
    )
    name_dropdown = ft.Dropdown(
        label="Имя",
        options=[],
        width=160,
        text_size=Theme.SIZE_NORMAL,
    )
    patr_dropdown = ft.Dropdown(
        label="Отчество",
        options=[],
        width=180,
        text_size=Theme.SIZE_NORMAL,
    )

    def update_surnames(_e: Optional[ft.ControlEvent] = None) -> None:
        kl = class_dropdown.value or ""
        surnames = sorted(all_classes.get(kl, {}).keys())
        surname_dropdown.options = [
            ft.DropdownOption(key=s, text=s) for s in surnames
        ]
        surname_dropdown.value = None
        name_dropdown.options = []
        name_dropdown.value = None
        patr_dropdown.options = []
        patr_dropdown.value = None
        page.update()

    def on_surname_selected(_e: ft.ControlEvent) -> None:
        kl = class_dropdown.value or ""
        ln = surname_dropdown.value or ""
        entries = all_classes.get(kl, {}).get(ln, [])
        if len(entries) == 1:
            fn, oc, _ = entries[0]
            name_dropdown.options = [ft.DropdownOption(key=fn, text=fn)]
            name_dropdown.value = fn
            patr_dropdown.options = [ft.DropdownOption(key=oc, text=oc)]
            patr_dropdown.value = oc
        else:
            names = sorted({entry[0] for entry in entries})
            name_dropdown.options = [
                ft.DropdownOption(key=n, text=n) for n in names
            ]
            name_dropdown.value = None
            patr_dropdown.options = []
            patr_dropdown.value = None
        page.update()

    def on_name_selected(_e: ft.ControlEvent) -> None:
        kl = class_dropdown.value or ""
        ln = surname_dropdown.value or ""
        fn = name_dropdown.value or ""
        entries = all_classes.get(kl, {}).get(ln, [])
        patrs = sorted({entry[1] for entry in entries if entry[0] == fn})
        patr_dropdown.options = [ft.DropdownOption(key=p, text=p) for p in patrs]
        patr_dropdown.value = patrs[0] if len(patrs) == 1 else None
        page.update()

    class_dropdown.on_change = update_surnames
    surname_dropdown.on_change = on_surname_selected
    name_dropdown.on_change = on_name_selected

    # ---- область отчёта ----------------------------------------------------
    report_area = ft.Column(
        [_placeholder("Выберите ученика и нажмите «Показать отчёт».")],
        expand=True,
        spacing=8,
        scroll=ft.ScrollMode.AUTO,
    )

    def show_report(_e: ft.ControlEvent) -> None:
        kl = class_dropdown.value or ""
        ln = surname_dropdown.value or ""
        fn = name_dropdown.value or ""
        oc = patr_dropdown.value or ""
        if not all([kl, ln, fn, oc]):
            _set_report(report_area, _placeholder("Выберите ученика полностью."))
            return

        entries = all_classes.get(kl, {}).get(ln, [])
        student_id = next(
            (eid for efn, eoc, eid in entries if efn == fn and eoc == oc), None
        )
        if student_id is None:
            _set_report(report_area, _placeholder("Ученик не найден в БД."))
            return

        data = manager._get_report_data(student_id, db_path)
        if not data:
            _set_report(report_area, _placeholder("Данные навыков не найдены."))
            return

        state_holder["report_data"] = data
        state_holder["task_filter"] = "Все"
        state_holder["status_filter"] = "Все"
        _render_report(report_area, data, state_holder, page)

    show_btn = ft.FilledButton(
        content=ft.Text("Показать отчёт"),
        on_click=show_report,
        style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, color=Theme.TEXT_ON_PRIMARY),
    )

    update_surnames()  # инициализируем фамилии для класса по умолчанию

    filter_bar = ft.Container(
        content=ft.Row(
            [class_dropdown, surname_dropdown, name_dropdown, patr_dropdown, show_btn],
            spacing=12,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column([filter_bar, report_area], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Text(text, size=Theme.SIZE_LARGE, color=Theme.TEXT_MUTED),
        bgcolor=Theme.BG_PANEL,
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(40),
    )


def _set_report(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    holder.update()


def _render_report(
    holder: ft.Column,
    data: dict,
    state_holder: dict,
    page: ft.Page,
) -> None:
    """Рисует шапку, фильтры, таблицу и сводку отчёта."""

    skills_dict: dict = data.get("skills", {})
    task_types = sorted({str(v["task_type"]) for v in skills_dict.values()})

    task_filter = ft.Dropdown(
        label="Задание",
        value=state_holder["task_filter"],
        options=[ft.DropdownOption(key="Все", text="Все")]
        + [ft.DropdownOption(key=t, text=t) for t in task_types],
        width=120,
        text_size=Theme.SIZE_NORMAL,
    )
    status_filter = ft.Dropdown(
        label="Статус",
        value=state_holder["status_filter"],
        options=[ft.DropdownOption(key=s, text=s) for s in _STATUS_OPTIONS],
        width=160,
        text_size=Theme.SIZE_NORMAL,
    )

    table_holder = ft.Container(expand=True)
    summary_text = ft.Text("", size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY)

    def repopulate(_e: Optional[ft.ControlEvent] = None) -> None:
        state_holder["task_filter"] = task_filter.value or "Все"
        state_holder["status_filter"] = status_filter.value or "Все"

        rows: list[ft.DataRow] = []
        for _key, sk in sorted(
            skills_dict.items(),
            key=lambda kv: (kv[1]["task_type"], kv[1]["skill_name"]),
        ):
            if state_holder["task_filter"] != "Все" and str(sk["task_type"]) != state_holder["task_filter"]:
                continue
            if state_holder["status_filter"] != "Все" and sk["status"] != state_holder["status_filter"]:
                continue
            bg, fg = _STATUS_COLORS.get(sk["status"], ("#FFFFFF", Theme.TEXT_PRIMARY))
            rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(content=ft.Text(str(sk["task_type"]), color=fg)),
                        ft.DataCell(content=ft.Text(str(sk["skill_name"]), color=fg)),
                        ft.DataCell(content=ft.Text(str(sk["priority"]), color=fg)),
                        ft.DataCell(content=ft.Text(f"{sk['percent']:.0f}%", color=fg)),
                        ft.DataCell(content=ft.Text(str(sk["status"]), color=fg)),
                    ],
                    color=bg,
                )
            )

        table = ft.DataTable(
            columns=[
                ft.DataColumn(label=ft.Text("Задание", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Навык", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Приоритет", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Прогресс", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Статус", weight=ft.FontWeight.BOLD)),
            ],
            rows=rows,
            heading_row_color=Theme.BG_SUBTLE,
            data_row_max_height=44,
            horizontal_lines=ft.BorderSide(1, Theme.DIVIDER),
        )
        table_holder.content = ft.Column(
            [table],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        total = len(skills_dict)
        mastered = sum(1 for s in skills_dict.values() if s["status"] == "Освоен")
        inprog = sum(1 for s in skills_dict.values() if s["status"] == "В процессе")
        summary_text.value = (
            f"Показано: {len(rows)} из {total}  ·  "
            f"Освоено: {mastered}  ·  В процессе: {inprog}  ·  "
            f"Не начато: {total - mastered - inprog}"
        )
        page.update()

    task_filter.on_change = repopulate
    status_filter.on_change = repopulate

    header = ft.Container(
        content=ft.Text(
            f"{data['lname']} {data['fname']} {data['och']}",
            size=Theme.SIZE_XLARGE,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_ON_PRIMARY,
        ),
        bgcolor="#1E293B",
        padding=ft.padding.symmetric(horizontal=20, vertical=12),
    )
    filter_row = ft.Container(
        content=ft.Row(
            [task_filter, status_filter],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
        bgcolor=Theme.BG_CARD,
    )

    holder.controls = [
        header,
        filter_row,
        table_holder,
        ft.Container(
            content=summary_text,
            padding=ft.padding.symmetric(horizontal=12, vertical=8),
        ),
    ]
    repopulate()
