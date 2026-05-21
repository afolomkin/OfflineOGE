import os
import sys
import json
import sqlite3
import random
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit,
    QPushButton, QFrame, QMessageBox, QApplication, QGraphicsDropShadowEffect
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QFont, QColor

from app import _state
from app.core.tasks_repository import get_task_filenames_by_level_and_task_number
from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
from qapp.ui_qt.theme import Theme
from qapp.testing.oge_variant import OgeVariantWindow


class TrainingWindow(QWidget):
    """Окно режима «Тестирование» — выбор класса/ученика, варианта и запуск OgeVariantWindow для конкретного ученика."""

    def __init__(self, parent=None):
        super().__init__()
        self.parent_window = parent
        self.setWindowTitle("Выбор параметров тестирования")
        self.resize(360, 370)
        
        # Center window on screen
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - self.width()) // 2, (screen.height() - self.height()) // 2)

        # Set palette and styling matching light theme
        self.setStyleSheet(f"""
            QWidget {{
                background-color: {Theme.BG_BASE};
                font-family: {Theme.FONT_FAMILY};
                color: {Theme.TEXT_PRIMARY};
            }}
            QLabel {{
                font-size: 13px;
                font-weight: bold;
                color: {Theme.TEXT_SECONDARY};
                background: transparent;
            }}
            QLineEdit {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 13px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{
                border: 1px solid {Theme.PRIMARY};
            }}
            QComboBox {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 4px 10px;
                min-height: 24px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QComboBox:focus {{
                border: 1px solid {Theme.PRIMARY};
            }}
            QComboBox::drop-down {{
                border: none;
                width: 24px;
            }}
            QComboBox::down-arrow {{
                image: none;
                border-width: 5px 5px 0 5px;
                border-style: solid;
                border-color: {Theme.TEXT_TERTIARY} transparent transparent transparent;
                margin-right: 8px;
            }}
            QComboBox QAbstractItemView {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                selection-background-color: {Theme.PRIMARY_LIGHT};
                selection-color: {Theme.PRIMARY};
                outline: none;
                padding: 4px;
            }}
            QComboBox QAbstractItemView::item {{
                padding: 6px 10px;
                border-radius: 4px;
                color: {Theme.TEXT_SECONDARY};
            }}
            QComboBox QAbstractItemView::item:hover {{
                background-color: #F1F5F9;
                color: {Theme.TEXT_PRIMARY};
            }}
        """)

        # Main Layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Premium Card Frame
        card = QFrame(self)
        card.setObjectName("card")
        card.setStyleSheet(f"""
            QFrame#card {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        
        # Add Drop Shadow
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(15)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor("#0000000D")) # soft slate shadow
        card.setGraphicsEffect(shadow)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(15, 12, 15, 12)
        card_layout.setSpacing(8)

        # Header Title
        title_label = QLabel("Параметры тестирования", card)
        title_label.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY}; margin-bottom: 6px;")
        card_layout.addWidget(title_label, alignment=Qt.AlignCenter)

        # Load students and classes
        self.db_path = os.path.join(_state.filepath, "database.db")
        self.classes = self._read_classes_from_db(self.db_path)

        def add_row(label_text, widget):
            row = QWidget(card)
            row.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            
            lbl = QLabel(label_text, row)
            lbl.setFixedWidth(85)
            lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            
            row_layout.addWidget(lbl)
            row_layout.addWidget(widget)
            card_layout.addWidget(row)

        # 1. Class
        self.class_combobox = QComboBox(card)
        self.class_combobox.addItems(sorted(self.classes.keys()))
        self.class_combobox.currentTextChanged.connect(self.update_surname_list)
        add_row("Класс:", self.class_combobox)

        # 2. Surname
        self.surname_combobox = QComboBox(card)
        self.surname_combobox.currentTextChanged.connect(self.update_name_list)
        add_row("Фамилия:", self.surname_combobox)

        # 3. Name
        self.name_combobox = QComboBox(card)
        self.name_combobox.currentTextChanged.connect(self.update_patronymic_list)
        add_row("Имя:", self.name_combobox)

        # 4. Patronymic
        self.patronymic_combobox = QComboBox(card)
        add_row("Отчество:", self.patronymic_combobox)

        # 5. Test Date
        self.date_input = QLineEdit(card)
        self.date_input.setText(datetime.now().strftime("%Y-%m-%d"))
        add_row("Дата теста:", self.date_input)

        card_layout.addSpacing(6)

        # 6. Action Button
        self.start_btn = QPushButton("Приступить к тесту", card)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white;
                border: none;
                border-radius: 10px;
                padding: 10px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
            QPushButton:pressed {{
                background-color: #1E3A8A;
            }}
        """)
        self.start_btn.clicked.connect(self.on_start_test)
        card_layout.addWidget(self.start_btn)

        layout.addWidget(card)

        # Triggers initial load
        if self.class_combobox.count() > 0:
            self.update_surname_list(self.class_combobox.currentText())

    def _read_classes_from_db(self, db_path):
        """Читает учеников из таблицы students и группирует их по классам и фамилиям."""
        classes = {}
        if not os.path.exists(db_path):
            return classes
        try:
            for s in read_students_from_db(db_path):
                kl = s["klass"]
                if not kl:
                    continue
                classes.setdefault(kl, {}).setdefault(s["lname"], []).append(
                    (s["fname"], s["och"])
                )
        except Exception as e:
            print(f"Ошибка загрузки классов: {e}")
        return classes

    def update_surname_list(self, selected_class):
        self.surname_combobox.blockSignals(True)
        self.surname_combobox.clear()
        if selected_class in self.classes:
            surnames = sorted(set(self.classes[selected_class].keys()))
            self.surname_combobox.addItems(surnames)
        self.surname_combobox.blockSignals(False)
        
        # Trigger next update
        self.update_name_list(self.surname_combobox.currentText())

    def update_name_list(self, selected_surname):
        self.name_combobox.blockSignals(True)
        self.name_combobox.clear()
        selected_class = self.class_combobox.currentText()
        if selected_class in self.classes and selected_surname in self.classes[selected_class]:
            names = sorted(set(name for name, _ in self.classes[selected_class][selected_surname]))
            self.name_combobox.addItems(names)
        self.name_combobox.blockSignals(False)

        # Trigger next update
        self.update_patronymic_list(self.name_combobox.currentText())

    def update_patronymic_list(self, selected_name):
        self.patronymic_combobox.blockSignals(True)
        self.patronymic_combobox.clear()
        selected_class = self.class_combobox.currentText()
        selected_surname = self.surname_combobox.currentText()
        if (
            selected_class in self.classes
            and selected_surname in self.classes[selected_class]
            and selected_name
        ):
            patronymics = sorted(
                patronymic
                for name, patronymic in self.classes[selected_class][selected_surname]
                if name == selected_name
            )
            self.patronymic_combobox.addItems(patronymics)
        self.patronymic_combobox.blockSignals(False)

    def on_start_test(self):
        s_class = self.class_combobox.currentText()
        s_fam = self.surname_combobox.currentText()
        s_name = self.name_combobox.currentText()
        s_otch = self.patronymic_combobox.currentText()

        if not s_class or not s_fam or not s_name:
            QMessageBox.warning(self, "Предупреждение", "Пожалуйста, заполните все поля выбора ученика.")
            return

        student_key = f"{s_class}_{s_fam}_{s_name}_{s_otch}"
        sessions = _state.utils.load_sessions()

        if student_key in sessions:
            reply = QMessageBox.question(
                self,
                "Найден черновик",
                f"У ученика {s_fam} есть незавершенный тест.\nПродолжить его выполнение?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                saved = sessions[student_key]
                _state.pending_test_data = {
                    "student": [
                        s_class,
                        s_fam,
                        s_name,
                        s_otch,
                        str(saved["variant"]),
                        str(saved["date"]),
                    ],
                    "images": list(saved["images"]),
                }
                _state.utils.filelog(f"Возобновление теста для {student_key}")
                self.launch_test_window()
                return
            else:
                _state.utils.delete_student_session(student_key)

        # Generate new variant
        variant_number = self.generate_variant_number()
        try:
            selected_date = datetime.strptime(self.date_input.text(), "%Y-%m-%d").date()
        except ValueError:
            selected_date = datetime.now().date()

        self.generate_new_variant(s_class, s_fam, s_name, s_otch, variant_number, selected_date)
        self.launch_test_window()

    def generate_variant_number(self):
        used_numbers = test_history_repo.used_variant_ids(self.db_path)
        while True:
            new_number = random.randint(1000000, 9999999)
            if new_number not in used_numbers:
                return new_number

    def generate_new_variant(self, a, b, c, d, e, f):
        """Формирует список заданий для нового теста с учетом навыков."""
        def find_uch_record(uch_info, db_path):
            if not os.path.exists(db_path):
                return None, None
            try:
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT level, id FROM students "
                    "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                    "AND COALESCE(och, '') = ? LIMIT 1",
                    uch_info,
                )
                row = cursor.fetchone()
                conn.close()
            except Exception as ex:
                print(f"Ошибка поиска ученика: {ex}")
                return None, None
            if not row:
                return None, None
            return row[0], int(row[1])

        def get_student_skills(student_id, db_path):
            if not os.path.exists(db_path):
                return {}
            try:
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                cursor.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
                row = cursor.fetchone()
                conn.close()
                if row and row[0]:
                    return json.loads(row[0])
            except Exception as ex:
                print(f"Ошибка получения навыков ученика: {ex}")
            return {}

        def batch_get_task_skills(filenames, task_type, db_path):
            if not os.path.exists(db_path):
                return {}
            if not filenames:
                return {}
            try:
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                task_ids = [f"{task_type}/{fn}" for fn in filenames]
                placeholders = ",".join(["?"] * len(task_ids))

                cursor.execute(
                    f"""
                    SELECT ts.task_id, ts.skill_id, ts.weight, s.priority
                    FROM task_skills ts
                    JOIN skills s ON ts.skill_id = s.skill_id
                    WHERE ts.task_id IN ({placeholders})
                """,
                    task_ids,
                )
                rows = cursor.fetchall()
                conn.close()

                result = {}
                for task_id, skill_id, weight, priority in rows:
                    result.setdefault(task_id, []).append((skill_id, weight, priority))
                return result
            except Exception as ex:
                print(f"Ошибка получения навыков заданий: {ex}")
            return {}

        PRIORITY_COEFFICIENTS = {
            "высокий": 1.5,
            "средний": 1.0,
            "низкий": 0.5,
        }

        def weighted_choice_with_skills(files_with_weights, student_skills, db_path, task_type, preloaded_skills):
            if not files_with_weights:
                return None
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

        uch_info = (a, b, c, d)
        uch_level, student_id = find_uch_record(uch_info, self.db_path)

        student_skills = {}
        if student_id is not None:
            student_skills = get_student_skills(student_id, self.db_path)

        if uch_level is not None:
            _state.utils.filelog("Читаем tasks из database.db для формирования варианта")
            level = uch_level
            p = []

            def list_files_in_directory(dir_path):
                if os.path.exists(dir_path):
                    return [f for f in os.listdir(dir_path) if os.path.isfile(os.path.join(dir_path, f))]
                return []

            all_files_by_task = {}
            for i in range(1, 11):
                directory_path = os.path.join(_state.filepath, str(i))
                files_list = list_files_in_directory(directory_path)
                f_zad = get_task_filenames_by_level_and_task_number(_state.filepath, level, i)
                z1 = list(set(f_zad) & set(files_list))
                all_files_by_task[i] = (directory_path, z1, files_list)

            all_filenames = []
            for i, (_, z1, _) in all_files_by_task.items():
                all_filenames.extend(z1)

            preloaded_skills = batch_get_task_skills(all_filenames, level, self.db_path)

            for i in range(1, 11):
                directory_path, z1, files_list = all_files_by_task[i]
                if not z1:
                    if files_list:
                        p.append(os.path.join(directory_path, random.choice(files_list)))
                    continue

                files_with_weights = []
                for filename in z1:
                    filepath_item = os.path.join(directory_path, filename)
                    files_with_weights.append((filepath_item, filename))

                selected_file = weighted_choice_with_skills(
                    files_with_weights, student_skills, self.db_path, i, preloaded_skills
                )
                if selected_file:
                    p.append(selected_file)

            _state.pending_test_data = {
                "student": [str(a), str(b), str(c), str(d), str(e), str(f)],
                "images": list(p),
            }
        else:
            print(f"Ученик {' '.join(uch_info[1:])} не найден.")

    def launch_test_window(self):
        try:
            self.test_win = OgeVariantWindow(self)
            self.test_win.show()
            # Do not show parent, just close/hide this selection dialog
            self.hide()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось запустить окно теста:\n{e}")
            import traceback
            traceback.print_exc()

    def closeEvent(self, event):
        # When closed without starting a test, restore main dashboard
        if self.parent_window:
            self.parent_window.show()
        elif _state.main_window:
            _state.main_window.show()
        event.accept()
