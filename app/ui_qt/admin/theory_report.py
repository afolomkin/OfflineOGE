"""Раздел «Отчёт по теории» Qt-админки.

Порт Tk-панели `app/stats/theory_report.py`: открытия подсказок
по заданиям — «По классу» (задания, открытия, ученики, сессии, среднее)
и «Индивидуально». Данные из test_history за выбранный период,
экспорт CSV, цветовая индикация интенсивности.
"""

from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import test_history_repo
from app.stats import scope
from app.stats.data.task_slots import task_count_for_records
from app.ui_qt.common import btn_style
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    empty_state,
    page_background,
    stats_table,
)
from app.ui_qt.theme import Theme


INTENSITY_COLORS = {
    "high": QColor("#BE123C"),
    "medium": QColor("#B45309"),
    "low": QColor("#047857"),
    "zero": QColor(Theme.TEXT_MUTED),
}


class TheoryReportPage(QWidget):
    """Отчёт по использованию теории: класс и ученик."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.db = db_path()
        self._records: list[dict] = []
        self._students_map: dict[str, list[str]] = {}
        self._last_rows: list[list[str]] = []
        self._last_headers: list[str] = []
        self._current_tab = "class"
        self._build_ui()
        self._load_data()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        layout.addWidget(
            build_header(
                "Отчёт по теории",
                "Открытия подсказок по заданиям — класс и ученик",
                "fa5s.book-open",
            )
        )

        tabs = QHBoxLayout()
        self.tab_class_btn = QPushButton("По классу")
        self.tab_class_btn.setCheckable(True)
        self.tab_class_btn.setChecked(True)
        self.tab_class_btn.setCursor(Qt.PointingHandCursor)
        self.tab_class_btn.clicked.connect(lambda: self._switch_tab("class"))
        self.tab_student_btn = QPushButton("Индивидуально")
        self.tab_student_btn.setCheckable(True)
        self.tab_student_btn.setCursor(Qt.PointingHandCursor)
        self.tab_student_btn.clicked.connect(lambda: self._switch_tab("student"))
        self._sync_tab_styles()
        tabs.addWidget(self.tab_class_btn)
        tabs.addWidget(self.tab_student_btn)
        tabs.addStretch()
        refresh_btn = QPushButton("Обновить")
        refresh_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color:"
            f" {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER};"
            f" border-radius: 8px; padding: 5px 12px; font-size: 13px; }}"
            f" QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        refresh_btn.clicked.connect(self._refresh)
        tabs.addWidget(refresh_btn)
        layout.addLayout(tabs)

        filter_frame, frow = build_filter_card()
        frow.addWidget(QLabel("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(self._on_class_changed)
        frow.addWidget(self.class_combo)
        self.student_label = QLabel("Ученик:")
        self.student_combo = QComboBox()
        self.student_combo.setStyleSheet(combo_style())
        self.student_combo.setMinimumWidth(220)
        frow.addWidget(self.student_label)
        frow.addWidget(self.student_combo)
        frow.addWidget(QLabel("С:"))
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setStyleSheet(combo_style())
        frow.addWidget(self.date_from)
        frow.addWidget(QLabel("По:"))
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setStyleSheet(combo_style())
        frow.addWidget(self.date_to)
        show_btn = QPushButton("Показать")
        show_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        show_btn.clicked.connect(self._run_report)
        frow.addWidget(show_btn)
        export_btn = QPushButton("Экспорт CSV")
        export_btn.setStyleSheet(btn_style("#34D399", "#10B981"))
        export_btn.clicked.connect(self._export_csv)
        frow.addWidget(export_btn)
        frow.addStretch()
        layout.addWidget(filter_frame)

        self.empty_label = empty_state(
            "Нажмите «Показать», чтобы построить отчёт по теории"
        )
        layout.addWidget(self.empty_label, 1)

        self.table = stats_table([])
        self.table.hide()
        layout.addWidget(self.table, 1)

        self.summary_label = QLabel("")
        self.summary_label.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(self.summary_label)

        self._current_tab = "class"
        self._sync_tab_visibility()

    def _sync_tab_styles(self) -> None:
        for button, checked in (
            (self.tab_class_btn, self._current_tab == "class"),
            (self.tab_student_btn, self._current_tab == "student"),
        ):
            button.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {'#2563EB' if checked else Theme.BG_CARD};
                    color: {'white' if checked else Theme.TEXT_PRIMARY};
                    border: 1px solid {Theme.BORDER}; border-radius: 8px;
                    padding: 6px 16px; font-size: 13px; font-weight: bold;
                }}
                """
            )

    def _sync_tab_visibility(self) -> None:
        is_student = self._current_tab == "student"
        self.student_label.setVisible(is_student)
        self.student_combo.setVisible(is_student)

    def _switch_tab(self, key: str) -> None:
        if key == self._current_tab:
            return
        self._current_tab = key
        self._sync_tab_styles()
        self._sync_tab_visibility()

    # ---------------------------------------------------------------- data
    def _load_data(self) -> None:
        date_from, date_to = scope.admin_period_iso()
        self._records = list(
            test_history_repo.iter_records(
                self.db, date_from=date_from, date_to=date_to
            )
        )
        classes_set: dict[str, set[str]] = {}
        for rec in self._records:
            klass = rec.get("klass", "").strip()
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            if not klass or not fio:
                continue
            classes_set.setdefault(klass, set()).add(fio)
        self._students_map = {k: sorted(v) for k, v in classes_set.items()}

        current = self.class_combo.currentText()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(sorted(classes_set))
        if current in classes_set:
            self.class_combo.setCurrentText(current)
        elif classes_set:
            default = scope.pick_default_class(sorted(classes_set))
            if default:
                self.class_combo.setCurrentText(default)
        self.class_combo.blockSignals(False)
        self._on_class_changed()

        start, end = scope.admin_period()
        self.date_from.setDate(QDate(start.year, start.month, start.day))
        self.date_to.setDate(QDate(end.year, end.month, end.day))

    def _on_class_changed(self) -> None:
        students = self._students_map.get(self.class_combo.currentText(), [])
        self.student_combo.blockSignals(True)
        self.student_combo.clear()
        self.student_combo.addItems(students)
        self.student_combo.blockSignals(False)

    def _refresh(self) -> None:
        self._load_data()
        self._clear_results()

    def _clear_results(self) -> None:
        self.table.hide()
        self.empty_label.show()
        self.table.clear()
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        self.summary_label.setText("")
        self._last_rows = []
        self._last_headers = []

    @staticmethod
    def _extract_per_task_theory(rec: dict, task_count: int) -> dict[int, int]:
        tasks = rec.get("tasks") or {}
        per_task: dict[int, int] = {}
        for i in range(1, task_count + 1):
            slot = tasks.get(str(i)) or {}
            if not isinstance(slot, dict):
                per_task[i] = 0
                continue
            try:
                per_task[i] = int(slot.get("theory_used", 0) or 0)
            except (TypeError, ValueError):
                per_task[i] = 0
        per_task_sum = sum(per_task.values())
        theory_total = int(rec.get("theory_total", 0) or 0)
        if per_task_sum == 0 and theory_total > 0:
            base, extra = divmod(theory_total, task_count)
            for i in range(1, task_count + 1):
                per_task[i] = base + (1 if i <= extra else 0)
        return per_task

    def _task_count(self) -> int:
        """Число заданий профиля, расширенное номерами из самих записей."""
        return task_count_for_records(self._records)

    def _period(self) -> tuple | None:
        return (
            self.date_from.date(),
            self.date_to.date(),
        )

    def _record_in_period(self, rec: dict, d_from, d_to) -> bool:
        try:
            rec_date = datetime.strptime(rec.get("test_date", "").strip(), "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return False
        q = QDate(rec_date.year, rec_date.month, rec_date.day)
        return d_from <= q <= d_to

    # ------------------------------------------------------------- отчёты
    def _run_report(self) -> None:
        if self._current_tab == "class":
            self._report_class()
        else:
            self._report_student()

    def _report_class(self) -> None:
        self._clear_results()
        klass = self.class_combo.currentText().strip()
        if not klass:
            return
        d_from, d_to = self._period()
        task_count = self._task_count()

        agg = {i: {"total": 0, "students": set(), "sessions": 0} for i in range(1, task_count + 1)}
        total_theory = 0
        total_sessions = 0

        for rec in self._records:
            if rec.get("klass", "").strip() != klass:
                continue
            if not self._record_in_period(rec, d_from, d_to):
                continue
            fio = f"{rec.get('lname', '')} {rec.get('fname', '')}".strip()
            total_sessions += 1
            total_theory += int(rec.get("theory_total", 0) or 0)
            per_task = self._extract_per_task_theory(rec, task_count)
            for i in range(1, task_count + 1):
                if per_task[i] > 0:
                    agg[i]["total"] += per_task[i]
                    agg[i]["students"].add(fio)
                    agg[i]["sessions"] += 1

        headers = ["Задание", "Всего открытий", "Уч-ков", "Сессий", "Среднее на уч-ка"]
        rows = []
        for i in range(1, task_count + 1):
            d = agg[i]
            n_students = len(d["students"])
            avg = f"{d['total'] / n_students:.1f}" if n_students else "0"
            rows.append([f"Задание {i}", str(d["total"]), str(n_students), str(d["sessions"]), avg])

        self._show_table(headers, rows, 1)
        self.summary_label.setText(
            f"Класс {klass}  |  Тестов: {total_sessions}  |  "
            f"Всего открытий теории: {total_theory}"
        )

    def _report_student(self) -> None:
        self._clear_results()
        klass = self.class_combo.currentText().strip()
        fio = self.student_combo.currentText().strip()
        if not klass or not fio:
            return
        d_from, d_to = self._period()
        task_count = self._task_count()

        agg = {i: {"total": 0, "sessions": 0} for i in range(1, task_count + 1)}
        total_theory = 0
        total_sessions = 0

        for rec in self._records:
            if rec.get("klass", "").strip() != klass:
                continue
            if f"{rec.get('lname', '')} {rec.get('fname', '')}".strip() != fio:
                continue
            if not self._record_in_period(rec, d_from, d_to):
                continue
            total_sessions += 1
            total_theory += int(rec.get("theory_total", 0) or 0)
            per_task = self._extract_per_task_theory(rec, task_count)
            for i in range(1, task_count + 1):
                if per_task[i] > 0:
                    agg[i]["total"] += per_task[i]
                    agg[i]["sessions"] += 1

        headers = ["Задание", "Всего открытий", "Тестов с открытием", "Среднее на тест"]
        rows = []
        for i in range(1, task_count + 1):
            d = agg[i]
            avg = f"{d['total'] / total_sessions:.1f}" if total_sessions else "0"
            rows.append([f"Задание {i}", str(d["total"]), str(d["sessions"]), avg])

        self._show_table(headers, rows, 1)
        self.summary_label.setText(
            f"{fio}  |  Тестов: {total_sessions}  |  Всего открытий теории: {total_theory}"
        )

    def _show_table(self, headers: list[str], rows: list[list[str]], value_col: int) -> None:
        self.empty_label.hide()
        self.table.show()
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        for col, width in enumerate((100, 150, 100, 100)[: max(0, len(headers) - 1)]):
            self.table.setColumnWidth(col, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        max_total = max((int(r[value_col]) for r in rows), default=1) or 1
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            total = int(row[value_col])
            ratio = total / max_total
            if total == 0:
                color = INTENSITY_COLORS["zero"]
            elif ratio >= 0.66:
                color = INTENSITY_COLORS["high"]
            elif ratio >= 0.33:
                color = INTENSITY_COLORS["medium"]
            else:
                color = INTENSITY_COLORS["low"]
            for col, value in enumerate(row):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter)
                item.setForeground(color)
                self.table.setItem(row_idx, col, item)
        self._last_rows = rows
        self._last_headers = headers

    def _export_csv(self) -> None:
        if not self._last_rows:
            QMessageBox.information(
                self, "Экспорт", "Нет данных для экспорта. Сначала нажмите «Показать»."
            )
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", "", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(self._last_headers)
                writer.writerows(self._last_rows)
            QMessageBox.information(self, "Экспорт", f"Отчёт сохранён:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить: {exc}")
