"""Раздел «Аналитика навыков» центра статистики.

Порт Tk-окна `app/skills/analytics.py`: четыре вкладки — тепловая карта
ученик×навык, рейтинг проблемных навыков, прогресс освоения, сравнение
учеников. Период задаётся сверху и применяется ко всем вкладкам.
"""

from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
import matplotlib.pyplot as plt

from app import _state
from app.core.data_manager import read_students_from_db
from app.stats.data import skill_admin
from app.ui_qt.common import apply_card
from app.ui_qt.design.widgets import (
    PageHeader,
    build_filter_card,
    empty_state,
    filter_label,
    make_button,
)
from app.ui_qt.stats.common import (
    ChartCanvas,
    checkbox_style,
    combo_style,
    db_path,
    make_figure,
    page_background,
)
from app.ui_qt.theme import Theme


class SkillAnalyticsPage(QWidget):
    """Аналитика навыков по классу за период (4 вкладки)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.db = db_path()
        self._build_ui()
        self._load_classes()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        layout.addWidget(
            PageHeader(
                "Аналитика навыков",
                "Тепловая карта, проблемные навыки, прогресс и сравнение учеников",
                "fa5s.chart-line",
            )
        )

        filter_frame, controls = build_filter_card()
        controls.addWidget(filter_label("Период:"))
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setStyleSheet(combo_style())
        controls.addWidget(self.date_from)
        controls.addWidget(filter_label("По:"))
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setStyleSheet(combo_style())
        controls.addWidget(self.date_to)
        controls.addWidget(filter_label("Класс (общий):"))
        self.class_combo = QComboBox()
        self.class_combo.setStyleSheet(combo_style())
        controls.addWidget(self.class_combo)
        refresh_btn = make_button("Обновить период", "primary", "fa5s.sync")
        refresh_btn.clicked.connect(self._load_classes)
        controls.addWidget(refresh_btn)
        layout.addWidget(filter_frame)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_heatmap_tab(), "Тепловая карта")
        self.tabs.addTab(self._build_rating_tab(), "Рейтинг проблемных")
        self.tabs.addTab(self._build_progress_tab(), "Прогресс освоения")
        self.tabs.addTab(self._build_compare_tab(), "Сравнение учеников")
        layout.addWidget(self.tabs, 1)

        today = QDate.currentDate()
        try:
            start = QDate.fromString(_state.GRAPH_START_DATE, "yyyy-MM-dd")
            end = QDate.fromString(_state.GRAPH_END_DATE, "yyyy-MM-dd")
            if not start.isValid() or not end.isValid():
                start, end = today.addMonths(-1), today
        except Exception:
            start, end = today.addMonths(-1), today
        self.date_from.setDate(start)
        self.date_to.setDate(end)

    def _period(self) -> tuple[str, str]:
        return (
            self.date_from.date().toString("yyyy-MM-dd"),
            self.date_to.date().toString("yyyy-MM-dd"),
        )

    def _load_classes(self) -> None:
        date_from, date_to = self._period()
        all_tests = skill_admin.load_student_tests(self.db)
        in_period_keys = {
            key
            for key, tests in all_tests.items()
            if any(date_from <= t["date"] <= date_to for t in tests)
        }
        try:
            db_students = read_students_from_db(
                self.db, academic_year=_state.current_academic_year or None
            )
        except Exception:
            db_students = []
        db_keys = {
            (s["klass"], s["lname"], s["fname"])
            for s in db_students
            if s["klass"] and s["lname"] and s["fname"]
        }
        classes = sorted({k[0] for k in in_period_keys & db_keys})
        current = self.class_combo.currentText()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItems(classes)
        if current in classes:
            self.class_combo.setCurrentText(current)
        elif classes:
            from app.stats.scope import pick_default_class

            self.class_combo.setCurrentText(pick_default_class(classes))
        self.class_combo.blockSignals(False)
        self._update_compare_students()

    # ------------------------------------------------------ общие карточки
    def _class_students(self, klass: str) -> dict[tuple, list[dict]]:
        """Ученики класса, у которых есть тесты в периоде."""
        date_from, date_to = self._period()
        all_tests = skill_admin.load_student_tests(self.db)
        try:
            db_students = read_students_from_db(
                self.db, academic_year=_state.current_academic_year or None
            )
        except Exception:
            db_students = []
        db_keys = {
            (s["klass"], s["lname"], s["fname"])
            for s in db_students
            if s["klass"] and s["lname"] and s["fname"]
        }
        result = {}
        for key, tests in all_tests.items():
            if key[0] != klass or key not in db_keys:
                continue
            in_period = [t for t in tests if date_from <= t["date"] <= date_to]
            if in_period:
                result[key] = in_period
        return result

    def _make_placeholder(self, text: str) -> QLabel:
        return empty_state(text)

    # ------------------------------------------------------- тепловая карта
    def _build_heatmap_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        row = QHBoxLayout()
        self.heat_show_zero = QCheckBox("Показать неосвоенные (0)")
        self.heat_show_zero.setStyleSheet(checkbox_style())
        self.heat_show_zero.toggled.connect(lambda _v: self._load_heatmap())
        row.addWidget(self.heat_show_zero)
        self.heat_show_full = QCheckBox("Показать освоенные (1)")
        self.heat_show_full.setStyleSheet(checkbox_style())
        self.heat_show_full.toggled.connect(lambda _v: self._load_heatmap())
        row.addWidget(self.heat_show_full)
        row.addStretch()
        build_btn = make_button("Загрузить", "primary", "fa5s.play")
        build_btn.clicked.connect(self._load_heatmap)
        row.addWidget(build_btn)
        layout.addLayout(row)

        self.heat_period_label = QLabel("")
        self.heat_period_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        layout.addWidget(self.heat_period_label)

        self.heat_scroll = QScrollArea()
        self.heat_scroll.setWidgetResizable(True)
        self.heat_scroll.setFrameShape(QScrollArea.NoFrame)
        self.heat_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.heat_holder = QWidget()
        self.heat_layout = QVBoxLayout(self.heat_holder)
        self.heat_layout.setContentsMargins(0, 0, 0, 0)
        self.heat_holder.setLayout(self.heat_layout)
        self.heat_scroll.setWidget(self.heat_holder)
        self.heat_layout.addWidget(
            self._make_placeholder("Нажмите «Загрузить», чтобы построить тепловую карту")
        )
        layout.addWidget(self.heat_scroll, 1)
        return widget

    def _load_heatmap(self) -> None:
        import numpy as np

        while self.heat_layout.count():
            item = self.heat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        klass = self.class_combo.currentText()
        if not klass:
            self.heat_layout.addWidget(self._make_placeholder("Выберите класс"))
            return
        date_from, date_to = self._period()
        self.heat_period_label.setText(f"Период: {date_from} → {date_to}")

        class_students = self._class_students(klass)
        if not class_students:
            self.heat_layout.addWidget(
                self._make_placeholder("Нет данных по классу за выбранный период")
            )
            return

        task_to_skills = skill_admin.load_task_to_skills(self.db)
        students_skills = {
            f"{key[1]} {key[2]}": skill_admin.calculate_student_skills(tests, task_to_skills)
            for key, tests in class_students.items()
        }
        skill_info = skill_admin.load_skill_info(self.db)
        all_skill_ids = sorted(skill_info.keys(), key=lambda x: int(x))

        filtered = []
        for sid in all_skill_ids:
            values = [skills.get(sid, 0) for skills in students_skills.values()]
            has_nonzero = any(v > 0 for v in values)
            all_zero = all(v == 0 for v in values)
            all_full = all(v == 1.0 for v in values)
            if has_nonzero and not all_full:
                filtered.append(sid)
            elif self.heat_show_zero.isChecked() and all_zero:
                filtered.append(sid)
            elif self.heat_show_full.isChecked() and all_full:
                filtered.append(sid)
        all_skill_ids = filtered

        if not all_skill_ids:
            self.heat_layout.addWidget(
                self._make_placeholder("Нет навыков для отображения (измените фильтры)")
            )
            return

        fio_list = sorted(students_skills.keys())
        matrix = [
            [students_skills[fio].get(sid, 0) for sid in all_skill_ids]
            for fio in fio_list
        ]
        labels = [
            skill_info.get(sid, {}).get("name", f"Навык {sid}")[:40]
            for sid in all_skill_ids
        ]

        fig_width = max(12, len(all_skill_ids) * 0.5)
        fig_height = max(5, len(fio_list) * 0.5 + 1)
        fig = plt.Figure(figsize=(fig_width, fig_height), dpi=90, facecolor="white")
        ax = fig.add_subplot(111)
        ax.set_facecolor("white")

        cmap = plt.cm.colors.LinearSegmentedColormap.from_list(
            "skills", ["#fecaca", "#f97316", "#16a34a", "#15803d", "#052e16"]
        )
        data = np.array(matrix)
        im = ax.imshow(data, cmap=cmap, aspect="auto", vmin=0, vmax=1)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(len(fio_list)))
        ax.set_yticklabels(fio_list, fontsize=9)
        for i in range(data.shape[0]):
            for j in range(data.shape[1]):
                value = data[i, j]
                ax.text(
                    j, i, f"{value:.1f}".rstrip("0").rstrip("."),
                    ha="center", va="center", fontsize=6,
                    color="white" if value > 0.5 else "black",
                )
        fig.colorbar(im, ax=ax, fraction=0.02, pad=0.01)
        fig.tight_layout()
        # tight_layout не всегда учитывает длинные «Фамилия Имя» слева.
        # Считаем фактическую ширину подписей и при необходимости отступаем.
        try:
            renderer = fig.canvas.get_renderer()
            widths = [
                label.get_window_extent(renderer=renderer).width
                for label in ax.get_yticklabels()
            ]
            need_left = (max(widths, default=0) + 24) / fig.bbox.width
            if need_left > fig.subplotpars.left:
                fig.subplots_adjust(left=min(0.5, need_left))
        except Exception:
            pass

        holder = QFrame()
        apply_card(holder, 10)
        hl = QVBoxLayout(holder)
        hl.addWidget(ChartCanvas(fig))
        self.heat_layout.addWidget(holder)
        self.heat_layout.addStretch()

    # --------------------------------------------------------- рейтинг
    def _build_rating_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        row = QHBoxLayout()
        self.rating_period_label = QLabel("")
        self.rating_period_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        row.addWidget(self.rating_period_label, 1)
        build_btn = make_button("Построить рейтинг", "primary", "fa5s.play")
        build_btn.clicked.connect(self._load_rating)
        row.addWidget(build_btn)
        layout.addLayout(row)

        self.rating_scroll = QScrollArea()
        self.rating_scroll.setWidgetResizable(True)
        self.rating_scroll.setFrameShape(QScrollArea.NoFrame)
        self.rating_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.rating_holder = QWidget()
        self.rating_layout = QVBoxLayout(self.rating_holder)
        self.rating_layout.setContentsMargins(0, 0, 0, 0)
        self.rating_scroll.setWidget(self.rating_holder)
        self.rating_layout.addWidget(
            self._make_placeholder("Нажмите «Построить рейтинг», чтобы увидеть навыки класса")
        )
        self.rating_layout.addStretch()
        layout.addWidget(self.rating_scroll, 1)
        return widget

    def _load_rating(self) -> None:
        while self.rating_layout.count():
            item = self.rating_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        klass = self.class_combo.currentText()
        if not klass:
            self.rating_layout.addWidget(self._make_placeholder("Выберите класс"))
            return
        date_from, date_to = self._period()
        self.rating_period_label.setText(f"Период: {date_from} → {date_to}")

        class_students = self._class_students(klass)
        if not class_students:
            self.rating_layout.addWidget(self._make_placeholder("Нет данных за выбранный период"))
            return

        task_to_skills = skill_admin.load_task_to_skills(self.db)
        skill_names = skill_admin.load_skill_names(self.db)
        skill_values: dict[str, list[float]] = {}
        for tests in class_students.values():
            skills = skill_admin.calculate_student_skills(tests, task_to_skills)
            for sid, value in skills.items():
                skill_values.setdefault(sid, []).append(value)
        skill_avgs = sorted(
            ((sid, sum(vals) / len(vals)) for sid, vals in skill_values.items()),
            key=lambda x: x[1],
        )

        title = QLabel(f"Рейтинг навыков по классу {klass} (от проблемных к освоенным)")
        title.setStyleSheet(f"font-size: 15px; font-weight: bold; padding: 6px;")
        self.rating_layout.addWidget(title)

        for rank, (sid, avg) in enumerate(skill_avgs, 1):
            pct = avg * 100
            color = Theme.DANGER if pct < 30 else ("#F59E0B" if pct < 60 else Theme.SUCCESS)
            row_frame = QFrame()
            row_frame.setStyleSheet("background: transparent;")
            row = QHBoxLayout(row_frame)
            row.setContentsMargins(24, 3, 24, 3)
            rank_label = QLabel(f"{rank}.")
            rank_label.setFixedWidth(36)
            rank_label.setStyleSheet("font-weight: bold; font-size: 13px;")
            row.addWidget(rank_label)
            name_label = QLabel(skill_names.get(sid, "Неизвестно"))
            name_label.setStyleSheet("font-size: 13px;")
            row.addWidget(name_label, 1)
            bar_bg = QFrame()
            bar_bg.setFixedHeight(26)
            bar_bg.setStyleSheet(f"background-color: {Theme.BG_CARD}; border-radius: 6px;")
            bar_layout = QHBoxLayout(bar_bg)
            bar_layout.setContentsMargins(0, 0, 8, 0)
            bar = QFrame()
            bar.setFixedHeight(26)
            bar.setStyleSheet(f"background-color: {color}; border-radius: 6px;")
            bar.setFixedWidth(max(10, int(pct * 3)))
            bar_layout.addWidget(bar)
            bar_layout.addStretch()
            pct_label = QLabel(f"{pct:.0f}%")
            pct_label.setStyleSheet("font-weight: bold; font-size: 12px;")
            bar_layout.addWidget(pct_label)
            row.addWidget(bar_bg, 1)
            self.rating_layout.addWidget(row_frame)
        self.rating_layout.addStretch()

    # --------------------------------------------------------- прогресс
    def _build_progress_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        row = QHBoxLayout()
        self.progress_period_label = QLabel("")
        self.progress_period_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        row.addWidget(self.progress_period_label, 1)
        build_btn = make_button("Построить", "primary", "fa5s.play")
        build_btn.clicked.connect(self._load_progress)
        row.addWidget(build_btn)
        layout.addLayout(row)

        self.progress_scroll = QScrollArea()
        self.progress_scroll.setWidgetResizable(True)
        self.progress_scroll.setFrameShape(QScrollArea.NoFrame)
        self.progress_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.progress_holder = QWidget()
        self.progress_layout = QVBoxLayout(self.progress_holder)
        self.progress_layout.setContentsMargins(0, 0, 0, 0)
        self.progress_scroll.setWidget(self.progress_holder)
        self.progress_layout.addWidget(
            self._make_placeholder("Нажмите «Построить», чтобы увидеть освоение навыков")
        )
        self.progress_layout.addStretch()
        layout.addWidget(self.progress_scroll, 1)
        return widget

    def _load_progress(self) -> None:
        while self.progress_layout.count():
            item = self.progress_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        klass = self.class_combo.currentText()
        if not klass:
            self.progress_layout.addWidget(self._make_placeholder("Выберите класс"))
            return
        date_from, date_to = self._period()
        self.progress_period_label.setText(f"Период: {date_from} → {date_to}")

        class_students = self._class_students(klass)
        total_students = len(class_students)
        if not total_students:
            self.progress_layout.addWidget(self._make_placeholder("Нет данных за выбранный период"))
            return

        task_to_skills = skill_admin.load_task_to_skills(self.db)
        skill_names = skill_admin.load_skill_names(self.db)
        skill_counts: dict[str, int] = {}
        for tests in class_students.values():
            skills = skill_admin.calculate_student_skills(tests, task_to_skills)
            for sid, value in skills.items():
                if value > 0.6:
                    skill_counts[sid] = skill_counts.get(sid, 0) + 1
        sorted_skills = sorted(skill_counts.items(), key=lambda x: x[1], reverse=True)[:20]

        fig, canvas = make_figure()
        fig.set_figheight(8)
        fig.set_dpi(90)
        ax = fig.add_subplot(111)
        ax.set_facecolor(Theme.BG_PANEL)
        if sorted_skills:
            sids, counts = zip(*sorted_skills)
            labels = [skill_names.get(sid, str(sid))[:30] for sid in sids]
            pcts = [c / total_students * 100 for c in counts]
            colors = [
                Theme.SUCCESS if p > 70 else ("#F59E0B" if p > 40 else Theme.DANGER)
                for p in pcts
            ]
            ax.barh(range(len(labels)), pcts, color=colors, height=0.7)
            ax.set_yticks(range(len(labels)))
            ax.set_yticklabels(labels, fontsize=12)
            ax.set_xlabel("% учеников, освоивших навык")
            ax.set_xlim(0, 100)
            ax.grid(axis="x", alpha=0.3)
            ax.invert_yaxis()
        fig.tight_layout()

        title = QLabel(
            f"Прогресс освоения (класс {klass}, учеников: {total_students})"
        )
        title.setStyleSheet(f"font-size: 15px; font-weight: bold; padding: 6px;")
        self.progress_layout.addWidget(title)
        self.progress_layout.addWidget(canvas)
        self.progress_layout.addStretch()

    # -------------------------------------------------------- сравнение
    def _build_compare_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.addWidget(QLabel("Ученик 1:"))
        self.student1_combo = QComboBox()
        self.student1_combo.setStyleSheet(combo_style())
        self.student1_combo.setMinimumWidth(220)
        row.addWidget(self.student1_combo)
        row.addWidget(QLabel("Ученик 2:"))
        self.student2_combo = QComboBox()
        self.student2_combo.setStyleSheet(combo_style())
        self.student2_combo.setMinimumWidth(220)
        row.addWidget(self.student2_combo)
        row.addStretch()
        self.compare_period_label = QLabel("")
        self.compare_period_label.setStyleSheet(f"font-size: 11px; color: {Theme.TEXT_TERTIARY};")
        row.addWidget(self.compare_period_label)
        compare_btn = make_button("Сравнить", "primary", "fa5s.play")
        compare_btn.clicked.connect(self._load_compare)
        row.addWidget(compare_btn)
        layout.addLayout(row)

        self.compare_scroll = QScrollArea()
        self.compare_scroll.setWidgetResizable(True)
        self.compare_scroll.setFrameShape(QScrollArea.NoFrame)
        self.compare_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.compare_holder = QWidget()
        self.compare_layout = QVBoxLayout(self.compare_holder)
        self.compare_layout.setContentsMargins(0, 0, 0, 0)
        self.compare_scroll.setWidget(self.compare_holder)
        self.compare_layout.addWidget(
            self._make_placeholder("Выберите двух учеников и нажмите «Сравнить»")
        )
        self.compare_layout.addStretch()
        layout.addWidget(self.compare_scroll, 1)
        return widget

    def _update_compare_students(self) -> None:
        klass = self.class_combo.currentText()
        class_students = self._class_students(klass) if klass else {}
        students = sorted(f"{key[1]} {key[2]}" for key in class_students)
        for combo in (self.student1_combo, self.student2_combo):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(students)
            combo.blockSignals(False)
        if len(students) > 1:
            self.student2_combo.setCurrentIndex(1)

    def _load_compare(self) -> None:
        while self.compare_layout.count():
            item = self.compare_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        klass = self.class_combo.currentText()
        s1 = self.student1_combo.currentText()
        s2 = self.student2_combo.currentText()
        if not (klass and s1 and s2):
            self.compare_layout.addWidget(self._make_placeholder("Выберите класс и учеников"))
            return
        date_from, date_to = self._period()
        self.compare_period_label.setText(f"Период: {date_from} → {date_to}")

        class_students = self._class_students(klass)
        task_to_skills = skill_admin.load_task_to_skills(self.db)
        skills_by_fio = {
            f"{key[1]} {key[2]}": skill_admin.calculate_student_skills(tests, task_to_skills)
            for key, tests in class_students.items()
        }
        sk1 = skills_by_fio.get(s1, {})
        sk2 = skills_by_fio.get(s2, {})

        all_sids = sorted(set(sk1) | set(sk2), key=lambda x: int(x))[:15]
        skill_names = skill_admin.load_skill_names(self.db)
        labels = [skill_names.get(sid, str(sid))[:30] for sid in all_sids]
        v1 = [sk1.get(sid, 0) for sid in all_sids]
        v2 = [sk2.get(sid, 0) for sid in all_sids]

        import numpy as np

        fig, canvas = make_figure()
        fig.set_figheight(8)
        fig.set_dpi(90)
        ax = fig.add_subplot(111)
        ax.set_facecolor(Theme.BG_PANEL)
        y = np.arange(len(labels))
        width = 0.35
        ax.barh(y - width / 2, v1, width, label=s1[:25], color=Theme.PRIMARY)
        ax.barh(y + width / 2, v2, width, label=s2[:25], color=Theme.DANGER)
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=12)
        ax.set_xlabel("Значение навыка")
        ax.set_xlim(0, 1)
        ax.legend()
        ax.grid(axis="x", alpha=0.3)
        ax.invert_yaxis()
        fig.tight_layout()

        title = QLabel(f"Сравнение: {s1} vs {s2}")
        title.setStyleSheet(f"font-size: 15px; font-weight: bold; padding: 6px;")
        self.compare_layout.addWidget(title)
        self.compare_layout.addWidget(canvas)
        self.compare_layout.addStretch()
