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
from app.editors.task_dialogs_qt import show_add_task_dialog, show_error_management_dialog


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


class TasksEditorQt(QMainWindow):
    """Редактор заданий: текст, изображения, уровни, навыки, каскадный пересчёт."""

    #: Заголовок и ширина колонки (None — колонка тянется на остаток).
    TASK_COLUMNS = (
        ("№", 42),
        ("Файл", None),
        ("Ответ", 84),
        ("Ур.", 38),
        ("", 30),
        ("Дата", 112),
    )
    #: Столбец с галочкой участия задания в тестах.
    ACTIVE_COLUMN = 4
    #: Столбец с датой — последний, скрывается, если не помещается.
    DATE_COLUMN = 5
    #: Минимальная ширина таблицы, при которой показываем дату.
    DATE_COLUMN_MIN_TABLE_WIDTH = 500

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Редактор заданий")
        remove_window_close_button(self)

        self.all_tasks = []
        self.tasks = []
        self.task_filter = None
        self._active_filter = "Все"
        #: Показывать ли выключенные задания. По умолчанию они скрыты.
        self._show_inactive = False
        #: Выбранный микронавык (skill_id) или None — без фильтра.
        self._skill_filter_id = None
        self._task_skill_map = {}
        self._skill_catalog = []
        #: Задание, для которого сейчас открыта вкладка «Микронавыки».
        self._skills_loaded_path = ""
        self._skills_dirty = False
        #: Есть изменения фильтров/сортировки, ещё не применённые к таблице.
        self._filters_dirty = False
        self.sort_mode = "date_desc"
        self.current_idx = -1
        self._preview_path = ""
        #: Снимок текста вкладки на момент чтения из базы: путь -> строка.
        self._text_baseline = {}
        self.db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        # Текст редактора пригоден к сохранению только после успешного чтения
        # списка заданий: иначе «Сохранить» записала бы пустую таблицу.
        self._text_ready = True

        self.setMinimumSize(980, 640)
        self.resize(1320, 860)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)
        self._skills_autosave_timer = QTimer(self)
        self._skills_autosave_timer.setSingleShot(True)
        self._skills_autosave_timer.setInterval(500)
        self._skills_autosave_timer.timeout.connect(self._autosave_task_skills)
        self._build_ui()
        # Окно показывается сразу, а чтение банка идёт следующим шагом
        # цикла событий: так открытие не ждёт обхода папок с заданиями.
        self._initial_load_pending = True
        QTimer.singleShot(0, self._initial_load)

    def _initial_load(self) -> None:
        if not self._initial_load_pending:
            return
        self._initial_load_pending = False
        self._load_tasks()
        self._refresh_text()

    def _build_ui(self):
        central = QWidget()
        page_background(central)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        header = PageHeader(
            "Редактор заданий",
            f"Банк заданий {_state.oge_title}: файлы, ответы, уровни и активность",
            "fa5s.book-open",
        )
        header_row = header.layout()

        self.save_text_btn = make_button(
            "Применить текст", "primary", "fa5s.save", parent=self
        )
        self.save_text_btn.setShortcut("Ctrl+S")
        self.save_text_btn.setToolTip("Применить текст к банку заданий (Ctrl+S)")
        self.save_text_btn.clicked.connect(self._save_text_changes)
        header_row.addWidget(self.save_text_btn)

        add_task_btn = make_button(
            "Добавить", "soft", "fa5s.plus", parent=self
        )
        add_task_btn.setToolTip("Добавить новое задание")
        add_task_btn.clicked.connect(self._add_task_dialog)
        header_row.addWidget(add_task_btn)

        errors_btn = make_button(
            "Ошибки", "secondary", "fa5s.exclamation-triangle", parent=self
        )
        errors_btn.setToolTip("Управление ошибками и каскадный пересчёт")
        errors_btn.clicked.connect(self._open_errors_window)
        header_row.addWidget(errors_btn)

        refresh_btn = make_icon_button(
            "fa5s.sync-alt", "Обновить список (F5)", parent=self
        )
        refresh_btn.setShortcut("F5")
        refresh_btn.clicked.connect(self._refresh_text)
        header_row.addWidget(refresh_btn)

        self.cleanup_btn = make_button(
            "Без файлов", "secondary", "fa5s.broom", parent=self
        )
        self.cleanup_btn.setToolTip("Удалить из базы задания, у которых нет файлов")
        self.cleanup_btn.clicked.connect(self._delete_tasks_without_files)
        header_row.addWidget(self.cleanup_btn)

        self.bulk_btn = make_button(
            "Массово", "secondary", "fa5s.layer-group", parent=self
        )
        self.bulk_btn.setToolTip("Действия сразу над всеми показанными заданиями или всем банком")
        self.bulk_btn.setMenu(self._build_bulk_menu())
        header_row.addWidget(self.bulk_btn)

        close_btn = make_button(
            "Закрыть", "secondary", parent=self, padding="0 12px"
        )
        close_btn.setToolTip("Закрыть редактор")
        close_btn.clicked.connect(self.close)
        header_row.addWidget(close_btn)

        layout.addWidget(header)

        filter_bar = FilterBar()
        filter_bar.set_spacing(6)
        filter_bar.addWidget(filter_label("№"))
        self.filter_btns = {}
        for num in ["Все"] + [str(i) for i in current_profile().task_numbers()]:
            btn = make_button(
                num,
                "soft" if num == self._active_filter else "secondary",
                height=Theme.CONTROL_HEIGHT_SM,
                parent=self,
                padding="0 8px",
            )
            btn.setFixedWidth(48 if num == "Все" else 42)
            btn.setToolTip(f"Показать задания № {num}")
            btn.clicked.connect(lambda checked=False, v=num: self._set_filter(v))
            filter_bar.addWidget(btn)
            self.filter_btns[num] = btn

        filter_bar.addSpacing(8)
        skill_holder = QWidget()
        skill_row = QHBoxLayout(skill_holder)
        skill_row.setContentsMargins(0, 0, 0, 0)
        skill_row.setSpacing(6)
        skill_row.addWidget(filter_label("Микронавык"))
        self.skill_combo = QComboBox()
        self.skill_combo.addItem("Все микронавыки", None)
        self.skill_combo.setMinimumWidth(170)
        self.skill_combo.setMaximumWidth(180)
        self.skill_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.skill_combo.setMinimumContentsLength(16)
        self.skill_combo.view().setTextElideMode(Qt.ElideRight)
        self.skill_combo.view().setMinimumWidth(320)
        self.skill_combo.currentIndexChanged.connect(self._on_skill_filter_changed)
        skill_row.addWidget(self.skill_combo)
        filter_bar.addWidget(skill_holder)

        filter_bar.addSpacing(4)
        search_holder = QWidget()
        search_row = QHBoxLayout(search_holder)
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(0)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Файл / путь / ответ")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(120)
        self.search_input.setMaximumWidth(130)
        self.search_input.textChanged.connect(self._mark_filters_dirty)
        self.search_input.returnPressed.connect(self._apply_filters_now)
        search_row.addWidget(self.search_input)
        filter_bar.addWidget(search_holder)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Сначала новые", "date_desc")
        self.sort_combo.addItem("Сначала старые", "date_asc")
        self.sort_combo.addItem("По номеру задания", "task_num")
        self.sort_combo.addItem("По имени файла", "name")
        self.sort_combo.addItem("По уровню: сложные", "level_desc")
        self.sort_combo.addItem("По уровню: простые", "level_asc")
        self.sort_combo.setMinimumWidth(120)
        self.sort_combo.setMaximumWidth(130)
        self.sort_combo.view().setMinimumWidth(190)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        filter_bar.addWidget(self.sort_combo)

        layout.addWidget(filter_bar)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setChildrenCollapsible(False)

        left_card = Card(margins=(14, 12, 14, 12), spacing=8)
        left_header = QHBoxLayout()
        left_header.setContentsMargins(0, 0, 0, 0)
        list_title = QLabel("Список заданий")
        list_title.setProperty("role", "cardTitle")
        left_header.addWidget(list_title)
        left_header.addStretch()
        self.selection_badge = QLabel("")
        self.selection_badge.setProperty("role", "pill")
        self.selection_badge.setToolTip("Сколько строк выделено (Ctrl+клик — добавить, Shift+клик — диапазон)")
        self.selection_badge.setVisible(False)
        left_header.addWidget(self.selection_badge)
        self.count_badge = QLabel("0")
        self.count_badge.setProperty("role", "pill")
        self.count_badge.setToolTip("Сколько заданий показано")
        left_header.addWidget(self.count_badge)
        left_card.body.addLayout(left_header)

        # Панель массовых действий: четыре ровные строки, чтобы кнопки
        # не «прыгали» при изменении ширины левой колонки.
        actions_holder = QWidget()
        actions_layout = QVBoxLayout(actions_holder)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(6)

        select_row = QHBoxLayout()
        select_row.setContentsMargins(0, 0, 0, 0)
        select_row.setSpacing(6)

        select_all_btn = make_button(
            "Выделить", "secondary", "fa5s.check-square",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 6px",
        )
        select_all_btn.setToolTip("Выделить все показанные задания (Ctrl+A)")
        select_all_btn.clicked.connect(self._select_all_shown)
        select_row.addWidget(select_all_btn)

        clear_sel_btn = make_button(
            "Снять", "ghost", "fa5s.times-circle",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 6px",
        )
        clear_sel_btn.setToolTip("Снять выделение (Esc)")
        clear_sel_btn.clicked.connect(lambda: self.task_table.clearSelection())
        select_row.addWidget(clear_sel_btn)

        self.level_sort_btn = make_button(
            "По уровню",
            "secondary",
            "fa5s.sort-amount-down",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 6px",
        )
        self.level_sort_btn.setToolTip(
            "Сортировать по уровню сложности: сначала сложные, "
            "повторное нажатие — сначала простые"
        )
        self.level_sort_btn.clicked.connect(self._toggle_level_sort)
        select_row.addWidget(self.level_sort_btn)
        select_row.addStretch(1)
        actions_layout.addLayout(select_row)

        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(6)

        self.show_inactive_btn = make_button(
            "Неактивные",
            "secondary",
            "fa5s.eye-slash",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 6px",
        )
        self.show_inactive_btn.setCheckable(True)
        self.show_inactive_btn.setChecked(self._show_inactive)
        self.show_inactive_btn.setToolTip(
            "Показать задания, выключенные из новых вариантов"
        )
        self.show_inactive_btn.toggled.connect(self._toggle_show_inactive)
        filter_row.addWidget(self.show_inactive_btn)

        level_holder = QWidget()
        level_row = QHBoxLayout(level_holder)
        level_row.setContentsMargins(0, 0, 0, 0)
        level_row.setSpacing(4)
        level_row.addWidget(filter_label("Ур."))
        self.bulk_level_spin = QSpinBox()
        self.bulk_level_spin.setRange(0, 3)
        self.bulk_level_spin.setFixedHeight(Theme.CONTROL_HEIGHT_SM)
        self.bulk_level_spin.setToolTip("Уровень для выбранных заданий")
        level_row.addWidget(self.bulk_level_spin)
        filter_row.addWidget(level_holder)

        self.apply_level_btn = make_button(
            "Применить", "soft", "fa5s.arrow-up",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 6px",
        )
        self.apply_level_btn.setToolTip("Задать выбранным уровень из поля слева (эталонный не меняется)")
        self.apply_level_btn.clicked.connect(self._apply_level_to_selection)
        filter_row.addWidget(self.apply_level_btn)
        filter_row.addStretch(1)
        actions_layout.addLayout(filter_row)

        skill_row = QHBoxLayout()
        skill_row.setContentsMargins(0, 0, 0, 0)
        skill_row.setSpacing(6)

        self.group_skill_btn = make_button(
            "Групповой микронавык", "soft", "fa5s.tags",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 8px",
        )
        self.group_skill_btn.setToolTip(
            "Присвоить один микронавык всем выбранным заданиям"
        )
        self.group_skill_btn.clicked.connect(self._open_group_skill_dialog)
        skill_row.addWidget(self.group_skill_btn)
        skill_row.addStretch(1)
        actions_layout.addLayout(skill_row)

        task_row = QHBoxLayout()
        task_row.setContentsMargins(0, 0, 0, 0)
        task_row.setSpacing(6)

        self.move_sel_btn = make_button(
            "Переместить", "secondary", "fa5s.arrows-alt",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 6px",
        )
        self.move_sel_btn.setToolTip("Переместить выбранные задания в другой номер")
        self.move_sel_btn.clicked.connect(self._move_selected_dialog)
        task_row.addWidget(self.move_sel_btn)

        self.delete_sel_btn = make_button(
            "Удалить", "danger", "fa5s.trash-alt",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 6px",
        )
        self.delete_sel_btn.setToolTip("Удалить выбранные записи из базы (файлы останутся на диске)")
        self.delete_sel_btn.clicked.connect(self._delete_selected)
        task_row.addWidget(self.delete_sel_btn)

        self.refresh_table_btn = make_button(
            "Обновить", "secondary", "fa5s.sync-alt",
            height=Theme.CONTROL_HEIGHT_SM, parent=self, padding="0 6px",
        )
        self.refresh_table_btn.setToolTip(
            "Применить выбранные фильтры и перестроить таблицу"
        )
        self.refresh_table_btn.clicked.connect(self._apply_filters_now)
        task_row.addWidget(self.refresh_table_btn)
        task_row.addStretch(1)
        actions_layout.addLayout(task_row)

        self._selection_buttons = (
            self.apply_level_btn, self.group_skill_btn,
            self.move_sel_btn, self.delete_sel_btn,
        )
        left_card.body.addWidget(actions_holder)

        self.task_table = make_table(
            [title for title, _width in self.TASK_COLUMNS], parent=self
        )
        self.task_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.task_table.setShowGrid(False)
        self.task_table.setWordWrap(False)
        table_header = self.task_table.horizontalHeader()
        table_header.setSectionResizeMode(1, QHeaderView.Stretch)
        self.task_table.horizontalHeader().setMinimumSectionSize(30)
        for column, (_title, width) in enumerate(self.TASK_COLUMNS):
            if width is None or column == 1:
                continue
            mode = (
                QHeaderView.Fixed
                if column == self.ACTIVE_COLUMN
                else QHeaderView.Interactive
            )
            table_header.setSectionResizeMode(column, mode)
            self.task_table.setColumnWidth(column, width)
        self.task_table.viewport().installEventFilter(self)
        QTimer.singleShot(0, self._update_date_column_visibility)
        self.task_table.itemSelectionChanged.connect(self._on_task_selected)
        self.task_table.itemSelectionChanged.connect(self._update_selection_state)
        self.task_table.itemChanged.connect(self._on_task_item_changed)
        self.task_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.task_table.customContextMenuRequested.connect(self._show_task_menu)

        # Горячие клавиши только над таблицей, чтобы не перехватывать
        # Esc/Ctrl+A в диалогах и текстовом редакторе.
        select_all_sc = QShortcut(QKeySequence.SelectAll, self.task_table)
        select_all_sc.setContext(Qt.WidgetShortcut)
        select_all_sc.activated.connect(self._select_all_shown)
        clear_sc = QShortcut(QKeySequence(Qt.Key_Escape), self.task_table)
        clear_sc.setContext(Qt.WidgetShortcut)
        clear_sc.activated.connect(self.task_table.clearSelection)
        toggle_sc = QShortcut(QKeySequence(Qt.Key_Space), self.task_table)
        toggle_sc.setContext(Qt.WidgetShortcut)
        toggle_sc.activated.connect(self._toggle_selected_active)

        left_card.body.addWidget(self.task_table, 1)
        splitter.addWidget(left_card)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self._build_text_tab()
        self._build_image_tab()
        self.tabs.setCurrentIndex(self._image_tab_index)
        splitter.addWidget(self.tabs)

        left_card.setMinimumWidth(360)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        self.splitter = splitter
        QTimer.singleShot(0, self._set_initial_splitter_sizes)
        layout.addWidget(splitter, 1)

        toast_row = QHBoxLayout()
        toast_row.setContentsMargins(0, 0, 0, 0)
        toast_row.addStretch()
        self.toast = QLabel("")
        self.toast.setObjectName("editorToast")
        self.toast.setAlignment(Qt.AlignCenter)
        self.toast.setVisible(False)
        toast_row.addWidget(self.toast)
        toast_row.addStretch()
        layout.addLayout(toast_row)

    def _set_initial_splitter_sizes(self) -> None:
        if not hasattr(self, "splitter"):
            return
        sizes = getattr(self, "_restore_splitter_sizes", None)
        if sizes and len(sizes) == 2:
            self._restore_splitter_sizes = None
            try:
                self.splitter.setSizes(sizes)
            except RuntimeError:
                pass
            return
        try:
            self.splitter.setSizes([400, 920])
        except RuntimeError:
            pass

    def eventFilter(self, obj, event):
        """Следит за шириной таблицы: дата скрывается, когда не помещается."""
        table = getattr(self, "task_table", None)
        if (
            table is not None
            and obj is table.viewport()
            and event.type() == QEvent.Resize
        ):
            self._update_date_column_visibility()
        return super().eventFilter(obj, event)

    def _update_date_column_visibility(self) -> None:
        table = getattr(self, "task_table", None)
        if table is None:
            return
        show_date = (
            table.viewport().width() >= self.DATE_COLUMN_MIN_TABLE_WIDTH
        )
        if table.isColumnHidden(self.DATE_COLUMN) == (not show_date):
            return
        table.setColumnHidden(self.DATE_COLUMN, not show_date)

    def rebuild_ui(self) -> None:
        """Пересобирает окно после смены глобальной темы, сохраняя выбор."""
        if self._skills_dirty and not self._save_task_skills(quiet=True):
            return
        selected_path = ""
        if 0 <= self.current_idx < len(self.tasks):
            selected_path = self.tasks[self.current_idx].get("image_path", "")
        selected_paths = {
            self.tasks[row].get("image_path", "")
            for row in (self._selected_rows() if hasattr(self, "task_table") else [])
            if 0 <= row < len(self.tasks)
        }
        selected_paths.discard("")
        tab_index = self.tabs.currentIndex() if hasattr(self, "tabs") else 0
        search_text = self.search_input.text() if hasattr(self, "search_input") else ""
        sort_data = (
            self.sort_combo.currentData()
            if hasattr(self, "sort_combo")
            else self.sort_mode
        )
        status_filter = getattr(self, "_show_inactive", False)
        skill_filter = (
            self.skill_combo.currentData()
            if hasattr(self, "skill_combo")
            else getattr(self, "_skill_filter_id", None)
        )
        bulk_level = (
            self.bulk_level_spin.value() if hasattr(self, "bulk_level_spin") else 0
        )
        active_filter = getattr(self, "_active_filter", "Все")
        splitter_sizes = (
            list(self.splitter.sizes()) if hasattr(self, "splitter") else None
        )
        column_widths = (
            [self.task_table.columnWidth(i) for i in range(self.task_table.columnCount())]
            if hasattr(self, "task_table")
            else []
        )
        scroll_value = (
            self.task_table.verticalScrollBar().value()
            if hasattr(self, "task_table")
            else 0
        )
        text_value = self.text_edit.toPlainText() if hasattr(self, "text_edit") else ""
        text_modified = (
            self.text_edit.document().isModified()
            if hasattr(self, "text_edit")
            else False
        )
        text_cursor = (
            self.text_edit.textCursor().position()
            if hasattr(self, "text_edit")
            else 0
        )
        level_value = self.level_spin.value() if hasattr(self, "level_spin") else 0
        ref_level_value = (
            self.ref_level_spin.value() if hasattr(self, "ref_level_spin") else 0
        )
        self._toast_timer.stop()
        if hasattr(self, "toast"):
            self.toast.hide()

        if splitter_sizes:
            self._restore_splitter_sizes = splitter_sizes
        old = self.takeCentralWidget()
        self._build_ui()
        self._active_filter = active_filter
        self.search_input.blockSignals(True)
        self.search_input.setText(search_text)
        self.search_input.blockSignals(False)
        index = self.sort_combo.findData(sort_data)
        if index >= 0:
            self.sort_combo.blockSignals(True)
            self.sort_combo.setCurrentIndex(index)
            self.sort_combo.blockSignals(False)
        self._show_inactive = bool(status_filter)
        self.show_inactive_btn.blockSignals(True)
        self.show_inactive_btn.setChecked(self._show_inactive)
        self.show_inactive_btn.blockSignals(False)
        self._style_show_inactive_button()
        self._sync_level_sort_button()
        self._skill_filter_id = skill_filter
        self._load_tasks(selected_path=selected_path, selected_paths=selected_paths)
        for column, width in enumerate(column_widths):
            if column in (1, self.ACTIVE_COLUMN, self.DATE_COLUMN):
                continue
            if width > 0:
                self.task_table.setColumnWidth(column, width)
        self._update_date_column_visibility()
        self.task_table.verticalScrollBar().setValue(scroll_value)
        self.bulk_level_spin.setValue(bulk_level)
        self._refresh_text()
        if text_modified:
            self.text_edit.setPlainText(text_value)
            self.text_edit.document().setModified(True)
            cursor = self.text_edit.textCursor()
            cursor.setPosition(min(text_cursor, len(text_value)))
            self.text_edit.setTextCursor(cursor)
        if selected_path and hasattr(self, "level_spin"):
            self.level_spin.setValue(level_value)
            self.ref_level_spin.setValue(ref_level_value)
        if 0 <= tab_index < self.tabs.count():
            self.tabs.setCurrentIndex(tab_index)
        if old is not None:
            old.deleteLater()

    def _build_text_tab(self):
        text_tab = QWidget()
        text_layout = QVBoxLayout(text_tab)
        text_layout.setContentsMargins(12, 12, 12, 12)
        text_layout.setSpacing(8)

        self.text_edit = QTextEdit()
        self.text_edit.setObjectName("codeEditor")
        self.text_edit.setAcceptRichText(False)
        text_layout.addWidget(self.text_edit, 1)
        self.tabs.addTab(text_tab, "Текст")

    def _build_image_tab(self):
        image_tab = QWidget()
        image_layout = QVBoxLayout(image_tab)
        image_layout.setContentsMargins(12, 12, 12, 12)
        image_layout.setSpacing(10)

        image_card = Card(margins=(14, 12, 14, 12), spacing=8)
        image_head = QHBoxLayout()
        image_head.setContentsMargins(0, 0, 0, 0)
        image_title = QLabel("Предпросмотр")
        image_title.setProperty("role", "cardTitle")
        image_head.addWidget(image_title)
        image_head.addStretch()
        self.image_name_label = QLabel("Задание не выбрано")
        self.image_name_label.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Preferred
        )
        self.image_name_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.image_name_label.setMinimumWidth(0)
        image_head.addWidget(self.image_name_label)
        image_card.body.addLayout(image_head)

        self.image_label = ImagePreviewLabel(min_size=(200, 180))
        self.image_label.clicked.connect(self._open_preview)
        self.image_label.show_message("Загрузка списка заданий…")
        image_card.body.addWidget(self.image_label, 1)

        skills_card = self._build_skills_card()
        skills_card.setMinimumWidth(360)
        skills_card.setMaximumWidth(520)

        preview_row = QHBoxLayout()
        preview_row.setSpacing(10)
        preview_row.addWidget(image_card, 1)
        preview_row.addWidget(skills_card, 2)
        image_layout.addLayout(preview_row, 1)

        info_card = Card(margins=(12, 8, 12, 8), spacing=5)
        info_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        info_title = QLabel("Свойства задания")
        info_title.setProperty("role", "cardTitle")
        info_card.body.addWidget(info_title)

        properties_row = QHBoxLayout()
        properties_row.setSpacing(6)

        properties_row.addWidget(filter_label("Дата"))
        self.date_label = QLabel("—")
        self.date_label.setProperty("role", "readonlyValue")
        self.date_label.setToolTip("Дата изменения")
        self.date_label.setMinimumWidth(0)
        self.date_label.setMaximumWidth(130)
        properties_row.addWidget(self.date_label)

        properties_row.addWidget(filter_label("Ответ"))
        self.answer_label = QLabel("—")
        self.answer_label.setProperty("role", "readonlyValue")
        self.answer_label.setToolTip("Ответ задания")
        self.answer_label.setMinimumWidth(0)
        self.answer_label.setMaximumWidth(90)
        properties_row.addWidget(self.answer_label)

        properties_row.addWidget(filter_label("Уровень"))
        self.level_spin = QSpinBox()
        self.level_spin.setRange(0, 3)
        self.level_spin.setFixedWidth(58)
        properties_row.addWidget(self.level_spin)

        ref_label = filter_label("Эталон")
        ref_label.setToolTip("Эталонный уровень")
        properties_row.addWidget(ref_label)
        self.ref_level_spin = QSpinBox()
        self.ref_level_spin.setRange(0, 3)
        self.ref_level_spin.setFixedWidth(58)
        properties_row.addWidget(self.ref_level_spin)

        properties_row.addStretch(1)
        self.save_preview_btn = make_button(
            "Сохранить", "primary", "fa5s.save", parent=self,
            height=Theme.CONTROL_HEIGHT_SM, padding="0 10px",
        )
        self.save_preview_btn.setToolTip(
            "Сохранить уровень задания и отмеченные микронавыки"
        )
        self.save_preview_btn.setEnabled(False)
        self.save_preview_btn.clicked.connect(self._save_preview_changes)
        properties_row.addWidget(self.save_preview_btn)
        info_card.body.addLayout(properties_row)

        move_row = QHBoxLayout()
        move_row.setSpacing(8)
        move_row.addWidget(filter_label("Переместить в номер"))
        self.new_task_num = QComboBox()
        self.new_task_num.addItems(
            [str(i) for i in current_profile().task_numbers()]
        )
        self.new_task_num.setFixedHeight(Theme.CONTROL_HEIGHT_SM)
        move_row.addWidget(self.new_task_num, 1)
        move_btn = make_button(
            "Переместить", "warning", "fa5s.arrows-alt", parent=self,
            height=Theme.CONTROL_HEIGHT_SM, padding="0 10px",
        )
        move_btn.clicked.connect(self._move_task)
        move_row.addWidget(move_btn)
        info_card.body.addLayout(move_row)
        image_layout.addWidget(info_card, 0)

        self._image_tab_index = self.tabs.addTab(image_tab, "Просмотр")
        try:
            import qtawesome as qta

            self.tabs.setTabIcon(0, qta.icon("fa5s.align-left", color=Theme.TEXT_TERTIARY))
            self.tabs.setTabIcon(1, qta.icon("fa5s.image", color=Theme.TEXT_TERTIARY))
        except Exception:
            pass

    def _build_skills_card(self):
        """Карточка со всеми микронавыками задания рядом с предпросмотром."""
        card = Card(margins=(12, 10, 12, 10), spacing=6)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Микронавыки")
        title.setProperty("role", "cardTitle")
        head.addWidget(title)
        head.addStretch(1)
        autosave_label = QLabel("автосохранение")
        autosave_label.setStyleSheet(
            f"color: {Theme.TEXT_TERTIARY}; "
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; background: transparent;"
        )
        autosave_label.setToolTip(
            "Изменения микронавыков и приоритетов сохраняются автоматически"
        )
        head.addWidget(autosave_label)
        head.addSpacing(6)
        self.task_skills_count_badge = QLabel("0/0")
        self.task_skills_count_badge.setProperty("role", "pill")
        self.task_skills_count_badge.setToolTip(
            "Сколько микронавыков отмечено у задания"
        )
        head.addWidget(self.task_skills_count_badge)
        self.rename_skill_btn = make_icon_button(
            "fa5s.pen",
            "Переименовать микронавык и изменить приоритет "
            "(или правый клик по строке)",
            size=Theme.CONTROL_HEIGHT_SM,
            parent=self,
        )
        self.rename_skill_btn.clicked.connect(self._rename_selected_skill)
        head.addWidget(self.rename_skill_btn)
        card.body.addLayout(head)

        self.task_skills_table = make_table(["Навык", "Приоритет"], parent=self)
        self.task_skills_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.task_skills_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.task_skills_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.task_skills_table.setWordWrap(False)
        self.task_skills_table.verticalHeader().setVisible(False)
        self.task_skills_table.verticalHeader().setDefaultSectionSize(30)
        header = self.task_skills_table.horizontalHeader()
        header.setVisible(False)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        self.task_skills_table.setColumnWidth(1, 140)
        self.task_skills_table.itemChanged.connect(
            self._on_task_skill_item_changed
        )
        self.task_skills_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.task_skills_table.customContextMenuRequested.connect(
            self._show_task_skills_menu
        )
        card.body.addWidget(self.task_skills_table, 1)
        return card

    def closeEvent(self, event):
        """Не закрываем окно, пока несохранённые микронавыки не записаны."""
        self._stop_task_skills_autosave()
        if self._skills_dirty and not self._save_task_skills(quiet=True):
            event.ignore()
            return
        super().closeEvent(event)

    def _open_preview(self) -> None:
        if not self._preview_path or not os.path.exists(self._preview_path):
            return
        ImageViewerDialog(
            self._preview_path,
            f"Задание — {os.path.basename(self._preview_path)}",
            self,
        ).exec()

    def _hide_toast(self) -> None:
        if hasattr(self, "toast"):
            self.toast.hide()

    def _show_toast(self, text, error=False):
        self.toast.setText(text)
        self.toast.setProperty("error", bool(error))
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.setVisible(True)
        self._toast_timer.start(2800)

    def _mark_filters_dirty(self, *args) -> None:
        """Отмечает изменения, которые ждут кнопку «Обновить таблицу»."""
        self._filters_dirty = True
        self._style_refresh_table_button()

    def _mark_levels_changed(self) -> None:
        """Уровни влияют на порядок только при сортировке по уровню."""
        if self.sort_mode in ("level_desc", "level_asc"):
            self._mark_filters_dirty()

    def _style_refresh_table_button(self) -> None:
        button = getattr(self, "refresh_table_btn", None)
        if button is None:
            return
        dirty = bool(getattr(self, "_filters_dirty", False))
        restyle_button(button, "soft" if dirty else "secondary")
        button.setText("Обновить •" if dirty else "Обновить")
        button.setToolTip(
            "Таблица не обновлена после последних изменений. "
            "Нажмите, чтобы перестроить её"
            if dirty
            else "Применить выбранные фильтры и перестроить таблицу"
        )

    def _apply_filters_now(self) -> None:
        """Применяет выбранные фильтры к таблице по кнопке."""
        self._apply_filter_and_sort(preserve_selection=True)
        if not self._filters_dirty:
            self._show_toast("Таблица обновлена")

    def _on_skill_filter_changed(self, idx):
        self._skill_filter_id = self.skill_combo.currentData()
        self._mark_filters_dirty()

    def _populate_skill_filter(self, catalog) -> None:
        """Заполняет список микронавыков, сохраняя выбранный."""
        current = self._skill_filter_id
        combo = self.skill_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Все микронавыки", None)
        selected = 0
        for skill_id, name, task_type in catalog:
            text = f"№{task_type} · {name} (ID {skill_id})"
            combo.addItem(text, skill_id)
            index = combo.count() - 1
            combo.setItemData(index, text, Qt.ToolTipRole)
            if skill_id == current:
                selected = index
        combo.setCurrentIndex(selected)
        combo.blockSignals(False)
        self._skill_filter_id = combo.currentData()

    def _on_sort_changed(self, idx):
        self.sort_mode = self.sort_combo.currentData() or "date_desc"
        self._sync_level_sort_button()
        self._mark_filters_dirty()

    def _toggle_level_sort(self) -> None:
        """Кнопка «По уровню»: сложные → простые → сложные."""
        mode = "level_asc" if self.sort_mode == "level_desc" else "level_desc"
        index = self.sort_combo.findData(mode)
        if index >= 0:
            self.sort_combo.setCurrentIndex(index)

    def _sync_level_sort_button(self) -> None:
        if not hasattr(self, "level_sort_btn"):
            return
        is_level = self.sort_mode in ("level_desc", "level_asc")
        restyle_button(self.level_sort_btn, "soft" if is_level else "secondary")
        if self.sort_mode == "level_asc":
            self.level_sort_btn.setText("По уровню ↑")
            self.level_sort_btn.setToolTip(
                "Сортировка по уровню: сначала простые. Нажмите ещё раз — сначала сложные"
            )
        elif self.sort_mode == "level_desc":
            self.level_sort_btn.setText("По уровню ↓")
            self.level_sort_btn.setToolTip(
                "Сортировка по уровню: сначала сложные. Нажмите ещё раз — сначала простые"
            )
        else:
            self.level_sort_btn.setText("По уровню")
            self.level_sort_btn.setToolTip(
                "Сортировать по уровню сложности: сначала сложные, "
                "повторное нажатие — сначала простые"
            )

    def _set_filter(self, value):
        self._active_filter = value
        for k, btn in self.filter_btns.items():
            restyle_button(btn, "soft" if k == value else "secondary")
        self.task_filter = None if value == "Все" else value
        self._mark_filters_dirty()

    def _load_tasks(self, selected_path=None, selected_paths=None):
        # Несохранённые отметки навыков применяем перед перечитыванием банка.
        if self._skills_dirty and not self._save_task_skills(quiet=True):
            return
        all_tasks = list_tasks(_state.filepath)
        task_files = scan_task_files(_state.filepath)
        task_numbers = TaskStorage(_state.filepath).discover_task_numbers()
        self._task_skill_map = get_task_skill_map(_state.filepath)
        self._skill_catalog = list_skill_catalog(_state.filepath)
        self._populate_skill_filter(self._skill_catalog)
        # После перечитывания открытая вкладка навыков должна обновиться.
        self._skills_loaded_path = ""
        for t in all_tasks:
            path = t.get("image_path", "")
            file_mtime = get_task_file_mtime(task_files, path, task_numbers)
            if file_mtime is not None:
                mtime = file_mtime
                exists = True
            else:
                mtime = 0.0
                exists = False
            t["mtime"] = mtime
            t["file_exists"] = exists
            t["date_str"] = (
                datetime.datetime.fromtimestamp(mtime).strftime("%d.%m.%Y %H:%M")
                if mtime > 0 else "—"
            )
            num_part = path.split("/")[0] if "/" in path else ""
            t["task_num_int"] = int(num_part) if num_part.isdigit() else 999
            t["filename"] = os.path.basename(path) if path else ""

        self.all_tasks = all_tasks
        self._update_cleanup_button()
        self._apply_filter_and_sort(selected_path=selected_path, selected_paths=selected_paths)

    def _update_cleanup_button(self):
        """Обновляет счётчик заданий, для которых нет файла."""
        if not hasattr(self, "cleanup_btn"):
            return
        missing_count = sum(
            1 for task in self.all_tasks if not task.get("file_exists", True)
        )
        if missing_count:
            self.cleanup_btn.setText(f"Без файлов ({missing_count})")
            self.cleanup_btn.setToolTip(
                f"В базе есть задания без файлов: {missing_count}. Нажмите, чтобы удалить."
            )
            self.cleanup_btn.setEnabled(True)
        else:
            self.cleanup_btn.setText("Без файлов")
            self.cleanup_btn.setToolTip("Заданий без файлов нет")
            self.cleanup_btn.setEnabled(False)

    def _apply_filter_and_sort(self, selected_path=None, preserve_selection=True, selected_paths=None):
        # Отметки навыков не должны теряться при смене фильтра.
        if self._skills_dirty and not self._save_task_skills(quiet=True):
            return
        self._filters_dirty = False
        self._style_refresh_table_button()
        current_path = selected_path
        if not current_path and preserve_selection and 0 <= self.current_idx < len(self.tasks):
            current_path = self.tasks[self.current_idx].get("image_path")

        filtered = list(self.all_tasks)
        if self.task_filter:
            filtered = [t for t in filtered if t.get("image_path", "").startswith(self.task_filter + "/")]

        if not self._show_inactive:
            filtered = [t for t in filtered if t.get("active", 1)]

        if self._skill_filter_id is not None:
            filtered = [
                t for t in filtered
                if self._skill_filter_id
                in self._task_skill_map.get(t.get("image_path", ""), ())
            ]

        search_query = self.search_input.text().strip().lower()
        if search_query:
            filtered = [
                t for t in filtered
                if search_query in t.get("filename", "").lower()
                or search_query in t.get("image_path", "").lower()
                or search_query in str(t.get("answer", "")).lower()
            ]

        # Сортировка: по умолчанию date_desc (убывание, последние/самые новые задания сверху)
        if self.sort_mode == "date_desc":
            filtered.sort(key=lambda t: (t.get("mtime", 0.0), t.get("id", 0)), reverse=True)
        elif self.sort_mode == "date_asc":
            filtered.sort(key=lambda t: (t.get("mtime", 0.0) if t.get("mtime", 0.0) > 0 else float("inf"), t.get("id", 0)))
        elif self.sort_mode == "task_num":
            filtered.sort(key=lambda t: (t.get("task_num_int", 999), -t.get("mtime", 0.0)))
        elif self.sort_mode == "name":
            filtered.sort(key=lambda t: t.get("filename", "").lower())
        elif self.sort_mode == "level_desc":
            filtered.sort(
                key=lambda t: (
                    -int(t.get("level", 0) or 0),
                    t.get("task_num_int", 999),
                    t.get("filename", "").lower(),
                )
            )
        elif self.sort_mode == "level_asc":
            filtered.sort(
                key=lambda t: (
                    int(t.get("level", 0) or 0),
                    t.get("task_num_int", 999),
                    t.get("filename", "").lower(),
                )
            )

        self.tasks = filtered

        # Обновление счетчика
        self._update_count_badge()

        # Заполнение таблицы
        table = self.task_table
        table.blockSignals(True)
        table.setRowCount(len(self.tasks))
        select_row = -1
        inactive_color = QColor(Theme.TEXT_TERTIARY)
        for row, t in enumerate(self.tasks):
            path = t.get("image_path", "")
            task_num = path.split("/")[0] if "/" in path else "?"
            fname = t.get("filename", "") or (os.path.basename(path) if path else "?")
            is_active = bool(t.get("active", 1))
            level_value = t.get("level", 0)
            date_text = t.get("date_str", "—")
            if not t.get("file_exists", True):
                date_text = "нет файла"
            values = (
                task_num,
                fname,
                str(t.get("answer", "—")) or "—",
                str(level_value),
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.UserRole, t.get("id"))
                if column in (0, 3):
                    cell.setTextAlignment(Qt.AlignCenter)
                if not is_active:
                    cell.setForeground(inactive_color)
                table.setItem(row, column, cell)

            check = QTableWidgetItem()
            check.setFlags(
                Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable
            )
            check.setData(Qt.UserRole, t.get("id"))
            check.setCheckState(Qt.Checked if is_active else Qt.Unchecked)
            check.setTextAlignment(Qt.AlignCenter)
            check.setToolTip(
                "Задание участвует в новых вариантах"
                if is_active
                else "Выключено: в новых вариантах не появляется"
            )
            table.setItem(row, self.ACTIVE_COLUMN, check)

            date_cell = QTableWidgetItem(str(date_text))
            date_cell.setData(Qt.UserRole, t.get("id"))
            date_cell.setTextAlignment(Qt.AlignCenter)
            date_cell.setToolTip(str(date_text))
            if not t.get("file_exists", True):
                date_cell.setForeground(QColor(Theme.DANGER))
            elif not is_active:
                date_cell.setForeground(inactive_color)
            table.setItem(row, self.DATE_COLUMN, date_cell)

            if current_path and path == current_path:
                select_row = row
        table.blockSignals(False)

        if selected_paths:
            matched = [
                row for row, t in enumerate(self.tasks)
                if t.get("image_path", "") in selected_paths
            ]
            if matched:
                self._restore_selection(matched)
                return

        if select_row >= 0:
            table.setCurrentCell(select_row, 0)
        elif self.tasks:
            table.setCurrentCell(0, 0)
        else:
            self.current_idx = -1
            self._preview_path = ""
            self.image_name_label.setText("Задание не выбрано")
            self.image_name_label.setToolTip("")
            self.image_label.show_message("Заданий не найдено")
            self.date_label.setText("—")
            self.answer_label.setText("—")
        if self.tasks:
            # Индекс строки мог не измениться, и сигнал выделения не сработает;
            # карточка задания и вкладка навыков всё равно должны обновиться.
            self._on_task_selected()
        else:
            self._skills_loaded_path = ""
            self._load_task_skills_tab()
        self._update_selection_state()

    def _restore_selection(self, rows: list[int]) -> None:
        """Выделяет строки списком, не теряя мультивыбор при setCurrentIndex."""
        table = self.task_table
        model = table.model()
        selection = QItemSelection()
        for row in rows:
            selection.select(
                model.index(row, 0), model.index(row, table.columnCount() - 1)
            )
        selection_model = table.selectionModel()
        selection_model.blockSignals(True)
        selection_model.select(
            selection, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
        )
        selection_model.setCurrentIndex(
            model.index(rows[0], 0), QItemSelectionModel.NoUpdate
        )
        selection_model.blockSignals(False)
        self._on_task_selected()
        self._update_selection_state()

    def _update_count_badge(self) -> None:
        shown = len(self.tasks)
        total = len(self.all_tasks)
        if shown == total:
            self.count_badge.setText(f"Найдено: {shown}")
        else:
            self.count_badge.setText(f"Найдено: {shown} из {total}")
        active_total = sum(1 for t in self.all_tasks if t.get("active", 1))
        inactive_total = total - active_total
        self.count_badge.setToolTip(
            "Записей после фильтров: "
            f"{shown}. Активных: {active_total} · выключенных: {inactive_total}"
        )
        self._style_show_inactive_button()

    def _style_show_inactive_button(self) -> None:
        if not hasattr(self, "show_inactive_btn"):
            return
        restyle_button(
            self.show_inactive_btn,
            "soft" if self._show_inactive else "secondary",
        )
        inactive_total = sum(
            1 for t in self.all_tasks if not t.get("active", 1)
        )
        self.show_inactive_btn.setText(
            "Скрыть" if self._show_inactive else "Неактивные"
        )
        self.show_inactive_btn.setToolTip(
            "Скрыть выключенные задания из списка"
            if self._show_inactive
            else (
                "Показать задания, выключенные из новых вариантов"
                + (f": {inactive_total}" if inactive_total else "")
            )
        )

    def _update_selection_state(self) -> None:
        """Счётчик выделения и доступность кнопок массовых действий."""
        count = len(self._selected_rows())
        if hasattr(self, "selection_badge"):
            self.selection_badge.setText(f"Выбрано: {count}")
            self.selection_badge.setVisible(count > 0)
        for button in getattr(self, "_selection_buttons", ()):
            button.setEnabled(count > 0)

    def _selected_tasks(self) -> list[dict]:
        return [
            self.tasks[row]
            for row in self._selected_rows()
            if 0 <= row < len(self.tasks)
        ]

    def _select_all_shown(self) -> None:
        self.task_table.selectAll()

    def _toggle_show_inactive(self, checked: bool) -> None:
        self._show_inactive = bool(checked)
        self._style_show_inactive_button()
        self._mark_filters_dirty()

    def _toggle_selected_active(self) -> None:
        """Пробел: если все выделенные активны — выключить, иначе включить."""
        tasks = self._selected_tasks()
        if not tasks:
            return
        all_active = all(bool(t.get("active", 1)) for t in tasks)
        self._bulk_set_active(tasks, not all_active)

    def _on_task_item_changed(self, item):
        """Галочка «Активно»: включает/выключает задание в выдаче вариантов."""
        if item is None or item.column() != self.ACTIVE_COLUMN:
            return
        row = item.row()
        if row < 0 or row >= len(self.tasks):
            return
        task = self.tasks[row]
        task_id = task.get("id")
        if task_id is None:
            return
        active = item.checkState() == Qt.Checked
        if active == bool(task.get("active", 1)):
            return
        try:
            set_task_active(_state.filepath, task_id, active)
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            item.setCheckState(Qt.Unchecked if active else Qt.Checked)
            show_message(
                self,
                QMessageBox.Warning,
                "Не удалось сохранить",
                f"Флаг активности не записан: {exc}",
            )
            return
        task["active"] = 1 if active else 0
        self._style_row(row, active)
        log_action(
            f"Задание {task.get('image_path', '')}: "
            f"{'включено' if active else 'выключено'} в тестах"
        )
        self._show_toast(
            f"{'Включено' if active else 'Выключено'}: {task.get('filename', '')}"
        )
        # Обновляем счётчик «активных N из M» и, если включён фильтр
        # «только активные», убираем строку из списка — но после того,
        # как делегат закончит работу с этим элементом.
        QTimer.singleShot(0, self._after_active_toggle)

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

    def _style_row(self, row, active):
        """Выключенная строка гаснет, чтобы список читался одним взглядом."""
        table = self.task_table
        table.blockSignals(True)
        try:
            color = (
                QColor(Theme.TEXT_PRIMARY) if active else QColor(Theme.TEXT_TERTIARY)
            )
            missing = not self.tasks[row].get("file_exists", True)
            for column in (0, 1, 2, 3, self.DATE_COLUMN):
                cell = table.item(row, column)
                if cell is None:
                    continue
                if column == self.DATE_COLUMN and missing:
                    cell.setForeground(QColor(Theme.DANGER))
                else:
                    cell.setForeground(color)
        finally:
            table.blockSignals(False)

    def _on_task_selected(self):
        idx = self.task_table.currentRow()
        if idx < 0 or idx >= len(self.tasks):
            return
        task = self.tasks[idx]
        path = task.get("image_path", "")
        # Не теряем несохранённые отметки при переходе к другому заданию:
        # автосохранение срабатывает сразу, не дожидаясь таймера.
        if path != self._skills_loaded_path:
            self._stop_task_skills_autosave()
            if self._skills_dirty:
                self._save_task_skills(quiet=True)
        self.current_idx = idx
        full_path = (
            TaskStorage(_state.filepath).resolve_abs(path)
            if _state.filepath and path
            else None
        ) or ""

        if full_path and os.path.exists(full_path):
            pix = QPixmap(full_path)
            if not pix.isNull():
                self._preview_path = full_path
                self.image_name_label.setText(os.path.basename(full_path))
                self.image_name_label.setToolTip(full_path)
                self.image_label.set_source(pix)
            else:
                self._preview_path = ""
                self.image_name_label.setText(os.path.basename(full_path))
                self.image_name_label.setToolTip(full_path)
                self.image_label.show_message(
                    f"Не удалось загрузить:\n{full_path}"
                )
        else:
            self._preview_path = ""
            self.image_name_label.setText("Файл не найден")
            self.image_name_label.setToolTip(full_path)
            self.image_label.show_message(f"Файл не найден:\n{full_path}")

        self.date_label.setText(task.get("date_str", "—"))
        self.answer_label.setText(str(task.get("answer", "—")))
        self.level_spin.setValue(int(task.get("level", 0)))
        self.ref_level_spin.setValue(int(task.get("reference_level", 0)))

        task_num = path.split("/")[0] if "/" in path else "1"
        idx_num = self.new_task_num.findText(task_num)
        if idx_num >= 0:
            self.new_task_num.setCurrentIndex(idx_num)

        if path != self._skills_loaded_path:
            self._load_task_skills_tab()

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

        from app.skills.skills_editor_qt import SkillFormDialog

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

    def _save_level(self, quiet: bool = False) -> bool:
        if self.current_idx < 0:
            if not quiet:
                self._show_toast("Сначала выберите задание", error=True)
            return False
        task = self.tasks[self.current_idx]
        path = task.get("image_path", "")
        new_level = self.level_spin.value()
        new_ref = self.ref_level_spin.value()
        old_level = task.get("level", "—")
        task_id = task.get("id")
        if task_id is None:
            if not quiet:
                self._show_toast("Задание не найдено в базе", error=True)
            return False
        try:
            # Только уровни: ответ, изменённый в другой вкладке, не трогаем.
            set_tasks_level(
                _state.filepath, [task_id], new_level, new_ref
            )
            task["level"] = str(new_level)
            task["reference_level"] = str(new_ref)
            # Обновляем строку таблицы, не перестраивая список
            cell = self.task_table.item(self.current_idx, 3)
            if cell is not None:
                cell.setText(str(new_level))
            self._sync_text_levels({path: (new_level, new_ref)})
            self._mark_levels_changed()
            if not quiet:
                log_action(
                    f"Изменён уровень задания {path}: {old_level} → {new_level}"
                )
                self._show_toast("Уровень задания обновлён")
            return True
        except Exception as e:
            self._show_toast(f"Ошибка сохранения: {e}", error=True)
            return False

    def _save_preview_changes(self) -> None:
        """Единая кнопка «Сохранить»: уровень и микронавыки задания."""
        if not (0 <= self.current_idx < len(self.tasks)):
            self._show_toast("Сначала выберите задание", error=True)
            return
        task = self.tasks[self.current_idx]
        path = task.get("image_path", "")
        if not path:
            self._show_toast("Сначала выберите задание", error=True)
            return

        old_level = int(task.get("level", 0) or 0)
        old_ref = int(task.get("reference_level", 0) or 0)
        new_level = self.level_spin.value()
        new_ref = self.ref_level_spin.value()
        level_changed = new_level != old_level or new_ref != old_ref
        skills_changed = bool(self._skills_dirty)
        if not level_changed and not skills_changed:
            self._show_toast("Изменений нет")
            return

        if level_changed:
            if not self._save_level(quiet=True):
                return
            log_action(
                f"Изменён уровень задания {path}: {old_level} → {new_level}"
            )

        saved_count = 0
        needs_refresh = False
        if skills_changed:
            if not self._save_task_skills(quiet=True):
                return
            saved_count = len(self._task_skill_map.get(path, ()))
            log_action(
                f"Микронавыки задания {path}: сохранено {saved_count}"
            )
            try:
                app_bridge.skills_editor_saved.emit()
            except Exception:
                pass
            if (
                self._skill_filter_id is not None
                and self._skill_filter_id
                not in self._task_skill_map.get(path, ())
            ):
                self._filters_dirty = True
                self._style_refresh_table_button()
                needs_refresh = True

        parts = []
        if level_changed:
            parts.append("уровень")
        if skills_changed:
            parts.append(f"микронавыки ({saved_count})")
        message = "Сохранено: " + " · ".join(parts)
        if needs_refresh:
            message += " · нажмите «Обновить»"
        self._show_toast(message)

    def _move_task(self):
        if self.current_idx < 0:
            self._show_toast("Выберите задание", error=True)
            return
        task = self.tasks[self.current_idx]
        old_path = task.get("image_path", "").strip()
        norm_old_path = old_path.replace("\\", "/").lstrip("/")
        if "/" not in norm_old_path:
            self._show_toast("Некорректный путь задания", error=True)
            return
        old_num, filename = norm_old_path.split("/", 1)
        new_num = self.new_task_num.currentText().strip()
        if new_num == old_num:
            self._show_toast("Номер задания не изменился")
            return
        if not ask_yes_no(
            self,
            "Перемещение задания",
            f"Переместить задание из папки {old_num} в {new_num}?\nФайл: {filename}",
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
        new_path = f"{new_num}/{filename}"
        new_dir = storage.task_dir(new_num)
        new_full = os.path.normpath(os.path.join(new_dir, filename))

        # Очищаем предпросмотр перед перемещением, чтобы освободить дескриптор файла в Windows
        self._preview_path = ""
        self.image_label.show_message("Перемещение задания…")

        # Ищем исходный файл на диске в обеих раскладках
        actual_source = storage.resolve_abs(norm_old_path)
        if not actual_source:
            actual_source = storage.resolve_abs(filename)

        try:
            os.makedirs(new_dir, exist_ok=True)

            if actual_source and os.path.normpath(actual_source) == new_full:
                # Файл уже физически находится в целевой папке
                pass
            elif actual_source:
                # Если целевой файл уже существует
                if os.path.exists(new_full) and os.path.normpath(actual_source) != new_full:
                    if not ask_yes_no(
                        self,
                        "Файл уже существует",
                        f"В папке {new_num} уже существует файл {filename}.\nЗаменить его?",
                        yes_text="Заменить",
                        no_text="Отмена",
                    ):
                        self._load_tasks(selected_path=old_path)
                        return
                    try:
                        os.remove(new_full)
                    except OSError:
                        pass

                shutil.move(actual_source, new_full)
            else:
                # Файл вообще не найден на диске ни в одной из папок
                if not ask_yes_no(
                    self,
                    "Файл не найден",
                    f"Файл {filename} не найден на диске в рабочей папке.\n"
                    "Обновить номер задания только в базе данных?",
                    yes_text="Обновить",
                    no_text="Отмена",
                ):
                    self._load_tasks(selected_path=old_path)
                    return

            # Обновляем базу данных
            db_file = self.db_path or os.path.join(base_dir, "database.db")
            data_dir = db_write.data_dir_of(db_file)

            def _move_in_db() -> None:
                # Путь задания, его связи и возможный дубликат меняются
                # одной транзакцией: commit или откат целиком.
                with db_write.transaction(db_file) as conn:
                    dup = conn.execute(
                        "SELECT id FROM tasks"
                        " WHERE image_path = ? AND image_path != ?",
                        (new_path, old_path),
                    ).fetchone()
                    if dup:
                        conn.execute("DELETE FROM tasks WHERE id = ?", (dup[0],))
                    conn.execute(
                        "UPDATE tasks SET image_path = ? WHERE image_path = ?",
                        (new_path, old_path),
                    )
                    conn.execute(
                        "UPDATE task_skills SET task_id = ? WHERE task_id = ?",
                        (new_path, old_path),
                    )

            ok, result = run_db_write(
                self,
                "Обновление пути задания…",
                _move_in_db,
                base_path=data_dir,
                title="Перемещение задания",
            )
            if not ok:
                self._load_tasks(selected_path=old_path)
                self._show_toast(
                    f"Ошибка перемещения: {db_write.explain(result, data_dir)}",
                    error=True,
                )
                return
            # Связи задания переехали на новый путь — снимок набора устарел.
            ref_cache.invalidate(db_file)

            task["image_path"] = new_path
            self._refresh_text()
            self._load_tasks(selected_path=new_path)
            try:
                from app.ui_qt.bridge import app_bridge
                app_bridge.tasks_editor_saved.emit()
            except Exception:
                pass
            self._show_toast(f"Перемещено: {old_num}/{filename} → {new_num}/{filename}")
            log_action(
                f"Задание перемещено: {old_num}/{filename} → {new_num}/{filename}"
            )
        except Exception as e:
            self._load_tasks(selected_path=old_path)
            self._show_toast(f"Ошибка перемещения: {e}", error=True)

    @staticmethod
    def _index_text(text):
        """Снимок строк текста: путь задания -> строка как в редакторе."""
        index = {}
        for line in text.splitlines():
            parsed = parse_task_line(line)
            if parsed:
                index[parsed[0]] = line.strip()
        return index

    def _refresh_text(self):
        try:
            text = format_tasks_text(_state.filepath)
            self.text_edit.setPlainText(text)
            self._text_baseline = self._index_text(text)
        except Exception:
            # Читать не удалось — писать поверх нельзя: сохранение текста
            # сделало бы DELETE FROM tasks.
            self._text_ready = False
            self._text_baseline = {}
            self.text_edit.setPlainText("")
            self.text_edit.setReadOnly(True)
            if hasattr(self, "save_text_btn"):
                self.save_text_btn.setEnabled(False)
            self._show_toast("Не удалось прочитать список заданий", error=True)
            return
        self._text_ready = True
        self.text_edit.setReadOnly(False)
        if hasattr(self, "save_text_btn"):
            self.save_text_btn.setEnabled(True)

    def _sync_text_levels(self, updates):
        """Переносит новые уровни в текстовую вкладку, не трогая ответы.

        Снимок ``_text_baseline`` обновляется отдельно: в нём остаётся
        ответ из базы, поэтому чужие правки текста при сохранении не
        затираются.
        """
        if not updates or not self._text_ready or not hasattr(self, "text_edit"):
            return
        lines = self.text_edit.toPlainText().splitlines()
        baseline = dict(getattr(self, "_text_baseline", {}))
        changed = False
        for index, line in enumerate(lines):
            parsed = parse_task_line(line)
            if not parsed:
                continue
            path, answer, level, reference_level = parsed
            target = updates.get(path)
            if target is None:
                continue
            base_line = baseline.get(path)
            if base_line:
                parsed_base = parse_task_line(base_line)
                if parsed_base:
                    baseline[path] = (
                        f"{path} {parsed_base[1]} {target[0]} {target[1]}"
                    )
            if (level, reference_level) != target:
                lines[index] = f"{path} {answer} {target[0]} {target[1]}"
                changed = True
        if changed:
            cursor = self.text_edit.textCursor().position()
            scroll = self.text_edit.verticalScrollBar().value()
            text = "\n".join(lines)
            self.text_edit.setPlainText(text)
            new_cursor = self.text_edit.textCursor()
            new_cursor.setPosition(min(cursor, len(text)))
            self.text_edit.setTextCursor(new_cursor)
            self.text_edit.verticalScrollBar().setValue(scroll)
        self._text_baseline = baseline

    def _save_text_changes(self):
        if not self._text_ready:
            self._show_toast(
                "Список заданий не прочитан — сохранение заблокировано",
                error=True,
            )
            return
        text = self.text_edit.toPlainText()
        # Ничего не правили — перезаписывать таблицу незачем. Раньше такое
        # нажатие «Сохранить» откатывало уровни, изменённые в соседней вкладке.
        if self._text_baseline and self._index_text(text) == self._text_baseline:
            self._show_toast("Текст не менялся — применять нечего")
            return
        line_count = sum(1 for line in text.splitlines() if line.strip())
        if not ask_yes_no(
            self,
            "Сохранить изменения",
            (
                f"Применить текст к банку заданий ({line_count} строк)?\n\n"
                "Текущая таблица tasks будет полностью заменена этим списком.\n"
                "Уровни и ответы, изменённые в других вкладках после загрузки "
                "текста, сохранятся."
            ),
            yes_text="Применить",
            no_text="Отмена",
        ):
            return
        try:
            skipped, merged = replace_tasks_from_text(
                _state.filepath, text, baseline=self._text_baseline
            )
            self._refresh_text()
            self._load_tasks()
            details = ""
            if skipped:
                details += f"; пропущено строк без файлов: {skipped}"
            if merged:
                details += f"; сохранено изменений из других вкладок: {merged}"
            log_action("Сохранено массовое редактирование заданий" + details)
            if skipped:
                self._show_toast(
                    f"Сохранено. Пропущено строк без файлов: {skipped}"
                )
            else:
                self._show_toast("Изменения сохранены в database.db")
        except Exception as e:
            self._show_toast(f"Ошибка сохранения: {e}", error=True)

    def _delete_tasks_without_files(self):
        missing = [
            task for task in self.all_tasks if not task.get("file_exists", True)
        ]
        if not missing:
            self._show_toast("Заданий без файлов нет")
            return

        preview = "\n".join(task.get("image_path", "") for task in missing[:10])
        if len(missing) > 10:
            preview += f"\n… и ещё {len(missing) - 10}"

        reply = ask_yes_no(
            self,
            "Удалить задания без файлов",
            (
                f"Найдено заданий без файлов: {len(missing)}.\n\n"
                f"{preview}\n\nУдалить их из базы?"
            ),
            yes_text="Удалить",
            no_text="Отмена",
        )
        if not reply:
            return

        try:
            deleted = delete_tasks_without_files(_state.filepath)
            self._refresh_text()
            self._load_tasks()
            log_action(f"Удалены задания без файлов: {len(deleted)}")
            self._show_toast(f"Удалено заданий без файлов: {len(deleted)}")
        except Exception as e:
            self._show_toast(f"Ошибка удаления: {e}", error=True)

    def _add_task_dialog(self):
        show_add_task_dialog()
        self._refresh_text()
        self._load_tasks()

    def _open_errors_window(self):
        show_error_management_dialog()
        self._refresh_text()
        self._load_tasks()


_open_windows = []


def _open_tasks_editor_qt():
    win = TasksEditorQt()
    _open_windows.append(win)
    win.destroyed.connect(lambda: _open_windows.remove(win) if win in _open_windows else None)
    win.show()
    win.raise_()
    win.activateWindow()


def _refresh_all_editors():
    for win in _open_windows:
        try:
            win._refresh_text()
            win._load_tasks()
        except Exception:
            pass


def _setup_bridge():
    app_bridge.open_tasks_editor.connect(_open_tasks_editor_qt, Qt.QueuedConnection)
    app_bridge.tasks_editor_saved.connect(_refresh_all_editors, Qt.QueuedConnection)
