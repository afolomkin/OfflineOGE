"""Раздел «Пользователи» Qt-админки.

Порт Tk-редактора `app/editors/students_editor.py`: таблица учеников
с фильтрами (поиск/класс/уч. год/ОГЭ), сводка, правка полей с сохранением,
переключение статуса «Сдаёт ОГЭ», удаление, добавление (анкета + очередь +
импорт из файла), пересчёт средних баллов.
"""

from __future__ import annotations

import os
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import settings_repo
from app.core.data_manager import read_students_from_db
from app.editors.student_import import ImportStudent, bulk_insert, parse_file
from app.ui_qt.common import apply_card, ask_yes_no, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    empty_state,
    page_background,
    summary_chip,
)
from app.ui_qt.theme import Theme


# Колонки таблицы: заголовок, ширина, редактируемая, выравнивание.
COLUMNS = (
    ("ID", 60, False, Qt.AlignCenter),
    ("Класс", 70, True, Qt.AlignCenter),
    ("Фамилия", 180, True, Qt.AlignLeft),
    ("Имя", 150, True, Qt.AlignLeft),
    ("Отчество", 170, True, Qt.AlignLeft),
    ("Ср. балл", 90, True, Qt.AlignCenter),
    ("Уровень", 80, True, Qt.AlignCenter),
    ("Уч. год", 110, True, Qt.AlignCenter),
    ("Школа", 220, True, Qt.AlignLeft),
    ("Сдаёт ОГЭ", 110, False, Qt.AlignCenter),
)

EDITABLE_ROWS_STYLES = f"""
    QTableWidget {{
        background-color: {Theme.BG_PANEL};
        alternate-background-color: {Theme.BG_CARD};
        border: none;
        gridline-color: {Theme.DIVIDER};
        color: {Theme.TEXT_PRIMARY};
        font-size: 12px;
    }}
    QTableWidget::item {{ padding: 4px 8px; }}
    QTableWidget::item:selected {{
        background-color: {Theme.PRIMARY_LIGHT};
        color: {Theme.TEXT_PRIMARY};
    }}
    QHeaderView::section {{
        background-color: {Theme.PRIMARY};
        color: white;
        border: none;
        border-right: 1px solid #93C5FD;
        padding: 7px 8px;
        font-size: 12px;
        font-weight: bold;
    }}
"""


_SECONDARY_QSS = f"""
    QPushButton {{
        background-color: {Theme.BG_CARD}; color: {Theme.TEXT_SECONDARY};
        border: 1px solid {Theme.BORDER}; border-radius: 8px;
        padding: 5px 10px; font-size: 13px;
    }}
    QPushButton:hover {{ background-color: {Theme.BORDER}; }}
"""


def _pbutton(text: str, bg: str, hover: str, compact: bool = False) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    button.setStyleSheet(
        btn_style(bg, hover)
        .replace("padding: 8px 14px", "padding: 5px 10px" if compact else "padding: 8px 14px")
    )
    return button


class StudentsPage(QWidget):
    """База учащихся: классы, учебный год, школа и статус ОГЭ."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self.students: list[dict] = []
        self._loading = False
        self._build_ui()
        self._load_data()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        # Шапка со сводкой и кнопкой сохранения.
        header = QFrame()
        apply_card(header, 14)
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 14, 20, 14)
        h.setSpacing(14)
        badge = QLabel()
        badge.setFixedSize(44, 44)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 12px;")
        try:
            from qtawesome import icon as qta_icon
            badge.setPixmap(qta_icon("fa5s.users", color=Theme.PRIMARY).pixmap(22, 22))
        except Exception:
            pass
        h.addWidget(badge)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t1 = QLabel("Пользователи")
        t1.setStyleSheet(f"font-size: 20px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        t2 = QLabel("База учащихся: классы, учебный год, школа и статус ОГЭ")
        t2.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_TERTIARY};")
        title_box.addWidget(t1)
        title_box.addWidget(t2)
        h.addLayout(title_box, 1)
        self.chip_total, self.chip_total_val = summary_chip("Всего", "0")
        self.chip_visible, self.chip_visible_val = summary_chip("Показано", "0")
        self.chip_exam, self.chip_exam_val = summary_chip("Сдают ОГЭ", "0", "#10B981")
        self.chip_avg, self.chip_avg_val = summary_chip("Средний балл", "0.00", "#F59E0B")
        for chip in (self.chip_total, self.chip_visible, self.chip_exam, self.chip_avg):
            h.addWidget(chip)
        self.save_btn = _pbutton("Сохранить изменения", Theme.PRIMARY, Theme.PRIMARY_HOVER)
        set_icon(self.save_btn, "fa5s.save", "white", 13)
        self.save_btn.clicked.connect(self._save_data)
        h.addWidget(self.save_btn)
        layout.addWidget(header)

        # Фильтры.
        filter_frame, frow = build_filter_card()
        frow.addWidget(QLabel("Поиск:"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("ФИО, класс, школа…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(220)
        self.search_entry.setStyleSheet(
            f"QLineEdit {{ background-color: {Theme.BG_PANEL}; border: 1px solid"
            f" {Theme.BORDER}; border-radius: 8px; padding: 4px 12px; font-size: 13px;"
            f" color: {Theme.TEXT_PRIMARY}; }} QLineEdit:focus {{ border-color:"
            f" {Theme.PRIMARY}; }}"
        )
        self.search_entry.textChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.search_entry)

        frow.addWidget(QLabel("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.class_combo)

        frow.addWidget(QLabel("Уч. год:"))
        self.year_combo = QComboBox()
        self.year_combo.setStyleSheet(combo_style())
        self.year_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.year_combo)

        frow.addWidget(QLabel("Экзамен:"))
        self.exam_combo = QComboBox()
        self.exam_combo.setStyleSheet(combo_style())
        self.exam_combo.addItems(["Все", "Сдающие ОГЭ", "Не сдающие"])
        self.exam_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.exam_combo)

        frow.addStretch()
        self.selected_label = QLabel("")
        self.selected_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        frow.addWidget(self.selected_label)
        clear_btn = _pbutton("Сбросить", Theme.BG_CARD, Theme.BORDER, compact=True)
        clear_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color:"
            f" {Theme.TEXT_SECONDARY}; border: 1px solid {Theme.BORDER};"
            f" border-radius: 8px; padding: 5px 10px; font-size: 13px; }}"
            f" QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        clear_btn.clicked.connect(self._clear_filters)
        frow.addWidget(clear_btn)
        layout.addWidget(filter_frame)

        # Действия.
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        add_btn = _pbutton("Добавить учеников", Theme.PRIMARY, Theme.PRIMARY_HOVER)
        set_icon(add_btn, "fa5s.user-plus", "white", 13)
        add_btn.clicked.connect(self._add_students)
        actions.addWidget(add_btn)

        del_btn = _pbutton("Удалить выбранных", "#EF4444", "#DC2626")
        set_icon(del_btn, "fa5s.trash-alt", "white", 13)
        del_btn.clicked.connect(self._delete_selected)
        actions.addWidget(del_btn)
        actions.addSpacing(6)

        exam_btn = _pbutton("Сдаёт ОГЭ", Theme.BG_CARD, Theme.BORDER, compact=True)
        exam_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: #B45309;"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px; padding: 5px 10px;"
            f" font-size: 13px; }} QPushButton:hover {{ background-color: #FEF3C7; }}"
        )
        exam_btn.clicked.connect(lambda: self._toggle_exam(1))
        actions.addWidget(exam_btn)
        unexam_btn = _pbutton("Снять отметку", Theme.BG_CARD, Theme.BORDER, compact=True)
        unexam_btn.setStyleSheet(exam_btn.styleSheet().replace("#B45309", Theme.TEXT_SECONDARY))
        unexam_btn.clicked.connect(lambda: self._toggle_exam(0))
        actions.addWidget(unexam_btn)
        actions.addSpacing(6)

        recalc_btn = None
        if _state.utils is not None and hasattr(_state.utils, "refresh_student_progress"):
            recalc_btn = _pbutton("Пересчитать ср. балл", Theme.BG_CARD, Theme.BORDER, compact=True)
            recalc_btn.setStyleSheet(_SECONDARY_QSS)
            recalc_btn.clicked.connect(self._recalc_averages)
            actions.addWidget(recalc_btn)

        refresh_btn = _pbutton("Обновить", Theme.BG_CARD, Theme.BORDER, compact=True)
        refresh_btn.setStyleSheet(_SECONDARY_QSS)
        set_icon(refresh_btn, "fa5s.sync-alt", Theme.TEXT_SECONDARY, 12)
        refresh_btn.clicked.connect(self._load_data)
        actions.addWidget(refresh_btn)
        actions.addStretch()
        layout.addLayout(actions)

        # Таблица.
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([c[0] for c in COLUMNS])
        self.table.setStyleSheet(EDITABLE_ROWS_STYLES)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setWordWrap(False)
        self.table.setSortingEnabled(True)
        header_view = self.table.horizontalHeader()
        header_view.setDefaultAlignment(Qt.AlignCenter)
        header_view.setHighlightSections(False)
        for col, (_title, width, _editable, _align) in enumerate(COLUMNS):
            mode = (
                QHeaderView.Stretch
                if _title in ("Фамилия", "Школа")
                else QHeaderView.Interactive
            )
            header_view.setSectionResizeMode(col, mode)
            if mode == QHeaderView.Interactive:
                self.table.setColumnWidth(col, width)
        self.table.itemSelectionChanged.connect(self._update_selected_label)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table, 1)

        self.empty_label = empty_state(
            "Ученики не найдены\nИзмените фильтры или добавьте учеников"
        )
        layout.addWidget(self.empty_label)
        self.empty_label.hide()

        hint = QLabel(
            "Двойной клик или Пробел — переключить статус «Сдаёт ОГЭ». "
            "Ctrl+A — выделить всех, Ctrl+S — сохранить. "
            "Изменения применяются кнопкой «Сохранить изменения»."
        )
        hint.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        layout.addWidget(hint)

        QShortcut(QKeySequence("Ctrl+S"), self, self._save_data)
        QShortcut(QKeySequence("Ctrl+A"), self.table, self.table.selectAll)
        QShortcut(QKeySequence(Qt.Key_Space), self.table, self._toggle_exam_selected)

    # ---------------------------------------------------------------- data
    def _default_year(self) -> str:
        year = ""
        try:
            year = settings_repo.get_current_academic_year(self.filepath)
        except Exception:
            year = ""
        if not year:
            year = str(getattr(_state, "current_academic_year", "") or "")
        return year.strip()

    def _load_data(self) -> None:
        self.students = read_students_from_db(os.path.join(self.filepath, "database.db"))
        self._rebuild_filter_values()
        self._populate()

    def _rebuild_filter_values(self) -> None:
        classes = sorted({str(s.get("klass", "")).strip() for s in self.students
                          if str(s.get("klass", "")).strip()})
        years = sorted(
            {str(s.get("academic_year", "")).strip() for s in self.students
             if str(s.get("academic_year", "")).strip()},
            reverse=True,
        )
        default_year = self._default_year()
        if default_year and default_year not in years:
            years.insert(0, default_year)

        for combo, values, first in (
            (self.class_combo, classes, "Все"),
            (self.year_combo, years, "Все"),
        ):
            combo.blockSignals(True)
            current = combo.currentText()
            combo.clear()
            combo.addItem(first)
            combo.addItems(values)
            if current and (current == first or current in values):
                combo.setCurrentText(current)
            elif combo is self.year_combo and default_year:
                combo.setCurrentText(default_year)
            combo.blockSignals(False)

    def _visible_students(self) -> list[dict]:
        query = self.search_entry.text().strip().lower()
        klass_f = self.class_combo.currentText()
        year_f = self.year_combo.currentText()
        exam_f = self.exam_combo.currentText()

        rows = []
        for s in self.students:
            klass = str(s.get("klass", "") or "")
            year = str(s.get("academic_year", "") or "")
            is_exam = int(s.get("is_exam", 0) or 0)
            if klass_f != "Все" and klass != klass_f:
                continue
            if year_f != "Все" and year != year_f:
                continue
            if exam_f == "Сдающие ОГЭ" and is_exam != 1:
                continue
            if exam_f == "Не сдающие" and is_exam != 0:
                continue
            if query:
                searchable = " ".join(
                    (
                        klass,
                        year,
                        str(s.get("lname", "") or ""),
                        str(s.get("fname", "") or ""),
                        str(s.get("och", "") or ""),
                        str(s.get("school", "") or ""),
                    )
                ).lower()
                if query not in searchable:
                    continue
            rows.append(s)
        return rows

    def _populate(self) -> None:
        rows = self._visible_students()
        self._loading = True
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, s in enumerate(rows):
            is_exam = int(s.get("is_exam", 0) or 0)
            avg = s.get("avg", 3.0)
            try:
                avg_text = f"{float(avg or 3.0):.2f}"
            except (TypeError, ValueError):
                avg_text = "3.00"
            values = (
                str(s.get("id", "") or ""),
                str(s.get("klass", "") or ""),
                str(s.get("lname", "") or ""),
                str(s.get("fname", "") or ""),
                str(s.get("och", "") or ""),
                avg_text,
                str(s.get("level", 0) or 0),
                str(s.get("academic_year", "") or ""),
                str(s.get("school", "") or ""),
                "✔ Да" if is_exam else "—",
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                _title, _w, editable, align = COLUMNS[col]
                item.setTextAlignment(align | Qt.AlignVCenter)
                item.setFlags(
                    Qt.ItemIsSelectable | Qt.ItemIsEnabled
                    | (Qt.ItemIsEditable if editable else Qt.NoItemFlags)
                )
                if not editable:
                    item.setData(Qt.UserRole, "locked")
                self.table.setItem(r, col, item)
        self.table.setSortingEnabled(True)
        self._loading = False
        self._update_badges(len(rows))
        self.empty_label.setVisible(not rows)
        self.table.setVisible(bool(rows))

    def _update_badges(self, visible: int) -> None:
        exam_count = sum(1 for s in self._visible_students() if int(s.get("is_exam", 0) or 0) == 1)
        values = []
        for s in self.students:
            try:
                values.append(float(str(s.get("avg", 0) or 0).replace(",", ".")))
            except (TypeError, ValueError):
                pass
        average = sum(values) / len(values) if values else 0.0
        self.chip_total_val.setText(str(len(self.students)))
        self.chip_visible_val.setText(str(visible))
        self.chip_exam_val.setText(str(exam_count))
        self.chip_avg_val.setText(f"{average:.2f}")

    def _update_selected_label(self) -> None:
        n = len(self.table.selectionModel().selectedRows())
        self.selected_label.setText(f"Выбрано: {n}" if n else "")

    # ------------------------------------------------------------ handlers
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        """Правка поля таблицы сразу попадает в self.students (до «Сохранить»)."""
        if self._loading or item.data(Qt.UserRole) == "locked":
            return
        row = item.row()
        col = item.column()
        selected = self.table.selectionModel().selectedRows()
        # При сортировке строка таблицы ≠ позиция в списке — ищем по ID.
        id_item = self.table.item(row, 0)
        if id_item is None:
            return
        student = self._student_by_id(id_item.text())
        if student is None:
            return
        key_by_col = {1: "klass", 2: "lname", 3: "fname", 4: "och",
                      5: "avg", 6: "level", 7: "academic_year", 8: "school"}
        key = key_by_col.get(col)
        if key is None:
            return
        text = item.text().strip()
        if key in ("avg", "level"):
            try:
                student[key] = float(text.replace(",", ".")) if key == "avg" else int(float(text or 0))
            except ValueError:
                return
        else:
            student[key] = text

    def _student_by_id(self, sid: str) -> dict | None:
        for s in self.students:
            if str(s.get("id", "")) == sid:
                return s
        return None

    def _selected_students(self) -> list[dict]:
        result = []
        for index in self.table.selectionModel().selectedRows():
            id_item = self.table.item(index.row(), 0)
            if id_item is None:
                continue
            student = self._student_by_id(id_item.text())
            if student is not None:
                result.append(student)
        return result

    def _on_double_click(self, index) -> None:
        if index.column() == 9:
            self._toggle_exam_selected()

    def _toggle_exam_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        students = self._selected_students()
        if not students:
            return
        # Если в выделении есть и да, и нет — выставляем «да» (как Тк: toggle).
        values = {int(s.get("is_exam", 0) or 0) for s in students}
        new_val = 0 if values == {1} else 1
        self._toggle_exam(new_val)

    def _toggle_exam(self, new_val: int) -> None:
        students = self._selected_students()
        if not students:
            return
        try:
            conn = sqlite3.connect(os.path.join(self.filepath, "database.db"))
            cur = conn.cursor()
            for s in students:
                sid = int(s["id"])
                s["is_exam"] = new_val
                cur.execute("UPDATE students SET is_exam=? WHERE id=?", (new_val, sid))
            conn.commit()
            conn.close()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось обновить статус: {exc}")
            return
        self._loading = True
        for index in self.table.selectionModel().selectedRows():
            item = self.table.item(index.row(), 9)
            if item is not None:
                item.setText("✔ Да" if new_val else "—")
        self._loading = False
        self._update_badges(self.table.rowCount())

    def _save_data(self) -> None:
        """Синхронизирует self.students (с правками таблицы) с базой."""
        try:
            conn = sqlite3.connect(os.path.join(self.filepath, "database.db"))
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(students)")
            existing_cols = {row[1] for row in cur.fetchall()}
            if "academic_year" not in existing_cols:
                cur.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
            if "school" not in existing_cols:
                cur.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")
            if "is_exam" not in existing_cols:
                cur.execute("ALTER TABLE students ADD COLUMN is_exam INTEGER NOT NULL DEFAULT 0")

            existing_ids = {int(r[0]) for r in cur.execute("SELECT id FROM students").fetchall()}
            seen_ids = set()
            for s in self.students:
                klass = str(s.get("klass", "") or "").strip()
                lname = str(s.get("lname", "") or "").strip()
                fname = str(s.get("fname", "") or "").strip()
                och = str(s.get("och", "") or "").strip()
                ay = str(s.get("academic_year", "") or "").strip()
                school = str(s.get("school", "") or "").strip()
                try:
                    is_exam = int(s.get("is_exam", 0) or 0)
                except (TypeError, ValueError):
                    is_exam = 0
                try:
                    avg = float(str(s.get("avg", 0) or 0).replace(",", "."))
                except (TypeError, ValueError):
                    avg = 0.0
                try:
                    level = int(str(s.get("level", 0) or 0))
                except (TypeError, ValueError):
                    level = 0
                raw_id = str(s.get("id", "") or "").strip()
                if not raw_id:
                    cur.execute(
                        "INSERT INTO students (klass, lname, fname, och, avg, level, skills,"
                        " academic_year, school, is_exam) VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)",
                        (klass, lname, fname, och, avg, level, ay, school, is_exam),
                    )
                    seen_ids.add(int(cur.lastrowid))
                else:
                    sid = int(raw_id)
                    seen_ids.add(sid)
                    if sid in existing_ids:
                        cur.execute(
                            "UPDATE students SET klass=?, lname=?, fname=?, och=?, avg=?,"
                            " level=?, academic_year=?, school=?, is_exam=? WHERE id=?",
                            (klass, lname, fname, och, avg, level, ay, school, is_exam, sid),
                        )
                    else:
                        cur.execute(
                            "INSERT INTO students (id, klass, lname, fname, och, avg, level,"
                            " skills, academic_year, school, is_exam)"
                            " VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)",
                            (sid, klass, lname, fname, och, avg, level, ay, school, is_exam),
                        )
            for sid in existing_ids - seen_ids:
                cur.execute("DELETE FROM students WHERE id=?", (sid,))
            conn.commit()
            conn.close()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))
            return
        QMessageBox.information(self, "Сохранено", "Данные учеников сохранены в database.db.")
        self._load_data()

    def _delete_selected(self) -> None:
        students = self._selected_students()
        if not students:
            QMessageBox.warning(
                self, "Не выбрано",
                "Выберите одного или нескольких учеников в таблице для удаления.",
            )
            return
        names = [f"{s.get('lname', '')} {s.get('fname', '')}".strip() for s in students]
        preview = "\n".join(names[:10])
        if len(names) > 10:
            preview += f"\n... и ещё {len(names) - 10}"
        if not ask_yes_no(
            self, "Подтверждение удаления",
            f"Удалить {len(names)} уч. из базы данных?\n\n{preview}",
            yes_text="Удалить",
        ):
            return
        try:
            conn = sqlite3.connect(os.path.join(self.filepath, "database.db"))
            cur = conn.cursor()
            ids = [int(s["id"]) for s in students if str(s.get("id", "")).strip()]
            if ids:
                placeholders = ",".join("?" * len(ids))
                cur.execute(f"DELETE FROM students WHERE id IN ({placeholders})", ids)
            conn.commit()
            conn.close()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        self._load_data()

    def _recalc_averages(self) -> None:
        if _state.utils is None or not hasattr(_state.utils, "refresh_student_progress"):
            return
        try:
            _state.utils.refresh_student_progress()
            self._load_data()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось пересчитать средний балл:\n{exc}")

    def _clear_filters(self) -> None:
        self.search_entry.clear()
        self.class_combo.setCurrentText("Все")
        default_year = self._default_year()
        self.year_combo.setCurrentText(default_year if default_year else "Все")
        self.exam_combo.setCurrentText("Все")

    def _add_students(self) -> None:
        dialog = AddStudentsDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.inserted:
            self._load_data()
            QMessageBox.information(self, "Готово", f"Добавлено и сохранено: {dialog.inserted} уч.")


class AddStudentsDialog(QDialog):
    """Добавление учеников: анкета + очередь + импорт из файла.

    Заменяет и Tk-диалог «Добавление учеников», и Tk ImportPreviewWindow:
    обе очереди попадают в один список и вносятся одним bulk_insert.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Добавление учеников")
        self.resize(1100, 680)
        self.inserted = 0
        self.pending: list[dict] = []
        self.db_path = os.path.join(_state.filepath, "database.db")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        t1 = QLabel("Добавление новых учеников")
        t1.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        t2 = QLabel("Заполните анкету слева и добавьте учеников в список перед сохранением")
        t2.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_TERTIARY};")
        title_box.addWidget(t1)
        title_box.addWidget(t2)
        header.addLayout(title_box, 1)
        self.pending_badge = QLabel("В списке: 0 учеников")
        self.pending_badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY};"
            "border-radius: 8px; padding: 6px 14px; font-weight: bold; font-size: 12px;"
        )
        header.addWidget(self.pending_badge)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(10)

        # Анкета.
        form_card = QFrame()
        apply_card(form_card)
        form = QVBoxLayout(form_card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setSpacing(6)
        ft = QLabel("Анкета ученика")
        ft.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        form.addWidget(ft)

        existing_classes = sorted(
            {
                str(s.get("klass", "")).strip()
                for s in read_students_from_db(self.db_path)
                if str(s.get("klass", "")).strip()
            }
        )

        self.class_combo = QComboBox()
        self.class_combo.setEditable(True)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.addItems(existing_classes)
        self.year_edit = QLineEdit(str(getattr(_state, "current_academic_year", "") or ""))
        self.school_edit = QLineEdit(str(getattr(_state, "current_school", "") or ""))
        self.lname_edit = QLineEdit()
        self.fname_edit = QLineEdit()
        self.och_edit = QLineEdit()
        for label_text, widget in (
            ("Класс *", self.class_combo),
            ("Фамилия *", self.lname_edit),
            ("Имя *", self.fname_edit),
            ("Отчество *", self.och_edit),
            ("Учебный год", self.year_edit),
            ("Школа", self.school_edit),
        ):
            cap = QLabel(label_text)
            cap.setStyleSheet(f"font-weight: bold; font-size: 12px; color: {Theme.TEXT_PRIMARY};")
            form.addWidget(cap)
            widget.setStyleSheet(
                f"QLineEdit, QComboBox {{ border: 1px solid {Theme.BORDER};"
                f" border-radius: 8px; padding: 5px 10px; font-size: 13px;"
                f" background: {Theme.BG_PANEL}; color: {Theme.TEXT_PRIMARY}; }}"
            )
            form.addWidget(widget)

        self.form_status = QLabel("")
        self.form_status.setStyleSheet(f"font-size: 11px; color: {Theme.DANGER};")
        form.addWidget(self.form_status)

        add_btn = QPushButton("Добавить в список →")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        add_btn.clicked.connect(self._add_to_list)
        form.addWidget(add_btn)
        form.addStretch()
        body.addWidget(form_card, 0)

        # Очередь.
        list_card = QFrame()
        apply_card(list_card)
        list_layout = QVBoxLayout(list_card)
        list_layout.setContentsMargins(14, 12, 14, 12)
        list_layout.setSpacing(8)
        lt = QLabel("Подготовленные записи к внесению")
        lt.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};")
        list_layout.addWidget(lt)

        self.pending_table = QTableWidget(0, 7)
        self.pending_table.setHorizontalHeaderLabels(
            ["№", "Класс", "Фамилия", "Имя", "Отчество", "Уч. год", "Школа"]
        )
        self.pending_table.verticalHeader().setVisible(False)
        self.pending_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.pending_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.pending_table.setAlternatingRowColors(True)
        self.pending_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        list_layout.addWidget(self.pending_table, 1)

        btns = QHBoxLayout()
        import_btn = QPushButton("Импорт из файла")
        import_btn.setCursor(Qt.PointingHandCursor)
        import_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        import_btn.clicked.connect(self._import_file)
        btns.addWidget(import_btn)
        del_one = QPushButton("Удалить выбранного")
        del_one.setCursor(Qt.PointingHandCursor)
        del_one.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: {Theme.TEXT_PRIMARY};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 9px; padding: 8px 14px;"
            f" font-size: 14px; }} QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        del_one.clicked.connect(self._delete_pending)
        btns.addWidget(del_one)
        clear_btn = QPushButton("Очистить список")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setStyleSheet(del_one.styleSheet())
        clear_btn.clicked.connect(self._clear_pending)
        btns.addWidget(clear_btn)
        btns.addStretch()
        list_layout.addLayout(btns)
        body.addWidget(list_card, 1)
        layout.addLayout(body, 1)

        footer = QHBoxLayout()
        note = QLabel("Ученики из списка будут внесены в общую таблицу по нажатию кнопки справа.")
        note.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        footer.addWidget(note, 1)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(
            f"QPushButton {{ background-color: {Theme.BG_CARD}; color: {Theme.TEXT_PRIMARY};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 9px; padding: 8px 14px;"
            f" font-size: 14px; }} QPushButton:hover {{ background-color: {Theme.BORDER}; }}"
        )
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        self.commit_btn = QPushButton("Внести в общую таблицу (0)")
        self.commit_btn.setCursor(Qt.PointingHandCursor)
        self.commit_btn.setStyleSheet(btn_style("#10B981", "#059669"))
        self.commit_btn.clicked.connect(self._commit)
        footer.addWidget(self.commit_btn)
        layout.addLayout(footer)

        self.lname_edit.setFocus()

    # ---------------------------------------------------------- helpers
    def _form_record(self, show_error: bool = True) -> dict | None:
        klass = self.class_combo.currentText().strip()
        lname = self.lname_edit.text().strip()
        fname = self.fname_edit.text().strip()
        och = self.och_edit.text().strip()
        if not (klass and lname and fname and och):
            if show_error:
                self.form_status.setText("Заполните класс, фамилию, имя и отчество.")
                self.form_status.setStyleSheet(f"font-size: 11px; color: {Theme.DANGER};")
            return None
        self.form_status.setText("")
        return {
            "Класс": klass, "Фамилия": lname, "Имя": fname, "Отчество": och,
            "Уч. год": self.year_edit.text().strip(),
            "Школа": self.school_edit.text().strip(),
        }

    def _add_to_list(self) -> None:
        record = self._form_record()
        if record is None:
            return
        self.pending.append(record)
        self.lname_edit.clear()
        self.fname_edit.clear()
        self.och_edit.clear()
        self.form_status.setText(f"{record['Фамилия']} {record['Имя']} добавлен в список.")
        self.form_status.setStyleSheet(f"font-size: 11px; color: #059669;")
        self._refresh_pending()
        self.lname_edit.setFocus()

    def _refresh_pending(self) -> None:
        self.pending_table.setRowCount(len(self.pending))
        for r, rec in enumerate(self.pending):
            values = (
                str(r + 1), rec["Класс"], rec["Фамилия"], rec["Имя"],
                rec["Отчество"], rec["Уч. год"], rec["Школа"],
            )
            for c, value in enumerate(values):
                item = QTableWidgetItem(value)
                if c in (0, 1, 5):
                    item.setTextAlignment(Qt.AlignCenter)
                self.pending_table.setItem(r, c, item)
        count = len(self.pending)
        self.pending_badge.setText(f"В списке: {count} учеников")
        self.commit_btn.setText(f"Внести в общую таблицу ({count})")

    def _delete_pending(self) -> None:
        rows = self.pending_table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.warning(self, "Предупреждение",
                                "Выберите запись в списке для удаления.")
            return
        for index in sorted((i.row() for i in rows), reverse=True):
            if 0 <= index < len(self.pending):
                self.pending.pop(index)
        self._refresh_pending()

    def _clear_pending(self) -> None:
        if not self.pending:
            return
        if ask_yes_no(self, "Подтверждение", "Очистить весь подготовленный список?"):
            self.pending.clear()
            self._refresh_pending()

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите файл с учениками для импорта", "",
            "Все поддерживаемые форматы (*.xlsx *.csv *.txt *.tsv);;"
            "Книги Excel (*.xlsx);;Файлы CSV (*.csv);;Текстовые файлы (*.txt *.tsv)",
        )
        if not path:
            return
        result = parse_file(path)
        if result.parse_errors and not result.students:
            QMessageBox.critical(
                self, "Ошибка чтения",
                "Не удалось прочитать файл:\n" + "\n".join(result.parse_errors[:5]),
            )
            return
        if not result.students:
            QMessageBox.information(self, "Пустой файл", "В файле не найдено записей учеников.")
            return

        default_year = self.year_edit.text().strip() or str(getattr(_state, "current_academic_year", "") or "")
        default_school = self.school_edit.text().strip() or str(getattr(_state, "current_school", "") or "")
        default_klass = self.class_combo.currentText().strip()

        imported = []
        for st in result.students:
            imported.append({
                "Класс": st.klass.strip() or default_klass,
                "Фамилия": st.lname.strip(),
                "Имя": st.fname.strip(),
                "Отчество": st.och.strip(),
                "Уч. год": st.academic_year.strip() or default_year,
                "Школа": st.school.strip() or default_school,
            })

        if self.pending:
            box = QMessageBox(self)
            box.setWindowTitle("Импорт записей")
            box.setText(
                f"Найдено {len(imported)} учеников в файле.\n\n"
                "«Добавить» — добавить к текущему списку.\n"
                "«Заменить» — заменить текущий список.\n"
                "«Отмена» — отменить действие."
            )
            add_btn = box.addButton("Добавить", QMessageBox.YesRole)
            replace_btn = box.addButton("Заменить", QMessageBox.NoRole)
            box.addButton("Отмена", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is add_btn:
                self.pending.extend(imported)
            elif clicked is replace_btn:
                self.pending = imported
            else:
                return
        else:
            self.pending.extend(imported)

        self._refresh_pending()
        self.form_status.setText(f"Загружено {len(imported)} уч. из файла.")
        self.form_status.setStyleSheet("font-size: 11px; color: #059669;")

    def _commit(self) -> None:
        uncommitted = self._form_record(show_error=False)
        if uncommitted:
            self.pending.append(uncommitted)
        if not self.pending:
            QMessageBox.warning(self, "Пустой список",
                                "Добавьте хотя бы одного ученика в список перед внесением.")
            return
        students = [
            ImportStudent(
                klass=r["Класс"], lname=r["Фамилия"], fname=r["Имя"],
                och=r["Отчество"], academic_year=r["Уч. год"], school=r["Школа"],
            )
            for r in self.pending
        ]
        try:
            self.inserted = bulk_insert(self.db_path, students)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка записи",
                                 f"Не удалось сохранить учеников в базу данных:\n{exc}")
            return
        self.accept()
