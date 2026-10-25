import os
import json
import sqlite3
from datetime import datetime, timedelta
from collections import Counter

import numpy as np

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QSizePolicy
from PySide6.QtCore import Qt

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.subject_profile import current_profile
from app.core.tasks_repository import count_tasks
from app.core.utils import Utils
from app.ui_qt.design.charts import (
    ChartCard,
    polish_axes,
    show_empty,
    truncate_label,
)
from app.ui_qt.design.flow import ResponsiveGrid
from app.ui_qt.design.widgets import KpiCard
from app.ui_qt.theme import Theme

from app.stats.data.main_charts import load_chart_records


class _ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, fig):
        super().__init__(fig)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: transparent;")


def _create_canvas():
    fig = Figure(figsize=(5.0, 3.0), dpi=100, layout="constrained")
    return fig, _ChartCanvas(fig)


class _ChartData:
    def collect(self):
        self.stats_db = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        # Период из настроек — единственный фильтр по датам. Учебный год
        # больше не сужает выборку, иначе данные внутри периода могли бы
        # пропадать из-за несовпадения поля academic_year.
        self.academic_year = ""
        self.today = datetime.now().date()

        fs, fe = None, None
        if _state.GRAPH_START_DATE:
            try: fs = datetime.strptime(_state.GRAPH_START_DATE, "%Y-%m-%d").date()
            except: pass
        if _state.GRAPH_END_DATE:
            try: fe = datetime.strptime(_state.GRAPH_END_DATE, "%Y-%m-%d").date()
            except: pass
        self.filter_start, self.filter_end = fs, fe

        if fs and fe:
            mid = fs + (fe - fs) / 2
            self.period_60 = fs
            self.period_30 = mid
        else:
            self.period_60 = self.today - timedelta(days=60)
            self.period_30 = self.today - timedelta(days=30)

        self._active_student_ids = self._gather_active_ids()

        self.sol_left, self.pct_left, self.pct_right = [], [], []
        self.students = []
        self.class_names, self.class_avgs = [], []
        self.class_test_names, self.class_test_counts = [], []
        self.skill_names, self.skill_values = [], []
        self.dyn_dates, self.dyn_counts = [], []
        self.theory_names, self.theory_counts = [], []

        self._solutions()
        self._students()
        self._class_averages()
        self._class_skills()
        self._dynamics()
        self._top_bar_stats()

    def _gather_active_ids(self):
        if not self.stats_db or not os.path.exists(self.stats_db):
            return set()
        active_names = set()
        try:
            for record in load_chart_records(self.stats_db):
                if self.filter_start or self.filter_end:
                    if not record.in_period(self.filter_start, self.filter_end):
                        continue
                if record.fio_full:
                    active_names.add(record.fio_full)
        except: pass
        if not active_names:
            return set()
        ids = set()
        try:
            conn = sqlite3.connect(self.stats_db)
            for s in read_students_from_db(self.stats_db, academic_year=self.academic_year or None):
                full = f"{s['lname']} {s['fname']} {s['och']}".strip()
                if full in active_names:
                    ids.add(int(s["id"]))
            conn.close()
        except: pass
        return ids

    def _gather_solutions(self, date_from, date_to):
        if not self.stats_db or not os.path.exists(self.stats_db):
            count = current_profile().task_count
            return list(range(1, count + 1)), [0] * count
        records = []
        try:
            records = [
                record
                for record in load_chart_records(self.stats_db)
                if not (date_from or date_to) or record.in_period(date_from, date_to)
            ]
        except Exception:
            pass
        num_tasks = max(
            (len(record.scores) for record in records),
            default=current_profile().task_count,
        )
        solved, total = [0] * num_tasks, [0] * num_tasks
        for record in records:
            for i, value in enumerate(record.scores):
                if i >= num_tasks or value is None:
                    continue
                total[i] += 1
                if value == 1:
                    solved[i] += 1
        return (
            list(range(1, num_tasks + 1)),
            [round(s / t * 100, 1) if t else 0 for s, t in zip(solved, total)],
        )

    def _solutions(self):
        self.sol_left, self.pct_left = self._gather_solutions(self.period_60, self.period_30)
        _, self.pct_right = self._gather_solutions(self.period_30, self.today)

    def _students(self):
        students = []
        if not self.stats_db: return
        try:
            tc = Counter()
            for record in load_chart_records(self.stats_db):
                if self.filter_start or self.filter_end:
                    if not record.in_period(self.filter_start, self.filter_end):
                        continue
                if not record.fio_full: continue
                tc[record.fio_full] += 1
            for s in read_students_from_db(self.stats_db, academic_year=self.academic_year or None):
                sid = int(s["id"])
                if (self.filter_start or self.filter_end) and sid not in self._active_student_ids:
                    continue
                key = f"{s['lname']} {s['fname']}".strip()
                students.append({
                    "name": key, "class": s["klass"],
                    "avg": float(s["avg"]), "count": tc.get(f"{s['lname']} {s['fname']} {s['och']}".strip(), 0),
                    "level": int(s["level"]),
                })
            if students:
                ml = max(s["level"] for s in students) or 1
                mc = max(s["count"] for s in students) or 1
                ma = max(s["avg"] for s in students) or 5.0
                for s in students:
                    s["score"] = (s["level"]/ml)*0.5 + (s["count"]/mc)*0.25 + (s["avg"]/ma)*0.25
                students.sort(key=lambda x: x["score"], reverse=True)
        except: pass
        self.students = students

    def _class_averages(self):
        if not self.stats_db: return
        try:
            from collections import defaultdict
            class_scores = defaultdict(list)
            conn = sqlite3.connect(self.stats_db)
            cur = conn.cursor()
            if self.academic_year:
                cur.execute(
                    "SELECT id, COALESCE(klass, ''), COALESCE(avg, 0.0) FROM students WHERE klass IS NOT NULL AND TRIM(klass) <> '' AND academic_year = ?",
                    (self.academic_year,),
                )
            else:
                cur.execute("SELECT id, COALESCE(klass, ''), COALESCE(avg, 0.0) FROM students WHERE klass IS NOT NULL AND TRIM(klass) <> ''")
            for sid, klass, avg in cur.fetchall():
                if (self.filter_start or self.filter_end) and int(sid) not in self._active_student_ids:
                    continue
                class_scores[klass].append(float(avg))
            conn.close()
            if class_scores:
                avgs = {cls: round(sum(s)/len(s), 2) for cls, s in class_scores.items()}
                keys = sorted(avgs.keys())
                self.class_names = keys
                self.class_avgs = [avgs[k] for k in keys]
        except: pass
        try:
            tc = Utils.collect_class_test_counts(
                self.stats_db, self.filter_start, self.filter_end, academic_year=self.academic_year or None
            )
            if tc:
                pairs = sorted(tc.items())
                self.class_test_names = [x[0] for x in pairs]
                self.class_test_counts = [x[1] for x in pairs]
        except: pass

    def _class_skills(self):
        if not self.stats_db: return
        try:
            cs = {}
            as_ = {}
            for s in read_students_from_db(self.stats_db, academic_year=self.academic_year or None):
                sid = int(s["id"])
                if (self.filter_start or self.filter_end) and sid not in self._active_student_ids:
                    continue
                cn = s["klass"]
                if cn: as_.setdefault(cn, []).append(sid)
            conn = sqlite3.connect(self.stats_db)
            cur = conn.cursor()
            for cn, ids in as_.items():
                tp, cc = 0, 0
                for sid in ids:
                    cur.execute("SELECT skills FROM students WHERE id=?", (sid,))
                    r = cur.fetchone()
                    if r and r[0]:
                        try:
                            sd = json.loads(r[0])
                            act = {k: v for k, v in sd.items() if v > 0}
                            if act:
                                tp += sum(act.values())/len(act)*100
                                cc += 1
                        except: pass
                cs[cn] = tp/cc if cc else 0
            conn.close()
            if cs:
                pairs = sorted(cs.items())
                self.skill_names = [x[0] for x in pairs]
                self.skill_values = [x[1] for x in pairs]
        except: pass

    def _dynamics(self):
        if not self.stats_db: return
        try:
            daily = {}
            theory = {}
            dyn_start = self.filter_start or (self.today - timedelta(days=29))
            dyn_end = self.filter_end or self.today
            for record in load_chart_records(self.stats_db):
                if (
                    record.record_date is not None
                    and dyn_start <= record.record_date <= dyn_end
                ):
                    ds = record.record_date.strftime("%d.%m")
                    daily[ds] = daily.get(ds, 0) + 1
                    if record.klass:
                        theory[record.klass] = theory.get(record.klass, 0) + record.theory_total
            total_days = (dyn_end - dyn_start).days + 1
            step = max(1, total_days // 10)
            dates, cnts = [], []
            for i in range(0, total_days, step):
                d = dyn_start + timedelta(days=i)
                dates.append(d.strftime("%d.%m"))
                cnts.append(daily.get(d.strftime("%d.%m"), 0))
            self.dyn_dates, self.dyn_counts = dates, cnts
            if theory:
                pairs = sorted(theory.items())
                self.theory_names = [x[0] for x in pairs]
                self.theory_counts = [x[1] for x in pairs]
        except: pass

    def _top_bar_stats(self):
        self.total_tasks = 0
        self.top_student = "Нет данных"
        self.top_tests = 0
        self.total_tests = 0
        try:
            self.total_tasks = max(0, count_tasks(_state.filepath))
        except: pass
        if not self.stats_db: return
        try:
            counts = {}
            total_all = 0
            for record in load_chart_records(self.stats_db):
                total_all += 1
                if self.filter_start or self.filter_end:
                    if not record.in_period(self.filter_start, self.filter_end):
                        continue
                if record.fio_full:
                    counts[record.fio_full] = counts.get(record.fio_full, 0) + 1
            if counts:
                top = max(counts.items(), key=lambda x: x[1])
                self.top_student, self.top_tests = top
            self.total_tests = total_all
        except: pass


class KpiRow(QWidget):
    """Четыре ключевых показателя над графиками."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.cards = {
            "tasks": KpiCard(
                "Заданий в тренажёре", "0", "доступно для решения",
                "fa5s.tasks", Theme.PRIMARY,
            ),
            "tests": KpiCard(
                "Тестов пройдено", "0", "в базе данных",
                "fa5s.check-circle", Theme.SUCCESS,
            ),
            "students": KpiCard(
                "Учеников", "0", "за выбранный период",
                "fa5s.users", Theme.INFO,
            ),
            "avg": KpiCard(
                "Средний балл", "0.00", "по выбранным ученикам",
                "fa5s.star", Theme.WARNING,
            ),
        }
        for card in self.cards.values():
            layout.addWidget(card, 1)

    def update_data(self, data) -> None:
        students = getattr(data, "students", [])
        average = sum(s["avg"] for s in students) / len(students) if students else 0.0
        self.cards["tasks"].set_value(str(getattr(data, "total_tasks", 0)))
        self.cards["tests"].set_value(str(getattr(data, "total_tests", 0)))
        self.cards["students"].set_value(str(len(students)))
        self.cards["avg"].set_value(f"{average:.2f}")


class ChartPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        self.data = _ChartData()
        self.data.collect()
        self._setup_ui()

    def refresh(self):
        self.data = _ChartData()
        self.data.collect()
        if not hasattr(self, "grid"):
            self._setup_ui()
            return
        self.kpi_row.update_data(self.data)
        self.grid.clear()
        self._rebuild_cards()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(12)

        self.kpi_row = KpiRow()
        self.kpi_row.update_data(self.data)
        root.addWidget(self.kpi_row)

        self.grid = ResponsiveGrid(min_column_width=320, spacing=16, max_columns=3)
        root.addWidget(self.grid, 1)
        self._rebuild_cards()

    def _rebuild_cards(self):
        for card in (
            self._build_solutions(),
            self._build_top_rating(),
            self._build_class_averages(),
            self._build_skills(),
            self._build_top_avg(),
            self._build_dynamics(),
        ):
            self.grid.addWidget(card)

    def _card(self, title, icon):
        card = ChartCard(title, icon)
        card.setMinimumHeight(250)
        fig, canvas = _create_canvas()
        card.addWidget(canvas, 1)
        return card, fig, canvas

    # ------------------------------------------------------------------ #
    def _build_solutions(self):
        d = self.data
        card, fig, _ = self._card("Решаемость заданий", "fa5s.chart-bar")
        ax = fig.add_subplot(111)
        if not d.sol_left or (not any(d.pct_left) and not any(d.pct_right)):
            show_empty(ax, "Нет данных за выбранный период")
            return card

        x = np.arange(len(d.sol_left))
        width = 0.38
        label_left = f"{d.period_60.strftime('%d.%m')}–{d.period_30.strftime('%d.%m')}"
        label_right = f"{d.period_30.strftime('%d.%m')}–{d.today.strftime('%d.%m')}"
        ax.bar(
            x - width / 2, d.pct_left, width,
            color=Theme.CHART_PERIOD_LEFT, edgecolor="none", label=label_left,
        )
        ax.bar(
            x + width / 2, d.pct_right, width,
            color=Theme.CHART_PERIOD_RIGHT, edgecolor="none", label=label_right,
        )
        step = max(1, (len(x) + 9) // 10)
        ax.set_xticks(x[::step])
        ax.set_xticklabels([str(v) for v in d.sol_left[::step]], fontsize=8)
        ax.set_ylim(0, 105)
        ax.set_ylabel("Решаемость, %", fontsize=9)
        ax.legend(fontsize=8, loc="upper right", frameon=False, ncol=2)
        polish_axes(ax)
        return card

    def _build_top_rating(self):
        d = self.data
        card, fig, _ = self._card("Топ учеников (рейтинг)", "fa5s.trophy")
        ax = fig.add_subplot(111)
        students = d.students[:5]
        if not students:
            show_empty(ax, "Нет данных об учениках")
            return card

        ordered = list(reversed(students))
        names = [truncate_label(s["name"], 18) for s in ordered]
        scores = [s["score"] for s in ordered]
        colors = [
            Theme.CHART_LEADERS[(len(ordered) - 1 - i) % len(Theme.CHART_LEADERS)]
            for i in range(len(ordered))
        ]
        bars = ax.barh(range(len(ordered)), scores, color=colors, height=0.6)
        ax.set_yticks(range(len(ordered)))
        ax.set_yticklabels(names, fontsize=8)
        top = max(scores) if scores else 0
        ax.set_xlim(0, top * 1.9 if top else 1)
        for bar, student in zip(bars, ordered):
            ax.text(
                bar.get_width() + (top * 0.02 if top else 0.01),
                bar.get_y() + bar.get_height() / 2,
                f"{student['score']:.2f} · ур.{student['level']} · {student['count']} тест.",
                va="center", fontsize=8, color=Theme.TEXT_SECONDARY,
            )
        polish_axes(ax, grid_axis="x")
        ax.tick_params(axis="x", labelbottom=False)
        ax.spines["bottom"].set_visible(False)
        return card

    def _build_class_averages(self):
        d = self.data
        card, fig, _ = self._card("Аналитика по классам", "fa5s.layer-group")
        has_avg = bool(d.class_names)
        has_tests = bool(d.class_test_names)

        if not has_avg and not has_tests:
            show_empty(fig.add_subplot(111), "Нет данных по классам")
            return card

        axes = fig.subplots(2, 1) if has_avg and has_tests else [fig.add_subplot(111)]
        index = 0

        if has_avg:
            ax = axes[index]
            index += 1
            x = range(len(d.class_avgs))
            ax.plot(
                x, d.class_avgs, color=Theme.CHART_LINE_CLASS_AVG,
                linewidth=2.2, marker="o", markersize=5,
                markerfacecolor="white", markeredgecolor=Theme.CHART_LINE_CLASS_AVG,
                markeredgewidth=1.6,
            )
            ax.fill_between(x, d.class_avgs, alpha=0.12, color=Theme.CHART_LINE_CLASS_AVG)
            for i, value in enumerate(d.class_avgs):
                ax.text(
                    i, value + 0.08, f"{value:.2f}",
                    ha="center", va="bottom", fontsize=8, color=Theme.TEXT_SECONDARY,
                )
            ax.set_xticks(list(x))
            ax.set_xticklabels(d.class_names, fontsize=8)
            ax.set_ylabel("Ср. балл", fontsize=9)
            ax.set_ylim(0, max(d.class_avgs) * 1.28 or 1)
            ax.set_title("Средний балл", fontsize=9, loc="left", color=Theme.TEXT_SECONDARY)
            polish_axes(ax)

        if has_tests:
            ax = axes[index]
            x = range(len(d.class_test_counts))
            ax.plot(
                x, d.class_test_counts, color=Theme.CHART_LINE_CLASS_TESTS,
                linewidth=2.2, marker="o", markersize=5,
                markerfacecolor="white", markeredgecolor=Theme.CHART_LINE_CLASS_TESTS,
                markeredgewidth=1.6,
            )
            ax.fill_between(x, d.class_test_counts, alpha=0.12, color=Theme.CHART_LINE_CLASS_TESTS)
            top = max(d.class_test_counts) or 1
            for i, value in enumerate(d.class_test_counts):
                ax.text(
                    i, value + top * 0.06, str(value),
                    ha="center", va="bottom", fontsize=8, color=Theme.TEXT_SECONDARY,
                )
            ax.set_xticks(list(x))
            ax.set_xticklabels(d.class_test_names, fontsize=8)
            ax.set_ylabel("Тесты", fontsize=9)
            ax.set_ylim(0, top * 1.3)
            ax.set_title("Количество тестов", fontsize=9, loc="left", color=Theme.TEXT_SECONDARY)
            polish_axes(ax)
        return card

    def _build_skills(self):
        d = self.data
        card, fig, _ = self._card("Навыки (успеваемость)", "fa5s.chart-pie")
        ax = fig.add_subplot(111)
        if not d.skill_names:
            show_empty(ax, "Нет данных о навыках")
            return card

        positions = list(range(len(d.skill_names)))
        colors = [Theme.CHART_SKILLS[i % len(Theme.CHART_SKILLS)] for i in positions]
        bars = ax.bar(positions, d.skill_values, color=colors, edgecolor="none", width=0.58)
        for bar, value in zip(bars, d.skill_values):
            ax.text(
                bar.get_x() + bar.get_width() / 2, bar.get_height() + 2,
                f"{value:.0f}%", ha="center", va="bottom",
                fontsize=8, color=Theme.TEXT_SECONDARY,
            )
        ax.set_xticks(positions)
        ax.set_xticklabels(
            [truncate_label(name, 12) for name in d.skill_names],
            fontsize=8,
            rotation=25 if len(positions) > 4 else 0,
            ha="right" if len(positions) > 4 else "center",
        )
        ax.set_ylim(0, 110)
        ax.set_ylabel("Прогресс, %", fontsize=9)
        polish_axes(ax)
        return card

    def _build_top_avg(self):
        d = self.data
        card, fig, _ = self._card("Топ учеников (ср. балл)", "fa5s.star")
        ax = fig.add_subplot(111)
        students = sorted(d.students, key=lambda x: x["avg"], reverse=True)[:5]
        if not students:
            show_empty(ax, "Нет данных об учениках")
            return card

        ordered = list(reversed(students))
        names = [truncate_label(s["name"], 18) for s in ordered]
        values = [s["avg"] for s in ordered]
        colors = [
            Theme.CHART_AVG_COLORS[(len(ordered) - 1 - i) % len(Theme.CHART_AVG_COLORS)]
            for i in range(len(ordered))
        ]
        bars = ax.barh(range(len(ordered)), values, color=colors, height=0.6)
        ax.set_yticks(range(len(ordered)))
        ax.set_yticklabels(names, fontsize=8)
        top = max(values) if values else 5
        ax.set_xlim(0, top * 1.35)
        for bar, student in zip(bars, ordered):
            ax.text(
                bar.get_width() + top * 0.02,
                bar.get_y() + bar.get_height() / 2,
                f"{student['avg']:.2f} · {student['count']} тест.",
                va="center", fontsize=8, color=Theme.TEXT_SECONDARY,
            )
        polish_axes(ax, grid_axis="x")
        ax.tick_params(axis="x", labelbottom=False)
        ax.spines["bottom"].set_visible(False)
        return card

    def _build_dynamics(self):
        d = self.data
        card, fig, _ = self._card("Динамика активности", "fa5s.chart-line")
        has_dyn = any(c > 0 for c in d.dyn_counts)
        has_theory = bool(d.theory_names)

        if not has_dyn and not has_theory:
            show_empty(fig.add_subplot(111), "Нет активности за выбранный период")
            return card

        axes = fig.subplots(2, 1) if has_dyn and has_theory else [fig.add_subplot(111)]
        index = 0

        if has_dyn:
            ax = axes[index]
            index += 1
            x = range(len(d.dyn_counts))
            ax.plot(
                x, d.dyn_counts, color=Theme.CHART_LINE_DYN_TESTS,
                linewidth=2.2, marker="o", markersize=4,
                markerfacecolor="white", markeredgecolor=Theme.CHART_LINE_DYN_TESTS,
                markeredgewidth=1.4,
            )
            ax.fill_between(x, d.dyn_counts, alpha=0.16, color=Theme.CHART_LINE_DYN_TESTS)
            top = max(d.dyn_counts) or 1
            for i, value in enumerate(d.dyn_counts):
                if value > 0:
                    ax.text(
                        i, value + top * 0.06, str(value),
                        ha="center", va="bottom", fontsize=7, color=Theme.TEXT_SECONDARY,
                    )
            ax.set_xticks(list(x))
            ax.set_xticklabels(d.dyn_dates, fontsize=7)
            ax.set_ylabel("Тесты", fontsize=9)
            ax.set_ylim(0, top * 1.3)
            ax.set_title("Тесты по дням", fontsize=9, loc="left", color=Theme.TEXT_SECONDARY)
            polish_axes(ax)

        if has_theory:
            ax = axes[index]
            x = range(len(d.theory_counts))
            ax.plot(
                x, d.theory_counts, color=Theme.CHART_LINE_DYN_THEORY,
                linewidth=2.2, marker="s", markersize=4,
                markerfacecolor="white", markeredgecolor=Theme.CHART_LINE_DYN_THEORY,
                markeredgewidth=1.4,
            )
            ax.fill_between(x, d.theory_counts, alpha=0.16, color=Theme.CHART_LINE_DYN_THEORY)
            top = max(d.theory_counts) or 1
            for i, value in enumerate(d.theory_counts):
                if value > 0:
                    ax.text(
                        i, value + top * 0.06, str(value),
                        ha="center", va="bottom", fontsize=7, color=Theme.TEXT_SECONDARY,
                    )
            ax.set_xticks(list(x))
            ax.set_xticklabels(d.theory_names, fontsize=8)
            ax.set_ylabel("Теория", fontsize=9)
            ax.set_ylim(0, top * 1.3)
            ax.set_title("Использование теории", fontsize=9, loc="left", color=Theme.TEXT_SECONDARY)
            polish_axes(ax)
        return card
