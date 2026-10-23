"""Qt-окно «Центр статистики».

Повторяет структуру Tk-хаба `app/stats/hub.py`: слева меню разделов,
справа страница. Пока перенесена только «Динамика класса»; остальные
разделы показывают заглушку с переходом в старый Tk-хаб.
"""

from __future__ import annotations

import qtawesome as qta

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.ui_qt.bridge import app_bridge
from app.ui_qt.common import TitleBar, apply_card, btn_style, set_icon
from app.ui_qt.stats.common import SCROLLBAR_STYLE
from app.ui_qt.stats.class_dynamics import ClassDynamicsPage
from app.ui_qt.theme import Theme


DEFAULT_SECTION = "class_dynamics"

# Группы и пункты меню повторяют app/stats/hub.py.
NAV_ITEMS = (
    ("group", "Основное"),
    ("class_stats", "Статистика класса", "fa5s.chart-bar", "#2563EB", "_show_class_stats"),
    ("task_stats", "Статистика по заданиям", "fa5s.tasks", "#0EA5E9", "_show_task_stats"),
    ("class_dynamics", "Динамика класса", "fa5s.chart-line", "#0EA5E9", "_show_class_dynamics"),
    ("group", "Ученики"),
    ("individual", "Индивидуальный анализ", "fa5s.user", "#0EA5E9", "_show_individual_analysis"),
    ("student_skills", "Навыки ученика", "fa5s.user-graduate", "#10B981", "_show_student_skills"),
    ("class_skills", "Навыки класса", "fa5s.users", "#2563EB", "_show_class_skills"),
    ("group", "Теория"),
    ("theory_analysis", "Анализ использования теории", "fa5s.book-open", "#8B5CF6", "_show_theory_analysis"),
    ("theory_graph", "График использования теории", "fa5s.book", "#8B5CF6", "_show_theory_graph"),
    ("group", "Прочее"),
    ("time_check", "Проверка времени", "fa5s.clock", "#F59E0B", "_show_time_check"),
    ("group", "Учителю"),
    ("teacher_report", "Прогресс класса", "fa5s.clipboard-list", "#10B981", "_show_teacher_report"),
    ("error_analysis", "Анализ ошибок", "fa5s.exclamation-triangle", "#F97316", "_show_error_analysis"),
    ("fatigue_analysis", "Анализ утомляемости", "fa5s.battery-quarter", "#F97316", "_show_fatigue_analysis"),
    ("pattern_analysis", "Паттерны решений", "fa5s.project-diagram", "#8B5CF6", "_show_pattern_analysis"),
)


class _NavButton(QPushButton):
    """Пункт бокового меню с подсветкой активного раздела."""

    def __init__(
        self, title: str, icon: str, icon_color: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(title, parent)
        self._icon_name = icon
        self._icon_color = icon_color
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(42)
        self.setStyleSheet(
            f"""
            QPushButton {{
                background-color: transparent;
                color: {Theme.TEXT_SECONDARY};
                border: none;
                border-radius: 10px;
                padding: 0 14px;
                text-align: left;
                font-size: 13px;
            }}
            QPushButton:hover {{ background-color: #F1F5F9; }}
            QPushButton:checked {{
                background-color: {Theme.PRIMARY_LIGHT};
                color: #1D4ED8;
                font-weight: bold;
            }}
            """
        )
        self.toggled.connect(self._sync_icon)
        self._sync_icon(False)

    def _sync_icon(self, checked: bool) -> None:
        color = Theme.PRIMARY if checked else self._icon_color
        try:
            self.setIcon(qta.icon(self._icon_name, color=color))
            self.setIconSize(QSize(16, 16))
        except Exception:
            pass


class PlaceholderPage(QWidget):
    """Аккуратная заглушка для ещё не перенесённого раздела."""

    def __init__(
        self,
        section: str,
        title: str,
        hub_callback: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.section = section
        self._hub_callback = hub_callback
        self.setStyleSheet(f"background-color: {Theme.BG_BASE};")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        card = QFrame()
        apply_card(card, 16)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignCenter)

        icon = QLabel()
        icon.setFixedSize(64, 64)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 18px;"
        )
        try:
            icon.setPixmap(qta.icon("fa5s.hourglass-half", color=Theme.PRIMARY).pixmap(28, 28))
        except Exception:
            pass
        layout.addWidget(icon, alignment=Qt.AlignCenter)

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet(
            f"font-size: 22px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        layout.addWidget(title_label)

        subtitle = QLabel(
            "Раздел ещё не перенесён на Qt.\n"
            "Пока он открывается в старом центре статистики — цифры, "
            "фильтры и экспорт там остаются прежними."
        )
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(
            f"font-size: 13px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        layout.addWidget(subtitle)

        button = QPushButton("Открыть в старой статистике")
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedHeight(38)
        button.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        set_icon(button, "fa5s.external-link-alt", "white", 14)
        button.clicked.connect(self.open_legacy)
        layout.addWidget(button, alignment=Qt.AlignCenter)

        outer.addWidget(card, 1)

    def open_legacy(self) -> None:
        """Открывает Tk-хаб на этом же разделе (fallback до паритета)."""
        root = _state.nachalo
        if root is None:
            QMessageBox.warning(
                self,
                "Старая статистика недоступна",
                "Tk-корень приложения не найден — окно статистики не открыть.",
            )
            return

        section = self.section
        callback_name = self._hub_callback

        def _create() -> None:
            try:
                from app.stats.hub import StatisticsHubWindow

                hub = StatisticsHubWindow(root)
                callback = getattr(hub, callback_name, None)
                if callback is not None:
                    hub._navigate(section, callback)
            except Exception as ex:
                print(f"[Qt stats] Tk window error: {ex}")

        root.after(0, _create)


class StatisticsWindow(QMainWindow):
    """Отдельное frameless-окно со своим меню разделов статистики."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Центр статистики")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setMinimumSize(1000, 650)
        self.resize(1400, 900)

        self._pages: dict[str, QWidget] = {}
        self._buttons: dict[str, _NavButton] = {}
        self._closed_emitted = False

        self._build_ui()
        self.navigate(DEFAULT_SECTION)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setStyleSheet(f"background-color: {Theme.BG_BASE}; {SCROLLBAR_STYLE}")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_title_bar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_sidebar())

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

    def _build_title_bar(self) -> QWidget:
        bar = TitleBar()
        bar.set_toggle_callback(self._toggle_max)
        bar.setFixedHeight(52)
        bar.setStyleSheet(
            f"QFrame {{ background-color: {Theme.BG_PANEL};"
            f"border-bottom: 1px solid {Theme.BORDER}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 10, 0)
        layout.setSpacing(10)

        title = QLabel("Статистика")
        title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
            "background: transparent;"
        )
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)

        divider = QFrame()
        divider.setFixedSize(1, 18)
        divider.setStyleSheet(f"background-color: {Theme.BORDER};")
        layout.addWidget(divider)

        self.section_label = QLabel("")
        self.section_label.setStyleSheet(
            f"font-size: 12px; color: {Theme.TEXT_TERTIARY}; background: transparent;"
        )
        self.section_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.section_label)
        layout.addStretch()

        for text, callback, tooltip in (
            ("—", self.showMinimized, "Свернуть"),
            ("□", self._toggle_max, "Развернуть"),
            ("✕", self.close, "Закрыть"),
        ):
            button = QPushButton(text)
            button.setToolTip(tooltip)
            button.setFixedSize(38, 32)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(
                f"""
                QPushButton {{
                    background: transparent; color: {Theme.TEXT_SECONDARY};
                    border: none; border-radius: 8px; font-size: 14px;
                }}
                QPushButton:hover {{ background-color: {Theme.BG_CARD}; }}
                """
            )
            button.clicked.connect(callback)
            layout.addWidget(button)

        return bar

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("stats-sidebar")
        sidebar.setFixedWidth(260)
        sidebar.setStyleSheet(
            f"QFrame#stats-sidebar {{ background-color: {Theme.BG_PANEL};"
            f"border-right: 1px solid {Theme.BORDER}; }}"
            f"QFrame#stats-sidebar QLabel {{ background: transparent; }}"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 18, 16, 12)
        header_layout.setSpacing(10)

        badge = QLabel("S")
        badge.setFixedSize(38, 38)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY};"
            "border-radius: 10px; font-size: 16px; font-weight: bold;"
        )
        header_layout.addWidget(badge)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(1)
        name = QLabel("Статистика")
        name.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )
        caption = QLabel("Центр анализа")
        caption.setStyleSheet(f"font-size: 10px; color: {Theme.TEXT_TERTIARY};")
        titles.addWidget(name)
        titles.addWidget(caption)
        header_layout.addLayout(titles, 1)
        layout.addWidget(header)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {Theme.BORDER};")
        layout.addWidget(divider)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        nav_holder = QWidget()
        nav_holder.setStyleSheet("background: transparent;")
        nav_layout = QVBoxLayout(nav_holder)
        nav_layout.setContentsMargins(10, 6, 10, 10)
        nav_layout.setSpacing(2)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        for item in NAV_ITEMS:
            if item[0] == "group":
                label = QLabel(item[1].upper())
                label.setStyleSheet(
                    f"font-size: 9px; font-weight: bold; color: {Theme.TEXT_TERTIARY};"
                    "padding: 14px 10px 4px 10px; letter-spacing: 1px;"
                )
                nav_layout.addWidget(label)
                continue

            section, title, icon, color, callback = item
            button = _NavButton(title, icon, color)
            button.clicked.connect(
                lambda checked=False, name=section: self.navigate(name)
            )
            self._buttons[section] = button
            self._group.addButton(button)
            nav_layout.addWidget(button)

        nav_layout.addStretch()
        scroll.setWidget(nav_holder)
        layout.addWidget(scroll, 1)

        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(10, 6, 10, 12)
        footer_layout.setSpacing(6)
        footer_divider = QFrame()
        footer_divider.setFixedHeight(1)
        footer_divider.setStyleSheet(f"background-color: {Theme.BORDER};")
        footer_layout.addWidget(footer_divider)

        exit_button = QPushButton("  Выход")
        exit_button.setCursor(Qt.PointingHandCursor)
        exit_button.setFixedHeight(42)
        exit_button.setStyleSheet(
            f"""
            QPushButton {{
                background-color: transparent; color: {Theme.DANGER};
                border: none; border-radius: 10px; padding: 0 14px;
                text-align: left; font-size: 13px;
            }}
            QPushButton:hover {{ background-color: #FFF1F2; }}
            """
        )
        set_icon(exit_button, "fa5s.sign-out-alt", Theme.DANGER, 16)
        exit_button.clicked.connect(self.close)
        footer_layout.addWidget(exit_button)
        layout.addWidget(footer)

        return sidebar

    # ------------------------------------------------------------- sections
    def navigate(self, section: str) -> None:
        page = self._ensure_page(section)
        if page is None:
            return
        self.stack.setCurrentWidget(page)

        button = self._buttons.get(section)
        if button is not None and not button.isChecked():
            button.setChecked(True)

        title = next(
            (item[1] for item in NAV_ITEMS if item[0] == section), "Статистика"
        )
        self.section_label.setText(title)

    def _ensure_page(self, section: str) -> QWidget | None:
        page = self._pages.get(section)
        if page is not None:
            return page

        if section == "class_dynamics":
            page = ClassDynamicsPage()
        elif section == "class_stats":
            from app.ui_qt.stats.class_summary import ClassSummaryPage

            page = ClassSummaryPage()
        elif section == "task_stats":
            from app.ui_qt.stats.task_summary import TaskSummaryPage

            page = TaskSummaryPage()
        elif section == "individual":
            from app.ui_qt.stats.student_summary import StudentSummaryPage

            page = StudentSummaryPage()
        elif section == "student_skills":
            from app.ui_qt.stats.student_skills import StudentSkillsPage

            page = StudentSkillsPage()
        elif section == "class_skills":
            from app.ui_qt.stats.class_skills import ClassSkillsPage

            page = ClassSkillsPage()
        elif section == "theory_analysis":
            from app.ui_qt.stats.theory import TheoryAnalysisPage

            page = TheoryAnalysisPage()
        elif section == "theory_graph":
            from app.ui_qt.stats.theory import TheoryGraphPage

            page = TheoryGraphPage()
        elif section == "time_check":
            from app.ui_qt.stats.time_check import TimeCheckPage

            page = TimeCheckPage()
        elif section == "teacher_report":
            from app.ui_qt.stats.teacher_report import ClassProgressPage

            page = ClassProgressPage()
        elif section == "error_analysis":
            from app.ui_qt.stats.error_analysis import ErrorAnalysisPage

            page = ErrorAnalysisPage()
        elif section == "fatigue_analysis":
            from app.ui_qt.stats.fatigue_analysis import FatigueAnalysisPage

            page = FatigueAnalysisPage()
        elif section == "pattern_analysis":
            from app.ui_qt.stats.pattern_analysis import PatternAnalysisPage

            page = PatternAnalysisPage()
        else:
            item = next(
                (entry for entry in NAV_ITEMS if entry[0] == section), None
            )
            if item is None:
                return None
            page = PlaceholderPage(section, item[1], item[4])

        self._pages[section] = page
        self.stack.addWidget(page)
        return page

    # --------------------------------------------------------------- window
    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._closed_emitted:
            self._closed_emitted = True
            try:
                app_bridge.charts_refresh.emit()
            except Exception:
                pass
            self.closed.emit()
        super().closeEvent(event)


__all__ = ["StatisticsWindow", "DEFAULT_SECTION"]
