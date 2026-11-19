"""Qt-страница «Кто выпал»: ученики без активности.

Ответ на вопрос классного руководителя: кто перестал заниматься.
Считается по последнему незаблокированному тесту; отдельно выделены
ученики, которые не проходили тестов вообще.
"""

from __future__ import annotations

import csv
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.missing_students import MissingReport, MissingStudent, load_report
from app.ui_qt.design.widgets import Card, fit_table_columns, make_button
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


PERIODS: tuple[int, ...] = (7, 14, 30, 60)
MODES = ("Только выпавшие", "Все ученики")


def _status_colors() -> dict[str, str]:
    """Цвета статусов под текущую тему."""
    return {
        "ни разу": Theme.DANGER,
        "выпал": Theme.WARNING if Theme.is_dark() else "#D97706",
        "активен": Theme.SUCCESS,
    }


def _status_background(status: str) -> QColor | None:
    """Фон строки по статусу: в тёмной теме — приглушённый оттенок."""
    if status == "ни разу":
        return QColor(Theme.DANGER_LIGHT)
    if status == "выпал":
        return QColor(Theme.WARNING_LIGHT)
    return None


def _format_day(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return value or "—"


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: 11px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
    )
    return label


class MissingStudentsPage(QWidget):
    """Ученики класса, которые давно не проходили тесты."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._report: MissingReport | None = None
        self._visible: list[MissingStudent] = []
        self._loading = False
        self._build_ui()
        self._load_classes()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Кто выпал",
            "Ученики класса, которые давно не проходили тесты. "
            "Тренировки не считаются — только проверочные работы.",
            "fa5s.user-slash",
        )
        refresh_btn = make_button("Обновить", "secondary", "fa5s.sync-alt")
        refresh_btn.clicked.connect(self.refresh)
        header.layout().addWidget(refresh_btn)
        layout.addWidget(header)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_students, self.chip_students_val = summary_chip("Учеников", "0")
        self.chip_missing, self.chip_missing_val = summary_chip(
            "Выпали", "0", "#D97706"
        )
        self.chip_never, self.chip_never_val = summary_chip(
            "Ни разу", "0", Theme.DANGER
        )
        self.chip_idle, self.chip_idle_val = summary_chip("Средний простой", "—")
        for chip in (
            self.chip_students,
            self.chip_missing,
            self.chip_never,
            self.chip_idle,
        ):
            chips.addWidget(chip)
        chips.addStretch()

        export_btn = make_button("Экспорт CSV", "secondary", "fa5s.file-export")
        export_btn.clicked.connect(self._export_csv)
        chips.addWidget(export_btn)
        layout.addLayout(chips)

        filters_card, filters = build_filter_card()
        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(120)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.class_combo)

        filters.addWidget(filter_label("Не было тестов:"))
        self.period_combo = QComboBox()
        self.period_combo.setFixedHeight(34)
        self.period_combo.setStyleSheet(combo_style())
        for days in PERIODS:
            self.period_combo.addItem(f"{days} дней", days)
        self.period_combo.setCurrentIndex(1)  # 14 дней
        self.period_combo.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.period_combo)

        filters.addWidget(filter_label("Показывать:"))
        self.mode_combo = QComboBox()
        self.mode_combo.setFixedHeight(34)
        self.mode_combo.setStyleSheet(combo_style())
        self.mode_combo.addItems(MODES)
        self.mode_combo.currentIndexChanged.connect(self._render_rows)
        filters.addWidget(self.mode_combo)

        self.status = _note("")
        self.status.setWordWrap(False)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        filters.addWidget(self.status, 1)
        layout.addWidget(filters_card)

        self.table = stats_table(
            [
                "ФИО",
                "Последний тест",
                "Дней без теста",
                "Тестов всего",
                "За период",
                "Средняя оценка",
                "Статус",
            ]
        )
        self.table.setMinimumHeight(240)
        layout.addWidget(self.table, 1)

        self.empty_label = _note("")
        self.empty_label.setVisible(False)
        layout.addWidget(self.empty_label)

        hint_card = Card(margins=(14, 10, 14, 10), spacing=4)
        hint_card.body.addWidget(
            _note(
                "«Выпал» — нет ни одного теста за выбранный период. "
                "«Ни разу» — в базе нет тестов вообще. Список отсортирован "
                "по давности: сверху те, кого стоит вернуть первыми."
            )
        )
        layout.addWidget(hint_card)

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

    def _current_days(self) -> int:
        value = self.period_combo.currentData()
        return int(value) if value else 14

    def refresh(self) -> None:
        if self._loading:
            return
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self._report = None
            self._visible = []
            self._render_rows()
            return
        self._report = load_report(
            db_path(),
            klass,
            days=self._current_days(),
            academic_year=scope.current_academic_year() or None,
        )
        self._render_summary()
        self._render_rows()

    def _render_summary(self) -> None:
        report = self._report
        if report is None:
            self.chip_students_val.setText("0")
            self.chip_missing_val.setText("0")
            self.chip_never_val.setText("0")
            self.chip_idle_val.setText("—")
            self.status.setText("Класс не выбран.")
            return
        self.chip_students_val.setText(str(report.students))
        self.chip_missing_val.setText(str(report.missing_count))
        self.chip_never_val.setText(str(report.never_count))
        self.chip_idle_val.setText(
            f"{report.average_idle:.0f} дн." if report.average_idle else "—"
        )
        self.status.setText(
            f"{report.klass} · порог {report.threshold_days} дн."
        )

    def _render_rows(self) -> None:
        report = self._report
        if report is None:
            rows: list[MissingStudent] = []
        elif self.mode_combo.currentIndex() == 1:
            rows = list(report.rows)
        else:
            rows = [row for row in report.rows if row.missing]
        self._visible = rows

        self.table.setRowCount(len(rows))
        status_colors = _status_colors()
        for index, row in enumerate(rows):
            values = (
                row.fio + (" · ОГЭ" if row.is_exam else ""),
                _format_day(row.last_date) if row.last_date else "—",
                row.idle_text,
                str(row.tests_total),
                str(row.tests_recent),
                f"{row.average_grade:.1f}".replace(".", ",")
                if row.average_grade
                else "—",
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

        fit_table_columns(self.table, min_width=80, max_width=360, fill_column=0)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch
        )
        header_item = self.table.horizontalHeaderItem(0)
        if header_item is not None:
            header_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        if rows:
            self.empty_label.setVisible(False)
        else:
            if report is None:
                text = "Выберите класс, чтобы увидеть список."
            elif report.students == 0:
                text = "В этом классе нет учеников."
            else:
                text = (
                    f"За последние {report.threshold_days} дней тесты проходили все. "
                    "Можно выбрать «Все ученики» — будет видна полная картина."
                )
            self.empty_label.setText(text)
            self.empty_label.setVisible(True)

    # ------------------------------------------------------------ действия
    def _export_csv(self) -> None:
        if not self._visible:
            QMessageBox.information(
                self, "Экспорт", "Нет данных для экспорта."
            )
            return
        report = self._report
        default = (
            f"missing_{report.klass if report else 'class'}_"
            f"{datetime.now().strftime('%Y%m%d')}.csv"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить список", default, "CSV (*.csv)"
        )
        if not path:
            return
        headers = [
            "ФИО",
            "Последний тест",
            "Дней без теста",
            "Тестов всего",
            "За период",
            "Средняя оценка",
            "Статус",
            "ОГЭ",
        ]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(
                    [
                        f"Кто выпал: {report.klass if report else ''}, "
                        f"порог {report.threshold_days if report else ''} дн."
                    ]
                )
                writer.writerow(headers)
                for row in self._visible:
                    writer.writerow(
                        [
                            row.fio,
                            _format_day(row.last_date) if row.last_date else "",
                            row.days_since if row.days_since is not None else "",
                            row.tests_total,
                            row.tests_recent,
                            f"{row.average_grade:.2f}".replace(".", ",")
                            if row.average_grade
                            else "",
                            row.status,
                            "да" if row.is_exam else "",
                        ]
                    )
        except OSError as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить файл:\n{exc}")
            return
        QMessageBox.information(
            self, "Экспорт", f"Сохранено учеников: {len(self._visible)}\n{path}"
        )


__all__ = ["MissingStudentsPage"]
