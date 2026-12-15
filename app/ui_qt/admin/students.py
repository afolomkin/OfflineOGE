"""Раздел «Пользователи» Qt-админки.

Порт Tk-редактора `app/editors/students_editor.py`: таблица учеников
с фильтрами (поиск/класс/уч. год/ОГЭ), сводка, правка полей с сохранением,
переключение статуса «Сдаёт ОГЭ», удаление, добавление (анкета + очередь +
импорт из файла), пересчёт средних баллов.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import db_guard, db_write, ref_cache, settings_repo
from app.core.action_log import log_action
from app.core.data_manager import read_students_from_db
from app.core.db_pool import DEFAULT_TIMEOUT, get_connection
from app.editors.student_import import ImportStudent, bulk_insert, parse_file
from app.ui_qt.common import ask_yes_no
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.widgets import (
    Card,
    filter_label,
    fit_table_columns,
    make_button,
    make_table,
    remove_window_close_button,
)
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    empty_state,
    page_background,
    summary_chip,
)
from app.ui_qt.student.teacher_card import StudentCardDialog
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

#: Потолок среднего балла: ``avg`` хранит среднюю оценку по 5-балльной шкале.
MAX_AVG_SCORE = 5.0


class StudentsPage(QWidget):
    """База учащихся: классы, учебный год, школа и статус ОГЭ."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self.students: list[dict] = []
        self._loading = False
        # Снимок id на момент открытия страницы: строки, появившиеся в базе
        # позже (например, из другого окна), удалять нельзя — страница их
        # просто не видела.
        self._initial_ids: set[int] = set()
        self._snapshot_taken = False
        self._build_ui()
        self._load_data()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        # Шапка со сводкой и кнопкой сохранения.
        header = build_header(
            "Пользователи",
            "База учащихся: классы, учебный год, школа и статус ОГЭ",
            "fa5s.users",
        )
        h = header.layout()
        self.chip_total, self.chip_total_val = summary_chip("Всего", "0")
        self.chip_visible, self.chip_visible_val = summary_chip("Показано", "0")
        self.chip_exam, self.chip_exam_val = summary_chip("Сдают ОГЭ", "0", "#10B981")
        self.chip_avg, self.chip_avg_val = summary_chip("Средний балл", "0.00", "#F59E0B")
        for chip in (self.chip_total, self.chip_visible, self.chip_exam, self.chip_avg):
            h.addWidget(chip)
        self.save_btn = make_button(
            "Сохранить изменения", "primary", icon="fa5s.save"
        )
        self.save_btn.clicked.connect(self._save_data)
        h.addWidget(self.save_btn)
        layout.addWidget(header)

        # Фильтры.
        filter_frame, frow = build_filter_card()
        frow.addWidget(filter_label("Поиск:"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("ФИО, класс, школа…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(220)
        self.search_entry.textChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.search_entry)

        frow.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(110)
        self.class_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.class_combo)

        frow.addWidget(filter_label("Уч. год:"))
        self.year_combo = QComboBox()
        self.year_combo.setMinimumWidth(120)
        self.year_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.year_combo)

        frow.addWidget(filter_label("Экзамен:"))
        self.exam_combo = QComboBox()
        self.exam_combo.setMinimumWidth(140)
        self.exam_combo.addItems(["Все", "Сдающие ОГЭ", "Не сдающие"])
        self.exam_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.exam_combo)

        frow.addStretch()
        self.selected_label = QLabel("")
        self.selected_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        frow.addWidget(self.selected_label)
        clear_btn = make_button("Сбросить", "secondary", icon="fa5s.undo", height=30)
        clear_btn.clicked.connect(self._clear_filters)
        frow.addWidget(clear_btn)
        layout.addWidget(filter_frame)

        # Действия.
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        add_btn = make_button(
            "Добавить учеников", "primary", icon="fa5s.user-plus"
        )
        add_btn.clicked.connect(self._add_students)
        actions.addWidget(add_btn)

        card_btn = make_button(
            "Карточка ученика", "secondary", icon="fa5s.id-card"
        )
        card_btn.setToolTip(
            "Прогресс, навыки, достижения, письмо и цель класса для выбранного ученика"
        )
        card_btn.clicked.connect(self._open_student_card)
        actions.addWidget(card_btn)

        del_btn = make_button(
            "Удалить выбранных", "danger", icon="fa5s.trash-alt"
        )
        del_btn.clicked.connect(self._delete_selected)
        actions.addWidget(del_btn)
        actions.addSpacing(6)

        exam_btn = make_button(
            "Сдаёт ОГЭ", "success", icon="fa5s.check", height=30
        )
        exam_btn.clicked.connect(lambda: self._toggle_exam(1))
        actions.addWidget(exam_btn)
        unexam_btn = make_button("Снять отметку", "secondary", height=30)
        unexam_btn.clicked.connect(lambda: self._toggle_exam(0))
        actions.addWidget(unexam_btn)
        actions.addSpacing(6)

        if _state.utils is not None and hasattr(_state.utils, "refresh_student_progress"):
            recalc_btn = make_button(
                "Пересчитать ср. балл", "secondary", icon="fa5s.calculator", height=30
            )
            recalc_btn.clicked.connect(self._recalc_averages)
            actions.addWidget(recalc_btn)

        refresh_btn = make_button(
            "Обновить", "secondary", icon="fa5s.sync-alt", height=30
        )
        refresh_btn.clicked.connect(self._load_data)
        actions.addWidget(refresh_btn)
        actions.addStretch()
        layout.addLayout(actions)

        # Таблица.
        self.table = make_table([c[0] for c in COLUMNS])
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
        )
        self.table.setSortingEnabled(True)
        header_view = self.table.horizontalHeader()
        header_view.setStretchLastSection(False)
        for col, (_title, width, _editable, _align) in enumerate(COLUMNS):
            header_view.setSectionResizeMode(col, QHeaderView.Interactive)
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
            "«Карточка ученика» — прогресс, навыки, достижения и письмо. "
            "Ctrl+A — выделить всех, Ctrl+S — сохранить. "
            "Изменения применяются кнопкой «Сохранить изменения»."
        )
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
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
        if not self._snapshot_taken:
            self._initial_ids = self._student_ids(self.students)
            self._snapshot_taken = True
        self._rebuild_filter_values()
        self._populate()

    @staticmethod
    def _student_ids(students: list[dict]) -> set[int]:
        """id учеников из списка; строки без id пропускаются."""
        ids: set[int] = set()
        for s in students:
            raw_id = str(s.get("id", "") or "").strip()
            if not raw_id:
                continue
            try:
                ids.add(int(raw_id))
            except (TypeError, ValueError):
                continue
        return ids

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
            elif combo is self.class_combo and not current:
                from app.stats.scope import pick_default_class
                default_cls = pick_default_class(values)
                if default_cls:
                    combo.setCurrentText(default_cls)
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
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        flags = [
            Qt.ItemIsSelectable | Qt.ItemIsEnabled
            | (Qt.ItemIsEditable if editable else Qt.NoItemFlags)
            for _title, _w, editable, _align in COLUMNS
        ]
        alignments = [align | Qt.AlignVCenter for _t, _w, _e, align in COLUMNS]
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
                item.setTextAlignment(alignments[col])
                item.setFlags(flags[col])
                if not COLUMNS[col][2]:
                    item.setData(Qt.UserRole, "locked")
                self.table.setItem(r, col, item)
        self.table.setUpdatesEnabled(True)
        self.table.setSortingEnabled(True)
        self._loading = False
        self._update_badges(len(rows), rows)
        self.empty_label.setVisible(not rows)
        self.table.setVisible(bool(rows))
        if rows:
            fit_table_columns(self.table, min_width=60, max_width=300, fill_column=2)

    def _update_badges(self, visible: int, visible_rows: list[dict]) -> None:
        exam_count = sum(
            1 for s in visible_rows if int(s.get("is_exam", 0) or 0) == 1
        )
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
            value = self._parsed_number(key, text)
            if value is None:
                # Мусор в ячейке не должен уходить в базу: возвращаем
                # прежнее значение из self.students и говорим об этом.
                self._restore_cell(item, student.get(key, 0), key)
                QMessageBox.warning(
                    self,
                    "Некорректное значение",
                    (
                        f"Ср. балл должен быть числом от 0 до {MAX_AVG_SCORE:g}."
                        if key == "avg"
                        else "Уровень должен быть целым числом от 0 до 3."
                    ),
                )
                return
            student[key] = value
        else:
            student[key] = text

    @staticmethod
    def _parsed_number(key: str, text: str):
        """Проверяет ввод «Ср. балл» / «Уровень».

        Возвращает число в допустимом диапазоне или ``None``, если ввод
        некорректен: ``avg`` — средняя оценка 0..5, ``level`` — 0..3.
        """
        if key == "avg":
            try:
                value = float(text.replace(",", "."))
            except (TypeError, ValueError):
                return None
            if value < 0 or value > MAX_AVG_SCORE:
                return None
            return value
        try:
            value = int(float(text or 0))
        except (TypeError, ValueError):
            return None
        if value < 0 or value > 3:
            return None
        return value

    def _restore_cell(self, item: QTableWidgetItem, previous, key: str) -> None:
        """Возвращает в ячейку прежнее значение без повторной обработки."""
        self._loading = True
        try:
            if key == "avg":
                item.setText(f"{float(previous or 0):.2f}")
            else:
                item.setText(str(int(float(previous or 0))))
        finally:
            self._loading = False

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

    def _open_student_card(self) -> None:
        """Открывает карточку прогресса выбранного ученика."""
        students = self._selected_students()
        if len(students) != 1:
            QMessageBox.information(
                self,
                "Выберите ученика",
                "Для карточки выберите ровно одного ученика в таблице.",
            )
            return
        try:
            student_id = int(students[0].get("id") or 0)
        except (TypeError, ValueError):
            student_id = 0
        if student_id <= 0:
            return
        dialog = StudentCardDialog(student_id, self)
        dialog.exec()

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
        db_file = os.path.join(self.filepath, "database.db")
        data_dir = db_write.data_dir_of(db_file)
        ids = [int(s["id"]) for s in students]

        def _action() -> None:
            with db_write.transaction(db_file) as conn:
                conn.executemany(
                    "UPDATE students SET is_exam=? WHERE id=?",
                    [(new_val, sid) for sid in ids],
                )

        ok, result = run_db_write(
            self,
            "Сохранение статуса «Сдаёт ОГЭ»…",
            _action,
            base_path=data_dir,
            title="Статус «Сдаёт ОГЭ»",
        )
        if not ok:
            QMessageBox.critical(
                self,
                "Ошибка",
                f"Не удалось обновить статус: {db_write.explain(result, data_dir)}",
            )
            return
        # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
        ref_cache.invalidate(db_file)
        for s in students:
            s["is_exam"] = new_val
        names = [
            f"{s.get('lname', '')} {s.get('fname', '')}".strip()
            for s in students[:20]
        ]
        suffix = "" if len(students) <= 20 else f" и ещё {len(students) - 20}"
        log_action(
            "Статус «Сдаёт ОГЭ» "
            + ("включён: " if new_val else "выключен: ")
            + ", ".join(names)
            + suffix
        )
        self._loading = True
        for index in self.table.selectionModel().selectedRows():
            item = self.table.item(index.row(), 9)
            if item is not None:
                item.setText("✔ Да" if new_val else "—")
        self._loading = False
        self._update_badges(self.table.rowCount(), self._visible_students())

    def _save_data(self) -> None:
        """Синхронизирует self.students (с правками таблицы) с базой."""
        conn = None
        try:
            # Весь цикл записи вместе с commit():
            # на сетевой папке он законно длится минуты.
            with db_guard.long_operation("сохранение списка учеников"):
                # Запись в students: ждём освобождения базы.
                conn = get_connection(
                    os.path.join(self.filepath, "database.db"), timeout=DEFAULT_TIMEOUT
                )
                cur = conn.cursor()
                cur.execute("PRAGMA table_info(students)")
                existing_cols = {row[1] for row in cur.fetchall()}
                altered = False
                if "academic_year" not in existing_cols:
                    cur.execute("ALTER TABLE students ADD COLUMN academic_year TEXT NOT NULL DEFAULT ''")
                    altered = True
                if "school" not in existing_cols:
                    cur.execute("ALTER TABLE students ADD COLUMN school TEXT NOT NULL DEFAULT ''")
                    altered = True
                if "is_exam" not in existing_cols:
                    cur.execute("ALTER TABLE students ADD COLUMN is_exam INTEGER NOT NULL DEFAULT 0")
                    altered = True
                # Добавление колонок фиксируем сразу: иначе окно
                # подтверждения удаления ниже висело бы поверх блокировки
                # записи, и другие копии не смогли бы сохранить данные.
                if altered:
                    conn.commit()

                existing_ids = {int(r[0]) for r in cur.execute("SELECT id FROM students").fetchall()}
                old_rows = cur.execute(
                    "SELECT id, klass, lname, fname, och, avg, level,"
                    " academic_year, school, is_exam FROM students"
                ).fetchall()
                old_map = {
                    int(row[0]): (
                        str(row[1] or ""),
                        str(row[2] or ""),
                        str(row[3] or ""),
                        str(row[4] or ""),
                        round(float(row[5] or 0), 6),
                        int(row[6] or 0),
                        str(row[7] or ""),
                        str(row[8] or ""),
                        int(row[9] or 0),
                    )
                    for row in old_rows
                }
                seen_ids = set()
                # Кандидаты на удаление: строки базы, которых нет в текущем
                # списке страницы. Подтверждение спрашиваем до первых записей,
                # чтобы не держать блокировку базы на время диалога.
                candidate_ids = existing_ids - self._student_ids(self.students)
                # Удаляем только тех, кто был в снимке при открытии страницы.
                candidate_ids &= self._initial_ids
                approved_removed: set[int] = set()
                if candidate_ids:
                    placeholders = ",".join("?" * len(candidate_ids))
                    preview_rows = cur.execute(
                        "SELECT lname, fname, klass FROM students "
                        f"WHERE id IN ({placeholders})",
                        tuple(candidate_ids),
                    ).fetchall()
                    preview_names = [
                        f"{row[0]} {row[1]} ({row[2]})".strip()
                        for row in preview_rows
                    ]
                    preview_text = "\n".join(preview_names[:10])
                    if len(preview_names) > 10:
                        preview_text += f"\n… и ещё {len(preview_names) - 10}"
                    if ask_yes_no(
                        self,
                        "Удаление учеников",
                        f"В базе есть ученики ({len(candidate_ids)}), которых нет в "
                        f"списке страницы:\n\n{preview_text}\n\nУдалить их?",
                        yes_text="Удалить",
                    ):
                        approved_removed = set(candidate_ids)
                added_names: list[str] = []
                updated_names: list[str] = []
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
                        added_names.append(f"{lname} {fname} ({klass})".strip())
                    else:
                        sid = int(raw_id)
                        seen_ids.add(sid)
                        if sid in existing_ids:
                            new_values = (
                                klass, lname, fname, och, round(avg, 6), level,
                                ay, school, is_exam,
                            )
                            if old_map.get(sid) != new_values:
                                updated_names.append(f"{lname} {fname} ({klass})".strip())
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
                removed_ids = existing_ids - seen_ids
                # Без подтверждения и без снимка страницы не удаляем: строки
                # могли добавить из другого окна уже после открытия раздела.
                removed_ids &= approved_removed
                removed_names: list[str] = []
                if removed_ids:
                    placeholders = ",".join("?" * len(removed_ids))
                    removed_names = [
                        f"{row[0]} {row[1]} ({row[2]})".strip()
                        for row in cur.execute(
                            "SELECT lname, fname, klass FROM students "
                            f"WHERE id IN ({placeholders})",
                            tuple(removed_ids),
                        ).fetchall()
                    ]
                for sid in removed_ids:
                    cur.execute("DELETE FROM students WHERE id=?", (sid,))
                conn.commit()
                # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
                ref_cache.invalidate(os.path.join(self.filepath, "database.db"))
        except Exception as exc:
            if conn is not None:
                # Без отката пул вернул бы соединение с открытой
                # транзакцией, а она держит замок записи для всех копий.
                try:
                    conn.rollback()
                except Exception:
                    pass
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))
            return
        parts = []
        if added_names:
            parts.append(f"добавлено {len(added_names)}: " + ", ".join(added_names[:10]))
        if updated_names:
            parts.append(
                f"изменено {len(updated_names)}: "
                + ", ".join(updated_names[:10])
            )
        if removed_names:
            parts.append(
                f"удалено {len(removed_names)}: " + ", ".join(removed_names[:10])
            )
        if parts:
            log_action("Сохранены данные учеников: " + "; ".join(parts))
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
        db_file = os.path.join(self.filepath, "database.db")
        data_dir = db_write.data_dir_of(db_file)
        ids = [int(s["id"]) for s in students if str(s.get("id", "")).strip()]

        def _action() -> None:
            if not ids:
                return
            placeholders = ",".join("?" * len(ids))
            with db_write.transaction(db_file) as conn:
                conn.execute(
                    f"DELETE FROM students WHERE id IN ({placeholders})", ids
                )

        ok, result = run_db_write(
            self,
            "Удаление учеников…",
            _action,
            base_path=data_dir,
            title="Удаление учеников",
        )
        if not ok:
            QMessageBox.critical(self, "Ошибка", db_write.explain(result, data_dir))
            return
        # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
        ref_cache.invalidate(db_file)
        log_action(
            f"Удалены ученики ({len(names)}): " + ", ".join(names[:20])
            + ("" if len(names) <= 20 else f" и ещё {len(names) - 20}")
        )
        self._load_data()

    def _recalc_averages(self) -> None:
        if _state.utils is None or not hasattr(_state.utils, "refresh_student_progress"):
            return
        try:
            _state.utils.refresh_student_progress()
            log_action("Пересчитаны средние баллы и уровни учеников")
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
            log_action(f"Добавлены ученики: {dialog.inserted}")
            self._load_data()
            QMessageBox.information(self, "Готово", f"Добавлено и сохранено: {dialog.inserted} уч.")


class AddStudentsDialog(QDialog):
    """Добавление учеников: анкета + очередь + импорт из файла.

    Заменяет и Tk-диалог «Добавление учеников», и Tk ImportPreviewWindow:
    обе очереди попадают в один список и вносятся одним bulk_insert.
    """

    def __init__(
        self,
        parent: QWidget,
        *,
        db_path: str = "",
        default_year: str = "",
        default_school: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Добавление учеников")
        remove_window_close_button(self)
        self.resize(1100, 680)
        self.inserted = 0
        self.pending: list[dict] = []
        self.db_path = db_path or os.path.join(_state.filepath, "database.db")
        self._default_year = default_year
        self._default_school = default_school

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t1 = QLabel("Добавление новых учеников")
        t1.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        t2 = QLabel("Заполните анкету слева и добавьте учеников в список перед сохранением")
        t2.setWordWrap(True)
        t2.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
        )
        self.subtitle = t2
        title_box.addWidget(t1)
        title_box.addWidget(t2)
        header.addLayout(title_box, 1)
        self.pending_badge = QLabel("В списке: 0 учеников")
        self.pending_badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY};"
            "border-radius: 8px; padding: 6px 14px; font-weight: bold;"
            f"font-size: {Theme.FONT_SIZE_BODY}px;"
        )
        header.addWidget(self.pending_badge)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(10)

        # Анкета.
        form_card = Card(margins=(16, 14, 16, 14), spacing=6)
        form = form_card.body
        ft = QLabel("Анкета ученика")
        ft.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        form.addWidget(ft)

        existing_students = read_students_from_db(self.db_path)
        existing_classes = sorted(
            {
                str(s.get("klass", "")).strip()
                for s in existing_students
                if str(s.get("klass", "")).strip()
            }
        )
        if not existing_students:
            # Новая школа может получить базу без списка учеников: тогда это
            # окно открывается сразу при запуске и должно всё объяснить.
            self.subtitle.setText(
                "В базе пока нет учеников. Заполните анкету слева или "
                "загрузите список кнопкой «Импорт из файла» — файл не "
                "обязателен, учеников можно ввести вручную."
            )

        self.class_combo = QComboBox()
        self.class_combo.setEditable(True)
        self.class_combo.addItems(existing_classes)
        year_default = (
            self._default_year
            or str(getattr(_state, "current_academic_year", "") or "")
        )
        school_default = (
            self._default_school
            or str(getattr(_state, "current_school", "") or "")
        )
        self.year_edit = QLineEdit(year_default)
        self.school_edit = QLineEdit(school_default)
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
            cap.setStyleSheet(
                f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;"
                f"color: {Theme.TEXT_PRIMARY};"
            )
            form.addWidget(cap)
            form.addWidget(widget)

        self.form_status = QLabel("")
        self.form_status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.DANGER};"
        )
        form.addWidget(self.form_status)

        add_btn = make_button("Добавить в список", "primary", icon="fa5s.arrow-right")
        add_btn.clicked.connect(self._add_to_list)
        form.addWidget(add_btn)
        form.addStretch()
        body.addWidget(form_card, 0)

        # Очередь.
        list_card = Card(margins=(14, 12, 14, 12), spacing=8)
        list_layout = list_card.body
        lt = QLabel("Подготовленные записи к внесению")
        lt.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        list_layout.addWidget(lt)

        self.pending_table = make_table(
            ["№", "Класс", "Фамилия", "Имя", "Отчество", "Уч. год", "Школа"]
        )
        self.pending_table.horizontalHeader().setStretchLastSection(False)
        list_layout.addWidget(self.pending_table, 1)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        import_btn = make_button("Импорт из файла", "primary", icon="fa5s.file-import")
        import_btn.clicked.connect(self._import_file)
        btns.addWidget(import_btn)
        format_btn = make_button("Формат файла", "secondary", icon="fa5s.question-circle")
        format_btn.setToolTip(
            "Колонки, заголовки и разделитель: подробная инструкция"
        )
        format_btn.clicked.connect(self._show_format_help)
        btns.addWidget(format_btn)
        del_one = make_button("Удалить выбранного", "secondary")
        del_one.clicked.connect(self._delete_pending)
        btns.addWidget(del_one)
        clear_btn = make_button("Очистить список", "secondary")
        clear_btn.clicked.connect(self._clear_pending)
        btns.addWidget(clear_btn)
        btns.addStretch()
        list_layout.addLayout(btns)
        body.addWidget(list_card, 1)
        layout.addLayout(body, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        note = QLabel("Ученики из списка будут внесены в общую таблицу по нажатию кнопки справа.")
        note.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
        )
        footer.addWidget(note, 1)
        cancel_btn = make_button("Отмена", "secondary")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        self.commit_btn = make_button(
            "Внести в общую таблицу (0)", "success", icon="fa5s.check"
        )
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
                self.form_status.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.DANGER};"
                )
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
        self.form_status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.SUCCESS_DARK};"
        )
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
        fit_table_columns(self.pending_table, min_width=60, max_width=300, fill_column=2)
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

    def _show_format_help(self) -> None:
        """Инструкция по формату файла со списком учеников."""
        from app.ui_qt.students_help import show_students_help

        show_students_help(self)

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
            details = "\n".join(result.parse_errors[:5])
            QMessageBox.critical(
                self,
                "Ошибка чтения",
                f"Не удалось прочитать файл:\n{details}\n\n"
                "Колонки: класс, фамилия, имя, отчество — без строки "
                "заголовков. Подробности — кнопка «Формат файла».",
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
        self.form_status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.SUCCESS_DARK};"
        )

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
            with db_guard.long_operation("внесение учеников в базу"):
                self.inserted = bulk_insert(self.db_path, students)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка записи",
                                 f"Не удалось сохранить учеников в базу данных:\n{exc}")
            return
        self.accept()


class QuickStudentsDialog(QDialog):
    """Быстрый ввод учеников: класс и ФИО, без файла и без записи в базу.

    Мастер первой настройки кладёт записи в новую базу, раздел «Данные
    и импорт» — сразу в выбранную. Записи отдаются в ``records`` как
    словари ``{"klass", "lname", "fname", "och"}``.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        classes: list[str] | None = None,
        records: list[dict] | None = None,
        title: str = "Добавить ученика",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 520)
        self.records: list[dict] = [dict(record) for record in (records or [])]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        heading = QLabel(title)
        heading.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(heading)

        note = QLabel(
            "Достаточно класса и ФИО: файл со списком не нужен. "
            "Ученик попадает в список по кнопке ниже или клавише Enter."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f"color: {Theme.TEXT_TERTIARY};"
        )
        layout.addWidget(note)

        self.class_combo = QComboBox()
        self.class_combo.setEditable(True)
        self.class_combo.addItems(list(classes or []))
        # Пустое поле: первый класс из подсказки не должен подставляться
        # молча — иначе ученик уйдёт в чужой класс.
        self.class_combo.setCurrentIndex(-1)
        self.class_combo.lineEdit().setPlaceholderText("Например, 9")
        self.lname_edit = QLineEdit()
        self.fname_edit = QLineEdit()
        self.och_edit = QLineEdit()
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(4)
        # Два поля в ряд: анкета занимает половину высоты окна, остальное
        # достаётся списку уже введённых учеников.
        for index, (label_text, widget, placeholder) in enumerate(
            (
                ("Класс *", self.class_combo, "Например, 9"),
                ("Фамилия *", self.lname_edit, "Иванов"),
                ("Имя *", self.fname_edit, "Иван"),
                ("Отчество *", self.och_edit, "Иванович"),
            )
        ):
            caption = QLabel(label_text)
            caption.setStyleSheet(
                f"font-weight: bold; font-size: {Theme.FONT_SIZE_CAPTION}px;"
                f"color: {Theme.TEXT_SECONDARY};"
            )
            widget.setPlaceholderText(placeholder)
            form.addWidget(caption, (index // 2) * 2, index % 2)
            form.addWidget(widget, (index // 2) * 2 + 1, index % 2)
        form.setColumnStretch(0, 1)
        form.setColumnStretch(1, 1)
        layout.addLayout(form)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.DANGER};"
        )
        layout.addWidget(self.status)

        add_btn = make_button(
            "Добавить в список", "primary", icon="fa5s.arrow-right"
        )
        add_btn.clicked.connect(self._add)
        layout.addWidget(add_btn, 0, Qt.AlignLeft)

        self.table = make_table(["№", "Класс", "ФИО"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(170)
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        delete_btn = make_button("Удалить выбранного", "secondary")
        delete_btn.clicked.connect(self._delete)
        buttons.addWidget(delete_btn)
        clear_btn = make_button("Очистить", "secondary")
        clear_btn.clicked.connect(self._clear)
        buttons.addWidget(clear_btn)
        buttons.addStretch()
        cancel_btn = make_button("Отмена", "secondary")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        self.done_btn = make_button("Готово", "success", icon="fa5s.check")
        self.done_btn.clicked.connect(self._commit)
        buttons.addWidget(self.done_btn)
        layout.addLayout(buttons)

        self.och_edit.returnPressed.connect(self._add)
        self.fname_edit.returnPressed.connect(self._add)
        self.lname_edit.returnPressed.connect(self._add)

        self._refresh()
        self.lname_edit.setFocus()

    # ---------------------------------------------------------- helpers
    def _set_status(self, text: str, color: str) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {color};"
        )

    def _form_record(self, show_error: bool = True) -> dict | None:
        klass = self.class_combo.currentText().strip()
        lname = self.lname_edit.text().strip()
        fname = self.fname_edit.text().strip()
        och = self.och_edit.text().strip()
        if not (klass and lname and fname and och):
            if show_error:
                self._set_status(
                    "Заполните класс, фамилию, имя и отчество.", Theme.DANGER
                )
            return None
        self._set_status("", Theme.DANGER)
        return {"klass": klass, "lname": lname, "fname": fname, "och": och}

    @staticmethod
    def _key(record: dict) -> tuple[str, str, str, str]:
        return tuple(
            str(record.get(field, "")).strip().lower()
            for field in ("klass", "lname", "fname", "och")
        )

    def _add(self) -> None:
        record = self._form_record()
        if record is None:
            return
        if any(self._key(record) == self._key(item) for item in self.records):
            self._set_status(
                "Такой ученик уже есть в списке.", Theme.WARNING
            )
            return
        self.records.append(record)
        self.lname_edit.clear()
        self.fname_edit.clear()
        self.och_edit.clear()
        self._refresh()
        self._set_status(
            f"{record['lname']} {record['fname']} добавлен в список.",
            Theme.SUCCESS_DARK,
        )
        self.lname_edit.setFocus()

    def _refresh(self) -> None:
        self.table.setRowCount(len(self.records))
        for row, record in enumerate(self.records):
            values = (
                str(row + 1),
                record["klass"],
                f"{record['lname']} {record['fname']} {record['och']}",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (0, 1):
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, column, item)
        fit_table_columns(self.table, min_width=60, max_width=400, fill_column=2)
        self.done_btn.setText(f"Готово ({len(self.records)})")

    def _delete(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self._set_status("Выберите ученика в списке.", Theme.DANGER)
            return
        for index in sorted((i.row() for i in rows), reverse=True):
            if 0 <= index < len(self.records):
                self.records.pop(index)
        self._refresh()

    def _clear(self) -> None:
        if not self.records:
            return
        if ask_yes_no(self, "Подтверждение", "Очистить весь список учеников?"):
            self.records.clear()
            self._refresh()

    def _commit(self) -> None:
        pending = self._form_record(show_error=False)
        if pending and not any(
            self._key(pending) == self._key(item) for item in self.records
        ):
            self.records.append(pending)
        if not self.records:
            self._set_status("Добавьте хотя бы одного ученика.", Theme.DANGER)
            return
        self.accept()
