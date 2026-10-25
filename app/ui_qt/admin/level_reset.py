"""Раздел «Сброс к эталону» Qt-админки.

Порт Tk-панели `app/admin/level_reset.py`: задания, у которых текущий
уровень отличается от эталонного (reference_level), и сброс к эталону
после подтверждения.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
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
from app.core.tasks_repository import list_tasks, reset_all_levels_to_reference
from app.ui_qt.admin.level_recalc import _format_level
from app.ui_qt.common import apply_card, ask_yes_no, btn_style
from app.ui_qt.stats.common import db_path, stats_table, summary_chip
from app.ui_qt.theme import Theme


def _tasks_word(count: int) -> str:
    number = abs(int(count)) % 100
    if 11 <= number <= 14:
        return "заданий"
    number %= 10
    if number == 1:
        return "задание"
    if 2 <= number <= 4:
        return "задания"
    return "заданий"


class LevelResetPage(QWidget):
    """Сброс уровней заданий к эталонным."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db_path()
        self._diff_tasks: list[dict] = []
        self._raised_tasks: list[dict] = []
        self._lowered_tasks: list[dict] = []
        self._build_ui()
        self._load_preview()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = QFrame()
        apply_card(header, 14)
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 12, 20, 12)
        box = QVBoxLayout()
        t1 = QLabel("Сброс уровней к эталонным")
        t1.setStyleSheet(f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        t2 = QLabel(
            "Показаны задания, у которых текущий уровень отличается от эталонного. "
            "Сброс возвращает эталонные значения и необратим."
        )
        t2.setWordWrap(True)
        t2.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        box.addWidget(t1)
        box.addWidget(t2)
        h.addLayout(box, 1)
        refresh_btn = QPushButton("Обновить")
        refresh_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color:"
            f" {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER};"
            f" border-radius: 8px; padding: 5px 12px; font-size: 13px; }}"
            f" QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        refresh_btn.clicked.connect(self._load_preview)
        h.addWidget(refresh_btn)
        layout.addWidget(header)

        stats = QHBoxLayout()
        self.chip_total, self.chip_total_val = summary_chip("Заданий", "0")
        self.chip_raised, self.chip_raised_val = summary_chip("Повышенных", "0", "#D97706")
        self.chip_lowered, self.chip_lowered_val = summary_chip("Пониженных", "0", "#D97706")
        self.chip_reset, self.chip_reset_val = summary_chip("К сбросу", "0", Theme.DANGER)
        for chip in (self.chip_total, self.chip_raised, self.chip_lowered, self.chip_reset):
            stats.addWidget(chip)
        stats.addStretch()
        self.apply_btn = QPushButton("Сбросить уровни")
        self.apply_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#15803D"))
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self._apply_reset)
        stats.addWidget(self.apply_btn)
        layout.addLayout(stats)

        self.table = stats_table(["№", "Задание", "Текущий уровень", "Эталон", "Действие"])
        self.table.setColumnWidth(0, 50)
        self.table.setColumnWidth(2, 130)
        self.table.setColumnWidth(3, 100)
        self.table.setColumnWidth(4, 110)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        layout.addWidget(self.status_label)

    def _load_preview(self) -> None:
        try:
            tasks = list_tasks(_state.filepath)
        except Exception as exc:
            self._diff_tasks = []
            self._raised_tasks = []
            self._lowered_tasks = []
            self._render(0, [])
            self.apply_btn.setEnabled(False)
            self._set_summary(0, 0, 0, 0)
            self._set_status(f"Не удалось загрузить задания: {exc}", Theme.DANGER)
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось прочитать задания из database.db:\n{exc}"
            )
            return

        if not tasks:
            self._diff_tasks = []
            self._render(0, [])
            self.apply_btn.setEnabled(False)
            self._set_summary(0, 0, 0, 0)
            self._set_status("Банк заданий пуст.", "#D97706")
            return

        raised = [t for t in tasks if int(t["level"]) > int(t["reference_level"])]
        lowered = [t for t in tasks if int(t["level"]) < int(t["reference_level"])]
        diffs = sorted(
            raised + lowered,
            key=lambda t: str(t.get("image_path") or ""),
        )
        self._diff_tasks = diffs
        self._raised_tasks = raised
        self._lowered_tasks = lowered
        self._render(len(tasks), diffs)
        self._set_summary(len(tasks), len(raised), len(lowered), len(diffs))

        if diffs:
            self.apply_btn.setEnabled(True)
            self.apply_btn.setText(f"Сбросить уровни ({len(diffs)})")
            self._set_status(
                f"Отличий: {len(diffs)} · повышенные: {len(raised)} · "
                f"пониженные: {len(lowered)}",
                "#D97706",
            )
        else:
            self.apply_btn.setEnabled(False)
            self.apply_btn.setText("Сбросить уровни")
            self._set_status("Все уровни уже совпадают с эталонными.", Theme.SUCCESS)

    def _render(self, total_tasks: int, diffs: list[dict]) -> None:
        self.table.setRowCount(len(diffs))
        for row_idx, task in enumerate(diffs):
            path = str(task.get("image_path") or "")
            level = int(task["level"])
            reference = int(task["reference_level"])
            is_raised = level > reference
            values = (
                str(row_idx + 1),
                path,
                _format_level(level),
                _format_level(reference),
                "↓ понизить" if is_raised else "↑ повысить",
            )
            color = QColor("#DC2626") if is_raised else QColor("#16A34A")
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter if col != 1 else Qt.AlignLeft | Qt.AlignVCenter)
                if col == 4:
                    item.setForeground(color)
                self.table.setItem(row_idx, col, item)

    def _set_summary(self, total: int, raised: int, lowered: int, reset: int) -> None:
        self.chip_total_val.setText(str(total))
        self.chip_raised_val.setText(str(raised))
        self.chip_lowered_val.setText(str(lowered))
        self.chip_reset_val.setText(str(reset))

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"font-size: 11px; color: {color};")

    def _apply_reset(self) -> None:
        if not self._diff_tasks:
            return
        self._load_preview()
        if not self._diff_tasks:
            return
        count = len(self._diff_tasks)
        if not ask_yes_no(
            self, "Подтверждение сброса",
            f"Вернуть к эталонным уровням {count} {_tasks_word(count)}?\n\n"
            f"Повышенные: {len(self._raised_tasks)} · "
            f"пониженные: {len(self._lowered_tasks)}.\n"
            "Действие необратимо.",
            yes_text="Сбросить",
            default_no=True,
        ):
            return
        try:
            changed = reset_all_levels_to_reference(_state.filepath)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сбросить уровни заданий:\n{exc}")
            return
        try:
            _state.utils.filelog(
                f"Уровни сложности сброшены к эталонным: изменено заданий = {changed}"
            )
        except Exception:
            pass
        QMessageBox.information(
            self, "Готово",
            f"Уровни заданий сброшены к эталонным.\n"
            f"Обработано: {changed} {_tasks_word(changed)}.",
        )
        self._load_preview()
