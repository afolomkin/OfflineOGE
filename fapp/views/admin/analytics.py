"""Admin Flet panel: skill analytics with 4 tabs."""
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


# ------------------------------------------------------------------ data layer


def _get_db_students(db_path: str) -> dict[int, tuple[str, str, str]]:
    if not os.path.exists(db_path):
        return {}
    try:
        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT id, lname, fname, COALESCE(och, '') FROM students")
            return {
                int(sid): (str(ln).strip(), str(fn).strip(), str(oc).strip())
                for sid, ln, fn, oc in c.fetchall()
            }
    except Exception:
        return {}


def _get_current_students(db_path: str) -> set[tuple[str, str, str]]:
    current: set[tuple[str, str, str]] = set()
    db_students = _get_db_students(db_path)
    if not db_students or read_students_from_db is None:
        return current
    try:
        for s in read_students_from_db(db_path):
            klass = s["klass"]
            if not klass:
                continue
            sid = int(s["id"])
            expected = db_students.get(sid)
            if expected == (s["lname"], s["fname"], s["och"]):
                current.add((klass, s["lname"], s["fname"]))
    except Exception:
        pass
    return current


def _get_all_students_tests(
    db_path: str, filepath: str, date_from: str, date_to: str,
) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    if test_history_repo is None:
        return {}
    students_data: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = line.strip().split("|")
            if len(parts) < 50 or parts[0].startswith("#"):
                continue
            kl = parts[3].strip()
            lname = parts[4].strip()
            fname = parts[5].strip()
            test_date = parts[2].strip()
            if date_from and test_date < date_from:
                continue
            if date_to and test_date > date_to:
                continue

            task_results: dict[int, int] = {}
            for i in range(10):
                val = parts[27 + i].strip()
                task_results[i + 1] = int(val) if val in ("0", "1") else 0

            theory_used: set[int] = set()
            if len(parts) > 51:
                theory_field = parts[51].strip()
                if theory_field:
                    for sep in (",", ";", " "):
                        if sep in theory_field:
                            try:
                                theory_used = {
                                    int(x.strip())
                                    for x in theory_field.split(sep)
                                    if x.strip().isdigit()
                                }
                                break
                            except Exception:
                                pass
                    if not theory_used and theory_field.isdigit():
                        theory_used.add(int(theory_field))

            key = (kl, lname, fname)
            students_data.setdefault(key, []).append({
                "date": test_date,
                "tasks": task_results,
                "theory_used": theory_used,
            })

        for key in students_data:
            students_data[key].sort(key=lambda x: x["date"])
    except Exception:
        pass
    return students_data


def _calculate_student_skills(
    tests: list[dict[str, Any]], db_path: str,
) -> dict[str, float]:
    if not os.path.exists(db_path):
        return {}
    try:
        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute(
                "SELECT ts.task_id, ts.skill_id FROM task_skills ts "
                "JOIN skills s ON ts.skill_id = s.skill_id"
            )
            task_skills = c.fetchall()

        task_to_skills: dict[int, list[str]] = {}
        for task_id, skill_id in task_skills:
            try:
                task_num = int(task_id.split("/")[0])
            except Exception:
                continue
            task_to_skills.setdefault(task_num, []).append(str(skill_id))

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


def _get_available_classes(db_path: str, filepath: str, date_from: str, date_to: str) -> list[str]:
    all_tests = _get_all_students_tests(db_path, filepath, date_from, date_to)
    stat_classes = {k[0] for k in all_tests}
    db_classes = {k[0] for k in _get_current_students(db_path)}
    return sorted(stat_classes & db_classes)


def _get_skill_info(db_path: str) -> dict[str, dict[str, Any]]:
    try:
        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT skill_id, skill_name, priority FROM skills")
            return {
                str(sid): {"name": sname, "priority": prio}
                for sid, sname, prio in c.fetchall()
            }
    except Exception:
        return {}


def _get_skill_names(db_path: str) -> dict[str, str]:
    try:
        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT skill_id, skill_name FROM skills")
            return {str(sid): sname for sid, sname in c.fetchall()}
    except Exception:
        return {}


# ------------------------------------------------------------------ charts


def _fig_to_b64(fig: Any) -> str:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _render_heatmap_png(
    fio_list: list[str],
    all_skill_ids: list[str],
    students_skills: dict[str, dict[str, float]],
    skill_info: dict[str, dict[str, Any]],
) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure

    fig_width = max(20, len(all_skill_ids) * 0.7)
    fig_height = max(10, len(fio_list) * 0.6 + 2)
    fig = Figure(figsize=(fig_width, fig_height), dpi=100)
    fig.patch.set_facecolor("white")
    ax = fig.add_subplot(111)
    ax.set_facecolor("white")

    cmap_high = plt.cm.colors.LinearSegmentedColormap.from_list(
        "high_prio",
        [(0, "#fecaca"), (0.3, "#f97316"), (0.6, "#16a34a"),
         (0.8, "#15803d"), (1.0, "#052e16")],
    )
    cmap_med = plt.cm.colors.LinearSegmentedColormap.from_list(
        "med_prio",
        [(0, "#fef3c7"), (0.3, "#fbbf24"), (0.6, "#84cc16"),
         (0.8, "#22c55e"), (1.0, "#166534")],
    )
    cmap_low = plt.cm.colors.LinearSegmentedColormap.from_list(
        "low_prio",
        [(0, Theme.BG_BASE), (0.3, "#e2e8f0"), (0.6, "#94a3b8"),
         (0.8, "#64748b"), (1.0, "#334155")],
    )

    priorities = [skill_info.get(sid, {}).get("priority", 1) for sid in all_skill_ids]
    labels = [skill_info.get(sid, {}).get("name", f"Навык {sid}")[:40] for sid in all_skill_ids]

    for row_idx, fio in enumerate(fio_list):
        for col_idx, sid in enumerate(all_skill_ids):
            val = students_skills[fio].get(sid, 0)
            prio = priorities[col_idx]
            if prio == 2:
                cmap = cmap_high
            elif prio == 1:
                cmap = cmap_med
            else:
                cmap = cmap_low
            color = cmap(val)
            rect = plt.Rectangle(
                (col_idx - 0.5, row_idx - 0.5), 1, 1,
                facecolor=color, edgecolor="white", linewidth=0.5,
            )
            ax.add_patch(rect)
            text_color = "white" if val > 0.5 else Theme.TEXT_PRIMARY
            ax.text(col_idx, row_idx, f"{val:.1f}", ha="center", va="center",
                    fontsize=8, fontweight="bold", color=text_color)

    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=90, ha="center", fontsize=8)
    ax.set_yticks(range(len(fio_list)))
    ax.set_yticklabels(fio_list, fontsize=12)
    ax.set_xlabel("Навыки", fontsize=13, fontweight="bold")
    ax.set_ylabel("Ученики", fontsize=13, fontweight="bold")
    ax.set_xlim(-0.5, len(all_skill_ids) - 0.5)
    ax.set_ylim(len(fio_list) - 0.5, -0.5)

    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor=cmap_high(0.7), label="Высокий приоритет"),
        Patch(facecolor=cmap_med(0.7), label="Средний приоритет"),
        Patch(facecolor=cmap_low(0.7), label="Низкий приоритет"),
    ]
    ax.legend(handles=legend_elements, loc="upper right", fontsize=10, framealpha=0.9)
    fig.tight_layout()
    return _fig_to_b64(fig)


def _render_rating_png(
    skill_avgs: list[tuple[str, float]],
    skill_names: dict[str, str],
    kl: str,
) -> str:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    fig = Figure(figsize=(16, max(10, len(skill_avgs) * 0.45)), dpi=100)
    fig.patch.set_facecolor("white")
    ax = fig.add_subplot(111)
    ax.set_facecolor("white")
    ax.set_title(
        f"Рейтинг навыков по классу {kl} (от проблемных к освоенным)",
        fontsize=14, fontweight="bold", pad=12,
    )

    if skill_avgs:
        sids, avgs = zip(*skill_avgs)
        labels = [skill_names.get(sid, "?")[:40] for sid in sids]
        pcts = [a * 100 for a in avgs]
        colors = [
            Theme.DANGER if p < 30 else Theme.AMBER if p < 60 else Theme.SUCCESS
            for p in pcts
        ]
        ax.barh(range(len(labels)), pcts, color=colors, height=0.7)
        ax.set_yticks(range(len(labels)))
        ax.set_yticklabels(labels, fontsize=11)
        ax.set_xlabel("Среднее значение, %", fontsize=12)
        ax.set_xlim(0, 100)
        ax.grid(axis="x", alpha=0.3)
        ax.invert_yaxis()
        for i, p in enumerate(pcts):
            ax.text(p + 1, i, f"{p:.0f}%", va="center", fontsize=9, fontweight="bold")

    fig.tight_layout()
    return _fig_to_b64(fig)


def _render_progress_png(
    sorted_skills: list[tuple[str, int]],
    skill_names: dict[str, str],
    kl: str,
    total_students: int,
) -> str:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    fig = Figure(figsize=(12, 8), dpi=90)
    fig.patch.set_facecolor("white")
    ax = fig.add_subplot(111)
    ax.set_facecolor("white")
    ax.set_title(
        f"Прогресс освоения (класс {kl}, учеников: {total_students})",
        fontsize=14, fontweight="bold", pad=12,
    )

    if sorted_skills:
        sids, counts = zip(*sorted_skills[:20])
        labels = [skill_names.get(sid, str(sid))[:30] for sid in sids]
        pcts = [c / total_students * 100 for c in counts]
        colors = [
            Theme.SUCCESS if p > 70 else Theme.AMBER if p > 40 else Theme.DANGER
            for p in pcts
        ]
        ax.barh(range(len(labels)), pcts, color=colors, height=0.7)
        ax.set_yticks(range(len(labels)))
        ax.set_yticklabels(labels, fontsize=12)
        ax.set_xlabel("% учеников, освоивших навык", fontsize=13)
        ax.set_xlim(0, 100)
        ax.grid(axis="x", alpha=0.3)
        ax.invert_yaxis()

    fig.tight_layout()
    return _fig_to_b64(fig)


def _render_compare_png(
    sk1: dict[str, float],
    sk2: dict[str, float],
    skill_names: dict[str, str],
    s1: str,
    s2: str,
) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import numpy as np
    from matplotlib.figure import Figure

    all_sids = sorted(set(list(sk1.keys()) + list(sk2.keys())), key=lambda x: int(x))
    labels = [skill_names.get(sid, str(sid))[:30] for sid in all_sids[:15]]
    v1 = [sk1.get(sid, 0) for sid in all_sids[:15]]
    v2 = [sk2.get(sid, 0) for sid in all_sids[:15]]

    fig = Figure(figsize=(12, 8), dpi=90)
    fig.patch.set_facecolor("white")
    ax = fig.add_subplot(111)
    ax.set_facecolor("white")

    x = np.arange(len(labels))
    width = 0.35
    ax.barh(x - width / 2, v1, width, label=s1[:25], color=Theme.PRIMARY)
    ax.barh(x + width / 2, v2, width, label=s2[:25], color=Theme.DANGER)
    ax.set_yticks(x)
    ax.set_yticklabels(labels, fontsize=12)
    ax.set_xlabel("Значение навыка", fontsize=13)
    ax.set_xlim(0, 1)
    ax.legend(fontsize=12)
    ax.grid(axis="x", alpha=0.3)
    ax.invert_yaxis()

    fig.tight_layout()
    return _fig_to_b64(fig)


# ------------------------------------------------------------------ builder


def build_analytics_panel(page: ft.Page) -> ft.Control:
    db_path = ui.database_path()
    if not state.filepath or not os.path.exists(db_path):
        return ui.panel_shell(
            "Аналитика навыков",
            "Тепловая карта, рейтинг, прогресс, сравнение",
            icon=icons.QUERY_STATS,
            body=ui.placeholder("Сначала выберите рабочий каталог с database.db."),
        )

    today = datetime.now()
    year_ago = today - timedelta(days=365)
    date_from_tf = ui.textfield("С", width=150, value=year_ago.strftime("%Y-%m-%d"))
    date_to_tf = ui.textfield("По", width=150, value=today.strftime("%Y-%m-%d"))

    tab_content = ft.Container(expand=True)
    current_tab = {"key": "heatmap"}

    # ---- Tab 1: Heatmap ----
    def _build_heatmap_tab() -> ft.Control:
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        classes = _get_available_classes(db_path, state.filepath, d_from, d_to)
        class_dd = ui.dropdown(
            "Класс", width=140,
            value=classes[0] if classes else None,
            options=[ui.option(x) for x in classes],
        )
        show_zero = ft.Checkbox(label="Показать неосвоенные (0)", value=False)
        show_full = ft.Checkbox(label="Показать освоенные (1)", value=False)
        chart_area = ft.Container(expand=True)

        def _load(_e: ft.ControlEvent | None = None) -> None:
            kl = class_dd.value or ""
            if not kl:
                return
            all_students = _get_all_students_tests(db_path, state.filepath, d_from, d_to)
            current_students = _get_current_students(db_path)
            class_students: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
            for (c, l, f), tests in all_students.items():
                if c != kl or (c, l, f) not in current_students:
                    continue
                if any(d_from <= t["date"] <= d_to for t in tests):
                    class_students[(c, l, f)] = tests
            if not class_students:
                chart_area.content = ui.placeholder("Нет данных по классу за выбранный период.")
                page.update()
                return

            students_skills: dict[str, dict[str, float]] = {}
            for (c, l, f), tests in class_students.items():
                fio = f"{l} {f}"
                tests_in = [t for t in tests if d_from <= t["date"] <= d_to]
                students_skills[fio] = _calculate_student_skills(tests_in, db_path)

            skill_info = _get_skill_info(db_path)
            all_sids = sorted(skill_info.keys(), key=lambda x: int(x))

            filtered_sids: set[str] = set()
            for sid in all_sids:
                vals = [students_skills[fio].get(sid, 0) for fio in students_skills]
                has_nonzero = any(v > 0 for v in vals)
                all_zero = all(v == 0 for v in vals)
                all_full = all(v == 1.0 for v in vals)
                if has_nonzero and not all_full:
                    filtered_sids.add(sid)
                elif show_zero.value and all_zero:
                    filtered_sids.add(sid)
                elif show_full.value and all_full:
                    filtered_sids.add(sid)

            final_sids = sorted(filtered_sids, key=lambda x: int(x))
            fio_list = sorted(students_skills.keys())

            if not final_sids or not fio_list:
                chart_area.content = ui.placeholder("Нет навыков для отображения.")
                page.update()
                return

            try:
                b64 = _render_heatmap_png(fio_list, final_sids, students_skills, skill_info)
                chart_area.content = ft.Image(
                    src="data:image/png;base64," + b64, fit=ft.BoxFit.CONTAIN,
                )
            except Exception as exc:
                chart_area.content = ui.placeholder(f"Ошибка отрисовки: {exc}")
            page.update()

        load_btn = ui.primary_button("Загрузить", _load)
        return ft.Column([
            ft.Row(
                [class_dd, show_zero, show_full, ft.Container(expand=True), load_btn],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Column([chart_area], scroll=ft.ScrollMode.AUTO, expand=True),
        ], spacing=8, expand=True)

    # ---- Tab 2: Rating ----
    def _build_rating_tab() -> ft.Control:
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        classes = _get_available_classes(db_path, state.filepath, d_from, d_to)
        class_dd = ui.dropdown(
            "Класс", width=140,
            value=classes[0] if classes else None,
            options=[ui.option(x) for x in classes],
        )
        chart_area = ft.Container(expand=True)

        def _load(_e: ft.ControlEvent | None = None) -> None:
            kl = class_dd.value or ""
            if not kl:
                return
            all_students = _get_all_students_tests(db_path, state.filepath, d_from, d_to)
            current_students = _get_current_students(db_path)
            class_students: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
            for (c, l, f), tests in all_students.items():
                if c != kl or (c, l, f) not in current_students:
                    continue
                if any(d_from <= t["date"] <= d_to for t in tests):
                    class_students[(c, l, f)] = tests
            if not class_students:
                chart_area.content = ui.placeholder("Нет данных за выбранный период.")
                page.update()
                return

            skill_values: dict[str, list[float]] = {}
            for tests in class_students.values():
                sk = _calculate_student_skills(tests, db_path)
                for sid, val in sk.items():
                    skill_values.setdefault(sid, []).append(val)

            skill_avgs = [
                (sid, sum(vals) / len(vals))
                for sid, vals in skill_values.items()
            ]
            skill_avgs.sort(key=lambda x: x[1])

            try:
                b64 = _render_rating_png(skill_avgs, _get_skill_names(db_path), kl)
                chart_area.content = ft.Image(src="data:image/png;base64," + b64, fit=ft.BoxFit.CONTAIN)
            except Exception as exc:
                chart_area.content = ui.placeholder(f"Ошибка отрисовки: {exc}")
            page.update()

        load_btn = ui.primary_button("Построить рейтинг", _load)
        return ft.Column([
            ft.Row([class_dd, load_btn], spacing=8,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Column([chart_area], scroll=ft.ScrollMode.AUTO, expand=True),
        ], spacing=8, expand=True)

    # ---- Tab 3: Progress ----
    def _build_progress_tab() -> ft.Control:
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        classes = _get_available_classes(db_path, state.filepath, d_from, d_to)
        class_dd = ui.dropdown(
            "Класс", width=140,
            value=classes[0] if classes else None,
            options=[ui.option(x) for x in classes],
        )
        chart_area = ft.Container(expand=True)

        def _load(_e: ft.ControlEvent | None = None) -> None:
            kl = class_dd.value or ""
            if not kl:
                return
            all_students = _get_all_students_tests(db_path, state.filepath, d_from, d_to)
            current_students = _get_current_students(db_path)
            class_students: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
            for (c, l, f), tests in all_students.items():
                if c != kl or (c, l, f) not in current_students:
                    continue
                if any(d_from <= t["date"] <= d_to for t in tests):
                    class_students[(c, l, f)] = tests
            total_students = len(class_students)
            if total_students == 0:
                chart_area.content = ui.placeholder("Нет данных за выбранный период.")
                page.update()
                return

            skill_counts: dict[str, int] = {}
            for tests in class_students.values():
                sk = _calculate_student_skills(tests, db_path)
                for sid, val in sk.items():
                    if val > 0.6:
                        skill_counts[sid] = skill_counts.get(sid, 0) + 1

            sorted_skills = sorted(skill_counts.items(), key=lambda x: x[1], reverse=True)
            try:
                b64 = _render_progress_png(
                    sorted_skills, _get_skill_names(db_path), kl, total_students,
                )
                chart_area.content = ft.Image(src="data:image/png;base64," + b64, fit=ft.BoxFit.CONTAIN)
            except Exception as exc:
                chart_area.content = ui.placeholder(f"Ошибка отрисовки: {exc}")
            page.update()

        load_btn = ui.primary_button("Построить", _load)
        return ft.Column([
            ft.Row([class_dd, load_btn], spacing=8,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Column([chart_area], scroll=ft.ScrollMode.AUTO, expand=True),
        ], spacing=8, expand=True)

    # ---- Tab 4: Compare ----
    def _build_compare_tab() -> ft.Control:
        d_from = (date_from_tf.value or "").strip()
        d_to = (date_to_tf.value or "").strip()
        classes = _get_available_classes(db_path, state.filepath, d_from, d_to)
        class_dd = ui.dropdown(
            "Класс", width=140,
            value=classes[0] if classes else None,
            options=[ui.option(x) for x in classes],
        )
        student1_dd = ui.dropdown("Ученик 1", width=260)
        student2_dd = ui.dropdown("Ученик 2", width=260)
        chart_area = ft.Container(expand=True)

        def _update_students(_e: ft.ControlEvent | None = None) -> None:
            kl = class_dd.value or ""
            all_students = _get_all_students_tests(db_path, state.filepath, d_from, d_to)
            current = _get_current_students(db_path)
            names: list[str] = []
            for (c, l, f), tests in all_students.items():
                if c != kl or (c, l, f) not in current:
                    continue
                if any(d_from <= t["date"] <= d_to for t in tests):
                    names.append(f"{l} {f}")
            names = sorted(set(names))
            student1_dd.options = [ui.option(x) for x in names]
            student2_dd.options = [ui.option(x) for x in names]
            student1_dd.value = names[0] if names else None
            student2_dd.value = names[1] if len(names) > 1 else None
            page.update()

        class_dd.on_select = _update_students
        if classes:
            _update_students()

        def _compare(_e: ft.ControlEvent | None = None) -> None:
            kl = class_dd.value or ""
            s1 = student1_dd.value or ""
            s2 = student2_dd.value or ""
            if not s1 or not s2:
                show_snackbar(page, "Выберите двух учеников.", bgcolor=Theme.WARNING)
                return
            all_students = _get_all_students_tests(db_path, state.filepath, d_from, d_to)
            current = _get_current_students(db_path)
            sk1: dict[str, float] = {}
            sk2: dict[str, float] = {}
            for (c, l, f), tests in all_students.items():
                if c != kl or (c, l, f) not in current:
                    continue
                fio = f"{l} {f}"
                tests_in = [t for t in tests if d_from <= t["date"] <= d_to]
                if fio == s1:
                    sk1 = _calculate_student_skills(tests_in, db_path)
                elif fio == s2:
                    sk2 = _calculate_student_skills(tests_in, db_path)

            try:
                b64 = _render_compare_png(sk1, sk2, _get_skill_names(db_path), s1, s2)
                chart_area.content = ft.Image(src="data:image/png;base64," + b64, fit=ft.BoxFit.CONTAIN)
            except Exception as exc:
                chart_area.content = ui.placeholder(f"Ошибка отрисовки: {exc}")
            page.update()

        cmp_btn = ui.primary_button("Сравнить", _compare)
        return ft.Column([
            ft.Row([class_dd, student1_dd, student2_dd, cmp_btn],
                   spacing=8, wrap=True,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Column([chart_area], scroll=ft.ScrollMode.AUTO, expand=True),
        ], spacing=8, expand=True)

    # ---- Tabs ----
    tab_builders = {
        "heatmap": ("Тепловая карта", _build_heatmap_tab),
        "rating": ("Рейтинг проблемных", _build_rating_tab),
        "progress": ("Прогресс освоения", _build_progress_tab),
        "compare": ("Сравнение учеников", _build_compare_tab),
    }
    tab_buttons: dict[str, ft.Container] = {}

    def _switch_tab(key: str) -> None:
        current_tab["key"] = key
        for k, btn_container in tab_buttons.items():
            is_active = k == key
            btn_container.bgcolor = Theme.PRIMARY if is_active else Theme.BG_HOVER
            txt = btn_container.content
            if isinstance(txt, ft.Text):
                txt.color = Theme.TEXT_ON_PRIMARY if is_active else Theme.TEXT_PRIMARY
        _, builder = tab_builders[key]
        tab_content.content = builder()
        page.update()

    tab_row_controls: list[ft.Control] = []
    for key, (label, _) in tab_builders.items():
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
        tab_row_controls.append(btn)

    def _on_date_change(_e: ft.ControlEvent | None = None) -> None:
        _switch_tab(current_tab["key"])

    date_from_tf.on_change = _on_date_change
    date_to_tf.on_change = _on_date_change

    tab_content.content = _build_heatmap_tab()

    return ui.panel_shell(
        "Аналитика навыков",
        "Тепловая карта, рейтинг, прогресс, сравнение",
        icon=icons.QUERY_STATS,
        body=ft.Column([
            ft.Row(
                [date_from_tf, date_to_tf],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                wrap=True,
            ),
            ft.Row(tab_row_controls, spacing=6, wrap=True),
            ft.Divider(height=1, color=Theme.DIVIDER),
            tab_content,
        ], spacing=8, expand=True),
    )
