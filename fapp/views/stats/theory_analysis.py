"""«Анализ использования теории» — Flet-порт ``app.stats.theory.TheoryAnalysisPanel``.

Сравнивает количество открытий теории каждым учеником в двух периодах:

* Период 1 (с/по)
* Период 2 (с/по)

Результат — таблица «ФИО · Период 1 · Период 2 · Изменение · Тренд»,
где «Тренд» подсвечивается зелёным (рост) / красным (снижение) /
серым (без изменений). Итог снизу — совокупные открытия и количество
учеников по каждому тренду.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta

import flet as ft

from fapp.services import db as db_helpers
from fapp.state import state
from fapp.theme import Theme
from fapp.views.stats._form import (
    empty_option,
    primary_button,
    styled_dropdown,
    styled_option,
    styled_textfield,
)

try:
    from app.core import test_history_repo  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    test_history_repo = None  # type: ignore[assignment]


def build_theory_analysis_panel(page: ft.Page) -> ft.Control:
    """Собирает панель анализа использования теории."""

    if not state.filepath or test_history_repo is None:
        return _placeholder("Не задан рабочий каталог (set.txt) или модуль test_history_repo недоступен.")

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    classes = db_helpers.load_class_list(state.filepath) or []
    today = date.today()
    month_ago = today - timedelta(days=30)
    two_weeks_ago = today - timedelta(days=15)

    class_dropdown = styled_dropdown(
        label="Класс",
        value=classes[0] if classes else None,
        options=[styled_option(c) for c in classes] or [empty_option()],
        width=120,
    )

    p1_start = styled_textfield(label="Период 1 с", value=month_ago.isoformat(), width=140, hint_text="YYYY-MM-DD")
    p1_end = styled_textfield(label="по", value=two_weeks_ago.isoformat(), width=140, hint_text="YYYY-MM-DD")
    p2_start = styled_textfield(label="Период 2 с", value=two_weeks_ago.isoformat(), width=140, hint_text="YYYY-MM-DD")
    p2_end = styled_textfield(label="по", value=today.isoformat(), width=140, hint_text="YYYY-MM-DD")

    result_holder = ft.Column(
        [_placeholder("Заполните периоды и нажмите «Анализировать».")],
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=8,
    )

    def analyze(_e: ft.ControlEvent) -> None:
        sel_class = (class_dropdown.value or "").strip()
        if not sel_class or sel_class == "Нет данных":
            _set_result(result_holder, _placeholder("Не выбран класс."))
            return
        try:
            d1s = datetime.strptime(p1_start.value or "", "%Y-%m-%d").date()
            d1e = datetime.strptime(p1_end.value or "", "%Y-%m-%d").date()
            d2s = datetime.strptime(p2_start.value or "", "%Y-%m-%d").date()
            d2e = datetime.strptime(p2_end.value or "", "%Y-%m-%d").date()
        except ValueError:
            _set_result(result_holder, _placeholder("Некорректный формат даты (нужен YYYY-MM-DD)."))
            return

        student_theory = _aggregate_by_student(
            db_path=db_path,
            selected_class=sel_class,
            p1_start=d1s, p1_end=d1e,
            p2_start=d2s, p2_end=d2e,
        )
        if not student_theory:
            _set_result(result_holder, _placeholder(f"Нет данных для класса {sel_class}."))
            return

        rows: list[ft.DataRow] = []
        growth_count = decline_count = stable_count = 0
        total_p1 = total_p2 = 0
        for fio, data in sorted(student_theory.items()):
            p1 = data["period1"]
            p2 = data["period2"]
            change = p2 - p1
            total_p1 += p1
            total_p2 += p2
            if change > 0:
                growth_count += 1
                trend, color = "↑ Рост", Theme.SUCCESS
            elif change < 0:
                decline_count += 1
                trend, color = "↓ Снижение", Theme.DANGER
            else:
                stable_count += 1
                trend, color = "→ Без изменений", Theme.TEXT_TERTIARY
            rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(content=ft.Text(fio, color=Theme.TEXT_PRIMARY)),
                        ft.DataCell(content=ft.Text(str(p1), color=Theme.TEXT_PRIMARY)),
                        ft.DataCell(content=ft.Text(str(p2), color=Theme.TEXT_PRIMARY)),
                        ft.DataCell(content=ft.Text(f"{change:+d}", color=color, weight=ft.FontWeight.BOLD)),
                        ft.DataCell(content=ft.Text(trend, color=color, weight=ft.FontWeight.BOLD)),
                    ],
                )
            )

        table = ft.DataTable(
            columns=[
                ft.DataColumn(label=ft.Text("ФИО", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)),
                ft.DataColumn(label=ft.Text("Период 1 (откр.)", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)),
                ft.DataColumn(label=ft.Text("Период 2 (откр.)", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)),
                ft.DataColumn(label=ft.Text("Изменение", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)),
                ft.DataColumn(label=ft.Text("Тренд", weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)),
            ],
            rows=rows,
            heading_row_color=Theme.BG_SUBTLE,
            heading_text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
            data_text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
            data_row_max_height=40,
            horizontal_lines=ft.BorderSide(1, Theme.DIVIDER),
        )
        summary = ft.Container(
            content=ft.Text(
                f"Итого: Период 1 — {total_p1} открытий, Период 2 — {total_p2} открытий  ·  "
                f"Рост: {growth_count}, Снижение: {decline_count}, Без изменений: {stable_count}",
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
            ),
            padding=ft.padding.symmetric(horizontal=4, vertical=12),
        )

        _set_result(result_holder, summary, ft.Column([table], scroll=ft.ScrollMode.AUTO))

    analyze_btn = primary_button("Анализировать", analyze)

    filter_bar = ft.Container(
        content=ft.Row(
            [class_dropdown, p1_start, p1_end, p2_start, p2_end, analyze_btn],
            spacing=10,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column([filter_bar, result_holder], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.Text("Пока нечего показать", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY, text_align=ft.TextAlign.CENTER),
                ft.Text(text, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY, text_align=ft.TextAlign.CENTER),
            ],
            spacing=6,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=10,
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(40),
    )


def _set_result(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    holder.update()


def _aggregate_by_student(
    *,
    db_path: str,
    selected_class: str,
    p1_start: date, p1_end: date,
    p2_start: date, p2_end: date,
) -> dict[str, dict]:
    """Считает открытия теории по ученикам в двух периодах.

    Логика 1:1 с ``TheoryAnalysisPanel._analyze_theory``.
    """
    student_theory: dict[str, dict] = {}
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) < 50:
                continue
            if parts[3].strip() != selected_class:
                continue
            try:
                rec_date = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
            except ValueError:
                continue

            fio = f"{parts[4].strip()} {parts[5].strip()}"
            try:
                theory_count = int(parts[50].strip())
            except Exception:
                theory_count = 0

            bucket = student_theory.setdefault(
                fio,
                {"period1": 0, "period2": 0, "p1_sessions": 0, "p2_sessions": 0},
            )
            if p1_start <= rec_date <= p1_end:
                bucket["period1"] += theory_count
                bucket["p1_sessions"] += 1
            elif p2_start <= rec_date <= p2_end:
                bucket["period2"] += theory_count
                bucket["p2_sessions"] += 1
    except Exception as exc:  # pragma: no cover — best-effort
        print(f"[fapp] theory_analysis aggregate error: {exc}")
        return {}
    return student_theory
