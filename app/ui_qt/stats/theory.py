"""Qt-страницы «Анализ использования теории» и «График теории».

Повторяют Tk-панели ``app/stats/theory.py`` в объёме MVP:
сравнение открытий теории за два периода (таблица с трендами) и
график использования по дням для выбранных классов (гладкие/столбцы).
"""

from __future__ import annotations

import datetime

import numpy as np

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.stats import scope
from app.stats.data.theory import load_theory_daily, load_theory_summary
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    checkbox_style,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    make_figure,
    radio_style,
    stats_table,
)
from app.ui_qt.theme import Theme

TREND_COLORS = {
    "growth": "#047857",
    "decline": "#BE123C",
    "stable": Theme.TEXT_MUTED,
}


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


def _make_date_edit() -> QDateEdit:
    edit = QDateEdit()
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("yyyy-MM-dd")
    edit.setFixedHeight(34)
    edit.setStyleSheet(combo_style())
    return edit


class TheoryAnalysisPage(QWidget):
    """Повторяет Tk-панель `TheoryAnalysisPanel` на Qt (MVP)."""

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
                "Анализ использования теории",
                "Сколько раз ученики открывали теорию за два периода",
                "fa5s.book-open",
            )
        )

        filter_card, filters = QFrame(), QHBoxLayout()
        filter_card.setLayout(filters)
        apply_card(filter_card, 12)
        filters.setContentsMargins(16, 10, 16, 10)
        filters.setSpacing(8)

        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(100)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        filters.addWidget(self.class_combo)

        filters.addSpacing(8)
        filters.addWidget(filter_label("Период 1:"))
        filters.addWidget(filter_label("с:"))
        self.start1 = _make_date_edit()
        filters.addWidget(self.start1)
        filters.addWidget(filter_label("по:"))
        self.end1 = _make_date_edit()
        filters.addWidget(self.end1)

        filters.addSpacing(8)
        filters.addWidget(filter_label("Период 2:"))
        filters.addWidget(filter_label("с:"))
        self.start2 = _make_date_edit()
        filters.addWidget(self.start2)
        filters.addWidget(filter_label("по:"))
        self.end2 = _make_date_edit()
        filters.addWidget(self.end2)

        filters.addStretch()
        analyze_btn = QPushButton("Анализировать")
        analyze_btn.setCursor(Qt.PointingHandCursor)
        analyze_btn.setFixedHeight(34)
        analyze_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(analyze_btn, "fa5s.search", "white", 14)
        analyze_btn.clicked.connect(self.refresh)
        filters.addWidget(analyze_btn)
        outer.addWidget(filter_card)

        self.summary_label = QLabel("")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        outer.addWidget(self.summary_label)

        self.table = stats_table(
            ["ФИО", "Период 1 (открытий)", "Период 2 (открытий)", "Изменение", "Тренд"]
        )
        self.table.setColumnWidth(0, 300)
        for column in range(1, 5):
            self.table.setColumnWidth(column, 160)
        outer.addWidget(self.table, 1)

    def _init_defaults(self) -> None:
        from app.ui_qt.stats.common import load_class_list

        values = load_class_list()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        (start1, end1), (start2, end2) = scope.split_admin_period()
        for edit, value in (
            (self.start1, start1),
            (self.end1, end1),
            (self.start2, start2),
            (self.end2, end2),
        ):
            edit.setDate(QDate(value.year, value.month, value.day))
        self.refresh()

    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self.table.setRowCount(0)
            self.summary_label.setText("Класс не выбран")
            return

        try:
            summary = load_theory_summary(
                db_path(),
                klass,
                (
                    _qdate_to_date(self.start1.date()),
                    _qdate_to_date(self.end1.date()),
                ),
                (
                    _qdate_to_date(self.start2.date()),
                    _qdate_to_date(self.end2.date()),
                ),
            )
        except Exception as exc:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return

        if not summary.rows:
            self.table.setRowCount(0)
            self.summary_label.setText(f"Нет данных для класса {klass}")
            return

        self.table.setRowCount(len(summary.rows))
        for row_index, row in enumerate(summary.rows):
            if row.change > 0:
                trend, tag = "↑ Рост", "growth"
            elif row.change < 0:
                trend, tag = "↓ Снижение", "decline"
            else:
                trend, tag = "→ Без изменений", "stable"
            values = (
                row.fio,
                str(row.period1),
                str(row.period2),
                f"{row.change:+d}",
                trend,
            )
            color = QColor(TREND_COLORS[tag])
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == 0:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                else:
                    item.setForeground(color)
                self.table.setItem(row_index, column, item)
        self.table.resizeRowsToContents()

        self.summary_label.setText(
            f"Итого: Период 1 — {summary.total_p1} открытий, "
            f"Период 2 — {summary.total_p2} открытий | "
            f"Рост: {summary.growth_count}, Снижение: {summary.decline_count}, "
            f"Без изменений: {len(summary.rows) - summary.growth_count - summary.decline_count}"
        )


class TheoryGraphPage(QWidget):
    """Повторяет Tk-панель `TheoryGraphPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._class_checks: dict[str, QCheckBox] = {}
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "График теории",
                "Использование подсказок по классам за два периода",
                "fa5s.book",
            )
        )

        classes_card, classes_row = QFrame(), QHBoxLayout()
        classes_card.setLayout(classes_row)
        apply_card(classes_card, 12)
        classes_row.setContentsMargins(16, 10, 16, 10)
        classes_row.setSpacing(8)
        classes_row.addWidget(filter_label("Выбери классы:"))
        self.classes_holder = QHBoxLayout()
        classes_row.addLayout(self.classes_holder, 1)
        outer.addWidget(classes_card)

        periods_card, periods_row = QFrame(), QHBoxLayout()
        periods_card.setLayout(periods_row)
        apply_card(periods_card, 12)
        periods_row.setContentsMargins(16, 10, 16, 10)
        periods_row.setSpacing(8)
        periods_row.addWidget(filter_label("Период 1:"))
        self.start1 = _make_date_edit()
        periods_row.addWidget(self.start1)
        periods_row.addWidget(filter_label("по:"))
        self.end1 = _make_date_edit()
        periods_row.addWidget(self.end1)
        periods_row.addSpacing(16)
        periods_row.addWidget(filter_label("Период 2:"))
        self.start2 = _make_date_edit()
        periods_row.addWidget(self.start2)
        periods_row.addWidget(filter_label("по:"))
        self.end2 = _make_date_edit()
        periods_row.addWidget(self.end2)
        outer.addWidget(periods_card)

        controls_card, controls_row = QFrame(), QHBoxLayout()
        controls_card.setLayout(controls_row)
        apply_card(controls_card, 12)
        controls_row.setContentsMargins(16, 10, 16, 10)
        controls_row.setSpacing(12)

        self.smooth_radio = QRadioButton("Гладкие кривые")
        self.bar_radio = QRadioButton("Гистограмма")
        self.smooth_radio.setChecked(True)
        self.show_sum = QCheckBox("Сумма нажатий")
        self.show_sum.setChecked(True)
        self.smooth_radio.setStyleSheet(radio_style())
        self.bar_radio.setStyleSheet(radio_style())
        self.show_sum.setStyleSheet(checkbox_style())
        for widget in (self.smooth_radio, self.bar_radio, self.show_sum):
            controls_row.addWidget(widget)
        save_btn = QPushButton("Сохранить PNG")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setFixedHeight(34)
        save_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        set_icon(save_btn, "fa5s.download", Theme.TEXT_SECONDARY, 14)
        save_btn.clicked.connect(self._save_png)
        controls_row.addWidget(save_btn)

        controls_row.addStretch()
        build_btn = QPushButton("Построить график")
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setFixedHeight(34)
        build_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(build_btn, "fa5s.chart-area", "white", 14)
        build_btn.clicked.connect(self.refresh)
        controls_row.addWidget(build_btn)
        outer.addWidget(controls_card)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(10)
        self.scroll.setWidget(self.chart_holder)
        outer.addWidget(self.scroll, 1)

    def _init_defaults(self) -> None:
        classes: list[str] = []
        try:
            classes = list(
                _existing_classes(db_path(), _state.current_academic_year or None)
            )
        except Exception:
            classes = []
        for cls in classes[:10]:
            check = QCheckBox(f"Класс {cls}")
            check.setStyleSheet(checkbox_style())
            self.classes_holder.addWidget(check)
            self._class_checks[cls] = check
        default = scope.pick_default_class(classes)
        if default in self._class_checks:
            self._class_checks[default].setChecked(True)

        (start1, end1), (start2, end2) = scope.split_admin_period()
        for edit, value in (
            (self.start1, start1),
            (self.end1, end1),
            (self.start2, start2),
            (self.end2, end2),
        ):
            edit.setDate(QDate(value.year, value.month, value.day))

        self.refresh()

    def _save_png(self) -> None:
        """Сохранить текущие графики в PNG (как кнопка в legacy-панели)."""
        from PySide6.QtWidgets import QFileDialog

        selected_classes = [
            cls for cls, check in self._class_checks.items() if check.isChecked()
        ]
        if not selected_classes:
            QMessageBox.information(self, "Инфо", "Выбери классы!")
            return
        count = len(selected_classes)
        default_name = f"2периода_{count}_классов.png"
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить PNG", default_name, "PNG files (*.png)"
        )
        if not path:
            return
        try:
            self._export_figures(path)
            QMessageBox.information(self, "Успех", f"Сохранено:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка сохранения:\n{exc}")

    def _export_figures(self, path: str) -> None:
        """Отрисовать выбранные классы в PNG-файл."""
        start1 = _qdate_to_date(self.start1.date())
        end1 = _qdate_to_date(self.end1.date())
        start2 = _qdate_to_date(self.start2.date())
        end2 = _qdate_to_date(self.end2.date())
        use_smooth = self.smooth_radio.isChecked()
        show_sum = self.show_sum.isChecked()
        periods = (
            (start1, end1, f"Период 1: {start1.strftime('%d.%m')}-{end1.strftime('%d.%m')}"),
            (start2, end2, f"Период 2: {start2.strftime('%d.%m')}-{end2.strftime('%d.%m')}"),
        )
        selected_classes = [
            cls for cls, check in self._class_checks.items() if check.isChecked()
        ]
        fig, _canvas = make_figure()
        fig.set_size_inches(5 * len(periods), 4.8 * len(selected_classes))
        for row, klass in enumerate(selected_classes, 1):
            for col, (period_start, period_end, title) in enumerate(periods, 1):
                ax = fig.add_subplot(len(selected_classes), len(periods), (row - 1) * len(periods) + col)
                self._draw_class_data(
                    ax, klass, period_start, period_end, title, use_smooth, show_sum
                )
        fig.tight_layout()
        fig.savefig(path, dpi=300, bbox_inches="tight")

    def refresh(self) -> None:
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        selected_classes = [
            cls for cls, check in self._class_checks.items() if check.isChecked()
        ]
        if not selected_classes:
            self.chart_layout.addWidget(empty_state("Выбери классы!"))
            self.chart_layout.addStretch()
            return

        start1 = _qdate_to_date(self.start1.date())
        end1 = _qdate_to_date(self.end1.date())
        start2 = _qdate_to_date(self.start2.date())
        end2 = _qdate_to_date(self.end2.date())
        if start1 > end1 or start2 > end2:
            self.chart_layout.addWidget(
                empty_state("Ошибка даты: начало позже конца")
            )
            self.chart_layout.addStretch()
            return

        use_smooth = self.smooth_radio.isChecked()
        show_sum = self.show_sum.isChecked()

        periods = (
            (start1, end1, f"Период 1: {start1.strftime('%d.%m')}-{end1.strftime('%d.%m')}"),
            (start2, end2, f"Период 2: {start2.strftime('%d.%m')}-{end2.strftime('%d.%m')}"),
        )

        for klass in selected_classes:
            fig, canvas = make_figure()
            fig.set_size_inches(5 * len(periods), 4.8)
            for index, (period_start, period_end, title) in enumerate(periods, 1):
                ax = fig.add_subplot(1, len(periods), index)
                self._draw_class_data(ax, klass, period_start, period_end, title, use_smooth, show_sum)
            fig.tight_layout()

            card = QFrame()
            apply_card(card, 12)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 8, 8, 8)
            card_layout.addWidget(canvas)
            canvas.setFixedHeight(400)
            self.chart_layout.addWidget(card)
        self.chart_layout.addStretch()

    def _draw_class_data(
        self,
        ax,
        klass: str,
        start: datetime.date,
        end: datetime.date,
        title: str,
        use_smooth: bool,
        show_sum: bool,
    ) -> None:
        try:
            points = load_theory_daily(db_path(), klass, start, end)
        except Exception:
            points = []

        if not points:
            ax.text(
                0.5, 0.5, "Нет данных",
                ha="center", va="center", transform=ax.transAxes,
                fontsize=14, fontweight="bold", color=Theme.TEXT_MUTED,
            )
            ax.set_title(f"{klass} • {title}", fontsize=12)
            ax.set_xticks([])
            ax.set_yticks([])
            return

        dates = [point.record_date for point in points]
        no_hints = [point.no_hints for point in points]
        used_count = [point.used_count for point in points]
        used_sum = [point.used_sum for point in points]

        ax.set_xticks(range(len(dates)))
        ax.set_xticklabels(
            [day.strftime("%d.%m") for day in dates], rotation=45, ha="right", fontsize=8
        )
        total_nohints = sum(no_hints)
        total_count = sum(used_count)
        total_sum = sum(used_sum)

        x_range = range(len(dates))
        if use_smooth:
            if total_count > 0:
                ax.plot(
                    x_range, used_count, "o-",
                    color=Theme.WARNING, linewidth=2.5, markersize=7,
                    label=f"Нажали ({total_count})",
                )
                if show_sum and total_sum > 0:
                    ax.plot(
                        x_range, used_sum, "s-",
                        color=Theme.DANGER, linewidth=2.5, markersize=6,
                        label=f"Сумма ({total_sum})",
                    )
            if total_nohints > 0:
                ax.plot(
                    x_range, no_hints, "D-",
                    color=Theme.SUCCESS, linewidth=2.5, markersize=7,
                    label=f"Без ({total_nohints})",
                )
        else:
            x = np.arange(len(dates))
            width = 0.25
            if total_count > 0:
                ax.bar(
                    x, used_count, width,
                    label=f"Нажали ({total_count})", color=Theme.WARNING, alpha=0.9,
                )
                if show_sum and total_sum > 0:
                    ax.bar(
                        x + width, used_sum, width,
                        label=f"Сумма ({total_sum})", color=Theme.DANGER, alpha=0.9,
                    )
            if total_nohints > 0:
                offset = width if (show_sum and total_sum > 0) else 0
                ax.bar(
                    x + offset, no_hints, width,
                    label=f"Без ({total_nohints})", color=Theme.SUCCESS, alpha=0.9,
                )

        ax.legend(fontsize=8, frameon=False)
        ax.set_ylabel("Кол-во учеников", fontsize=10)
        ax.set_title(f"{klass} • {title}", fontsize=12)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.grid(True, axis="y", linestyle="--", alpha=0.6, color=Theme.BORDER)
        ax.set_axisbelow(True)


def _existing_classes(db_path: str, academic_year: str | None):
    from app.core import test_history_repo

    return test_history_repo.existing_classes(db_path, academic_year=academic_year)


__all__ = ["TheoryAnalysisPage", "TheoryGraphPage"]
