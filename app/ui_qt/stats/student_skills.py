"""Qt-страница «Навыки ученика».

Повторяет Tk-панель ``app/skills/student_panel.py``: каскад фильтров
ученика, таблица навыков с цветами статусов, радар-графики и
механика домашней работы — выбор навыков, «ДЗ по умолчанию»,
выбор конкретного задания, отправка по внутренней почте и PDF.
"""

from __future__ import annotations

import os
import subprocess
import textwrap

import numpy as np

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core.task_storage import TaskStorage
from app.stats import scope
from app.stats.data.homework import (
    default_homework_skills,
    find_task_image,
    load_skill_tasks,
)
from app.stats.data.skills import (
    load_student_skills,
    read_classes,
)
from app.ui_qt.common import apply_card, btn_style, set_icon
from app.ui_qt.stats.common import (
    build_header,
    open_file,
    checkbox_style,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    make_figure,
)
from app.ui_qt.theme import Theme

# Цвета статусов — из legacy-панели.
STATUS_COLORS = {
    "Освоен": ("#DCFCE7", "#15803D"),
    "В процессе": ("#FEF3C7", "#B45309"),
    "Не начат": ("#FEE2E2", "#B91C1C"),
}

TABLE_HEADERS = ["ДЗ", "Задание", "Навык", "Приоритет", "Прогресс", "Статус"]


class StudentSkillsPage(QWidget):
    """Повторяет Tk-панель `StudentSkillsPanel` на Qt."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._classes: dict = {}
        self._report = None
        self.selected_skills: set[str] = set()
        self.custom_tasks: dict[int, str] = {}  # task_type -> task_id
        self._updating_checks = False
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
                "Индивидуальный отчёт по микронавыкам и домашняя работа",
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

        # Панель домашней работы
        hw_card, hw_row = QFrame(), QHBoxLayout()
        hw_card.setLayout(hw_row)
        apply_card(hw_card, 12)
        hw_row.setContentsMargins(16, 8, 16, 8)
        hw_row.setSpacing(8)

        hw_title = QLabel("<b>Домашняя работа:</b>")
        hw_title.setStyleSheet("background: transparent;")
        hw_row.addWidget(hw_title)

        self.hw_counter = QLabel("Выбрано: 0 навыков")
        self.hw_counter.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {Theme.PRIMARY};"
            "background: transparent;"
        )
        hw_row.addWidget(self.hw_counter)

        hw_row.addSpacing(12)
        default_btn = QPushButton("ДЗ по умолчанию")
        default_btn.setToolTip("Автоподбор: по одному неосвоенному навыку на задание")
        default_btn.setCursor(Qt.PointingHandCursor)
        default_btn.setFixedHeight(32)
        default_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(default_btn, "fa5s.star", "white", 13)
        default_btn.clicked.connect(self._select_default_homework)
        hw_row.addWidget(default_btn)

        pick_btn = QPushButton("Выбрать задание")
        pick_btn.setToolTip("Выбрать конкретную задачу для выделенного навыка")
        pick_btn.setCursor(Qt.PointingHandCursor)
        pick_btn.setFixedHeight(32)
        pick_btn.setStyleSheet(btn_style(Theme.INFO, "#0284C7"))
        set_icon(pick_btn, "fa5s.bullseye", "white", 13)
        pick_btn.clicked.connect(self._open_task_picker)
        hw_row.addWidget(pick_btn)

        mail_btn = QPushButton("По почте")
        mail_btn.setToolTip("Отправить задания во внутреннюю почту ученику")
        mail_btn.setCursor(Qt.PointingHandCursor)
        mail_btn.setFixedHeight(32)
        mail_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        set_icon(mail_btn, "fa5s.envelope", "white", 13)
        mail_btn.clicked.connect(self._send_homework_by_mail)
        hw_row.addWidget(mail_btn)

        pdf_btn = QPushButton("Сформировать PDF")
        pdf_btn.setToolTip("Создать PDF с заданиями (по одному изображению)")
        pdf_btn.setCursor(Qt.PointingHandCursor)
        pdf_btn.setFixedHeight(32)
        pdf_btn.setStyleSheet(btn_style("#8B5CF6", "#7C3AED"))
        set_icon(pdf_btn, "fa5s.file-pdf", "white", 13)
        pdf_btn.clicked.connect(self._generate_homework_pdf)
        hw_row.addWidget(pdf_btn)

        hw_row.addStretch()
        outer.addWidget(hw_card)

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
        self.table.setStyleSheet(_table_style_with_status_colors())
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setColumnWidth(0, 46)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(2, 500)
        self.table.setColumnWidth(3, 100)
        self.table.setColumnWidth(4, 90)
        self.table.setColumnWidth(5, 110)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.doubleClicked.connect(self._on_row_double_click)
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
        self.selected_skills = set()
        self.custom_tasks = {}
        self._select_default_homework(update_checks=True)
        self._fill_table()
        self._draw_radar_graphs()
        self.body.setCurrentIndex(0)

    # ------------------------------------------------------------------ ДЗ
    def _skill_by_row(self, row: int):
        report = self._report
        if report is None:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        return report.skills.get(item.data(Qt.UserRole))

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_checks or item.column() != 0:
            return
        skill_id = item.data(Qt.UserRole)
        if not skill_id:
            return
        if item.checkState() == Qt.Checked:
            self.selected_skills.add(str(skill_id))
        else:
            self.selected_skills.discard(str(skill_id))
            skill = self._report.skills.get(str(skill_id)) if self._report else None
            if skill and skill.task_type in self.custom_tasks:
                del self.custom_tasks[skill.task_type]
        self._update_counter()

    def _update_counter(self) -> None:
        custom = len(self.custom_tasks)
        extra = f" (вручную: {custom})" if custom else ""
        self.hw_counter.setText(f"Выбрано: {len(self.selected_skills)} навыков{extra}")

    def _sync_checkmarks(self) -> None:
        self._updating_checks = True
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is None:
                continue
            skill_id = str(item.data(Qt.UserRole) or "")
            checked = skill_id in self.selected_skills
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self._updating_checks = False
        self._update_counter()

    def _select_default_homework(self, update_checks: bool = True) -> None:
        """Автоподбор ДЗ: по одному неосвоенному навыку на задание."""
        if self._report is None:
            return
        self.selected_skills = set(default_homework_skills(self._report.skills))
        for _, pinned_skill in self.custom_tasks.items():
            self.selected_skills.add(pinned_skill)
        if update_checks:
            self._sync_checkmarks()

    def _on_row_double_click(self, index) -> None:
        row = index.row() if hasattr(index, "row") else int(index)
        skill = self._skill_by_row(row)
        if skill is None:
            return
        self._open_task_picker_for(skill)

    def _open_task_picker(self) -> None:
        row = self.table.currentRow()
        skill = self._skill_by_row(row) if row >= 0 else None
        if skill is None:
            QMessageBox.information(
                self,
                "Выбор задания",
                "Выберите (выделите строку) навык в таблице, "
                "для которого хотите вручную подобрать задачу.",
            )
            return
        self._open_task_picker_for(skill)

    def _open_task_picker_for(self, skill) -> None:
        dialog = TaskPickerDialog(self, skill, self.custom_tasks.get(skill.task_type))
        if dialog.exec() == QDialog.Accepted:
            task_id = dialog.selected_task
            if task_id:
                self.custom_tasks[skill.task_type] = task_id
                self.selected_skills.add(skill.skill_id)
            else:
                self.custom_tasks.pop(skill.task_type, None)
            self._sync_checkmarks()

    def _send_homework_by_mail(self) -> None:
        """Отправить каждое задание отдельным сообщением внутренней почты."""
        if self._report is None:
            return
        if not self.selected_skills:
            self._select_default_homework(update_checks=True)
        if not self.selected_skills:
            QMessageBox.information(
                self,
                "Информация",
                "Ученик уже освоил все навыки на 100% (нет несформированных заданий).",
            )
            return

        by_task: dict[int, list] = {}
        for skill_id in self.selected_skills:
            skill = self._report.skills.get(str(skill_id))
            if skill:
                by_task.setdefault(skill.task_type, []).append(skill)
        if not by_task:
            QMessageBox.information(
                self, "Информация", "Не выбрано ни одного задания для отправки."
            )
            return

        fio = f"{self._report.lname} {self._report.fname} {self._report.och}".strip()
        confirm = QMessageBox.question(
            self,
            "Подтверждение отправки",
            f"Отправить {len(by_task)} заданий ученику {fio} "
            "во внутреннюю почту отдельными сообщениями?",
        )
        if confirm != QMessageBox.Yes:
            return

        from app.core.messaging import MessageManager

        manager = MessageManager(db_path())
        sent = 0
        for task_type in sorted(by_task.keys()):
            skills = by_task[task_type]
            primary = skills[0]
            custom_task = self.custom_tasks.get(task_type)
            rel_path, _ = find_task_image(
                _state.filepath,
                db_path(),
                task_type,
                skill_id=primary.skill_id,
                custom_task_id=custom_task,
            )
            skills_text = "\n".join(
                f"• {s.skill_name} (приоритет: {s.priority}, "
                f"текущий прогресс: {s.percent}%)"
                for s in skills
            )
            message_text = (
                f"Домашнее задание: Задание №{task_type}\n\n"
                f"Отрабатываемые навыки:\n{skills_text}\n\n"
                f"Пожалуйста, решите задание и отправьте ваш ответ в сообщении."
            )
            try:
                manager.send_message(
                    student_id=self._report.student_id,
                    sender_type="teacher",
                    message_text=message_text,
                    sender_id=None,
                    task_image=rel_path,
                )
                sent += 1
            except Exception as exc:
                print(f"[student_skills] error sending task {task_type}: {exc}")

        QMessageBox.information(
            self,
            "Успешно отправлено",
            f"Отправлено {sent} из {len(by_task)} заданий ученику {fio}.",
        )

    def _generate_homework_pdf(self) -> None:
        """PDF домашней работы по выбранным навыкам."""
        if self._report is None:
            return
        if not self.selected_skills:
            self._select_default_homework(update_checks=True)
        if not self.selected_skills:
            QMessageBox.information(
                self,
                "Информация",
                "Ученик уже освоил все навыки на 100% (нет несформированных заданий).",
            )
            return

        by_task: dict[int, list] = {}
        for skill_id in self.selected_skills:
            skill = self._report.skills.get(str(skill_id))
            if skill:
                by_task.setdefault(skill.task_type, []).append(skill)

        tasks_map = []
        for task_type in sorted(by_task.keys()):
            skills = sorted(by_task[task_type], key=lambda s: s.skill_name)
            custom_task = self.custom_tasks.get(task_type)
            _, img_path = find_task_image(
                _state.filepath,
                db_path(),
                task_type,
                skill_id=skills[0].skill_id,
                custom_task_id=custom_task,
            )
            tasks_map.append(
                (
                    task_type,
                    [(s.skill_name, s.percent, s.priority) for s in skills],
                    img_path,
                )
            )

        from app.stats.data.pdf_reports import generate_homework_pdf

        fio = f"{self._report.lname} {self._report.fname} {self._report.och}".strip()
        try:
            pdf_path = generate_homework_pdf(_state.filepath, fio, tasks_map)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Ошибка генерации PDF:\n{exc}")
            return
        QMessageBox.information(self, "Успешно", f"PDF-файл сформирован:\n{pdf_path}")
        open_file(pdf_path)

    # --------------------------------------------------------------- render
    def _fill_table(self) -> None:
        report = self._report
        if report is None:
            return
        skills = sorted(
            report.skills.values(),
            key=lambda skill: (skill.task_type, skill.skill_name),
        )
        self._updating_checks = True
        self.table.setRowCount(len(skills))
        for row_index, skill in enumerate(skills):
            check_item = QTableWidgetItem()
            check_item.setData(Qt.UserRole, skill.skill_id)
            check_item.setFlags(
                Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable
            )
            check_item.setCheckState(
                Qt.Checked if skill.skill_id in self.selected_skills else Qt.Unchecked
            )
            check_item.setBackground(QColor(Theme.BG_PANEL))
            self.table.setItem(row_index, 0, check_item)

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
            for column, text in enumerate(values, start=1):
                item = QTableWidgetItem(text)
                item.setBackground(QColor(bg))
                item.setForeground(QColor(fg))
                if column == 2:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.table.setItem(row_index, column, item)
        self.table.resizeRowsToContents()
        self._updating_checks = False

        total = len(skills)
        mastered = sum(1 for s in skills if s.status == "Освоен")
        in_progress = sum(1 for s in skills if s.status == "В процессе")
        self.summary_label.setText(
            f"Показано: {total}  |  Освоено: {mastered}  "
            f"В процессе: {in_progress}  Не начато: {total - mastered - in_progress}"
        )
        self._update_counter()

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


class TaskPickerDialog(QDialog):
    """Выбор конкретной задачи для навыка (Qt-версия TaskListWindow)."""

    THUMB_SIZE = 96

    def __init__(
        self,
        parent: QWidget | None,
        skill,
        current_task: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.skill = skill
        self.selected_task: str | None = None
        self.setWindowTitle(f"Задания навыка: {skill.skill_name}")
        self.resize(1000, 640)
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "Нажмите на задачу или «Выбрать», чтобы включить её в ДЗ. "
            "Повторный выбор снимает отметку."
        )
        hint.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {Theme.WARNING};"
            "background: transparent;"
        )
        layout.addWidget(hint)

        splitter = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setIconSize(QSize(self.THUMB_SIZE, self.THUMB_SIZE))
        self.list.setStyleSheet(
            f"""
            QListWidget {{
                background-color: {Theme.BG_PANEL};
                border: 1px solid {Theme.BORDER};
                border-radius: 8px;
                outline: none;
            }}
            QListWidget::item {{ padding: 6px; border-radius: 6px; }}
            QListWidget::item:selected {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: {Theme.TEXT_PRIMARY};
            }}
            """
        )
        self.list.currentRowChanged.connect(self._show_preview)
        self.list.itemDoubleClicked.connect(lambda _item: self._select())
        splitter.addWidget(self.list)

        self.preview = QLabel("Выберите задачу для предпросмотра")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumWidth(420)
        self.preview.setStyleSheet(
            f"background-color: {Theme.BG_PANEL}; border: 1px solid {Theme.BORDER};"
            f"border-radius: 8px; color: {Theme.TEXT_TERTIARY};"
        )
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

        info_row = QHBoxLayout()
        self.info_label = QLabel("")
        self.info_label.setStyleSheet(
            f"font-size: 11px; color: {Theme.TEXT_SECONDARY}; background: transparent;"
        )
        info_row.addWidget(self.info_label, 1)

        select_btn = QPushButton("Выбрать")
        select_btn.setCursor(Qt.PointingHandCursor)
        select_btn.setFixedHeight(34)
        select_btn.setStyleSheet(btn_style(Theme.SUCCESS, "#059669"))
        select_btn.clicked.connect(self._select)
        info_row.addWidget(select_btn)

        clear_btn = QPushButton("Снять выбор")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        clear_btn.clicked.connect(lambda: self._select(clear=True))
        info_row.addWidget(clear_btn)

        close_btn = QPushButton("Закрыть")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedHeight(34)
        close_btn.setStyleSheet(btn_style(Theme.BG_CARD, Theme.BORDER))
        close_btn.clicked.connect(self.reject)
        info_row.addWidget(close_btn)
        layout.addLayout(info_row)

        self._load_tasks(current_task)

    def _load_tasks(self, current_task: str | None) -> None:
        from PIL.ImageQt import ImageQt

        tasks = load_skill_tasks(db_path(), self.skill.skill_id)
        storage = TaskStorage(_state.filepath)
        for task in tasks:
            item = QListWidgetItem(f"{task['task_id']}")
            pixmap = QPixmap()
            full = storage.resolve_abs(task["task_id"])
            if full:
                try:
                    from PIL import Image as PILImage

                    with PILImage.open(full) as img:
                        img.thumbnail((self.THUMB_SIZE * 4, self.THUMB_SIZE * 4))
                        pixmap = QPixmap.fromImage(ImageQt(img))
                except Exception:
                    pixmap = QPixmap()
            if not pixmap.isNull():
                item.setIcon(QIcon(
                    pixmap.scaled(
                        self.THUMB_SIZE, self.THUMB_SIZE,
                        Qt.KeepAspectRatio, Qt.SmoothTransformation,
                    )
                ))
            item.setData(Qt.UserRole, task)
            self.list.addItem(item)
            if task["task_id"] == current_task:
                self.list.setCurrentItem(item)

    def _show_preview(self, row: int) -> None:
        item = self.list.item(row)
        if item is None:
            return
        task = item.data(Qt.UserRole)
        full = TaskStorage(_state.filepath).resolve_abs(task["task_id"]) or ""
        pixmap = QPixmap(full)
        if pixmap.isNull():
            self.preview.setText("Изображение недоступно")
        else:
            scaled = pixmap.scaled(
                self.preview.width() - 16,
                self.preview.height() - 16,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
            self.preview.setPixmap(scaled)
        skills_text = ", ".join(
            f"#{s['id']} {s['name']}" for s in task.get("skills", [])[:4]
        )
        self.info_label.setText(
            f"Уровень: {task.get('level', 0)}  |  Ответ: {task.get('answer') or '—'}"
            f"  |  Навыки: {skills_text}"
        )

    def _select(self, clear: bool = False) -> None:
        item = self.list.currentItem()
        if item is None and not clear:
            return
        if clear or item.data(Qt.UserRole)["task_id"] == self.selected_task:
            self.selected_task = None
        else:
            self.selected_task = item.data(Qt.UserRole)["task_id"]
        self.accept()


def _table_style_with_status_colors() -> str:
    """Базовый стиль таблицы + особый цвет выделения (строки уже цветные)."""
    from app.ui_qt.stats.common import TABLE_STYLE

    return TABLE_STYLE + f"""
        QTableWidget::item:selected {{
            background-color: {Theme.PRIMARY_LIGHT};
            color: {Theme.TEXT_PRIMARY};
        }}
    """


__all__ = ["StudentSkillsPage", "TaskPickerDialog"]
