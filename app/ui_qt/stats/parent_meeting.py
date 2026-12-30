"""Qt-страница «Сводка к родительскому собранию».

Одна страница про класс за период: кто прошёл тесты, средний балл и
оценка, распределение оценок, западающие задания, ученики без работ и
готовые выводы для выступления. PDF выгружается на A4 и сразу готов к
печати.
"""

from __future__ import annotations

import csv
import os
import re
from datetime import date, datetime

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import settings_repo
from app.stats import scope
from app.stats.data.parent_meeting import (
    ParentMeetingReport,
    load_report,
    load_student_reports,
)
from app.stats.data.pdf_reports import (
    generate_parent_meeting_pdf,
    generate_student_parent_pdf,
)
from app.ui_qt.design.widgets import Card, make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    filter_label,
    load_class_list,
    page_background,
    stats_table,
    summary_chip,
)
from app.ui_qt.theme import Theme


def _grade_color(grade: int) -> str:
    """Цвет оценки под текущую тему."""
    if grade == 5:
        return Theme.SUCCESS
    if grade == 4:
        return Theme.INFO
    if grade == 3:
        return Theme.WARNING if Theme.is_dark() else "#F59E0B"
    return Theme.DANGER


def _status_colors() -> dict[str, str]:
    """Цвета статусов под текущую тему."""
    return {
        "активен": Theme.SUCCESS,
        "нет тестов": Theme.WARNING if Theme.is_dark() else "#D97706",
        "ни разу": Theme.DANGER,
    }


def _status_background(status: str) -> QColor | None:
    """Фон строки по статусу: в тёмной теме — приглушённый оттенок."""
    if status == "нет тестов":
        return QColor(Theme.WARNING_LIGHT)
    if status == "ни разу":
        return QColor(Theme.DANGER_LIGHT)
    return None


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


def _format_day(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def _format_iso(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return value or "—"


def _safe_name(value: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", value).strip() or "class"


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()


class ParentMeetingPage(QWidget):
    """Сводка класса для родительского собрания."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report: ParentMeetingReport | None = None
        self._loading = False
        self._build_ui()
        self._load_classes()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self._loading = True
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Сводка к родительскому собранию",
            "Итоги класса за период: средний балл, оценки, проблемные "
            "задания и готовые выводы. PDF — на A4.",
            "fa5s.chalkboard-teacher",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_students, self.chip_students_val = summary_chip("Учеников", "0")
        self.chip_tested, self.chip_tested_val = summary_chip(
            "Прошли тесты", "0", Theme.SUCCESS
        )
        self.chip_score, self.chip_score_val = summary_chip("Средний балл", "—")
        self.chip_grade, self.chip_grade_val = summary_chip(
            "Средняя оценка", "—", Theme.INFO
        )
        for chip in (
            self.chip_students,
            self.chip_tested,
            self.chip_score,
            self.chip_grade,
        ):
            chips.addWidget(chip)
        chips.addStretch()

        pdf_btn = make_button("PDF для печати", "primary", "fa5s.file-pdf")
        pdf_btn.clicked.connect(self._export_pdf)
        chips.addWidget(pdf_btn)
        students_btn = make_button("PDF по ученикам", "success", "fa5s.users")
        students_btn.setToolTip(
            "Создать папку с отдельным PDF для родителей каждого ученика"
        )
        students_btn.clicked.connect(self._export_student_pdfs)
        chips.addWidget(students_btn)
        csv_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        csv_btn.clicked.connect(self._export_csv)
        chips.addWidget(csv_btn)
        layout.addLayout(chips)

        filter_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(110)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)

        filters.addWidget(filter_label("Период с:"))
        self.start_edit = QDateEdit()
        self.end_edit = QDateEdit()
        for edit in (self.start_edit, self.end_edit):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd.MM.yyyy")
            edit.setFixedHeight(34)
            edit.setStyleSheet(combo_style())
            edit.dateChanged.connect(self.refresh)
        today = QDate.currentDate()
        self.start_edit.setDate(today.addDays(-30))
        self.end_edit.setDate(today)
        filters.addWidget(self.start_edit)
        filters.addWidget(filter_label("по:"))
        filters.addWidget(self.end_edit)

        show_btn = make_button("Показать", "success", "fa5s.filter", 34)
        show_btn.clicked.connect(self.refresh)
        filters.addWidget(show_btn)

        self.status = _note("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.status)
        layout.addWidget(filter_card)

        # --- выводы ---------------------------------------------------- #
        self.conclusions_card = Card(margins=(16, 12, 16, 12), spacing=6)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Что сказать на собрании</span>"
            )
        )
        top.addStretch()
        copy_btn = make_button("Копировать", "ghost", "fa5s.copy", 28)
        copy_btn.setToolTip("Скопировать выводы в буфер обмена")
        copy_btn.clicked.connect(self._copy_conclusions)
        top.addWidget(copy_btn)
        self.conclusions_card.body.addLayout(top)
        self.conclusions_label = QLabel("")
        self.conclusions_label.setWordWrap(True)
        self.conclusions_label.setTextFormat(Qt.RichText)
        self.conclusions_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        self.conclusions_card.body.addWidget(self.conclusions_label)
        layout.addWidget(self.conclusions_card)

        # --- три карточки ---------------------------------------------- #
        cards = QHBoxLayout()
        cards.setSpacing(10)

        grades_card = Card(margins=(16, 12, 16, 12), spacing=6)
        grades_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Оценки за тесты</span>"
            )
        )
        self.grades_holder = QWidget()
        self.grades_layout = QVBoxLayout(self.grades_holder)
        self.grades_layout.setContentsMargins(0, 0, 0, 0)
        self.grades_layout.setSpacing(5)
        grades_card.body.addWidget(self.grades_holder)
        grades_card.body.addStretch(1)
        cards.addWidget(grades_card, 1)

        tasks_card = Card(margins=(16, 12, 16, 12), spacing=6)
        tasks_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Задания</span>"
            )
        )
        self.tasks_label = QLabel("")
        self.tasks_label.setWordWrap(True)
        self.tasks_label.setTextFormat(Qt.RichText)
        self.tasks_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        tasks_card.body.addWidget(self.tasks_label)
        tasks_card.body.addStretch(1)
        cards.addWidget(tasks_card, 1)

        missing_card = Card(margins=(16, 12, 16, 12), spacing=6)
        missing_card.body.addWidget(
            QLabel(
                "<span style='font-size:13px; font-weight:600;'>"
                "Без тестов за период</span>"
            )
        )
        self.missing_label = QLabel("")
        self.missing_label.setWordWrap(True)
        self.missing_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        missing_card.body.addWidget(self.missing_label)
        missing_card.body.addStretch(1)
        cards.addWidget(missing_card, 1)

        layout.addLayout(cards)

        # --- таблица ---------------------------------------------------- #
        self.table = stats_table(
            [
                "ФИО",
                "Тестов",
                "Ср. балл",
                "Ср. оценка",
                "Доля решённого",
                "Последний тест",
                "Статус",
            ]
        )
        self.table.setMinimumHeight(200)
        layout.addWidget(self.table, 1)

        self.empty_label = _note("")
        self.empty_label.setVisible(False)
        layout.addWidget(self.empty_label)
        self._loading = False

    # ------------------------------------------------------------- данные
    def _load_classes(self) -> None:
        values = load_class_list()
        self._loading = True
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.class_combo.blockSignals(False)
        self._loading = False
        self.refresh()

    @staticmethod
    def _to_date(value: QDate) -> date:
        return date(value.year(), value.month(), value.day())

    def refresh(self) -> None:
        if self._loading:
            return
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._report = None
            self._render()
            return
        self._report = load_report(
            db_path(),
            klass,
            self._to_date(self.start_edit.date()),
            self._to_date(self.end_edit.date()),
            academic_year=scope.current_academic_year() or None,
        )
        self._render()

    # ---------------------------------------------------------- отрисовка
    def _render(self) -> None:
        report = self._report
        if report is None:
            self.chip_students_val.setText("0")
            self.chip_tested_val.setText("0")
            self.chip_score_val.setText("—")
            self.chip_grade_val.setText("—")
            self.status.setText("Класс не выбран.")
            self.conclusions_label.setText("")
            _clear(self.grades_layout)
            self.tasks_label.setText("")
            self.missing_label.setText("")
            self.table.setRowCount(0)
            self.empty_label.setText("Выберите класс, чтобы увидеть сводку.")
            self.empty_label.setVisible(True)
            return

        self.chip_students_val.setText(str(report.students_total))
        self.chip_tested_val.setText(
            f"{report.students_tested} ({report.tested_percent}%)"
        )
        self.chip_score_val.setText(
            f"{report.average_score:.1f}".replace(".", ",")
            if report.tests_total
            else "—"
        )
        self.chip_grade_val.setText(
            f"{report.average_grade:.1f}".replace(".", ",")
            if report.average_grade
            else "—"
        )
        self.status.setText(
            f"{_format_day(report.date_from)}–{_format_day(report.date_to)} · "
            f"{report.tests_total} работ"
        )

        self._render_conclusions(report)
        self._render_grades(report)
        self._render_tasks(report)
        self._render_missing(report)
        self._render_table(report)

    def _render_conclusions(self, report: ParentMeetingReport) -> None:
        if not report.conclusions:
            self.conclusions_label.setText("Нет данных за выбранный период.")
            return
        items = "".join(
            f"<p style='margin:0 0 3px 0;'>• {line}</p>"
            for line in report.conclusions
        )
        self.conclusions_label.setText(items)

    def _render_grades(self, report: ParentMeetingReport) -> None:
        _clear(self.grades_layout)
        if not report.tests_total:
            self.grades_layout.addWidget(_note("За период оценок нет."))
            return
        for grade, count in report.grade_counts:
            share = round(count * 100 / report.tests_total)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            mark = QLabel(str(grade))
            mark.setFixedWidth(16)
            mark.setAlignment(Qt.AlignCenter)
            mark.setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {_grade_color(grade)};"
                "background: transparent;"
            )
            row.addWidget(mark)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(share)
            bar.setTextVisible(False)
            bar.setFixedHeight(9)
            bar.setStyleSheet(
                f"QProgressBar {{ background-color: {Theme.BG_CARD}; border: none;"
                " border-radius: 4px; }"
                f" QProgressBar::chunk {{ background-color: {_grade_color(grade)};"
                " border-radius: 4px; }"
            )
            row.addWidget(bar, 1)

            text = QLabel(f"{count} · {share}%")
            text.setFixedWidth(64)
            text.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            text.setStyleSheet(
                f"font-size: 11px; color: {Theme.TEXT_SECONDARY};"
                "background: transparent;"
            )
            row.addWidget(text)
            self.grades_layout.addLayout(row)

    def _render_tasks(self, report: ParentMeetingReport) -> None:
        if not report.tasks:
            self.tasks_label.setText("Нет данных по заданиям.")
            return
        weak = report.weak_tasks
        strong = report.strong_tasks
        parts: list[str] = []
        if weak:
            parts.append(
                f"<p style='margin:0 0 3px 0; color:{Theme.DANGER};'>"
                "<b>Западает:</b></p>"
            )
            for task in weak[:3]:
                parts.append(
                    f"<p style='margin:0 0 2px 0;'>№{task.number} — "
                    f"{task.percent}% <span style='color:{Theme.TEXT_TERTIARY}'>"
                    f"({task.solved} из {task.attempts})</span></p>"
                )
        if strong:
            parts.append(
                f"<p style='margin:6px 0 3px 0; color:{Theme.SUCCESS};'>"
                "<b>Получается:</b></p>"
            )
            for task in strong:
                parts.append(
                    f"<p style='margin:0 0 2px 0;'>№{task.number} — "
                    f"{task.percent}%</p>"
                )
        if not parts:
            parts.append(
                "<p style='margin:0;'>Все задания решают верно примерно "
                "одинаково — от 70 до 85% попыток.</p>"
            )
        self.tasks_label.setText("".join(parts))

    def _render_missing(self, report: ParentMeetingReport) -> None:
        if not report.missing:
            self.missing_label.setText("Все ученики проходили тесты за период.")
            return
        names = [row.fio for row in report.missing]
        head = f"<p style='margin:0 0 4px 0;'><b>{len(names)}</b> учеников</p>"
        shown = "<br>".join(names[:6])
        tail = (
            f"<br><span style='color:{Theme.TEXT_TERTIARY}'>…и ещё "
            f"{len(names) - 6}</span>"
            if len(names) > 6
            else ""
        )
        self.missing_label.setText(f"{head}{shown}{tail}")

    def _render_table(self, report: ParentMeetingReport) -> None:
        rows = report.rows
        self.table.setRowCount(len(rows))
        status_colors = _status_colors()
        for index, row in enumerate(rows):
            values = (
                row.fio + (" · ОГЭ" if row.is_exam else ""),
                str(row.tests),
                f"{row.average_score:.1f}".replace(".", ",") if row.tests else "—",
                f"{row.average_grade:.1f}".replace(".", ",") if row.tests else "—",
                f"{row.average_percent}%" if row.tests else "—",
                _format_iso(row.last_date) if row.last_date else "—",
                row.status,
            )
            background = _status_background(row.status)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignLeft | Qt.AlignVCenter
                    if column == 0
                    else Qt.AlignCenter
                )
                if background is not None:
                    item.setBackground(background)
                if column == 6:
                    item.setForeground(QColor(status_colors[row.status]))
                self.table.setItem(index, column, item)

        header = self.table.horizontalHeader()
        for column in range(self.table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        self.table.resizeColumnsToContents()
        for column in range(1, self.table.columnCount()):
            self.table.setColumnWidth(column, max(70, self.table.columnWidth(column) + 12))
        header.setSectionResizeMode(0, QHeaderView.Stretch)

        if rows:
            self.empty_label.setVisible(False)
        else:
            self.empty_label.setText("В выбранном классе нет учеников.")
            self.empty_label.setVisible(True)

    # ------------------------------------------------------------ действия
    def _copy_conclusions(self) -> None:
        report = self._report
        if report is None or not report.conclusions:
            QMessageBox.information(self, "Выводы", "Пока нечего копировать.")
            return
        QApplication.clipboard().setText(
            "\n".join(f"• {line}" for line in report.conclusions)
        )
        QMessageBox.information(self, "Выводы", "Выводы скопированы в буфер обмена.")

    def _default_name(self, extension: str) -> str:
        report = self._report
        klass = _safe_name(report.klass if report else "class")
        day = (
            report.date_to.strftime("%Y-%m-%d")
            if report is not None
            else datetime.now().strftime("%Y-%m-%d")
        )
        return f"svodka_{klass}_{day}.{extension}"

    def _export_pdf(self) -> None:
        report = self._report
        if report is None or not report.rows:
            QMessageBox.information(
                self, "Экспорт PDF", "Нет данных. Выберите класс и период с тестами."
            )
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить сводку", self._default_name("pdf"), "PDF (*.pdf)"
        )
        if not path:
            return
        try:
            generate_parent_meeting_pdf(
                path,
                report,
                school=settings_repo.get_current_school(_state.filepath or ""),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Ошибка", f"Не удалось создать PDF:\n{exc}")
            return
        QMessageBox.information(self, "Экспорт PDF", f"Сводка сохранена:\n{path}")

    def _export_student_pdfs(self) -> None:
        """Папка с персональными PDF для родителей каждого ученика."""
        report = self._report
        if report is None or not report.rows:
            QMessageBox.information(
                self,
                "PDF по ученикам",
                "Нет данных. Выберите класс и период, затем повторите.",
            )
            return
        parent = QFileDialog.getExistingDirectory(
            self,
            "Куда сохранить папку с отчётами",
            os.path.expanduser("~"),
        )
        if not parent:
            return

        folder_name = (
            f"Отчёты родителям {_safe_name(report.klass)} "
            f"{report.date_to.strftime('%Y-%m-%d')}"
        )
        folder = os.path.join(parent, folder_name)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(
                self, "PDF по ученикам", f"Не удалось создать папку:\n{exc}"
            )
            return

        reports = load_student_reports(
            db_path(),
            report.klass,
            report.date_from,
            report.date_to,
            academic_year=scope.current_academic_year() or None,
        )
        if not reports:
            QMessageBox.information(
                self, "PDF по ученикам", "В классе нет учеников для отчётов."
            )
            return

        school = settings_repo.get_current_school(_state.filepath or "")
        progress = QProgressDialog(
            "Готовлю отчёты для родителей…", "Отмена", 0, len(reports), self
        )
        progress.setWindowTitle("PDF по ученикам")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)

        used: set[str] = set()
        errors: list[str] = []
        made = 0
        for index, item in enumerate(reports, start=1):
            if progress.wasCanceled():
                break
            base = _safe_name(item.fio) or f"Ученик {index}"
            name = base
            suffix = 2
            while name.lower() in used:
                name = f"{base} ({suffix})"
                suffix += 1
            used.add(name.lower())
            try:
                generate_student_parent_pdf(
                    os.path.join(folder, f"{name}.pdf"),
                    item,
                    school=school,
                )
                made += 1
            except Exception as exc:  # noqa: BLE001 — один ученик не срывает пачку
                errors.append(f"{item.fio}: {exc}")
            progress.setValue(index)
            QApplication.processEvents()
        progress.setValue(len(reports))

        if errors:
            QMessageBox.warning(
                self,
                "PDF по ученикам",
                f"Создано отчётов: {made}.\nНе удалось: {len(errors)}.\n\n"
                + "\n".join(errors[:5])
                + f"\n\nПапка:\n{folder}",
            )
        else:
            QMessageBox.information(
                self,
                "PDF по ученикам",
                f"Готово: {made} отчётов.\n\nПапка:\n{folder}",
            )


    def _export_csv(self) -> None:
        report = self._report
        if report is None or not report.rows:
            QMessageBox.information(self, "Экспорт", "Нет данных для экспорта.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить сводку", self._default_name("csv"), "CSV (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(
                    [f"Сводка к родительскому собранию: {report.klass}"]
                )
                writer.writerow(
                    [
                        f"Период: {_format_day(report.date_from)}–"
                        f"{_format_day(report.date_to)}"
                    ]
                )
                writer.writerow(
                    [
                        "Учеников",
                        report.students_total,
                        "Прошли тесты",
                        report.students_tested,
                        "Работ",
                        report.tests_total,
                        "Средний балл",
                        f"{report.average_score:.2f}".replace(".", ","),
                        "Средняя оценка",
                        f"{report.average_grade:.2f}".replace(".", ","),
                    ]
                )
                writer.writerow([])
                writer.writerow(
                    [
                        "ФИО",
                        "Тестов",
                        "Ср. балл",
                        "Ср. оценка",
                        "Доля решённого",
                        "Последний тест",
                        "Статус",
                        "ОГЭ",
                    ]
                )
                for row in report.rows:
                    writer.writerow(
                        [
                            row.fio,
                            row.tests,
                            f"{row.average_score:.2f}".replace(".", ",")
                            if row.tests
                            else "",
                            f"{row.average_grade:.2f}".replace(".", ",")
                            if row.tests
                            else "",
                            row.average_percent if row.tests else "",
                            row.last_date,
                            row.status,
                            "да" if row.is_exam else "",
                        ]
                    )
                writer.writerow([])
                writer.writerow(["Выводы"])
                for line in report.conclusions:
                    writer.writerow([line])
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(
            self, "Экспорт", f"Сохранено учеников: {len(report.rows)}\n{path}"
        )


__all__ = ["ParentMeetingPage"]
