from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QFrame, QGraphicsDropShadowEffect, QDateEdit,
    QMessageBox, QSizePolicy, QAbstractSpinBox
)
from PySide6.QtGui import QColor

from app import _state
from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
from app.core.tasks_repository import get_task_filenames_by_level_and_task_number
from app.core.utils import Utils
from app.testing.oge_variant import OgeVariantWindow
from app.ui_qt.theme import Theme


def _shadow(widget):
    s = QGraphicsDropShadowEffect()
    s.setBlurRadius(Theme.CARD_SHADOW_BLUR)
    s.setOffset(0, 3)
    s.setColor(QColor(Theme.CARD_SHADOW_COLOR))
    widget.setGraphicsEffect(s)


class TestingView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.classes: dict = {}
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        center = QWidget()
        center.setStyleSheet("background: transparent;")
        center.setMaximumWidth(520)
        cl = QVBoxLayout(center)
        cl.setContentsMargins(20, 20, 20, 20)
        cl.setSpacing(16)

        header = QLabel("Тестирование — выбор ученика")
        header.setAlignment(Qt.AlignCenter)
        header.setStyleSheet(f"font-size: 20px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        cl.addWidget(header)

        card = QFrame()
        card.setObjectName("testing-card")
        card.setStyleSheet(f"""
            QFrame#testing-card {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 16px;
            }}
        """)
        _shadow(card)

        lo = QVBoxLayout(card)
        lo.setContentsMargins(24, 20, 24, 20)
        lo.setSpacing(10)

        self.class_combo = self._make_combo("Выберите класс:")
        lo.addWidget(self.class_combo)

        self.surname_combo = self._make_combo("Фамилия:")
        lo.addWidget(self.surname_combo)

        self.name_combo = self._make_combo("Имя:")
        lo.addWidget(self.name_combo)

        self.patronymic_combo = self._make_combo("Отчество:")
        lo.addWidget(self.patronymic_combo)

        date_row = QWidget()
        date_row.setStyleSheet("background: transparent;")
        drl = QHBoxLayout(date_row)
        drl.setContentsMargins(0, 0, 0, 0)
        date_label = QLabel("Дата теста:")
        date_label.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_SECONDARY}; font-weight: 500; background: transparent;")
        drl.addWidget(date_label)
        drl.addSpacing(12)

        self.date_edit = QDateEdit()
        self.date_edit.setDate(datetime.now())
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setReadOnly(True)
        self.date_edit.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.date_edit.setStyleSheet(f"""
            QDateEdit {{
                background-color: {Theme.BG_BASE}; border: 1px solid {Theme.BORDER};
                border-radius: 8px; padding: 6px 10px; font-size: 13px;
                color: {Theme.TEXT_PRIMARY}; selection-background-color: transparent;
            }}
        """)
        drl.addWidget(self.date_edit)
        drl.addStretch()
        lo.addWidget(date_row)

        self.start_btn = QPushButton("Приступить к тесту")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 10px;
                padding: 12px 40px; font-size: 14px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
            QPushButton:disabled {{
                background-color: {Theme.TEXT_MUTED}; color: {Theme.BG_PANEL};
            }}
        """)
        self.start_btn.clicked.connect(self._on_start)
        self.start_btn.setEnabled(False)
        btn_shadow = QGraphicsDropShadowEffect()
        btn_shadow.setBlurRadius(16)
        btn_shadow.setOffset(0, 4)
        btn_shadow.setColor(QColor("#302563EB"))
        self.start_btn.setGraphicsEffect(btn_shadow)
        lo.addWidget(self.start_btn, alignment=Qt.AlignCenter)

        self.back_btn = QPushButton("← На главную")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {Theme.PRIMARY};
                border: 1px solid {Theme.PRIMARY}; border-radius: 8px;
                padding: 8px 24px; font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_LIGHT};
            }}
        """)
        self.back_btn.clicked.connect(self._go_home)
        lo.addWidget(self.back_btn, alignment=Qt.AlignCenter)

        cl.addWidget(card)
        cl.addStretch()
        outer.addWidget(center, alignment=Qt.AlignCenter)

        self._load_classes()

        self.class_combo.combo.currentTextChanged.connect(self._on_class_changed)
        self.surname_combo.combo.currentTextChanged.connect(self._on_surname_changed)
        self.name_combo.combo.currentTextChanged.connect(self._on_name_changed)
        self.patronymic_combo.combo.currentTextChanged.connect(self._check_ready)

    def _make_combo(self, label: str):
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        lo = QVBoxLayout(w)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(4)
        lbl = QLabel(label)
        lbl.setStyleSheet(f"font-size: 14px; color: {Theme.TEXT_SECONDARY}; font-weight: 500; background: transparent;")
        lo.addWidget(lbl)
        combo = QComboBox()
        combo.setMinimumHeight(36)
        combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_BASE}; border: 1px solid {Theme.BORDER};
                border-radius: 8px; padding: 6px 12px; font-size: 14px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QComboBox:focus {{ border-color: {Theme.PRIMARY}; }}
            QComboBox::drop-down {{
                border: none; width: 30px;
            }}
            QComboBox::down-arrow {{
                image: none; border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 6px solid {Theme.TEXT_SECONDARY};
                margin-right: 8px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                selection-background-color: {Theme.PRIMARY_LIGHT};
                selection-color: {Theme.TEXT_PRIMARY};
            }}
        """)
        lo.addWidget(combo)
        w.combo = combo
        return w

    def _load_classes(self):
        self.class_combo.combo.blockSignals(True)
        self.surname_combo.combo.blockSignals(True)
        self.name_combo.combo.blockSignals(True)
        self.patronymic_combo.combo.blockSignals(True)

        db_path = os.path.join(_state.filepath, "database.db")
        self.classes = {}
        try:
            ay = _state.current_academic_year or None
            students = read_students_from_db(db_path, academic_year=ay)
            if not students and ay:
                students = read_students_from_db(db_path)
            for s in students:
                kl = s["klass"]
                if not kl:
                    continue
                is_ex = int(s.get("is_exam", 0) or 0)
                self.classes.setdefault(kl, {}).setdefault(s["lname"], []).append(
                    (s["fname"], s["och"], is_ex)
                )
        except Exception as ex:
            print(f"Ошибка загрузки учеников: {ex}")

        self.class_combo.combo.clear()
        self.class_combo.combo.addItem("")
        for cn in sorted(self.classes.keys()):
            self.class_combo.combo.addItem(cn)
        self.surname_combo.combo.clear()
        self.surname_combo.combo.addItem("")
        self.name_combo.combo.clear()
        self.name_combo.combo.addItem("")
        self.patronymic_combo.combo.clear()
        self.patronymic_combo.combo.addItem("")

        self.class_combo.combo.blockSignals(False)
        self.surname_combo.combo.blockSignals(False)
        self.name_combo.combo.blockSignals(False)
        self.patronymic_combo.combo.blockSignals(False)

    def _on_class_changed(self, text):
        if not text:
            self.surname_combo.combo.clear()
            self.name_combo.combo.clear()
            self.patronymic_combo.combo.clear()
            self._check_ready()
            return
        self.surname_combo.combo.clear()
        self.name_combo.combo.clear()
        self.patronymic_combo.combo.clear()
        self.surname_combo.combo.addItem("")
        self.name_combo.combo.addItem("")
        self.patronymic_combo.combo.addItem("")
        if text in self.classes:
            for sn in sorted(self.classes[text].keys()):
                is_ex = any(item[2] == 1 for item in self.classes[text][sn])
                display_sn = f"{sn} *" if is_ex else sn
                self.surname_combo.combo.addItem(display_sn)
        self._check_ready()

    def _on_surname_changed(self, text):
        if not text:
            self.name_combo.combo.clear()
            self.patronymic_combo.combo.clear()
            self._check_ready()
            return
        self.name_combo.combo.clear()
        self.patronymic_combo.combo.clear()
        self.name_combo.combo.addItem("")
        self.patronymic_combo.combo.addItem("")
        cn = self.class_combo.combo.currentText()
        clean_sn = text.rstrip(" *").strip()
        if cn in self.classes and clean_sn in self.classes[cn]:
            names = sorted(set(n for n, _, _ in self.classes[cn][clean_sn]))
            for n in names:
                self.name_combo.combo.addItem(n)
            students = self.classes[cn][clean_sn]
            if len(names) == 1 and len(students) == 1:
                self.name_combo.combo.setCurrentText(names[0])
        self._check_ready()

    def _on_name_changed(self, text):
        if not text:
            self.patronymic_combo.combo.clear()
            self._check_ready()
            return
        self.patronymic_combo.combo.clear()
        self.patronymic_combo.combo.addItem("")
        cn = self.class_combo.combo.currentText()
        sn = self.surname_combo.combo.currentText().rstrip(" *").strip()
        if cn in self.classes and sn in self.classes[cn] and text:
            pats = sorted(p for n, p, _ in self.classes[cn][sn] if n == text)
            for p in pats:
                self.patronymic_combo.combo.addItem(p)
            if len(pats) == 1:
                self.patronymic_combo.combo.setCurrentText(pats[0])
        self._check_ready()

    def _check_ready(self):
        ok = bool(
            self.class_combo.combo.currentText().strip()
            and self.surname_combo.combo.currentText().strip()
            and self.name_combo.combo.currentText().strip()
            and self.patronymic_combo.combo.currentText().strip()
        )
        self.start_btn.setEnabled(ok)

    def _on_start(self):
        cn = self.class_combo.combo.currentText().strip()
        sn = self.surname_combo.combo.currentText().rstrip(" *").strip()
        fn = self.name_combo.combo.currentText().strip()
        pt = self.patronymic_combo.combo.currentText().strip()
        date_str = self.date_edit.date().toString("yyyy-MM-dd")

        variant_number = self._generate_variant_number()
        self._prepare_test(cn, sn, fn, pt, variant_number, date_str)

        self._go_home()

        OgeVariantWindow()

    def _generate_variant_number(self):
        db_path = os.path.join(_state.filepath, "database.db")
        used_numbers = test_history_repo.used_variant_ids(db_path)
        while True:
            new_number = random.randint(1000000, 9999999)
            if new_number not in used_numbers:
                return new_number

    def _check_draft(self, cn, sn, fn, pt):
        student_key = f"{cn}_{sn}_{fn}_{pt}"
        try:
            utils = _state.utils or Utils(_state.filepath)
            sessions = utils.load_sessions()
            if student_key in sessions:
                reply = QMessageBox.question(
                    self, "Найден черновик",
                    f"У ученика {sn} есть незавершенный тест.\nПродолжить его выполнение?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if reply == QMessageBox.Yes:
                    saved = sessions[student_key]
                    _state.pending_test_data = {
                        "student": [cn, sn, fn, pt, str(saved["variant"]), str(saved["date"])],
                        "images": list(saved["images"]),
                    }
                    utils.filelog(f"Возобновление теста для {student_key}")
                    return True
                else:
                    utils.delete_student_session(student_key)
        except Exception as ex:
            print(f"Ошибка проверки черновика: {ex}")
        return False

    def _prepare_test(self, cn, sn, fn, pt, variant_number, date_str):
        if self._check_draft(cn, sn, fn, pt):
            return

        db_path = os.path.join(_state.filepath, "database.db")

        student_info = (cn, sn, fn, pt)
        uch_level, student_id = self._find_uch_record(student_info, db_path)

        student_skills = {}
        if student_id is not None:
            student_skills = self._get_student_skills(student_id, db_path)

        if uch_level is not None:
            level = uch_level
            all_files_by_task = {}
            for i in range(1, 11):
                directory_path = os.path.join(_state.filepath, str(i))
                files_list = []
                if os.path.exists(directory_path):
                    files_list = [f for f in os.listdir(directory_path) if os.path.isfile(os.path.join(directory_path, f))]
                f_zad = get_task_filenames_by_level_and_task_number(_state.filepath, level, i)
                z1 = list(set(f_zad) & set(files_list))
                all_files_by_task[i] = (directory_path, z1, files_list)

            all_filenames = []
            for i, (_, z1, _) in all_files_by_task.items():
                all_filenames.extend(z1)
            preloaded_skills = self._batch_get_task_skills(all_filenames, level, db_path)

            p = []
            for i in range(1, 11):
                directory_path, z1, files_list = all_files_by_task[i]
                if not z1:
                    if files_list:
                        p.append(os.path.join(directory_path, random.choice(files_list)))
                    continue

                files_with_weights = [(os.path.join(directory_path, fn), fn) for fn in z1]
                selected_file = self._weighted_choice_with_skills(
                    files_with_weights, student_skills, db_path, i, preloaded_skills
                )
                if selected_file:
                    p.append(selected_file)

            _state.pending_test_data = {
                "student": [cn, sn, fn, pt, str(variant_number), date_str],
                "images": list(p),
            }

    def _find_uch_record(self, uch_info, db_path):
        if not os.path.exists(db_path):
            return None, None
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute(
                "SELECT level, id FROM students "
                "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                "AND COALESCE(och, '') = ? LIMIT 1",
                uch_info,
            )
            row = c.fetchone()
            conn.close()
            return row if row else (None, None)
        except Exception as ex:
            print(f"Ошибка поиска ученика: {ex}")
            return None, None

    def _get_student_skills(self, student_id, db_path):
        if not os.path.exists(db_path):
            return {}
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
            row = c.fetchone()
            conn.close()
            if row and row[0]:
                return json.loads(row[0])
        except Exception as ex:
            print(f"Ошибка получения навыков ученика: {ex}")
        return {}

    def _batch_get_task_skills(self, filenames, task_type, db_path):
        if not os.path.exists(db_path) or not filenames:
            return {}
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            task_ids = [f"{task_type}/{fn}" for fn in filenames]
            placeholders = ",".join(["?"] * len(task_ids))
            c.execute(
                f"""
                SELECT ts.task_id, ts.skill_id, ts.weight, s.priority
                FROM task_skills ts
                JOIN skills s ON ts.skill_id = s.skill_id
                WHERE ts.task_id IN ({placeholders})
                """,
                task_ids,
            )
            rows = c.fetchall()
            conn.close()
            result = {}
            for task_id, skill_id, weight, priority in rows:
                result.setdefault(task_id, []).append((skill_id, weight, priority))
            return result
        except Exception as ex:
            print(f"Ошибка получения навыков заданий: {ex}")
        return {}

    def _weighted_choice_with_skills(self, files_with_weights, student_skills, db_path, task_type, preloaded_skills):
        if not files_with_weights:
            return None

        PRIORITY_COEFFICIENTS = {
            "высокий": 1.5,
            "средний": 1.0,
            "низкий": 0.5,
        }

        if not os.path.exists(db_path):
            return random.choice(files_with_weights)[0]

        file_scores = []
        for filepath_item, filename in files_with_weights:
            task_id = f"{task_type}/{filename}"
            task_skills = preloaded_skills.get(task_id, [])
            if not task_skills:
                file_scores.append((filepath_item, 1.0))
                continue
            total_priority = 0.0
            for skill_id, skill_weight, skill_priority in task_skills:
                student_skill_value = student_skills.get(str(skill_id), 0.0)
                priority_coeff = PRIORITY_COEFFICIENTS.get(skill_priority, 1.0)
                priority = (1.0 - student_skill_value) * skill_weight * priority_coeff
                total_priority += priority
            final_weight = max(0.1, total_priority / len(task_skills)) if task_skills else 1.0
            file_scores.append((filepath_item, final_weight))

        total_weight = sum(w for _, w in file_scores)
        if total_weight == 0:
            return random.choice([f for f, _ in file_scores])
        r = random.uniform(0, total_weight)
        cumulative = 0
        for filepath_item, weight in file_scores:
            cumulative += weight
            if r <= cumulative:
                return filepath_item
        return file_scores[-1][0]

    def _load_students(self):
        self.class_combo.combo.blockSignals(True)
        self.surname_combo.combo.blockSignals(True)
        self.name_combo.combo.blockSignals(True)
        self.patronymic_combo.combo.blockSignals(True)
        self._load_classes()
        self.class_combo.combo.setCurrentIndex(0)
        self.surname_combo.combo.setCurrentIndex(0)
        self.name_combo.combo.setCurrentIndex(0)
        self.patronymic_combo.combo.setCurrentIndex(0)
        self.class_combo.combo.blockSignals(False)
        self.surname_combo.combo.blockSignals(False)
        self.name_combo.combo.blockSignals(False)
        self.patronymic_combo.combo.blockSignals(False)
        self.start_btn.setEnabled(False)

    def _go_home(self):
        parent_w = self.window()
        if parent_w and hasattr(parent_w, 'stacked'):
            parent_w.stacked.setCurrentWidget(parent_w.chart_panel)
