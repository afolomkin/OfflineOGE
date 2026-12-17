"""Плавающее окно справки: список тем слева, текст справа.

Окно немодальное: учитель может держать его рядом с формой и повторять
шаги, а не закрывать справку при каждом действии. Поэтому здесь нет
``exec()`` — только ``show()``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import Card, make_button, page_background
from app.ui_qt.help.topics import TOPICS, HelpTopic, find_topics, topic_by_id
from app.ui_qt.theme import Theme

#: Отступ текста от края карточки — как у обычных подписей в окнах.
_DOCUMENT_MARGIN = 2


def _header_qss() -> str:
    return (
        f"font-size: {Theme.FONT_SIZE_XLARGE}px; font-weight: 700;"
        f" color: {Theme.TEXT_PRIMARY}; background: transparent;"
    )


def _hint_qss() -> str:
    return (
        f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
        f" color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )


def _topic_title_qss() -> str:
    return (
        f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: 700;"
        f" color: {Theme.TEXT_PRIMARY}; background: transparent;"
    )


def _browser_qss() -> str:
    return (
        "QTextBrowser { background: transparent; border: none; }"
        f"QTextBrowser {{ color: {Theme.TEXT_SECONDARY}; }}"
    )


def _drop_layout(layout) -> None:
    """Отпускает виджеты раскладки перед пересборкой окна."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            _drop_layout(child)


def _document_stylesheet() -> str:
    """Кегли абзацев и списков; заголовки правит :meth:`HelpWindow._style_headings`."""
    return (
        f"p {{ font-size: {Theme.FONT_SIZE_BODY}px;"
        f" color: {Theme.TEXT_SECONDARY}; margin: 4px 0; }}"
        f"li {{ font-size: {Theme.FONT_SIZE_BODY}px;"
        f" color: {Theme.TEXT_SECONDARY}; margin: 2px 0; }}"
        f"strong {{ color: {Theme.TEXT_PRIMARY}; }}"
    )


class HelpWindow(QDialog):
    """Справка: поиск и список тем, справа — текст выбранной темы."""

    def __init__(
        self,
        topic_id: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Справка")
        self.setModal(False)
        self.setMinimumSize(560, 380)
        self.resize(860, 640)
        page_background(self)

        self._topic_ids: list[str] = []
        self._build_ui()
        self._fill_list(list(TOPICS))
        self.show_topic(topic_id or TOPICS[0].id)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        title = QLabel("Справка")
        title.setStyleSheet(_header_qss())
        head.addWidget(title)
        hint = QLabel("Кнопка «?» рядом с формой открывает нужную тему")
        hint.setStyleSheet(_hint_qss())
        head.addWidget(hint)
        head.addStretch(1)
        layout.addLayout(head)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)

        left = Card(margins=(12, 10, 12, 10), spacing=8)
        left.setMinimumWidth(230)
        left.setMaximumWidth(280)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Поиск: подбор, черновик…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        left.body.addWidget(self.search_input)

        self.topic_list = QListWidget()
        self.topic_list.setAlternatingRowColors(False)
        self.topic_list.currentRowChanged.connect(self._on_row_changed)
        left.body.addWidget(self.topic_list, 1)
        body.addWidget(left, 0)

        right = Card(margins=(16, 14, 16, 14), spacing=8)
        self.topic_title = QLabel("")
        self.topic_title.setStyleSheet(_topic_title_qss())
        self.topic_title.setWordWrap(True)
        right.body.addWidget(self.topic_title)

        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setFrameShape(QTextBrowser.NoFrame)
        self.browser.setStyleSheet(_browser_qss())
        self.browser.document().setDocumentMargin(_DOCUMENT_MARGIN)
        self.browser.document().setDefaultStyleSheet(_document_stylesheet())
        right.body.addWidget(self.browser, 1)
        body.addWidget(right, 1)
        layout.addLayout(body, 1)

        close_btn = make_button("Понятно", "primary", "fa5s.check")
        close_btn.setToolTip("Закрыть справку")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn, 0, Qt.AlignRight)

    # -------------------------------------------------------------- topics
    def rebuild_ui(self) -> None:
        """Пересобирает окно под новую тему, сохраняя открытую тему.

        Смена темы приходит изнутри админки: справку закрывать нельзя —
        учитель может читать её в этот момент. Цвета заданы при создании
        виджетов, поэтому содержимое пересоздаётся на месте.
        """
        topic_id = self._selected_topic_id()
        layout = self.layout()
        if layout is not None:
            _drop_layout(layout)
            # Раскладку снимает временный контейнер: setLayout на уже
            # занятом окне Qt не разрешает.
            QWidget().setLayout(layout)
        page_background(self)
        self._topic_ids = []
        self._build_ui()
        self._fill_list(list(TOPICS))
        self.show_topic(topic_id or TOPICS[0].id)

    def _fill_list(self, topics: list[HelpTopic]) -> None:
        self.topic_list.blockSignals(True)
        self.topic_list.clear()
        self._topic_ids = []
        for topic in topics:
            item = QListWidgetItem(topic.title)
            if topic.summary:
                item.setToolTip(topic.summary)
            self.topic_list.addItem(item)
            self._topic_ids.append(topic.id)
        self.topic_list.blockSignals(False)

    def _selected_topic_id(self) -> str:
        row = self.topic_list.currentRow()
        if 0 <= row < len(self._topic_ids):
            return self._topic_ids[row]
        return ""

    def show_topic(self, topic_id: str) -> bool:
        """Показывает тему по идентификатору; ``False`` — такой нет."""
        topic = topic_by_id(topic_id)
        if topic is None:
            return False
        row = self._topic_ids.index(topic.id) if topic.id in self._topic_ids else -1
        if row < 0:
            self._fill_list(list(TOPICS))
            row = self._topic_ids.index(topic.id)
        if self.topic_list.currentRow() != row:
            self.topic_list.setCurrentRow(row)
        else:
            self._render(topic)
        return True

    def _render(self, topic: HelpTopic) -> None:
        self.topic_title.setText(topic.title)
        self.browser.setMarkdown(topic.body)
        self._style_headings()

    def _style_headings(self) -> None:
        """Выравнивает кегль заголовков Markdown под остальные подписи окон.

        Импортёр Markdown задаёт заголовкам уровень блока, а размер считает
        сам при отрисовке — в 1,4–1,8 раза крупнее текста. Уровень снимаем и
        ставим размер и отступы явно, иначе разделы справки выглядят как
        заголовки страницы.
        """
        document = self.browser.document()
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.Start)
        for _ in range(document.blockCount()):
            block = cursor.block()
            level = block.blockFormat().headingLevel()
            if level:
                block_format = block.blockFormat()
                block_format.setHeadingLevel(0)
                block_format.setTopMargin(12 if level == 1 else 10)
                block_format.setBottomMargin(2)
                format = QTextCharFormat()
                font = QFont(self.browser.font())
                font.setPointSizeF((18 if level == 1 else 15) * 0.75)
                font.setBold(True)
                format.setFont(font)
                format.setForeground(QColor(Theme.TEXT_PRIMARY))
                # Импортёр Markdown держит множитель кегля заголовка отдельным
                # свойством: без него размер умножается поверх нашего.
                format.clearProperty(QTextFormat.FontSizeAdjustment)
                cursor.setBlockFormat(block_format)
                cursor.setBlockCharFormat(format)
                cursor.select(QTextCursor.BlockUnderCursor)
                cursor.setCharFormat(format)
                cursor.clearSelection()
            if not cursor.movePosition(QTextCursor.NextBlock):
                break

    def _on_row_changed(self, row: int) -> None:
        if not (0 <= row < len(self._topic_ids)):
            return
        topic = topic_by_id(self._topic_ids[row])
        if topic is not None:
            self._render(topic)

    def _on_search_changed(self, text: str) -> None:
        found = find_topics(text)
        current = self._selected_topic_id()
        self._fill_list(found)
        if not found:
            self.topic_title.setText("Ничего не найдено")
            self.browser.setMarkdown(
                "Попробуйте другое слово: например, «подбор», «вариант» "
                "или «черновик»."
            )
            return
        wanted = current if current in self._topic_ids else found[0].id
        index = self._topic_ids.index(wanted)
        if self.topic_list.currentRow() != index:
            self.topic_list.setCurrentRow(index)
        else:
            self._on_row_changed(index)


__all__ = ["HelpWindow"]
