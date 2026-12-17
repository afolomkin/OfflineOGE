"""Раздел «Справка» админки: темы, окна и тексты с картинками.

Темы лежат в отдельной базе справки (``help.db``), поэтому редактор здесь
не трогает ``database.db``: правка подсказки не ждёт освобождения базы.
Кнопка «?» в окне появляется сразу после сохранения темы.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.admin.help_editor import HelpTopicDialog
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.widgets import fit_table_columns, make_button
from app.ui_qt.help import service
from app.ui_qt.help.links import help_button, open_help, refresh_help
from app.ui_qt.help.targets import target_label
from app.ui_qt.stats.common import (
    build_header,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme


class HelpPage(QWidget):
    """Список тем справки: добавить, изменить, удалить, открыть."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._topics: list[service.HelpTopic] = []
        self._visible: list[service.HelpTopic] = []
        self._build_ui()
        self._load()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Справка для учителя",
            "Темы открываются кнопкой «?» рядом с окном. Пока для окна нет "
            "темы, кнопка не показывается.",
            "fa5s.question-circle",
        )
        actions = header.layout()
        actions.setSpacing(8)
        actions.addWidget(
            help_button(
                "help_admin",
                "Справка: как пользоваться справочником",
                parent=self,
            )
        )
        add_btn = make_button("Добавить тему", "primary", "fa5s.plus", height=32)
        add_btn.clicked.connect(self._add_topic)
        actions.addWidget(add_btn)
        open_btn = make_button("Открыть справку", "secondary", "fa5s.book", height=32)
        open_btn.setToolTip("Открыть плавающее окно справки")
        open_btn.clicked.connect(self._open_help)
        actions.addWidget(open_btn)
        layout.addWidget(header)

        stats = QHBoxLayout()
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(10)
        self.chip_total, self.chip_total_val = summary_chip("Тем", "0")
        self.chip_bound, self.chip_bound_val = summary_chip(
            "С кнопкой «?»", "0", Theme.SUCCESS
        )
        self.chip_free, self.chip_free_val = summary_chip("Только в списке", "0")
        for chip in (self.chip_total, self.chip_bound, self.chip_free):
            stats.addWidget(chip)
        stats.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Поиск по темам…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(240)
        self.search_input.setFixedHeight(Theme.CONTROL_HEIGHT)
        self.search_input.setStyleSheet(
            f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
            f" border: 1px solid {Theme.BORDER};"
            f" border-radius: {Theme.RADIUS_SM}px; padding: 4px 10px;"
            f" font-size: {Theme.FONT_SIZE_BODY}px;"
            f" color: {Theme.TEXT_PRIMARY}; }}"
            f"QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.search_input.textChanged.connect(lambda _text: self._render())
        stats.addWidget(self.search_input)

        edit_btn = make_button("Изменить", "secondary", "fa5s.pen", height=32)
        edit_btn.clicked.connect(self._edit_selected)
        stats.addWidget(edit_btn)
        delete_btn = make_button("Удалить", "danger", "fa5s.trash-alt", height=32)
        delete_btn.clicked.connect(self._delete_selected)
        stats.addWidget(delete_btn)
        layout.addLayout(stats)

        self.table = stats_table(["Тема", "Окно", "Обновлена"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.Interactive)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.itemDoubleClicked.connect(lambda _item: self._edit_selected())
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
            f" color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        layout.addWidget(self.status_label)

    # ------------------------------------------------------------------ data
    def _load(self) -> None:
        try:
            self._topics = service.topics()
        except Exception as exc:  # noqa: BLE001 — база справки на диске
            self._topics = []
            self._visible = []
            self._render()
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось прочитать базу справки:\n{exc}"
            )
            return
        self._render()

    def _render(self) -> None:
        needle = self.search_input.text().strip().lower()
        self._visible = (
            [topic for topic in self._topics if needle in topic.search_text]
            if needle
            else list(self._topics)
        )
        self.table.setRowCount(len(self._visible))
        for row, topic in enumerate(self._visible):
            title = QTableWidgetItem(topic.title)
            title.setToolTip(topic.summary or topic.title)
            window = QTableWidgetItem(target_label(topic.window_key))
            if topic.window_key:
                window.setForeground(QColor(Theme.SUCCESS))
            updated = QTableWidgetItem(topic.updated_at or "—")
            updated.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 0, title)
            self.table.setItem(row, 1, window)
            self.table.setItem(row, 2, updated)
        fit_table_columns(
            self.table, min_width=90, max_width=340, fill_column=0
        )

        bound = sum(1 for topic in self._topics if topic.window_key)
        self.chip_total_val.setText(str(len(self._topics)))
        self.chip_bound_val.setText(str(bound))
        self.chip_free_val.setText(str(len(self._topics) - bound))
        if not self._topics:
            self._set_status(
                "Тем пока нет. Нажмите «Добавить тему» — кнопка «?» появится "
                "в выбранном окне.",
                Theme.WARNING,
            )
        elif not self._visible:
            self._set_status("По запросу ничего не найдено.", Theme.TEXT_TERTIARY)
        else:
            self._set_status(
                f"Показано {len(self._visible)} из {len(self._topics)} тем.",
                Theme.TEXT_TERTIARY,
            )

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {color};"
            "background: transparent;"
        )

    def _selected_topic(self) -> service.HelpTopic | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._visible):
            return self._visible[row]
        return None

    # --------------------------------------------------------------- actions
    def _add_topic(self) -> None:
        dialog = HelpTopicDialog(None, self)
        if dialog.exec() == QDialog.Accepted and dialog.saved is not None:
            self._load()
            refresh_help()
            self._set_status(
                f"Тема «{dialog.saved.title}» сохранена.", Theme.SUCCESS
            )

    def _edit_selected(self) -> None:
        topic = self._selected_topic()
        if topic is None:
            QMessageBox.information(
                self, "Тема не выбрана", "Выделите тему в списке."
            )
            return
        dialog = HelpTopicDialog(topic, self)
        if dialog.exec() == QDialog.Accepted and dialog.saved is not None:
            self._load()
            refresh_help()
            self._set_status(
                f"Тема «{dialog.saved.title}» сохранена.", Theme.SUCCESS
            )

    def _delete_selected(self) -> None:
        topic = self._selected_topic()
        if topic is None:
            QMessageBox.information(
                self, "Тема не выбрана", "Выделите тему в списке."
            )
            return
        if not ask_yes_no(
            self,
            "Удалить тему",
            f"Удалить тему «{topic.title}»?\n\n"
            "Если она была привязана к окну, кнопка «?» там пропадёт.",
            yes_text="Удалить",
        ):
            return
        try:
            removed = service.delete_topic(topic.id)
        except Exception as exc:  # noqa: BLE001 — диск/права/занятость базы
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось удалить тему:\n{exc}"
            )
            return
        self._load()
        refresh_help()
        self._set_status(
            "Тема удалена." if removed else "Тема уже удалена.",
            Theme.SUCCESS if removed else Theme.WARNING,
        )

    def _open_help(self) -> None:
        topic = self._selected_topic()
        open_help(self, topic_id=topic.id if topic is not None else None)


__all__ = ["HelpPage"]
