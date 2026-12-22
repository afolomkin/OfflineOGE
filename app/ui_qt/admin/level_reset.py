"""Раздел «Сброс к эталону» Qt-админки.

Порт Tk-панели `app/admin/level_reset.py`: задания, у которых текущий
уровень отличается от эталонного (reference_level), и сброс к эталону
после подтверждения. Здесь же настраиваются исключения для автоматического
отката, откладывается ближайший срок и показывается отчёт последнего
автоматического отката.
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import level_rollback
from app.core.tasks_repository import list_tasks, reset_all_levels_to_reference
from app.ui_qt.admin.level_recalc import _format_level
from app.ui_qt.common import ask_yes_no
from app.ui_qt.design.widgets import fit_table_columns, make_button
from app.ui_qt.stats.common import (
    build_header,
    db_path,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme

CHECK_COLUMN = 5


def _tasks_word(count: int) -> str:
    number = abs(int(count)) % 100
    if 11 <= number <= 14:
        return "заданий"
    number %= 10
    if number == 1:
        return "задание"
    if 2 <= number <= 4:
        return "задания"
    return "заданий"


def _format_date(value: str) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return "—"


class LevelResetPage(QWidget):
    """Сброс уровней заданий к эталонным."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.db = db_path()
        self._all_tasks: list[dict] = []
        self._diff_tasks: list[dict] = []
        self._raised_tasks: list[dict] = []
        self._lowered_tasks: list[dict] = []
        self._exempt_ids: set[int] = set()
        self._priority_deviations = 0
        self._row_task_ids: list[int] = []
        self._build_ui()
        self._load_preview()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Сброс уровней к эталонным",
            "Показаны задания, у которых текущий уровень отличается от эталонного. "
            "Сброс возвращает эталонные значения и необратим.",
            "fa5s.undo-alt",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self._load_preview)
        header.layout().addWidget(refresh_btn)
        self.skip_btn = make_button(
            "Отложить срок", "secondary", "fa5s.hourglass-end"
        )
        self.skip_btn.setToolTip(
            "Отказаться от ближайшего автоматического отката: следующий "
            "срок сдвинется на один период"
        )
        self.skip_btn.clicked.connect(self._skip_deadline)
        header.layout().addWidget(self.skip_btn)
        self.report_btn = make_button(
            "Отчёт последнего отката", "secondary", "fa5s.file-alt"
        )
        self.report_btn.setToolTip("Что изменил последний автоматический откат")
        self.report_btn.clicked.connect(self._show_last_report)
        header.layout().addWidget(self.report_btn)
        layout.addWidget(header)

        self.schedule_label = QLabel("")
        self.schedule_label.setWordWrap(True)
        self.schedule_label.setStyleSheet(
            f"background-color: {Theme.BG_CARD}; border: 1px solid {Theme.BORDER};"
            f"border-radius: {Theme.RADIUS_SM}px; padding: 8px 12px;"
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
        )
        layout.addWidget(self.schedule_label)

        stats = QHBoxLayout()
        self.chip_total, self.chip_total_val = summary_chip("Заданий", "0")
        self.chip_raised, self.chip_raised_val = summary_chip(
            "Повышенных", "0", "#D97706"
        )
        self.chip_lowered, self.chip_lowered_val = summary_chip(
            "Пониженных", "0", "#D97706"
        )
        self.chip_reset, self.chip_reset_val = summary_chip(
            "К сбросу", "0", Theme.DANGER
        )
        self.chip_exempt, self.chip_exempt_val = summary_chip(
            "Вне автоотката", "0", "#64748B"
        )
        self.chip_priorities, self.chip_priorities_val = summary_chip(
            "Приоритеты к откату", "0", "#7C3AED"
        )
        for chip in (
            self.chip_total,
            self.chip_raised,
            self.chip_lowered,
            self.chip_reset,
            self.chip_exempt,
            self.chip_priorities,
        ):
            stats.addWidget(chip)
        stats.addStretch()
        self.apply_btn = make_button("Сбросить уровни", "success", "fa5s.undo-alt")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self._apply_reset)
        stats.addWidget(self.apply_btn)
        self.priority_btn = make_button(
            "Откатить приоритеты", "secondary", "fa5s.sort-amount-down"
        )
        self.priority_btn.setEnabled(False)
        self.priority_btn.clicked.connect(self._apply_priority_reset)
        stats.addWidget(self.priority_btn)
        layout.addLayout(stats)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("Поиск по пути задания…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(260)
        self.search_entry.textChanged.connect(lambda _text: self._refresh_table())
        filters.addWidget(self.search_entry)
        self.show_all_check = QCheckBox("Показывать все задания")
        self.show_all_check.setToolTip(
            "Показывает и задания без отклонения — так можно исключить "
            "из автоотката любое задание"
        )
        self.show_all_check.toggled.connect(lambda _state: self._refresh_table())
        filters.addWidget(self.show_all_check)
        self.only_exempt_check = QCheckBox("Только вне автоотката")
        self.only_exempt_check.toggled.connect(lambda _state: self._refresh_table())
        filters.addWidget(self.only_exempt_check)
        self.clear_exempt_btn = make_button(
            "Вернуть все в автооткат", "secondary", "fa5s.undo"
        )
        self.clear_exempt_btn.setEnabled(False)
        self.clear_exempt_btn.clicked.connect(self._clear_exemptions)
        filters.addWidget(self.clear_exempt_btn)
        filters.addStretch(1)
        self.visible_label = QLabel("")
        self.visible_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_MUTED};"
        )
        filters.addWidget(self.visible_label)
        layout.addLayout(filters)

        self.table = stats_table(
            [
                "№",
                "Задание",
                "Текущий уровень",
                "Эталон",
                "Действие",
                "Автооткат",
            ]
        )
        self.table.setColumnWidth(0, 50)
        self.table.setColumnWidth(2, 130)
        self.table.setColumnWidth(3, 100)
        self.table.setColumnWidth(4, 110)
        self.table.setColumnWidth(5, 120)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.Interactive
        )
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        layout.addWidget(self.status_label)

    # ------------------------------------------------------------- данные
    def _load_preview(self) -> None:
        config = level_rollback.load_config(_state.filepath)
        self._exempt_ids = set(config.exempt_ids)
        self._update_schedule_label(config)
        try:
            tasks = list_tasks(_state.filepath)
            self._priority_deviations = level_rollback.count_priority_deviations(
                _state.filepath
            )
        except Exception as exc:
            self._all_tasks = []
            self._diff_tasks = []
            self._raised_tasks = []
            self._lowered_tasks = []
            self._priority_deviations = 0
            self._refresh_table()
            self._set_status(f"Не удалось загрузить задания: {exc}", Theme.DANGER)
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось прочитать задания из database.db:\n{exc}"
            )
            return

        self._all_tasks = tasks
        raised = [
            t for t in tasks if int(t["level"]) > int(t["reference_level"])
        ]
        lowered = [
            t for t in tasks if int(t["level"]) < int(t["reference_level"])
        ]
        self._raised_tasks = raised
        self._lowered_tasks = lowered
        self._diff_tasks = sorted(
            raised + lowered, key=lambda t: str(t.get("image_path") or "")
        )
        self._refresh_table()

        if not tasks:
            self._set_status("Банк заданий пуст.", "#D97706")
        elif self._diff_tasks:
            self._set_status(
                f"Отличий: {len(self._diff_tasks)} · повышенные: "
                f"{len(raised)} · пониженные: {len(lowered)}",
                "#D97706",
            )
        else:
            self._set_status("Все уровни уже совпадают с эталонными.", Theme.SUCCESS)

    def _update_schedule_label(self, config) -> None:
        next_at = (
            config.next_at
            if config.enabled
            else level_rollback.planned_next_at(
                config, False, config.period_days
            )
        )
        if config.enabled:
            text = (
                f"Автоматический откат включён: каждые {config.period_days} дн. "
                f"· следующий {_format_date(next_at)} "
                f"· последний {_format_date(config.last_at)}"
            )
        else:
            text = (
                "Автоматический откат выключен. Включить и задать период: "
                "«Администратор» → «Настройки программы» → «Автооткат»."
            )
        self.schedule_label.setText(text)
        self.skip_btn.setEnabled(bool(config.enabled))
        self.report_btn.setEnabled(level_rollback.last_report(_state.filepath) is not None)

    def _filtered_tasks(self) -> list[dict]:
        rows = list(self._all_tasks) if self.show_all_check.isChecked() else list(
            self._diff_tasks
        )
        query = self.search_entry.text().strip().lower()
        only_exempt = self.only_exempt_check.isChecked()
        result = []
        for task in rows:
            path = str(task.get("image_path") or "")
            if query and query not in path.lower():
                continue
            if only_exempt and int(task.get("id") or 0) not in self._exempt_ids:
                continue
            result.append(task)
        return result

    def _refresh_table(self) -> None:
        rows = self._filtered_tasks()
        self._render(rows)
        self._set_summary(
            len(self._all_tasks),
            len(self._raised_tasks),
            len(self._lowered_tasks),
            len(self._diff_tasks),
            len(self._exempt_ids),
            self._priority_deviations,
        )
        self.apply_btn.setEnabled(bool(self._diff_tasks))
        self.apply_btn.setText(
            f"Сбросить уровни ({len(self._diff_tasks)})"
            if self._diff_tasks
            else "Сбросить уровни"
        )
        self.priority_btn.setEnabled(self._priority_deviations > 0)
        self.priority_btn.setText(
            f"Откатить приоритеты ({self._priority_deviations})"
            if self._priority_deviations
            else "Откатить приоритеты"
        )
        self.clear_exempt_btn.setEnabled(bool(self._exempt_ids))
        self.visible_label.setText(
            f"Показано: {len(rows)} из {len(self._all_tasks)}"
        )
        if bool(self._all_tasks) and not self._diff_tasks:
            self._set_status("Все уровни уже совпадают с эталонными.", Theme.SUCCESS)

    def _render(self, rows: list[dict]) -> None:
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(rows))
            self._row_task_ids = []
            for row_idx, task in enumerate(rows):
                task_id = int(task.get("id") or 0)
                path = str(task.get("image_path") or "")
                level = int(task["level"])
                reference = int(task["reference_level"])
                is_raised = level > reference
                if level > reference:
                    action = "↓ понизить"
                    color = QColor("#DC2626")
                elif level < reference:
                    action = "↑ повысить"
                    color = QColor("#16A34A")
                else:
                    action = "—"
                    color = QColor(Theme.TEXT_MUTED)
                values = (
                    str(row_idx + 1),
                    path,
                    _format_level(level),
                    _format_level(reference),
                    action,
                )
                for col, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(
                        Qt.AlignCenter
                        if col != 1
                        else Qt.AlignLeft | Qt.AlignVCenter
                    )
                    if col == 4:
                        item.setForeground(color)
                    self.table.setItem(row_idx, col, item)

                exempt = task_id in self._exempt_ids
                check = QTableWidgetItem("")
                check.setFlags(
                    Qt.ItemIsUserCheckable
                    | Qt.ItemIsEnabled
                    | Qt.ItemIsSelectable
                )
                check.setCheckState(Qt.Unchecked if exempt else Qt.Checked)
                check.setData(Qt.UserRole, task_id)
                check.setToolTip(
                    "Не участвует в автоматическом откате"
                    if exempt
                    else "Уровень вернётся к эталону при автоматическом откате"
                )
                check.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_idx, CHECK_COLUMN, check)
                self._row_task_ids.append(task_id)
        finally:
            self.table.blockSignals(False)
        fit_table_columns(self.table, min_width=60, max_width=360, fill_column=1)

    def _set_summary(
        self,
        total: int,
        raised: int,
        lowered: int,
        reset: int,
        exempt: int,
        priorities: int,
    ) -> None:
        self.chip_total_val.setText(str(total))
        self.chip_raised_val.setText(str(raised))
        self.chip_lowered_val.setText(str(lowered))
        self.chip_reset_val.setText(str(reset))
        self.chip_exempt_val.setText(str(exempt))
        self.chip_priorities_val.setText(str(priorities))

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"font-size: 11px; color: {color};")

    # ----------------------------------------------------------- действия
    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != CHECK_COLUMN:
            return
        task_id = item.data(Qt.UserRole)
        try:
            task_id = int(task_id)
        except (TypeError, ValueError):
            return
        exempt = item.checkState() != Qt.Checked
        try:
            self._exempt_ids = set(
                level_rollback.set_task_exempt(_state.filepath, task_id, exempt)
            )
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            QMessageBox.warning(
                self,
                "Не удалось сохранить",
                f"Исключение задания не записано:\n{exc}",
            )
            return
        item.setToolTip(
            "Не участвует в автоматическом откате"
            if exempt
            else "Уровень вернётся к эталону при автоматическом откате"
        )
        path_item = self.table.item(item.row(), 1)
        path = path_item.text() if path_item is not None else ""
        self._set_status(
            f"{path}: {'исключено из' if exempt else 'возвращено в'} "
            "автоматический откат",
            "#64748B",
        )
        self._set_summary(
            len(self._all_tasks),
            len(self._raised_tasks),
            len(self._lowered_tasks),
            len(self._diff_tasks),
            len(self._exempt_ids),
            self._priority_deviations,
        )
        self.clear_exempt_btn.setEnabled(bool(self._exempt_ids))

    def _clear_exemptions(self) -> None:
        if not self._exempt_ids:
            return
        if not ask_yes_no(
            self,
            "Вернуть в автооткат",
            f"Снова учитывать в автоматическом откате все задания "
            f"({len(self._exempt_ids)})?",
            yes_text="Вернуть",
            default_no=True,
        ):
            return
        try:
            level_rollback.save_exempt_ids(_state.filepath, [])
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить исключения:\n{exc}"
            )
            return
        self._exempt_ids = set()
        self._load_preview()

    def _skip_deadline(self) -> None:
        config = level_rollback.load_config(_state.filepath)
        if not config.enabled:
            QMessageBox.information(
                self,
                "Автооткат выключен",
                "Автоматический откат выключен в настройках программы.",
            )
            return
        if not ask_yes_no(
            self,
            "Отложить автоматический откат",
            f"Отказаться от ближайшего автоматического отката "
            f"({_format_date(config.next_at)})?\n\n"
            f"Следующий срок: через {config.period_days} дн. "
            "Уровни и приоритеты сейчас не меняются.",
            yes_text="Отложить",
            default_no=True,
        ):
            return
        try:
            next_at = level_rollback.skip_next(_state.filepath)
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось отложить откат:\n{exc}"
            )
            return
        config.next_at = next_at
        self._update_schedule_label(config)
        self._set_status(
            f"Автоматический откат отложен до {_format_date(next_at)}.",
            "#64748B",
        )

    def _show_last_report(self) -> None:
        data = level_rollback.last_report(_state.filepath)
        if not data:
            QMessageBox.information(
                self,
                "Отчёт",
                "Автоматических откатов ещё не было.",
            )
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Отчёт последнего автоматического отката")
        dialog.setMinimumWidth(720)
        dialog.setMinimumHeight(520)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(10)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(level_rollback.report_text(data))
        text.setStyleSheet(
            f"QTextEdit {{ background-color: {Theme.BG_CARD};"
            f" border: 1px solid {Theme.BORDER}; border-radius: 8px;"
            f" color: {Theme.TEXT_PRIMARY}; font-size: 12px; padding: 8px; }}"
        )
        layout.addWidget(text, 1)
        close_btn = make_button("Закрыть", "primary")
        close_btn.clicked.connect(dialog.accept)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(close_btn)
        layout.addLayout(row)
        dialog.exec()

    def _apply_priority_reset(self) -> None:
        if self._priority_deviations <= 0:
            return
        if not ask_yes_no(
            self,
            "Откат приоритетов",
            f"Вернуть текущие приоритеты всех микронавыков к эталонным "
            f"({self._priority_deviations})?",
            yes_text="Откатить",
            default_no=True,
        ):
            return
        try:
            changed = level_rollback.reset_all_priorities(_state.filepath)
        except Exception as exc:  # noqa: BLE001 — база занята или недоступна
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сбросить приоритеты:\n{exc}"
            )
            return
        QMessageBox.information(
            self, "Готово", f"Приоритеты возвращены к эталонным: {changed}"
        )
        self._load_preview()

    def _apply_reset(self) -> None:
        self._load_preview()
        if not self._diff_tasks:
            return
        count = len(self._diff_tasks)
        if not ask_yes_no(
            self,
            "Подтверждение сброса",
            f"Вернуть к эталонным уровням {count} {_tasks_word(count)}?\n\n"
            f"Повышенные: {len(self._raised_tasks)} · "
            f"пониженные: {len(self._lowered_tasks)}.\n"
            "Действие необратимо. Исключения из автоотката на ручной "
            "сброс не влияют.",
            yes_text="Сбросить",
            default_no=True,
        ):
            return
        try:
            changed = reset_all_levels_to_reference(_state.filepath)
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сбросить уровни заданий:\n{exc}"
            )
            return
        try:
            _state.utils.filelog(
                f"Уровни сложности сброшены к эталонным: изменено заданий = {changed}"
            )
        except Exception:
            pass
        QMessageBox.information(
            self,
            "Готово",
            f"Уровни заданий сброшены к эталонным.\n"
            f"Обработано: {changed} {_tasks_word(changed)}.",
        )
        self._load_preview()
