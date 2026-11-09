"""Раздел «Журнал действий» Qt-админки.

Показывает таблицу ``app_log``: кто, когда и на каком компьютере работал с
программой. Журнал ведётся приложением автоматически (``Utils.filelog``) и
только дополняется — страница ничего не удаляет и не правит.

Фильтры: период, компьютер и поиск по тексту действия / пользователю.
Экспорт выгружает в CSV ровно то, что видно в таблице.
"""

from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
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
from app.core import log_repo
from app.ui_qt.design.widgets import fit_table_columns, make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    filter_label,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme


PERIODS: tuple[tuple[str, int | None], ...] = (
    ("7 дней", 7),
    ("30 дней", 30),
    ("90 дней", 90),
    ("Всё время", None),
)

HEADERS = ("Дата и время", "Действие", "Пользователь", "Компьютер", "IP")


def _format_iso(value: str) -> str:
    """ISO-дата из базы → «дд.мм.гггг чч:мм»."""
    text = (value or "").strip()
    if not text:
        return "—"
    try:
        return datetime.fromisoformat(text).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return text


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


def _fit_log_table(table) -> None:
    """Дата и служебные колонки — по содержимому, действие — на остаток."""
    fit_table_columns(table, min_width=80, max_width=520, fill_column=1)
    table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    header_item = table.horizontalHeaderItem(1)
    if header_item is not None:
        header_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)


class LogsPage(QWidget):
    """Просмотр журнала действий приложения."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._entries: list[log_repo.LogEntry] = []
        self._loaded = False
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(300)
        self._search_timer.timeout.connect(self.refresh)
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Журнал действий",
            "Что происходило в программе: вход, тесты, изменения настроек. "
            "Журнал только дополняется — записи не редактируются.",
            "fa5s.history",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_total, self.chip_total_val = summary_chip("Всего записей", "0")
        self.chip_shown, self.chip_shown_val = summary_chip(
            "Показано", "0", Theme.PRIMARY
        )
        self.chip_computers, self.chip_computers_val = summary_chip(
            "Компьютеров", "0"
        )
        self.chip_last, self.chip_last_val = summary_chip(
            "Последняя запись", "—", Theme.SUCCESS
        )
        for chip in (
            self.chip_total,
            self.chip_shown,
            self.chip_computers,
            self.chip_last,
        ):
            chips.addWidget(chip)
        chips.addStretch()

        export_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        export_btn.clicked.connect(self._export_csv)
        chips.addWidget(export_btn)

        clear_btn = make_button("Сбросить фильтры", "ghost", "fa5s.undo")
        clear_btn.clicked.connect(self._reset_filters)
        chips.addWidget(clear_btn)
        layout.addLayout(chips)

        layout.addWidget(self._build_filters())

        self.table = stats_table(list(HEADERS))
        self.table.setMinimumHeight(220)
        _fit_log_table(self.table)
        layout.addWidget(self.table, 1)

        self.empty_label = _hint("")
        self.empty_label.setVisible(False)
        layout.addWidget(self.empty_label)

    def _build_filters(self) -> QWidget:
        card, row = build_filter_card()

        row.addWidget(filter_label("Период:"))
        self.period_combo = QComboBox()
        self.period_combo.setStyleSheet(combo_style())
        for title, _days in PERIODS:
            self.period_combo.addItem(title)
        self.period_combo.setFixedWidth(130)
        self.period_combo.currentIndexChanged.connect(lambda _i: self.refresh())
        row.addWidget(self.period_combo)

        row.addWidget(filter_label("Компьютер:"))
        self.computer_combo = QComboBox()
        self.computer_combo.setStyleSheet(combo_style())
        self.computer_combo.setMinimumWidth(160)
        self.computer_combo.currentIndexChanged.connect(lambda _i: self.refresh())
        row.addWidget(self.computer_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "Поиск по действию, пользователю или компьютеру…"
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedHeight(34)
        self.search_edit.setMinimumWidth(240)
        self.search_edit.setStyleSheet(
            f"QLineEdit {{ background-color: {Theme.BG_PANEL};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" padding: 4px 12px; font-size: 13px; color: {Theme.TEXT_PRIMARY}; }}"
            f" QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}"
        )
        self.search_edit.textChanged.connect(self._on_search_changed)
        row.addWidget(self.search_edit, 1)

        apply_btn = make_button("Показать", "success", "fa5s.filter")
        apply_btn.clicked.connect(self.refresh)
        row.addWidget(apply_btn)
        return card

    # ------------------------------------------------------------- данные
    def _current_days(self) -> int | None:
        index = self.period_combo.currentIndex()
        if 0 <= index < len(PERIODS):
            return PERIODS[index][1]
        return 30

    def _on_search_changed(self, _text: str) -> None:
        self._search_timer.start()

    def _reload_computers(self) -> None:
        """Обновляет список компьютеров, сохраняя выбранный."""
        current = self.computer_combo.currentText()
        computers = log_repo.log_computers(_state.filepath)
        self.computer_combo.blockSignals(True)
        self.computer_combo.clear()
        self.computer_combo.addItem("Все компьютеры")
        self.computer_combo.addItems(computers)
        index = self.computer_combo.findText(current)
        self.computer_combo.setCurrentIndex(max(0, index))
        self.computer_combo.blockSignals(False)

    def showEvent(self, event) -> None:  # noqa: N802
        # Имена компьютеров могли измениться, пока страница была скрыта.
        self._reload_computers()
        super().showEvent(event)

    def refresh(self) -> None:
        if not self._loaded:
            self._reload_computers()
            self._loaded = True

        days = self._current_days()
        computer = self.computer_combo.currentText().strip()
        if computer == "Все компьютеры":
            computer = ""
        search = self.search_edit.text().strip()

        self._entries = log_repo.fetch_log(
            _state.filepath,
            days=days,
            search=search,
            computer=computer,
            limit=5000,
        )
        self._render()

    def _render(self) -> None:
        total = log_repo.log_count(_state.filepath)
        computers = self.computer_combo.count() - 1
        span = log_repo.log_span(_state.filepath)

        self.chip_total_val.setText(str(total))
        self.chip_shown_val.setText(str(len(self._entries)))
        self.chip_computers_val.setText(str(max(0, computers)))
        self.chip_last_val.setText(_format_iso(span[1]) if span else "—")

        self.table.setRowCount(len(self._entries))
        for row, entry in enumerate(self._entries):
            values = (
                _format_iso(entry.created_at),
                entry.action,
                entry.username or "—",
                entry.computer_name or "—",
                entry.ip_address or "—",
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if col == 1
                    else Qt.AlignCenter
                )
                if col == 0:
                    item.setForeground(Qt.gray)
                elif col == 1:
                    item.setToolTip(value)
                self.table.setItem(row, col, item)
        _fit_log_table(self.table)

        if self._entries:
            self.empty_label.setVisible(False)
        else:
            filters_active = bool(self.search_edit.text().strip()) or bool(
                self.computer_combo.currentIndex() > 0
            )
            if total == 0:
                text = (
                    "Журнал пока пуст: приложение начнёт записывать действия "
                    "при следующем запуске."
                )
            elif filters_active:
                text = "По выбранным фильтрам записей нет. Попробуйте другой период или сбросьте фильтры."
            else:
                text = "За выбранный период записей нет."
            self.empty_label.setText(text)
            self.empty_label.setVisible(True)

    # ------------------------------------------------------------ действия
    def _reset_filters(self) -> None:
        self.period_combo.blockSignals(True)
        self.period_combo.setCurrentIndex(1)  # 30 дней
        self.period_combo.blockSignals(False)
        self.computer_combo.blockSignals(True)
        self.computer_combo.setCurrentIndex(0)
        self.computer_combo.blockSignals(False)
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.refresh()

    def _export_csv(self) -> None:
        if not self._entries:
            QMessageBox.information(
                self, "Экспорт", "Нет данных для экспорта. Измените фильтры."
            )
            return
        default = f"journal_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить журнал", default, "CSV (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(HEADERS)
                for entry in self._entries:
                    writer.writerow(
                        (
                            _format_iso(entry.created_at),
                            entry.action,
                            entry.username,
                            entry.computer_name,
                            entry.ip_address,
                        )
                    )
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(
            self, "Экспорт", f"Сохранено записей: {len(self._entries)}\n{path}"
        )


__all__ = ["LogsPage"]
