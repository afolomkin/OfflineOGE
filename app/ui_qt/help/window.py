"""Плавающее окно справки: список тем слева, текст справа.

Окно немодальное: учитель может держать его рядом с формой и повторять
шаги, а не закрывать справку при каждом действии. Поэтому здесь нет
``exec()`` — только ``show()``.

Текст темы — HTML из базы справки: учитель форматирует его в админке и
вставляет картинки. Картинки лежат в папке справки, поэтому документ
получает базовый адрес этой папки.
"""

from __future__ import annotations

import os
from html import escape

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QApplication,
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

from app.ui_qt.design.image_viewer import ImageViewerDialog
from app.ui_qt.design.widgets import Card, make_button, page_background
from app.ui_qt.help import service
from app.ui_qt.help.targets import target_label
from app.ui_qt.theme import Theme

#: Отступ текста от края карточки — как у обычных подписей в окнах.
_DOCUMENT_MARGIN = 2
#: Ширина скриншота в тексте: по клику открывается целиком.
_GALLERY_WIDTH = 640
#: Схема ссылки на картинку: ``help-image:<имя файла>``.
_IMAGE_SCHEME = "help-image:"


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


def _document_stylesheet() -> str:
    """Кегли и цвета текста темы; учитель задаёт только структуру и картинки."""
    return (
        f"h1 {{ font-size: {Theme.FONT_SIZE_XLARGE}px; font-weight: bold;"
        f" color: {Theme.TEXT_PRIMARY}; margin: 2px 0 8px 0; }}"
        f"h2 {{ font-size: {Theme.FONT_SIZE_BODY}px; font-weight: bold;"
        f" color: {Theme.TEXT_PRIMARY}; margin: 12px 0 4px 0; }}"
        f"h3 {{ font-size: {Theme.FONT_SIZE_NORMAL}px; font-weight: bold;"
        f" color: {Theme.TEXT_PRIMARY}; margin: 10px 0 2px 0; }}"
        f"p {{ font-size: {Theme.FONT_SIZE_BODY}px;"
        f" color: {Theme.TEXT_SECONDARY}; margin: 4px 0; }}"
        f"li {{ font-size: {Theme.FONT_SIZE_BODY}px;"
        f" color: {Theme.TEXT_SECONDARY}; margin: 2px 0; }}"
        f"b, strong {{ color: {Theme.TEXT_PRIMARY}; }}"
        f"code {{ font-size: {Theme.FONT_SIZE_NORMAL}px;"
        f" color: {Theme.TEXT_PRIMARY}; }}"
        f"a {{ color: {Theme.PRIMARY}; }}"
        f"img {{ margin: 6px 0; }}"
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


class HelpWindow(QDialog):
    """Список тем и текст выбранной; живёт отдельно от формы."""

    def __init__(
        self,
        topic_id: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Справка")
        self.setModal(False)
        self.setMinimumSize(720, 480)
        page_background(self)

        self._topics: list = []
        self._topic_ids: list[str] = []
        self._build_ui()
        self._fit_to_screen(parent)
        self.reload_topics(topic_id)

    def _fit_to_screen(self, parent: QWidget | None = None) -> None:
        """Разворачивает справку почти на весь экран — 95% доступной области.

        Текст тем длинный, с картинками и списками: в окне 860×640 его
        приходится листать в двух местах сразу. Размер считается от экрана,
        на котором открыта форма, а не от её собственного окна, иначе
        маленькая форма тянула бы справку за собой.
        """
        screen = None
        if parent is not None:
            try:
                screen = parent.screen()
            except RuntimeError:  # родитель уже удалён
                screen = None
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1100, 760)
            return
        area = screen.availableGeometry()
        width = min(area.width(), max(720, int(area.width() * 0.95)))
        height = min(area.height(), max(480, int(area.height() * 0.95)))
        self.resize(width, height)
        self.move(
            area.x() + max(0, (area.width() - width) // 2),
            area.y() + max(0, (area.height() - height) // 2),
        )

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
        left.setMinimumWidth(260)
        left.setMaximumWidth(340)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Поиск: подбор, буфер, черновик…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        left.body.addWidget(self.search_input)

        self.topic_list = QListWidget()
        self.topic_list.setAlternatingRowColors(False)
        # Заголовки тем бывают длинными: без переноса строка уезжает под
        # край списка, и тему не узнать.
        self.topic_list.setWordWrap(True)
        self.topic_list.setTextElideMode(Qt.ElideNone)
        self.topic_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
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
        self.browser.anchorClicked.connect(self._on_anchor_clicked)
        right.body.addWidget(self.browser, 1)
        body.addWidget(right, 1)
        layout.addLayout(body, 1)

        close_btn = make_button("Понятно", "primary", "fa5s.check")
        close_btn.setToolTip("Закрыть справку")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn, 0, Qt.AlignRight)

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
        self.reload_topics(topic_id or None)

    # -------------------------------------------------------------- topics
    def reload_topics(self, topic_id: str | None = None) -> None:
        """Перечитывает базу справки: после правок в админке или смены темы."""
        current = topic_id or self._selected_topic_id()
        self._topics = service.topics()
        self._fill_list(self._topics)
        if not self._topics:
            self.topic_title.setText("Справка пуста")
            self.browser.setHtml(
                "<p>Тем пока нет. Добавьте их в «Администратор» → «Справка».</p>"
            )
            return
        wanted = current if current in self._topic_ids else self._topics[0].id
        self.show_topic(wanted)

    def _fill_list(self, topics: list) -> None:
        self.topic_list.blockSignals(True)
        self.topic_list.clear()
        self._topic_ids = []
        for topic in topics:
            item = QListWidgetItem(topic.title)
            if topic.summary:
                item.setToolTip(topic.summary)
            elif topic.window_key:
                item.setToolTip(target_label(topic.window_key))
            self.topic_list.addItem(item)
            self._topic_ids.append(topic.id)
        self.topic_list.blockSignals(False)

    def _selected_topic_id(self) -> str:
        row = self.topic_list.currentRow()
        if 0 <= row < len(self._topic_ids):
            return self._topic_ids[row]
        return ""

    def _topic(self, topic_id: str):
        for topic in self._topics:
            if topic.id == str(topic_id or ""):
                return topic
        return None

    def show_topic(self, topic_id: str) -> bool:
        """Показывает тему по идентификатору; ``False`` — такой нет."""
        topic = self._topic(topic_id)
        if topic is None:
            return False
        row = (
            self._topic_ids.index(topic.id)
            if topic.id in self._topic_ids
            else -1
        )
        if row < 0:
            self._fill_list(self._topics)
            row = self._topic_ids.index(topic.id)
        if self.topic_list.currentRow() != row:
            self.topic_list.setCurrentRow(row)
        else:
            self._render(topic)
        return True

    def _render(self, topic) -> None:
        self.topic_title.setText(topic.title)
        folder = service.images_dir()
        if folder and os.path.isdir(folder):
            self.browser.setSearchPaths([folder])
            self.browser.document().setBaseUrl(QUrl.fromLocalFile(folder + os.sep))
        body = topic.body_html or "<p>В этой теме пока нет текста.</p>"
        body += self._gallery_html(topic.id)
        self.browser.setHtml(body)
        self._style_headings()

    def _gallery_html(self, topic_id: str) -> str:
        """Скриншоты-образцы темы: миниатюра и подпись под ней.

        В текст темы их не вписываем: учитель может править текст, а
        картинки останутся. По клику миниатюра открывается целиком.
        """
        screenshots = service.screenshots(topic_id)
        if not screenshots:
            return ""
        parts = ["<h2>Скриншоты</h2>"]
        for name, caption in screenshots:
            parts.append(
                f'<p><a href="{_IMAGE_SCHEME}{name}">'
                f'<img src="{name}" width="{_GALLERY_WIDTH}"></a></p>'
                f"<p>{escape(caption)}</p>"
            )
        return "".join(parts)

    def _on_anchor_clicked(self, url: QUrl) -> None:
        """Ссылка на скриншот: показываем картинку в полном размере."""
        value = url.toString()
        if not value.startswith(_IMAGE_SCHEME):
            return
        name = value[len(_IMAGE_SCHEME):]
        path = os.path.join(service.images_dir(), name)
        if not os.path.isfile(path):
            return
        viewer = ImageViewerDialog(path, "Скриншот справки", self)
        viewer.show()

    def _style_headings(self) -> None:
        """Выравнивает кегль заголовков под остальные подписи окон.

        Импортёр HTML задаёт заголовкам уровень блока и множитель кегля:
        простое правило ``h2 {font-size}`` его не перебивает, а размер
        выходит в 1,5–2 раза крупнее текста. Уровень снимаем и ставим
        размер и отступы явно.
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
                block_format.setTopMargin(12 if level <= 2 else 8)
                block_format.setBottomMargin(4)
                format = QTextCharFormat()
                font = QFont(self.browser.font())
                font.setPixelSize(
                    Theme.FONT_SIZE_XLARGE if level == 1 else Theme.FONT_SIZE_LARGE
                )
                font.setBold(True)
                format.setFont(font)
                format.setForeground(QColor(Theme.TEXT_PRIMARY))
                # Множитель кегля заголовка: без него размер умножается
                # поверх нашего.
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
        topic = self._topic(self._topic_ids[row])
        if topic is not None:
            self._render(topic)

    def _on_search_changed(self, text: str) -> None:
        found = service.search_topics(text)
        current = self._selected_topic_id()
        self._topics = found
        self._fill_list(found)
        if not found:
            self.topic_title.setText("Ничего не найдено")
            self.browser.setHtml(
                "<p>Попробуйте другое слово: например, «подбор», «вариант» "
                "или «черновик».</p>"
            )
            return
        wanted = current if current in self._topic_ids else found[0].id
        index = self._topic_ids.index(wanted)
        if self.topic_list.currentRow() != index:
            self.topic_list.setCurrentRow(index)
        else:
            self._on_row_changed(index)


__all__ = ["HelpWindow"]
