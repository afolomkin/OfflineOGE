import os
import json
import sqlite3
from datetime import datetime, timedelta
from collections import Counter

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QLabel, QGraphicsDropShadowEffect, QSizePolicy
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from app import _state
from app.core import test_history_repo
from app.core.data_manager import read_students_from_db
from app.core.tasks_repository import count_tasks
from app.core import settings_repo
from app.core.utils import Utils
from app.ui_qt.theme import Theme

import qtawesome as qta


plt.rcParams.update({
    'font.family': 'sans-serif',
    'font.sans-serif': ['Segoe UI', 'Arial'],
    'font.size': 9,
    'axes.edgecolor': Theme.TEXT_MUTED,
    'axes.labelcolor': Theme.TEXT_SECONDARY,
    'xtick.color': Theme.TEXT_SECONDARY,
    'ytick.color': Theme.TEXT_SECONDARY,
    'grid.color': Theme.DIVIDER,
    'grid.linewidth': 0.8,
    'figure.facecolor': Theme.BG_PANEL,
    'axes.facecolor': Theme.BG_PANEL,
    'text.color': Theme.TEXT_PRIMARY
})


def _shadow(widget):
    s = QGraphicsDropShadowEffect()
    s.setBlurRadius(Theme.CARD_SHADOW_BLUR)
    s.setOffset(0, 3)
    s.setColor(QColor(Theme.CARD_SHADOW_COLOR))
    widget.setGraphicsEffect(s)


class _ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, fig):
        super().__init__(fig)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: transparent;")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.figure.subplots_adjust(left=0.08, right=0.96, top=0.88, bottom=0.15)
        self.draw()
        specs = getattr(self, "_vertical_label_specs", None)
        if specs:
            _apply_vertical_label_fit(self, *specs)


def _create_canvas(figsize=(5.0, 3.2)):
    fig = Figure(figsize=figsize, dpi=100)
    fig.subplots_adjust(left=0.08, right=0.96, top=0.88, bottom=0.15)
    canvas = _ChartCanvas(fig)
    return fig, canvas


def _add_grid(ax):
    ax.grid(True, axis='y', alpha=0.7, linewidth=0.8, color=Theme.DIVIDER)
    ax.set_axisbelow(True)


def _style_ax(ax):
    ax.tick_params(labelsize=8, length=0, pad=6)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_visible(False)
    ax.spines['bottom'].set_color(Theme.TEXT_MUTED)
    ax.spines['bottom'].set_linewidth(1.2)


def _apply_vertical_label_fit(canvas, texts, bars, min_size=5.0, padding=6.0):
    """Подбирает размер шрифта вертикальных подписей под высоту столбцов."""
    if not texts:
        return
    try:
        for text in texts:
            if not hasattr(text, "_base_fontsize"):
                text._base_fontsize = float(text.get_fontsize())
            text.set_fontsize(text._base_fontsize)
        canvas.draw()
        renderer = canvas.get_renderer()
        for text, bar in zip(texts, bars):
            text_box = text.get_window_extent(renderer=renderer)
            bar_box = bar.get_window_extent(renderer=renderer)
            available_h = max(1.0, bar_box.height - padding)
            available_w = max(1.0, bar_box.width - padding)
            scale = min(
                1.0,
                available_h / max(text_box.height, 1.0),
                available_w / max(text_box.width, 1.0),
            )
            if scale < 1.0:
                base = float(text._base_fontsize)
                text.set_fontsize(max(min_size, base * scale))
        canvas.draw()
    except Exception:
        # Подписи не критичны для отчёта: при ошибке оставляем исходный шрифт.
        pass


def _fit_vertical_bar_labels(texts, bars, canvas, min_size=5.0, padding=6.0):
    """Запоминает подписи столбцов и подгоняет их шрифт при изменении размера."""
    if not texts:
        return
    specs = (texts, bars, min_size, padding)
    canvas._vertical_label_specs = specs
    _apply_vertical_label_fit(canvas, *specs)


def _add_bar_gradient(bars, ax, strength=0.35):
    n = 25
    for bar in bars:
        x = bar.get_x()
        w = bar.get_width()
        y = bar.get_y()
        h = bar.get_height()
        if h <= 0:
            continue
        for i in range(n):
            y0 = y + h * i / n
            y1 = y + h * (i + 1) / n
            t = i / n
            a = strength * t
            if a > 0.001:
                ax.fill_between([x, x + w], y0, y1, color='white', alpha=a, zorder=3, edgecolor='none')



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
            for line in test_history_repo.iter_legacy_lines(self.stats_db, academic_year=self.academic_year or None):
                parts = line.strip().split("|")
                if len(parts) > 6 and not parts[0].startswith("#"):
                    if self.filter_start or self.filter_end:
                        try:
                            d = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                            if self.filter_start and d < self.filter_start: continue
                            if self.filter_end and d > self.filter_end: continue
                        except: continue
                    name = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}".strip()
                    if name:
                        active_names.add(name)
        except: pass
        if not active_names:
            return set()
        ids = set()
        try:
            import sqlite3
            conn = sqlite3.connect(self.stats_db)
            cur = conn.cursor()
            for s in read_students_from_db(self.stats_db, academic_year=self.academic_year or None):
                full = f"{s['lname']} {s['fname']} {s['och']}".strip()
                if full in active_names:
                    ids.add(int(s["id"]))
            conn.close()
        except: pass
        return ids

    def _gather_solutions(self, date_from, date_to):
        solved, total = [0]*10, [0]*10
        if not self.stats_db or not os.path.exists(self.stats_db):
            return list(range(1, 11)), [0]*10
        try:
            for line in test_history_repo.iter_legacy_lines(self.stats_db, academic_year=self.academic_year or None):
                parts = line.strip().split("|")
                if len(parts) > 37 and not parts[0].startswith("#"):
                    if date_from or date_to:
                        try:
                            d = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                            if date_from and d < date_from: continue
                            if date_to and d > date_to: continue
                        except: continue
                    for i, a in enumerate(parts[27:37]):
                        if a.strip(): total[i] += 1
                        if a == "1": solved[i] += 1
        except: pass
        return list(range(1, 11)), [round(s/t*100, 1) if t else 0 for s, t in zip(solved, total)]

    def _solutions(self):
        self.sol_left, self.pct_left = self._gather_solutions(self.period_60, self.period_30)
        _, self.pct_right = self._gather_solutions(self.period_30, self.today)

    def _students(self):
        students = []
        if not self.stats_db: return
        try:
            tc = Counter()
            for line in test_history_repo.iter_legacy_lines(self.stats_db, academic_year=self.academic_year or None):
                parts = line.strip().split("|")
                if len(parts) > 6 and not parts[0].startswith("#"):
                        if self.filter_start or self.filter_end:
                            try:
                                d = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                                if self.filter_start and d < self.filter_start: continue
                                if self.filter_end and d > self.filter_end: continue
                            except: continue
                        key = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}".strip()
                        if not key: continue
                        tc[key] += 1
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
            for line in test_history_repo.iter_legacy_lines(self.stats_db, academic_year=self.academic_year or None):
                parts = line.strip().split("|")
                if len(parts) > 50 and not parts[0].startswith("#"):
                    try:
                        d = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                        cn = parts[3].strip()
                        if dyn_start <= d <= dyn_end:
                            ds = d.strftime("%d.%m")
                            daily[ds] = daily.get(ds, 0) + 1
                            tc = int(parts[50].strip()) if parts[50].strip().isdigit() else 0
                            theory[cn] = theory.get(cn, 0) + tc
                    except: pass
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
            self.total_tasks = max(0, count_tasks(_state.filepath) - 1)
        except: pass
        if not self.stats_db: return
        try:
            counts = {}
            for line in test_history_repo.iter_legacy_lines(self.stats_db, academic_year=self.academic_year or None):
                s = line.strip()
                if s and not s.startswith("#"):
                    parts = s.split("|")
                    if len(parts) > 6:
                        if self.filter_start or self.filter_end:
                            try:
                                d = datetime.strptime(parts[2].strip(), "%Y-%m-%d").date()
                                if self.filter_start and d < self.filter_start: continue
                                if self.filter_end and d > self.filter_end: continue
                            except: continue
                        key = f"{parts[4].strip()} {parts[5].strip()} {parts[6].strip()}".strip()
                        if key: counts[key] = counts.get(key, 0) + 1
            if counts:
                top = max(counts.items(), key=lambda x: x[1])
                self.top_student, self.top_tests = top
        except: pass
        try:
            total_all = 0
            for line in test_history_repo.iter_legacy_lines(self.stats_db):
                s = line.strip()
                if s and not s.startswith("#"):
                    parts = s.split("|")
                    if len(parts) > 6:
                        total_all += 1
            self.total_tests = total_all
        except: pass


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
        layout = self.layout()
        if layout is None:
            self._setup_ui()
            return
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._rebuild_cards(layout)

    def _make_header(self, title: str, icon_name: str) -> QWidget:
        w = QWidget()
        w.setFixedHeight(32)
        w.setStyleSheet(f"background-color: transparent; border-bottom: 1px solid {Theme.BORDER};")
        l = QHBoxLayout(w)
        l.setContentsMargins(12, 0, 12, 0)
        l.setSpacing(6)

        try:
            icon = qta.icon(icon_name, color=Theme.PRIMARY)
            il = QLabel()
            il.setPixmap(icon.pixmap(14, 14))
            l.addWidget(il, alignment=Qt.AlignVCenter)
        except: pass

        lbl = QLabel(title)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(f"color: {Theme.TEXT_PRIMARY}; font-size: 12px; font-weight: 600; font-family: {Theme.FONT_FAMILY}; background: transparent;")
        l.addWidget(lbl, alignment=Qt.AlignCenter)
        return w

    def _card(self, title, icon) -> tuple[QFrame, QVBoxLayout, Figure, FigureCanvasQTAgg]:
        card = QFrame()
        card.setObjectName("chart-card")
        _shadow(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._make_header(title, icon))
        fig, canvas = _create_canvas()
        layout.addWidget(canvas)
        return card, layout, fig, canvas

    def _setup_ui(self):
        grid = QGridLayout(self)
        grid.setContentsMargins(20, 0, 20, 20)
        grid.setSpacing(16)
        self._rebuild_cards(grid)

    def _rebuild_cards(self, grid):
        cards = [
            self._build_solutions(),
            self._build_top_rating(),
            self._build_class_averages(),
            self._build_skills(),
            self._build_top_avg(),
            self._build_dynamics(),
        ]

        for i, card in enumerate(cards):
            r, c = i // 3, i % 3
            grid.addWidget(card, r, c)
            grid.setRowStretch(r, 1)
            grid.setColumnStretch(c, 1)

    def _build_solutions(self):
        d = self.data
        card, layout, fig, canvas = self._card("Решаемость заданий", "fa5s.chart-bar")
        ax = fig.add_subplot(111)
        _add_grid(ax)
        _style_ax(ax)

        x = np.arange(len(d.sol_left))
        w = 0.35
        l1 = f"{d.period_60.strftime('%d.%m')} - {d.period_30.strftime('%d.%m')}"
        l2 = f"{d.period_30.strftime('%d.%m')} - {d.today.strftime('%d.%m')}"

        b1 = ax.bar(x - w/2, d.pct_left, w, color=Theme.CHART_PERIOD_LEFT, edgecolor='none', label=l1)
        b2 = ax.bar(x + w/2, d.pct_right, w, color=Theme.CHART_PERIOD_RIGHT, edgecolor='none', label=l2)

        ax.set_xticks(x)
        ax.set_xticklabels(d.sol_left, fontsize=8)
        ax.set_ylabel("Решаемость, %", fontsize=9)
        ax.set_ylim(0, 100)
        ax.legend(fontsize=8, loc='upper right', frameon=False)
        fig.subplots_adjust(left=0.08, right=0.96, top=0.88, bottom=0.15)
        _add_bar_gradient(b1, ax)
        _add_bar_gradient(b2, ax)
        canvas.draw()
        return card

    def _build_top_rating(self):
        d = self.data
        card, layout, fig, canvas = self._card("Топ учеников (рейтинг)", "fa5s.trophy")
        ax = fig.add_subplot(111)
        _style_ax(ax)

        students = d.students[:5]
        if not students:
            ax.text(0.5, 0.5, "Нет данных", ha='center', va='center', transform=ax.transAxes, color=Theme.TEXT_TERTIARY)
            canvas.draw()
            return card

        names = [s["name"] for s in students]
        scores = [s["score"] for s in students]
        levels = [s["level"] for s in students]
        counts = [s["count"] for s in students]
        colors = [Theme.CHART_LEADERS[i % len(Theme.CHART_LEADERS)] for i in range(len(students))]

        bars = ax.bar(range(len(students)), scores, color=colors, edgecolor='none', width=0.55)
        name_texts = []
        for i, (bar, name, level, cnt) in enumerate(zip(bars, names, levels, counts)):
            text = ax.text(
                bar.get_x() + bar.get_width()/2,
                bar.get_height()/2,
                name,
                ha='center',
                va='center',
                rotation='vertical',
                fontsize=8,
                color='black',
            )
            name_texts.append(text)
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.05,
                    f"Ур.{level} ({cnt})", ha='center', va='bottom', fontsize=7, color=Theme.TEXT_TERTIARY)

        ax.set_xticks(range(len(students)))
        ax.set_xticklabels([f"{i+1} место" for i in range(len(students))], fontsize=8)
        ax.set_ylabel("Рейтинг", fontsize=9)
        ax.set_ylim(0, max(scores)*1.25)
        fig.subplots_adjust(left=0.08, right=0.96, top=0.85, bottom=0.15)
        _add_bar_gradient(bars, ax)
        _fit_vertical_bar_labels(name_texts, bars, canvas)
        canvas.draw()
        return card

    def _build_class_averages(self):
        d = self.data
        card, layout, fig, canvas = self._card("Аналитика по классам", "fa5s.layer-group")
        has_avg = len(d.class_names) > 0
        has_tests = len(d.class_test_names) > 0

        if has_avg:
            ax1 = fig.add_subplot(211)
            _add_grid(ax1)
            _style_ax(ax1)
            x = range(len(d.class_avgs))
            ax1.plot(x, d.class_avgs, color=Theme.CHART_LINE_CLASS_AVG, linewidth=2.5, marker='o', markersize=6, markerfacecolor='white', markeredgecolor=Theme.CHART_LINE_CLASS_AVG, markeredgewidth=2)
            ax1.fill_between(x, d.class_avgs, alpha=0.12, color=Theme.CHART_LINE_CLASS_AVG)
            for i, v in enumerate(d.class_avgs):
                ax1.text(i, v + 0.08, f"{v:.2f}", ha='center', va='bottom', fontsize=8, color=Theme.TEXT_SECONDARY)
            ax1.set_xticks(range(len(d.class_names)))
            ax1.set_xticklabels(d.class_names, fontsize=8)
            ax1.set_ylabel("Ср. балл", fontsize=9)
            ax1.set_ylim(0, max(d.class_avgs)*1.25)

        if has_tests:
            ax2 = fig.add_subplot(212) if has_avg else fig.add_subplot(111)
            _add_grid(ax2)
            _style_ax(ax2)
            x = range(len(d.class_test_counts))
            ax2.plot(x, d.class_test_counts, color=Theme.CHART_LINE_CLASS_TESTS, linewidth=2.5, marker='o', markersize=6, markerfacecolor='white', markeredgecolor=Theme.CHART_LINE_CLASS_TESTS, markeredgewidth=2)
            ax2.fill_between(x, d.class_test_counts, alpha=0.12, color=Theme.CHART_LINE_CLASS_TESTS)
            for i, v in enumerate(d.class_test_counts):
                ax2.text(i, v + (max(d.class_test_counts)*0.08), str(v), ha='center', va='bottom', fontsize=8, color=Theme.TEXT_SECONDARY)
            ax2.set_xticks(range(len(d.class_test_names)))
            ax2.set_xticklabels(d.class_test_names, fontsize=8)
            ax2.set_ylabel("Тесты", fontsize=9)

        fig.subplots_adjust(left=0.08, right=0.96, top=0.90, bottom=0.10, hspace=0.45)
        canvas.draw()
        return card

    def _build_skills(self):
        d = self.data
        card, layout, fig, canvas = self._card("Навыки (успеваемость)", "fa5s.chart-pie")
        ax = fig.add_subplot(111)
        _add_grid(ax)
        _style_ax(ax)

        if not d.skill_names:
            ax.text(0.5, 0.5, "Нет данных", ha='center', va='center', transform=ax.transAxes, color=Theme.TEXT_TERTIARY)
            canvas.draw()
            return card

        colors = [Theme.CHART_SKILLS[i % len(Theme.CHART_SKILLS)] for i in range(len(d.skill_names))]
        bars = ax.bar(range(len(d.skill_names)), d.skill_values, color=colors, edgecolor='none', width=0.55)
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2, h + 2, f'{h:.0f}%', ha='center', va='bottom', fontsize=8, color=Theme.TEXT_SECONDARY)

        ax.set_xticks(range(len(d.skill_names)))
        ax.set_xticklabels(d.skill_names, fontsize=8)
        ax.set_ylabel("Прогресс, %", fontsize=9)
        ax.set_ylim(0, 105)
        fig.subplots_adjust(left=0.08, right=0.96, top=0.88, bottom=0.15)
        _add_bar_gradient(bars, ax)
        canvas.draw()
        return card

    def _build_top_avg(self):
        d = self.data
        card, layout, fig, canvas = self._card("Топ учеников (ср. балл)", "fa5s.star")
        ax = fig.add_subplot(111)
        _style_ax(ax)

        students = sorted(d.students, key=lambda x: x["avg"], reverse=True)[:5]
        if not students:
            ax.text(0.5, 0.5, "Нет данных", ha='center', va='center', transform=ax.transAxes, color=Theme.TEXT_TERTIARY)
            canvas.draw()
            return card

        names = [s["name"] for s in students]
        avgs = [s["avg"] for s in students]
        counts = [s["count"] for s in students]
        colors = [Theme.CHART_AVG_COLORS[i % len(Theme.CHART_AVG_COLORS)] for i in range(len(students))]

        bars = ax.bar(range(len(students)), avgs, color=colors, edgecolor='none', width=0.55)
        name_texts = []
        for i, (bar, name, cnt) in enumerate(zip(bars, names, counts)):
            text = ax.text(
                bar.get_x() + bar.get_width()/2,
                bar.get_height()/2,
                name,
                ha='center',
                va='center',
                rotation='vertical',
                fontsize=8,
                color='black',
            )
            name_texts.append(text)
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                    f"{avgs[i]:.1f} ({cnt})", ha='center', va='bottom', fontsize=7, color=Theme.TEXT_TERTIARY)

        ax.set_xticks(range(len(students)))
        ax.set_xticklabels([f"{i+1} место" for i in range(len(students))], fontsize=8)
        ax.set_ylabel("Средний балл", fontsize=9)
        ax.set_ylim(0, 5.5)
        fig.subplots_adjust(left=0.08, right=0.96, top=0.85, bottom=0.15)
        _add_bar_gradient(bars, ax)
        _fit_vertical_bar_labels(name_texts, bars, canvas)
        canvas.draw()
        return card

    def _build_dynamics(self):
        d = self.data
        card, layout, fig, canvas = self._card("Динамика активности", "fa5s.chart-line")
        has_dyn = any(c > 0 for c in d.dyn_counts)
        has_theory = len(d.theory_names) > 0

        if has_dyn:
            ax1 = fig.add_subplot(211)
            _add_grid(ax1)
            _style_ax(ax1)
            x = range(len(d.dyn_counts))
            ax1.plot(x, d.dyn_counts, color=Theme.CHART_LINE_DYN_TESTS, linewidth=2.5, marker='o', markersize=6, markerfacecolor='white', markeredgecolor=Theme.CHART_LINE_DYN_TESTS, markeredgewidth=2)
            ax1.fill_between(x, d.dyn_counts, alpha=0.18, color=Theme.CHART_LINE_DYN_TESTS)
            for i, v in enumerate(d.dyn_counts):
                if v > 0:
                    ax1.text(i, v + (max(d.dyn_counts)*0.08), str(v), ha='center', va='bottom', fontsize=7, color=Theme.TEXT_SECONDARY)
            ax1.set_xticks(list(x))
            ax1.set_xticklabels(d.dyn_dates, fontsize=6, rotation=0)
            ax1.set_ylabel("Тесты", fontsize=9)

        if has_theory:
            ax2 = fig.add_subplot(212) if has_dyn else fig.add_subplot(111)
            _add_grid(ax2)
            _style_ax(ax2)
            x = range(len(d.theory_counts))
            ax2.plot(x, d.theory_counts, color=Theme.CHART_LINE_DYN_THEORY, linewidth=2.5, marker='s', markersize=6, markerfacecolor='white', markeredgecolor=Theme.CHART_LINE_DYN_THEORY, markeredgewidth=2)
            ax2.fill_between(x, d.theory_counts, alpha=0.18, color=Theme.CHART_LINE_DYN_THEORY)
            for i, v in enumerate(d.theory_counts):
                if v > 0:
                    ax2.text(i, v + (max(d.theory_counts)*0.08), str(v), ha='center', va='bottom', fontsize=7, color=Theme.TEXT_SECONDARY)
            ax2.set_xticks(range(len(d.theory_names)))
            ax2.set_xticklabels(d.theory_names, fontsize=8)
            ax2.set_ylabel("Теория", fontsize=9)

        fig.subplots_adjust(left=0.08, right=0.96, top=0.90, bottom=0.10, hspace=0.45)
        canvas.draw()
        return card
