"""Раздел «Корректировка уровней» Qt-админки.

Порт Tk-панели `app/admin/level_recalc.py`: предпросмотр предложений
по изменению уровней заданий на основе результатов тестов за период
(>85% неудач → понизить, >85% успехов → повысить), применение после
подтверждения.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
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
from app.core.tasks_repository import list_tasks, update_task_level
from app.ui_qt.common import apply_card, ask_yes_no, btn_style
from app.ui_qt.stats.common import (
    checkbox_style,
    combo_style,
    db_path,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme


LEVEL_NAMES = {0: "лёгкий", 1: "средний", 2: "сложный"}


def _format_level(level) -> str:
    try:
        level_int = int(level)
    except (TypeError, ValueError):
        return str(level)
    name = LEVEL_NAMES.get(level_int)
    return f"{level_int} ({name})" if name is not None else str(level_int)


def _task_sort_key(row: dict):
    image_path = str(row.get("image_path") or "")
    return (image_path.split("/")[0] if "/" in image_path else "", image_path)


class LevelRecalcPage(QWidget):
    """Корректировка уровней по тестам за период."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db_path()
        self._rows: list[dict] = []
        self._changed_rows: list[dict] = []
        self._preview_period: tuple[str, str] | None = None
        self._build_ui()
        self._load_default_dates()
        self._update_preview()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = QFrame()
        apply_card(header, 14)
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 12, 20, 12)
        box = QVBoxLayout()
        t1 = QLabel("Корректировка уровней по тестам")
        t1.setStyleSheet(f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        t2 = QLabel(
            "Если в задании >85% неудач — предложение понизить уровень, "
            ">85% успехов — повысить. Уровни: 0 лёгкий, 1 средний, 2 сложный."
        )
        t2.setWordWrap(True)
        t2.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        box.addWidget(t1)
        box.addWidget(t2)
        h.addLayout(box, 1)
        layout.addWidget(header)

        period_frame = QFrame()
        apply_card(period_frame, 12)
        p = QHBoxLayout(period_frame)
        p.setContentsMargins(16, 10, 16, 10)
        p.addWidget(QLabel("Период: с"))
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setStyleSheet(combo_style())
        p.addWidget(self.date_from)
        p.addWidget(QLabel("по"))
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setStyleSheet(combo_style())
        p.addWidget(self.date_to)
        preview_btn = QPushButton("Показать предпросмотр")
        preview_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        preview_btn.clicked.connect(self._update_preview)
        p.addWidget(preview_btn)
        p.addSpacing(10)
        self.only_changes_check = QCheckBox("Только предлагаемые изменения")
        self.only_changes_check.setChecked(True)
        self.only_changes_check.setStyleSheet(checkbox_style())
        self.only_changes_check.toggled.connect(lambda _v: self._refresh_table())
        p.addWidget(self.only_changes_check)
        p.addStretch()
        layout.addWidget(period_frame)

        stats = QHBoxLayout()
        self.chip_tests, self.chip_tests_val = summary_chip("Тестов", "0")
        self.chip_changed, self.chip_changed_val = summary_chip(
            "Предложений", "0", "#D97706"
        )
        self.chip_tasks, self.chip_tasks_val = summary_chip("Заданий в банке", "0")
        for chip in (self.chip_tests, self.chip_changed, self.chip_tasks):
            stats.addWidget(chip)
        stats.addStretch()
        self.apply_btn = QPushButton("Изменить")
        self.apply_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#15803D"))
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self._apply_changes)
        stats.addWidget(self.apply_btn)
        layout.addLayout(stats)

        self.table = stats_table(
            ["Задание", "Успехов", "Всего", "% успеха", "Уровень", "Предложение"]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("Подготовка предварительного просмотра…")
        self.status_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        layout.addWidget(self.status_label)

    # ------------------------------------------------------------- данные
    def _load_default_dates(self) -> None:
        start = getattr(_state, "GRAPH_START_DATE", "") or ""
        end = getattr(_state, "GRAPH_END_DATE", "") or ""
        try:
            d = datetime.strptime(start, "%Y-%m-%d")
            self.date_from.setDate(QDate(d.year, d.month, d.day))
        except (TypeError, ValueError):
            self.date_from.setDate(QDate.currentDate().addMonths(-1))
        try:
            d = datetime.strptime(end, "%Y-%m-%d")
            self.date_to.setDate(QDate(d.year, d.month, d.day))
        except (TypeError, ValueError):
            self.date_to.setDate(QDate.currentDate())

    def _update_preview(self) -> None:
        start = self.date_from.date().toString("yyyy-MM-dd")
        end = self.date_to.date().toString("yyyy-MM-dd")
        if start > end:
            QMessageBox.critical(
                self, "Неверный период", "Дата начала не может быть позже даты окончания."
            )
            return
        try:
            records = list(
                test_history_repo.iter_records(self.db, date_from=start, date_to=end)
            )
            tasks = list_tasks(_state.filepath)
        except Exception as exc:
            self._rows = []
            self._changed_rows = []
            self._preview_period = None
            self._refresh_table()
            self.apply_btn.setEnabled(False)
            self._set_summary(0, 0, 0)
            self._set_status(f"Не удалось построить предпросмотр: {exc}", Theme.DANGER)
            return

        self._preview_period = (start, end)

        if not tasks:
            self._rows = []
            self._changed_rows = []
            self._refresh_table()
            self.apply_btn.setEnabled(False)
            self._set_summary(len(records), 0, 0)
            self._set_status(
                "В банке заданий нет записей. Сначала добавьте задания для тестов.",
                "#D97706",
            )
            return

        by_path = {str(t.get("image_path") or ""): t for t in tasks}
        by_basename = {
            os.path.basename(str(t.get("image_path") or "")): t for t in tasks
        }
        stats: dict[str, dict] = {}
        unmatched = 0

        for record in records:
            record_tasks = record.get("tasks") or {}
            if not isinstance(record_tasks, dict):
                continue
            for task_number, slot in record_tasks.items():
                if not isinstance(slot, dict):
                    continue
                image = slot.get("image")
                if not image:
                    continue
                image = str(image)
                task = by_path.get(image) or by_basename.get(os.path.basename(image))
                if task is None:
                    unmatched += 1
                    continue
                path = str(task.get("image_path") or "")
                bucket = stats.setdefault(
                    path, {"task": task, "image_path": path, "solved": 0, "unsolved": 0}
                )
                try:
                    is_solved = int(slot.get("is_solved", 0)) == 1
                except (TypeError, ValueError):
                    is_solved = bool(slot.get("is_solved", 0))
                if is_solved:
                    bucket["solved"] += 1
                else:
                    bucket["unsolved"] += 1

        rows = []
        changed = []
        for bucket in stats.values():
            task = bucket["task"]
            solved, unsolved = bucket["solved"], bucket["unsolved"]
            total = solved + unsolved
            if total <= 0:
                continue
            old_level = int(task.get("level", 0) or 0)
            new_level = old_level
            if unsolved / total > 0.85 and old_level > 0:
                new_level = old_level - 1
            elif solved / total > 0.85 and old_level < 2:
                new_level = old_level + 1
            path = bucket["image_path"]
            number = path.split("/", 1)[0] if "/" in path else ""
            row = {
                "number": number,
                "image_path": path,
                "solved": solved,
                "total": total,
                "percent": solved / total * 100,
                "old_level": old_level,
                "new_level": new_level,
            }
            rows.append(row)
            if new_level != old_level:
                changed.append(row)

        rows.sort(key=_task_sort_key)
        changed.sort(key=_task_sort_key)
        self._rows = rows
        self._changed_rows = changed
        self._set_summary(len(records), len(changed), len(tasks))
        self._refresh_table()
        if not rows:
            self._set_status(
                "За выбранный период нет данных о решениях заданий.", "#D97706"
            )
        elif changed:
            self.apply_btn.setEnabled(True)
            self._set_status(
                f"Отличий: {len(changed)} из {len(rows)} заданий с данными.", Theme.PRIMARY
            )
        else:
            self.apply_btn.setEnabled(False)
            self._set_status("Изменений не требуется — все уровни сбалансированы.", Theme.SUCCESS)

    def _refresh_table(self) -> None:
        rows = self._changed_rows if self.only_changes_check.isChecked() else self._rows
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            if row["new_level"] > row["old_level"]:
                change_text, color = "↑ повысить", "#16A34A"
            elif row["new_level"] < row["old_level"]:
                change_text, color = "↓ понизить", "#DC2626"
            else:
                change_text, color = "—", Theme.TEXT_MUTED
            values = (
                row["image_path"],
                str(row["solved"]),
                str(row["total"]),
                f"{row['percent']:.0f}%",
                _format_level(row["old_level"]),
                change_text,
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter if col else Qt.AlignLeft | Qt.AlignVCenter)
                if col == 5:
                    item.setForeground(QColor(color))
                self.table.setItem(row_idx, col, item)

    def _set_summary(self, tests: int, changed: int, tasks_count: int) -> None:
        self.chip_tests_val.setText(str(tests))
        self.chip_changed_val.setText(str(changed))
        self.chip_tasks_val.setText(str(tasks_count))

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"font-size: 11px; color: {color};")

    def _apply_changes(self) -> None:
        if not self._changed_rows:
            return
        current_period = (
            self.date_from.date().toString("yyyy-MM-dd"),
            self.date_to.date().toString("yyyy-MM-dd"),
        )
        if self._preview_period != current_period:
            QMessageBox.warning(
                self, "Предпросмотр устарел",
                "Даты периода изменились. Сначала нажмите «Показать предпросмотр».",
            )
            self.apply_btn.setEnabled(False)
            return

        count = len(self._changed_rows)
        if not ask_yes_no(
            self, "Изменить уровни",
            f"Применить изменения для {count} заданий?\n\n"
            "Это изменит уровни сложности в базе заданий.",
            yes_text="Изменить",
        ):
            return

        updated = 0
        try:
            for row in self._changed_rows:
                update_task_level(_state.filepath, row["image_path"], row["new_level"])
                updated += 1
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка",
                f"Не удалось изменить уровни (обновлено {updated} из {count}):\n{exc}",
            )
            self._update_preview()
            return

        try:
            _state.utils.filelog(
                f"Корректировка уровней заданий: {current_period[0]} — "
                f"{current_period[1]}, изменено {updated} заданий"
            )
        except Exception:
            pass

        self._update_preview()
        remaining = len(self._changed_rows)
        message = f"Обработано заданий: {updated}."
        if remaining:
            message += f"\n\nОсталось предложений: {remaining}. Их можно применить повторно."
        QMessageBox.information(self, "Готово", message)
