"""Диалог «Варианты учителя»: сохранённые варианты и просмотр прохождения.

Варианты собираются здесь кнопкой «Создать» (после пароля администратора
открывается «Подбор варианта») или в «Редакторе заданий» кнопкой
«Подбор варианта».
Вариант открывается здесь кнопкой «Посмотреть» в окне теста без сохранения
результата. Вариант для конкретного ученика виден в его кабинете
«Мой прогресс» и сохраняется как обычный тест: приходит письмо и появляется
отметка о сдаче.
"""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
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
from app.core.action_log import log_action
from app.ui_qt.design.widgets import (
    Card,
    make_button,
    make_table,
    page_background,
    remove_window_close_button,
    restyle_button,
)
from app.ui_qt.help.links import help_button
from app.ui_qt.theme import Theme


def _fmt_created(raw: str) -> str:
    """Дата создания без времени: так столбец «Создан» не съедает ширину."""
    try:
        return date.fromisoformat(str(raw)[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return str(raw or "—")


@contextmanager
def _busy_cursor():
    """Курсор ожидания на время копирования файлов пакета."""
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


class TeacherTestDialog(QDialog):
    """Список сохранённых вариантов учителя с прохождением и удалением.

    ``only_class`` оставляет только варианты для класса: из статистики
    класса персональные варианты учеников не нужны, они открываются в
    «Мой прогресс» самого ученика.
    """

    def __init__(
        self, parent: QWidget | None = None, *, only_class: bool = False
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Варианты учителя")
        remove_window_close_button(self)
        self.setMinimumSize(820, 440)
        self.resize(980, 520)
        page_background(self)

        #: Выбранный для прохождения вариант (заполняется перед ``accept()``).
        self.chosen: dict | None = None
        self._tests: list[dict] = []
        self._only_class = only_class

        self._build_ui()
        self._reload()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Варианты учителя")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)
        title_row.addWidget(title)
        title_row.addStretch(1)
        title_row.addWidget(
            help_button(
                "teacher_tests",
                "Справка: как создать вариант и проверить решение",
                parent=self,
            )
        )
        layout.addLayout(title_row)

        hint = QLabel(
            "Варианты собираются кнопкой «Создать» — откроется «Подбор "
            "варианта». Кнопка «Посмотреть» открывает вариант для "
            "просмотра: результат не сохраняется, письмо учителю не приходит. "
            "Вариант для ученика открывается в его «Мой прогресс» кнопкой "
            "«Пройти» и сохраняется как обычный тест — тогда приходит письмо "
            "и появляется отметка о сдаче. Кнопка «Отложить» помечает "
            "прохождение — вариант остаётся в списке со статусом. "
            "Кнопка «Выгрузить» сохраняет вариант в файл вместе с заданиями, "
            "«Загрузить» добавляет вариант из такого файла."
            + (
                " Здесь показаны только варианты для класса: персональные "
                "варианты учеников открываются в их «Мой прогресс»."
                if self._only_class
                else ""
            )
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        layout.addWidget(hint)

        card = Card(margins=(12, 10, 12, 10), spacing=8)
        self.table = make_table(
            ["Название", "Кому", "Заданий", "Номера", "Создан", "Статус"],
            parent=card,
        )
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in (1, 2, 3, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(self._on_double_click)
        card.body.addWidget(self.table, 1)

        self.empty_label = QLabel(
            (
                "Сохранённых вариантов для класса пока нет.\n"
                "Нажмите «Создать» и подберите задания."
            )
            if self._only_class
            else (
                "Сохранённых вариантов пока нет.\n"
                "Нажмите «Создать» и подберите задания."
            )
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
        self.create_btn = make_button(
            "Создать", "primary", "fa5s.plus", height=34
        )
        self.create_btn.setToolTip(
            "Подобрать задания и сохранить новый вариант.\n"
            "Нужен пароль администратора."
        )
        self.create_btn.clicked.connect(self._create_new)
        buttons.addWidget(self.create_btn)

        self.run_btn = make_button("Посмотреть", "primary", "fa5s.eye", height=34)
        self.run_btn.setToolTip(
            "Открыть выбранный вариант для просмотра.\n"
            "Результат не сохраняется, письмо учителю не приходит."
        )
        self.run_btn.clicked.connect(self._run_selected)
        buttons.addWidget(self.run_btn)

        self.postpone_btn = make_button(
            "Отложить", "warning", "fa5s.clock", height=34
        )
        self.postpone_btn.setToolTip("Отложить прохождение варианта на потом")
        self.postpone_btn.clicked.connect(self._toggle_postpone)
        buttons.addWidget(self.postpone_btn)

        self.delete_btn = make_button("Удалить", "danger", "fa5s.trash-alt", height=34)
        self.delete_btn.setToolTip(
            "Удалить выбранный вариант (нужен пароль администратора)"
        )
        self.delete_btn.clicked.connect(self._delete_selected)
        buttons.addWidget(self.delete_btn)

        self.export_btn = make_button(
            "Выгрузить", "secondary", "fa5s.file-export", height=34
        )
        self.export_btn.setToolTip(
            "Сохранить выбранный вариант в файл вместе с заданиями,\n"
            "чтобы передать его другому учителю."
        )
        self.export_btn.clicked.connect(self._export_selected)
        buttons.addWidget(self.export_btn)

        self.import_btn = make_button(
            "Загрузить", "secondary", "fa5s.file-import", height=34
        )
        self.import_btn.setToolTip(
            "Добавить вариант из файла, выгруженного на другом компьютере."
        )
        self.import_btn.clicked.connect(self._import_file)
        buttons.addWidget(self.import_btn)

        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt", height=34)
        refresh_btn.clicked.connect(lambda _checked=False: self._reload())
        buttons.addWidget(refresh_btn)
        buttons.addStretch()

        close_btn = make_button("Закрыть", "secondary", height=34)
        close_btn.clicked.connect(self.reject)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        self._update_buttons()

    # ------------------------------------------------------------------ data
    @staticmethod
    def _target_text(test: dict) -> str:
        if test.get("target") == teacher_tests_repo.TARGET_STUDENT:
            fio = str(test.get("target_student_fio") or "").strip() or "Ученик"
            klass = str(test.get("target_class") or "").strip()
            return f"{fio} ({klass})" if klass else fio
        return "Весь класс"

    def _reload(self, select_id: str | None = None) -> None:
        tests = teacher_tests_repo.list_teacher_tests(_state.filepath)
        if self._only_class:
            tests = [
                test
                for test in tests
                if str(test.get("target") or "") != teacher_tests_repo.TARGET_STUDENT
            ]
        self._tests = tests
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
            task_lines = [
                f"№{task.get('num', '?')} · {task.get('filename', '')}"
                for task in tasks
            ]
            name_cell.setToolTip(
                "\n".join(
                    [str(test.get("title", "") or "—")] + task_lines
                ).strip()
            )
            table.setItem(row, 0, name_cell)
            target_cell = QTableWidgetItem(self._target_text(test))
            target_cell.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 1, target_cell)
            count_cell = QTableWidgetItem(str(len(test.get("images") or tasks)))
            count_cell.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 2, count_cell)
            nums_cell = QTableWidgetItem(nums_text or "—")
            nums_cell.setTextAlignment(Qt.AlignCenter)
            table.setItem(row, 3, nums_cell)
            created_raw = str(test.get("created_at", "—"))
            created_cell = QTableWidgetItem(_fmt_created(created_raw))
            created_cell.setTextAlignment(Qt.AlignCenter)
            created_cell.setToolTip(created_raw)
            table.setItem(row, 4, created_cell)
            postponed = bool(test.get("postponed"))
            status_cell = QTableWidgetItem("Отложен" if postponed else "—")
            status_cell.setTextAlignment(Qt.AlignCenter)
            if postponed:
                status_cell.setForeground(QColor(Theme.WARNING))
                status_cell.setToolTip(
                    str(test.get("postponed_at") or "Прохождение отложено")
                )
            table.setItem(row, 5, status_cell)
        table.blockSignals(False)
        has_tests = bool(self._tests)
        table.setVisible(has_tests)
        self.empty_label.setVisible(not has_tests)
        if select_id:
            for row, test in enumerate(self._tests):
                if str(test.get("id", "")) == str(select_id):
                    table.selectRow(row)
                    break
        self._update_buttons()

    def _selected_test(self) -> dict | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._tests):
            return self._tests[row]
        return None

    def _update_buttons(self) -> None:
        test = self._selected_test()
        has_selection = test is not None
        self.run_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)
        self.postpone_btn.setEnabled(has_selection)
        self.export_btn.setEnabled(has_selection)
        if test is not None and bool(test.get("postponed")):
            self.postpone_btn.setText("Вернуть")
            self.postpone_btn.setToolTip("Вернуть вариант в работу")
            restyle_button(self.postpone_btn, "secondary", "fa5s.undo")
        else:
            self.postpone_btn.setText("Отложить")
            self.postpone_btn.setToolTip("Отложить прохождение варианта на потом")
            restyle_button(self.postpone_btn, "warning", "fa5s.clock")

    # --------------------------------------------------------------- actions
    def _create_new(self) -> None:
        """«Создать»: пароль администратора и окно «Подбор варианта»."""
        from app.ui_qt.admin.window import PasswordDialog

        password = PasswordDialog(
            self,
            window_title="Создание варианта",
            header_text="🔐  Создание варианта",
            hint_text=(
                "Введите пароль администратора, чтобы собрать новый вариант:"
            ),
        )
        if password.exec() != QDialog.Accepted:
            return

        known = {str(test.get("id", "")) for test in self._tests}
        from app.ui_qt.editors.teacher_pick import TeacherPickDialog

        picker = TeacherPickDialog(parent=self)
        picker.setWindowState(picker.windowState() | Qt.WindowMaximized)
        picker.exec()
        self._reload()
        for row, test in enumerate(self._tests):
            if str(test.get("id", "")) not in known:
                self.table.selectRow(row)
                break

    def _on_double_click(self, _item) -> None:
        self._run_selected()

    def _toggle_postpone(self) -> None:
        """Помечает выбранный вариант отложенным или возвращает в работу."""
        test = self._selected_test()
        if test is None:
            return
        test_id = str(test.get("id", ""))
        try:
            teacher_tests_repo.set_teacher_test_postponed(
                _state.filepath, test_id, not bool(test.get("postponed"))
            )
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Не удалось изменить вариант",
                f"Файл вариантов не изменён:\n{exc}",
            )
            return
        self._reload(select_id=test_id)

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
        from app.ui_qt.admin.window import PasswordDialog

        password = PasswordDialog(
            self,
            window_title="Удаление варианта",
            header_text="🔐  Удаление варианта",
            hint_text="Введите пароль администратора для удаления варианта:",
        )
        if password.exec() != QDialog.Accepted:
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

    # ------------------------------------------------------------ обмен
    @staticmethod
    def _export_filename(test: dict) -> str:
        """Имя файла по названию варианта без запрещённых в Windows символов."""
        raw = " ".join(str(test.get("title") or "").split())
        for char in '\\/:*?"<>|':
            raw = raw.replace(char, "_")
        raw = raw[:60].strip().rstrip(".") or "вариант"
        return f"{raw}{teacher_tests_repo.PACKAGE_EXTENSION}"

    def _export_selected(self) -> None:
        """Сохраняет выбранный вариант в файл вместе с заданиями."""
        test = self._selected_test()
        if test is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Выгрузить вариант",
            self._export_filename(test),
            f"Вариант учителя (*{teacher_tests_repo.PACKAGE_EXTENSION})",
        )
        if not path:
            return
        if not path.lower().endswith(teacher_tests_repo.PACKAGE_EXTENSION):
            path += teacher_tests_repo.PACKAGE_EXTENSION
        try:
            with _busy_cursor():
                result = teacher_tests_repo.export_teacher_test(
                    _state.filepath, str(test.get("id", "")), path
                )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Не удалось выгрузить", str(exc))
            return
        log_action(
            f"Выгружен вариант учителя «{result['title']}» "
            f"({result['tasks']} заданий)"
        )
        QMessageBox.information(
            self,
            "Готово",
            f"Вариант «{result['title']}» сохранён в файл:\n{path}\n\n"
            f"Заданий в пакете: {result['tasks']}.",
        )

    def _import_file(self) -> None:
        """Добавляет вариант из файла, выгруженного на другом компьютере."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Загрузить вариант",
            "",
            f"Вариант учителя (*{teacher_tests_repo.PACKAGE_EXTENSION})",
        )
        if not path:
            return
        try:
            with _busy_cursor():
                result = teacher_tests_repo.import_teacher_test(
                    _state.filepath, path
                )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Не удалось загрузить", str(exc))
            return
        test = result["test"]
        self._reload(select_id=str(test.get("id", "")))
        title = str(test.get("title") or "Вариант учителя")
        if result.get("already_present"):
            QMessageBox.information(
                self,
                "Вариант уже есть",
                f"Вариант «{title}» с такими же заданиями уже есть в списке — "
                "вторая копия не создана.",
            )
            return
        lines = [
            f"Вариант «{title}» добавлен: заданий "
            f"{len(test.get('tasks') or ())}."
        ]
        extracted = int(result.get("extracted") or 0)
        if extracted:
            lines.append(f"Восстановлено файлов заданий из пакета: {extracted}.")
        if result.get("converted_from_student"):
            lines.append(
                "Персональный вариант ученика добавлен как вариант для класса: "
                "ученик из чужой базы."
            )
        missing = result.get("missing_files") or []
        if missing:
            preview = ", ".join(missing[:5])
            tail = f" и ещё {len(missing) - 5}" if len(missing) > 5 else ""
            lines.append(
                "Не удалось восстановить файлы заданий: "
                f"{preview}{tail}. Эти задания не откроются."
            )
        log_action(f"Загружен вариант учителя «{title}»")
        QMessageBox.information(self, "Готово", "\n\n".join(lines))
