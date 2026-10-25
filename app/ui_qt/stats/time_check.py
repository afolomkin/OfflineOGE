"""Qt-страница «Проверка времени».

Повторяет legacy-окно ``app/editors/time_check.py`` в объёме MVP:
таблица времени решения каждого задания с подсветкой подозрительно
быстрых ответов (порог в минутах задаётся учителем).
"""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.subject_profile import current_profile
from app.stats import scope
from app.stats.data.time_check import TimeCheckRow, load_time_check
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    stats_table,
)
from app.ui_qt.theme import Theme

# Цвета ячеек — как в legacy: быстро+неверно и просто быстро.
FAST_WRONG_BG = "#E6B0AA"
FAST_RIGHT_BG = Theme.DANGER

def _table_headers(num_tasks: int) -> list[str]:
    return (
        ["№", "Вариант", "Фамилия Имя", "Оценка", "Дата"]
        + [str(index) for index in range(1, num_tasks + 1)]
        + ["Общее время", "Сумма", "Теория"]
    )


def _qdate_to_date(value: QDate) -> datetime.date:
    return datetime.date(value.year(), value.month(), value.day())


class TimeCheckPage(QWidget):
    """Повторяет окно `TimeCheckWindow` на Qt (MVP, как страница)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._num_tasks = current_profile().task_count
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Проверка времени",
                "Контроль времени выполнения заданий и подозрительно быстрых ответов",
                "fa5s.clock",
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

        filters.addSpacing(8)
        filters.addWidget(filter_label("Порог (мин):"))
        self.threshold_edit = QLineEdit("1.0")
        self.threshold_edit.setFixedWidth(70)
        self.threshold_edit.setFixedHeight(34)
        self.threshold_edit.setStyleSheet(combo_style())
        filters.addWidget(self.threshold_edit)

        filters.addStretch()
        show_btn = QPushButton("Показать таблицу")
        show_btn.setCursor(Qt.PointingHandCursor)
        show_btn.setFixedHeight(34)
        show_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        set_icon(show_btn, "fa5s.table", "white", 14)
        show_btn.clicked.connect(self.refresh)
        filters.addWidget(show_btn)

        # Легенда
        legend = QLabel(
            f"<span style='color:{FAST_WRONG_BG};font-size:14px'>■</span> быстро неверно"
            "&nbsp;&nbsp;&nbsp;"
            f"<span style='color:{FAST_RIGHT_BG};font-size:14px'>■</span> быстро верно"
        )
        legend.setStyleSheet(f"color: {Theme.TEXT_TERTIARY}; background: transparent;")
        filters.addWidget(legend)
        outer.addWidget(filter_card)

        self.table = stats_table(_table_headers(self._num_tasks))
        self._apply_table_layout()
        outer.addWidget(self.table, 1)

    def _apply_table_layout(self) -> None:
        table = self.table
        table.setColumnCount(5 + self._num_tasks + 3)
        table.setHorizontalHeaderLabels(_table_headers(self._num_tasks))
        table.setColumnWidth(0, 40)
        table.setColumnWidth(1, 80)
        table.setColumnWidth(2, 200)
        table.setColumnWidth(3, 70)
        table.setColumnWidth(4, 90)
        for column in range(5, 5 + self._num_tasks):
            table.setColumnWidth(column, 55)
        table.setColumnWidth(5 + self._num_tasks, 90)      # Общее время
        table.setColumnWidth(5 + self._num_tasks + 1, 60)  # Сумма
        table.setColumnWidth(5 + self._num_tasks + 2, 64)  # Теория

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

    def refresh(self) -> None:
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self.table.setRowCount(0)
            return

        try:
            threshold = float(self.threshold_edit.text().strip() or "1.0")
        except ValueError:
            QMessageBox.warning(
                self, "Ошибка", "Проверьте формат даты и число порога."
            )
            return

        start = _qdate_to_date(self.start_edit.date())
        end = _qdate_to_date(self.end_edit.date())
        try:
            rows = load_time_check(db_path(), klass, start, end)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return

        if not rows:
            self.table.setRowCount(0)
            self.table.setRowCount(1)
            self.table.setSpan(0, 0, 1, self.table.columnCount())
            self.table.setItem(0, 0, QTableWidgetItem("Записей не найдено."))
            return

        self._num_tasks = len(rows[0].times)
        self._apply_table_layout()
        self.table.clearSpans()
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = [
                str(row_index + 1),
                str(row.test_id),
                row.fio,
                str(row.grade),
                row.record_date.strftime("%Y-%m-%d"),
            ]
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == 2:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.table.setItem(row_index, column, item)

            for index in range(self._num_tasks):
                time_value = row.times[index]
                is_too_fast = 0 < time_value < threshold
                text = str(time_value)
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                if is_too_fast and not row.solved[index]:
                    item.setBackground(QColor(FAST_WRONG_BG))
                    item.setForeground(QColor("black"))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                elif is_too_fast:
                    item.setBackground(QColor(FAST_RIGHT_BG))
                    item.setForeground(QColor("white"))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(row_index, 5 + index, item)

            total_item = QTableWidgetItem(f"{row.correct_time_sum:.2f}")
            font = total_item.font()
            font.setBold(True)
            total_item.setFont(font)
            total_column = 5 + self._num_tasks
            self.table.setItem(row_index, total_column, total_item)
            self.table.setItem(
                row_index, total_column + 1, QTableWidgetItem(str(row.total))
            )
            self.table.setItem(
                row_index,
                total_column + 2,
                QTableWidgetItem(str(row.theory_total)),
            )


__all__ = ["TimeCheckPage"]
