"""Диалог «Тест для учителя»: сохранённые варианты и запуск прохождения.

Варианты собираются в «Редакторе заданий» (кнопка «В тест для учителя») и
открываются здесь кнопкой «Пройти» в окне теста без сохранения результата.
"""

from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import teacher_tests_repo
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.widgets import (
    Card,
    make_button,
    make_table,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.theme import Theme


class TeacherTestDialog(QDialog):
    """Список сохранённых «тестов для учителя» с прохождением и удалением."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Тест для учителя")
        remove_window_close_button(self)
        self.setMinimumSize(620, 420)
        self.resize(720, 480)
        page_background(self)

        #: Выбранный для прохождения вариант (заполняется перед ``accept()``).
        self.chosen: dict | None = None
        self._tests: list[dict] = []

        self._build_ui()
        self._reload()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Тест для учителя")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        layout.addWidget(title)

        hint = QLabel(
            "Варианты собираются в «Редакторе заданий» кнопкой "
            "«Добавить в тест для учителя». Прохождение показывается без "
            "сохранения в статистику."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        layout.addWidget(hint)

        card = Card(margins=(12, 10, 12, 10), spacing=8)
        self.table = make_table(
            ["Название", "Заданий", "Номера", "Создан"], parent=card
        )
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(self._on_double_click)
        card.body.addWidget(self.table, 1)

        self.empty_label = QLabel(
            "Сохранённых вариантов пока нет.\n"
            "Откройте «Редактор заданий», выделите задания и нажмите "
            "«Добавить в тест для учителя»."
        )
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet(
            f"font-size: 13px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent; padding: 24px;"
        )
        card.body.addWidget(self.empty_label, 1)
        layout.addWidget(card, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.run_btn = make_button("Пройти", "primary", "fa5s.play-circle", height=34)
        self.run_btn.setToolTip("Открыть выбранный вариант в окне теста (без сохранения)")
        self.run_btn.clicked.connect(self._run_selected)
        buttons.addWidget(self.run_btn)

        self.delete_btn = make_button("Удалить", "danger", "fa5s.trash-alt", height=34)
        self.delete_btn.setToolTip("Удалить выбранный вариант из списка")
        self.delete_btn.clicked.connect(self._delete_selected)
        buttons.addWidget(self.delete_btn)

        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt", height=34)
        refresh_btn.clicked.connect(self._reload)
        buttons.addWidget(refresh_btn)
        buttons.addStretch()

        close_btn = make_button("Закрыть", "secondary", height=34)
        close_btn.clicked.connect(self.reject)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        self._update_buttons()

    # ------------------------------------------------------------------ data
    def _reload(self) -> None:
        self._tests = teacher_tests_repo.list_teacher_tests(_state.filepath)
        table = self.table
        table.blockSignals(True)
        table.clearContents()
        table.setRowCount(len(self._tests))
        for row, test in enumerate(self._tests):
            tasks = test.get("tasks") or []
            nums = Counter(
                str(task.get("num", "") or "?") for task in tasks
            )
            nums_text = ", ".join(
                f"№{num}" + (f"×{count}" if count > 1 else "")
                for num, count in sorted(nums.items())
            )
            name_cell = QTableWidgetItem(str(test.get("title", "—")))
            name_cell.setData(Qt.UserRole, str(test.get("id", "")))
            name_cell.setToolTip(
                "\n".join(
                    f"№{task.get('num', '?')} · {task.get('filename', '')}"
                    for task in tasks
                )
            )
            table.setItem(row, 0, name_cell)
            count_cell = QTableWidgetItem(str(len(test.get("images") or tasks)))
            count_cell.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 1, count_cell)
            nums_cell = QTableWidgetItem(nums_text or "—")
            nums_cell.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 2, nums_cell)
            created_cell = QTableWidgetItem(str(test.get("created_at", "—")))
            created_cell.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 3, created_cell)
        table.blockSignals(False)
        has_tests = bool(self._tests)
        table.setVisible(has_tests)
        self.empty_label.setVisible(not has_tests)
        self._update_buttons()

    def _selected_test(self) -> dict | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._tests):
            return self._tests[row]
        return None

    def _update_buttons(self) -> None:
        has_selection = self._selected_test() is not None
        self.run_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)

    # --------------------------------------------------------------- actions
    def _on_double_click(self, _item) -> None:
        self._run_selected()

    def _run_selected(self) -> None:
        test = self._selected_test()
        if test is None:
            return
        images = teacher_tests_repo.resolve_teacher_test_images(
            _state.filepath, test
        )
        if not images:
            QMessageBox.warning(
                self,
                "Файлы не найдены",
                "Для этого варианта не осталось файлов заданий на диске.",
            )
            return
        self.chosen = test
        self.accept()

    def _delete_selected(self) -> None:
        test = self._selected_test()
        if test is None:
            return
        if not ask_yes_no(
            self,
            "Удалить вариант",
            f"Удалить «{test.get('title', '—')}» из списка тестов для учителя?",
            yes_text="Удалить",
            no_text="Отмена",
        ):
            return
        try:
            teacher_tests_repo.delete_teacher_test(
                _state.filepath, str(test.get("id", ""))
            )
        except OSError as exc:
            QMessageBox.warning(
                self, "Не удалось удалить", f"Файл вариантов не изменён:\n{exc}"
            )
            return
        self._reload()
