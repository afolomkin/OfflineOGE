import os
import sys
import json
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QScrollArea, QWidget,
    QLabel, QLineEdit, QPushButton, QFrame, QMessageBox, QInputDialog
)
from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QFont, QColor

from app import _state
from app.core.messaging import MessageManager
from qapp.ui_qt.theme import Theme
import qtawesome as qta


class MessageBubble(QWidget):
    def __init__(self, text, is_student=True, timestamp=None, task_image=None, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        
        # Outer bubble frame
        bubble = QFrame(self)
        bubble_layout = QVBoxLayout(bubble)
        bubble_layout.setContentsMargins(12, 10, 12, 10)
        bubble_layout.setSpacing(4)

        # Image attachment if present
        if task_image:
            img_label = QLabel("📎 Задача: " + os.path.basename(task_image), bubble)
            img_label.setStyleSheet("font-weight: bold; font-size: 11px;")
            bubble_layout.addWidget(img_label)

        # Text label
        msg_label = QLabel(text, bubble)
        msg_label.setWordWrap(True)
        msg_label.setStyleSheet("font-size: 13px; font-weight: normal; background: transparent; border: none;")
        bubble_layout.addWidget(msg_label)

        # Timestamp
        time_label = QLabel(timestamp or "", bubble)
        time_label.setAlignment(Qt.AlignRight | Qt.AlignBottom)
        bubble_layout.addWidget(time_label)

        if is_student:
            layout.addStretch()
            layout.addWidget(bubble)
            bubble.setStyleSheet(f"""
                QFrame {{
                    background-color: {Theme.PRIMARY};
                    border-radius: 12px;
                    border-top-right-radius: 2px;
                }}
                QLabel {{
                    color: white;
                }}
            """)
            time_label.setStyleSheet("font-size: 10px; color: rgba(255,255,255,0.7); background: transparent;")
        else:
            layout.addWidget(bubble)
            layout.addStretch()
            bubble.setStyleSheet(f"""
                QFrame {{
                    background-color: #F3F4F6;
                    border: 1px solid #E5E7EB;
                    border-radius: 12px;
                    border-top-left-radius: 2px;
                }}
                QLabel {{
                    color: #1F2937;
                }}
            """)
            time_label.setStyleSheet(f"font-size: 10px; color: {Theme.TEXT_TERTIARY}; background: transparent;")


class StudentChatWindow(QDialog):
    """Окно чата ученика с учителем (нативный PySide6 в стиле Telegram)."""

    def __init__(self, parent, student_id, student_info, filepath):
        super().__init__(parent)
        self.parent_window = parent
        self.student_id = student_id
        self.student_info = student_info
        self.filepath = filepath
        self.db_path = os.path.join(filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)
        self.loaded_message_ids = set()
        self.selected_task_image = None
        
        self.setWindowTitle("Чат с преподавателем")
        self.resize(500, 600)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        # Mark all messages as read
        try:
            self.msg_manager.mark_all_as_read(student_id, reader_type='student')
        except Exception as e:
            print(f"Error marking messages read: {e}")

        # Main Layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # Header Frame
        header = QFrame(self)
        header.setObjectName("header")
        header.setStyleSheet(f"""
            QFrame#header {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(15, 10, 15, 10)
        
        title_label = QLabel(f"Чат с преподавателем", header)
        title_label.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        header_layout.addWidget(title_label)

        header_layout.addStretch()

        refresh_btn = QPushButton(" Обновить", header)
        refresh_btn.setIcon(qta.icon("fa5s.sync-alt", color=Theme.PRIMARY, color_active="white"))
        refresh_btn.setIconSize(QSize(14, 14))
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.PRIMARY};
                border: none;
                border-radius: 6px;
                padding: 6px 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY};
                color: white;
            }}
        """)
        refresh_btn.clicked.connect(self.load_messages)
        header_layout.addWidget(refresh_btn)

        layout.addWidget(header)

        # Scroll Area for Messages
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(f"""
            QScrollArea {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)

        self.scroll_content = QWidget()
        self.scroll_content.setStyleSheet("background-color: white;")
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setContentsMargins(10, 10, 10, 10)
        self.scroll_layout.setSpacing(8)
        self.scroll_layout.addStretch()

        self.scroll.setWidget(self.scroll_content)
        layout.addWidget(self.scroll, 1)

        # Attachment Status bar
        self.attach_bar = QFrame(self)
        self.attach_bar_layout = QHBoxLayout(self.attach_bar)
        self.attach_bar_layout.setContentsMargins(5, 2, 5, 2)
        self.attach_label = QLabel("", self.attach_bar)
        self.attach_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #D97706;")
        self.attach_bar_layout.addWidget(self.attach_label)
        self.attach_bar.hide()
        layout.addWidget(self.attach_bar)

        # Input Frame
        input_frame = QFrame(self)
        input_frame.setObjectName("input_frame")
        input_frame.setStyleSheet(f"""
            QFrame#input_frame {{
                background-color: white;
                border: 1px solid {Theme.BORDER};
                border-radius: 12px;
            }}
        """)
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(10, 8, 10, 8)
        input_layout.setSpacing(8)

        # Attach button
        self.attach_btn = QPushButton(input_frame)
        self.attach_btn.setFixedSize(36, 36)
        self.attach_btn.setCursor(Qt.PointingHandCursor)
        self.attach_btn.setIcon(qta.icon("fa5s.paperclip", color=Theme.TEXT_SECONDARY))
        self.attach_btn.setIconSize(QSize(16, 16))
        self.attach_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #F3F4F6;
                border: 1px solid {Theme.BORDER};
                border-radius: 18px;
            }}
            QPushButton:hover {{
                background-color: #E5E7EB;
            }}
        """)
        self.attach_btn.clicked.connect(self.on_attach_clicked)
        input_layout.addWidget(self.attach_btn)

        # Text input
        self.text_input = QLineEdit(input_frame)
        self.text_input.setPlaceholderText("Напишите сообщение...")
        self.text_input.setStyleSheet("""
            QLineEdit {
                border: none;
                padding: 6px;
                font-size: 13px;
                background-color: transparent;
            }
        """)
        self.text_input.returnPressed.connect(self.send_message)
        input_layout.addWidget(self.text_input, 1)

        # Send button
        self.send_btn = QPushButton(" Отправить", input_frame)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setIcon(qta.icon("fa5s.paper-plane", color="white"))
        self.send_btn.setIconSize(QSize(14, 14))
        self.send_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {Theme.PRIMARY};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px 16px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_HOVER};
            }}
        """)
        self.send_btn.clicked.connect(self.send_message)
        input_layout.addWidget(self.send_btn)

        layout.addWidget(input_frame)

        # Timer for auto-refresh
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.load_messages)
        self.refresh_timer.start(3000)

        # Load initial messages
        self.load_messages()

    def load_messages(self):
        try:
            messages = self.msg_manager.get_messages(self.student_id)
        except Exception as e:
            print(f"Error loading messages: {e}")
            return

        new_messages = [msg for msg in messages if msg['message_id'] not in self.loaded_message_ids]
        if not new_messages:
            return

        # Mark as read
        try:
            self.msg_manager.mark_all_as_read(self.student_id, reader_type='student')
        except Exception:
            pass

        # Add message bubbles
        # Remove spacer
        spacer = self.scroll_layout.takeAt(self.scroll_layout.count() - 1)

        for msg in new_messages:
            is_student = (msg['sender_type'] == 'student')
            
            # Format timestamp
            time_str = ""
            try:
                dt = datetime.strptime(msg['timestamp'], "%Y-%m-%d %H:%M:%S")
                time_str = dt.strftime("%H:%M")
            except Exception:
                time_str = msg['timestamp']

            bubble = MessageBubble(
                text=msg['message_text'],
                is_student=is_student,
                timestamp=time_str,
                task_image=msg.get('task_image')
            )
            self.scroll_layout.addWidget(bubble)
            self.loaded_message_ids.add(msg['message_id'])

        # Add spacer back
        self.scroll_layout.addStretch()

        # Scroll to bottom
        QTimer.singleShot(50, self.scroll_to_bottom)

    def scroll_to_bottom(self):
        self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum())

    def on_attach_clicked(self):
        if self.selected_task_image:
            # Already attached, remove it
            self.selected_task_image = None
            self.attach_bar.hide()
            self.attach_btn.setIcon(qta.icon("fa5s.paperclip", color=Theme.TEXT_SECONDARY))
            return

        # Let the user select which task image to attach
        items = [f"Задание {i}" for i in range(1, 11)]
        item, ok = QInputDialog.getItem(self, "Прикрепить изображение задания", "Выберите задание:", items, 0, False)
        if ok and item:
            task_idx = int(item.split()[-1]) - 1
            # Retrieve pending images list from active test if available, or fall back
            try:
                # We can grab files from the active test or pending_test_data
                p = getattr(self.parent_window, 'task_images', [])
                if p and task_idx < len(p):
                    # Save relative path
                    rel_path = os.path.relpath(p[task_idx], _state.filepath)
                    self.selected_task_image = rel_path
                    self.attach_label.setText(f"📎 Прикреплено: {item} ({os.path.basename(rel_path)})")
                    self.attach_bar.show()
                    self.attach_btn.setIcon(qta.icon("fa5s.times", color=Theme.TEXT_SECONDARY))
            except Exception as e:
                print(f"Error attaching image: {e}")

    def send_message(self):
        text = self.text_input.text().strip()
        if not text and not self.selected_task_image:
            return

        try:
            self.msg_manager.send_message(
                student_id=self.student_id,
                sender_type='student',
                message_text=text,
                sender_id=self.student_id,
                task_image=self.selected_task_image
            )
            self.text_input.clear()
            self.selected_task_image = None
            self.attach_bar.hide()
            self.attach_btn.setIcon(qta.icon("fa5s.paperclip", color=Theme.TEXT_SECONDARY))
            self.load_messages()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось отправить сообщение:\n{e}")

    def closeEvent(self, event):
        self.refresh_timer.stop()
        event.accept()
