"""Вкладка «Сводка» страницы «Статистика класса».

Единая таблица по ученикам: сколько тестов решил, средний балл,
созревшие повторения по расписанию и западающие задания. Над таблицей —
западающие задания класса и кнопка запуска варианта для отработки с
учениками (разные микронавыки, уровни 0..2).
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.stats.data.class_summary import (
    ClassStudentOverview,
    class_due_summary,
    class_weak_tasks,
)
from app.ui_qt.common import apply_card
from app.ui_qt.design.widgets import make_button
from app.ui_qt.stats.common import stats_table
from app.ui_qt.theme import Theme

OVERVIEW_HEADERS = (
    "№",
    "ФИО",
    "Тестов",
    "Средний балл",
    "Созревшие",
    "Западает",
    "Отработать",
)
_DUE_COLOR = "#B45309"
_DANGER_COLOR = "#B91C1C"


class ClassOverviewPanel(QWidget):
    """Сводка по ученикам класса + запуск отработки западающих заданий."""

    practice_requested = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._overview: list[ClassStudentOverview] = []
        self._class_weak: list[tuple[int, int]] = []
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)

        top_card = QFrame()
        apply_card(top_card, 12)
        top_layout = QVBoxLayout(top_card)
        top_layout.setContentsMargins(12, 10, 12, 10)
        top_layout.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.weak_label = QLabel("Западающие задания класса: —")
        self.weak_label.setWordWrap(True)
        self.weak_label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        row.addWidget(self.weak_label, 1)
        self.review_btn = make_button(
            "Отработать с классом · 5 заданий",
            "warning",
            "fa5s.play-circle",
            height=34,
        )
        self.review_btn.setToolTip(
            "Открыть вариант для отработки с учениками: разные микронавыки, "
            "задания уровней 0–2, без сохранения результата"
        )
        self.review_btn.setEnabled(False)
        self.review_btn.clicked.connect(self._emit_class_practice)
        row.addWidget(self.review_btn)
        top_layout.addLayout(row)

        self.due_label = QLabel("Созревшие повторения: —")
        self.due_label.setWordWrap(True)
        self.due_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        top_layout.addWidget(self.due_label)
        outer.addWidget(top_card)

        table_card = QFrame()
        apply_card(table_card, 12)
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(8, 8, 8, 8)
        table_layout.setSpacing(6)
        self.caption = QLabel(
            "За учебный год · «Созревшие» — микронавыки из прошлых ошибок, "
            "которые пора повторить (они уже включаются в «Разминку» ученика) · "
            "«Западает» — номера заданий с самыми слабыми микронавыками"
        )
        self.caption.setWordWrap(True)
        self.caption.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        table_layout.addWidget(self.caption)

        self.table = stats_table(list(OVERVIEW_HEADERS))
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.setColumnWidth(6, 132)
        table_layout.addWidget(self.table)
        outer.addWidget(table_card, 1)

    # ---------------------------------------------------------------- data
    def set_data(
        self,
        overview: list[ClassStudentOverview],
        *,
        today: date | None = None,
    ) -> None:
        self._overview = list(overview)
        self._class_weak = class_weak_tasks(self._overview)
        today = today or date.today()
        self._fill_header(today)
        self._fill_table(today)

    def _fill_header(self, today: date) -> None:
        if self._class_weak:
            parts = ", ".join(
                f"№{task_type} ({count} чел.)"
                for task_type, count in self._class_weak
            )
            self.weak_label.setText(f"Западающие задания класса: {parts}")
        else:
            self.weak_label.setText("Западающие задания класса: —")
        self.review_btn.setEnabled(bool(self._class_weak))

        students_with_due, due_types = class_due_summary(self._overview)
        if students_with_due:
            numbers = ", ".join(f"№{number}" for number in due_types)
            self.due_label.setText(
                f"Созревшие повторения: {students_with_due} учеников · "
                f"номера: {numbers or '—'}"
            )
        else:
            self.due_label.setText("Созревшие повторения: пока ни у кого не созрело")

    def _fill_table(self, today: date) -> None:
        table = self.table
        updates_enabled = table.updatesEnabled()
        table.setUpdatesEnabled(False)
        try:
            table.clearContents()
            table.setRowCount(len(self._overview))
            for row, item in enumerate(self._overview):
                fio = f"{item.fio} *" if item.is_exam else item.fio
                due_text = "—"
                if item.due:
                    numbers = [f"№{number}" for number in item.due_task_types]
                    if len(numbers) > 4:
                        due_text = (
                            ", ".join(numbers[:4]) + f" +{len(numbers) - 4}"
                        )
                    else:
                        due_text = ", ".join(numbers)
                weak_text = "—"
                if item.weak:
                    weak_text = ", ".join(
                        f"№{number}" for number in item.weak_task_types
                    )
                values = (
                    str(row + 1),
                    fio,
                    str(item.tests_count),
                    f"{item.avg_grade:.2f}" if item.avg_grade > 0 else "—",
                    due_text,
                    weak_text,
                )
                for column, text in enumerate(values):
                    cell = QTableWidgetItem(text)
                    if column in (2, 3):
                        cell.setTextAlignment(Qt.AlignCenter)
                    if column == 4 and item.due:
                        cell.setForeground(QColor(_DUE_COLOR))
                    if column == 5 and item.weak:
                        cell.setForeground(QColor(_DANGER_COLOR))
                    table.setItem(row, column, cell)
                table.item(row, 1).setToolTip(
                    "Сдаёт ОГЭ" if item.is_exam else ""
                )
                table.item(row, 3).setToolTip(
                    "Средняя оценка за тесты за учебный год"
                )
                table.item(row, 4).setToolTip(self._due_tooltip(item, today))
                table.item(row, 5).setToolTip(self._weak_tooltip(item))

                types = list(item.weak_task_types) or list(item.due_task_types)
                button = make_button(
                    "Отработать", "secondary", "fa5s.play", height=28
                )
                button.setToolTip(
                    "Открыть вариант для отработки с учениками по западающим "
                    "заданиям этого ученика"
                    if item.weak_task_types
                    else "Открыть вариант для отработки по созревшим повторениям"
                )
                button.setEnabled(bool(types))
                button.clicked.connect(
                    lambda _checked=False, chosen=types: (
                        self.practice_requested.emit(list(chosen))
                    )
                )
                table.setCellWidget(row, 6, button)
            table.resizeRowsToContents()
        finally:
            table.setUpdatesEnabled(updates_enabled)

    @staticmethod
    def _due_tooltip(item: ClassStudentOverview, today: date) -> str:
        if not item.due:
            return "Созревших повторений нет"
        lines = ["Созревшие повторения (пора повторить):"]
        for entry in item.due:
            name = entry.skill_name or f"микронавык {entry.skill_id}"
            line = (
                f"№{entry.task_type} · {name} — "
                f"с {entry.due_date.strftime('%d.%m.%Y')}"
            )
            overdue = entry.overdue_days(today)
            if overdue > 0:
                line += f" (просрочено на {overdue} дн.)"
            lines.append(line)
        lines.append("Эти микронавыки уже попадают в «Разминку» ученика.")
        return "\n".join(lines)

    @staticmethod
    def _weak_tooltip(item: ClassStudentOverview) -> str:
        if not item.weak:
            return "Западающих заданий нет"
        lines = ["Западающие задания (меньше всего освоены):"]
        for entry in item.weak:
            line = f"№{entry.task_type} — {entry.percent}%"
            if entry.skills:
                details = ", ".join(
                    f"{skill.name or 'навык ' + str(skill.skill_id)} "
                    f"({skill.percent}%)"
                    for skill in entry.skills
                )
                line += f": {details}"
            lines.append(line)
        return "\n".join(lines)

    # ------------------------------------------------------------ actions
    def _emit_class_practice(self) -> None:
        task_types = [task_type for task_type, _count in self._class_weak]
        if task_types:
            self.practice_requested.emit(task_types)

    def class_weak_task_types(self) -> list[int]:
        return [task_type for task_type, _count in self._class_weak]


__all__ = ["ClassOverviewPanel", "OVERVIEW_HEADERS"]
