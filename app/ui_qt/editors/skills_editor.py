"""Современный PySide6 редактор навыков заданий (дизайн в стиле TestingView)."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import webbrowser
from datetime import datetime

import qtawesome as qta
from PySide6.QtCore import QDate, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.action_log import log_action
from app.core import db_guard, db_write, ref_cache, test_history_repo
from app.core.app_paths import read_set_txt
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import active_task_filenames
from app.ui_qt.bridge import app_bridge
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.widgets import remove_window_close_button
from app.ui_qt.theme import Theme
from app.version import APP_VERSION



from app.ui_qt.editors.skills_common import (
    IMAGE_EXTENSIONS,
    PRIORITY_VALUES,
    PRIORITY_WEIGHTS,
    _shadow,
    category_to_weight,
    get_priority_color,
    skill_stats_path,
    weight_to_category,
)

from app.ui_qt.editors.skills_crud_dialogs import (
    AddSkillDialog,
    ManageSkillsDialog,
    SkillFormDialog,
)
from app.ui_qt.editors.skills_tools_dialogs import (
    CopyFromFileDialog,
    DiagnosticsDialog,
    StatsCalculationDialog,
    VisualizationDialog,
)

# ---------------------------------------------------------------------------
# Главное окно: SkillsEditorQt
# ---------------------------------------------------------------------------

class SkillsEditorQt(QMainWindow):
    """Современный PySide6 редактор навыков заданий ОГЭ."""

    def __init__(self, parent=None, base_path=None):
        super().__init__(parent)
        self.setWindowTitle(f"Редактор навыков заданий v.{APP_VERSION}")
        remove_window_close_button(self)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        # Каталог данных: папка с database.db и картинками заданий.
        if base_path:
            self.image_base = base_path
        elif _state.filepath:
            self.image_base = _state.filepath
        else:
            self.image_base = read_set_txt() or os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "fle13112026",
            )

        self.image_base = self.image_base.rstrip("/").rstrip("\\")
        self.db_file = os.path.join(self.image_base, "database.db")
        self.skill_stats_output = skill_stats_path()

        screen = QApplication.primaryScreen().geometry()
        w = min(1280, int(screen.width() * 0.94))
        h = min(880, int(screen.height() * 0.90))
        self.resize(w, h)

        self.current_task_type = 1
        self.task_files = []
        self.current_file = ""
        self.file_index = -1
        self.unsaved_changes = False
        self.auto_copy = False
        self.zoom_mode = "fit"  # "fit" or "original"

        self._init_db()
        self._build_ui()
        self._load_task_files()

    def _init_db(self):
        """Гарантирует существование необходимых таблиц и колонок."""
        try:
            with db_guard.long_operation("подготовка таблиц микронавыков"):
                conn = sqlite3.connect(self.db_file)
                try:
                    c = conn.cursor()
                    c.execute("""
                CREATE TABLE IF NOT EXISTS skills (
                    skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_type INTEGER NOT NULL,
                    skill_name TEXT UNIQUE NOT NULL,
                    priority TEXT DEFAULT 'средний'
                )
            """)
                    c.execute("""
                CREATE TABLE IF NOT EXISTS task_skills (
                    task_id TEXT NOT NULL,
                    skill_id INTEGER NOT NULL,
                    weight REAL NOT NULL,
                    PRIMARY KEY (task_id, skill_id),
                    FOREIGN KEY (skill_id) REFERENCES skills(skill_id)
                )
            """)
                    conn.commit()

                    # Ensure reference_priority column
                    existing = {row[1] for row in c.execute("PRAGMA table_info(skills)").fetchall()}
                    if "reference_priority" not in existing:
                        c.execute("ALTER TABLE skills ADD COLUMN reference_priority TEXT DEFAULT 'средний'")
                        c.execute("UPDATE skills SET reference_priority = priority WHERE reference_priority IS NULL")
                        conn.commit()
                finally:
                    # close() откатывает незавершённую транзакцию: иначе
                    # сбой подготовки таблиц оставил бы блокировку базы.
                    conn.close()
        except Exception as ex:
            print(f"Database init error: {ex}")

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(16, 12, 16, 12)
        main_layout.setSpacing(10)

        # 1. Top Header Card
        header_card = QFrame()
        header_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 14px;
            }}
        """)
        _shadow(header_card)
        hl = QHBoxLayout(header_card)
        hl.setContentsMargins(18, 12, 18, 12)
        hl.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(qta.icon("fa5s.tags", color=Theme.PRIMARY).pixmap(28, 28))
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        hl.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_row = QHBoxLayout()
        t_label = QLabel("Редактор навыков заданий")
        t_label.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        title_row.addWidget(t_label)

        ver_badge = QLabel(f"PySide6 • v{APP_VERSION}")
        ver_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                font-size: 11px;
                font-weight: bold;
                padding: 2px 8px;
                border-radius: 6px;
                border: none;
            }}
        """)
        title_row.addWidget(ver_badge)
        title_row.addStretch()
        title_col.addLayout(title_row)

        sub_label = QLabel(f"Маркировка микронавыков заданий {_state.oge_title}, весовые коэффициенты и визуальная аналитика")
        sub_label.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; border: none;")
        title_col.addWidget(sub_label)

        hl.addLayout(title_col)
        hl.addStretch()

        # Action Buttons in header
        save_btn = QPushButton("Сохранить")
        save_btn.setIcon(qta.icon("fa5s.save", color="white"))
        save_btn.setIconSize(QSize(14, 14))
        save_btn.setShortcut("Ctrl+S")
        save_btn.setToolTip("Сохранить привязки навыков для текущего задания (Ctrl+S)")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 8px;
                padding: 8px 18px; font-size: 12px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
        """)
        save_btn.clicked.connect(lambda: self._save_current(quiet=False))
        hl.addWidget(save_btn)

        copy_prev_btn = QPushButton("С пред.")
        copy_prev_btn.setIcon(qta.icon("fa5s.copy", color=Theme.PRIMARY))
        copy_prev_btn.setIconSize(QSize(13, 13))
        copy_prev_btn.setShortcut("Ctrl+C")
        copy_prev_btn.setToolTip("Скопировать навыки из предыдущего файла (Ctrl+C)")
        copy_prev_btn.setCursor(Qt.PointingHandCursor)
        copy_prev_btn.setStyleSheet(self._action_btn_style())
        copy_prev_btn.clicked.connect(self._copy_from_previous)
        hl.addWidget(copy_prev_btn)

        copy_any_btn = QPushButton("Из файла...")
        copy_any_btn.setIcon(qta.icon("fa5s.folder-open", color=Theme.PRIMARY))
        copy_any_btn.setIconSize(QSize(13, 13))
        copy_any_btn.setShortcut("Ctrl+V")
        copy_any_btn.setToolTip("Скопировать навыки из любого файла задания (Ctrl+V)")
        copy_any_btn.setCursor(Qt.PointingHandCursor)
        copy_any_btn.setStyleSheet(self._action_btn_style())
        copy_any_btn.clicked.connect(self._copy_from_any)
        hl.addWidget(copy_any_btn)

        dict_btn = QPushButton("Справочник")
        dict_btn.setIcon(qta.icon("fa5s.book", color=Theme.PRIMARY))
        dict_btn.setIconSize(QSize(13, 13))
        dict_btn.setToolTip("Открыть справочник всех навыков")
        dict_btn.setCursor(Qt.PointingHandCursor)
        dict_btn.setStyleSheet(self._action_btn_style())
        dict_btn.clicked.connect(self._open_dictionary)
        hl.addWidget(dict_btn)

        stats_btn = QPushButton("Расчёт")
        stats_btn.setIcon(qta.icon("fa5s.calculator", color=Theme.PRIMARY))
        stats_btn.setIconSize(QSize(13, 13))
        stats_btn.setToolTip("Расчёт статистики освоения микронавыков")
        stats_btn.setCursor(Qt.PointingHandCursor)
        stats_btn.setStyleSheet(self._action_btn_style())
        stats_btn.clicked.connect(self._open_stats_dialog)
        hl.addWidget(stats_btn)

        viz_btn = QPushButton("Графики")
        viz_btn.setIcon(qta.icon("fa5s.chart-pie", color=Theme.PRIMARY))
        viz_btn.setIconSize(QSize(13, 13))
        viz_btn.setToolTip("Интерактивная визуализация Plotly в браузере")
        viz_btn.setCursor(Qt.PointingHandCursor)
        viz_btn.setStyleSheet(self._action_btn_style())
        viz_btn.clicked.connect(self._open_visualization)
        hl.addWidget(viz_btn)

        diag_btn = QPushButton("Инфо")
        diag_btn.setIcon(qta.icon("fa5s.info-circle", color=Theme.PRIMARY))
        diag_btn.setIconSize(QSize(13, 13))
        diag_btn.setToolTip("Диагностика каталогов и путей")
        diag_btn.setCursor(Qt.PointingHandCursor)
        diag_btn.setStyleSheet(self._action_btn_style())
        diag_btn.clicked.connect(self._open_diagnostics)
        hl.addWidget(diag_btn)

        close_btn = QPushButton("Закрыть")
        close_btn.setIcon(qta.icon("fa5s.times", color=Theme.TEXT_PRIMARY))
        close_btn.setIconSize(QSize(13, 13))
        close_btn.setToolTip("Закрыть редактор навыков")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(self._action_btn_style())
        close_btn.clicked.connect(self.close)
        hl.addWidget(close_btn)

        main_layout.addWidget(header_card)

        # 2. Filter Bar Card: Task Selector + File Selector
        filter_card = QFrame()
        filter_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(filter_card)
        fl = QHBoxLayout(filter_card)
        fl.setContentsMargins(16, 8, 16, 8)
        fl.setSpacing(10)

        t_lbl = QLabel("№ задания:")
        t_lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_SECONDARY}; border: none;")
        fl.addWidget(t_lbl)

        # Segmented buttons по номерам заданий предмета
        self.task_btns = {}
        for num in current_profile().task_numbers():
            btn = QPushButton(str(num))
            btn.setFixedSize(34, 32)
            btn.setCursor(Qt.PointingHandCursor)
            active = (num == self.current_task_type)
            btn.setStyleSheet(self._task_pill_style(active))
            btn.clicked.connect(lambda checked=False, n=num: self._set_task_type(n))
            fl.addWidget(btn)
            self.task_btns[num] = btn

        fl.addSpacing(15)

        f_lbl = QLabel("Файл:")
        f_lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_SECONDARY}; border: none;")
        fl.addWidget(f_lbl)

        self.file_combo = QComboBox()
        self.file_combo.setMinimumWidth(220)
        self.file_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 13px;
                font-weight: 500;
                color: {Theme.TEXT_PRIMARY};
            }}
            QComboBox:hover, QComboBox:focus {{ border-color: {Theme.PRIMARY}; }}
        """)
        self.file_combo.currentIndexChanged.connect(self._on_file_changed)
        fl.addWidget(self.file_combo, 1)

        # Prev / Next buttons with FontAwesome chevrons
        self.prev_btn = QPushButton()
        self.prev_btn.setIcon(qta.icon("fa5s.chevron-left", color=Theme.TEXT_PRIMARY))
        self.prev_btn.setIconSize(QSize(14, 14))
        self.prev_btn.setFixedSize(34, 32)
        self.prev_btn.setCursor(Qt.PointingHandCursor)
        self.prev_btn.setToolTip("Предыдущий файл (Стрелка влево)")
        self.prev_btn.setStyleSheet(self._nav_arrow_style())
        self.prev_btn.clicked.connect(self._prev_file)
        fl.addWidget(self.prev_btn)

        self.next_btn = QPushButton()
        self.next_btn.setIcon(qta.icon("fa5s.chevron-right", color=Theme.TEXT_PRIMARY))
        self.next_btn.setIconSize(QSize(14, 14))
        self.next_btn.setFixedSize(34, 32)
        self.next_btn.setCursor(Qt.PointingHandCursor)
        self.next_btn.setToolTip("Следующий файл (Стрелка вправо)")
        self.next_btn.setStyleSheet(self._nav_arrow_style())
        self.next_btn.clicked.connect(self._next_file)
        fl.addWidget(self.next_btn)

        self.file_counter_lbl = QLabel("0 / 0")
        self.file_counter_lbl.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.BG_CARD};
                color: {Theme.TEXT_TERTIARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: bold;
            }}
        """)
        fl.addWidget(self.file_counter_lbl)

        fl.addSpacing(12)

        # Auto-copy checkbox
        self.auto_copy_chk = QCheckBox("Автокопирование")
        self.auto_copy_chk.setToolTip("Автоматически копировать навыки из предыдущего файла, если у текущего ещё нет навыков")
        self.auto_copy_chk.setStyleSheet(f"""
            QCheckBox {{
                font-size: 12px;
                color: {Theme.TEXT_SECONDARY};
                font-weight: 500;
                border: none;
            }}
        """)
        self.auto_copy_chk.toggled.connect(self._on_auto_copy_toggled)
        fl.addWidget(self.auto_copy_chk)

        main_layout.addWidget(filter_card)

        # 3. Main Splitter: Image View (Left) and Skills Table (Right)
        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet(f"QSplitter::handle {{ background-color: {Theme.DIVIDER}; width: 2px; }}")

        # --- Left Panel: Image Card ---
        image_card = QFrame()
        image_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 14px;
            }}
        """)
        _shadow(image_card)
        il = QVBoxLayout(image_card)
        il.setContentsMargins(14, 12, 14, 12)
        il.setSpacing(8)

        # Image card header
        img_hdr = QHBoxLayout()
        self.task_badge = QLabel("Задание № 1")
        self.task_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                font-size: 12px;
                font-weight: bold;
                padding: 4px 10px;
                border-radius: 6px;
                border: none;
            }}
        """)
        img_hdr.addWidget(self.task_badge)

        self.filename_title = QLabel("—")
        self.filename_title.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        img_hdr.addWidget(self.filename_title)
        img_hdr.addStretch()

        self.zoom_btn = QPushButton("↔ По размеру")
        self.zoom_btn.setCursor(Qt.PointingHandCursor)
        self.zoom_btn.setStyleSheet(self._subtle_action_btn())
        self.zoom_btn.clicked.connect(self._toggle_zoom)
        img_hdr.addWidget(self.zoom_btn)

        il.addLayout(img_hdr)

        # Scroll area for the image
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignCenter)
        self.scroll_area.setStyleSheet(f"""
            QScrollArea {{
                background-color: {Theme.BG_CARD};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
            }}
        """)

        self.image_container = QWidget()
        self.image_container.setStyleSheet("background: transparent;")
        ic_layout = QVBoxLayout(self.image_container)
        ic_layout.setAlignment(Qt.AlignCenter)
        ic_layout.setContentsMargins(10, 10, 10, 10)

        self.image_label = QLabel("Нет изображения")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet(f"color: {Theme.TEXT_TERTIARY}; font-size: 14px; border: none;")
        ic_layout.addWidget(self.image_label)

        self.scroll_area.setWidget(self.image_container)
        il.addWidget(self.scroll_area, 1)

        splitter.addWidget(image_card)

        # --- Right Panel: Skills Card ---
        skills_card = QFrame()
        skills_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 14px;
            }}
        """)
        _shadow(skills_card)
        sl = QVBoxLayout(skills_card)
        sl.setContentsMargins(14, 12, 14, 12)
        sl.setSpacing(10)

        # Skills card header
        sk_hdr = QHBoxLayout()
        sk_title = QLabel("Навыки задания")
        sk_title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        sk_hdr.addWidget(sk_title)

        self.skills_count_badge = QLabel("0")
        self.skills_count_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.BG_CARD};
                color: {Theme.TEXT_TERTIARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: bold;
            }}
        """)
        sk_hdr.addWidget(self.skills_count_badge)

        self.unsaved_dot = QLabel("● Не сохранено")
        self.unsaved_dot.setStyleSheet(f"color: {Theme.WARNING}; font-size: 11px; font-weight: bold; border: none;")
        self.unsaved_dot.setVisible(False)
        sk_hdr.addWidget(self.unsaved_dot)

        sk_hdr.addStretch()

        add_skill_btn = QPushButton("Добавить")
        add_skill_btn.setIcon(qta.icon("fa5s.plus", color=Theme.PRIMARY))
        add_skill_btn.setIconSize(QSize(12, 12))
        add_skill_btn.setCursor(Qt.PointingHandCursor)
        add_skill_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                border: 1px solid {Theme.PRIMARY};
                border-radius: 8px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY};
                color: white;
            }}
        """)
        add_skill_btn.clicked.connect(self._add_skill_dialog)
        sk_hdr.addWidget(add_skill_btn)

        edit_skill_btn = QPushButton("Изменить")
        edit_skill_btn.setIcon(qta.icon("fa5s.edit", color=Theme.TEXT_PRIMARY))
        edit_skill_btn.setIconSize(QSize(12, 12))
        edit_skill_btn.setToolTip("Переименовать микронавык и изменить его приоритет")
        edit_skill_btn.setCursor(Qt.PointingHandCursor)
        edit_skill_btn.setStyleSheet(self._subtle_action_btn())
        edit_skill_btn.clicked.connect(self._edit_selected_skill)
        sk_hdr.addWidget(edit_skill_btn)

        del_skill_btn = QPushButton()
        del_skill_btn.setIcon(qta.icon("fa5s.trash-alt", color=Theme.DANGER))
        del_skill_btn.setIconSize(QSize(13, 13))
        del_skill_btn.setFixedSize(32, 28)
        del_skill_btn.setToolTip("Удалить выбранный навык из задания")
        del_skill_btn.setCursor(Qt.PointingHandCursor)
        del_skill_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.DANGER_LIGHT};
                color: {Theme.DANGER};
                border: 1px solid {Theme.DANGER};
                border-radius: 8px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {Theme.DANGER};
                color: white;
            }}
        """)
        del_skill_btn.clicked.connect(self._delete_selected_skill)
        sk_hdr.addWidget(del_skill_btn)

        sl.addLayout(sk_hdr)

        # Table of assigned skills
        self.skills_table = QTableWidget()
        self.skills_table.setColumnCount(3)
        self.skills_table.setHorizontalHeaderLabels(["ID", "Микронавык", "Приоритет"])
        self.skills_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.skills_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.skills_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.skills_table.setColumnWidth(0, 60)
        self.skills_table.setColumnWidth(2, 125)
        self.skills_table.verticalHeader().setVisible(False)
        self.skills_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.skills_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.skills_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.skills_table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                gridline-color: {Theme.DIVIDER};
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QTableWidget::item:selected {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
            }}
            QHeaderView::section {{
                background-color: {Theme.BG_CARD};
                color: {Theme.TEXT_SECONDARY};
                font-size: 12px;
                font-weight: bold;
                border: none;
                border-bottom: 1px solid {Theme.BORDER};
                padding: 6px;
            }}
        """)
        self.skills_table.doubleClicked.connect(self._edit_selected_skill)
        sl.addWidget(self.skills_table, 1)

        # Quick save button in bottom of skills card
        save_card_btn = QPushButton("Сохранить изменения")
        save_card_btn.setIcon(qta.icon("fa5s.save", color="white"))
        save_card_btn.setIconSize(QSize(15, 15))
        save_card_btn.setCursor(Qt.PointingHandCursor)
        save_card_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 8px;
                padding: 10px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
        """)
        save_card_btn.clicked.connect(lambda: self._save_current(quiet=False))
        sl.addWidget(save_card_btn)

        splitter.addWidget(skills_card)

        # Proportions: 60% image, 40% skills
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 4)

        main_layout.addWidget(splitter, 1)

        # 4. Status Bar Card
        status_card = QFrame()
        status_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 10px;
            }}
        """)
        stl = QHBoxLayout(status_card)
        stl.setContentsMargins(14, 6, 14, 6)

        self.status_label = QLabel("Готов к работе")
        self.status_label.setStyleSheet(f"color: {Theme.TEXT_SECONDARY}; font-size: 12px; border: none;")
        stl.addWidget(self.status_label, 1)

        self.toast_label = QLabel("")
        self.toast_label.setVisible(False)
        self.toast_label.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.SUCCESS};
                color: white;
                font-size: 12px;
                font-weight: bold;
                padding: 3px 12px;
                border-radius: 6px;
                border: none;
            }}
        """)
        stl.addWidget(self.toast_label)

        main_layout.addWidget(status_card)

    # -----------------------------------------------------------------------
    # Styles
    # -----------------------------------------------------------------------

    def _action_btn_style(self):
        return f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                border-color: {Theme.PRIMARY};
                color: {Theme.PRIMARY};
                background-color: {Theme.PRIMARY_LIGHT};
            }}
        """

    def _subtle_action_btn(self):
        return f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_SECONDARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 6px;
                padding: 5px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                border-color: {Theme.PRIMARY};
                color: {Theme.PRIMARY};
            }}
        """

    def _nav_arrow_style(self):
        return f"""
            QPushButton {{
                background-color: {Theme.BG_BASE};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
            }}
            QPushButton:hover {{
                border-color: {Theme.PRIMARY};
                background-color: {Theme.PRIMARY_LIGHT};
            }}
        """

    def _task_pill_style(self, active: bool):
        if active:
            return f"""
                QPushButton {{
                    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                    color: white;
                    border: none;
                    border-radius: 8px;
                    font-size: 13px;
                    font-weight: bold;
                }}
            """
        return f"""
            QPushButton {{
                background-color: {Theme.BG_BASE};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                border-color: {Theme.PRIMARY};
                color: {Theme.PRIMARY};
                background-color: {Theme.PRIMARY_LIGHT};
            }}
        """

    # -----------------------------------------------------------------------
    # Toast & Status
    # -----------------------------------------------------------------------

    def _show_toast(self, text: str, is_error=False):
        bg = Theme.DANGER if is_error else Theme.SUCCESS
        self.toast_label.setText(text)
        self.toast_label.setStyleSheet(f"""
            QLabel {{
                background-color: {bg};
                color: white;
                font-size: 12px;
                font-weight: bold;
                padding: 4px 14px;
                border-radius: 6px;
                border: none;
            }}
        """)
        self.toast_label.setVisible(True)
        QTimer.singleShot(3000, lambda: self.toast_label.setVisible(False))

    def _update_status(self):
        if self.current_file and self.task_files:
            txt = (
                f"📁 Файл: {self.current_file}  |  "
                f"Позиция: {self.file_index + 1} из {len(self.task_files)}  |  "
                f"Привязано навыков: {self.skills_table.rowCount()}  |  "
                f"База данных: {os.path.basename(self.db_file)}"
            )
        else:
            txt = f"Нет доступных файлов в папке задания № {self.current_task_type}"
        self.status_label.setText(txt)
        self.unsaved_dot.setVisible(self.unsaved_changes)

    # -----------------------------------------------------------------------
    # Task & File Navigation
    # -----------------------------------------------------------------------

    def _set_task_type(self, task_num: int):
        if self.unsaved_changes:
            reply = QMessageBox.question(
                self,
                "Несохранённые изменения",
                f"Сохранить изменения для текущего задания {self.current_task_type}/{self.current_file}?",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            )
            if reply == QMessageBox.Yes:
                self._save_current(quiet=True)
            elif reply == QMessageBox.Cancel:
                return

        self.current_task_type = task_num
        for num, btn in self.task_btns.items():
            btn.setStyleSheet(self._task_pill_style(num == task_num))

        self.task_badge.setText(f"Задание № {task_num}")
        self._load_task_files()

    def _load_task_files(self):
        storage = TaskStorage(self.image_base)
        folder = storage.existing_task_dir(self.current_task_type)
        entries = storage.task_files(self.current_task_type)
        # Папка отдаёт и выключенные задания — в списке оставляем только
        # активные файлы, как это делают отборы вариантов в app/testing.
        active_names = active_task_filenames(self.image_base)
        if active_names is not None:
            entries = [
                (name, full) for name, full in entries if name in active_names
            ]
        self.task_files = []
        self.file_combo.blockSignals(True)
        self.file_combo.clear()

        files = [
            name
            for name, _full in entries
            if name.lower().endswith(IMAGE_EXTENSIONS)
        ]
        self.task_files = sorted(files)
        if not self.task_files:
            self.file_combo.blockSignals(False)
            self._display_no_image(f"В папке нет картинок:\n{folder}")
            self.file_counter_lbl.setText("0 / 0")
            self.skills_table.setRowCount(0)
            self.skills_count_badge.setText("0")
            self._update_status()
            return

        self.file_combo.addItems(self.task_files)
        self.file_combo.blockSignals(False)

        if self.task_files:
            self.file_combo.setCurrentIndex(0)
            self._on_file_changed(0)
        else:
            self._display_no_image(f"В папке нет картинок:\n{folder}")
            self.file_counter_lbl.setText("0 / 0")
            self.skills_table.setRowCount(0)
            self.skills_count_badge.setText("0")
            self._update_status()

    def _on_file_changed(self, idx: int):
        if idx < 0 or idx >= len(self.task_files):
            self.current_file = ""
            self.file_index = -1
            self.filename_title.setText("—")
            self.file_counter_lbl.setText("0 / 0")
            return

        if self.unsaved_changes:
            self._save_current(quiet=True)

        self.file_index = idx
        self.current_file = self.task_files[idx]
        self.filename_title.setText(self.current_file)
        self.file_counter_lbl.setText(f"{idx + 1} / {len(self.task_files)}")

        self._display_image()
        self._load_task_skills()

        # Auto-copy if enabled and current file has 0 skills
        if self.auto_copy and self.file_index > 0 and self.skills_table.rowCount() == 0:
            self._copy_from_previous(quiet=True)

        self._update_status()

    def _prev_file(self):
        if self.file_index > 0:
            self.file_combo.setCurrentIndex(self.file_index - 1)

    def _next_file(self):
        if self.file_index < len(self.task_files) - 1:
            self.file_combo.setCurrentIndex(self.file_index + 1)

    def _on_auto_copy_toggled(self, checked: bool):
        self.auto_copy = checked

    # -----------------------------------------------------------------------
    # Image Rendering
    # -----------------------------------------------------------------------

    def _display_image(self):
        if not self.current_file:
            self._display_no_image("Файл не выбран")
            return

        path = TaskStorage(self.image_base).resolve_abs(
            f"{self.current_task_type}/{self.current_file}"
        ) or os.path.join(
            self.image_base, str(self.current_task_type), self.current_file
        )
        if not os.path.exists(path):
            self._display_no_image(f"Файл не найден:\n{path}")
            return

        pix = QPixmap(path)
        if pix.isNull():
            self._display_no_image(f"Не удалось открыть файл:\n{path}")
            return

        self._current_pixmap = pix

        if self.zoom_mode == "fit":
            # Scale smoothly to visible area of the scroll area
            avail_w = max(400, self.scroll_area.viewport().width() - 30)
            avail_h = max(300, self.scroll_area.viewport().height() - 30)
            scaled = pix.scaled(avail_w, avail_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.image_label.setPixmap(scaled)
        else:
            self.image_label.setPixmap(pix)

    def _display_no_image(self, msg: str):
        self.image_label.setPixmap(QPixmap())
        self.image_label.setText(msg)

    def _toggle_zoom(self):
        if self.zoom_mode == "fit":
            self.zoom_mode = "original"
            self.zoom_btn.setText("🔍 100%")
        else:
            self.zoom_mode = "fit"
            self.zoom_btn.setText("↔ По размеру")
        self._display_image()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_current_pixmap") and self.zoom_mode == "fit":
            self._display_image()

    # -----------------------------------------------------------------------
    # Task Skills CRUD
    # -----------------------------------------------------------------------

    def _load_task_skills(self):
        self.skills_table.setRowCount(0)
        self.unsaved_changes = False

        if not self.current_file:
            self.skills_count_badge.setText("0")
            return

        task_id = f"{self.current_task_type}/{self.current_file}"
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute("""
                SELECT s.skill_id, s.skill_name, ts.weight
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id = ?
                ORDER BY s.skill_name
            """, (task_id,))
            rows = c.fetchall()
            conn.close()

            for skill_id, skill_name, weight in rows:
                cat = weight_to_category(weight)
                self._insert_skill_row(skill_id, skill_name, cat)

            self.skills_count_badge.setText(str(len(rows)))
        except Exception as ex:
            print(f"Error loading task skills: {ex}")

    def _insert_skill_row(self, skill_id: int, name: str, priority_cat: str):
        row = self.skills_table.rowCount()
        self.skills_table.insertRow(row)
        self.skills_table.setRowHeight(row, 36)

        # ID
        id_item = QTableWidgetItem(str(skill_id))
        id_item.setTextAlignment(Qt.AlignCenter)
        id_item.setData(Qt.UserRole, skill_id)
        id_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.skills_table.setItem(row, 0, id_item)

        # Name
        name_item = QTableWidgetItem(name)
        name_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.skills_table.setItem(row, 1, name_item)

        # Priority badge
        prio_item = QTableWidgetItem(priority_cat.capitalize())
        prio_item.setTextAlignment(Qt.AlignCenter)
        prio_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        bg, fg = get_priority_color(priority_cat)
        prio_item.setBackground(QColor(bg))
        prio_item.setForeground(QColor(fg))
        prio_item.setData(Qt.UserRole, priority_cat.lower())
        self.skills_table.setItem(row, 2, prio_item)

    def _save_current(self, quiet=False):
        if not self.current_file:
            return False

        task_id = f"{self.current_task_type}/{self.current_file}"
        # Виджеты читаются здесь, в потоке интерфейса: в рабочий поток
        # уходит только готовый список (skill_id, weight).
        rows = []
        for row in range(self.skills_table.rowCount()):
            id_item = self.skills_table.item(row, 0)
            prio_item = self.skills_table.item(row, 2)
            if id_item and prio_item:
                skill_id = int(id_item.text())
                cat = prio_item.data(Qt.UserRole) or prio_item.text().lower()
                rows.append((skill_id, category_to_weight(cat)))

        data_dir = db_write.data_dir_of(self.db_file)

        def _action() -> None:
            with db_guard.long_operation("сохранение микронавыков задания"):
                with db_write.transaction(self.db_file) as conn:
                    conn.execute(
                        "DELETE FROM task_skills WHERE task_id = ?", (task_id,)
                    )
                    for skill_id, weight in rows:
                        conn.execute(
                            "INSERT INTO task_skills (task_id, skill_id, weight)"
                            " VALUES (?, ?, ?)",
                            (task_id, skill_id, weight),
                        )

        ok, result = run_db_write(
            self,
            "Сохранение микронавыков…",
            _action,
            base_path=data_dir,
            title="Сохранение микронавыков",
        )
        if not ok:
            self._show_toast(
                f"Ошибка сохранения: {db_write.explain(result, data_dir)}",
                is_error=True,
            )
            return False

        # Связи задания переписаны — снимок набора task_skills устарел.
        ref_cache.invalidate(self.db_file)

        self.unsaved_changes = False
        self._update_status()

        if not quiet:
            log_action(
                f"Сохранены микронавыки задания {task_id}: "
                f"{self.skills_table.rowCount()} шт."
            )
            self._show_toast("Навыки успешно сохранены!")

        app_bridge.skills_editor_saved.emit()
        return True

    def _add_skill_dialog(self):
        if not self.current_file:
            QMessageBox.warning(self, "Внимание", "Сначала выберите файл задания")
            return

        existing_ids = set()
        for row in range(self.skills_table.rowCount()):
            item = self.skills_table.item(row, 0)
            if item:
                existing_ids.add(int(item.text()))

        dlg = AddSkillDialog(self.current_task_type, existing_ids, self.db_file, self)
        if dlg.exec():
            for skill_id, skill_name, priority in dlg.selected_skills:
                self._insert_skill_row(skill_id, skill_name, priority)

            self.unsaved_changes = True
            self.skills_count_badge.setText(str(self.skills_table.rowCount()))
            self._update_status()
            self._show_toast(f"Добавлено навыков: {len(dlg.selected_skills)}")

    def _edit_selected_skill(self):
        """Переименование навыка и смена приоритета прямо в редакторе.

        Имя живёт в справочнике ``skills`` и общее для всех заданий, поэтому
        пишется сразу. Приоритет меняется и у привязки текущего задания
        (колонка «Приоритет»), и в справочнике как приоритет по умолчанию для
        новых привязок. Обе записи идут сразу: иначе, если после правки не
        нажать «Сохранить изменения», имя уже изменилось бы, а вес нет.
        """
        row = self.skills_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Внимание", "Выберите навык в таблице")
            return

        id_item = self.skills_table.item(row, 0)
        name_item = self.skills_table.item(row, 1)
        prio_item = self.skills_table.item(row, 2)
        if not id_item or not name_item or not prio_item:
            return

        skill_id = int(id_item.text())
        old_name = name_item.text()
        current_cat = str(
            prio_item.data(Qt.UserRole) or prio_item.text().lower()
        ).lower()

        dlg = SkillFormDialog(
            self,
            title="Редактировать микронавык",
            initial_name=old_name,
            initial_priority=current_cat,
        )
        if not dlg.exec():
            return

        new_name, new_priority = dlg.get_data()
        new_priority = str(new_priority or "средний").lower()
        if new_name == old_name and new_priority == current_cat:
            return

        task_id = f"{self.current_task_type}/{self.current_file}"
        data_dir = db_write.data_dir_of(self.db_file)

        def _action() -> None:
            # Имя и приоритет пишутся сразу: приоритет меняется и у привязки
            # текущего задания, и в справочнике как значение по умолчанию.
            with db_guard.long_operation("изменение микронавыка"):
                with db_write.transaction(self.db_file) as conn:
                    conn.execute(
                        "UPDATE skills SET skill_name = ?, priority = ? WHERE skill_id = ?",
                        (new_name, new_priority, skill_id),
                    )
                    conn.execute(
                        "UPDATE task_skills SET weight = ? "
                        "WHERE task_id = ? AND skill_id = ?",
                        (category_to_weight(new_priority), task_id, skill_id),
                    )

        ok, result = run_db_write(
            self,
            f"Сохранение микронавыка «{new_name}»…",
            _action,
            base_path=data_dir,
            title="Изменение микронавыка",
        )
        if not ok:
            if "UNIQUE" in str(result):
                QMessageBox.critical(self, "Ошибка", "Навык с таким названием уже существует!")
            else:
                QMessageBox.critical(
                    self, "Ошибка",
                    f"Не удалось изменить навык: {db_write.explain(result, data_dir)}",
                )
            return
        # Набор task_skills собирается join'ом по skills — правка
        # справочника меняет и его, поэтому сброс сразу после записи.
        ref_cache.invalidate(self.db_file)

        name_item.setText(new_name)
        if new_priority != current_cat:
            prio_item.setText(new_priority.capitalize())
            prio_item.setData(Qt.UserRole, new_priority)
            bg, fg = get_priority_color(new_priority)
            prio_item.setBackground(QColor(bg))
            prio_item.setForeground(QColor(fg))

        log_action(
            f"Изменён микронавык «{old_name}» → «{new_name}» (ID {skill_id}, "
            f"задание {task_id}, приоритет {current_cat} → {new_priority})"
        )
        self._show_toast("Микронавык обновлён")
        app_bridge.skills_editor_saved.emit()

    def _delete_selected_skill(self):
        row = self.skills_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Внимание", "Выберите навык для удаления")
            return

        name = self.skills_table.item(row, 1).text()
        if QMessageBox.question(
            self, "Удаление", f"Удалить навык «{name}» из текущего задания?", QMessageBox.Yes | QMessageBox.No
        ) == QMessageBox.Yes:
            self.skills_table.removeRow(row)
            self.unsaved_changes = True
            self.skills_count_badge.setText(str(self.skills_table.rowCount()))
            self._update_status()
            self._show_toast("Навык удалён из задания")

    # -----------------------------------------------------------------------
    # Copy Skills Methods
    # -----------------------------------------------------------------------

    def _copy_from_previous(self, quiet=False):
        if not self.current_file:
            if not quiet:
                QMessageBox.warning(self, "Внимание", "Выберите файл")
            return

        if self.file_index <= 0:
            if not quiet:
                QMessageBox.information(self, "Информация", "Это первый файл в списке")
            return

        if self.unsaved_changes:
            self._save_current(quiet=True)

        prev_file = self.task_files[self.file_index - 1]
        prev_task_id = f"{self.current_task_type}/{prev_file}"

        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute("""
                SELECT s.skill_id, s.skill_name, ts.weight
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id = ?
                ORDER BY s.skill_name
            """, (prev_task_id,))
            rows = c.fetchall()
            conn.close()

            if not rows:
                if not quiet:
                    QMessageBox.information(self, "Информация", f"У предыдущего файла {prev_file} нет навыков")
                return

            self.skills_table.setRowCount(0)
            for skill_id, skill_name, weight in rows:
                cat = weight_to_category(weight)
                self._insert_skill_row(skill_id, skill_name, cat)

            self.unsaved_changes = True
            self.skills_count_badge.setText(str(len(rows)))
            self._update_status()

            if not quiet:
                self._show_toast(f"Скопировано навыков: {len(rows)} (из {prev_file})")

        except Exception as ex:
            if not quiet:
                self._show_toast(f"Ошибка копирования: {ex}", is_error=True)

    def _copy_from_any(self):
        if not self.current_file:
            QMessageBox.warning(self, "Внимание", "Выберите файл")
            return

        dlg = CopyFromFileDialog(
            self.current_task_type, self.current_file, self.image_base, self.db_file, self
        )
        if dlg.exec():
            if not dlg.copied_skills:
                return

            if self.skills_table.rowCount() > 0:
                reply = QMessageBox.question(
                    self,
                    "Подтверждение",
                    "Заменить текущие навыки задания скопированными?",
                    QMessageBox.Yes | QMessageBox.No,
                )
                if reply != QMessageBox.Yes:
                    return

            self.skills_table.setRowCount(0)
            for skill_id, skill_name, weight in dlg.copied_skills:
                cat = weight_to_category(weight)
                self._insert_skill_row(skill_id, skill_name, cat)

            self.unsaved_changes = True
            self.skills_count_badge.setText(str(len(dlg.copied_skills)))
            self._update_status()
            self._show_toast(f"Скопировано навыков: {len(dlg.copied_skills)}")

    # -----------------------------------------------------------------------
    # Modal Triggers
    # -----------------------------------------------------------------------

    def _open_dictionary(self):
        dlg = ManageSkillsDialog(self.current_task_type, self.db_file, self)
        dlg.exec()
        # Reload skills for current task in case some names or records changed
        self._load_task_skills()

    def _open_stats_dialog(self):
        dlg = StatsCalculationDialog(self.db_file, self.skill_stats_output, self)
        dlg.exec()

    def _open_visualization(self):
        if not os.path.exists(self.skill_stats_output):
            if QMessageBox.question(
                self,
                "Статистика не рассчитана",
                "Файл статистики skill_stats.json не найден. Запустить расчёт сейчас?",
                QMessageBox.Yes | QMessageBox.No,
            ) == QMessageBox.Yes:
                self._open_stats_dialog()
            return

        dlg = VisualizationDialog(self.skill_stats_output, self.db_file, self)
        dlg.exec()

    def _open_diagnostics(self):
        dlg = DiagnosticsDialog(self.image_base, self.db_file, self)
        dlg.exec()

    # -----------------------------------------------------------------------
    # Key Bindings & Window Closing
    # -----------------------------------------------------------------------

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Left and (event.modifiers() & Qt.AltModifier or event.modifiers() == Qt.NoModifier):
            if self.file_combo.hasFocus():
                super().keyPressEvent(event)
            else:
                self._prev_file()
                return
        elif event.key() == Qt.Key_Right and (event.modifiers() & Qt.AltModifier or event.modifiers() == Qt.NoModifier):
            if self.file_combo.hasFocus():
                super().keyPressEvent(event)
            else:
                self._next_file()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.unsaved_changes:
            reply = QMessageBox.question(
                self,
                "Несохранённые изменения",
                "В текущем задании есть несохранённые изменения. Сохранить их перед выходом?",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            )
            if reply == QMessageBox.Yes:
                self._save_current(quiet=True)
                event.accept()
            elif reply == QMessageBox.No:
                event.accept()
            else:
                event.ignore()
                return
        event.accept()


# ---------------------------------------------------------------------------
# Bridge and Window Manager
# ---------------------------------------------------------------------------

_open_skills_windows = []


def open_skills_editor_qt(base_path=None):
    win = SkillsEditorQt(base_path=base_path)
    _open_skills_windows.append(win)
    win.destroyed.connect(lambda: _open_skills_windows.remove(win) if win in _open_skills_windows else None)
    win.show()
    win.raise_()
    win.activateWindow()
    return win


def _setup_bridge():
    app_bridge.open_skills_editor.connect(open_skills_editor_qt, Qt.QueuedConnection)


if __name__ == "__main__":
    app = QApplication.instance() or QApplication(sys.argv)
    app.setPalette(Theme.palette())
    app.setStyleSheet(Theme.qss())
    from app.ui_qt.design import tooltips

    tooltips.install(app)
    win = SkillsEditorQt()
    win.show()
    sys.exit(app.exec())
