import os
import sys
import json
import time
import socket
import sqlite3
from datetime import datetime

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFrame,
    QPushButton, QLabel, QLineEdit, QScrollArea, QMessageBox, QDialog,
    QApplication, QSplitter, QComboBox
)
from PySide6.QtCore import Qt, QTimer, QSize, QRect, QRectF, QPoint, Signal
from PySide6.QtGui import QFont, QColor, QPainter, QImage, QPen, QLinearGradient, QPainterPath, QPixmap
import qtawesome as qta

from app import _state
from app.core.tasks_repository import get_answer_map
from app.core import test_history_repo
from app.core import settings_repo
from app.core.messaging import MessageManager
from app.core.utils import Utils
from qapp.ui_qt.theme import Theme
from qapp.chat.student_chat import StudentChatWindow


def _lookup_student_id(m):
    """Возвращает id ученика из таблицы students по (klass, lname, fname, och)."""
    db_path = os.path.join(_state.filepath, "database.db")
    if not os.path.exists(db_path) or len(m) < 4:
        return None
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute(
            "SELECT id FROM students "
            "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
            "AND COALESCE(och, '') = ? LIMIT 1",
            (m[0], m[1], m[2], m[3]),
        )
        row = c.fetchone()
        conn.close()
    except Exception as ex:
        print(f"Ошибка поиска student_id: {ex}")
        return None
    if not row:
        return None
    return int(row[0])


class ImageWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = None

    def set_image(self, path):
        if path and os.path.exists(path):
            self.image = QImage(path)
        else:
            self.image = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.white)
        if self.image:
            scaled = self.image.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.drawImage(x, y, scaled)


class DraftCanvas(QWidget):
    def __init__(self, image_path=None, parent=None):
        super().__init__(parent)
        self.image_path = image_path
        self.image = None
        if image_path and os.path.exists(image_path):
            self.image = QImage(image_path)
        self.strokes = []  # dicts of {'points': [QPoint...], 'color': QColor, 'width': int}
        self.current_stroke = []
        self.is_eraser = False
        self.pen_color = QColor(239, 68, 68)
        self.pen_width = 3

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.white)

        if self.image:
            scaled = self.image.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.drawImage(x, y, scaled)

            line_y = y + scaled.height() + 15
            if line_y < self.height() - 30:
                p.setPen(QPen(QColor("#cbd5e1"), 2, Qt.DashLine))
                p.drawLine(30, line_y, self.width() - 30, line_y)
                p.setPen(QColor("#94a3b8"))
                p.setFont(QFont(Theme.FONT_FAMILY, 9))
                p.drawText(self.rect(), Qt.AlignHCenter | Qt.AlignBottom, "↓ Черновик ↓")

        # Paint strokes
        for stroke in self.strokes:
            pen = QPen(stroke['color'], stroke['width'], Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            pts = stroke['points']
            for i in range(len(pts) - 1):
                p.drawLine(pts[i], pts[i+1])

        # Active stroke
        if self.current_stroke:
            color = QColor(255, 255, 255) if self.is_eraser else self.pen_color
            width = 24 if self.is_eraser else self.pen_width
            pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            pts = self.current_stroke
            for i in range(len(pts) - 1):
                p.drawLine(pts[i], pts[i+1])

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.current_stroke = [event.position().toPoint()]
            self.update()
        elif event.button() == Qt.RightButton:
            self._prev_eraser_state = self.is_eraser
            self.is_eraser = True
            self.current_stroke = [event.position().toPoint()]
            self.update()

    def mouseMoveEvent(self, event):
        if self.current_stroke:
            self.current_stroke.append(event.position().toPoint())
            self.update()

    def mouseReleaseEvent(self, event):
        if self.current_stroke:
            color = QColor(255, 255, 255) if self.is_eraser else self.pen_color
            width = 24 if self.is_eraser else self.pen_width
            self.strokes.append({
                'points': self.current_stroke,
                'color': color,
                'width': width
            })
            self.current_stroke = []
            if event.button() == Qt.RightButton and hasattr(self, '_prev_eraser_state'):
                self.is_eraser = self._prev_eraser_state
            self.update()

    def clear_canvas(self):
        self.strokes = []
        self.update()


class DraftDialog(QDialog):
    def __init__(self, image_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Черновик (ЛКМ - Рисовать, ПКМ - Стереть)")
        self.resize(1100, 800)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        # Toolbar layout above the canvas
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        toolbar.setContentsMargins(0, 0, 0, 5)

        # Pencil tool
        self.pencil_btn = QPushButton("✏️ Рисовать", self)
        self.pencil_btn.setCheckable(True)
        self.pencil_btn.setChecked(True)
        self.pencil_btn.setCursor(Qt.PointingHandCursor)
        
        # Eraser tool
        self.eraser_btn = QPushButton("🧼 Ластик", self)
        self.eraser_btn.setCheckable(True)
        self.eraser_btn.setCursor(Qt.PointingHandCursor)

        def set_pencil():
            self.pencil_btn.setChecked(True)
            self.eraser_btn.setChecked(False)
            self.canvas.is_eraser = False
            self.update_toolbar_styles()
            
        def set_eraser():
            self.pencil_btn.setChecked(False)
            self.eraser_btn.setChecked(True)
            self.canvas.is_eraser = True
            self.update_toolbar_styles()

        self.pencil_btn.clicked.connect(set_pencil)
        self.eraser_btn.clicked.connect(set_eraser)

        toolbar.addWidget(self.pencil_btn)
        toolbar.addWidget(self.eraser_btn)
        toolbar.addSpacing(15)

        color_label = QLabel("Цвет:", self)
        color_label.setStyleSheet(f"font-weight: bold; color: {Theme.TEXT_SECONDARY};")
        toolbar.addWidget(color_label)

        self.colors = [
            ("#EF4444", "Красный"),
            ("#2563EB", "Синий"),
            ("#10B981", "Зелёный"),
            ("#0F172A", "Чёрный")
        ]
        self.color_btns = []
        for color_hex, name in self.colors:
            btn = QPushButton(self)
            btn.setToolTip(name)
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {color_hex};
                    border: 2px solid white;
                    border-radius: 12px;
                }}
                QPushButton:hover {{
                    border-color: #CBD5E1;
                }}
            """)
            btn.clicked.connect(lambda checked=False, col=color_hex: self.select_color(col))
            toolbar.addWidget(btn)
            self.color_btns.append((btn, color_hex))

        toolbar.addSpacing(15)

        width_label = QLabel("Толщина:", self)
        width_label.setStyleSheet(f"font-weight: bold; color: {Theme.TEXT_SECONDARY};")
        toolbar.addWidget(width_label)

        self.width_combo = QComboBox(self)
        self.width_combo.addItems(["Тонкий", "Средний", "Жирный"])
        self.width_combo.setCurrentIndex(0)
        self.width_combo.currentTextChanged.connect(self.select_width)
        toolbar.addWidget(self.width_combo)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        self.canvas = DraftCanvas(image_path, self)
        layout.addWidget(self.canvas, 1)

        bottom = QHBoxLayout()
        clear_btn = QPushButton("Очистить черновик", self)
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setIcon(qta.icon("fa5s.trash-alt", color=Theme.TEXT_SECONDARY))
        clear_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #F3F4F6;
                color: {Theme.TEXT_SECONDARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 10px 20px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #E5E7EB;
            }}
        """)
        clear_btn.clicked.connect(self.canvas.clear_canvas)
        bottom.addWidget(clear_btn)

        bottom.addStretch()

        close_btn = QPushButton("Закрыть", self)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setIcon(qta.icon("fa5s.times", color="white"))
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 10px 25px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_HOVER};
            }}
        """)
        close_btn.clicked.connect(self.close)
        bottom.addWidget(close_btn)

        layout.addLayout(bottom)
        self.update_toolbar_styles()

    def select_color(self, color_hex):
        self.canvas.pen_color = QColor(color_hex)
        self.pencil_btn.setChecked(True)
        self.eraser_btn.setChecked(False)
        self.canvas.is_eraser = False
        self.update_toolbar_styles()

    def select_width(self, text):
        if text == "Тонкий":
            self.canvas.pen_width = 3
        elif text == "Средний":
            self.canvas.pen_width = 6
        elif text == "Жирный":
            self.canvas.pen_width = 12

    def update_toolbar_styles(self):
        active_style = f"background-color: {Theme.PRIMARY}; color: white; border: none; font-weight: bold; padding: 6px 12px; border-radius: 8px;"
        inactive_style = f"background-color: white; color: {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER}; padding: 6px 12px; border-radius: 8px;"

        if self.pencil_btn.isChecked():
            self.pencil_btn.setStyleSheet(active_style)
            self.eraser_btn.setStyleSheet(inactive_style)
        else:
            self.pencil_btn.setStyleSheet(inactive_style)
            self.eraser_btn.setStyleSheet(active_style)

        active_color = self.canvas.pen_color.name().upper()
        for btn, color_hex in self.color_btns:
            if color_hex.upper() == active_color and not self.canvas.is_eraser:
                btn.setStyleSheet(f"background-color: {color_hex}; border: 2px solid {Theme.PRIMARY}; border-radius: 12px;")
            else:
                btn.setStyleSheet(f"background-color: {color_hex}; border: 2px solid white; border-radius: 12px;")


class TheoryDialog(QDialog):
    def __init__(self, task_num, filepath, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Теория к заданию №{task_num}")
        self.resize(900, 700)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        img_path = os.path.join(filepath, "teoriya", f"{task_num}.jpg")
        if not os.path.exists(img_path):
            QMessageBox.information(self, "Теория", f"Теоретический материал для задания №{task_num} пока отсутствует.")
            self.close()
            return

        self.img_widget = ImageWidget(self)
        self.img_widget.set_image(img_path)
        layout.addWidget(self.img_widget, 1)

        close_btn = QPushButton("Закрыть", self)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 10px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_HOVER};
            }}
        """)
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)


class ResultBarChart(QWidget):
    bar_clicked = Signal(int)

    def __init__(self, scores, parent=None):
        super().__init__(parent)
        self.scores = scores

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.white)

        num_bars = 10
        cw = self.width()
        ch = self.height()
        bar_w = int(cw * 0.065)
        gap = int((cw - num_bars * bar_w) / (num_bars + 1))
        max_h = int(ch * 0.65)
        base_y = ch - 40

        for i in range(num_bars):
            val = self.scores[i]
            x0 = gap + i * (bar_w + gap)
            bar_h = int(max_h * (0.5 + 0.5 * (1 if val == 1 else 0.5)))
            y0 = base_y - bar_h

            color_light = QColor("#DFF6DD") if val == 1 else QColor("#FFCCCC")
            color_dark = QColor("#0E6E0E") if val == 1 else QColor("#FF0000")

            rect = QRect(x0, y0, bar_w, bar_h)
            path = QPainterPath()
            path.addRoundedRect(QRectF(rect), 6, 6)

            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0, color_light)
            grad.setColorAt(1, color_dark)
            p.fillPath(path, grad)

            # Draw symbol ✓ or ✗
            symbol = "✓" if val == 1 else "✗"
            p.setPen(color_dark)
            p.setFont(QFont(Theme.FONT_FAMILY, 15, QFont.Bold))
            p.drawText(x0, y0 - 24, bar_w, 20, Qt.AlignCenter, symbol)

            # Draw label
            p.setPen(QColor(Theme.TEXT_PRIMARY))
            p.setFont(QFont(Theme.FONT_FAMILY, 10))
            p.drawText(x0, base_y + 10, bar_w, 20, Qt.AlignCenter, str(i + 1))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            cw = self.width()
            num_bars = 10
            bar_w = int(cw * 0.065)
            gap = int((cw - num_bars * bar_w) / (num_bars + 1))
            for i in range(num_bars):
                x0 = gap + i * (bar_w + gap)
                if x0 <= event.position().x() <= x0 + bar_w:
                    self.bar_clicked.emit(i)
                    break


class ReviewDialog(QDialog):
    def __init__(self, task_idx, image_path, student_ans, correct_ans, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Задание №{task_idx + 1} — разбор ошибки")
        self.resize(1150, 800)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(15)

        # Left layout containing toolbar and canvas
        left_layout = QVBoxLayout()
        left_layout.setSpacing(8)

        # Toolbar layout above the canvas
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        toolbar.setContentsMargins(0, 0, 0, 5)

        # Pencil tool
        self.pencil_btn = QPushButton("✏️ Рисовать", self)
        self.pencil_btn.setCheckable(True)
        self.pencil_btn.setChecked(True)
        self.pencil_btn.setCursor(Qt.PointingHandCursor)
        
        # Eraser tool
        self.eraser_btn = QPushButton("🧼 Ластик", self)
        self.eraser_btn.setCheckable(True)
        self.eraser_btn.setCursor(Qt.PointingHandCursor)

        def set_pencil():
            self.pencil_btn.setChecked(True)
            self.eraser_btn.setChecked(False)
            self.canvas.is_eraser = False
            self.update_toolbar_styles()
            
        def set_eraser():
            self.pencil_btn.setChecked(False)
            self.eraser_btn.setChecked(True)
            self.canvas.is_eraser = True
            self.update_toolbar_styles()

        self.pencil_btn.clicked.connect(set_pencil)
        self.eraser_btn.clicked.connect(set_eraser)

        toolbar.addWidget(self.pencil_btn)
        toolbar.addWidget(self.eraser_btn)
        toolbar.addSpacing(15)

        color_label = QLabel("Цвет:", self)
        color_label.setStyleSheet(f"font-weight: bold; color: {Theme.TEXT_SECONDARY};")
        toolbar.addWidget(color_label)

        self.colors = [
            ("#EF4444", "Красный"),
            ("#2563EB", "Синий"),
            ("#10B981", "Зелёный"),
            ("#0F172A", "Чёрный")
        ]
        self.color_btns = []
        for color_hex, name in self.colors:
            btn = QPushButton(self)
            btn.setToolTip(name)
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {color_hex};
                    border: 2px solid white;
                    border-radius: 12px;
                }}
                QPushButton:hover {{
                    border-color: #CBD5E1;
                }}
            """)
            btn.clicked.connect(lambda checked=False, col=color_hex: self.select_color(col))
            toolbar.addWidget(btn)
            self.color_btns.append((btn, color_hex))

        toolbar.addSpacing(15)

        width_label = QLabel("Толщина:", self)
        width_label.setStyleSheet(f"font-weight: bold; color: {Theme.TEXT_SECONDARY};")
        toolbar.addWidget(width_label)

        self.width_combo = QComboBox(self)
        self.width_combo.addItems(["Тонкий", "Средний", "Жирный"])
        self.width_combo.setCurrentIndex(0)
        self.width_combo.currentTextChanged.connect(self.select_width)
        toolbar.addWidget(self.width_combo)

        toolbar.addStretch()
        left_layout.addLayout(toolbar)

        self.canvas = DraftCanvas(image_path, self)
        left_layout.addWidget(self.canvas, 1)

        layout.addLayout(left_layout, 1)

        # Right control panel
        panel = QFrame(self)
        panel.setObjectName("panel")
        panel.setFixedWidth(280)
        panel.setStyleSheet(f"""
            QFrame#panel {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
            QLabel {{
                background: transparent;
            }}
        """)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(15, 15, 15, 15)
        panel_layout.setSpacing(12)

        title = QLabel("Разбор ошибки", panel)
        title.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        panel_layout.addWidget(title, alignment=Qt.AlignCenter)

        # Info widgets
        def add_info(label, value, color_val=None):
            row = QWidget(panel)
            row.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            
            lbl = QLabel(label, row)
            lbl.setStyleSheet(f"color: {Theme.TEXT_TERTIARY}; font-weight: bold;")
            row_layout.addWidget(lbl)
            
            val = QLabel(value, row)
            val.setWordWrap(True)
            if color_val:
                val.setStyleSheet(f"color: {color_val}; font-weight: bold;")
            else:
                val.setStyleSheet(f"color: {Theme.TEXT_PRIMARY};")
            row_layout.addWidget(val)
            panel_layout.addWidget(row)

        add_info("Задание:", str(task_idx + 1))
        add_info("Ваш ответ:", student_ans if student_ans else "—", Theme.DANGER)
        add_info("Верный ответ:", correct_ans if correct_ans else "—", Theme.SUCCESS)

        # Hint
        hint = QLabel("Черновик активен — рисуйте ЛКМ, стирайте ПКМ.", panel)
        hint.setWordWrap(True)
        hint.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; font-style: italic; margin-top: 15px;")
        panel_layout.addWidget(hint)

        panel_layout.addStretch()

        clear_btn = QPushButton("Очистить черновик", panel)
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setIcon(qta.icon("fa5s.trash-alt", color=Theme.TEXT_SECONDARY))
        clear_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #F3F4F6;
                color: {Theme.TEXT_SECONDARY};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                padding: 10px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #E5E7EB;
            }}
        """)
        clear_btn.clicked.connect(self.canvas.clear_canvas)
        panel_layout.addWidget(clear_btn)

        close_btn = QPushButton("Закрыть", panel)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setIcon(qta.icon("fa5s.times", color="white"))
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_HOVER};
            }}
        """)
        close_btn.clicked.connect(self.close)
        panel_layout.addWidget(close_btn)

        layout.addWidget(panel)
        self.update_toolbar_styles()

    def select_color(self, color_hex):
        self.canvas.pen_color = QColor(color_hex)
        self.pencil_btn.setChecked(True)
        self.eraser_btn.setChecked(False)
        self.canvas.is_eraser = False
        self.update_toolbar_styles()

    def select_width(self, text):
        if text == "Тонкий":
            self.canvas.pen_width = 3
        elif text == "Средний":
            self.canvas.pen_width = 6
        elif text == "Жирный":
            self.canvas.pen_width = 12

    def update_toolbar_styles(self):
        active_style = f"background-color: {Theme.PRIMARY}; color: white; border: none; font-weight: bold; padding: 6px 12px; border-radius: 8px;"
        inactive_style = f"background-color: white; color: {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER}; padding: 6px 12px; border-radius: 8px;"

        if self.pencil_btn.isChecked():
            self.pencil_btn.setStyleSheet(active_style)
            self.eraser_btn.setStyleSheet(inactive_style)
        else:
            self.pencil_btn.setStyleSheet(inactive_style)
            self.eraser_btn.setStyleSheet(active_style)

        active_color = self.canvas.pen_color.name().upper()
        for btn, color_hex in self.color_btns:
            if color_hex.upper() == active_color and not self.canvas.is_eraser:
                btn.setStyleSheet(f"background-color: {color_hex}; border: 2px solid {Theme.PRIMARY}; border-radius: 12px;")
            else:
                btn.setStyleSheet(f"background-color: {color_hex}; border: 2px solid white; border-radius: 12px;")


class ResultDialog(QDialog):
    def __init__(self, grade, total_score, duration, scores, correct_answers, answers, p, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Результат тестирования")
        self.resize(800, 680)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Header card
        header = QFrame(self)
        header.setObjectName("header")
        header.setStyleSheet("""
            QFrame#header {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 16px;
            }
        """)
        hl = QVBoxLayout(header)
        hl.setContentsMargins(20, 20, 20, 20)
        hl.setSpacing(6)

        color = Theme.SUCCESS if grade >= 4 else Theme.DANGER
        grade_lbl = QLabel(f"Оценка: {grade}", header)
        grade_lbl.setStyleSheet(f"font-size: 42px; font-weight: bold; color: {color};")
        hl.addWidget(grade_lbl, alignment=Qt.AlignCenter)

        score_lbl = QLabel(f"Правильных ответов: {total_score} из 10", header)
        score_lbl.setStyleSheet(f"font-size: 16px; color: {Theme.TEXT_SECONDARY};")
        hl.addWidget(score_lbl, alignment=Qt.AlignCenter)

        time_lbl = QLabel(f"Время: {duration}", header)
        time_lbl.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_TERTIARY};")
        hl.addWidget(time_lbl, alignment=Qt.AlignCenter)

        layout.addWidget(header)

        # Bar chart
        chart_card = QFrame(self)
        chart_card.setObjectName("chart_card")
        chart_card.setStyleSheet("""
            QFrame#chart_card {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 16px;
            }
        """)
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(15, 15, 15, 15)

        chart_title = QLabel("Нажмите на красный столбец для разбора ошибки:", chart_card)
        chart_title.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_TERTIARY};")
        cl.addWidget(chart_title)

        self.chart = ResultBarChart(scores, chart_card)
        cl.addWidget(self.chart, 1)
        layout.addWidget(chart_card, 1)

        # Hook click
        self.scores = scores
        self.correct_answers = correct_answers
        self.answers = answers
        self.p = p
        self.chart.bar_clicked.connect(self.on_bar_clicked)

        # Actions
        back_btn = QPushButton("Вернуться в меню", self)
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY};
                color: white;
                border: none;
                border-radius: 10px;
                padding: 14px;
                font-size: 15px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_HOVER};
            }}
        """)
        back_btn.clicked.connect(self.accept)
        layout.addWidget(back_btn)

    def on_bar_clicked(self, task_idx):
        if self.scores[task_idx] == 0:
            img_path = self.p[task_idx]
            student_ans = self.answers[task_idx]
            img_name = os.path.basename(img_path)
            correct_ans = self.correct_answers.get(img_name, "")
            
            self.hide()
            dlg = ReviewDialog(task_idx, img_path, student_ans, correct_ans, self)
            dlg.exec()
            self.show()


class OgeVariantWindow(QMainWindow):
    """Полный сценарий прохождения варианта ОГЭ на PySide6."""

    def __init__(self, parent=None):
        super().__init__()
        self.parent_window = parent
        self.setWindowTitle("ОГЭ Информатика")
        self.db_path = os.path.join(_state.filepath, "database.db")
        
        pending = _state.pending_test_data
        if not pending:
            return

        _state.utils.filelog("Формирую вариант")
        _state.students_data = []

        self.m = [str(x).strip() for x in pending.get("student", [])]
        self.task_images = list(pending.get("images", []))

        _state.pending_test_data = None
        self.nvar = self.m[4].strip()
        self.student_key = f"{self.m[0]}_{self.m[1]}_{self.m[2]}_{self.m[3]}"

        sessions = _state.utils.load_sessions()
        self.theory_total = 0
        is_restoring = False
        saved_data = {}

        _state.theory_used_tasks.clear()
        _state.skills_updated_flag = False
        _state.total_spent_before = 0
        _state.active_task = 0

        # Load session if matching
        if self.student_key in sessions:
            if str(sessions[self.student_key]["variant"]) == str(self.nvar):
                saved_data = sessions[self.student_key]
                is_restoring = True
                self.task_images = saved_data["images"]
                self.theory_total = saved_data.get("theory_total", 0)
                _state.total_spent_before = saved_data.get("total_spent_before", 0)
                _state.task_elapsed_time = {int(k): v for k, v in saved_data["elapsed_times"].items()}

        _state.start_time = time.perf_counter()
        _state.task_start_times = {i: 0 for i in range(10)}
        _state.task_start_times[0] = time.perf_counter()

        # Hide Tkinter if any or main dashboard
        if _state.main_window:
            _state.main_window.hide()

        self.setWindowTitle(f"ОГЭ Информатика | Вариант №{self.nvar}")
        self.showFullScreen()

        # Design UI
        self.setStyleSheet(f"background-color: {Theme.BG_BASE}; font-family: {Theme.FONT_FAMILY};")

        central = QWidget(self)
        self.setCentralWidget(central)

        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)

        # Splitter to allow resizing of left vs right panel
        splitter = QSplitter(Qt.Horizontal, self)
        splitter.setStyleSheet("QSplitter::handle { background-color: transparent; }")

        # Left Column (Task Visuals)
        left_panel = QFrame(splitter)
        left_panel.setObjectName("left_panel")
        left_panel.setStyleSheet(f"""
            QFrame#left_panel {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 16px;
            }}
        """)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(15, 15, 15, 15)
        left_layout.setSpacing(12)

        # Header inside Left Column
        left_header = QFrame(left_panel)
        left_header_layout = QHBoxLayout(left_header)
        left_header_layout.setContentsMargins(0, 0, 0, 0)
        
        self.task_title_label = QLabel("Задание № 1", left_header)
        self.task_title_label.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        left_header_layout.addWidget(self.task_title_label)

        # Timer Badge
        self.timer_badge = QLabel("00:00", left_header)
        self.timer_badge.setStyleSheet(f"""
            background-color: {Theme.PRIMARY_LIGHT};
            color: {Theme.PRIMARY};
            font-size: 16px;
            font-weight: bold;
            padding: 4px 15px;
            border-radius: 8px;
        """)
        left_header_layout.addWidget(self.timer_badge)

        left_header_layout.addStretch()

        # Action Buttons in Left Header
        # Theory
        self.theory_btn = QPushButton("Теория", left_header)
        self.theory_btn.setCursor(Qt.PointingHandCursor)
        self.theory_btn.setIcon(qta.icon("fa5s.graduation-cap", color=Theme.PRIMARY))
        self.theory_btn.setIconSize(QSize(14, 14))
        self.theory_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY};
                color: white;
            }}
        """)
        self.theory_btn.clicked.connect(self.on_theory_clicked)
        left_header_layout.addWidget(self.theory_btn)

        # Draft
        self.draft_btn = QPushButton("Черновик", left_header)
        self.draft_btn.setCursor(Qt.PointingHandCursor)
        self.draft_btn.setIcon(qta.icon("fa5s.pencil-alt", color=Theme.PRIMARY))
        self.draft_btn.setIconSize(QSize(14, 14))
        self.draft_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY};
                color: white;
            }}
        """)
        self.draft_btn.clicked.connect(self.on_draft_clicked)
        left_header_layout.addWidget(self.draft_btn)

        # Mail / Chat
        self.mail_btn = QPushButton("Почта", left_header)
        self.mail_btn.setCursor(Qt.PointingHandCursor)
        self.mail_btn.setIcon(qta.icon("fa5s.envelope", color=Theme.PRIMARY))
        self.mail_btn.setIconSize(QSize(14, 14))
        self.mail_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY};
                color: white;
            }}
        """)
        self.mail_btn.clicked.connect(self.on_mail_clicked)
        left_header_layout.addWidget(self.mail_btn)

        left_layout.addWidget(left_header)

        # Task Image viewer
        self.task_image_widget = ImageWidget(left_panel)
        left_layout.addWidget(self.task_image_widget, 1)

        splitter.addWidget(left_panel)

        # Right Column (Input & Navigation Controls)
        right_panel = QFrame(splitter)
        right_panel.setObjectName("right_panel")
        right_panel.setFixedWidth(240)
        right_panel.setStyleSheet(f"""
            QFrame#right_panel {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 16px;
            }}
        """)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(15, 15, 15, 15)
        right_layout.setSpacing(12)

        # Student badge card
        student_card = QFrame(right_panel)
        student_card.setObjectName("student_card")
        student_card.setStyleSheet(f"""
            QFrame#student_card {{
                background-color: {Theme.BG_BASE};
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        scl = QVBoxLayout(student_card)
        scl.setContentsMargins(12, 10, 12, 10)
        scl.setSpacing(4)
        
        name_lbl = QLabel(f"{self.m[1]} {self.m[2]}", student_card)
        name_lbl.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        scl.addWidget(name_lbl)

        info_lbl = QLabel(f"Класс: {self.m[0]} | Вариант №{self.nvar}", student_card)
        info_lbl.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        scl.addWidget(info_lbl)

        right_layout.addWidget(student_card)

        # Tasks navigation & answers scroll
        scroll = QScrollArea(right_panel)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 5, 0)
        scroll_layout.setSpacing(8)

        self.task_rows = []
        self.inputs = []
        self.buttons_ui = []

        for i in range(10):
            row = QFrame(scroll_content)
            row.setObjectName(f"row_{i}")
            self.task_rows.append(row)
            row.setStyleSheet(f"""
                QFrame#row_{i} {{
                    background-color: white;
                    border: 1px solid {Theme.BORDER};
                    border-radius: 8px;
                }}
            """)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 6, 6, 6)
            row_layout.setSpacing(8)

            btn = QPushButton(str(i + 1), row)
            btn.setFixedSize(36, 36)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: #F8FAFC;
                    color: {Theme.TEXT_SECONDARY};
                    border: 1px solid {Theme.BORDER};
                    border-radius: 8px;
                    font-weight: bold;
                }}
            """)
            btn.clicked.connect(lambda checked=False, idx=i: self.switch_task(idx))
            row_layout.addWidget(btn)
            self.buttons_ui.append(btn)

            entry = QLineEdit(row)
            entry.setPlaceholderText("Ответ")
            entry.setStyleSheet(f"""
                QLineEdit {{
                    border: 1px solid {Theme.BORDER};
                    border-radius: 6px;
                    padding: 6px;
                    font-size: 13px;
                }}
                QLineEdit:focus {{
                    border: 1px solid {Theme.PRIMARY};
                }}
            """)
            entry.textChanged.connect(self.on_answer_changed)
            row_layout.addWidget(entry, 1)
            self.inputs.append(entry)

            scroll_layout.addWidget(row)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        right_layout.addWidget(scroll, 1)

        # Bottom buttons
        bottom = QVBoxLayout()
        bottom.setSpacing(8)

        self.later_btn = QPushButton("Отложить", right_panel)
        self.later_btn.setCursor(Qt.PointingHandCursor)
        self.later_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.WARNING};
                color: white;
                border: none;
                border-radius: 10px;
                padding: 10px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #D97706;
            }}
        """)
        self.later_btn.clicked.connect(self.save_for_later)
        bottom.addWidget(self.later_btn)

        self.finish_btn = QPushButton("Сдать работу", right_panel)
        self.finish_btn.setCursor(Qt.PointingHandCursor)
        self.finish_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.SUCCESS};
                color: white;
                border: none;
                border-radius: 10px;
                padding: 14px;
                font-size: 15px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #059669;
            }}
        """)
        self.finish_btn.clicked.connect(self.submit_test)
        bottom.addWidget(self.finish_btn)

        right_layout.addLayout(bottom)

        splitter.addWidget(right_panel)

        # Set stretch factor of panels (left gets most, right stays compact)
        splitter.setSizes([1000, 240])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        main_layout.addWidget(splitter)

        # Timer setup
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_timer)
        self.timer.start(1000)

        # Fill inputs if restoring
        if is_restoring:
            saved_ans = saved_data.get("answers", [])
            for idx, ans in enumerate(saved_ans):
                if idx < len(self.inputs):
                    self.inputs[idx].setText(ans)

        # Load first task
        self.switch_task(0)

        # Check mail unread messages
        self.update_message_badge()

    def update_timer(self):
        elapsed = time.perf_counter() - _state.start_time + _state.total_spent_before
        minutes = int(elapsed // 60)
        seconds = int(elapsed % 60)
        timer_text = f"{minutes:02d}:{seconds:02d}"
        self.timer_badge.setText(timer_text)

        if elapsed >= 3000:
            self.timer_badge.setStyleSheet(f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.DANGER}; font-size: 16px; font-weight: bold; padding: 4px 15px; border-radius: 8px;")
        elif elapsed >= 1800:
            self.timer_badge.setStyleSheet(f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.WARNING}; font-size: 16px; font-weight: bold; padding: 4px 15px; border-radius: 8px;")
        else:
            self.timer_badge.setStyleSheet(f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY}; font-size: 16px; font-weight: bold; padding: 4px 15px; border-radius: 8px;")

    def switch_task(self, task_number):
        curr_t = time.perf_counter()
        
        # Save time spent on current active task
        if _state.active_task is not None:
            elapsed = curr_t - _state.task_start_times[_state.active_task]
            _state.task_elapsed_time[_state.active_task] = _state.task_elapsed_time.get(_state.active_task, 0) + elapsed

        # Switch to new task
        _state.active_task = task_number
        _state.task_start_times[task_number] = curr_t

        # Load image
        img_path = self.task_images[task_number]
        self.task_image_widget.set_image(img_path)
        self.task_title_label.setText(f"Задание № {task_number + 1}")

        # Update button highlights
        self.update_nav_buttons()

    def update_nav_buttons(self):
        for i, btn in enumerate(self.buttons_ui):
            ans = self.inputs[i].text().strip()
            row = self.task_rows[i]
            if i == _state.active_task:
                btn.setStyleSheet(f"background-color: {Theme.PRIMARY}; color: white; border: none; font-weight: bold; border-radius: 8px;")
                row.setStyleSheet(f"""
                    QFrame#row_{i} {{
                        background-color: #EFF6FF;
                        border: 1.5px solid {Theme.PRIMARY};
                        border-radius: 8px;
                    }}
                """)
            elif ans:
                btn.setStyleSheet(f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY}; border: none; font-weight: bold; border-radius: 8px;")
                row.setStyleSheet(f"""
                    QFrame#row_{i} {{
                        background-color: white;
                        border: 1px solid #BFDBFE;
                        border-radius: 8px;
                    }}
                """)
            else:
                btn.setStyleSheet(f"background-color: #F8FAFC; color: {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER}; font-weight: bold; border-radius: 8px;")
                row.setStyleSheet(f"""
                    QFrame#row_{i} {{
                        background-color: white;
                        border: 1px solid {Theme.BORDER};
                        border-radius: 8px;
                    }}
                """)

    def on_answer_changed(self):
        self.update_nav_buttons()

    def update_message_badge(self):
        try:
            student_id = _lookup_student_id(self.m)
            if student_id:
                msg_manager = MessageManager(self.db_path)
                unread_count = msg_manager.get_unread_count(student_id, for_student=True)
                if unread_count > 0:
                    self.mail_btn.setText(f"Почта ({unread_count})")
                    self.mail_btn.setIcon(qta.icon("fa5s.envelope", color="white"))
                    self.mail_btn.setStyleSheet(f"""
                        QPushButton {{
                            background-color: {Theme.PRIMARY};
                            color: white;
                            border: none;
                            border-radius: 8px;
                            padding: 8px 16px;
                            font-weight: bold;
                        }}
                    """)
                else:
                    self.mail_btn.setText("Почта")
                    self.mail_btn.setIcon(qta.icon("fa5s.envelope", color=Theme.PRIMARY))
                    self.mail_btn.setStyleSheet(f"""
                        QPushButton {{
                            background-color: {Theme.PRIMARY_LIGHT};
                            color: {Theme.PRIMARY};
                            border: none;
                            border-radius: 8px;
                            padding: 8px 16px;
                            font-weight: bold;
                        }}
                        QPushButton:hover {{
                            background-color: {Theme.PRIMARY};
                            color: white;
                        }}
                    """)
        except Exception as e:
            print(f"Error checking message badge: {e}")

    def on_theory_clicked(self):
        self.theory_total += 1
        current_task_idx = _state.active_task if _state.active_task is not None else 0
        task_num = current_task_idx + 1
        _state.theory_used_tasks[task_num] = _state.theory_used_tasks.get(task_num, 0) + 1

        dlg = TheoryDialog(task_num, _state.filepath, self)
        dlg.exec()

    def on_draft_clicked(self):
        current_task_idx = _state.active_task if _state.active_task is not None else 0
        img_path = self.task_images[current_task_idx]
        
        dlg = DraftDialog(img_path, self)
        dlg.exec()

    def on_mail_clicked(self):
        student_id = _lookup_student_id(self.m)
        if student_id is None:
            QMessageBox.critical(self, "Ошибка", "Не удалось определить ученика.")
            return

        dlg = StudentChatWindow(self, student_id, self.m, _state.filepath)
        dlg.exec()
        self.update_message_badge()

    def save_for_later(self):
        curr_t = time.perf_counter()
        if _state.active_task is not None:
            elapsed = curr_t - _state.task_start_times[_state.active_task]
            _state.task_elapsed_time[_state.active_task] = _state.task_elapsed_time.get(_state.active_task, 0) + elapsed

        session_duration = time.perf_counter() - _state.start_time

        current_answers = [inp.text().strip() for inp in self.inputs]
        session_data = {
            "variant": self.nvar,
            "date": self.m[5],
            "images": self.task_images,
            "answers": current_answers,
            "elapsed_times": _state.task_elapsed_time,
            "theory_total": self.theory_total,
            "total_spent_before": _state.total_spent_before + session_duration,
        }
        all_sessions = _state.utils.load_sessions()
        all_sessions[self.student_key] = session_data
        _state.utils.save_sessions(all_sessions)
        self.close()

    def submit_test(self):
        # Confirm submit
        reply = QMessageBox.question(
            self,
            "Сдать работу",
            "Вы уверены, что хотите завершить тестирование и сдать работу?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return

        # Disable all controls
        for inp in self.inputs:
            inp.setDisabled(True)
        self.finish_btn.setDisabled(True)
        self.later_btn.setDisabled(True)
        self.draft_btn.setDisabled(True)
        self.theory_btn.setDisabled(True)
        self.mail_btn.setDisabled(True)
        for btn in self.buttons_ui:
            btn.setDisabled(True)

        # Stop timer
        self.timer.stop()

        # Calculate time spendings
        curr_t = time.perf_counter()
        if _state.active_task is not None:
            elapsed = curr_t - _state.task_start_times[_state.active_task]
            _state.task_elapsed_time[_state.active_task] = _state.task_elapsed_time.get(_state.active_task, 0) + elapsed
            _state.active_task = None

        all_tasks_times = [_state.task_elapsed_time.get(task, 0) for task in range(10)]
        time_str = "|".join([f"{t + 1}-{int(e // 60)}.{int(e % 60):02d}" for t, e in enumerate(all_tasks_times)])

        final_seconds = (time.perf_counter() - _state.start_time) + _state.total_spent_before
        _state.time_prohojdenye = f"{int(final_seconds // 60):02d}:{int(final_seconds % 60):02d}"

        # Evaluate answers
        image_names = [os.path.basename(path) for path in self.task_images[:10]]
        correct_answers = {}
        try:
            correct_answers = get_answer_map(_state.filepath)
        except Exception:
            pass

        _state.total_score = 0
        _state.s = []
        scores_list = []
        task_results = []

        for i in range(10):
            user_ans = self.inputs[i].text().strip().lower()
            img_name = image_names[i]
            right_ans = correct_answers.get(img_name)
            is_solved = right_ans and user_ans == right_ans
            if is_solved:
                scores_list.append(1)
                _state.s.append(1)
                _state.total_score += 1
            else:
                scores_list.append(0)
                _state.s.append(0)
                _state.utils.oshibki(f"/{i + 1}/{img_name}\n")
            task_results.append((i + 1, img_name, is_solved))

        # Update student skills in DB
        Utils.update_student_skills_after_test(
            self.student_key, task_results, _state.filepath, _state.theory_used_tasks
        )

        _state.grade = _state.utils.calculate_grade(_state.total_score)
        user_ans_log = [inp.text().strip() if inp.text().strip() else "0" for inp in self.inputs]
        comp_name = os.environ.get("COMPUTERNAME", socket.gethostname())

        per_task_times = []
        for token in str(time_str).split("|"):
            if "-" in token:
                per_task_times.append(token.split("-", 1)[1])
            else:
                per_task_times.append(token)
        while len(per_task_times) < 10:
            per_task_times.append("0.00")

        tasks_payload = {}
        for i in range(10):
            tasks_payload[str(i + 1)] = {
                "image": image_names[i],
                "answer": user_ans_log[i],
                "is_solved": int(scores_list[i]),
                "time": per_task_times[i],
                "theory_used": int(_state.theory_used_tasks.get(i + 1, 0)),
            }

        _state.utils.delete_student_session(self.student_key)

        try:
            student_id = _lookup_student_id(self.m) or 0
            test_history_repo.insert_test_record(
                os.path.join(_state.filepath, "database.db"),
                student_id=student_id,
                test_date=str(self.m[5]).strip(),
                duration=str(_state.time_prohojdenye),
                total_score=_state.total_score,
                grade=_state.grade,
                theory_total=self.theory_total,
                computer_name=comp_name,
                tasks=tasks_payload,
                explicit_id=int(self.nvar) if str(self.nvar).isdigit() else None,
            )
        except Exception as e:
            print(f"Error inserting test record: {e}")

        _state.utils.update_uchenik_progress()

        # Display Result Dialog
        res_dialog = ResultDialog(
            grade=_state.grade,
            total_score=_state.total_score,
            duration=_state.time_prohojdenye,
            scores=scores_list,
            correct_answers=correct_answers,
            answers=[inp.text().strip() for inp in self.inputs],
            p=self.task_images,
            parent=self
        )
        res_dialog.exec()
        self.close()

    def closeEvent(self, event):
        # Stop timer
        self.timer.stop()
        
        # When closed, show the main dashboard and close the parameters dialog
        if _state.main_window:
            _state.main_window.show()
        elif self.parent_window and hasattr(self.parent_window, "parent_window") and self.parent_window.parent_window:
            self.parent_window.parent_window.show()
            
        if self.parent_window:
            self.parent_window.close()
            
        event.accept()
