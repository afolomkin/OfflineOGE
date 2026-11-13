"""Мастер первого запуска: выбор папки предмета и базовые настройки."""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass

import qtawesome as qta

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core import settings_repo
from app.core.app_paths import (
    data_folder_conflict,
    has_database,
    normalize_folder,
    read_set_txt,
    validate_data_folder,
    write_set_txt,
)
from app.core.program_deploy import (
    deploy_program,
    program_source,
    validate_program_folder,
)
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


FIELD_QSS = f"""
    QLineEdit, QSpinBox {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER};
        border-radius: 8px;
        padding: 7px 10px;
        min-height: 24px;
        font-size: 13px;
        color: {Theme.TEXT_PRIMARY};
        selection-background-color: {Theme.PRIMARY};
    }}
    QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {Theme.PRIMARY}; }}
    QLineEdit:disabled, QSpinBox:disabled {{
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
    """Собирает папку данных, предмет, пороги оценок и пароль администратора."""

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
        current_data = source_folder.strip() or read_set_txt()
        default_source = current_data if has_database(current_data) else ""
        copy_available = bool(default_source) and (
            self._count_source_tasks(default_source) > 0
        )
        self._program_available = program_source() is not None

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 14, 26, 12)
        root.setSpacing(10)

        root.addLayout(self._build_header())

        self.card = Card(margins=(22, 14, 22, 14), spacing=8)
        card = self.card.body

        card.addWidget(_section_header("fa5s.folder-open", "Папка данных"))
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        self.folder_edit = QLineEdit(initial_folder or "")
        self.folder_edit.setPlaceholderText("Путь к папке предмета")
        browse_btn = make_button("Выбрать…", "secondary", "fa5s.folder-open")
        browse_btn.clicked.connect(self._browse)
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse_btn)
        card.addLayout(folder_row)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.graduation-cap", "Предмет и вариант"))
        subject_grid = QGridLayout()
        subject_grid.setHorizontalSpacing(14)
        subject_grid.setVerticalSpacing(6)
        subject_grid.addWidget(_caption("НАЗВАНИЕ ПРЕДМЕТА"), 0, 0, 1, 2)
        self.subject_edit = QLineEdit(
            (defaults.name if defaults is not None else "") or "Информатике"
        )
        subject_grid.addWidget(self.subject_edit, 1, 0, 1, 2)
        subject_grid.addWidget(_caption("ЗАДАНИЙ В ВАРИАНТЕ"), 2, 0)
        subject_grid.addWidget(_caption("ДЛИТЕЛЬНОСТЬ"), 2, 1)
        self.task_count_spin = QSpinBox()
        self.task_count_spin.setRange(4, 100)
        self.task_count_spin.setValue(
            defaults.task_count if defaults is not None else 10
        )
        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(15, 600)
        self.duration_spin.setValue(
            defaults.duration_minutes if defaults is not None else 150
        )
        self.duration_spin.setSuffix(" мин")
        subject_grid.addWidget(self.task_count_spin, 3, 0)
        subject_grid.addWidget(self.duration_spin, 3, 1)
        subject_grid.setColumnStretch(0, 1)
        subject_grid.setColumnStretch(1, 1)
        card.addLayout(subject_grid)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.copy", "Задания и микронавыки"))
        self.copy_check = QCheckBox(
            "Скопировать задания, уровни и микронавыки из существующей базы"
        )
        self.copy_check.setCursor(Qt.PointingHandCursor)
        self.copy_check.toggled.connect(self._update_copy_state)
        card.addWidget(self.copy_check)

        self.copy_note = QLabel(
            "Ученики, тесты, сообщения и настройки не копируются: "
            "новая школа начинается с пустого списка учеников."
        )
        self.copy_note.setWordWrap(True)
        self.copy_note.setStyleSheet(NOTE_QSS)
        card.addWidget(self.copy_note)

        source_row = QHBoxLayout()
        source_row.setSpacing(10)
        self.source_edit = QLineEdit(default_source)
        self.source_edit.setPlaceholderText(
            "Папка с database.db, откуда взять задания"
        )
        self.source_edit.textChanged.connect(self._update_copy_state)
        self.source_btn = make_button(
            "Выбрать…", "secondary", "fa5s.folder-open"
        )
        self.source_btn.clicked.connect(self._browse_source)
        source_row.addWidget(self.source_edit, 1)
        source_row.addWidget(self.source_btn)
        card.addLayout(source_row)

        self.source_hint = QLabel("")
        self.source_hint.setWordWrap(True)
        self.source_hint.setStyleSheet(HINT_QSS)
        card.addWidget(self.source_hint)
        self.copy_check.setChecked(copy_available)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.star", "Пороги оценок"))
        grades_row = QHBoxLayout()
        grades_row.setSpacing(12)
        self.grade_spins: dict[int, QSpinBox] = {}
        for grade in (2, 3, 4, 5):
            grade_box = QVBoxLayout()
            grade_box.setSpacing(6)
            grade_box.addWidget(_caption(f"ОЦЕНКА {grade}"))
            spin = QSpinBox()
            spin.setRange(0, 100)
            spin.setToolTip(
                "Минимальный балл для оценки. Можно ввести число с клавиатуры "
                "или изменить стрелками."
            )
            spin.valueChanged.connect(self._mark_custom)
            self.grade_spins[grade] = spin
            grade_box.addWidget(spin)
            grades_row.addLayout(grade_box)
        card.addLayout(grades_row)
        grade_hint = QLabel(
            "Пороги: 2 < 3 < 4 < 5. Значения подставлены из текущей базы "
            "и их можно изменить здесь или позже в админ-панели."
        )
        grade_hint.setWordWrap(True)
        grade_hint.setStyleSheet(HINT_QSS)
        card.addWidget(grade_hint)
        reset_grades = make_button(
            "Сбросить по числу заданий", "ghost", "fa5s.undo"
        )
        reset_grades.clicked.connect(self._reset_thresholds)
        card.addWidget(reset_grades, 0, Qt.AlignLeft)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.window-maximize", "Программа"))
        self.program_check = QCheckBox(
            "Скопировать программу в отдельную папку"
        )
        self.program_check.setCursor(Qt.PointingHandCursor)
        self.program_check.setChecked(False)
        self.program_check.setEnabled(self._program_available)
        card.addWidget(self.program_check)

        program_row = QHBoxLayout()
        program_row.setSpacing(10)
        self.program_folder_edit = QLineEdit()
        self.program_folder_edit.setPlaceholderText(
            "Папка для start.exe, _internal и set.txt"
        )
        self.program_browse_btn = make_button(
            "Выбрать…", "secondary", "fa5s.folder-open"
        )
        self.program_browse_btn.clicked.connect(self._browse_program)
        program_row.addWidget(self.program_folder_edit, 1)
        program_row.addWidget(self.program_browse_btn)
        card.addLayout(program_row)

        self.program_check.toggled.connect(self._update_program_state)
        self.program_check.toggled.connect(self._update_summary)
        self.copy_check.toggled.connect(self._update_summary)
        self.program_folder_edit.textChanged.connect(self._update_summary)
        self.program_hint = QLabel(
            "В папке программы останутся только start.exe, _internal и set.txt. "
            "База, задания, теория, картинки, черновики и backup будут лежать "
            "в папке данных."
            if self._program_available
            else "Собранная программа не найдена (нужны start.exe и _internal). "
            "База будет создана без неё."
        )
        self.program_hint.setWordWrap(True)
        self.program_hint.setStyleSheet(HINT_QSS)
        card.addWidget(self.program_hint)
        card.addWidget(_separator())

        card.addWidget(_section_header("fa5s.lock", "Пароль администратора"))
        password_grid = QGridLayout()
        password_grid.setHorizontalSpacing(14)
        password_grid.setVerticalSpacing(6)
        password_grid.addWidget(_caption("ПАРОЛЬ"), 0, 0)
        password_grid.addWidget(_caption("ПОВТОРИТЕ ПАРОЛЬ"), 0, 1)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_confirm = QLineEdit()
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
            "Пароль потребуется для входа в админ-панель."
        )
        self.password_hint.setWordWrap(True)
        self.password_hint.setStyleSheet(NOTE_QSS)
        card.addWidget(self.password_hint)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        card.addWidget(self.summary)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        scroll.setWidget(self.card)
        screen = self.screen()
        available = screen.availableGeometry().height() if screen else 900
        scroll.setFixedHeight(min(930, max(420, available - 160)))
        self._scroll = scroll
        root.addWidget(scroll)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        cancel_btn = make_button("Отмена", "secondary", "fa5s.times")
        cancel_btn.clicked.connect(self.reject)
        self.create_btn = make_button(
            "Создать папку", "primary", "fa5s.check", height=Theme.CONTROL_HEIGHT_LG
        )
        self.create_btn.clicked.connect(self._on_accept)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(self.create_btn)
        root.addLayout(buttons)

        self.task_count_spin.valueChanged.connect(self._on_task_count_changed)
        self.folder_edit.textChanged.connect(self._update_folder_state)
        self._apply_initial_thresholds(defaults)
        self._update_folder_state()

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
        subtitle = QLabel("Создайте папку предмета или подключите существующую базу.")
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

    # ------------------------------------------------------------------ logic
    def _browse(self) -> None:
        start = self.folder_edit.text().strip() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Папка данных", start)
        if folder:
            self.folder_edit.setText(os.path.normpath(folder))

    def _browse_source(self) -> None:
        start = (
            self.source_edit.text().strip()
            or self.folder_edit.text().strip()
            or os.path.expanduser("~")
        )
        folder = QFileDialog.getExistingDirectory(
            self, "База-источник заданий", start
        )
        if folder:
            self.source_edit.setText(os.path.normpath(folder))

    def _browse_program(self) -> None:
        start = (
            self.program_folder_edit.text().strip()
            or os.path.dirname(self.folder_edit.text().strip())
            or os.path.expanduser("~")
        )
        folder = QFileDialog.getExistingDirectory(
            self, "Папка программы", start
        )
        if folder:
            self.program_folder_edit.setText(os.path.normpath(folder))

    def _update_program_state(self) -> None:
        enabled = self.program_check.isChecked() and not self._existing
        self.program_folder_edit.setEnabled(enabled)
        self.program_browse_btn.setEnabled(enabled)
        self._update_summary()

    @staticmethod
    def _count_source_tasks(source: str) -> int:
        if not source or not has_database(source):
            return 0
        database = os.path.join(source, "database.db")
        try:
            conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=10)
            try:
                return int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
            finally:
                conn.close()
        except sqlite3.Error as exc:
            print(f"[first_run] не удалось прочитать задания источника: {exc}")
            return 0

    def _update_copy_state(self) -> None:
        active = self.copy_check.isChecked() and not self._existing
        self.source_edit.setEnabled(active)
        self.source_btn.setEnabled(active)

        if not active:
            self.source_hint.setText("")
            return

        source = self.source_edit.text().strip()
        if not source:
            self.source_hint.setText("Укажите папку-источник с database.db.")
            return
        if not has_database(source):
            self.source_hint.setText(
                "В выбранной папке нет database.db — задания скопировать не получится."
            )
            return
        target = self.folder_edit.text().strip()
        if target and os.path.normcase(os.path.abspath(source)) == os.path.normcase(
            os.path.abspath(target)
        ):
            self.source_hint.setText(
                "Источник совпадает с новой папкой. Выберите другую базу."
            )
            return
        task_total = self._count_source_tasks(source)
        if task_total <= 0:
            self.source_hint.setText("В выбранной базе нет заданий.")
            return
        self.source_hint.setText(
            f"Будет перенесено заданий: {task_total}. "
            "Уровни и микронавыки копируются вместе с ними."
        )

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
        for grade, spin in self.grade_spins.items():
            spin.setMaximum(task_count)
            spin.setValue(int(values.get(f"grade_{grade}_min", 0)))
        self._updating = False

    def _apply_default_thresholds(self, task_count: int) -> None:
        self._apply_thresholds(task_count, default_grade_thresholds(task_count))
        self._thresholds_custom = False

    def _apply_initial_thresholds(self, defaults: SubjectProfile | None) -> None:
        """Подставляет пороги из текущей базы, если они корректны."""
        task_count = self.task_count_spin.value()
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
        self._apply_default_thresholds(self.task_count_spin.value())

    def _on_task_count_changed(self, value: int) -> None:
        if self._thresholds_custom:
            for spin in self.grade_spins.values():
                spin.setMaximum(value)
        else:
            self._apply_default_thresholds(value)
        self._update_summary()

    def _update_folder_state(self) -> None:
        folder = self.folder_edit.text().strip()
        conflict = data_folder_conflict(folder) if folder else ""
        existing = bool(folder) and not conflict and has_database(folder)
        self._existing = existing

        fields = [
            self.subject_edit,
            self.task_count_spin,
            self.duration_spin,
            self.password_edit,
            self.password_confirm,
            self.show_password,
            self.copy_check,
            self.program_check,
            *self.grade_spins.values(),
        ]
        for widget in fields:
            widget.setEnabled(not existing)
        self.program_check.setEnabled(
            not existing and self._program_available and not conflict
        )
        if conflict:
            self.program_check.setChecked(False)
            self.program_folder_edit.clear()
        self._update_program_state()
        if hasattr(self, "create_btn"):
            self.create_btn.setEnabled(not conflict)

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
            self.create_btn.setText("Подключить базу")
        else:
            self.password_edit.setPlaceholderText(
                f"Не менее {settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов"
            )
            self.password_confirm.setPlaceholderText("Ещё раз")
            self.password_hint.setText(
                f"Не менее {settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов. "
                "Пароль потребуется для входа в админ-панель."
            )
            self.create_btn.setText("Создать папку")

        self._update_copy_state()
        self._update_summary()

    def _update_summary(self) -> None:
        folder = self.folder_edit.text().strip()
        if not folder:
            self._set_summary(
                "Укажите папку данных, чтобы продолжить.",
                tint(Theme.WARNING, 0.12),
                tint(Theme.WARNING, 0.40),
                "#9A3412",
            )
            return

        conflict = data_folder_conflict(folder)
        if conflict:
            self._set_summary(
                conflict,
                tint(Theme.DANGER, 0.10),
                tint(Theme.DANGER, 0.35),
                Theme.DANGER,
            )
            return

        if has_database(folder):
            self._set_summary(
                "В папке найдена database.db. Настройки предмета, пороги оценок "
                "и пароль будут взяты из существующей базы.",
                tint(Theme.SUCCESS, 0.12),
                tint(Theme.SUCCESS, 0.35),
                Theme.SUCCESS_DARK,
            )
            return

        count = self.task_count_spin.value()
        copy_note = ""
        if self.copy_check.isChecked():
            source = self.source_edit.text().strip()
            if source and has_database(source):
                copy_note = (
                    f" Из «{source}» будут скопированы задания, уровни и микронавыки."
                )
        program_note = ""
        if self.program_check.isChecked() and self._program_available:
            program_folder = self.program_folder_edit.text().strip()
            if program_folder:
                program_note = (
                    f" Программа будет скопирована в отдельную папку "
                    f"«{program_folder}»; set.txt укажет на папку данных."
                )
            else:
                program_note = " Укажите отдельную папку программы."
        if os.path.isdir(folder):
            text = (
                f"В папке будет создана база предмета, профиль и tasks/1…{count}. "
                "Существующие файлы не удаляются." + copy_note + program_note
            )
        else:
            text = (
                f"Папка будет создана. Внутри появятся database.db, drafts.db, "
                f"subject.json, базовые картинки и tasks/1…{count}."
                + copy_note + program_note
            )
        self._set_summary(
            text,
            tint(Theme.PRIMARY, 0.08),
            tint(Theme.PRIMARY, 0.30),
            "#1E40AF",
        )

    def _on_accept(self) -> None:
        folder = self.folder_edit.text().strip()
        if not folder:
            QMessageBox.warning(self, "Папка данных", "Выберите папку данных.")
            return
        try:
            folder = validate_data_folder(folder)
        except ValueError as exc:
            QMessageBox.warning(self, "Папка данных", str(exc))
            return

        if has_database(folder):
            reply = QMessageBox.question(
                self,
                "Существующая база",
                "В выбранной папке уже есть database.db.\n"
                "Подключиться к ней без пересоздания?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
            self._existing = True
            self.folder_edit.setText(folder)
            self.accept()
            return

        if not os.path.isdir(folder):
            reply = QMessageBox.question(
                self,
                "Создать папку",
                f"Папка не существует:\n{folder}\n\nСоздать её?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        subject_name = self.subject_edit.text().strip()
        if not subject_name:
            QMessageBox.warning(self, "Предмет", "Укажите название предмета.")
            return

        copy_from = ""
        if self.copy_check.isChecked():
            source = self.source_edit.text().strip()
            if not source:
                QMessageBox.warning(
                    self,
                    "Задания и микронавыки",
                    "Укажите папку-источник с database.db или снимите галочку.",
                )
                return
            source = os.path.abspath(os.path.expanduser(source))
            if not has_database(source):
                QMessageBox.warning(
                    self,
                    "Задания и микронавыки",
                    f"В папке нет database.db:\n{source}",
                )
                return
            if os.path.normcase(source) == os.path.normcase(folder):
                QMessageBox.warning(
                    self,
                    "Задания и микронавыки",
                    "Источник совпадает с новой папкой. Выберите другую базу.",
                )
                return
            if self._count_source_tasks(source) <= 0:
                QMessageBox.warning(
                    self,
                    "Задания и микронавыки",
                    "В выбранной базе нет заданий. Выберите другую базу "
                    "или снимите галочку.",
                )
                return
            copy_from = source
        self._copy_from = copy_from

        grades = {grade: spin.value() for grade, spin in self.grade_spins.items()}
        if not (grades[2] < grades[3] < grades[4] < grades[5]):
            QMessageBox.warning(
                self,
                "Пороги оценок",
                "Пороги должны строго возрастать: 2 < 3 < 4 < 5.",
            )
            return
        task_count = self.task_count_spin.value()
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

        if self.program_check.isChecked():
            if not self._program_available:
                QMessageBox.warning(
                    self,
                    "Программа",
                    "Собранная программа не найдена: нужны start.exe и _internal.",
                )
                return
            program_folder = self.program_folder_edit.text().strip()
            if not program_folder:
                QMessageBox.warning(
                    self,
                    "Папка программы",
                    "Укажите отдельную папку для start.exe, _internal и set.txt.",
                )
                self.program_folder_edit.setFocus()
                return
            try:
                validate_program_folder(program_folder, folder)
            except ValueError as exc:
                QMessageBox.warning(self, "Папка программы", str(exc))
                return

        self._existing = False
        self.folder_edit.setText(folder)
        self.accept()

    def config(self) -> SetupConfig:
        return SetupConfig(
            folder=normalize_folder(self.folder_edit.text()),
            existing=self._existing,
            subject_name=self.subject_edit.text().strip() or "Информатике",
            task_count=self.task_count_spin.value(),
            duration_minutes=self.duration_spin.value(),
            grade_thresholds={
                f"grade_{grade}_min": spin.value()
                for grade, spin in self.grade_spins.items()
            },
            admin_password="" if self._existing else self.password_edit.text().strip(),
            copy_from="" if self._existing else self._copy_from,
            deploy_program=(
                False
                if self._existing
                else self.program_check.isChecked() and self._program_available
            ),
            program_folder=(
                ""
                if self._existing or not self.program_check.isChecked()
                else normalize_folder(self.program_folder_edit.text())
            ),
        )


def apply_setup_config(
    config: SetupConfig,
    *,
    progress=None,
    write_current_pointer: bool = True,
) -> None:
    """Создаёт/подключает папку по настройкам мастера и пишет ``set.txt``.

    Данные всегда создаются в отдельной папке. Если выбрано копирование
    программы, она попадает в другую папку; ``set.txt`` в ней указывает на
    папку данных. Рядом с ``start.exe`` не появляются база и задания.

    ``write_current_pointer=False`` нужен при создании новой школы: тогда
    текущая установка продолжает смотреть в свою папку данных, а ``set.txt``
    создаётся только в новой папке программы.
    """
    folder = validate_data_folder(config.folder)
    if config.existing:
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
        create_subject_workspace(
            folder,
            profile,
            admin_password=config.admin_password,
            copy_from=config.copy_from,
        )
        if config.deploy_program:
            program_folder = validate_program_folder(
                config.program_folder, folder
            )
            deploy_program(
                program_folder,
                data_folder=folder,
                progress=progress,
            )
    if write_current_pointer:
        write_set_txt(folder)


def apply_setup_config_with_progress(
    config: SetupConfig,
    parent: QWidget | None = None,
    *,
    write_current_pointer: bool = True,
) -> None:
    """То же, что :func:`apply_setup_config`, но с окном прогресса копирования."""
    if config.existing or not config.deploy_program:
        apply_setup_config(
            config, write_current_pointer=write_current_pointer
        )
        return

    from PySide6.QtWidgets import QApplication, QProgressDialog

    application = QApplication.instance()
    dialog = QProgressDialog(
        "Копирование программы в отдельную папку…", "", 0, 0, parent
    )
    dialog.setWindowTitle("Подготовка программы")
    dialog.setCancelButton(None)
    dialog.setWindowModality(Qt.WindowModal)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.show()

    def on_progress(done: int, total: int, name: str) -> None:
        if dialog.maximum() != total:
            dialog.setMaximum(total)
        dialog.setValue(done)
        dialog.setLabelText(f"Копирование программы: {done} из {total}\n{name}")
        if application is not None:
            application.processEvents()

    try:
        apply_setup_config(
            config,
            progress=on_progress,
            write_current_pointer=write_current_pointer,
        )
    finally:
        dialog.close()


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
            except Exception as exc:
                last_error = exc
                if not _is_lock_error(exc) or attempt == 2:
                    break
                print(f"[first_run] база занята, повтор {attempt + 2}/3")
                time.sleep(1.5)
        if last_error is not None:
            print(f"[first_run] {last_error}")
            # Молча продолжать нельзя: учитель должен понимать, почему
            # пропали данные или часть разделов.
            QMessageBox.warning(
                None,
                "Проблема с папкой данных",
                f"Не удалось подготовить базу:\n{folder}\n\n{last_error}\n\n"
                "Программа продолжит работу, но часть данных может быть "
                "недоступна. Если в сообщении «database is locked», базу "
                "удерживает другая копия программы: откройте «Админка → "
                "Здоровье базы» и нажмите «Проверить блокировку».",
            )
        return True

    dialog = FirstRunWizard(initial_folder=folder)
    if dialog.exec() != QDialog.Accepted:
        return False

    config = dialog.config()
    try:
        apply_setup_config_with_progress(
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
            "Запустите start.exe из этой папки. Текущая папка не изменена.",
        )
        return False
    return True
