"""Правая часть окна статистики: красивый обзор разделов и плитки отчётов.

Левое меню остаётся прежним, а здесь показывается «домашняя» страница:
шесть карточек разделов, быстрый доступ и страницы разделов с плитками.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.ui_qt.design.widgets import apply_card, make_button, page_background, tint
from app.ui_qt.theme import Theme

try:  # qtawesome есть в зависимостях, но обзор не должен падать без него
    import qtawesome as qta
except Exception:  # pragma: no cover - защитный импорт
    qta = None


# ---------------------------------------------------------------------- #
# Описание разделов
# ---------------------------------------------------------------------- #

GROUP_META = {
    "Основное": (
        "Общая картина класса: результаты, задания, динамика.",
        "fa5s.chart-bar",
        "#2563EB",
    ),
    "Ученики": (
        "Отдельный ученик, его навыки и достижения.",
        "fa5s.user",
        "#6366F1",
    ),
    "Навыки": (
        "Микронавыки: освоение, использование, проблемные зоны.",
        "fa5s.user-graduate",
        "#0D9488",
    ),
    "Теория": (
        "Как ученики открывают теорию и пользуются подсказками.",
        "fa5s.book-open",
        "#D97706",
    ),
    "Прочее": (
        "Служебные проверки и диагностика.",
        "fa5s.clock",
        "#64748B",
    ),
    "Учителю": (
        "Готовые отчёты к уроку, собранию и разбору работ.",
        "fa5s.chalkboard-teacher",
        "#E11D48",
    ),
}

REPORT_DESCRIPTIONS = {
    "class_stats": "Оценки, результаты по заданиям и журнал класса.",
    "task_stats": "Как класс справился с каждым номером.",
    "class_dynamics": "Рост и стабильность результатов по времени.",
    "individual": "Подробная картина по одному ученику.",
    "skill_dynamics": "Как меняются навыки ученика.",
    "badges_report": "Достижения учеников.",
    "student_skills": "Карта навыков конкретного ученика.",
    "class_skills": "Освоение микронавыков всем классом.",
    "skill_analytics": "Срез по всем навыкам и уровням.",
    "skills_usage": "Где и как применяются навыки.",
    "skills_coverage": "Проблемные микронавыки и пробелы.",
    "theory_analysis": "Как ученики открывают теорию.",
    "theory_graph": "График использования теории.",
    "theory_report": "Сводный отчёт по теории.",
    "time_check": "Служебная проверка времени и часов.",
    "parent_meeting": "Итоги класса и темы для разговора.",
    "weekly_summary": "Что было за неделю и что задать дальше.",
    "missing_students": "Кто выпал из работы и снизил активность.",
    "exam_protocol": "Результаты контрольной и разбор ошибок.",
    "class_compare": "Классы рядом за один период.",
    "class_year_compare": "Сравнение классов и прошлого года.",
    "training_effect": "Помогают ли тренировки перед тестом.",
    "before_after": "Сдвиг по номерам после работы над ошибками.",
    "teacher_report": "Итоги и прогресс класса.",
    "error_analysis": "Частые ошибки по номерам и темам.",
    "fatigue_analysis": "Где падает внимание к концу работы.",
    "pattern_analysis": "Как ученики решают задания.",
}

# Какие отчёты показывать на карточке раздела (остальные — на странице раздела).
FEATURED = {
    "Основное": ("class_stats", "task_stats", "class_dynamics"),
    "Ученики": ("individual", "skill_dynamics", "badges_report"),
    "Навыки": ("student_skills", "class_skills", "skill_analytics"),
    "Теория": ("theory_analysis", "theory_graph", "theory_report"),
    "Прочее": ("time_check",),
    "Учителю": ("class_year_compare", "weekly_summary", "missing_students"),
}

QUICK_KEYS = ("class_compare", "weekly_summary", "class_skills", "missing_students")

QUICK_LABELS = {
    "class_compare": "Сравнение классов",
    "weekly_summary": "Сводка за неделю",
    "class_skills": "Навыки класса",
    "missing_students": "Кто выпал",
}


@dataclass(frozen=True)
class ReportInfo:
    key: str
    title: str
    icon: str
    description: str


@dataclass(frozen=True)
class GroupInfo:
    title: str
    description: str
    icon: str
    color: str
    reports: tuple[ReportInfo, ...]


def build_groups(nav_items: Sequence[tuple]) -> tuple[GroupInfo, ...]:
    """Собрать разделы из того же NAV_ITEMS, что и левое меню."""
    groups: list[GroupInfo] = []
    title = ""
    reports: list[ReportInfo] = []

    def flush() -> None:
        if not title:
            return
        description, icon, color = GROUP_META.get(
            title, ("Отчёты раздела.", "fa5s.chart-bar", Theme.PRIMARY)
        )
        groups.append(
            GroupInfo(
                title=title,
                description=description,
                icon=icon,
                color=color,
                reports=tuple(reports),
            )
        )

    for item in nav_items:
        if not item:
            continue
        if item[0] == "group":
            flush()
            title = str(item[1])
            reports = []
            continue
        key, label, *rest = item
        icon = str(rest[0]) if rest and rest[0] else "fa5s.chart-bar"
        reports.append(
            ReportInfo(
                key=str(key),
                title=str(label),
                icon=icon,
                description=REPORT_DESCRIPTIONS.get(str(key), ""),
            )
        )
    flush()
    return tuple(groups)


# ---------------------------------------------------------------------- #
# Вспомогательные элементы
# ---------------------------------------------------------------------- #

def _plural(number: int, forms: tuple[str, str, str]) -> str:
    number = abs(int(number))
    if 11 <= number % 100 <= 19:
        return forms[2]
    number %= 10
    if number == 1:
        return forms[0]
    if 2 <= number <= 4:
        return forms[1]
    return forms[2]


def _icon_badge(icon: str, color: str, size: int = 38) -> QLabel:
    badge = QLabel()
    badge.setFixedSize(size, size)
    badge.setAlignment(Qt.AlignCenter)
    badge.setStyleSheet(
        f"background-color: {tint(color, 0.13)};"
        f"border-radius: {max(8, size // 3)}px;"
    )
    badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    if icon and qta is not None:
        try:
            side = int(size * 0.52)
            badge.setPixmap(qta.icon(icon, color=color).pixmap(side, side))
        except Exception:
            pass
    return badge


def _transparent(*widgets: QWidget) -> None:
    for widget in widgets:
        widget.setAttribute(Qt.WA_TransparentForMouseEvents, True)


def _label(text: str, size: int, color: str, bold: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"color: {color}; font-size: {size}px;"
        f"font-weight: {'700' if bold else '400'};"
        "background: transparent;"
    )
    label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
    return label


class ResponsiveGrid(QWidget):
    """Сетка карточек, которая сама выбирает число колонок по ширине."""

    def __init__(
        self,
        cards: Sequence[QWidget],
        *,
        max_columns: int = 3,
        min_column_width: int = 280,
        spacing: int = 16,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cards = list(cards)
        self._max_columns = max(1, max_columns)
        self._min_column_width = max(120, min_column_width)
        self._spacing = spacing
        self._columns = 0
        self._grid = QGridLayout(self)
        # Небольшие поля оставляют место для тени карточек, чтобы она
        # не обрезалась границей сетки.
        self._grid.setContentsMargins(12, 12, 12, 12)
        self._grid.setHorizontalSpacing(spacing)
        self._grid.setVerticalSpacing(spacing)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._reflow()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Не даём сетке удерживать ширину окна: колонки пересчитаются сами."""
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def _target_columns(self) -> int:
        if self.width() < 120:
            return self._max_columns
        step = self._min_column_width + self._spacing
        return max(1, min(self._max_columns, (self.width() + self._spacing) // step))

    def _reflow(self) -> None:
        columns = self._target_columns()
        if columns == self._columns:
            return
        self._columns = columns
        while self._grid.count():
            self._grid.takeAt(0)
        for column in range(self._max_columns):
            self._grid.setColumnStretch(column, 0)
        for index, card in enumerate(self._cards):
            self._grid.addWidget(card, index // columns, index % columns)
        for column in range(columns):
            self._grid.setColumnStretch(column, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow()


class ClickableCard(QFrame):
    """Карточка, которая целиком реагирует на клик."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        apply_card(self, Theme.RADIUS_LG)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(15, 23, 42, 30))
        self.setGraphicsEffect(shadow)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def _link_qss() -> str:
    """Стиль ссылки-кнопки под текущую тему."""
    return f"""
QPushButton {{
    background: transparent; border: none; text-align: left;
    padding: 3px 2px; color: {Theme.TEXT_SECONDARY};
    font-size: {Theme.FONT_SIZE_BODY - 1}px;
}}
QPushButton:hover {{ color: {Theme.PRIMARY}; }}
"""


def _more_qss() -> str:
    """Стиль «показать ещё» под текущую тему."""
    return f"""
QPushButton {{
    background: transparent; border: none; text-align: left;
    padding: 0; color: {Theme.PRIMARY};
    font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 700;
}}
QPushButton:hover {{ color: {Theme.PRIMARY_HOVER}; }}
"""


def _link_button(text: str, tooltip: str, callback) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    button.setFixedHeight(24)
    button.setStyleSheet(_link_qss())
    button.setToolTip(tooltip)
    button.clicked.connect(lambda _checked=False, cb=callback: cb())
    return button


# ---------------------------------------------------------------------- #
# Карточки
# ---------------------------------------------------------------------- #

class CategoryCard(ClickableCard):
    """Карточка раздела на главной странице."""

    report_selected = Signal(str)
    group_selected = Signal(object)

    def __init__(self, group: GroupInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._group = group
        self.setMinimumHeight(214)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        top.addWidget(_icon_badge(group.icon, group.color))
        title = _label(group.title, 16, Theme.TEXT_PRIMARY, bold=True)
        top.addWidget(title, 1)
        count = QLabel(str(len(group.reports)))
        count.setAlignment(Qt.AlignCenter)
        count.setStyleSheet(
            f"background-color: {Theme.BG_CARD}; color: {Theme.TEXT_TERTIARY};"
            f"border: 1px solid {Theme.BORDER}; border-radius: 9px;"
            f"padding: 1px 8px; font-size: {Theme.FONT_SIZE_CAPTION}px;"
        )
        _transparent(count)
        top.addWidget(count)
        layout.addLayout(top)

        description = _label(group.description, Theme.FONT_SIZE_BODY - 1,
                             Theme.TEXT_TERTIARY)
        description.setMinimumHeight(32)
        layout.addWidget(description)

        by_key = {report.key: report for report in group.reports}
        featured = [
            by_key[key] for key in FEATURED.get(group.title, ()) if key in by_key
        ]
        if not featured:
            featured = list(group.reports[:3])
        featured = featured[:3]

        links = QVBoxLayout()
        links.setContentsMargins(0, 0, 0, 0)
        links.setSpacing(0)
        for report in featured:
            button = _link_button(
                f"•  {report.title}",
                f"{report.title}. {report.description}",
                lambda key=report.key: self.report_selected.emit(key),
            )
            links.addWidget(button)
        layout.addLayout(links)
        layout.addStretch(1)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(6)
        remaining = len(group.reports) - len(featured)
        if remaining > 0:
            more = QPushButton(
                f"ещё {remaining} "
                f"{_plural(remaining, ('отчёт', 'отчёта', 'отчётов'))}"
            )
            more.setCursor(Qt.PointingHandCursor)
            more.setStyleSheet(_more_qss())
            more.setFixedHeight(22)
            more.clicked.connect(
                lambda _checked=False, current=group: self.group_selected.emit(current)
            )
            footer.addWidget(more)
        footer.addStretch(1)
        arrow = _label("›", 20, Theme.TEXT_MUTED)
        arrow.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        footer.addWidget(arrow)
        layout.addLayout(footer)

        self.clicked.connect(lambda: self.group_selected.emit(self._group))


class QuickCard(ClickableCard):
    """Компактная карточка быстрого доступа."""

    report_selected = Signal(str)

    def __init__(
        self,
        report: ReportInfo,
        color: str,
        label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.report = report
        self.setFixedHeight(56)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(10)
        layout.addWidget(_icon_badge(report.icon, color, 34))

        title = QLabel(label or report.title)
        title.setStyleSheet(
            f"color: {Theme.TEXT_PRIMARY}; font-size: {Theme.FONT_SIZE_BODY}px;"
            "font-weight: 600; background: transparent;"
        )
        _transparent(title)
        layout.addWidget(title, 1)

        arrow = _label("›", 18, Theme.TEXT_MUTED)
        layout.addWidget(arrow)

        self.setToolTip(f"{report.title}. {report.description}")
        self.clicked.connect(lambda: self.report_selected.emit(report.key))


class ReportTile(ClickableCard):
    """Плитка отчёта на странице раздела."""

    report_selected = Signal(str)

    def __init__(
        self, report: ReportInfo, color: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        layout.addWidget(_icon_badge(report.icon, color, 40))

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        text.addWidget(_label(report.title, Theme.FONT_SIZE_BODY + 1,
                              Theme.TEXT_PRIMARY, bold=True))
        text.addWidget(_label(report.description, Theme.FONT_SIZE_BODY - 1,
                              Theme.TEXT_TERTIARY))
        layout.addLayout(text, 1)

        layout.addWidget(_label("›", 20, Theme.TEXT_MUTED))
        self.clicked.connect(lambda: self.report_selected.emit(report.key))


# ---------------------------------------------------------------------- #
# Страницы
# ---------------------------------------------------------------------- #

class StatsHomePage(QWidget):
    """Главная страница статистики: разделы и быстрый доступ."""

    report_selected = Signal(str)
    group_selected = Signal(object)

    def __init__(
        self, nav_items: Sequence[tuple], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._groups = build_groups(nav_items)
        self._report_index = {
            report.key: (report, group)
            for group in self._groups
            for report in group.reports
        }
        self._build_ui()

    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 22)
        outer.setSpacing(4)

        outer.addWidget(_label("Выберите раздел", 26, Theme.TEXT_PRIMARY, bold=True))
        outer.addWidget(_label(self._subtitle(), Theme.FONT_SIZE_BODY,
                              Theme.TEXT_TERTIARY))
        outer.addSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        outer.addWidget(scroll, 1)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(16)

        category_cards: list[QWidget] = []
        for group in self._groups:
            card = CategoryCard(group)
            card.report_selected.connect(self.report_selected)
            card.group_selected.connect(self.group_selected)
            category_cards.append(card)
        content_layout.addWidget(
            ResponsiveGrid(
                category_cards,
                max_columns=3,
                min_column_width=280,
                spacing=16,
            )
        )

        quick_header = QHBoxLayout()
        quick_header.setContentsMargins(0, 0, 0, 0)
        quick_header.setSpacing(8)
        quick_header.addWidget(_label("Быстрый доступ", 15, Theme.TEXT_PRIMARY,
                                      bold=True))
        quick_hint = _label(
            "часто открывают в этом году",
            Theme.FONT_SIZE_CAPTION,
            Theme.TEXT_MUTED,
        )
        quick_hint.setWordWrap(False)
        quick_header.addWidget(quick_hint)
        quick_header.addStretch(1)
        content_layout.addLayout(quick_header)

        quick_cards: list[QWidget] = []
        for key in QUICK_KEYS:
            found = self._report_index.get(key)
            if found is None:
                continue
            report, group = found
            card = QuickCard(report, group.color, QUICK_LABELS.get(key, report.title))
            card.report_selected.connect(self.report_selected)
            quick_cards.append(card)
        content_layout.addWidget(
            ResponsiveGrid(
                quick_cards,
                max_columns=4,
                min_column_width=260,
                spacing=12,
            )
        )
        content_layout.addStretch(1)

        scroll.setWidget(content)

    def _subtitle(self) -> str:
        total = sum(len(group.reports) for group in self._groups)
        reports = _plural(total, ("отчёт", "отчёта", "отчётов"))
        sections = _plural(
            len(self._groups), ("разделе", "разделах", "разделах")
        )
        year = str(getattr(_state, "current_academic_year", "") or "")
        year = year.replace("-", "–").replace("/", "–")
        period = f" Период: {year} учебный год." if year else ""
        return (
            f"{total} {reports} в {len(self._groups)} {sections}.{period}"
        )


class StatsGroupPage(QWidget):
    """Страница раздела: все его отчёты плитками."""

    back_requested = Signal()
    report_selected = Signal(str)

    def __init__(self, group: GroupInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._group = group
        self._build_ui()

    def _build_ui(self) -> None:
        page_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 22)
        outer.setSpacing(4)

        back = make_button("Все разделы", "ghost", "fa5s.arrow-left", height=32)
        back.clicked.connect(self.back_requested)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(back)
        top.addStretch(1)
        outer.addLayout(top)
        outer.addSpacing(4)

        outer.addWidget(_label(self._group.title, 25, Theme.TEXT_PRIMARY,
                               bold=True))
        outer.addWidget(_label(self._group.description, Theme.FONT_SIZE_BODY,
                               Theme.TEXT_TERTIARY))
        outer.addSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        outer.addWidget(scroll, 1)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(14)

        tiles: list[QWidget] = []
        for report in self._group.reports:
            tile = ReportTile(report, self._group.color)
            tile.report_selected.connect(self.report_selected)
            tiles.append(tile)
        content_layout.addWidget(
            ResponsiveGrid(
                tiles,
                max_columns=3,
                min_column_width=280,
                spacing=14,
            )
        )
        content_layout.addStretch(1)
        scroll.setWidget(content)


__all__ = [
    "GroupInfo",
    "ReportInfo",
    "StatsGroupPage",
    "StatsHomePage",
    "build_groups",
]
