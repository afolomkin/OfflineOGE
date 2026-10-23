"""Qt-страница «Паттерны решений».

Повторяет Tk-панель ``app/stats/pattern_analysis.py`` в объёме MVP:
сводная гистограмма по типам сигналов и карточки учеников с
риск-уровнем, мини-графиком ошибок по заданиям и списком сигналов.
Отдельные окна детализации по типу сигнала — позже.
"""

from __future__ import annotations

import datetime

import numpy as np
from PySide6.QtCore import QDate, Qt, QTimer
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

from app.stats import scope
from app.stats.data.teacher_reports import load_pattern_data
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    chart_color,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
)
from app.ui_qt.theme import Theme

ISSUE_STYLE = {
    "recurring_error": ("🔄 ", Theme.DANGER),
    "too_fast": ("⚡ ", Theme.WARNING),
    "too_slow": ("🐢 ", Theme.PRIMARY),
}


def _risk(severity: int) -> tuple[str, str]:
    if severity >= 5:
        return "Высокий риск", Theme.DANGER
    if severity >= 3:
        return "Средний риск", Theme.WARNING
    return "Низкий риск", Theme.PRIMARY


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


class PatternAnalysisPage(QWidget):
    """Повторяет Tk-панель `PatternAnalysisPanel` на Qt (MVP)."""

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
                "Паттерны решений",
                "Повторяющиеся ошибки, подозрительно быстрые и долгие решения",
                "fa5s.project-diagram",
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
        filters.addWidget(filter_label("Период с:"))
        self.start_edit = QDateEdit()
        self.end_edit = QDateEdit()
        for edit in (self.start_edit, self.end_edit):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd")
            edit.setFixedHeight(34)
            edit.setStyleSheet(combo_style())
        filters.addWidget(self.start_edit)
        filters.addWidget(filter_label("по:"))
        filters.addWidget(self.end_edit)

        filters.addStretch()
        self.info_label = QLabel("")
        self.info_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        filters.addWidget(self.info_label)

        analyze_btn = QPushButton("Анализировать")
        analyze_btn.setCursor(Qt.PointingHandCursor)
        analyze_btn.setFixedHeight(34)
        analyze_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(analyze_btn, "fa5s.search", "white", 14)
        analyze_btn.clicked.connect(self.refresh)
        filters.addWidget(analyze_btn)
        outer.addWidget(filter_card)

        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(0)
        outer.addWidget(self.chart_holder)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.holder = QWidget()
        self.holder.setStyleSheet("background: transparent;")
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        self.holder_layout.setSpacing(8)
        self.scroll.setWidget(self.holder)
        outer.addWidget(self.scroll, 2)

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
        self.refresh()

    def _clear(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def refresh(self) -> None:
        self._clear(self.holder_layout)
        self._clear(self.chart_layout)
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self.info_label.setText("Класс не выбран")
            return

        start = _qdate_to_date(self.start_edit.date())
        end = _qdate_to_date(self.end_edit.date())
        try:
            data, error = load_pattern_data(
                db_path(), klass, start.isoformat(), end.isoformat()
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return
        if error or data is None:
            self.info_label.setText(error or "")
            self.chart_layout.addWidget(empty_state(error or "Нет данных"))
            self.chart_layout.addStretch()
            return

        results = data["results"]
        with_issues = [r for r in results if r.issues]
        clean = data["total_students"] - len(with_issues)
        self.info_label.setText(
            f"Учеников: {data['total_students']}, с паттернами: {len(with_issues)}, без: {clean}"
        )

        self._draw_summary(results, klass, start, end)

        title = QLabel(f"Подробно по ученикам — {klass} класс")
        title.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        self.holder_layout.addWidget(title)

        if not with_issues:
            ok = QLabel("✓ Паттернов не выявлено. Все ученики решают стабильно.")
            ok.setStyleSheet(
                f"font-size: 14px; color: {Theme.SUCCESS}; background: transparent; padding: 24px;"
            )
            ok.setAlignment(Qt.AlignCenter)
            self.holder_layout.addWidget(ok)
            self.holder_layout.addStretch()
            return

        for result in with_issues:
            self._add_student_card(result)
        self.holder_layout.addStretch()

    def _draw_summary(self, results, klass: str, start, end) -> None:
        types = ("recurring_error", "too_slow", "too_fast")
        titles = {
            "recurring_error": "Повторяющиеся ошибки",
            "too_slow": "Слишком долго",
            "too_fast": "Подозрительно быстро",
        }
        colors = {
            "recurring_error": Theme.DANGER,
            "too_slow": Theme.PRIMARY,
            "too_fast": Theme.WARNING,
        }
        counts = {
            issue_type: sum(
                1 for r in results if any(i.type == issue_type for i in r.issues)
            )
            for issue_type in types
        }

        fig, canvas = make_figure()
        fig.set_size_inches(11, 3.2)
        ax = fig.add_subplot(111)
        bars = ax.bar(
            [titles[t] for t in types],
            [counts[t] for t in types],
            color=[colors[t] for t in types],
            alpha=0.9,
        )
        for bar in bars:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height(),
                str(int(bar.get_height())),
                ha="center",
                va="bottom",
                fontsize=10,
                fontweight="bold",
            )
        ax.set_title(
            f"Ученики с сигналами — {klass} класс ({start} — {end})",
            fontsize=12,
            fontweight="bold",
        )
        ax.set_ylabel("Учеников")
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.grid(True, axis="y", linestyle="--", alpha=0.6, color=Theme.BORDER)
        ax.set_axisbelow(True)
        fig.tight_layout()

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.addWidget(canvas)
        canvas.setFixedHeight(280)
        self.chart_layout.addWidget(card)

    def _add_student_card(self, result) -> None:
        level, color = _risk(result.severity)
        signals = len(result.issues)

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        header = QLabel(
            f"{result.fio}  •  {level}  •  {signals} сигнал(ов)"
        )
        header.setStyleSheet(
            f"background-color: {color}; color: white; font-size: 12px;"
            "font-weight: bold; padding: 8px 15px;"
        )
        card_layout.addWidget(header)

        # Мини-график: доля ошибок по заданиям
        fig, canvas = make_figure()
        fig.set_size_inches(10, 1.8)
        ax = fig.add_subplot(111)
        positions = sorted(result.error_rates.keys(), key=lambda p: int(p) if p.isdigit() else 0)
        values = [result.error_rates[pos] for pos in positions]
        ax.bar(range(len(positions)), values, color=chart_color(0), alpha=0.85)
        ax.set_xticks(range(len(positions)))
        ax.set_xticklabels(positions, fontsize=8)
        ax.set_ylim(0, 1)
        ax.set_yticks([0, 0.5, 1.0])
        ax.set_yticklabels(["0%", "50%", "100%"], fontsize=7)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        fig.tight_layout()

        chart_frame = QFrame()
        chart_frame.setStyleSheet("background: transparent;")
        chart_inner = QVBoxLayout(chart_frame)
        chart_inner.setContentsMargins(15, 8, 15, 0)
        chart_inner.addWidget(canvas)
        card_layout.addWidget(chart_frame)
        canvas.setFixedHeight(150)

        text_area = QFrame()
        text_area.setStyleSheet("background: transparent;")
        text_layout = QVBoxLayout(text_area)
        text_layout.setContentsMargins(15, 0, 15, 8)
        text_layout.setSpacing(2)
        for issue in result.issues:
            icon, issue_color = ISSUE_STYLE.get(
                issue.type, ("", Theme.TEXT_SECONDARY)
            )
            label = QLabel(icon + issue.detail)
            label.setStyleSheet(
                f"font-size: 10px; color: {issue_color}; background: transparent;"
            )
            text_layout.addWidget(label)
        card_layout.addWidget(text_area)

        self.holder_layout.addWidget(card)


__all__ = ["PatternAnalysisPage"]
