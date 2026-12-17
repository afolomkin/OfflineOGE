"""Групповые операции и панель микронавыков редактора заданий."""

import datetime
import os
import shutil
import sqlite3

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QMessageBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QSplitter, QSpinBox, QComboBox, QTextEdit, QTabWidget,
    QLineEdit, QMenu, QSizePolicy, QDialog,
)
from PySide6.QtCore import (
    Qt, QTimer, QItemSelection, QItemSelectionModel, QEvent,
)
from PySide6.QtGui import QPixmap, QColor, QKeySequence, QShortcut

from app import _state
from app.core import db_write, ref_cache
from app.core.action_log import log_action
from app.core.app_paths import read_set_txt
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import (
    add_skill_to_tasks,
    delete_tasks_by_ids,
    delete_tasks_without_files,
    format_tasks_text,
    get_task_file_mtime,
    get_task_skill_map,
    list_skill_catalog,
    list_task_skills,
    list_tasks,
    parse_task_line,
    replace_tasks_from_text,
    reset_tasks_levels_to_reference,
    scan_task_files,
    save_task_skills,
    set_task_active,
    set_tasks_active,
    set_tasks_level,
)
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.image_viewer import ImageViewerDialog
from app.ui_qt.design.widgets import (
    Card,
    FilterBar,
    ImagePreviewLabel,
    PageHeader,
    filter_label,
    fit_window_to_screen,
    make_button,
    make_icon_button,
    make_table,
    page_background,
    remove_window_close_button,
    restyle_button,
    show_message,
)
from app.ui_qt.theme import Theme
from app.ui_qt.bridge import app_bridge
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.editors.task_dialogs import show_add_task_dialog, show_error_management_dialog


#: Приоритеты микронавыков в задании и их веса (как в редакторе навыков).
_SKILL_PRIORITIES = ("низкий", "средний", "высокий")
_SKILL_WEIGHTS = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}


def _skill_priority_from_weight(weight) -> str:
    if float(weight) < 0.4:
        return "низкий"
    if float(weight) < 0.7:
        return "средний"
    return "высокий"



class _GroupSkillDialog(QDialog):
    """Выбор одного микронавыка для выделенной группы заданий."""

    def __init__(self, tasks, catalog, skill_map, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Групповой микронавык")
        remove_window_close_button(self)
        page_background(self)
        self._tasks = list(tasks)
        self._catalog = list(catalog)
        self._skill_map = skill_map
        self.selected_skill_id = None

        self.resize(760, 580)
        fit_window_to_screen(self, min_size=(540, 420))

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        task_numbers = sorted({
            int(path.split("/", 1)[0])
            for task in self._tasks
            if (path := task.get("image_path", ""))
            and path.split("/", 1)[0].isdigit()
        })
        subtitle = f"Выбрано заданий: {len(self._tasks)}"
        if task_numbers:
            subtitle += " · № " + ", ".join(str(n) for n in task_numbers)
        subtitle += ". Навык добавится всем выбранным, остальные навыки сохранятся."
        root.addWidget(
            PageHeader(
                "Групповой микронавык",
                subtitle,
                "fa5s.tags",
            )
        )

        bar = FilterBar()
        bar.addWidget(filter_label("Поиск"))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Название или ID микронавыка…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(230)
        self.search_edit.textChanged.connect(self._render_rows)
        bar.addWidget(self.search_edit, 1)

        bar.addWidget(filter_label("Номер"))
        self.number_combo = QComboBox()
        self.number_combo.addItem("Все номера", None)
        catalog_numbers = sorted({int(row[2]) for row in self._catalog})
        for number in sorted(set(task_numbers) | set(catalog_numbers)):
            self.number_combo.addItem(f"№ {number}", number)
        default_number = (
            task_numbers[0]
            if len(task_numbers) == 1
            and task_numbers[0] in catalog_numbers
            else None
        )
        index = self.number_combo.findData(default_number)
        if index >= 0:
            self.number_combo.setCurrentIndex(index)
        self.number_combo.currentIndexChanged.connect(self._render_rows)
        bar.addWidget(self.number_combo)
        root.addWidget(bar)

        self.table = make_table(["№", "Микронавык", "Уже есть"], parent=self)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 46)
        self.table.setColumnWidth(2, 110)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(
            lambda _item: self._accept_if_selected()
        )
        root.addWidget(self.table, 1)

        self._assigned_counts = {}
        for task in self._tasks:
            for skill_id in self._skill_map.get(task.get("image_path", ""), ()):
                skill_id = int(skill_id)
                self._assigned_counts[skill_id] = (
                    self._assigned_counts.get(skill_id, 0) + 1
                )

        prio_row = QHBoxLayout()
        prio_row.setSpacing(8)
        prio_row.addWidget(filter_label("Приоритет для всех"))
        self.priority_combo = QComboBox()
        for priority in _SKILL_PRIORITIES:
            self.priority_combo.addItem(priority.capitalize(), priority)
        preferred = self.priority_combo.findData("средний")
        if preferred >= 0:
            self.priority_combo.setCurrentIndex(preferred)
        self.priority_combo.setFixedHeight(Theme.CONTROL_HEIGHT_SM)
        prio_row.addWidget(self.priority_combo)
        prio_row.addStretch()
        self.selection_label = QLabel("Выберите микронавык")
        self.selection_label.setStyleSheet(
            f"color: {Theme.TEXT_TERTIARY}; "
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; background: transparent;"
        )
        prio_row.addWidget(self.selection_label)
        root.addLayout(prio_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = make_button("Отмена", "secondary", parent=self)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        self.assign_btn = make_button(
            "Присвоить", "primary", "fa5s.tags", parent=self
        )
        self.assign_btn.setEnabled(False)
        self.assign_btn.clicked.connect(self._accept_if_selected)
        btn_row.addWidget(self.assign_btn)
        root.addLayout(btn_row)

        self._render_rows()

    def _render_rows(self, *args) -> None:
        query = self.search_edit.text().strip().lower()
        number = self.number_combo.currentData()
        selected_id = self.selected_skill_id
        table = self.table
        table.blockSignals(True)
        try:
            table.setRowCount(0)
            total = len(self._tasks)
            for skill_id, skill_name, task_type in self._catalog:
                if number is not None and int(task_type) != int(number):
                    continue
                if (
                    query
                    and query not in skill_name.lower()
                    and query not in str(skill_id)
                ):
                    continue
                row = table.rowCount()
                table.insertRow(row)

                num_item = QTableWidgetItem(str(task_type))
                num_item.setTextAlignment(Qt.AlignCenter)
                num_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                table.setItem(row, 0, num_item)

                name_item = QTableWidgetItem(skill_name)
                name_item.setData(Qt.UserRole, skill_id)
                name_item.setToolTip(skill_name)
                name_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                table.setItem(row, 1, name_item)

                assigned = self._assigned_counts.get(int(skill_id), 0)
                have_item = QTableWidgetItem(f"{assigned} из {total}")
                have_item.setTextAlignment(Qt.AlignCenter)
                have_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                have_item.setForeground(
                    QColor(Theme.SUCCESS)
                    if total and assigned == total
                    else QColor(Theme.TEXT_TERTIARY)
                )
                have_item.setToolTip(
                    "Навык уже есть у всех выбранных заданий"
                    if total and assigned == total
                    else "Сколько выбранных заданий уже имеют этот навык"
                )
                table.setItem(row, 2, have_item)

                if int(skill_id) == selected_id:
                    table.selectRow(row)
        finally:
            table.blockSignals(False)
        self._on_selection_changed()

    def _on_selection_changed(self) -> None:
        row = self.table.currentRow()
        item = self.table.item(row, 1) if row >= 0 else None
        if item is None:
            self.selected_skill_id = None
            self.selection_label.setText(
                "Ничего не найдено"
                if self.table.rowCount() == 0
                else "Выберите микронавык"
            )
            self.assign_btn.setEnabled(False)
            return
        self.selected_skill_id = int(item.data(Qt.UserRole))
        self.selection_label.setText(f"Выбран: {item.text()}")
        self.assign_btn.setEnabled(True)

    def _accept_if_selected(self) -> None:
        if self.selected_skill_id is not None:
            self.accept()



class _TasksBulkMixin:
    """Миксин массовых операций и вкладки навыков для :class:`TasksEditorQt`."""

    def _show_task_menu(self, pos) -> None:
        """Контекстное меню массовых действий над выделенными заданиями."""
        if not self._selected_rows():
            index = self.task_table.indexAt(pos)
            if index.isValid():
                self.task_table.selectRow(index.row())
        rows = self._selected_rows()
        if not rows:
            return
        tasks = self._selected_tasks()
        menu = QMenu(self.task_table)
        plural = f" ({len(rows)})" if len(rows) > 1 else ""
        menu.addAction(
            f"Включить в тестах{plural}",
            lambda: self._bulk_set_active(tasks, True),
        )
        menu.addAction(
            f"Выключить в тестах{plural}",
            lambda: self._bulk_set_active(tasks, False),
        )
        menu.addSeparator()
        menu.addAction("Выбрать все показанные", self._select_all_shown)
        menu.addAction("Снять выделение", self.task_table.clearSelection)
        menu.addSeparator()
        menu.addAction(
            f"Добавить в тест для учителя{plural}",
            lambda: self._add_tasks_to_teacher_pick(tasks),
        )
        menu.addSeparator()
        move_menu = menu.addMenu("Переместить в номер")
        for num in current_profile().task_numbers():
            move_menu.addAction(
                str(num),
                lambda checked=False, n=str(num): self._bulk_move_tasks(tasks, n),
            )
        menu.addAction(
            f"Сбросить уровень к эталонному{plural}",
            lambda: self._reset_levels_for_tasks(tasks),
        )
        menu.addAction(
            f"Групповой микронавык…{plural}",
            self._open_group_skill_dialog,
        )
        menu.addSeparator()
        menu.addAction(
            f"Удалить из базы…{plural}",
            self._delete_selected,
        )
        menu.exec(self.task_table.viewport().mapToGlobal(pos))

    def _selected_rows(self) -> list[int]:
        """Уникальные строки выделения (без повторов по колонкам)."""
        selection = self.task_table.selectionModel()
        if selection is None:
            return []
        return sorted({index.row() for index in selection.selectedRows()})

    def _build_bulk_menu(self) -> QMenu:
        """Меню «Массово»: действия над всем показанным списком и всем банком."""
        menu = QMenu(self)
        menu.addAction(
            "Включить все показанные",
            lambda: self._bulk_set_active(list(self.tasks), True),
        )
        menu.addAction(
            "Выключить все показанные",
            lambda: self._bulk_set_active(list(self.tasks), False, confirm=True),
        )
        menu.addSeparator()
        menu.addAction(
            "Выключить все активные в банке",
            lambda: self._bulk_set_active(
                [t for t in self.all_tasks if t.get("active", 1)], False, confirm=True
            ),
        )
        menu.addAction(
            "Включить все выключенные в банке",
            lambda: self._bulk_set_active(
                [t for t in self.all_tasks if not t.get("active", 1)], True, confirm=True
            ),
        )
        menu.addSeparator()
        menu.addAction(
            "Сбросить уровни показанных к эталонным",
            lambda: self._reset_levels_for_tasks(list(self.tasks), confirm=True),
        )
        return menu

    def _bulk_set_active(self, tasks, active: bool, *, confirm: bool = False) -> None:
        """Массово включает/выключает задания: один запрос к базе, без перезагрузки списка."""
        targets = [
            t for t in tasks
            if t.get("id") is not None and bool(t.get("active", 1)) != active
        ]
        if not targets:
            self._show_toast("Нечего менять: статус уже такой")
            return
        verb = "Включить" if active else "Выключить"
        if confirm and not ask_yes_no(
            self,
            f"{verb} задания",
            f"{verb} заданий в тестах: {len(targets)}?\n"
            "Выключенные остаются в базе и истории, но не попадают в новые варианты.",
            yes_text=verb,
            no_text="Отмена",
        ):
            return
        try:
            changed = set_tasks_active(
                _state.filepath, [t["id"] for t in targets], active
            )
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            show_message(
                self,
                QMessageBox.Warning,
                "Не удалось сохранить",
                f"Флаг активности не записан: {exc}",
            )
            return
        row_by_id = {t.get("id"): row for row, t in enumerate(self.tasks)}
        table = self.task_table
        table.blockSignals(True)
        for t in targets:
            t["active"] = 1 if active else 0
            row = row_by_id.get(t["id"])
            if row is None:
                continue
            check = table.item(row, self.ACTIVE_COLUMN)
            if check is not None:
                check.setCheckState(Qt.Checked if active else Qt.Unchecked)
                check.setToolTip(
                    "Задание участвует в новых вариантах"
                    if active
                    else "Выключено: в новых вариантах не появляется"
                )
        table.blockSignals(False)
        for t in targets:
            row = row_by_id.get(t["id"])
            if row is not None:
                self._style_row(row, active)
        log_action(
            f"Задания: {changed} "
            f"{'включено' if active else 'выключено'} в тестах"
        )
        self._show_toast(
            f"{'Включено' if active else 'Выключено'} заданий: {changed}"
        )
        self._after_active_toggle()

    def _apply_level_to_selection(self) -> None:
        """Задаёт выделенным заданиям уровень из спиннера панели действий."""
        tasks = self._selected_tasks()
        if not tasks:
            self._show_toast("Выберите задания", error=True)
            return
        level = self.bulk_level_spin.value()
        targets = [t for t in tasks if int(t.get("level", 0)) != level]
        if not targets:
            self._show_toast("Уровень уже такой же")
            return
        try:
            changed = set_tasks_level(
                _state.filepath, [t["id"] for t in targets], level
            )
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._show_toast(f"Ошибка сохранения: {exc}", error=True)
            return
        row_by_id = {t.get("id"): row for row, t in enumerate(self.tasks)}
        level_updates = {}
        for t in targets:
            t["level"] = level
            level_updates[t.get("image_path", "")] = (
                level,
                int(t.get("reference_level", 0)),
            )
            row = row_by_id.get(t["id"])
            if row is not None:
                cell = self.task_table.item(row, 3)
                if cell is not None:
                    cell.setText(str(level))
        if 0 <= self.current_idx < len(self.tasks):
            current = self.tasks[self.current_idx]
            if current.get("id") in {t.get("id") for t in targets}:
                self.level_spin.setValue(level)
        self._sync_text_levels(level_updates)
        self._mark_levels_changed()
        log_action(f"Задания: уровень {level} задан для {changed}")
        self._show_toast(f"Уровень {level} задан для заданий: {changed}")

    def _open_group_skill_dialog(self) -> None:
        """Присваивает один микронавык всем выделенным заданиям."""
        tasks = self._selected_tasks()
        if not tasks:
            self._show_toast("Выберите задания", error=True)
            return
        if not self._skill_catalog:
            self._show_toast("Справочник микронавыков пуст", error=True)
            return

        dialog = _GroupSkillDialog(
            tasks, self._skill_catalog, self._task_skill_map, self
        )
        if dialog.exec() != QDialog.Accepted or dialog.selected_skill_id is None:
            return
        if self._skills_dirty and not self._save_task_skills(quiet=True):
            return

        skill_id = int(dialog.selected_skill_id)
        priority = dialog.priority_combo.currentData() or "средний"
        weight = _SKILL_WEIGHTS.get(priority, 0.6)
        paths = [
            task.get("image_path", "")
            for task in tasks
            if task.get("image_path")
        ]
        try:
            assigned = add_skill_to_tasks(
                _state.filepath, paths, skill_id, weight
            )
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._show_toast(
                f"Ошибка группового назначения: {exc}", error=True
            )
            return
        if not assigned:
            self._show_toast("Не удалось назначить микронавык", error=True)
            return

        skill_name = next(
            (
                name
                for catalog_id, name, _task_type in self._skill_catalog
                if int(catalog_id) == skill_id
            ),
            f"ID {skill_id}",
        )
        log_action(
            f"Микронавык «{skill_name}» присвоен заданиям: {assigned} "
            f"(приоритет: {priority})"
        )
        try:
            app_bridge.skills_editor_saved.emit()
        except Exception:
            pass
        # Групповое изменение сразу показываем в таблице: перечитываем
        # банк, сохраняя выделение, и применяем текущие фильтры.
        self._load_tasks(selected_paths=set(paths))
        self._show_toast(
            f"«{skill_name}» присвоен заданиям: {assigned} · {priority}"
        )

    def _reset_levels_for_tasks(self, tasks, *, confirm: bool = False) -> None:
        """Сбрасывает уровень заданий к эталонному (выделенные или показанные)."""
        targets = [
            t for t in tasks
            if t.get("id") is not None
            and int(t.get("level", 0)) != int(t.get("reference_level", 0))
        ]
        if not targets:
            self._show_toast("Уровни уже совпадают с эталонными")
            return
        if confirm and not ask_yes_no(
            self,
            "Сброс уровней",
            f"Сбросить уровень к эталонному для заданий: {len(targets)}?",
            yes_text="Сбросить",
            no_text="Отмена",
        ):
            return
        try:
            changed = reset_tasks_levels_to_reference(
                _state.filepath, [t["id"] for t in targets]
            )
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._show_toast(f"Ошибка сохранения: {exc}", error=True)
            return
        row_by_id = {t.get("id"): row for row, t in enumerate(self.tasks)}
        level_updates = {}
        for t in targets:
            t["level"] = t.get("reference_level", 0)
            ref = int(t.get("reference_level", 0))
            level_updates[t.get("image_path", "")] = (ref, ref)
            row = row_by_id.get(t["id"])
            if row is not None:
                cell = self.task_table.item(row, 3)
                if cell is not None:
                    cell.setText(str(t["level"]))
        if 0 <= self.current_idx < len(self.tasks):
            current = self.tasks[self.current_idx]
            if current.get("id") in {t.get("id") for t in targets}:
                self.level_spin.setValue(int(current.get("level", 0)))
        self._sync_text_levels(level_updates)
        self._mark_levels_changed()
        log_action(f"Задания: уровень сброшен к эталонному для {changed}")
        self._show_toast(f"Уровень сброшен к эталонному: {changed}")

    def _move_selected_dialog(self) -> None:
        """Выбор целевого номера для массового перемещения."""
        tasks = self._selected_tasks()
        if not tasks:
            self._show_toast("Выберите задания", error=True)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Переместить выбранные")
        remove_window_close_button(dialog)
        page_background(dialog)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(
            PageHeader(
                "Перемещение заданий",
                f"Выбрано заданий: {len(tasks)}. Файлы переедут в папку выбранного номера.",
                "fa5s.arrows-alt",
            )
        )
        num_row = QHBoxLayout()
        num_row.addWidget(filter_label("Целевой номер"))
        num_combo = QComboBox()
        num_combo.addItems([str(i) for i in current_profile().task_numbers()])
        num_row.addWidget(num_combo, 1)
        layout.addLayout(num_row)
        hint = QLabel(
            "Файлы, чьи имена уже заняты в целевой папке, будут пропущены. "
            "Задания без файлов обновят номер только в базе."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"color: {Theme.TEXT_TERTIARY}; font-size: {Theme.FONT_SIZE_BODY}px;"
            "background: transparent;"
        )
        layout.addWidget(hint)
        layout.addStretch()
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = make_button("Отмена", "secondary", parent=dialog)
        cancel_btn.clicked.connect(dialog.reject)
        btn_row.addWidget(cancel_btn)
        move_btn = make_button("Переместить", "primary", "fa5s.arrows-alt", parent=dialog)
        move_btn.clicked.connect(dialog.accept)
        btn_row.addWidget(move_btn)
        layout.addLayout(btn_row)
        dialog.resize(520, 260)
        fit_window_to_screen(dialog, min_size=(420, 220))
        if dialog.exec() == QDialog.Accepted:
            self._bulk_move_tasks(tasks, num_combo.currentText(), confirmed=True)

    def _bulk_move_tasks(self, tasks, new_num: str, *, confirmed: bool = False) -> None:
        """Перемещает выбранные задания в другой номер: файлы + один коммит в базе."""
        movable = []
        for t in tasks:
            path = t.get("image_path", "").strip().replace("\\", "/").lstrip("/")
            if "/" not in path:
                continue
            old_num, filename = path.split("/", 1)
            if old_num == new_num or not filename:
                continue
            movable.append((t, path, filename))
        if not movable:
            self._show_toast("Нечего перемещать: номер уже такой же")
            return
        if not confirmed and not ask_yes_no(
            self,
            "Перемещение заданий",
            f"Переместить заданий в номер {new_num}: {len(movable)}?\n"
            "Файлы с совпадающими именами в целевой папке будут пропущены.",
            yes_text="Переместить",
            no_text="Отмена",
        ):
            return
        base_dir = os.path.abspath(_state.filepath) if _state.filepath else read_set_txt()
        if not base_dir:
            self._show_toast(
                "Папка данных не задана. Откройте мастер настройки.", error=True
            )
            return
        base_dir = os.path.abspath(base_dir)
        storage = TaskStorage(base_dir)
        new_dir = storage.task_dir(new_num)

        # Освобождаем дескриптор предпросмотра до перемещения файлов (Windows).
        self._preview_path = ""
        self.image_label.show_message("Перемещение заданий…")

        updates = []
        reserved = set()
        skipped = 0
        errors = []
        try:
            os.makedirs(new_dir, exist_ok=True)
            for _t, old_path, filename in movable:
                new_path = f"{new_num}/{filename}"
                new_full = os.path.normpath(os.path.join(new_dir, filename))
                if new_path in reserved or os.path.exists(new_full):
                    skipped += 1
                    continue
                actual_source = storage.resolve_abs(old_path) or storage.resolve_abs(filename)
                try:
                    if actual_source and os.path.normpath(actual_source) != new_full:
                        shutil.move(actual_source, new_full)
                    updates.append((old_path, new_path))
                    reserved.add(new_path)
                except OSError as exc:
                    errors.append(f"{filename}: {exc}")
            if updates:
                db_file = self.db_path or os.path.join(base_dir, "database.db")
                data_dir = db_write.data_dir_of(db_file)

                def _move_in_db() -> None:
                    # Одна транзакция на все пары: commit или откат, без
                    # полупереехавших путей и без блокировки после ошибки.
                    with db_write.transaction(db_file) as conn:
                        for old_path, new_path in updates:
                            dup = conn.execute(
                                "SELECT id FROM tasks"
                                " WHERE image_path = ? AND image_path != ?",
                                (new_path, old_path),
                            ).fetchone()
                            if dup:
                                conn.execute(
                                    "DELETE FROM tasks WHERE id = ?", (dup[0],)
                                )
                        conn.executemany(
                            "UPDATE tasks SET image_path = ? WHERE image_path = ?",
                            [(new, old) for old, new in updates],
                        )
                        conn.executemany(
                            "UPDATE task_skills SET task_id = ? WHERE task_id = ?",
                            [(new, old) for old, new in updates],
                        )

                ok, result = run_db_write(
                    self,
                    "Обновление путей заданий…",
                    _move_in_db,
                    base_path=data_dir,
                    title="Перемещение заданий",
                )
                if not ok:
                    self._load_tasks()
                    self._show_toast(
                        "Ошибка перемещения: "
                        f"{db_write.explain(result, data_dir)}",
                        error=True,
                    )
                    return
                # Связи заданий переехали на новые пути — снимок набора устарел.
                ref_cache.invalidate(db_file)
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._load_tasks()
            self._show_toast(f"Ошибка перемещения: {exc}", error=True)
            return
        self._refresh_text()
        self._load_tasks()
        try:
            app_bridge.tasks_editor_saved.emit()
        except Exception:
            pass
        summary = f"Перемещено: {len(updates)}"
        if skipped:
            summary += f", пропущено (совпадения имён): {skipped}"
        if errors:
            summary += f", ошибок: {len(errors)}"
        self._show_toast(summary, error=bool(errors))
        log_action(
            f"Задания перемещены в номер {new_num}: {len(updates)}"
            + (f", пропущено: {skipped}" if skipped else "")
        )

    def _delete_selected(self) -> None:
        """Удаляет выделенные записи из базы; файлы на диске сохраняются."""
        tasks = self._selected_tasks()
        if not tasks:
            self._show_toast("Выберите задания", error=True)
            return
        preview = "\n".join(t.get("image_path", "") for t in tasks[:10])
        if len(tasks) > 10:
            preview += f"\n… и ещё {len(tasks) - 10}"
        if not ask_yes_no(
            self,
            "Удалить задания",
            f"Удалить записей заданий из базы: {len(tasks)}?\n\n"
            f"{preview}\n\n"
            "Файлы останутся на диске. Навыки и ошибки этих заданий тоже будут удалены.",
            yes_text="Удалить",
            no_text="Отмена",
        ):
            return
        try:
            deleted = delete_tasks_by_ids(
                _state.filepath,
                [t["id"] for t in tasks if t.get("id") is not None],
            )
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            show_message(
                self,
                QMessageBox.Warning,
                "Не удалось удалить",
                f"Записи не удалены: {exc}",
            )
            return
        self._refresh_text()
        self._load_tasks()
        try:
            app_bridge.tasks_editor_saved.emit()
        except Exception:
            pass
        log_action(f"Удалены задания из базы (файлы сохранены): {len(deleted)}")
        self._show_toast(f"Удалено заданий: {len(deleted)}")

    def _after_active_toggle(self) -> None:
        """Обновляет счётчик, а при фильтре по статусу — и список.

        ``tasks_editor_saved`` здесь не шлём: он перечитывает таблицу во
        всех открытых редакторах, и список прыгал бы под курсором на
        каждый клик. Счётчики графиков пересчитываются по mtime базы.
        """
        if not self._show_inactive and not self._filters_dirty:
            paths = {
                self.tasks[row].get("image_path", "")
                for row in self._selected_rows()
                if 0 <= row < len(self.tasks)
            }
            paths.discard("")
            self._apply_filter_and_sort(
                preserve_selection=True, selected_paths=paths or None
            )
            return
        self._update_count_badge()


    def _load_task_skills_tab(self):
        """Показывает справочник микронавыков текущего номера задания."""
        table = getattr(self, "task_skills_table", None)
        if table is None:
            return
        self._stop_task_skills_autosave()
        table.blockSignals(True)
        try:
            table.setRowCount(0)
            self._skills_dirty = False
            if not (0 <= self.current_idx < len(self.tasks)):
                self._skills_loaded_path = ""
                self._clear_task_skills_header()
                return
            task = self.tasks[self.current_idx]
            path = task.get("image_path", "")
            self._skills_loaded_path = path
            self.save_preview_btn.setEnabled(bool(path))
            if not path:
                self._clear_task_skills_header()
                return

            number_text, _sep, _name = path.partition("/")
            task_type = int(number_text) if number_text.isdigit() else None
            available = [
                row for row in self._skill_catalog
                if task_type is not None and row[2] == task_type
            ]

            assigned_rows = (
                list_task_skills(_state.filepath, path) if _state.filepath else []
            )
            assigned_weights = {
                skill_id: weight for skill_id, _name, weight in assigned_rows
            }
            known_ids = {skill_id for skill_id, _n, _t in available}
            for skill_id, skill_name, _weight in assigned_rows:
                if skill_id not in known_ids:
                    available.append(
                        (skill_id, skill_name, task_type or 0)
                    )
            available.sort(key=lambda row: row[1].lower())

            for skill_id, skill_name, _task_type in available:
                row = table.rowCount()
                table.insertRow(row)
                item = QTableWidgetItem(skill_name)
                item.setData(Qt.UserRole, skill_id)
                item.setToolTip(skill_name)
                item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                assigned = skill_id in assigned_weights
                item.setCheckState(Qt.Checked if assigned else Qt.Unchecked)
                table.setItem(row, 0, item)

                combo = QComboBox()
                for priority in _SKILL_PRIORITIES:
                    combo.addItem(priority.capitalize(), priority)
                priority = _skill_priority_from_weight(
                    assigned_weights.get(skill_id, 0.6)
                )
                index = combo.findData(priority)
                if index >= 0:
                    combo.setCurrentIndex(index)
                combo.setEnabled(assigned)
                combo.setToolTip("Приоритет микронавыка для этого задания")
                combo.currentIndexChanged.connect(
                    lambda _index, c=combo: self._on_task_skill_priority_changed(c)
                )
                table.setCellWidget(row, 1, combo)

            self._update_task_skills_count()
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._skills_loaded_path = ""
            if hasattr(self, "save_preview_btn"):
                self.save_preview_btn.setEnabled(False)
            self._show_toast(f"Не удалось прочитать микронавыки: {exc}", error=True)
        finally:
            table.blockSignals(False)

    def _clear_task_skills_header(self) -> None:
        if hasattr(self, "task_skills_count_badge"):
            self.task_skills_count_badge.setText("0/0")
        if hasattr(self, "save_preview_btn"):
            self.save_preview_btn.setEnabled(False)

    def _on_task_skill_item_changed(self, item) -> None:
        if item is None or item.column() != 0:
            return
        combo = self.task_skills_table.cellWidget(item.row(), 1)
        checked = item.checkState() == Qt.Checked
        if combo is not None:
            combo.setEnabled(checked)
        self._skills_dirty = True
        self._schedule_task_skills_autosave()
        self._update_task_skills_count()

    def _on_task_skill_priority_changed(self, combo) -> None:
        if not combo.isEnabled():
            return
        self._skills_dirty = True
        self._schedule_task_skills_autosave()

    # -----------------------------------------------------------------------
    # Правка микронавыка из списка задания
    # -----------------------------------------------------------------------

    def _rename_selected_skill(self) -> None:
        """Кнопка «карандаш»: правит микронавык выбранной строки."""
        table = getattr(self, "task_skills_table", None)
        if table is None:
            return
        row = table.currentRow()
        if row < 0:
            self._show_toast("Выберите микронавык в списке", error=True)
            return
        self._edit_task_skill(row)

    def _show_task_skills_menu(self, pos) -> None:
        """Контекстное меню строки: те же действия, что и кнопкой."""
        table = getattr(self, "task_skills_table", None)
        if table is None:
            return
        index = table.indexAt(pos)
        if not index.isValid():
            return
        row = index.row()
        table.selectRow(row)
        menu = QMenu(table)
        edit_action = menu.addAction("Изменить название и приоритет…")
        if menu.exec(table.viewport().mapToGlobal(pos)) is edit_action:
            self._edit_task_skill(row)

    def _edit_task_skill(self, row: int) -> None:
        """Переименование микронавыка и смена приоритета прямо в списке.

        Названия навыков общие для всех заданий, поэтому имя и приоритет по
        умолчанию пишутся в справочник сразу. У отмеченного навыка заодно
        меняется приоритет этого задания: строка не должна расходиться с
        базой, а автосохранение запишет новый вес связи.
        """
        table = getattr(self, "task_skills_table", None)
        if table is None:
            return
        item = table.item(row, 0)
        if item is None:
            return
        skill_id = int(item.data(Qt.UserRole))
        old_name = item.text()
        combo = table.cellWidget(row, 1)
        current_priority = (
            combo.currentData() if combo is not None else "средний"
        ) or "средний"
        attached = item.checkState() == Qt.Checked

        from app.ui_qt.editors.skills_editor import SkillFormDialog

        dialog = SkillFormDialog(
            self,
            title="Редактировать микронавык",
            initial_name=old_name,
            initial_priority=current_priority,
        )
        if not dialog.exec():
            return

        new_name, new_priority = dialog.get_data()
        new_priority = str(new_priority or "средний").lower()
        if new_name == old_name and new_priority == current_priority:
            return

        db_file = self.db_path or (
            os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        )
        if not db_file:
            self._show_toast("Не найден путь к базе данных", error=True)
            return

        try:
            data_dir = db_write.data_dir_of(db_file)

            def _action() -> None:
                # Имя и приоритет по умолчанию живут в справочнике skills и
                # общие для всех заданий; вес связи этого задания пишется
                # автосохранением списка.
                with db_write.transaction(db_file) as conn:
                    conn.execute(
                        "UPDATE skills SET skill_name = ?, priority = ? "
                        "WHERE skill_id = ?",
                        (new_name, new_priority, skill_id),
                    )

            ok, result = run_db_write(
                self,
                f"Сохранение микронавыка «{new_name}»…",
                _action,
                base_path=data_dir,
                title="Изменение микронавыка",
            )
            if not ok:
                if isinstance(result, sqlite3.IntegrityError) or "UNIQUE" in str(result):
                    self._show_toast(
                        "Навык с таким названием уже существует", error=True
                    )
                else:
                    self._show_toast(
                        "Не удалось изменить микронавык: "
                        + db_write.explain(result, data_dir),
                        error=True,
                    )
                return
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._show_toast(f"Не удалось изменить микронавык: {exc}", error=True)
            return
        ref_cache.invalidate(db_file)

        table.blockSignals(True)
        try:
            item.setText(new_name)
            item.setToolTip(new_name)
        finally:
            table.blockSignals(False)

        if combo is not None:
            index = combo.findData(new_priority)
            if index >= 0:
                if attached:
                    # Сигнал комбо отметит изменение и запустит автосохранение.
                    combo.setCurrentIndex(index)
                else:
                    combo.blockSignals(True)
                    try:
                        combo.setCurrentIndex(index)
                    finally:
                        combo.blockSignals(False)

        self._skill_catalog = [
            (entry[0], new_name, entry[2]) if entry[0] == skill_id else entry
            for entry in self._skill_catalog
        ]
        self._populate_skill_filter(self._skill_catalog)

        log_action(
            f"Изменён микронавык «{old_name}» → «{new_name}» (ID {skill_id}, "
            f"приоритет {current_priority} → {new_priority})"
        )
        self._show_toast(f"Микронавык «{new_name}» обновлён")
        try:
            app_bridge.skills_editor_saved.emit()
        except Exception:
            pass

    def _update_task_skills_count(self) -> None:
        table = getattr(self, "task_skills_table", None)
        if table is None or not hasattr(self, "task_skills_count_badge"):
            return
        selected = sum(
            1
            for row in range(table.rowCount())
            if (item := table.item(row, 0)) is not None
            and item.checkState() == Qt.Checked
        )
        total = table.rowCount()
        self.task_skills_count_badge.setText(f"{selected}/{total}")
        self.task_skills_count_badge.setToolTip(
            f"Отмечено микронавыков: {selected}. Доступно для задания: {total}."
        )

    def _stop_task_skills_autosave(self) -> None:
        timer = getattr(self, "_skills_autosave_timer", None)
        if timer is not None:
            timer.stop()

    def _schedule_task_skills_autosave(self) -> None:
        timer = getattr(self, "_skills_autosave_timer", None)
        if timer is not None:
            timer.start()

    def _autosave_task_skills(self) -> None:
        """Тихо сохраняет микронавыки, не дожидаясь кнопки «Сохранить»."""
        if getattr(self, "_skills_dirty", False):
            self._save_task_skills(quiet=True)

    def _save_task_skills(self, quiet: bool = False) -> bool:
        """Записывает отмеченные микронавыки текущего задания в базу."""
        self._stop_task_skills_autosave()
        path = self._skills_loaded_path
        if not path:
            if not quiet:
                self._show_toast("Сначала выберите задание", error=True)
            return True
        if not self._skills_dirty:
            if not quiet:
                self._show_toast("Изменений нет")
            return True

        table = self.task_skills_table
        selected = []
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is None or item.checkState() != Qt.Checked:
                continue
            skill_id = item.data(Qt.UserRole)
            combo = table.cellWidget(row, 1)
            priority = combo.currentData() if combo is not None else "средний"
            weight = _SKILL_WEIGHTS.get(priority, 0.6)
            selected.append((int(skill_id), weight))

        try:
            save_task_skills(_state.filepath, path, selected)
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            self._show_toast(f"Ошибка сохранения микронавыков: {exc}", error=True)
            return False

        self._skills_dirty = False
        if selected:
            self._task_skill_map[path] = {skill_id for skill_id, _w in selected}
        else:
            self._task_skill_map.pop(path, None)

        if not quiet:
            log_action(
                f"Микронавыки задания {path}: сохранено {len(selected)}"
            )
            try:
                app_bridge.skills_editor_saved.emit()
            except Exception:
                pass

            message = f"Сохранено микронавыков: {len(selected)}"
            if (
                self._skill_filter_id is not None
                and self._skill_filter_id
                not in self._task_skill_map.get(path, ())
            ):
                # Таблицу не перестраиваем: отмечаем, что её можно обновить
                # вручную, когда пользователь закончит редактирование.
                self._filters_dirty = True
                self._style_refresh_table_button()
                message += " · нажмите «Обновить»"
            self._show_toast(message)
        return True

