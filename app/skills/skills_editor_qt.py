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


def skill_stats_path() -> str:
    """Единый путь к ``skill_stats.json`` для редактора и генератора графиков.

    Файл пишет расчёт статистики (``StatsCalculationDialog``) и читают
    визуализация редактора и генератор графиков. Раньше путь считался в двух
    местах по-разному: редактор — от ``__file__``, генератор — от
    ``sys.executable`` при ``sys.frozen``. В собранном exe это разные
    каталоги, и сохранённая статистика не находилась.

    Dev: рядом с исходниками пакета (``app/skill_stats.json``).
    Frozen: рядом с ``.exe`` — ``__file__`` внутри PyInstaller указывает
    во временный каталог распаковки, который удаляется при выходе.

    Реализация живёт в :mod:`app.skills.skill_charts` — единственном месте,
    которое читает этот файл; здесь оставлен прежний публичный алиас.
    """
    from app.skills.skill_charts import skill_stats_path as _chart_stats_path

    return _chart_stats_path()


def _shadow(widget, blur=Theme.CARD_SHADOW_BLUR, offset_y=3):
    """Добавляет мягкую карточную тень."""
    s = QGraphicsDropShadowEffect()
    s.setBlurRadius(blur)
    s.setOffset(0, offset_y)
    s.setColor(QColor(Theme.CARD_SHADOW_COLOR))
    widget.setGraphicsEffect(s)


PRIORITY_WEIGHTS = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
PRIORITY_VALUES = ["низкий", "средний", "высокий"]
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".bmp")


def weight_to_category(weight: float) -> str:
    if weight < 0.4:
        return "низкий"
    elif weight < 0.7:
        return "средний"
    return "высокий"


def category_to_weight(cat: str) -> float:
    return PRIORITY_WEIGHTS.get(str(cat).lower(), 0.6)


def get_priority_color(cat: str) -> tuple[str, str]:
    """Возвращает (bg_color, fg_color) для бейджа приоритета."""
    c = str(cat).lower()
    if c == "высокий":
        return "#FEE2E2", "#DC2626"  # Мягкий красный
    elif c == "средний":
        return "#FEF3C7", "#D97706"  # Мягкий янтарный
    return "#DBEAFE", "#2563EB"      # Мягкий синий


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


# ---------------------------------------------------------------------------
# Диалог "Копировать из другого файла"
# ---------------------------------------------------------------------------

class CopyFromFileDialog(QDialog):
    """Диалог копирования списка навыков из любого другого файла заданий."""

    def __init__(self, task_type: int, current_file: str, image_base: str, db_file: str, parent=None):
        super().__init__(parent)
        self.task_type = task_type
        self.current_file = current_file
        self.image_base = image_base
        self.db_file = db_file
        self.copied_skills: list[tuple[int, str, float]] = []

        self.setWindowTitle(f"Копировать навыки из задания № {task_type}")
        remove_window_close_button(self)
        self.resize(860, 580)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet(f"QSplitter::handle {{ background-color: {Theme.DIVIDER}; width: 2px; }}")

        # Left: file list card
        left_card = QFrame()
        left_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(left_card)
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)

        lbl = QLabel(f"Файлы задания № {task_type} (новые сверху):")
        lbl.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        ll.addWidget(lbl)

        self.file_list = QListWidget()
        self.file_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QListWidget::item {{ padding: 6px 10px; border-radius: 4px; }}
            QListWidget::item:selected {{ background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY}; font-weight: bold; }}
        """)
        self.file_list.currentRowChanged.connect(self._on_file_changed)
        ll.addWidget(self.file_list)

        splitter.addWidget(left_card)

        # Right: Preview & skills preview card
        right_card = QFrame()
        right_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(right_card)
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)

        prev_title = QLabel("Предпросмотр файла:")
        prev_title.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        rl.addWidget(prev_title)

        self.img_label = QLabel("Выберите файл")
        self.img_label.setAlignment(Qt.AlignCenter)
        self.img_label.setMinimumHeight(200)
        self.img_label.setStyleSheet(f"""
            QLabel {{
                background-color: {Theme.BG_CARD};
                border: 1px dashed {Theme.BORDER};
                border-radius: 8px;
                color: {Theme.TEXT_TERTIARY};
            }}
        """)
        rl.addWidget(self.img_label, 1)

        skills_title = QLabel("Навыки выбранного файла:")
        skills_title.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        rl.addWidget(skills_title)

        self.skills_list = QListWidget()
        self.skills_list.setFixedHeight(120)
        self.skills_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {Theme.BG_CARD};
                border: 1px solid {Theme.BORDER};
                border-radius: 6px;
                font-size: 12px;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)
        rl.addWidget(self.skills_list)

        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 5)

        layout.addWidget(splitter, 1)

        # Footer actions
        footer = QHBoxLayout()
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

        copy_btn = QPushButton("Скопировать навыки")
        copy_btn.setIcon(qta.icon("fa5s.copy", color="white"))
        copy_btn.setIconSize(QSize(14, 14))
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.setStyleSheet(f"""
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
        copy_btn.clicked.connect(self._do_copy)
        footer.addWidget(copy_btn)

        layout.addLayout(footer)

        self._load_files()

    def _load_files(self):
        storage = TaskStorage(self.image_base)
        entries = storage.task_files(self.task_type)
        # Файлы выключенных заданий в выбор не попадают: копировать навыки
        # нужно с задания, которое реально участвует в работе.
        active_names = active_task_filenames(self.image_base)
        if active_names is not None:
            entries = [
                (name, full) for name, full in entries if name in active_names
            ]
        files_by_name = {name: full for name, full in entries}
        all_files = [
            name
            for name in files_by_name
            if name.lower().endswith(IMAGE_EXTENSIONS)
        ]
        all_files.sort(
            key=lambda f: os.path.getmtime(files_by_name[f]), reverse=True
        )

        for fname in all_files:
            item = QListWidgetItem(fname)
            if fname == self.current_file:
                item.setText(f"{fname} (текущий)")
                item.setForeground(QColor(Theme.TEXT_MUTED))
            item.setData(Qt.UserRole, fname)
            self.file_list.addItem(item)

        if self.file_list.count() > 0:
            self.file_list.setCurrentRow(0)

    def _on_file_changed(self, row: int):
        if row < 0:
            return
        fname = self.file_list.item(row).data(Qt.UserRole)
        path = TaskStorage(self.image_base).resolve_abs(
            f"{self.task_type}/{fname}"
        ) or os.path.join(self.image_base, str(self.task_type), fname)

        # Image preview
        if os.path.exists(path):
            pix = QPixmap(path)
            if not pix.isNull():
                self.img_label.setPixmap(pix.scaled(400, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.img_label.setText("Не удалось загрузить картинку")
        else:
            self.img_label.setText("Файл не найден")

        # Load skills for this file
        self.skills_list.clear()
        target_id = f"{self.task_type}/{fname}"
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute("""
                SELECT s.skill_id, s.skill_name, ts.weight
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id = ?
                ORDER BY s.skill_name
            """, (target_id,))
            rows = c.fetchall()
            conn.close()

            if not rows:
                self.skills_list.addItem("(нет привязанных навыков)")
            else:
                for s_id, s_name, weight in rows:
                    cat = weight_to_category(weight)
                    self.skills_list.addItem(f"• {s_name} [{cat}]")
        except Exception as ex:
            self.skills_list.addItem(f"Ошибка: {ex}")

    def _do_copy(self):
        row = self.file_list.currentRow()
        if row < 0:
            QMessageBox.information(self, "Внимание", "Выберите файл-источник")
            return

        fname = self.file_list.item(row).data(Qt.UserRole)
        if fname == self.current_file:
            QMessageBox.information(self, "Внимание", "Нельзя скопировать из текущего файла")
            return

        source_id = f"{self.task_type}/{fname}"
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute("""
                SELECT s.skill_id, s.skill_name, ts.weight
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id = ?
                ORDER BY s.skill_name
            """, (source_id,))
            rows = c.fetchall()
            conn.close()

            if not rows:
                QMessageBox.information(self, "Информация", f"У файла {fname} нет привязанных навыков")
                return

            self.copied_skills = rows
            self.accept()
        except Exception as ex:
            QMessageBox.critical(self, "Ошибка", f"Ошибка чтения навыков: {ex}")


# ---------------------------------------------------------------------------
# Диалог "Расчёт статистики"
# ---------------------------------------------------------------------------

class StatsCalculationDialog(QDialog):
    """Диалог запуска расчёта статистики микронавыков по истории тестов."""

    def __init__(self, db_file: str, output_file: str, parent=None):
        super().__init__(parent)
        self.db_file = db_file
        self.output_file = output_file

        self.setWindowTitle("Параметры расчёта статистики навыков")
        remove_window_close_button(self)
        self.setFixedSize(500, 360)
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
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 18, 18, 18)
        cl.setSpacing(12)

        lbl = QLabel("Расчёт освоения навыков на основе истории тестирования")
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        cl.addWidget(lbl)

        # Class selection
        class_row = QHBoxLayout()
        c_lbl = QLabel("Класс:")
        c_lbl.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_SECONDARY}; border: none;")
        class_row.addWidget(c_lbl)

        self.class_combo = QComboBox()
        self.class_combo.addItem("Все классы")
        _classes_for_default = []
        _year = str(getattr(_state, "current_academic_year", "") or "").strip() or None
        try:
            for cls in test_history_repo.existing_classes(self.db_file, _year):
                if cls and cls not in ["Все классы"]:
                    self.class_combo.addItem(cls)
                    _classes_for_default.append(cls)
        except Exception:
            pass
        # По умолчанию выбираем 9а (или первый 9-й)
        if _classes_for_default:
            from app.stats.scope import pick_default_class
            _def = pick_default_class(_classes_for_default)
            if _def:
                self.class_combo.setCurrentText(_def)
        self.class_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)
        class_row.addWidget(self.class_combo, 1)
        cl.addLayout(class_row)

        # Date range — по умолчанию период вывода данных из админ-настроек.
        from app.stats import scope as _scope

        _period_start, _period_end = _scope.admin_period()

        date_row1 = QHBoxLayout()
        d1_lbl = QLabel("С даты:")
        d1_lbl.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_SECONDARY}; border: none;")
        date_row1.addWidget(d1_lbl)

        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDate(
            QDate(_period_start.year, _period_start.month, _period_start.day)
        )
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setStyleSheet(f"""
            QDateEdit {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)
        date_row1.addWidget(self.start_date_edit, 1)
        cl.addLayout(date_row1)

        date_row2 = QHBoxLayout()
        d2_lbl = QLabel("По дату:")
        d2_lbl.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_SECONDARY}; border: none;")
        date_row2.addWidget(d2_lbl)

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDate(
            QDate(_period_end.year, _period_end.month, _period_end.day)
        )
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setStyleSheet(f"""
            QDateEdit {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)
        date_row2.addWidget(self.end_date_edit, 1)
        cl.addLayout(date_row2)

        layout.addWidget(card)

        # Buttons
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

        run_btn = QPushButton("Запустить расчёт")
        run_btn.setIcon(qta.icon("fa5s.play", color="white"))
        run_btn.setIconSize(QSize(13, 13))
        run_btn.setCursor(Qt.PointingHandCursor)
        run_btn.setStyleSheet(f"""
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
        run_btn.clicked.connect(self._run_calc)
        btn_row.addWidget(run_btn)

        layout.addLayout(btn_row)

    def _run_calc(self):
        sel_class = self.class_combo.currentText()
        s_date = self.start_date_edit.date().toString("yyyy-MM-dd")
        e_date = self.end_date_edit.date().toString("yyyy-MM-dd")

        stats = {i: {} for i in current_profile().task_numbers()}
        processed = 0
        skipped = 0
        filtered = 0

        try:
            records = list(
                test_history_repo.iter_records(
                    self.db_file,
                    academic_year=str(
                        getattr(_state, "current_academic_year", "") or ""
                    ).strip()
                    or None,
                )
            )
            if not records:
                QMessageBox.warning(self, "Внимание", "В базе нет записей истории тестирования")
                return

            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()

            for record in records:
                rec_date = str(record.get("test_date", "")).strip()
                rec_class = str(record.get("klass", "")).strip()

                if s_date and rec_date < s_date:
                    filtered += 1
                    continue
                if e_date and rec_date > e_date:
                    filtered += 1
                    continue
                if sel_class != "Все классы" and rec_class != sel_class:
                    filtered += 1
                    continue

                processed += 1

                tasks = (
                    record.get("tasks")
                    if isinstance(record.get("tasks"), dict)
                    else {}
                )
                for task_num, task_data in tasks.items():
                    if not isinstance(task_data, dict):
                        continue
                    fname = str(task_data.get("image", "") or "").strip()
                    if not fname:
                        continue
                    try:
                        task_type = int(fname.split("_")[0])
                        if task_type < 1:
                            continue
                    except (ValueError, IndexError):
                        continue

                    task_id = f"{task_type}/{fname}"
                    c.execute("SELECT skill_id FROM task_skills WHERE task_id = ?", (task_id,))
                    skill_rows = c.fetchall()

                    if not skill_rows:
                        skipped += 1
                        continue

                    is_solved = int(task_data.get("is_solved", 0) or 0) == 1
                    stats.setdefault(task_type, {})
                    for (skill_id,) in skill_rows:
                        if skill_id not in stats[task_type]:
                            stats[task_type][skill_id] = [0, 0]
                        if is_solved:
                            stats[task_type][skill_id][0] += 1
                        else:
                            stats[task_type][skill_id][1] += 1

            conn.close()

            with open(self.output_file, "w", encoding="utf-8") as f:
                json.dump(stats, f, ensure_ascii=False, indent=2)

            QMessageBox.information(
                self,
                "Расчёт завершён",
                f"Обработано тестов: {processed}\n"
                f"Отфильтровано: {filtered}\n"
                f"Заданий без навыков: {skipped}\n\n"
                f"Статистика успешно сохранена в:\n{self.output_file}",
            )
            self.accept()

        except Exception as ex:
            QMessageBox.critical(self, "Ошибка расчёта", str(ex))


# ---------------------------------------------------------------------------
# Диалог "Визуализация статистики" (Plotly)
# ---------------------------------------------------------------------------

class VisualizationDialog(QDialog):
    """Современный диалог выбора интерактивных графиков Plotly."""

    def __init__(self, stats_file: str, db_file: str, parent=None):
        super().__init__(parent)
        self.stats_file = stats_file
        self.db_file = db_file

        self.setWindowTitle("Интерактивная визуализация микронавыков")
        remove_window_close_button(self)
        self.resize(680, 580)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        # Header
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
        icon_lbl.setPixmap(qta.icon("fa5s.chart-pie", color=Theme.PRIMARY).pixmap(24, 24))
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        hl.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        h_title = QLabel("Визуальная аналитика освоения навыков")
        h_title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        h_sub = QLabel("Построение интерактивных диаграмм в браузере (Plotly)")
        h_sub.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; border: none;")
        title_col.addWidget(h_title)
        title_col.addWidget(h_sub)
        hl.addLayout(title_col)
        hl.addStretch()

        layout.addWidget(header_card)

        # Tasks selection card
        task_card = QFrame()
        task_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(task_card)
        tcl = QVBoxLayout(task_card)
        tcl.setContentsMargins(16, 12, 16, 12)
        tcl.setSpacing(8)

        t_lbl = QLabel("Включить в отчёт задания:")
        t_lbl.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        tcl.addWidget(t_lbl)

        t_row = QHBoxLayout()
        self.task_checks = {}
        for i in current_profile().task_numbers():
            chk = QCheckBox(str(i))
            chk.setChecked(True)
            chk.setStyleSheet(f"""
                QCheckBox {{
                    font-size: 12px;
                    font-weight: bold;
                    color: {Theme.TEXT_PRIMARY};
                    border: none;
                }}
            """)
            t_row.addWidget(chk)
            self.task_checks[i] = chk
        tcl.addLayout(t_row)

        layout.addWidget(task_card)

        # Viz type card
        viz_card = QFrame()
        viz_card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(viz_card)
        vl = QVBoxLayout(viz_card)
        vl.setContentsMargins(16, 12, 16, 12)
        vl.setSpacing(8)

        v_lbl = QLabel("Выберите тип визуализации:")
        v_lbl.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; border: none;")
        vl.addWidget(v_lbl)

        self.viz_types = [
            ("sunburst_hierarchy", "☀️ Sunburst — Иерархия заданий и навыков"),
            ("sunburst_success", "🎯 Sunburst — Успешность по навыкам"),
            ("multi_donut", "🍩 Multi-Donut — Многоуровневые кольца"),
            ("skills_heatmap", "🔥 Heatmap — Тепловая карта освоения"),
            ("progress_bars", "📊 Progress Bars — Прогресс по блокам заданий"),
            ("radar_success", "🕸 Radar — Паутинка освоения микронавыков"),
            ("treemap_skills", "📦 Treemap — Древовидная карта микронавыков"),
            ("summary_dashboard", "📋 Сводный интерактивный дашборд"),
        ]

        self.viz_radios = []
        for code, label_text in self.viz_types:
            rb = QRadioButton(label_text)
            rb.setStyleSheet(f"""
                QRadioButton {{
                    font-size: 13px;
                    color: {Theme.TEXT_PRIMARY};
                    padding: 2px;
                    border: none;
                }}
            """)
            if code == "sunburst_hierarchy":
                rb.setChecked(True)
            vl.addWidget(rb)
            self.viz_radios.append((code, rb))

        layout.addWidget(viz_card, 1)

        # Buttons
        footer = QHBoxLayout()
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

        build_btn = QPushButton("Построить график в браузере")
        build_btn.setIcon(qta.icon("fa5s.external-link-alt", color="white"))
        build_btn.setIconSize(QSize(13, 13))
        build_btn.setCursor(Qt.PointingHandCursor)
        build_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 8px;
                padding: 10px 24px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
        """)
        build_btn.clicked.connect(self._build_chart)
        footer.addWidget(build_btn)

        layout.addLayout(footer)

    def _build_chart(self):
        selected_tasks = [t for t, chk in self.task_checks.items() if chk.isChecked()]
        if not selected_tasks:
            QMessageBox.warning(self, "Внимание", "Выберите хотя бы одно задание")
            return

        selected_viz = "sunburst_hierarchy"
        for code, rb in self.viz_radios:
            if rb.isChecked():
                selected_viz = code
                break

        # Построение вынесено в app.skills.skill_charts (Plotly, без Tk).
        try:
            from app.skills.skill_charts import ChartError, build_chart

            path = build_chart(
                os.path.dirname(self.db_file),
                selected_tasks,
                selected_viz,
                show_percent=True,
                stats_path=self.stats_file,
            )
        except ChartError as ex:
            QMessageBox.warning(self, "Визуализация", str(ex))
            return
        except Exception as ex:
            QMessageBox.critical(self, "Ошибка визуализации", f"Не удалось сгенерировать график: {ex}")
            return

        answer = QMessageBox.question(
            self,
            "Готово",
            f"График сохранён: {path}\n\nОткрыть в браузере?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            webbrowser.open(path)

        self.accept()


# ---------------------------------------------------------------------------
# Диалог "Диагностика путей"
# ---------------------------------------------------------------------------

class DiagnosticsDialog(QDialog):
    """Диагностика файловых путей и базы данных."""

    def __init__(self, image_base: str, db_file: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Диагностика путей и папок заданий")
        remove_window_close_button(self)
        self.resize(740, 520)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        _shadow(card)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)

        text_edit = QTextEdit()
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet(f"""
            QTextEdit {{
                background-color: {Theme.BG_CARD};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                font-family: Consolas, monospace;
                font-size: 12px;
                color: {Theme.TEXT_PRIMARY};
                padding: 10px;
            }}
        """)

        lines = [
            "=== Диагностика путей и папок заданий ===",
            f"Текущая рабочая папка (cwd): {os.getcwd()}",
            f"Базовый каталог (_state.filepath): {image_base}",
            f"Файл базы данных: {db_file}",
            f"База существует: {os.path.exists(db_file)}",
            "",
            "Состояние папок заданий:"
        ]

        total_imgs = 0
        storage = TaskStorage(image_base)
        for i in current_profile().task_numbers():
            folder = storage.existing_task_dir(i)
            entries = storage.task_files(i)
            if entries or os.path.isdir(folder):
                try:
                    imgs = [
                        name
                        for name, _full in entries
                        if name.lower().endswith(IMAGE_EXTENSIONS)
                    ]
                    cnt = len(imgs)
                    total_imgs += cnt
                    lines.append(f"  [Задание № {i:2d}] {cnt:4d} изображений | Путь: {folder}")
                except Exception as ex:
                    lines.append(f"  [Задание № {i:2d}] ОШИБКА ДОСТУПА: {ex}")
            else:
                lines.append(f"  [Задание № {i:2d}] ПАПКА НЕ НАЙДЕНА: {folder}")

        lines.append("")
        lines.append(f"Всего файлов заданий обнаружено: {total_imgs}")

        # Check skills count
        try:
            conn = sqlite3.connect(db_file)
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM skills")
            sc = c.fetchone()[0]
            c.execute("SELECT COUNT(*) FROM task_skills")
            tsc = c.fetchone()[0]
            conn.close()
            lines.append(f"Записей в таблице skills: {sc}")
            lines.append(f"Связей в таблице task_skills: {tsc}")
        except Exception as ex:
            lines.append(f"Ошибка проверки базы данных: {ex}")

        text_edit.setPlainText("\n".join(lines))
        cl.addWidget(text_edit)
        layout.addWidget(card, 1)

        close_btn = QPushButton("Закрыть")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.BG_PANEL};
                color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 8px 24px;
                font-size: 13px;
            }}
            QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
        """)
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn, alignment=Qt.AlignRight)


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
