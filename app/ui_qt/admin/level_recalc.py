"""Раздел «Корректировка уровней» Qt-админки.

Порт Tk-панели `app/admin/level_recalc.py`: предпросмотр предложений
по изменению уровней заданий на основе результатов тестов за период
(>85% успехов → понизить, >85% неудач → повысить), применение после
подтверждения.

Уровень — это сложность задания: 0 — лёгкое, 2 — сложное. Если задание
решают почти все, оно слишком лёгкое для своего уровня, и уровень надо
понизить. Если почти никто не решает — задание слишком сложное, уровень
надо повысить.
"""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import test_history_repo
from app.core.tasks_repository import list_tasks, update_task_level
from app.ui_qt.common import apply_card, ask_yes_no
from app.ui_qt.design.widgets import fit_table_columns, make_button
from app.ui_qt.stats.common import (
    build_header,
    checkbox_style,
    combo_style,
    db_path,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme


LEVEL_NAMES = {0: "лёгкий", 1: "средний", 2: "сложный"}

# Сколько ответов на задание показывать в боковой панели (с запасом).
_ANSWERS_LIMIT = 500


def _format_level(level) -> str:
    try:
        level_int = int(level)
    except (TypeError, ValueError):
        return str(level)
    name = LEVEL_NAMES.get(level_int)
    return f"{level_int} ({name})" if name is not None else str(level_int)


def _task_sort_key(row: dict):
    image_path = str(row.get("image_path") or "")
    return (image_path.split("/")[0] if "/" in image_path else "", image_path)


# Минимум попыток, чтобы вообще предлагать смену уровня: 1–2 ученика — это шум,
# а не статистика. При 3 попытках понижение возможно только при 100% успехов
# (3 из 3 = 100% > 85%), поэтому одна ошибка уже не понизит уровень.
MIN_ATTEMPTS_FOR_OFFER = 3


class LevelRecalcPage(QWidget):
    """Корректировка уровней по тестам за период."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.db = db_path()
        self._rows: list[dict] = []
        self._changed_rows: list[dict] = []
        self._table_rows: list[dict] = []
        self._preview_window = None
        self._preview_period: tuple[str, str] | None = None
        self._build_ui()
        self._load_default_dates()
        self._update_preview()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        layout.addWidget(
            build_header(
                "Корректировка уровней по тестам",
                "Если в задании >85% успехов — предложение понизить уровень, "
                ">85% неудач — повысить. Считаются задания минимум с "
                f"{MIN_ATTEMPTS_FOR_OFFER} попытками. Уровни: 0 лёгкий, "
                "1 средний, 2 сложный. Двойной клик открывает задание: "
                "можно решить самому, справа — ответы детей.",
                "fa5s.level-up-alt",
            )
        )

        period_frame = QFrame()
        apply_card(period_frame, 12)
        p = QHBoxLayout(period_frame)
        p.setContentsMargins(16, 10, 16, 10)
        p.addWidget(QLabel("Период: с"))
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setStyleSheet(combo_style())
        p.addWidget(self.date_from)
        p.addWidget(QLabel("по"))
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setStyleSheet(combo_style())
        p.addWidget(self.date_to)
        preview_btn = make_button("Показать предпросмотр", "primary", "fa5s.search")
        preview_btn.clicked.connect(self._update_preview)
        p.addWidget(preview_btn)
        p.addSpacing(10)
        self.only_changes_check = QCheckBox("Только предлагаемые изменения")
        self.only_changes_check.setChecked(True)
        self.only_changes_check.setStyleSheet(checkbox_style())
        self.only_changes_check.toggled.connect(lambda _v: self._refresh_table())
        p.addWidget(self.only_changes_check)
        p.addStretch()
        layout.addWidget(period_frame)

        stats = QHBoxLayout()
        self.chip_tests, self.chip_tests_val = summary_chip("Тестов", "0")
        self.chip_changed, self.chip_changed_val = summary_chip(
            "Предложений", "0", "#D97706"
        )
        self.chip_tasks, self.chip_tasks_val = summary_chip("Заданий в банке", "0")
        for chip in (self.chip_tests, self.chip_changed, self.chip_tasks):
            stats.addWidget(chip)
        stats.addStretch()
        self.apply_btn = make_button("Изменить", "success", "fa5s.check")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self._apply_changes)
        stats.addWidget(self.apply_btn)
        layout.addLayout(stats)

        self.table = stats_table(
            ["Задание", "Успехов", "Всего", "% успеха", "Уровень", "Предложение"]
        )
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.setToolTip(
            "Двойной клик открывает условие задания на чистом поле: "
            "можно решить самому. Справа — ответы, которые вводили дети."
        )
        self.table.doubleClicked.connect(lambda _index: self._open_selected_preview())
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("Подготовка предварительного просмотра…")
        self.status_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        layout.addWidget(self.status_label)

    # ------------------------------------------------------------- данные
    def _load_default_dates(self) -> None:
        start = getattr(_state, "GRAPH_START_DATE", "") or ""
        end = getattr(_state, "GRAPH_END_DATE", "") or ""
        try:
            d = datetime.strptime(start, "%Y-%m-%d")
            self.date_from.setDate(QDate(d.year, d.month, d.day))
        except (TypeError, ValueError):
            self.date_from.setDate(QDate.currentDate().addMonths(-1))
        try:
            d = datetime.strptime(end, "%Y-%m-%d")
            self.date_to.setDate(QDate(d.year, d.month, d.day))
        except (TypeError, ValueError):
            self.date_to.setDate(QDate.currentDate())

    def _update_preview(self) -> None:
        start = self.date_from.date().toString("yyyy-MM-dd")
        end = self.date_to.date().toString("yyyy-MM-dd")
        if start > end:
            QMessageBox.critical(
                self, "Неверный период", "Дата начала не может быть позже даты окончания."
            )
            return
        try:
            records = list(
                test_history_repo.iter_records(
                    self.db,
                    date_from=start,
                    date_to=end,
                    academic_year=str(
                        getattr(_state, "current_academic_year", "") or ""
                    ).strip()
                    or None,
                )
            )
            tasks = list_tasks(_state.filepath)
        except Exception as exc:
            self._rows = []
            self._changed_rows = []
            self._preview_period = None
            self._refresh_table()
            self.apply_btn.setEnabled(False)
            self._set_summary(0, 0, 0)
            self._set_status(f"Не удалось построить предпросмотр: {exc}", Theme.DANGER)
            return

        self._preview_period = (start, end)

        if not tasks:
            self._rows = []
            self._changed_rows = []
            self._refresh_table()
            self.apply_btn.setEnabled(False)
            self._set_summary(len(records), 0, 0)
            self._set_status(
                "В банке заданий нет записей. Сначала добавьте задания для тестов.",
                "#D97706",
            )
            return

        by_path = {str(t.get("image_path") or ""): t for t in tasks}
        by_basename = {
            os.path.basename(str(t.get("image_path") or "")): t for t in tasks
        }
        stats: dict[str, dict] = {}
        unmatched = 0

        for record in records:
            record_tasks = record.get("tasks") or {}
            if not isinstance(record_tasks, dict):
                continue
            for task_number, slot in record_tasks.items():
                if not isinstance(slot, dict):
                    continue
                image = slot.get("image")
                if not image:
                    continue
                image = str(image)
                task = by_path.get(image) or by_basename.get(os.path.basename(image))
                if task is None:
                    unmatched += 1
                    continue
                path = str(task.get("image_path") or "")
                bucket = stats.setdefault(
                    path, {"task": task, "image_path": path, "solved": 0, "unsolved": 0}
                )
                # Ответы детей на это задание — для боковой панели просмотра.
                answer_text = " ".join(str(slot.get("answer") or "").split())
                if answer_text:
                    answers = bucket.setdefault("answers", [])
                    if len(answers) < _ANSWERS_LIMIT:
                        answers.append(
                            {
                                "answer": answer_text,
                                "date": str(record.get("test_date") or ""),
                            }
                        )
                try:
                    is_solved = int(slot.get("is_solved", 0)) == 1
                except (TypeError, ValueError):
                    is_solved = bool(slot.get("is_solved", 0))
                if is_solved:
                    bucket["solved"] += 1
                else:
                    bucket["unsolved"] += 1

        rows = []
        changed = []
        for bucket in stats.values():
            task = bucket["task"]
            solved, unsolved = bucket["solved"], bucket["unsolved"]
            total = solved + unsolved
            if total <= 0:
                continue
            old_level = int(task.get("level", 0) or 0)
            new_level = old_level
            enough_data = total >= MIN_ATTEMPTS_FOR_OFFER
            # Уровень — это сложность: 0 — лёгкое, 2 — сложное. Почти все
            # решают — задание слишком лёгкое, сложность понижаем. Почти
            # никто не решает — слишком сложное, сложность повышаем.
            if enough_data and solved / total > 0.85 and old_level > 0:
                new_level = old_level - 1
            elif enough_data and unsolved / total > 0.85 and old_level < 2:
                new_level = old_level + 1
            path = bucket["image_path"]
            number = path.split("/", 1)[0] if "/" in path else ""
            row = {
                "number": number,
                "image_path": path,
                "solved": solved,
                "total": total,
                "percent": solved / total * 100,
                "old_level": old_level,
                "new_level": new_level,
                "enough_data": enough_data,
                "answers": bucket.get("answers") or [],
            }
            rows.append(row)
            if new_level != old_level:
                changed.append(row)

        rows.sort(key=_task_sort_key)
        changed.sort(key=_task_sort_key)
        self._rows = rows
        self._changed_rows = changed
        skipped = sum(1 for row in rows if not row.get("enough_data", True))
        skip_note = (
            f" Заданий с 1–{MIN_ATTEMPTS_FOR_OFFER - 1} попытками: "
            f"{skipped} — по ним предложений нет."
            if skipped
            else ""
        )
        self._set_summary(len(records), len(changed), len(tasks))
        self._refresh_table()
        if not rows:
            self._set_status(
                "За выбранный период нет данных о решениях заданий.", "#D97706"
            )
        elif changed:
            self.apply_btn.setEnabled(True)
            self._set_status(
                f"Отличий: {len(changed)} из {len(rows)} заданий с данными."
                f"{skip_note}",
                Theme.PRIMARY,
            )
        else:
            self.apply_btn.setEnabled(False)
            self._set_status(
                "Изменений не требуется — все уровни сбалансированы."
                f"{skip_note}",
                Theme.SUCCESS,
            )

    def _refresh_table(self) -> None:
        rows = self._changed_rows if self.only_changes_check.isChecked() else self._rows
        self._table_rows = rows
        self.table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            if row["new_level"] > row["old_level"]:
                change_text, color = "↑ повысить", "#16A34A"
            elif row["new_level"] < row["old_level"]:
                change_text, color = "↓ понизить", "#DC2626"
            else:
                change_text, color = "—", Theme.TEXT_MUTED
            values = (
                row["image_path"],
                str(row["solved"]),
                str(row["total"]),
                f"{row['percent']:.0f}%",
                _format_level(row["old_level"]),
                change_text,
            )
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignCenter if col else Qt.AlignLeft | Qt.AlignVCenter)
                if col == 5:
                    item.setForeground(QColor(color))
                    item.setToolTip(self._explain_offer(row))
                self.table.setItem(row_idx, col, item)
        fit_table_columns(self.table, min_width=60, max_width=320, fill_column=0)

    @staticmethod
    def _explain_offer(row: dict) -> str:
        """Почему программа предлагает изменить уровень."""
        solved, total = int(row["solved"]), int(row["total"])
        percent = row["percent"]
        text = f"Успехов {solved} из {total} ({percent:.0f}%)."
        if not row.get("enough_data", True):
            return (
                f"{text} Меньше {MIN_ATTEMPTS_FOR_OFFER} попыток — "
                "предложение не строится."
            )
        if row["new_level"] > row["old_level"]:
            return f"{text} Решают меньше 15% — задание слишком сложное, предлагаю повысить уровень."
        if row["new_level"] < row["old_level"]:
            return f"{text} Это больше 85% — задание слишком лёгкое, предлагаю понизить уровень."
        if percent > 85:
            return f"{text} Больше 85% успехов, но уровень уже минимальный (лёгкое)."
        if 100 - percent > 85:
            return f"{text} Неудач больше 85%, но уровень уже максимальный (сложное)."
        return f"{text} Изменение не требуется: успехов и неудач меньше 85%."

    def _open_selected_preview(self) -> None:
        """Открывает условие задания, чтобы решить его самому."""
        row_index = self.table.currentRow()
        if not (0 <= row_index < len(self._table_rows)):
            return
        row = self._table_rows[row_index]
        number = str(row.get("number") or "").strip()
        subtitle = " · ".join(
            part
            for part in (
                f"Задание {number} из банка" if number else "",
                "ответы детей — справа",
            )
            if part
        )
        try:
            from app.ui_qt.testing.task_solve import TaskSolveWindow

            # Держим ссылку: окно без родителя иначе удаляется сборщиком мусора
            # сразу после выхода из метода.
            old = self._preview_window
            if old is not None:
                try:
                    old.close()
                except RuntimeError:
                    pass
            window = TaskSolveWindow(
                None,
                image_path=str(row.get("image_path") or ""),
                title=f"Задание № {number}" if number else "Задание",
                subtitle=subtitle,
                answers=row.get("answers") or [],
            )
            window.destroyed.connect(self._on_preview_closed)
            self._preview_window = window
            window.showMaximized()
            window.raise_()
            window.activateWindow()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Просмотр задания",
                f"Не удалось открыть задание:\n{exc}",
            )

    def _on_preview_closed(self, *_args) -> None:
        self._preview_window = None

    def _set_summary(self, tests: int, changed: int, tasks_count: int) -> None:
        self.chip_tests_val.setText(str(tests))
        self.chip_changed_val.setText(str(changed))
        self.chip_tasks_val.setText(str(tasks_count))

    def _set_status(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"font-size: 11px; color: {color};")

    def _apply_changes(self) -> None:
        if not self._changed_rows:
            return
        current_period = (
            self.date_from.date().toString("yyyy-MM-dd"),
            self.date_to.date().toString("yyyy-MM-dd"),
        )
        if self._preview_period != current_period:
            QMessageBox.warning(
                self, "Предпросмотр устарел",
                "Даты периода изменились. Сначала нажмите «Показать предпросмотр».",
            )
            self.apply_btn.setEnabled(False)
            return

        count = len(self._changed_rows)
        if not ask_yes_no(
            self, "Изменить уровни",
            f"Применить изменения для {count} заданий?\n\n"
            "Это изменит уровни сложности в базе заданий.",
            yes_text="Изменить",
        ):
            return

        updated = 0
        try:
            for row in self._changed_rows:
                update_task_level(_state.filepath, row["image_path"], row["new_level"])
                updated += 1
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка",
                f"Не удалось изменить уровни (обновлено {updated} из {count}):\n{exc}",
            )
            self._update_preview()
            return

        try:
            _state.utils.filelog(
                f"Корректировка уровней заданий: {current_period[0]} — "
                f"{current_period[1]}, изменено {updated} заданий"
            )
        except Exception:
            pass

        self._update_preview()
        remaining = len(self._changed_rows)
        message = f"Обработано заданий: {updated}."
        if remaining:
            message += f"\n\nОсталось предложений: {remaining}. Их можно применить повторно."
        QMessageBox.information(self, "Готово", message)
