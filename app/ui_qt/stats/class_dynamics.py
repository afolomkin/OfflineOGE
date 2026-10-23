"""Qt-страница «Динамика класса» (первый перенесённый раздел статистики)."""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import test_history_repo
from app.core.utils import Utils
from app.stats import scope
from app.stats.data.class_dynamics import StudentDynamics, load_class_dynamics
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    chart_color,
    empty_state,
    filter_label,
    make_figure,
    summary_chip,
)
from app.ui_qt.theme import Theme


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


def _db_path() -> str:
    return f"{_state.filepath}/database.db"


def _grade(score: float) -> int:
    """Оценка по настраиваемой шкале (та же, что в Tk-панелях)."""
    try:
        return _state.utils.calculate_grade(score)
    except Exception:
        return Utils.calculate_grade(score)


def _combo_style() -> str:
    return f"""
        QComboBox, QDateEdit {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            border-radius: 8px;
            padding: 4px 10px;
            font-size: 13px;
            color: {Theme.TEXT_PRIMARY};
            min-height: 26px;
        }}
        QComboBox:hover, QDateEdit:hover {{ border-color: {Theme.PRIMARY}; }}
        QComboBox QAbstractItemView {{
            background-color: {Theme.BG_PANEL};
            border: 1px solid {Theme.BORDER};
            selection-background-color: {Theme.PRIMARY_LIGHT};
            selection-color: {Theme.TEXT_PRIMARY};
        }}
    """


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
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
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
        self.class_combo.setStyleSheet(_combo_style())
        filters.addWidget(self.class_combo)

        filters.addSpacing(8)
        filters.addWidget(filter_label("Период с:"))
        self.start_edit = QDateEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_edit.setFixedHeight(34)
        self.start_edit.setStyleSheet(_combo_style())
        filters.addWidget(self.start_edit)

        filters.addWidget(filter_label("по:"))
        self.end_edit = QDateEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_edit.setFixedHeight(34)
        self.end_edit.setStyleSheet(_combo_style())
        filters.addWidget(self.end_edit)

        filters.addStretch()

        self.show_btn = QPushButton("Показать")
        self.show_btn.setCursor(Qt.PointingHandCursor)
        self.show_btn.setFixedHeight(34)
        self.show_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(self.show_btn, "fa5s.sync-alt", "white", 14)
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
        values: list[str] = []
        try:
            if _state.utils is not None:
                values = list(
                    _state.utils.load_class_list(
                        academic_year=_state.current_academic_year or None
                    )
                )
        except Exception:
            values = []
        if not values or values == ["Нет данных"]:
            try:
                values = test_history_repo.existing_classes(
                    _db_path(), _state.current_academic_year or None
                )
            except Exception:
                values = []
        if not values:
            values = ["Нет данных"]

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
            data = load_class_dynamics(_db_path(), klass, start, end)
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

        fig.suptitle(
            f"Динамика баллов: {klass} класс",
            fontsize=15,
            fontweight="bold",
            color=Theme.TEXT_PRIMARY,
            y=0.995,
        )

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
            ax.set_ylim(-1, 13)
            ax.set_yticks(range(0, 13))
            ax.set_yticklabels(range(0, 13), fontsize=10)
            ax.tick_params(axis="x", rotation=30, labelsize=9, pad=5)
            ax.grid(True, color=Theme.BORDER, linestyle="--", alpha=0.8)
            ax.set_axisbelow(True)
            ax.legend(loc="upper right", fontsize=10)

        fig.subplots_adjust(
            left=0.09,
            right=0.97,
            top=0.88,
            bottom=0.14,
            hspace=0.6,
        )

        canvas.setFixedHeight(int(height_inches * 100) + 30)
        canvas.setMinimumWidth(600)

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 10, 10, 10)
        card_layout.addWidget(canvas)
        self.chart_layout.addWidget(card)
        self.chart_layout.addStretch()


__all__ = ["ClassDynamicsPage"]
