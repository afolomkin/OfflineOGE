import os
import sys

# setup path
sys.path.insert(0, os.path.abspath("."))
from app import _state
_state.filepath = os.path.abspath("fle")

from PySide6.QtWidgets import QApplication
from qapp.editors.tasks_editor_qt import TasksEditorQt

import datetime
import os
import sys

from PySide6.QtWidgets import (
    QApplication, QStyledItemDelegate, QStyle, QLineEdit, QComboBox,
    QLabel, QHBoxLayout, QVBoxLayout, QWidget, QListWidgetItem
)
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush
from PySide6.QtCore import QSize, QRect, Qt
from qapp.ui_qt.theme import Theme
from app.core.tasks_repository import list_tasks


class TaskListItemDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 52)

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)

        is_selected = bool(option.state & QStyle.State_Selected)
        is_hover = bool(option.state & QStyle.State_MouseOver)

        bg_rect = option.rect.adjusted(2, 2, -2, -2)
        if is_selected:
            painter.setBrush(QBrush(QColor(Theme.PRIMARY)))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(bg_rect, 6, 6)
        elif is_hover:
            painter.setBrush(QBrush(QColor(Theme.PRIMARY_LIGHT)))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(bg_rect, 6, 6)
        else:
            painter.setBrush(QBrush(QColor(Theme.BG_PANEL)))
            painter.setPen(QPen(QColor(Theme.BORDER), 1))
            painter.drawRoundedRect(bg_rect, 6, 6)

        task_num = index.data(Qt.UserRole + 1) or "?"
        fname = index.data(Qt.UserRole + 2) or ""
        date_str = index.data(Qt.UserRole + 3) or "—"
        answer = index.data(Qt.UserRole + 4) or "—"
        level = index.data(Qt.UserRole + 5) or 0
        file_exists = index.data(Qt.UserRole + 6)

        # Badge
        badge_w = 42
        badge_h = 20
        badge_rect = QRect(bg_rect.left() + 8, bg_rect.top() + 7, badge_w, badge_h)
        badge_color = QColor(255, 255, 255, 60) if is_selected else QColor(Theme.PRIMARY_LIGHT)
        painter.setBrush(QBrush(badge_color))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(badge_rect, 4, 4)

        badge_font = QFont(Theme.FONT_FAMILY, 9, QFont.Bold)
        painter.setFont(badge_font)
        painter.setPen(QColor("white") if is_selected else QColor(Theme.PRIMARY))
        painter.drawText(badge_rect, Qt.AlignCenter, f"№ {task_num}")

        # Filename
        fname_font = QFont("Consolas" if "Consolas" in QFont().families() else Theme.FONT_FAMILY, 10, QFont.Bold)
        painter.setFont(fname_font)
        painter.setPen(QColor("white") if is_selected else QColor(Theme.TEXT_PRIMARY))
        fname_rect = QRect(badge_rect.right() + 8, bg_rect.top() + 7, bg_rect.width() - badge_w - 24, 20)
        metrics = painter.fontMetrics()
        elided_fname = metrics.elidedText(fname, Qt.ElideMiddle, fname_rect.width())
        painter.drawText(fname_rect, Qt.AlignLeft | Qt.AlignVCenter, elided_fname)

        # Row 2
        row2_font = QFont(Theme.FONT_FAMILY, 9)
        painter.setFont(row2_font)
        row2_color = QColor(220, 235, 255) if is_selected else QColor(Theme.TEXT_TERTIARY)
        painter.setPen(row2_color)
        row2_rect = QRect(bg_rect.left() + 10, bg_rect.top() + 29, bg_rect.width() - 20, 18)

        missing_tag = "  [нет файла]" if not file_exists else ""
        row2_text = f"🕒 {date_str}   •   Отв: {answer}   •   Ур: {level}{missing_tag}"
        painter.drawText(row2_rect, Qt.AlignLeft | Qt.AlignVCenter, row2_text)

        painter.restore()


app = QApplication(sys.argv)
from qapp.editors.tasks_editor_qt import TasksEditorQt
win = TasksEditorQt()
win.task_list.setItemDelegate(TaskListItemDelegate())

# Load tasks with timestamps and sort descending
all_tasks = list_tasks(_state.filepath)
for t in all_tasks:
    path = t.get("image_path", "")
    fp = os.path.join(_state.filepath, path) if path else ""
    exists = os.path.exists(fp)
    mtime = os.path.getmtime(fp) if exists else 0.0
    t["mtime"] = mtime
    t["file_exists"] = exists
    t["date_str"] = datetime.datetime.fromtimestamp(mtime).strftime("%d.%m.%Y %H:%M") if mtime > 0 else "—"

all_tasks.sort(key=lambda t: (t.get("mtime", 0.0), t.get("id", 0)), reverse=True)
win.tasks = all_tasks
win.task_list.clear()
for t in win.tasks:
    path = t.get("image_path", "")
    task_num = path.split("/")[0] if "/" in path else "?"
    fname = os.path.basename(path)
    item = QListWidgetItem()
    item.setData(Qt.UserRole + 1, task_num)
    item.setData(Qt.UserRole + 2, fname)
    item.setData(Qt.UserRole + 3, t.get("date_str", "—"))
    item.setData(Qt.UserRole + 4, t.get("answer", "—"))
    item.setData(Qt.UserRole + 5, t.get("level", 0))
    item.setData(Qt.UserRole + 6, t.get("file_exists", True))
    win.task_list.addItem(item)

if win.tasks:
    win.task_list.setCurrentRow(0)

win.resize(1280, 820)
win.show()
app.processEvents()
for _ in range(10):
    app.processEvents()
pixmap = win.grab()
os.makedirs("scratch", exist_ok=True)
pixmap.save("scratch/tasks_editor_sorted_desc.png")
print("Saved scratch/tasks_editor_sorted_desc.png")
sys.exit(0)
