"""Main dashboard charts rendered with PyQtGraph."""
from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterable

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from qapp.core import test_history_repo
from qapp.ui_qt.theme import Theme


@dataclass(frozen=True)
class StudentSnapshot:
    name: str
    klass: str
    avg: float
    count: int
    level: int
    score: float


def _db_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db") if base_path else ""


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _fmt_date(value: date) -> str:
    return value.strftime("%Y-%m-%d")


def _short_label(value: str, max_len: int = 12) -> str:
    value = value.strip()
    if len(value) <= max_len:
        return value
    parts = value.split()
    if len(parts) >= 2:
        compact = f"{parts[0]} {parts[1][0]}."
        if len(compact) <= max_len:
            return compact
    return value[: max_len - 1] + "…"


def _axis_pen() -> pg.mkPen:
    return pg.mkPen(Theme.BORDER, width=1)


def _setup_plot(plot: pg.PlotWidget, *, left_label: str = "", bottom_label: str = "") -> pg.PlotItem:
    plot.setBackground(Theme.BG_PANEL)
    item = plot.getPlotItem()
    item.showGrid(x=True, y=True, alpha=0.18)
    item.setMenuEnabled(False)
    item.hideButtons()
    item.setMouseEnabled(x=False, y=False)
    for axis_name in ("left", "bottom"):
        axis = item.getAxis(axis_name)
        axis.setPen(_axis_pen())
        axis.setTextPen(pg.mkPen(Theme.TEXT_SECONDARY))
        axis.setStyle(tickFont=None, autoExpandTextSpace=True)
    if left_label:
        item.setLabel("left", left_label, color=Theme.TEXT_SECONDARY, size="10pt")
    if bottom_label:
        item.setLabel("bottom", bottom_label, color=Theme.TEXT_SECONDARY, size="10pt")
    return item


def _no_data(message: str = "Нет данных") -> QWidget:
    label = QLabel(message)
    label.setObjectName("EmptyState")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class _TextItem(pg.TextItem):
    def __init__(self, text: str, *, color: str = Theme.TEXT_SECONDARY, angle: float = 0) -> None:
        super().__init__(text=text, color=color, anchor=(0.5, 0.5), angle=angle)
        self.setFont(pg.Qt.QtGui.QFont(Theme.FONT_FAMILY_UI, 8))


class ChartCard(QFrame):
    def __init__(self, title: str, content: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ChartCard")
        Theme.add_shadow(self, blur=22, y_offset=4)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        layout.addWidget(title_label)
        layout.addWidget(content, 1)


class MainCharts(QWidget):
    def __init__(
        self,
        base_path: str,
        graph_start_date: str = "",
        graph_end_date: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.base_path = base_path
        self.graph_start = _parse_date(graph_start_date)
        self.graph_end = _parse_date(graph_end_date)
        self._stats_cache: DashboardStats | None = None
        self._build_ui()

    def refresh(self) -> None:
        self._stats_cache = None
        while self.layout() and self.layout().count():
            item = self.layout().takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._build_ui()

    def _stats(self) -> "DashboardStats":
        if self._stats_cache is None:
            self._stats_cache = gather_dashboard_stats(self.base_path, self.graph_start, self.graph_end)
        return self._stats_cache

    def _build_ui(self) -> None:
        grid = self.layout()
        if grid is None:
            grid = QGridLayout(self)
            grid.setContentsMargins(20, 20, 20, 20)
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(16)
        stats = self._stats()
        cards = [
            ChartCard("Решаемость заданий", build_solutions_chart(stats)),
            ChartCard("Топ учеников", build_top_rating_chart(stats)),
            ChartCard("Средний балл / тесты по классам", build_class_averages_chart(stats)),
            ChartCard("Навыки по классам", build_class_skills_chart(stats)),
            ChartCard("Топ учеников (средний балл)", build_top_avg_chart(stats)),
            ChartCard("Динамика тестирования / теория", build_dynamics_chart(stats)),
        ]
        for index, card in enumerate(cards):
            grid.addWidget(card, index // 3, index % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        for row in range(2):
            grid.setRowStretch(row, 1)


@dataclass(frozen=True)
class TopBarStats:
    task_count: int
    top_student_name: str
    top_student_tests: int
    total_tests: int


@dataclass(frozen=True)
class DashboardStats:
    top_bar: TopBarStats
    solutions: tuple[list[int], list[float], list[float], date, date, date, date]
    top_rating: list[StudentSnapshot]
    class_averages: list[tuple[str, float]]
    class_test_counts: list[tuple[str, int]]
    class_skills: list[tuple[str, float]]
    top_avg: list[StudentSnapshot]
    testing_dynamics: list[tuple[str, int]]
    class_theory_usage: list[tuple[str, int]]


def gather_default_periods() -> tuple[date, date, date, date]:
    today = datetime.now().date()
    start_60 = today - timedelta(days=60)
    start_30 = today - timedelta(days=30)
    return start_60, start_30, start_30, today


def _students(base_path: str) -> list[dict]:
    db = _db_path(base_path)
    if not db or not os.path.exists(db):
        return []
    try:
        conn = sqlite3.connect(db)
        try:
            rows = conn.execute(
                "SELECT id, COALESCE(klass,''), COALESCE(lname,''), "
                "COALESCE(fname,''), COALESCE(och,''), COALESCE(avg,0.0), "
                "COALESCE(level,0), COALESCE(skills,'') "
                "FROM students ORDER BY klass, lname, fname"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return []
    return [
        {
            "id": int(row[0]),
            "klass": str(row[1] or ""),
            "lname": str(row[2] or ""),
            "fname": str(row[3] or ""),
            "och": str(row[4] or ""),
            "avg": float(row[5]) if row[5] is not None else 0.0,
            "level": int(row[6] or 0),
            "skills": str(row[7] or ""),
        }
        for row in rows
    ]


def _build_student_snapshots(students: Iterable[dict], test_counts: dict[int, int]) -> list[StudentSnapshot]:
    raw = []
    for student in students:
        count = test_counts.get(int(student["id"]), 0)
        raw.append(
            {
                "name": f"{student['lname']} {student['fname']}".strip(),
                "klass": student["klass"],
                "avg": float(student["avg"]),
                "count": count,
                "level": int(student["level"]),
            }
        )
    max_level = max((student["level"] for student in raw), default=2)
    max_count = max((student["count"] for student in raw), default=1)
    max_avg = max((student["avg"] for student in raw), default=5.0)
    snapshots = []
    for student in raw:
        level_norm = student["level"] / max_level if max_level > 0 else 0.0
        count_norm = student["count"] / max_count if max_count > 0 else 0.0
        avg_norm = student["avg"] / max_avg if max_avg > 0 else 0.0
        snapshots.append(
            StudentSnapshot(
                name=student["name"],
                klass=student["klass"],
                avg=round(student["avg"], 2),
                count=student["count"],
                level=student["level"],
                score=round(level_norm * 0.5 + count_norm * 0.25 + avg_norm * 0.25, 4),
            )
        )
    return snapshots


def gather_dashboard_stats(base_path: str, graph_start: date | None, graph_end: date | None) -> DashboardStats:
    start_60, end_60, start_30, end_30 = gather_default_periods()
    db = _db_path(base_path)
    students = _students(base_path)
    task_count = 0
    total_tests = 0
    solution_totals_60 = [0] * 10
    solution_solved_60 = [0] * 10
    solution_totals_30 = [0] * 10
    solution_solved_30 = [0] * 10
    graph_student_counts: dict[int, int] = {}
    class_test_counts: dict[str, int] = {}
    daily_counts: dict[str, int] = {}
    class_theory_usage: dict[str, int] = {}
    student_total_counts: dict[int, int] = {}
    student_names = {
        int(s["id"]): f"{s['lname']} {s['fname']}".strip()
        for s in students
        if s["lname"] or s["fname"]
    }
    today = datetime.now().date()
    dynamics_start = today - timedelta(days=29)

    if db and os.path.exists(db):
        try:
            conn = sqlite3.connect(db)
            try:
                task_count = int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
            except sqlite3.Error:
                task_count = 0
            finally:
                conn.close()
        except sqlite3.Error:
            task_count = 0
        try:
            for record in test_history_repo.iter_records(db):
                total_tests += 1
                student_id = int(record.get("student_id") or 0)
                klass = str(record.get("klass") or "")
                test_date = _parse_date(str(record.get("test_date") or ""))
                if student_id and student_id in student_names:
                    student_total_counts[student_id] = student_total_counts.get(student_id, 0) + 1
                in_graph_range = True
                if graph_start and (test_date is None or test_date < graph_start):
                    in_graph_range = False
                if graph_end and (test_date is None or test_date > graph_end):
                    in_graph_range = False
                if in_graph_range:
                    graph_student_counts[student_id] = graph_student_counts.get(student_id, 0) + 1
                    if klass:
                        class_test_counts[klass] = class_test_counts.get(klass, 0) + 1
                if test_date is not None and dynamics_start <= test_date <= today:
                    key = _fmt_date(test_date)
                    daily_counts[key] = daily_counts.get(key, 0) + 1
                    if klass:
                        class_theory_usage[klass] = class_theory_usage.get(klass, 0) + int(record.get("theory_total") or 0)
                if test_date is not None and (start_60 <= test_date <= end_60 or start_30 <= test_date <= end_30):
                    tasks = record.get("tasks") or {}
                    if isinstance(tasks, dict):
                        for num in range(1, 11):
                            slot = tasks.get(str(num)) or tasks.get(num) or {}
                            if not isinstance(slot, dict) or "is_solved" not in slot:
                                continue
                            try:
                                solved = int(slot.get("is_solved") or 0) == 1
                            except (TypeError, ValueError):
                                solved = False
                            if start_60 <= test_date <= end_60:
                                solution_totals_60[num - 1] += 1
                                if solved:
                                    solution_solved_60[num - 1] += 1
                            if start_30 <= test_date <= end_30:
                                solution_totals_30[num - 1] += 1
                                if solved:
                                    solution_solved_30[num - 1] += 1
        except Exception:
            pass

    if student_total_counts:
        top_student_id, top_student_tests = max(student_total_counts.items(), key=lambda item: item[1])
        top_student_name = student_names.get(top_student_id) or "Нет данных"
    else:
        top_student_name = "Нет данных"
        top_student_tests = 0

    snapshots = _build_student_snapshots(students, graph_student_counts)
    class_scores: dict[str, list[float]] = defaultdict(list)
    class_skills_values: dict[str, list[float]] = defaultdict(list)
    for student in students:
        klass = str(student["klass"])
        if klass:
            class_scores[klass].append(float(student["avg"]))
        skills_raw = str(student.get("skills") or "")
        if not klass or not skills_raw:
            continue
        try:
            skills = json.loads(skills_raw)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(skills, dict):
            continue
        active = [float(v) for v in skills.values() if isinstance(v, (int, float)) and v > 0]
        if active:
            class_skills_values[klass].append(sum(active) / len(active) * 100)

    dynamics = []
    for i in range(0, 30, 3):
        day = dynamics_start + timedelta(days=i)
        dynamics.append((day.strftime("%d.%m"), daily_counts.get(_fmt_date(day), 0)))

    return DashboardStats(
        top_bar=TopBarStats(task_count, top_student_name, top_student_tests, total_tests),
        solutions=(
            list(range(1, 11)),
            [round(solution_solved_60[i] / solution_totals_60[i] * 100, 1) if solution_totals_60[i] else 0.0 for i in range(10)],
            [round(solution_solved_30[i] / solution_totals_30[i] * 100, 1) if solution_totals_30[i] else 0.0 for i in range(10)],
            start_60,
            end_60,
            start_30,
            end_30,
        ),
        top_rating=sorted(snapshots, key=lambda s: s.score, reverse=True)[:5],
        class_averages=[(klass, round(sum(values) / len(values), 2)) for klass, values in sorted(class_scores.items()) if values],
        class_test_counts=[(klass, class_test_counts[klass]) for klass in sorted(class_test_counts)],
        class_skills=[(klass, round(sum(values) / len(values), 1)) for klass, values in sorted(class_skills_values.items()) if values],
        top_avg=sorted(snapshots, key=lambda s: s.avg, reverse=True)[:5],
        testing_dynamics=dynamics,
        class_theory_usage=[(klass, class_theory_usage[klass]) for klass in sorted(class_theory_usage)],
    )


def build_solutions_chart(stats: DashboardStats) -> QWidget:
    tasks, left, right, start_60, end_60, start_30, end_30 = stats.solutions
    if not any(left) and not any(right):
        return _no_data("Нет данных за последние 60 дней")
    plot = pg.PlotWidget()
    item = _setup_plot(plot, left_label="Решаемость, %", bottom_label="Номер задания")
    x = list(range(len(tasks)))
    item.addItem(pg.BarGraphItem(x=[v - 0.18 for v in x], height=left, width=0.34, brush=Theme.CHART_PERIOD_LEFT, pen=pg.mkPen("#FFFFFF", width=0.4)))
    item.addItem(pg.BarGraphItem(x=[v + 0.18 for v in x], height=right, width=0.34, brush=Theme.CHART_PERIOD_RIGHT, pen=pg.mkPen("#FFFFFF", width=0.4)))
    item.getAxis("bottom").setTicks([[(i, str(task)) for i, task in enumerate(tasks)]])
    item.setYRange(0, 100, padding=0)
    legend = item.addLegend(offset=(-10, 8), brush=Theme.BG_PANEL, pen=Theme.BORDER)
    legend.addItem(pg.BarGraphItem(x=[0], height=[0], width=0.1, brush=Theme.CHART_PERIOD_LEFT), f"{start_60:%d.%m}–{end_60:%d.%m}")
    legend.addItem(pg.BarGraphItem(x=[0], height=[0], width=0.1, brush=Theme.CHART_PERIOD_RIGHT), f"{start_30:%d.%m}–{end_30:%d.%m}")
    return plot


def _ranking_chart(snapshots: list[StudentSnapshot], *, value_attr: str, max_y: float, colors: list[str], top_label) -> QWidget:
    if not snapshots:
        return _no_data("Нет учеников в БД")
    plot = pg.PlotWidget()
    item = _setup_plot(plot)
    xs = list(range(len(snapshots)))
    values = [float(getattr(s, value_attr)) for s in snapshots]
    brushes = [pg.mkBrush(colors[i % len(colors)]) for i in xs]
    item.addItem(pg.BarGraphItem(x=xs, height=values, width=0.64, brushes=brushes, pen=pg.mkPen("#FFFFFF", width=0.4)))
    item.getAxis("bottom").setTicks([[(i, f"{i + 1} место") for i in xs]])
    item.setYRange(0, max_y, padding=0.08)
    for i, student in enumerate(snapshots):
        value = values[i]
        name = _short_label(f"{student.name} ({student.klass})" if student.klass else student.name, 16)
        label = _TextItem(name, color="#1F1F1F", angle=-90)
        label.setPos(i, max(value * 0.5, max_y * 0.08))
        item.addItem(label)
        top = _TextItem(top_label(student), color=Theme.TEXT_SECONDARY)
        top.setPos(i, min(max_y * 0.97, value + max_y * 0.06))
        item.addItem(top)
    return plot


def build_top_rating_chart(stats: DashboardStats) -> QWidget:
    return _ranking_chart(
        stats.top_rating,
        value_attr="score",
        max_y=1.1,
        colors=Theme.CHART_LEADERS,
        top_label=lambda student: f"Ур.{student.level} · {student.count} шт.",
    )


def build_top_avg_chart(stats: DashboardStats) -> QWidget:
    return _ranking_chart(
        stats.top_avg,
        value_attr="avg",
        max_y=5.5,
        colors=Theme.CHART_AVG,
        top_label=lambda student: f"{student.avg:g} · {student.count} шт.",
    )


def _line_chart(data: list[tuple[str, float | int]], *, color: str, left_label: str, show_bottom: bool = True) -> QWidget:
    if not data:
        return _no_data("Нет данных")
    plot = pg.PlotWidget()
    item = _setup_plot(plot, left_label=left_label)
    xs = list(range(len(data)))
    ys = [float(v) for _, v in data]
    item.plot(xs, ys, pen=pg.mkPen(color, width=2.2), symbol="o", symbolSize=7, symbolBrush=color, symbolPen=pg.mkPen("#FFFFFF", width=0.8))
    item.getAxis("bottom").setTicks([[(i, label if show_bottom else "") for i, (label, _) in enumerate(data)]])
    top = max(ys) if ys else 1
    item.setYRange(0, max(1, top * 1.2), padding=0.05)
    for i, value in enumerate(ys):
        label = _TextItem(f"{value:g}", color=Theme.TEXT_SECONDARY)
        label.setPos(i, value + max(top * 0.06, 0.2))
        item.addItem(label)
    return plot


def build_class_averages_chart(stats: DashboardStats) -> QWidget:
    if not stats.class_averages and not stats.class_test_counts:
        return _no_data("Нет данных по классам")
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(_line_chart(stats.class_averages, color=Theme.PRIMARY, left_label="Средний балл", show_bottom=False), 1)
    layout.addWidget(_line_chart(stats.class_test_counts, color=Theme.SUCCESS, left_label="Тестов"), 1)
    return container


def build_class_skills_chart(stats: DashboardStats) -> QWidget:
    if not stats.class_skills:
        return _no_data("Нет данных о навыках")
    plot = pg.PlotWidget()
    item = _setup_plot(plot, left_label="Прогресс, %", bottom_label="Класс")
    xs = list(range(len(stats.class_skills)))
    values = [value for _, value in stats.class_skills]
    colors = ["#2563EB", "#0EA5E9", "#06B6D4", "#6366F1", "#8B5CF6", "#A855F7"]
    item.addItem(pg.BarGraphItem(x=xs, height=values, width=0.58, brushes=[pg.mkBrush(colors[i % len(colors)]) for i in xs], pen=pg.mkPen("#FFFFFF", width=0.4)))
    item.getAxis("bottom").setTicks([[(i, cls) for i, (cls, _) in enumerate(stats.class_skills)]])
    item.setYRange(0, 100, padding=0)
    for i, value in enumerate(values):
        label = _TextItem(f"{value:.1f}%", color=Theme.TEXT_SECONDARY)
        label.setPos(i, min(98, value + 5))
        item.addItem(label)
    return plot


def build_dynamics_chart(stats: DashboardStats) -> QWidget:
    if not any(value for _, value in stats.testing_dynamics) and not stats.class_theory_usage:
        return _no_data("Нет данных за последний месяц")
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(_line_chart(stats.testing_dynamics, color="#10B981", left_label="Тесты", show_bottom=False), 1)
    layout.addWidget(_line_chart(stats.class_theory_usage, color="#3B82F6", left_label="Теория"), 1)
    return container
