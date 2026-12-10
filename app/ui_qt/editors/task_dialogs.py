"""Qt-диалоги редактора заданий (замена old_tk_dialogs на PySide6).

- show_add_task_dialog — добавление задачи: изображение из буфера обмена,
  префикс/ответ/сложность/номер задания, привязка микронавыков, создание и
  правка микронавыков прямо в диалоге (плюс полный справочник).
- show_error_management_dialog — работа с ошибками: таблица ошибок,
  правка ответа, каскадный пересчёт оценок в test_history.
"""

import os
import random
import sqlite3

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
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QSplitter,
)

from app import _state
from app.core.action_log import log_action
from app.core.db_pool import SCREEN_TIMEOUT, get_connection, read_connection
from app.core import db_write, log_repo, ref_cache, test_history_repo
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import list_tasks, upsert_task
from app.core import log_repo, ref_cache, test_history_repo
from app.ui_qt.common import ask_yes_no
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.widgets import (
    Card,
    FilterBar,
    ImagePreviewLabel,
    PageHeader,
    filter_label,
    fit_window_to_screen,
    make_button,
    make_table,
    page_background,
    remove_window_close_button,
    show_message,
)
from app.ui_qt.theme import Theme


def _parent_window():
    return QApplication.activeWindow()


def _styled_table(headers, widths=None):
    table = make_table(headers)
    table.setSelectionMode(QTableWidget.SingleSelection)
    if widths:
        for col, width in enumerate(widths):
            table.setColumnWidth(col, width)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _btn(text, primary=False, danger=False, icon=None):
    kind = "primary" if primary else "danger" if danger else "secondary"
    return make_button(text, kind, icon)


def _field(text):
    return filter_label(text)


def _warn(parent, title, text):
    return show_message(parent, QMessageBox.Warning, title, text)


def _info(parent, title, text):
    return show_message(parent, QMessageBox.Information, title, text)


# --------------------------------------------------------------------------- #
#  Добавление задачи
# --------------------------------------------------------------------------- #

class _AddTaskDialog(QDialog):
    def __init__(self, task_type=None, skill_id=None, on_save_callback=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить задачу")
        remove_window_close_button(self)
        self.resize(1400, 900)
        # Диалог открывается сразу развёрнутым на весь экран: иначе на
        # небольших мониторах панель навыков и таблица задания уходят вниз.
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        fit_window_to_screen(self, min_size=(900, 600))
        self._on_save_callback = on_save_callback
        self._image = None  # QPixmap текущего изображения
        self._db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""

        page_background(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        header = PageHeader(
            "Новое задание",
            f"Банк заданий {_state.oge_title}: изображение, ответ, уровень и микронавыки",
            "fa5s.plus-square",
        )
        root.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # -------- левая половина: изображение и поля ---------------------
        left_card = Card(margins=(14, 12, 14, 12), spacing=10)
        left = left_card.body
        body.addWidget(left_card, 3)

        self.preview = ImagePreviewLabel(min_size=(380, 280))
        self.preview.show_message("Вставьте изображение из буфера обмена")
        left.addWidget(self.preview, 1)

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
        paste_btn = _btn("Вставить изображение", icon="fa5s.paste")
        paste_btn.clicked.connect(self._insert_image)
        left.addWidget(paste_btn)
        save_btn = _btn("Сохранить", primary=True, icon="fa5s.save")
        save_btn.clicked.connect(self._save_data)
        left.addWidget(save_btn)
        close_btn = _btn("Закрыть", icon="fa5s.times")
        close_btn.clicked.connect(self.close)
        left.addWidget(close_btn)

        # -------- правая половина: навыки --------------------------------
        right_card = Card(margins=(14, 12, 14, 12), spacing=8)
        right = right_card.body
        body.addWidget(right_card, 2)

        skills_head = QHBoxLayout()
        caption = QLabel("Доступные микронавыки")
        caption.setProperty("role", "cardTitle")
        skills_head.addWidget(caption)
        skills_head.addStretch()
        dictionary_btn = _btn("Справочник", icon="fa5s.book-open")
        dictionary_btn.setToolTip(
            "Открыть полный справочник микронавыков: добавление, правка, удаление"
        )
        dictionary_btn.clicked.connect(self._open_skills_dictionary)
        skills_head.addWidget(dictionary_btn)
        right.addLayout(skills_head)

        self.skills_list = QListWidget()
        self.skills_list.setTextElideMode(Qt.ElideRight)
        self.skills_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.skills_list.itemDoubleClicked.connect(lambda _item: self._add_selected_skill())
        right.addWidget(self.skills_list, 1)

        new_skill_row = QHBoxLayout()
        self.new_skill_edit = QLineEdit()
        self.new_skill_edit.setPlaceholderText("Название нового микронавыка…")
        self.new_skill_edit.setToolTip(
            "Новый навык получит текущий приоритет и номер задания из формы"
        )
        new_skill_row.addWidget(self.new_skill_edit, 1)
        create_skill_btn = _btn("Добавить навык", icon="fa5s.plus")
        create_skill_btn.setToolTip(
            "Создать микронавык для текущего задания и сразу добавить его в задание"
        )
        create_skill_btn.clicked.connect(self._create_skill)
        new_skill_row.addWidget(create_skill_btn)
        right.addLayout(new_skill_row)

        skill_edit_row = QHBoxLayout()
        edit_skill_btn = _btn("Изменить", icon="fa5s.edit")
        edit_skill_btn.setToolTip("Переименовать выбранный микронавык или сменить приоритет")
        edit_skill_btn.clicked.connect(self._edit_skill)
        skill_edit_row.addWidget(edit_skill_btn)
        delete_skill_btn = _btn("Удалить", danger=True, icon="fa5s.trash-alt")
        delete_skill_btn.setToolTip("Удалить выбранный микронавык из справочника")
        delete_skill_btn.clicked.connect(self._delete_skill)
        skill_edit_row.addWidget(delete_skill_btn)
        skill_edit_row.addStretch()
        right.addLayout(skill_edit_row)

        prio_row = QHBoxLayout()
        prio_row.addWidget(_field("Приоритет"))
        self.priority_combo = QComboBox()
        self.priority_combo.addItems(["низкий", "средний", "высокий"])
        self.priority_combo.setCurrentText("средний")
        prio_row.addWidget(self.priority_combo, 1)
        right.addLayout(prio_row)

        right.addWidget(_field("Навыки в задании"))
        self.selected_table = _styled_table(["Навык", "Приоритет"], widths=[430])
        # Колонка приоритета фиксированной ширины, название тянется: иначе
        # 430 + 100 не влезали в панель и появлялась горизонтальная прокрутка.
        header = self.selected_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        self.selected_table.setColumnWidth(1, 130)
        right.addWidget(self.selected_table, 1)

        actions = QHBoxLayout()
        add_btn = _btn("Добавить", primary=True, icon="fa5s.plus")
        add_btn.clicked.connect(self._add_selected_skill)
        actions.addWidget(add_btn)
        remove_btn = _btn("Убрать", icon="fa5s.minus")
        remove_btn.clicked.connect(self._remove_selected_skill)
        actions.addWidget(remove_btn)
        clear_btn = _btn("Очистить", danger=True, icon="fa5s.broom")
        clear_btn.clicked.connect(self._clear_fields)
        actions.addWidget(clear_btn)
        right.addLayout(actions)

        # Навыки в текущем задании: (skill_id, display_name, priority)
        self._selected_skills = []
        # Справочник: (skill_id, skill_name, task_type, priority)
        self._all_skills = []
        self._skills_error = ""
        self._load_all_skills()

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
    def _skill_label(self, name, skill_id):
        """Подпись навыка в списке и в таблице выбранных."""
        return f"{name} (ID: {skill_id})"

    def _load_all_skills(self):
        """Перечитывает справочник микронавыков из базы."""
        self._all_skills = []
        self._skills_error = ""
        try:
            # Список навыков для диалога: короткий экранный таймаут.
            with read_connection(self._db_path, timeout=SCREEN_TIMEOUT) as conn:
                c = conn.cursor()
                c.execute(
                    "SELECT skill_id, skill_name, task_type, priority "
                    "FROM skills ORDER BY task_type, skill_name"
                )
                self._all_skills = c.fetchall()
        except Exception as e:
            self._skills_error = str(e)

    def _refresh_skills_list(self, task_type_val=None, select_id=None):
        """Перерисовывает доступные навыки для выбранного номера задания.

        ``task_type_val`` приходит из сигнала ``currentTextChanged`` (строка);
        выбранный ранее навык и ``select_id`` сохраняются после перерисовки.
        """
        if task_type_val is None:
            task_type_val = self.task_num_combo.currentText()
        if select_id is None:
            current = self.skills_list.currentItem()
            if current is not None:
                select_id = current.data(Qt.UserRole)

        self.skills_list.clear()
        for sid, sname, stype, _prio in self._all_skills:
            if str(stype) == str(task_type_val):
                item = QListWidgetItem(self._skill_label(sname, sid))
                item.setData(Qt.UserRole, sid)
                self.skills_list.addItem(item)
                if sid == select_id:
                    self.skills_list.setCurrentItem(item)
        if self._skills_error:
            self.skills_list.addItem(f"Ошибка загрузки навыков: {self._skills_error}")

    def _find_skill_by_name(self, name):
        """Ищет навык по названию (уникально для всех заданий)."""
        try:
            with read_connection(self._db_path, timeout=SCREEN_TIMEOUT) as conn:
                c = conn.cursor()
                c.execute(
                    "SELECT skill_id, skill_name, task_type, priority FROM skills "
                    "WHERE skill_name = ? COLLATE NOCASE",
                    (name,),
                )
                return c.fetchone()
        except Exception:
            return None

    def _skill_usage_count(self, skill_id):
        """Сколько активных заданий привязано к навыку."""
        try:
            with read_connection(self._db_path, timeout=SCREEN_TIMEOUT) as conn:
                c = conn.cursor()
                c.execute(
                    "SELECT COUNT(*) FROM task_skills ts "
                    "JOIN tasks t ON t.image_path = ts.task_id "
                    "WHERE ts.skill_id = ? AND COALESCE(t.active, 1) = 1",
                    (skill_id,),
                )
                return c.fetchone()[0]
        except Exception:
            return 0

    def _sync_selected_skills(self):
        """Подтягивает названия выбранных навыков после правки справочника."""
        names = {sid: name for sid, name, _type, _prio in self._all_skills}
        table = self.selected_table
        for row in range(table.rowCount() - 1, -1, -1):
            skill_id = self._selected_skills[row][0]
            if skill_id not in names:
                # Навык удалён из справочника — убираем и из задания.
                table.removeRow(row)
                del self._selected_skills[row]
                continue
            label = self._skill_label(names[skill_id], skill_id)
            item = table.item(row, 0)
            if item is not None and item.text() != label:
                item.setText(label)
                self._selected_skills[row] = (
                    skill_id,
                    label,
                    self._selected_skills[row][2],
                )

    def _create_skill(self):
        name = self.new_skill_edit.text().strip()
        if not name:
            _warn(self, "Новый микронавык", "Введите название микронавыка")
            self.new_skill_edit.setFocus()
            return
        task_num = int(self.task_num_combo.currentText())
        priority = self.priority_combo.currentText().strip() or "средний"
        data_dir = db_write.data_dir_of(self._db_path)

        def _action() -> int:
            with db_write.transaction(self._db_path) as conn:
                cur = conn.execute(
                    "INSERT INTO skills (task_type, skill_name, priority, reference_priority) "
                    "VALUES (?, ?, ?, ?)",
                    (task_num, name, priority, priority),
                )
                return int(cur.lastrowid or 0)

        ok, result = run_db_write(
            self,
            "Добавление микронавыка…",
            _action,
            base_path=data_dir,
            title="Новый микронавык",
        )
        if not ok:
            if isinstance(result, sqlite3.IntegrityError):
                existing = self._find_skill_by_name(name)
                if existing is not None and int(existing[2]) != task_num:
                    _warn(
                        self,
                        "Навык уже существует",
                        f"Микронавык «{name}» уже есть у задания №{existing[2]}: "
                        "названия навыков уникальны для всех заданий.",
                    )
                else:
                    _warn(
                        self,
                        "Навык уже существует",
                        f"Микронавык «{name}» уже есть в справочнике.",
                    )
            else:
                _warn(
                    self,
                    "Не удалось создать микронавык",
                    db_write.explain(result, data_dir),
                )
            return
        new_id = int(result or 0)
        # Набор task_skills собирается join'ом по skills — сбрасываем кэш.
        ref_cache.invalidate(self._db_path)

        log_action(
            f"Добавлен микронавык «{name}» (задание №{task_num}, "
            f"приоритет {priority})"
        )
        self.new_skill_edit.clear()
        self._load_all_skills()
        self._refresh_skills_list(select_id=new_id)
        # Новый навык сразу привязывается к создаваемому заданию.
        self._add_selected_skill()

    def _edit_skill(self):
        item = self.skills_list.currentItem()
        if item is None:
            _warn(self, "Изменение микронавыка", "Сначала выберите микронавык из списка")
            return
        skill_id = item.data(Qt.UserRole)
        row = next((r for r in self._all_skills if r[0] == skill_id), None)
        if row is None:
            return
        old_name, old_prio = row[1], (row[3] or "средний")

        from app.ui_qt.editors.skills_editor import SkillFormDialog

        dialog = SkillFormDialog(
            self,
            title="Редактировать микронавык",
            initial_name=old_name,
            initial_priority=old_prio,
        )
        if not dialog.exec():
            return
        new_name, new_prio = dialog.get_data()
        if new_name == old_name and new_prio == old_prio:
            return
        data_dir = db_write.data_dir_of(self._db_path)

        def _action() -> None:
            with db_write.transaction(self._db_path) as conn:
                conn.execute(
                    "UPDATE skills SET skill_name = ?, priority = ? WHERE skill_id = ?",
                    (new_name, new_prio, skill_id),
                )

        ok, result = run_db_write(
            self,
            "Изменение микронавыка…",
            _action,
            base_path=data_dir,
            title="Изменение микронавыка",
        )
        if not ok:
            if isinstance(result, sqlite3.IntegrityError):
                _warn(
                    self,
                    "Навык уже существует",
                    f"Микронавык «{new_name}» уже есть в справочнике.",
                )
            else:
                _warn(
                    self,
                    "Не удалось изменить микронавык",
                    db_write.explain(result, data_dir),
                )
            return

        ref_cache.invalidate(self._db_path)
        log_action(
            f"Изменён микронавык «{old_name}» → «{new_name}» "
            f"(ID {skill_id}, приоритет {old_prio} → {new_prio})"
        )
        self._load_all_skills()
        self._refresh_skills_list(select_id=skill_id)
        self._sync_selected_skills()

    def _delete_skill(self):
        item = self.skills_list.currentItem()
        if item is None:
            _warn(self, "Удаление микронавыка", "Сначала выберите микронавык из списка")
            return
        skill_id = item.data(Qt.UserRole)
        row = next((r for r in self._all_skills if r[0] == skill_id), None)
        name = row[1] if row else item.text()
        usage = self._skill_usage_count(skill_id)

        message = f"Удалить микронавык «{name}» из справочника?"
        if usage:
            message += (
                f"\n\nОн привязан к заданиям: {usage} — "
                "все эти связи будут удалены."
            )
        if any(sid == skill_id for sid, _n, _p in self._selected_skills):
            message += "\n\nНавык также убирается из текущего задания."
        if not ask_yes_no(
            self,
            "Удалить микронавык",
            message,
            yes_text="Удалить",
            no_text="Отмена",
        ):
            return
        data_dir = db_write.data_dir_of(self._db_path)
        try:
            def _action() -> None:
                # Связи и навык удаляются одной транзакцией: половина
                # удаления оставила бы связи с несуществующим навыком.
                with db_write.transaction(self._db_path) as conn:
                    conn.execute(
                        "DELETE FROM task_skills WHERE skill_id = ?", (skill_id,)
                    )
                    conn.execute("DELETE FROM skills WHERE skill_id = ?", (skill_id,))

            ok, result = run_db_write(
                self,
                f"Удаление микронавыка «{name}»…",
                _action,
                base_path=data_dir,
                title="Удаление микронавыка",
            )
            if not ok:
                _warn(
                    self,
                    "Не удалось удалить микронавык",
                    db_write.explain(result, data_dir),
                )
                return
            ref_cache.invalidate(self._db_path)
        except Exception as e:
            _warn(
                self,
                "Не удалось удалить микронавык",
                db_write.explain(e, data_dir),
            )
            return

        log_action(f"Удалён микронавык «{name}» (ID {skill_id}), связей: {usage}")
        self._load_all_skills()
        self._refresh_skills_list()
        self._sync_selected_skills()

    def _open_skills_dictionary(self):
        """Полный справочник микронавыков (существующий редактор)."""
        try:
            from app.ui_qt.editors.skills_editor import ManageSkillsDialog
        except Exception as e:
            _warn(self, "Справочник недоступен", str(e))
            return
        dialog = ManageSkillsDialog(
            int(self.task_num_combo.currentText()),
            self._db_path,
            parent=self,
        )
        dialog.exec()
        self._load_all_skills()
        self._refresh_skills_list()
        self._sync_selected_skills()

    def _insert_image(self):
        clipboard_image = QGuiApplication.clipboard().image()
        if clipboard_image.isNull():
            _warn(self, "Буфер обмена", "Буфер обмена пуст или не содержит изображение")
            return
        pixmap = QPixmap.fromImage(clipboard_image)
        self._set_preview(pixmap)

    def _set_preview(self, pixmap):
        self._image = pixmap
        self.preview.set_source(pixmap)

    def _add_selected_skill(self):
        item = self.skills_list.currentItem()
        if item is None:
            _warn(self, "Выбор навыка", "Сначала выберите микронавык из списка")
            return
        skill_id = item.data(Qt.UserRole)
        prio = self.priority_combo.currentText().strip() or "средний"
        if any(sid == skill_id for sid, _n, _p in self._selected_skills):
            _info(self, "Навык уже добавлен", "Этот навык уже есть в задании")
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
        self.preview.show_message("Вставьте изображение из буфера обмена")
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
            _warn(self, "Нет изображения", "Сначала вставьте изображение")
            return
        prefix = self.prefix_edit.text().strip()
        answer = self.answer_edit.text().strip()
        difficulty = self.difficulty_combo.currentText().strip()
        task_num = self.task_num_combo.currentText().strip()
        if not prefix:
            _warn(self, "Проверьте поле", "Введите префикс файла")
            return
        if not answer:
            _warn(self, "Проверьте поле", "Введите ответ")
            return
        if difficulty not in ("0", "1", "2"):
            _warn(self, "Проверьте поле", "Сложность должна быть от 0 до 2")
            return
        valid_numbers = [str(i) for i in current_profile().task_numbers()]
        if task_num not in valid_numbers:
            _warn(
                self,
                "Неверный номер задания",
                f"Выберите задание от 1 до {current_profile().task_count}",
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
                    # Связи задания и навыков пишутся одной транзакцией:
                    # ошибка не должна оставить открытую блокировку базы.
                    weight_map = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
                    db_task_id = f"{task_num}/{task_filename}"
                    with db_write.transaction(self._db_path) as conn:
                        for skill_id, _name, prio in self._selected_skills:
                            weight = weight_map.get(prio, 0.6)
                            conn.execute(
                                "INSERT OR IGNORE INTO task_skills (task_id, skill_id, weight) "
                                "VALUES (?, ?, ?)",
                                (db_task_id, skill_id, weight),
                            )
                    # Новые связи задания — снимок набора task_skills устарел.
                    ref_cache.invalidate(self._db_path)
                except Exception as db_error:
                    print(f"Ошибка сохранения связей: {db_error}")
            self._image = None
            self.preview.show_message("Вставьте изображение из буфера обмена")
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
            _warn(self, "Не удалось сохранить", str(e))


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
        self.resize(1200, 720)
        fit_window_to_screen(self, min_size=(820, 520))
        page_background(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(
            PageHeader(
                "Каскадный пересчёт",
                "Проверьте, какие записи учеников изменятся после нового ответа",
                "fa5s.sync-alt",
            )
        )

        if affected_update:
            card = Card(margins=(12, 10, 12, 10), spacing=6)
            caption = QLabel(f"Будут обновлены: {len(affected_update)} учеников")
            caption.setProperty("role", "cardTitle")
            caption.setProperty("tone", "success")
            card.body.addWidget(caption)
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
                    table.item(row, col).setBackground(QColor(Theme.SUCCESS_LIGHT))
                    table.item(row, col).setForeground(QColor(Theme.TEXT_PRIMARY))
            card.body.addWidget(table, 1)
            layout.addWidget(card, 1)

        if affected_no_update:
            card = Card(margins=(12, 10, 12, 10), spacing=6)
            caption = QLabel(
                f"Не будут обновлены: {len(affected_no_update)} учеников"
            )
            caption.setProperty("role", "cardTitle")
            caption.setProperty("tone", "warning")
            card.body.addWidget(caption)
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
                    table.item(row, col).setForeground(QColor(Theme.TEXT_PRIMARY))
            card.body.addWidget(table, 1)
            layout.addWidget(card, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = _btn("Отмена")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        apply_btn = _btn(
            "Внести изменения", primary=True, icon="fa5s.check"
        )
        apply_btn.setDefault(True)
        apply_btn.clicked.connect(self.accept)
        btn_row.addWidget(apply_btn)
        layout.addLayout(btn_row)


class _ErrorManagementDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ошибки")
        remove_window_close_button(self)
        self.resize(1400, 800)
        fit_window_to_screen(self, min_size=(900, 600))
        self._all_error_filenames = []
        self._error_rows = []
        self._current_pixmap = None

        page_background(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        root.addWidget(
            PageHeader(
                "Управление ошибками",
                "Ответы, сложность и каскадный пересчёт оценок учеников",
                "fa5s.exclamation-triangle",
            )
        )

        filter_bar = FilterBar()
        filter_bar.addWidget(filter_label("Поиск"))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Имя файла задания…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(320)
        self.search_edit.textChanged.connect(lambda _text: self._render_rows())
        filter_bar.addWidget(self.search_edit)
        root.addWidget(filter_bar)

        splitter = QSplitter(Qt.Vertical)
        splitter.setHandleWidth(8)
        splitter.setChildrenCollapsible(False)

        table_card = Card(margins=(12, 10, 12, 10), spacing=6)
        table_title = QLabel("Задания с ошибками")
        table_title.setProperty("role", "cardTitle")
        table_card.body.addWidget(table_title)
        self.tree = _styled_table(
            ["№", "Имя файла", "Верный ответ", "Кол-во ошибок"],
            widths=[50, 420, 420],
        )
        self.tree.setColumnWidth(3, 160)
        self.tree.selectionModel().currentRowChanged.connect(self._on_select_row)
        table_card.body.addWidget(self.tree, 1)
        splitter.addWidget(table_card)

        bottom_card = Card(margins=(12, 10, 12, 10), spacing=8)
        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        bottom_card.body.addLayout(bottom, 1)

        self.image_label = ImagePreviewLabel(min_size=(480, 250))
        self.image_label.show_message("Выберите элемент для отображения изображения")
        bottom.addWidget(self.image_label, 1)

        edit_form = QGridLayout()
        edit_form.setHorizontalSpacing(10)
        edit_form.setVerticalSpacing(8)
        bottom.addLayout(edit_form, 1)

        edit_form.addWidget(_field("Имя файла"), 0, 0)
        self.filename_combo = QComboBox()
        self.filename_combo.setEditable(True)
        self.filename_combo.setInsertPolicy(QComboBox.NoInsert)
        self.filename_combo.activated.connect(self._on_combo_activated)
        edit_form.addWidget(self.filename_combo, 0, 1)

        edit_form.addWidget(_field("Верный ответ"), 1, 0)
        self.answer_edit = QLineEdit()
        edit_form.addWidget(self.answer_edit, 1, 1)

        edit_form.addWidget(_field("Сложность (0–2)"), 2, 0)
        self.difficulty_spin = QSpinBox()
        self.difficulty_spin.setRange(0, 3)
        edit_form.addWidget(self.difficulty_spin, 2, 1)
        edit_form.setColumnStretch(1, 1)

        for row, (text, handler, kind, icon) in enumerate([
            ("Каскадный пересчёт", self._save_changes, "primary", "fa5s.sync-alt"),
            ("Сохранить ответ", self._save_answer_only, "secondary", "fa5s.save"),
            ("Убрать из отчёта", self._remove_selected, "secondary", "fa5s.minus"),
            ("Убрать все ошибки", self._remove_all, "danger", "fa5s.trash-alt"),
        ], start=3):
            btn = make_button(text, kind, icon, parent=self)
            btn.clicked.connect(handler)
            edit_form.addWidget(btn, row, 0, 1, 2)

        close_btn = make_button("Закрыть", "ghost", "fa5s.times", parent=self)
        close_btn.clicked.connect(self.close)
        edit_form.addWidget(close_btn, 7, 0, 1, 2)

        splitter.addWidget(bottom_card)
        splitter.setSizes([360, 330])
        root.addWidget(splitter, 1)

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
            self.image_label.show_message("Ничего не найдено")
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
                self.image_label.set_source(pixmap)
                return
            self.image_label.show_message(f"Ошибка загрузки:\n{filename_val}")
        else:
            self.image_label.show_message(f"Файл не найден:\n{filename_val}")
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
            _warn(self, "Статистика недоступна", str(e))
        return affected_update, affected_no_update

    def _show_cascade_preview(self, filename_val, new_answer):
        affected_update, affected_no_update = self._find_all_students(filename_val, new_answer)
        if not affected_update and not affected_no_update:
            return ask_yes_no(
                self,
                "Подтверждение",
                "Нет записей для пересчёта. Сохранить только ответ?",
                yes_text="Сохранить",
                no_text="Отмена",
            )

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
            _warn(self, "Не удалось обновить статистику", str(e))
            return False

    # ------------------------------ действия -------------------------
    def _validate(self):
        filename_val = self.filename_combo.currentText().strip()
        answer = self.answer_edit.text().strip()
        difficulty = self.difficulty_spin.value()
        if not filename_val:
            _warn(self, "Файл не выбран", "Выберите задание в таблице или списке")
            return None
        if not answer:
            _warn(self, "Проверьте поле", "Введите верный ответ")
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
            _warn(self, "Строка не выбрана", "Выберите задание с ошибками")
            return
        item = self.tree.item(row, 1)
        if item is None:
            return
        try:
            log_repo.delete_mistakes_by_path(_state.filepath, item.text())
            log_action(f"Удалена ошибка ученика по заданию: {item.text()}")
            self._update_tree()
        except Exception as e:
            _warn(self, "Не удалось сохранить", str(e))

    def _remove_all(self):
        if not ask_yes_no(
            self,
            "Удалить все ошибки",
            "Удалить ВСЕ ошибки учеников?",
            yes_text="Удалить",
            no_text="Отмена",
        ):
            return
        try:
            log_repo.delete_all_mistakes(_state.filepath)
            log_action("Очищены все ошибки учеников")
            self._update_tree()
        except Exception as e:
            _warn(self, "Не удалось сохранить", str(e))


def show_error_management_dialog(parent_callback=None):
    """Диалог управления ошибками (модальный, как легаси-версия с wait_window).

    parent_callback — сохранён для совместимости сигнатуры; в легаси не
    использовался.
    """
    if not _state.filepath:
        return
    dialog = _ErrorManagementDialog(parent=_parent_window())
    dialog.exec()
