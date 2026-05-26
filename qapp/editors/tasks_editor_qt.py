"""Qt-редактор заданий: текст, изображения, уровни."""

import os
import shutil
import sqlite3

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QFrame, QApplication, QMessageBox,
    QListWidget, QListWidgetItem, QSplitter, QSpinBox,
    QComboBox, QFormLayout, QTextEdit, QTabWidget,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap

from app import _state
from app.core.tasks_repository import format_tasks_text, list_tasks, replace_tasks_from_text, upsert_task
from qapp.ui_qt.theme import Theme
from qapp.ui_qt.bridge import app_bridge
from qapp.editors.old_tk_dialogs import show_add_task_dialog, show_error_management_dialog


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

        left_layout.addWidget(QLabel("Список заданий"))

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

        splitter.addWidget(self.tabs)
        splitter.setSizes([280, 920])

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

    def _set_filter(self, value):
        for k, btn in self.filter_btns.items():
            btn.setStyleSheet(self._filter_btn_style(k == value))
        self.task_filter = None if value == "Все" else value
        self._load_tasks()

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
        show_add_task_dialog()
        self._refresh_text()
        self._load_tasks()

    def _open_errors_window(self):
        show_error_management_dialog()
        self._refresh_text()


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
