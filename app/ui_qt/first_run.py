"""Мастер первого запуска: выбор папки школы и базовые настройки.

Раскладка: ``<школа>/base`` — база и задания, рядом с ``base`` —
``start.exe``, ``_internal`` и ``set.txt``.
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass

import qtawesome as qta

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core import settings_repo, students_onboarding
from app.core.db_pool import sqlite_uri
from app.core.app_paths import (
    DATA_DIRNAME,
    app_base_dir,
    has_database,
    normalize_folder,
    read_set_txt,
    same_path,
    school_data_folder,
    validate_data_folder,
    write_set_txt,
)
from app.core.program_deploy import (
    deploy_program,
    program_source,
    validate_program_folder,
)
from app.core.schema import DbBusy
from app.core.subject_profile import (
    SubjectProfile,
    default_grade_thresholds,
)
from app.core.workspace import create_subject_workspace, open_existing_workspace
from app.ui_qt.design.widgets import (
    Card,
    make_button,
    page_background,
    remove_window_close_button,
    tint,
)
from app.ui_qt.theme import Theme


#: Пароль администратора, который мастер предлагает по умолчанию.
DEFAULT_ADMIN_PASSWORD = "12345678"

_DEFAULT_STUDENTS_HINT = (
    "Можно выбрать файл .xlsx, .csv, .txt или .tsv — ученики сразу попадут "
    "в новую базу. Если ученик один, нажмите «+ Ученик» и введите класс и "
    "ФИО. Файла нет — оставьте поле пустым: база создастся без учеников, а "
    "окно добавления откроется при первом запуске в этой школе."
)

#: Как из локальной версии сделать сетевую. Показывается только при
#: создании новой базы: у существующей путь уже прописан.
_NETWORK_HINT = (
    "Сетевая версия: перенесите папку base на сетевой диск и укажите "
    "полный путь к ней в файле set.txt рядом с start.exe. В локальной "
    "версии путь уже прописан. Пароль администратора по умолчанию — "
    f"{DEFAULT_ADMIN_PASSWORD}, его можно изменить ниже."
)

#: Куда класть пакет обновления программы. Показывается вместе с
#: инструкцией про сетевую версию: место обновления — внутри папки данных.
_UPDATE_HINT = (
    f"Обновление программы: новую сборку (start.exe и папку _internal) "
    f"положите в {DATA_DIRNAME}\\update\\program — при следующем запуске "
    f"программа обновится сама. Если папка данных называется fle, место "
    f"обновления то же: fle\\update\\program."
)

FIELD_QSS = f"""
    QLineEdit {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: 8px;
        padding: 7px 10px;
        min-height: 24px;
        font-size: 13px;
        color: {Theme.TEXT_PRIMARY};
        selection-background-color: {Theme.PRIMARY};
    }}
    /* Поля не должны «оживать» от простого наведения: подсветка только
       у поля с клавиатурным/кликовым фокусом. */
    QDialog QLineEdit:hover {{
        border: 1px solid {Theme.BORDER};
    }}
    QLineEdit:focus {{ border: 1px solid {Theme.PRIMARY}; }}
    QLineEdit:disabled {{
        background-color: {Theme.BG_CARD}; color: {Theme.TEXT_MUTED};
    }}
"""

CAPTION_QSS = (
    f"font-size: 11px; font-weight: 600; color: {Theme.TEXT_TERTIARY};"
    " background: transparent;"
)
HINT_QSS = f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
NOTE_QSS = (
    f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
    "background: transparent;"
)


class _WheelGuard(QObject):
    """Не даёт колесу мыши менять значение поля без фокуса."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Wheel and not watched.hasFocus():
            # Не меняем значение и не перехватываем прокрутку раздела.
            event.ignore()
        return False


def _calm_field(widget: QWidget) -> None:
    """Убирает реакцию поля на наведение и колесо мыши."""
    widget.setFocusPolicy(Qt.StrongFocus)
    guard = _WheelGuard(widget)
    widget.installEventFilter(guard)
    widget._wheel_guard = guard  # type: ignore[attr-defined]


class _NumberInput(QLineEdit):
    """Ручной ввод целого числа вместо ``QSpinBox`` со стрелками.

    Колесо мыши на такое поле не влияет: значение меняется только
    клавиатурой. Допустимый диапазон проверяется валидатором и при чтении.
    """

    valueChanged = Signal(int)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._minimum = int(minimum)
        self._maximum = int(maximum)
        self._last_value = int(value)
        self.setValidator(
            QIntValidator(self._minimum, self._maximum, self)
        )
        self.setAlignment(Qt.AlignLeft)
        self.setText(str(int(value)))
        self.textChanged.connect(self._on_text_changed)
        self.editingFinished.connect(self._normalize_text)

    def value(self) -> int:
        text = self.text().strip()
        if not text:
            return self._minimum
        try:
            number = int(text)
        except ValueError:
            return self._minimum
        return max(self._minimum, min(self._maximum, number))

    def setValue(self, value: int) -> None:
        number = max(self._minimum, min(self._maximum, int(value)))
        block = self.blockSignals(True)
        self.setText(str(number))
        self.blockSignals(block)
        self._last_value = number

    def setMaximum(self, maximum: int) -> None:
        self._maximum = max(self._minimum, int(maximum))
        self.setValidator(
            QIntValidator(self._minimum, self._maximum, self)
        )
        try:
            raw = int(self.text().strip())
        except ValueError:
            raw = self._minimum
        if raw > self._maximum:
            self.setValue(self._maximum)

    def setRange(self, minimum: int, maximum: int) -> None:
        self._minimum = int(minimum)
        self.setMaximum(maximum)

    def _on_text_changed(self, _text: str) -> None:
        value = self.value()
        if value != self._last_value:
            self._last_value = value
            self.valueChanged.emit(value)

    def _normalize_text(self) -> None:
        self.setValue(self.value())


def _school_folder_for(folder: str) -> str:
    """Папка школы для выбранного пути (``<школа>/base`` → ``<школа>``)."""
    value = normalize_folder(folder)
    if value and os.path.basename(value).lower() == DATA_DIRNAME:
        return os.path.dirname(value)
    return value


@dataclass(frozen=True)
class SetupConfig:
    folder: str
    existing: bool
    subject_name: str
    task_count: int
    duration_minutes: int
    grade_thresholds: dict[str, int]
    admin_password: str = ""
    copy_from: str = ""
    deploy_program: bool = False
    program_folder: str = ""
    school_folder: str = ""
    institution_name: str = ""
    students_file: str = ""
    #: Ученики, введённые вручную: {"klass", "lname", "fname", "och"}.
    manual_students: tuple[dict, ...] = ()


def _icon_label(name: str, color: str = Theme.PRIMARY, size: int = 16) -> QLabel:
    label = QLabel()
    label.setPixmap(qta.icon(name, color=color).pixmap(QSize(size, size)))
    label.setFixedSize(size, size)
    label.setStyleSheet("background: transparent;")
    return label


def _section_header(icon: str, title: str) -> QWidget:
    row = QWidget()
    row.setStyleSheet("background: transparent;")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(_icon_label(icon))
    label = QLabel(title)
    label.setStyleSheet(
        f"font-size: 13px; font-weight: 700; color: {Theme.TEXT_PRIMARY};"
        " background: transparent;"
    )
    layout.addWidget(label)
    layout.addStretch()
    return row


def _caption(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(CAPTION_QSS)
    return label


def _separator() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background-color: {Theme.BORDER}; border: none;")
    return line


class FirstRunWizard(QDialog):
    """Собирает папку школы, учреждение, учеников, предмет и пароль."""

    def __init__(
        self,
        initial_folder: str = "",
        parent: QWidget | None = None,
        *,
        defaults: SubjectProfile | None = None,
        source_folder: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Первичная настройка OfflineOGE")
        remove_window_close_button(self)
        self.setFixedWidth(700)
        page_background(self)
        self.setStyleSheet(
            self.styleSheet()
            + f"""
            QLabel {{ background: transparent; }}
            QPushButton#password-toggle {{
                background: transparent; border: none; padding: 0;
                font-size: 11px; font-weight: 600; color: {Theme.PRIMARY};
            }}
            QPushButton#password-toggle:hover {{ color: {Theme.PRIMARY_HOVER}; }}
            QPushButton#password-toggle:disabled {{ color: {Theme.TEXT_MUTED}; }}
            {FIELD_QSS}
            """
        )
        self._existing = False
        self._updating = False
        self._thresholds_custom = False
        self._copy_from = ""
        self._data_folder = ""
        self._school_folder = ""
        self._students_file_path = ""
        self._manual_students: list[dict] = []
        current_data = source_folder.strip() or read_set_txt()
        default_source = current_data if has_database(current_data) else ""
        self._default_source = default_source
        copy_available = bool(default_source) and (
            self._count_source_tasks(default_source) > 0
        )
        self._copy_available = copy_available
        self._program_available = program_source() is not None
        default_institution = ""
        if default_source:
            default_institution = (
                settings_repo.get_current_school(default_source)
                or settings_repo.get_setting(
                    default_source, "organization_name", ""
                )
                or ""
            )

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 14, 26, 12)
        root.setSpacing(10)

        root.addLayout(self._build_header())

        self.card = Card(margins=(22, 14, 22, 14), spacing=8)
        card = self.card.body

        card.addWidget(_section_header("fa5s.folder-open", "Папка школы"))
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        self.folder_edit = QLineEdit(_school_folder_for(initial_folder))
        self.folder_edit.setPlaceholderText("Например, D:\\Школа №5")
        browse_btn = make_button("Выбрать…", "secondary", "fa5s.folder-open")
        browse_btn.clicked.connect(self._browse)
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse_btn)
        card.addLayout(folder_row)

        folder_hint = QLabel(
            f"Внутри появится папка {DATA_DIRNAME}, рядом — "
            "start.exe, _internal и set.txt."
        )
        folder_hint.setWordWrap(True)
        folder_hint.setStyleSheet(HINT_QSS)
        card.addWidget(folder_hint)

        self.network_hint = QLabel(f"{_NETWORK_HINT}\n\n{_UPDATE_HINT}")
        self.network_hint.setWordWrap(True)
        self.network_hint.setStyleSheet(NOTE_QSS)
        card.addWidget(self.network_hint)
        card.addWidget(_separator())

        card.addWidget(
            _section_header(
                "fa5s.university", "Название образовательного учреждения"
            )
        )
        self.institution_edit = QLineEdit(default_institution)
        self.institution_edit.setPlaceholderText(
            "Например, МБОУ «Средняя школа №5»"
        )
        card.addWidget(self.institution_edit)
        institution_hint = QLabel(
            "Попадёт в настройки, список учеников и документы."
        )
        institution_hint.setWordWrap(True)
        institution_hint.setStyleSheet(HINT_QSS)
        card.addWidget(institution_hint)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.users", "Список учеников"))
        students_row = QHBoxLayout()
        students_row.setSpacing(10)
        self.students_edit = QLineEdit()
        self.students_edit.setPlaceholderText(
            "Например, D:\\Школа №5\\ученики.xlsx"
        )
        self.students_browse = make_button(
            "Выбрать…", "secondary", "fa5s.file-import"
        )
        self.students_browse.clicked.connect(self._browse_students)
        self.students_manual = make_button(
            "+ Ученик", "secondary", "fa5s.user-plus"
        )
        self.students_manual.setToolTip(
            "Ввести ученика вручную: класс и ФИО, без файла со списком"
        )
        self.students_manual.clicked.connect(self._add_manual_student)
        students_row.addWidget(self.students_edit, 1)
        students_row.addWidget(self.students_browse)
        students_row.addWidget(self.students_manual)
        card.addLayout(students_row)

        self.students_hint = QLabel("")
        self.students_hint.setWordWrap(True)
        self.students_hint.setStyleSheet(HINT_QSS)
        self._set_students_hint(
            _DEFAULT_STUDENTS_HINT,
            Theme.TEXT_TERTIARY,
        )
        card.addWidget(self.students_hint)

        help_row = QHBoxLayout()
        help_row.setSpacing(10)
        self.students_help = make_button(
            "Формат файла: класс, фамилия, имя, отчество",
            "ghost",
            "fa5s.question-circle",
        )
        self.students_help.setToolTip(
            "Подробная инструкция: колонки, заголовки, разделитель в txt"
        )
        self.students_help.clicked.connect(self._show_students_help)
        help_row.addWidget(self.students_help)
        help_row.addStretch()
        card.addLayout(help_row)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.lock", "Пароль администратора"))
        password_grid = QGridLayout()
        password_grid.setHorizontalSpacing(14)
        password_grid.setVerticalSpacing(6)
        password_grid.addWidget(_caption("ПАРОЛЬ"), 0, 0)
        password_grid.addWidget(_caption("ПОВТОРИТЕ ПАРОЛЬ"), 0, 1)
        self.password_edit = QLineEdit(DEFAULT_ADMIN_PASSWORD)
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_confirm = QLineEdit(DEFAULT_ADMIN_PASSWORD)
        self.password_confirm.setEchoMode(QLineEdit.Password)
        password_grid.addWidget(self.password_edit, 1, 0)
        password_grid.addWidget(self.password_confirm, 1, 1)
        password_grid.setColumnStretch(0, 1)
        password_grid.setColumnStretch(1, 1)
        card.addLayout(password_grid)

        password_bottom = QHBoxLayout()
        password_bottom.setSpacing(10)
        self.show_password = QPushButton("Показать пароль")
        self.show_password.setObjectName("password-toggle")
        self.show_password.setCheckable(True)
        self.show_password.setCursor(Qt.PointingHandCursor)
        self.show_password.toggled.connect(self._toggle_password)
        password_bottom.addWidget(self.show_password)
        password_bottom.addStretch()
        card.addLayout(password_bottom)

        self.password_hint = QLabel(
            f"Не менее {settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов. "
            f"По умолчанию — {DEFAULT_ADMIN_PASSWORD}, можно изменить."
        )
        self.password_hint.setWordWrap(True)
        self.password_hint.setStyleSheet(NOTE_QSS)
        card.addWidget(self.password_hint)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        card.addWidget(self.summary)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        cancel_btn = make_button("Отмена", "secondary", "fa5s.times")
        cancel_btn.clicked.connect(self.reject)
        self.create_btn = make_button(
            "Создать базу", "primary", "fa5s.check", height=Theme.CONTROL_HEIGHT_LG
        )
        self.create_btn.clicked.connect(self._on_accept)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(self.create_btn)
        card.addLayout(buttons)

        self.advanced_toggle = make_button(
            "Дополнительные параметры (необязательно)",
            "ghost",
            "fa5s.chevron-down",
        )
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setCursor(Qt.PointingHandCursor)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        card.addWidget(self.advanced_toggle, 0, Qt.AlignLeft)

        self.advanced = self._build_advanced(defaults)
        self.advanced.setVisible(False)
        card.addWidget(self.advanced)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        scroll.setWidget(self.card)
        self._scroll = scroll
        root.addWidget(scroll)

        self.task_count_edit.valueChanged.connect(self._on_task_count_changed)
        self.folder_edit.textChanged.connect(self._update_folder_state)
        self.students_edit.textChanged.connect(self._on_students_text_changed)
        self.students_edit.editingFinished.connect(self._refresh_students_hint)
        for widget in (
            self.folder_edit,
            self.students_edit,
            self.institution_edit,
            self.subject_edit,
            self.task_count_edit,
            self.duration_edit,
            self.password_edit,
            self.password_confirm,
            *self.grade_edits.values(),
        ):
            _calm_field(widget)
        self._apply_initial_thresholds(defaults)
        self._update_folder_state()
        self._fit_scroll_height()

    # ------------------------------------------------------------------ style
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(14)

        badge = QLabel()
        badge.setFixedSize(48, 48)
        badge.setAlignment(Qt.AlignCenter)
        badge.setPixmap(qta.icon("fa5s.sliders-h", color="white").pixmap(QSize(24, 24)))
        badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY}; border-radius: 14px;"
        )
        header.addWidget(badge)

        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Настройка OfflineOGE")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: 700;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        subtitle = QLabel(
            "Папка, учреждение, ученики и пароль — остальное создастся само."
        )
        subtitle.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch()
        return header

    def _set_summary(self, text: str, background: str, border: str, color: str) -> None:
        self.summary.setText(text)
        self.summary.setStyleSheet(
            f"font-size: 11px; color: {color}; background-color: {background};"
            f" border: 1px solid {border}; border-radius: 8px; padding: 8px 12px;"
        )

    def _build_advanced(self, defaults: SubjectProfile | None) -> QWidget:
        """Необязательные параметры: предмет, число заданий, пороги оценок."""
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        layout.addWidget(
            _section_header("fa5s.graduation-cap", "Предмет и вариант")
        )
        subject_grid = QGridLayout()
        subject_grid.setHorizontalSpacing(14)
        subject_grid.setVerticalSpacing(6)
        subject_grid.addWidget(_caption("НАЗВАНИЕ ПРЕДМЕТА"), 0, 0, 1, 2)
        self.subject_edit = QLineEdit(
            (defaults.name if defaults is not None else "") or "Информатике"
        )
        subject_grid.addWidget(self.subject_edit, 1, 0, 1, 2)
        subject_grid.addWidget(_caption("ЗАДАНИЙ В ВАРИАНТЕ"), 2, 0)
        subject_grid.addWidget(_caption("ДЛИТЕЛЬНОСТЬ (МИН)"), 2, 1)
        self.task_count_edit = _NumberInput(
            4, 100, defaults.task_count if defaults is not None else 10
        )
        self.duration_edit = _NumberInput(
            15, 600, defaults.duration_minutes if defaults is not None else 150
        )
        subject_grid.addWidget(self.task_count_edit, 3, 0)
        subject_grid.addWidget(self.duration_edit, 3, 1)
        subject_grid.setColumnStretch(0, 1)
        subject_grid.setColumnStretch(1, 1)
        layout.addLayout(subject_grid)
        layout.addWidget(_separator())

        layout.addWidget(_section_header("fa5s.star", "Пороги оценок"))
        grades_row = QHBoxLayout()
        grades_row.setSpacing(12)
        self.grade_edits: dict[int, _NumberInput] = {}
        for grade in (2, 3, 4, 5):
            grade_box = QVBoxLayout()
            grade_box.setSpacing(6)
            grade_box.addWidget(_caption(f"ОЦЕНКА {grade}"))
            edit = _NumberInput(0, 100, 0)
            edit.setToolTip(
                "Минимальный балл для оценки. Число вводится с клавиатуры."
            )
            edit.valueChanged.connect(self._mark_custom)
            self.grade_edits[grade] = edit
            grade_box.addWidget(edit)
            grades_row.addLayout(grade_box)
        layout.addLayout(grades_row)
        grade_hint = QLabel(
            "Пороги: 2 < 3 < 4 < 5. Значения подставлены из текущей базы; "
            "их можно изменить здесь или позже в админ-панели."
        )
        grade_hint.setWordWrap(True)
        grade_hint.setStyleSheet(HINT_QSS)
        layout.addWidget(grade_hint)
        reset_grades = make_button(
            "Сбросить по числу заданий", "ghost", "fa5s.undo"
        )
        reset_grades.clicked.connect(self._reset_thresholds)
        layout.addWidget(reset_grades, 0, Qt.AlignLeft)
        return box

    def _toggle_advanced(self, expanded: bool) -> None:
        self.advanced.setVisible(expanded)
        self.advanced_toggle.setText(
            "Скрыть дополнительные параметры"
            if expanded
            else "Дополнительные параметры (необязательно)"
        )
        self.advanced_toggle.setIcon(
            qta.icon(
                "fa5s.chevron-up" if expanded else "fa5s.chevron-down",
                color=Theme.TEXT_SECONDARY,
            )
        )
        self._fit_scroll_height()

    def _fit_scroll_height(self) -> None:
        screen = self.screen()
        available = screen.availableGeometry().height() if screen else 900
        maximum = min(930, max(420, available - 160))
        content = self.card.sizeHint().height() + 8
        self._scroll.setFixedHeight(min(maximum, max(360, content)))

    # ------------------------------------------------------------------ logic
    def _browse(self) -> None:
        start = self.folder_edit.text().strip() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Папка школы", start)
        if folder:
            self.folder_edit.setText(os.path.normpath(folder))

    def _browse_students(self) -> None:
        current = self.students_edit.text().strip()
        start = (
            os.path.dirname(current)
            if current
            else (self.folder_edit.text().strip() or os.path.expanduser("~"))
        )
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Файл со списком учеников",
            start,
            "Все поддерживаемые форматы (*.xlsx *.csv *.txt *.tsv);;"
            "Книги Excel (*.xlsx);;Файлы CSV (*.csv);;"
            "Текстовые файлы (*.txt *.tsv);;Все файлы (*.*)",
        )
        if path:
            self.students_edit.setText(os.path.normpath(path))
            self._refresh_students_hint()

    def _students_file(self) -> str:
        path = self.students_edit.text().strip().strip('"')
        if not path:
            return ""
        return os.path.abspath(os.path.expanduser(path))

    def _known_classes(self) -> list[str]:
        """Классы из исходной базы — подсказка для поля «Класс»."""
        source = self._default_source
        if not source or not has_database(source):
            return []
        try:
            from app.core.data_manager import read_students_from_db

            database = os.path.join(source, "database.db")
            return sorted(
                {
                    str(student.get("klass", "")).strip()
                    for student in read_students_from_db(database)
                    if str(student.get("klass", "")).strip()
                }
            )
        except Exception:
            return []

    def _show_students_help(self) -> None:
        """Подробная инструкция по формату файла со списком учеников."""
        from app.ui_qt.students_help import show_students_help

        show_students_help(self)

    def _add_manual_student(self) -> None:
        """Вводит ученика вручную, без файла со списком."""
        from PySide6.QtWidgets import QApplication

        from app.ui_qt.admin.students import QuickStudentsDialog

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            classes = self._known_classes()
        finally:
            QApplication.restoreOverrideCursor()

        dialog = QuickStudentsDialog(
            self,
            classes=classes,
            records=self._manual_students,
            title="Ученики для новой базы",
        )
        if dialog.exec() != QDialog.Accepted:
            return
        self._manual_students = list(dialog.records)
        self._refresh_students_hint()

    def _manual_students_note(self) -> str:
        records = getattr(self, "_manual_students", [])
        if not records or getattr(self, "_existing", False):
            # Для существующей базы ученики уже внутри: введённые вручную
            # в новую базу не попадут и в подсказке только мешают.
            return ""
        names = ", ".join(
            f"{record['lname']} {record['fname']} ({record['klass']})"
            for record in records[:6]
        )
        if len(records) > 6:
            names += f" и ещё {len(records) - 6}"
        return f"Введено вручную: {len(records)} — {names}."

    def _set_students_hint(self, text: str, color: str) -> None:
        note = self._manual_students_note()
        if note:
            text = f"{text}\n{note}" if text else note
        self.students_hint.setText(text)
        self.students_hint.setStyleSheet(
            f"font-size: 11px; color: {color}; background: transparent;"
        )
        if hasattr(self, "_scroll"):
            self._fit_scroll_height()

    def _on_students_text_changed(self, text: str) -> None:
        # Файл разбирается только по завершении ввода или через «Выбрать…»:
        # иначе Excel перечитывался бы на каждую букву пути.
        if not text.strip():
            self._set_students_hint(_DEFAULT_STUDENTS_HINT, Theme.TEXT_TERTIARY)

    def _inspect_students(self, path: str) -> tuple[int, int, str]:
        """Возвращает ``(сколько учеников импортируется, сколько пропустится,
        текст ошибки)``. Базы ещё нет, поэтому проверяются только сами строки.
        """
        from app.editors.student_import import parse_file, validate_students

        result = parse_file(path)
        if not result.students:
            detail = result.parse_errors[0] if result.parse_errors else "файл пуст"
            return 0, 0, detail
        validate_students(result.students, "")
        valid = len(result.valid)
        skipped = len(result.students) - valid
        if not valid:
            example = next(
                (student.error_msg for student in result.errors if student.error_msg),
                "",
            )
            message = "нет корректных учеников: нужны класс, фамилия, имя и отчество"
            if example:
                message += f" ({example})"
            return 0, skipped, message
        return valid, skipped, ""

    def _refresh_students_hint(self) -> None:
        path = self._students_file()
        if not path:
            self._set_students_hint(_DEFAULT_STUDENTS_HINT, Theme.TEXT_TERTIARY)
            return
        if not os.path.isfile(path):
            self._set_students_hint(
                "Файл не найден — проверьте путь.", Theme.DANGER
            )
            return

        from PySide6.QtWidgets import QApplication

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            valid, skipped, error = self._inspect_students(path)
        finally:
            QApplication.restoreOverrideCursor()

        if error:
            self._set_students_hint(
                f"Не удалось прочитать список: {error}. "
                "Проверьте формат — кнопка «Формат файла» ниже.",
                Theme.DANGER,
            )
            return
        text = f"Найдено учеников: {valid}."
        if skipped:
            text += f" Пропущено строк с ошибками: {skipped}."
        self._set_students_hint(text, Theme.SUCCESS_DARK)

    @staticmethod
    def _count_source_tasks(source: str) -> int:
        if not source or not has_database(source):
            return 0
        database = os.path.join(source, "database.db")
        try:
            conn = sqlite3.connect(sqlite_uri(database), uri=True, timeout=10)
            try:
                return int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
            finally:
                conn.close()
        except sqlite3.Error as exc:
            print(f"[first_run] не удалось прочитать задания источника: {exc}")
            return 0

    def _toggle_password(self, shown: bool) -> None:
        mode = QLineEdit.Normal if shown else QLineEdit.Password
        self.password_edit.setEchoMode(mode)
        self.password_confirm.setEchoMode(mode)
        self.show_password.setText("Скрыть пароль" if shown else "Показать пароль")

    def _mark_custom(self) -> None:
        if not self._updating:
            self._thresholds_custom = True

    def _apply_thresholds(
        self, task_count: int, values: dict[str, int]
    ) -> None:
        self._updating = True
        for grade, edit in self.grade_edits.items():
            edit.setMaximum(task_count)
            edit.setValue(int(values.get(f"grade_{grade}_min", 0)))
        self._updating = False

    def _apply_default_thresholds(self, task_count: int) -> None:
        self._apply_thresholds(task_count, default_grade_thresholds(task_count))
        self._thresholds_custom = False

    def _apply_initial_thresholds(self, defaults: SubjectProfile | None) -> None:
        """Подставляет пороги из текущей базы, если они корректны."""
        task_count = self.task_count_edit.value()
        fallback = default_grade_thresholds(task_count)
        values = fallback
        if defaults is not None:
            try:
                candidate = {
                    key: int(defaults.grade_thresholds.get(key, fallback[key]))
                    for key in fallback
                }
            except (AttributeError, TypeError, ValueError):
                candidate = fallback
            g2 = candidate["grade_2_min"]
            g3 = candidate["grade_3_min"]
            g4 = candidate["grade_4_min"]
            g5 = candidate["grade_5_min"]
            if g2 < g3 < g4 < g5 <= task_count:
                values = candidate
        self._apply_thresholds(task_count, values)
        self._thresholds_custom = values != fallback

    def _reset_thresholds(self) -> None:
        self._apply_default_thresholds(self.task_count_edit.value())

    def _on_task_count_changed(self, value: int) -> None:
        if self._thresholds_custom:
            for edit in self.grade_edits.values():
                edit.setMaximum(value)
        else:
            self._apply_default_thresholds(value)
        self._update_summary()

    def _update_folder_state(self) -> None:
        school = normalize_folder(self.folder_edit.text())
        # Старые базы могли лежать прямо в выбранной папке, без base.
        legacy = bool(school) and has_database(school)
        target = school if legacy else (school_data_folder(school) if school else "")
        existing = bool(target) and has_database(target)
        was_existing = self._existing
        self._existing = existing
        self._school_folder = school
        self._data_folder = target

        fields = [
            self.institution_edit,
            self.students_edit,
            self.students_browse,
            self.students_manual,
            self.subject_edit,
            self.task_count_edit,
            self.duration_edit,
            self.password_edit,
            self.password_confirm,
            self.show_password,
            *self.grade_edits.values(),
        ]
        for widget in fields:
            widget.setEnabled(not existing)

        if existing:
            self.show_password.blockSignals(True)
            self.show_password.setChecked(False)
            self.show_password.blockSignals(False)
            self._toggle_password(False)
            self.password_edit.clear()
            self.password_confirm.clear()
            self.password_edit.setPlaceholderText("Пароль уже хранится в базе")
            self.password_confirm.setPlaceholderText("Пароль уже хранится в базе")
            self.password_hint.setText(
                "Пароль существующей базы не меняется при подключении. "
                "Его можно сменить в админ-панели."
            )
            self._set_students_hint(
                "Существующая база: ученики уже внутри, файл не требуется.",
                Theme.TEXT_MUTED,
            )
            existing_institution = (
                settings_repo.get_current_school(target)
                or settings_repo.get_setting(target, "organization_name", "")
            )
            if existing_institution:
                self.institution_edit.setText(existing_institution)
            self.create_btn.setText("Подключить базу")
        else:
            if not self.password_edit.text() and not self.password_confirm.text():
                self.password_edit.setText(DEFAULT_ADMIN_PASSWORD)
                self.password_confirm.setText(DEFAULT_ADMIN_PASSWORD)
            self.password_edit.setPlaceholderText(
                f"Не менее {settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов"
            )
            self.password_confirm.setPlaceholderText("Ещё раз")
            self.password_hint.setText(
                f"Не менее {settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов. "
                f"По умолчанию — {DEFAULT_ADMIN_PASSWORD}, можно изменить."
            )
            if was_existing:
                self._refresh_students_hint()
            self.create_btn.setText("Создать базу")

        # Инструкция про сетевую версию нужна только при создании новой базы:
        # у существующей set.txt уже настроен.
        self.network_hint.setVisible(not existing)

        self._update_summary()

    def _update_summary(self) -> None:
        school = normalize_folder(self.folder_edit.text())
        if not school:
            self._set_summary(
                "Укажите папку школы, чтобы продолжить.",
                tint(Theme.WARNING, 0.12),
                tint(Theme.WARNING, 0.40),
                "#9A3412",
            )
            return

        legacy = has_database(school)
        target = school if legacy else school_data_folder(school)

        if has_database(target):
            self._set_summary(
                "Найдена существующая database.db. Настройки предмета, пороги "
                "оценок и пароль будут взяты из существующей базы.",
                tint(Theme.SUCCESS, 0.12),
                tint(Theme.SUCCESS, 0.35),
                Theme.SUCCESS_DARK,
            )
            return

        copy_note = ""
        if self._copy_available:
            copy_note = (
                " Задания, уровни и микронавыки скопируются из текущей базы."
            )
        if not self._program_available:
            program_note = " Программа не найдена: будут созданы только данные."
        elif same_path(school, app_base_dir()):
            program_note = " Программа уже лежит в этой папке."
        else:
            program_note = (
                f" Рядом с {DATA_DIRNAME} появятся start.exe, _internal "
                "и set.txt."
            )
        text = (
            f"База будет создана в «{os.path.join(school, DATA_DIRNAME)}»."
            + copy_note
            + program_note
        )
        self._set_summary(
            text,
            tint(Theme.PRIMARY, 0.08),
            tint(Theme.PRIMARY, 0.30),
            "#1E40AF",
        )

    def _deploy_planned(self, school: str) -> bool:
        """Нужно ли копировать программу в папку школы.

        Если программа уже запущена из этой папки, копировать её некуда
        и незачем: ``start.exe`` и ``_internal`` уже на месте.
        """
        if self._existing or not self._program_available or not school:
            return False
        return not same_path(school, app_base_dir())

    def _on_accept(self) -> None:
        school_text = self.folder_edit.text().strip()
        if not school_text:
            QMessageBox.warning(self, "Папка школы", "Выберите папку школы.")
            return
        school = normalize_folder(school_text)
        legacy = has_database(school)
        data = school if legacy else school_data_folder(school)
        try:
            data = validate_data_folder(data)
        except ValueError as exc:
            QMessageBox.warning(self, "Папка школы", str(exc))
            return
        self._school_folder = school
        self._data_folder = data

        if has_database(data):
            reply = QMessageBox.question(
                self,
                "Существующая база",
                f"В папке уже есть database.db:\n{data}\n\n"
                "Подключиться к ней без пересоздания?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
            self._existing = True
            self.folder_edit.setText(school)
            self.accept()
            return

        institution = self.institution_edit.text().strip()
        if not institution:
            QMessageBox.warning(
                self,
                "Образовательное учреждение",
                "Укажите название образовательного учреждения.",
            )
            self.institution_edit.setFocus()
            return

        students_file = self._students_file()
        if not students_file and not self._manual_students:
            # Школа может не отдать персональные данные файлом — это нормально:
            # база создаётся пустой, а окно добавления учеников откроется при
            # первом запуске программы в этой школе.
            reply = QMessageBox.question(
                self,
                "Список учеников",
                "Список учеников не указан — база будет создана без учеников.\n\n"
                "При первом запуске программы в этой школе сразу откроется "
                "окно, где можно добавить учеников вручную или импортировать "
                "список из файла.\n\n"
                "Создать базу без учеников?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reply != QMessageBox.Yes:
                self.students_edit.setFocus()
                return
        if students_file:
            if not os.path.isfile(students_file):
                QMessageBox.warning(
                    self,
                    "Список учеников",
                    f"Файл не найден:\n{students_file}",
                )
                self.students_edit.setFocus()
                return
            _valid, _skipped, students_error = self._inspect_students(students_file)
            if students_error:
                QMessageBox.warning(
                    self,
                    "Список учеников",
                    f"Не удалось прочитать список учеников:\n{students_error}",
                )
                return
        self._students_file_path = students_file

        if not os.path.isdir(school):
            reply = QMessageBox.question(
                self,
                "Создать папку",
                f"Папка не существует:\n{school}\n\nСоздать её?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        # Программа кладётся рядом с base — отдельный путь не спрашиваем.
        if self._deploy_planned(school):
            try:
                validate_program_folder(school, data)
            except ValueError as exc:
                QMessageBox.warning(self, "Программа", str(exc))
                return

        subject_name = self.subject_edit.text().strip()
        if not subject_name:
            QMessageBox.warning(self, "Предмет", "Укажите название предмета.")
            return

        copy_from = ""
        if self._copy_available:
            source = normalize_folder(self._default_source)
            if (
                has_database(source)
                and os.path.normcase(source) != os.path.normcase(data)
                and self._count_source_tasks(source) > 0
            ):
                copy_from = source
        self._copy_from = copy_from

        grades = {grade: edit.value() for grade, edit in self.grade_edits.items()}
        if not (grades[2] < grades[3] < grades[4] < grades[5]):
            QMessageBox.warning(
                self,
                "Пороги оценок",
                "Пороги должны строго возрастать: 2 < 3 < 4 < 5.",
            )
            return
        task_count = self.task_count_edit.value()
        if grades[5] > task_count:
            QMessageBox.warning(
                self,
                "Пороги оценок",
                f"Порог для оценки 5 не может превышать число заданий ({task_count}).",
            )
            return

        password = self.password_edit.text().strip()
        if len(password) < settings_repo.MIN_ADMIN_PASSWORD_LENGTH:
            QMessageBox.warning(
                self,
                "Пароль администратора",
                "Пароль должен содержать не менее "
                f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов.",
            )
            self.password_edit.setFocus()
            return
        if password != self.password_confirm.text().strip():
            QMessageBox.warning(
                self,
                "Пароль администратора",
                "Пароль и его подтверждение не совпадают.",
            )
            self.password_confirm.setFocus()
            return

        self._existing = False
        self.folder_edit.setText(school)
        self.accept()

    def config(self) -> SetupConfig:
        school = normalize_folder(
            self._school_folder or _school_folder_for(self.folder_edit.text())
        )
        data = normalize_folder(self._data_folder)
        if not data:
            data = school if has_database(school) else school_data_folder(school)
        deploy = self._deploy_planned(school)
        return SetupConfig(
            folder=data,
            existing=self._existing,
            subject_name=self.subject_edit.text().strip() or "Информатике",
            task_count=self.task_count_edit.value(),
            duration_minutes=self.duration_edit.value(),
            grade_thresholds={
                f"grade_{grade}_min": edit.value()
                for grade, edit in self.grade_edits.items()
            },
            admin_password="" if self._existing else self.password_edit.text().strip(),
            copy_from="" if self._existing else self._copy_from,
            deploy_program=deploy,
            program_folder=school if deploy else "",
            school_folder=school,
            institution_name=self.institution_edit.text().strip(),
            students_file=(
                "" if self._existing
                else (self._students_file_path or self._students_file())
            ),
            manual_students=(
                () if self._existing
                else tuple(dict(record) for record in self._manual_students)
            ),
        )


def _import_students_into(folder: str, file_path: str, school_name: str) -> int:
    """Импортирует учеников из файла в только что созданную базу."""
    from app.editors.student_import import (
        bulk_insert,
        parse_file,
        validate_students,
    )

    database = os.path.join(folder, "database.db")
    result = parse_file(file_path)
    if not result.students:
        detail = result.parse_errors[0] if result.parse_errors else "файл пуст"
        raise ValueError(f"Не удалось прочитать список учеников: {detail}")
    validate_students(result.students, database)
    students = result.valid
    if not students:
        example = next(
            (student.error_msg for student in result.errors if student.error_msg),
            "",
        )
        raise ValueError(
            "В списке нет корректных учеников: нужны класс, фамилия, имя "
            "и отчество."
            + (f" Пример: {example}" if example else "")
        )
    year = settings_repo.get_current_academic_year(folder)
    school = school_name.strip() or settings_repo.get_current_school(folder)
    if school:
        # Название учреждения из мастера важнее колонки «Школа» в файле:
        # одна школа не должна получать разные названия из старых списков.
        for student in students:
            student.school = school
    return bulk_insert(
        database,
        students,
        academic_year=year,
        school=school,
    )


def _insert_manual_students(
    folder: str, records: Iterable[dict], school_name: str
) -> int:
    """Записывает учеников, введённых вручную, в только что созданную базу."""
    from app.editors.student_import import (
        ImportStudent,
        bulk_insert,
        validate_students,
    )

    database = os.path.join(folder, "database.db")
    year = settings_repo.get_current_academic_year(folder)
    school = school_name.strip() or settings_repo.get_current_school(folder)
    students = [
        ImportStudent(
            klass=str(record.get("klass", "")).strip(),
            lname=str(record.get("lname", "")).strip(),
            fname=str(record.get("fname", "")).strip(),
            och=str(record.get("och", "")).strip(),
            academic_year=year,
            school=school,
        )
        for record in records
    ]
    validate_students(students, database)
    valid = [student for student in students if student.status == "ok"]
    if not valid:
        return 0
    return bulk_insert(
        database,
        valid,
        academic_year=year,
        school=school,
    )


def apply_setup_config(
    config: SetupConfig,
    *,
    progress=None,
    stage=None,
    write_current_pointer: bool = True,
) -> int:
    """Создаёт/подключает папку по настройкам мастера и пишет ``set.txt``.

    Раскладка школы: ``<школа>/base`` — база и задания, а рядом с ``base``
    лежат ``start.exe``, ``_internal`` и ``set.txt``. ``set.txt`` указывает
    на папку ``base``; база и задания в папку программы не попадают.

    ``write_current_pointer=False`` нужен при создании новой школы: тогда
    текущая установка продолжает смотреть в свою папку данных, а ``set.txt``
    создаётся только в новой папке школы.

    Возвращает число добавленных учеников (0 при подключении готовой базы
    или если учеников не вводили). Название учреждения записывается в
    ``current_school`` и ``organization_name``, а ученики получают его в
    поле ``school``. Учеников можно взять из файла (``students_file``) и
    ввести вручную (``manual_students``) — оба списка попадают в базу.

    ``stage(text)`` сообщает, что происходит сейчас: мастер показывает эти
    строки в окне «Создание базы». На сетевом диске подготовка идёт минутами,
    и без таких сообщений окно выглядит зависшим.
    """

    def report(text: str) -> None:
        if stage is not None:
            stage(text)

    report("Проверяем папку школы…")
    folder = validate_data_folder(config.folder)
    imported = 0
    if config.existing:
        report("Открываем существующую базу…")
        open_existing_workspace(folder)
    else:
        profile = SubjectProfile(
            name=config.subject_name,
            task_count=config.task_count,
            max_score=1,
            answer_type="short",
            grade_thresholds=config.grade_thresholds,
            duration_minutes=config.duration_minutes,
            layout="tasks",
        )
        report("Создаём базу, таблицы и папки заданий…")
        create_subject_workspace(
            folder,
            profile,
            admin_password=config.admin_password,
            copy_from=config.copy_from,
            stage=report,
        )
        institution = config.institution_name.strip()
        if institution:
            # Название учреждения сразу попадает и в «Школу», и в
            # «Организацию», чтобы его не пришлось вводить повторно.
            report("Записываем название учреждения…")
            settings_repo.set_settings(
                folder,
                {
                    "current_school": institution,
                    "organization_name": institution,
                },
            )
        if config.students_file or config.manual_students:
            school_name = institution or (
                os.path.basename(os.path.normpath(config.school_folder))
                if config.school_folder
                else os.path.basename(os.path.dirname(folder))
            )
            if config.students_file:
                report("Импортируем учеников из файла…")
                imported += _import_students_into(
                    folder, config.students_file, school_name
                )
            if config.manual_students:
                report("Добавляем учеников, введённых вручную…")
                imported += _insert_manual_students(
                    folder, config.manual_students, school_name
                )
        if not imported:
            # База создана без учеников — это нормальный вариант, когда школа
            # не отдаёт список файлом. Отметка в настройках базы заставит
            # главное окно открыть добавление учеников при первом запуске.
            report("База создана без учеников.")
            students_onboarding.mark_pending(folder)
        else:
            report(f"Ученики добавлены: {imported}.")
        if config.deploy_program:
            program_folder = validate_program_folder(
                config.program_folder, folder
            )
            report("Копируем программу в папку школы…")
            deploy_program(
                program_folder,
                data_folder=folder,
                progress=progress,
            )
    if write_current_pointer:
        report("Записываем путь к базе в set.txt…")
        write_set_txt(folder)
    return imported


def apply_setup_config_with_progress(
    config: SetupConfig,
    parent: QWidget | None = None,
    *,
    write_current_pointer: bool = True,
) -> int:
    """То же, что :func:`apply_setup_config`, но с окном «Создание базы».

    Окно нужно не только ради копирования программы: сама база на сетевом
    диске создаётся минутами, а мастер в это время не перерисовывается и
    Windows подписывает его «не отвечает». Поэтому создание новой базы
    выполняется в фоновом потоке, а окно показывает шаги подготовки.
    """
    if config.existing:
        return apply_setup_config(
            config, write_current_pointer=write_current_pointer
        )

    from app.ui_qt.setup_progress import run_setup_with_progress

    return run_setup_with_progress(
        config,
        parent,
        write_current_pointer=write_current_pointer,
        action=apply_setup_config,
    )


def _is_lock_error(exc: Exception) -> bool:
    """Похоже ли исключение на временную блокировку SQLite."""
    text = str(exc).lower()
    return (
        "database is locked" in text
        or "database table is locked" in text
        or "заблокирован" in text
    )


def ensure_first_run() -> bool:
    """Показывает мастер, если базы ещё нет. ``False`` — пользователь отменил."""
    folder = read_set_txt()
    if has_database(folder):
        # Короткая блокировка соседней копией — не повод показывать
        # тревожное окно. Даём базе освободиться и повторяем попытку.
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                open_existing_workspace(folder)
                last_error = None
                break
            except DbBusy as exc:
                # База занята не «на секунду»: её держит зависшая копия.
                # Повторять бессмысленно, а модальное окно не даст войти
                # в программу и открыть диагностику.
                last_error = exc
                break
            except Exception as exc:
                last_error = exc
                if not _is_lock_error(exc) or attempt == 2:
                    break
                print(f"[first_run] база занята, повтор {attempt + 2}/3")
                time.sleep(1.5)
        if last_error is not None:
            print(f"[first_run] {last_error}")
            if isinstance(last_error, DbBusy) or _is_lock_error(last_error):
                # Главное окно покажет полосу «база занята» и кнопку
                # «Диагностика» — это полезнее модального предупреждения.
                return True
            # Молча продолжать нельзя: учитель должен понимать, почему
            # пропали данные или часть разделов.
            QMessageBox.warning(
                None,
                "Проблема с папкой данных",
                f"Не удалось подготовить базу:\n{folder}\n\n{last_error}\n\n"
                "Программа продолжит работу, но часть данных может быть "
                "недоступна.",
            )
        return True

    dialog = FirstRunWizard(initial_folder=folder)
    if dialog.exec() != QDialog.Accepted:
        return False

    config = dialog.config()
    try:
        imported = apply_setup_config_with_progress(
            config,
            dialog,
            write_current_pointer=not config.deploy_program,
        )
    except Exception as exc:
        QMessageBox.critical(
            dialog,
            "Ошибка настройки",
            f"Не удалось подготовить папку данных:\n{exc}",
        )
        return False
    if config.deploy_program:
        QMessageBox.information(
            dialog,
            "Программа скопирована",
            "Программа и set.txt находятся в папке:\n"
            f"{config.program_folder}\n\n"
            f"База создана в подпапке {DATA_DIRNAME}.\n"
            + (
                f"Ученики импортированы: {imported}.\n"
                if config.students_file
                else ""
            )
            + "Запустите start.exe из этой папки. Текущая папка не изменена.",
        )
        return False
    return True
