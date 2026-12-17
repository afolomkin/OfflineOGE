"""Окно учителя «Тема справки»: текст с форматированием, картинки, окно.

Текст хранится как HTML: так в него встают картинки и списки, и его можно
показать в справке без пересборки интерфейса. Картинки копируются в папку
справки, в тексте остаётся только имя файла.
"""

from __future__ import annotations

import os
import re

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QUrl
from PySide6.QtGui import (
    QFont,
    QImage,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextImageFormat,
    QTextListFormat,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import (
    Card,
    make_button,
    make_icon_button,
    page_background,
    remove_window_close_button,
)
from app.ui_qt.help import service
from app.ui_qt.help.targets import TARGETS, target_by_key
from app.ui_qt.theme import Theme

#: Ширина картинки в тексте справки: больше — не влезает в окно.
_IMAGE_MAX_WIDTH = 520
_BODY_RE = re.compile(r"<body[^>]*>(.*)</body>", re.S | re.I)


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
        f" color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


def _field_style() -> str:
    return (
        f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
        f" border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_SM}px;"
        f" padding: 4px 10px; font-size: {Theme.FONT_SIZE_BODY}px;"
        f" color: {Theme.TEXT_PRIMARY}; }}"
        f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
    )


def html_fragment(html: str) -> str:
    """Убирает оболочку ``<html><body>``: храним только содержимое темы."""
    match = _BODY_RE.search(html or "")
    if match:
        return match.group(1).strip()
    return str(html or "").strip()


def _image_size(image: QImage | None) -> tuple[int, int]:
    """Ширина и высота картинки в тексте — не шире окна справки."""
    if image is None or image.isNull():
        return _IMAGE_MAX_WIDTH, 0
    width = image.width() or _IMAGE_MAX_WIDTH
    height = image.height() or 0
    if width > _IMAGE_MAX_WIDTH and height:
        height = max(1, int(height * _IMAGE_MAX_WIDTH / width))
        width = _IMAGE_MAX_WIDTH
    return width, height


class HelpTextEdit(QTextEdit):
    """Текст темы: скриншот из буфера вставляется обычным ``Ctrl+V``.

    Qt по умолчанию не кладёт картинку из буфера в rich-text: ``Ctrl+V``
    со скриншотом ничего не делает. Поэтому картинку сначала сохраняем
    в папку справки, а в текст вставляем уже файлом — с масштабом под окно.
    """

    def __init__(self, saver, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._save_image = saver

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return bool(source.hasImage()) or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if source.hasImage():
            image = QImage(source.imageData())
            if not image.isNull():
                self.insert_image(image)
                return
        super().insertFromMimeData(source)

    def insert_image(self, image: QImage) -> bool:
        """Сохраняет картинку в папку справки и вставляет её в текст."""
        try:
            name = self._save_image(image)
        except Exception as exc:  # noqa: BLE001 — диск/права
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить картинку:\n{exc}"
            )
            return False
        return self.insert_image_name(name, image)

    def insert_image_name(self, name: str, image: QImage | None = None) -> bool:
        """Вставляет в текст картинку, уже лежащую в папке справки."""
        width, height = _image_size(image)
        image_format = QTextImageFormat()
        image_format.setName(name)
        image_format.setWidth(width)
        if height:
            image_format.setHeight(height)
        cursor = self.textCursor()
        cursor.insertBlock()
        cursor.insertImage(image_format)
        cursor.insertBlock()
        self.setTextCursor(cursor)
        self.setFocus()
        self.ensureCursorVisible()
        return True


class HelpTopicDialog(QDialog):
    """Добавление и правка темы справки."""

    def __init__(
        self,
        topic: service.HelpTopic | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Тема справки" if topic else "Новая тема справки")
        remove_window_close_button(self)
        self.setModal(True)
        self.setMinimumSize(880, 650)
        self.resize(940, 720)
        page_background(self)

        self._topic = topic
        self.saved: service.HelpTopic | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        card = Card(margins=(22, 18, 22, 18), spacing=10)
        root.addWidget(card, 1)

        title = QLabel("Тема справки")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f" color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        card.body.addWidget(title)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText(
            "Например: «Как собрать вариант для отработки»"
        )
        self.title_input.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.title_input.setStyleSheet(_field_style())
        card.body.addWidget(self.title_input)

        self.window_combo = QComboBox()
        self.window_combo.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.window_combo.setStyleSheet(
            f"QComboBox {{ background-color: {Theme.BG_PANEL};"
            f" border: 1px solid {Theme.BORDER};"
            f" border-radius: {Theme.RADIUS_SM}px; padding: 4px 10px;"
            f" font-size: {Theme.FONT_SIZE_BODY}px;"
            f" color: {Theme.TEXT_PRIMARY}; }}"
        )
        self.window_combo.addItem("Только в списке справки (без «?»)", "")
        for target in TARGETS:
            self.window_combo.addItem(target.title, target.key)
            index = self.window_combo.count() - 1
            self.window_combo.setItemData(index, target.where, Qt.ToolTipRole)
        card.body.addWidget(self.window_combo)
        card.body.addWidget(
            _hint(
                "Если выбрать окно, рядом с его шапкой появится кнопка «?». "
                "Одно окно — одна тема: прошлая привязка освободится."
            )
        )

        self.summary_input = QLineEdit()
        self.summary_input.setPlaceholderText(
            "Короткая подсказка для списка тем (необязательно)"
        )
        self.summary_input.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.summary_input.setStyleSheet(_field_style())
        card.body.addWidget(self.summary_input)

        self.keywords_input = QLineEdit()
        self.keywords_input.setPlaceholderText(
            "Слова для поиска: подбор, черновик, .oge (необязательно)"
        )
        self.keywords_input.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.keywords_input.setStyleSheet(_field_style())
        card.body.addWidget(self.keywords_input)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 2, 0, 0)
        toolbar.setSpacing(6)
        toolbar.addWidget(_hint("Текст:"))
        for icon, tooltip, handler in (
            ("fa5s.bold", "Жирный", self._make_bold),
            ("fa5s.italic", "Курсив", self._make_italic),
            ("fa5s.underline", "Подчёркнутый", self._make_underline),
            ("fa5s.heading", "Заголовок раздела", self._make_heading),
            ("fa5s.list-ul", "Список", self._make_list),
            ("fa5s.paste", "Вставить из буфера обмена", self._paste_image),
            ("fa5s.image", "Вставить картинку из файла", self._insert_image),
            ("fa5s.eraser", "Очистить формат", self._clear_format),
        ):
            button = make_icon_button(
                icon, tooltip, "secondary", Theme.CONTROL_HEIGHT_SM
            )
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, run=handler: run())
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        card.body.addLayout(toolbar)

        self.editor = HelpTextEdit(self._save_clipboard_image)
        self.editor.setAcceptRichText(True)
        self.editor.setMinimumHeight(280)
        self.editor.setPlaceholderText(
            "Напишите подсказку: шаги, названия кнопок, что произойдёт."
        )
        self.editor.document().setDocumentMargin(10)
        folder = service.images_dir()
        if folder:
            self.editor.document().setBaseUrl(QUrl.fromLocalFile(folder + os.sep))
        card.body.addWidget(self.editor, 1)
        card.body.addWidget(
            _hint(
                "Картинка из буфера: Win+Shift+S, выделите область и нажмите "
                "Ctrl+V в тексте. Файл — кнопкой с картинкой. Всё копируется "
                "в папку справки, оригинал остаётся на месте."
            )
        )

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 0)
        buttons.setSpacing(10)
        cancel = make_button("Отмена", "ghost")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addStretch()
        self.save_btn = make_button(
            "Сохранить тему",
            "primary",
            "fa5s.check",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.save_btn.setMinimumWidth(180)
        self.save_btn.clicked.connect(self._save)
        buttons.addWidget(self.save_btn)
        card.body.addLayout(buttons)

        if topic is not None:
            self._load(topic)

    # ------------------------------------------------------------------ data
    def _load(self, topic: service.HelpTopic) -> None:
        self.title_input.setText(topic.title)
        self.summary_input.setText(topic.summary)
        self.keywords_input.setText(topic.keywords)
        index = self.window_combo.findData(topic.window_key)
        self.window_combo.setCurrentIndex(max(0, index))
        self.editor.setHtml(topic.body_html or "")

    def _save(self) -> None:
        title = self.title_input.text().strip()
        if not title:
            QMessageBox.warning(
                self, "Нет заголовка", "Напишите заголовок темы."
            )
            self.title_input.setFocus()
            return
        body_html = html_fragment(self.editor.toHtml())
        if not self.editor.toPlainText().strip() and "img" not in body_html.lower():
            QMessageBox.warning(self, "Нет текста", "Напишите текст темы.")
            self.editor.setFocus()
            return

        window_key = str(self.window_combo.currentData() or "")
        other = service.topic_for_window(window_key) if window_key else None
        if other is not None and other.id != (self._topic.id if self._topic else ""):
            from app.ui_qt.common import ask_yes_no

            target = target_by_key(window_key)
            name = target.title if target is not None else window_key
            if not ask_yes_no(
                self,
                "Окно уже занято",
                f"К окну «{name}» уже привязана тема «{other.title}».\n\n"
                "Привязать эту тему вместо прошлой? Прошлая останется "
                "в списке справки, но без кнопки «?».",
                yes_text="Привязать",
            ):
                return

        try:
            self.saved = service.save_topic(
                title=title,
                body_html=body_html,
                window_key=window_key,
                summary=self.summary_input.text().strip(),
                keywords=self.keywords_input.text().strip(),
                topic_id=self._topic.id if self._topic else "",
            )
        except Exception as exc:  # noqa: BLE001 — диск/права/занятость базы
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить тему справки:\n{exc}"
            )
            return
        self.accept()

    # ------------------------------------------------------------- формат
    def _merge(self, format: QTextCharFormat) -> None:
        cursor = self.editor.textCursor()
        cursor.mergeCharFormat(format)
        self.editor.mergeCurrentCharFormat(format)
        self.editor.setFocus()

    def _make_bold(self) -> None:
        format = QTextCharFormat()
        format.setFontWeight(
            QFont.Weight.Normal
            if self.editor.fontWeight() >= QFont.Weight.Bold
            else QFont.Weight.Bold
        )
        self._merge(format)

    def _make_italic(self) -> None:
        format = QTextCharFormat()
        format.setFontItalic(not self.editor.fontItalic())
        self._merge(format)

    def _make_underline(self) -> None:
        format = QTextCharFormat()
        format.setFontUnderline(not self.editor.fontUnderline())
        self._merge(format)

    def _make_heading(self) -> None:
        """Блок становится заголовком раздела — с отступами и крупнее."""
        cursor = self.editor.textCursor()
        block_format = cursor.blockFormat()
        block_format.setHeadingLevel(2)
        block_format.setTopMargin(10)
        block_format.setBottomMargin(2)
        cursor.setBlockFormat(block_format)
        format = QTextCharFormat()
        font = QFont(self.editor.font())
        font.setPixelSize(Theme.FONT_SIZE_LARGE)
        font.setBold(True)
        format.setFont(font)
        cursor.select(QTextCursor.BlockUnderCursor)
        cursor.mergeCharFormat(format)
        cursor.clearSelection()
        self.editor.setFocus()

    def _make_list(self) -> None:
        cursor = self.editor.textCursor()
        list_format = QTextListFormat()
        list_format.setStyle(QTextListFormat.Style.ListDisc)
        cursor.createList(list_format)
        self.editor.setFocus()

    def _clear_format(self) -> None:
        cursor = self.editor.textCursor()
        format = QTextCharFormat()
        format.setFontWeight(QFont.Weight.Normal)
        format.setFontItalic(False)
        format.setFontUnderline(False)
        block_format = QTextBlockFormat()
        cursor.setBlockFormat(block_format)
        cursor.mergeCharFormat(format)
        cursor.clearSelection()
        self.editor.setFocus()

    def _save_clipboard_image(self, image: QImage) -> str:
        """Сохраняет картинку из буфера в папку справки как PNG."""
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise ValueError("Не удалось прочитать картинку из буфера обмена")
        return service.save_image_bytes(bytes(buffer.data()), ".png")

    def _paste_image(self) -> None:
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasImage():
            QMessageBox.information(
                self,
                "В буфере нет картинки",
                "Скопируйте картинку: Win+Shift+S, выделите область на "
                "экране — она попадёт в буфер. Затем нажмите Ctrl+V в тексте "
                "темы или эту кнопку.",
            )
            return
        self.editor.insertFromMimeData(mime)

    def _insert_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Вставить картинку в справку",
            "",
            "Изображения (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
        )
        if not path:
            return
        image = QImage(path)
        if image.isNull():
            QMessageBox.warning(
                self, "Не картинка", "Файл не похож на изображение."
            )
            return
        try:
            name = service.save_image(path)
        except Exception as exc:  # noqa: BLE001 — диск/права
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось скопировать картинку:\n{exc}"
            )
            return
        self.editor.insert_image_name(name, image)

    # --------------------------------------------------------------- window
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(940, 720)


__all__ = ["HelpTopicDialog", "html_fragment"]
