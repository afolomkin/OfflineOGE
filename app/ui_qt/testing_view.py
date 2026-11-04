from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QComboBox,
    QDateEdit, QMessageBox
)

from app import _state
from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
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
from app.ui_qt.theme import Theme
from app.ui_qt.testing.common import ask_yes_no as _ask_yes_no


class TestingView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.classes: dict = {}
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

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        self.class_combo = self._make_combo("Класс")
        self.surname_combo = self._make_combo("Фамилия")
        self.name_combo = self._make_combo("Имя")
        self.patronymic_combo = self._make_combo("Отчество")
        grid.addWidget(self.class_combo, 0, 0)
        grid.addWidget(self.surname_combo, 0, 1)
        grid.addWidget(self.name_combo, 1, 0)
        grid.addWidget(self.patronymic_combo, 1, 1)
        card.body.addLayout(grid)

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

        self.class_combo.combo.currentTextChanged.connect(self._on_class_changed)
        self.surname_combo.combo.currentTextChanged.connect(self._on_surname_changed)
        self.name_combo.combo.currentTextChanged.connect(self._on_name_changed)
        self.patronymic_combo.combo.currentTextChanged.connect(self._check_ready)

    def _make_combo(self, label: str):
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        lo = QVBoxLayout(w)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(5)
        lo.addWidget(filter_label(label))
        combo = QComboBox()
        combo.setFixedHeight(Theme.CONTROL_HEIGHT)
        combo.setStyleSheet(combo_style())
        lo.addWidget(combo)
        w.combo = combo
        return w

    def _load_classes(self):
        self.class_combo.combo.blockSignals(True)
        self.surname_combo.combo.blockSignals(True)
        self.name_combo.combo.blockSignals(True)
        self.patronymic_combo.combo.blockSignals(True)

        db_path = os.path.join(_state.filepath, "database.db")
        self.classes = {}
        try:
            ay = _state.current_academic_year or None
            students = read_students_from_db(db_path, academic_year=ay)
            if not students and ay:
                students = read_students_from_db(db_path)
            for s in students:
                kl = s["klass"]
                if not kl:
                    continue
                is_ex = int(s.get("is_exam", 0) or 0)
                self.classes.setdefault(kl, {}).setdefault(s["lname"], []).append(
                    (s["fname"], s["och"], is_ex)
                )
        except Exception as ex:
            print(f"Ошибка загрузки учеников: {ex}")

        self.class_combo.combo.clear()
        self.class_combo.combo.addItem("")
        for cn in sorted(self.classes.keys()):
            self.class_combo.combo.addItem(cn)
        self.surname_combo.combo.clear()
        self.surname_combo.combo.addItem("")
        self.name_combo.combo.clear()
        self.name_combo.combo.addItem("")
        self.patronymic_combo.combo.clear()
        self.patronymic_combo.combo.addItem("")

        self.class_combo.combo.blockSignals(False)
        self.surname_combo.combo.blockSignals(False)
        self.name_combo.combo.blockSignals(False)
        self.patronymic_combo.combo.blockSignals(False)

        # По умолчанию подставляем 9а (или первый 9-й класс), если он есть:
        # дальше список фамилий наполнится сам по сигналу смены класса.
        from app.stats.scope import pick_default_class

        default_class = pick_default_class(self.classes.keys())
        if default_class:
            self.class_combo.combo.setCurrentText(default_class)

    def _on_class_changed(self, text):
        if not text:
            self.surname_combo.combo.clear()
            self.name_combo.combo.clear()
            self.patronymic_combo.combo.clear()
            self._check_ready()
            return
        self.surname_combo.combo.clear()
        self.name_combo.combo.clear()
        self.patronymic_combo.combo.clear()
        self.surname_combo.combo.addItem("")
        self.name_combo.combo.addItem("")
        self.patronymic_combo.combo.addItem("")
        if text in self.classes:
            for sn in sorted(self.classes[text].keys()):
                is_ex = any(item[2] == 1 for item in self.classes[text][sn])
                display_sn = f"{sn} *" if is_ex else sn
                self.surname_combo.combo.addItem(display_sn)
        self._check_ready()

    def _on_surname_changed(self, text):
        if not text:
            self.name_combo.combo.clear()
            self.patronymic_combo.combo.clear()
            self._check_ready()
            return
        self.name_combo.combo.clear()
        self.patronymic_combo.combo.clear()
        self.name_combo.combo.addItem("")
        self.patronymic_combo.combo.addItem("")
        cn = self.class_combo.combo.currentText()
        clean_sn = text.rstrip(" *").strip()
        if cn in self.classes and clean_sn in self.classes[cn]:
            names = sorted(set(n for n, _, _ in self.classes[cn][clean_sn]))
            for n in names:
                self.name_combo.combo.addItem(n)
            students = self.classes[cn][clean_sn]
            if len(names) == 1 and len(students) == 1:
                self.name_combo.combo.setCurrentText(names[0])
        self._check_ready()

    def _on_name_changed(self, text):
        if not text:
            self.patronymic_combo.combo.clear()
            self._check_ready()
            return
        self.patronymic_combo.combo.clear()
        self.patronymic_combo.combo.addItem("")
        cn = self.class_combo.combo.currentText()
        sn = self.surname_combo.combo.currentText().rstrip(" *").strip()
        if cn in self.classes and sn in self.classes[cn] and text:
            pats = sorted(p for n, p, _ in self.classes[cn][sn] if n == text)
            for p in pats:
                self.patronymic_combo.combo.addItem(p)
            if len(pats) == 1:
                self.patronymic_combo.combo.setCurrentText(pats[0])
        self._check_ready()

    def _check_ready(self):
        ok = bool(
            self.class_combo.combo.currentText().strip()
            and self.surname_combo.combo.currentText().strip()
            and self.name_combo.combo.currentText().strip()
            and self.patronymic_combo.combo.currentText().strip()
        )
        self.start_btn.setEnabled(ok)

    def _on_start(self):
        cn = self.class_combo.combo.currentText().strip()
        sn = self.surname_combo.combo.currentText().rstrip(" *").strip()
        fn = self.name_combo.combo.currentText().strip()
        pt = self.patronymic_combo.combo.currentText().strip()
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
            sessions = utils.load_sessions()
            if student_key in sessions:
                if _ask_yes_no(
                    self,
                    "Найден черновик",
                    f"У ученика {sn} есть незавершенный тест.\n"
                    "Продолжить его выполнение?",
                    yes_text="Продолжить",
                    no_text="Начать заново",
                ):
                    saved = sessions[student_key]
                    _state.pending_test_data = {
                        "student": [cn, sn, fn, pt, str(saved["variant"]), str(saved["date"])],
                        "images": list(saved["images"]),
                    }
                    utils.filelog(f"Возобновление теста для {student_key}")
                    return True
                else:
                    utils.delete_student_session(student_key)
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
        self._load_classes()
        if current_class:
            self.class_combo.combo.setCurrentText(current_class)
        self.surname_combo.combo.setCurrentIndex(0)
        self.name_combo.combo.setCurrentIndex(0)
        self.patronymic_combo.combo.setCurrentIndex(0)
        self.start_btn.setEnabled(False)

    def _go_home(self):
        parent_w = self.window()
        if parent_w and hasattr(parent_w, 'stacked'):
            parent_w.stacked.setCurrentWidget(parent_w.chart_panel)
