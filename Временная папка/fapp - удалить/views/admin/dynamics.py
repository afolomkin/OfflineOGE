"""Admin Flet panel: skill dynamics for a single student."""
from __future__ import annotations

import base64
import io
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Any

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar
from fapp.views.admin import skills_common as ui

try:
    from app.core.data_manager import read_students_from_db
except Exception:  # pragma: no cover
    read_students_from_db = None  # type: ignore[assignment]

try:
    from app.core import test_history_repo
except Exception:  # pragma: no cover
    test_history_repo = None  # type: ignore[assignment]


# ------------------------------------------------------------------ helpers


def _read_classes(db_path: str) -> dict[str, dict[str, list[tuple[str, str, int]]]]:
    if read_students_from_db is None:
        return {}
    classes: dict[str, dict[str, list[tuple[str, str, int]]]] = {}
    try:
        for s in read_students_from_db(db_path):
            kl = s["klass"]
            if not kl:
                continue
            classes.setdefault(kl, {}).setdefault(s["lname"], []).append(
                (s["fname"], s["och"], int(s["id"]))
            )
    except Exception:
        pass
    return classes


def _get_student_tests(
    db_path: str, filepath: str, kl: str, ln: str, fn: str
) -> list[dict[str, Any]]:
    """Return sorted test records for a student."""
    if test_history_repo is None:
        return []
    student_tests: list[dict[str, Any]] = []
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) < 50 or parts[0].startswith("#"):
                continue
            if parts[3].strip() != kl or parts[4].strip() != ln or parts[5].strip() != fn:
                continue
            task_results: dict[int, int] = {}
            for i in range(10):
                val = parts[27 + i].strip()
                task_results[i + 1] = int(val) if val in ("0", "1") else 0
            theory_used_tasks: set[int] = set()
            if len(parts) > 51:
                theory_field = parts[51].strip()
                if theory_field:
                    for sep in (",", ";", " "):
                        if sep in theory_field:
                            try:
                                theory_used_tasks = {
                                    int(x.strip())
                                    for x in theory_field.split(sep)
                                    if x.strip().isdigit()
                                }
                                break
                            except Exception:
                                pass
                    if not theory_used_tasks and theory_field.isdigit():
                        theory_used_tasks.add(int(theory_field))
            student_tests.append({
                "date": parts[2].strip(),
                "tasks": task_results,
                "theory_used": theory_used_tasks,
            })
        student_tests.sort(key=lambda x: x["date"])
    except Exception:
        pass
    return student_tests


def _calculate_cumulative_skills(
    all_tests: list[dict[str, Any]],
    db_path: str,
    up_to_date: str | None = None,
) -> dict[str, float]:
    """Cumulative skill values from tests, up to given date."""
    if not os.path.exists(db_path):
        return {}
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='task_skills'")
        if not c.fetchone():
            conn.close()
            return {}
        c.execute("""
            SELECT ts.task_id, ts.skill_id
            FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id
        """)
        task_skills_raw = c.fetchall()
        conn.close()

        task_to_skills: dict[int, list[str]] = {}
        for task_id, skill_id in task_skills_raw:
            try:
                task_num = int(task_id.split("/")[0])
            except Exception:
                continue
            task_to_skills.setdefault(task_num, []).append(str(skill_id))

        tests = [t for t in all_tests if up_to_date is None or t["date"] <= up_to_date]
        running: dict[str, float] = {}
        for test in tests:
            for task_num, is_solved in test["tasks"].items():
                if task_num not in task_to_skills:
                    continue
                used_theory = task_num in test.get("theory_used", set())
                for sid in task_to_skills[task_num]:
                    if sid not in running:
                        running[sid] = 0.0
                    if is_solved == 1:
                        delta = 0.15 if used_theory else 0.2
                    else:
                        delta = 0.0
                    running[sid] = max(0.0, min(1.0, running[sid] + delta))
        return running
    except Exception:
        return {}


def _build_skill_timeline(
    student_tests: list[dict[str, Any]], db_path: str
) -> dict[str, dict[str, Any]]:
    """Build {skill_id: {name, type, values: [(date, value), ...]}}."""
    if not os.path.exists(db_path):
        return {}
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("""
            SELECT ts.task_id, ts.skill_id, s.skill_name, s.task_type
            FROM task_skills ts JOIN skills s ON ts.skill_id = s.skill_id
        """)
        task_skills = c.fetchall()
        conn.close()
    except Exception:
        return {}

    running: dict[str, float] = {}
    timeline: dict[str, dict[str, Any]] = {}

    for test in student_tests:
        for task_id_raw, skill_id, skill_name, task_type in task_skills:
            try:
                task_num = int(task_id_raw.split("/")[0])
            except Exception:
                continue
            if task_num not in test["tasks"]:
                continue
            sid = str(skill_id)
            if sid not in running:
                running[sid] = 0.0
            is_solved = test["tasks"][task_num]
            if is_solved == 1:
                delta = 0.15 if task_num in test.get("theory_used", set()) else 0.2
            else:
                delta = 0.0
            running[sid] = max(0.0, min(1.0, running[sid] + delta))

        for sid, val in running.items():
            if sid not in timeline:
                name = next((n for _, s, n, _ in task_skills if str(s) == sid), "Неизвестно")
                ttype = next((t for _, s, _, t in task_skills if str(s) == sid), 0)
                timeline[sid] = {"name": name, "type": ttype, "values": []}
            timeline[sid]["values"].append((test["date"], round(val, 2)))

    return timeline


def _render_chart_png(
    skill_data: dict[str, Any],
    date_from: str,
    date_to: str,
    color: str,
) -> bytes:
    """Render a matplotlib line chart to PNG bytes."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(8.5, 1.6), dpi=90)
    fig.patch.set_facecolor(Theme.BG_BASE)
    ax = fig.add_subplot(111)
    ax.set_facecolor(Theme.BG_BASE)

    dates = [d for d, _ in skill_data["values"]]
    values = [v for _, v in skill_data["values"]]

    in_period = [(d, v) for d, v in zip(dates, values) if date_from <= d <= date_to]
    if in_period:
        p_dates, p_values = zip(*in_period)
        ax.plot(p_dates, p_values, marker="o", linewidth=2, color=color, markersize=5)
        ax.fill_between(p_dates, p_values, alpha=0.15, color=color)
    else:
        ax.plot(dates, values, marker="o", linewidth=2, color="#999", markersize=4)

    ax.set_ylim(-0.05, 1.05)
    ax.grid(True, alpha=0.3)
    ax.tick_params(axis="x", rotation=45, labelsize=7)
    ax.tick_params(axis="y", labelsize=8)
    ax.set_ylabel("Значение", fontsize=8, color="#666")
    for spine in ax.spines.values():
        spine.set_color("#ddd")
    fig.tight_layout(pad=0.5)

    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ builder


def build_dynamics_panel(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    if not state.filepath or not os.path.exists(db_path):
        return ui.panel_shell(
            "Динамика навыков",
            "Анализ изменения навыков ученика за период",
            icon=icons.TIMELINE,
            body=ui.placeholder("Сначала выберите рабочий каталог с database.db."),
        )

    try:
        all_classes = _read_classes(db_path) or {}
    except Exception as exc:
        return ui.panel_shell(
            "Динамика навыков",
            "Анализ изменения навыков ученика за период",
            icon=icons.TIMELINE,
            body=ui.placeholder(f"Не удалось прочитать учеников: {exc}"),
        )

    result_area = ft.Container(expand=True)

    classes = sorted(all_classes.keys())
    class_dd = ui.dropdown(
        "Класс", width=120,
        value=classes[0] if classes else None,
        options=[ui.option(x) for x in classes],
    )
    surname_dd = ui.dropdown("Фамилия", width=190)
    name_dd = ui.dropdown("Имя", width=170)
    patr_dd = ui.dropdown("Отчество", width=190)

    today = datetime.now()
    month_ago = today - timedelta(days=30)
    date_from_tf = ui.textfield(
        "С (ГГГГ-ММ-ДД)", width=160,
        value=month_ago.strftime("%Y-%m-%d"),
    )
    date_to_tf = ui.textfield(
        "По (ГГГГ-ММ-ДД)", width=160,
        value=today.strftime("%Y-%m-%d"),
    )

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

    def _update_names(_e: ft.ControlEvent | None = None, *, update: bool = True) -> None:
        entries = all_classes.get(class_dd.value or "", {}).get(surname_dd.value or "", [])
        names = sorted({e[0] for e in entries})
        name_dd.options = [ui.option(x) for x in names]
        name_dd.value = names[0] if len(names) == 1 else None
        patr_dd.options = []
        patr_dd.value = None
        if name_dd.value:
            _update_patrs(None, update=False)
        if update:
            page.update()

    def _update_patrs(_e: ft.ControlEvent | None = None, *, update: bool = True) -> None:
        entries = all_classes.get(class_dd.value or "", {}).get(surname_dd.value or "", [])
        patrs = sorted({e[1] for e in entries if e[0] == (name_dd.value or "")})
        patr_dd.options = [ui.option(x) for x in patrs]
        patr_dd.value = patrs[0] if len(patrs) == 1 else None
        if update:
            page.update()

    class_dd.on_select = _update_surnames
    surname_dd.on_select = _update_names
    name_dd.on_select = _update_patrs

    if classes:
        _update_surnames()

    def _show_dynamics(_e: ft.ControlEvent | None = None) -> None:
        kl = class_dd.value or ""
        ln = surname_dd.value or ""
        fn = name_dd.value or ""
        if not all([kl, ln, fn]):
            show_snackbar(page, "Выберите ученика полностью.", bgcolor=Theme.WARNING)
            return
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        if not d_from or not d_to:
            show_snackbar(page, "Заполните обе даты.", bgcolor=Theme.WARNING)
            return
        try:
            datetime.strptime(d_from, "%Y-%m-%d")
            datetime.strptime(d_to, "%Y-%m-%d")
        except ValueError:
            show_snackbar(page, "Неверный формат даты (ГГГГ-ММ-ДД).", bgcolor=Theme.DANGER)
            return
        if d_from > d_to:
            show_snackbar(page, "Начальная дата должна быть ≤ конечной.", bgcolor=Theme.WARNING)
            return

        student_tests = _get_student_tests(db_path, state.filepath, kl, ln, fn)
        if not student_tests:
            show_snackbar(page, "У ученика нет пройденных тестов.", bgcolor=Theme.WARNING)
            return

        tests_in_period = [t for t in student_tests if d_from <= t["date"] <= d_to]
        if not tests_in_period:
            show_snackbar(
                page,
                f"Нет тестов в период {d_from} — {d_to}. Всего тестов: {len(student_tests)}.",
                bgcolor=Theme.WARNING,
            )
            return

        skills_start = _calculate_cumulative_skills(student_tests, db_path, up_to_date=d_from)
        skills_end = _calculate_cumulative_skills(student_tests, db_path, up_to_date=d_to)
        timeline = _build_skill_timeline(student_tests, db_path)

        nonzero = {
            sid: data for sid, data in timeline.items()
            if any(v > 0 for _, v in data["values"])
        }

        sorted_skills = sorted(
            nonzero.items(), key=lambda x: (x[1]["type"], x[1]["name"])
        )
        sorted_skills = [
            (sid, data)
            for sid, data in sorted_skills
            if abs(skills_end.get(sid, 0) - skills_start.get(sid, 0)) > 0.01
        ]

        student_name = f"{ln} {fn} {patr_dd.value or ''}".strip()
        cards: list[ft.Control] = []

        cards.append(ft.Container(
            content=ft.Column([
                ft.Text(
                    f"Динамика навыков: {student_name} ({kl} класс)",
                    size=Theme.SIZE_XLARGE,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    f"Период: {d_from} → {d_to}  |  Тестов: {len(tests_in_period)}"
                    f"  |  Навыков с изменениями: {len(sorted_skills)}",
                    size=Theme.SIZE_NORMAL,
                    color=Theme.TEXT_SECONDARY,
                    text_align=ft.TextAlign.CENTER,
                ),
            ], spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.padding.symmetric(vertical=10),
        ))

        for skill_id, skill_data in sorted_skills:
            start_val = skills_start.get(skill_id, 0)
            end_val = skills_end.get(skill_id, 0)
            diff = end_val - start_val
            if diff > 0.01:
                color, arrow, badge_bg = Theme.SUCCESS, "▲", Theme.SUCCESS_LIGHT
            elif diff < -0.01:
                color, arrow, badge_bg = Theme.DANGER, "▼", Theme.DANGER_LIGHT
            else:
                color, arrow, badge_bg = Theme.TEXT_TERTIARY, "▶", Theme.BG_HOVER

            try:
                chart_png = _render_chart_png(skill_data, d_from, d_to, color)
                chart_b64 = base64.b64encode(chart_png).decode("ascii")
                chart_control: ft.Control = ft.Image(
                    src="data:image/png;base64," + chart_b64,
                    fit=ft.BoxFit.CONTAIN,
                    height=140,
                )
            except Exception:
                chart_control = ft.Text(
                    "Не удалось отрисовать график",
                    color=Theme.TEXT_MUTED,
                    size=Theme.SIZE_SMALL,
                )

            cards.append(ui.card(
                ft.Column([
                    ft.Row([
                        ft.Text(
                            f"Зад.{skill_data['type']}: {skill_data['name']}",
                            size=Theme.SIZE_NORMAL,
                            weight=ft.FontWeight.BOLD,
                            color=Theme.TEXT_PRIMARY,
                            expand=True,
                        ),
                        ft.Container(
                            content=ft.Text(
                                f"{start_val:.2f} → {end_val:.2f} ({arrow}{diff:+.2f})",
                                size=Theme.SIZE_NORMAL,
                                weight=ft.FontWeight.BOLD,
                                color=color,
                            ),
                            bgcolor=badge_bg,
                            padding=ft.padding.symmetric(horizontal=10, vertical=4),
                            border_radius=8,
                        ),
                    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    chart_control,
                ], spacing=6),
                padding=12,
            ))

        improved = sum(
            1 for sid, _ in sorted_skills
            if skills_end.get(sid, 0) - skills_start.get(sid, 0) > 0.01
        )
        declined = sum(
            1 for sid, _ in sorted_skills
            if skills_end.get(sid, 0) - skills_start.get(sid, 0) < -0.01
        )
        unchanged = len(sorted_skills) - improved - declined

        cards.append(ft.Container(
            content=ft.Text(
                f"Улучшено: {improved}  |  Ухудшено: {declined}  |  Без изменений: {unchanged}",
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_SECONDARY,
                text_align=ft.TextAlign.CENTER,
            ),
            padding=ft.padding.symmetric(vertical=12),
        ))

        if not sorted_skills:
            cards.append(ui.placeholder(
                "Нет навыков с изменениями > 0.01 за выбранный период.",
                title="Нет данных",
            ))

        result_area.content = ft.ListView(
            controls=cards, spacing=8, padding=ft.padding.all(4), expand=True,
        )
        page.update()

    show_btn = ui.primary_button("Показать динамику", _show_dynamics)

    filter_row = ft.Row(
        [class_dd, surname_dd, name_dd, patr_dd],
        spacing=8,
        wrap=True,
    )
    date_row = ft.Row(
        [date_from_tf, date_to_tf, show_btn],
        spacing=8,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        wrap=True,
    )

    return ui.panel_shell(
        "Динамика навыков",
        "Анализ изменения навыков ученика за период",
        icon=icons.TIMELINE,
        body=ft.Column([
            filter_row,
            date_row,
            ft.Divider(height=1, color=Theme.DIVIDER),
            result_area,
        ], spacing=10, expand=True),
    )
