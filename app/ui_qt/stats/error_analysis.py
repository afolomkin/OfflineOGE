"""Qt-страница «Анализ ошибок» — группировка учеников по проблемам.

Повторяет Tk-панель ``app/stats/error_analysis.py`` в объёме MVP:
иерархическая кластеризация по матрице ошибок и карточки групп
с прогресс-барами проблемных навыков. Кнопка «Сформировать вариант»
для группы — позже.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.stats import scope
from app.stats.data.teacher_reports import (
    cluster_students,
    describe_clusters,
    load_error_matrix,
)
from app.ui_qt.common import apply_card
from app.ui_qt.design.widgets import page_background, make_button
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    db_path,
    empty_state,
    filter_label,
    load_class_list,
)
from app.ui_qt.stats.period import PeriodSelector
from app.ui_qt.theme import Theme

CLUSTER_COLORS = ["#E11D48", "#F97316", "#8B5CF6", "#2563EB", "#0EA5E9", "#10B981"]


def _error_color(rate: float) -> str:
    if rate >= 0.7:
        return Theme.DANGER
    if rate >= 0.4:
        return Theme.WARNING
    return Theme.SUCCESS


class ErrorAnalysisPage(QWidget):
    """Повторяет Tk-панель `ErrorClusterPanel` на Qt (MVP)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        QTimer.singleShot(0, self._init_defaults)

    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        outer.addWidget(
            build_header(
                "Анализ ошибок",
                "Группировка учеников по схожим проблемным навыкам",
                "fa5s.exclamation-triangle",
            )
        )

        filter_card, filters = build_filter_card()

        filters.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(100)
        self.class_combo.setFixedHeight(34)
        self.class_combo.setStyleSheet(combo_style())
        filters.addWidget(self.class_combo)

        filters.addSpacing(8)
        filters.addWidget(filter_label("Период:"))
        # По умолчанию — период из админ-настроек; период меняется здесь,
        # без правки настроек школы.
        self.period = PeriodSelector(
            allow_custom=True, default_range=scope.admin_period()
        )
        self.period.changed.connect(self.refresh)
        filters.addWidget(self.period)

        filters.addStretch()
        self.info_label = QLabel("")
        self.info_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        filters.addWidget(self.info_label)

        analyze_btn = make_button("Анализировать", "primary", "fa5s.search")
        analyze_btn.clicked.connect(self.refresh)
        filters.addWidget(analyze_btn)
        outer.addWidget(filter_card)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.holder = QWidget()
        self.holder.setStyleSheet("background: transparent;")
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        self.holder_layout.setSpacing(10)
        self.scroll.setWidget(self.holder)
        outer.addWidget(self.scroll, 1)

    def _init_defaults(self) -> None:
        values = load_class_list()
        self.class_combo.addItems(values)
        selected = scope.pick_default_class(values)
        if selected:
            index = self.class_combo.findText(selected)
            if index >= 0:
                self.class_combo.setCurrentIndex(index)
        self.holder_layout.addWidget(
            empty_state(
                "Нажмите «Анализировать»",
                "Группы учеников появятся после анализа ошибок класса",
            )
        )
        self.holder_layout.addStretch()

    def _clear(self) -> None:
        while self.holder_layout.count():
            item = self.holder_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def refresh(self) -> None:
        self._clear()
        klass = self.class_combo.currentText().strip()
        if not klass or klass == "Нет данных":
            self.info_label.setText("Класс не выбран")
            return

        from app.stats import scope as scope_mod

        start, end = self.period.period()
        date_from, date_to = start.isoformat(), end.isoformat()
        try:
            data, error = load_error_matrix(
                db_path(),
                klass,
                date_from,
                date_to,
                academic_year=scope_mod.current_academic_year() or None,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось загрузить данные:\n{exc}")
            return
        if error or data is None:
            self._clear()
            self.holder_layout.addWidget(empty_state(error or "Нет данных"))
            self.holder_layout.addStretch()
            self.info_label.setText("")
            return

        labels = cluster_students(data)
        clusters = describe_clusters(data, labels)
        self.info_label.setText(
            f"Учеников: {len(data.students)}, навыков: {len(data.skill_names)}, "
            f"групп: {len(clusters)}"
        )

        title = QLabel(f"Группы учеников по паттернам ошибок — {klass} класс")
        title.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        self.holder_layout.addWidget(title)

        for index, cluster in enumerate(clusters):
            self._add_cluster_card(index, cluster, klass)
        self.holder_layout.addStretch()

    def _add_cluster_card(self, index: int, cluster, klass: str) -> None:
        color = CLUSTER_COLORS[index % len(CLUSTER_COLORS)]
        card = QFrame()
        apply_card(card, 12)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        top_skills = cluster.problem_skills[0][0] if cluster.problem_skills else "—"
        count = len(cluster.students)
        header = QLabel(
            f"Группа {index + 1}  •  {count} ученик(ов)  •  {top_skills}"
            f"{' и другие' if len(cluster.problem_skills) > 1 else ''}"
        )
        header.setStyleSheet(
            f"background-color: {color}; color: white; font-size: 13px;"
            "font-weight: bold; padding: 10px 15px;"
        )
        card_layout.addWidget(header)

        body = QFrame()
        body.setStyleSheet("background: transparent;")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(15, 10, 15, 10)
        body_layout.setSpacing(20)

        students_col = QVBoxLayout()
        students_title = QLabel("Ученики:")
        students_title.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        students_col.addWidget(students_title)
        for name in cluster.students:
            label = QLabel(f"• {name}")
            label.setStyleSheet(
                f"font-size: 11px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
            )
            students_col.addWidget(label)
        students_col.addStretch()
        body_layout.addLayout(students_col)

        skills_col = QVBoxLayout()
        skills_title = QLabel("Проблемные навыки:")
        skills_title.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {Theme.TEXT_SECONDARY};"
            "background: transparent;"
        )
        skills_col.addWidget(skills_title)
        if cluster.problem_skills:
            for name, rate, _sid in cluster.problem_skills:
                row = QHBoxLayout()
                name_label = QLabel(name)
                name_label.setFixedWidth(360)
                name_label.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_PRIMARY}; background: transparent;"
                )
                row.addWidget(name_label)
                bar = QFrame()
                bar.setFixedSize(150, 14)
                bar.setStyleSheet(f"background-color: {Theme.BORDER}; border-radius: 7px;")
                fill = QFrame(bar)
                fill.setStyleSheet(
                    f"background-color: {_error_color(rate)}; border-radius: 7px;"
                )
                fill.setFixedWidth(max(6, int(150 * min(rate, 1.0))))
                fill.move(0, 0)
                row.addWidget(bar)
                pct = QLabel(f"{rate * 100:.0f}%")
                pct.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
                    f"color: {_error_color(rate)}; background: transparent;"
                )
                row.addWidget(pct)
                row.addStretch()
                skills_col.addLayout(row)
        else:
            empty = QLabel("Нет навыков с ошибками > 20%")
            empty.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
            )
            skills_col.addWidget(empty)
        skills_col.addStretch()
        body_layout.addLayout(skills_col, 1)
        card_layout.addWidget(body)

        if cluster.problem_skills:
            btn_row = QHBoxLayout()
            btn_row.setContentsMargins(15, 0, 15, 10)
            btn_row.addStretch()
            variant_btn = make_button(
                "Сформировать вариант", "primary", "fa5s.file-pdf"
            )
            problem_sids = [sid for _n, _r, sid in cluster.problem_skills]
            variant_btn.clicked.connect(
                lambda _checked=False, sids=problem_sids: self._open_group_variant(sids, klass)
            )
            btn_row.addWidget(variant_btn)
            card_layout.addLayout(btn_row)

        self.holder_layout.addWidget(card)

    def _open_group_variant(self, problem_sids: list[str], klass: str) -> None:
        """Собрать вариант по проблемным навыкам группы и открыть просмотр."""
        from app import _state
        from app.stats.data.homework import build_group_variant
        from app.ui_qt.testing.draft_review import DraftReviewWindow

        images = build_group_variant(_state.filepath, db_path(), problem_sids)
        if not images:
            QMessageBox.warning(self, "Ошибка", "Не удалось собрать вариант")
            return
        tasks = {
            str(index + 1): {"image": image_path}
            for index, image_path in enumerate(images)
        }
        test_info = {
            "variant_num": "0",
            "student_name": f"Вариант для группы — {klass}",
            "klass": klass,
            "tasks": tasks,
        }
        window = DraftReviewWindow(self.window(), test_info=test_info)
        window.show()


__all__ = ["ErrorAnalysisPage"]
