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
    QInputDialog,
)
from PySide6.QtCore import (
    Qt, QTimer, QItemSelection, QItemSelectionModel, QEvent,
)
from PySide6.QtGui import QPixmap, QColor, QKeySequence, QShortcut

from app import _state
from app.core import db_write, ref_cache, teacher_tests_repo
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



from app.ui_qt.editors.tasks_bulk import (
    _GroupSkillDialog,
    _TasksBulkMixin,
)


class TasksEditorQt(_TasksBulkMixin, QMainWindow):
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
        #: Логические пути заданий, отобранных в «Тест для учителя».
        self._teacher_pick: list[str] = []
        #: Открыт отдельный режим подбора заданий (вместо списка/просмотра).
        self._teacher_mode = False
        #: Размеры сплиттера обычного режима, чтобы вернуть их из подбора.
        self._normal_splitter_sizes: list[int] | None = None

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

        self.pick_toggle_btn = make_icon_button(
            "fa5s.clipboard-list",
            "Режим подбора: тест для учителя",
            parent=self,
        )
        self.pick_toggle_btn.setCheckable(True)
        self.pick_toggle_btn.toggled.connect(self._on_teacher_mode_toggled)
        header_row.addWidget(self.pick_toggle_btn)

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

        teacher_row = QHBoxLayout()
        teacher_row.setContentsMargins(0, 0, 0, 0)
        teacher_row.setSpacing(6)
        self.add_teacher_btn = make_button(
            "Добавить в тест для учителя",
            "soft",
            "fa5s.clipboard-list",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 6px",
        )
        self.add_teacher_btn.setToolTip(
            "Добавить выделенные задания в подбор для теста учителя "
            "(без выделения — текущее задание)"
        )
        self.add_teacher_btn.clicked.connect(self._add_selected_to_teacher_test)
        self.add_teacher_btn.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Fixed
        )
        teacher_row.addWidget(self.add_teacher_btn, 1)

        self.pick_open_btn = make_button(
            "Подбор: 0",
            "secondary",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 6px",
        )
        self.pick_open_btn.setToolTip(
            "Открыть режим подбора: посмотреть и убрать задания, "
            "сформировать вариант"
        )
        self.pick_open_btn.clicked.connect(
            lambda: self.pick_toggle_btn.setChecked(True)
        )
        teacher_row.addWidget(self.pick_open_btn)
        actions_layout.addLayout(teacher_row)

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

        # Отдельный режим подбора: вместо списка и просмотра показывается
        # одна широкая страница с отобранными заданиями.
        self.teacher_page = self._build_teacher_page()
        layout.addWidget(self.teacher_page, 1)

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
        self._set_teacher_mode(self._teacher_mode)

    def _set_initial_splitter_sizes(self) -> None:
        if not hasattr(self, "splitter"):
            return
        sizes = getattr(self, "_restore_splitter_sizes", None)
        if sizes and len(sizes) == self.splitter.count():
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
        if getattr(self, "_teacher_mode", False):
            saved_sizes = getattr(self, "_normal_splitter_sizes", None)
            if saved_sizes:
                splitter_sizes = list(saved_sizes)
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
        self._refresh_teacher_page()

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

    # ------------------------------------------------- «Тест для учителя»
    def _build_teacher_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = Card(margins=(20, 16, 20, 16), spacing=10)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        title = QLabel("Подобранные задания для теста")
        title.setProperty("role", "cardTitle")
        head.addWidget(title)
        self.teacher_count_badge = QLabel("0")
        self.teacher_count_badge.setProperty("role", "pill")
        head.addWidget(self.teacher_count_badge)
        head.addStretch()

        self.teacher_back_btn = make_button(
            "К списку заданий",
            "secondary",
            "fa5s.arrow-left",
            height=Theme.CONTROL_HEIGHT,
            parent=self,
        )
        self.teacher_back_btn.setToolTip("Вернуться к списку заданий")
        self.teacher_back_btn.clicked.connect(self._leave_teacher_mode)
        head.addWidget(self.teacher_back_btn)

        self.teacher_clear_btn = make_button(
            "Очистить",
            "ghost",
            "fa5s.broom",
            height=Theme.CONTROL_HEIGHT,
            parent=self,
        )
        self.teacher_clear_btn.setToolTip("Убрать все задания из подбора")
        self.teacher_clear_btn.clicked.connect(self._clear_teacher_pick)
        head.addWidget(self.teacher_clear_btn)

        self.teacher_form_btn = make_button(
            "Сформировать вариант",
            "primary",
            "fa5s.clipboard-check",
            height=Theme.CONTROL_HEIGHT,
            parent=self,
        )
        self.teacher_form_btn.setToolTip(
            "Сохранить набор как вариант — потом его можно пройти в "
            "«Статистика класса → Тест для учителя»"
        )
        self.teacher_form_btn.clicked.connect(self._form_teacher_variant)
        head.addWidget(self.teacher_form_btn)
        card.body.addLayout(head)

        hint = QLabel(
            "Здесь собраны задания, отмеченные кнопкой «Добавить в тест "
            "для учителя». Уберите лишние кнопкой «Убрать»; двойной щелчок "
            "по строке вернёт к заданию в списке."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        card.body.addWidget(hint)

        self.teacher_table = make_table(
            ["№", "Файл", "Ответ", "Ур.", "Микронавыки", ""],
            parent=self,
        )
        self.teacher_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.teacher_table.verticalHeader().setVisible(False)
        self.teacher_table.setShowGrid(False)
        table_header = self.teacher_table.horizontalHeader()
        table_header.setSectionResizeMode(0, QHeaderView.Fixed)
        table_header.setSectionResizeMode(1, QHeaderView.Stretch)
        table_header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        table_header.setSectionResizeMode(3, QHeaderView.Fixed)
        table_header.setSectionResizeMode(4, QHeaderView.Stretch)
        table_header.setSectionResizeMode(5, QHeaderView.Fixed)
        self.teacher_table.setColumnWidth(0, 56)
        self.teacher_table.setColumnWidth(3, 52)
        self.teacher_table.setColumnWidth(5, 112)
        self.teacher_table.itemDoubleClicked.connect(
            self._on_teacher_row_double_clicked
        )
        card.body.addWidget(self.teacher_table, 1)

        self.teacher_empty_label = QLabel(
            "Пока ничего не подобрано.\n"
            "Вернитесь к списку заданий и нажмите "
            "«Добавить в тест для учителя»."
        )
        self.teacher_empty_label.setAlignment(Qt.AlignCenter)
        self.teacher_empty_label.setWordWrap(True)
        self.teacher_empty_label.setStyleSheet(
            f"font-size: 13px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent; padding: 32px;"
        )
        card.body.addWidget(self.teacher_empty_label, 1)

        layout.addWidget(card, 1)
        return page

    def _on_teacher_mode_toggled(self, checked: bool) -> None:
        self._set_teacher_mode(bool(checked))

    def _leave_teacher_mode(self) -> None:
        if hasattr(self, "pick_toggle_btn"):
            self.pick_toggle_btn.setChecked(False)

    def _set_teacher_mode(self, enabled: bool) -> None:
        """Переключает редактор между обычным режимом и режимом подбора."""
        enabled = bool(enabled)
        was = getattr(self, "_teacher_mode", False)
        splitter = getattr(self, "splitter", None)
        if (
            enabled
            and not was
            and splitter is not None
            and not splitter.isHidden()
        ):
            sizes = list(splitter.sizes())
            if len(sizes) == 2 and sum(sizes) > 0:
                self._normal_splitter_sizes = sizes
        self._teacher_mode = enabled
        btn = getattr(self, "pick_toggle_btn", None)
        if btn is not None:
            btn.blockSignals(True)
            btn.setChecked(enabled)
            btn.blockSignals(False)
            restyle_button(
                btn,
                "soft" if enabled else "secondary",
                "fa5s.clipboard-list",
            )
        if splitter is not None:
            splitter.setVisible(not enabled)
        page = getattr(self, "teacher_page", None)
        if page is not None:
            page.setVisible(enabled)
        if not enabled and splitter is not None:
            sizes = getattr(self, "_normal_splitter_sizes", None)
            if sizes and len(sizes) == 2:
                QTimer.singleShot(
                    0,
                    lambda values=list(sizes): self._apply_splitter_sizes(
                        values
                    ),
                )
        self._refresh_teacher_page()

    def _apply_splitter_sizes(self, sizes: list[int]) -> None:
        splitter = getattr(self, "splitter", None)
        if splitter is None or getattr(self, "_teacher_mode", False):
            return
        try:
            splitter.setSizes(sizes)
        except RuntimeError:
            pass

    def _teacher_pick_limit(self) -> int:
        try:
            return max(1, int(current_profile().task_count))
        except Exception:
            return 25

    def _task_by_path_map(self) -> dict[str, dict]:
        return {
            t.get("image_path", ""): t
            for t in self.all_tasks
            if t.get("image_path")
        }

    def _refresh_teacher_page(self) -> None:
        """Перестраивает страницу подбора; убирает пропавшие из базы задания."""
        by_path = self._task_by_path_map()
        self._teacher_pick = [p for p in self._teacher_pick if p in by_path]
        limit = self._teacher_pick_limit()
        skill_names = {sid: name for sid, name, _num in self._skill_catalog}
        table = getattr(self, "teacher_table", None)
        if table is not None:
            table.setRowCount(0)
            table.setRowCount(len(self._teacher_pick))
            for row, path in enumerate(self._teacher_pick):
                task = by_path[path]
                num = path.split("/")[0] if "/" in path else "?"
                filename = task.get("filename", "") or os.path.basename(path)
                level = task.get("level", 0)
                skills = [
                    skill_names.get(sid, f"ID {sid}")
                    for sid in sorted(self._task_skill_map.get(path, ()))
                ]
                tip = f"№{num} · {filename}\nУровень: {level}"
                if task.get("answer", ""):
                    tip += f"\nОтвет: {task.get('answer')}"
                if skills:
                    tip += "\nМикронавыки: " + ", ".join(skills)

                num_cell = QTableWidgetItem(num)
                num_cell.setData(Qt.UserRole, path)
                num_cell.setTextAlignment(Qt.AlignCenter)
                name_cell = QTableWidgetItem(filename)
                name_cell.setToolTip(tip)
                answer_cell = QTableWidgetItem(
                    str(task.get("answer", "—")) or "—"
                )
                answer_cell.setTextAlignment(Qt.AlignCenter)
                level_cell = QTableWidgetItem(str(level))
                level_cell.setTextAlignment(Qt.AlignCenter)
                skills_cell = QTableWidgetItem(
                    ", ".join(skills) if skills else "—"
                )
                skills_cell.setToolTip("\n".join(skills))
                for column, cell in enumerate(
                    (
                        num_cell,
                        name_cell,
                        answer_cell,
                        level_cell,
                        skills_cell,
                    )
                ):
                    cell.setFlags(Qt.ItemIsEnabled)
                    table.setItem(row, column, cell)

                holder = QWidget()
                holder_layout = QHBoxLayout(holder)
                holder_layout.setContentsMargins(4, 2, 4, 2)
                remove_btn = make_button(
                    "Убрать",
                    "ghost",
                    "fa5s.times",
                    height=26,
                    parent=holder,
                    padding="0 6px",
                )
                remove_btn.setToolTip("Убрать задание из подбора")
                remove_btn.clicked.connect(
                    lambda checked=False, p=path: self._remove_teacher_pick(p)
                )
                holder_layout.addWidget(remove_btn)
                table.setCellWidget(row, 5, holder)
                table.setRowHeight(row, 38)
            table.setVisible(bool(self._teacher_pick))
        empty = getattr(self, "teacher_empty_label", None)
        if empty is not None:
            empty.setVisible(not self._teacher_pick)
        badge = getattr(self, "teacher_count_badge", None)
        if badge is not None:
            badge.setText(f"{len(self._teacher_pick)}/{limit}")
            badge.setToolTip(
                f"Отобрано заданий: {len(self._teacher_pick)} из {limit} "
                "(не больше, чем заданий в варианте)"
            )
        has_any = bool(self._teacher_pick)
        if hasattr(self, "teacher_clear_btn"):
            self.teacher_clear_btn.setEnabled(has_any)
        if hasattr(self, "teacher_form_btn"):
            self.teacher_form_btn.setEnabled(has_any)
        if hasattr(self, "pick_open_btn"):
            self.pick_open_btn.setText(f"Подбор: {len(self._teacher_pick)}")
        if hasattr(self, "pick_toggle_btn"):
            self.pick_toggle_btn.setToolTip(
                "Режим подбора: тест для учителя "
                f"({len(self._teacher_pick)} заданий)"
            )

    def _add_selected_to_teacher_test(self) -> None:
        tasks = self._selected_tasks()
        if not tasks and 0 <= self.current_idx < len(self.tasks):
            tasks = [self.tasks[self.current_idx]]
        if not tasks:
            self._show_toast("Выделите задания в списке", error=True)
            return
        self._add_tasks_to_teacher_pick(tasks)

    def _add_tasks_to_teacher_pick(self, tasks: list[dict]) -> None:
        limit = self._teacher_pick_limit()
        existing = set(self._teacher_pick)
        added = 0
        duplicates = 0
        overflow = False
        for task in tasks:
            path = str(task.get("image_path", "") or "")
            if not path:
                continue
            if path in existing:
                duplicates += 1
                continue
            if len(self._teacher_pick) >= limit:
                overflow = True
                break
            self._teacher_pick.append(path)
            existing.add(path)
            added += 1
        self._refresh_teacher_page()
        if overflow:
            self._show_toast(
                f"В варианте не больше {limit} заданий — остальные не добавлены",
                error=True,
            )
        elif added:
            self._show_toast(
                f"В тест для учителя добавлено: {added} "
                f"(всего {len(self._teacher_pick)})"
            )
        elif duplicates:
            self._show_toast("Эти задания уже в наборе")

    def _on_teacher_row_double_clicked(self, cell) -> None:
        if cell is None:
            return
        row = cell.row()
        if 0 <= row < len(self._teacher_pick):
            self._show_picked_task_in_list(self._teacher_pick[row])

    def _show_picked_task_in_list(self, path: str) -> None:
        self._set_teacher_mode(False)
        for row, task in enumerate(self.tasks):
            if task.get("image_path", "") == path:
                self.task_table.setCurrentCell(row, 0)
                item = self.task_table.item(row, 0)
                if item is not None:
                    self.task_table.scrollToItem(
                        item, QAbstractItemView.PositionAtCenter
                    )
                return
        self._show_toast(
            "Задание скрыто фильтрами — сбросьте фильтр, чтобы его увидеть"
        )

    def _remove_teacher_pick(self, path: str) -> None:
        if not path:
            return
        before = len(self._teacher_pick)
        self._teacher_pick = [p for p in self._teacher_pick if p != path]
        if len(self._teacher_pick) == before:
            return
        self._refresh_teacher_page()

    def _clear_teacher_pick(self) -> None:
        if not self._teacher_pick:
            return
        self._teacher_pick = []
        self._refresh_teacher_page()
        self._show_toast("Набор для теста очищен")

    def _form_teacher_variant(self) -> None:
        if not self._teacher_pick:
            self._show_toast("Сначала добавьте задания в тест", error=True)
            return
        by_path = self._task_by_path_map()
        skill_names = {sid: name for sid, name, _num in self._skill_catalog}
        tasks: list[dict] = []
        for path in self._teacher_pick:
            task = by_path.get(path)
            if task is None:
                continue
            item = dict(task)
            item["skill_names"] = [
                skill_names.get(sid, f"ID {sid}")
                for sid in sorted(self._task_skill_map.get(path, ()))
            ]
            tasks.append(item)
        if not tasks:
            self._show_toast(
                "Отобранные задания не найдены в базе", error=True
            )
            return
        numbers = sorted(
            {p.split("/")[0] for p in self._teacher_pick if "/" in p}
        )
        default_title = "Отработка: " + (", ".join(numbers) or "задания")
        title, ok = QInputDialog.getText(
            self,
            "Тест для учителя",
            "Название варианта:",
            text=default_title,
        )
        if not ok:
            return
        try:
            saved = teacher_tests_repo.save_teacher_test(
                _state.filepath, title, tasks
            )
        except Exception as exc:  # noqa: BLE001 — диск/права/занятость
            self._show_toast(
                f"Не удалось сохранить вариант: {exc}", error=True
            )
            return
        log_action(
            f"Сохранён тест для учителя «{saved.get('title', '')}» "
            f"({len(saved.get('images') or [])} заданий)"
        )
        self._show_toast(
            f"Вариант «{saved.get('title', '')}» сохранён. "
            "Открыть: Статистика класса → Тест для учителя"
        )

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
