"""Раздел «Переписка» Qt-админки.

Порт Tk-панели `app/chat/teacher_messages.py`: список чатов с учениками
(многочатовость), поиск и фильтр по классу, непрочитанные, пузыри
сообщений с вложениями-картинками, удаление сообщений, отправка с
вложением (выбор задания из истории ученика — Qt-диалог из потока
тестирования), автообновление раз в 5 секунд.
"""

from __future__ import annotations

import os
import sqlite3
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
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.db_pool import SCREEN_TIMEOUT, get_connection, read_connection
from app.core.messaging import MessageManager
from app.core.task_storage import TaskStorage
from app.ui_qt.design.icons import set_icon
from app.ui_qt.design.widgets import (
    empty_state,
    make_button,
    remove_window_close_button,
)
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
        remove_window_close_button(self)
        self.resize(520, 620)
        self.selected_student_id: int | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        title = QLabel("Начать переписку с учеником")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(title)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по ФИО, классу…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._populate)
        layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.setStyleSheet(
            f"QListWidget {{ border: 1px solid {Theme.BORDER};"
            f" border-radius: {Theme.RADIUS_SM}px; background: {Theme.BG_PANEL};"
            f" color: {Theme.TEXT_PRIMARY}; font-size: {Theme.FONT_SIZE_BODY}px; }}"
            " QListWidget::item { padding: 8px; }"
            f" QListWidget::item:selected {{ background: {Theme.PRIMARY_LIGHT};"
            f" color: {Theme.TEXT_PRIMARY}; }}"
        )
        self.list.itemDoubleClicked.connect(self._on_select)
        layout.addWidget(self.list, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = make_button("Отмена", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        ok = make_button("Открыть чат", "primary", icon="fa5s.comments")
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
        self._chat_summary_signature: tuple | None = None
        self.selected_student_id: int | None = None
        self.loaded_message_ids: set[int] = set()
        self._last_message_id = 0
        self._last_seen_message_id: int | None = None
        self.selected_task_image: str | None = None

        self._load_student_cache()
        self._build_ui()
        self._load_chat_list()

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(5000)
        self._auto_timer.timeout.connect(self._refresh_all)
        self._auto_timer.start()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._auto_timer.isActive():
            self._auto_timer.start()
        self._refresh_all()

    def hideEvent(self, event):  # noqa: N802
        self._auto_timer.stop()
        super().hideEvent(event)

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
        left.setObjectName("chatListPane")
        left.setFixedWidth(340)
        left.setStyleSheet(
            f"QFrame#chatListPane {{ background-color: {Theme.BG_PANEL};"
            f" border-right: 1px solid {Theme.BORDER}; }}"
            "QFrame#chatListPane QLabel { background: transparent; }"
        )
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("chatListHeader")
        header.setFixedHeight(60)
        header.setStyleSheet(
            f"QFrame#chatListHeader {{ background-color: {Theme.BG_PANEL};"
            f" border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        h = QHBoxLayout(header)
        h.setContentsMargins(16, 8, 10, 8)
        h.setSpacing(8)
        title = QLabel("Переписка")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        h.addWidget(title)
        self.unread_badge = QLabel("")
        self.unread_badge.setStyleSheet(
            f"background-color: {Theme.DANGER}; color: white;"
            f" border-radius: {Theme.RADIUS_SM}px;"
            f" font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            "padding: 2px 8px;"
        )
        self.unread_badge.hide()
        h.addWidget(self.unread_badge)
        h.addStretch()
        new_chat_btn = make_button("", "success", icon="fa5s.plus", height=36)
        new_chat_btn.setFixedWidth(36)
        new_chat_btn.setToolTip("Начать переписку")
        new_chat_btn.clicked.connect(self._open_student_selector)
        h.addWidget(new_chat_btn)
        refresh_btn = make_button("", "secondary", icon="fa5s.sync-alt", height=36)
        refresh_btn.setFixedWidth(36)
        refresh_btn.setToolTip("Обновить")
        refresh_btn.clicked.connect(self._refresh_all)
        h.addWidget(refresh_btn)
        left_layout.addWidget(header)

        search_wrap = QVBoxLayout()
        search_wrap.setContentsMargins(12, 10, 12, 6)
        search_wrap.setSpacing(8)
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("Поиск по ФИО, классу…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.textChanged.connect(lambda _t: self._filter_chat_list())
        search_wrap.addWidget(self.search_entry)
        self.class_filter = QComboBox()
        self.class_filter.addItem("Все классы")
        self.class_filter.addItems(self._get_unique_classes())
        self.class_filter.currentTextChanged.connect(lambda _t: self._filter_chat_list())
        search_wrap.addWidget(self.class_filter)
        left_layout.addLayout(search_wrap)

        self.chat_list = QListWidget()
        self.chat_list.setStyleSheet(
            f"QListWidget {{ background-color: {Theme.BG_PANEL}; border: none;"
            f" color: {Theme.TEXT_PRIMARY}; font-size: {Theme.FONT_SIZE_BODY}px; }}"
            f" QListWidget::item {{ padding: 8px 12px;"
            f" border-bottom: 1px solid {Theme.DIVIDER}; }}"
            f" QListWidget::item:selected {{ background-color: {Theme.PRIMARY_LIGHT};"
            f" color: {Theme.TEXT_PRIMARY}; }}"
        )
        self.chat_list.itemClicked.connect(self._on_chat_item_clicked)
        left_layout.addWidget(self.chat_list, 1)
        layout.addWidget(left)

        # ---- Правая панель: сообщения ----
        right = QFrame()
        right.setObjectName("chatPane")
        right.setStyleSheet(f"QFrame#chatPane {{ background-color: {Theme.BG_PANEL}; }}")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.chat_title_label = QLabel("Выберите чат")
        self.chat_title_label.setObjectName("chatTitle")
        self.chat_title_label.setFixedHeight(60)
        self.chat_title_label.setStyleSheet(
            f"QLabel#chatTitle {{ background-color: {Theme.BG_PANEL};"
            f" color: {Theme.TEXT_PRIMARY}; border-bottom: 1px solid {Theme.BORDER};"
            f" font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
            "padding: 0 20px; }"
        )
        right_layout.addWidget(self.chat_title_label)

        self.messages_scroll = QScrollArea()
        self.messages_scroll.setObjectName("messagesScroll")
        self.messages_scroll.setWidgetResizable(True)
        self.messages_scroll.setFrameShape(QScrollArea.NoFrame)
        self.messages_scroll.setStyleSheet(
            f"QScrollArea#messagesScroll {{ background-color: {Theme.BG_CARD};"
            " border: none; }"
        )
        self.messages_holder = QWidget()
        self.messages_holder.setObjectName("messagesHolder")
        self.messages_holder.setStyleSheet(
            f"QWidget#messagesHolder {{ background-color: {Theme.BG_CARD}; }}"
        )
        self.messages_layout = QVBoxLayout(self.messages_holder)
        self.messages_layout.setContentsMargins(0, 8, 0, 8)
        self.messages_layout.addStretch()
        self.messages_scroll.setWidget(self.messages_holder)
        right_layout.addWidget(self.messages_scroll, 1)

        # Панель ввода.
        input_panel = QFrame()
        input_panel.setObjectName("chatInput")
        input_panel.setStyleSheet(
            f"QFrame#chatInput {{ background-color: {Theme.BG_PANEL};"
            f" border-top: 1px solid {Theme.BORDER}; }}"
        )
        ip = QVBoxLayout(input_panel)
        ip.setContentsMargins(12, 8, 12, 12)
        ip.setSpacing(6)
        self.attachment_frame = QFrame()
        self.attachment_frame.setStyleSheet("background: transparent;")
        self.attachment_layout = QHBoxLayout(self.attachment_frame)
        self.attachment_layout.setContentsMargins(0, 0, 0, 0)
        self.attachment_frame.hide()
        ip.addWidget(self.attachment_frame)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        attach_btn = make_button(
            "", "secondary", icon="fa5s.paperclip", height=64
        )
        attach_btn.setFixedWidth(48)
        attach_btn.setToolTip("Прикрепить задание из истории ученика")
        attach_btn.clicked.connect(self._open_task_selector)
        input_row.addWidget(attach_btn)

        self.input_textbox = _ChatInput()
        self.input_textbox.setFixedHeight(64)
        self.input_textbox.setPlaceholderText("Сообщение…")
        self.input_textbox.setStyleSheet(
            f"QTextEdit {{ background-color: {Theme.BG_CARD}; border: 1px solid"
            f" {Theme.BORDER}; border-radius: {Theme.RADIUS_SM}px; padding: 8px 10px;"
            f" font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY}; }}"
            "QTextEdit:focus { border-color: " + Theme.PRIMARY + "; }"
        )
        self.input_textbox.submit.connect(self._send_message)
        input_row.addWidget(self.input_textbox, 1)

        send_btn = make_button(
            "Отправить", "primary", icon="fa5s.paper-plane", height=64
        )
        send_btn.setFixedWidth(120)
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

    def _ensure_students(self, student_ids) -> bool:
        """Догружает учеников, появившихся уже после открытия админки."""
        missing = [
            int(sid)
            for sid in student_ids
            if sid is not None and int(sid) not in self.student_cache
        ]
        if not missing:
            return False
        placeholders = ",".join("?" * len(missing))
        try:
            # Список учеников для экрана переписки: короткий экранный таймаут.
            with read_connection(self.db_path, timeout=SCREEN_TIMEOUT) as conn:
                rows = conn.execute(
                    "SELECT id, COALESCE(klass, ''), lname, fname, COALESCE(och, '')"
                    f" FROM students WHERE id IN ({placeholders})",
                    missing,
                ).fetchall()
        except sqlite3.Error:
            return False
        for sid, klass, lname, fname, och in rows:
            self.student_cache[int(sid)] = {
                "class": klass,
                "lname": lname,
                "fname": fname,
                "och": och,
            }
        return bool(rows)

    def _refresh_class_filter(self) -> None:
        current = self.class_filter.currentText()
        classes = self._get_unique_classes()
        if classes == [
            self.class_filter.itemText(i) for i in range(1, self.class_filter.count())
        ]:
            return
        self.class_filter.blockSignals(True)
        self.class_filter.clear()
        self.class_filter.addItem("Все классы")
        self.class_filter.addItems(classes)
        index = self.class_filter.findText(current)
        self.class_filter.setCurrentIndex(index if index >= 0 else 0)
        self.class_filter.blockSignals(False)

    def _load_chat_list(self) -> None:
        summaries = self.msg_manager.get_chat_summaries()
        if self._ensure_students(
            summary.get("student_id") for summary in summaries
        ):
            self._refresh_class_filter()
        chats = [
            chat
            for chat in (
                self._chat_from_summary(item) for item in summaries
            )
            if chat is not None
        ]
        chats.sort(key=lambda x: x["last_timestamp"], reverse=True)
        self.all_chats = chats
        self._update_unread_badge(sum(c["unread_count"] for c in chats))

        # Автообновление раз в 5 секунд не должно пересобирать список,
        # если в переписках ничего не изменилось: иначе сбрасывается скролл.
        signature = tuple(
            (
                chat["student_id"],
                chat["last_timestamp"],
                chat["last_message"],
                chat["unread_count"],
                chat["total_messages"],
            )
            for chat in chats
        )
        if signature == self._chat_summary_signature:
            return
        self._chat_summary_signature = signature
        self._filter_chat_list()

    def _filter_chat_list(self) -> None:
        query = self.search_entry.text().strip().lower()
        class_filter = self.class_filter.currentText()
        scroll = self.chat_list.verticalScrollBar().value()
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

        if self.selected_student_id is not None:
            for row in range(self.chat_list.count()):
                item = self.chat_list.item(row)
                if item.data(Qt.UserRole) == self.selected_student_id:
                    self.chat_list.setCurrentRow(row)
                    break
        self.chat_list.verticalScrollBar().setValue(scroll)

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
        badge = f"   [{chat['unread_count']}]" if chat["unread_count"] else ""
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
        self._mark_selected_chat_read()
        self._load_messages()

    def _mark_selected_chat_read(self) -> None:
        student_id = self.selected_student_id
        if student_id is None:
            return
        try:
            self.msg_manager.mark_all_as_read(student_id, reader_type="teacher")
        except Exception:
            pass
        for chat in self.all_chats:
            if chat["student_id"] == student_id:
                chat["unread_count"] = 0
                break
        self._update_unread_badge(
            sum(int(c.get("unread_count") or 0) for c in self.all_chats)
        )
        # Снять выделение непрочитанных в списке.
        for row in range(self.chat_list.count()):
            item = self.chat_list.item(row)
            if item.data(Qt.UserRole) == student_id:
                item.setText(item.text().split("   [")[0])
                break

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
                widget.hide()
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
        label = empty_state(text)
        label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent; padding: 60px;"
        )
        self.messages_layout.insertWidget(0, label)

    def _show_empty_chat(self) -> None:
        self._clear_messages()
        self._add_placeholder("Выберите чат\nСписок переписок слева")

    def _make_bubble(self, msg: dict) -> QWidget:
        is_teacher = msg.get("sender_type") == "teacher"

        container = QFrame()
        container.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(container)
        cl.setContentsMargins(10, 4, 10, 4)

        bubble = QFrame()
        bubble.setObjectName("messageBubble")
        bubble.setMaximumWidth(560)
        bubble.setStyleSheet(
            f"QFrame#messageBubble {{ background-color:"
            f" {Theme.PRIMARY if is_teacher else Theme.BG_PANEL};"
            f" border: 1px solid {Theme.PRIMARY if is_teacher else Theme.BORDER};"
            f" border-radius: {Theme.RADIUS_MD}px; }}"
            "QFrame#messageBubble QLabel { background: transparent; }"
        )
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(4, 4, 10, 8)
        bl.setSpacing(4)

        # Удаление сообщения (учитель может удалять свои и любые).
        delete_row = QHBoxLayout()
        delete_row.addStretch()
        delete_btn = make_button("", "ghost", height=24)
        delete_btn.setFixedSize(26, 26)
        delete_btn.setToolTip("Удалить сообщение")
        set_icon(
            delete_btn,
            "fa5s.trash-alt",
            Theme.TEXT_ON_PRIMARY if is_teacher else Theme.TEXT_TERTIARY,
            12,
        )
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
                f"font-size: {Theme.FONT_SIZE_BODY}px; color:"
                f" {Theme.TEXT_ON_PRIMARY if is_teacher else Theme.TEXT_PRIMARY};"
                "padding: 4px 10px 0;"
            )
            bl.addWidget(text)

        review_test_id = msg.get("review_test_id")
        if review_test_id:
            review_btn = make_button(
                "Открыть решение", "success", "fa5s.search", height=30
            )
            review_btn.setToolTip(
                "Открыть окно проверки: задания, ответы и черновики ученика"
            )
            review_btn.clicked.connect(
                lambda _checked=False, tid=int(review_test_id): self._open_review(
                    tid
                )
            )
            bl.addWidget(review_btn, 0, Qt.AlignLeft)

        timestamp = str(msg.get("timestamp", ""))
        try:
            time_str = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S").strftime("%H:%M")
        except Exception:
            time_str = timestamp
        time_label = QLabel(time_str)
        time_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f" color: {'#DCE6F5' if is_teacher else Theme.TEXT_TERTIARY};"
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
            holder.setObjectName("messageImage")
            holder.setStyleSheet(
                f"QFrame#messageImage {{ background-color: transparent;"
                f" border-radius: {Theme.RADIUS_SM}px;"
                f" border: 1px solid"
                f" {Theme.PRIMARY_HOVER if is_teacher else Theme.BORDER}; }}"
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

    def _open_review(self, test_id: int) -> None:
        """Открывает окно проверки по ссылке из письма о варианте.

        Окно то же, что из журнала: задания, ответы, черновики и заметки
        учителя поверх решения.
        """
        from app.core import test_history_repo

        try:
            record = test_history_repo.get_record(self.db_path, int(test_id))
        except sqlite3.Error as exc:
            QMessageBox.warning(
                self,
                "Не удалось открыть решение",
                f"База недоступна:\n{exc}",
            )
            return
        if record is None:
            QMessageBox.information(
                self,
                "Решение не найдено",
                "Запись теста ещё не сохранена в базу или была удалена.",
            )
            return

        student_name = " ".join(
            part
            for part in (
                record.get("lname"),
                record.get("fname"),
                record.get("och"),
            )
            if part
        ).strip()
        test_info = {
            "test_id": record.get("id"),
            "student_id": record.get("student_id"),
            "variant_num": str(record.get("id") or ""),
            "student_name": student_name,
            "klass": record.get("klass") or "",
            "test_date": record.get("test_date") or "",
            "total_score": record.get("total_score") or 0,
            "grade": record.get("grade") or 0,
            "tasks": record.get("tasks") or {},
        }
        from app.ui_qt.bridge import app_bridge

        app_bridge.open_draft_review.emit(test_info, 0)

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
                widget.hide()
                widget.deleteLater()
        if not self.selected_task_image:
            self.attachment_frame.hide()
            return
        self.attachment_frame.show()

        preview = QFrame()
        preview.setObjectName("attachmentPreview")
        preview.setStyleSheet(
            f"QFrame#attachmentPreview {{ background-color: {Theme.PRIMARY_LIGHT};"
            f" border: 1px solid {Theme.BORDER};"
            f" border-radius: {Theme.RADIUS_SM}px; }}"
            "QFrame#attachmentPreview QLabel { background: transparent; }"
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
        name.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_PRIMARY};"
        )
        pv.addWidget(name, 1)
        remove_btn = make_button("", "danger", icon="fa5s.times", height=26)
        remove_btn.setFixedSize(28, 28)
        remove_btn.setToolTip("Убрать вложение")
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
        # MAX(message_id) — одно чтение по первичному ключу. Пока новых
        # сообщений нет, полные сводки чатов не пересчитываются: на сетевой
        # базе автообновление раз в 5 секунд иначе читало всю таблицу
        # messages даже на пустом экране.
        try:
            latest = self.msg_manager.latest_message_id()
        except Exception:
            latest = None
        if latest is None or latest != self._last_seen_message_id:
            try:
                self._load_chat_list()
            except Exception as exc:  # noqa: BLE001 — автообновление не критично
                print(f"[messages] не удалось обновить список чатов: {exc}")
            else:
                # Запоминаем только после успешного чтения: сбой из-за
                # занятой базы не должен «заморозить» список до следующего
                # нового сообщения.
                self._last_seen_message_id = latest
        # Лента выбранного чата читается после последнего id (индекс), это
        # дёшево и должно обновляться каждые 5 секунд.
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
            self._mark_selected_chat_read()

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
