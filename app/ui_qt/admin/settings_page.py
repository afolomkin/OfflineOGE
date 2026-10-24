"""Раздел «Настройка» Qt-админки.

Порт Tk-настроек из `app/admin/panel.py` (_open_settings): разделы
Организация, Путь к данным, Теория, Интернет (и голосовой ввод),
Год и школа (уч. год, школа, период дат, импорт учеников), Предмет,
Оценки (шкала перевода), Пароль администратора. Сохранение — одна
кнопка на все разделы, как в Тк.
"""

from __future__ import annotations

import datetime
import os
import sqlite3
import sys

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import settings_repo
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import combo_style, page_background, radio_style, SCROLLBAR_STYLE
from app.ui_qt.theme import Theme


FIELD_QSS = f"""
    QLineEdit, QSpinBox, QDateEdit {{
        background-color: {Theme.BG_PANEL};
        border: 1px solid {Theme.BORDER}; border-radius: 8px;
        padding: 5px 12px; font-size: 14px; color: {Theme.TEXT_PRIMARY};
    }}
    QLineEdit:focus, QSpinBox:focus, QDateEdit:focus {{ border-color: {Theme.PRIMARY}; }}
"""

CAPTION_QSS = f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
NOTE_QSS = f"font-size: 10px; color: {Theme.TEXT_MUTED}; background: transparent;"


def _section(title: str, icon: str) -> tuple[QFrame, QVBoxLayout]:
    """Заголовок подраздела внутри страницы настроек."""
    frame = QFrame()
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(8)
    header = QLabel(f"{icon}  {title}")
    header.setStyleSheet(
        f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    layout.addWidget(header)
    return frame, layout


def _info_box(text: str, bg: str = Theme.PRIMARY_LIGHT, border: str = "#BFDBFE",
              color: str = Theme.PRIMARY) -> QFrame:
    frame = QFrame()
    frame.setStyleSheet(
        f"QFrame {{ background-color: {bg}; border: 1px solid {border};"
        f" border-radius: 10px; }}"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 10, 16, 10)
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"font-size: 11px; color: {color}; border: none;")
    layout.addWidget(label)
    return frame


class SettingsPage(QWidget):
    """Настройки программы: меню подразделов слева, содержимое справа."""

    SECTIONS = (
        ("org", "Организация", "🏢"),
        ("path", "Путь к данным", "📁"),
        ("theory", "Теория", "📚"),
        ("internet", "Интернет", "🌐"),
        ("year", "Год и школа", "🎓"),
        ("subject", "Предмет", "📘"),
        ("grades", "Оценки", "⭐"),
        ("password", "Пароль", "🔐"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self._pending_data_path: str | None = None
        self._build_ui()
        self._select("org")

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        # Шапка с кнопкой сохранения.
        header = QFrame()
        apply_card(header, 14)
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 12, 20, 12)
        h.setSpacing(12)
        badge = QLabel("⚙")
        badge.setFixedSize(44, 44)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 12px;"
            f"font-size: 20px; color: {Theme.PRIMARY};"
        )
        h.addWidget(badge)
        title_box = QVBoxLayout()
        t1 = QLabel("Настройки программы")
        t1.setStyleSheet(f"font-size: 18px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        t2 = QLabel("Параметры, оценивание и данные")
        t2.setStyleSheet(CAPTION_QSS)
        title_box.addWidget(t1)
        title_box.addWidget(t2)
        h.addLayout(title_box, 1)
        save_btn = QPushButton("Сохранить")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(save_btn, "fa5s.save", "white", 13)
        save_btn.clicked.connect(self._save)
        h.addWidget(save_btn)
        root.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(10)

        # Меню подразделов.
        menu = QFrame()
        menu.setFixedWidth(220)
        menu.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL};"
            f"border: 1px solid {Theme.BORDER}; border-radius: 12px; }}"
        )
        menu_layout = QVBoxLayout(menu)
        menu_layout.setContentsMargins(8, 12, 8, 12)
        menu_layout.setSpacing(2)
        cap = QLabel("РАЗДЕЛЫ")
        cap.setStyleSheet(
            f"font-size: 9px; font-weight: bold; color: {Theme.TEXT_MUTED};"
            "padding: 0 10px 6px 10px;"
        )
        menu_layout.addWidget(cap)
        self._buttons = {}
        self._button_group = QButtonGroup(self)
        for key, title, icon in self.SECTIONS:
            button = QPushButton(f"{icon}   {title}")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(38)
            button.setStyleSheet(
                f"""
                QPushButton {{
                    background: transparent; color: {Theme.TEXT_SECONDARY};
                    border: none; border-radius: 8px; padding: 0 10px;
                    text-align: left; font-size: 13px;
                }}
                QPushButton:hover {{ background-color: #F1F5F9; }}
                QPushButton:checked {{
                    background-color: {Theme.PRIMARY_LIGHT}; color: #1D4ED8;
                    font-weight: bold;
                }}
                """
            )
            button.clicked.connect(lambda checked=False, k=key: self._select(k))
            self._button_group.addButton(button)
            self._buttons[key] = button
            menu_layout.addWidget(button)
        menu_layout.addStretch()
        note = QLabel("Изменения применяются\nпосле сохранения")
        note.setStyleSheet(
            f"font-size: 9px; color: {Theme.TEXT_MUTED}; padding: 8px 10px;"
        )
        menu_layout.addWidget(note)
        body.addWidget(menu)

        # Содержимое.
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_org_page())
        self.stack.addWidget(self._build_path_page())
        self.stack.addWidget(self._build_theory_page())
        self.stack.addWidget(self._build_internet_page())
        self.stack.addWidget(self._build_year_page())
        self.stack.addWidget(self._build_subject_page())
        self.stack.addWidget(self._build_grades_page())
        self.stack.addWidget(self._build_password_page())
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

    # ---------------------------------------------------------- страницы
    def _page_scroll(self, inner: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }" + SCROLLBAR_STYLE
        )
        inner.setStyleSheet(f"background: {Theme.BG_PANEL}; border-radius: 12px;")
        scroll.setWidget(inner)
        return scroll

    def _build_org_page(self) -> QWidget:
        page, layout = _section("Организация", "🏢")
        caption = QLabel("Введите название вашей организации:")
        caption.setStyleSheet(CAPTION_QSS)
        layout.addWidget(caption)
        self.org_entry = QLineEdit()
        self.org_entry.setStyleSheet(FIELD_QSS)
        self.org_entry.setMaximumWidth(480)
        self.org_entry.setText(self._load_setting("organization_name", ""))
        layout.addWidget(self.org_entry)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_path_page(self) -> QWidget:
        page, layout = _section("Путь к данным", "📁")
        caption = QLabel("Путь к рабочей директории:")
        caption.setStyleSheet(CAPTION_QSS)
        layout.addWidget(caption)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.path_entry = QLineEdit()
        self.path_entry.setStyleSheet(FIELD_QSS)
        self.path_entry.setMinimumWidth(420)
        self.path_entry.setText(self._load_data_path())
        row.addWidget(self.path_entry)
        browse = QPushButton("Обзор...")
        browse.setCursor(Qt.PointingHandCursor)
        browse.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: {Theme.PRIMARY};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px; padding: 5px 14px;"
            f" font-size: 14px; }} QPushButton:hover {{ background-color: {Theme.PRIMARY_LIGHT}; }}"
        )
        browse.clicked.connect(self._browse_folder)
        row.addWidget(browse)
        row.addStretch()
        layout.addLayout(row)
        note = QLabel(
            "Путь к папке, в которой находится database.db. "
            "После изменения сохраните настройки и перезапустите программу."
        )
        note.setWordWrap(True)
        note.setStyleSheet(NOTE_QSS)
        note.setMaximumWidth(560)
        layout.addWidget(note)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_theory_page(self) -> QWidget:
        page, layout = _section("Теория", "📚")
        title = QLabel("Настройки уровня доступа к теории")
        title.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {Theme.PRIMARY};")
        layout.addWidget(title, 0, Qt.AlignHCenter)

        current = self._read_theory_level()
        self.theory_label = QLabel(f"Текущий уровень: {current}")
        self.theory_label.setStyleSheet(
            f"font-size: 20px; font-weight: bold; color: {Theme.PRIMARY};"
        )
        layout.addWidget(self.theory_label, 0, Qt.AlignHCenter)

        self.theory_slider = QSlider(Qt.Horizontal)
        self.theory_slider.setRange(-1, 2)
        self.theory_slider.setValue(current)
        self.theory_slider.setTickPosition(QSlider.TicksBelow)
        self.theory_slider.setTickInterval(1)
        self.theory_slider.setFixedWidth(420)
        self.theory_slider.setStyleSheet(
            f"""
            QSlider::groove:horizontal {{
                height: 10px; border-radius: 5px; background: {Theme.PRIMARY_LIGHT};
            }}
            QSlider::handle:horizontal {{
                width: 28px; margin: -9px 0; border-radius: 14px;
                background: {Theme.PRIMARY};
            }}
            QSlider::sub-page:horizontal {{ background: {Theme.PRIMARY}; border-radius: 5px; }}
            """
        )
        self.theory_slider.valueChanged.connect(self._on_theory_changed)
        layout.addWidget(self.theory_slider, 0, Qt.AlignHCenter)

        labels = QHBoxLayout()
        for text in ("Отключено", "Уровень 0", "Уровень 1", "Уровень 2"):
            label = QLabel(text)
            label.setStyleSheet(
                f"font-size: 10px; font-weight: bold; color: {Theme.TEXT_TERTIARY};"
            )
            labels.addWidget(label, 1, Qt.AlignHCenter)
        wrapper = QWidget()
        wrapper.setFixedWidth(420)
        wrapper.setLayout(labels)
        layout.addWidget(wrapper, 0, Qt.AlignHCenter)

        self.theory_desc = QLabel(self._level_description(current))
        self.theory_desc.setWordWrap(True)
        self.theory_desc.setAlignment(Qt.AlignCenter)
        self.theory_desc.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid #BFDBFE;"
            f"border-radius: 10px; padding: 14px; font-size: 13px;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(self.theory_desc)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_internet_page(self) -> QWidget:
        page, layout = _section("Интернет", "🌐")
        caption = QLabel(
            "Управление проверкой наличия интернет-соединения во время тестирования:"
        )
        caption.setWordWrap(True)
        caption.setStyleSheet(CAPTION_QSS)
        layout.addWidget(caption)

        layout.addWidget(_info_box(
            "ℹ️ Информация\n\nКогда контроль включен, программа будет отслеживать наличие "
            "интернет-соединения.\nПри обнаружении подключения к интернету программа выдаст "
            "предупреждение\nи будет ожидать отключения интернета для продолжения работы."
        ))

        internet_control = self._load_int_setting("internet_control", 0)
        self.current_internet_label = QLabel(
            f"📁 Текущее значение в файле: "
            f"{'1 (Контроль включен)' if internet_control == 1 else '0 (Контроль отключен)'}"
        )
        self.current_internet_label.setStyleSheet(
            f"background-color: #FFF3CD; border: 1px solid #FDE68A; border-radius: 10px;"
            f"padding: 10px; font-size: 12px; font-weight: bold; color: #856404;"
        )
        layout.addWidget(self.current_internet_label)

        self.internet_group = QButtonGroup(self)
        self.internet_off = QRadioButton("🔴 Контроль отключен (интернет разрешен) — значение 0")
        self.internet_on = QRadioButton("🟢 Контроль включен (интернет запрещен) — значение 1")
        for b in (self.internet_off, self.internet_on):
            b.setStyleSheet(radio_style())
            self.internet_group.addButton(b)
            layout.addWidget(b, 0, Qt.AlignLeft)
        (self.internet_on if internet_control == 1 else self.internet_off).setChecked(True)

        voice_title = QLabel("Голосовой ввод ответов")
        voice_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )
        layout.addSpacing(10)
        layout.addWidget(voice_title)

        self.voice_group = QButtonGroup(self)
        self.voice_off = QRadioButton("Отключен")
        self.voice_on = QRadioButton("Включен (рядом с полем ответа появится кнопка Mic)")
        for b in (self.voice_off, self.voice_on):
            b.setStyleSheet(radio_style())
            self.voice_group.addButton(b)
            layout.addWidget(b, 0, Qt.AlignLeft)
        (self.voice_on if self._load_int_setting("voice_input", 0) == 1 else self.voice_off).setChecked(True)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_year_page(self) -> QWidget:
        page, layout = _section("Год и школа", "🎓")

        cap = QLabel("Текущий учебный год:")
        cap.setStyleSheet(CAPTION_QSS)
        layout.addWidget(cap)
        self.year_combo = QComboBox()
        self.year_combo.setEditable(True)
        self.year_combo.setStyleSheet(combo_style())
        now = datetime.date.today().year
        options = [f"{y}-{y + 1}" for y in range(now - 1, now + 30)]
        self.year_combo.addItems(options)
        current_year = self._load_setting("current_academic_year", "") or \
            str(getattr(_state, "current_academic_year", "") or "")
        self.year_combo.setCurrentText(current_year if current_year else options[0])
        self.year_combo.setMaximumWidth(260)
        layout.addWidget(self.year_combo)

        cap = QLabel("Школа:")
        cap.setStyleSheet(CAPTION_QSS)
        layout.addSpacing(6)
        layout.addWidget(cap)
        self.school_entry = QLineEdit()
        self.school_entry.setStyleSheet(FIELD_QSS)
        self.school_entry.setMaximumWidth(480)
        self.school_entry.setText(self._load_setting("current_school", "") or
                                  str(getattr(_state, "current_school", "") or ""))
        layout.addWidget(self.school_entry)

        note = QLabel("Год и школа проставляются новым ученикам при импорте.")
        note.setStyleSheet(NOTE_QSS)
        layout.addWidget(note)

        period_title = QLabel("Период вывода данных")
        period_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )
        layout.addSpacing(8)
        layout.addWidget(period_title)
        period_note = QLabel("За этот период показываются статистика и отчёты.")
        period_note.setStyleSheet(NOTE_QSS)
        layout.addWidget(period_note)

        start_str, end_str = settings_repo.get_date_range(
            self.filepath, default_start="2023-09-01", default_end="2026-12-31"
        )
        self.start_date = QDateEdit()
        self.end_date = QDateEdit()
        for widget, value in ((self.start_date, start_str), (self.end_date, end_str)):
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("yyyy-MM-dd")
            widget.setStyleSheet(combo_style())
            widget.setDate(QDate.fromString(value, "yyyy-MM-dd"))
        date_row = QHBoxLayout()
        for label_text, widget in (("Дата начала:", self.start_date),
                                   ("Дата окончания:", self.end_date)):
            cap = QLabel(label_text)
            cap.setStyleSheet(
                f"font-size: 12px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            )
            date_row.addWidget(cap)
            date_row.addWidget(widget)
        date_row.addStretch()
        layout.addLayout(date_row)

        dates_note = QLabel(
            "Формат даты: ГГГГ-ММ-ДД. На дашборде вне периода показывается "
            "только общее число пройденных тестов."
        )
        dates_note.setStyleSheet(NOTE_QSS)
        layout.addWidget(dates_note)

        import_btn = QPushButton("Импорт учеников из файла")
        import_btn.setCursor(Qt.PointingHandCursor)
        import_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(import_btn, "fa5s.download", "white", 13)
        import_btn.clicked.connect(self._import_students)
        layout.addSpacing(6)
        layout.addWidget(import_btn, 0, Qt.AlignLeft)
        import_note = QLabel("(TXT/TSV/CSV: класс, фамилия, имя, отчество [, балл, уровень])")
        import_note.setStyleSheet(NOTE_QSS)
        layout.addWidget(import_note)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_subject_page(self) -> QWidget:
        page, layout = _section("Предмет", "📘")
        cap = QLabel("Название предмета:")
        cap.setStyleSheet(CAPTION_QSS)
        layout.addWidget(cap)
        self.subject_entry = QLineEdit()
        self.subject_entry.setStyleSheet(FIELD_QSS)
        self.subject_entry.setMaximumWidth(480)
        self.subject_entry.setText(settings_repo.get_subject_name(self.filepath))
        layout.addWidget(self.subject_entry)
        note = QLabel(
            "Например: Информатике, Физике. В программе будет отображаться «ОГЭ по …»."
        )
        note.setStyleSheet(NOTE_QSS)
        layout.addWidget(note)

        cap = QLabel("Количество вопросов в предмете:")
        cap.setStyleSheet(CAPTION_QSS)
        layout.addSpacing(8)
        layout.addWidget(cap)
        self.task_count_spin = QSpinBox()
        self.task_count_spin.setRange(1, 100)
        self.task_count_spin.setValue(settings_repo.get_task_count(self.filepath))
        self.task_count_spin.setStyleSheet(FIELD_QSS)
        self.task_count_spin.setFixedWidth(110)
        layout.addWidget(self.task_count_spin)
        note = QLabel(
            "Количество вопросов — сколько заданий формируется в одном варианте (1–100)."
        )
        note.setStyleSheet(NOTE_QSS)
        layout.addWidget(note)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_grades_page(self) -> QWidget:
        page, layout = _section("Оценки", "⭐")
        caption = QLabel(
            "Укажите минимальное количество первичных баллов для каждой оценки.\n"
            "Шкала используется при завершении тестирования и отображении успеваемости."
        )
        caption.setStyleSheet(CAPTION_QSS)
        layout.addWidget(caption)

        thresholds = self._load_thresholds()
        self.grade_spins = {}
        rows = (
            ("5", Theme.SUCCESS, "Оценка «5» (отлично) — от скольких баллов:",
             "grade_5_min", 1),
            ("4", Theme.PRIMARY, "Оценка «4» (хорошо) — от скольких баллов:",
             "grade_4_min", 1),
            ("3", "#F59E0B", "Оценка «3» (удовлетворительно) — от скольких баллов:",
             "grade_3_min", 1),
            ("2", Theme.DANGER, "Оценка «2» (неудовлетворительно) — минимальный балл (обычно 0):",
             "grade_2_min", 0),
        )
        for grade, color, text, key, minimum in rows:
            row = QHBoxLayout()
            badge = QLabel(grade)
            badge.setFixedSize(30, 30)
            badge.setAlignment(Qt.AlignCenter)
            badge.setStyleSheet(
                f"background-color: {color}; color: white; border-radius: 8px;"
                "font-weight: bold; font-size: 13px;"
            )
            row.addWidget(badge)
            label = QLabel(text)
            label.setStyleSheet(
                f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
            )
            row.addWidget(label, 1)
            spin = QSpinBox()
            spin.setRange(minimum, 100)
            spin.setValue(int(thresholds.get(key, 0)))
            spin.setStyleSheet(FIELD_QSS)
            spin.setFixedWidth(90)
            spin.valueChanged.connect(self._update_scale_preview)
            self.grade_spins[key] = spin
            row.addWidget(spin)
            layout.addLayout(row)

        layout.addSpacing(6)
        self.scale_preview = QLabel("")
        self.scale_preview.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid #BFDBFE;"
            f"border-radius: 10px; padding: 10px; font-size: 12px;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(self.scale_preview)
        self._update_scale_preview()

        reset_btn = QPushButton("Сбросить шкалу по умолчанию (ОГЭ: 4 / 6 / 9)")
        reset_btn.setCursor(Qt.PointingHandCursor)
        reset_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: {Theme.PRIMARY};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px; padding: 6px 14px;"
            f" font-size: 13px; }} QPushButton:hover {{ background-color: {Theme.PRIMARY_LIGHT}; }}"
        )
        reset_btn.clicked.connect(self._reset_grades)
        layout.addWidget(reset_btn, 0, Qt.AlignLeft)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_password_page(self) -> QWidget:
        page, layout = _section("Пароль", "🔐")
        caption = QLabel(
            "Пароль нужен для входа в режимы администратора и для пересчёта уровней заданий."
        )
        caption.setWordWrap(True)
        caption.setStyleSheet(CAPTION_QSS)
        layout.addWidget(caption)

        self.password_current = QLineEdit()
        self.password_new = QLineEdit()
        self.password_confirm = QLineEdit()
        for widget in (self.password_current, self.password_new, self.password_confirm):
            widget.setEchoMode(QLineEdit.Password)
            widget.setStyleSheet(FIELD_QSS)
            widget.setMaximumWidth(360)
        for text, widget in (
            ("Текущий пароль:", self.password_current),
            ("Новый пароль:", self.password_new),
            ("Повторите новый пароль:", self.password_confirm),
        ):
            row = QHBoxLayout()
            cap = QLabel(text)
            cap.setFixedWidth(200)
            cap.setStyleSheet(
                f"font-size: 12px; color: {Theme.TEXT_PRIMARY};"
            )
            row.addWidget(cap)
            row.addWidget(widget, 1)
            row.addStretch(2)
            layout.addLayout(row)

        note = QLabel(
            "Оставьте все три поля пустыми, если не хотите менять пароль.\n"
            f"Новый пароль должен содержать не менее "
            f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов."
        )
        note.setStyleSheet(NOTE_QSS)
        layout.addSpacing(4)
        layout.addWidget(note)
        layout.addWidget(_info_box(
            "ℹ️ Пароль хранится в базе данных и применяется сразу после сохранения."
        ))
        layout.addStretch()
        return self._page_scroll(page)

    # ------------------------------------------------------------ данные
    def _load_setting(self, key: str, default: str = "") -> str:
        try:
            return settings_repo.get_setting(self.filepath, key, default) or default
        except Exception:
            return default

    def _load_int_setting(self, key: str, default: int) -> int:
        try:
            return settings_repo.get_int_setting(self.filepath, key, default)
        except Exception:
            return default

    def _read_theory_level(self) -> int:
        return self._load_int_setting("theory_perm_level", 1)

    def _level_description(self, level: int) -> str:
        descriptions = {
            -1: "📛 Теория отключена для всех студентов",
            0: "📚 Доступ только для уровня 0 (средний балл ≤ 4.0)",
            1: "📖 Доступ для уровней 0-1 (средний балл ≤ 4.5)",
            2: "📗 Доступ для всех уровней (все студенты)",
        }
        return descriptions.get(int(level), "Неизвестный уровень")

    def _on_theory_changed(self, value: int) -> None:
        self.theory_label.setText(f"Текущий уровень: {value}")
        self.theory_desc.setText(self._level_description(value))

    def _load_thresholds(self) -> dict:
        try:
            return settings_repo.get_grade_thresholds(self.filepath)
        except Exception:
            return {"grade_2_min": 0, "grade_3_min": 4, "grade_4_min": 6, "grade_5_min": 9}

    def _load_data_path(self) -> str:
        if self._pending_data_path:
            return self._pending_data_path
        current = getattr(_state, "filepath", "") or ""
        if current:
            return os.path.normpath(current)
        try:
            set_path = self._set_txt_path()
            with open(set_path, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw:
                if not os.path.isabs(raw):
                    raw = os.path.join(os.path.dirname(set_path), raw)
                return os.path.normpath(raw)
        except Exception as exc:
            print(f"Ошибка чтения set.txt: {exc}")
        return ""

    def _set_txt_path(self) -> str:
        candidates = []
        if getattr(sys, "frozen", False):
            candidates.append(os.path.join(os.path.dirname(sys.executable), "set.txt"))
        else:
            app_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            project_dir = os.path.dirname(app_dir)
            candidates.append(os.path.join(project_dir, "set.txt"))
            candidates.append(os.path.join(app_dir, "set.txt"))
        for candidate in candidates:
            if os.path.exists(candidate):
                return os.path.normpath(candidate)
        return os.path.normpath(candidates[0])

    # ------------------------------------------------------------ методы
    def _select(self, key: str) -> None:
        index = {k: i for i, (k, _t, _ic) in enumerate(self.SECTIONS)}[key]
        self.stack.setCurrentIndex(index)
        button = self._buttons[key]
        if not button.isChecked():
            button.setChecked(True)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку")
        if folder:
            self.path_entry.setText(folder)

    def _update_scale_preview(self) -> None:
        try:
            g2 = self.grade_spins["grade_2_min"].value()
            g3 = self.grade_spins["grade_3_min"].value()
            g4 = self.grade_spins["grade_4_min"].value()
            g5 = self.grade_spins["grade_5_min"].value()
            text = (
                f"• Оценка «2»: от {g2} до {g3 - 1} баллов\n"
                f"• Оценка «3»: от {g3} до {g4 - 1} баллов\n"
                f"• Оценка «4»: от {g4} до {g5 - 1} баллов\n"
                f"• Оценка «5»: от {g5} баллов и выше"
            )
            if not (g2 <= g3 - 1 and g3 < g4 and g4 < g5):
                text += "\n⚠️ Внимание: пороги баллов должны строго возрастать (2 < 3 < 4 < 5)!"
            self.scale_preview.setText(text)
        except Exception:
            self.scale_preview.setText("Введите корректные числовые значения баллов.")

    def _reset_grades(self) -> None:
        self.grade_spins["grade_2_min"].setValue(0)
        self.grade_spins["grade_3_min"].setValue(4)
        self.grade_spins["grade_4_min"].setValue(6)
        self.grade_spins["grade_5_min"].setValue(9)

    # -------------------------------------------------------- сохранение
    def _save(self) -> None:
        try:
            org_name = self.org_entry.text()
            path = self.path_entry.text().strip().strip('"').strip("'").strip()
            start_date = self.start_date.date().toString("yyyy-MM-dd")
            end_date = self.end_date.date().toString("yyyy-MM-dd")
            theory_level = self.theory_slider.value()
            internet_control = 1 if self.internet_on.isChecked() else 0

            if not path:
                raise Exception("Путь к данным не может быть пустым!")

            normalized_data_path = os.path.normpath(
                os.path.abspath(os.path.expanduser(path))
            )
            current_data_path = self._pending_data_path or (
                os.path.normpath(os.path.abspath(self.filepath)) if self.filepath else ""
            )
            data_path_changed = (
                os.path.normcase(normalized_data_path)
                != os.path.normcase(current_data_path)
            )

            # Пароль проверяем до записи остальных настроек.
            new_admin_password = None
            current_password = self.password_current.text().strip()
            new_password = self.password_new.text().strip()
            confirm_password = self.password_confirm.text().strip()
            if current_password or new_password or confirm_password:
                if not current_password:
                    raise Exception("Введите текущий пароль администратора!")
                if current_password != settings_repo.get_admin_password(self.filepath):
                    raise Exception("Текущий пароль администратора указан неверно!")
                if not new_password:
                    raise Exception("Новый пароль не может быть пустым!")
                if len(new_password) < settings_repo.MIN_ADMIN_PASSWORD_LENGTH:
                    raise Exception(
                        "Новый пароль должен содержать не менее "
                        f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов!"
                    )
                if new_password != confirm_password:
                    raise Exception("Новый пароль и его подтверждение не совпадают!")
                new_admin_password = new_password

            settings_repo.set_setting(self.filepath, "organization_name", org_name)
            settings_repo.set_date_range(self.filepath, start_date, end_date)
            _state.GRAPH_START_DATE = start_date
            _state.GRAPH_END_DATE = end_date
            settings_repo.set_setting(self.filepath, "theory_perm_level", theory_level)
            settings_repo.set_setting(self.filepath, "internet_control", internet_control)
            settings_repo.set_setting(
                self.filepath, "voice_input", 1 if self.voice_on.isChecked() else 0
            )

            ay = self.year_combo.currentText().strip()
            settings_repo.set_current_academic_year(self.filepath, ay)
            _state.current_academic_year = ay
            school = self.school_entry.text().strip()
            settings_repo.set_current_school(self.filepath, school)
            _state.current_school = school

            subject_name = self.subject_entry.text().strip() or settings_repo.DEFAULT_SUBJECT_NAME
            settings_repo.set_subject_name(self.filepath, subject_name)
            _state.subject_name = subject_name
            _state.oge_title = f"ОГЭ по {subject_name}"

            task_count = self.task_count_spin.value()
            if task_count < 1 or task_count > 100:
                raise Exception("Количество вопросов должно быть от 1 до 100!")
            settings_repo.set_task_count(self.filepath, task_count)
            _state.max_tasks = task_count

            g2 = self.grade_spins["grade_2_min"].value()
            g3 = self.grade_spins["grade_3_min"].value()
            g4 = self.grade_spins["grade_4_min"].value()
            g5 = self.grade_spins["grade_5_min"].value()
            if g3 <= g2 or g4 <= g3 or g5 <= g4:
                raise Exception(
                    "Пороги баллов должны строго возрастать (2 < 3 < 4 < 5)!"
                )
            settings_repo.set_grade_thresholds(self.filepath, g3, g4, g5, g2)
            _state.grade_thresholds = {
                "grade_2_min": g2, "grade_3_min": g3,
                "grade_4_min": g4, "grade_5_min": g5,
            }

            if new_admin_password is not None:
                settings_repo.set_admin_password(self.filepath, new_admin_password)
                _state.admin_password = new_admin_password
                self.password_current.clear()
                self.password_new.clear()
                self.password_confirm.clear()

            data_path_message = ""
            if data_path_changed:
                normalized_data_path = self._save_data_path(normalized_data_path)
                self._pending_data_path = normalized_data_path
                self.path_entry.setText(normalized_data_path)
                data_path_message = (
                    "\n\nНовый путь к данным сохранён в set.txt:\n"
                    f"{normalized_data_path}\n\n"
                    "Он начнёт использоваться после перезапуска программы."
                )

            try:
                from app.ui_qt.bridge import app_bridge
                app_bridge.charts_refresh.emit()
            except Exception:
                pass

            QMessageBox.information(
                self, "Сохранено", "Настройки успешно сохранены!" + data_path_message
            )
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка сохранения", f"Не удалось сохранить настройки:\n{exc}"
            )

    def _save_data_path(self, path: str) -> str:
        value = str(path or "").strip().strip('"').strip("'")
        if not value:
            raise Exception("Путь к данным не может быть пустым!")
        value = os.path.normpath(os.path.abspath(os.path.expanduser(value)))
        set_path = self._set_txt_path()
        try:
            with open(set_path, "w", encoding="utf-8") as f:
                f.write(value)
        except Exception as exc:
            raise Exception(f"Не удалось сохранить путь в set.txt: {exc}")
        return value

    # ------------------------------------------------------- импорт из TSV
    def _import_students(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Выберите файл с учениками", "",
            "Текстовые файлы (*.txt *.tsv *.csv);;Все файлы (*.*)",
        )
        if not file_path:
            return
        ay = self.year_combo.currentText().strip()
        school = self.school_entry.text().strip()
        try:
            encodings = ("cp1251", "utf-8", "utf-8-sig")
            lines = None
            for enc in encodings:
                try:
                    with open(file_path, "r", encoding=enc) as f:
                        lines = f.readlines()
                    if lines:
                        break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if not lines:
                raise Exception("Не удалось прочитать файл")

            students = []
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                # CSV с запятыми тоже поддерживаем (как в Тк — по табам;
                # запятая — запасной разделитель).
                parts = line.split("\t") if "\t" in line else line.split(",")
                if len(parts) < 4:
                    continue
                klass, lname, fname, och = (p.strip() for p in parts[:4])
                try:
                    avg = float(parts[4]) if len(parts) > 4 else 0.0
                except ValueError:
                    avg = 0.0
                try:
                    level = int(parts[5]) if len(parts) > 5 else 0
                except ValueError:
                    level = 0
                students.append(
                    {"klass": klass, "lname": lname, "fname": fname,
                     "och": och, "avg": avg, "level": level}
                )

            if not students:
                raise Exception("Нет данных для импорта")

            db_path = os.path.join(self.filepath, "database.db")
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            imported = 0
            for s in students:
                cur.execute(
                    "SELECT id FROM students WHERE lname=? AND fname=? AND COALESCE(och,'')=?",
                    (s["lname"], s["fname"], s["och"]),
                )
                row = cur.fetchone()
                if row:
                    cur.execute(
                        "UPDATE students SET klass=?, avg=?, level=?,"
                        " academic_year=?, school=? WHERE id=?",
                        (s["klass"], s["avg"], s["level"], ay, school, row[0]),
                    )
                else:
                    cur.execute(
                        "INSERT INTO students (klass, lname, fname, och, avg, level,"
                        " academic_year, school, skills) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')",
                        (s["klass"], s["lname"], s["fname"], s["och"],
                         s["avg"], s["level"], ay, school),
                    )
                imported += 1
            conn.commit()
            conn.close()
            QMessageBox.information(
                self, "Импорт завершён",
                f"Импортировано/обновлено: {imported}\n"
                f"Учебный год: {ay}\nШкола: {school}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка импорта", f"Не удалось импортировать учеников:\n{exc}"
            )
