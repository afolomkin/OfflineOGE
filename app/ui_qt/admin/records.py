"""Раздел «Записи» Qt-админки — рабочее пространство учителя.

Порт Tk-рабочей области `app/admin/panel.py` (RecordEditor): список
попыток (test_history) с фильтрами, детали записи (задания с картинками,
все поля), блокировка/удаление записей, каскадная правка баллов,
отправка задания ученику по почте, черновики через мост.
"""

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
from app.core.db_pool import SCREEN_TIMEOUT, get_connection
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


class RecordsPage(QWidget):
    """Записи тестирований: попытки учеников, задания, ответы, черновики."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self.db_path = db_path()
        # Записи текущей страницы (а не всей истории): список читается из
        # БД порциями по PAGE_SIZE строк.
        self.records: list[list[str]] = []
        # Момент сдачи по записи страницы ("YYYY-MM-DDTHH:MM:SS", может быть "").
        self._record_finished: list[str] = []
        # Правки, ещё не записанные в БД: id варианта -> запись. Нужны, чтобы
        # правка не терялась при переходе между страницами и смене фильтров.
        self._edited: dict[int, list[str]] = {}
        # Исходные строки прочитанных страниц: id варианта -> запись из БД.
        # Нужны, чтобы отличать правку от исходного значения при каскаде.
        self._db_records: dict[int, list[str]] = {}
        # Удалённые в интерфейсе, но ещё не сохранённые id вариантов.
        self._deleted_ids: set[int] = set()
        # Учебные годы для фильтра (по всей истории, не по странице).
        self._all_years: list[str] = []
        self._total_all = 0        # всего записей в test_history
        self._total_filtered = 0   # всего записей под текущий фильтр
        self._stat_avg = 0.0       # средний балл по всему фильтру
        self._stat_problems = 0    # проблемных по всему фильтру
        self._page = 0             # текущая страница, 0-based
        self._page_count = 1
        # Пороги оценок читаются один раз на загрузку, а не на каждую строку.
        self._grade_thresholds: dict[str, int] = {}
        self._computer_colors: dict[str, str] = {}
        self._computer_names: dict[str, str] = {}
        self.current_record_index = -1
        self.edited = False
        self._pending_actions: list[str] = []
        self.filtered_indices: list[int] | None = None
        self._session_cache: dict = {}
        self._task_answer_map = None
        self._current_tasks: list[dict] = []
        self._current_image_path: str | None = None
        self._current_task_number: int | None = None
        self._loading = False
        self._fields_built = False
        self.field_entries: list[QLineEdit] = []
        self.extra_field_entries: dict[int, dict[str, QLineEdit]] = {}
        self.fields_changed_label: QLabel | None = None

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(220)
        self._filter_timer.timeout.connect(self.apply_filter)

        self._build_ui()
        self._load_records()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 8)
        layout.setSpacing(8)

        # Шапка: заголовок, сводные плашки и «Сохранить» в одну невысокую строку.
        header_card = build_header(
            "Записи тестирований",
            "Попытки учеников, задания, ответы и черновики",
            "fa5s.table",
        )
        header_card.setToolTip(HOTKEYS_HINT)
        h = header_card.layout()
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(10)
        self.chip_total, self.chip_total_val = metric_chip("Всего", "0")
        self.chip_visible, self.chip_visible_val = metric_chip("Показано", "0")
        self.chip_avg, self.chip_avg_val = metric_chip("Ср. балл", "0.0", "#F59E0B")
        self.chip_problem, self.chip_problem_val = metric_chip(
            "Проблемные", "0", "#EF4444"
        )
        for chip in (self.chip_total, self.chip_visible, self.chip_avg, self.chip_problem):
            h.addWidget(chip)
        self.save_btn = make_button("Сохранить", "primary", icon="fa5s.save", height=30)
        self.save_btn.setToolTip(f"Сохранить изменения ({HOTKEYS_HINT})")
        self.save_btn.clicked.connect(self.save_to_file)
        self.save_btn.setEnabled(False)
        h.addWidget(self.save_btn)
        layout.addWidget(header_card)

        # Фильтры и действия над записями — одна сгруппированная строка.
        filter_frame, frow = build_filter_card()
        frow.addWidget(filter_label("Поиск:"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("ФИО, класс, вариант…")
        self.search_entry.setToolTip(HOTKEYS_HINT)
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(190)
        self.search_entry.setFixedHeight(28)
        self.search_entry.textChanged.connect(lambda _t: self._filter_timer.start())
        frow.addWidget(self.search_entry)

        frow.addWidget(filter_label("Класс:"))
        self.class_filter = QComboBox()
        self.class_filter.setMinimumWidth(100)
        self.class_filter.setFixedHeight(28)
        self.class_filter.currentTextChanged.connect(lambda _t: self.apply_filter())
        frow.addWidget(self.class_filter)

        frow.addWidget(filter_label("Учебный год:"))
        self.year_filter = QComboBox()
        self.year_filter.setMinimumWidth(120)
        self.year_filter.setFixedHeight(28)
        self.year_filter.currentTextChanged.connect(lambda _t: self.apply_filter())
        frow.addWidget(self.year_filter)

        self.problem_check = QCheckBox("Только проблемные")
        self.problem_check.toggled.connect(lambda _v: self.apply_filter())
        frow.addWidget(self.problem_check)

        # Тренировки пишутся с blocked=1, но это не проблемные записи:
        # по умолчанию не показываем их и не смешиваем с обычными попытками.
        self.practice_check = QCheckBox("Показывать тренировки")
        self.practice_check.setToolTip(
            "Короткие тренировки из кабинета: 3 задания, в журнал и статистику "
            "не попадают"
        )
        self.practice_check.toggled.connect(lambda _v: self.apply_filter())
        frow.addWidget(self.practice_check)
        frow.addStretch()
        recalc_btn = make_button(
            "Пересчитать ср. балл", "secondary", icon="fa5s.calculator", height=28
        )
        recalc_btn.clicked.connect(self._recalculate_averages)
        frow.addWidget(recalc_btn)
        clear_btn = make_button("Сбросить", "secondary", icon="fa5s.undo", height=28)
        clear_btn.clicked.connect(self.clear_filter)
        frow.addWidget(clear_btn)
        layout.addWidget(filter_frame)

        # Рабочая область: сверху все попытки, снизу — данные выбранного варианта.
        # Вертикальная компоновка даёт обеим таблицам всю ширину окна, поэтому
        # и список учеников, и превью задания заметно крупнее.
        splitter = QSplitter(Qt.Vertical)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background-color: {Theme.BG_BASE}; height: 6px; }}"
        )

        # Верхняя карточка: таблица записей во всю ширину.
        left = Card(margins=(10, 6, 10, 6), spacing=4)
        left.setMinimumHeight(150)
        left_layout = left.body
        left_head = QHBoxLayout()
        left_head.setSpacing(6)
        left_title = QLabel("Ученики и попытки")
        left_title.setStyleSheet(f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;")
        left_head.addWidget(left_title, 1)
        # Постраничный переход: история читается из БД страницами.
        self.page_label = QLabel("")
        self.page_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        left_head.addWidget(self.page_label)
        self._prev_page_btn = make_button(
            "", "secondary", icon="fa5s.chevron-left", height=24
        )
        self._prev_page_btn.setFixedWidth(32)
        self._prev_page_btn.setToolTip("Предыдущая страница")
        self._prev_page_btn.clicked.connect(self._go_prev_page)
        left_head.addWidget(self._prev_page_btn)
        self._next_page_btn = make_button(
            "", "secondary", icon="fa5s.chevron-right", height=24
        )
        self._next_page_btn.setFixedWidth(32)
        self._next_page_btn.setToolTip("Следующая страница")
        self._next_page_btn.clicked.connect(self._go_next_page)
        left_head.addWidget(self._next_page_btn)
        self.records_count_label = QLabel("0 записей")
        self.records_count_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        left_head.addWidget(self.records_count_label)
        left_layout.addLayout(left_head)

        self.table = QTableView()
        self._records_model = _RecordsModel(TABLE_HEADERS, self.table)
        self.table.setModel(self._records_model)
        apply_table_style(self.table)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSortingEnabled(False)
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        for col, width in (
            (0, 96), (1, 62), (2, 54), (3, 300),
            (4, 82), (5, 62), (6, 70), (7, 78), (8, 66),
        ):
            self.table.setColumnWidth(col, width)
        self.table.selectionModel().selectionChanged.connect(
            lambda *_args: self._on_record_select()
        )
        self.table.doubleClicked.connect(lambda _i: self._open_selected_draft())
        left_layout.addWidget(self.table, 1)
        self.empty_label = empty_state("Записи не найдены\nИзмените фильтры или обновите данные")
        left_layout.addWidget(self.empty_label)
        self.empty_label.hide()
        splitter.addWidget(left)

        # Нижняя карточка: детали записи на всю ширину.
        right = Card(margins=(10, 6, 10, 6), spacing=4)
        right.setMinimumHeight(260)
        right_layout = right.body

        right_head = QHBoxLayout()
        right_head.setSpacing(8)
        detail_box = QVBoxLayout()
        detail_box.setSpacing(0)
        detail_line = QHBoxLayout()
        detail_line.setSpacing(8)
        self.detail_name_label = QLabel("Выберите запись")
        self.detail_name_label.setStyleSheet(
            f"font-size: 15px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        detail_line.addWidget(self.detail_name_label)
        self.detail_status_label = QLabel("")
        self.detail_status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
        )
        detail_line.addWidget(self.detail_status_label)
        detail_line.addStretch()
        detail_box.addLayout(detail_line)
        self.detail_meta_label = QLabel("Слева выберите попытку ученика")
        self.detail_meta_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        detail_box.addWidget(self.detail_meta_label)
        self.detail_flags_label = QLabel("")
        self.detail_flags_label.setWordWrap(True)
        self.detail_flags_label.setVisible(False)
        detail_box.addWidget(self.detail_flags_label)
        right_head.addLayout(detail_box, 1)

        # Действия над записью — рядом с её данными, а не отдельной строкой.
        self.cancel_btn = make_button("Отмена", "secondary", height=28)
        self.cancel_btn.clicked.connect(self.cancel_changes)
        self.cancel_btn.setEnabled(False)
        right_head.addWidget(self.cancel_btn)
        self.block_btn = make_button(
            "Подозрительная", "warning", icon="fa5s.exclamation-triangle", height=28
        )
        self.block_btn.clicked.connect(self.toggle_block)
        self.block_btn.setEnabled(False)
        right_head.addWidget(self.block_btn)
        self.delete_btn = make_button(
            "Удалить", "danger", icon="fa5s.trash-alt", height=28
        )
        self.delete_btn.clicked.connect(self.delete_record)
        self.delete_btn.setEnabled(False)
        right_head.addWidget(self.delete_btn)

        self.export_test_btn = make_button(
            "Экспорт теста", "primary", icon="fa5s.file-export", height=28
        )
        self.export_test_btn.clicked.connect(self.export_test_for_student)
        self.export_test_btn.setEnabled(False)
        right_head.addWidget(self.export_test_btn)

        self.import_result_btn = make_button(
            "Импорт результата", "secondary", icon="fa5s.file-import", height=28
        )
        self.import_result_btn.clicked.connect(self.import_result_from_student)
        right_head.addWidget(self.import_result_btn)

        score_box = QVBoxLayout()
        score_box.setSpacing(0)
        self.detail_score_label = QLabel("—")
        self.detail_score_label.setAlignment(Qt.AlignRight)
        self.detail_score_label.setWordWrap(False)
        self.detail_score_label.setMinimumWidth(56)
        self.detail_score_label.setStyleSheet(
            f"font-size: 20px; font-weight: bold; color: {Theme.PRIMARY};"
        )
        self.detail_grade_label = QLabel("")
        self.detail_grade_label.setAlignment(Qt.AlignRight)
        self.detail_grade_label.setMinimumWidth(56)
        self.detail_grade_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            f"color: {Theme.TEXT_TERTIARY};"
        )
        score_box.addWidget(self.detail_score_label)
        score_box.addWidget(self.detail_grade_label)
        right_head.addLayout(score_box)
        right_layout.addLayout(right_head)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_tasks_tab(), "Задания")
        # Вкладка «Все поля» — 58+ QLineEdit; строим её при первом открытии,
        # чтобы не платить ~30 мс при каждом входе в админку.
        self._fields_placeholder = QWidget()
        self.tabs.addTab(self._fields_placeholder, "Все поля")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        right_layout.addWidget(self.tabs, 1)
        splitter.addWidget(right)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([270, 500])
        # Прибыль высоты делится 40/60: список попыток тоже должен расти.
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 6)
        layout.addWidget(splitter, 1)

        self.notif_label = QLabel("")
        self.notif_label.setAlignment(Qt.AlignCenter)
        self.notif_label.setStyleSheet(
            "border-radius: 8px; padding: 8px; font-weight: bold; font-size: 12px; color: white;"
        )
        self.notif_label.hide()
        self._notif_timer = QTimer(self)
        self._notif_timer.setSingleShot(True)
        self._notif_timer.setInterval(3000)
        self._notif_timer.timeout.connect(self.notif_label.hide)
        layout.addWidget(self.notif_label)

        QShortcut(QKeySequence("Ctrl+S"), self, self._hotkey_save)
        QShortcut(QKeySequence("Ctrl+F"), self, self._hotkey_search)
        QShortcut(QKeySequence("F5"), self, self._hotkey_refresh)

    def _build_tasks_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Счётчик заданий и кнопки — в одной строке: деталям нужна высота.
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        self.task_count_label = QLabel("Выберите запись, чтобы увидеть задания")
        self.task_count_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        toolbar.addWidget(self.task_count_label)
        toolbar.addSpacing(8)
        self.open_draft_btn = make_button(
            "Открыть черновик", "primary", icon="fa5s.edit", height=28
        )
        self.open_draft_btn.clicked.connect(self._open_selected_draft)
        self.open_draft_btn.setEnabled(False)
        toolbar.addWidget(self.open_draft_btn)
        self.view_task_btn = make_button("Показать задание", "secondary", height=28)
        self.view_task_btn.clicked.connect(self._preview_selected_task)
        self.view_task_btn.setEnabled(False)
        toolbar.addWidget(self.view_task_btn)
        toolbar.addStretch()
        layout.addLayout(toolbar)

        self.tasks_table = make_table(
            ["№", "Файл", "Ответ", "Верно", "Балл", "Время", "Уходы", "Итог"]
        )
        focus_header = self.tasks_table.horizontalHeaderItem(6)
        if focus_header is not None:
            focus_header.setToolTip(
                "Сколько раз ученик уходил из окна теста в этом задании "
                "и сколько времени провёл вне его"
            )
        self.tasks_table.verticalHeader().setDefaultSectionSize(26)
        self.tasks_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tasks_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for col, width in (
            (0, 36), (1, 230), (2, 70), (3, 76), (4, 50), (5, 62),
            (6, 88), (7, 50),
        ):
            self.tasks_table.setColumnWidth(col, width)
        self.tasks_table.itemSelectionChanged.connect(self._on_task_select)
        self.tasks_table.doubleClicked.connect(lambda _i: self._open_selected_draft())

        preview_box = QVBoxLayout()
        image_head = QHBoxLayout()
        self.image_title_label = QLabel("Просмотр задания")
        self.image_title_label.setStyleSheet(
            f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;"
        )
        image_head.addWidget(self.image_title_label, 1)
        self.expand_image_btn = make_button(
            "Развернуть", "secondary", icon="fa5s.expand", height=28
        )
        self.expand_image_btn.setToolTip("Открыть изображение задания целиком")
        self.expand_image_btn.clicked.connect(self._open_image_viewer)
        self.expand_image_btn.setEnabled(False)
        image_head.addWidget(self.expand_image_btn)
        self.image_status_label = QLabel("")
        self.image_status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
        )
        image_head.addWidget(self.image_status_label)
        preview_box.addLayout(image_head)

        info_row = QHBoxLayout()
        self.correct_answer_label = self._info_cell(info_row, "Верно")
        self.student_answer_label = self._info_cell(info_row, "Ответ")
        self.score_label = self._info_cell(info_row, "Балл")
        preview_box.addLayout(info_row)

        self.image_label = ScaledImageLabel(QPixmap())
        self.image_label.setMinimumSize(160, 120)
        self.image_label.setWordWrap(True)
        self.image_label.clicked.connect(self._open_image_viewer)
        image_scroll = QScrollArea()
        image_scroll.setWidgetResizable(True)
        image_scroll.setFrameShape(QScrollArea.NoFrame)
        image_scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {Theme.BG_CARD}; border-radius:"
            f" {Theme.RADIUS_SM}px; border: none; }}"
        )
        image_scroll.setWidget(self.image_label)
        preview_box.addWidget(image_scroll, 1)

        self.send_image_btn = make_button(
            "Отправить ученику",
            "secondary",
            icon="fa5s.paper-plane",
            height=32,
        )
        self.send_image_btn.setToolTip("Отправить изображение выбранного задания ученику")
        self.send_image_btn.clicked.connect(self._send_current_image_to_student)
        self.send_image_btn.setEnabled(False)
        preview_box.addWidget(self.send_image_btn)

        preview_host = QWidget()
        preview_host.setLayout(preview_box)

        body = QSplitter(Qt.Horizontal)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(8)
        body.addWidget(self.tasks_table)
        body.addWidget(preview_host)
        body.setStretchFactor(0, 3)
        body.setStretchFactor(1, 7)
        layout.addWidget(body, 1)

        self._show_image_placeholder("Выберите задание — изображение появится здесь")
        return widget

    def _info_cell(self, row: QHBoxLayout, title: str) -> QLabel:
        box = QVBoxLayout()
        box.setSpacing(0)
        cap = QLabel(title)
        cap.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        value = QLabel("—")
        value.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        box.addWidget(cap)
        box.addWidget(value)
        row.addLayout(box, 1)
        return value

    def _build_fields_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(10)

        grid = QHBoxLayout()
        grid.setSpacing(10)
        self.field_entries: list[QLineEdit] = []
        columns = [QVBoxLayout(), QVBoxLayout()]
        for column in columns:
            column.setSpacing(4)
        for i in range(58):
            field_frame = QWidget()
            row = QVBoxLayout(field_frame)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            lbl = QLabel(FIELD_DESCRIPTIONS[i])
            lbl.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            )
            row.addWidget(lbl)
            ent = QLineEdit()
            ent.textEdited.connect(self._mark_edited)
            if i == 53:
                ent.setReadOnly(True)
                ent.setToolTip("Дополнительные задания редактируются ниже.")
            if 7 <= i <= 16:
                ent.mouseDoubleClickEvent = lambda _e, idx=i: self.show_image_for_task(idx)
            row.addWidget(ent)
            columns[i % 2].addWidget(field_frame)
            self.field_entries.append(ent)
        grid.addLayout(columns[0], 1)
        grid.addLayout(columns[1], 1)
        outer.addLayout(grid)

        self.extra_field_entries: dict[int, dict[str, QLineEdit]] = {}
        extra_numbers = list(range(11, current_profile().task_count + 1))
        if extra_numbers:
            extra_title = QLabel("Дополнительные задания")
            extra_title.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: bold;"
                f"color: {Theme.TEXT_PRIMARY}; margin-top: 6px;"
            )
            outer.addWidget(extra_title)
            extra_grid = QGridLayout()
            extra_grid.setHorizontalSpacing(8)
            extra_grid.setVerticalSpacing(4)
            for col, text in enumerate(
                ("Задание", "Файл задания", "Ответ", "Балл", "Время")
            ):
                header = QLabel(text)
                header.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
                    f"color: {Theme.TEXT_TERTIARY};"
                )
                extra_grid.addWidget(header, 0, col)
            for row_idx, num in enumerate(extra_numbers, start=1):
                num_label = QLabel(f"№{num}")
                num_label.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
                    f"color: {Theme.TEXT_PRIMARY};"
                )
                extra_grid.addWidget(num_label, row_idx, 0)
                entries: dict[str, QLineEdit] = {}
                for col, key in enumerate(("image", "answer", "score", "time"), start=1):
                    ent = QLineEdit()
                    ent.textEdited.connect(self._mark_edited)
                    if key == "image":
                        ent.mouseDoubleClickEvent = (
                            lambda _e, n=num: self.show_image_for_task_num(n)
                        )
                    extra_grid.addWidget(ent, row_idx, col)
                    entries[key] = ent
                self.extra_field_entries[num] = entries
            extra_grid.setColumnStretch(1, 3)
            extra_grid.setColumnStretch(2, 2)
            extra_grid.setColumnStretch(3, 1)
            extra_grid.setColumnStretch(4, 1)
            outer.addLayout(extra_grid)

        outer.addStretch()
        scroll.setWidget(inner)

        wrapper = QVBoxLayout()
        top = QHBoxLayout()
        title = QLabel("Все поля записи")
        title.setStyleSheet(
            f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;"
        )
        top.addWidget(title, 1)
        self.fields_changed_label = QLabel("Изменения применяются кнопкой «Сохранить»")
        self.fields_changed_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        top.addWidget(self.fields_changed_label)
        wrapper.addLayout(top)
        wrapper.addWidget(scroll, 1)
        widget = QWidget()
        widget.setLayout(wrapper)
        self._fields_built = True
        return widget

    def _on_tab_changed(self, index: int) -> None:
        if index != 1 or self._fields_built:
            return
        widget = self._build_fields_tab()
        self.tabs.blockSignals(True)
        self.tabs.removeTab(1)
        self._fields_placeholder.deleteLater()
        self.tabs.insertTab(1, widget, "Все поля")
        self.tabs.setCurrentIndex(1)
        self.tabs.blockSignals(False)
        if 0 <= self.current_record_index < len(self.records):
            self._fill_fields(self.records[self.current_record_index])

    # ---------------------------------------------------------------- data
    def refresh(self) -> None:
        self._load_records()

    @staticmethod
    def _history_error_text(exc: Exception) -> str:
        """Понятное сообщение, если история так и не прочиталась."""
        if db_retry.is_locked_error(exc):
            return (
                "База занята другой копией программы: она сохраняет "
                "результаты. Данные целы — подождите несколько секунд и "
                "откройте раздел снова."
            )
        return f"Не удалось загрузить test_history: {exc}"

    def _load_records(self) -> None:
        """Справочные данные фильтров и первая страница списка.

        Сама история читается страницами (:meth:`_reload_page`), поэтому
        полного разбора JSON по всей таблице при открытии раздела нет.
        """
        # Полная перезагрузка раздела сбрасывает всё несохранённое состояние
        # согласованно: и правки, и удаления, и журнальные пометки.
        self._edited.clear()
        self._deleted_ids.clear()
        self._db_records.clear()
        self._pending_actions.clear()
        self.edited = False
        self.save_btn.setEnabled(False)
        self._reset_edited_marker()
        self._session_cache = {}
        self._task_answer_map = None
        self._grade_thresholds = self._read_grade_thresholds()
        try:
            self._total_all = db_retry.read_with_retry(
                lambda: test_history_repo.count_records(
                    self.db_path, include_blocked=True
                )
            )
            self._all_years = self._load_years()
            self._computer_colors = self._build_computer_colors()
            self._computer_names = _cached_computer_names(self.filepath)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", self._history_error_text(exc))
            self._total_all = 0
            self._all_years = []
            self._computer_colors = {}
            self._computer_names = {}
        self._refresh_filter_options()
        self._page = 0
        self._reload_page()

    def _build_computer_colors(self) -> dict[str, str]:
        """Стабильный цвет для каждого имени компьютера.

        Имена берутся из всей истории (не из страницы), поэтому при
        переходах и повторной загрузке компьютер сохраняет свой цвет.
        """
        try:
            names = test_history_repo.distinct_computer_names(self.db_path)
        except Exception:
            names = []
        return {name: _computer_background(index) for index, name in enumerate(names)}

    def _load_years(self) -> list[str]:
        """Учебные годы, для которых есть записи (учитывая вывод из даты)."""
        years: set[str] = set()
        try:
            sources = test_history_repo.distinct_year_sources(self.db_path)
        except Exception:
            sources = []
        for test_date, academic_year in sources:
            year = self._year_from_parts(academic_year, test_date)
            if year:
                years.add(year)
        return sorted(years, reverse=True)

    def _refresh_filter_options(self) -> None:
        try:
            classes = test_history_repo.existing_classes(self.db_path)
        except Exception:
            classes = []
        years = list(self._all_years)
        default_year = self._default_year()
        for combo, values in ((self.class_filter, classes), (self.year_filter, years)):
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Все")
            combo.addItems(values)
            if current and (current == "Все" or current in values):
                combo.setCurrentText(current)
            elif combo is self.year_filter and not current:
                combo.setCurrentText(default_year)
            combo.blockSignals(False)

    def _default_year(self) -> str:
        """Учебный год из админ-настроек, если для него есть записи."""
        current = str(getattr(_state, "current_academic_year", "") or "").strip()
        if current and current in self._all_years:
            return current
        return "Все"

    def _finished_time(self, index: int) -> str:
        """Время сдачи «ЧЧ:ММ» для колонки «Сдано»; «—», если неизвестно."""
        finished = (
            self._record_finished[index] if index < len(self._record_finished) else ""
        )
        if not finished or "T" not in finished:
            return "—"
        return finished.split("T", 1)[1][:5] or "—"

    @staticmethod
    def _sort_key(record: list[str], finished: str) -> tuple[str, str]:
        """Порядок решения вариантов — тот же, что ORDER BY в SQL-странице.

        id варианта случайный, поэтому опорой служит момент сдачи;
        у старых записей без него — дата теста.
        """
        if not finished:
            finished = f"{record[2] if len(record) > 2 else ''}T00:00:00"
        return (finished, str(record[0] if record else "").lstrip("#"))

    @staticmethod
    def _record_academic_year(record: list[str]) -> str:
        academic_year = record[52] if len(record) > 52 else ""
        test_date = record[2] if len(record) > 2 else ""
        return RecordsPage._year_from_parts(academic_year, test_date)

    @staticmethod
    def _year_from_parts(academic_year: str, test_date: str) -> str:
        """Учебный год: из поля записи, иначе выводится из даты теста."""
        if academic_year and str(academic_year).strip():
            return str(academic_year).strip()
        raw = str(test_date or "").strip()
        if not raw:
            return ""
        if len(raw) >= 10 and raw[4] == "-" and raw[7] == "-":
            try:
                year, month = int(raw[:4]), int(raw[5:7])
            except ValueError:
                pass
            else:
                if month >= 9:
                    return f"{year}-{year + 1}"
                return f"{year - 1}-{year}"
        for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d-%m-%Y", "%Y.%m.%d"):
            try:
                dt = datetime.strptime(raw, fmt)
                if dt.month >= 9:
                    return f"{dt.year}-{dt.year + 1}"
                return f"{dt.year - 1}-{dt.year}"
            except ValueError:
                continue
        return ""

    # ------------------------------------------------------------- страницы
    def _go_prev_page(self) -> None:
        if self._page > 0:
            self._page -= 1
            self._reload_page()

    def _go_next_page(self) -> None:
        if self._page + 1 < self._page_count:
            self._page += 1
            self._reload_page()

    def has_next_page(self) -> bool:
        return self._page + 1 < self._page_count

    def jump_to_first_page(self) -> None:
        if self._page != 0:
            self._page = 0
            self._reload_page()

    @staticmethod
    def _plain_id(record: list[str]) -> int | None:
        """Числовой id варианта из первого поля записи (без «#»)."""
        if not record:
            return None
        try:
            return int(str(record[0]).lstrip("#").strip())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _read_grade_thresholds() -> dict[str, int]:
        """Пороги оценок читаются один раз на загрузку, а не на строку."""
        try:
            from app.core import settings_repo

            return settings_repo.get_grade_thresholds(_state.filepath)
        except Exception:
            return {"grade_3_min": 4, "grade_4_min": 6, "grade_5_min": 9}

    def _current_filters(self) -> tuple[str | None, str | None, bool, bool, str]:
        klass = self.class_filter.currentText().strip()
        year = self.year_filter.currentText().strip()
        return (
            klass if klass and klass != "Все" else None,
            year if year and year != "Все" else None,
            self.problem_check.isChecked(),
            self.practice_check.isChecked(),
            self.search_entry.text().strip(),
        )

    def _reload_page(self) -> None:
        """Читает текущую страницу из БД и перерисовывает список."""
        klass, year, only_problem, show_practice, query = self._current_filters()
        if query:
            # Поиск идёт и по содержимому JSON (поля 48..53), в SQL его не
            # выразить — читаем суженный набор целиком и фильтруем в памяти.
            self._reload_page_full(klass, year, only_problem, show_practice, query)
            return
        try:
            rows, total, avg, problems = db_retry.read_with_retry(
                lambda: test_history_repo.iter_records_page(
                    self.db_path,
                    limit=PAGE_SIZE,
                    offset=self._page * PAGE_SIZE,
                    klass=klass,
                    academic_year=year,
                    include_blocked=True,
                    exclude_practice=not show_practice,
                    only_problem=only_problem,
                )
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", self._history_error_text(exc))
            rows, total, avg, problems = [], 0, 0.0, 0
        self._total_filtered = total
        self._stat_avg = avg
        self._stat_problems = problems
        self._page_count = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        self._page = min(self._page, self._page_count - 1)
        self._apply_page_rows(rows)
        self._render_page()

    def _apply_page_rows(self, rows) -> None:
        """Записи страницы с учётом несохранённых правок и удалений."""
        records: list[list[str]] = []
        finished: list[str] = []
        for fields, fin in rows:
            record = [field.strip() for field in fields]
            record_id = self._plain_id(record)
            if record_id is not None:
                # Запоминаем строку как она есть в БД — до наложения правок.
                # Копия, а не ссылка: правка мутирует запись в self.records.
                self._db_records[record_id] = list(record)
            if record_id is not None and record_id in self._deleted_ids:
                continue
            if record_id is not None and record_id in self._edited:
                record = self._edited[record_id]
            records.append(record)
            finished.append(fin)
        self.records = records
        self._record_finished = finished

    def _reload_page_full(
        self, klass, year, only_problem, show_practice, query
    ) -> None:
        """Запасной путь: суженный SQL-фильтр читается целиком, фильтр в памяти.

        Нужен для фильтров, которые нельзя выразить в SQL (текст по ФИО и
        по содержимому JSON). Набор строк здесь намеренно небольшой —
        обычно его сужает класс или учебный год.
        """
        try:
            source = db_retry.read_with_retry(
                lambda: list(
                    test_history_repo.iter_editor_rows(
                        self.db_path, include_blocked=True
                    )
                )
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", self._history_error_text(exc))
            source = []
        filtered: list[tuple[list[str], str]] = []
        for fields, fin in source:
            record = [field.strip() for field in fields]
            record_id = self._plain_id(record)
            if record_id is not None:
                # См. _apply_page_rows: исходная строка нужна для каскада
                # (копия, потому что правка мутирует запись на месте).
                self._db_records[record_id] = list(record)
            if record_id is not None and record_id in self._deleted_ids:
                continue
            if record_id is not None and record_id in self._edited:
                record = self._edited[record_id]
            if not show_practice and self._is_practice_record(record):
                continue
            if klass is not None and (len(record) <= 3 or record[3].strip() != klass):
                continue
            if year is not None and self._record_academic_year(record) != year:
                continue
            if only_problem and not self._is_problem_record(
                record, self._grade_thresholds
            ):
                continue
            if query:
                haystack = " ".join(str(v) for v in record[:7]).lower()
                haystack += " " + " ".join(str(v) for v in record[48:53]).lower()
                if query.lower() not in haystack:
                    continue
            filtered.append((record, fin))
        filtered.sort(key=lambda item: self._sort_key(item[0], item[1]), reverse=True)
        self._total_filtered = len(filtered)
        total_sum = sum(self._record_total(record) for record, _fin in filtered)
        self._stat_avg = total_sum / len(filtered) if filtered else 0.0
        self._stat_problems = sum(
            1
            for record, _fin in filtered
            if self._is_problem_record(record, self._grade_thresholds)
        )
        self._page_count = max(1, (self._total_filtered + PAGE_SIZE - 1) // PAGE_SIZE)
        self._page = min(self._page, self._page_count - 1)
        start = self._page * PAGE_SIZE
        page = filtered[start:start + PAGE_SIZE]
        self.records = [record for record, _fin in page]
        self._record_finished = [fin for _record, fin in page]
        self._render_page()

    def _render_page(self) -> None:
        """Перерисовка списка текущей страницы и сводных плашек."""
        rows = [
            self._build_row(index, record)
            for index, record in enumerate(self.records)
        ]
        self._loading = True
        self._records_model.set_rows(rows)
        self._loading = False

        self.chip_total_val.setText(str(self._total_all))
        self.chip_visible_val.setText(str(self._total_filtered))
        self.chip_avg_val.setText(f"{self._stat_avg:.1f}")
        self.chip_problem_val.setText(str(self._stat_problems))
        self.records_count_label.setText(
            f"{self._total_filtered} из {self._total_all} записей"
        )
        self._update_pager()
        self.empty_label.setVisible(not self.records)
        self.table.setVisible(bool(self.records))

        if rows:
            row = self._records_model.row_for_record(self.current_record_index)
            if row < 0:
                row = 0
            if self.table.currentIndex().row() != row:
                self._select_row(row)
        else:
            self.current_record_index = -1
            self._clear_details()

        QTimer.singleShot(0, self._fit_records_columns)

    def _update_pager(self) -> None:
        self._page_count = max(1, (self._total_filtered + PAGE_SIZE - 1) // PAGE_SIZE)
        self._page = min(self._page, self._page_count - 1)
        self.page_label.setText(f"Стр. {self._page + 1} из {self._page_count}")
        self._prev_page_btn.setEnabled(self._page > 0)
        self._next_page_btn.setEnabled(self._page + 1 < self._page_count)

    def _build_row(
        self, index: int, record: list[str]
    ) -> tuple[int, tuple[str, ...], int, str | None]:
        variant = record[0] if len(record) > 0 else ""
        is_blocked = variant.startswith("#")
        student = (
            f"{record[4] if len(record) > 4 else ''} "
            f"{record[5] if len(record) > 5 else ''}"
        ).strip() or "—"
        total = self._record_total(record)
        grade = self._record_grade(record, self._grade_thresholds)
        is_practice = self._is_practice_record(record)
        is_problem = self._is_problem_record(record, self._grade_thresholds)

        if is_practice:
            status = "🌱"
        else:
            status = "⚠" if is_blocked else ("!" if is_problem else "✓")
        state = (
            _ROW_BLOCKED if is_blocked else (_ROW_PROBLEM if is_problem else _ROW_NORMAL)
        )
        if is_practice:
            state = _ROW_NORMAL
        computer = record[49].strip() if len(record) > 49 else ""
        computer_color = self._computer_colors.get(computer)
        values = (
            record[2] if len(record) > 2 else "",
            record[1] if len(record) > 1 else "",
            record[3] if len(record) > 3 else "",
            student,
            variant.lstrip("#"),
            str(total),
            grade,
            status,
            self._finished_time(index),
        )
        return (index, values, state, computer_color)

    @staticmethod
    def _record_total(record: list[str]) -> int:
        if len(record) > 37:
            value = str(record[37]).strip()
            if value:
                try:
                    return int(value)
                except (TypeError, ValueError):
                    pass
        total = 0
        for index in range(27, min(37, len(record))):
            try:
                total += int(record[index])
            except (TypeError, ValueError):
                pass
        return total

    @staticmethod
    def _record_grade(record: list[str], thresholds: dict | None = None) -> str:
        if len(record) > 48 and str(record[48]).strip():
            return str(record[48]).strip()
        total = RecordsPage._record_total(record)
        try:
            if _state.utils is not None:
                return str(_state.utils.calculate_grade(total))
        except Exception:
            pass
        if thresholds is None:
            thresholds = RecordsPage._read_grade_thresholds()
        try:
            if total >= thresholds.get("grade_5_min", 9):
                return "5"
            if total >= thresholds.get("grade_4_min", 6):
                return "4"
            if total >= thresholds.get("grade_3_min", 4):
                return "3"
        except Exception:
            pass
        return "2"

    def _is_problem_record(self, record: list[str], thresholds: dict | None = None) -> bool:
        variant = str(record[0]).strip() if record else ""
        if self._is_practice_record(record):
            return False
        if variant.startswith("#"):
            return True
        return self._record_grade(record, thresholds) == "2"

    @staticmethod
    def _is_practice_record(record: list[str]) -> bool:
        """Короткая тренировка из кабинета.

        Тренировки сохраняются с ``blocked=1``, но в отличие от полного
        теста содержат только 3 задания. Остальные слоты (4–10) остаются
        пустыми, поэтому такую запись можно отличить от «подозрительной»
        без отдельного поля в базе.
        """
        variant = str(record[0]).strip() if record else ""
        if not variant.startswith("#"):
            return False
        filled = sum(
            1
            for index in range(7, 17)
            if len(record) > index and str(record[index]).strip()
        )
        return 0 < filled < 10

    # ------------------------------------------------- дополнительные задания
    @staticmethod
    def _extra_tasks_from_record(record: list[str]) -> dict:
        index = test_history_repo.LEGACY_EXTRA_TASKS_FIELD
        if len(record) <= index:
            return {}
        raw = str(record[index] or "").strip()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _store_extra_tasks(record: list[str], extra: dict) -> None:
        index = test_history_repo.LEGACY_EXTRA_TASKS_FIELD
        while len(record) <= index:
            record.append("")
        record[index] = (
            json.dumps(extra, ensure_ascii=False, separators=(",", ":"))
            if extra else ""
        )

    def _load_extra_fields(self, record: list[str]) -> None:
        entries_map = getattr(self, "extra_field_entries", None)
        if not entries_map:
            return
        extra = self._extra_tasks_from_record(record)
        for num, entries in entries_map.items():
            slot = extra.get(str(num))
            if not isinstance(slot, dict):
                for entry in entries.values():
                    entry.clear()
                continue
            image = slot.get("image") or slot.get("image_path") or ""
            answer = slot.get("answer") or ""
            score = slot.get("is_solved", slot.get("score", 0))
            time_value = slot.get("time") or ""
            entries["image"].setText(str(image))
            entries["answer"].setText(str(answer))
            entries["score"].setText(str(score if score not in (None, "") else 0))
            entries["time"].setText(str(time_value))

    def _sync_extra_fields(self, record: list[str]) -> list[dict]:
        entries_map = getattr(self, "extra_field_entries", None)
        if not entries_map:
            return []
        extra = self._extra_tasks_from_record(record)
        changes: list[dict] = []
        changed_any = False
        for num, entries in entries_map.items():
            key = str(num)
            old = extra.get(key)
            old = dict(old) if isinstance(old, dict) else {}
            image = entries["image"].text().strip()
            answer = entries["answer"].text().strip()
            score_text = entries["score"].text().strip()
            time_text = entries["time"].text().strip()
            if not any((image, answer, score_text, time_text)) and not old:
                continue
            try:
                score = 1 if int(score_text or 0) == 1 else 0
            except (TypeError, ValueError):
                score = 0
            try:
                old_score = 1 if int(old.get("is_solved", old.get("score", 0)) or 0) == 1 else 0
            except (TypeError, ValueError):
                old_score = 0
            old_image = str(old.get("image") or old.get("image_path") or "")
            old_answer = str(old.get("answer") or "")
            old_time = str(old.get("time") or "")
            if (
                image == old_image and answer == old_answer
                and score == old_score and time_text == old_time
            ):
                continue
            slot = dict(old)
            slot["image"] = image
            slot.pop("image_path", None)
            slot["answer"] = answer
            slot["is_solved"] = score
            slot["time"] = time_text
            extra[key] = slot
            changed_any = True
            if score != old_score:
                changes.append(
                    {
                        "task_num": num,
                        "image": image,
                        "answer": answer,
                        "new_score": str(score),
                        "extra": True,
                    }
                )
        if changed_any:
            self._store_extra_tasks(record, extra)
        return changes

    def _set_extra_score(self, record: list[str], num: int, value) -> None:
        extra = self._extra_tasks_from_record(record)
        slot = extra.get(str(num))
        if not isinstance(slot, dict):
            return
        try:
            score = 1 if int(value) == 1 else 0
        except (TypeError, ValueError):
            score = 0
        slot["is_solved"] = score
        self._store_extra_tasks(record, extra)

    def _recalculate_single_row(self, row: list[str]) -> None:
        try:
            total = sum(
                int(row[i])
                for i in range(27, 37)
                if i < len(row) and row[i].isdigit()
            )
            for slot in self._extra_tasks_from_record(row).values():
                if not isinstance(slot, dict):
                    continue
                try:
                    total += 1 if int(slot.get("is_solved", 0) or 0) == 1 else 0
                except (TypeError, ValueError):
                    continue
            if len(row) > 37:
                row[37] = str(total)
            if len(row) > 48:
                row[48] = self._grade_for_total(total, self._grade_thresholds)
        except Exception:
            pass

    @staticmethod
    def _grade_for_total(total: int, thresholds: dict | None = None) -> str:
        if _state.utils is not None:
            try:
                return str(_state.utils.calculate_grade(total))
            except Exception:
                pass
        if thresholds is None:
            thresholds = RecordsPage._read_grade_thresholds()
        if total >= thresholds.get("grade_5_min", 9):
            return "5"
        if total >= thresholds.get("grade_4_min", 6):
            return "4"
        if total >= thresholds.get("grade_3_min", 4):
            return "3"
        return "2"

    # ------------------------------------------------------------- фильтры
    def apply_filter(self) -> None:
        """Смена фильтра всегда возвращает на первую страницу."""
        self._page = 0
        self._reload_page()

    def clear_filter(self) -> None:
        self.search_entry.clear()
        self.class_filter.setCurrentText("Все")
        self.year_filter.setCurrentText(self._default_year())
        self.problem_check.setChecked(False)
        self.practice_check.setChecked(False)
        self.filtered_indices = None
        self.apply_filter()

    # ------------------------------------------------------------- список
    def update_display(self, filtered_indices: list[int] | None = None) -> None:
        """Перерисовка текущей страницы (совместимость с прежним вызовом)."""
        self._render_page()

    def _fit_records_columns(self) -> None:
        """«Ученик» добирает остаток ширины — колонки остаются перетаскиваемыми."""
        width = self.table.viewport().width()
        if width <= 0 or not self.table.isVisible():
            return
        fixed = 0
        for column in range(self._records_model.columnCount()):
            if column != 3:
                fixed += self.table.columnWidth(column)
        self.table.setColumnWidth(3, max(200, width - fixed - 4))

    def _select_row(self, row_idx: int) -> None:
        if 0 <= row_idx < self._records_model.rowCount():
            self.table.selectRow(row_idx)
            self.table.scrollToTop()

    def _current_display_index(self) -> int:
        """Строка таблицы → индекс в self.records."""
        row = self.table.currentIndex().row()
        if row < 0:
            return -1
        return self._records_model.row_record_index(row)

    def _on_record_select(self) -> None:
        if self._loading:
            return
        index = self._current_display_index()
        if index < 0 or index >= len(self.records):
            return
        self.current_record_index = index
        self.display_record(index)
        for button in (
            self.save_btn,
            self.delete_btn,
            self.block_btn,
            self.cancel_btn,
            self.open_draft_btn,
            self.export_test_btn,
        ):
            button.setEnabled(True)
        self.save_btn.setEnabled(self.edited)

    # ------------------------------------------------------------- детали
    def _fill_fields(self, record: list[str]) -> None:
        if not self.field_entries:
            return
        self._loading = True
        for pos, entry in enumerate(self.field_entries):
            entry.setStyleSheet("")
            entry.setText(record[pos] if pos < len(record) else "")
        self._load_extra_fields(record)
        for task_num in range(10):
            image_index = 7 + task_num
            score_index = 27 + task_num
            if score_index >= len(record):
                continue
            try:
                score = int(record[score_index].strip())
            except (TypeError, ValueError):
                continue
            if score == 0:
                self.field_entries[image_index].setStyleSheet(
                    f"QLineEdit {{ color: {Theme.DANGER}; font-weight: bold; }}"
                )
        self._loading = False

    def display_record(self, record_index: int) -> None:
        if record_index < 0 or record_index >= len(self.records):
            self._clear_details()
            return
        record = self.records[record_index]

        self._fill_fields(record)

        variant = record[0].lstrip("#") if len(record) > 0 else ""
        class_name = record[3] if len(record) > 3 else ""
        fio = (
            f"{record[4] if len(record) > 4 else ''} "
            f"{record[5] if len(record) > 5 else ''} "
            f"{record[6] if len(record) > 6 else ''}"
        ).strip() or "Без имени"
        self.detail_name_label.setText(fio)
        computer = record[49].strip() if len(record) > 49 else ""
        shown_computer = (
            computer_names.lookup(self._computer_names, computer) if computer else ""
        )
        meta_parts = [
            f"Компьютер: {shown_computer}" if shown_computer else "",
            f"{class_name} класс",
            f"{record[2] if len(record) > 2 else ''} "
            f"{record[1] if len(record) > 1 else ''}".strip(),
            f"Вариант №{variant or '—'}",
        ]
        self.detail_meta_label.setText(" · ".join(p for p in meta_parts if p))
        total = self._record_total(record)
        grade = self._record_grade(record, self._grade_thresholds)
        self.detail_score_label.setText(f"{total} б.")
        self.detail_grade_label.setText(f"Оценка {grade}" if grade else "")
        self._show_anti_cheat(variant)
        if record[0].startswith("#"):
            self.detail_status_label.setText("⚠ Запись заблокирована")
            self.detail_status_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #DC2626;")
        elif self._is_problem_record(record, self._grade_thresholds):
            self.detail_status_label.setText("! Проблемная запись")
            self.detail_status_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #EA580C;")
        else:
            self.detail_status_label.setText("✓ Активная запись")
            self.detail_status_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #16A34A;")

        self._populate_tasks(record)

    def _show_anti_cheat(self, variant: str) -> None:
        """Показывает флаги самостоятельности, сохранённые вместе с тестом."""
        try:
            test_id = int(str(variant).lstrip("#"))
        except (TypeError, ValueError):
            test_id = 0
        report = (
            test_history_repo.get_anti_cheat(self.db_path, test_id)
            if test_id
            else {}
        )
        lines = anti_cheat.describe(report)
        if not lines:
            self.detail_flags_label.setText("")
            self.detail_flags_label.setVisible(False)
            return
        self.detail_flags_label.setText("\n".join(lines))
        self.detail_flags_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            f"color: {Theme.DANGER_DARK};"
        )
        self.detail_flags_label.setVisible(True)

    def _clear_details(self) -> None:
        self.detail_name_label.setText("Выберите запись")
        self.detail_meta_label.setText("Сверху выберите попытку ученика")
        self.detail_status_label.setText("")
        self.detail_flags_label.setText("")
        self.detail_flags_label.setVisible(False)
        self.detail_score_label.setText("—")
        self.detail_grade_label.setText("")
        self.tasks_table.setRowCount(0)
        self._current_tasks = []
        self.task_count_label.setText("Выберите запись, чтобы увидеть задания")
        self._show_image_placeholder("Выберите задание — изображение появится здесь")
        for entry in self.field_entries:
            entry.clear()
        for button in (
            self.delete_btn,
            self.block_btn,
            self.cancel_btn,
            self.open_draft_btn,
            self.view_task_btn,
            self.send_image_btn,
            self.expand_image_btn,
            self.export_test_btn,
        ):
            button.setEnabled(False)
        self.save_btn.setEnabled(False)

    # ------------------------------------------------------------- задания
    def _build_session_info(self, record: list[str]) -> dict:
        variant_str = record[0].strip() if len(record) > 0 else ""
        test_id = None
        try:
            test_id = int(variant_str.lstrip("#"))
        except (TypeError, ValueError):
            pass

        cache_key = f"test:{test_id}" if test_id else f"record:{id(record)}"
        cached = self._session_cache.get(cache_key)
        if cached is not None:
            return cached

        tasks_dict: dict = {}
        focus_by_task: dict[int, dict] = {}
        total_score = self._record_total(record)
        grade = self._record_grade(record, self._grade_thresholds)
        student_id = None

        if test_id:
            try:
                # Детали записи для экрана: короткий экранный таймаут.
                conn = get_connection(self.db_path, timeout=SCREEN_TIMEOUT)
                cur = conn.cursor()
                cur.execute(
                    "SELECT tasks, total_score, grade, student_id, "
                    "COALESCE(anti_cheat, '') "
                    "FROM test_history WHERE id = ?",
                    (test_id,),
                )
                row = cur.fetchone()
                # Соединение остаётся в пуле: close() закрыл бы общий файл базы.
                if row:
                    if row[0]:
                        try:
                            tasks_dict = json.loads(row[0])
                        except Exception:
                            tasks_dict = {}
                    if row[1] is not None:
                        total_score = row[1]
                    if row[2] is not None:
                        grade = row[2]
                    student_id = row[3]
                    if len(row) > 4 and row[4]:
                        report = anti_cheat.parse(row[4])
                        for slot in anti_cheat.normalize_focus_tasks(
                            report.get("focus_tasks")
                        ):
                            focus_by_task[int(slot["task"])] = slot
            except Exception as exc:
                if _state.utils is not None:
                    _state.utils.filelog(f"[AdminPanel] ошибка загрузки заданий: {exc}")

        if not tasks_dict:
            for index in range(10):
                image = record[7 + index].strip() if 7 + index < len(record) else ""
                answer = record[17 + index].strip() if 17 + index < len(record) else ""
                score_value = record[27 + index].strip() if 27 + index < len(record) else "0"
                try:
                    is_solved = int(score_value)
                except (TypeError, ValueError):
                    is_solved = 0
                tasks_dict[str(index + 1)] = {
                    "image": image, "answer": answer, "is_solved": is_solved,
                }

        info = {
            "test_id": test_id,
            "variant_num": variant_str.lstrip("#"),
            "student_name": (
                f"{record[4] if len(record) > 4 else ''} "
                f"{record[5] if len(record) > 5 else ''} "
                f"{record[6] if len(record) > 6 else ''}"
            ).strip(),
            "klass": record[3].strip() if len(record) > 3 else "",
            "test_date": record[2].strip() if len(record) > 2 else "",
            "total_score": total_score,
            "grade": grade,
            "student_id": student_id,
            "tasks": tasks_dict,
            "focus_by_task": focus_by_task,
        }
        self._session_cache[cache_key] = info
        return info

    def _ensure_answer_map(self) -> dict:
        if self._task_answer_map is None:
            try:
                self._task_answer_map = get_answer_map(self.filepath)
            except Exception:
                self._task_answer_map = {}
        return self._task_answer_map

    def _focus_cell(self, slot: dict | None) -> tuple[str, bool]:
        """Текст колонки «Уходы» и признак «стоит посмотреть»."""
        if not isinstance(slot, dict):
            return "—", False
        try:
            count = int(slot.get("count", 0) or 0)
        except (TypeError, ValueError):
            count = 0
        try:
            seconds = float(slot.get("seconds", 0) or 0)
        except (TypeError, ValueError):
            seconds = 0.0
        if count <= 0:
            return "—", False
        text = f"{count}×"
        if seconds >= 1:
            text += f" · {anti_cheat.format_duration(seconds)}"
        attention = (
            count >= anti_cheat.FOCUS_TASK_ATTENTION_COUNT
            or seconds >= anti_cheat.LONG_FOCUS_AWAY_SECONDS
        )
        return text, attention

    def _populate_tasks(self, record: list[str]) -> None:
        self._current_tasks = []
        info = self._build_session_info(record)
        tasks_dict = info.get("tasks", {}) or {}
        focus_by_task = info.get("focus_by_task", {}) or {}
        task_count = max(10, current_profile().task_count, len(tasks_dict))
        answer_map = self._ensure_answer_map()
        solved_count = 0

        rows = []
        for task_num in range(1, task_count + 1):
            data = tasks_dict.get(str(task_num), {}) or {}
            image = data.get("image_path") or data.get("image") or ""
            image_index = 7 + task_num - 1
            if not image and image_index < len(record):
                image = record[image_index].strip()

            student_answer = data.get("answer")
            if student_answer is None:
                answer_index = 17 + task_num - 1
                student_answer = (
                    record[answer_index].strip()
                    if answer_index < len(record) else ""
                )

            correct_answer = data.get("correct_answer") or ""
            if not correct_answer and image:
                correct_answer = answer_map.get(os.path.basename(image), "")

            if "is_solved" in data:
                score_raw = data.get("is_solved")
            elif "score" in data:
                score_raw = data.get("score")
            else:
                score_index = 27 + task_num - 1
                score_raw = (
                    record[score_index].strip()
                    if score_index < len(record) else "0"
                )
            try:
                score = int(score_raw)
            except (TypeError, ValueError):
                score = 0

            time_index = 38 + task_num - 1
            time_value = data.get("time") or ""
            if not time_value and time_index < len(record):
                time_value = record[time_index].strip()

            if score > 0:
                solved_count += 1
            focus_text, focus_attention = self._focus_cell(
                focus_by_task.get(task_num)
            )
            rows.append(
                (
                    task_num,
                    image,
                    student_answer,
                    correct_answer,
                    score,
                    time_value,
                    focus_text,
                    focus_attention,
                )
            )
            self._current_tasks.append(
                {
                    "num": task_num, "image": image,
                    "student_answer": student_answer,
                    "correct_answer": correct_answer,
                    "score": score, "time": time_value,
                    "focus": focus_text,
                }
            )

        self.tasks_table.setRowCount(len(rows))
        for row_idx, (
            task_num,
            image,
            answer,
            correct,
            score,
            time_value,
            focus_text,
            focus_attention,
        ) in enumerate(rows):
            values = (
                str(task_num), image or "—", answer or "—",
                correct or "—", str(score), time_value or "—",
                focus_text, "✓" if score > 0 else "—",
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col != 1:
                    item.setTextAlignment(Qt.AlignCenter)
                if col == 6:
                    if focus_attention:
                        item.setForeground(QColor("#B91C1C"))
                    elif focus_text != "—":
                        item.setForeground(QColor("#B45309"))
                    else:
                        item.setForeground(QColor("#6B7280"))
                elif col != 1:
                    item.setForeground(QColor("#166534" if score > 0 else "#9A3412"))
                self.tasks_table.setItem(row_idx, col, item)
        self.task_count_label.setText(
            f"Заданий: {task_count} · решено: {solved_count}"
        )
        # «Файл» добирает свободную ширину — иначе справа остаётся пустая полоса.
        fit_table_columns(self.tasks_table, min_width=36, max_width=260, fill_column=1)

        if self._current_tasks:
            self.tasks_table.selectRow(0)
        else:
            self._show_image_placeholder("В записи нет данных о заданиях")

    def _on_task_select(self) -> None:
        row = self.tasks_table.currentRow()
        if row < 0 or row >= len(self._current_tasks):
            return
        self._preview_task(self._current_tasks[row]["num"])

    def _preview_selected_task(self) -> None:
        if self.tasks_table.currentRow() < 0:
            QMessageBox.information(self, "Задание", "Сначала выберите задание в таблице.")
            return
        self._on_task_select()

    def _show_image_placeholder(self, text: str) -> None:
        self._current_image_path = None
        self._current_task_number = None
        self.image_label.clear()
        self.image_label.setText(text)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet(
            f"background: {Theme.BG_CARD}; color: {Theme.TEXT_TERTIARY}; font-size: 12px;"
            "padding: 30px;"
        )
        self.send_image_btn.setEnabled(False)
        self.view_task_btn.setEnabled(False)
        self.expand_image_btn.setEnabled(False)

    def _preview_task(self, task_num: int) -> None:
        task = next(
            (item for item in self._current_tasks if item["num"] == task_num), None
        )
        if task is None:
            self._show_image_placeholder("Задание не найдено в записи")
            return

        self.image_title_label.setText(f"Задание {task_num}")
        self.correct_answer_label.setText(task.get("correct_answer") or "—")
        self.student_answer_label.setText(task.get("student_answer") or "—")
        self.score_label.setText(str(task.get("score", 0)))
        if task.get("score", 0) > 0:
            self.image_status_label.setText("Решено")
            self.image_status_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #16A34A;")
        else:
            self.image_status_label.setText("Не решено")
            self.image_status_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #F97316;")

        image_name = task.get("image") or ""
        if not image_name:
            self._show_image_placeholder("Файл задания не указан")
            return

        image_path = TaskStorage(self.filepath).resolve_abs(image_name)
        if not image_path:
            # Имя в записи могло разойтись с файлом на диске (переименование,
            # старый вариант базы) — берём любое изображение этой папки задания.
            storage = TaskStorage(self.filepath)
            for _logical, full in storage.task_files(task_num):
                if full.lower().endswith((".jpg", ".jpeg", ".png", ".bmp")):
                    image_path = full
                    break
        if not image_path:
            # Показываем полное имя файла для диагностики
            self._show_image_placeholder(
                f"Файл задания не найден:\n{image_name}\n"
                f"(Ищем в папке: {self.filepath})"
            )
            return

        try:
            image = Image.open(image_path)
            self.image_label.setPixmap(pil_to_pixmap(image))
            self.image_label.setStyleSheet("background: #F8FAFC;")
            self._current_image_path = image_path
            self._current_task_number = task_num
            self.send_image_btn.setEnabled(True)
            self.view_task_btn.setEnabled(True)
            self.expand_image_btn.setEnabled(True)
        except Exception as exc:
            self._show_image_placeholder(

                f"Не удалось открыть изображение:\n"

                f"{os.path.basename(image_path)}\n{exc}"


            )

    def _open_image_viewer(self) -> None:
        """Полноразмерный просмотр картинки (клик по превью или «Развернуть»)."""
        if not self._current_image_path:
            return
        from app.ui_qt.design.image_viewer import ImageViewerDialog

        title = (
            f"Задание {self._current_task_number}"
            if self._current_task_number
            else "Изображение задания"
        )
        ImageViewerDialog(self._current_image_path, title, self).exec()

    def show_image_for_task(self, field_index: int) -> None:
        self.show_image_for_task_num(field_index - 6)

    def show_image_for_task_num(self, task_num: int) -> None:
        if self.current_record_index == -1:
            QMessageBox.warning(self, "Внимание", "Сначала выберите запись!")
            return
        if task_num < 1:
            return
        self.tabs.setCurrentIndex(0)
        for row, task in enumerate(self._current_tasks):
            if task["num"] == task_num:
                self.tasks_table.selectRow(row)
                break

    # ------------------------------------------------------------- черновик
    def _open_selected_draft(self) -> None:
        if self.current_record_index < 0:
            QMessageBox.information(self, "Черновик", "Сначала выберите запись ученика.")
            return
        if self.current_record_index >= len(self.records):
            return

        record = self.records[self.current_record_index]
        session_info = self._build_session_info(record)
        initial_task_idx = 0
        row = self.tasks_table.currentRow()
        if 0 <= row < len(self._current_tasks):
            initial_task_idx = max(0, self._current_tasks[row]["num"] - 1)
        try:
            from app.ui_qt.bridge import app_bridge

            app_bridge.open_draft_review.emit(dict(session_info), int(initial_task_idx))
        except Exception as exc:
            if _state.utils is not None:
                _state.utils.filelog(f"[AdminPanel] ошибка открытия черновика: {exc}")
            QMessageBox.critical(self, "Черновик", f"Не удалось открыть окно черновика:\n{exc}")

    # ------------------------------------------------------------- действия
    def _mark_edited(self, _event=None) -> None:
        if self._loading:
            return
        self.edited = True
        self.save_btn.setEnabled(True)
        if self.fields_changed_label is not None:
            self.fields_changed_label.setText("Есть несохранённые изменения")
            self.fields_changed_label.setStyleSheet(
                "font-size: 11px; color: #EA580C;"
            )
        # Правка сразу кладётся в _edited: иначе переход на другую страницу
        # перечитает запись из БД и правка потеряется.
        self._capture_current_edit()

    def _write_task_fields(self, record: list[str]) -> None:
        """Переносит поля заданий (8–48) из виджетов в запись."""
        if not self.field_entries:
            return
        for idx in range(7, 48):
            value = self.field_entries[idx].text()
            while len(record) <= idx:
                record.append("")
            record[idx] = value

    def _capture_current_edit(self) -> None:
        """Сохраняет текущую правку в _edited под id выбранной записи."""
        if self._loading:
            return
        if self.current_record_index < 0 or self.current_record_index >= len(self.records):
            return
        record = self.records[self.current_record_index]
        record_id = self._plain_id(record)
        if record_id is None:
            return
        self._write_task_fields(record)
        if self.field_entries:
            self._sync_extra_fields(record)
        self._recalculate_single_row(record)
        self._edited[record_id] = record

    def _reset_edited_marker(self) -> None:
        if self.fields_changed_label is None:
            return
        self.fields_changed_label.setText("Изменения применяются кнопкой «Сохранить»")
        self.fields_changed_label.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
        )

    def toggle_block(self) -> None:
        if self.current_record_index == -1:
            return
        record = self.records[self.current_record_index]
        label = _record_label(record)
        if record[0].startswith("#"):
            record[0] = record[0].lstrip("#")
            self._pending_actions.append(f"Запись разблокирована: {label}")
            QMessageBox.information(self, "Инфо", "Запись разблокирована")
        else:
            record[0] = "#" + record[0]
            self._pending_actions.append(f"Запись заблокирована: {label}")
            QMessageBox.information(
                self, "Инфо", "Запись заблокирована (не учитывается в статистике)"
            )
        self.edited = True
        self.save_btn.setEnabled(True)
        self._session_cache.clear()
        record_id = self._plain_id(record)
        if record_id is not None:
            self._edited[record_id] = record
        self.update_display()
        self._reselect_current_record()

    def delete_record(self) -> None:
        if self.current_record_index == -1:
            return
        record = self.records[self.current_record_index]
        label = _record_label(record)
        # Удаление строки журнала одним кликом слишком легко нажать случайно.
        if not ask_yes_no(
            self,
            "Удалить запись",
            f"Удалить запись {label}?\n\n"
            "Действие применится после сохранения.",
            yes_text="Удалить",
        ):
            return
        record_id = self._plain_id(record)
        if record_id is not None:
            self._deleted_ids.add(record_id)
            self._edited.pop(record_id, None)
        del self.records[self.current_record_index]
        if self.current_record_index < len(self._record_finished):
            del self._record_finished[self.current_record_index]
        self.edited = True
        self.current_record_index = -1
        self.save_btn.setEnabled(True)
        self.delete_btn.setEnabled(False)
        self.block_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.export_test_btn.setEnabled(False)
        self._clear_details()
        # Остаёмся на текущей странице: пересчитываем только её.
        self._total_filtered = max(0, self._total_filtered - 1)
        self._render_page()
        self._pending_actions.append(f"Удалена запись: {label}")
        # Удаление можно отменить, даже если страница опустела: «Отмена»
        # должна быть доступна, пока есть несохранённые изменения.
        self.cancel_btn.setEnabled(self._has_unsaved_changes())

    def export_test_for_student(self) -> None:
        """Экспортирует выбранную запись в .oge-файл для передачи ученику."""
        if self.current_record_index == -1:
            return
        info = self._build_session_info(self.records[self.current_record_index])
        # Логические пути вида "3/3_1.jpg": в пакет нельзя писать абсолютные
        # пути, у ученика каталог данных другой.
        images = [
            f"{task_num}/{os.path.basename(str(t.get('image_path') or t.get('image') or ''))}"
            for task_num, t in (info.get("tasks") or {}).items()
            if (t.get("image_path") or t.get("image"))
        ]
        student = [
            info.get("klass", ""),
            info.get("student_name", "").split(" ")[0] if info.get("student_name") else "",
            info.get("student_name", "").split(" ")[1] if len(info.get("student_name", "").split(" ")) > 1 else "",
            info.get("student_name", "").split(" ")[2] if len(info.get("student_name", "").split(" ")) > 2 else "",
        ]
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить тест для ученика",
            f"тест_{info.get('variant_num', 'variant')}.oge",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        if not path.endswith(PACKAGE_EXTENSION):
            path += PACKAGE_EXTENSION
        try:
            export_test_to_file(
                self.filepath,
                student,
                str(info.get("variant_num", "")),
                info.get("test_date", ""),
                images,
                path,
            )
            log_action(
                f"Экспортирован тест ученика {info.get('student_name', '—')} "
                f"({info.get('klass', '—')}), вариант №{info.get('variant_num', '')}"
            )
            QMessageBox.information(
                self, "Готово", f"Тест сохранён в файл:\n{path}"
            )
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка экспорта", str(ex))

    def import_result_from_student(self) -> None:
        """Импортирует .oge-файл с результатом от ученика в общую базу."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл результата ученика",
            "",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        try:
            result = import_result_from_file(path, self.filepath)
            if result.get("already_imported"):
                # Пакет уже загружали раньше: вторую запись не создаём,
                # иначе в журнале появится дубль с тем же вариантом.
                QMessageBox.information(
                    self,
                    "Уже импортировано",
                    f"Ученик: {result['student_fio']}\n"
                    f"Вариант: {result['variant']}\n\n"
                    "Этот результат уже есть в журнале — вторая запись "
                    "не создана.",
                )
                self._select_imported_record(result.get("test_id"))
                return
            log_action(
                f"Импортирован результат ученика {result['student_fio']}, "
                f"вариант №{result['variant']}: {result['total_score']} "
                f"из {result['total_tasks']}, оценка {result['grade']}"
            )
            QMessageBox.information(
                self,
                "Результат импортирован",
                f"Ученик: {result['student_fio']}\n"
                f"Вариант: {result['variant']}\n"
                f"Оценка: {result['grade']}\n"
                f"Балл: {result['total_score']} из {result['total_tasks']}",
            )
            self._select_imported_record(result.get("test_id"))
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка импорта", str(ex))

    def _select_imported_record(self, test_id) -> None:
        """Перечитывает записи из БД и выделяет только что импортированную.

        После импорта нужен именно ``refresh()`` — новая строка должна
        появиться из БД, а не искаться среди уже загруженной страницы.
        """
        self.refresh()
        if test_id is None:
            return
        target = str(test_id)
        index = next(
            (
                i
                for i, record in enumerate(self.records)
                if str(record[0]).lstrip("#") == target
            ),
            -1,
        )
        if index < 0:
            # Свежая запись не должна теряться за активными фильтрами.
            self.search_entry.clear()
            self.class_filter.setCurrentText("Все")
            self.year_filter.setCurrentText("Все")
            self.problem_check.setChecked(False)
            self.refresh()
            index = next(
                (
                    i
                    for i, record in enumerate(self.records)
                    if str(record[0]).lstrip("#") == target
                ),
                -1,
            )
        if index < 0:
            return
        self.current_record_index = index
        self._render_page()

    def cancel_changes(self) -> None:
        """Настоящая отмена: правки, блокировки и удаления уходят из памяти.

        Раньше сбрасывались только кнопки, а ``record[0]``, ``_edited``,
        ``_deleted_ids`` и ``_pending_actions`` оставались — и при следующем
        сохранении отменённое всё равно применялось.
        """
        self._edited.clear()
        self._deleted_ids.clear()
        self._pending_actions.clear()
        self.edited = False
        self._session_cache.clear()
        self._reset_edited_marker()
        self.save_btn.setEnabled(False)
        # Строки возвращаем из БД: в self.records не должно остаться ни
        # правок, ни вырезанных записей.
        self._reload_page()
        self._reselect_current_record()

    def _collect_field_changes(self) -> list[dict]:
        """Синхронизирует поля заданий в запись и возвращает правки баллов.

        Решение владельца (2026-10-24): правки файлов/ответов/баллов/времени
        (поля 8–48) сохраняются с каскадом; ФИО/класс/дата и прочие
        служебные поля не применяются — они живут в таблице students
        (student_id ищется по ФИО, правка оторвала бы запись от ученика).
        """
        if self.current_record_index == -1:
            return []
        record = self.records[self.current_record_index]
        if not self.field_entries:
            self._recalculate_single_row(record)
            return []
        record_id = self._plain_id(record)
        # «Старое» значение берём из БД: сам record мог быть перезаписан
        # правкой ещё при вводе (_capture_current_edit), и по нему каскад
        # уже не отличить.
        base = self._db_records.get(record_id) if record_id is not None else None
        if base is None:
            base = record
        changes_for_cascade = []
        for idx in range(27, 37):
            old_score = base[idx] if idx < len(base) else "0"
            new_score = self.field_entries[idx].text()
            if old_score != new_score:
                changes_for_cascade.append(
                    {
                        "task_idx": idx,
                        "task_num": idx - 26,
                        "image": self.field_entries[idx - 20].text(),
                        "answer": self.field_entries[idx - 10].text(),
                        "new_score": new_score,
                    }
                )
        self._write_task_fields(record)
        changes_for_cascade.extend(self._sync_extra_fields(record))
        self._recalculate_single_row(record)
        return changes_for_cascade

    def _collect_records_to_save(self) -> list[list[str]] | None:
        """Полный набор записей для ``save_legacy_lines``.

        На руках лишь текущая страница, а ``save_legacy_lines`` удаляет
        строки, которых нет в наборе: остальную историю читаем из БД и
        накладываем несохранённые правки по id варианта. Если полный набор
        прочитать не удалось — возвращаем ``None``: сохранять суженный набор
        нельзя, иначе остальная история будет стёрта.
        """
        by_id: dict[int, list[str]] = {}
        try:
            for fields, _finished in test_history_repo.iter_editor_rows(
                self.db_path, include_blocked=True
            ):
                record = [field.strip() for field in fields]
                record_id = self._plain_id(record)
                if record_id is not None:
                    by_id[record_id] = record
        except Exception:
            return None
        # Сначала правки с уже покинутых страниц, затем записи текущей
        # страницы (они свежее и могли быть изменены только что).
        for record_id, record in self._edited.items():
            by_id[record_id] = record
        for record in self.records:
            record_id = self._plain_id(record)
            if record_id is not None:
                by_id[record_id] = record
        for record_id in self._deleted_ids:
            by_id.pop(record_id, None)
        return list(by_id.values())

    def save_to_file(self) -> None:
        if not self.records and not self._edited and not self._deleted_ids:
            return
        current = (
            self.records[self.current_record_index]
            if 0 <= self.current_record_index < len(self.records)
            else None
        )
        label = _record_label(current) if current is not None else ""
        was_edited = self.edited
        changes_for_cascade = self._collect_field_changes()
        records = self._collect_records_to_save()
        if records is None:
            # Полный набор не прочитан: сохранение сузилось бы до текущей
            # страницы и стёрло бы остальную историю. Правки оставляем в памяти.
            QMessageBox.critical(
                self,
                "Ошибка",
                "Не удалось прочитать всю историю записей — сохранение "
                "отменено, изменения остались в памяти.",
            )
            return

        if changes_for_cascade:
            affected = []
            for r in records:
                if r is current:
                    continue
                student_changes = []
                for c in changes_for_cascade:
                    if c.get("extra"):
                        extra = self._extra_tasks_from_record(r)
                        slot = extra.get(str(c["task_num"]))
                        if not isinstance(slot, dict):
                            continue
                        r_image = str(slot.get("image") or slot.get("image_path") or "")
                        r_answer = str(slot.get("answer") or "")
                        if r_image != c["image"] or r_answer != c["answer"]:
                            continue
                        try:
                            old_score = str(
                                int(slot.get("is_solved", slot.get("score", 0)) or 0)
                            )
                        except (TypeError, ValueError):
                            old_score = "0"
                        if old_score != c["new_score"]:
                            student_changes.append(
                                {
                                    "extra": True,
                                    "task_num": c["task_num"],
                                    "val": c["new_score"],
                                    "num": c["task_num"],
                                    "old": old_score,
                                }
                            )
                        continue
                    if (
                        len(r) > c["task_idx"]
                        and r[c["task_idx"] - 20] == c["image"]
                        and r[c["task_idx"] - 10] == c["answer"]
                        and r[c["task_idx"]] != c["new_score"]
                    ):
                        student_changes.append(
                            {
                                "idx": c["task_idx"],
                                "val": c["new_score"],
                                "num": c["task_num"],
                                "old": r[c["task_idx"]],
                            }
                        )
                if student_changes:
                    affected.append(
                        {
                            "record": r,
                            "name": f"{r[4] if len(r) > 4 else ''} {r[5] if len(r) > 5 else ''}",
                            "class": r[3] if len(r) > 3 else "",
                            "date": r[2] if len(r) > 2 else "",
                            "changes": student_changes,
                        }
                    )
            if affected:
                dialog = CascadeDialog(affected, self)
                if dialog.exec() == QDialog.Accepted:
                    for data in affected:
                        for change in data["changes"]:
                            if change.get("extra"):
                                self._set_extra_score(
                                    data["record"], change["task_num"], change["val"]
                                )
                            else:
                                data["record"][change["idx"]] = change["val"]
                        self._recalculate_single_row(data["record"])
                    self._pending_actions.append(
                        f"Каскадно обновлены баллы: {len(affected)} записей"
                    )
                    QMessageBox.information(
                        self, "Каскад", f"Обновлено записей: {len(affected)}"
                    )

        try:
            # Сохранение переписывает записи по одной, и на школьной шаре
            # commit такого объёма ждёт сервер десятки секунд. В фоне окно
            # остаётся живым, а если база занята — придёт имя держателя.
            ok, result = run_db_write(
                self,
                "Сохранение записей в базу…",
                lambda: test_history_repo.save_legacy_lines(self.db_path, records),
                base_path=self.filepath,
                title="Сохранение записей",
            )
            if not ok:
                QMessageBox.critical(
                    self,
                    "Ошибка",
                    "Не удалось сохранить записи: "
                    + db_write.explain(result, self.filepath),
                )
                return
            try:
                drafts_repo.cleanup_orphan_drafts(self.filepath)
            except Exception:
                pass
            self.edited = False
            self.save_btn.setEnabled(False)
            self._reset_edited_marker()
            self._session_cache.clear()
            self._edited.clear()
            self._deleted_ids.clear()
            if changes_for_cascade and label:
                self._pending_actions.append(
                    f"Изменена запись: {label}; "
                    f"изменено заданий: {len(changes_for_cascade)}"
                )
            elif was_edited and label:
                self._pending_actions.append(f"Изменена запись: {label}")
            for action in self._pending_actions:
                log_action(action)
            self._pending_actions.clear()
            QMessageBox.information(self, "Сохранение", "Записи успешно сохранены")
            # Сохранение не должно сбрасывать список на первую страницу.
            self._reload_page()
            self._reselect_current_record()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Ошибка",
                "Не удалось сохранить записи: " + db_write.explain(exc, self.filepath),
            )

    def _reselect_current_record(self) -> None:
        index = self.current_record_index
        if index is None or index < 0 or index >= len(self.records):
            return
        row = self._records_model.row_for_record(index)
        if row < 0:
            return
        self.table.selectRow(row)
        self.table.scrollTo(self._records_model.index(row, 0))

    def _recalculate_averages(self) -> None:
        try:
            if _state.utils is None:
                from app.core.utils import Utils
                utils = Utils(_state.filepath)
            else:
                utils = _state.utils
            utils.refresh_student_progress()
            log_action("Пересчитаны средние баллы и уровни всех учеников")
        except Exception as exc:
            self._show_notification(f"Ошибка: {exc}", is_error=True)
            return
        self._show_notification("Средний балл и уровни учеников пересчитаны")

    def _show_notification(self, msg: str, is_error: bool = False) -> None:
        self.notif_label.setText(msg)
        self.notif_label.setStyleSheet(
            f"border-radius: 8px; padding: 8px; font-weight: bold; font-size: 12px;"
            f" color: white; background-color: {Theme.DANGER if is_error else Theme.SUCCESS};"
        )
        self.notif_label.show()
        self._notif_timer.start()

    # ------------------------------------------------- отправка изображения
    def _send_current_image_to_student(self) -> None:
        if self.current_record_index == -1 or not self._current_image_path:
            return
        record = self.records[self.current_record_index]
        if len(record) < 7:
            return
        class_name = record[3].strip()
        lname = record[4].strip()
        fname = record[5].strip()
        och = record[6].strip()

        student_id = None
        try:
            # Поиск ученика для отправки картинки: короткий экранный таймаут.
            conn = get_connection(self.db_path, timeout=SCREEN_TIMEOUT)
            cur = conn.cursor()
            cur.execute(
                "SELECT id FROM students WHERE COALESCE(klass, '') = ? AND lname = ?"
                " AND fname = ? AND COALESCE(och, '') = ? LIMIT 1",
                (class_name, lname, fname, och),
            )
            row = cur.fetchone()
            # Соединение остаётся в пуле: close() закрыл бы общий файл базы.
            if row:
                student_id = int(row[0])
        except Exception as exc:
            print(f"Ошибка поиска student_id: {exc}")

        if student_id is None:
            QMessageBox.warning(
                self, "Отправка", "Ученик не найден в базе. Проверьте класс и ФИО."
            )
            return

        try:
            relative_path = os.path.relpath(self._current_image_path, self.filepath).replace("\\", "/")
        except ValueError:
            relative_path = (
                f"{self._current_task_number}/{os.path.basename(self._current_image_path)}"
            )

        try:
            msg_manager = MessageManager(self.db_path)
            msg_manager.send_message(
                student_id=student_id,
                sender_type="teacher",
                message_text=f"Задание {self._current_task_number}",
                task_image=relative_path,
            )
            msg_manager.send_message(
                student_id=student_id,
                sender_type="teacher",
                message_text=(
                    f"Здравствуй, {fname}. Перерешай это задание и отправь мне "
                    "письмо с новым ответом."
                ),
                task_image=None,
            )
            self._show_notification(f"Изображение отправлено: {lname} {fname}")
        except Exception as exc:
            print(f"Ошибка отправки изображения: {exc}")
            self._show_notification(f"Ошибка отправки: {exc}", is_error=True)

    # ------------------------------------------------------------- hotkeys
    def _hotkey_save(self) -> None:
        if self.save_btn.isEnabled():
            self.save_to_file()

    def _hotkey_search(self) -> None:
        self.search_entry.setFocus()
        self.search_entry.selectAll()

    def _has_unsaved_changes(self) -> bool:
        return bool(
            self.edited
            or self._edited
            or self._deleted_ids
            or self._pending_actions
        )

    def _hotkey_refresh(self) -> None:
        # F5 не должен молча терять несохранённое: спрашиваем и только потом
        # грузим заново (загрузка сбрасывает всё состояние, включая пометки).
        if self._has_unsaved_changes() and not ask_yes_no(
            self,
            "Обновить",
            "Есть несохранённые изменения.\n\n"
            "Обновить и отменить их?",
            yes_text="Обновить",
        ):
            return
        self._load_records()
