"""Раздел «Переписка» Qt-админки.

Порт Tk-панели `app/chat/teacher_messages.py`: список чатов с учениками
(многочатовость), поиск и фильтр по классу, непрочитанные, пузыри
сообщений с вложениями-картинками, удаление сообщений, отправка с
вложением (выбор задания из истории ученика — Qt-диалог из потока
тестирования), автообновление раз в 5 секунд.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.messaging import MessageManager
from app.core.task_storage import TaskStorage
from app.ui_qt.testing.common import btn_style, set_icon
from app.ui_qt.testing.image_dialogs import ImageZoomDialog, TaskImagePickerDialog
from app.ui_qt.theme import Theme


class _ChatInput(QTextEdit):
    """Поле ввода: Enter отправляет, Shift+Enter — перенос строки."""

    submit = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            self.submit.emit()
            return
        super().keyPressEvent(event)


class StudentPickerDialog(QDialog):
    """Выбор ученика для начала переписки (порт Tk StudentPickerWindow)."""

    def __init__(
        self,
        students: dict[int, dict],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Выбор ученика")
        self.resize(520, 620)
        self.selected_student_id: int | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        title = QLabel("Начать переписку с учеником")
        title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        layout.addWidget(title)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по ФИО, классу…")
        self.search.setClearButtonEnabled(True)
        self.search.setStyleSheet(
            f"QLineEdit {{ border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" padding: 6px 12px; font-size: 13px; color: {Theme.TEXT_PRIMARY}; }}"
            f" QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.search.textChanged.connect(self._populate)
        layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.setStyleSheet(
            f"QListWidget {{ border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" background: {Theme.BG_PANEL}; color: {Theme.TEXT_PRIMARY}; font-size: 13px; }}"
            f" QListWidget::item {{ padding: 8px; }}"
            f" QListWidget::item:selected {{ background: {Theme.PRIMARY_LIGHT};"
            f" color: #1D4ED8; }}"
        )
        self.list.itemDoubleClicked.connect(self._on_select)
        layout.addWidget(self.list, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Отмена")
        cancel.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: {Theme.TEXT_PRIMARY};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px; padding: 7px 16px; }}"
            f" QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        ok = QPushButton("Открыть чат")
        ok.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        ok.clicked.connect(self._on_select)
        buttons.addWidget(ok)
        layout.addLayout(buttons)

        self._all = sorted(
            students.items(), key=lambda kv: (kv[1]["class"], kv[1]["lname"], kv[1]["fname"])
        )
        self._populate()
        self.search.setFocus()

    def _populate(self) -> None:
        query = self.search.text().strip().lower()
        self.list.clear()
        for sid, info in self._all:
            fio = f"{info['lname']} {info['fname']} {info['och']}".lower()
            klass = info["class"].lower()
            if query and query not in fio and query not in klass:
                continue
            item = QListWidgetItem(f"{info['class']}  —  {info['lname']} {info['fname']} {info['och']}")
            item.setData(Qt.UserRole, sid)
            self.list.addItem(item)

    def _on_select(self, *_args) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.selected_student_id = int(item.data(Qt.UserRole))
        self.accept()


class MessagesPage(QWidget):
    """Переписка учителя с учениками (Telegram-стиль)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath = _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)
        self.student_cache: dict[int, dict] = {}
        self.all_chats: list[dict] = []
        self.selected_student_id: int | None = None
        self.loaded_message_ids: set[int] = set()
        self._last_message_id = 0
        self.selected_task_image: str | None = None

        self._load_student_cache()
        self._build_ui()
        self._load_chat_list()

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(5000)
        self._auto_timer.timeout.connect(self._refresh_all)
        self._auto_timer.start()

    # ------------------------------------------------------------------ UI
    def _load_student_cache(self) -> None:
        try:
            for s in read_students_from_db(self.db_path):
                self.student_cache[int(s["id"])] = {
                    "class": s["klass"], "lname": s["lname"],
                    "fname": s["fname"], "och": s["och"],
                }
        except Exception as exc:
            print(f"Ошибка загрузки учеников из database.db: {exc}")

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---- Левая панель: список чатов ----
        left = QFrame()
        left.setFixedWidth(340)
        left.setStyleSheet(f"background-color: {Theme.BG_CARD};")
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        header = QFrame()
        header.setFixedHeight(60)
        header.setStyleSheet(f"background-color: {Theme.BG_PANEL};")
        h = QHBoxLayout(header)
        h.setContentsMargins(16, 8, 10, 8)
        title = QLabel("Переписка")
        title.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        h.addWidget(title)
        self.unread_badge = QLabel("")
        self.unread_badge.setStyleSheet(
            f"background-color: {Theme.DANGER}; color: white; border-radius: 12px;"
            "font-size: 12px; font-weight: bold; padding: 3px 9px;"
        )
        self.unread_badge.hide()
        h.addWidget(self.unread_badge)
        h.addStretch()
        new_chat_btn = QPushButton("+")
        new_chat_btn.setFixedSize(36, 36)
        new_chat_btn.setCursor(Qt.PointingHandCursor)
        new_chat_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.SUCCESS}; color: white; border: none;"
            f" border-radius: 18px; font-size: 18px; font-weight: bold; }}"
            f" QPushButton:hover {{ background-color: #15803D; }}"
        )
        new_chat_btn.setToolTip("Начать переписку")
        new_chat_btn.clicked.connect(self._open_student_selector)
        h.addWidget(new_chat_btn)
        refresh_btn = QPushButton("⟳")
        refresh_btn.setFixedSize(36, 36)
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: {Theme.TEXT_SECONDARY};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 18px; font-size: 15px; }}"
            f" QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        refresh_btn.setToolTip("Обновить")
        refresh_btn.clicked.connect(self._refresh_all)
        h.addWidget(refresh_btn)
        left_layout.addWidget(header)

        search_wrap = QVBoxLayout()
        search_wrap.setContentsMargins(10, 10, 10, 4)
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("Поиск по ФИО, классу…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setStyleSheet(
            f"QLineEdit {{ border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" padding: 6px 12px; font-size: 13px; background: {Theme.BG_PANEL};"
            f" color: {Theme.TEXT_PRIMARY}; }} QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.search_entry.textChanged.connect(lambda _t: self._filter_chat_list())
        search_wrap.addWidget(self.search_entry)
        self.class_filter = QComboBox()
        self.class_filter.setStyleSheet(
            f"QComboBox {{ border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" padding: 5px 12px; font-size: 12px; background: {Theme.BG_PANEL};"
            f" color: {Theme.TEXT_PRIMARY}; }}"
        )
        self.class_filter.addItem("Все классы")
        self.class_filter.addItems(self._get_unique_classes())
        self.class_filter.currentTextChanged.connect(lambda _t: self._filter_chat_list())
        search_wrap.addWidget(self.class_filter)
        left_layout.addLayout(search_wrap)

        self.chat_list = QListWidget()
        self.chat_list.setStyleSheet(
            f"QListWidget {{ background-color: {Theme.BG_CARD}; border: none;"
            f" color: {Theme.TEXT_PRIMARY}; }}"
            f" QListWidget::item {{ padding: 0px; border-bottom: 1px solid {Theme.BORDER}; }}"
            f" QListWidget::item:selected {{ background-color: {Theme.PRIMARY_LIGHT}; }}"
        )
        self.chat_list.itemClicked.connect(self._on_chat_item_clicked)
        left_layout.addWidget(self.chat_list, 1)
        layout.addWidget(left)

        # ---- Правая панель: сообщения ----
        right = QFrame()
        right.setStyleSheet(f"background-color: {Theme.BG_PANEL};")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.chat_title_label = QLabel("Выберите чат")
        self.chat_title_label.setFixedHeight(60)
        self.chat_title_label.setStyleSheet(
            f"background-color: {Theme.PRIMARY}; color: white;"
            "font-size: 16px; font-weight: bold; padding: 0 20px;"
        )
        right_layout.addWidget(self.chat_title_label)

        self.messages_scroll = QScrollArea()
        self.messages_scroll.setWidgetResizable(True)
        self.messages_scroll.setFrameShape(QScrollArea.NoFrame)
        self.messages_scroll.setStyleSheet(f"QScrollArea {{ background-color: {Theme.BG_CARD}; border: none; }}")
        self.messages_holder = QWidget()
        self.messages_holder.setStyleSheet(f"background-color: {Theme.BG_CARD};")
        self.messages_layout = QVBoxLayout(self.messages_holder)
        self.messages_layout.setContentsMargins(0, 8, 0, 8)
        self.messages_layout.addStretch()
        self.messages_scroll.setWidget(self.messages_holder)
        right_layout.addWidget(self.messages_scroll, 1)

        # Панель ввода.
        input_panel = QFrame()
        input_panel.setStyleSheet(f"background-color: {Theme.BG_PANEL};")
        ip = QVBoxLayout(input_panel)
        ip.setContentsMargins(15, 5, 15, 10)
        ip.setSpacing(5)
        self.attachment_frame = QFrame()
        self.attachment_frame.setStyleSheet("background: transparent;")
        self.attachment_layout = QHBoxLayout(self.attachment_frame)
        self.attachment_layout.setContentsMargins(0, 0, 0, 0)
        self.attachment_frame.hide()
        ip.addWidget(self.attachment_frame)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        attach_btn = QPushButton("📎")
        attach_btn.setFixedSize(45, 70)
        attach_btn.setCursor(Qt.PointingHandCursor)
        attach_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.TEXT_TERTIARY}; color: white;"
            f" border: none; border-radius: 10px; font-size: 18px; }}"
            f" QPushButton:hover {{ background-color: {Theme.TEXT_SECONDARY}; }}"
        )
        attach_btn.setToolTip("Прикрепить задание из истории ученика")
        attach_btn.clicked.connect(self._open_task_selector)
        input_row.addWidget(attach_btn)

        self.input_textbox = _ChatInput()
        self.input_textbox.setFixedHeight(70)
        self.input_textbox.setPlaceholderText("Сообщение…")
        self.input_textbox.setStyleSheet(
            f"QTextEdit {{ background-color: {Theme.BG_CARD}; border: 1px solid"
            f" {Theme.BORDER}; border-radius: 10px; padding: 6px 10px; font-size: 13px;"
            f" color: {Theme.TEXT_PRIMARY}; }}"
        )
        self.input_textbox.submit.connect(self._send_message)
        input_row.addWidget(self.input_textbox, 1)

        send_btn = QPushButton("Отправить")
        send_btn.setFixedSize(100, 70)
        send_btn.setCursor(Qt.PointingHandCursor)
        send_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.PRIMARY}; color: white; border: none;"
            f" border-radius: 10px; font-size: 13px; font-weight: bold; }}"
            f" QPushButton:hover {{ background-color: {Theme.PRIMARY_HOVER}; }}"
        )
        send_btn.clicked.connect(self._send_message)
        input_row.addWidget(send_btn)
        ip.addLayout(input_row)
        right_layout.addWidget(input_panel)
        layout.addWidget(right, 1)

        self._show_empty_chat()

    # ------------------------------------------------------------- чаты
    def _get_unique_classes(self) -> list[str]:
        return sorted({info["class"] for info in self.student_cache.values()})

    def _chat_from_summary(self, summary: dict) -> dict | None:
        student_id = summary.get("student_id")
        info = self.student_cache.get(student_id)
        if not info:
            return None
        return {
            "student_id": student_id,
            "class": info["class"], "lname": info["lname"],
            "fname": info["fname"], "och": info["och"],
            "last_message": summary.get("last_message") or "",
            "last_timestamp": summary.get("last_timestamp") or "",
            "unread_count": int(summary.get("unread_count") or 0),
            "total_messages": int(summary.get("total_messages") or 0),
        }

    def _load_chat_list(self) -> None:
        chats = [
            chat
            for chat in (
                self._chat_from_summary(item) for item in self.msg_manager.get_chat_summaries()
            )
            if chat is not None
        ]
        chats.sort(key=lambda x: x["last_timestamp"], reverse=True)
        self.all_chats = chats
        self._update_unread_badge(sum(c["unread_count"] for c in chats))
        self._filter_chat_list()

    def _filter_chat_list(self) -> None:
        query = self.search_entry.text().strip().lower()
        class_filter = self.class_filter.currentText()
        self.chat_list.clear()

        filtered = []
        for chat in self.all_chats:
            if class_filter != "Все классы" and chat["class"] != class_filter:
                continue
            if query:
                fio = f"{chat['lname']} {chat['fname']} {chat['och']}".lower()
                if query not in fio and query not in chat["class"].lower():
                    continue
            filtered.append(chat)

        if not filtered:
            placeholder = QListWidgetItem(
                "Нет чатов\n\nСообщения появятся здесь,\nкогда ученики напишут вам"
                if not self.all_chats
                else "Ничего не найдено"
            )
            placeholder.setFlags(Qt.NoItemFlags)
            placeholder.setForeground(Qt.GlobalColor.gray)
            placeholder.setTextAlignment(Qt.AlignCenter)
            self.chat_list.addItem(placeholder)
            return

        for chat in filtered:
            self.chat_list.addItem(self._make_chat_item(chat))

    def _make_chat_item(self, chat: dict) -> QListWidgetItem:
        fio = f"{chat['lname']} {chat['fname'][:1]}. {chat['och'][:1]}."
        try:
            time_str = datetime.strptime(
                chat["last_timestamp"], "%Y-%m-%d %H:%M:%S"
            ).strftime("%H:%M")
        except Exception:
            time_str = ""
        preview = (
            chat["last_message"][:40] + "…"
            if len(chat["last_message"]) > 40
            else chat["last_message"]
        )
        badge = f"   🔴{chat['unread_count']}" if chat["unread_count"] else ""
        item = QListWidgetItem(
            f"{fio}  ·  {chat['class']}\n{time_str}  {preview}{badge}"
        )
        item.setData(Qt.UserRole, chat["student_id"])
        return item

    def _on_chat_item_clicked(self, item: QListWidgetItem) -> None:
        student_id = item.data(Qt.UserRole)
        if student_id is not None:
            self._open_chat(int(student_id))

    def _open_chat(self, student_id: int) -> None:
        self.selected_student_id = student_id
        info = self.student_cache.get(student_id)
        if info:
            self.chat_title_label.setText(
                f"{info['lname']} {info['fname']} {info['och']} ({info['class']})"
            )
        self.msg_manager.mark_all_as_read(student_id, reader_type="teacher")
        for chat in self.all_chats:
            if chat["student_id"] == student_id:
                chat["unread_count"] = 0
                break
        self._update_unread_badge(sum(int(c.get("unread_count") or 0) for c in self.all_chats))
        self._load_messages()
        # Снять выделение непрочитанных в списке.
        for row in range(self.chat_list.count()):
            item = self.chat_list.item(row)
            if item.data(Qt.UserRole) == student_id:
                item.setText(item.text().split("   🔴")[0])

    def _update_unread_badge(self, count: int) -> None:
        if count > 0:
            self.unread_badge.setText(f" {count} ")
            self.unread_badge.show()
        else:
            self.unread_badge.hide()

    # -------------------------------------------------------- сообщения
    def _clear_messages(self) -> None:
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _load_messages(self) -> None:
        self._clear_messages()
        self.loaded_message_ids.clear()
        self._last_message_id = 0

        if not self.selected_student_id:
            self._show_empty_chat()
            return

        messages = self.msg_manager.get_messages(self.selected_student_id)
        if not messages:
            self._add_placeholder("Нет сообщений\nНапишите первое сообщение ученику!")
            return
        for msg in messages:
            self.messages_layout.addWidget(self._make_bubble(msg))
            self.loaded_message_ids.add(int(msg["message_id"]))
            self._last_message_id = max(self._last_message_id, int(msg["message_id"]))
        self._scroll_to_bottom()

    def _add_placeholder(self, text: str) -> None:
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(f"color: {Theme.TEXT_MUTED}; font-size: 14px; padding: 60px;")
        self.messages_layout.insertWidget(0, label)

    def _show_empty_chat(self) -> None:
        self._clear_messages()
        self._add_placeholder("Выберите чат из списка слева")

    def _make_bubble(self, msg: dict) -> QWidget:
        is_teacher = msg.get("sender_type") == "teacher"

        container = QFrame()
        container.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(container)
        cl.setContentsMargins(10, 4, 10, 4)

        bubble = QFrame()
        bubble.setMaximumWidth(560)
        bubble.setStyleSheet(
            f"QFrame {{ background-color: {Theme.PRIMARY if is_teacher else Theme.BG_PANEL};"
            "border-radius: 15px; }\n"
            "QLabel { background: transparent; }"
        )
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(4, 4, 10, 8)
        bl.setSpacing(4)

        # Удаление сообщения (учитель может удалять свои и любые).
        delete_row = QHBoxLayout()
        delete_row.addStretch()
        delete_btn = QPushButton("🗑")
        delete_btn.setFixedSize(26, 26)
        delete_btn.setCursor(Qt.PointingHandCursor)
        delete_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color:"
            f" {Theme.BG_PANEL if is_teacher else Theme.TEXT_TERTIARY}; border: none;"
            f" font-size: 13px; }}"
        )
        delete_btn.setToolTip("Удалить сообщение")
        delete_btn.clicked.connect(
            lambda checked=False, mid=int(msg["message_id"]): self._delete_message(mid)
        )
        delete_row.addWidget(delete_btn)
        bl.addLayout(delete_row)

        if msg.get("task_image"):
            image_file = TaskStorage(self.filepath).resolve_abs(msg["task_image"])
            image_widget = self._make_message_image(
                image_file or "", is_teacher
            )
            if image_widget is not None:
                bl.addWidget(image_widget)

        if msg.get("message_text"):
            text = QLabel(str(msg["message_text"]))
            text.setWordWrap(True)
            text.setStyleSheet(
                f"font-size: 13px; color:"
                f" {Theme.BG_PANEL if is_teacher else Theme.TEXT_PRIMARY}; padding: 4px 10px 0;"
            )
            bl.addWidget(text)

        timestamp = str(msg.get("timestamp", ""))
        try:
            time_str = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S").strftime("%H:%M")
        except Exception:
            time_str = timestamp
        time_label = QLabel(time_str)
        time_label.setStyleSheet(
            f"font-size: 10px; color: {'#DCE6F5' if is_teacher else Theme.TEXT_TERTIARY};"
        )
        bl.addWidget(time_label, 0, Qt.AlignRight)

        if is_teacher:
            cl.addWidget(bubble)
            cl.addStretch(1)
        else:
            cl.addStretch(1)
            cl.addWidget(bubble)
        return container

    def _make_message_image(self, image_path: str, is_teacher: bool) -> QWidget | None:
        try:
            pixmap = QPixmap(image_path)
            if pixmap.isNull():
                print(f"Изображение не найдено: {image_path}")
                return None
            holder = QFrame()
            holder.setStyleSheet(
                f"QFrame {{ background-color: transparent; border-radius: 10px;"
                f"border: 1px solid {Theme.BG_PANEL if is_teacher else Theme.BORDER}; }}"
            )
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(8, 8, 4, 0)
            thumb = QLabel()
            thumb.setPixmap(
                pixmap.scaled(360, 360, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
            thumb.setCursor(Qt.PointingHandCursor)
            thumb.setToolTip("Нажмите, чтобы открыть в полном размере")
            thumb.mousePressEvent = lambda event, p=image_path: self._open_image_viewer(p)
            hl.addWidget(thumb)
            return holder
        except Exception as exc:
            print(f"Ошибка загрузки изображения: {exc}")
            return None

    def _open_image_viewer(self, image_path: str) -> None:
        viewer = ImageZoomDialog(image_path, "Изображение задания", self)
        viewer.show()
        viewer.raise_()
        viewer.activateWindow()

    def _scroll_to_bottom(self) -> None:
        def _do() -> None:
            bar = self.messages_scroll.verticalScrollBar()
            bar.setValue(bar.maximum())

        QTimer.singleShot(30, _do)

    # ------------------------------------------------------------- ввод
    def _open_task_selector(self) -> None:
        if not self.selected_student_id:
            QMessageBox.warning(self, "Предупреждение", "Сначала выберите чат ученика")
            return
        picker = TaskImagePickerDialog(
            self, self.selected_student_id, self.filepath, self._on_task_selected
        )
        picker.show()
        picker.raise_()
        picker.activateWindow()

    def _on_task_selected(self, task_image_path: str) -> None:
        self.selected_task_image = task_image_path
        self._show_attachment_preview()

    def _show_attachment_preview(self) -> None:
        while self.attachment_layout.count():
            item = self.attachment_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not self.selected_task_image:
            self.attachment_frame.hide()
            return
        self.attachment_frame.show()

        preview = QFrame()
        preview.setStyleSheet(
            f"QFrame {{ background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid"
            f" {Theme.PRIMARY}; border-radius: 8px; }} QLabel {{ background: transparent; }}"
        )
        pv = QHBoxLayout(preview)
        pv.setContentsMargins(8, 4, 8, 4)
        image_path = TaskStorage(self.filepath).resolve_abs(self.selected_task_image)
        if image_path:
            thumb = QLabel()
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                thumb.setPixmap(
                    pixmap.scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
            pv.addWidget(thumb)
        name = QLabel(f"Прикреплено: {self.selected_task_image}")
        name.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_PRIMARY};")
        pv.addWidget(name, 1)
        remove_btn = QPushButton("✕")
        remove_btn.setFixedSize(28, 28)
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.DANGER}; color: white; border: none;"
            f" border-radius: 14px; font-size: 12px; }}"
        )
        remove_btn.clicked.connect(self._remove_attachment)
        pv.addWidget(remove_btn)
        self.attachment_layout.addWidget(preview)

    def _remove_attachment(self) -> None:
        self.selected_task_image = None
        self._show_attachment_preview()

    def _send_message(self) -> None:
        if not self.selected_student_id:
            QMessageBox.warning(self, "Предупреждение", "Выберите чат для отправки сообщения")
            return
        message_text = self.input_textbox.toPlainText().strip()
        if not message_text and not self.selected_task_image:
            return
        try:
            self.msg_manager.send_message(
                student_id=self.selected_student_id,
                sender_type="teacher",
                message_text=message_text,
                sender_id=None,
                task_image=self.selected_task_image,
            )
            self.input_textbox.clear()
            self.selected_task_image = None
            self._show_attachment_preview()
            self._add_new_messages()
            self._load_chat_list()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось отправить сообщение:\n{exc}")

    # -------------------------------------------------------- обновление
    def _refresh_all(self) -> None:
        self._load_chat_list()
        if self.selected_student_id:
            self._add_new_messages()

    def _add_new_messages(self) -> None:
        if not self.selected_student_id:
            return
        messages = self.msg_manager.get_messages(
            self.selected_student_id, after_id=self._last_message_id
        )
        added = False
        for msg in messages:
            message_id = int(msg["message_id"])
            if message_id in self.loaded_message_ids:
                continue
            self.messages_layout.addWidget(self._make_bubble(msg))
            self.loaded_message_ids.add(message_id)
            self._last_message_id = max(self._last_message_id, message_id)
            added = True
        if added:
            self._scroll_to_bottom()

    def _open_student_selector(self) -> None:
        dialog = StudentPickerDialog(self.student_cache, self)
        if dialog.exec() == QDialog.Accepted and dialog.selected_student_id:
            self._open_chat(dialog.selected_student_id)
            self._load_chat_list()

    def _delete_message(self, message_id: int) -> None:
        try:
            self.msg_manager.delete_message(message_id)
            self._load_messages()
            self._load_chat_list()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось удалить сообщение:\n{exc}")
