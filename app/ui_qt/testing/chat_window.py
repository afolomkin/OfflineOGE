"""Qt-окно чата ученика с учителем (порт StudentChatWindow с Tk)."""

from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.messaging import MessageManager
from app.core.task_storage import TaskStorage
from app.ui_qt.design.widgets import (
    make_button,
    page_background,
    remove_window_close_button,
    tint,
)
from app.ui_qt.theme import Theme
from app.ui_qt.testing.image_dialogs import ImageZoomDialog, TaskImagePickerDialog


def _mini_button(text: str, kind: str, size: int = 28) -> QPushButton:
    """Компактная квадратная кнопка для превью и цитат."""
    button = make_button(text, kind, height=size)
    button.setFixedWidth(size)
    button.setStyleSheet(
        button.styleSheet() + "QPushButton { padding: 0; font-size: 11px; }"
    )
    return button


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


class StudentChatWindow(QMainWindow):
    """Чат ученика с учителем во время теста (Telegram-стиль)."""

    closed = Signal()

    def __init__(
        self,
        student_id: int,
        student_info: list | None = None,
        filepath: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.student_id = student_id
        self.student_info = student_info or []
        self.filepath = filepath or _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self.msg_manager = MessageManager(self.db_path)
        self.loaded_message_ids: set[int] = set()
        self._last_message_id = 0
        self.selected_task_image: str | None = None
        self.reply_to_message: dict | None = None

        self.saved_data = self._load_saved_data()
        self.current_variant = (self.saved_data or {}).get("variant")

        self.setWindowTitle("Чат с учителем")
        remove_window_close_button(self)
        self.setMinimumSize(600, 500)
        self.resize(1000, 800)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)

        self.msg_manager.mark_all_as_read(self.student_id, reader_type="student")

        self._build_ui()
        self._load_messages()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(5000)
        self._refresh_timer.timeout.connect(self._add_new_messages)
        self._refresh_timer.start()

    # ------------------------------------------------------------------ data
    def _load_saved_data(self) -> dict | None:
        try:
            saved_file = os.path.join(self.filepath, f"saved_data_{self.student_id}.json")
            if os.path.exists(saved_file):
                with open(saved_file, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            print(f"[StudentChat] ошибка загрузки saved_data: {e}")
        return None

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        page_background(central)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addWidget(self._build_messages_area(), 1)
        root.addWidget(self._build_input_panel())

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("chat-header")
        bar.setFixedHeight(64)
        bar.setStyleSheet(
            f"QFrame#chat-header {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 16, 0)
        layout.setSpacing(12)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        title = QLabel("Чат с учителем")
        title.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        text.addWidget(title)

        info = list(self.student_info) + [""] * 4
        fio = " ".join(part for part in info[1:4] if part).strip()
        subtitle_text = " · ".join(part for part in (fio, info[0]) if part) or (
            "Переписка во время теста"
        )
        subtitle = QLabel(subtitle_text)
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        text.addWidget(subtitle)
        layout.addLayout(text)
        layout.addStretch()

        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self._load_messages)
        layout.addWidget(refresh_btn)

        close_btn = make_button("Закрыть", "ghost", "fa5s.times")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        return bar

    def _build_messages_area(self) -> QWidget:
        self._messages_scroll = QScrollArea()
        self._messages_scroll.setWidgetResizable(True)
        self._messages_scroll.setFrameShape(QFrame.NoFrame)
        self._messages_scroll.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        inner = QWidget()
        inner.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        self._messages_layout = QVBoxLayout(inner)
        self._messages_layout.setContentsMargins(10, 8, 10, 8)
        self._messages_layout.setSpacing(4)
        self._messages_scroll.setWidget(inner)
        return self._messages_scroll

    def _build_input_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("inputPanel")
        panel.setStyleSheet(
            f"QFrame#inputPanel {{ background-color: {Theme.BG_PANEL};"
            f"border-top: 1px solid {Theme.BORDER}; }}\n"
            "QLabel { background: transparent; }"
        )
        panel.setFixedHeight(150)
        vl = QVBoxLayout(panel)
        vl.setContentsMargins(15, 6, 15, 10)
        vl.setSpacing(4)

        # превью ответа
        self._reply_frame = QWidget()
        self._reply_frame.setStyleSheet("background: transparent;")
        self._reply_layout = QHBoxLayout(self._reply_frame)
        self._reply_layout.setContentsMargins(0, 0, 0, 0)
        self._reply_layout.setSpacing(6)
        vl.addWidget(self._reply_frame)
        self._show_reply_preview()

        # превью вложения
        self._attach_frame = QWidget()
        self._attach_frame.setStyleSheet("background: transparent;")
        self._attach_layout = QHBoxLayout(self._attach_frame)
        self._attach_layout.setContentsMargins(0, 0, 0, 0)
        self._attach_layout.setSpacing(6)
        vl.addWidget(self._attach_frame)
        self._show_attachment_preview()

        row = QHBoxLayout()
        row.setSpacing(10)

        attach_btn = make_button("", "secondary", "fa5s.paperclip", height=64)
        attach_btn.setFixedWidth(56)
        attach_btn.setToolTip("Прикрепить изображение задания")
        attach_btn.clicked.connect(self._open_task_selector)
        row.addWidget(attach_btn)

        self.input_textbox = _ChatInput()
        self.input_textbox.setPlaceholderText("Введите сообщение… (Enter — отправить)")
        self.input_textbox.setAcceptRichText(False)
        self.input_textbox.setStyleSheet(
            f"QTextEdit {{ background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_MD}px; padding: 8px 10px; font-size: 13px;"
            f"color: {Theme.TEXT_PRIMARY}; }}\n"
            f"QTextEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.input_textbox.submit.connect(self._send_message)
        row.addWidget(self.input_textbox, 1)

        send_btn = make_button(
            "Отправить", "primary", "fa5s.paper-plane", height=64
        )
        send_btn.setFixedWidth(132)
        send_btn.clicked.connect(self._send_message)
        row.addWidget(send_btn)

        vl.addLayout(row, 1)
        return panel

    # ------------------------------------------------------------------ messages
    def _clear_messages(self) -> None:
        while self._messages_layout.count():
            item = self._messages_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _load_messages(self) -> None:
        """Полная перезагрузка ленты (кнопка ⟳ и после отправки)."""
        self._clear_messages()
        self.loaded_message_ids.clear()
        self._last_message_id = 0

        try:
            messages = self.msg_manager.get_messages(self.student_id)
        except Exception as e:
            messages = []
            print(f"[StudentChat] ошибка загрузки сообщений: {e}")

        if not messages:
            placeholder = QLabel("Пока нет сообщений\nНапишите первое сообщение учителю!")
            placeholder.setAlignment(Qt.AlignCenter)
            placeholder.setStyleSheet(
                f"font-size: 15px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            self._messages_layout.addWidget(placeholder)
            return

        first_unread_idx = None
        for idx, msg in enumerate(messages):
            if msg.get("sender_type") == "teacher" and not msg.get("is_read"):
                first_unread_idx = idx
                break

        for idx, msg in enumerate(messages):
            if first_unread_idx is not None and idx == first_unread_idx:
                self._messages_layout.addWidget(self._make_unread_separator())
            widget = (
                self._make_review_notice(msg)
                if msg.get("review_test_id")
                else self._make_bubble(msg)
            )
            self._messages_layout.addWidget(widget)
            message_id = int(msg["message_id"])
            self.loaded_message_ids.add(message_id)
            self._last_message_id = max(self._last_message_id, message_id)

        self._scroll_to_bottom()

    def _add_new_messages(self) -> None:
        """Автообновление: запрашивает только сообщения после последнего."""
        # если лента пуста (плейсхолдер) — проверяем лёгкий max(id) до полного запроса
        if not self.loaded_message_ids:
            try:
                latest = self.msg_manager.latest_message_id()
            except Exception:
                return
            if latest <= getattr(self, "_empty_check_latest_id", 0):
                return
            self._empty_check_latest_id = latest
            self._load_messages()
            return
        try:
            messages = self.msg_manager.get_messages(
                self.student_id, after_id=self._last_message_id
            )
        except Exception:
            return
        if not messages:
            return
        try:
            self.msg_manager.mark_all_as_read(self.student_id, reader_type="student")
        except Exception:
            pass
        for msg in messages:
            message_id = int(msg["message_id"])
            if message_id in self.loaded_message_ids:
                continue
            widget = (
                self._make_review_notice(msg)
                if msg.get("review_test_id")
                else self._make_bubble(msg)
            )
            self._messages_layout.addWidget(widget)
            self.loaded_message_ids.add(message_id)
            self._last_message_id = max(self._last_message_id, message_id)
        self._scroll_to_bottom()

    def _make_unread_separator(self) -> QWidget:
        container = QFrame()
        container.setStyleSheet("background: transparent;")
        vl = QVBoxLayout(container)
        vl.setContentsMargins(0, 10, 0, 10)
        label = QLabel("— Новые сообщения —")
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {Theme.DANGER};"
            "background: transparent;"
        )
        vl.addWidget(label)
        return container

    def _make_review_notice(self, msg: dict) -> QWidget:
        """Служебная заметка о том, что результат варианта ушёл учителю.

        Письмо хранится как сообщение ученика (так учитель видит его в своём
        чате и в счётчике непрочитанных), но ученику показывается нейтральной
        плашкой, а не его собственным пузырём.
        """
        container = QFrame()
        container.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.addStretch(1)

        notice = QFrame()
        notice.setMaximumWidth(520)
        notice.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL};"
            f" border: 1px solid {Theme.BORDER};"
            f" border-radius: {Theme.RADIUS_MD}px; }}"
            "QLabel { background: transparent; }"
        )
        inner = QVBoxLayout(notice)
        inner.setContentsMargins(12, 8, 12, 8)
        inner.setSpacing(2)

        text = QLabel(
            str(
                msg.get("message_text")
                or "Результат варианта отправлен учителю."
            )
        )
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignCenter)
        text.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f" color: {Theme.TEXT_SECONDARY};"
        )
        inner.addWidget(text)

        timestamp = str(msg.get("timestamp", ""))
        try:
            from datetime import datetime

            time_str = datetime.strptime(
                timestamp, "%Y-%m-%d %H:%M:%S"
            ).strftime("%H:%M")
        except Exception:
            time_str = ""
        if time_str:
            time_label = QLabel(time_str)
            time_label.setAlignment(Qt.AlignCenter)
            time_label.setStyleSheet(
                f"font-size: 10px; color: {Theme.TEXT_TERTIARY};"
            )
            inner.addWidget(time_label)

        layout.addWidget(notice)
        layout.addStretch(1)
        return container

    def _make_bubble(self, msg: dict) -> QWidget:
        is_teacher = msg.get("sender_type") == "teacher"

        container = QFrame()
        container.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(container)
        cl.setContentsMargins(10, 4, 10, 4)

        bubble = QFrame()
        bubble.setMaximumWidth(560)
        bubble.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL if is_teacher else Theme.PRIMARY};"
            "border-radius: 15px; }\n"
            "QLabel { background: transparent; }"
        )
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(4, 4, 10, 8)
        bl.setSpacing(4)

        # цитата ответа
        if msg.get("reply_to_message_id") and msg.get("reply_to_text"):
            bl.addWidget(self._make_reply_quote(msg, is_teacher))

        # вложенное изображение
        if msg.get("task_image"):
            image_file = TaskStorage(self.filepath).resolve_abs(msg["task_image"])
            image_widget = self._make_message_image(
                image_file or "", is_teacher
            )
            if image_widget is not None:
                bl.addWidget(image_widget)

        # текст
        if msg.get("message_text"):
            text = QLabel(str(msg["message_text"]))
            text.setWordWrap(True)
            text.setStyleSheet(
                f"font-size: 13px; color: {Theme.TEXT_ON_PRIMARY if not is_teacher else Theme.TEXT_PRIMARY};"
                "padding: 4px 10px 0;"
            )
            bl.addWidget(text)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(10, 0, 0, 0)
        timestamp = str(msg.get("timestamp", ""))
        try:
            from datetime import datetime

            time_str = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S").strftime("%H:%M")
        except Exception:
            time_str = timestamp
        time_label = QLabel(time_str)
        time_label.setStyleSheet(
            f"font-size: 10px; color: {Theme.TEXT_TERTIARY if is_teacher else '#DCE6F5'};"
            "background: transparent;"
        )
        bottom.addWidget(time_label)
        bottom.addStretch()
        if is_teacher:
            reply_btn = make_button("Ответить", "success", height=24)
            reply_btn.setFixedWidth(78)
            reply_btn.setStyleSheet(
                reply_btn.styleSheet()
                + "QPushButton { font-size: 11px; padding: 0 8px; }"
            )
            reply_btn.clicked.connect(lambda checked=False, m=dict(msg): self._set_reply_to_message(m))
            bottom.addWidget(reply_btn)
        bl.addLayout(bottom)

        if is_teacher:
            cl.addWidget(bubble)
            cl.addStretch(1)
        else:
            cl.addStretch(1)
            cl.addWidget(bubble)
        return container

    def _make_reply_quote(self, msg: dict, is_teacher: bool) -> QWidget:
        quote = QFrame()
        quote.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_CARD if is_teacher else Theme.PRIMARY_HOVER};"
            "border-radius: 8px; }\n"
            "QLabel { background: transparent; }"
        )
        ql = QHBoxLayout(quote)
        ql.setContentsMargins(8, 6, 8, 6)
        ql.setSpacing(8)

        bar = QFrame()
        bar.setFixedWidth(3)
        bar.setStyleSheet(f"background-color: {Theme.PRIMARY}; border-radius: 1px;")
        ql.addWidget(bar)

        content = QVBoxLayout()
        content.setSpacing(2)
        sender = "Учитель" if msg.get("reply_to_sender_type") == "teacher" else "Вы"
        sender_label = QLabel(sender)
        sender_label.setStyleSheet(
            f"font-size: 10px; font-weight: bold; color: {Theme.TEXT_SECONDARY if is_teacher else '#E0E6F0'};"
        )
        content.addWidget(sender_label)
        reply_text = str(msg.get("reply_to_text", "") or "")
        if len(reply_text) > 100:
            reply_text = reply_text[:100] + "…"
        if reply_text:
            text_label = QLabel(reply_text)
            text_label.setWordWrap(True)
            text_label.setStyleSheet(
                f"font-size: 11px; color: {Theme.TEXT_SECONDARY if is_teacher else '#E0E6F0'};"
            )
            content.addWidget(text_label)
        if msg.get("reply_to_task_image"):
            attach = QLabel("📎 Изображение")
            attach.setStyleSheet(
                f"font-size: 11px; color: {Theme.TEXT_SECONDARY if is_teacher else '#E0E6F0'};"
            )
            content.addWidget(attach)
        ql.addLayout(content, 1)
        return quote

    def _make_message_image(self, image_path: str, is_teacher: bool) -> QWidget | None:
        try:
            pixmap = QPixmap(image_path)
            if pixmap.isNull():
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
        except Exception as e:
            print(f"[StudentChat] ошибка загрузки изображения: {e}")
            return None

    def _open_image_viewer(self, image_path: str) -> None:
        viewer = ImageZoomDialog(image_path, "Изображение задания", self)
        viewer.show()
        viewer.raise_()
        viewer.activateWindow()

    def _scroll_to_bottom(self) -> None:
        def _do() -> None:
            bar = self._messages_scroll.verticalScrollBar()
            bar.setValue(bar.maximum())

        QTimer.singleShot(0, _do)

    # ------------------------------------------------------------------ reply
    def _set_reply_to_message(self, msg: dict) -> None:
        self.reply_to_message = msg
        self._show_reply_preview()
        self.input_textbox.setFocus()

    def _show_reply_preview(self) -> None:
        while self._reply_layout.count():
            item = self._reply_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        if not self.reply_to_message:
            self._reply_frame.hide()
            return
        preview = QFrame()
        preview.setStyleSheet(
            f"QFrame {{ background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid {Theme.PRIMARY};"
            "border-radius: 5px; }\n"
            "QLabel { background: transparent; }"
        )
        pl = QHBoxLayout(preview)
        pl.setContentsMargins(8, 4, 4, 4)
        pl.setSpacing(6)
        bar = QFrame()
        bar.setFixedWidth(3)
        bar.setStyleSheet(f"background-color: {Theme.PRIMARY}; border-radius: 1px;")
        pl.addWidget(bar)
        reply_text = str(self.reply_to_message.get("message_text", "") or "")
        if len(reply_text) > 80:
            reply_text = reply_text[:80] + "…"
        display = f"↩ Ответ на: {reply_text}" if reply_text else "↩ Ответ на сообщение"
        label = QLabel(display)
        label.setStyleSheet(f"color: {Theme.TEXT_PRIMARY}; font-size: 11px;")
        pl.addWidget(label, 1)
        cancel = _mini_button("✕", "danger")
        cancel.clicked.connect(self._cancel_reply)
        pl.addWidget(cancel)
        self._reply_layout.addWidget(preview)
        self._reply_frame.show()

    def _cancel_reply(self) -> None:
        self.reply_to_message = None
        self._show_reply_preview()

    # ------------------------------------------------------------------ attach
    def _open_task_selector(self) -> None:
        selector = TaskImagePickerDialog(
            self,
            self.student_id,
            self.filepath,
            self._on_task_selected,
            current_variant=self.current_variant,
            active_variant_data=self.saved_data,
        )
        selector.show()
        selector.raise_()
        selector.activateWindow()

    def _on_task_selected(self, task_image_path: str) -> None:
        self.selected_task_image = task_image_path
        self._show_attachment_preview()

    def _show_attachment_preview(self) -> None:
        while self._attach_layout.count():
            item = self._attach_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        if not self.selected_task_image:
            self._attach_frame.hide()
            return
        preview = QFrame()
        preview.setStyleSheet(
            f"QFrame {{ background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid {Theme.PRIMARY};"
            "border-radius: 5px; }\n"
            "QLabel { background: transparent; }"
        )
        pl = QHBoxLayout(preview)
        pl.setContentsMargins(6, 3, 4, 3)
        pl.setSpacing(6)

        image_path = TaskStorage(self.filepath).resolve_abs(self.selected_task_image)
        if image_path:
            pixmap = QPixmap(image_path)
            if not pixmap.isNull():
                thumb = QLabel()
                thumb.setPixmap(
                    pixmap.scaled(24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                pl.addWidget(thumb)

        label = QLabel(f"📎 {os.path.basename(self.selected_task_image)}")
        label.setStyleSheet(f"color: {Theme.TEXT_PRIMARY}; font-size: 11px;")
        pl.addWidget(label, 1)
        remove = _mini_button("✕", "danger")
        remove.clicked.connect(self._remove_attachment)
        pl.addWidget(remove)
        self._attach_layout.addWidget(preview)
        self._attach_frame.show()

    def _remove_attachment(self) -> None:
        self.selected_task_image = None
        self._show_attachment_preview()

    # ------------------------------------------------------------------ send
    def _send_message(self) -> None:
        message_text = self.input_textbox.toPlainText().strip()
        if not message_text and not self.selected_task_image:
            return
        reply_to_id = self.reply_to_message.get("message_id") if self.reply_to_message else None
        try:
            self.msg_manager.send_message(
                student_id=self.student_id,
                sender_type="student",
                message_text=message_text,
                sender_id=self.student_id,
                task_image=self.selected_task_image,
                reply_to_message_id=reply_to_id,
            )
        except Exception as e:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.critical(self, "Ошибка", f"Не удалось отправить сообщение:\n{e}")
            return

        self.input_textbox.clear()
        self.selected_task_image = None
        self._show_attachment_preview()
        self.reply_to_message = None
        self._show_reply_preview()
        self._load_messages()

    # ------------------------------------------------------------------ window
    def closeEvent(self, event) -> None:  # noqa: N802
        self._refresh_timer.stop()
        self.closed.emit()
        event.accept()
