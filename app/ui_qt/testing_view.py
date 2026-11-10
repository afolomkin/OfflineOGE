from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QDateEdit, QMessageBox
)

from app import _state
from app.core import pending_sessions
from app.core import test_history_repo
from app.core.action_log import log_action
from app.core.offline_exchange import import_test_from_file, PACKAGE_EXTENSION
from app.core.utils import Utils
from app.testing.adaptive_variant import build_adaptive_variant
from app.ui_qt.design.widgets import (
    Card,
    build_header,
    filter_label,
    make_button,
    page_background,
)
from app.ui_qt.stats.common import combo_style
from app.ui_qt.student.selector import StudentSelector
from app.ui_qt.theme import Theme
from app.ui_qt.testing.common import ask_yes_no as _ask_yes_no


class TestingView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._test_window = None
        self._build_ui()

    def _build_ui(self):
        page_background(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Тестирование",
                "Выберите ученика и дату — программа подберёт адаптивный вариант",
                "fa5s.play-circle",
            )
        )
        outer.addStretch(1)

        center = QHBoxLayout()
        center.setContentsMargins(0, 0, 0, 0)
        center.addStretch(1)

        card = Card(margins=(24, 20, 24, 20), spacing=16)
        card.setMinimumWidth(460)
        card.setMaximumWidth(640)

        title = QLabel("Данные ученика")
        title.setStyleSheet(
            f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        card.body.addWidget(title)

        self.selector = StudentSelector()
        self.class_combo = self.selector.class_combo
        self.surname_combo = self.selector.surname_combo
        self.name_combo = self.selector.name_combo
        self.patronymic_combo = self.selector.patronymic_combo
        self.selector.changed.connect(self._check_ready)
        card.body.addWidget(self.selector)

        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.setSpacing(12)
        date_row.addWidget(filter_label("Дата теста"))
        self.date_edit = QDateEdit()
        self.date_edit.setDate(datetime.now())
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.date_edit.setMinimumWidth(140)
        self.date_edit.setStyleSheet(combo_style())
        date_row.addWidget(self.date_edit)
        date_row.addStretch()
        card.body.addLayout(date_row)

        hint = QLabel("* — ученик сдаёт ОГЭ")
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        card.body.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 0)
        buttons.setSpacing(10)
        self.back_btn = make_button("На главную", "ghost", "fa5s.arrow-left")
        self.back_btn.clicked.connect(self._go_home)
        buttons.addWidget(self.back_btn)
        buttons.addStretch()
        self.start_btn = make_button(
            "Приступить к тесту",
            "primary",
            "fa5s.play",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.start_btn.setMinimumWidth(200)
        self.start_btn.setEnabled(False)
        self.start_btn.clicked.connect(self._on_start)
        buttons.addWidget(self.start_btn)

        self.import_test_btn = make_button(
            "Импортировать тест от учителя",
            "secondary",
            "fa5s.file-import",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        self.import_test_btn.setMinimumWidth(200)
        self.import_test_btn.clicked.connect(self._on_import_test)
        buttons.addWidget(self.import_test_btn)
        card.body.addLayout(buttons)

        center.addWidget(card)
        center.addStretch(1)
        outer.addLayout(center)
        outer.addStretch(1)

        self._load_classes()

    def _load_classes(self):
        self.selector.reload()
        self._check_ready()

    def _check_ready(self):
        self.start_btn.setEnabled(self.selector.is_complete())

    def select_student(self, student: dict | None) -> bool:
        """Подставляет ученика (например, из кабинета). Тест сам не запускает."""
        selected = self.selector.select_student(student)
        self._check_ready()
        return selected

    def current_student(self) -> dict | None:
        return self.selector.current_student()

    def _on_start(self):
        cn, sn, fn, pt = self.selector.current_fio()
        if self.selector.current_student() is None:
            QMessageBox.warning(
                self,
                "Выберите ученика",
                "Проверьте класс и ФИО: такого ученика нет в базе.",
            )
            return
        date_str = self.date_edit.date().toString("yyyy-MM-dd")

        _state.pending_test_data = None
        variant_number = self._generate_variant_number()
        self._prepare_test(cn, sn, fn, pt, variant_number, date_str)

        if not _state.pending_test_data:
            QMessageBox.warning(
                self,
                "Не удалось начать тест",
                "Для ученика не удалось подобрать задания. Проверьте, что ученик "
                "есть в базе и для его уровня доступны задания.",
            )
            return

        from app.ui_qt.testing.test_window import TestWindow

        try:
            window = TestWindow()
        except Exception as ex:
            _state.pending_test_data = None
            QMessageBox.critical(
                self, "Не удалось начать тест", f"Ошибка запуска теста:\n{ex}"
            )
            return

        self._test_window = window
        window.closed.connect(lambda: self._on_test_closed(window))
        self._show_test_window(window)

    def _show_test_window(self, window):
        """Открывает тест внутри главного окна, если это возможно."""
        main = self.window()
        embed = getattr(main, "embed_test_window", None)
        if main is not None and main is not self and callable(embed):
            embed(window)
            return
        if main is not None and main is not self:
            main.hide()
        window.showMaximized()
        window.raise_()
        window.activateWindow()

    def _on_test_closed(self, window):
        if self._test_window is window:
            self._test_window = None
        main = self.window()
        release = getattr(main, "release_test_window", None)
        if main is not None and callable(release):
            release(window)
            return
        if main is not None:
            main.showMaximized()
            try:
                main.chart_panel.refresh()
            except Exception:
                pass
        self._go_home()

    def _on_import_test(self) -> None:
        """Импортирует .oge-файл с тестом от учителя и запускает его."""
        from PySide6.QtWidgets import QFileDialog
        from app.ui_qt.testing.test_window import TestWindow

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл теста от учителя",
            "",
            f"Пакет ОГЭ (*{PACKAGE_EXTENSION})",
        )
        if not path:
            return
        try:
            pending = import_test_from_file(path, _state.filepath)
            _state.pending_test_data = pending
            window = TestWindow(pending)
            self._test_window = window
            window.closed.connect(lambda: self._on_test_closed(window))
            self._show_test_window(window)
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка импорта", str(ex))

    def _generate_variant_number(self):
        db_path = os.path.join(_state.filepath, "database.db")
        used_numbers = test_history_repo.used_variant_ids(db_path)
        while True:
            new_number = random.randint(1000000, 9999999)
            if new_number not in used_numbers:
                return new_number

    def _check_draft(self, cn, sn, fn, pt):
        student_key = f"{cn}_{sn}_{fn}_{pt}"
        try:
            utils = _state.utils or Utils(_state.filepath)
            saved = pending_sessions.load_session(_state.filepath, student_key)
            if saved:
                if _ask_yes_no(
                    self,
                    "Найден черновик",
                    f"У ученика {sn} есть незавершенный тест.\n"
                    "Продолжить его выполнение?",
                    yes_text="Продолжить",
                    no_text="Начать заново",
                ):
                    _state.pending_test_data = {
                        "student": [cn, sn, fn, pt, str(saved["variant"]), str(saved["date"])],
                        "images": list(saved["images"]),
                    }
                    utils.filelog(
                        f"Возобновлён отложенный тест: {sn} {fn} ({cn}), "
                        f"вариант №{saved['variant']}"
                    )
                    return True
                else:
                    pending_sessions.delete_session(_state.filepath, student_key)
        except Exception as ex:
            print(f"Ошибка проверки черновика: {ex}")
        return False

    def _prepare_test(self, cn, sn, fn, pt, variant_number, date_str):
        if self._check_draft(cn, sn, fn, pt):
            return

        db_path = os.path.join(_state.filepath, "database.db")

        student_info = (cn, sn, fn, pt)
        uch_level, student_id = self._find_uch_record(student_info, db_path)

        student_skills = {}
        if student_id is not None:
            student_skills = self._get_student_skills(student_id, db_path)

        if uch_level is not None:
            selected_images = build_adaptive_variant(
                base_path=_state.filepath,
                level=uch_level,
                student_skills=student_skills,
                db_path=db_path,
                task_count=_state.subject_profile.task_count
                if getattr(_state, "subject_profile", None)
                else None,
            )
            _state.pending_test_data = {
                "student": [cn, sn, fn, pt, str(variant_number), date_str],
                "images": selected_images,
            }
            fio = " ".join(part for part in (sn, fn, pt) if part).strip()
            log_action(
                f"Формирую вариант №{variant_number} для ученика {fio} "
                f"({cn}), заданий: {len(selected_images)}"
            )

    def _find_uch_record(self, uch_info, db_path):
        if not os.path.exists(db_path):
            return None, None
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute(
                "SELECT level, id FROM students "
                "WHERE COALESCE(klass, '') = ? AND lname = ? AND fname = ? "
                "AND COALESCE(och, '') = ? LIMIT 1",
                uch_info,
            )
            row = c.fetchone()
            conn.close()
            return row if row else (None, None)
        except Exception as ex:
            print(f"Ошибка поиска ученика: {ex}")
            return None, None

    def _get_student_skills(self, student_id, db_path):
        if not os.path.exists(db_path):
            return {}
        try:
            conn = sqlite3.connect(db_path)
            c = conn.cursor()
            c.execute("SELECT skills FROM students WHERE id = ?", (student_id,))
            row = c.fetchone()
            conn.close()
            if row and row[0]:
                return json.loads(row[0])
        except Exception as ex:
            print(f"Ошибка получения навыков ученика: {ex}")
        return {}

    def _load_students(self):
        current_class = self.class_combo.combo.currentText().strip()
        self.selector.reload()
        if current_class:
            self.class_combo.combo.setCurrentText(current_class)
        self.surname_combo.combo.setCurrentIndex(0)
        self.name_combo.combo.setCurrentIndex(0)
        self.patronymic_combo.combo.setCurrentIndex(0)
        self._check_ready()

    def _go_home(self):
        parent_w = self.window()
        if parent_w and hasattr(parent_w, 'stacked'):
            parent_w.stacked.setCurrentWidget(parent_w.chart_panel)
