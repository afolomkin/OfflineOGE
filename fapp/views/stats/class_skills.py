"""«Навыки класса» — Flet-порт ``app.skills.class_panel.ClassSkillsPanel``.

Показывает таблицу учеников выбранного класса со сводкой по их
навыкам:

* «Освоено» — навыков с прогрессом ≥ 0.8
* «В процессе» — навыков с прогрессом 0…0.8
* «Средний %» — средний прогресс по активным навыкам

Источник данных — таблица ``students`` (поля ``skills`` (JSON),
``level``, ``avg``). Логика подсчёта 1:1 с легаси-панелью.
В этой версии нет графика и экспорта в CSV — только таблица; при
необходимости добавим в следующих PR.
"""
from __future__ import annotations

import json
import os
import sqlite3

import flet as ft

from fapp.state import state
from fapp.theme import Theme

try:
    from app.core.data_manager import read_students_from_db  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    read_students_from_db = None  # type: ignore[assignment]


def build_class_skills_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-вариант панели «Навыки класса»."""

    if not state.filepath or read_students_from_db is None:
        return _placeholder("Не задан рабочий каталог (set.txt) или модуль data_manager недоступен.")

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    all_students = _read_class_index(db_path)
    if not all_students:
        return _placeholder("В таблице students нет учеников.")

    classes_sorted = sorted(all_students.keys())
    class_dropdown = ft.Dropdown(
        label="Класс",
        value=classes_sorted[0],
        options=[ft.DropdownOption(key=k, text=k) for k in classes_sorted],
        width=140,
        text_size=Theme.SIZE_NORMAL,
    )

    summary_text = ft.Text("", size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY)
    table_holder = ft.Container(expand=True)

    def render(_e: ft.ControlEvent | None = None) -> None:
        sel_class = class_dropdown.value or ""
        students = all_students.get(sel_class, [])
        if not students:
            table_holder.content = _placeholder("Нет учеников в выбранном классе.")
            summary_text.value = ""
            page.update()
            return

        table_data = _build_table_data(db_path, students)
        if not table_data:
            table_holder.content = _placeholder("У учеников этого класса ещё нет начатых навыков.")
            summary_text.value = ""
            page.update()
            return

        rows = [
            ft.DataRow(
                cells=[
                    ft.DataCell(content=ft.Text(d["fio"])),
                    ft.DataCell(content=ft.Text(str(d["level"]))),
                    ft.DataCell(content=ft.Text(f"{d['grade']:.1f}")),
                    ft.DataCell(content=ft.Text(str(d["mastered"]))),
                    ft.DataCell(content=ft.Text(str(d["in_progress"]))),
                    ft.DataCell(content=ft.Text(f"{d['avg_percent']:.1f}%")),
                ],
            )
            for d in table_data
        ]
        table = ft.DataTable(
            columns=[
                ft.DataColumn(label=ft.Text("Фамилия Имя", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Уровень", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Оценка", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Освоено", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("В процессе", weight=ft.FontWeight.BOLD)),
                ft.DataColumn(label=ft.Text("Средний % прогресса", weight=ft.FontWeight.BOLD)),
            ],
            rows=rows,
            heading_row_color=Theme.BG_SUBTLE,
            data_row_max_height=40,
            horizontal_lines=ft.BorderSide(1, Theme.DIVIDER),
        )
        table_holder.content = ft.Column([table], scroll=ft.ScrollMode.AUTO, expand=True)
        summary_text.value = (
            f"Класс {sel_class}: {len(table_data)} учеников с начатыми навыками."
        )
        page.update()

    class_dropdown.on_change = render

    refresh_btn = ft.OutlinedButton(
        content=ft.Text("Обновить"),
        on_click=lambda _e: render(),
    )

    filter_bar = ft.Container(
        content=ft.Row(
            [class_dropdown, refresh_btn],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    summary_bar = ft.Container(
        content=summary_text,
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
    )

    # инициализируем первый класс
    render()

    return ft.Container(
        content=ft.Column([filter_bar, table_holder, summary_bar], spacing=0, expand=True),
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


def _read_class_index(db_path: str) -> dict[str, list[dict]]:
    """Читает таблицу ``students`` и группирует учеников по классу."""
    classes: dict[str, list[dict]] = {}
    try:
        for s in read_students_from_db(db_path):
            class_name = (s.get("klass") or "").strip()
            if not class_name:
                continue
            classes.setdefault(class_name, []).append(
                {
                    "id": int(s["id"]),
                    "last_name": s.get("lname", ""),
                    "first_name": s.get("fname", ""),
                    "middle_name": s.get("och", ""),
                }
            )
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] class_skills index error: {exc}")
        return {}
    return classes


def _build_table_data(db_path: str, students: list[dict]) -> list[dict]:
    """Считает «Освоено / В процессе / Средний %» по каждому ученику.

    Логика повторяет ``ClassSkillsPanel._on_class_selected``.
    """
    out: list[dict] = []
    try:
        conn = sqlite3.connect(db_path)
        try:
            cursor = conn.cursor()
            for student in students:
                fio = f"{student['last_name']} {student['first_name']}"
                cursor.execute(
                    "SELECT skills, level, avg FROM students WHERE id = ?",
                    (student["id"],),
                )
                result = cursor.fetchone()
                if result:
                    skills_json, level, avg_grade = result
                    level = level if level is not None else 0
                    avg_grade = avg_grade if avg_grade is not None else 0.0
                    try:
                        skills_data = json.loads(skills_json) if skills_json else {}
                    except (json.JSONDecodeError, TypeError):
                        skills_data = {}
                else:
                    skills_data, level, avg_grade = {}, 0, 0.0

                active_skills = {
                    sid: progress
                    for sid, progress in skills_data.items()
                    if progress > 0
                }
                if not active_skills:
                    continue

                mastered = sum(1 for p in active_skills.values() if p >= 0.8)
                in_progress = sum(1 for p in active_skills.values() if 0 < p < 0.8)
                avg_percent = (
                    sum(active_skills.values()) / len(active_skills) * 100
                    if active_skills
                    else 0
                )
                out.append(
                    {
                        "fio": fio,
                        "level": level,
                        "grade": avg_grade,
                        "mastered": mastered,
                        "in_progress": in_progress,
                        "avg_percent": avg_percent,
                    }
                )
        finally:
            conn.close()
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] class_skills table error: {exc}")
        return []

    out.sort(key=lambda d: d["fio"].lower())
    return out
