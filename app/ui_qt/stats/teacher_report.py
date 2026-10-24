"""Qt-страница «Прогресс класса» (отчёт учителю).

Повторяет Tk-панель ``app/stats/teacher_report.py`` в объёме MVP:
тепловая карта сформированности навыков по неделям со слайдером.
Анимация «плей» и клики по ячейкам — позже.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.stats.data.teacher_reports import load_weekly_progress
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


class ClassProgressPage(QWidget):
    """Повторяет Tk-панель `ClassProgressPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data = None
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Прогресс класса",
                "Понедельная динамика сформированности навыков",
                "fa5s.clipboard-list",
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

        filters.addStretch()
        build_btn = QPushButton("Построить")
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setFixedHeight(34)
        build_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(build_btn, "fa5s.sync-alt", "white", 14)
        build_btn.clicked.connect(self.refresh)
        filters.addWidget(build_btn)
        outer.addWidget(filter_card)

        self.info_label = QLabel("")
        self.info_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        outer.addWidget(self.info_label)

        self.chart_holder = QWidget()
        self.chart_holder.setStyleSheet("background: transparent;")
        self.chart_layout = QVBoxLayout(self.chart_holder)
        self.chart_layout.setContentsMargins(0, 0, 0, 0)
        self.chart_layout.setSpacing(8)
        outer.addWidget(self.chart_holder, 1)

        controls = QHBoxLayout()
        self.play_btn = QPushButton("Пуск")
        self.play_btn.setCursor(Qt.PointingHandCursor)
        self.play_btn.setFixedHeight(30)
        self.play_btn.setFixedWidth(90)
        self.play_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        set_icon(self.play_btn, "fa5s.play", "white", 12)
        self.play_btn.clicked.connect(self._toggle_play)
        self.play_btn.setEnabled(False)
        controls.addWidget(self.play_btn)

        self.slider_label = QLabel("")
        self.slider_label.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent; min-width: 220px;"
        )
        controls.addWidget(self.slider_label)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(0)
        self.slider.valueChanged.connect(self._on_slider)
        controls.addWidget(self.slider, 1)
        outer.addLayout(controls)

    def _init_defaults(self) -> None:
        from app.stats import scope

        values = load_class_list()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.refresh()

    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._show_empty("Класс не выбран")
            return

        # Период — админ-настройки (как в legacy).
        from app.stats import scope

        date_from, date_to = scope.admin_period_iso()

        try:
            data, error = load_weekly_progress(db_path(), klass, date_from, date_to)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return

        if error or data is None:
            self._show_empty(error or "Нет данных")
            return

        self._data = data
        self.info_label.setText(
            f"Недель: {len(data.matrices)}, учеников: {len(data.students)}, "
            f"навыков: {len(data.skill_ids)}"
        )
        self.slider.setMaximum(max(0, len(data.matrices) - 1))
        self.slider.setValue(0)
        self.play_btn.setEnabled(len(data.matrices) > 1)
        self._draw_week(0)

    def _show_empty(self, text: str) -> None:
        self._data = None
        self.info_label.setText(text)
        self.slider.setMaximum(0)
        self.play_btn.setEnabled(False)
        self._stop_play()
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.chart_layout.addWidget(empty_state(text))
        self.chart_layout.addStretch()

    def _on_slider(self, value: int) -> None:
        if self._data is not None:
            self._draw_week(value)

    def _toggle_play(self) -> None:
        """Анимация понедельной динамики (как «плей» в legacy-панели)."""
        from PySide6.QtCore import QTimer

        if getattr(self, "_play_timer", None) is not None:
            self._stop_play()
            return
        if self._data is None or len(self._data.matrices) < 2:
            return
        self.play_btn.setText("Стоп")
        set_icon(self.play_btn, "fa5s.pause", "white", 12)
        timer = QTimer(self)
        timer.setInterval(1200)
        timer.timeout.connect(self._play_step)
        self._play_timer = timer
        timer.start()

    def _play_step(self) -> None:
        maximum = self.slider.maximum()
        if maximum <= 0:
            self._stop_play()
            return
        nxt = self.slider.value() + 1
        if nxt > maximum:
            nxt = 0
        self.slider.setValue(nxt)

    def _stop_play(self) -> None:
        timer = getattr(self, "_play_timer", None)
        if timer is not None:
            timer.stop()
            self._play_timer = None
        self.play_btn.setText("Пуск")
        set_icon(self.play_btn, "fa5s.play", "white", 12)

    def _clear_chart(self) -> None:
        while self.chart_layout.count():
            item = self.chart_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _draw_week(self, week_idx: int) -> None:
        data = self._data
        if data is None:
            return
        idx = max(0, min(week_idx, len(data.matrices) - 1))
        matrix = data.matrices[idx]

        self.slider_label.setText(
            f"Неделя {idx + 1}/{len(data.matrices)}: {data.week_labels[idx]}"
        )
        self._clear_chart()

        import matplotlib.pyplot as plt

        fig, canvas = make_figure()
        fig_height = max(4.0, len(data.students) * 0.4)
        fig.set_size_inches(13, fig_height)
        ax = fig.add_subplot(111)

        cmap = plt.cm.RdYlGn.copy()
        cmap.set_bad(Theme.BG_CARD)
        image = ax.imshow(
            matrix,
            aspect="auto",
            cmap=cmap,
            vmin=0,
            vmax=1,
            interpolation="nearest",
        )
        ax.set_yticks(range(len(data.students)))
        ax.set_yticklabels(data.students, fontsize=9)
        ax.set_title(
            f"Прогресс класса • Неделя {idx + 1}/{len(data.matrices)}: "
            f"{data.week_labels[idx]}",
            fontsize=13,
            fontweight="bold",
        )
        colorbar = fig.colorbar(image, ax=ax, shrink=0.7, pad=0.02)
        colorbar.set_label("Сформированность навыка", fontsize=9)
        fig.tight_layout()

        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.addWidget(canvas)
        canvas.setFixedHeight(int(fig_height * 100) + 40)
        self.chart_layout.addWidget(card)
        self.chart_layout.addStretch()


__all__ = ["ClassProgressPage"]
