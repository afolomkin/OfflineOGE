"""Раздел «Кто онлайн» Qt-админки.

Показывает компьютеры, которые прямо сейчас работают с папкой данных.
Присутствие определяется по heartbeat-файлам из ``<данные>/presence``:
каждый запущенный экземпляр обновляет свой файл раз в полминуты.
Записи, которые не обновлялись дольше 90 секунд, считаются завершёнными.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import computer_names, lan_monitor, presence, remote_assist
from app.core.action_log import log_action
from app.ui_qt.admin.lan_monitor_view import LanMonitorWindow
from app.ui_qt.admin.online_view import OnlineTeacherWindow
from app.ui_qt.admin.remote_view import RemoteViewWindow
from app.ui_qt.design.widgets import (
    Card,
    empty_state,
    fit_table_columns,
    make_button,
)
from app.ui_qt.stats.common import (
    build_header,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.stats.single_flight import SingleFlightLoader
from app.ui_qt.theme import Theme


def _format_time(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")
    except (OSError, ValueError):
        return "—"


def _section_name(value: str) -> str:
    return {
        "home": "Главная",
        "profile": "Мой прогресс",
        "testing": "Тестирование",
        "stats": "Статистика",
        "admin": "Администратор",
    }.get(value, value or "—")


def _version_parts(value: str) -> tuple[int, ...]:
    parts = []
    for chunk in str(value or "").split("."):
        digits = "".join(char for char in chunk if char.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def _supports_remote_view(entry: presence.PresenceEntry) -> bool:
    """Умеет ли версия на компьютере присылать кадры экрана."""
    version = str(entry.version or "").strip()
    if not version:
        return False
    return _version_parts(version) >= _version_parts(remote_assist.MIN_CLIENT_VERSION)


def _load_presence_snapshot(
    filepath: str,
) -> tuple[list[presence.PresenceEntry], dict[str, str]]:
    """Читает presence-файлы и имена ПК в фоновом потоке без блокировки GUI."""
    if not filepath:
        return [], {}
    try:
        raw_entries = presence.read_entries(filepath)
        entries = presence.collapse_by_computer(raw_entries)
    except Exception as exc:
        print(f"[presence] не удалось прочитать активные записи: {exc}")
        entries = []

    # Копия имён рядом с базой читается с диска, а не запросом к базе:
    # список обновляется каждые 5 секунд, и SELECT в database.db на каждом
    # шаге — лишняя нагрузка на общую базу. Копию обновляет set_name,
    # поэтому переименование с другого ПК видно сразу. В базу идём только
    # если копии ещё нет (первый запуск/её удалили) — load_names заодно
    # её и создаст.
    names: dict[str, str] = {}
    try:
        if os.path.exists(computer_names.cache_path(filepath)):
            names = computer_names.cached_names(filepath)
        else:
            names = computer_names.load_names(filepath)
    except Exception:
        names = {}
    return list(entries), names


class PresencePage(QWidget):
    """Список активных компьютеров и выбранных учеников."""

    REFRESH_MS = 5000

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._entries: list[presence.PresenceEntry] = []
        self._monitor_window: LanMonitorWindow | None = None
        self._remote_window: RemoteViewWindow | None = None
        self._online_window: OnlineTeacherWindow | None = None
        self._loader = SingleFlightLoader(self)
        self._refresh_seq = 0
        self._timer = QTimer(self)
        self._timer.setInterval(self.REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Кто сейчас работает",
            "Компьютеры, которые прямо сейчас используют эту папку данных. "
            "Обновление — каждые 5 секунд.",
            "fa5s.desktop",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        self.rename_btn = make_button(
            "Переименовать", "secondary", "fa5s.pen"
        )
        self.rename_btn.setEnabled(False)
        self.rename_btn.setToolTip(
            "Задать понятное имя компьютера для журнала и списка"
        )
        self.rename_btn.clicked.connect(self._rename_computer)
        header.layout().addWidget(self.rename_btn)
        self.monitor_btn = make_button(
            "Монитор класса", "primary", "fa5s.th-large"
        )
        self.monitor_btn.setToolTip(
            "Сетка экранов всех компьютеров в реальном времени: нажмите на "
            "миниатюру — откроется экран крупно, можно включить управление "
            "мышью и клавиатурой и развернуть во весь экран. Прямой канал по "
            "локальной сети; для старых версий предусмотрен просмотр через "
            "общую папку."
        )
        self.monitor_btn.clicked.connect(self._open_monitor)
        header.layout().addWidget(self.monitor_btn)

        self.view_btn = make_button(
            "Смотреть экран (SMB)", "secondary", "fa5s.desktop"
        )
        self.view_btn.setEnabled(False)
        self.view_btn.setToolTip(
            "Старый способ через общую папку: примерно один кадр в секунду, "
            "можно рисовать подсказки поверх теста или закрыть OfflineOGE. "
            f"Работает на компьютерах с версией {remote_assist.MIN_CLIENT_VERSION} "
            "и новее; нужен для старых версий и как запасной канал."
        )
        self.view_btn.clicked.connect(self._open_remote)
        header.layout().addWidget(self.view_btn)

        self.online_btn = make_button(
            "По коду (интернет)", "primary", "fa5s.globe"
        )
        self.online_btn.setToolTip(
            "Подключиться к домашнему компьютеру ученика через интернет по 6-значному коду: "
            "просмотр экрана, пометки пером, указка и управление программой."
        )
        self.online_btn.clicked.connect(self._open_online_assist)
        header.layout().addWidget(self.online_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_online, self.chip_online_val = summary_chip(
            "Сейчас работают", "0", Theme.SUCCESS
        )
        self.chip_students, self.chip_students_val = summary_chip(
            "С выбранным учеником", "0", Theme.PRIMARY
        )
        self.chip_updated, self.chip_updated_val = summary_chip(
            "Обновлено", "—", Theme.TEXT_SECONDARY
        )
        for chip in (self.chip_online, self.chip_students, self.chip_updated):
            chips.addWidget(chip)
        chips.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Поиск: ученик, класс, ПК…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(220)
        self.search_input.setFixedHeight(30)
        self.search_input.textChanged.connect(self._render_filtered)
        chips.addWidget(self.search_input)

        self.section_filter = QComboBox()
        self.section_filter.setFixedHeight(30)
        self.section_filter.addItems(["Все разделы", "Тестирование", "Кабинет", "Прочее"])
        self.section_filter.currentIndexChanged.connect(self._render_filtered)
        chips.addWidget(self.section_filter)
        layout.addLayout(chips)

        self._all_entries: list[presence.PresenceEntry] = []
        self._names_cache: dict[str, str] = {}

        card = Card(margins=(18, 14, 18, 14), spacing=8)
        self.table = stats_table(
            [
                "Компьютер",
                "Версия",
                "Пользователь Windows",
                "Ученик",
                "Раздел программы",
                "Запуск",
                "Активность",
            ]
        )
        self.table.setMinimumHeight(240)
        self.table.setSortingEnabled(True)
        fit_table_columns(self.table, min_width=90, max_width=320, fill_column=0)
        self.table.itemSelectionChanged.connect(self._update_view_button)
        self.table.doubleClicked.connect(lambda _index: self._open_remote())
        card.body.addWidget(self.table, 1)

        self.empty = empty_state(
            "Сейчас никто не работает",
            "Запустите программу на компьютере — он появится здесь "
            "в течение 30 секунд.",
        )
        card.body.addWidget(self.empty, 1)
        self.empty.hide()

        layout.addWidget(card, 1)

        hint = QLabel(
            f"Обновление каждые {presence.HEARTBEAT_INTERVAL_MS // 1000} с · "
            "«Монитор класса» показывает экраны всех ПК в реальном времени · "
            "двойной клик по строке — старый просмотр через общую папку (SMB) · "
            f"удалённый просмотр доступен с версии {remote_assist.MIN_CLIENT_VERSION}+"
        )
        hint.setToolTip(
            f"Отметка обновляется каждые {presence.HEARTBEAT_INTERVAL_MS // 1000} с; "
            f"через {presence.STALE_AFTER_SECONDS} с без активности компьютер скрывается.\n"
            "«Монитор класса» — аналог Veyon: сетка живых миниатюр, увеличенный "
            "экран, управление мышью и клавиатурой по прямому каналу в локальной "
            f"сети (ученику нужна версия {lan_monitor.LAN_MONITOR_MIN_VERSION}+). "
            "Для старых версий и как запасной "
            "вариант используется просмотр через общую папку.\n"
            "Кнопка «Переименовать» задаёт понятное имя вместо WIN-…."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._loader.invalidate()
        if self._monitor_window is not None:
            try:
                self._monitor_window.close()
            except Exception:
                pass
            self._monitor_window = None
        if self._remote_window is not None:
            try:
                self._remote_window.close()
            except Exception:
                pass
            self._remote_window = None
        super().hideEvent(event)

    def refresh(self) -> None:
        filepath = getattr(_state, "filepath", "") or ""
        if self._loader.is_busy:
            return
        self._refresh_seq += 1
        self._loader.submit(
            (filepath, self._refresh_seq),
            lambda path=filepath: _load_presence_snapshot(path),
            self._apply_snapshot,
            self._on_refresh_error,
        )

    def _on_refresh_error(self, exc: Exception) -> None:
        print(f"[presence] не удалось обновить список онлайн: {exc}")

    def _apply_snapshot(
        self, snapshot: tuple[list[presence.PresenceEntry], dict[str, str]]
    ) -> None:
        entries, names = snapshot
        self._all_entries = list(entries)
        self._names_cache = dict(names)
        self.chip_online_val.setText(str(len(self._all_entries)))
        self.chip_students_val.setText(
            str(sum(1 for entry in self._all_entries if entry.student))
        )
        self.chip_updated_val.setText(datetime.now().strftime("%H:%M:%S"))
        self._render_filtered()

    def _render_filtered(self) -> None:
        selected = self._selected_entry()
        selected_id = selected.instance_id if selected is not None else ""
        query = (self.search_input.text() or "").strip().lower()
        mode = self.section_filter.currentText()
        names = self._names_cache

        filtered: list[presence.PresenceEntry] = []
        for entry in self._all_entries:
            sec_title = _section_name(entry.section)
            if mode == "Тестирование" and "тест" not in sec_title.lower():
                continue
            if mode == "Кабинет" and "прогресс" not in sec_title.lower() and "кабинет" not in sec_title.lower():
                continue
            if mode == "Прочее" and (
                "тест" in sec_title.lower()
                or "прогресс" in sec_title.lower()
                or "кабинет" in sec_title.lower()
            ):
                continue
            if query:
                shown_name = computer_names.lookup(names, entry.computer_name or "") or ""
                haystack = " ".join(
                    (
                        shown_name,
                        entry.computer_name or "",
                        entry.username or "",
                        entry.student or "",
                        sec_title,
                    )
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(entry)

        self._entries = filtered
        self._entries_by_id = {e.instance_id: e for e in filtered}
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for entry in filtered:
            row = self.table.rowCount()
            self.table.insertRow(row)
            real_name = entry.computer_name or ""
            shown_name = computer_names.lookup(names, real_name) or "—"
            values = [
                shown_name,
                entry.version or "—",
                entry.username or "—",
                entry.student or "—",
                _section_name(entry.section),
                _format_time(entry.started_at),
                _format_time(entry.heartbeat_at or entry.updated_at),
            ]
            for column, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                if column == 0:
                    item.setData(Qt.UserRole, entry.instance_id)
                    if real_name:
                        item.setToolTip(
                            f"Настоящее имя: {real_name}"
                            if shown_name != real_name
                            else real_name
                        )
                elif column == 1:
                    item.setToolTip(
                        f"Версия программы: {entry.version}"
                        if entry.version
                        else "Версия не определена — скорее всего, на компьютере "
                        f"сборка ниже {remote_assist.MIN_CLIENT_VERSION}. Удалённый просмотр не работает."
                    )
                self.table.setItem(row, column, item)
        self.table.setSortingEnabled(was_sorting)
        selected_row = -1
        if selected_id:
            for row in range(self.table.rowCount()):
                it = self.table.item(row, 0)
                if it is not None and it.data(Qt.UserRole) == selected_id:
                    selected_row = row
                    break
        if selected_row >= 0:
            self.table.selectRow(selected_row)
        else:
            self.table.clearSelection()
        self.table.blockSignals(False)
        self._update_view_button()

        has_rows = bool(filtered)
        self.table.setVisible(has_rows)
        self.empty.setVisible(not has_rows)
        if has_rows:
            fit_table_columns(
                self.table, min_width=90, max_width=320, fill_column=0
            )
            self.table.horizontalHeader().setSectionResizeMode(
                0, QHeaderView.Stretch
            )

    # ------------------------------------------------------------- actions
    def _selected_entry(self) -> presence.PresenceEntry | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        row = rows[0].row()
        item = self.table.item(row, 0)
        if item is not None:
            inst_id = item.data(Qt.UserRole)
            if inst_id and inst_id in getattr(self, "_entries_by_id", {}):
                return self._entries_by_id[inst_id]
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def _update_view_button(self) -> None:
        has_selection = self._selected_entry() is not None
        self.view_btn.setEnabled(has_selection)
        self.rename_btn.setEnabled(has_selection)

    def _rename_computer(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        filepath = getattr(_state, "filepath", "") or ""
        real = entry.computer_name or ""
        if not filepath or not real:
            return
        current = computer_names.display_name(filepath, real)
        name, accepted = QInputDialog.getText(
            self,
            "Имя компьютера",
            f"Как показывать компьютер {real} в журнале и списке?\n\n"
            "Пустое поле или исходное имя вернёт название WIN-….",
            text=current,
        )
        if not accepted:
            return
        name = name.strip()
        if len(name) > computer_names.MAX_DISPLAY_NAME:
            QMessageBox.warning(
                self,
                "Имя компьютера",
                f"Имя не должно быть длиннее "
                f"{computer_names.MAX_DISPLAY_NAME} символов.",
            )
            return

        reset = not name or name == real
        if reset and current == real:
            return
        if not reset:
            clash = [
                raw
                for raw in computer_names.raw_names_for(filepath, name)
                if raw != real
            ]
            if clash:
                QMessageBox.warning(
                    self,
                    "Имя компьютера",
                    f"Имя «{name}» уже занято компьютером {clash[0]}.\n"
                    "Выберите другое название.",
                )
                return

        if reset:
            ok = computer_names.clear_name(filepath, real)
            action = f"Сброшено имя компьютера {real} (было «{current}»)"
        else:
            ok = computer_names.set_name(filepath, real, name)
            action = f"Компьютер {real} переименован: «{current}» → «{name}»"
        if not ok:
            QMessageBox.warning(
                self,
                "Имя компьютера",
                "Не удалось сохранить имя. Проверьте доступ к папке данных.",
            )
            return
        log_action(action)
        self.refresh()

    def _open_monitor(self) -> None:
        if self._monitor_window is not None:
            try:
                self._monitor_window.show()
                self._monitor_window.raise_()
                self._monitor_window.activateWindow()
                return
            except RuntimeError:
                self._monitor_window = None
        window = LanMonitorWindow(getattr(_state, "filepath", "") or "", self)
        window.setAttribute(Qt.WA_DeleteOnClose, True)
        # Сравниваем по ссылке: отложенное destroyed старого окна не должно
        # сбрасывать ссылку на уже открытое новое окно монитора.
        window.destroyed.connect(
            lambda *_args, w=window: self._on_monitor_destroyed(w)
        )
        self._monitor_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_monitor_destroyed(self, window=None) -> None:
        if window is None or self._monitor_window is window:
            self._monitor_window = None

    def _open_remote(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        if not _supports_remote_view(entry):
            filepath = getattr(_state, "filepath", "") or ""
            name = (
                computer_names.display_name(filepath, entry.computer_name)
                or entry.computer_name
                or "компьютер"
            )
            shown = entry.version or "не определена"
            answer = QMessageBox.question(
                self,
                "Удалённый просмотр",
                f"На компьютере {name} версия {shown}, а для показа экрана "
                f"нужна {remote_assist.MIN_CLIENT_VERSION} или новее.\n\n"
                "Скорее всего, кадры не придут: обновите программу на этом "
                "компьютере.\n\nОткрыть окно всё равно?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        if self._remote_window is not None:
            try:
                self._remote_window.close()
            except Exception:
                pass
            self._remote_window = None
        window = RemoteViewWindow(entry, _state.filepath, self)
        window.setAttribute(Qt.WA_DeleteOnClose, True)
        window.destroyed.connect(self._on_remote_destroyed)
        self._remote_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_remote_destroyed(self, *_args) -> None:
        self._remote_window = None

    def _open_online_assist(self) -> None:
        if self._online_window is not None:
            self._online_window.show()
            self._online_window.raise_()
            self._online_window.activateWindow()
            return
        window = OnlineTeacherWindow(self)
        window.setAttribute(Qt.WA_DeleteOnClose, True)
        window.destroyed.connect(self._on_online_destroyed)
        self._online_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_online_destroyed(self, *_args) -> None:
        self._online_window = None

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        if self._monitor_window is not None:
            try:
                self._monitor_window.close()
            except Exception:
                pass
            self._monitor_window = None
        if self._remote_window is not None:
            try:
                self._remote_window.close()
            except Exception:
                pass
            self._remote_window = None
        if self._online_window is not None:
            try:
                self._online_window.close()
            except Exception:
                pass
            self._online_window = None
        super().closeEvent(event)


__all__ = ["PresencePage"]
