"""Qt-окно «Центр статистики» на общей оболочке с нативной рамкой."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget

from app import _state
from app.core import workspace
from app.ui_qt.bridge import app_bridge
from app.ui_qt.design.shell import ShellWindow, Sidebar
from app.ui_qt.design.widgets import available_geometry
from app.ui_qt.stats.class_dynamics import ClassDynamicsPage


DEFAULT_SECTION = "class_stats"

# Группы и пункты меню «Центра статистики».
NAV_ITEMS = (
    ("group", "Основное"),
    ("class_stats", "Статистика класса", "fa5s.chart-bar"),
    ("task_stats", "Статистика по заданиям", "fa5s.tasks"),
    ("class_dynamics", "Динамика класса", "fa5s.chart-line"),
    ("group", "Ученики"),
    ("individual", "Индивидуальный анализ", "fa5s.user"),
    ("skill_dynamics", "Динамика навыков", "fa5s.chart-area"),
    ("badges_report", "Достижения учеников", "fa5s.medal"),
    ("group", "Навыки"),
    ("student_skills", "Навыки ученика", "fa5s.user-graduate"),
    ("class_skills", "Навыки класса", "fa5s.users"),
    ("skill_analytics", "Аналитика навыков", "fa5s.chart-bar"),
    ("skills_usage", "Использование навыков", "fa5s.tags"),
    ("skills_coverage", "Проблемные микронавыки", "fa5s.exclamation-triangle"),
    ("group", "Теория"),
    ("theory_analysis", "Анализ использования теории", "fa5s.book-open"),
    ("theory_graph", "График использования теории", "fa5s.book"),
    ("theory_report", "Отчёт по теории", "fa5s.file-alt"),
    ("group", "Прочее"),
    ("time_check", "Проверка времени", "fa5s.clock"),
    ("group", "Учителю"),
    ("parent_meeting", "Сводка к родительскому собранию", "fa5s.chalkboard-teacher"),
    ("weekly_summary", "Сводка класса за неделю", "fa5s.calendar-week"),
    ("missing_students", "Кто выпал", "fa5s.user-slash"),
    ("exam_protocol", "Протокол контрольной", "fa5s.clipboard-check"),
    ("class_compare", "Сравнение классов", "fa5s.balance-scale"),
    ("class_year_compare", "Сравнение классов и лет", "fa5s.history"),
    ("training_effect", "Эффект тренировок", "fa5s.dumbbell"),
    ("before_after", "До / после по заданиям", "fa5s.exchange-alt"),
    ("teacher_report", "Прогресс класса", "fa5s.clipboard-list"),
    ("error_analysis", "Анализ ошибок", "fa5s.exclamation-triangle"),
    ("fatigue_analysis", "Анализ утомляемости", "fa5s.battery-quarter"),
    ("pattern_analysis", "Паттерны решений", "fa5s.project-diagram"),
)


class StatisticsWindow(ShellWindow):
    """Окно статистики с нативной рамкой ОС и общим светлым меню."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Центр статистики", min_size=(1000, 650), parent=parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._closed_emitted = False
        area = available_geometry(self)
        self.resize(min(1400, area.width()), min(900, area.height()))

        self._build_shell()

        self.navigate(DEFAULT_SECTION)

    def _build_shell(self) -> None:
        """Создаёт сайдбар и регистрирует страницы отчётов."""
        logo_path = workspace.logo_path_for(_state.filepath)
        sidebar = Sidebar(
            NAV_ITEMS,
            title="Статистика",
            subtitle="Центр анализа",
            logo_path=logo_path,
            on_exit=self.close,
            on_brand_click=lambda: self.navigate("home"),
            brand_tooltip="На главную",
            searchable=True,
        )
        self.setup_shell(sidebar)

        self.add_page("home", lambda: self._create_page("home"))
        for item in NAV_ITEMS:
            if item[0] != "group":
                self.add_page(item[0], lambda section=item[0]: self._create_page(section))

    def rebuild_ui(self) -> None:
        """Пересобирает содержимое под новую тему, не закрывая окно."""
        section = self.current_key() or DEFAULT_SECTION
        if section.startswith("group:"):
            # Групповые страницы обзора создаются на лету: после пересборки
            # возвращаемся на обзор, откуда их открывают.
            section = "home"
        self.reset_shell()
        self._build_shell()
        self.navigate(section)

    # ------------------------------------------------------------- sections
    def on_sidebar_selected(self, section: str) -> None:
        """Клик в меню обновляет и страницу, и заголовок окна."""
        self.navigate(section)

    def navigate(self, section: str) -> None:
        page = self.select(section)
        if page is None:
            return
        self._bind_class_memory(page)
        if section == "home":
            self.setWindowTitle("Статистика — Обзор")
            return
        title = next(
            (item[1] for item in NAV_ITEMS if item[0] == section), "Статистика"
        )
        self.setWindowTitle(f"Статистика — {title}")

    def _bind_class_memory(self, page: QWidget) -> None:
        """Синхронизирует выбранный класс между отчётами (0 запросов к БД)."""
        from app.stats import scope

        combo = getattr(page, "class_combo", None)
        if combo is None or not hasattr(combo, "currentTextChanged"):
            return
        if not getattr(page, "_class_memory_bound", False):
            setattr(page, "_class_memory_bound", True)
            combo.currentTextChanged.connect(scope.remember_class)
        wanted = scope.remembered_class()
        if wanted and combo.currentText() != wanted:
            idx = combo.findText(wanted)
            if idx >= 0:
                combo.setCurrentIndex(idx)

    def _show_group(self, group) -> None:
        """Открыть раздел обзора со всеми его отчётами."""
        from app.ui_qt.stats.home import StatsGroupPage

        key = f"group:{group.title}"
        if key not in self._factories:
            page = StatsGroupPage(group)
            page.back_requested.connect(lambda: self.navigate("home"))
            page.report_selected.connect(self.navigate)
            self.add_page(key, page)
        if self.select(key) is not None:
            self.setWindowTitle(f"Статистика — {group.title}")

    def _create_page(self, section: str) -> QWidget | None:
        if section == "home":
            from app.ui_qt.stats.home import StatsHomePage

            page = StatsHomePage(NAV_ITEMS)
            page.report_selected.connect(self.navigate)
            page.group_selected.connect(self._show_group)
            return page
        if section == "class_dynamics":
            return ClassDynamicsPage()
        if section == "class_stats":
            from app.ui_qt.stats.class_summary import ClassSummaryPage

            page = ClassSummaryPage()
            page.open_overview.connect(lambda: self.navigate("home"))
            return page
        if section == "task_stats":
            from app.ui_qt.stats.task_summary import TaskSummaryPage

            return TaskSummaryPage()
        if section == "individual":
            from app.ui_qt.stats.student_summary import StudentSummaryPage

            return StudentSummaryPage()
        if section == "student_skills":
            from app.ui_qt.stats.student_skills import StudentSkillsPage

            return StudentSkillsPage()
        if section == "class_skills":
            from app.ui_qt.stats.class_skills import ClassSkillsPage

            return ClassSkillsPage()
        if section == "skill_dynamics":
            from app.ui_qt.stats.skill_dynamics import SkillDynamicsPage

            return SkillDynamicsPage()
        if section == "badges_report":
            from app.ui_qt.stats.badges_report import BadgesReportPage

            return BadgesReportPage()
        if section == "skill_analytics":
            from app.ui_qt.stats.skill_analytics import SkillAnalyticsPage

            return SkillAnalyticsPage()
        if section == "skills_usage":
            from app.ui_qt.stats.skills_usage import SkillsUsagePage

            return SkillsUsagePage()
        if section == "skills_coverage":
            from app.ui_qt.stats.skills_coverage import SkillsCoveragePage

            return SkillsCoveragePage()
        if section == "theory_report":
            from app.ui_qt.stats.theory_report import TheoryReportPage

            return TheoryReportPage()
        if section == "theory_analysis":
            from app.ui_qt.stats.theory import TheoryAnalysisPage

            return TheoryAnalysisPage()
        if section == "theory_graph":
            from app.ui_qt.stats.theory import TheoryGraphPage

            return TheoryGraphPage()
        if section == "time_check":
            from app.ui_qt.stats.time_check import TimeCheckPage

            return TimeCheckPage()
        if section == "teacher_report":
            from app.ui_qt.stats.teacher_report import ClassProgressPage

            return ClassProgressPage()
        if section == "exam_protocol":
            from app.ui_qt.stats.exam_protocol import ExamProtocolPage

            return ExamProtocolPage()
        if section == "missing_students":
            from app.ui_qt.stats.missing_students import MissingStudentsPage

            return MissingStudentsPage()
        if section == "parent_meeting":
            from app.ui_qt.stats.parent_meeting import ParentMeetingPage

            return ParentMeetingPage()
        if section == "weekly_summary":
            from app.ui_qt.stats.weekly_summary import WeeklySummaryPage

            return WeeklySummaryPage()
        if section == "class_compare":
            from app.ui_qt.stats.class_compare import ClassComparePage

            return ClassComparePage()
        if section == "class_year_compare":
            from app.ui_qt.stats.class_year_compare import ClassYearComparePage

            return ClassYearComparePage()
        if section == "training_effect":
            from app.ui_qt.stats.training_effect import TrainingEffectPage

            return TrainingEffectPage()
        if section == "before_after":
            from app.ui_qt.stats.before_after import BeforeAfterPage

            return BeforeAfterPage()
        if section == "error_analysis":
            from app.ui_qt.stats.error_analysis import ErrorAnalysisPage

            return ErrorAnalysisPage()
        if section == "fatigue_analysis":
            from app.ui_qt.stats.fatigue_analysis import FatigueAnalysisPage

            return FatigueAnalysisPage()
        if section == "pattern_analysis":
            from app.ui_qt.stats.pattern_analysis import PatternAnalysisPage

            return PatternAnalysisPage()
        return None

    # --------------------------------------------------------------- window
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
