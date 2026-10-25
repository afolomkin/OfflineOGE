"""Раздел «Черновики решений» Qt-админки.

Порт Tk-панели `app/admin/drafts_panel.py`: список вариантов с
сохранёнными черновиками из drafts.db, фильтры класс/поиск, просмотр
решения (Qt-окно черновиков) и удаление черновиков.
"""

from __future__ import annotations

import json
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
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
from app.core import drafts_repo
from app.core.subject_profile import current_profile
from app.ui_qt.common import ask_yes_no, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    page_background,
    stats_table,
)
from app.ui_qt.theme import Theme


def _button(text: str, bg: str, hover: str) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    button.setStyleSheet(btn_style(bg, hover))
    return button


class DraftsPage(QWidget):
    """Список вариантов с черновиками решений для Qt-админки."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self.all_sessions: list[dict] = []
        self._build_ui()
        self._load_data()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        layout.addWidget(
            build_header(
                "Черновики решений учеников",
                "Варианты, к которым ученики сохраняли рукописные черновики. "
                "Двойной клик по строке — просмотр решения.",
                "fa5s.edit",
            )
        )

        filter_frame, filter_row = build_filter_card()
        filter_row.addWidget(QLabel("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(lambda _t: self._populate())
        filter_row.addWidget(self.class_combo)

        filter_row.addSpacing(8)
        filter_row.addWidget(QLabel("Поиск по ученику:"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("Фамилия…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(200)
        self.search_entry.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER}; border-radius: 8px;
                padding: 4px 12px; font-size: 13px; color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
            """
        )
        self.search_entry.textChanged.connect(lambda _t: self._populate())
        filter_row.addWidget(self.search_entry)

        filter_row.addStretch()

        view_btn = _button("Посмотреть решение", "#10B981", "#059669")
        set_icon(view_btn, "fa5s.eye", "white", 13)
        view_btn.clicked.connect(self._open_selected_draft)
        filter_row.addWidget(view_btn)

        delete_btn = _button("Удалить черновик", "#EF4444", "#DC2626")
        set_icon(delete_btn, "fa5s.trash-alt", "white", 13)
        delete_btn.clicked.connect(self._delete_selected_draft)
        filter_row.addWidget(delete_btn)

        refresh_btn = _button("Обновить", Theme.PRIMARY, Theme.PRIMARY_HOVER)
        set_icon(refresh_btn, "fa5s.sync-alt", "white", 13)
        refresh_btn.clicked.connect(self._load_data)
        filter_row.addWidget(refresh_btn)
        layout.addWidget(filter_frame)

        self.table = stats_table(
            ["Дата сдачи", "Класс", "Ученик", "Номер варианта", "Черновики к заданиям"]
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 130)
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(3, 140)
        self.table.setColumnWidth(4, 190)
        self.table.doubleClicked.connect(lambda _idx: self._open_selected_draft())
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        layout.addWidget(self.status_label)

    # ---------------------------------------------------------------- data
    def refresh(self) -> None:
        self._load_data()

    def _load_data(self) -> None:
        self.all_sessions = drafts_repo.get_all_test_sessions_with_drafts(
            self.filepath
        )
        klasses = sorted(
            {s.get("klass", "") for s in self.all_sessions if s.get("klass")}
        )
        current = self.class_combo.currentText()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItem("Все")
        for klass in klasses:
            self.class_combo.addItem(klass)
        if current and (current == "Все" or current in klasses):
            self.class_combo.setCurrentText(current)
        self.class_combo.blockSignals(False)
        self._populate()

    def _visible_rows(self) -> list[dict]:
        filter_klass = self.class_combo.currentText()
        query = self.search_entry.text().strip().lower()
        rows = []
        for session in self.all_sessions:
            if filter_klass != "Все" and session.get("klass", "") != filter_klass:
                continue
            if query and query not in session.get("student_name", "").lower():
                continue
            rows.append(session)
        return rows

    def _populate(self) -> None:
        rows = self._visible_rows()
        task_count = current_profile().task_count

        self.table.setRowCount(len(rows))
        for row_idx, session in enumerate(rows):
            count = session.get("drafts_count", 0)
            values = (
                str(session.get("test_date") or "—"),
                str(session.get("klass") or ""),
                str(session.get("student_name") or ""),
                f"Вариант №{session.get('variant_num', '—')}",
                f"✏ {count} из {task_count} заданий",
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col != 2:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_idx, col, item)

        self.status_label.setText(
            f"Всего вариантов с черновиками: {len(self.all_sessions)} | "
            f"Отобрано: {len(rows)}"
        )

    # ------------------------------------------------------------- actions
    def _selected_session(self) -> dict | None:
        # Именно выделенная строка (currentRow переживает clearSelection).
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            return None
        row = selected[0].row()
        rows = self._visible_rows()
        if row < 0 or row >= len(rows):
            return None
        return rows[row]

    def _open_selected_draft(self) -> None:
        session = self._selected_session()
        if session is None:
            QMessageBox.information(
                self,
                "Выбор варианта",
                "Пожалуйста, выделите строку с вариантом в таблице.",
            )
            return

        session_info = dict(session)
        test_id = session_info.get("test_id")
        if test_id:
            try:
                conn = sqlite3.connect(db_path())
                cur = conn.cursor()
                cur.execute(
                    "SELECT tasks, total_score, grade FROM test_history WHERE id = ?",
                    (test_id,),
                )
                row = cur.fetchone()
                conn.close()
                if row and row[0]:
                    session_info["tasks"] = json.loads(row[0])
                    session_info["total_score"] = row[1]
                    session_info["grade"] = row[2]
            except Exception as exc:
                print(f"[DraftsPage] error loading tasks details: {exc}")

        from app.ui_qt.bridge import app_bridge

        app_bridge.open_draft_review.emit(dict(session_info), 0)

    def _delete_selected_draft(self) -> None:
        session = self._selected_session()
        if session is None:
            QMessageBox.information(
                self,
                "Выбор варианта",
                "Пожалуйста, выделите строку с вариантом в таблице.",
            )
            return

        student_name = session.get("student_name", "Ученик")
        variant_num = session.get("variant_num", "—")
        test_id = session.get("test_id")

        confirmed = ask_yes_no(
            self,
            "Удаление черновика",
            f"Вы уверены, что хотите удалить черновики решений для:\n\n"
            f"Ученик: {student_name}\n"
            f"Вариант №: {variant_num}?\n\n"
            f"(Результат тестирования в базе останется, удалятся только "
            f"рукописные рисунки и черновики)",
            yes_text="Удалить",
            default_no=True,
        )
        if not confirmed:
            return

        target = test_id if test_id else variant_num
        drafts_repo.delete_drafts_for_test(self.filepath, target)
        self._load_data()
