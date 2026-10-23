"""Qt-страница «Навыки ученика».

Повторяет Tk-панель ``app/skills/student_panel.py`` в объёме MVP:
каскад фильтров ученика, таблица навыков с цветами статусов и
радар-графики прогресса по заданиям. Домашняя работа (ДЗ, почта,
PDF), ручной выбор заданий и сортировка — позже.
"""

from __future__ import annotations

import textwrap

import numpy as np

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.stats import scope
from app.stats.data.skills import (
    load_student_skills,
    read_classes,
)
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
    make_figure,
)
from app.ui_qt.theme import Theme

# Цвета статусов — из legacy-панели.
STATUS_COLORS = {
    "Освоен": ("#DCFCE7", "#15803D"),
    "В процессе": ("#FEF3C7", "#B45309"),
    "Не начат": ("#FEE2E2", "#B91C1C"),
}

TABLE_HEADERS = ["Задание", "Навык", "Приоритет", "Прогресс", "Статус"]


class StudentSkillsPage(QWidget):
    """Повторяет Tk-панель `StudentSkillsPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._classes: dict = {}
        self._report = None
        self._build_ui()
        QTimer.singleShot(0, self._load_classes)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Навыки ученика",
                "Индивидуальный отчёт по микронавыкам",
                "fa5s.user-graduate",
            )
        )

        filter_card, filters = QFrame(), QHBoxLayout()
        filter_card.setLayout(filters)
        apply_card(filter_card, 12)
        filters.setContentsMargins(16, 10, 16, 10)
        filters.setSpacing(8)

        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(100)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(self._on_class_changed)
        filters.addWidget(self.class_combo)

        filters.addWidget(filter_label("Фамилия:"))
        self.surname_combo = QComboBox()
        self.surname_combo.setMinimumWidth(140)
        self.surname_combo.setFixedHeight(34)
        self.surname_combo.setStyleSheet(combo_style())
        self.surname_combo.currentTextChanged.connect(self._on_surname_changed)
        filters.addWidget(self.surname_combo)

        filters.addWidget(filter_label("Имя:"))
        self.name_combo = QComboBox()
        self.name_combo.setMinimumWidth(120)
        self.name_combo.setFixedHeight(34)
        self.name_combo.setStyleSheet(combo_style())
        self.name_combo.currentTextChanged.connect(self._update_patronymics)
        filters.addWidget(self.name_combo)

        filters.addWidget(filter_label("Отчество:"))
        self.patronymic_combo = QComboBox()
        self.patronymic_combo.setMinimumWidth(140)
        self.patronymic_combo.setFixedHeight(34)
        self.patronymic_combo.setStyleSheet(combo_style())
        filters.addWidget(self.patronymic_combo)

        filters.addStretch()
        report_btn = QPushButton("Показать отчёт")
        report_btn.setCursor(Qt.PointingHandCursor)
        report_btn.setFixedHeight(34)
        report_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(report_btn, "fa5s.chart-pie", "white", 14)
        report_btn.clicked.connect(self._open_report)
        filters.addWidget(report_btn)
        outer.addWidget(filter_card)

        # Переключение «таблица ↔ графики» внутри одной области.
        self.body = QStackedWidget()
        outer.addWidget(self.body, 1)

        # Вид 0: таблица навыков
        table_page = QWidget()
        table_page.setStyleSheet("background: transparent;")
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(6)

        self.table = QTableWidget()
        self.table.setColumnCount(len(TABLE_HEADERS))
        self.table.setHorizontalHeaderLabels(TABLE_HEADERS)
        self.table.setStyleSheet(
            _table_style_with_status_colors()
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setColumnWidth(0, 70)
        self.table.setColumnWidth(1, 520)
        self.table.setColumnWidth(2, 100)
        self.table.setColumnWidth(3, 90)
        self.table.setColumnWidth(4, 110)
        table_layout.addWidget(self.table, 1)

        self.summary_label = QLabel("")
        self.summary_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        graphs_btn = QPushButton("Графики")
        graphs_btn.setCursor(Qt.PointingHandCursor)
        graphs_btn.setFixedHeight(30)
        graphs_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        graphs_btn.clicked.connect(lambda: self.body.setCurrentIndex(1))
        summary_row = QHBoxLayout()
        summary_row.addWidget(self.summary_label)
        summary_row.addStretch()
        summary_row.addWidget(graphs_btn)
        table_layout.addLayout(summary_row)
        self.body.addWidget(table_page)

        # Вид 1: радар-графики
        graphs_page = QWidget()
        graphs_page.setStyleSheet("background: transparent;")
        graphs_layout = QVBoxLayout(graphs_page)
        graphs_layout.setContentsMargins(0, 0, 0, 0)
        graphs_layout.setSpacing(8)

        graphs_bar = QHBoxLayout()
        graphs_bar.addStretch()
        back_btn = QPushButton("К таблице")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setFixedHeight(32)
        back_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        back_btn.clicked.connect(lambda: self.body.setCurrentIndex(0))
        graphs_bar.addWidget(back_btn)
        graphs_layout.addLayout(graphs_bar)

        self.graphs_scroll = QScrollArea()
        self.graphs_scroll.setWidgetResizable(True)
        self.graphs_scroll.setFrameShape(QFrame.NoFrame)
        self.graphs_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        self.graphs_holder = QWidget()
        self.graphs_holder.setStyleSheet("background: transparent;")
        self.graphs_layout = QVBoxLayout(self.graphs_holder)
        self.graphs_layout.setContentsMargins(0, 0, 0, 0)
        self.graphs_layout.setSpacing(10)
        self.graphs_scroll.setWidget(self.graphs_holder)
        graphs_layout.addWidget(self.graphs_scroll, 1)
        self.body.addWidget(graphs_page)

    # -------------------------------------------------------------- filters
    def _load_classes(self) -> None:
        self._classes = read_classes(db_path(), _state.current_academic_year or None)
        values = sorted(self._classes.keys())
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(values if values else ["Нет данных"])
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.class_combo.blockSignals(False)
        self._update_surnames()

    def _update_surnames(self) -> None:
        klass = self.class_combo.currentText().strip()
        surnames = sorted(self._classes.get(klass, {}).keys())
        self.surname_combo.blockSignals(True)
        self.surname_combo.clear()
        self.surname_combo.addItems(surnames if surnames else [""])
        self.surname_combo.setCurrentIndex(-1)
        self.surname_combo.blockSignals(False)
        self.name_combo.clear()
        self.patronymic_combo.clear()

    def _on_class_changed(self) -> None:
        self._update_surnames()

    def _on_surname_changed(self) -> None:
        klass = self.class_combo.currentText().strip()
        surname = self.surname_combo.currentText().strip()
        entries = self._classes.get(klass, {}).get(surname, [])
        names = sorted({entry[0] for entry in entries})
        self.name_combo.blockSignals(True)
        self.name_combo.clear()
        self.name_combo.addItems(names if names else [""])
        if len(names) == 1:
            self.name_combo.setCurrentIndex(0)
        else:
            self.name_combo.setCurrentIndex(-1)
        self.name_combo.blockSignals(False)
        self._update_patronymics()

    def _update_patronymics(self) -> None:
        klass = self.class_combo.currentText().strip()
        surname = self.surname_combo.currentText().strip()
        name = self.name_combo.currentText().strip()
        entries = self._classes.get(klass, {}).get(surname, [])
        patronymics = sorted({entry[1] for entry in entries if entry[0] == name})
        self.patronymic_combo.blockSignals(True)
        self.patronymic_combo.clear()
        self.patronymic_combo.addItems(patronymics if patronymics else [""])
        if len(patronymics) == 1:
            self.patronymic_combo.setCurrentIndex(0)
        else:
            self.patronymic_combo.setCurrentIndex(-1)
        self.patronymic_combo.blockSignals(False)

    # --------------------------------------------------------------- report
    def _open_report(self) -> None:
        klass = self.class_combo.currentText().strip()
        surname = self.surname_combo.currentText().strip()
        name = self.name_combo.currentText().strip()
        patronymic = self.patronymic_combo.currentText().strip()
        if not all([klass, surname, name, patronymic]):
            QMessageBox.warning(self, "Внимание", "Выберите ученика полностью")
            return

        entries = self._classes.get(klass, {}).get(surname, [])
        student_id = next(
            (sid for fn, oc, sid in entries if fn == name and oc == patronymic),
            None,
        )
        if student_id is None:
            QMessageBox.critical(self, "Ошибка", "Ученик не найден в БД.")
            return

        self._report = load_student_skills(db_path(), student_id)
        if self._report is None:
            QMessageBox.critical(self, "Ошибка", "Данные не найдены.")
            return
        self._fill_table()
        self._draw_radar_graphs()
        self.body.setCurrentIndex(0)

    def _fill_table(self) -> None:
        report = self._report
        if report is None:
            return
        skills = sorted(
            report.skills.values(),
            key=lambda skill: (skill.task_type, skill.skill_name),
        )
        self.table.setRowCount(len(skills))
        for row_index, skill in enumerate(skills):
            values = (
                str(skill.task_type),
                skill.skill_name,
                skill.priority,
                f"{skill.percent:.0f}%",
                skill.status,
            )
            bg, fg = STATUS_COLORS.get(
                skill.status, (Theme.BG_PANEL, Theme.TEXT_PRIMARY)
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setBackground(QColor(bg))
                item.setForeground(QColor(fg))
                if column == 1:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.table.setItem(row_index, column, item)
        self.table.resizeRowsToContents()

        total = len(skills)
        mastered = sum(1 for s in skills if s.status == "Освоен")
        in_progress = sum(1 for s in skills if s.status == "В процессе")
        self.summary_label.setText(
            f"Показано: {total}  |  Освоено: {mastered}  "
            f"В процессе: {in_progress}  Не начато: {total - mastered - in_progress}"
        )

    def _draw_radar_graphs(self) -> None:
        while self.graphs_layout.count():
            item = self.graphs_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        report = self._report
        if report is None:
            return

        tasks: dict[int, list] = {}
        for skill in report.skills.values():
            tasks.setdefault(skill.task_type, []).append(skill)

        for task_type in sorted(tasks.keys()):
            skills_list = sorted(tasks[task_type], key=lambda s: s.skill_name)
            skills_list = [s for s in skills_list if s.percent != 0]
            if not skills_list:
                continue

            labels = [textwrap.fill(s.skill_name, width=18) for s in skills_list]
            values = [s.percent for s in skills_list]
            num_vars = len(labels)
            angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
            plot_values = values + values[:1]
            plot_angles = angles + angles[:1]

            fig, canvas = make_figure()
            fig.set_size_inches(7, 6)
            ax = fig.add_subplot(111, polar=True)
            ax.fill(plot_angles, plot_values, color=Theme.PRIMARY, alpha=0.25)
            ax.plot(plot_angles, plot_values, color=Theme.PRIMARY, linewidth=2)
            ax.set_xticks(angles)
            ax.set_xticklabels(labels, fontsize=9)
            for index, label_obj in enumerate(ax.get_xticklabels()):
                priority = str(skills_list[index].priority).lower()
                if "высок" in priority:
                    label_obj.set_color(Theme.DANGER)
                    label_obj.set_fontweight("bold")
                else:
                    label_obj.set_color(Theme.TEXT_SECONDARY)
            ax.set_ylim(0, 100)
            ax.set_yticks([25, 50, 75, 100])
            ax.set_yticklabels(["25%", "50%", "75%", "100%"], fontsize=8)
            ax.set_title(
                f"Задание {task_type}",
                fontsize=14,
                fontweight="bold",
                pad=30,
            )
            fig.tight_layout()

            card = QFrame()
            apply_card(card, 12)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 8, 8, 8)
            card_layout.addWidget(canvas)
            canvas.setFixedHeight(480)
            self.graphs_layout.addWidget(card)

        if not self.graphs_layout.count():
            self.graphs_layout.addWidget(
                empty_state("Нет навыков с ненулевым прогрессом")
            )
        self.graphs_layout.addStretch()


def _table_style_with_status_colors() -> str:
    """Базовый стиль таблицы + особый цвет выделения (строки уже цветные)."""
    from app.ui_qt.stats.common import TABLE_STYLE

    return TABLE_STYLE + f"""
        QTableWidget::item:selected {{
            background-color: {Theme.PRIMARY_LIGHT};
            color: {Theme.TEXT_PRIMARY};
        }}
    """


__all__ = ["StudentSkillsPage"]
