"""Общий выбор ученика: класс → фамилия → имя → отчество.

Используется экраном «Тестирование» и кабинетом «Мой прогресс». Личность
хранится как ``student_id``: ФИО может повторяться, а id — нет.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QStringListModel, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.data_manager import read_students_from_db
from app.core.error_log import log_ui_error
from app.core.recent_students import load_recent
from app.ui_qt.design.widgets import filter_label, tint
from app.ui_qt.stats.common import combo_style
from app.ui_qt.theme import Theme


class StudentSelector(QWidget):
    """Быстрый поиск, недавние ученики и четыре связанных списка.

    После любого изменения шлёт ``changed``.
    """

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self.classes: dict[str, dict[str, list[dict]]] = {}
        self._students: list[dict] = []
        self._search_map: dict[str, dict] = {}
        self._loaded = False
        self._build_ui()
        self._connect()
        self.reload()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # Быстрый поиск по фамилии, имени или классу
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Быстрый поиск: введите фамилию или ФИО…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.search_input.setStyleSheet(
            f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
            f"border: 1px solid {Theme.BORDER}; border-radius: {Theme.RADIUS_SM}px;"
            f"padding: 4px 10px; font-size: {Theme.FONT_SIZE_BODY}px;"
            f"color: {Theme.TEXT_PRIMARY}; }}"
            f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self._completer_model = QStringListModel(self)
        self._completer = QCompleter(self._completer_model, self)
        self._completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchContains)
        self._completer.setCompletionMode(QCompleter.PopupCompletion)
        self._completer.setMaxVisibleItems(8)
        self.search_input.setCompleter(self._completer)
        root.addWidget(self.search_input)

        # Полоска «Недавние на этом ПК» (показывается, если есть совпадения в базе)
        self._recent_wrap = QWidget()
        self._recent_wrap.setStyleSheet("background: transparent;")
        recent_outer = QVBoxLayout(self._recent_wrap)
        recent_outer.setContentsMargins(0, 0, 0, 0)
        recent_outer.setSpacing(4)
        recent_caption = QLabel("Недавние на этом компьютере:")
        recent_caption.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        recent_outer.addWidget(recent_caption)
        self._recent_row = QHBoxLayout()
        self._recent_row.setContentsMargins(0, 0, 0, 0)
        self._recent_row.setSpacing(6)
        recent_outer.addLayout(self._recent_row)
        self._recent_wrap.setVisible(False)
        root.addWidget(self._recent_wrap)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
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

        # Строка состояния: отличает «база не прочитана» от пустого списка
        # учеников, чтобы селектор не выглядел просто пустым.
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)
        self.status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.DANGER};"
            "background: transparent;"
        )
        grid.addWidget(self.status_label, 2, 0, 1, 2)
        root.addLayout(grid)

    def _make_combo(self, label: str) -> QWidget:
        wrapper = QWidget()
        wrapper.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(filter_label(label))
        combo = QComboBox()
        combo.setFixedHeight(Theme.CONTROL_HEIGHT)
        combo.setStyleSheet(combo_style())
        layout.addWidget(combo)
        wrapper.combo = combo  # type: ignore[attr-defined]
        return wrapper

    def _connect(self) -> None:
        self.class_combo.combo.currentTextChanged.connect(self._on_class_changed)
        self.surname_combo.combo.currentTextChanged.connect(self._on_surname_changed)
        self.name_combo.combo.currentTextChanged.connect(self._on_name_changed)
        self.patronymic_combo.combo.currentTextChanged.connect(self._on_patronymic_changed)
        self._completer.activated.connect(self._on_search_activated)
        self.search_input.returnPressed.connect(self._on_search_return)

    # -------------------------------------------------------------- loading
    def reload(self, *, force: bool = True) -> None:
        """Перечитывает учеников из базы, сохраняя разумный класс по умолчанию.

        ``force=False`` — не ходить в базу, если прошлое чтение удалось:
        экран «Тестирование» создаёт селектор и сразу же зовёт reload, а
        второй точно такой запрос по сетевой папке ничего не меняет.
        """
        if not force and self._loaded:
            self.refresh_recent()
            return
        db_path = os.path.join(_state.filepath, "database.db") if _state.filepath else ""
        self.classes = {}
        self._students = []

        read_ok = True
        try:
            # read_students_from_db кэширует набор по mtime файла базы:
            # повторный reload на неизменившейся базе в SQL не ходит, но
            # результат всегда свежий после записи в базу.
            academic_year = _state.current_academic_year or None
            students = read_students_from_db(db_path, academic_year=academic_year)
            # Запасной «все годы» — только в обычном режиме. В безопасном
            # режиме список должен оставаться за текущий учебный год, иначе
            # ученики всех лет снова смешиваются.
            if (
                not students
                and academic_year
                and not getattr(_state, "db_busy", False)
            ):
                students = read_students_from_db(db_path)
        except Exception as ex:  # noqa: BLE001
            log_ui_error("Не удалось прочитать список учеников из базы", ex)
            students = []
            read_ok = False

        for student in students:
            klass = student.get("klass") or ""
            lname = student.get("lname") or ""
            if not klass or not lname:
                continue
            self._students.append(student)
            self.classes.setdefault(klass, {}).setdefault(lname, []).append(student)

        for combo in (
            self.class_combo,
            self.surname_combo,
            self.name_combo,
            self.patronymic_combo,
        ):
            combo.combo.blockSignals(True)

        self.class_combo.combo.clear()
        self.class_combo.combo.addItem("")
        for klass in sorted(self.classes):
            self.class_combo.combo.addItem(klass)
        for combo in (self.surname_combo, self.name_combo, self.patronymic_combo):
            combo.combo.clear()
            combo.combo.addItem("")

        for combo in (
            self.class_combo,
            self.surname_combo,
            self.name_combo,
            self.patronymic_combo,
        ):
            combo.combo.blockSignals(False)

        from app.stats.scope import pick_default_class

        default_class = pick_default_class(self.classes.keys())
        if default_class:
            self.class_combo.combo.setCurrentText(default_class)
        # Сбой чтения не считается загрузкой: следующий ленивый reload
        # обязан снова сходить в базу, иначе список останется пустым.
        self._loaded = read_ok
        # Пустой список учеников — это не сбой: сообщение показываем только
        # когда базу прочитать не удалось.
        if read_ok:
            self.status_label.setText("")
            self.status_label.setVisible(False)
        else:
            self.status_label.setText(
                "Не удалось прочитать базу учеников: список пуст. "
                "Проверьте, что папка с базой доступна, и обновите экран."
            )
            self.status_label.setVisible(True)
        self._rebuild_search_index()
        self.refresh_recent()
        self.changed.emit()

    # --------------------------------------------------------- quick select
    def _rebuild_search_index(self) -> None:
        self._search_map = {}
        labels: list[str] = []
        for student in sorted(
            self._students,
            key=lambda s: (
                s.get("lname") or "",
                s.get("fname") or "",
                s.get("och") or "",
                s.get("klass") or "",
            ),
        ):
            klass = student.get("klass") or ""
            lname = student.get("lname") or ""
            fname = student.get("fname") or ""
            och = student.get("och") or ""
            fio = " ".join(p for p in (lname, fname, och) if p)
            star = " *" if int(student.get("is_exam", 0) or 0) == 1 else ""
            label = f"{fio} ({klass}){star}"
            if label not in self._search_map:
                self._search_map[label] = student
                labels.append(label)
        self._completer_model.setStringList(labels)

    def _on_search_activated(self, text: str) -> None:
        student = self._search_map.get(text)
        if student is not None:
            self.select_student(student)
            self.search_input.clear()

    def _on_search_return(self) -> None:
        query = self.search_input.text().strip().lower()
        if not query:
            return
        exact = self._search_map.get(self.search_input.text().strip())
        if exact is not None:
            self.select_student(exact)
            self.search_input.clear()
            return
        matches = [
            student
            for label, student in self._search_map.items()
            if query in label.lower()
        ]
        if len(matches) == 1:
            self.select_student(matches[0])
            self.search_input.clear()

    def _find_in_loaded(self, entry: dict) -> dict | None:
        klass = entry.get("klass") or ""
        lname = entry.get("lname") or ""
        fname = entry.get("fname") or ""
        och = entry.get("och") or ""
        for student in self.classes.get(klass, {}).get(lname, []):
            if student.get("fname") == fname and (
                not och or student.get("och") == och
            ):
                return student
        return None

    def refresh_recent(self) -> None:
        """Обновляет кнопки недавних учеников, присутствующих в текущей базе."""
        while self._recent_row.count():
            item = self._recent_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        found: list[dict] = []
        for entry in load_recent():
            match = self._find_in_loaded(entry)
            if match is not None:
                found.append(match)

        if not found:
            self._recent_wrap.setVisible(False)
            return

        chip_qss = (
            f"QPushButton {{ background-color: {tint(Theme.PRIMARY, 0.10)};"
            f"color: {Theme.TEXT_PRIMARY};"
            f"border: 1px solid {tint(Theme.PRIMARY, 0.32)};"
            f"border-radius: {Theme.RADIUS_SM}px;"
            f"padding: 4px 10px; font-size: {Theme.FONT_SIZE_CAPTION}px;"
            "font-weight: 600; }}"
            f"QPushButton:hover {{ background-color: {tint(Theme.PRIMARY, 0.20)};"
            f"border-color: {Theme.PRIMARY}; }}"
        )
        for student in found:
            lname = student.get("lname") or ""
            fname = student.get("fname") or ""
            och = student.get("och") or ""
            klass = student.get("klass") or ""
            short_name = f"{lname} {fname[0]}." if fname else lname
            btn = QPushButton(f"{short_name} · {klass}")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(28)
            btn.setStyleSheet(chip_qss)
            full_fio = " ".join(p for p in (lname, fname, och) if p)
            btn.setToolTip(f"Выбрать: {full_fio} ({klass})")
            btn.clicked.connect(
                lambda checked=False, s=student: self._pick_recent(s)
            )
            self._recent_row.addWidget(btn)
        self._recent_row.addStretch()
        self._recent_wrap.setVisible(True)

    def _pick_recent(self, student: dict) -> None:
        self.select_student(student)
        self.search_input.clear()

    # -------------------------------------------------------------- handlers
    def _on_class_changed(self, text: str) -> None:
        self.surname_combo.combo.blockSignals(True)
        self.name_combo.combo.blockSignals(True)
        self.patronymic_combo.combo.blockSignals(True)
        try:
            self.surname_combo.combo.clear()
            self.name_combo.combo.clear()
            self.patronymic_combo.combo.clear()
            self.surname_combo.combo.addItem("")
            self.name_combo.combo.addItem("")
            self.patronymic_combo.combo.addItem("")
            if text in self.classes:
                for surname in sorted(self.classes[text]):
                    is_exam = any(
                        int(item.get("is_exam", 0) or 0) == 1
                        for item in self.classes[text][surname]
                    )
                    self.surname_combo.combo.addItem(
                        f"{surname} *" if is_exam else surname
                    )
        finally:
            self.surname_combo.combo.blockSignals(False)
            self.name_combo.combo.blockSignals(False)
            self.patronymic_combo.combo.blockSignals(False)
        self.changed.emit()

    def _on_surname_changed(self, text: str) -> None:
        self.name_combo.combo.blockSignals(True)
        self.patronymic_combo.combo.blockSignals(True)
        try:
            self.name_combo.combo.clear()
            self.patronymic_combo.combo.clear()
            self.name_combo.combo.addItem("")
            self.patronymic_combo.combo.addItem("")
            klass = self.class_combo.combo.currentText()
            surname = text.rstrip(" *").strip()
            if klass in self.classes and surname in self.classes[klass]:
                names = sorted(set(item["fname"] for item in self.classes[klass][surname]))
                for name in names:
                    self.name_combo.combo.addItem(name)
                students = self.classes[klass][surname]
                if len(names) == 1 and len(students) == 1:
                    self.name_combo.combo.setCurrentText(names[0])
        finally:
            self.name_combo.combo.blockSignals(False)
            self.patronymic_combo.combo.blockSignals(False)
        if self.name_combo.combo.currentText():
            self._on_name_changed(self.name_combo.combo.currentText())
        self.changed.emit()

    def _on_name_changed(self, text: str) -> None:
        self.patronymic_combo.combo.blockSignals(True)
        try:
            self.patronymic_combo.combo.clear()
            self.patronymic_combo.combo.addItem("")
            klass = self.class_combo.combo.currentText()
            surname = self.surname_combo.combo.currentText().rstrip(" *").strip()
            if klass in self.classes and surname in self.classes[klass] and text:
                patronymics = sorted(
                    item["och"]
                    for item in self.classes[klass][surname]
                    if item["fname"] == text
                )
                for patronymic in patronymics:
                    self.patronymic_combo.combo.addItem(patronymic)
                if len(patronymics) == 1:
                    self.patronymic_combo.combo.setCurrentText(patronymics[0])
        finally:
            self.patronymic_combo.combo.blockSignals(False)
        self.changed.emit()

    def _on_patronymic_changed(self, _text: str) -> None:
        self.changed.emit()

    # --------------------------------------------------------------- reading
    def is_complete(self) -> bool:
        return bool(
            self.class_combo.combo.currentText().strip()
            and self.surname_combo.combo.currentText().strip()
            and self.name_combo.combo.currentText().strip()
            and self.patronymic_combo.combo.currentText().strip()
        )

    def current_student(self) -> dict | None:
        """Найденный ученик или ``None``, если выбор неполный."""
        klass = self.class_combo.combo.currentText().strip()
        surname = self.surname_combo.combo.currentText().rstrip(" *").strip()
        name = self.name_combo.combo.currentText().strip()
        patronymic = self.patronymic_combo.combo.currentText().strip()
        if not (klass and surname and name and patronymic):
            return None
        for student in self.classes.get(klass, {}).get(surname, []):
            if student["fname"] == name and student["och"] == patronymic:
                return student
        return None

    def current_fio(self) -> tuple[str, str, str, str]:
        return (
            self.class_combo.combo.currentText().strip(),
            self.surname_combo.combo.currentText().rstrip(" *").strip(),
            self.name_combo.combo.currentText().strip(),
            self.patronymic_combo.combo.currentText().strip(),
        )

    # -------------------------------------------------------------- selection
    def clear(self) -> None:
        for combo in (
            self.class_combo,
            self.surname_combo,
            self.name_combo,
            self.patronymic_combo,
        ):
            combo.combo.blockSignals(True)
        for combo in (self.surname_combo, self.name_combo, self.patronymic_combo):
            combo.combo.clear()
            combo.combo.addItem("")
        self.class_combo.combo.setCurrentIndex(0)
        for combo in (
            self.class_combo,
            self.surname_combo,
            self.name_combo,
            self.patronymic_combo,
        ):
            combo.combo.blockSignals(False)
        self.changed.emit()

    def select_student(self, student: dict | None) -> bool:
        """Подставляет ученика в списки. Возвращает ``True`` при успехе."""
        if not student:
            return False
        klass = student.get("klass") or ""
        surname = student.get("lname") or ""
        name = student.get("fname") or ""
        patronymic = student.get("och") or ""
        if not (klass and surname):
            return False
        if klass not in self.classes or surname not in self.classes[klass]:
            self.reload()
        if klass not in self.classes or surname not in self.classes[klass]:
            return False

        combos = (
            self.class_combo,
            self.surname_combo,
            self.name_combo,
            self.patronymic_combo,
        )
        for combo in combos:
            combo.combo.blockSignals(True)
        try:
            self.class_combo.combo.setCurrentText(klass)
            self._on_class_changed(klass)
            self.surname_combo.combo.setCurrentText(
                self._display_surname(klass, surname)
            )
            self._on_surname_changed(self.surname_combo.combo.currentText())
            self.name_combo.combo.setCurrentText(name)
            self._on_name_changed(name)
            self.patronymic_combo.combo.setCurrentText(patronymic)
        finally:
            for combo in combos:
                combo.combo.blockSignals(False)
        self.changed.emit()
        return self.current_student() is not None

    def _display_surname(self, klass: str, surname: str) -> str:
        students = self.classes.get(klass, {}).get(surname, [])
        is_exam = any(int(item.get("is_exam", 0) or 0) == 1 for item in students)
        return f"{surname} *" if is_exam else surname


__all__ = ["StudentSelector"]
