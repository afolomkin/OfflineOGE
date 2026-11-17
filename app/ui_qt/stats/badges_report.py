"""Раздел «Достижения учеников» центра статистики.

Автоматические награды за прогресс и достижения, которые учитель выдал
вручную через «Карточку ученика». Данные собираются из того же профиля,
что и кабинет, поэтому отчёт всегда совпадает с тем, что видит ученик.
"""

from __future__ import annotations

import os

import qtawesome as qta

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import settings_repo
from app.core.data_manager import read_students_from_db
from app.core.student_batch_repo import load_profiles_batch
from app.core.student_profile_repo import Badge
from app.ui_qt.design.widgets import (
    apply_table_style,
    empty_state,
    filter_label,
    make_button,
    make_table,
    summary_chip,
)
from app.ui_qt.stats.common import (
    build_filter_card,
    build_header,
    combo_style,
    page_background,
)
from app.ui_qt.theme import Theme


COLUMNS = (
    ("Класс", 70),
    ("Ученик", 250),
    ("Достижения", 440),
    ("Вручную", 230),
    ("Всего", 70),
)

# Роль хранит достижения строки в виде кортежей (название, иконка, вручную).
BADGES_ROLE = Qt.UserRole + 1
CHIP_HEIGHT = 22
CHIP_GAP = 5


class _BadgeChipsDelegate(QStyledItemDelegate):
    """Рисует достижения цветными плашками с иконками вместо простого текста."""

    def paint(self, painter, option, index) -> None:  # noqa: N802
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.icon = QIcon()
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)

        badges = index.data(BADGES_ROLE) or []
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        font = QFont(opt.font)
        font.setPixelSize(Theme.FONT_SIZE_CAPTION)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        if not badges:
            painter.setPen(QColor(Theme.TEXT_MUTED))
            painter.drawText(
                option.rect.adjusted(8, 0, -8, 0),
                Qt.AlignVCenter | Qt.AlignLeft,
                "—",
            )
            painter.restore()
            return

        metrics = QFontMetrics(font)
        inner = option.rect.adjusted(8, 3, -8, -3)
        x = inner.left()
        y = inner.top()
        for position, (title, icon, manual) in enumerate(badges):
            width = 8 + 14 + 5 + metrics.horizontalAdvance(title) + 9
            if x + width > inner.right() + 1:
                x = inner.left()
                y += CHIP_HEIGHT + 4
                if y + CHIP_HEIGHT > inner.bottom() + 1:
                    # В ячейку поместились не все достижения: показываем остаток.
                    rest = len(badges) - position
                    overflow = f"+{rest}"
                    overflow_width = 8 + metrics.horizontalAdvance(overflow) + 9
                    if x + overflow_width <= inner.right() + 1:
                        self._draw_chip(
                            painter, x, y, overflow, "", False, overflow_width
                        )
                    break
            self._draw_chip(painter, x, y, title, icon, manual, width)
            x += width + CHIP_GAP
        painter.restore()

    @staticmethod
    def _draw_chip(
        painter: QPainter,
        x: int,
        y: int,
        title: str,
        icon: str,
        manual: bool,
        width: int,
    ) -> None:
        if manual:
            background, border, color = "#FEF3C7", "#F59E0B", "#B45309"
        else:
            background, border, color = Theme.PRIMARY_LIGHT, "#93C5FD", Theme.PRIMARY
        rect = QRect(x, y, width, CHIP_HEIGHT)
        painter.setPen(QPen(QColor(border), 1))
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(rect, 7, 7)

        text_left = x + 8
        if icon:
            try:
                pixmap = qta.icon(icon, color=color).pixmap(14, 14)
                painter.drawPixmap(x + 8, y + (CHIP_HEIGHT - 14) // 2, pixmap)
            except Exception:
                pass
            text_left += 14 + 5
        painter.setPen(QColor(color))
        painter.drawText(
            QRect(text_left, y, x + width - text_left - 6, CHIP_HEIGHT),
            Qt.AlignVCenter | Qt.AlignLeft,
            title,
        )


class _StudentBadges:
    """Строка отчёта: ученик и его полученные достижения."""

    __slots__ = ("student_id", "klass", "fio", "badges", "manual")

    def __init__(
        self,
        student_id: int,
        klass: str,
        fio: str,
        badges: list[Badge],
    ) -> None:
        self.student_id = int(student_id)
        self.klass = klass
        self.fio = fio
        self.badges = badges
        self.manual = [badge for badge in badges if badge.key.startswith("manual:")]

    @property
    def badge_titles(self) -> str:
        if not self.badges:
            return "—"
        return " · ".join(badge.title for badge in self.badges)

    @property
    def manual_titles(self) -> str:
        if not self.manual:
            return "—"
        return " · ".join(f"★ {badge.title}" for badge in self.manual)


class BadgesReportPage(QWidget):
    """Отчёт «Достижения учеников»: кто какие награды получил."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath or ""
        self.db_path = os.path.join(self.filepath, "database.db")
        self.academic_year = self._current_year()
        self._rows: list[_StudentBadges] = []
        self._badge_options: dict[str, str] = {}
        self._build_ui()
        self._load_data()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        header = build_header(
            "Достижения учеников",
            "Автоматические награды и достижения, выданные учителем вручную",
            "fa5s.medal",
        )
        h = header.layout()
        self.chip_students, self.chip_students_val = summary_chip("Учеников", "0")
        self.chip_awarded, self.chip_awarded_val = summary_chip("С достижениями", "0")
        self.chip_badges, self.chip_badges_val = summary_chip("Достижений", "0", "#F59E0B")
        self.chip_manual, self.chip_manual_val = summary_chip("Вручную", "0", "#B45309")
        for chip in (
            self.chip_students,
            self.chip_awarded,
            self.chip_badges,
            self.chip_manual,
        ):
            h.addWidget(chip)
        self.open_card_btn = make_button(
            "Карточка ученика", "primary", icon="fa5s.id-card", height=30
        )
        self.open_card_btn.setToolTip("Открыть прогресс, навыки и достижения ученика")
        self.open_card_btn.clicked.connect(self._open_selected_card)
        self.open_card_btn.setEnabled(False)
        h.addWidget(self.open_card_btn)
        layout.addWidget(header)

        filter_frame, frow = build_filter_card()
        frow.addWidget(filter_label("Поиск:"))
        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText("ФИО или класс…")
        self.search_entry.setClearButtonEnabled(True)
        self.search_entry.setFixedWidth(190)
        self.search_entry.textChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.search_entry)

        frow.addWidget(filter_label("Класс:"))
        self.class_combo = QComboBox()
        self.class_combo.setMinimumWidth(100)
        self.class_combo.setStyleSheet(combo_style())
        self.class_combo.currentTextChanged.connect(lambda _t: self._populate())
        frow.addWidget(self.class_combo)

        frow.addWidget(filter_label("Достижение:"))
        self.badge_combo = QComboBox()
        self.badge_combo.setMinimumWidth(160)
        self.badge_combo.setStyleSheet(combo_style())
        self.badge_combo.currentIndexChanged.connect(lambda _i: self._populate())
        frow.addWidget(self.badge_combo)

        self.manual_check = QCheckBox("Только с ручными")
        self.manual_check.setToolTip("Показать учеников, которым учитель выдал достижение")
        self.manual_check.toggled.connect(lambda _v: self._populate())
        frow.addWidget(self.manual_check)

        self.year_label = QLabel()
        self.year_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
            f"color: {Theme.PRIMARY}; background: {Theme.PRIMARY_LIGHT};"
            "border-radius: 8px; padding: 4px 10px;"
        )
        self.year_label.setToolTip(
            "Учебный год берётся из «Настройка → Год и школа»"
        )
        frow.addWidget(self.year_label)

        frow.addStretch()
        refresh_btn = make_button(
            "Обновить", "secondary", icon="fa5s.sync-alt", height=30
        )
        refresh_btn.clicked.connect(self._load_data)
        frow.addWidget(refresh_btn)
        clear_btn = make_button("Сбросить", "secondary", icon="fa5s.undo", height=30)
        clear_btn.clicked.connect(self._clear_filters)
        frow.addWidget(clear_btn)
        layout.addWidget(filter_frame)

        self.table = make_table([title for title, _width in COLUMNS])
        apply_table_style(self.table)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(True)
        header_view = self.table.horizontalHeader()
        header_view.setStretchLastSection(False)
        header_view.setSectionResizeMode(2, QHeaderView.Stretch)
        for column, (_title, width) in enumerate(COLUMNS):
            self.table.setColumnWidth(column, width)
        self._badges_delegate = _BadgeChipsDelegate(self.table)
        self.table.setItemDelegateForColumn(2, self._badges_delegate)
        self.table.setItemDelegateForColumn(3, self._badges_delegate)
        self.table.itemSelectionChanged.connect(self._update_selection)
        self.table.doubleClicked.connect(lambda _index: self._open_selected_card())
        self.table.horizontalHeader().sortIndicatorChanged.connect(
            lambda _column, _order: QTimer.singleShot(0, self._apply_row_heights)
        )
        layout.addWidget(self.table, 1)

        self.empty_label = empty_state(
            "Ученики не найдены",
            "Измените фильтры или обновите данные",
        )
        layout.addWidget(self.empty_label)
        self.empty_label.hide()

        hint = QLabel(
            "Плашки показывают полученные достижения, оранжевые — выданы учителем "
            "вручную. Наведите курсор на плашку или строку, чтобы увидеть "
            "названия. Двойной клик открывает карточку ученика, где достижения "
            "можно выдать или снять."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_TERTIARY};"
            "background: transparent;"
        )
        layout.addWidget(hint)

    # ---------------------------------------------------------------- data
    def _current_year(self) -> str:
        """Учебный год из «Настройка → Год и школа»."""
        year = ""
        try:
            year = settings_repo.get_current_academic_year(self.filepath)
        except Exception:
            year = ""
        if not year:
            year = str(getattr(_state, "current_academic_year", "") or "")
        return year.strip()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # Настройки могли измениться, пока страница была скрыта.
        if self._current_year() != self.academic_year:
            self._load_data()

    def _load_data(self) -> None:
        self.academic_year = self._current_year()
        if self.academic_year:
            self.year_label.setText(f"Учебный год: {self.academic_year}")
        else:
            self.year_label.setText("Все учебные годы")
        self.year_label.setVisible(bool(self.year_label.text()))

        students = read_students_from_db(
            self.db_path, academic_year=self.academic_year or None
        )
        student_ids = [
            int(student.get("id") or 0) for student in students
        ]
        student_ids = [sid for sid in student_ids if sid > 0]
        # Один батч на всех: раньше на каждого ученика открывалось своё
        # соединение и 8-10 запросов, то есть ~3000 запросов на страницу.
        profiles = load_profiles_batch(self.db_path, self.filepath, student_ids)
        self._rows = []
        for student in students:
            student_id = int(student.get("id") or 0)
            if student_id <= 0:
                continue
            profile = profiles.get(student_id)
            if profile is None:
                continue
            earned = [badge for badge in profile["badges"] if badge.earned]
            self._rows.append(
                _StudentBadges(
                    student_id=student_id,
                    klass=str(student.get("klass") or "").strip(),
                    fio=profile["fio"],
                    badges=earned,
                )
            )

        self._badge_options = {}
        for row in self._rows:
            for badge in row.badges:
                self._badge_options.setdefault(badge.key, badge.title)
        # Сначала ручные награды и ученики с наибольшим числом достижений:
        # отчёт открывается на самом интересном, а не на пустых строках.
        self._rows.sort(
            key=lambda row: (-len(row.manual), -len(row.badges), row.klass, row.fio)
        )
        self._rebuild_filters()
        self._populate()

    def _rebuild_filters(self) -> None:
        classes = sorted({row.klass for row in self._rows if row.klass})
        current_class = self.class_combo.currentText()
        self.class_combo.blockSignals(True)
        self.class_combo.clear()
        self.class_combo.addItem("Все")
        self.class_combo.addItems(classes)
        if current_class and (current_class == "Все" or current_class in classes):
            self.class_combo.setCurrentText(current_class)
        self.class_combo.blockSignals(False)

        current_badge = self.badge_combo.currentData()
        self.badge_combo.blockSignals(True)
        self.badge_combo.clear()
        self.badge_combo.addItem("Все", "")
        for key, title in sorted(self._badge_options.items(), key=lambda item: item[1]):
            self.badge_combo.addItem(title, key)
        index = self.badge_combo.findData(current_badge) if current_badge else 0
        self.badge_combo.setCurrentIndex(max(0, index))
        self.badge_combo.blockSignals(False)

    # -------------------------------------------------------------- фильтры
    def _clear_filters(self) -> None:
        self.search_entry.clear()
        self.class_combo.setCurrentText("Все")
        self.badge_combo.setCurrentIndex(0)
        self.manual_check.setChecked(False)
        self._populate()

    def _populate(self) -> None:
        query = self.search_entry.text().strip().lower()
        selected_class = self.class_combo.currentText().strip()
        selected_badge = str(self.badge_combo.currentData() or "")
        only_manual = self.manual_check.isChecked()

        rows: list[_StudentBadges] = []
        for row in self._rows:
            if selected_class and selected_class != "Все" and row.klass != selected_class:
                continue
            if only_manual and not row.manual:
                continue
            if selected_badge and not any(
                badge.key == selected_badge for badge in row.badges
            ):
                continue
            if query:
                haystack = f"{row.fio} {row.klass}".lower()
                if query not in haystack:
                    continue
            rows.append(row)

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        manual_total = 0
        badge_total = 0
        awarded = 0
        for row in rows:
            table_row = self.table.rowCount()
            self.table.insertRow(table_row)
            values = (
                row.klass,
                row.fio,
                row.badge_titles,
                row.manual_titles,
                str(len(row.badges)),
            )
            badge_total += len(row.badges)
            manual_total += len(row.manual)
            if row.badges:
                awarded += 1
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (0, 4):
                    item.setTextAlignment(Qt.AlignCenter)
                if column == 1:
                    item.setToolTip(row.fio)
                elif column == 2:
                    item.setToolTip(row.badge_titles)
                    item.setData(
                        BADGES_ROLE,
                        [
                            (badge.title, badge.icon, badge.key.startswith("manual:"))
                            for badge in row.badges
                        ],
                    )
                elif column == 3:
                    item.setToolTip(row.manual_titles)
                    item.setData(
                        BADGES_ROLE,
                        [
                            (badge.title, badge.icon, True)
                            for badge in row.manual
                        ],
                    )
                item.setData(Qt.UserRole, row.student_id)
                self.table.setItem(table_row, column, item)
            # Плашки занимают две строки — под них нужна высота больше обычной.
            self.table.setRowHeight(table_row, 54 if row.badges else 32)
        self.table.setSortingEnabled(True)
        self._apply_row_heights()
        QTimer.singleShot(0, self._apply_row_heights)

        self.chip_students_val.setText(str(len(self._rows)))
        self.chip_awarded_val.setText(str(awarded))
        self.chip_badges_val.setText(str(badge_total))
        self.chip_manual_val.setText(str(manual_total))
        self.empty_label.setVisible(not rows)
        self.table.setVisible(bool(rows))
        self._update_selection()

    def _apply_row_heights(self) -> None:
        """Высота строки зависит от достижений: после сортировки её нужно обновить."""
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 2)
            badges = item.data(BADGES_ROLE) if item is not None else None
            self.table.setRowHeight(row, 54 if badges else 32)

    def _selected_student_id(self) -> int:
        row = self.table.currentRow()
        if row < 0:
            return 0
        item = self.table.item(row, 1)
        if item is None:
            return 0
        return int(item.data(Qt.UserRole) or 0)

    def _update_selection(self) -> None:
        self.open_card_btn.setEnabled(self._selected_student_id() > 0)

    def _open_selected_card(self) -> None:
        student_id = self._selected_student_id()
        if student_id <= 0:
            return
        from app.ui_qt.student.teacher_card import StudentCardDialog

        dialog = StudentCardDialog(student_id, self)
        dialog.exec()
        self._load_data()
