"""Qt-редактор заданий: текст, изображения, уровни, навыки, каскадный пересчёт."""

import os
import shutil
import sqlite3
import random

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QApplication, QMessageBox,
    QListWidget, QListWidgetItem, QSplitter, QSpinBox,
    QComboBox, QFormLayout, QTextEdit, QTabWidget,
    QDialog, QLineEdit, QListWidgetItem as QLWI,
    QTreeWidget, QTreeWidgetItem, QHeaderView, QScrollArea,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QDialogButtonBox,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QImage, QPainter, QPen, QColor

from app import _state
from app.core.tasks_repository import format_tasks_text, list_tasks, replace_tasks_from_text, upsert_task
from app.core import test_history_repo, log_repo
from qapp.ui_qt.theme import Theme
from qapp.ui_qt.bridge import app_bridge

from PIL import ImageGrab, Image
import io


# ────────────────────────────────────────────────
# _TitleBar
# ────────────────────────────────────────────────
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


# ────────────────────────────────────────────────
# AddTaskDialog
# ────────────────────────────────────────────────
class AddTaskDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить задачу")
        self.resize(1400, 900)

        self.current_image_pil = None
        self.db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        self.skill_ids_map = []
        self.selected_skills_data = []

        self._build_ui()
        self._load_skills()

    def _build_ui(self):
        layout = QHBoxLayout(self)

        # Left side
        left = QWidget()
        left_layout = QVBoxLayout(left)

        self.canvas_label = QLabel("Вставьте изображение из буфера")
        self.canvas_label.setAlignment(Qt.AlignCenter)
        self.canvas_label.setMinimumSize(600, 500)
        self.canvas_label.setStyleSheet(f"background: white; border: 2px inset {Theme.BORDER}; border-radius: 4px; color: {Theme.TEXT_MUTED};")
        left_layout.addWidget(self.canvas_label)

        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.setSpacing(8)

        self.prefix_edit = QLineEdit()
        self.answer_edit = QLineEdit()

        self.difficulty_combo = QComboBox()
        self.difficulty_combo.addItems(["0", "1", "2"])

        self.task_num_combo = QComboBox()
        self.task_num_combo.addItems([str(i) for i in range(1, 11)])

        form.addRow("Префикс:", self.prefix_edit)
        form.addRow("Ответ:", self.answer_edit)
        form.addRow("Сложность (0-2):", self.difficulty_combo)
        form.addRow("Задание (1-10):", self.task_num_combo)

        left_layout.addWidget(form_widget)

        btn_row = QHBoxLayout()
        paste_btn = QPushButton("📋 Вставить изображение")
        paste_btn.setCursor(Qt.PointingHandCursor)
        paste_btn.setStyleSheet(self._btn_style(Theme.PRIMARY))
        paste_btn.clicked.connect(self._insert_image)
        btn_row.addWidget(paste_btn)

        save_btn = QPushButton("💾 Сохранить")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(self._btn_style(Theme.SUCCESS, True))
        save_btn.clicked.connect(self._save_data)
        btn_row.addWidget(save_btn)

        left_layout.addLayout(btn_row)
        layout.addWidget(left)

        # Right side
        right = QWidget()
        right_layout = QVBoxLayout(right)

        right_layout.addWidget(QLabel("Доступные микронавыки:"))
        self.skills_list = QListWidget()
        right_layout.addWidget(self.skills_list, 1)

        prio_row = QHBoxLayout()
        prio_row.addWidget(QLabel("Приоритет:"))
        self.priority_combo = QComboBox()
        self.priority_combo.addItems(["низкий", "средний", "высокий"])
        self.priority_combo.setCurrentText("средний")
        prio_row.addWidget(self.priority_combo)
        prio_row.addStretch()
        right_layout.addLayout(prio_row)

        add_skill_btn = QPushButton("➕ Добавить к задаче")
        add_skill_btn.setCursor(Qt.PointingHandCursor)
        add_skill_btn.clicked.connect(self._add_selected_skill)
        right_layout.addWidget(add_skill_btn)

        self.selected_tree = QTreeWidget()
        self.selected_tree.setHeaderLabels(["Навык", "Приоритет"])
        self.selected_tree.setRootIsDecorated(False)
        right_layout.addWidget(self.selected_tree, 1)

        remove_skill_btn = QPushButton("❌ Убрать выделенный")
        remove_skill_btn.setCursor(Qt.PointingHandCursor)
        remove_skill_btn.clicked.connect(self._remove_selected_skill)
        right_layout.addWidget(remove_skill_btn)

        layout.addWidget(right, 1)

    def _btn_style(self, color, accent=False):
        bg = color
        fg = "white"
        return f"""
            QPushButton {{
                background-color: {bg}; color: {fg}; border: none;
                border-radius: 6px; padding: 10px 20px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {Theme.PRIMARY_HOVER}; }}
        """

    def _load_skills(self):
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute("SELECT skill_id, skill_name, task_type, priority FROM skills ORDER BY task_type, skill_name")
            skills_data = c.fetchall()
            conn.close()
            for skill_id, skill_name, task_type, _ in skills_data:
                display = f"[Задание {task_type}] {skill_name} (ID: {skill_id})"
                item = QLWI(display)
                item.setData(Qt.UserRole, skill_id)
                self.skills_list.addItem(item)
                self.skill_ids_map.append(skill_id)
        except Exception as e:
            self.skills_list.addItem(f"Ошибка загрузки навыков: {e}")

    def _insert_image(self):
        im = ImageGrab.grabclipboard()
        if im is not None:
            self.current_image_pil = im
            im_ratio = im.width / im.height
            cw, ch = 600, 500
            if im_ratio > cw / ch:
                new_w, new_h = cw, int(cw / im_ratio)
            else:
                new_w, new_h = int(ch * im_ratio), ch
            resized = im.resize((new_w, new_h), Image.LANCZOS)
            data = io.BytesIO()
            resized.save(data, format="PNG")
            data.seek(0)
            pix = QPixmap()
            pix.loadFromData(data.read())
            self.canvas_label.setPixmap(pix)
        else:
            QMessageBox.warning(self, "Ошибка", "Буфер обмена пуст или не содержит изображение")

    def _add_selected_skill(self):
        items = self.skills_list.selectedItems()
        if not items:
            QMessageBox.warning(self, "Внимание", "Сначала выберите микронавык из списка!")
            return
        item = items[0]
        skill_id = item.data(Qt.UserRole)
        display = item.text()
        prio = self.priority_combo.currentText()
        if any(s[0] == skill_id for s in self.selected_skills_data):
            QMessageBox.information(self, "Инфо", "Этот навык уже добавлен к задаче.")
            return
        self.selected_skills_data.append((skill_id, display, prio))
        ti = QTreeWidgetItem([display, prio])
        self.selected_tree.addTopLevelItem(ti)

    def _remove_selected_skill(self):
        items = self.selected_tree.selectedItems()
        if not items:
            return
        idx = self.selected_tree.indexOfTopLevelItem(items[0])
        self.selected_tree.takeTopLevelItem(idx)
        if 0 <= idx < len(self.selected_skills_data):
            del self.selected_skills_data[idx]

    def _save_data(self):
        if self.current_image_pil is None:
            QMessageBox.warning(self, "Ошибка", "Сначала вставьте изображение!")
            return
        prefix = self.prefix_edit.text().strip()
        answer = self.answer_edit.text().strip()
        difficulty = self.difficulty_combo.currentText().strip()
        task_num = self.task_num_combo.currentText().strip()

        if not prefix:
            QMessageBox.warning(self, "Ошибка", "Введите префикс!")
            return
        if not answer:
            QMessageBox.warning(self, "Ошибка", "Введите ответ!")
            return
        if not difficulty.isdigit() or int(difficulty) not in (0, 1, 2):
            QMessageBox.warning(self, "Ошибка", "Сложность должна быть от 0 до 2!")
            return
        if not task_num.isdigit() or int(task_num) not in range(1, 11):
            QMessageBox.warning(self, "Ошибка", "Выберите задание от 1 до 10!")
            return

        task_filename = f"{prefix}_{random.randint(1000000, 9999999)}.jpg"
        task_dir = os.path.join(_state.filepath, task_num)
        os.makedirs(task_dir, exist_ok=True)
        image_path = os.path.join(task_dir, task_filename)

        try:
            self.current_image_pil.convert("L").save(image_path, "JPEG", quality=95)
            upsert_task(_state.filepath, f"{task_num}/{task_filename}", answer, difficulty, difficulty)

            if self.selected_skills_data:
                try:
                    conn = sqlite3.connect(self.db_path)
                    c = conn.cursor()
                    weight_map = {"низкий": 0.3, "средний": 0.6, "высокий": 0.9}
                    db_task_id = f"{task_num}/{task_filename}"
                    for skill_id, _, prio in self.selected_skills_data:
                        weight = weight_map.get(prio, 0.6)
                        c.execute(
                            "INSERT OR IGNORE INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
                            (db_task_id, skill_id, weight),
                        )
                    conn.commit()
                    conn.close()
                except Exception as db_error:
                    print(f"Ошибка сохранения связей: {db_error}")

            QMessageBox.information(self, "Успех", f"Задача сохранена:\n{task_num}/{task_filename}")
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")


# ────────────────────────────────────────────────
# DrawingWindow
# ────────────────────────────────────────────────
class _DrawingView(QGraphicsView):
    def __init__(self, scene, pixmap_item, parent=None):
        super().__init__(scene, parent)
        self.pixmap_item = pixmap_item
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.last_point = None
        self.drawing = False

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drawing = True
            self.last_point = self.mapToScene(event.position().toPoint())
        elif event.button() == Qt.RightButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            for item in self.scene().items(scene_pos):
                if item is not self.pixmap_item and item.type() == 4:
                    self.scene().removeItem(item)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drawing and self.last_point:
            scene_pos = self.mapToScene(event.position().toPoint())
            pen = QPen(QColor("red"), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            self.scene().addLine(
                self.last_point.x(), self.last_point.y(),
                scene_pos.x(), scene_pos.y(), pen
            )
            self.last_point = scene_pos
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drawing = False
            self.last_point = None
        super().mouseReleaseEvent(event)


class DrawingWindow(QDialog):
    def __init__(self, image_path, filename_display, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Черновик - {os.path.basename(filename_display)}")
        self.resize(1200, 800)

        self.image_path = image_path
        self.scene = QGraphicsScene(self)

        self.pixmap_item = None
        self._load_image()

        self.view = _DrawingView(self.scene, self.pixmap_item, self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view)

        if self.pixmap_item:
            self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def _load_image(self):
        pix = QPixmap(self.image_path)
        if not pix.isNull():
            scaled = pix.scaled(1000, 700, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.pixmap_item = self.scene.addPixmap(scaled)


# ────────────────────────────────────────────────
# CascadePreviewDialog
# ────────────────────────────────────────────────
class CascadePreviewDialog(QDialog):
    def __init__(self, affected_update, affected_no_update, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Каскадный пересчёт")
        self.resize(1400, 700)
        self.confirmed = False

        layout = QVBoxLayout(self)

        if affected_update:
            layout.addWidget(QLabel(f"Будут обновлены: {len(affected_update)} учеников"))
            tree_update = QTreeWidget()
            tree_update.setHeaderLabels(["Дата", "Класс", "ФИО", "Вариант", "Задание", "Ответ", "Старая оценка", "Новая оценка"])
            tree_update.setRootIsDecorated(False)
            for item in affected_update:
                QTreeWidgetItem(tree_update, [
                    item.get("date", ""), item.get("class", ""), item.get("fio", ""),
                    item.get("variant", ""), f"№{item.get('task_num', '')}",
                    item.get("student_answer", ""),
                    f"{item.get('old_grade', '')} ({item.get('old_total', '')} бал.)",
                    f"{item.get('new_grade', '')} ({item.get('new_total', '')} бал.)",
                ])
            layout.addWidget(tree_update)

        if affected_no_update:
            layout.addWidget(QLabel(f"Не будут обновлены: {len(affected_no_update)} учеников"))
            tree_no_update = QTreeWidget()
            tree_no_update.setHeaderLabels(["Дата", "Класс", "ФИО", "Вариант", "Задание", "Ответ", "Оценка"])
            tree_no_update.setRootIsDecorated(False)
            for item in affected_no_update:
                QTreeWidgetItem(tree_no_update, [
                    item.get("date", ""), item.get("class", ""), item.get("fio", ""),
                    item.get("variant", ""), f"№{item.get('task_num', '')}",
                    item.get("student_answer", ""),
                    f"{item.get('old_grade', '')} ({item.get('old_total', '')} бал.)",
                ])
            layout.addWidget(tree_no_update)

        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self._confirm)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

        if not affected_update and not affected_no_update:
            layout.addWidget(QLabel("Нет записей."))
            btn_box.button(QDialogButtonBox.Ok).setText("Сохранить ответ")

    def _confirm(self):
        self.confirmed = True
        self.accept()

    @staticmethod
    def find_all_students(filename_val, new_answer):
        affected_update = []
        affected_no_update = []
        db_path = os.path.join(_state.filepath, "database.db")
        if not os.path.exists(db_path):
            return affected_update, affected_no_update
        base_name = os.path.basename(filename_val)
        try:
            for line in test_history_repo.iter_legacy_lines(db_path):
                parts = line.strip().split("|")
                if len(parts) < 50 or parts[0].startswith("#"):
                    continue
                found_task_idx = -1
                for i in range(7, 17):
                    if i < len(parts) and os.path.basename(parts[i].strip()) == base_name:
                        found_task_idx = i - 7
                        break
                if found_task_idx == -1:
                    continue
                student_answer = parts[17 + found_task_idx].strip() if 17 + found_task_idx < len(parts) else ""
                current_ball = parts[27 + found_task_idx] if 27 + found_task_idx < len(parts) else "0"
                current_total = int(parts[37]) if 37 < len(parts) and parts[37].isdigit() else 0
                current_grade = parts[48] if 48 < len(parts) else "2"

                student_data = {
                    "date": parts[2] if len(parts) > 2 else "",
                    "class": parts[3] if len(parts) > 3 else "",
                    "fio": f"{parts[4]} {parts[5]} {parts[6]}".strip() if len(parts) > 6 else "",
                    "variant": parts[0] if len(parts) > 0 else "",
                    "task_num": found_task_idx + 1,
                    "student_answer": student_answer,
                    "old_ball": current_ball,
                    "old_total": str(current_total),
                    "old_grade": current_grade,
                    "line": line,
                }
                if student_answer.lower() == new_answer.lower():
                    if current_ball == "0":
                        new_total = current_total + 1
                        student_data.update({
                            "new_ball": "1",
                            "new_total": str(new_total),
                            "new_grade": str(_state.utils.calculate_grade(new_total)),
                            "will_update": True,
                        })
                        affected_update.append(student_data)
                    else:
                        student_data.update({"will_update": False})
                        affected_no_update.append(student_data)
                else:
                    student_data.update({"will_update": False})
                    affected_no_update.append(student_data)
        except Exception as e:
            QMessageBox.critical(None, "Ошибка", f"Не удалось прочитать статистику: {e}")
        return affected_update, affected_no_update


# ────────────────────────────────────────────────
# ErrorManagementDialog
# ────────────────────────────────────────────────
class ErrorManagementDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ошибки")
        self.resize(1400, 800)
        self.all_error_filenames = []
        self.current_image_ref = None

        self._build_ui()
        self._update_tree()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Top tree
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["№", "Имя файла", "Верный ответ", "Кол-во ошибок"])
        self.tree.setRootIsDecorated(False)
        self.tree.itemSelectionChanged.connect(self._on_select)
        self.tree.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self.tree, 1)

        # Bottom: image + edit
        bottom = QSplitter(Qt.Horizontal)

        # Image
        self.image_label = QLabel("Выберите запись")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumHeight(200)
        self.image_label.setStyleSheet(f"color: {Theme.TEXT_MUTED};")
        bottom.addWidget(self.image_label)

        # Edit form
        edit_frame = QFrame()
        edit_frame.setStyleSheet(f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER}; border-radius: 6px;")
        edit_layout = QVBoxLayout(edit_frame)

        form = QFormLayout()
        self.filename_combo = QComboBox()
        self.filename_combo.setEditable(True)
        self.filename_combo.currentTextChanged.connect(self._on_combo_select)
        form.addRow("Имя файла:", self.filename_combo)

        self.answer_edit = QLineEdit()
        form.addRow("Верный ответ:", self.answer_edit)

        self.difficulty_spin = QSpinBox()
        self.difficulty_spin.setRange(0, 3)
        form.addRow("Сложность (0,1,2):", self.difficulty_spin)

        edit_layout.addLayout(form)

        btn_grid = QVBoxLayout()
        btn_grid.setSpacing(6)
        cascade_btn = QPushButton("🔄 Каскадный пересчёт")
        cascade_btn.setCursor(Qt.PointingHandCursor)
        cascade_btn.clicked.connect(self._save_changes_errors)
        btn_grid.addWidget(cascade_btn)

        save_btn = QPushButton("💾 Сохранить ответ (без пересчёта)")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self._save_answer_only)
        btn_grid.addWidget(save_btn)

        remove_btn = QPushButton("🗑 Убрать из отчёта")
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.clicked.connect(self._remove_selected_from_report)
        btn_grid.addWidget(remove_btn)

        clear_btn = QPushButton("❌ Убрать все ошибки")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._remove_all_errors_global)
        btn_grid.addWidget(clear_btn)

        edit_layout.addLayout(btn_grid)
        edit_layout.addStretch()

        bottom.addWidget(edit_frame)
        bottom.setSizes([400, 500])
        layout.addWidget(bottom, 1)

    def _update_tree(self):
        self.tree.clear()
        self.filename_combo.clear()

        mistakes = log_repo.count_mistakes_per_task(_state.filepath)
        ans_map = {}
        for task in list_tasks(_state.filepath):
            task_name = os.path.basename(task["image_path"])
            ans_map[task_name] = (task["answer"], str(task["level"]))

        data_list = []
        for filename_val, count_errors in mistakes:
            base = os.path.basename(filename_val)
            answer = ans_map.get(base, ("Данного файла нет в ответах", " "))[0]
            data_list.append((filename_val, answer, count_errors))

        data_list.sort(key=lambda x: x[2], reverse=True)

        filenames_sorted = sorted([f[0] for f in data_list])
        self.all_error_filenames = filenames_sorted
        self.filename_combo.addItems(filenames_sorted)

        for i, (filename_val, answer, count_errors) in enumerate(data_list):
            QTreeWidgetItem(self.tree, [str(i + 1), filename_val, answer, str(count_errors)])

    def _on_select(self):
        items = self.tree.selectedItems()
        if not items:
            return
        values = []
        for i in range(self.tree.columnCount()):
            values.append(items[0].text(i))
        filename_val = values[1] if len(values) > 1 else ""
        self.filename_combo.setCurrentText(filename_val)
        self._load_file_data(filename_val)

    def _load_file_data(self, filename_val):
        base = os.path.basename(filename_val)
        answer = " "
        difficulty = "0"
        for task in list_tasks(_state.filepath):
            if os.path.basename(task["image_path"]) == base:
                answer = task["answer"]
                difficulty = str(task["level"])
                break

        self.answer_edit.setText(answer)
        self.difficulty_spin.setValue(int(difficulty) if difficulty.isdigit() else 0)

        image_path = os.path.join(_state.filepath, filename_val)
        if os.path.exists(image_path):
            pix = QPixmap(image_path)
            if not pix.isNull():
                scaled = pix.scaled(400, 200, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.image_label.setPixmap(scaled)
                return
        self.image_label.setText(f"Файл не найден:\n{filename_val}")

    def _on_combo_select(self, text):
        if text:
            self._load_file_data(text)

    def _on_double_click(self):
        items = self.tree.selectedItems()
        if not items:
            return
        filename_val = items[0].text(1)
        image_path = os.path.join(_state.filepath, filename_val)
        if not os.path.exists(image_path):
            QMessageBox.critical(self, "Ошибка", f"Файл не найден:\n{image_path}")
            return
        dw = DrawingWindow(image_path, filename_val, self)
        dw.exec()

    def _save_answer_only(self):
        filename_val = self.filename_combo.currentText()
        answer = self.answer_edit.text().strip()
        difficulty = str(self.difficulty_spin.value())

        if not filename_val:
            QMessageBox.warning(self, "Ошибка", "Файл не выбран")
            return
        if not answer:
            QMessageBox.warning(self, "Ошибка", "Введите ответ")
            return
        if not difficulty.isdigit() or int(difficulty) not in [0, 1, 2, 3]:
            QMessageBox.warning(self, "Ошибка", "Сложность: 0, 1, 2 или 3")
            return

        task_path = filename_val.strip().replace("\\", "/").lstrip("/")
        reference_level = difficulty
        for task in list_tasks(_state.filepath):
            if os.path.basename(task["image_path"]) == os.path.basename(filename_val):
                task_path = task["image_path"]
                reference_level = task["reference_level"]
                break

        upsert_task(_state.filepath, task_path, answer, difficulty, reference_level)
        self._update_tree()
        if self.parent() and hasattr(self.parent(), '_refresh_text'):
            self.parent()._refresh_text()

    def _save_changes_errors(self):
        filename_val = self.filename_combo.currentText()
        answer = self.answer_edit.text().strip()
        difficulty = str(self.difficulty_spin.value())

        if not filename_val:
            QMessageBox.warning(self, "Ошибка", "Файл не выбран")
            return
        if not answer:
            QMessageBox.warning(self, "Ошибка", "Введите ответ")
            return
        if not difficulty.isdigit() or int(difficulty) not in [0, 1, 2, 3]:
            QMessageBox.warning(self, "Ошибка", "Сложность: 0, 1, 2 или 3")
            return

        affected_update, affected_no_update = CascadePreviewDialog.find_all_students(filename_val, answer)
        if not affected_update and not affected_no_update:
            if not QMessageBox.question(self, "Подтверждение", "Нет записей. Сохранить только ответ?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                return
        else:
            dialog = CascadePreviewDialog(affected_update, affected_no_update, self)
            if dialog.exec() != QDialog.Accepted or not dialog.confirmed:
                return
            self._apply_cascade_update(filename_val, answer, affected_update)

        task_path = filename_val.strip().replace("\\", "/").lstrip("/")
        reference_level = difficulty
        for task in list_tasks(_state.filepath):
            if os.path.basename(task["image_path"]) == os.path.basename(filename_val):
                task_path = task["image_path"]
                reference_level = task["reference_level"]
                break

        upsert_task(_state.filepath, task_path, answer, difficulty, reference_level)
        self._update_tree()
        if self.parent() and hasattr(self.parent(), '_refresh_text'):
            self.parent()._refresh_text()

    def _apply_cascade_update(self, filename_val, new_answer, affected_update):
        if not affected_update:
            return True
        try:
            db_path = os.path.join(_state.filepath, "database.db")
            lines = test_history_repo.read_legacy_lines(db_path)
            new_lines = []
            for line in lines:
                modified = False
                for item in affected_update:
                    if line.strip() == item["line"].strip():
                        parts = line.strip().split("|")
                        base_name = os.path.basename(filename_val)
                        for i in range(7, 17):
                            if i < len(parts) and os.path.basename(parts[i].strip()) == base_name:
                                ball_idx = 27 + (i - 7)
                                total_idx = 37
                                grade_idx = 48
                                if ball_idx < len(parts):
                                    parts[ball_idx] = "1"
                                if total_idx < len(parts):
                                    parts[total_idx] = str(int(parts[total_idx]) + 1) if parts[total_idx].isdigit() else "1"
                                if grade_idx < len(parts):
                                    new_total = int(parts[total_idx]) if parts[total_idx].isdigit() else 0
                                    parts[grade_idx] = str(_state.utils.calculate_grade(new_total))
                                new_lines.append("|".join(parts))
                                modified = True
                                break
                if not modified:
                    new_lines.append(line)
            test_history_repo.replace_all_from_legacy_lines(db_path, new_lines)
            return True
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось обновить статистику: {e}")
            return False

    def _remove_selected_from_report(self):
        items = self.tree.selectedItems()
        if not items:
            QMessageBox.warning(self, "Ошибка", "Выберите строку")
            return
        filename_val = items[0].text(1)
        try:
            log_repo.delete_mistakes_by_path(_state.filepath, filename_val)
            self._update_tree()
            self.answer_edit.clear()
            self.difficulty_spin.setValue(0)
            self.image_label.setText("Выберите запись")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")

    def _remove_all_errors_global(self):
        if not QMessageBox.question(self, "Подтверждение", "Удалить ВСЕ ошибки?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            return
        try:
            log_repo.delete_all_mistakes(_state.filepath)
            self._update_tree()
            self.answer_edit.clear()
            self.difficulty_spin.setValue(0)
            self.image_label.setText("Выберите запись")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")


# ────────────────────────────────────────────────
# TasksEditorQt
# ────────────────────────────────────────────────
class TasksEditorQt(QMainWindow):
    """Редактор заданий: текст, изображения, уровни, навыки, каскадный пересчёт."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Редактор заданий")
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        screen = QApplication.primaryScreen().geometry()
        self.setMinimumSize(int(screen.width() * 0.92), int(screen.height() * 0.88))
        self.showMaximized()

        self.tasks = []
        self.task_filter = None
        self.current_idx = -1
        self.db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""

        self._build_ui()
        self._load_tasks()
        self._refresh_text()

    # ── UI ──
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

        # ── LEFT: task list ──
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(12, 12, 6, 12)
        left_layout.setSpacing(6)

        left_layout.addWidget(QLabel("Список заданий"))

        # Filter
        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(3)
        self.filter_btns = {}
        for num in ["Все"] + [str(i) for i in range(1, 11)]:
            btn = QPushButton(num)
            btn.setFixedHeight(24)
            btn.setCursor(Qt.PointingHandCursor)
            active = (num == "Все")
            btn.setStyleSheet(self._filter_btn_style(active))
            btn.clicked.connect(lambda checked, v=num: self._set_filter(v))
            filter_layout.addWidget(btn)
            self.filter_btns[num] = btn
        filter_layout.addStretch()
        left_layout.addLayout(filter_layout)

        self.task_list = QListWidget()
        self.task_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                border-radius: 6px; padding: 3px; font-size: 11px;
            }}
            QListWidget::item {{ padding: 6px 10px; border-radius: 3px; }}
            QListWidget::item:hover {{ background-color: {Theme.PRIMARY_LIGHT}; }}
            QListWidget::item:selected {{ background-color: {Theme.PRIMARY}; color: white; }}
        """)
        self.task_list.currentRowChanged.connect(self._on_task_selected)
        left_layout.addWidget(self.task_list, 1)

        splitter.addWidget(left)

        # ── RIGHT: tabs ──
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

        # Tab: Text editor
        self._build_text_tab()

        # Tab: Image preview
        self._build_image_tab()

        splitter.addWidget(self.tabs)
        splitter.setSizes([280, 920])

        layout.addWidget(splitter, 1)

        # Toast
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

        # Bottom buttons (old-style)
        btn_bar = QHBoxLayout()
        btn_bar.setSpacing(8)

        save_text_btn = self._make_btn("💾 Сохранить изменения", accent=True)
        save_text_btn.clicked.connect(self._save_text_changes)
        btn_bar.addWidget(save_text_btn)

        add_task_btn = self._make_btn("➕ Добавить задачу")
        add_task_btn.clicked.connect(self._add_task_dialog)
        btn_bar.addWidget(add_task_btn)

        errors_btn = self._make_btn("⚠ Управление ошибками")
        errors_btn.clicked.connect(self._open_errors_window)
        btn_bar.addWidget(errors_btn)

        refresh_btn = self._make_btn("🔄 Обновить")
        refresh_btn.clicked.connect(self._refresh_text)
        btn_bar.addWidget(refresh_btn)

        btn_bar.addStretch()

        close_btn = QPushButton("✕ Закрыть")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.DANGER}; color: white; border: none;
                border-radius: 6px; padding: 10px 20px; font-size: 13px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: #BE123C; }}
        """)
        close_btn.clicked.connect(self.close)
        btn_bar.addWidget(close_btn)

        text_layout.addLayout(btn_bar)
        self.tabs.addTab(text_tab, "📄 Текст")

    def _build_image_tab(self):
        image_tab = QWidget()
        image_layout = QVBoxLayout(image_tab)
        image_layout.setContentsMargins(12, 12, 12, 12)
        image_layout.setSpacing(12)

        # Image
        image_card = QFrame()
        image_card.setStyleSheet(f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER}; border-radius: 8px;")
        card_layout = QVBoxLayout(image_card)
        self.image_label = QLabel("Выберите задание из списка")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumHeight(250)
        self.image_label.setStyleSheet(f"color: {Theme.TEXT_MUTED}; font-size: 14px;")
        card_layout.addWidget(self.image_label)
        image_layout.addWidget(image_card, 2)

        # Info + level + move
        info_card = QFrame()
        info_card.setStyleSheet(f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER}; border-radius: 8px;")
        info_layout = QVBoxLayout(info_card)
        info_layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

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
        self.new_task_num.addItems([str(i) for i in range(1, 11)])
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
        self.tabs.addTab(image_tab, "🖼 Просмотр")

    # ── Helpers ──
    def _make_btn(self, text, accent=False):
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        if accent:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Theme.PRIMARY}; color: white; border: none;
                    border-radius: 6px; padding: 10px 20px; font-size: 13px; font-weight: bold;
                }}
                QPushButton:hover {{ background-color: {Theme.PRIMARY_HOVER}; }}
            """)
        else:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {Theme.BG_PANEL}; color: {Theme.TEXT_PRIMARY};
                    border: 1px solid {Theme.BORDER}; border-radius: 6px;
                    padding: 10px 20px; font-size: 13px;
                }}
                QPushButton:hover {{ border-color: {Theme.PRIMARY}; color: {Theme.PRIMARY}; }}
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

    # ── Filter ──
    def _set_filter(self, value):
        for k, btn in self.filter_btns.items():
            btn.setStyleSheet(self._filter_btn_style(k == value))
        self.task_filter = None if value == "Все" else value
        self._load_tasks()

    # ── Tasks ──
    def _load_tasks(self):
        all_tasks = list_tasks(_state.filepath)
        if self.task_filter:
            self.tasks = [t for t in all_tasks if t.get("image_path", "").startswith(self.task_filter + "/")]
        else:
            self.tasks = all_tasks
        self.task_list.blockSignals(True)
        self.task_list.clear()
        for t in self.tasks:
            path = t.get("image_path", "")
            task_num = path.split("/")[0] if "/" in path else "?"
            fname = os.path.basename(path) if path else "?"
            item = QListWidgetItem(f"[Задание {task_num}] {fname[:40]}")
            self.task_list.addItem(item)
        self.task_list.blockSignals(False)
        if self.tasks:
            self.task_list.setCurrentRow(0)

    def _on_task_selected(self, idx):
        if idx < 0 or idx >= len(self.tasks):
            return
        self.current_idx = idx
        task = self.tasks[idx]
        path = task.get("image_path", "")
        full_path = os.path.join(_state.filepath, path) if path else ""

        if full_path and os.path.exists(full_path):
            pix = QPixmap(full_path)
            if not pix.isNull():
                scaled = pix.scaled(600, 350, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.image_label.setPixmap(scaled)
            else:
                self.image_label.setText(f"Не удалось загрузить:\n{full_path}")
        else:
            self.image_label.setText(f"Файл не найден:\n{full_path}")

        self.answer_label.setText(task.get("answer", "—"))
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
        try:
            upsert_task(_state.filepath, path, answer, str(new_level), str(new_ref))
            task["level"] = str(new_level)
            task["reference_level"] = str(new_ref)
            self._show_toast("Уровень задания обновлён")
        except Exception as e:
            self._show_toast(f"Ошибка сохранения: {e}", error=True)

    def _move_task(self):
        if self.current_idx < 0:
            self._show_toast("Выберите задание", error=True)
            return
        task = self.tasks[self.current_idx]
        old_path = task.get("image_path", "")
        if "/" not in old_path:
            self._show_toast("Некорректный путь задания", error=True)
            return
        old_num, filename = old_path.split("/", 1)
        new_num = self.new_task_num.currentText().strip()
        if new_num == old_num:
            self._show_toast("Номер задания не изменился")
            return
        if not QMessageBox.question(
            self, "Подтверждение",
            f"Переместить задание из папки {old_num} в {new_num}?\nФайл: {filename}",
            QMessageBox.Yes | QMessageBox.No
        ) == QMessageBox.Yes:
            return

        new_path = f"{new_num}/{filename}"
        old_full = os.path.join(_state.filepath, old_path)
        new_full = os.path.join(_state.filepath, new_num, filename)
        try:
            os.makedirs(os.path.dirname(new_full), exist_ok=True)
            if os.path.exists(old_full):
                shutil.move(old_full, new_full)
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            c.execute("UPDATE tasks SET image_path = ? WHERE image_path = ?", (new_path, old_path))
            c.execute("UPDATE task_skills SET task_id = ? WHERE task_id = ?", (new_path, old_path))
            conn.commit()
            conn.close()
            task["image_path"] = new_path
            self._load_tasks()
            for i, t in enumerate(self.tasks):
                if t.get("image_path") == new_path:
                    self.task_list.setCurrentRow(i)
                    break
            self._show_toast(f"Перемещено: {old_path} → {new_path}")
        except Exception as e:
            self._show_toast(f"Ошибка перемещения: {e}", error=True)

    # ── Text editor ──
    def _refresh_text(self):
        try:
            self.text_edit.setPlainText(format_tasks_text(_state.filepath))
        except Exception:
            self.text_edit.setPlainText(" ")

    def _save_text_changes(self):
        try:
            replace_tasks_from_text(_state.filepath, self.text_edit.toPlainText())
            self._refresh_text()
            self._load_tasks()
            self._show_toast("Изменения сохранены в database.db")
        except Exception as e:
            self._show_toast(f"Ошибка сохранения: {e}", error=True)

    def _add_task_dialog(self):
        dialog = AddTaskDialog(self)
        if dialog.exec() == QDialog.Accepted:
            self._refresh_text()
            self._load_tasks()

    def _open_errors_window(self):
        dialog = ErrorManagementDialog(self)
        dialog.exec()
        self._refresh_text()


# ─── Мост для кросс-поточного вызова из tkinter ───
_open_windows = []


def _open_tasks_editor_qt():
    win = TasksEditorQt()
    _open_windows.append(win)
    win.destroyed.connect(lambda: _open_windows.remove(win) if win in _open_windows else None)
    win.show()
    win.raise_()
    win.activateWindow()


def _setup_bridge():
    app_bridge.open_tasks_editor.connect(_open_tasks_editor_qt, Qt.QueuedConnection)
