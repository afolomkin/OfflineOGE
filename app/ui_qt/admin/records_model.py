"""Константы, модель таблицы и диалог каскадных правок раздела «Записи»."""

from __future__ import annotations

import colorsys
import json
import os
from datetime import datetime

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor, QShortcut, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QTableView,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from PIL import Image

from app import _state
from app.core import anti_cheat, drafts_repo
from app.core import computer_names
from app.core import db_retry, db_write
from app.core import test_history_repo
from app.core.action_log import log_action
from app.core.db_pool import SCREEN_TIMEOUT, get_connection, read_connection
from app.core.messaging import MessageManager
from app.core.offline_exchange import (
    PACKAGE_EXTENSION,
    export_test_to_file,
    import_result_from_file,
)
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_answer_map
from app.ui_qt.common import (
    ScaledImageLabel,
    ask_yes_no,
    pil_to_pixmap,
)
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.widgets import (
    Card,
    apply_card,
    apply_table_style,
    filter_label,
    fit_table_columns,
    make_button,
    make_table,
    remove_window_close_button,
)
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    db_path,
    empty_state,
    page_background,
)
from app.ui_qt.theme import Theme



FIELD_DESCRIPTIONS = [
    "1. Номер варианта",
    "2. Время записи (ЧЧ:ММ)",
    "3. Дата записи (ГГГГ-ММ-ДД)",
    "4. Класс",
    "5. Фамилия",
    "6. Имя",
    "7. Отчество",
    *[f"{8 + i}. Файл задания {i + 1}" for i in range(10)],
    *[f"{18 + i}. Ответ на задание {i + 1}" for i in range(10)],
    *[f"{28 + i}. Балл за задание {i + 1}" for i in range(10)],
    "38. Всего баллов",
    *[f"{39 + i}. Время задания {i + 1}" for i in range(10)],
    "49. Оценка",
    "50. Имя компьютера",
    "51. Подсказки",
    "52. Пустое поле 3",
    "53. Учебный год",
    "54. Дополнительные задания 11+ (JSON)",
    *[f"{55 + i}. Пустое поле {6 + i}" for i in range(4)],
]

TABLE_HEADERS = [
    "Дата",
    "Время",
    "Класс",
    "Ученик",
    "Вариант",
    "Баллы",
    "Оценка",
    "Статус",
    "Сдано",
]

# Состояние строки в модели: обычная / заблокированная / проблемная.
_ROW_NORMAL, _ROW_BLOCKED, _ROW_PROBLEM = 0, 1, 2

#: Записей на страницу списка. История читается из БД страницами, а не
#: целиком: полное чтение с разбором JSON задач и оценкой каждой строки
#: на большой базе заметно тормозит открытие раздела.
PAGE_SIZE = 50

#: Доля цвета компьютера в фоне строки тёмной темы: пастельная заливка из
#: списка выше на тёмном фоне выглядела бы белым блоком.
_DARK_ROW_TINT = 0.22


def _row_background(computer_color: str) -> QColor:
    """Фон строки по цвету компьютера, подогнанный под активную тему."""
    color = QColor(computer_color)
    if not Theme.is_dark():
        return color
    base = QColor(Theme.BG_PANEL)
    return QColor(
        round(base.red() * (1 - _DARK_ROW_TINT) + color.red() * _DARK_ROW_TINT),
        round(base.green() * (1 - _DARK_ROW_TINT) + color.green() * _DARK_ROW_TINT),
        round(base.blue() * (1 - _DARK_ROW_TINT) + color.blue() * _DARK_ROW_TINT),
    )


def _record_student(record: list[str]) -> str:
    """ФИО ученика из строки записи для журнала."""
    parts = [
        record[4] if len(record) > 4 else "",
        record[5] if len(record) > 5 else "",
        record[6] if len(record) > 6 else "",
    ]
    return " ".join(part for part in parts if str(part).strip()).strip() or "—"


def _record_label(record: list[str]) -> str:
    """Короткое описание записи: ученик, класс, вариант, дата."""
    klass = str(record[3] if len(record) > 3 else "").strip()
    variant = str(record[0] if len(record) > 0 else "").lstrip("#").strip()
    date = str(record[2] if len(record) > 2 else "").strip()
    student = _record_student(record)
    tail = ", ".join(part for part in (klass, date) if part)
    return (
        f"{student} ({tail}), вариант №{variant}"
        if tail
        else f"{student}, вариант №{variant}"
    )

# Бледные фоны для вариантов, выполненных на разных компьютерах.
# Первые 15 цветов — из Flet-панели «Записи» (коммит df2e0c8).
_COMPUTER_PALETTE = [
    "#E8F0FE", "#E6F7ED", "#FFF3E0", "#F3E8FF", "#FCE4EC",
    "#E0F7FA", "#FFF8E1", "#E8EAF6", "#F1F8E9", "#FBE9E7",
    "#E8E8E8", "#E3F2FD", "#F9FBE7", "#EDE7F6", "#F1F0E8",
    "#E0F2F1", "#FDE0DC", "#DDEAF6", "#F0F4C3", "#E1F5FE",
    "#F8E1F4", "#DCEDC8", "#FFE0B2", "#D7CCC8", "#CFD8DC",
    "#F0E6D2", "#E6D9F2", "#D9F2E6", "#F2E6D9", "#E4F2D9",
]


def _computer_background(index: int) -> str:
    """Бледный фон для компьютера по его порядковому номеру.

    Первые 30 цветов подобраны вручную; дальше генерируется пастельный
    оттенок по золотому углу, чтобы цвета не повторялись.
    """
    if index < len(_COMPUTER_PALETTE):
        return _COMPUTER_PALETTE[index]
    hue = (index * 0.618033988749895) % 1.0
    red, green, blue = colorsys.hls_to_rgb(hue, 0.92, 0.55)
    return "#{:02X}{:02X}{:02X}".format(
        round(red * 255), round(green * 255), round(blue * 255)
    )


HOTKEYS_HINT = "Ctrl+S — сохранить · Ctrl+F — поиск · F5 — обновить"


def metric_chip(
    caption: str, value: str = "0", color: str | None = None
) -> tuple[QFrame, QLabel]:
    """Компактная плашка «значение / подпись» для шапки раздела.

    Ниже и уже общего ``summary_chip``: в «Записях» шапка не должна
    отъедать высоту у таблиц.
    """
    color = color or Theme.PRIMARY
    frame = QFrame()
    apply_card(frame, Theme.RADIUS_MD)
    frame.setFixedHeight(40)
    frame.setMinimumWidth(70)
    box = QVBoxLayout(frame)
    box.setContentsMargins(10, 1, 10, 2)
    box.setSpacing(0)

    value_label = QLabel(value)
    value_label.setStyleSheet(
        f"font-size: 15px; font-weight: bold; color: {color};"
        "background: transparent;"
    )
    box.addWidget(value_label)
    caption_label = QLabel(caption)
    caption_label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent;"
    )
    box.addWidget(caption_label)
    return frame, value_label


class _RecordsModel(QAbstractTableModel):
    """Модель списка попыток.

    В отличие от QTableWidget не создаёт виджет-элемент на каждую ячейку:
    таблица запрашивает данные только для видимых строк, поэтому загрузка
    истории из 1400+ записей не упирается в создание десятков тысяч
    ``QTableWidgetItem``.
    """

    def __init__(self, headers: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._headers = list(headers)
        self._rows: list[tuple[int, tuple[str, ...], int, str | None]] = []

    def set_rows(
        self, rows: list[tuple[int, tuple[str, ...], int, str | None]]
    ) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def row_record_index(self, row: int) -> int:
        if 0 <= row < len(self._rows):
            return self._rows[row][0]
        return -1

    def row_for_record(self, record_index: int) -> int:
        for row, row_data in enumerate(self._rows):
            if row_data[0] == record_index:
                return row
        return -1

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._headers)

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole
    ):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self._headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        original_idx, values, state, computer_color = self._rows[index.row()]
        column = index.column()
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return values[column]
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter) if column != 3 else None
        if role == Qt.UserRole and column == 0:
            return original_idx

        # Бледный фон по имени компьютера. Заблокированные и проблемные
        # строки остаются фоном панели: у них свой цвет текста и значок
        # статуса.
        if role == Qt.BackgroundRole:
            if state in (_ROW_BLOCKED, _ROW_PROBLEM):
                return QColor(Theme.BG_PANEL) if Theme.is_dark() else QColor(
                    Qt.GlobalColor.white
                )
            if computer_color:
                return _row_background(computer_color)
            return None

        if state == _ROW_BLOCKED and role == Qt.ForegroundRole:
            return QColor(Theme.DANGER) if Theme.is_dark() else QColor(
                Qt.GlobalColor.darkRed
            )
        if state == _ROW_PROBLEM and role == Qt.ForegroundRole:
            return QColor(Theme.WARNING) if Theme.is_dark() else QColor("#9A3412")
        return None


class CascadeDialog(QDialog):
    """Каскадное обновление: кого затронет правка балла."""

    def __init__(self, affected: list[dict], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Подтверждение каскадного обновления")
        remove_window_close_button(self)
        self.resize(820, 440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        total = sum(len(d["changes"]) for d in affected)
        label = QLabel(
            f"Найдено {len(affected)} совпадений ({total} правок) у других "
            "учеников. Применить изменения ко всем?"
        )
        label.setWordWrap(True)
        label.setStyleSheet(
            f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;"
        )
        layout.addWidget(label)

        table = make_table(
            ["Ученик", "Класс", "Дата", "Задание", "Был балл", "Станет балл"]
        )
        for data in affected:
            for change in data["changes"]:
                row = table.rowCount()
                table.insertRow(row)
                values = (
                    data["name"], data["class"], data["date"],
                    f"№{change['num']}", str(change["old"]), str(change["val"]),
                )
                for col, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    if col > 0:
                        item.setTextAlignment(Qt.AlignCenter)
                    table.setItem(row, col, item)
        fit_table_columns(table, min_width=80, max_width=260)
        layout.addWidget(table, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        no = make_button("Отмена (изменить только текущего)", "secondary")
        no.clicked.connect(self.reject)
        buttons.addWidget(no)
        yes = make_button("Применить ко всем найденным", "primary", icon="fa5s.check")
        yes.clicked.connect(self.accept)
        buttons.addWidget(yes)
        layout.addLayout(buttons)


def _cached_computer_names(base_path: str) -> dict[str, str]:
    """Копия имён компьютеров; пусто, если модуль ещё старого образца.

    Нужна на время разработки: программа может быть запущена до обновления
    ``computer_names``, и новый экран получит старый модуль без
    ``cached_names``. Тогда показываем настоящие имена, но не падаем.
    """
    getter = getattr(computer_names, "cached_names", None)
    return getter(base_path) if callable(getter) else {}


