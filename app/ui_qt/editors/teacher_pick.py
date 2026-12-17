"""Окно «Подбор варианта»: выбор заданий для теста учителя.

Открывается из «Редактора заданий» кнопкой «Подбор варианта» на весь экран.
В окне можно фильтровать банк заданий (номер, микронавык, поиск, сортировка),
добавлять задания в вариант, искать подобные по совпадающим микронавыкам,
убирать лишние и сохранять готовый вариант.
"""

from __future__ import annotations

import os

from PySide6.QtCore import (
    QItemSelection,
    QItemSelectionModel,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import teacher_tests_repo
from app.core.action_log import log_action
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import (
    get_task_file_mtime,
    get_task_skill_map,
    list_skill_catalog,
    list_task_skills,
    list_tasks,
    scan_task_files,
)
from app.ui_qt.design.flow import FlowLayout
from app.ui_qt.design.image_viewer import ImageViewerDialog
from app.ui_qt.design.widgets import (
    Card,
    FilterBar,
    ImagePreviewLabel,
    PageHeader,
    filter_label,
    make_button,
    make_table,
    page_background,
    remove_window_close_button,
    restyle_button,
    tint,
)
from app.ui_qt.theme import Theme


#: Приоритеты микронавыков и границы весов — как в редакторе заданий.
_SKILL_PRIORITIES = ("низкий", "средний", "высокий")


def _priority_from_weight(weight: float) -> str:
    if float(weight) < 0.4:
        return "низкий"
    if float(weight) < 0.7:
        return "средний"
    return "высокий"


class TeacherPickDialog(QDialog):
    """Полноэкранное окно подбора заданий и формирования варианта."""

    def __init__(
        self,
        initial_pick: list[str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Подбор варианта — тест для учителя")
        remove_window_close_button(self)
        page_background(self)
        self.setMinimumSize(1100, 650)
        self.resize(1440, 900)

        #: Итоговый набор логических путей (обновляется при каждом изменении).
        self.picked_paths: list[str] = []
        self._initial_pick = list(initial_pick or [])
        self.all_tasks: list[dict] = []
        self.tasks: list[dict] = []
        self._all_by_path: dict[str, dict] = {}
        self._task_skill_map: dict[str, set] = {}
        self._skill_catalog: list[tuple] = []
        self._skill_names: dict = {}

        self._task_filter = "Все"
        self._skill_filter_id = None
        self._show_inactive = False
        self.sort_mode = "date_desc"
        self._similar_active = False
        self._similar_skills: set = set()
        self._similar_sources: set[str] = set()

        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(2800)
        self._toast_timer.timeout.connect(self._hide_toast)
        self._filters_timer = QTimer(self)
        self._filters_timer.setSingleShot(True)
        self._filters_timer.setInterval(160)
        self._filters_timer.timeout.connect(self._apply_filters)

        self._load_tasks()
        self._build_ui()
        self._apply_filters()
        self._refresh_pick_view()

    # ------------------------------------------------------------------ data
    def _pick_limit(self) -> int:
        try:
            return max(1, int(current_profile().task_count))
        except Exception:
            return 25

    def _load_tasks(self) -> None:
        if not _state.filepath:
            return
        tasks = list_tasks(_state.filepath)
        task_files = scan_task_files(_state.filepath)
        task_numbers = TaskStorage(_state.filepath).discover_task_numbers()
        self._task_skill_map = get_task_skill_map(_state.filepath)
        self._skill_catalog = list_skill_catalog(_state.filepath)
        self._skill_names = {
            skill_id: name for skill_id, name, _num in self._skill_catalog
        }
        for task in tasks:
            path = task.get("image_path", "")
            mtime = get_task_file_mtime(task_files, path, task_numbers)
            exists = mtime is not None
            task["mtime"] = float(mtime) if exists else 0.0
            task["file_exists"] = exists
            task["filename"] = os.path.basename(path) if path else ""
            num_part = path.split("/")[0] if "/" in path else ""
            task["task_num_int"] = int(num_part) if num_part.isdigit() else 999
        self.all_tasks = tasks
        self._all_by_path = {
            task.get("image_path", ""): task
            for task in tasks
            if task.get("image_path")
        }
        picked: list[str] = []
        seen: set[str] = set()
        for path in self._initial_pick:
            if path in self._all_by_path and path not in seen:
                picked.append(path)
                seen.add(path)
        limit = self._pick_limit()
        self.picked_paths = picked[:limit]

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        header = PageHeader(
            "Подбор варианта",
            "Тест для учителя: выделите задания с нужными микронавыками "
            "и сформируйте вариант",
            "fa5s.clipboard-list",
        )
        header_row = header.layout()
        self.header_badge = QLabel("В подборе: 0")
        self.header_badge.setProperty("role", "pill")
        header_row.addWidget(self.header_badge)

        self.form_btn = make_button(
            "Сформировать вариант",
            "primary",
            "fa5s.clipboard-check",
            parent=self,
        )
        self.form_btn.setToolTip(
            "Сохранить набор как вариант — потом его можно пройти в "
            "«Статистика класса → Тест для учителя»"
        )
        self.form_btn.clicked.connect(self._form_variant)
        header_row.addWidget(self.form_btn)

        close_btn = make_button(
            "Закрыть", "secondary", parent=self, padding="0 12px"
        )
        close_btn.setToolTip("Закрыть окно подбора")
        close_btn.clicked.connect(self.reject)
        header_row.addWidget(close_btn)
        layout.addWidget(header)

        layout.addWidget(self._build_filter_bar())

        left_splitter = QSplitter(Qt.Vertical)
        left_splitter.setHandleWidth(8)
        left_splitter.setChildrenCollapsible(False)
        left_splitter.addWidget(self._build_bank_card())
        left_splitter.addWidget(self._build_preview_column())
        left_splitter.setStretchFactor(0, 3)
        left_splitter.setStretchFactor(1, 3)
        left_splitter.setSizes([480, 340])
        self.left_splitter = left_splitter

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(8)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(left_splitter)
        splitter.addWidget(self._build_pick_card())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([980, 440])
        self.splitter = splitter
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

    def _build_filter_bar(self) -> FilterBar:
        bar = FilterBar()
        bar.set_spacing(6)
        bar.addWidget(filter_label("№"))
        self.filter_btns: dict[str, QWidget] = {}
        for num in ["Все"] + [str(i) for i in current_profile().task_numbers()]:
            btn = make_button(
                num,
                "soft" if num == self._task_filter else "secondary",
                height=Theme.CONTROL_HEIGHT_SM,
                parent=self,
                padding="0 8px",
            )
            btn.setFixedWidth(48 if num == "Все" else 42)
            btn.setToolTip(f"Показать задания № {num}")
            btn.clicked.connect(
                lambda checked=False, value=num: self._set_task_filter(value)
            )
            bar.addWidget(btn)
            self.filter_btns[num] = btn

        bar.addSpacing(8)
        skill_holder = QWidget()
        skill_row = QHBoxLayout(skill_holder)
        skill_row.setContentsMargins(0, 0, 0, 0)
        skill_row.setSpacing(6)
        skill_row.addWidget(filter_label("Микронавык"))
        self.skill_combo = QComboBox()
        self._populate_skill_filter()
        self.skill_combo.setMinimumWidth(210)
        self.skill_combo.setMaximumWidth(260)
        self.skill_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.skill_combo.setMinimumContentsLength(18)
        self.skill_combo.view().setTextElideMode(Qt.ElideRight)
        self.skill_combo.view().setMinimumWidth(420)
        self.skill_combo.currentIndexChanged.connect(
            self._on_skill_filter_changed
        )
        skill_row.addWidget(self.skill_combo)
        bar.addWidget(skill_holder)

        bar.addSpacing(4)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Файл / путь / ответ")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(160)
        self.search_input.setMaximumWidth(190)
        self.search_input.textChanged.connect(
            lambda *_: self._filters_timer.start()
        )
        self.search_input.returnPressed.connect(self._apply_filters_now)
        bar.addWidget(self.search_input)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Сначала новые", "date_desc")
        self.sort_combo.addItem("Сначала старые", "date_asc")
        self.sort_combo.addItem("По номеру задания", "task_num")
        self.sort_combo.addItem("По имени файла", "name")
        self.sort_combo.addItem("По уровню: сложные", "level_desc")
        self.sort_combo.addItem("По уровню: простые", "level_asc")
        self.sort_combo.setMinimumWidth(150)
        self.sort_combo.setMaximumWidth(170)
        self.sort_combo.view().setMinimumWidth(210)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        bar.addWidget(self.sort_combo)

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
        bar.addWidget(self.level_sort_btn)

        self.inactive_btn = make_button(
            "Неактивные",
            "secondary",
            "fa5s.eye-slash",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 8px",
        )
        self.inactive_btn.setToolTip(
            "Показать задания, выключенные из новых вариантов"
        )
        self.inactive_btn.clicked.connect(self._toggle_show_inactive)
        bar.addWidget(self.inactive_btn)
        return bar

    def _populate_skill_filter(self) -> None:
        combo = self.skill_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Все микронавыки", None)
        for skill_id, name, task_type in self._skill_catalog:
            text = f"№{task_type} · {name} (ID {skill_id})"
            combo.addItem(text, skill_id)
            index = combo.count() - 1
            combo.setItemData(index, text, Qt.ToolTipRole)
        combo.setCurrentIndex(0)
        combo.blockSignals(False)
        self._skill_filter_id = None

    def _build_bank_card(self) -> Card:
        card = Card(margins=(14, 12, 14, 12), spacing=8)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        title = QLabel("Банк заданий")
        title.setProperty("role", "cardTitle")
        head.addWidget(title)
        head.addStretch()
        self.selection_badge = QLabel("")
        self.selection_badge.setProperty("role", "pill")
        self.selection_badge.setVisible(False)
        head.addWidget(self.selection_badge)
        self.bank_count_badge = QLabel("0")
        self.bank_count_badge.setProperty("role", "pill")
        self.bank_count_badge.setToolTip("Сколько заданий показано")
        head.addWidget(self.bank_count_badge)

        self.select_all_btn = make_button(
            "Выделить все",
            "ghost",
            "fa5s.check-square",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 6px",
        )
        self.select_all_btn.setToolTip(
            "Выделить все показанные задания (Ctrl+A). Двойной щелчок по "
            "строке добавляет задание в подбор; Ctrl+клик / Shift+клик — "
            "несколько заданий."
        )
        head.addWidget(self.select_all_btn)
        card.body.addLayout(head)

        card.body.addWidget(self._build_action_block())

        self.similar_banner = QLabel("")
        self.similar_banner.setWordWrap(True)
        self.similar_banner.setVisible(False)
        self.similar_banner.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY};"
            f"background-color: {tint(Theme.PRIMARY, 0.07)};"
            "border-radius: 6px; padding: 6px 8px;"
        )
        card.body.addWidget(self.similar_banner)

        self.bank_table = make_table(
            ["№", "Файл", "Ответ", "Ур.", "Микронавыки"], parent=self
        )
        self.bank_table.setToolTip(
            "Двойной щелчок по строке добавляет задание в подбор. "
            "Ctrl+клик / Shift+клик — несколько заданий."
        )
        self.bank_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.bank_table.setShowGrid(False)
        self.bank_table.setWordWrap(False)
        self.bank_table.verticalHeader().setVisible(False)
        header = self.bank_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Interactive)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        self.bank_table.setColumnWidth(0, 50)
        self.bank_table.setColumnWidth(2, 86)
        self.bank_table.setColumnWidth(3, 44)
        self.bank_table.itemDoubleClicked.connect(
            self._on_bank_double_clicked
        )
        self.bank_table.itemSelectionChanged.connect(
            self._update_selection_state
        )
        select_all_sc = QShortcut(QKeySequence.SelectAll, self.bank_table)
        select_all_sc.setContext(Qt.WidgetShortcut)
        select_all_sc.activated.connect(self.bank_table.selectAll)
        self.select_all_btn.clicked.connect(self.bank_table.selectAll)
        card.body.addWidget(self.bank_table, 1)
        return card

    def _build_action_block(self) -> QFrame:
        """Цветной блок со всеми кнопками подбора."""
        block = QFrame()
        block.setObjectName("pickActionBlock")
        block.setAttribute(Qt.WA_StyledBackground, True)
        block.setStyleSheet(
            f"""
            QFrame#pickActionBlock {{
                background-color: {tint(Theme.PRIMARY, 0.09)};
                border: 1px solid {tint(Theme.PRIMARY, 0.26)};
                border-radius: 10px;
            }}
            """
        )
        flow = FlowLayout(h_spacing=8, v_spacing=6)
        flow.setContentsMargins(10, 8, 10, 8)
        block.setLayout(flow)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        block.setSizePolicy(policy)
        flow.addWidget(filter_label("Подбор:"))

        self.add_btn = make_button(
            "Добавить в подбор",
            "primary",
            "fa5s.plus-circle",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=block,
            padding="0 10px",
        )
        self.add_btn.setToolTip(
            "Добавить выделенные задания в вариант "
            "(без выделения — текущее задание)"
        )
        self.add_btn.clicked.connect(self._add_selected_to_pick)
        flow.addWidget(self.add_btn)

        self.similar_btn = make_button(
            "Найти подобные",
            "soft",
            "fa5s.search-plus",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=block,
            padding="0 10px",
        )
        self.similar_btn.setToolTip(
            "Показать задания, у которых совпадают микронавыки с выделенным "
            "(похожие задания для отработки того же типа)"
        )
        self.similar_btn.clicked.connect(self._find_similar)
        flow.addWidget(self.similar_btn)

        self.show_all_btn = make_button(
            "Все задания",
            "secondary",
            "fa5s.sync-alt",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=block,
            padding="0 8px",
        )
        self.show_all_btn.setToolTip(
            "Сбросить поиск подобных и показать все задания по текущим фильтрам"
        )
        self.show_all_btn.clicked.connect(self._reset_similar)
        self.show_all_btn.setVisible(False)
        flow.addWidget(self.show_all_btn)
        return block

    def _build_pick_card(self) -> Card:
        card = Card(margins=(14, 12, 14, 12), spacing=8)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        title = QLabel("Отобранные задания")
        title.setProperty("role", "cardTitle")
        head.addWidget(title)
        head.addStretch()
        self.pick_badge = QLabel("0")
        self.pick_badge.setProperty("role", "pill")
        head.addWidget(self.pick_badge)
        card.body.addLayout(head)

        self.pick_table = make_table(
            ["№", "Файл", "Ответ", "Ур.", ""], parent=self
        )
        self.pick_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.pick_table.setShowGrid(False)
        self.pick_table.verticalHeader().setVisible(False)
        header = self.pick_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Interactive)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.setSectionResizeMode(4, QHeaderView.Fixed)
        self.pick_table.setColumnWidth(0, 46)
        self.pick_table.setColumnWidth(2, 70)
        self.pick_table.setColumnWidth(3, 42)
        self.pick_table.setColumnWidth(4, 100)
        card.body.addWidget(self.pick_table, 1)

        self.empty_label = QLabel(
            "Пока ничего не подобрано.\n"
            "Выделите задания в банке слева и нажмите «Добавить в подбор» "
            "или дважды щёлкните по строке."
        )
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet(
            f"font-size: 13px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent; padding: 24px;"
        )
        card.body.addWidget(self.empty_label, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(6)
        self.clear_btn = make_button(
            "Очистить",
            "ghost",
            "fa5s.broom",
            height=Theme.CONTROL_HEIGHT_SM,
            parent=self,
            padding="0 8px",
        )
        self.clear_btn.setToolTip("Убрать все задания из подбора")
        self.clear_btn.clicked.connect(self._clear_pick)
        bottom.addWidget(self.clear_btn)
        bottom.addStretch(1)
        card.body.addLayout(bottom)
        return card

    def _build_preview_column(self) -> Card:
        """Колонка просмотра: изображение задания и таблица микронавыков."""
        card = Card(margins=(12, 10, 12, 10), spacing=8)
        card.setMinimumHeight(300)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        title = QLabel("Просмотр задания")
        title.setProperty("role", "cardTitle")
        head.addWidget(title)
        head.addStretch()
        self.preview_num_badge = QLabel("—")
        self.preview_num_badge.setProperty("role", "pill")
        self.preview_num_badge.setToolTip("Номер задания")
        head.addWidget(self.preview_num_badge)
        card.body.addLayout(head)

        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(12)

        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(6)
        self.preview_label = ImagePreviewLabel(min_size=(220, 150))
        self.preview_label.clicked.connect(self._open_preview)
        self.preview_label.show_message(
            "Выберите задание в банке —\nздесь появится изображение"
        )
        left_col.addWidget(self.preview_label, 1)

        self.preview_name_label = QLabel("Задание не выбрано")
        self.preview_name_label.setWordWrap(True)
        self.preview_name_label.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Preferred
        )
        self.preview_name_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        left_col.addWidget(self.preview_name_label)

        properties = QHBoxLayout()
        properties.setContentsMargins(0, 0, 0, 0)
        properties.setSpacing(10)
        properties.addWidget(filter_label("Ответ"))
        self.preview_answer_label = QLabel("—")
        self.preview_answer_label.setProperty("role", "readonlyValue")
        self.preview_answer_label.setToolTip("Ответ задания")
        properties.addWidget(self.preview_answer_label)
        properties.addWidget(filter_label("Уровень"))
        self.preview_level_label = QLabel("—")
        self.preview_level_label.setProperty("role", "readonlyValue")
        self.preview_level_label.setToolTip("Уровень сложности задания")
        properties.addWidget(self.preview_level_label)
        properties.addWidget(filter_label("Статус"))
        self.preview_status_label = QLabel("—")
        self.preview_status_label.setProperty("role", "readonlyValue")
        self.preview_status_label.setToolTip(
            "Выключенные задания не попадают в новые варианты"
        )
        properties.addWidget(self.preview_status_label)
        properties.addStretch(1)
        left_col.addLayout(properties)
        body_row.addLayout(left_col, 5)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(6)
        skills_head = QHBoxLayout()
        skills_head.setContentsMargins(0, 0, 0, 0)
        skills_head.setSpacing(6)
        skills_title = QLabel("Микронавыки задания")
        skills_title.setProperty("role", "cardTitle")
        skills_head.addWidget(skills_title)
        skills_head.addStretch()
        self.preview_skills_badge = QLabel("0")
        self.preview_skills_badge.setProperty("role", "pill")
        self.preview_skills_badge.setToolTip(
            "Сколько микронавыков отмечено у задания"
        )
        skills_head.addWidget(self.preview_skills_badge)
        right_col.addLayout(skills_head)

        self.preview_skills_table = make_table(
            ["Микронавык", "Приоритет"], parent=self
        )
        self.preview_skills_table.setSelectionMode(
            QAbstractItemView.NoSelection
        )
        self.preview_skills_table.setEditTriggers(
            QAbstractItemView.NoEditTriggers
        )
        self.preview_skills_table.setShowGrid(False)
        self.preview_skills_table.setWordWrap(True)
        self.preview_skills_table.verticalHeader().setVisible(False)
        self.preview_skills_table.verticalHeader().setDefaultSectionSize(30)
        skills_header = self.preview_skills_table.horizontalHeader()
        skills_header.setSectionResizeMode(0, QHeaderView.Stretch)
        skills_header.setSectionResizeMode(1, QHeaderView.Fixed)
        self.preview_skills_table.setColumnWidth(1, 90)
        right_col.addWidget(self.preview_skills_table, 1)

        self.preview_skills_empty = QLabel(
            "У задания не отмечены микронавыки"
        )
        self.preview_skills_empty.setAlignment(Qt.AlignCenter)
        self.preview_skills_empty.setWordWrap(True)
        self.preview_skills_empty.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent; padding: 12px;"
        )
        self.preview_skills_empty.setVisible(False)
        right_col.addWidget(self.preview_skills_empty, 1)
        body_row.addLayout(right_col, 2)

        card.body.addLayout(body_row, 1)

        self._preview_path = ""
        return card

    # ------------------------------------------------------------ preview
    def _open_preview(self) -> None:
        if not self._preview_path or not os.path.exists(self._preview_path):
            return
        ImageViewerDialog(
            self._preview_path,
            f"Задание — {os.path.basename(self._preview_path)}",
            self,
        ).exec()

    def _current_preview_task(self) -> dict | None:
        table = getattr(self, "bank_table", None)
        if table is None:
            return None
        row = table.currentRow()
        if 0 <= row < len(self.tasks):
            return self.tasks[row]
        rows = self._selected_rows()
        if rows and 0 <= rows[0] < len(self.tasks):
            return self.tasks[rows[0]]
        return None

    def _sync_preview(self) -> None:
        """Показывает изображение и микронавыки текущего задания банка."""
        if not hasattr(self, "preview_label"):
            return
        task = self._current_preview_task()
        if task is None:
            self._preview_path = ""
            self.preview_label.show_message(
                "Выберите задание в банке —\nздесь появится изображение"
            )
            self.preview_name_label.setText("Задание не выбрано")
            self.preview_name_label.setToolTip("")
            self.preview_num_badge.setText("—")
            self.preview_answer_label.setText("—")
            self.preview_level_label.setText("—")
            self.preview_status_label.setText("—")
            self._fill_preview_skills("")
            return

        path = task.get("image_path", "")
        full_path = (
            TaskStorage(_state.filepath).resolve_abs(path)
            if _state.filepath and path
            else ""
        ) or ""
        if full_path and os.path.exists(full_path):
            pix = QPixmap(full_path)
            if not pix.isNull():
                self._preview_path = full_path
                self.preview_name_label.setText(
                    task.get("filename", "") or os.path.basename(full_path)
                )
                self.preview_name_label.setToolTip(full_path)
                self.preview_label.set_source(pix)
            else:
                self._preview_path = ""
                self.preview_name_label.setText(
                    task.get("filename", "") or os.path.basename(full_path)
                )
                self.preview_name_label.setToolTip(full_path)
                self.preview_label.show_message(
                    f"Не удалось загрузить:\n{full_path}"
                )
        else:
            self._preview_path = ""
            self.preview_name_label.setText(
                task.get("filename", "") or "Файл не найден"
            )
            self.preview_name_label.setToolTip(full_path)
            self.preview_label.show_message(
                f"Файл не найден:\n{full_path or path}"
            )

        num = path.split("/")[0] if "/" in path else "?"
        self.preview_num_badge.setText(f"№ {num}")
        self.preview_num_badge.setToolTip(f"Номер задания: {num}")
        self.preview_answer_label.setText(str(task.get("answer", "—")) or "—")
        self.preview_level_label.setText(str(task.get("level", 0)))
        active = bool(task.get("active", 1))
        self.preview_status_label.setText(
            "активно" if active else "выключено"
        )
        self.preview_status_label.setStyleSheet(
            f"font-size: 12px; background: transparent;"
            f"color: {Theme.PRIMARY if active else Theme.TEXT_TERTIARY};"
        )
        self._fill_preview_skills(path)

    def _fill_preview_skills(self, path: str) -> None:
        """Заполняет таблицу микронавыков задания с приоритетами."""
        table = self.preview_skills_table
        table.setRowCount(0)
        rows: list[tuple[str, str, float]] = []
        if path and _state.filepath:
            try:
                rows = list(
                    list_task_skills(_state.filepath, path)
                )
            except Exception:  # noqa: BLE001 — база занята или недоступна
                rows = []
        rows = [(sid, name, float(weight)) for sid, name, weight in rows]
        rows.sort(key=lambda row: (-row[2], row[1].lower()))

        for skill_id, name, weight in rows:
            row = table.rowCount()
            table.insertRow(row)
            name_cell = QTableWidgetItem(name)
            name_cell.setData(Qt.UserRole, skill_id)
            name_cell.setToolTip(f"{name} (ID {skill_id})")
            priority = _priority_from_weight(weight)
            priority_cell = QTableWidgetItem(priority.capitalize())
            priority_cell.setTextAlignment(Qt.AlignCenter)
            priority_cell.setToolTip(
                f"Приоритет микронавыка: {priority} ({weight:g})"
            )
            table.setItem(row, 0, name_cell)
            table.setItem(row, 1, priority_cell)

        has_any = bool(rows)
        table.setVisible(has_any)
        self.preview_skills_empty.setVisible(not has_any)
        if has_any:
            table.resizeRowsToContents()
        self.preview_skills_badge.setText(str(len(rows)))
        self.preview_skills_badge.setToolTip(
            f"Отмечено микронавыков: {len(rows)}"
        )

    # ------------------------------------------------------------ filters
    def _set_task_filter(self, value: str) -> None:
        self._task_filter = value
        for key, button in self.filter_btns.items():
            restyle_button(button, "soft" if key == value else "secondary")
        self._apply_filters()

    def _on_skill_filter_changed(self, _idx) -> None:
        self._skill_filter_id = self.skill_combo.currentData()
        self._apply_filters()

    def _on_sort_changed(self, _idx) -> None:
        self.sort_mode = self.sort_combo.currentData() or "date_desc"
        self._sync_level_sort_button()
        self._apply_filters()

    def _toggle_level_sort(self) -> None:
        mode = "level_asc" if self.sort_mode == "level_desc" else "level_desc"
        index = self.sort_combo.findData(mode)
        if index >= 0:
            self.sort_combo.setCurrentIndex(index)

    def _sync_level_sort_button(self) -> None:
        if not hasattr(self, "level_sort_btn"):
            return
        is_level = self.sort_mode in ("level_desc", "level_asc")
        restyle_button(
            self.level_sort_btn, "soft" if is_level else "secondary"
        )
        if self.sort_mode == "level_asc":
            self.level_sort_btn.setText("По уровню ↑")
        elif self.sort_mode == "level_desc":
            self.level_sort_btn.setText("По уровню ↓")
        else:
            self.level_sort_btn.setText("По уровню")

    def _toggle_show_inactive(self) -> None:
        self._show_inactive = not self._show_inactive
        restyle_button(
            self.inactive_btn,
            "soft" if self._show_inactive else "secondary",
        )
        self.inactive_btn.setText(
            "Скрыть" if self._show_inactive else "Неактивные"
        )
        self._apply_filters()

    def _apply_filters_now(self) -> None:
        self._filters_timer.stop()
        self._apply_filters()

    # ------------------------------------------------------------ filtering
    def _selected_rows(self) -> list[int]:
        table = getattr(self, "bank_table", None)
        if table is None:
            return []
        return sorted(
            {
                index.row()
                for index in table.selectionModel().selectedRows()
            }
        )

    def _selected_tasks(self) -> list[dict]:
        return [
            self.tasks[row]
            for row in self._selected_rows()
            if 0 <= row < len(self.tasks)
        ]

    def _apply_filters(self) -> None:
        if not hasattr(self, "bank_table"):
            return
        selected_paths = {
            self.tasks[row].get("image_path", "")
            for row in self._selected_rows()
            if 0 <= row < len(self.tasks)
        }
        current_row = self.bank_table.currentRow()
        current_path = ""
        if 0 <= current_row < len(self.tasks):
            current_path = self.tasks[current_row].get("image_path", "")

        filtered = list(self.all_tasks)
        if self._task_filter != "Все":
            prefix = self._task_filter + "/"
            filtered = [
                t
                for t in filtered
                if t.get("image_path", "").startswith(prefix)
            ]
        if not self._show_inactive:
            filtered = [t for t in filtered if t.get("active", 1)]
        if self._skill_filter_id is not None:
            filtered = [
                t
                for t in filtered
                if self._skill_filter_id
                in self._task_skill_map.get(t.get("image_path", ""), ())
            ]
        if self._similar_active:
            filtered = [
                t
                for t in filtered
                if t.get("image_path", "") not in self._similar_sources
                and (
                    set(self._task_skill_map.get(t.get("image_path", ""), ()))
                    & self._similar_skills
                )
            ]
        query = self.search_input.text().strip().lower()
        if query:
            filtered = [
                t
                for t in filtered
                if query in t.get("filename", "").lower()
                or query in t.get("image_path", "").lower()
                or query in str(t.get("answer", "")).lower()
            ]

        if self.sort_mode == "date_desc":
            filtered.sort(
                key=lambda t: (t.get("mtime", 0.0), t.get("id", 0)),
                reverse=True,
            )
        elif self.sort_mode == "date_asc":
            filtered.sort(
                key=lambda t: (
                    t.get("mtime", 0.0)
                    if t.get("mtime", 0.0) > 0
                    else float("inf"),
                    t.get("id", 0),
                )
            )
        elif self.sort_mode == "task_num":
            filtered.sort(
                key=lambda t: (
                    t.get("task_num_int", 999),
                    -t.get("mtime", 0.0),
                )
            )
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
        if self._similar_active:
            # Больше совпавших микронавыков — выше; остальное сохраняет
            # выбранную сортировку (сортировка устойчивая).
            filtered.sort(
                key=lambda t: -len(
                    set(self._task_skill_map.get(t.get("image_path", ""), ()))
                    & self._similar_skills
                )
            )

        self.tasks = filtered
        self._fill_bank_table()

        # Восстановление выделения после перестроения.
        rows = [
            row
            for row, task in enumerate(self.tasks)
            if task.get("image_path", "") in selected_paths
        ]
        if rows:
            self._restore_bank_selection(rows)
        elif current_path:
            for row, task in enumerate(self.tasks):
                if task.get("image_path", "") == current_path:
                    self.bank_table.setCurrentCell(row, 0)
                    break
        self._update_count_badge()
        self._update_similar_ui()
        self._update_selection_state()

    def _fill_bank_table(self) -> None:
        table = self.bank_table
        table.blockSignals(True)
        table.setRowCount(len(self.tasks))
        inactive_color = QColor(Theme.TEXT_TERTIARY)
        for row, task in enumerate(self.tasks):
            path = task.get("image_path", "")
            num = path.split("/")[0] if "/" in path else "?"
            filename = task.get("filename", "") or (
                os.path.basename(path) if path else "?"
            )
            is_active = bool(task.get("active", 1))
            skill_ids = sorted(self._task_skill_map.get(path, ()))
            skill_names = [
                self._skill_names.get(sid, f"ID {sid}") for sid in skill_ids
            ]
            tip = f"№{num} · {filename}"
            if not is_active:
                tip += "\nВыключено: в новых вариантах не появляется"
            if not task.get("file_exists", True):
                tip += "\nФайл не найден на диске"
            if skill_names:
                tip += "\nМикронавыки: " + ", ".join(skill_names)
            values = (
                num,
                filename,
                str(task.get("answer", "—")) or "—",
                str(task.get("level", 0)),
                ", ".join(skill_names) if skill_names else "—",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.UserRole, path)
                if column in (0, 3):
                    cell.setTextAlignment(Qt.AlignCenter)
                if column == 0:
                    cell.setToolTip(tip)
                elif column == 4:
                    cell.setToolTip(
                        "\n".join(skill_names) if skill_names else tip
                    )
                else:
                    cell.setToolTip(tip)
                if not is_active:
                    cell.setForeground(inactive_color)
                if column == 1 and not task.get("file_exists", True):
                    cell.setForeground(QColor(Theme.DANGER))
                table.setItem(row, column, cell)
        table.blockSignals(False)

    def _restore_bank_selection(self, rows: list[int]) -> None:
        table = self.bank_table
        model = table.model()
        selection = QItemSelection()
        for row in rows:
            if 0 <= row < table.rowCount():
                selection.select(
                    model.index(row, 0),
                    model.index(row, table.columnCount() - 1),
                )
        selection_model = table.selectionModel()
        selection_model.blockSignals(True)
        selection_model.select(
            selection,
            QItemSelectionModel.ClearAndSelect
            | QItemSelectionModel.Rows,
        )
        if rows:
            selection_model.setCurrentIndex(
                model.index(rows[0], 0), QItemSelectionModel.NoUpdate
            )
        selection_model.blockSignals(False)

    def _update_count_badge(self) -> None:
        shown = len(self.tasks)
        total = len(self.all_tasks)
        self.bank_count_badge.setText(
            f"Найдено: {shown}"
            if shown == total
            else f"Найдено: {shown} из {total}"
        )
        self.bank_count_badge.setToolTip(
            f"Показано заданий: {shown} из {total}"
        )

    def _update_selection_state(self) -> None:
        rows = self._selected_rows()
        has_selection = bool(rows)
        self.selection_badge.setText(f"Выбрано: {len(rows)}")
        self.selection_badge.setVisible(has_selection)
        self.add_btn.setEnabled(bool(self.tasks))
        self.similar_btn.setEnabled(has_selection)
        self.select_all_btn.setEnabled(bool(self.tasks))
        self._sync_preview()

    def _update_similar_ui(self) -> None:
        self.show_all_btn.setVisible(self._similar_active)
        self.similar_banner.setVisible(self._similar_active)
        if not self._similar_active:
            return
        names = [
            self._skill_names.get(skill_id, f"ID {skill_id}")
            for skill_id in sorted(self._similar_skills)
        ]
        self.similar_banner.setText(
            f"Похожие по микронавыкам: {len(names)} · "
            f"найдено {len(self.tasks)} — выделены, нажмите «Добавить в подбор»"
        )
        self.similar_banner.setToolTip(
            "Совпадающие микронавыки:\n" + "\n".join(names)
        )

    # --------------------------------------------------------------- similar
    def _find_similar(self) -> None:
        selected = self._selected_tasks()
        if not selected:
            self._show_toast(
                "Выделите задание, для которого ищем подобные", error=True
            )
            return
        selected_paths = {
            task.get("image_path", "")
            for task in selected
            if task.get("image_path")
        }
        skills: set = set()
        for path in selected_paths:
            skills.update(self._task_skill_map.get(path, ()))
        if not skills:
            self._show_toast(
                "У выделенного задания не заданы микронавыки", error=True
            )
            return
        self._similar_active = True
        self._similar_skills = skills
        self._similar_sources = selected_paths
        self._apply_filters()
        found = len(self.tasks)
        if found == 0:
            self._show_toast("Похожих заданий не найдено", error=True)
            return
        self.bank_table.selectAll()
        self._show_toast(
            f"Найдено похожих: {found} — они выделены, нажмите "
            "«Добавить в подбор»"
        )

    def _reset_similar(self) -> None:
        if not self._similar_active:
            return
        self._similar_active = False
        self._similar_skills = set()
        self._similar_sources = set()
        self._apply_filters()
        self._show_toast("Показаны все задания по текущим фильтрам")

    # ------------------------------------------------------------------ pick
    def _refresh_pick_view(self) -> None:
        # Убираем задания, пропавшие из банка, и держим лимит варианта.
        limit = self._pick_limit()
        cleaned: list[str] = []
        seen: set[str] = set()
        for path in self.picked_paths:
            if path in self._all_by_path and path not in seen:
                cleaned.append(path)
                seen.add(path)
        self.picked_paths = cleaned[:limit]

        table = self.pick_table
        table.setRowCount(0)
        table.setRowCount(len(self.picked_paths))
        for row, path in enumerate(self.picked_paths):
            task = self._all_by_path[path]
            num = path.split("/")[0] if "/" in path else "?"
            filename = task.get("filename", "") or os.path.basename(path)
            skill_names = [
                self._skill_names.get(sid, f"ID {sid}")
                for sid in sorted(self._task_skill_map.get(path, ()))
            ]
            tip = f"№{num} · {filename}"
            if task.get("answer", "") != "":
                tip += f"\nОтвет: {task.get('answer')}"
            tip += f"\nУровень: {task.get('level', 0)}"
            if skill_names:
                tip += "\nМикронавыки: " + ", ".join(skill_names)

            num_cell = QTableWidgetItem(num)
            num_cell.setData(Qt.UserRole, path)
            num_cell.setTextAlignment(Qt.AlignCenter)
            name_cell = QTableWidgetItem(filename)
            name_cell.setToolTip(tip)
            answer_cell = QTableWidgetItem(
                str(task.get("answer", "—")) or "—"
            )
            answer_cell.setTextAlignment(Qt.AlignCenter)
            level_cell = QTableWidgetItem(str(task.get("level", 0)))
            level_cell.setTextAlignment(Qt.AlignCenter)
            for column, cell in enumerate(
                (num_cell, name_cell, answer_cell, level_cell)
            ):
                cell.setFlags(Qt.ItemIsEnabled)
                cell.setToolTip(tip)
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
                lambda checked=False, p=path: self._remove_from_pick(p)
            )
            holder_layout.addWidget(remove_btn)
            table.setCellWidget(row, 4, holder)
            table.setRowHeight(row, 38)

        has_any = bool(self.picked_paths)
        table.setVisible(has_any)
        self.empty_label.setVisible(not has_any)
        self.pick_badge.setText(f"{len(self.picked_paths)}/{limit}")
        self.pick_badge.setToolTip(
            f"Отобрано заданий: {len(self.picked_paths)} из {limit} "
            "(не больше, чем заданий в варианте)"
        )
        self.header_badge.setText(
            f"В подборе: {len(self.picked_paths)}/{limit}"
        )
        self.header_badge.setToolTip(
            f"Отобрано заданий: {len(self.picked_paths)} из {limit}"
        )
        self.clear_btn.setEnabled(has_any)
        self.form_btn.setEnabled(has_any)

    def _on_bank_double_clicked(self, item) -> None:
        if item is None:
            return
        row = item.row()
        if 0 <= row < len(self.tasks):
            self._add_paths_to_pick([self.tasks[row].get("image_path", "")])

    def _add_selected_to_pick(self) -> None:
        tasks = self._selected_tasks()
        if not tasks and 0 <= self.bank_table.currentRow() < len(self.tasks):
            tasks = [self.tasks[self.bank_table.currentRow()]]
        if not tasks:
            self._show_toast("Выделите задания в списке", error=True)
            return
        self._add_paths_to_pick([t.get("image_path", "") for t in tasks])

    def _add_paths_to_pick(self, paths: list[str]) -> None:
        limit = self._pick_limit()
        existing = set(self.picked_paths)
        added = 0
        duplicates = 0
        overflow = False
        for path in paths:
            if not path or path not in self._all_by_path:
                continue
            if path in existing:
                duplicates += 1
                continue
            if len(self.picked_paths) >= limit:
                overflow = True
                break
            self.picked_paths.append(path)
            existing.add(path)
            added += 1
        self._refresh_pick_view()
        if overflow:
            self._show_toast(
                f"В варианте не больше {limit} заданий — остальные не добавлены",
                error=True,
            )
        elif added:
            self._show_toast(
                f"В подбор добавлено: {added} "
                f"(всего {len(self.picked_paths)})"
            )
        elif duplicates:
            self._show_toast("Эти задания уже в подборе")

    def _remove_from_pick(self, path: str) -> None:
        if not path:
            return
        before = len(self.picked_paths)
        self.picked_paths = [p for p in self.picked_paths if p != path]
        if len(self.picked_paths) == before:
            return
        self._refresh_pick_view()

    def _clear_pick(self) -> None:
        if not self.picked_paths:
            return
        self.picked_paths = []
        self._refresh_pick_view()
        self._show_toast("Подбор очищен")

    # ------------------------------------------------------------------ save
    def _form_variant(self) -> None:
        if not self.picked_paths:
            self._show_toast("Сначала добавьте задания в подбор", error=True)
            return
        tasks: list[dict] = []
        for path in self.picked_paths:
            task = self._all_by_path.get(path)
            if task is None:
                continue
            item = dict(task)
            item["skill_names"] = [
                self._skill_names.get(sid, f"ID {sid}")
                for sid in sorted(self._task_skill_map.get(path, ()))
            ]
            tasks.append(item)
        if not tasks:
            self._show_toast("Отобранные задания не найдены в базе", error=True)
            return
        numbers = sorted(
            {p.split("/")[0] for p in self.picked_paths if "/" in p}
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

    # ----------------------------------------------------------------- toast
    def _hide_toast(self) -> None:
        if hasattr(self, "toast"):
            self.toast.hide()

    def _show_toast(self, text: str, error: bool = False) -> None:
        self.toast.setText(text)
        self.toast.setProperty("error", bool(error))
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.setVisible(True)
        self._toast_timer.start()
