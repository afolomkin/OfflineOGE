"""Раздел «Здоровье базы» Qt-админки.

Показывает размер базы, основные счётчики, результат ``quick_check``,
список резервных копий и проблемные записи (тесты без ученика, возможные
дубликаты). Копию можно создать вручную, осиротевшие тесты — удалить
после подтверждения; перед удалением автоматически делается копия.
"""

from __future__ import annotations

import os
import time
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import (
    backup,
    db_guard,
    error_log,
    presence,
    result_queue,
    write_lease,
    write_lock,
    writer_lease,
)
from app.core.db_health import build_report, delete_orphan_tests
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.widgets import Card, fit_table_columns, make_button
from app.ui_qt.stats.common import (
    build_header,
    open_file,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme

#: Сколько последних строк журнала показывать в диалоге.
ERROR_LOG_LINES = 300


def _mono_font() -> QFont:
    """Моноширинный шрифт системы: журналы читаются по столбцам."""
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    font.setPointSize(10)
    font.setFixedPitch(True)
    return font


def human_size(size: int) -> str:
    """Размер в удобных единицах: 3.1 МБ, 812 КБ, 0 Б."""
    value = float(max(0, int(size)))
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            return f"{value:.0f} {unit}" if unit == "Б" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} ГБ"


def _format_time(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M")
    except (OSError, ValueError):
        return "—"


def _format_iso(value: str) -> str:
    """ISO-дата из базы → «дд.мм.гггг чч:мм», если получится."""
    text = (value or "").strip()
    if not text:
        return "—"
    try:
        return datetime.fromisoformat(text).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return text


def _format_age(seconds: float) -> str:
    """«3 мин назад», «2 ч назад»."""
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return "меньше минуты назад"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} мин назад"
    hours = minutes // 60
    if hours < 48:
        return f"{hours} ч назад"
    return f"{hours // 24} дн назад"


def _section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


def _fit_table(table, *, min_width: int, max_width: int, fill_column: int) -> None:
    """Подгоняет колонки и растягивает ``fill_column`` на остаток ширины."""
    fit_table_columns(
        table, min_width=min_width, max_width=max_width, fill_column=fill_column
    )
    table.horizontalHeader().setSectionResizeMode(fill_column, QHeaderView.Stretch)
    header_item = table.horizontalHeaderItem(fill_column)
    if header_item is not None:
        header_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)


class HealthPage(QWidget):
    """Сводка состояния базы и управление резервными копиями."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report = None
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Здоровье базы",
            "Резервные копии, целостность и проблемные записи. "
            "Все проверки — только чтение; изменения — по кнопке.",
            "fa5s.database",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_size, self.chip_size_val = summary_chip("Размер базы", "—")
        self.chip_students, self.chip_students_val = summary_chip("Ученики", "0")
        self.chip_tests, self.chip_tests_val = summary_chip("Тесты", "0")
        self.chip_backups, self.chip_backups_val = summary_chip(
            "Копии", "0", Theme.SUCCESS
        )
        self.chip_problems, self.chip_problems_val = summary_chip(
            "Проблемы", "0", Theme.DANGER
        )
        for chip in (
            self.chip_size,
            self.chip_students,
            self.chip_tests,
            self.chip_backups,
            self.chip_problems,
        ):
            chips.addWidget(chip)
        chips.addStretch()
        layout.addLayout(chips)

        layout.addWidget(self._build_lock_card())
        layout.addWidget(self._build_integrity_card())
        layout.addWidget(self._build_error_log_card())
        layout.addWidget(self._build_backups_card(), 3)
        layout.addWidget(self._build_problems_card(), 2)

    def _build_lock_card(self) -> Card:
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(_section_title("Блокировка базы"))
        self.lock_status = QLabel("—")
        self.lock_status.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        top.addWidget(self.lock_status)
        top.addStretch()
        probe_btn = make_button("Проверить блокировку", "secondary", "fa5s.lock", 32)
        probe_btn.clicked.connect(self._probe_lock)
        top.addWidget(probe_btn)
        help_btn = make_button("Что делать", "ghost", "fa5s.question-circle", 32)
        help_btn.clicked.connect(self._show_lock_help)
        top.addWidget(help_btn)
        log_btn = make_button("Журнал сторожа", "ghost", "fa5s.file-alt", 32)
        log_btn.clicked.connect(self._open_watchdog_log)
        top.addWidget(log_btn)
        card.body.addLayout(top)
        self.lock_detail = _hint("")
        card.body.addWidget(self.lock_detail)
        self.lock_writers = _hint("")
        card.body.addWidget(self.lock_writers)
        self.lock_gate = _hint("")
        card.body.addWidget(self.lock_gate)
        self.lock_writer = _hint("")
        card.body.addWidget(self.lock_writer)
        self.lock_clients = _hint("")
        card.body.addWidget(self.lock_clients)
        return card

    def _build_integrity_card(self) -> Card:
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(_section_title("Целостность базы"))
        self.integrity_status = QLabel("—")
        self.integrity_status.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        top.addWidget(self.integrity_status)
        top.addStretch()
        check_btn = make_button("Проверить снова", "secondary", "fa5s.stethoscope", 32)
        check_btn.clicked.connect(self._check_integrity)
        top.addWidget(check_btn)
        open_btn = make_button("Папка данных", "ghost", "fa5s.folder-open", 32)
        open_btn.clicked.connect(self._open_data_dir)
        top.addWidget(open_btn)
        card.body.addLayout(top)
        self.integrity_detail = _hint("")
        card.body.addWidget(self.integrity_detail)
        return card

    def _build_error_log_card(self) -> Card:
        """Карточка «Журнал ошибок»: падения старта и слотов Qt."""
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(_section_title("Журнал ошибок"))
        self.error_log_status = QLabel("—")
        self.error_log_status.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        top.addWidget(self.error_log_status)
        top.addStretch()
        show_btn = make_button(
            "Показать последние ошибки", "secondary", "fa5s.list-ul", 32
        )
        show_btn.clicked.connect(self._show_error_log)
        top.addWidget(show_btn)
        open_btn = make_button("Открыть журнал", "ghost", "fa5s.file-alt", 32)
        open_btn.clicked.connect(self._open_error_log)
        top.addWidget(open_btn)
        card.body.addLayout(top)
        self.error_log_detail = _hint("")
        card.body.addWidget(self.error_log_detail)
        return card

    def _build_backups_card(self) -> Card:
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_section_title("Резервные копии"))
        top.addStretch()
        self.verify_btn = make_button("Проверить", "secondary", "fa5s.stethoscope", 32)
        self.verify_btn.clicked.connect(self._verify_selected)
        top.addWidget(self.verify_btn)
        self.restore_btn = make_button("Восстановить", "danger", "fa5s.history", 32)
        self.restore_btn.clicked.connect(self._restore_selected)
        top.addWidget(self.restore_btn)
        create_btn = make_button("Создать копию", "primary", "fa5s.plus", 32)
        create_btn.clicked.connect(self._create_backup)
        top.addWidget(create_btn)
        folder_btn = make_button("Открыть папку", "secondary", "fa5s.folder-open", 32)
        folder_btn.clicked.connect(self._open_backup_dir)
        top.addWidget(folder_btn)
        card.body.addLayout(top)
        card.body.addWidget(
            _hint(
                f"Автоматически — раз в сутки при запуске программы "
                f"(и обязательно перед обновлением схемы). Хранится "
                f"{backup.KEEP_BACKUPS} копий database.db и "
                f"{backup.KEEP_DRAFTS} копии drafts.db: черновики — "
                f"промежуточные данные, а база крупнее "
                f"{human_size(backup.DRAFTS_MAX_BACKUP_BYTES)} не "
                f"копируется. Выберите копию: «Проверить» читает её, "
                f"«Восстановить» подменяет рабочую базу."
            )
        )

        self.backup_table = stats_table(["Файл", "Размер", "Создана"])
        self.backup_table.setMinimumHeight(150)
        self.backup_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.backup_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.backup_table.itemSelectionChanged.connect(self._update_backup_actions)
        _fit_table(self.backup_table, min_width=90, max_width=420, fill_column=0)
        card.body.addWidget(self.backup_table, 1)

        self.backup_empty = _hint(
            "Копий пока нет. Первая создастся при следующем запуске программы."
        )
        card.body.addWidget(self.backup_empty)
        self._update_backup_actions()
        return card

    def _build_problems_card(self) -> Card:
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_section_title("Проблемные записи"))
        top.addStretch()
        self.delete_btn = make_button(
            "Удалить осиротевшие", "danger", "fa5s.trash-alt", 32
        )
        self.delete_btn.clicked.connect(self._delete_orphans)
        top.addWidget(self.delete_btn)
        card.body.addLayout(top)

        self.problems_summary = _hint("")
        card.body.addWidget(self.problems_summary)
        self.duplicates_label = _hint("")
        card.body.addWidget(self.duplicates_label)

        self.orphan_table = stats_table(["ID записи", "ID ученика", "Дата теста"])
        self.orphan_table.setMinimumHeight(110)
        _fit_table(self.orphan_table, min_width=90, max_width=320, fill_column=2)
        card.body.addWidget(self.orphan_table, 1)
        return card

    # ------------------------------------------------------------- данные
    def refresh(self) -> None:
        base = _state.filepath
        report = build_report(base)
        self._report = report

        self.chip_size_val.setText(human_size(report.database_size))
        students = next(
            (item.count for item in report.counts if item.table == "students"), 0
        )
        tests = next(
            (item.count for item in report.counts if item.title == "Тесты"), 0
        )
        self.chip_students_val.setText(str(students))
        self.chip_tests_val.setText(str(tests))

        copies = [
            info
            for info in backup.list_backups(base)
            if os.path.isfile(os.path.join(base, "database.db"))
        ]
        self.chip_backups_val.setText(str(len(copies)))
        problems = report.orphan_count + len(report.duplicates)
        self.chip_problems_val.setText(str(problems))

        self._render_integrity(report)
        self._render_error_log()
        self._render_backups(base, report)
        self._render_problems(report)
        self._render_lock(None)

    def _render_integrity(self, report) -> None:
        if report.error:
            text, color = f"Недоступна: {report.error}", Theme.DANGER
            detail = "Проверьте, что папка данных существует и доступна."
        elif report.integrity_ok:
            text, color = "В порядке", Theme.SUCCESS
            detail = (
                f"quick_check: ok · схема v{report.schema_version} · "
                f"база {human_size(report.database_size)}, "
                f"черновики {human_size(report.drafts_size)}"
            )
        else:
            first_line = report.integrity_message.splitlines()[0] if report.integrity_message else ""
            text, color = "Есть замечания", "#D97706"
            detail = (
                f"{first_line}\n"
                "Данные читаются, но лучше сделать копию и показать отчёт разработчику. "
                "Полная проверка: SQLite integrity_check."
            )
        self.integrity_status.setText(text)
        self.integrity_status.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {color}; background: transparent;"
        )
        self.integrity_detail.setText(detail)

    def _render_error_log(self) -> None:
        """Состояние журнала ошибок: путь, время последней записи, размер."""
        path = error_log.log_path()
        try:
            stat = os.stat(path)
        except OSError:
            stat = None
        if stat is None or stat.st_size <= 0:
            self.error_log_status.setText("Записей нет")
            self.error_log_status.setStyleSheet(
                f"font-size: 13px; font-weight: 600; color: {Theme.SUCCESS};"
                "background: transparent;"
            )
            self.error_log_detail.setText(
                f"Падений не зафиксировано. Файл: {path}. "
                "Сюда попадают исключения при старте и внутри окон."
            )
            return
        self.error_log_status.setText("Есть записи")
        self.error_log_status.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {Theme.WARNING};"
            "background: transparent;"
        )
        self.error_log_detail.setText(
            f"Последняя запись: {_format_time(stat.st_mtime)} · "
            f"{human_size(stat.st_size)} · {path}"
        )

    def _render_backups(self, base: str, report) -> None:
        infos = backup.list_backups(base)
        self.backup_table.setRowCount(len(infos))
        for row, info in enumerate(infos):
            values = (
                info.name,
                human_size(info.size),
                _format_time(info.modified),
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if col == 0
                    else Qt.AlignCenter
                )
                if col == 0:
                    # Путь к копии в данных строки: кнопки «Проверить» и
                    # «Восстановить» работают по выделенной строке.
                    item.setData(Qt.ItemDataRole.UserRole, info.path)
                self.backup_table.setItem(row, col, item)
        _fit_table(self.backup_table, min_width=90, max_width=460, fill_column=0)
        self.backup_empty.setVisible(not infos)
        self._update_backup_actions()

    def _render_problems(self, report) -> None:
        parts = [f"Тестов без ученика: {report.orphan_count}"]
        parts.append(f"Возможных дубликатов: {len(report.duplicates)}")
        self.problems_summary.setText(" · ".join(parts))

        if report.duplicates:
            lines = []
            for group in report.duplicates[:5]:
                years = f" · {group.academic_year}" if group.academic_year else ""
                lines.append(f"{group.fio} ({group.klass}{years}) — {group.count} записи")
            if len(report.duplicates) > 5:
                lines.append(f"…и ещё {len(report.duplicates) - 5}")
            self.duplicates_label.setText("Дубликаты: " + "; ".join(lines))
            self.duplicates_label.setVisible(True)
        else:
            self.duplicates_label.setVisible(False)

        examples = report.orphan_examples
        self.orphan_table.setVisible(bool(examples))
        self.orphan_table.setRowCount(len(examples))
        for row, orphan in enumerate(examples):
            values = (str(orphan.id), str(orphan.student_id), _format_iso(orphan.test_date))
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter if col == 2 else Qt.AlignCenter
                )
                item.setForeground(QColor(Theme.TEXT_SECONDARY))
                self.orphan_table.setItem(row, col, item)
        _fit_table(self.orphan_table, min_width=90, max_width=320, fill_column=2)

        self.delete_btn.setEnabled(report.orphan_count > 0)

    # ------------------------------------------------------------ блокировка
    @staticmethod
    def _stale_clients(base: str) -> list[str]:
        """Копии программы, которые давно не подавали признаков жизни."""
        now = time.time()
        try:
            entries = presence.collapse_by_computer(
                presence.read_entries(base, include_stale=True)
            )
        except Exception:
            return []
        stale: list[tuple[float, str]] = []
        for entry in entries:
            moment = entry.heartbeat_at or entry.updated_at
            if not moment:
                continue
            age = now - moment
            if age <= presence.STALE_AFTER_SECONDS:
                continue
            if age > presence.CLEANUP_AFTER_SECONDS:
                continue
            label = entry.computer_name or "без имени"
            if entry.username:
                label += f" / {entry.username}"
            section = (entry.section or "").strip()
            if section:
                label += f" ({section})"
            stale.append((moment, f"{label} — {_format_age(age)}"))
        stale.sort(key=lambda item: item[0], reverse=True)
        return [text for _, text in stale[:5]]

    def _render_lock(self, status) -> None:
        if status is None:
            # Автоматическая проба на сетевой базе может ждать несколько
            # секунд, поэтому состояние проверяется только по кнопке:
            # при открытии страницы показываем данные файлов.
            modified, size = 0.0, 0
            database = os.path.join(_state.filepath or "", "database.db")
            try:
                stat = os.stat(database)
                modified, size = stat.st_mtime, stat.st_size
            except OSError:
                pass
            journal = os.path.join(_state.filepath or "", "database.db-journal")
            text, color = "Не проверялась", Theme.TEXT_SECONDARY
            detail = (
                f"Нажмите «Проверить блокировку». База {human_size(size)}, "
                f"изменена {_format_time(modified)}"
                + (
                    f", есть остаток журнала от {_format_time(os.path.getmtime(journal))}"
                    if os.path.exists(journal)
                    else ""
                )
                + "."
            )
        elif status.locked:
            text, color = "Заблокирована", Theme.DANGER
            detail = (
                f"Запись сейчас недоступна: {status.error or 'database is locked'}. "
                f"Проба ждала {status.waited:.1f} с. "
                f"Файл базы изменён {_format_time(status.database_modified)}."
            )
        elif status.error:
            text, color = "Не удалось проверить", "#D97706"
            detail = status.error
        else:
            text, color = "Свободна", Theme.SUCCESS
            detail = (
                f"Запись возможна · база {human_size(status.database_size)} · "
                f"изменена {_format_time(status.database_modified)} · "
                f"режим журнала: {status.journal_mode or '—'}"
            )
        self.lock_status.setText(text)
        self.lock_status.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {color};"
            "background: transparent;"
        )
        self.lock_detail.setText(detail)
        self._render_writers(status)
        self._render_gate()
        self._render_writer()

        stale = self._stale_clients(_state.filepath or "")
        if status is None or not status.locked:
            self.lock_clients.setText(
                ("Давно не отвечали: " + "; ".join(stale) + ".") if stale else ""
            )
            self.lock_clients.setVisible(bool(stale))
            return
        if stale:
            self.lock_clients.setText(
                "Вероятно, базу держат зависшие копии: "
                + "; ".join(stale)
                + ". Закройте программу на этих компьютерах или перезагрузите их."
            )
        else:
            self.lock_clients.setText(
                "Зависших копий в списке работающих нет: блокировку может "
                "держать другой процесс (антивирус, копирование, служба "
                "сервера) или копия, которая не успела записать heartbeat. "
                "Нажмите «Что делать»."
            )
        self.lock_clients.setVisible(True)

    def _render_gate(self) -> None:
        """Замок записи: кто именно пишет прямо сейчас."""
        try:
            gate = write_lock.status(_state.filepath or "")
        except Exception as exc:  # noqa: BLE001 — диагностика не должна падать
            self.lock_gate.setText(f"Замок записи: не удалось прочитать ({exc}).")
            return
        if not gate.enabled:
            self.lock_gate.setText(
                "Замок записи: выключен — папка данных недоступна для записи."
            )
            return
        if not gate.locked:
            self.lock_gate.setText(
                "Замок записи: свободен — писать может любая копия."
            )
            return
        holder = gate.holder
        name = holder.display_name() if holder is not None else "неизвестный ПК"
        what = f" · {holder.label}" if holder is not None and holder.label else ""
        if gate.held_by_me:
            state = "эта копия программы"
        elif gate.stale:
            state = "не отвечает, будет перехвачен"
        else:
            state = "работает"
        age_text = "меньше секунды" if gate.age < 1.0 else f"{gate.age:.0f} с"
        self.lock_gate.setText(
            f"Замок записи: держит {name} ({age_text}, {state}){what}."
        )

    def _render_writer(self) -> None:
        """Кто применяет общую очередь результатов."""
        try:
            base = _state.filepath or ""
            writer_lease.configure(base)
            holder = writer_lease.status()
            age = writer_lease.holder_age() if holder is not None else 0.0
            waiting = result_queue.pending(base)
        except Exception as exc:  # noqa: BLE001 — диагностика не должна падать
            self.lock_writer.setText(f"Писатель очереди: не удалось прочитать ({exc}).")
            return
        if holder is None:
            text = (
                "Писатель очереди: не выбран — результаты тестов ждут в inbox. "
                "Они применятся, когда запустится любая копия 4.1.26+."
            )
        else:
            name = holder.display_name()
            if writer_lease.is_writer():
                state = "эта копия"
            elif age > writer_lease.LEASE_TTL_SECONDS:
                state = "не отвечает, аренда скоро перейдёт другой копии"
            else:
                state = "работает"
            age_text = "меньше секунды" if age < 1.0 else f"{age:.0f} с"
            text = (
                f"Писатель очереди: {name} ({age_text}, {state}). "
                f"В очереди: {waiting}."
            )
        self.lock_writer.setText(text)

    def _render_writers(self, status) -> None:
        """Показывает заявки «кто пишет»: они и выдают держателя блокировки.

        Заявку оставляет сама копия программы перед записью и обновляет,
        пока запись идёт. Если компьютер завис, время в заявке замирает —
        это и есть вероятный владелец блокировки на файловом сервере.
        """
        try:
            entries = write_lease.read_entries(_state.filepath or "")
        except Exception:  # noqa: BLE001 — диагностика не должна падать
            entries = []
        if not entries:
            self.lock_writers.setText(
                "Заявок на запись нет: копии этой версии сейчас в базу не "
                "пишут. Блокировку может держать старая версия программы, "
                "копирование файла, антивирус или служба сервера."
            )
            self.lock_writers.setStyleSheet(
                f"font-size: 11px; color: {Theme.TEXT_TERTIARY};"
                "background: transparent;"
            )
            self.lock_writers.setVisible(True)
            return

        moment = time.time()
        stale = [entry for entry in entries if entry.stale(moment)]
        long_running = [
            entry
            for entry in entries
            if not entry.stale(moment) and entry.duration >= 60.0
        ]
        parts = []
        for entry in entries[:6]:
            if entry.stale(moment):
                state = f"не отвечает {_format_age(entry.age(moment))}"
            else:
                state = f"пишет {_format_age(entry.duration)}"
            parts.append(
                entry.display_name()
                + " — "
                + state
                + (f", операция: {entry.label}" if entry.label else "")
            )
        text = "Кто пишет в базу: " + "; ".join(parts) + "."
        if stale:
            names = ", ".join(entry.display_name() for entry in stale[:4])
            text += (
                f" Зависшие заявки: {names}. Вероятнее всего, базу держит "
                "именно этот компьютер: закройте на нём программу или "
                "перезагрузите его."
            )
        elif long_running:
            names = ", ".join(entry.display_name() for entry in long_running[:4])
            text += (
                f" Долгая запись: {names}. Если это длится минутами, копия "
                "могла зависнуть в commit: закройте её или перезагрузите ПК."
            )
        locked = bool(status is not None and getattr(status, "locked", False))
        if stale and locked:
            color = Theme.DANGER
        elif long_running:
            color = Theme.WARNING
        else:
            color = Theme.TEXT_TERTIARY
        self.lock_writers.setStyleSheet(
            f"font-size: 11px; color: {color}; background: transparent;"
        )
        self.lock_writers.setText(text)
        self.lock_writers.setVisible(True)

    def _probe_lock(self) -> None:
        status = db_guard.probe_lock(_state.filepath, timeout=1.0)
        self._render_lock(status)
        if status.locked:
            QMessageBox.warning(
                self,
                "База заблокирована",
                "Запись в базу сейчас невозможна: её держит другой процесс.\n\n"
                f"{self.lock_clients.text()}\n\n"
                "Кнопка «Что делать» подскажет порядок действий.",
            )
        elif status.error:
            QMessageBox.warning(
                self,
                "Проверка не удалась",
                f"Не удалось проверить блокировку:\n{status.error}",
            )
        else:
            QMessageBox.information(
                self,
                "База свободна",
                "Запись в базу сейчас возможна: проба взяла и сразу отпустила "
                "блокировку.",
            )

    def _show_lock_help(self) -> None:
        state = "включён" if db_guard.is_installed() else "выключен"
        QMessageBox.information(
            self,
            "Если база заблокирована",
            "1. Нажмите «Проверить блокировку» и посмотрите строку «Кто "
            "пишет в базу». Если время заявки давно не обновлялось, этот "
            "компьютер и держит блокировку: закройте на нём программу "
            "(диспетчер задач → OfflineOGE) или перезагрузите его.\n"
            "2. Если заявок нет, блокировку держит старая версия программы, "
            "копирование файла, антивирус или служба файлового сервера.\n"
            "3. Где лежит папка данных:\n"
            "   • Windows-сервер или обычный ПК — перезапустите службу "
            "«Сервер» (LanmanServer) либо компьютер;\n"
            "   • Linux/Samba (например, SCHOOL-SERVER) — на сервере: "
            "«sudo smbstatus --locks», затем «sudo systemctl restart smbd» "
            "(или «sudo kill -9 <pid>» только для зависшей сессии);\n"
            "   • NAS — перезапустите службу SMB в веб-панели.\n"
            "4. Чтобы зависшие сессии отпускали блокировку сами, на Samba "
            "добавьте «deadtime = 10» в раздел [global] файла "
            "/etc/samba/smb.conf и выполните «sudo systemctl reload smbd».\n"
            "5. Питание сервера не выключайте: оборванная запись оставляет "
            "журнал, и база восстанавливается при следующем открытии.\n\n"
            f"Сторож базы: {state}, порог {db_guard.stuck_seconds():.0f} с. "
            "Когда незавершённая запись задерживается дольше порога, сторож "
            "пишет предупреждение в журнал ошибок и в журнал сторожа, "
            "продолжает ждать и повторяет мягкое прерывание запроса не чаще, "
            f"чем раз в {db_guard.INTERRUPT_RETRY_SECONDS:.0f} с. Программу "
            "он не закрывает: чтобы освободить базу, закройте копию, которая "
            "её держит, или перезагрузите тот компьютер.\n"
            "Длительные операции (импорт учеников, массовое сохранение) "
            "вмешательство подавляют: пока такая операция идёт, сторож запрос "
            "не прерывает и предупреждений не показывает.\n\n"
            f"Журнал сторожа: {db_guard.log_path()}",
        )

    def _open_watchdog_log(self) -> None:
        path = db_guard.log_path()
        if not os.path.isfile(path):
            QMessageBox.information(
                self,
                "Журнал сторожа",
                "Событий пока нет: ни одна запись не зависала.",
            )
            return
        open_file(path)

    # ---------------------------------------------------------- журнал ошибок
    def _open_error_log(self) -> None:
        """Открывает файл журнала системным просмотрщиком."""
        path = error_log.log_path()
        if not os.path.isfile(path):
            QMessageBox.information(
                self,
                "Журнал ошибок",
                "Записей пока нет: ошибок при запуске и в работе не было.\n\n"
                f"Файл появится здесь: {path}",
            )
            self._render_error_log()
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _show_error_log(self) -> None:
        """Показывает последние строки журнала в окне только для чтения."""
        self._error_log_dialog().exec()

    def _error_log_dialog(self) -> QDialog:
        """Окно с последними строками журнала.

        Отдельным методом: окно можно собрать без запуска модального цикла.
        """
        path = error_log.log_path()
        text = error_log.tail(ERROR_LOG_LINES)
        dialog = QDialog(self)
        dialog.setWindowTitle("Журнал ошибок")
        dialog.resize(920, 560)
        page_background(dialog)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(_section_title("Последние ошибки"))

        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setFont(_mono_font())
        view.setPlainText(text or "Записей пока нет.")
        layout.addWidget(view, 1)
        layout.addWidget(
            _hint(f"Файл: {path} · показаны последние {ERROR_LOG_LINES} строк")
        )

        bottom = QHBoxLayout()
        bottom.addStretch()
        open_btn = make_button("Открыть файл", "secondary", "fa5s.file-alt", 32)
        open_btn.clicked.connect(self._open_error_log)
        bottom.addWidget(open_btn)
        close_btn = make_button("Закрыть", "primary", None, 32)
        close_btn.clicked.connect(dialog.accept)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)

        return dialog

    # ------------------------------------------------------------ действия
    def _check_integrity(self) -> None:
        self.refresh()
        if self._report is None:
            return
        if self._report.integrity_ok:
            QMessageBox.information(
                self, "Проверка завершена", "База в порядке: quick_check вернул ok."
            )
        else:
            QMessageBox.warning(
                self,
                "Есть замечания",
                "Проверка нашла замечания:\n\n"
                f"{self._report.integrity_message}\n\n"
                "Данные при этом читаются. Сделайте копию базы и сохраните отчёт.",
            )

    def _create_backup(self) -> None:
        result = backup.create_backup(_state.filepath, force=True)
        if result.error:
            QMessageBox.critical(self, "Ошибка", f"Не удалось создать копию:\n{result.error}")
            self.refresh()
            return
        if not result.created:
            QMessageBox.information(
                self, "Копия не создана", result.skipped or "Нет файлов для копирования."
            )
            self.refresh()
            return
        names = "\n".join(os.path.basename(path) for path in result.created)
        skipped = ""
        if result.skipped_files:
            # Крупный drafts.db по политике в копию не кладётся.
            skipped = (
                "\n\nНе скопированы (больше порога): "
                + ", ".join(result.skipped_files)
            )
        try:
            _state.utils.filelog(f"Создана резервная копия базы: {names}")
        except Exception:
            pass
        QMessageBox.information(
            self,
            "Готово",
            f"Созданы копии:\n{names}\n\nПапка: {backup.backup_dir(_state.filepath)}"
            f"{skipped}",
        )
        self.refresh()

    # ------------------------------------------------------- восстановление
    def _selected_backup(self) -> backup.BackupInfo | None:
        """Выбранная в таблице копия или ``None``, если строка не выбрана."""
        model = self.backup_table.selectionModel()
        rows = model.selectedRows() if model is not None else []
        if not rows:
            return None
        item = self.backup_table.item(rows[0].row(), 0)
        path = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not path or not os.path.isfile(path):
            return None
        try:
            stat = os.stat(path)
        except OSError:
            return None
        return backup.BackupInfo(path=path, size=stat.st_size, modified=stat.st_mtime)

    def _update_backup_actions(self) -> None:
        """Кнопки работают только при выбранной строке."""
        has_selection = self._selected_backup() is not None
        self.restore_btn.setEnabled(has_selection)
        self.verify_btn.setEnabled(has_selection)

    def _verify_selected(self) -> None:
        """``quick_check`` выбранной копии, рабочая база не меняется."""
        info = self._selected_backup()
        if info is None:
            return
        ok, message = backup.verify_backup(info.path)
        if ok:
            QMessageBox.information(
                self,
                "Копия в порядке",
                f"{info.name}\nРазмер: {human_size(info.size)}\n"
                f"Создана: {_format_time(info.modified)}\n\n"
                "quick_check вернул ok. Рабочая база не изменялась.",
            )
            return
        QMessageBox.warning(
            self,
            "Копия повреждена",
            f"{info.name}\n\n{message}\n\n"
            "Восстанавливать из неё нельзя: выберите другую копию.",
        )

    def _restore_selected(self) -> None:
        """Подменяет рабочую базу выбранной копией после подтверждения."""
        info = self._selected_backup()
        if info is None:
            return
        target = "черновики" if info.name.startswith("drafts_") else "базу"
        text = (
            f"Восстановить {target} из копии?\n\n"
            f"Копия: {info.name}\n"
            f"Создана: {_format_time(info.modified)}\n"
            f"Размер: {human_size(info.size)}\n\n"
            "Данные с момента копии затрут текущие: всё, что сохранено "
            "после неё, будет потеряно. Текущие файлы сохранятся рядом как "
            "*.before-restore_<дата>.\n\n"
            "Перед восстановлением закройте окна теста и статистики."
        )
        if not ask_yes_no(
            self,
            "Восстановление из копии",
            text,
            yes_text="Восстановить",
            default_no=True,
        ):
            return

        result = backup.restore_from_backup(_state.filepath, info.path)
        if result.rolled_back:
            QMessageBox.warning(
                self,
                "База возвращена",
                f"{result.error}\n\nКопию лучше не использовать: выберите "
                "другую. Текущие данные на месте.",
            )
            self.refresh()
            return
        if result.error:
            QMessageBox.critical(
                self,
                "Восстановление не выполнено",
                f"{result.error}\n\nРабочая база не изменена.",
            )
            self.refresh()
            return

        restored = ", ".join(result.restored)
        saved = "\n".join(os.path.basename(path) for path in result.saved) or "—"
        try:
            _state.utils.filelog(
                f"Восстановлена база из копии {info.name}: {restored}"
            )
        except Exception:
            pass
        QMessageBox.information(
            self,
            "Восстановление выполнено",
            f"Подменены: {restored}\n"
            f"Проверка целостности: {result.integrity}\n"
            f"Прежние файлы: {saved}\n\n"
            "Полностью перезапустите программу: часть соединений с базой "
            "(фоновые потоки, открытые окна) не увидит новый файл.",
        )
        self.refresh()

    def _open_backup_dir(self) -> None:
        directory = backup.backup_dir(_state.filepath)
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось открыть папку:\n{exc}")
            return
        if os.path.isdir(directory):
            open_file(directory)

    def _open_data_dir(self) -> None:
        if os.path.isdir(_state.filepath):
            open_file(_state.filepath)

    def _delete_orphans(self) -> None:
        report = self._report
        count = report.orphan_count if report is not None else 0
        if count <= 0:
            return
        if not ask_yes_no(
            self,
            "Удаление осиротевших записей",
            f"Удалить {count} записей тестов, у которых нет ученика?\n\n"
            "Они не видны в отчётах, но занимают место и искажают счётчики.\n"
            "Перед удалением будет создана резервная копия базы.",
            yes_text="Удалить",
            default_no=True,
        ):
            return

        made = backup.create_backup(_state.filepath, force=True)
        if made.error or not made.created:
            QMessageBox.critical(
                self,
                "Копия не создана",
                "Удаление отменено: не удалось сделать резервную копию.\n"
                f"{made.error or made.skipped}",
            )
            return

        try:
            removed = delete_orphan_tests(_state.filepath)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось удалить записи:\n{exc}")
            self.refresh()
            return

        try:
            _state.utils.filelog(
                f"Удалены осиротевшие записи test_history: {removed}"
            )
        except Exception:
            pass
        QMessageBox.information(
            self, "Готово", f"Удалено записей: {removed}.\nКопия сохранена в папке backup."
        )
        self.refresh()


__all__ = ["HealthPage", "human_size"]
