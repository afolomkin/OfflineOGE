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


