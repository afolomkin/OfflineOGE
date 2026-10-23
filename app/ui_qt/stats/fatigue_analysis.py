"""Qt-страница «Анализ утомляемости».

Повторяет Tk-панель ``app/stats/fatigue_analysis.py`` в объёме MVP:
двойной график «время выполнения / количество ошибок» по датам для
выбранных учеников. Список учеников — чекбоксы в прокручиваемой панели.
"""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.teacher_reports import load_fatigue_data
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
    chart_color,
)
from app.ui_qt.theme import Theme


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


class FatigueAnalysisPage(QWidget):
    """Повторяет Tk-панель `FatigueAnalysisPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Анализ утомляемости",
                "Время выполнения и количество ошибок по датам",
                "fa5s.battery-quarter",
            )
        )

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setStyleSheet("QSplitter::handle { background: transparent; }")

        filter_panel = QFrame()
        apply_card(filter_panel, 12)
        panel = QVBoxLayout(filter_panel)
        panel.setContentsMargins(14, 14, 14, 14)
        panel.setSpacing(6)

        panel.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(self._on_class_changed)
        panel.addWidget(self.class_combo)

        panel.addWidget(filter_label("Период:"))
        self.start_edit = QDateEdit()
        self.end_edit = QDateEdit()
        for edit in (self.start_edit, self.end_edit):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setFixedHeight(34)
            edit.setStyleSheet(combo_style())
        row = QHBoxLayout()
        row.addWidget(self.start_edit, 1)
        row.addWidget(self.end_edit, 1)
        panel.addLayout(row)

        select_row = QHBoxLayout()
        select_all_btn = QPushButton("Все")
        select_all_btn.setFixedHeight(28)
        select_all_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        select_all_btn.clicked.connect(lambda: self._set_all_checked(True))
        clear_btn = QPushButton("Снять")
        clear_btn.setFixedHeight(28)
        clear_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        clear_btn.clicked.connect(lambda: self._set_all_checked(False))
        select_row.addWidget(select_all_btn)
        select_row.addWidget(clear_btn)
        select_row.addStretch()
        panel.addLayout(select_row)

        self.students_scroll = QScrollArea()
        self.students_scroll.setWidgetResizable(True)
        self.students_scroll.setFrameShape(QFrame.NoFrame)
        self.students_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        self.students_holder = QWidget()
        self.students_holder.setStyleSheet("background: transparent;")
        self.students_layout = QVBoxLayout(self.students_holder)
        self.students_layout.setContentsMargins(0, 0, 0, 0)
        self.students_layout.setSpacing(2)
        self.students_scroll.setWidget(self.students_holder)
        panel.addWidget(self.students_scroll, 1)

        build_btn = QPushButton("Построить график")
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setFixedHeight(34)
        build_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(build_btn, "fa5s.chart-line", "white", 14)
        build_btn.clicked.connect(self.refresh)
        panel.addWidget(build_btn)
        splitter.addWidget(filter_panel)

        chart_page = QWidget()
        chart_page.setStyleSheet("background: transparent;")
        chart_layout = QVBoxLayout(chart_page)
        chart_layout.setContentsMargins(0, 0, 0, 0)
        chart_layout.setSpacing(8)
        self.info_label = QLabel("")
        self.info_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        chart_layout.addWidget(self.info_label)
        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(0)
        chart_layout.addWidget(self.chart_holder, 1)
        splitter.addWidget(chart_page)

        splitter.setStretchFactor(1, 1)
        outer.addWidget(splitter, 1)

    def _init_defaults(self) -> None:
        values = load_class_list()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        start, end = scope.admin_period()
        self.start_edit.setDate(QDate(start.year, start.month, start.day))
        self.end_edit.setDate(QDate(end.year, end.month, end.day))
        self._on_class_changed()

    def _on_class_changed(self) -> None:
        klass = self.class_combo.currentText().strip()
        while self.students_layout.count():
            item = self.students_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not klass or klass == "Нет данных":
            return
        try:
            from app.core.data_manager import read_students_from_db

            students = [
                f"{s['lname']} {s['fname']}".strip()
                for s in read_students_from_db(
                    db_path(), academic_year=_year()
                )
                if str(s.get("klass", "") or "").strip() == klass
            ]
        except Exception:
            students = []
        for name in sorted(set(students)):
            check = QCheckBox(name)
            check.setStyleSheet(
                f"color: {Theme.TEXT_SECONDARY}; font-size: 12px; background: transparent;"
            )
            self.students_layout.addWidget(check)
        self.students_layout.addStretch()

    def _set_all_checked(self, value: bool) -> None:
        for index in range(self.students_layout.count()):
            widget = self.students_layout.itemAt(index).widget()
            if isinstance(widget, QCheckBox):
                widget.setChecked(value)

    def _selected_students(self) -> set[str]:
        result = set()
        for index in range(self.students_layout.count()):
            widget = self.students_layout.itemAt(index).widget()
            if isinstance(widget, QCheckBox) and widget.isChecked():
                result.add(widget.text())
        return result

    def refresh(self) -> None:
        self._clear_chart()
        klass = self.class_combo.currentText().strip()
        selected = self._selected_students()
        if not klass or klass == "Нет данных" or not selected:
            self.info_label.setText("Не выбрано ни одного ученика")
            self.chart_layout.addWidget(empty_state("Выберите класс и учеников"))
            self.chart_layout.addStretch()
            return

        start = _qdate_to_date(self.start_edit.date())
        end = _qdate_to_date(self.end_edit.date())
        try:
            data, error = load_fatigue_data(db_path(), klass, start, end, selected)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return
        if error or data is None:
            self.info_label.setText(error or "")
            self.chart_layout.addWidget(empty_state(error or "Нет данных"))
            self.chart_layout.addStretch()
            return

        self.info_label.setText(f"Учеников: {len(data)} | Период: {start} — {end}")

        fig, canvas = make_figure()
        fig.set_size_inches(13, 6)
        ax1 = fig.add_subplot(111)
        ax2 = ax1.twinx()

        for index, (fio, points) in enumerate(sorted(data.items())):
            color = chart_color(index)
            dates = [p.record_date for p in points]
            durations = [p.duration_minutes for p in points]
            errors = [p.errors for p in points]

            valid = [(d, v) for d, v in zip(dates, durations) if v is not None]
            if valid:
                d_dur, v_dur = zip(*valid)
                ax1.plot(d_dur, v_dur, "o-", color=color, markersize=5, linewidth=1.5, alpha=0.8)
                ax1.annotate(
                    fio, xy=(d_dur[-1], v_dur[-1]),
                    xytext=(5, 0), textcoords="offset points",
                    fontsize=7, fontweight="bold", color=color, va="center",
                )
            ax2.plot(dates, errors, "s--", color=color, markersize=4, linewidth=1, alpha=0.5)

        ax1.set_xlabel("Дата")
        ax1.set_ylabel("Время выполнения (мин)", color=Theme.PRIMARY)
        ax2.set_ylabel("Количество ошибок", color=Theme.DANGER)
        ax1.tick_params(axis="y", labelcolor=Theme.PRIMARY)
        ax2.tick_params(axis="y", labelcolor=Theme.DANGER)
        ax1.set_title(f"Анализ утомляемости — {klass} класс", fontweight="bold")
        ax1.grid(True, linestyle="--", alpha=0.7, color=Theme.BORDER)
        ax1.set_axisbelow(True)
        for spine in ("top",):
            ax1.spines[spine].set_visible(False)
            ax2.spines[spine].set_visible(False)
        fig.tight_layout()

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.addWidget(canvas)
        canvas.setFixedHeight(480)
        self.chart_layout.addWidget(card)
        self.chart_layout.addStretch()

    def _clear_chart(self) -> None:
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()


def _year():
    from app import _state

    return _state.current_academic_year or None


__all__ = ["FatigueAnalysisPage"]
