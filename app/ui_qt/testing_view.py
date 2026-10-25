from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QFrame, QGraphicsDropShadowEffect, QDateEdit,
    QMessageBox
)
from PySide6.QtGui import QColor

from app import _state
from app.core.data_manager import read_students_from_db
from app.core import test_history_repo
from app.core.utils import Utils
from app.testing.adaptive_variant import build_adaptive_variant
from app.ui_qt.theme import Theme
from app.ui_qt.testing.common import ask_yes_no as _ask_yes_no


def _shadow(widget):
    s = QGraphicsDropShadowEffect()
    s.setBlurRadius(Theme.CARD_SHADOW_BLUR)
    s.setOffset(0, 3)
    s.setColor(QColor(Theme.CARD_SHADOW_COLOR))
    widget.setGraphicsEffect(s)


class TestingView(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.classes: dict = {}
        self._test_window = None
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        center = QWidget()
        center.setStyleSheet("background: transparent;")
        center.setMaximumWidth(520)
        cl = QVBoxLayout(center)
        cl.setContentsMargins(20, 20, 20, 20)
        cl.setSpacing(16)

        header = QLabel("Тестирование — выбор ученика")
        header.setAlignment(Qt.AlignCenter)
        header.setStyleSheet(f"font-size: 20px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        cl.addWidget(header)

        card = QFrame()
        card.setObjectName("testing-card")
        card.setStyleSheet(f"""
            QFrame#testing-card {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 16px;
            }}
        """)
        _shadow(card)

        lo = QVBoxLayout(card)
        lo.setContentsMargins(24, 20, 24, 20)
        lo.setSpacing(10)

        self.class_combo = self._make_combo("Выберите класс:")
        lo.addWidget(self.class_combo)

        self.surname_combo = self._make_combo("Фамилия:")
        lo.addWidget(self.surname_combo)

        self.name_combo = self._make_combo("Имя:")
        lo.addWidget(self.name_combo)

        self.patronymic_combo = self._make_combo("Отчество:")
        lo.addWidget(self.patronymic_combo)

        date_row = QWidget()
        date_row.setStyleSheet("background: transparent;")
        drl = QHBoxLayout(date_row)
        drl.setContentsMargins(0, 0, 0, 0)
        date_label = QLabel("Дата теста:")
        date_label.setStyleSheet(f"font-size: 13px; color: {Theme.TEXT_SECONDARY}; font-weight: 500; background: transparent;")
        drl.addWidget(date_label)
        drl.addSpacing(12)

        self.date_edit = QDateEdit()
        self.date_edit.setDate(datetime.now())
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setStyleSheet(f"""
            QDateEdit {{
                background-color: {Theme.BG_BASE}; border: 1px solid {Theme.BORDER};
                border-radius: 8px; padding: 6px 10px; font-size: 13px;
                color: {Theme.TEXT_PRIMARY}; selection-background-color: transparent;
            }}
        """)
        drl.addWidget(self.date_edit)
        drl.addStretch()
        lo.addWidget(date_row)

        self.start_btn = QPushButton("Приступить к тесту")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {Theme.PRIMARY}, stop:1 #0284C7);
                color: white; border: none; border-radius: 10px;
                padding: 12px 40px; font-size: 14px; font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #1D4ED8, stop:1 #0369A1);
            }}
            QPushButton:disabled {{
                background-color: {Theme.TEXT_MUTED}; color: {Theme.BG_PANEL};
            }}
        """)
        self.start_btn.clicked.connect(self._on_start)
        self.start_btn.setEnabled(False)
        btn_shadow = QGraphicsDropShadowEffect()
        btn_shadow.setBlurRadius(16)
        btn_shadow.setOffset(0, 4)
        btn_shadow.setColor(QColor("#302563EB"))
        self.start_btn.setGraphicsEffect(btn_shadow)
        lo.addWidget(self.start_btn, alignment=Qt.AlignCenter)

        self.back_btn = QPushButton("← На главную")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {Theme.PRIMARY};
                border: 1px solid {Theme.PRIMARY}; border-radius: 8px;
                padding: 8px 24px; font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {Theme.PRIMARY_LIGHT};
            }}
        """)
        self.back_btn.clicked.connect(self._go_home)
        lo.addWidget(self.back_btn, alignment=Qt.AlignCenter)

        cl.addWidget(card)
        cl.addStretch()
        outer.addWidget(center, alignment=Qt.AlignCenter)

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
        lo.setSpacing(4)
        lbl = QLabel(label)
        lbl.setStyleSheet(f"font-size: 14px; color: {Theme.TEXT_SECONDARY}; font-weight: 500; background: transparent;")
        lo.addWidget(lbl)
        combo = QComboBox()
        combo.setMinimumHeight(36)
        combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {Theme.BG_BASE}; border: 1px solid {Theme.BORDER};
                border-radius: 8px; padding: 6px 12px; font-size: 14px;
                color: {Theme.TEXT_PRIMARY};
            }}
            QComboBox:focus {{ border-color: {Theme.PRIMARY}; }}
            QComboBox::drop-down {{
                border: none; width: 30px;
            }}
            QComboBox::down-arrow {{
                image: none; border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 6px solid {Theme.TEXT_SECONDARY};
                margin-right: 8px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};
                selection-background-color: {Theme.PRIMARY_LIGHT};
                selection-color: {Theme.TEXT_PRIMARY};
            }}
        """)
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

        main = self.window()
        if main is not None and main is not self:
            main.hide()
        window.showMaximized()
        window.raise_()
        window.activateWindow()

    def _on_test_closed(self, window):
        if self._test_window is window:
            self._test_window = None
        main = self.window()
        if main is not None:
            main.showMaximized()
            try:
                main.chart_panel.refresh()
                main._update_top_bar_stats()
            except Exception:
                pass
        self._go_home()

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
        self.class_combo.combo.blockSignals(True)
        self.surname_combo.combo.blockSignals(True)
        self.name_combo.combo.blockSignals(True)
        self.patronymic_combo.combo.blockSignals(True)
        self._load_classes()
        self.class_combo.combo.setCurrentIndex(0)
        self.surname_combo.combo.setCurrentIndex(0)
        self.name_combo.combo.setCurrentIndex(0)
        self.patronymic_combo.combo.setCurrentIndex(0)
        self.class_combo.combo.blockSignals(False)
        self.surname_combo.combo.blockSignals(False)
        self.name_combo.combo.blockSignals(False)
        self.patronymic_combo.combo.blockSignals(False)
        self.start_btn.setEnabled(False)

    def _go_home(self):
        parent_w = self.window()
        if parent_w and hasattr(parent_w, 'stacked'):
            parent_w.stacked.setCurrentWidget(parent_w.chart_panel)
