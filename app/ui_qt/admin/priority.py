"""Раздел «Приоритеты навыков» Qt-админки.

Порт Tk-панели `app/skills/priority_panel.py`: управление эталонными
приоритетами микронавыков (reference_priority) — сводка, фильтры,
изменение текущего/эталонного приоритета, откат к эталону (по одному
и массово), сброс эталона к «средний».
"""

from __future__ import annotations

import os
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import db_guard, db_write, ref_cache
from app.core.db_pragma import apply_open_pragmas
from app.ui_qt.common import apply_card, ask_yes_no
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.widgets import (
    PageHeader,
    fit_table_columns,
    make_button,
    remove_window_close_button,
)
from app.ui_qt.stats.common import (
    checkbox_style,
    combo_style,
    db_path,
    empty_state,
    stats_table,
)
from app.ui_qt.theme import Theme


PRIORITY_VALUES = ("низкий", "средний", "высокий")
PRIORITY_COLORS = {
    "низкий": ("#FDE7E9", "#E11D48"),
    "средний": ("#FEF3C7", "#B45309"),
    "высокий": ("#DFF6DD", "#059669"),
}

def get_db_path() -> str:
    if _state.filepath:
        return os.path.join(_state.filepath, "database.db")
    return db_path()


def ensure_reference_priority_column(conn: sqlite3.Connection) -> None:
    """Проверяет наличие таблицы skills и колонки reference_priority."""
    has_skills = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='skills'"
    ).fetchone()
    if not has_skills:
        return
    cols = {row[1] for row in conn.execute("PRAGMA table_info(skills)").fetchall()}
    if "reference_priority" not in cols:
        conn.execute(
            "ALTER TABLE skills ADD COLUMN reference_priority TEXT"
            " NOT NULL DEFAULT 'средний'"
        )
        conn.execute(
            "UPDATE skills SET reference_priority = COALESCE(priority, 'средний')"
        )
        conn.commit()
        # Справочник skills переписан своей фиксацией — снимок набора устарел.
        ref_cache.invalidate(get_db_path())


def load_skills(conn: sqlite3.Connection) -> list[dict]:
    """Читает навыки вместе с числом привязанных активных заданий."""
    rows = conn.execute(
        """
        SELECT s.skill_id, s.task_type, s.skill_name,
               COALESCE(s.priority, 'средний') AS priority,
               COALESCE(s.reference_priority, s.priority, 'средний') AS ref_priority,
               (SELECT COUNT(*) FROM task_skills ts
                  JOIN tasks t ON t.image_path = ts.task_id
                 WHERE ts.skill_id = s.skill_id
                   AND COALESCE(t.active, 1) = 1) AS usage
        FROM skills s ORDER BY s.task_type, s.skill_name
        """
    ).fetchall()
    return [
        {
            "skill_id": r[0], "task_type": r[1], "skill_name": r[2],
            "priority": r[3], "reference_priority": r[4], "usage": r[5],
            "changed": r[3] != r[4],
        }
        for r in rows
    ]


class PriorityEditDialog(QDialog):
    """Правка текущего и эталонного приоритета навыка."""

    def __init__(self, skill: dict, db_file: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Настройка приоритетов микронавыка")
        remove_window_close_button(self)
        self.setFixedWidth(520)
        self._skill = skill
        self._db_file = db_file
        # Словари кнопок нужны уже в _prio_row(): раньше они создавались
        # после первого вызова, и диалог падал с AttributeError — кнопка
        # «Изменить приоритеты» выглядела нерабочей.
        self._cur_buttons: dict[str, QPushButton] = {}
        self._ref_buttons: dict[str, QPushButton] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)

        card = QLabel(f"Задание № {skill['task_type']}\n{skill['skill_name']}")
        card.setWordWrap(True)
        card.setStyleSheet(
            f"background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};"
            f"border-radius: 8px; padding: 10px; font-size: 12px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(card)

        self.current_value = skill["priority"]
        cur_cap = QLabel("Текущий приоритет")
        cur_cap.setStyleSheet(f"font-weight: bold; font-size: 12px;")
        layout.addWidget(cur_cap)
        layout.addLayout(self._prio_row(self.current_value, self._set_current))
        cur_actions = QHBoxLayout()
        equal_ref = make_button("Сделать равным эталону", "secondary")
        equal_ref.clicked.connect(lambda: self._set_current(skill["reference_priority"]))
        cur_actions.addWidget(equal_ref)
        cur_actions.addStretch()
        layout.addLayout(cur_actions)

        self.ref_value = skill["reference_priority"]
        ref_cap = QLabel("Эталонный приоритет")
        ref_cap.setStyleSheet(f"font-weight: bold; font-size: 12px;")
        layout.addWidget(ref_cap)
        layout.addLayout(self._prio_row(self.ref_value, self._set_ref))
        ref_actions = QHBoxLayout()
        equal_cur = make_button("Сделать равным текущему", "secondary")
        equal_cur.clicked.connect(lambda: self._set_ref(self.current_value))
        ref_actions.addWidget(equal_cur)
        reset_def = make_button("Сбросить эталон к «Средний»", "secondary")
        reset_def.clicked.connect(lambda: self._set_ref("средний"))
        ref_actions.addWidget(reset_def)
        ref_actions.addStretch()
        layout.addLayout(ref_actions)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = make_button("Отмена", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = make_button("Сохранить", "primary", "fa5s.save")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _prio_row(self, current: str, setter) -> QHBoxLayout:
        row = QHBoxLayout()
        for value in PRIORITY_VALUES:
            bg, fg = PRIORITY_COLORS[value]
            button = QPushButton(value.capitalize())
            button.setCursor(Qt.PointingHandCursor)
            button.setCheckable(True)
            button.setChecked(value == current)
            button.setStyleSheet(
                f"""
                QPushButton {{
                    background-color: {Theme.BG_CARD}; color: {Theme.TEXT_SECONDARY};
                    border: 1px solid {Theme.BORDER}; border-radius: 8px;
                    padding: 6px 16px; font-size: 12px; font-weight: bold;
                }}
                QPushButton:checked {{
                    background-color: {bg}; color: {fg};
                    border: 2px solid {fg};
                }}
                """
            )
            button.clicked.connect(lambda checked=False, v=value: setter(v))
            row.addWidget(button)
            if setter == self._set_current:
                self._cur_buttons[value] = button
            else:
                self._ref_buttons[value] = button
        row.addStretch()
        return row

    def _set_current(self, value: str) -> None:
        self.current_value = value
        for prio, button in self._cur_buttons.items():
            button.setChecked(prio == value)

    def _set_ref(self, value: str) -> None:
        self.ref_value = value
        for prio, button in self._ref_buttons.items():
            button.setChecked(prio == value)

    def _save(self) -> None:
        def _action() -> None:
            with db_guard.long_operation("настройка приоритетов микронавыка"):
                with db_write.transaction(self._db_file) as conn:
                    conn.execute(
                        "UPDATE skills SET priority=? WHERE skill_id=?",
                        (self.current_value, self._skill["skill_id"]),
                    )
                    conn.execute(
                        "UPDATE skills SET reference_priority=? WHERE skill_id=?",
                        (self.ref_value, self._skill["skill_id"]),
                    )

        data_dir = db_write.data_dir_of(self._db_file)
        ok, result = run_db_write(
            self,
            "Сохранение приоритетов…",
            _action,
            base_path=data_dir,
            title="Настройка приоритетов",
        )
        if not ok:
            QMessageBox.critical(self, "Ошибка", db_write.explain(result, data_dir))
            return
        # Приоритеты записаны — кэш справочника иначе отдаст старое.
        ref_cache.invalidate(self._db_file)
        self.accept()


class PriorityPage(QWidget):
    """Управление эталонными приоритетами микронавыков."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._skills: list[dict] = []
        self._conn: sqlite3.Connection | None = None
        self._build_ui()
        self._connect_and_load()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = PageHeader(
            "Эталонные приоритеты микронавыков",
            "Текущие и эталонные приоритеты, откат отклонений",
            "fa5s.sort-amount-down",
        )
        self.reset_all_btn = make_button(
            "Откатить все к эталону", "secondary", "fa5s.undo"
        )
        self.reset_all_btn.clicked.connect(self._reset_all)
        self.reset_all_btn.setEnabled(False)
        header.layout().addWidget(self.reset_all_btn)
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync")
        refresh_btn.clicked.connect(self._load_data)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        stats = QHBoxLayout()
        self.card_total = self._stat_badge(stats, "Всего", Theme.TEXT_PRIMARY)
        self.card_changed = self._stat_badge(stats, "Отклонений", "#EA580C")
        self.card_high = self._stat_badge(stats, "Высокий", "#059669")
        self.card_mid = self._stat_badge(stats, "Средний", "#B45309")
        self.card_low = self._stat_badge(stats, "Низкий", "#E11D48")
        stats.addStretch()
        layout.addLayout(stats)

        filters = QHBoxLayout()
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("Поиск по названию…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setStyleSheet(
            f"QLineEdit {{ border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" padding: 5px 12px; font-size: 12px; color: {Theme.TEXT_PRIMARY}; }}"
            f" QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.search_entry.setFixedWidth(220)
        self.search_entry.textChanged.connect(lambda _t: self._refresh_tree())
        filters.addWidget(self.search_entry)
        self.task_filter = QComboBox()
        self.task_filter.setStyleSheet(combo_style())
        self.task_filter.currentTextChanged.connect(lambda _t: self._refresh_tree())
        filters.addWidget(self.task_filter)
        self.changed_only = QCheckBox("Только с отклонением")
        self.changed_only.setStyleSheet(checkbox_style())
        self.changed_only.toggled.connect(lambda _v: self._refresh_tree())
        filters.addWidget(self.changed_only)
        reset_filters = make_button("Сбросить", "secondary", "fa5s.undo")
        reset_filters.clicked.connect(self._reset_filters)
        filters.addWidget(reset_filters)
        filters.addStretch(1)
        self.stats_label = QLabel("")
        self.stats_label.setStyleSheet(f"font-size: 12px; color: #475569;")
        filters.addWidget(self.stats_label)
        layout.addLayout(filters)

        self.table = stats_table(
            ["Тип", "Название навыка", "Текущий", "Эталон", "Заданий", "Статус"]
        )
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Interactive)
        self.table.setSortingEnabled(True)
        self.table.doubleClicked.connect(lambda _i: self._open_edit_dialog())
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.sel_label = QLabel("Выберите микронавык в списке для редактирования")
        self.sel_label.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_MUTED};")
        actions.addWidget(self.sel_label, 1)
        edit_ref_btn = make_button("Изменить приоритеты", "primary", "fa5s.pen")
        edit_ref_btn.clicked.connect(self._open_edit_dialog)
        edit_ref_btn.setEnabled(False)
        actions.addWidget(edit_ref_btn)
        self._edit_ref_btn = edit_ref_btn
        reset_one_btn = make_button("Откатить к эталону", "secondary", "fa5s.undo")
        reset_one_btn.clicked.connect(self._reset_one)
        reset_one_btn.setEnabled(False)
        actions.addWidget(reset_one_btn)
        self._reset_one_btn = reset_one_btn
        layout.addLayout(actions)

        # Подключаем после создания кнопок: обработчик выбора строки
        # включает/выключает их через self._edit_ref_btn.
        self.table.itemSelectionChanged.connect(self._on_row_select)

    def _stat_badge(self, row: QHBoxLayout, title: str, color: str) -> QLabel:
        frame = QFrame()
        apply_card(frame, 10)
        box = QVBoxLayout(frame)
        box.setContentsMargins(14, 6, 14, 6)
        box.setSpacing(0)
        cap = QLabel(title)
        cap.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
        )
        value = QLabel("0")
        value.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {color};")
        box.addWidget(value)
        box.addWidget(cap)
        row.addWidget(frame)
        return value

    # ------------------------------------------------------------- данные
    def _connect_and_load(self) -> None:
        conn = None
        try:
            # Отдельное соединение нужно только для чтения списка: записи
            # идут через db_write.transaction(), чтобы незавершённая
            # транзакция не осталась на этом долгоживущем соединении.
            conn = sqlite3.connect(get_db_path())
            apply_open_pragmas(conn, get_db_path())
            ensure_reference_priority_column(conn)
            self._conn = conn
            self._load_data()
        except Exception as exc:
            if conn is not None:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    pass
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._conn = None
            QMessageBox.critical(self, "Ошибка", f"Не удалось подключиться к базе данных:\n{exc}")

    def closeEvent(self, event) -> None:  # noqa: N802 — имя из Qt
        # Долгоживущее соединение закрываем сами: open_existing_pragmas мог
        # оставить его, а незавершённая транзакция держала бы базу.
        conn = self._conn
        self._conn = None
        if conn is not None:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
            try:
                conn.close()
            except sqlite3.Error:
                pass
        super().closeEvent(event)

    def refresh(self) -> None:
        self._load_data()

    def _load_data(self) -> None:
        if self._conn is None:
            return
        self._skills = load_skills(self._conn)
        types = sorted({str(s["task_type"]) for s in self._skills})
        self.task_filter.blockSignals(True)
        current = self.task_filter.currentText()
        self.task_filter.clear()
        self.task_filter.addItem("Все")
        self.task_filter.addItems(types)
        if current and (current == "Все" or current in types):
            self.task_filter.setCurrentText(current)
        self.task_filter.blockSignals(False)
        self._refresh_tree()

    def _filtered_skills(self) -> list[dict]:
        query = self.search_entry.text().strip().lower()
        task_f = self.task_filter.currentText()
        changed_only = self.changed_only.isChecked()
        result = []
        for skill in self._skills:
            if task_f != "Все" and str(skill["task_type"]) != task_f:
                continue
            if query and query not in skill["skill_name"].lower():
                continue
            if changed_only and not skill["changed"]:
                continue
            result.append(skill)
        return result

    def _refresh_tree(self) -> None:
        rows = self._filtered_skills()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for row_idx, skill in enumerate(rows):
            status = "Отклонение" if skill["changed"] else "Эталон"
            values = (
                f"Задание {skill['task_type']}",
                skill["skill_name"],
                skill["priority"].capitalize(),
                skill["reference_priority"].capitalize(),
                str(skill["usage"]),
                status,
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col != 1:
                    item.setTextAlignment(Qt.AlignCenter)
                if skill["changed"]:
                    item.setForeground(_QColor("#B45309"))
                self.table.setItem(row_idx, col, item)
        self.table.setSortingEnabled(True)
        self._update_stats_bar(len(rows))
        fit_table_columns(self.table, min_width=70, max_width=340, fill_column=1)

    def _update_stats_bar(self, shown: int) -> None:
        total = len(self._skills)
        changed = sum(1 for s in self._skills if s["changed"])
        self.card_total.setText(str(total))
        self.card_changed.setText(str(changed))
        self.card_high.setText(str(sum(1 for s in self._skills if s["reference_priority"] == "высокий")))
        self.card_mid.setText(str(sum(1 for s in self._skills if s["reference_priority"] == "средний")))
        self.card_low.setText(str(sum(1 for s in self._skills if s["reference_priority"] == "низкий")))
        self.stats_label.setText(
            f"Всего навыков: {total}   |   Отображается: {shown}   |   "
            f"С отклонением от эталона: {changed}"
        )
        self.reset_all_btn.setEnabled(changed > 0)

    def _selected_skill(self) -> dict | None:
        rows = self.table.selectionModel().selectedRows()
        if rows:
            row = rows[0].row()
        else:
            # Клик по строке может не дать "selectedRows" при программном
            # выборе — подстраховываемся текущей строкой.
            row = self.table.currentRow()
        if row < 0:
            return None
        name_item = self.table.item(row, 1)
        type_item = self.table.item(row, 0)
        if name_item is None or type_item is None:
            return None
        task_type = type_item.text().replace("Задание ", "")
        for skill in self._skills:
            if skill["skill_name"] == name_item.text() and str(skill["task_type"]) == task_type:
                return skill
        return None

    def _on_row_select(self) -> None:
        if not hasattr(self, "_edit_ref_btn"):
            return
        skill = self._selected_skill()
        if skill is None:
            self.sel_label.setText("Выберите микронавык в списке для редактирования")
            self.sel_label.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_MUTED};")
            self._edit_ref_btn.setEnabled(False)
            self._reset_one_btn.setEnabled(False)
            return
        diff = (
            f"  (Текущий: {skill['priority']} ≠ Эталон: {skill['reference_priority']})"
            if skill["changed"]
            else f"  (Эталон: {skill['reference_priority']})"
        )
        self.sel_label.setText(
            f"Выбран: #{skill['skill_id']} [Задание {skill['task_type']}] "
            f"«{skill['skill_name']}»{diff}"
        )
        self.sel_label.setStyleSheet(
            f"font-size: 12px; color: {'#B45309' if skill['changed'] else Theme.TEXT_PRIMARY};"
        )
        self._edit_ref_btn.setEnabled(True)
        self._reset_one_btn.setEnabled(skill["changed"])

    def _reset_filters(self) -> None:
        self.search_entry.clear()
        self.task_filter.setCurrentText("Все")
        self.changed_only.setChecked(False)

    # ------------------------------------------------------------ действия
    def _open_edit_dialog(self) -> None:
        skill = self._selected_skill()
        if skill is None:
            QMessageBox.information(
                self, "Выбор навыка", "Сначала выберите микронавык в таблице."
            )
            return
        if self._conn is None:
            QMessageBox.critical(
                self, "Ошибка", "Нет подключения к базе данных."
            )
            return
        try:
            dialog = PriorityEditDialog(skill, get_db_path(), self)
        except Exception as exc:  # noqa: BLE001 — не оставлять «мёртвую» кнопку
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось открыть настройку приоритетов:\n{exc}"
            )
            return
        if dialog.exec() == QDialog.Accepted:
            self._load_data()

    def _reset_one(self) -> None:
        skill = self._selected_skill()
        if skill is None or not skill["changed"]:
            return
        db_file = get_db_path()
        data_dir = db_write.data_dir_of(db_file)

        def _action() -> None:
            with db_guard.long_operation("откат приоритета микронавыка"):
                with db_write.transaction(db_file) as conn:
                    conn.execute(
                        "UPDATE skills SET priority=reference_priority"
                        " WHERE skill_id=?",
                        (skill["skill_id"],),
                    )

        ok, result = run_db_write(
            self,
            "Откат приоритета…",
            _action,
            base_path=data_dir,
            title="Откат приоритета",
        )
        if not ok:
            QMessageBox.critical(self, "Ошибка", db_write.explain(result, data_dir))
            return
        # Откат — тоже запись в skills: сброс кэша до перечитывания.
        ref_cache.invalidate(db_file)
        self._load_data()

    def _reset_all(self) -> None:
        changed = sum(1 for s in self._skills if s["changed"])
        if not changed:
            return
        if not ask_yes_no(
            self, "Массовый откат",
            f"Откатить текущие приоритеты к эталонным для {changed} навыков?",
            yes_text="Откатить",
        ):
            return
        db_file = get_db_path()
        data_dir = db_write.data_dir_of(db_file)

        def _action() -> int:
            with db_guard.long_operation("массовый откат приоритетов"):
                with db_write.transaction(db_file) as conn:
                    cur = conn.execute(
                        "UPDATE skills SET priority=reference_priority"
                        " WHERE priority != reference_priority"
                    )
                    return cur.rowcount or 0

        ok, result = run_db_write(
            self,
            "Массовый откат приоритетов…",
            _action,
            base_path=data_dir,
            title="Массовый откат",
        )
        if not ok:
            QMessageBox.critical(self, "Ошибка", db_write.explain(result, data_dir))
            return
        # Массовый откат меняет приоритеты всех навыков — кэш сбрасываем.
        ref_cache.invalidate(db_file)
        QMessageBox.information(
            self, "Готово", f"Откатано навыков: {int(result or 0)}"
        )
        self._load_data()


def _QColor(color: str):
    from PySide6.QtGui import QColor

    return QColor(color)
