"""Qt-окно «Панель администратора».

Оболочка общая с остальным приложением: нативная рамка ОС, светлый
сайдбар с прокруткой, стек страниц. Неперенесённые разделы показывают
заглушку, «Редактор заданий» и «Редактор навыков» открывают уже готовые
Qt-окна.
"""

from __future__ import annotations

import os

import qtawesome as qta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import settings_repo
from app.ui_qt.design.shell import ShellWindow, Sidebar
from app.ui_qt.design.widgets import make_button
from app.ui_qt.theme import Theme


DEFAULT_SECTION = "records"

# Группы и пункты меню повторяют сайдбар Тк-админки (app/admin/panel.py).
NAV_ITEMS = (
    ("group", "Основные"),
    ("records", "Записи", "fa5s.table"),
    ("students", "Пользователи", "fa5s.users"),
    ("drafts", "Черновики решений", "fa5s.edit"),
    ("group", "Навыки"),
    ("skills", "Навыки ученика", "fa5s.star"),
    ("skills_report", "Отчёт навыков", "fa5s.file-alt"),
    ("problem_skills", "Проблемные навыки", "fa5s.exclamation-triangle"),
    ("priority_skills", "Приоритеты навыков", "fa5s.sort-amount-down"),
    ("group", "Аналитика"),
    ("dynamics", "Динамика", "fa5s.chart-line"),
    ("analytics", "Аналитика навыков", "fa5s.chart-bar"),
    ("theory_report", "Отчёт по теории", "fa5s.book-open"),
    ("group", "Прочее"),
    ("messages", "Переписка", "fa5s.envelope"),
    ("skill_labeler", "Редактор навыков", "fa5s.edit"),
    ("answers_editor", "Задания для тестов", "fa5s.book"),
    ("level_recalc", "Корректировка уровней", "fa5s.sliders-h"),
    ("level_reset", "Сброс к эталону", "fa5s.undo"),
    ("settings", "Настройка", "fa5s.cog"),
)

# Пункты, открывающие отдельные Qt-окна (уже перенесены раньше).
WINDOW_SECTIONS = {
    "skill_labeler": ("Редактор навыков", "app.skills.skills_editor_qt", "SkillsEditorQt"),
    "answers_editor": ("Редактор заданий", "app.editors.tasks_editor_qt", "TasksEditorQt"),
}

# Перенесённые страницы: раздел → (модуль, класс).
PAGE_MODULES = {
    "records": ("app.ui_qt.admin.records", "RecordsPage"),
    "students": ("app.ui_qt.admin.students", "StudentsPage"),
    "drafts": ("app.ui_qt.admin.drafts", "DraftsPage"),
    "skills_report": ("app.ui_qt.admin.skills_usage", "SkillsUsagePage"),
    "problem_skills": ("app.ui_qt.admin.low_coverage", "LowCoveragePage"),
    "priority_skills": ("app.ui_qt.admin.priority", "PriorityPage"),
    "dynamics": ("app.ui_qt.admin.dynamics", "DynamicsPage"),
    "analytics": ("app.ui_qt.admin.analytics", "AnalyticsPage"),
    "theory_report": ("app.ui_qt.admin.theory_report", "TheoryReportPage"),
    "messages": ("app.ui_qt.admin.messages", "MessagesPage"),
    "level_recalc": ("app.ui_qt.admin.level_recalc", "LevelRecalcPage"),
    "level_reset": ("app.ui_qt.admin.level_reset", "LevelResetPage"),
    "settings": ("app.ui_qt.admin.settings_page", "SettingsPage"),
}


def _try_import_page(section: str) -> QWidget | None:
    """Импортирует страницу раздела, если она уже перенесена."""
    import importlib

    entry = PAGE_MODULES.get(section)
    if entry is None:
        return None
    module, class_name = entry
    try:
        cls = getattr(importlib.import_module(module), class_name)
    except ImportError:
        return None
    return cls()


STUB_TEXTS = {
    "skills": (
        "Раздел перенесён в центр статистики",
        "Главное окно → вкладка «Статистика» → «Навыки ученика». "
        "Там же доступна домашняя работа (подбор, почта, PDF).",
    ),
}


class PasswordDialog(QDialog):
    """Пароль администратора (из settings.admin_password), как в Тк-админке."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Панель администратора")
        self.setModal(True)
        self.setFixedSize(400, 214)
        self.setStyleSheet(f"QDialog {{ background-color: {Theme.BG_PANEL}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 16)
        layout.setSpacing(0)

        header = QLabel("🔐  Панель администратора")
        header.setAlignment(Qt.AlignCenter)
        header.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(header)

        hint = QLabel("Введите пароль для доступа:")
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
        )
        layout.addSpacing(10)
        layout.addWidget(hint)

        self.password_entry = QLineEdit()
        self.password_entry.setEchoMode(QLineEdit.Password)
        self.password_entry.setFixedHeight(Theme.CONTROL_HEIGHT_LG)
        self.password_entry.returnPressed.connect(self._check)
        layout.addSpacing(6)
        layout.addWidget(self.password_entry)
        layout.addSpacing(14)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        cancel_btn = make_button("Отмена", "secondary", height=36)
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        enter_btn = make_button("Войти", "primary", icon="fa5s.sign-in-alt", height=36)
        enter_btn.clicked.connect(self._check)
        buttons.addWidget(enter_btn)
        layout.addLayout(buttons)

        self.password_entry.setFocus()

    def _check(self) -> None:
        expected = settings_repo.get_admin_password(_state.filepath or "")
        if self.password_entry.text().strip() == expected:
            self.accept()
        else:
            QMessageBox.critical(self, "Ошибка", "Неверный пароль")
            self.password_entry.clear()
            self.password_entry.setFocus()


class StubPage(QWidget):
    """Заглушка раздела: заголовок + пояснение."""

    def __init__(
        self,
        title: str,
        text: str,
        icon: str = "fa5s.info-circle",
        color: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        color = color or Theme.TEXT_TERTIARY
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 24, 24, 24)

        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignCenter)
        try:
            icon_label.setPixmap(qta.icon(icon, color=color).pixmap(44, 44))
        except Exception:
            icon_label.setText("ℹ")

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )

        text_label = QLabel(text)
        text_label.setAlignment(Qt.AlignCenter)
        text_label.setWordWrap(True)
        text_label.setMaximumWidth(560)
        text_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
        )

        layout.addWidget(icon_label)
        layout.addWidget(title_label)
        layout.addWidget(text_label)


class EditorLauncherPage(StubPage):
    """Страница-запускатель уже готового Qt-окна (редакторы заданий/навыков)."""

    def __init__(
        self,
        title: str,
        description: str,
        module: str,
        class_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(title, description, "fa5s.edit", Theme.PRIMARY, parent)
        self._module = module
        self._class_name = class_name
        self._editor_window = None

        button = make_button(
            "Открыть редактор", "primary", icon="fa5s.external-link-alt"
        )
        button.clicked.connect(self._open_editor)
        self.layout().addSpacing(6)
        self.layout().addWidget(button, 0, Qt.AlignCenter)

    def _open_editor(self) -> None:
        import importlib

        window = self._editor_window
        if window is not None:
            try:
                window.showMaximized()
                window.raise_()
                window.activateWindow()
                return
            except RuntimeError:
                self._editor_window = None
        try:
            cls = getattr(importlib.import_module(self._module), self._class_name)
            window = cls()
            window.setAttribute(Qt.WA_DeleteOnClose, True)
            window.destroyed.connect(self._on_editor_destroyed)
            self._editor_window = window
            window.showMaximized()
            window.raise_()
            window.activateWindow()
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось открыть редактор:\n{exc}"
            )

    def _on_editor_destroyed(self, *_args) -> None:
        self._editor_window = None


class AdminWindow(ShellWindow):
    """Окно администратора на общей оболочке с нативной рамкой."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Панель администратора", min_size=(1180, 680), parent=parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._closed_emitted = False

        logo_path = (
            os.path.join(_state.filepath, "logo.png") if _state.filepath else ""
        )
        sidebar = Sidebar(
            NAV_ITEMS,
            title="Администратор",
            subtitle="Управление данными",
            logo_path=logo_path,
            on_exit=self.close,
            width=260,
        )
        self.setup_shell(sidebar)

        for item in NAV_ITEMS:
            if item[0] != "group":
                self.add_page(
                    item[0], lambda section=item[0]: self._create_page(section)
                )

        self.navigate(DEFAULT_SECTION)

    # ------------------------------------------------------------- sections
    def navigate(self, section: str) -> None:
        page = self.select(section)
        if page is None:
            return
        title = next(
            (item[1] for item in NAV_ITEMS if item[0] == section), "Администратор"
        )
        self.setWindowTitle(f"Администратор — {title}")

    def _create_page(self, section: str) -> QWidget:
        if section in WINDOW_SECTIONS:
            name, module, class_name = WINDOW_SECTIONS[section]
            return EditorLauncherPage(
                name,
                "Редактор уже работает на Qt — открывается отдельным окном "
                "(как и раньше, из этого раздела).",
                module,
                class_name,
            )
        if section in STUB_TEXTS:
            title, text = STUB_TEXTS[section]
            return StubPage(title, text, "fa5s.star", Theme.WARNING)
        page = _try_import_page(section)
        if page is None:
            page = StubPage(
                "Раздел переносится",
                "Старая (Tk) версия остаётся доступной: env "
                "OGE_TK_ADMIN=1, вкладка «Администратор» главного окна.",
                "fa5s.hourglass-half",
                Theme.TEXT_MUTED,
            )
        return page

    # --------------------------------------------------------------- window
    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit()
        super().closeEvent(event)


def open_admin_window(parent: QWidget | None = None) -> AdminWindow | None:
    """Показывает пароль-диалог и возвращает окно или None при отмене."""
    dialog = PasswordDialog(parent)
    if dialog.exec() != QDialog.Accepted:
        return None
    return AdminWindow(parent)


__all__ = ["AdminWindow", "PasswordDialog", "open_admin_window"]
