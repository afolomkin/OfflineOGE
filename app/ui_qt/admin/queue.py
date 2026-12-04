"""Раздел «Очередь сдачи» Qt-админки.

Показывает записи, которые программа сохранила локально и не смогла сразу
записать в общую базу (см. :mod:`app.core.result_queue`), и карантин —
просроченные записи, в которых лежат ответы и рисунки ученика.

Раньше карантин не показывался нигде: учитель не узнавал, что работы
учеников не доехали. Здесь же виден текст последней ошибки и есть кнопки
«Отправить сейчас» и «Повторить всё».

Отдельным блоком — лишние файлы в папке данных (копии базы, старый общий
файл отложенных тестов, старые сборки обновления). Молча их не удаляем:
показываем список с размером, удаление — кнопкой и с записью в журнал.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.action_log import log_action
from app.core import pending_sessions, program_sync, result_queue
from app.core import computer_names
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.widgets import Card, fit_table_columns, make_button
from app.ui_qt.stats.common import (
    build_header,
    db_path,
    open_file,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme

#: Подписи статусов очереди. «Отправлено» — итог ручной отправки: файл
#: после успеха удаляется, строку показываем только до обновления списка.
STATUS_TEXT = {
    result_queue.STATUS_WAITING: "ждёт отправки",
    result_queue.STATUS_ERROR: "ошибка",
    result_queue.STATUS_QUARANTINE: "карантин",
}
STATUS_SENT = "отправлено"


def _status_color() -> dict[str, str]:
    """Цвета статусов очереди под текущую тему."""
    return {
        result_queue.STATUS_WAITING: Theme.TEXT_SECONDARY,
        result_queue.STATUS_ERROR: Theme.DANGER,
        result_queue.STATUS_QUARANTINE: Theme.WARNING,
        STATUS_SENT: Theme.SUCCESS,
    }


def _format_time(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M")
    except (OSError, ValueError):
        return "—"


def _file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _human_size(size: int) -> str:
    """Размер по-человечески: 28,4 МБ."""
    value = float(max(0, int(size)))
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            text = f"{value:.0f}" if unit == "Б" else f"{value:.1f}".replace(".", ",")
            return f"{text} {unit}"
        value /= 1024
    return f"{size} Б"


def _entry_key(entry: result_queue.QueueEntry) -> str:
    return entry.uid or entry.path


def _cached_computer_names(base_path: str) -> dict[str, str]:
    """Копия имён компьютеров; пусто, если модуль ещё старого образца."""
    getter = getattr(computer_names, "cached_names", None)
    return getter(base_path) if callable(getter) else {}


def _scan_data_junk(base_path: str) -> list[tuple[str, int, str]]:
    """Лишние файлы в папке данных: имя, размер, тип.

    Список намеренно узкий: только известные копии базы, старый общий файл
    отложенных тестов и старые сборки обновления. Всё остальное в папке
    данных — чужое, его не трогаем.
    """
    result: list[tuple[str, int, str]] = []
    try:
        names = os.listdir(base_path)
    except OSError:
        return result
    for name in sorted(names):
        path = os.path.join(base_path, name)
        if not os.path.isfile(path):
            continue
        lowered = name.lower()
        if name.startswith("database") and "копия" in name:
            kind = "копия базы"
        elif lowered.startswith("database.db.bak"):
            kind = "резервная копия базы"
        elif name == pending_sessions.LEGACY_FILENAME:
            kind = "старый общий файл отложенных тестов"
        else:
            continue
        result.append((name, _file_size(path), kind))
    return result


class QueuePage(QWidget):
    """Очередь сдачи и карантин: что не доехало до базы."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self._rows: list[result_queue.QueueEntry] = []
        self._display_rows: list[result_queue.QueueEntry] = []
        self._sent: dict[str, result_queue.QueueEntry] = {}
        #: Сохранённые понятные имена компьютеров (без запроса к базе).
        self._computer_names: dict[str, str] = {}
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Очередь сдачи",
            "Результаты, которые сохранились локально и ещё не доехали до "
            "общей базы, и карантин — просроченные записи с ответами и "
            "рисунками ученика. Двойной клик по строке — полный текст ошибки.",
            "fa5s.paper-plane",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_waiting, self.chip_waiting_val = summary_chip(
            "Ждут отправки", "0", Theme.TEXT_SECONDARY
        )
        self.chip_quarantine, self.chip_quarantine_val = summary_chip(
            "Карантин", "0", Theme.WARNING
        )
        self.chip_error, self.chip_error_val = summary_chip(
            "Ошибки", "0", Theme.DANGER
        )
        for chip in (self.chip_waiting, self.chip_quarantine, self.chip_error):
            chips.addWidget(chip)
        chips.addStretch()
        layout.addLayout(chips)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.send_btn = make_button("Отправить сейчас", "primary", "fa5s.paper-plane")
        self.send_btn.setToolTip("Дослать выделенные записи в базу")
        self.send_btn.clicked.connect(self._send_selected)
        actions.addWidget(self.send_btn)
        self.send_all_btn = make_button("Повторить всё", "success", "fa5s.redo")
        self.send_all_btn.setToolTip("Попробовать дослать очередь и карантин целиком")
        self.send_all_btn.clicked.connect(self._send_all)
        actions.addWidget(self.send_all_btn)
        self.open_btn = make_button("Папка очереди", "secondary", "fa5s.folder-open")
        self.open_btn.clicked.connect(self._open_queue_dir)
        actions.addWidget(self.open_btn)
        actions.addStretch()
        layout.addLayout(actions)

        self.table = stats_table(
            [
                "Компьютер",
                "Ученик",
                "Класс",
                "Вариант",
                "Создано",
                "Попытки",
                "Статус",
                "Последняя ошибка",
            ]
        )
        self.table.itemSelectionChanged.connect(self._update_details)
        self.table.doubleClicked.connect(lambda _idx: self._update_details())
        # Отправлять и удалять можно сразу несколько строк.
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        layout.addWidget(self.table, 2)

        details_card = Card(margins=(16, 12, 16, 12), spacing=6)
        details_card.body.addWidget(self._section_title("Выбранная запись"))
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setFixedHeight(96)
        self.details.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {Theme.BG_CARD};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" color: {Theme.TEXT_PRIMARY}; font-size: 12px; }}"
        )
        details_card.body.addWidget(self.details)
        layout.addWidget(details_card)

        layout.addWidget(self._build_junk_card())

    def _section_title(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        return label

    def _hint(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        return label

    def _build_junk_card(self) -> Card:
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self._section_title("Лишние файлы в папке данных"))
        top.addStretch()
        self.delete_btn = make_button("Удалить выбранное", "danger", "fa5s.trash-alt", 32)
        self.delete_btn.setEnabled(False)
        self.delete_btn.clicked.connect(self._delete_junk)
        top.addWidget(self.delete_btn)
        self.cleanup_update_btn = make_button(
            "Убрать старые сборки", "secondary", "fa5s.broom", 32
        )
        self.cleanup_update_btn.clicked.connect(self._cleanup_update_builds)
        top.addWidget(self.cleanup_update_btn)
        card.body.addLayout(top)

        self.junk_hint = self._hint(
            "Копии базы, старый общий файл отложенных тестов и старые сборки "
            "обновления. Автоматически не удаляем: отметьте нужные строки и "
            "нажмите «Удалить выбранное» — действие попадёт в журнал."
        )
        card.body.addWidget(self.junk_hint)

        self.junk_table = stats_table(["Файл", "Размер", "Тип"])
        self.junk_table.setMinimumHeight(110)
        self.junk_table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.junk_table.itemSelectionChanged.connect(self._update_junk_buttons)
        self.junk_table.doubleClicked.connect(lambda _idx: self._open_junk())
        card.body.addWidget(self.junk_table, 1)

        self.junk_empty = self._hint(
            "Лишних файлов не найдено — папка данных в порядке."
        )
        card.body.addWidget(self.junk_empty)
        return card

    # ---------------------------------------------------------------- data
    def refresh(self) -> None:
        """Перечитывает очередь и папку данных, сбрасывает отметки отправки."""
        self._sent.clear()
        self._rows = result_queue.list_queue()
        self._computer_names = (
            _cached_computer_names(self.filepath) if self.filepath else {}
        )
        self._load_junk()
        self._populate()

    def _shown_computer(self, entry: result_queue.QueueEntry) -> str:
        """Понятное имя компьютера: из копии имён, иначе настоящее."""
        return computer_names.lookup(
            self._computer_names, entry.computer_name
        ) or "—"

    def _key(self, entry: result_queue.QueueEntry) -> str:
        return _entry_key(entry)

    def _all_rows(self) -> list[result_queue.QueueEntry]:
        """Очередь с диска плюс отправленные за этот просмотр строки."""
        known = {self._key(entry) for entry in self._rows}
        extra = [
            entry for key, entry in self._sent.items() if key not in known
        ]
        return [*self._rows, *extra]

    def _populate(self) -> None:
        rows = self._all_rows()
        self._display_rows = rows
        self.table.setRowCount(len(rows))
        status_color = _status_color()
        for row_idx, entry in enumerate(rows):
            sent = self._key(entry) in self._sent
            status = STATUS_SENT if sent else STATUS_TEXT.get(entry.status, entry.status)
            error_text = (entry.error or "").strip()
            error_cell = error_text.splitlines()[0][:120] if error_text else "—"
            values = (
                self._shown_computer(entry),
                entry.student_name or "—",
                entry.klass or "—",
                entry.variant or "—",
                _format_time(entry.created),
                str(entry.attempts),
                status,
                error_cell,
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col != 7:
                    item.setTextAlignment(Qt.AlignCenter)
                if col == 6:
                    color = status_color.get(
                        STATUS_SENT if sent else entry.status, Theme.TEXT_SECONDARY
                    )
                    item.setForeground(QColor(color))
                self.table.setItem(row_idx, col, item)

        self.chip_waiting_val.setText(
            str(sum(1 for e in self._rows if e.status == result_queue.STATUS_WAITING))
        )
        self.chip_quarantine_val.setText(
            str(sum(1 for e in self._rows if e.quarantined))
        )
        self.chip_error_val.setText(
            str(sum(1 for e in self._rows if e.status == result_queue.STATUS_ERROR))
        )

        if rows:
            fit_table_columns(self.table, min_width=70, max_width=260, fill_column=7)
            self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        self._update_details()

    def _update_details(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            self.details.setPlainText(
                "Выделите строку, чтобы увидеть путь файла и полный текст ошибки."
            )
            return
        lines = [
            f"Компьютер: {self._shown_computer(entry)}",
            f"Файл: {entry.path}",
            f"Размер: {_human_size(entry.size)} · попыток: {entry.attempts}"
            f" · создано: {_format_time(entry.created)}",
            f"Ошибка: {entry.error or 'нет'}",
        ]
        self.details.setPlainText("\n".join(lines))

    def _selected_entry(self) -> result_queue.QueueEntry | None:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            return None
        row = selected[0].row()
        if 0 <= row < len(self._display_rows):
            return self._display_rows[row]
        return None

    def _selected_entries(self) -> list[result_queue.QueueEntry]:
        result: list[result_queue.QueueEntry] = []
        for index in self.table.selectionModel().selectedRows():
            row = index.row()
            if 0 <= row < len(self._display_rows):
                result.append(self._display_rows[row])
        return result

    # ------------------------------------------------------------- действия
    def _entry_label(self, entry: result_queue.QueueEntry) -> str:
        name = entry.student_name or "без имени"
        parts = [name, f"вариант {entry.variant or '—'}"]
        computer = self._shown_computer(entry)
        if computer != "—":
            parts.insert(0, computer)
        return " · ".join(parts)

    def _send_selected(self) -> None:
        entries = self._selected_entries()
        if not entries:
            QMessageBox.information(
                self,
                "Отправка",
                "Выделите записи в таблице, которые нужно дослать в базу.",
            )
            return
        data_dir = self.filepath or ""
        target_db = db_path()
        sent = 0
        errors: list[str] = []
        for entry in entries:
            ok, error = result_queue.send_now(entry.path, data_dir, target_db)
            if ok:
                self._sent[self._key(entry)] = entry
                sent += 1
            else:
                errors.append(f"{self._entry_label(entry)}: {error}")

        # Перечитываем список: у неудачных строк обновился текст ошибки.
        self._rows = result_queue.list_queue()
        self._populate()

        if sent:
            log_action(
                f"Очередь сдачи: отправлено вручную записей — {sent}"
            )
        lines = [f"Отправлено: {sent}."]
        if errors:
            lines.append("")
            lines.append("Не удалось отправить:")
            lines.extend(f"• {text}" for text in errors)
        box = QMessageBox.information if not errors else QMessageBox.warning
        box(self, "Отправка очереди", "\n".join(lines))

    def _send_all(self) -> None:
        data_dir = self.filepath or ""
        target_db = db_path()
        self.setCursor(Qt.WaitCursor)
        try:
            sent, failed = result_queue.send_all(data_dir, target_db)
        finally:
            self.unsetCursor()
        self.refresh()
        log_action(
            f"Очередь сдачи: «Повторить всё» — отправлено {sent}, с ошибкой {failed}"
        )
        QMessageBox.information(
            self,
            "Повторить всё",
            f"Отправлено записей: {sent}.\nС ошибкой: {failed}.\n\n"
            "Карантинные записи, которые по-прежнему не уходят, остаются "
            "на месте — их последняя ошибка видна в таблице.",
        )

    def _open_queue_dir(self) -> None:
        folder = result_queue.local_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Очередь сдачи", f"Не удалось открыть папку:\n{exc}")
            return
        if os.path.isdir(folder):
            open_file(folder)

    # ------------------------------------------------------- лишние файлы
    def _junk_rows(self) -> list[dict]:
        """Строки таблицы лишних файлов: папка данных плюс старые сборки."""
        base = self.filepath or ""
        rows: list[dict] = []
        for name, size, kind in _scan_data_junk(base):
            rows.append(
                {
                    "name": name,
                    "size": size,
                    "kind": kind,
                    "path": os.path.join(base, name),
                    "build": False,
                }
            )
        update_path = program_sync.update_dir(base)
        for name in program_sync.list_published_exe(update_path):
            full = os.path.join(update_path, name)
            rows.append(
                {
                    "name": f"update/{name}",
                    "size": _file_size(full),
                    "kind": "старая сборка обновления",
                    "path": full,
                    "build": True,
                }
            )
        return rows

    def _load_junk(self) -> None:
        rows = self._junk_rows()
        self._junk_rows_cache = rows
        self.junk_table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            values = (row["name"], _human_size(row["size"]), row["kind"])
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col != 0:
                    item.setTextAlignment(Qt.AlignCenter)
                self.junk_table.setItem(row_idx, col, item)
        if rows:
            fit_table_columns(
                self.junk_table, min_width=70, max_width=340, fill_column=0
            )
        self.junk_empty.setVisible(not rows)
        self.junk_table.setVisible(bool(rows))
        self.cleanup_update_btn.setEnabled(
            any(row["build"] for row in rows)
        )
        self.cleanup_update_btn.setToolTip(
            "Удалить старые сборки start-<версия>.exe из папки update"
        )
        self._update_junk_buttons()

    def _selected_junk(self) -> list[dict]:
        rows = getattr(self, "_junk_rows_cache", [])
        result: list[dict] = []
        for index in self.junk_table.selectionModel().selectedRows():
            row = index.row()
            if 0 <= row < len(rows):
                result.append(rows[row])
        return result

    def _update_junk_buttons(self) -> None:
        self.delete_btn.setEnabled(bool(self._selected_junk()))

    def _open_junk(self) -> None:
        rows = self._selected_junk()
        if not rows:
            return
        folder = os.path.dirname(rows[0]["path"])
        if os.path.isdir(folder):
            open_file(folder)

    def _delete_junk(self) -> None:
        rows = self._selected_junk()
        if not rows:
            return
        names = "\n".join(f"• {row['name']} ({_human_size(row['size'])})" for row in rows)
        if not ask_yes_no(
            self,
            "Удаление лишних файлов",
            f"Удалить выбранные файлы?\n\n{names}\n\n"
            "Копии базы и старый файл отложенных тестов больше не нужны, "
            "если перенос прошёл. Действие будет записано в журнал.",
            yes_text="Удалить",
            default_no=True,
        ):
            return

        base = self.filepath or ""
        removed: list[str] = []
        problems: list[str] = []
        for row in rows:
            name = row["name"]
            # Старый общий файл нельзя убирать, пока не подтверждён перенос.
            if row["kind"].startswith("старый общий файл"):
                status = pending_sessions.migration_status(base)
                if not status.migrated:
                    pending_sessions.migrate_now(base)
                    status = pending_sessions.migration_status(base)
                if not status.migrated:
                    problems.append(
                        f"{name}: перенос не подтверждён, файл оставлен"
                    )
                    continue
            # Старые сборки перепроверяем тем же правилом, что и уборка:
            # актуальную сборку из manifest.json удалять нельзя.
            if row["build"]:
                update_path = program_sync.update_dir(base)
                if os.path.basename(name) not in program_sync.list_published_exe(update_path):
                    problems.append(f"{name}: сборка ещё нужна, оставлена")
                    continue
            try:
                os.remove(row["path"])
            except OSError as exc:
                problems.append(f"{name}: {exc}")
                continue
            removed.append(name)

        if removed:
            log_action(
                "Удалены лишние файлы в папке данных: " + ", ".join(removed)
            )
        self._load_junk()
        self._populate()
        lines = [f"Удалено файлов: {len(removed)}."]
        if problems:
            lines.append("")
            lines.extend(problems)
        box = QMessageBox.information if not problems else QMessageBox.warning
        box(self, "Удаление лишних файлов", "\n".join(lines))

    def _cleanup_update_builds(self) -> None:
        base = self.filepath or ""
        update_path = program_sync.update_dir(base)
        stale = program_sync.list_published_exe(update_path)
        if not stale:
            QMessageBox.information(
                self,
                "Старые сборки",
                "Старых сборок обновления не найдено.",
            )
            return
        names = "\n".join(f"• {name}" for name in stale)
        if not ask_yes_no(
            self,
            "Удаление старых сборок",
            f"Удалить {len(stale)} старых сборок из папки update?\n\n{names}\n\n"
            "Сборка, которую ждёт обновление (из manifest.json), и запущенный "
            "сейчас файл останутся на месте.",
            yes_text="Удалить",
            default_no=True,
        ):
            return
        removed = program_sync.cleanup_published_exe(update_path)
        self._load_junk()
        QMessageBox.information(
            self,
            "Старые сборки",
            f"Удалено сборок: {len(removed)}.",
        )


__all__ = ["QueuePage"]
