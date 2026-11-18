import datetime
import os
import shutil

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QApplication, QMessageBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QSplitter, QSpinBox, QComboBox, QFormLayout, QTextEdit, QTabWidget,
    QLineEdit, QCheckBox,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QColor

from app import _state
from app.core import ref_cache
from app.core.action_log import log_action
from app.core.app_paths import read_set_txt
from app.core.db_pool import DEFAULT_TIMEOUT, get_connection
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import (
    delete_tasks_without_files,
    format_tasks_text,
    get_task_file_mtime,
    list_tasks,
    replace_tasks_from_text,
    scan_task_files,
    set_task_active,
    upsert_task,
)
from app.ui_qt.design.widgets import remove_window_close_button
from app.ui_qt.theme import Theme
from app.ui_qt.bridge import app_bridge
from app.editors.task_dialogs_qt import show_add_task_dialog, show_error_management_dialog


class _TitleBar(QFrame):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setStyleSheet(f"background-color: {Theme.PRIMARY};")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 0)
        title = QLabel(text)
        title.setStyleSheet(
            f"color: white; font-size: 18px; font-weight: bold; "
            f"font-family: {Theme.FONT_FAMILY}; background: transparent;"
        )
        layout.addWidget(title)
        layout.addStretch()


class TasksEditorQt(QMainWindow):
    """Редактор заданий: текст, изображения, уровни, навыки, каскадный пересчёт."""

    #: Заголовок и ширина колонки (None — колонка тянется на остаток).
    TASK_COLUMNS = (
        ("№", 42),
        ("Файл", None),
        ("Ответ", 84),
        ("Ур.", 38),
        ("Дата", 112),
        ("Активно", 72),
    )
    #: Столбец с галочкой участия задания в тестах (последний по списку).
    ACTIVE_COLUMN = len(TASK_COLUMNS) - 1

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Редактор заданий")
        remove_window_close_button(self)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        screen = QApplication.primaryScreen().geometry()
        self.setMinimumSize(int(screen.width() * 0.92), int(screen.height() * 0.88))
        self.showMaximized()

        self.all_tasks = []
        self.tasks = []
        self.task_filter = None
        self.sort_mode = "date_desc"
        self.current_idx = -1
        self.db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        # Текст редактора пригоден к сохранению только после успешного чтения
        # списка заданий: иначе «Сохранить» записала бы пустую таблицу.
        self._text_ready = True

        self._build_ui()
        self._load_tasks()
        self._refresh_text()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = _TitleBar("Редактор заданий")
        layout.addWidget(header)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet(f"QSplitter::handle {{ background-color: {Theme.DIVIDER}; width: 2px; }}")

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 12, 6, 12)
        left_layout.setSpacing(6)

        left_header_layout = QHBoxLayout()
        title_label = QLabel("Список заданий")
        title_label.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        left_header_layout.addWidget(title_label)
        left_header_layout.addStretch()

        self.count_badge = QLabel("0")
        self.count_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.BG_CARD}; color: {Theme.TEXT_TERTIARY};
                border: 1px solid {Theme.BORDER}; border-radius: 9px;
                padding: 1px 7px; font-size: 11px; font-weight: bold;
            }}
        """)
        left_header_layout.addWidget(self.count_badge)
        left_layout.addLayout(left_header_layout)

        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(2)
        self.filter_btns = {}
        for num in ["Все"] + [str(i) for i in current_profile().task_numbers()]:
            btn = QPushButton(num)
            btn.setFixedHeight(24)
            btn.setCursor(Qt.PointingHandCursor)
            active = (num == "Все")
            btn.setStyleSheet(self._filter_btn_style(active))
            btn.clicked.connect(lambda checked, v=num: self._set_filter(v))
            filter_layout.addWidget(btn)
            self.filter_btns[num] = btn
        left_layout.addLayout(filter_layout)

        tools_layout = QVBoxLayout()
        tools_layout.setSpacing(4)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Поиск по имени файла, ответу...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                border-radius: 6px; padding: 4px 8px; font-size: 12px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
        """)
        self.search_input.textChanged.connect(self._on_search_changed)
        tools_layout.addWidget(self.search_input)

        self.only_active_check = QCheckBox("Показывать только активные")
        self.only_active_check.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_SECONDARY};"
        )
        self.only_active_check.setToolTip(
            "Выключенные задания остаются в базе и в истории, "
            "но не попадают ни в один новый вариант."
        )
        self.only_active_check.toggled.connect(
            lambda _checked: self._apply_filter_and_sort(preserve_selection=True)
        )
        tools_layout.addWidget(self.only_active_check)

        sort_row = QHBoxLayout()
        sort_row.setSpacing(6)
        sort_lbl = QLabel("Сортировка:")
        sort_lbl.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        sort_row.addWidget(sort_lbl)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("📅 По дате (сначала новые)", "date_desc")
        self.sort_combo.addItem("📅 По дате (сначала старые)", "date_asc")
        self.sort_combo.addItem("🔢 По номеру задания", "task_num")
        self.sort_combo.addItem("🔤 По имени файла", "name")
        self.sort_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                border-radius: 6px; padding: 3px 8px; font-size: 11px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QComboBox:hover {{ border-color: {Theme.PRIMARY}; }}
        """)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        sort_row.addWidget(self.sort_combo, 1)
        tools_layout.addLayout(sort_row)

        left_layout.addLayout(tools_layout)

        self.task_table = QTableWidget(0, len(self.TASK_COLUMNS))
        self.task_table.setHorizontalHeaderLabels(
            [title for title, _width in self.TASK_COLUMNS]
        )
        self.task_table.verticalHeader().setVisible(False)
        self.task_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.task_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.task_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.task_table.setAlternatingRowColors(False)
        self.task_table.setShowGrid(False)
        self.task_table.setWordWrap(False)
        self.task_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {Theme.BG_BASE}; border: 1px solid {Theme.BORDER};
                border-radius: 6px; outline: none;
                color: {Theme.TEXT_PRIMARY}; gridline-color: {Theme.DIVIDER};
            }}
            QTableWidget::item {{ padding: 2px 6px; }}
            QTableWidget::item:selected {{
                background-color: {Theme.PRIMARY}; color: white;
            }}
            QTableWidget::indicator {{
                width: 15px; height: 15px; border-radius: 4px;
                border: 1px solid #94A3B8; background: #FFFFFF;
            }}
            QTableWidget::indicator:checked {{
                background: {Theme.PRIMARY}; border-color: {Theme.PRIMARY};
            }}
            QHeaderView::section {{
                background-color: {Theme.BG_PANEL}; color: {Theme.TEXT_SECONDARY};
                border: none; border-bottom: 1px solid {Theme.BORDER};
                padding: 4px 6px; font-size: 11px; font-weight: bold;
            }}
        """)
        header = self.task_table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for column, (_title, width) in enumerate(self.TASK_COLUMNS):
            if width is None:
                continue
            header.setSectionResizeMode(column, QHeaderView.Interactive)
            self.task_table.setColumnWidth(column, width)
        self.task_table.itemSelectionChanged.connect(self._on_task_selected)
        self.task_table.itemChanged.connect(self._on_task_item_changed)
        # Правой кнопкой — массовое включение/выключение выбранных строк.
        self.task_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.task_table.customContextMenuRequested.connect(self._show_task_menu)
        left_layout.addWidget(self.task_table, 1)

        splitter.addWidget(left)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background: transparent; }}
            QTabBar::tab {{
                background: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                padding: 8px 20px; font-size: 13px; font-weight: bold;
                border-top-left-radius: 6px; border-top-right-radius: 6px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{ background: {Theme.PRIMARY}; color: white; border-color: {Theme.PRIMARY}; }}
        """)

        self._build_text_tab()
        self._build_image_tab()
        self._build_top_bar()
        # По умолчанию открываем просмотр задания, а не текстовый редактор.
        self.tabs.setCurrentIndex(self._image_tab_index)

        # Правая колонка: планка кнопок над табами «Текст / Просмотр».
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 6, 0, 0)
        right_layout.setSpacing(4)
        right_layout.addWidget(self.top_bar)
        right_layout.addWidget(self.tabs, 1)
        splitter.addWidget(right)
        # Список заданий — таблица на шесть колонок: левой панели нужно
        # больше места, чем старому списку. Размер применяем после первого
        # прохода раскладки, иначе Qt пересчитывает его по sizeHint табов.
        left.setMinimumWidth(430)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        self.splitter = splitter
        QTimer.singleShot(0, lambda: splitter.setSizes([620, 780]))

        layout.addWidget(splitter, 1)

        self.toast = QLabel("")
        self.toast.setAlignment(Qt.AlignCenter)
        self.toast.setFixedHeight(36)
        self.toast.setVisible(False)
        layout.addWidget(self.toast)

    def _build_text_tab(self):
        text_tab = QWidget()
        text_layout = QVBoxLayout(text_tab)
        text_layout.setContentsMargins(12, 12, 12, 12)
        text_layout.setSpacing(8)

        self.text_edit = QTextEdit()
        self.text_edit.setStyleSheet(f"""
            QTextEdit {{
                background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                border-radius: 6px; padding: 12px; font-family: Consolas; font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)
        text_layout.addWidget(self.text_edit, 1)
        self.tabs.addTab(text_tab, "📄 Текст")

    def _build_top_bar(self):
        """Планка кнопок редактора над табами «Текст / Просмотр»."""
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(6)

        save_text_btn = self._make_btn("💾 Сохранить изменения", accent=True, compact=True)
        save_text_btn.clicked.connect(self._save_text_changes)
        row.addWidget(save_text_btn)
        self.save_text_btn = save_text_btn

        add_task_btn = self._make_btn("➕ Добавить задачу", compact=True)
        add_task_btn.clicked.connect(self._add_task_dialog)
        row.addWidget(add_task_btn)

        errors_btn = self._make_btn("⚠ Управление ошибками", compact=True)
        errors_btn.clicked.connect(self._open_errors_window)
        row.addWidget(errors_btn)

        refresh_btn = self._make_btn("🔄 Обновить", compact=True)
        refresh_btn.clicked.connect(self._refresh_text)
        row.addWidget(refresh_btn)

        self.cleanup_btn = self._make_btn("🧹 Удалить без файлов", compact=True)
        self.cleanup_btn.clicked.connect(self._delete_tasks_without_files)
        row.addWidget(self.cleanup_btn)

        row.addStretch()

        close_btn = self._make_btn("✕ Закрыть", danger=True, compact=True)
        close_btn.clicked.connect(self.close)
        row.addWidget(close_btn)

        self.top_bar = bar

    def _build_image_tab(self):
        image_tab = QWidget()
        image_layout = QVBoxLayout(image_tab)
        image_layout.setContentsMargins(12, 12, 12, 12)
        image_layout.setSpacing(12)

        image_card = QFrame()
        image_card.setStyleSheet(f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER}; border-radius: 8px;")
        card_layout = QVBoxLayout(image_card)
        self.image_label = QLabel("Выберите задание из списка")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumHeight(250)
        self.image_label.setStyleSheet(f"color: {Theme.TEXT_MUTED}; font-size: 14px;")
        card_layout.addWidget(self.image_label)
        image_layout.addWidget(image_card, 2)

        info_card = QFrame()
        info_card.setStyleSheet(f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER}; border-radius: 8px;")
        info_layout = QVBoxLayout(info_card)
        info_layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.date_label = QLabel("—")
        self.date_label.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_PRIMARY}; padding: 6px; background-color: {Theme.BG_CARD}; border-radius: 4px;")
        form.addRow("Дата изменения:", self.date_label)

        self.answer_label = QLabel("—")
        self.answer_label.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_PRIMARY}; padding: 6px; background-color: {Theme.BG_CARD}; border-radius: 4px;")
        form.addRow("Ответ:", self.answer_label)

        self.level_spin = QSpinBox()
        self.level_spin.setRange(0, 3)
        self.level_spin.setStyleSheet(self._input_style())
        form.addRow("Уровень (текущий):", self.level_spin)

        self.ref_level_spin = QSpinBox()
        self.ref_level_spin.setRange(0, 3)
        self.ref_level_spin.setStyleSheet(self._input_style())
        form.addRow("Уровень (эталонный):", self.ref_level_spin)

        save_level_btn = QPushButton("💾 Сохранить уровень")
        save_level_btn.setCursor(Qt.PointingHandCursor)
        save_level_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY}; color: white; border: none;
                border-radius: 6px; padding: 8px 20px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {Theme.PRIMARY_HOVER}; }}
        """)
        save_level_btn.clicked.connect(self._save_level)
        form.addRow("", save_level_btn)

        info_layout.addLayout(form)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {Theme.DIVIDER};")
        info_layout.addWidget(sep)

        info_layout.addWidget(QLabel("Переместить задание в другой номер:"))

        move_row = QHBoxLayout()
        move_row.setSpacing(6)
        self.new_task_num = QComboBox()
        self.new_task_num.addItems(
            [str(i) for i in current_profile().task_numbers()]
        )
        self.new_task_num.setStyleSheet(self._input_style())
        move_row.addWidget(self.new_task_num)

        move_btn = QPushButton("📦 Переместить")
        move_btn.setCursor(Qt.PointingHandCursor)
        move_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.WARNING}; color: white; border: none;
                border-radius: 6px; padding: 8px 20px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: #D97706; }}
        """)
        move_btn.clicked.connect(self._move_task)
        move_row.addWidget(move_btn)
        info_layout.addLayout(move_row)

        image_layout.addWidget(info_card, 1)
        self._image_tab_index = self.tabs.addTab(image_tab, "🖼 Просмотр")

    def _make_btn(self, text, accent=False, danger=False, compact=False):
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        padding = "6px 10px" if compact else "10px 20px"
        font_size = "12px" if compact else "13px"
        if accent:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Theme.PRIMARY}; color: white; border: none;
                    border-radius: 6px; padding: {padding}; font-size: {font_size}; font-weight: bold;
                }}
                QPushButton:hover {{ background-color: {Theme.PRIMARY_HOVER}; }}
            """)
        elif danger:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Theme.DANGER}; color: white; border: none;
                    border-radius: 6px; padding: {padding}; font-size: {font_size}; font-weight: bold;
                }}
                QPushButton:hover {{ background-color: #BE123C; }}
            """)
        else:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Theme.BG_PANEL}; color: {Theme.TEXT_PRIMARY};
                    border: 1px solid {Theme.BORDER}; border-radius: 6px;
                    padding: {padding}; font-size: {font_size};
                }}
                QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
                QPushButton:disabled {{
                    background-color: {Theme.BG_CARD}; color: {Theme.TEXT_TERTIARY};
                    border-color: {Theme.BORDER};
                }}
            """)
        return btn

    def _input_style(self):
        return f"""
            QSpinBox, QComboBox {{
                background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};
                border-radius: 6px; padding: 6px 10px; font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QSpinBox:hover, QComboBox:hover {{ border-color: {Theme.PRIMARY}; }}
        """

    def _filter_btn_style(self, active):
        if active:
            return f"""
                QPushButton {{
                    background-color: {Theme.PRIMARY}; color: white; border: none;
                    border-radius: 4px; padding: 2px 6px; font-size: 10px; font-weight: bold;
                }}
            """
        return f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL}; color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER}; border-radius: 4px;
                padding: 2px 6px; font-size: 10px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """

    def _show_toast(self, text, error=False):
        bg = Theme.DANGER if error else Theme.SUCCESS
        self.toast.setText(text)
        self.toast.setStyleSheet(f"""
            background-color: {bg}; color: white; border-radius: 6px;
            padding: 6px 20px; font-size: 13px; font-weight: bold;
        """)
        self.toast.setVisible(True)
        QTimer.singleShot(2500, lambda: self.toast.setVisible(False))

    def _on_search_changed(self, text):
        self._apply_filter_and_sort(preserve_selection=True)

    def _on_sort_changed(self, idx):
        self.sort_mode = self.sort_combo.currentData() or "date_desc"
        self._apply_filter_and_sort(preserve_selection=True)

    def _set_filter(self, value):
        for k, btn in self.filter_btns.items():
            btn.setStyleSheet(self._filter_btn_style(k == value))
        self.task_filter = None if value == "Все" else value
        self._apply_filter_and_sort(preserve_selection=False)

    def _load_tasks(self, selected_path=None):
        all_tasks = list_tasks(_state.filepath)
        task_files = scan_task_files(_state.filepath)
        task_numbers = TaskStorage(_state.filepath).discover_task_numbers()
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
        self._apply_filter_and_sort(selected_path=selected_path)

    def _update_cleanup_button(self):
        """Обновляет счётчик заданий, для которых нет файла."""
        if not hasattr(self, "cleanup_btn"):
            return
        missing_count = sum(
            1 for task in self.all_tasks if not task.get("file_exists", True)
        )
        if missing_count:
            self.cleanup_btn.setText(f"🧹 Удалить без файлов ({missing_count})")
            self.cleanup_btn.setToolTip(
                f"В базе есть задания без файлов: {missing_count}. Нажмите, чтобы удалить."
            )
            self.cleanup_btn.setEnabled(True)
        else:
            self.cleanup_btn.setText("🧹 Удалить без файлов")
            self.cleanup_btn.setToolTip("Заданий без файлов нет")
            self.cleanup_btn.setEnabled(False)

    def _apply_filter_and_sort(self, selected_path=None, preserve_selection=True):
        current_path = selected_path
        if not current_path and preserve_selection and 0 <= self.current_idx < len(self.tasks):
            current_path = self.tasks[self.current_idx].get("image_path")

        filtered = list(self.all_tasks)
        if self.task_filter:
            filtered = [t for t in filtered if t.get("image_path", "").startswith(self.task_filter + "/")]

        if self.only_active_check.isChecked():
            filtered = [t for t in filtered if t.get("active", 1)]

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

        self.tasks = filtered

        # Обновление счетчика
        if len(self.tasks) == len(self.all_tasks):
            self.count_badge.setText(str(len(self.tasks)))
        else:
            self.count_badge.setText(f"{len(self.tasks)} из {len(self.all_tasks)}")
        active_total = sum(1 for t in self.all_tasks if t.get("active", 1))
        self.count_badge.setToolTip(
            f"Активных заданий: {active_total} из {len(self.all_tasks)}"
        )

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
                date_text,
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setData(Qt.UserRole, t.get("id"))
                if column == 0:
                    cell.setTextAlignment(Qt.AlignCenter)
                if column in (3, 4):
                    cell.setTextAlignment(Qt.AlignCenter)
                if not is_active:
                    cell.setForeground(inactive_color)
                if not t.get("file_exists", True) and column == 4:
                    cell.setForeground(QColor("#DC2626"))
                table.setItem(row, column, cell)

            check = QTableWidgetItem()
            check.setFlags(
                Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable
            )
            check.setData(Qt.UserRole, t.get("id"))
            check.setCheckState(Qt.Checked if is_active else Qt.Unchecked)
            check.setToolTip(
                "Задание участвует в новых вариантах"
                if is_active
                else "Выключено: в новых вариантах не появляется"
            )
            table.setItem(row, self.ACTIVE_COLUMN, check)

            if current_path and path == current_path:
                select_row = row
        table.blockSignals(False)

        if select_row >= 0:
            table.setCurrentCell(select_row, 0)
        elif self.tasks:
            table.setCurrentCell(0, 0)
        else:
            self.current_idx = -1
            self.image_label.setText("Заданий не найдено")
            self.date_label.setText("—")
            self.answer_label.setText("—")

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
            QMessageBox.warning(
                self, "Не удалось сохранить", f"Флаг активности не записан: {exc}"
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
        """Контекстное меню: включить или выключить выбранные задания."""
        rows = self._selected_rows()
        if not rows:
            return
        menu = QMenu(self.task_table)
        plural = f" ({len(rows)})" if len(rows) > 1 else ""
        turn_on = menu.addAction(f"Включить в тестах{plural}")
        turn_off = menu.addAction(f"Выключить в тестах{plural}")
        menu.addSeparator()
        menu.addAction("Только активные").setCheckable(True)
        only_active = menu.actions()[-1]
        only_active.setChecked(self.only_active_check.isChecked())
        chosen = menu.exec(self.task_table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is only_active:
            self.only_active_check.setChecked(only_active.isChecked())
            return
        self._set_rows_active(rows, chosen is turn_on)

    def _selected_rows(self) -> list[int]:
        """Уникальные строки выделения (без повторов по колонкам)."""
        selection = self.task_table.selectionModel()
        if selection is None:
            return []
        return sorted({index.row() for index in selection.selectedRows()})

    def _set_rows_active(self, rows: list[int], active: bool) -> None:
        """Массово включает или выключает задания; пишет только изменённые."""
        changed = 0
        for row in rows:
            if not (0 <= row < len(self.tasks)):
                continue
            task = self.tasks[row]
            if bool(task.get("active", 1)) == active:
                continue
            task_id = task.get("id")
            if task_id is None:
                continue
            try:
                set_task_active(_state.filepath, task_id, active)
            except Exception as exc:  # noqa: BLE001 — база занята
                QMessageBox.warning(
                    self,
                    "Не удалось сохранить",
                    f"Флаг активности не записан: {exc}",
                )
                break
            task["active"] = 1 if active else 0
            changed += 1
        if not changed:
            return
        log_action(
            f"Задания: {changed} "
            f"{'включено' if active else 'выключено'} в тестах"
        )
        self._show_toast(
            f"{'Включено' if active else 'Выключено'} заданий: {changed}"
        )
        self._load_tasks()

    def _after_active_toggle(self) -> None:
        """Обновляет счётчик, а при фильтре «только активные» — и список.

        ``tasks_editor_saved`` здесь не шлём: он перечитывает таблицу во
        всех открытых редакторах, и список прыгал бы под курсором на
        каждый клик. Счётчики графиков пересчитываются по mtime базы.
        """
        if self.only_active_check.isChecked():
            self._apply_filter_and_sort(preserve_selection=True)
            return
        active_total = sum(1 for t in self.all_tasks if t.get("active", 1))
        self.count_badge.setToolTip(
            f"Активных заданий: {active_total} из {len(self.all_tasks)}"
        )

    def _style_row(self, row, active):
        """Выключенная строка гаснет, чтобы список читался одним взглядом."""
        table = self.task_table
        table.blockSignals(True)
        try:
            color = (
                QColor(Theme.TEXT_PRIMARY) if active else QColor(Theme.TEXT_TERTIARY)
            )
            missing = not self.tasks[row].get("file_exists", True)
            for column in range(self.ACTIVE_COLUMN):
                cell = table.item(row, column)
                if cell is None:
                    continue
                if column == 4 and missing:
                    cell.setForeground(QColor("#DC2626"))
                else:
                    cell.setForeground(color)
        finally:
            table.blockSignals(False)

    def _on_task_selected(self):
        idx = self.task_table.currentRow()
        if idx < 0 or idx >= len(self.tasks):
            return
        self.current_idx = idx
        task = self.tasks[idx]
        path = task.get("image_path", "")
        full_path = (
            TaskStorage(_state.filepath).resolve_abs(path)
            if _state.filepath and path
            else None
        ) or ""

        if full_path and os.path.exists(full_path):
            pix = QPixmap(full_path)
            if not pix.isNull():
                scaled = pix.scaled(600, 350, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.image_label.setPixmap(scaled)
            else:
                self.image_label.setText(f"Не удалось загрузить:\n{full_path}")
        else:
            self.image_label.setText(f"Файл не найден:\n{full_path}")

        self.date_label.setText(task.get("date_str", "—"))
        self.answer_label.setText(str(task.get("answer", "—")))
        self.level_spin.setValue(int(task.get("level", 0)))
        self.ref_level_spin.setValue(int(task.get("reference_level", 0)))

        task_num = path.split("/")[0] if "/" in path else "1"
        idx_num = self.new_task_num.findText(task_num)
        if idx_num >= 0:
            self.new_task_num.setCurrentIndex(idx_num)

    def _save_level(self):
        if self.current_idx < 0:
            return
        task = self.tasks[self.current_idx]
        path = task.get("image_path", "")
        answer = task.get("answer", "")
        new_level = self.level_spin.value()
        new_ref = self.ref_level_spin.value()
        old_level = task.get("level", "—")
        try:
            upsert_task(_state.filepath, path, answer, str(new_level), str(new_ref))
            task["level"] = str(new_level)
            task["reference_level"] = str(new_ref)
            # Обновляем строку таблицы, не перестраивая список
            cell = self.task_table.item(self.current_idx, 3)
            if cell is not None:
                cell.setText(str(new_level))
            log_action(
                f"Изменён уровень задания {path}: {old_level} → {new_level}"
            )
            self._show_toast("Уровень задания обновлён")
        except Exception as e:
            self._show_toast(f"Ошибка сохранения: {e}", error=True)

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
        if QMessageBox.question(
            self, "Подтверждение",
            f"Переместить задание из папки {old_num} в {new_num}?\nФайл: {filename}",
            QMessageBox.Yes | QMessageBox.No
        ) != QMessageBox.Yes:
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
        self.image_label.clear()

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
                    reply = QMessageBox.question(
                        self, "Файл уже существует",
                        f"В папке {new_num} уже существует файл {filename}.\nЗаменить его?",
                        QMessageBox.Yes | QMessageBox.No
                    )
                    if reply != QMessageBox.Yes:
                        self._load_tasks(selected_path=old_path)
                        return
                    try:
                        os.remove(new_full)
                    except OSError:
                        pass

                shutil.move(actual_source, new_full)
            else:
                # Файл вообще не найден на диске ни в одной из папок
                reply = QMessageBox.warning(
                    self, "Файл не найден",
                    f"Файл {filename} не найден на диске в рабочей папке.\nОбновить номер задания только в базе данных?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if reply != QMessageBox.Yes:
                    self._load_tasks(selected_path=old_path)
                    return

            # Обновляем базу данных
            db_file = self.db_path or os.path.join(base_dir, "database.db")
            # Перемещение задания (UPDATE/DELETE): ждём освобождения базы.
            conn = get_connection(db_file, timeout=DEFAULT_TIMEOUT)
            c = conn.cursor()
            # Удаляем дубликат по новому пути, если он уже есть (кроме текущего)
            dup = c.execute("SELECT id FROM tasks WHERE image_path = ? AND image_path != ?", (new_path, old_path)).fetchone()
            if dup:
                c.execute("DELETE FROM tasks WHERE id = ?", (dup[0],))
            c.execute("UPDATE tasks SET image_path = ? WHERE image_path = ?", (new_path, old_path))
            c.execute("UPDATE task_skills SET task_id = ? WHERE task_id = ?", (new_path, old_path))
            conn.commit()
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

    def _refresh_text(self):
        try:
            self.text_edit.setPlainText(format_tasks_text(_state.filepath))
        except Exception:
            # Читать не удалось — писать поверх нельзя: сохранение текста
            # сделало бы DELETE FROM tasks.
            self._text_ready = False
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

    def _save_text_changes(self):
        if not self._text_ready:
            self._show_toast(
                "Список заданий не прочитан — сохранение заблокировано",
                error=True,
            )
            return
        text = self.text_edit.toPlainText()
        line_count = sum(1 for line in text.splitlines() if line.strip())
        reply = QMessageBox.question(
            self,
            "Сохранить изменения",
            (
                f"Применить текст к банку заданий ({line_count} строк)?\n\n"
                "Текущая таблица tasks будет полностью заменена этим списком."
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            skipped = replace_tasks_from_text(_state.filepath, text)
            self._refresh_text()
            self._load_tasks()
            log_action(
                "Сохранено массовое редактирование заданий"
                + (f"; пропущено строк без файлов: {skipped}" if skipped else "")
            )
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

        reply = QMessageBox.question(
            self,
            "Удалить задания без файлов",
            (
                f"Найдено заданий без файлов: {len(missing)}.\n\n"
                f"{preview}\n\nУдалить их из базы?"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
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
