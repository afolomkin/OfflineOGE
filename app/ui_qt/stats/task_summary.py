"""Qt-страница «Статистика по заданиям».

Повторяет Tk-панель ``app/stats/task_summary.py`` в объёме MVP:
«Карта проблем» (тепловая карта ошибок), «По ученику» (верно/ошибка
по датам для выбранных заданий), «Рост класса» (средний балл по датам).
"""

from __future__ import annotations

import datetime

import numpy as np
from scipy.ndimage import gaussian_filter

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.subject_profile import current_profile
from app.stats import scope
from app.stats.data.task_summary import TaskRecord, load_task_records
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
)
from app.ui_qt.theme import Theme


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


def _entry_style() -> str:
    return f"""
        QLineEdit {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: 8px;
            padding: 4px 10px;
            font-size: 13px;
            color: {Theme.TEXT_PRIMARY};
            min-height: 26px;
        }}
        QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
    """


def _step_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    return label


def _class_row(layout: QHBoxLayout, on_change=None) -> QComboBox:
    layout.addWidget(filter_label("Класс:"))
    combo = QComboBox()
    combo.setMinimumWidth(120)
    combo.setFixedHeight(34)
    combo.setStyleSheet(combo_style())
    if on_change is not None:
        combo.currentTextChanged.connect(on_change)
    layout.addWidget(combo)
    return combo


def _date_pair(layout: QHBoxLayout) -> tuple[QDateEdit, QDateEdit]:
    layout.addSpacing(8)
    layout.addWidget(filter_label("Период с:"))
    start = QDateEdit()
    start.setCalendarPopup(True)
    start.setDisplayFormat("yyyy-MM-dd")
    start.setFixedHeight(34)
    start.setStyleSheet(combo_style())
    layout.addWidget(start)
    layout.addWidget(filter_label("по:"))
    end = QDateEdit()
    end.setCalendarPopup(True)
    end.setDisplayFormat("yyyy-MM-dd")
    end.setFixedHeight(34)
    end.setStyleSheet(combo_style())
    layout.addWidget(end)
    return start, end


def _fill_classes(combo: QComboBox) -> None:
    values = load_class_list()
    combo.blockSignals(True)
    combo.clear()
    combo.addItems(values)
    selected = scope.pick_default_class(values)
    if selected:
        index = combo.findText(selected)
        if index >= 0:
            combo.setCurrentIndex(index)
    combo.blockSignals(False)


def _apply_period(start: QDateEdit, end: QDateEdit) -> None:
    period_start, period_end = scope.admin_period()
    start.setDate(QDate(period_start.year, period_start.month, period_start.day))
    end.setDate(QDate(period_end.year, period_end.month, period_end.day))


class TaskSummaryPage(QWidget):
    """Повторяет Tk-панель `TaskSummaryPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Статистика по заданиям",
                "Карта проблем, разбор по ученику и рост класса",
                "fa5s.tasks",
            )
        )

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            f"""
            QTabWidget::pane {{
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
                background-color: {Theme.BG_BASE};
                top: -1px;
            }}
            QTabBar::tab {{
                background-color: {Theme.BG_CARD};
                color: {Theme.TEXT_SECONDARY};
                padding: 8px 18px;
                margin-right: 4px;
                border: 1px solid {Theme.BORDER};
                border-bottom: none;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
                font-size: 13px;
            }}
            QTabBar::tab:selected {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.PRIMARY};
                font-weight: bold;
            }}
            """
        )

        self.tabs.addTab(self._build_heatmap_tab(), "Карта проблем")
        self.tabs.addTab(self._build_student_tab(), "По ученику")
        self.tabs.addTab(self._build_class_tab(), "Рост класса")
        outer.addWidget(self.tabs, 1)

    # ------------------------------------------------------------- heatmap
    def _build_heatmap_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        self.heatmap_class = _class_row(controls)
        self.heatmap_start, self.heatmap_end = _date_pair(controls)
        controls.addStretch()
        build_btn = QPushButton("Построить карту")
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setFixedHeight(34)
        build_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(build_btn, "fa5s.fire", "white", 14)
        build_btn.clicked.connect(self._draw_heatmap)
        controls.addWidget(build_btn)
        layout.addLayout(controls)

        self.heatmap_holder, self.heatmap_layout = self._scroll_holder()
        layout.addWidget(self.heatmap_holder, 1)
        return page

    def _draw_heatmap(self) -> None:
        self._clear_layout(self.heatmap_layout)
        klass = self.heatmap_class.currentText().strip()
        if not klass or klass == "Нет данных":
            self.heatmap_layout.addWidget(empty_state("Класс не выбран"))
            self.heatmap_layout.addStretch()
            return

        data = load_task_records(
            db_path(),
            klass,
            _qdate_to_date(self.heatmap_start.date()),
            _qdate_to_date(self.heatmap_end.date()),
        )
        if not data:
            self.heatmap_layout.addWidget(empty_state("Нет данных за период"))
            self.heatmap_layout.addStretch()
            return

        daily: dict[datetime.date, list[tuple[int, ...]]] = {}
        for record in data:
            daily.setdefault(record.record_date, []).append(record.results)
        sorted_dates = sorted(daily)
        matrix = np.array(
            [1 - np.mean(daily[day], axis=0) for day in sorted_dates]
        )

        display_dates = [day.strftime("%d.%m") for day in sorted_dates]
        if len(sorted_dates) < 5:
            matrix = np.repeat(matrix, 3, axis=0)
            stretched = []
            for label in display_dates:
                stretched.extend([label, "", ""])
            display_dates = stretched

        smoothed = gaussian_filter(matrix, sigma=(0.8, 0.5))

        fig, canvas = make_figure()
        fig.set_size_inches(11, max(4.0, len(display_dates) * 0.28 + 1.5))
        ax = fig.add_subplot(111)
        image = ax.imshow(
            smoothed, aspect="auto", cmap="YlOrRd", interpolation="bicubic"
        )
        num_tasks = matrix.shape[1] if matrix.ndim == 2 else 0
        ax.set_xticks(range(num_tasks))
        ax.set_xticklabels([f"#{i + 1}" for i in range(num_tasks)])
        ax.set_yticks(range(len(display_dates)))
        ax.set_yticklabels(display_dates, fontsize=8)
        ax.set_title(
            f"Карта ошибок: {klass}",
            color=Theme.TEXT_PRIMARY,
            fontweight="bold",
        )
        colorbar = fig.colorbar(image, ax=ax, label="Концентрация ошибок")
        colorbar.outline.set_edgecolor(Theme.BORDER)
        fig.tight_layout()

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.addWidget(canvas)
        canvas.setMinimumHeight(360)
        self.heatmap_layout.addWidget(card)
        self.heatmap_layout.addStretch()

    # ------------------------------------------------------------- student
    def _build_student_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet("QSplitter::handle { background: transparent; }")

        filter_panel = QFrame()
        apply_card(filter_panel, 12)
        panel_layout = QVBoxLayout(filter_panel)
        panel_layout.setContentsMargins(14, 14, 14, 14)
        panel_layout.setSpacing(6)

        panel_layout.addWidget(_step_label("1. Выберите класс:"))
        self.student_class = QComboBox()
        self.student_class.setFixedHeight(34)
        self.student_class.setStyleSheet(combo_style())
        self.student_class.currentTextChanged.connect(self._update_students_list)
        panel_layout.addWidget(self.student_class)

        panel_layout.addWidget(_step_label("2. Выберите ученика:"))
        self.student_combo = QComboBox()
        self.student_combo.setFixedHeight(34)
        self.student_combo.setStyleSheet(combo_style())
        panel_layout.addWidget(self.student_combo)

        panel_layout.addWidget(_step_label("3. Задания (через запятую):"))
        self.tasks_edit = QLineEdit()
        self.tasks_edit.setPlaceholderText("Например: 1, 5, 8")
        self.tasks_edit.setFixedHeight(34)
        self.tasks_edit.setStyleSheet(_entry_style())
        panel_layout.addWidget(self.tasks_edit)

        panel_layout.addWidget(_step_label("4. Период:"))
        self.student_start = QDateEdit()
        self.student_end = QDateEdit()
        for date_edit in (self.student_start, self.student_end):
            date_edit.setCalendarPopup(True)
            date_edit.setDisplayFormat("yyyy-MM-dd")
            date_edit.setFixedHeight(34)
            date_edit.setStyleSheet(combo_style())
        row = QHBoxLayout()
        row.addWidget(filter_label("с:"))
        row.addWidget(self.student_start, 1)
        panel_layout.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(filter_label("по:"))
        row2.addWidget(self.student_end, 1)
        panel_layout.addLayout(row2)

        build_btn = QPushButton("Построить графики")
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setFixedHeight(34)
        build_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(build_btn, "fa5s.chart-area", "white", 14)
        build_btn.clicked.connect(self._draw_student_charts)
        panel_layout.addWidget(build_btn)
        panel_layout.addStretch()

        splitter.addWidget(filter_panel)

        self.student_holder, self.student_layout = self._scroll_holder()
        splitter.addWidget(self.student_holder)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter)
        return page

    def _update_students_list(self) -> None:
        klass = self.student_class.currentText().strip()
        students: list[str] = []
        if klass and klass != "Нет данных":
            try:
                for student in read_students_from_db(
                    db_path(), academic_year=_state.current_academic_year or None
                ):
                    if str(student.get("klass", "") or "").strip() == klass:
                        name = " ".join(
                            part
                            for part in (
                                str(student.get("lname", "") or "").strip(),
                                str(student.get("fname", "") or "").strip(),
                                str(student.get("och", "") or "").strip(),
                            )
                            if part
                        )
                        if name:
                            students.append(name)
            except Exception:
                students = []

        students.sort()
        self.student_combo.clear()
        self.student_combo.addItems(students if students else ["Нет учеников"])

    def _draw_student_charts(self) -> None:
        self._clear_layout(self.student_layout)
        student = self.student_combo.currentText().strip()
        if not student or student == "Нет учеников":
            self.student_layout.addWidget(empty_state("Ученик не выбран"))
            self.student_layout.addStretch()
            return

        num_tasks = current_profile().task_count
        tasks_text = self.tasks_edit.text().strip()
        if not tasks_text:
            target_tasks = list(range(1, num_tasks + 1))
        else:
            target_tasks = [
                int(part.strip())
                for part in tasks_text.split(",")
                if part.strip().isdigit() and 1 <= int(part.strip()) <= num_tasks
            ]

        data = load_task_records(
            db_path(),
            self.student_class.currentText().strip(),
            _qdate_to_date(self.student_start.date()),
            _qdate_to_date(self.student_end.date()),
        )
        student_data = [row for row in data if row.fio == student]
        if not student_data:
            self.student_layout.addWidget(
                empty_state("Нет данных по этому ученику за выбранный период")
            )
            self.student_layout.addStretch()
            return

        for task_num in target_tasks:
            date_results: dict[datetime.date, list[int]] = {}
            for row in student_data:
                date_results.setdefault(row.record_date, []).append(
                    row.results[task_num - 1]
                )
            if not date_results:
                continue
            sorted_dates = sorted(date_results)

            fig, canvas = make_figure()
            fig.set_size_inches(10, 3.4)
            ax = fig.add_subplot(111)

            for position, day in enumerate(sorted_dates):
                results = date_results[day]
                average = sum(results) / len(results) if results else 0
                if average >= 0.5:
                    color, label_text = Theme.SUCCESS, "1"
                else:
                    color, label_text = Theme.DANGER, "0"
                ax.bar(
                    position,
                    1.0,
                    color=color,
                    edgecolor="white",
                    linewidth=0.5,
                    width=0.8,
                )
                ax.text(
                    position,
                    0.5,
                    label_text,
                    ha="center",
                    va="center",
                    fontsize=10,
                    color="white",
                    fontweight="bold",
                )

            ax.set_xticks(range(len(sorted_dates)))
            ax.set_xticklabels(
                [day.strftime("%d.%m") for day in sorted_dates],
                rotation=45,
                ha="right",
                fontsize=9,
            )
            ax.set_ylabel("Попытки", fontsize=10, fontweight="bold")
            ax.set_ylim(0, 1.1)
            ax.set_yticks([])
            ax.set_title(
                f"Задание №{task_num}",
                fontsize=12,
                fontweight="bold",
                color=Theme.TEXT_PRIMARY,
            )

            from matplotlib.patches import Patch

            ax.legend(
                handles=[
                    Patch(facecolor=Theme.SUCCESS, label="Верно"),
                    Patch(facecolor=Theme.DANGER, label="Ошибка"),
                ],
                loc="upper right",
                fontsize=8,
                frameon=False,
            )
            ax.yaxis.grid(True, linestyle="--", alpha=0.7, color=Theme.BORDER)
            ax.set_axisbelow(True)
            for spine in ("top", "right"):
                ax.spines[spine].set_visible(False)
            fig.tight_layout()

            card = QFrame()
            apply_card(card, 12)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 8, 8, 8)
            card_layout.addWidget(canvas)
            canvas.setFixedHeight(280)
            self.student_layout.addWidget(card)

        self.student_layout.addStretch()

    # --------------------------------------------------------- class growth
    def _build_class_tab(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        controls = QHBoxLayout()
        self.growth_class = _class_row(controls)
        self.growth_start, self.growth_end = _date_pair(controls)
        controls.addStretch()
        build_btn = QPushButton("Показать рост")
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setFixedHeight(34)
        build_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(build_btn, "fa5s.chart-line", "white", 14)
        build_btn.clicked.connect(self._draw_class_growth)
        controls.addWidget(build_btn)
        layout.addLayout(controls)

        self.growth_holder, self.growth_layout = self._scroll_holder()
        layout.addWidget(self.growth_holder, 1)
        return page

    def _draw_class_growth(self) -> None:
        self._clear_layout(self.growth_layout)
        klass = self.growth_class.currentText().strip()
        if not klass or klass == "Нет данных":
            self.growth_layout.addWidget(empty_state("Класс не выбран"))
            self.growth_layout.addStretch()
            return

        data = load_task_records(
            db_path(),
            klass,
            _qdate_to_date(self.growth_start.date()),
            _qdate_to_date(self.growth_end.date()),
        )
        if not data:
            self.growth_layout.addWidget(empty_state("Нет данных за период"))
            self.growth_layout.addStretch()
            return

        daily_totals: dict[datetime.date, list[int]] = {}
        for record in data:
            daily_totals.setdefault(record.record_date, []).append(record.total)
        sorted_dates = sorted(daily_totals)
        averages = [
            sum(daily_totals[day]) / len(daily_totals[day]) for day in sorted_dates
        ]

        fig, canvas = make_figure()
        fig.set_size_inches(11, 5.5)
        ax = fig.add_subplot(111)
        ax.plot(
            [day.strftime("%d.%m") for day in sorted_dates],
            averages,
            color=Theme.PRIMARY,
            marker="o",
            linewidth=2,
            markersize=6,
            label="Средний балл",
        )
        ax.set_title(
            f"Рост класса: {klass}",
            fontsize=14,
            fontweight="bold",
            color=Theme.TEXT_PRIMARY,
        )
        ax.set_xlabel("Дата")
        ax.set_ylabel("Средний балл")
        ax.set_ylim(0, 11)
        ax.grid(True, alpha=0.7, color=Theme.BORDER, linestyle="--")
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.legend(frameon=False)
        fig.tight_layout()

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.addWidget(canvas)
        canvas.setFixedHeight(420)
        self.growth_layout.addWidget(card)
        self.growth_layout.addStretch()

    # -------------------------------------------------------------- helpers
    def _scroll_holder(self) -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        scroll.setWidget(inner)
        return scroll, layout

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _init_defaults(self) -> None:
        for combo in (
            self.heatmap_class,
            self.student_class,
            self.growth_class,
        ):
            _fill_classes(combo)
        for start, end in (
            (self.heatmap_start, self.heatmap_end),
            (self.student_start, self.student_end),
            (self.growth_start, self.growth_end),
        ):
            _apply_period(start, end)
        self._update_students_list()
        self._draw_heatmap()
        self._draw_class_growth()


__all__ = ["TaskSummaryPage"]
