"""Раздел «Динамика навыков» центра статистики.

Порт Tk-окна `app/skills/dynamics.py`: динамика освоения навыков
ученика между двумя датами — сводка (улучшено/ухудшено/без изменений)
и карточки навыков с графиками освоения.
"""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.design.widgets import make_button
from app.ui_qt.stats.common import (
    ChartCanvas,
    build_header,
    combo_style,
    db_path,
    empty_state,
    page_background,
    summary_chip,
)
from app.ui_qt.theme import Theme

from app import _state
from app.stats.data import skill_admin


class SkillDynamicsPage(QWidget):
    """Динамика навыков ученика между двумя датами."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.db = db_path()
        self.students: list[dict] = []
        self._build_ui()
        self._load_students()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        layout.addWidget(
            build_header(
                "Динамика навыков",
                "Изменение освоения микронавыков ученика между двумя датами",
                "fa5s.chart-line",
            )
        )

        # Панель фильтров.
        from app.ui_qt.stats.common import build_filter_card, filter_label

        filter_frame, frow = build_filter_card()
        frow.addWidget(filter_label("Класс:"))
        self.class_combo = _Combo()
        self.class_combo.currentTextChanged.connect(self._update_surnames)
        frow.addWidget(self.class_combo)
        frow.addWidget(filter_label("Фамилия:"))
        self.surname_combo = _Combo()
        self.surname_combo.currentTextChanged.connect(self._update_names)
        frow.addWidget(self.surname_combo)
        frow.addWidget(filter_label("Имя:"))
        self.name_combo = _Combo()
        self.name_combo.currentTextChanged.connect(self._update_patronymics)
        frow.addWidget(self.name_combo)
        frow.addWidget(filter_label("Отчество:"))
        self.patronymic_combo = _Combo()
        frow.addWidget(self.patronymic_combo)

        # Ширина под длинные фамилии и отчества: иначе выбранное значение
        # обрезается («не умещается»), особенно на узких окнах.
        for combo, width in (
            (self.class_combo, 90),
            (self.surname_combo, 200),
            (self.name_combo, 140),
            (self.patronymic_combo, 180),
        ):
            combo.setMinimumWidth(width)

        frow.addWidget(filter_label("С:"))
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setStyleSheet(combo_style())
        frow.addWidget(self.date_from)
        frow.addWidget(filter_label("По:"))
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setStyleSheet(combo_style())
        frow.addWidget(self.date_to)
        load_btn = make_button("Показать", "primary", "fa5s.play")
        load_btn.clicked.connect(self._load_history)
        frow.addWidget(load_btn)
        frow.addStretch()
        layout.addWidget(filter_frame)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.content_holder = QWidget()
        self.content_layout = QVBoxLayout(self.content_holder)
        self.content_layout.setContentsMargins(2, 2, 8, 2)
        self.content_layout.setSpacing(6)
        self.content_layout.addStretch()
        self.scroll.setWidget(self.content_holder)
        layout.addWidget(self.scroll, 1)

        self.empty_label = empty_state(
            "Выберите ученика и период,\nчтобы увидеть динамику навыков"
        )
        layout.addWidget(self.empty_label)
        self.empty_label.hide()
        self._show_empty_state()

    # ------------------------------------------------------------- ученики
    def _load_students(self) -> None:
        from app.core.data_manager import read_students_from_db

        try:
            students = read_students_from_db(
                self.db, academic_year=_state.current_academic_year or None
            )
        except Exception:
            students = []
        self.students = students
        classes = sorted({s["klass"] for s in students if s["klass"]})
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItem("")
        self.class_combo.addItems(classes)
        self.class_combo.blockSignals(False)

        # По умолчанию — 9а (или первый 9-й класс), как в остальных разделах.
        from app.stats.scope import pick_default_class

        default_class = pick_default_class(classes)
        if default_class:
            self.class_combo.setCurrentText(default_class)

        today = QDate.currentDate()
        start = today.addMonths(-1)
        try:
            start = QDate.fromString(_state.GRAPH_START_DATE, "yyyy-MM-dd")
            end = QDate.fromString(_state.GRAPH_END_DATE, "yyyy-MM-dd")
            if not start.isValid() or not end.isValid():
                start, end = today.addMonths(-1), today
        except Exception:
            start, end = today.addMonths(-1), today
        self.date_from.setDate(start)
        self.date_to.setDate(end)

    def _update_surnames(self) -> None:
        klass = self.class_combo.currentText()
        surnames = sorted(
            {s["lname"] for s in self.students if s["klass"] == klass and s["lname"]}
        )
        self.surname_combo.blockSignals(True)
        self.surname_combo.clear()
        self.surname_combo.addItem("")
        self.surname_combo.addItems(surnames)
        self.surname_combo.blockSignals(False)
        self._update_names()

    def _update_names(self) -> None:
        klass = self.class_combo.currentText()
        surname = self.surname_combo.currentText()
        names = sorted(
            {
                s["fname"]
                for s in self.students
                if s["klass"] == klass and s["lname"] == surname and s["fname"]
            }
        )
        self.name_combo.blockSignals(True)
        self.name_combo.clear()
        self.name_combo.addItem("")
        self.name_combo.addItems(names)
        self.name_combo.blockSignals(False)
        self._update_patronymics()

    def _update_patronymics(self) -> None:
        klass = self.class_combo.currentText()
        surname = self.surname_combo.currentText()
        name = self.name_combo.currentText()
        patronymics = sorted(
            {
                s["och"] or "—"
                for s in self.students
                if s["klass"] == klass and s["lname"] == surname
                and s["fname"] == name
            }
        )
        self.patronymic_combo.blockSignals(True)
        self.patronymic_combo.clear()
        self.patronymic_combo.addItems(patronymics)
        self.patronymic_combo.blockSignals(False)

    def _get_selected_student(self) -> tuple[str, str, str, str] | None:
        klass = self.class_combo.currentText()
        surname = self.surname_combo.currentText()
        name = self.name_combo.currentText()
        if not (klass and surname and name):
            return None
        patronymic = self.patronymic_combo.currentText().strip()
        if patronymic == "—":
            patronymic = ""
        return klass, surname, name, patronymic

    # ------------------------------------------------------------- данные
    def _show_empty_state(self) -> None:
        while self.content_layout.count() > 1:
            item = self.content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.empty_label.show()
        self.scroll.hide()

    def _load_history(self) -> None:
        student = self._get_selected_student()
        if student is None:
            QMessageBox.information(
                self, "Выбор ученика", "Выберите класс, фамилию и имя ученика."
            )
            return
        date_from = self.date_from.date().toString("yyyy-MM-dd")
        date_to = self.date_to.date().toString("yyyy-MM-dd")
        if date_from > date_to:
            QMessageBox.warning(self, "Внимание", "Начальная дата должна быть меньше конечной")
            return

        klass, surname, name, patronymic = student
        all_tests = skill_admin.load_student_tests(self.db)
        student_tests = []
        for (c, l, f), tests in all_tests.items():
            if c != klass or l != surname or f != name:
                continue
            for test in tests:
                if date_from <= test["date"] <= date_to:
                    student_tests.append(test)
        student_tests.sort(key=lambda x: x["date"])

        if not student_tests:
            self._show_empty_state()
            QMessageBox.information(
                self, "Информация",
                f"Нет пройденных тестов в период с {date_from} по {date_to}.\n"
                "Попробуйте расширить период.",
            )
            return

        task_to_skills = skill_admin.load_task_to_skills(self.db)
        all_student_tests = [
            t for (c, l, f), tests in all_tests.items()
            if c == klass and l == surname and f == name for t in tests
        ]
        all_student_tests.sort(key=lambda x: x["date"])
        skills_start = skill_admin.calculate_student_skills(
            [t for t in all_student_tests if t["date"] <= date_from], task_to_skills
        )
        skills_end = skill_admin.calculate_student_skills(
            [t for t in all_student_tests if t["date"] <= date_to], task_to_skills
        )
        timeline = skill_admin.calculate_skills_timeline(all_student_tests, task_to_skills)

        skill_meta = skill_admin.load_skill_info(self.db)
        nonzero = {
            sid: data
            for sid, data in timeline.items()
            if any(v > 0 for _, v in data)
        }
        changed = [
            (sid, data)
            for sid, data in sorted(
                nonzero.items(),
                key=lambda kv: (
                    skill_meta.get(kv[0], {}).get("priority", ""),
                    skill_meta.get(kv[0], {}).get("name", ""),
                ),
            )
            if abs(skills_end.get(sid, 0) - skills_start.get(sid, 0)) > 0.01
        ]
        improved = sum(
            1 for sid, _ in changed if skills_end.get(sid, 0) - skills_start.get(sid, 0) > 0.01
        )
        declined = sum(
            1 for sid, _ in changed if skills_end.get(sid, 0) - skills_start.get(sid, 0) < -0.01
        )
        unchanged = max(0, len(nonzero) - improved - declined)

        skill_names = skill_admin.load_skill_names(self.db)
        self._render(
            klass, surname, name, patronymic, date_from, date_to,
            len(student_tests), changed, skills_start, skills_end,
            improved, declined, unchanged, skill_names,
        )

    # -------------------------------------------------------------- вывод
    def _render(
        self, klass, surname, name, patronymic, date_from, date_to,
        tests_count, changed, skills_start, skills_end,
        improved, declined, unchanged, skill_names,
    ) -> None:
        self.empty_label.hide()
        self.scroll.show()
        while self.content_layout.count() > 1:
            item = self.content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        fio = " ".join(filter(None, (surname, name, patronymic)))

        summary = _Card()
        sv = QVBoxLayout(summary)
        sv.setContentsMargins(16, 12, 16, 12)
        title = QLabel(f"Динамика навыков: {fio} ({klass} класс)")
        title.setStyleSheet(f"font-size: 15px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        sv.addWidget(title)
        subtitle = QLabel(
            f"Период: {date_from} → {date_to}   |   Пройдено тестов: {tests_count}   |   "
            f"Навыков с изменениями: {len(changed)}"
        )
        subtitle.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        sv.addWidget(subtitle)
        badges = QHBoxLayout()
        for caption, value, color in (
            ("Улучшено", improved, Theme.PRIMARY),
            ("Ухудшено", declined, Theme.DANGER),
            ("Без изменений", unchanged, Theme.TEXT_MUTED),
        ):
            chip_frame, chip_value = summary_chip(caption, str(value), color)
            badges.addWidget(chip_frame)
        badges.addStretch()
        sv.addLayout(badges)
        self.content_layout.addWidget(summary)

        if not changed:
            placeholder = _Card()
            pv = QVBoxLayout(placeholder)
            label = QLabel("За выбранный период значимых изменений навыков нет")
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet(f"color: {Theme.TEXT_MUTED}; padding: 30px;")
            pv.addWidget(label)
            self.content_layout.addWidget(placeholder)
            return

        for skill_id, values in changed:
            start_val = skills_start.get(skill_id, 0)
            end_val = skills_end.get(skill_id, 0)
            diff = end_val - start_val
            if diff > 0.01:
                color, arrow = Theme.PRIMARY, "▲"
            elif diff < -0.01:
                color, arrow = Theme.DANGER, "▼"
            else:
                color, arrow = Theme.TEXT_MUTED, "▶"
            name = skill_names.get(skill_id, f"Навык {skill_id}")

            card = _Card()
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 10, 14, 8)
            header = QHBoxLayout()
            name_label = QLabel(name)
            name_label.setStyleSheet(f"font-weight: bold; font-size: 13px;")
            header.addWidget(name_label, 1)
            diff_label = QLabel(f"{start_val:.2f} → {end_val:.2f}  ({arrow}{diff:+.2f})")
            diff_label.setStyleSheet(f"font-weight: bold; font-size: 12px; color: {color};")
            header.addWidget(diff_label)
            card_layout.addLayout(header)

            import matplotlib.pyplot as plt

            fig = plt.Figure(figsize=(8.5, 1.4), dpi=85, facecolor=Theme.BG_PANEL)
            ax = fig.add_subplot(111)
            ax.set_facecolor(Theme.BG_PANEL)
            dates = [d for d, _v in values]
            vals = [v for _d, v in values]
            in_period = [
                (d, v) for d, v in zip(dates, vals) if date_from <= d <= date_to
            ]
            if in_period:
                p_dates, p_values = zip(*in_period)
                ax.plot(p_dates, p_values, marker="o", linewidth=2, color=color, markersize=5)
                ax.fill_between(p_dates, p_values, alpha=0.12, color=color)
            else:
                ax.plot(dates, vals, marker="o", linewidth=2, color="#94A3B8", markersize=4)
            ax.set_ylim(-0.05, 1.05)
            ax.grid(True, color=Theme.DIVIDER, linewidth=0.7)
            ax.tick_params(axis="x", rotation=45, labelsize=7, colors=Theme.TEXT_MUTED)
            ax.tick_params(axis="y", labelsize=7, colors=Theme.TEXT_MUTED)
            fig.tight_layout(pad=0.6)
            card_layout.addWidget(ChartCanvas(fig))
            self.content_layout.addWidget(card)


def _Card():
    from PySide6.QtWidgets import QFrame

    from app.ui_qt.common import apply_card

    frame = QFrame()
    apply_card(frame, 10)
    return frame


def _Combo():
    from PySide6.QtWidgets import QComboBox

    combo = QComboBox()
    combo.setStyleSheet(combo_style())
    # Выпадающий список растягивается под самую длинную строку,
    # а сам контрол не сужает текст (SizeAdjustPolicy).
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.view().setMinimumWidth(200)
    return combo
