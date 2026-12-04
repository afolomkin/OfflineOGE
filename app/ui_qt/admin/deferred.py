"""Раздел «Отложенные» Qt-админки.

Показывает незавершённые тесты, которые лежат в JSON-файлах
``pending_sessions/*.json`` и ещё не попали в ``test_history``. В отличие от
«Записей», здесь сразу видны картинки заданий, ответы ученика, время и его
рисованные черновики — разбирать отложенную сессию по полям вручную не нужно.

Файлы только читаются: раздел не досылает результат в базу и не удаляет сессии.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import pending_sessions
from app.core.action_log import log_action
from app.core.task_storage import TaskStorage
from app.core.tasks_repository import get_answer_map
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.image_viewer import ImageViewerDialog
from app.ui_qt.design.widgets import (
    Card,
    fit_table_columns,
    make_button,
)
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    open_file,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme
from app.ui_qt.testing.canvas import TaskCanvas


def _format_time(timestamp: float) -> str:
    if not timestamp:
        return "—"
    try:
        return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M")
    except (OSError, ValueError, OverflowError):
        return "—"


def _format_elapsed(seconds) -> str:
    try:
        value = int(float(seconds))
    except (TypeError, ValueError):
        return "—"
    return f"{value // 60}:{value % 60:02d}"


class DeferredPage(QWidget):
    """Отложенные тесты со всеми заданиями, картинками и ответами."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self.storage = TaskStorage(self.filepath)
        self.entries: list[pending_sessions.DeferredSession] = []
        self._visible_entries: list[pending_sessions.DeferredSession] = []
        self._selected_key = ""
        self._answer_map_cache: dict[str, str] | None = None
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Отложенные тесты",
            "Незавершённые сессии из JSON: задания с картинками, ответы и "
            "рисунки ученика. Результат ещё не сохранён в базу.",
            "fa5s.hourglass-half",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_total, self.chip_total_val = summary_chip(
            "Отложено", "0", Theme.WARNING
        )
        self.chip_answers, self.chip_answers_val = summary_chip(
            "Ответов", "0", Theme.PRIMARY
        )
        chips.addWidget(self.chip_total)
        chips.addWidget(self.chip_answers)
        chips.addStretch()
        layout.addLayout(chips)

        filter_frame, filter_row = build_filter_card()
        filter_row.addWidget(QLabel("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.setMinimumWidth(90)
        self.class_combo.currentTextChanged.connect(lambda _t: self._populate())
        filter_row.addWidget(self.class_combo)

        filter_row.addSpacing(8)
        filter_row.addWidget(QLabel("Поиск:"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("Ученик, вариант…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(220)
        self.search_entry.textChanged.connect(lambda _t: self._populate())
        filter_row.addWidget(self.search_entry)

        folder_btn = make_button("Папка JSON", "secondary", "fa5s.folder-open")
        folder_btn.clicked.connect(self._open_sessions_dir)
        filter_row.addWidget(folder_btn)

        self.delete_btn = make_button("Удалить строку", "danger", "fa5s.trash-alt")
        self.delete_btn.setToolTip(
            "Удалить выбранную отложенную сессию: файл JSON и локальное "
            "автосохранение на этом компьютере"
        )
        self.delete_btn.clicked.connect(self._delete_selected)
        filter_row.addWidget(self.delete_btn)
        filter_row.addStretch()
        layout.addWidget(filter_frame)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setStyleSheet(
            f"QSplitter::handle {{ background-color: {Theme.BG_BASE}; width: 6px; }}"
        )

        left = Card(margins=(12, 8, 12, 8), spacing=4)
        left.setMinimumWidth(360)
        left.body.addWidget(self._section_title("Сессии"))
        self.table = stats_table(
            ["Дата", "Класс", "Ученик", "Вариант", "Ответов", "Обновлено"]
        )
        self.table.itemSelectionChanged.connect(self._on_select)
        left.body.addWidget(self.table, 1)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f"color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        left.body.addWidget(self.status_label)
        splitter.addWidget(left)

        right = Card(margins=(12, 8, 12, 8), spacing=4)
        right.body.addWidget(self._section_title("Просмотр заданий"))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {Theme.BG_CARD};"
            f" border-radius: {Theme.RADIUS_SM}px; border: none; }}"
        )
        self.details_widget = QWidget()
        self.details_widget.setStyleSheet("background: transparent;")
        self.details_layout = QVBoxLayout(self.details_widget)
        self.details_layout.setContentsMargins(4, 4, 4, 4)
        self.details_layout.setSpacing(10)
        self.scroll.setWidget(self.details_widget)
        right.body.addWidget(self.scroll, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 7)
        layout.addWidget(splitter, 1)

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        return label

    # ---------------------------------------------------------------- data
    def refresh(self) -> None:
        """Перечитать JSON и показать актуальный список отложенных сессий."""
        self.entries = pending_sessions.list_deferred(self.filepath)
        classes = sorted({e.klass for e in self.entries if e.klass})
        current = self.class_combo.currentText()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItem("Все")
        self.class_combo.addItems(classes)
        self.class_combo.setCurrentText(current if current in ("Все", *classes) else "Все")
        self.class_combo.blockSignals(False)
        self._populate()

    def _visible(self) -> list[pending_sessions.DeferredSession]:
        klass = self.class_combo.currentText()
        query = self.search_entry.text().strip().lower()
        result: list[pending_sessions.DeferredSession] = []
        for entry in self.entries:
            if klass != "Все" and entry.klass != klass:
                continue
            if query and query not in f"{entry.label} {entry.key}".lower():
                continue
            result.append(entry)
        return result

    def _populate(self) -> None:
        self._visible_entries = self._visible()
        self.table.setRowCount(len(self._visible_entries))
        answered = 0
        total = 0
        for row, entry in enumerate(self._visible_entries):
            answered += entry.answered
            total += entry.total
            values = (
                entry.date or "—",
                entry.klass or "—",
                entry.student,
                entry.variant.lstrip("#") or "—",
                f"{entry.answered}/{entry.total}" if entry.total else "—",
                _format_time(entry.saved_at),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(entry.path)
                if column != 2:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, column, item)

        self.chip_total_val.setText(str(len(self.entries)))
        self.chip_answers_val.setText(f"{answered}/{total}")
        self.status_label.setText(
            f"Отложено: {len(self.entries)} · показано: {len(self._visible_entries)}"
        )
        fit_table_columns(self.table, min_width=70, max_width=280, fill_column=2)

        if self._visible_entries:
            row = next(
                (
                    index
                    for index, entry in enumerate(self._visible_entries)
                    if entry.key == self._selected_key
                ),
                0,
            )
            self.table.selectRow(row)
        else:
            self._selected_key = ""
            self._show_placeholder("Отложенных тестов нет")

    def _on_select(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        self._selected_key = entry.key
        self._render_entry(entry)

    def _selected_entry(self) -> pending_sessions.DeferredSession | None:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            return None
        row = selected[0].row()
        if 0 <= row < len(self._visible_entries):
            return self._visible_entries[row]
        return None

    def _delete_selected(self) -> None:
        """Удалить выбранный недорешенный вариант вместе с его JSON-файлом."""
        entry = self._selected_entry()
        if entry is None:
            QMessageBox.information(
                self,
                "Удаление строки",
                "Выделите строку с отложенным вариантом, которую нужно удалить.",
            )
            return

        confirmed = ask_yes_no(
            self,
            "Удаление отложенного варианта",
            f"Удалить недорешенный вариант?\n\n{entry.label}\n\n"
            "Файл сессии будет удалён с диска вместе с ответами и рисунками "
            "ученика. Восстановить его не получится.",
            yes_text="Удалить",
            default_no=True,
        )
        if not confirmed:
            return

        try:
            pending_sessions.delete_session_anywhere(self.filepath, entry.key)
        except Exception as exc:  # noqa: BLE001 — сбой удаления показываем
            QMessageBox.warning(
                self, "Удаление строки", f"Не удалось удалить сессию:\n{exc}"
            )
            return

        log_action(f"Отложенные: удалён вариант {entry.label}")
        self._selected_key = ""
        self.refresh()

    def _clear_details(self) -> None:
        while self.details_layout.count():
            item = self.details_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _show_placeholder(self, text: str) -> None:
        self._clear_details()
        placeholder = QLabel(text)
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setStyleSheet(
            f"font-size: 13px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        self.details_layout.addWidget(placeholder, 1)

    # ------------------------------------------------------------- просмотр
    def _answer_map(self) -> dict[str, str]:
        if self._answer_map_cache is None:
            try:
                self._answer_map_cache = get_answer_map(self.filepath)
            except Exception as exc:  # noqa: BLE001 — без справочника покажем ответы
                print(f"[deferred] справочник ответов недоступен: {exc}")
                self._answer_map_cache = {}
        return self._answer_map_cache

    def _image_path(self, entry: pending_sessions.DeferredSession, number: int) -> str:
        images = entry.session.get("images") or []
        if number - 1 >= len(images):
            return ""
        raw = str(images[number - 1] or "")
        name = os.path.basename(raw.replace("\\", "/"))
        if not name:
            return ""
        if os.path.isfile(raw):
            return os.path.abspath(raw)
        for candidate in (f"{number}/{name}", name):
            path = self.storage.resolve_abs(candidate)
            if path:
                return path
        return ""

    @staticmethod
    def _strokes(entry: pending_sessions.DeferredSession, number: int) -> list:
        drawings = entry.session.get("drawings") or {}
        backup = entry.session.get("backup_drafts") or {}
        for source in (drawings, backup):
            value = source.get(str(number)) or source.get(number)
            if value:
                return value if isinstance(value, list) else []
        return []

    @staticmethod
    def _canvas_size(entry: pending_sessions.DeferredSession) -> tuple[int, int]:
        size = entry.session.get("canvas_size") or (1000, 700)
        try:
            return max(1, int(size[0])), max(1, int(size[1]))
        except (TypeError, ValueError, IndexError):
            return 1000, 700

    def _render_entry(self, entry: pending_sessions.DeferredSession) -> None:
        self._clear_details()
        session = entry.session
        images = session.get("images") or []
        answers = session.get("answers") or []
        elapsed = session.get("elapsed_times") or {}
        count = max(len(images), len(answers))

        info = Card(margins=(14, 10, 14, 10), spacing=2)
        name = QLabel(entry.student or "Без имени")
        name.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        info.body.addWidget(name)
        meta = " · ".join(
            part
            for part in (
                f"{entry.klass} класс" if entry.klass else "",
                f"Вариант №{entry.variant or '—'}",
                entry.date,
                f"Обновлено: {_format_time(entry.saved_at)}",
                f"Ответов: {entry.answered}/{entry.total}" if entry.total else "",
                f"В тесте: {_format_elapsed(session.get('total_spent_before'))}",
            )
            if part
        )
        meta_label = QLabel(meta)
        meta_label.setWordWrap(True)
        meta_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f"color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        info.body.addWidget(meta_label)
        path_label = QLabel(f"Файл: {entry.path}")
        path_label.setWordWrap(True)
        path_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f"color: {Theme.TEXT_MUTED}; background: transparent;"
        )
        info.body.addWidget(path_label)
        self.details_layout.addWidget(info)

        if not count:
            empty = QLabel("В отложенной сессии нет заданий с картинками")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            self.details_layout.addWidget(empty, 1)
            return

        for number in range(1, count + 1):
            self.details_layout.addWidget(self._task_card(entry, number, elapsed))
        self.details_layout.addStretch(1)

    def _task_card(
        self, entry: pending_sessions.DeferredSession, number: int, elapsed: dict
    ) -> QWidget:
        card = Card(margins=(10, 8, 10, 8), spacing=4)
        answers = entry.session.get("answers") or []
        images = entry.session.get("images") or []
        answer = (
            str(answers[number - 1]).strip() if number - 1 < len(answers) else ""
        )
        correct = ""
        raw_image = (
            str(images[number - 1]) if number - 1 < len(images) else f"{number}.jpg"
        )
        correct = self._answer_map().get(
            os.path.basename(raw_image.replace("\\", "/")), ""
        )

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel(f"Задание {number}")
        title.setStyleSheet(
            f"font-weight: bold; font-size: {Theme.FONT_SIZE_BODY}px;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        head.addWidget(title)

        if correct:
            if answer.lower() == str(correct).strip().lower():
                badge_text, badge_color = "Верно", Theme.SUCCESS
            elif not answer:
                badge_text, badge_color = "Без ответа", Theme.TEXT_TERTIARY
            else:
                badge_text, badge_color = "Неверно", Theme.DANGER
        else:
            badge_text, badge_color = "Ответ не проверен", Theme.TEXT_TERTIARY
        badge = QLabel(badge_text)
        badge.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            f"color: {badge_color}; background: transparent;"
        )
        head.addWidget(badge)

        spent = elapsed.get(str(number - 1)) or elapsed.get(number - 1)
        head.addWidget(QLabel(f"Время: {_format_elapsed(spent)}"))
        head.addStretch()
        expand_btn = make_button("Развернуть", "secondary", "fa5s.expand", 26)
        expand_btn.clicked.connect(lambda _c=False: self._expand_image(entry, number))
        head.addWidget(expand_btn)
        card.body.addLayout(head)

        path = self._image_path(entry, number)
        pixmap = QPixmap(path) if path else QPixmap()
        if not pixmap.isNull() and max(pixmap.width(), pixmap.height()) > 1600:
            pixmap = pixmap.scaled(
                1600, 1600, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        canvas = TaskCanvas(card)
        canvas.setFixedHeight(250)
        canvas.set_field_style(False)
        canvas.set_drawing_enabled(False)
        canvas.set_placeholder(f"Картинка задания {number} не найдена")
        canvas.set_pixmap(pixmap if not pixmap.isNull() else None)
        strokes = self._strokes(entry, number)
        canvas.set_base_strokes(strokes, self._canvas_size(entry), "#E11D48")
        card.body.addWidget(canvas)

        answer_label = QLabel(
            f"Ответ ученика: {answer or '—'}"
            + (f" · Верно: {correct}" if correct else "")
        )
        answer_label.setWordWrap(True)
        answer_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f"color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        card.body.addWidget(answer_label)
        return card

    def _expand_image(
        self, entry: pending_sessions.DeferredSession, number: int
    ) -> None:
        path = self._image_path(entry, number)
        if not path:
            QMessageBox.information(
                self, "Отложенные тесты", f"Картинка задания {number} не найдена."
            )
            return
        dialog = ImageViewerDialog(
            path, f"Задание {number} — {entry.student}", self
        )
        dialog.show()

    def _open_sessions_dir(self) -> None:
        folder = pending_sessions.sessions_dir(self.filepath)
        if not os.path.isdir(folder):
            QMessageBox.information(
                self, "Отложенные тесты", f"Папка отложенных сессий не найдена:\n{folder}"
            )
            return
        open_file(folder)
