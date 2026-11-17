"""Qt-диалоги редактора заданий (замена old_tk_dialogs на PySide6).

- show_add_task_dialog — добавление задачи: изображение из буфера обмена,
  префикс/ответ/сложность/номер задания, привязка микронавыков.
- show_error_management_dialog — работа с ошибками: таблица ошибок,
  правка ответа, каскадный пересчёт оценок в test_history.
"""

import os
import random

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app import _state
from app.core.action_log import log_action
from app.core.db_pool import DEFAULT_TIMEOUT, SCREEN_TIMEOUT, get_connection
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import list_tasks, upsert_task
from app.core import log_repo, ref_cache, test_history_repo
from app.ui_qt.design.widgets import remove_window_close_button
from app.ui_qt.theme import Theme


def _parent_window():
    return QApplication.activeWindow()


def _styled_table(headers, widths=None):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    header = table.horizontalHeader()
    header.setStretchLastSection(True)
    if widths:
        for col, width in enumerate(widths):
            table.setColumnWidth(col, width)
    table.setStyleSheet(
        f"QTableWidget {{ background: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};"
        f" border-radius: 6px; gridline-color: {Theme.DIVIDER}; }}"
        f"QHeaderView::section {{ background: {Theme.BG_CARD}; border: none;"
        f" border-bottom: 1px solid {Theme.BORDER}; padding: 6px; font-weight: bold; }}"
    )
    return table


def _btn(text, primary=False, danger=False):
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    if primary:
        color, hover = Theme.PRIMARY, Theme.PRIMARY_HOVER
    elif danger:
        color, hover = Theme.DANGER, "#BE123C"
    else:
        color, hover = Theme.BG_PANEL, Theme.BG_CARD
    text_color = "white" if (primary or danger) else Theme.TEXT_PRIMARY
    border = "" if (primary or danger) else f" border: 1px solid {Theme.BORDER};"
    btn.setStyleSheet(
        f"QPushButton {{ background: {color}; color: {text_color};{border}"
        f" border-radius: 6px; padding: 8px 14px; font-weight: bold; }}"
        f"QPushButton:hover {{ background: {hover}; }}"
    )
    return btn


def _field(text):
    label = QLabel(text)
    label.setStyleSheet(f"color: {Theme.TEXT_SECONDARY};")
    return label


# --------------------------------------------------------------------------- #
#  Добавление задачи
# --------------------------------------------------------------------------- #

class _AddTaskDialog(QDialog):
    PREVIEW_W, PREVIEW_H = 600, 500

    def __init__(self, task_type=None, skill_id=None, on_save_callback=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить задачу")
        remove_window_close_button(self)
        self.resize(1400, 900)
        self._on_save_callback = on_save_callback
        self._image = None  # QPixmap текущего изображения
        self._db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""

        root = QHBoxLayout(self)

        # -------- левая половина: изображение и поля ---------------------
        left = QVBoxLayout()
        root.addLayout(left, 0)

        self.preview = QLabel("Вставьте изображение из буфера обмена")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(self.PREVIEW_W, self.PREVIEW_H)
        self.preview.setStyleSheet(
            f"background: white; border: 2px solid {Theme.BORDER}; border-radius: 4px;"
            f" color: {Theme.TEXT_MUTED};"
        )
        left.addWidget(self.preview)

        form = QGridLayout()
        left.addLayout(form)
        form.addWidget(_field("Префикс:"), 0, 0)
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setFixedWidth(340)
        form.addWidget(self.prefix_edit, 0, 1)
        form.addWidget(_field("Ответ:"), 1, 0)
        self.answer_edit = QLineEdit()
        form.addWidget(self.answer_edit, 1, 1)
        form.addWidget(_field("Сложность (0-2):"), 2, 0)
        self.difficulty_combo = QComboBox()
        self.difficulty_combo.addItems(["0", "1", "2"])
        form.addWidget(self.difficulty_combo, 2, 1)
        form.addWidget(_field("Задание:"), 3, 0)
        self.task_num_combo = QComboBox()
        self.task_num_combo.addItems(
            [str(i) for i in current_profile().task_numbers()]
        )
        self.task_num_combo.currentTextChanged.connect(self._refresh_skills_list)
        form.addWidget(self.task_num_combo, 3, 1)
        form.setColumnStretch(1, 1)

        left.addStretch()
        paste_btn = _btn("📋 Вставить изображение")
        paste_btn.clicked.connect(self._insert_image)
        left.addWidget(paste_btn)
        save_btn = _btn("💾 Сохранить", primary=True)
        save_btn.clicked.connect(self._save_data)
        left.addWidget(save_btn)
        close_btn = _btn("✕ Закрыть", danger=True)
        close_btn.clicked.connect(self.close)
        left.addWidget(close_btn)

        # -------- правая половина: навыки --------------------------------
        right = QVBoxLayout()
        root.addLayout(right, 1)

        caption = QLabel("Доступные микронавыки:")
        caption.setStyleSheet("font-weight: bold;")
        right.addWidget(caption)

        self.skills_list = QListWidget()
        self.skills_list.itemDoubleClicked.connect(lambda _item: self._add_selected_skill())
        right.addWidget(self.skills_list, 1)

        prio_row = QHBoxLayout()
        prio_row.addWidget(_field("Приоритет:"))
        self.priority_combo = QComboBox()
        self.priority_combo.addItems(["низкий", "средний", "высокий"])
        self.priority_combo.setCurrentText("средний")
        prio_row.addWidget(self.priority_combo)
        prio_row.addStretch()
        right.addLayout(prio_row)

        self.selected_table = _styled_table(["Навык", "Приоритет"], widths=[430])
        right.addWidget(self.selected_table, 1)

        add_btn = _btn("➕ Добавить к задаче")
        add_btn.clicked.connect(self._add_selected_skill)
        right.addWidget(add_btn)
        remove_btn = _btn("❌ Убрать выделенный")
        remove_btn.clicked.connect(self._remove_selected_skill)
        right.addWidget(remove_btn)
        clear_btn = _btn("🗑 Очистить поля", danger=True)
        clear_btn.clicked.connect(self._clear_fields)
        right.addWidget(clear_btn)

        # все навыки: (skill_id, skill_name, task_type, priority)
        self._all_skills = []
        try:
            # Список навыков для диалога: короткий экранный таймаут.
            conn = get_connection(self._db_path, timeout=SCREEN_TIMEOUT)
            c = conn.cursor()
            c.execute(
                "SELECT skill_id, skill_name, task_type, priority "
                "FROM skills ORDER BY task_type, skill_name"
            )
            self._all_skills = c.fetchall()
            # Соединение остаётся в пуле: close() закрыл бы общий файл базы.
        except Exception as e:
            self.skills_list.addItem(f"Ошибка загрузки навыков: {e}")

        self._selected_skills = []  # (skill_id, display_name, priority)

        if task_type is not None:
            self.task_num_combo.setCurrentText(str(task_type))
        self._refresh_skills_list(self.task_num_combo.currentText())

        if skill_id is not None:
            for row in range(self.skills_list.count()):
                item = self.skills_list.item(row)
                if item.data(Qt.UserRole) == skill_id:
                    self.skills_list.setCurrentItem(item)
                    self._add_selected_skill()
                    break

    # ------------------------------------------------------------------
    def _refresh_skills_list(self, task_type_val):
        self.skills_list.clear()
        for sid, sname, stype, _prio in self._all_skills:
            if str(stype) == str(task_type_val):
                item = QListWidgetItem(f"{sname} (ID: {sid})")
                item.setData(Qt.UserRole, sid)
                self.skills_list.addItem(item)

    def _insert_image(self):
        clipboard_image = QGuiApplication.clipboard().image()
        if clipboard_image.isNull():
            QMessageBox.warning(self, "Ошибка", "Буфер обмена пуст или не содержит изображение")
            return
        pixmap = QPixmap.fromImage(clipboard_image)
        self._set_preview(pixmap)

    def _set_preview(self, pixmap):
        self._image = pixmap
        ratio = pixmap.width() / max(pixmap.height(), 1)
        box_ratio = self.PREVIEW_W / self.PREVIEW_H
        if ratio > box_ratio:
            scaled = pixmap.scaledToWidth(self.PREVIEW_W, Qt.SmoothTransformation)
        else:
            scaled = pixmap.scaledToHeight(self.PREVIEW_H, Qt.SmoothTransformation)
        self.preview.setPixmap(scaled)

    def _add_selected_skill(self):
        item = self.skills_list.currentItem()
        if item is None:
            QMessageBox.warning(self, "Внимание", "Сначала выберите микронавык из списка!")
            return
        skill_id = item.data(Qt.UserRole)
        prio = self.priority_combo.currentText().strip() or "средний"
        if any(sid == skill_id for sid, _n, _p in self._selected_skills):
            QMessageBox.information(self, "Инфо", "Этот навык уже добавлен к задаче.")
            return
        self._selected_skills.append((skill_id, item.text(), prio))
        table = self.selected_table
        row = table.rowCount()
        table.insertRow(row)
        table.setItem(row, 0, QTableWidgetItem(item.text()))
        table.setItem(row, 1, QTableWidgetItem(prio))
        self.skills_list.clearSelection()

    def _remove_selected_skill(self):
        row = self.selected_table.currentRow()
        if row < 0:
            return
        self.selected_table.removeRow(row)
        del self._selected_skills[row]

    def _clear_fields(self):
        self._image = None
        self.preview.setPixmap(QPixmap())
        self.preview.setText("Вставьте изображение из буфера обмена")
        self.prefix_edit.clear()
        self.answer_edit.clear()
        self.task_num_combo.setCurrentText("1")
        self.difficulty_combo.setCurrentText("0")
        self.priority_combo.setCurrentText("средний")
        self._refresh_skills_list("1")
        self.selected_table.setRowCount(0)
        self._selected_skills.clear()

    def _save_data(self):
        if self._image is None:
            QMessageBox.warning(self, "Предупреждение", "Сначала вставьте изображение!")
            return
        prefix = self.prefix_edit.text().strip()
        answer = self.answer_edit.text().strip()
        difficulty = self.difficulty_combo.currentText().strip()
        task_num = self.task_num_combo.currentText().strip()
        if not prefix:
            QMessageBox.warning(self, "Ошибка", "Введите префикс!")
            return
        if not answer:
            QMessageBox.warning(self, "Ошибка", "Введите ответ!")
            return
        if difficulty not in ("0", "1", "2"):
            QMessageBox.warning(self, "Ошибка", "Сложность должна быть от 0 до 2!")
            return
        valid_numbers = [str(i) for i in current_profile().task_numbers()]
        if task_num not in valid_numbers:
            QMessageBox.warning(
                self,
                "Ошибка",
                f"Выберите задание от 1 до {current_profile().task_count}!",
            )
            return

        task_filename = f"{prefix}_{random.randint(1000000, 9999999)}.jpg"
        task_dir = TaskStorage(_state.filepath).ensure_task_dir(task_num)
        image_path = os.path.join(task_dir, task_filename)
        try:
            # как в легаси: градации серого, JPEG, качество 95
            source = self._image.toImage()
            gray = source.convertToFormat(QImage.Format_Grayscale8)
            gray.save(image_path, "JPEG", quality=95)
            upsert_task(_state.filepath, f"{task_num}/{task_filename}", answer, difficulty, difficulty)
            if self._selected_skills:
                try:
                    # Запись связей задания и навыков: ждём освобождения базы.
                    conn = get_connection(self._db_path, timeout=DEFAULT_TIMEOUT)
                    c = conn.cursor()
                    weight_map = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
                    db_task_id = f"{task_num}/{task_filename}"
                    for skill_id, _name, prio in self._selected_skills:
                        weight = weight_map.get(prio, 0.6)
                        c.execute(
                            "INSERT OR IGNORE INTO task_skills (task_id, skill_id, weight) "
                            "VALUES (?, ?, ?)",
                            (db_task_id, skill_id, weight),
                        )
                    conn.commit()
                    # Новые связи задания — снимок набора task_skills устарел.
                    ref_cache.invalidate(self._db_path)
                except Exception as db_error:
                    print(f"Ошибка сохранения связей: {db_error}")
            self._image = None
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Вставьте изображение из буфера обмена")
            self.answer_edit.clear()
            if self._on_save_callback:
                self._on_save_callback()
            try:
                from app.ui_qt.bridge import app_bridge
                app_bridge.tasks_editor_saved.emit()
            except Exception:
                pass
            log_action(
                f"Добавлено задание №{task_num}: {task_filename}, "
                f"ответ «{answer}», сложность {difficulty}"
            )
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")


def show_add_task_dialog(task_type=None, skill_id=None, on_save_callback=None):
    """Диалог добавления задачи (модальный, как легаси-версия с wait_window).

    task_type — номер задания (1-10) для предвыбора.
    skill_id — ID навыка для авто-добавления.
    on_save_callback — вызывается после успешного сохранения задачи.
    """
    if not _state.filepath:
        return
    dialog = _AddTaskDialog(
        task_type=task_type,
        skill_id=skill_id,
        on_save_callback=on_save_callback,
        parent=_parent_window(),
    )
    dialog.exec()


# --------------------------------------------------------------------------- #
#  Ошибки: таблица, правка ответа, каскадный пересчёт
# --------------------------------------------------------------------------- #

class _CascadePreviewDialog(QDialog):
    """Предпросмотр каскадного пересчёта: кто будет обновлён / нет."""

    def __init__(self, affected_update, affected_no_update, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Каскадный пересчёт")
        remove_window_close_button(self)
        self.resize(1400, 700)
        layout = QVBoxLayout(self)

        if affected_update:
            caption = QLabel(f"Будут обновлены: {len(affected_update)} учеников")
            caption.setStyleSheet("font-weight: bold; color: green;")
            layout.addWidget(caption)
            table = _styled_table(
                ["Дата", "Класс", "ФИО", "Вариант", "Задание", "Ответ", "Старая оценка", "Новая оценка"]
            )
            for item in affected_update:
                row = table.rowCount()
                table.insertRow(row)
                values = (
                    item["date"], item["class"], item["fio"], item["variant"],
                    f"№{item['task_num']}", item["student_answer"],
                    f"{item['old_grade']} ({item['old_total']} бал.)",
                    f"{item['new_grade']} ({item['new_total']} бал.)",
                )
                for col, value in enumerate(values):
                    table.setItem(row, col, QTableWidgetItem(str(value)))
                for col in range(table.columnCount()):
                    table.item(row, col).setBackground(QColor(Theme.SUCCESS).lighter(170))
            layout.addWidget(table, 1)

        if affected_no_update:
            caption = QLabel(f"⚠️ Не будут обновлены: {len(affected_no_update)} учеников")
            caption.setStyleSheet("font-weight: bold; color: orange;")
            layout.addWidget(caption)
            table = _styled_table(
                ["Дата", "Класс", "ФИО", "Вариант", "Задание", "Ответ", "Оценка"]
            )
            for item in affected_no_update:
                row = table.rowCount()
                table.insertRow(row)
                values = (
                    item["date"], item["class"], item["fio"], item["variant"],
                    f"№{item['task_num']}", item["student_answer"],
                    f"{item['old_grade']} ({item['old_total']} бал.)",
                )
                for col, value in enumerate(values):
                    table.setItem(row, col, QTableWidgetItem(str(value)))
                for col in range(table.columnCount()):
                    table.item(row, col).setBackground(QColor(Theme.BG_CARD))
            layout.addWidget(table, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        apply_btn = _btn("Внести изменения", primary=True)
        apply_btn.clicked.connect(self.accept)
        btn_row.addWidget(apply_btn)
        cancel_btn = _btn("Отмена")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)


class _ErrorManagementDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ошибки")
        remove_window_close_button(self)
        self.resize(1400, 800)
        self._all_error_filenames = []
        self._error_rows = []
        self._current_pixmap = None

        root = QVBoxLayout(self)

        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по имени файла…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _text: self._render_rows())
        search_row.addWidget(self.search_edit, 1)
        root.addLayout(search_row)

        self.tree = _styled_table(
            ["№", "Имя файла", "Верный ответ", "Кол-во ошибок"],
            widths=[50, 420, 420],
        )
        self.tree.setColumnWidth(3, 160)
        self.tree.selectionModel().currentRowChanged.connect(self._on_select_row)
        root.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        root.addLayout(bottom, 1)

        self.image_label = QLabel("Выберите элемент для отображения изображения")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumWidth(520)
        self.image_label.setStyleSheet(
            f"background: white; border: 1px solid {Theme.BORDER}; border-radius: 6px;"
            f" color: {Theme.TEXT_MUTED};"
        )
        bottom.addWidget(self.image_label, 1)

        edit_form = QGridLayout()
        bottom.addLayout(edit_form, 1)

        edit_form.addWidget(_field("Имя файла:"), 0, 0)
        self.filename_combo = QComboBox()
        self.filename_combo.setEditable(True)
        self.filename_combo.setInsertPolicy(QComboBox.NoInsert)
        self.filename_combo.activated.connect(self._on_combo_activated)
        edit_form.addWidget(self.filename_combo, 0, 1)

        edit_form.addWidget(_field("Верный ответ:"), 1, 0)
        self.answer_edit = QLineEdit()
        edit_form.addWidget(self.answer_edit, 1, 1)

        edit_form.addWidget(_field("Сложность (0,1,2):"), 2, 0)
        self.difficulty_spin = QSpinBox()
        self.difficulty_spin.setRange(0, 3)
        edit_form.addWidget(self.difficulty_spin, 2, 1)
        edit_form.setColumnStretch(1, 1)

        for row, (text, handler, primary) in enumerate([
            ("🔄 Каскадный пересчёт", self._save_changes, True),
            ("💾 Сохранить ответ (без пересчёта)", self._save_answer_only, False),
            ("🗑 Убрать из отчёта", self._remove_selected, False),
            ("❌ Убрать все ошибки", self._remove_all, False),
        ], start=3):
            btn = _btn(text, primary=primary, danger=(text.startswith("❌")))
            btn.clicked.connect(handler)
            edit_form.addWidget(btn, row, 0, 1, 2)

        close_btn = _btn("✕ Закрыть")
        close_btn.clicked.connect(self.close)
        edit_form.addWidget(close_btn, 7, 0, 1, 2)

        self._update_tree()

    # ------------------------------------------------------------------
    def _update_tree(self):
        """Перечитывает ошибки из базы и перерисовывает таблицу."""
        selected = self.filename_combo.currentText().strip()
        mistakes = log_repo.count_mistakes_per_task(_state.filepath)
        ans_map = {}
        for task in list_tasks(_state.filepath):
            task_name = os.path.basename(task["image_path"])
            ans_map[task_name] = (task["answer"], str(task["level"]))
        data_list = []
        for filename_val, count_errors in mistakes:
            base = os.path.basename(filename_val)
            answer = ans_map.get(base, ("Данного файла нет в ответах", " "))[0]
            data_list.append((filename_val, answer, count_errors))
        data_list.sort(key=lambda x: x[2], reverse=True)
        self._error_rows = [
            (i + 1, filename_val, answer, count_errors)
            for i, (filename_val, answer, count_errors) in enumerate(data_list)
        ]
        self._all_error_filenames = sorted(f[0] for f in data_list)

        self.filename_combo.blockSignals(True)
        self.filename_combo.clear()
        self.filename_combo.addItems(self._all_error_filenames)
        index = self.filename_combo.findText(selected)
        if index >= 0:
            self.filename_combo.setCurrentIndex(index)
        self.filename_combo.blockSignals(False)

        self._render_rows(preferred=selected)

    def _filtered_rows(self):
        query = self.search_edit.text().strip().lower()
        if not query:
            return list(self._error_rows)
        return [
            row
            for row in self._error_rows
            if query in row[1].lower() or query in os.path.basename(row[1]).lower()
        ]

    def _render_rows(self, preferred=None):
        """Заполняет таблицу с учётом строки поиска по имени файла."""
        if preferred is None:
            preferred = self.filename_combo.currentText().strip()
        rows = self._filtered_rows()
        select_row = -1
        for i, (_num, filename_val, _answer, _count) in enumerate(rows):
            if filename_val == preferred:
                select_row = i
                break

        self.tree.selectionModel().blockSignals(True)
        self.tree.setRowCount(0)
        for num, filename_val, answer, count_errors in rows:
            row = self.tree.rowCount()
            self.tree.insertRow(row)
            for col, value in enumerate(
                (num, filename_val, answer, str(count_errors))
            ):
                self.tree.setItem(row, col, QTableWidgetItem(str(value)))
        self.tree.selectionModel().blockSignals(False)

        if select_row < 0 and rows:
            select_row = 0
            self.filename_combo.setCurrentText(rows[0][1])

        if select_row >= 0:
            self.tree.setCurrentCell(select_row, 0)
            self.tree.selectRow(select_row)
        else:
            self.tree.clearSelection()
            self.filename_combo.setCurrentText("")
            self.image_label.setText("Ничего не найдено")
            self.image_label.setPixmap(QPixmap())
            self._current_pixmap = None
        self.tree.viewport().update()

    def _load_file_data(self, filename_val):
        base = os.path.basename(filename_val)
        answer = " "
        difficulty = 0
        for task in list_tasks(_state.filepath):
            if os.path.basename(task["image_path"]) == base:
                answer = task["answer"]
                try:
                    difficulty = int(str(task["level"]))
                except (TypeError, ValueError):
                    difficulty = 0
                break
        self.answer_edit.setText(answer)
        self.difficulty_spin.setValue(min(max(difficulty, 0), 3))
        image_path = TaskStorage(_state.filepath).resolve_abs(filename_val.strip())
        if image_path:
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                self._current_pixmap = pixmap
                self.image_label.setPixmap(
                    pixmap.scaled(
                        self.image_label.width(), 300,
                        Qt.KeepAspectRatio, Qt.SmoothTransformation,
                    )
                )
                self.image_label.setText("")
                return
            self.image_label.setText(f"Ошибка загрузки:\n{filename_val}")
        else:
            self.image_label.setText(f"Файл не найден:\n{filename_val}")
        self.image_label.setPixmap(QPixmap())
        self._current_pixmap = None

    def _on_select_row(self, current, _previous):
        if current is None:
            return
        item = self.tree.item(current.row(), 1)
        if item is None:
            return
        filename_val = item.text()
        self.filename_combo.setCurrentText(filename_val)
        self._load_file_data(filename_val)

    def _on_combo_activated(self, _index):
        filename_val = self.filename_combo.currentText().strip()
        if filename_val:
            self._load_file_data(filename_val)

    # ------------------------------ данные каскада -------------------
    def _find_all_students(self, filename_val, new_answer):
        affected_update = []
        affected_no_update = []
        db_path = os.path.join(_state.filepath, "database.db")
        if not os.path.exists(db_path):
            return affected_update, affected_no_update
        base_name = os.path.basename(filename_val)
        try:
            for line in test_history_repo.iter_legacy_lines(db_path):
                parts = line.strip().split("|")
                if len(parts) < 50 or parts[0].startswith("#"):
                    continue
                found_task_idx = -1
                for i in range(7, 17):
                    if i < len(parts) and os.path.basename(parts[i].strip()) == base_name:
                        found_task_idx = i - 7
                        break
                if found_task_idx == -1:
                    continue
                student_answer = parts[17 + found_task_idx].strip() if 17 + found_task_idx < len(parts) else ""
                current_ball = parts[27 + found_task_idx] if 27 + found_task_idx < len(parts) else "0"
                current_total = int(parts[37]) if 37 < len(parts) and parts[37].isdigit() else 0
                current_grade = parts[48] if 48 < len(parts) else "2"
                student_data = {
                    "date": parts[2] if len(parts) > 2 else "",
                    "class": parts[3] if len(parts) > 3 else "",
                    "fio": f"{parts[4]} {parts[5]} {parts[6]}".strip() if len(parts) > 6 else "",
                    "variant": parts[0] if len(parts) > 0 else "",
                    "task_num": found_task_idx + 1,
                    "student_answer": student_answer,
                    "old_ball": current_ball,
                    "old_total": str(current_total),
                    "old_grade": current_grade,
                    "line": line,
                }
                if student_answer.lower() == new_answer.lower():
                    if current_ball == "0":
                        new_total = current_total + 1
                        student_data.update({
                            "new_ball": "1",
                            "new_total": str(new_total),
                            "new_grade": str(_state.utils.calculate_grade(new_total)),
                            "will_update": True,
                        })
                        affected_update.append(student_data)
                    else:
                        student_data.update({"will_update": False})
                        affected_no_update.append(student_data)
                else:
                    student_data.update({"will_update": False})
                    affected_no_update.append(student_data)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось прочитать статистику: {e}")
        return affected_update, affected_no_update

    def _show_cascade_preview(self, filename_val, new_answer):
        affected_update, affected_no_update = self._find_all_students(filename_val, new_answer)
        if not affected_update and not affected_no_update:
            box = QMessageBox(self)
            box.setWindowTitle("Подтверждение")
            box.setText("Нет записей. Сохранить только ответ?")
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            return box.exec() == QMessageBox.Yes

        preview = _CascadePreviewDialog(affected_update, affected_no_update, parent=self)
        return preview.exec() == QDialog.Accepted

    def _apply_cascade_update(self, filename_val, new_answer):
        affected_update, _ = self._find_all_students(filename_val, new_answer)
        db_path = os.path.join(_state.filepath, "database.db")
        if not affected_update:
            return True
        try:
            lines = test_history_repo.read_legacy_lines(
                db_path, include_blocked=True
            )
            new_lines = []
            base_name = os.path.basename(filename_val)
            for line in lines:
                modified = False
                for item in affected_update:
                    if line.strip() == item["line"].strip():
                        parts = line.strip().split("|")
                        for i in range(7, 17):
                            if i < len(parts) and os.path.basename(parts[i].strip()) == base_name:
                                ball_idx = 27 + (i - 7)
                                total_idx = 37
                                grade_idx = 48
                                if ball_idx < len(parts):
                                    parts[ball_idx] = "1"
                                if total_idx < len(parts):
                                    parts[total_idx] = (
                                        str(int(parts[total_idx]) + 1)
                                        if parts[total_idx].isdigit() else "1"
                                    )
                                if grade_idx < len(parts):
                                    new_total = int(parts[total_idx]) if parts[total_idx].isdigit() else 0
                                    parts[grade_idx] = str(_state.utils.calculate_grade(new_total))
                                new_lines.append("|".join(parts))
                                modified = True
                                break
                        if modified:
                            break
                if not modified:
                    new_lines.append(line)
            test_history_repo.replace_all_from_legacy_lines(db_path, new_lines)
            return True
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось обновить статистику: {e}")
            return False

    # ------------------------------ действия -------------------------
    def _validate(self):
        filename_val = self.filename_combo.currentText().strip()
        answer = self.answer_edit.text().strip()
        difficulty = self.difficulty_spin.value()
        if not filename_val:
            QMessageBox.warning(self, "Ошибка", "Файл не выбран")
            return None
        if not answer:
            QMessageBox.warning(self, "Ошибка", "Введите ответ")
            return None
        return filename_val, answer, difficulty

    def _resolve_task_path(self, filename_val, difficulty):
        """Путь к заданию в БД и reference_level по имени файла."""
        task_path = filename_val.strip().replace("\\", "/").lstrip("/")
        reference_level = str(difficulty)
        for task in list_tasks(_state.filepath):
            if os.path.basename(task["image_path"]) == os.path.basename(filename_val):
                task_path = task["image_path"]
                reference_level = task["reference_level"]
                break
        return task_path, reference_level

    def _save_answer_only(self):
        validated = self._validate()
        if validated is None:
            return
        filename_val, answer, difficulty = validated
        task_path, reference_level = self._resolve_task_path(filename_val, difficulty)
        upsert_task(_state.filepath, task_path, answer, str(difficulty), reference_level)
        log_action(
            f"Изменён ответ задания {task_path}: «{answer}», сложность {difficulty}"
        )
        self._update_tree()

    def _save_changes(self):
        validated = self._validate()
        if validated is None:
            return
        filename_val, answer, difficulty = validated
        if not self._show_cascade_preview(filename_val, answer):
            return
        if not self._apply_cascade_update(filename_val, answer):
            return
        task_path, reference_level = self._resolve_task_path(filename_val, difficulty)
        upsert_task(_state.filepath, task_path, answer, str(difficulty), reference_level)
        log_action(
            f"Изменён ответ задания {task_path} с каскадным пересчётом: "
            f"«{answer}», сложность {difficulty}"
        )
        self._update_tree()
        self.tree.scrollToTop()
        try:
            from app.ui_qt.bridge import app_bridge

            app_bridge.tasks_editor_saved.emit()
        except Exception:
            pass

    def _remove_selected(self):
        row = self.tree.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите строку")
            return
        item = self.tree.item(row, 1)
        if item is None:
            return
        try:
            log_repo.delete_mistakes_by_path(_state.filepath, item.text())
            log_action(f"Удалена ошибка ученика по заданию: {item.text()}")
            self._update_tree()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")

    def _remove_all(self):
        box = QMessageBox(self)
        box.setWindowTitle("Подтверждение")
        box.setText("Удалить ВСЕ ошибки?")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if box.exec() != QMessageBox.Yes:
            return
        try:
            log_repo.delete_all_mistakes(_state.filepath)
            log_action("Очищены все ошибки учеников")
            self._update_tree()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")


def show_error_management_dialog(parent_callback=None):
    """Диалог управления ошибками (модальный, как легаси-версия с wait_window).

    parent_callback — сохранён для совместимости сигнатуры; в легаси не
    использовался.
    """
    if not _state.filepath:
        return
    dialog = _ErrorManagementDialog(parent=_parent_window())
    dialog.exec()
