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

# ---------------------------------------------------------------------------
# Диалоги: Создание / Редактирование навыка в справочнике
# ---------------------------------------------------------------------------

class SkillFormDialog(QDialog):
    """Форма создания или редактирования навыка."""

    def __init__(self, parent=None, title="Новый навык", initial_name="", initial_priority="средний"):
        super().__init__(parent)
        self.setWindowTitle(title)
        remove_window_close_button(self)
        self.setFixedSize(500, 250)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(card)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(10)

        name_lbl = QLabel("Название микронавыка:")
        name_lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        card_layout.addWidget(name_lbl)

        self.name_edit = QLineEdit(initial_name)
        self.name_edit.setPlaceholderText("Например: I = K * i (объём текста)")
        self.name_edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
        """)
        card_layout.addWidget(self.name_edit)

        prio_lbl = QLabel("Приоритет по умолчанию:")
        prio_lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        card_layout.addWidget(prio_lbl)

        self.prio_combo = QComboBox()
        for p in PRIORITY_VALUES:
            self.prio_combo.addItem(p.capitalize(), p)
        idx = self.prio_combo.findData(initial_priority.lower())
        if idx >= 0:
            self.prio_combo.setCurrentIndex(idx)
        self.prio_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QComboBox:hover, QComboBox:focus {{ border-color: {Theme.PRIMARY}; }}
        """)
        card_layout.addWidget(self.prio_combo)

        layout.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Отмена")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 20px;
                font-size: 13px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Сохранить")
        save_btn.setIcon(qta.icon("fa5s.check", color="white"))
        save_btn.setIconSize(QSize(14, 14))
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 8px;
                padding: 8px 24px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
        """)
        save_btn.clicked.connect(self._validate_and_accept)
        btn_row.addWidget(save_btn)

        layout.addLayout(btn_row)

    def _validate_and_accept(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Внимание", "Введите название навыка")
            self.name_edit.setFocus()
            return
        self.accept()

    def get_data(self) -> tuple[str, str]:
        return self.name_edit.text().strip(), self.prio_combo.currentData()


# ---------------------------------------------------------------------------
# Диалог "Добавить навыки к заданию"
# ---------------------------------------------------------------------------

class AddSkillDialog(QDialog):
    """Современный диалог выбора навыков для привязки к заданию."""

    def __init__(self, task_type: int, existing_ids: set[int], db_file: str, parent=None):
        super().__init__(parent)
        self.task_type = task_type
        self.existing_ids = existing_ids
        self.db_file = db_file
        self.selected_skills: list[tuple[int, str, str]] = []

        self.setWindowTitle(f"Добавить навыки — Задание № {task_type}")
        remove_window_close_button(self)
        self.resize(780, 580)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        # Header card
        header_card = QFrame()
        header_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(header_card)
        hl = QHBoxLayout(header_card)
        hl.setContentsMargins(16, 12, 16, 12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(qta.icon("fa5s.tags", color=Theme.PRIMARY).pixmap(24, 24))
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        hl.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        h_title = QLabel(f"Выберите навыки для задания № {task_type}")
        h_title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        h_sub = QLabel("Отметьте необходимые микронавыки и укажите их приоритет для текущего задания")
        h_sub.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; border: none;")
        title_col.addWidget(h_title)
        title_col.addWidget(h_sub)
        hl.addLayout(title_col)
        hl.addStretch()

        new_skill_btn = QPushButton("Новый навык")
        new_skill_btn.setIcon(qta.icon("fa5s.plus", color=Theme.PRIMARY))
        new_skill_btn.setIconSize(QSize(13, 13))
        new_skill_btn.setCursor(Qt.PointingHandCursor)
        new_skill_btn.setStyleSheet(f"""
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
        new_skill_btn.clicked.connect(self._create_new_skill)
        hl.addWidget(new_skill_btn)

        layout.addWidget(header_card)

        # Filter and quick actions
        filter_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 Поиск навыка по названию...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 7px 12px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
        """)
        self.search_edit.textChanged.connect(self._filter_list)
        filter_row.addWidget(self.search_edit, 1)

        sel_all_btn = QPushButton("Выбрать все")
        sel_all_btn.setCursor(Qt.PointingHandCursor)
        sel_all_btn.setStyleSheet(self._subtle_btn_style())
        sel_all_btn.clicked.connect(lambda: self._set_all_checks(True))
        filter_row.addWidget(sel_all_btn)

        clear_all_btn = QPushButton("Снять все")
        clear_all_btn.setCursor(Qt.PointingHandCursor)
        clear_all_btn.setStyleSheet(self._subtle_btn_style())
        clear_all_btn.clicked.connect(lambda: self._set_all_checks(False))
        filter_row.addWidget(clear_all_btn)

        layout.addLayout(filter_row)

        # Main Table Card
        table_card = QFrame()
        table_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(table_card)
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(8, 8, 8, 8)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["", "ID", "Название навыка", "Приоритет"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 38)
        self.table.setColumnWidth(1, 60)
        self.table.setColumnWidth(3, 140)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.cellClicked.connect(self._on_table_cell_clicked)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {Theme.BG_PANEL};
                border: none;
                gridline-color: {Theme.DIVIDER};
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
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
        tl.addWidget(self.table)
        layout.addWidget(table_card, 1)

        # Footer actions
        footer = QHBoxLayout()
        self.count_label = QLabel("Найдено: 0")
        self.count_label.setStyleSheet(f"color: {Theme.TEXT_TERTIARY}; font-size: 12px;")
        footer.addWidget(self.count_label)
        footer.addStretch()

        cancel_btn = QPushButton("Отмена")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 20px;
                font-size: 13px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """)
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        add_btn = QPushButton("Добавить выбранные")
        add_btn.setIcon(qta.icon("fa5s.check", color="white"))
        add_btn.setIconSize(QSize(14, 14))
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 8px;
                padding: 8px 24px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
        """)
        add_btn.clicked.connect(self._add_selected)
        footer.addWidget(add_btn)

        layout.addLayout(footer)

        self._load_skills()

    def _subtle_btn_style(self):
        return f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_SECONDARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 12px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """

    def _load_skills(self):
        self.skills_data = []
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute(
                "SELECT skill_id, skill_name, priority FROM skills WHERE task_type = ? ORDER BY skill_name",
                (self.task_type,),
            )
            self.skills_data = c.fetchall()
            conn.close()
        except Exception as ex:
            print(f"Error loading skills: {ex}")

        self._render_table()

    def _render_table(self):
        search = self.search_edit.text().strip().lower()
        self.table.setRowCount(0)

        visible_count = 0
        for skill_id, skill_name, priority in self.skills_data:
            if search and search not in skill_name.lower():
                continue

            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setRowHeight(row, 36)

            # Checkbox. Локальный margin-left сужал виджет до ~21px и
            # обрезал индикатор справа — оставляем глобальный стиль.
            chk = QCheckBox()
            if skill_id in self.existing_ids:
                chk.setEnabled(False)
                chk.setToolTip("Этот навык уже привязан к заданию")
            self.table.setCellWidget(row, 0, chk)

            # ID
            id_item = QTableWidgetItem(str(skill_id))
            id_item.setTextAlignment(Qt.AlignCenter)
            id_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            id_item.setData(Qt.UserRole, skill_id)
            self.table.setItem(row, 1, id_item)

            # Name
            name_item = QTableWidgetItem(skill_name)
            name_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if skill_id in self.existing_ids:
                name_item.setForeground(QColor(Theme.TEXT_MUTED))
            self.table.setItem(row, 2, name_item)

            # Priority combo
            combo = QComboBox()
            for p in PRIORITY_VALUES:
                combo.addItem(p.capitalize(), p)
            p_val = (priority or "средний").lower()
            p_idx = combo.findData(p_val)
            if p_idx >= 0:
                combo.setCurrentIndex(p_idx)
            combo.setStyleSheet(f"""
                QComboBox {{
                    background-color: {Theme.BG_BASE};
                    border: 1px solid {Theme.BORDER};
                    border-radius: 6px;
                    padding: 2px 6px;
                    font-size: 12px;
                    color: {Theme.TEXT_PRIMARY};
                }}
            """)
            if skill_id in self.existing_ids:
                combo.setEnabled(False)
            self.table.setCellWidget(row, 3, combo)

            visible_count += 1

        self.count_label.setText(f"Найдено навыков: {visible_count}")

    def _filter_list(self):
        self._render_table()

    def _set_all_checks(self, checked: bool):
        for row in range(self.table.rowCount()):
            chk = self.table.cellWidget(row, 0)
            if chk and chk.isEnabled():
                chk.setChecked(checked)

    def _create_new_skill(self):
        dlg = SkillFormDialog(self, title="Новый навык", initial_priority="средний")
        if dlg.exec():
            name, priority = dlg.get_data()
            data_dir = db_write.data_dir_of(self.db_file)

            def _action() -> None:
                with db_guard.long_operation("добавление микронавыка"):
                    with db_write.transaction(self.db_file) as conn:
                        conn.execute(
                            "INSERT INTO skills (task_type, skill_name, priority,"
                            " reference_priority) VALUES (?, ?, ?, ?)",
                            (self.task_type, name, priority, priority),
                        )

            ok, result = run_db_write(
                self,
                "Добавление микронавыка…",
                _action,
                base_path=data_dir,
                title="Добавление микронавыка",
            )
            if not ok:
                text = db_write.explain(result, data_dir)
                if "UNIQUE" in str(result) or "уникаль" in str(result).lower():
                    text = "Навык с таким названием уже существует!"
                QMessageBox.critical(
                    self, "Ошибка", f"Не удалось сохранить навык: {text}"
                )
                return
            # Набор task_skills собирается с join по skills — правка
            # справочника меняет и его, поэтому сброс сразу после записи.
            ref_cache.invalidate(self.db_file)
            log_action(
                f"Добавлен микронавык «{name}» (задание №{self.task_type}, "
                f"приоритет {priority})"
            )
            self._load_skills()

    def _on_table_cell_clicked(self, row: int, col: int):
        if col != 3:
            chk = self.table.cellWidget(row, 0)
            if chk and chk.isEnabled():
                chk.setChecked(not chk.isChecked())

    def _add_selected(self):
        results = []
        for row in range(self.table.rowCount()):
            chk = self.table.cellWidget(row, 0)
            if chk and chk.isEnabled() and chk.isChecked():
                id_item = self.table.item(row, 1)
                name_item = self.table.item(row, 2)
                combo = self.table.cellWidget(row, 3)
                if id_item and name_item and combo:
                    s_id = int(id_item.text())
                    s_name = name_item.text()
                    s_prio = combo.currentData()
                    results.append((s_id, s_name, s_prio))

        if not results:
            QMessageBox.information(self, "Информация", "Отметьте хотя бы один навык флажком")
            return

        self.selected_skills = results
        self.accept()


# ---------------------------------------------------------------------------
# Диалог "Справочник навыков"
# ---------------------------------------------------------------------------

class ManageSkillsDialog(QDialog):
    """Справочник всех навыков: фильтр по заданию, добавление, редактирование, удаление."""

    def __init__(self, current_task_type: int, db_file: str, parent=None):
        super().__init__(parent)
        self.current_task_type = current_task_type
        self.db_file = db_file

        self.setWindowTitle(f"Справочник микронавыков {_state.oge_title}")
        remove_window_close_button(self)
        self.resize(900, 620)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        # Header card
        header_card = QFrame()
        header_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(header_card)
        hl = QHBoxLayout(header_card)
        hl.setContentsMargins(16, 12, 16, 12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(qta.icon("fa5s.book-open", color=Theme.PRIMARY).pixmap(24, 24))
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        hl.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        h_title = QLabel("Единый справочник микронавыков")
        h_title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        h_sub = QLabel("Управление базой знаний: создание, редактирование формулировок и приоритетов")
        h_sub.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; border: none;")
        title_col.addWidget(h_title)
        title_col.addWidget(h_sub)
        hl.addLayout(title_col)
        hl.addStretch()

        layout.addWidget(header_card)

        # Controls row
        ctrl_row = QHBoxLayout()

        task_lbl = QLabel("Задание:")
        task_lbl.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_SECONDARY};")
        ctrl_row.addWidget(task_lbl)

        self.task_filter_combo = QComboBox()
        self.task_filter_combo.addItem("Все задания", 0)
        for i in current_profile().task_numbers():
            self.task_filter_combo.addItem(f"Задание № {i}", i)
        idx = self.task_filter_combo.findData(current_task_type)
        if idx >= 0:
            self.task_filter_combo.setCurrentIndex(idx)
        self.task_filter_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 12px;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)
        self.task_filter_combo.currentIndexChanged.connect(self._load_skills)
        ctrl_row.addWidget(self.task_filter_combo)

        ctrl_row.addSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 Поиск по названию навыка...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 12px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
        """)
        self.search_edit.textChanged.connect(self._render_table)
        ctrl_row.addWidget(self.search_edit, 1)

        layout.addLayout(ctrl_row)

        # Table Card
        table_card = QFrame()
        table_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(table_card)
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(8, 8, 8, 8)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["ID", "№ Зад.", "Название микронавыка", "Приоритет", "Привязок"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 60)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(3, 120)
        self.table.setColumnWidth(4, 110)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {Theme.BG_PANEL};
                border: none;
                gridline-color: {Theme.DIVIDER};
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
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
        self.table.doubleClicked.connect(self._edit_selected)
        tl.addWidget(self.table)

        layout.addWidget(table_card, 1)

        # Action bar
        act_row = QHBoxLayout()

        add_btn = QPushButton("Новый навык")
        add_btn.setIcon(qta.icon("fa5s.plus", color=Theme.PRIMARY))
        add_btn.setIconSize(QSize(13, 13))
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                border: 1px solid {Theme.PRIMARY};
                border-radius: 8px;
                padding: 8px 16px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY};
                color: white;
            }}
        """)
        add_btn.clicked.connect(self._create_skill)
        act_row.addWidget(add_btn)

        edit_btn = QPushButton("Редактировать")
        edit_btn.setIcon(qta.icon("fa5s.edit", color=Theme.TEXT_PRIMARY))
        edit_btn.setIconSize(QSize(13, 13))
        edit_btn.setCursor(Qt.PointingHandCursor)
        edit_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 16px;
                font-size: 12px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """)
        edit_btn.clicked.connect(self._edit_selected)
        act_row.addWidget(edit_btn)

        del_btn = QPushButton("Удалить")
        del_btn.setIcon(qta.icon("fa5s.trash-alt", color=Theme.DANGER))
        del_btn.setIconSize(QSize(13, 13))
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.DANGER_LIGHT};
                color: {Theme.DANGER};
                border: 1px solid {Theme.DANGER};
                border-radius: 8px;
                padding: 8px 16px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {Theme.DANGER};
                color: white;
            }}
        """)
        del_btn.clicked.connect(self._delete_selected)
        act_row.addWidget(del_btn)

        act_row.addStretch()

        close_btn = QPushButton("Закрыть")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 24px;
                font-size: 12px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """)
        close_btn.clicked.connect(self.accept)
        act_row.addWidget(close_btn)

        layout.addLayout(act_row)

        self._load_skills()

    def _load_skills(self):
        t_type = self.task_filter_combo.currentData()
        self.raw_skills = []
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            # Счётчик показывает только активные задания: выключенные строки
            # остались в task_skills после импорта, «сироты» не в счёте.
            if t_type == 0:
                c.execute("""
                    SELECT s.skill_id, s.task_type, s.skill_name, s.priority,
                           (SELECT COUNT(*) FROM task_skills ts
                              JOIN tasks t ON t.image_path = ts.task_id
                             WHERE ts.skill_id = s.skill_id
                               AND COALESCE(t.active, 1) = 1)
                    FROM skills s
                    ORDER BY s.task_type, s.skill_name
                """)
            else:
                c.execute("""
                    SELECT s.skill_id, s.task_type, s.skill_name, s.priority,
                           (SELECT COUNT(*) FROM task_skills ts
                              JOIN tasks t ON t.image_path = ts.task_id
                             WHERE ts.skill_id = s.skill_id
                               AND COALESCE(t.active, 1) = 1)
                    FROM skills s
                    WHERE s.task_type = ?
                    ORDER BY s.skill_name
                """, (t_type,))
            self.raw_skills = c.fetchall()
            conn.close()
        except Exception as ex:
            print(f"Error loading dictionary: {ex}")

        self._render_table()

    def _render_table(self):
        search = self.search_edit.text().strip().lower()
        self.table.setRowCount(0)

        for skill_id, task_type, skill_name, priority, usage_count in self.raw_skills:
            if search and search not in skill_name.lower():
                continue

            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setRowHeight(row, 36)

            # ID
            id_item = QTableWidgetItem(str(skill_id))
            id_item.setTextAlignment(Qt.AlignCenter)
            id_item.setData(Qt.UserRole, skill_id)
            self.table.setItem(row, 0, id_item)

            # Task Type
            tt_item = QTableWidgetItem(f"№ {task_type}")
            tt_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 1, tt_item)

            # Name
            name_item = QTableWidgetItem(skill_name)
            self.table.setItem(row, 2, name_item)

            # Priority badge item
            prio_str = (priority or "средний").capitalize()
            prio_item = QTableWidgetItem(prio_str)
            prio_item.setTextAlignment(Qt.AlignCenter)
            bg, fg = get_priority_color(priority or "средний")
            prio_item.setBackground(QColor(bg))
            prio_item.setForeground(QColor(fg))
            self.table.setItem(row, 3, prio_item)

            # Usage
            u_item = QTableWidgetItem(f"{usage_count} зад.")
            u_item.setTextAlignment(Qt.AlignCenter)
            u_item.setForeground(QColor(Theme.TEXT_TERTIARY))
            self.table.setItem(row, 4, u_item)

            for it in (id_item, tt_item, name_item, prio_item, u_item):
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

    def _write_skill(self, message: str, sql: str, params: tuple):
        """Выполняет одну пишущую инструкцию по справочнику навыков.

        Запись идёт в фоновом потоке (:func:`run_db_write`): на школьной шаре
        ``commit`` иногда ждёт файловый сервер десятки секунд, и делать это в
        потоке интерфейса нельзя — окно перестаёт отвечать. Повторы на случай
        чужой короткой транзакции и сообщение с именем держателя — там же.
        """
        data_dir = db_write.data_dir_of(self.db_file)

        def _action() -> None:
            with db_guard.long_operation(message.lower()):
                with db_write.transaction(self.db_file) as conn:
                    conn.execute(sql, params)

        ok, result = run_db_write(
            self,
            f"{message}…",
            _action,
            base_path=data_dir,
            title=message,
        )
        if ok:
            return True, None
        return False, db_write.explain(result, data_dir)

    def _create_skill(self):
        t_type = self.task_filter_combo.currentData() or self.current_task_type or 1
        dlg = SkillFormDialog(self, title=f"Новый навык (Задание № {t_type})")
        if dlg.exec():
            name, priority = dlg.get_data()
            ok, error = self._write_skill(
                "Добавление микронавыка",
                "INSERT INTO skills (task_type, skill_name, priority, reference_priority) "
                "VALUES (?, ?, ?, ?)",
                (t_type, name, priority, priority),
            )
            if not ok:
                if "UNIQUE" in str(error) or "уникаль" in str(error).lower():
                    error = "Навык с таким названием уже существует!"
                QMessageBox.critical(self, "Ошибка", f"Ошибка создания: {error}")
                return
            # Набор task_skills собирается с join по skills — правка
            # справочника меняет и его, поэтому сброс сразу после записи.
            ref_cache.invalidate(self.db_file)
            log_action(
                f"Добавлен микронавык «{name}» (задание №{t_type}, "
                f"приоритет {priority})"
            )
            self._load_skills()

    def _edit_selected(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Внимание", "Выберите строку для редактирования")
            return

        skill_id = int(self.table.item(row, 0).text())
        current_name = self.table.item(row, 2).text()
        current_prio = self.table.item(row, 3).text()

        dlg = SkillFormDialog(self, title="Редактировать навык", initial_name=current_name, initial_priority=current_prio)
        if dlg.exec():
            new_name, new_prio = dlg.get_data()
            ok, error = self._write_skill(
                "Изменение микронавыка",
                "UPDATE skills SET skill_name = ?, priority = ? WHERE skill_id = ?",
                (new_name, new_prio, skill_id),
            )
            if not ok:
                if "UNIQUE" in str(error) or "уникаль" in str(error).lower():
                    error = "Навык с таким названием уже существует!"
                QMessageBox.critical(self, "Ошибка", f"Ошибка обновления: {error}")
                return
            # Набор task_skills собирается с join по skills — правка
            # справочника меняет и его, поэтому сброс сразу после записи.
            ref_cache.invalidate(self.db_file)
            log_action(
                f"Изменён микронавык «{current_name}» → «{new_name}» "
                f"(ID {skill_id}, приоритет {current_prio} → {new_prio})"
            )
            self._load_skills()

    def _delete_selected(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Внимание", "Выберите строку для удаления")
            return

        skill_id = int(self.table.item(row, 0).text())
        name = self.table.item(row, 2).text()
        usage = self.table.item(row, 4).text()

        msg = f"Удалить микронавык «{name}» из справочника?"
        if usage and not usage.startswith("0"):
            msg += f"\n\nВнимание: он привязан к {usage} — все связи будут безвозвратно удалены!"

        if QMessageBox.question(self, "Подтверждение удаления", msg, QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            data_dir = db_write.data_dir_of(self.db_file)

            def _action() -> None:
                # Обе таблицы меняются одной транзакцией: удаление связей и
                # самого навыка должно пройти целиком или не пройти вовсе.
                with db_guard.long_operation("удаление микронавыка"):
                    with db_write.transaction(self.db_file) as conn:
                        conn.execute(
                            "DELETE FROM task_skills WHERE skill_id = ?", (skill_id,)
                        )
                        conn.execute(
                            "DELETE FROM skills WHERE skill_id = ?", (skill_id,)
                        )

            ok, result = run_db_write(
                self,
                f"Удаление микронавыка «{name}»…",
                _action,
                base_path=data_dir,
                title="Удаление микронавыка",
            )
            if not ok:
                QMessageBox.critical(
                    self, "Ошибка удаления",
                    db_write.explain(result, data_dir),
                )
                return
            # Удаление рвёт связи task_skills — набор справочника сбрасываем.
            ref_cache.invalidate(self.db_file)
            log_action(
                f"Удалён микронавык «{name}» (ID {skill_id}), "
                f"связей с заданиями: {usage}"
            )
            self._load_skills()


