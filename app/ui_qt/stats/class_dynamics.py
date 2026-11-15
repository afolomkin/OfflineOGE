"""Qt-страница «Динамика класса» (первый перенесённый раздел статистики)."""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.subject_profile import current_profile
from app.core.utils import Utils
from app.stats import scope
from app.stats.data.class_dynamics import StudentDynamics, load_class_dynamics
from app.ui_qt.design.charts import ChartCard, polish_axes
from app.ui_qt.design.widgets import page_background, make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    chart_color,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
    summary_chip,
)
from app.ui_qt.theme import Theme


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


def _grade(score: float) -> int:
    """Оценка по настраиваемой шкале (та же, что в Tk-панелях)."""
    try:
        return _state.utils.calculate_grade(score)
    except Exception:
        return Utils.calculate_grade(score)


class ClassDynamicsPage(QWidget):
    """Повторяет Tk-панель `ClassDynamicsPanel` на Qt.

    Данные берутся из `app.stats.data.class_dynamics` — той же выборки,
    что использует legacy-панель, поэтому цифры совпадают.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self._load_classes()
        self._apply_period()
        QTimer.singleShot(0, self.refresh)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Динамика класса",
                "Изменение оценок учеников за выбранный период",
                "fa5s.chart-line",
            )
        )

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(120)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        filters.addWidget(self.class_combo)

        filters.addSpacing(8)
        filters.addWidget(filter_label("Период с:"))
        self.start_edit = QDateEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_edit.setFixedHeight(34)
        self.start_edit.setStyleSheet(combo_style())
        filters.addWidget(self.start_edit)

        filters.addWidget(filter_label("по:"))
        self.end_edit = QDateEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_edit.setFixedHeight(34)
        self.end_edit.setStyleSheet(combo_style())
        filters.addWidget(self.end_edit)

        filters.addStretch()

        self.show_btn = make_button("Показать", "primary", "fa5s.sync-alt")
        self.show_btn.clicked.connect(self.refresh)
        filters.addWidget(self.show_btn)
        outer.addWidget(filter_card)

        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(10)
        self.students_chip, self.students_value = summary_chip("Учеников", "—")
        self.score_chip, self.score_value = summary_chip("Средний балл", "—", Theme.INFO)
        self.grade_chip, self.grade_value = summary_chip(
            "Средняя оценка", "—", Theme.SUCCESS
        )
        for chip in (self.students_chip, self.score_chip, self.grade_chip):
            chips.addWidget(chip)
        chips.addStretch()
        outer.addLayout(chips)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(0)
        self.scroll.setWidget(self.chart_holder)
        outer.addWidget(self.scroll, 1)

    # -------------------------------------------------------------- filters
    def _load_classes(self) -> None:
        values = load_class_list()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)

    def _apply_period(self) -> None:
        start, end = scope.admin_period()
        self.start_edit.setDate(QDate(start.year, start.month, start.day))
        self.end_edit.setDate(QDate(end.year, end.month, end.day))

    # --------------------------------------------------------------- render
    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._show_empty("Класс не выбран — данных для отображения нет")
            return

        start = _qdate_to_date(self.start_edit.date())
        end = _qdate_to_date(self.end_edit.date())
        if start > end:
            self._show_empty("Начало периода позже конца — проверьте даты")
            return

        try:
            data = load_class_dynamics(
                db_path(),
                klass,
                start,
                end,
                academic_year=scope.current_academic_year() or None,
            )
        except Exception as ex:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{ex}")
            return

        self._update_summary(data)
        if not data:
            self._show_empty(
                f"Нет данных для класса {klass} за выбранный период"
            )
            return
        self._draw_chart(data, klass)

    def _clear_chart(self) -> None:
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _show_empty(self, text: str) -> None:
        self._clear_chart()
        self.chart_layout.addWidget(empty_state(text))
        self.chart_layout.addStretch()

    def _update_summary(self, data: list[StudentDynamics]) -> None:
        self.students_value.setText(str(len(data)))
        if not data:
            self.score_value.setText("—")
            self.grade_value.setText("—")
            return
        points = [point for student in data for point in student.points]
        average = sum(point.score for point in points) / len(points)
        self.score_value.setText(f"{average:.1f}")
        self.grade_value.setText(str(_grade(average)))

    def _draw_chart(self, data: list[StudentDynamics], klass: str) -> None:
        self._clear_chart()

        fig, canvas = make_figure()
        count = len(data)
        per_student = 2.3
        height_inches = max(3.4, count * per_student + 1.0)
        fig.set_size_inches(12, height_inches)

        for index, student in enumerate(data, 1):
            ax = fig.add_subplot(count, 1, index)
            dates = [point.record_date.strftime("%d.%m") for point in student.points]
            scores = [point.score for point in student.points]
            color = chart_color(index - 1)

            ax.plot(
                dates,
                scores,
                marker="o",
                linestyle="-",
                linewidth=3,
                color=color,
                markersize=9,
                label=student.name,
            )
            if scores:
                ax.fill_between(range(len(dates)), scores, alpha=0.15, color=color)

            for position, score in enumerate(scores):
                ax.annotate(
                    f"{_grade(score)} ({score})",
                    (position, score),
                    textcoords="offset points",
                    xytext=(0, 15),
                    ha="center",
                    fontsize=10,
                    fontweight="bold",
                    color=color,
                )

            average = student.average_score
            ax.axhline(
                y=average,
                color=Theme.TEXT_TERTIARY,
                linestyle="--",
                linewidth=1.5,
                alpha=0.7,
            )
            ax.set_title(
                f"{student.name} | Ср. балл: {average:.1f} | "
                f"Ср. оценка: {_grade(average)}",
                fontsize=12,
                fontweight="bold",
                pad=10,
            )
            ax.set_ylabel("Баллы", fontsize=11, labelpad=8)
            ax.set_xlabel("Дата", fontsize=11, labelpad=8)
            # Шкала строится по профилю предмета и по фактическим баллам:
            # жёсткие 12 делений обрезали график, если заданий больше.
            top = max(int(current_profile().task_count), max(scores, default=0))
            top = max(1, top)
            step = 1 if top <= 12 else max(1, (top + 11) // 12)
            ticks = list(range(0, top + 1, step))
            ax.set_ylim(-1, top + 1)
            ax.set_yticks(ticks)
            ax.set_yticklabels([str(value) for value in ticks])
            polish_axes(ax, grid_axis="y", labelsize=9, left_spine=True)
            ax.tick_params(axis="x", rotation=30, labelsize=9, pad=5)
            ax.legend(loc="upper right", fontsize=10)

        fig.subplots_adjust(
            left=0.09,
            right=0.97,
            top=0.92,
            bottom=0.22,
            hspace=0.6,
        )

        canvas.setFixedHeight(int(height_inches * 100) + 30)
        canvas.setMinimumWidth(600)

        card = ChartCard(
            f"Динамика баллов — {klass} класс",
            "fa5s.chart-line",
            "Каждый график — один ученик",
        )
        card.addWidget(canvas)
        self.chart_layout.addWidget(card)
        self.chart_layout.addStretch()


__all__ = ["ClassDynamicsPage"]
