"""Инструкция по формату файла со списком учеников.

Одна и та же справка открывается из мастера настройки и из окна добавления
учеников: школы отдают списки по-разному, а формат должен быть понятен без
чтения кода парсера.

Колонки: класс, фамилия, имя, отчество — без строки заголовков. Подходит
Excel (.xlsx), .csv, .txt и .tsv; разделитель в текстовых файлах — точка с
запятой, табуляция или запятая (определяется автоматически).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import make_button, page_background
from app.ui_qt.theme import Theme

#: Короткая подсказка под полем выбора файла.
STUDENTS_FORMAT_HINT = (
    "Формат: класс, фамилия, имя, отчество — без строки заголовков."
)

#: Готовая таблица для текстового файла — показывается моноширинным шрифтом.
TEXT_EXAMPLE = (
    "8А;Иванов;Пётр;Сергеевич\n"
    "8А;Петрова;Анна;Ильинична\n"
    "9-Б;Сидоров;Максим;Олегович\n"
    "10В;Кузнецова;Мария;Андреевна"
)

_TITLE_QSS = (
    f"font-size: {Theme.FONT_SIZE_XLARGE}px; font-weight: 700;"
    f" color: {Theme.TEXT_PRIMARY}; background: transparent;"
)
_CAPTION_QSS = (
    f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: 700;"
    f" color: {Theme.TEXT_PRIMARY}; background: transparent;"
)
_BODY_QSS = (
    f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
    " background: transparent;"
)
_NOTE_QSS = (
    f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
    " background: transparent;"
)


def _label(text: str, qss: str = _BODY_QSS) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(qss)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def _example(text: str) -> QLabel:
    frame = QLabel(text)
    frame.setWordWrap(False)
    frame.setStyleSheet(
        "font-family: 'Consolas', 'Courier New', monospace;"
        f" font-size: {Theme.FONT_SIZE_BODY}px;"
        f" color: {Theme.TEXT_PRIMARY};"
        f" background-color: {Theme.BG_CARD};"
        f" border: 1px solid {Theme.BORDER};"
        f" border-radius: {Theme.RADIUS_SM}px;"
        " padding: 10px 12px;"
    )
    return frame


def _build_content() -> QWidget:
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(4, 4, 4, 4)
    layout.setSpacing(8)

    layout.addWidget(_label("Список учеников: формат файла", _TITLE_QSS))
    layout.addWidget(
        _label(
            "Подойдёт файл Excel (.xlsx), а также .csv, .txt или .tsv. "
            "Внутри — простой список: одна строка — один ученик, четыре "
            "колонки в таком порядке:"
        )
    )
    layout.addWidget(
        _example(
            "1. Класс      5, 8А, 9-Б, 10В\n"
            "2. Фамилия    Иванов\n"
            "3. Имя        Пётр\n"
            "4. Отчество   Сергеевич"
        )
    )
    layout.addWidget(
        _label(
            "Строка заголовков не нужна: первая строка файла — уже первый "
            "ученик. Пустые строки можно оставлять, они пропускаются."
        )
    )

    layout.addWidget(_label("Excel (.xlsx)", _CAPTION_QSS))
    layout.addWidget(
        _label(
            "Читается первый лист книги. Колонки A, B, C, D — класс, "
            "фамилия, имя, отчество. Формат ячеек — «Общий» или «Текст»: "
            "класс, записанный числом (5), тоже подойдёт. Шапку с названиями "
            "колонок программа постарается распознать, но надёжнее оставить "
            "только данные."
        )
    )

    layout.addWidget(_label("Текст (.txt, .tsv) и .csv", _CAPTION_QSS))
    layout.addWidget(
        _label(
            "Один ученик — одна строка, разделитель — точка с запятой «;». "
            "Подойдут также табуляция и запятая: программа определяет "
            "разделитель сама, но с «;» меньше путаницы. Кодировка UTF-8 "
            "или Windows-1251 — читаются обе. Внутри полей символа-"
            "разделителя быть не должно."
        )
    )
    layout.addWidget(_example(TEXT_EXAMPLE))

    layout.addWidget(_label("Необязательные колонки", _CAPTION_QSS))
    layout.addWidget(
        _label(
            "5-я колонка — учебный год (например, 2026/2027), 6-я — школа. "
            "Если их нет, подставится год и название учреждения из настроек."
        )
    )

    layout.addWidget(_label("Ввести вручную", _CAPTION_QSS))
    layout.addWidget(
        _label(
            "Кнопка «+ Ученик» в мастере настройки — класс и ФИО, можно "
            "добавить несколько. В окне «Добавление учеников» заполните "
            "анкету слева и нажмите «Добавить в список», затем «Внести в "
            "общую таблицу». Файл для этого не нужен."
        )
    )

    layout.addWidget(_label("Что проверяется", _CAPTION_QSS))
    layout.addWidget(
        _label(
            "Класс, фамилия, имя и отчество обязательны: строки без них "
            "пропускаются. Ученик, который уже есть в базе (класс и ФИО), "
            "второй раз не добавится."
        )
    )
    layout.addWidget(
        _label(
            "Если файл не подошёл, программа покажет, что именно не "
            "прочиталось, — можно поправить и загрузить снова.",
            _NOTE_QSS,
        )
    )
    layout.addStretch()
    return content


def students_help_dialog(parent: QWidget | None = None) -> QDialog:
    """Готовое окно справки (без показа): пригодится и в проверках."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Формат файла со списком учеников")
    page_background(dialog)
    dialog.resize(680, 720)
    dialog.setMinimumSize(520, 460)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 16, 18, 14)
    layout.setSpacing(10)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setStyleSheet(
        "QScrollArea { background: transparent; border: none; }"
        "QScrollArea > QWidget > QWidget { background: transparent; }"
    )
    scroll.setWidget(_build_content())
    layout.addWidget(scroll, 1)

    close = make_button("Понятно", "primary", "fa5s.check")
    close.clicked.connect(dialog.accept)
    layout.addWidget(close, 0, Qt.AlignRight)
    return dialog


def show_students_help(parent: QWidget | None = None) -> None:
    """Показывает инструкцию по формату файла."""
    students_help_dialog(parent).exec()


__all__ = [
    "STUDENTS_FORMAT_HINT",
    "TEXT_EXAMPLE",
    "show_students_help",
    "students_help_dialog",
]
