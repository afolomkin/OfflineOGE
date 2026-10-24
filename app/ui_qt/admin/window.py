"""Qt-окно «Панель администратора».

Каркас перенесён с Tk-админки (`app/admin/panel.py`): слева меню разделов,
справа страницы. Разделы переносятся по одному; неперенесённые пока
показывают заглушку, «Редактор заданий» и «Редактор навыков» открывают
уже готовые Qt-окна.
"""

from __future__ import annotations

import qtawesome as qta

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import settings_repo
from app.ui_qt.common import TitleBar, btn_style, set_icon
from app.ui_qt.stats.common import SCROLLBAR_STYLE
from app.ui_qt.theme import Theme


DEFAULT_SECTION = "records"

# Группы и пункты меню повторяют сайдбар Тк-админки (app/admin/panel.py).
# kind: "page" — страница в стеке; "window" — пункт открывает отдельное
# Qt-окно; "stub" — заглушка (переносится / перенесено в статистику).
NAV_ITEMS = (
    ("group", "Основные"),
    ("records", "Записи", "fa5s.table", "#2563EB"),
    ("students", "Пользователи", "fa5s.users", "#0EA5E9"),
    ("drafts", "Черновики решений", "fa5s.edit", "#8B5CF6"),
    ("group", "Навыки"),
    ("skills", "Навыки ученика", "fa5s.star", "#F59E0B"),
    ("skills_report", "Отчёт навыков", "fa5s.file-alt", "#10B981"),
    ("problem_skills", "Проблемные навыки", "fa5s.exclamation-triangle", "#F97316"),
    ("priority_skills", "Приоритеты навыков", "fa5s.sort-amount-down", "#F59E0B"),
    ("group", "Аналитика"),
    ("dynamics", "Динамика", "fa5s.chart-line", "#0EA5E9"),
    ("analytics", "Аналитика навыков", "fa5s.chart-bar", "#2563EB"),
    ("theory_report", "Отчёт по теории", "fa5s.book-open", "#8B5CF6"),
    ("group", "Прочее"),
    ("messages", "Переписка", "fa5s.envelope", "#06B6D4"),
    ("skill_labeler", "Редактор навыков", "fa5s.edit", "#8B5CF6"),
    ("answers_editor", "Задания для тестов", "fa5s.book", "#0EA5E9"),
    ("level_recalc", "Корректировка уровней", "fa5s.sliders-h", "#2563EB"),
    ("level_reset", "Сброс к эталону", "fa5s.undo", "#64748B"),
    ("settings", "Настройка", "fa5s.cog", "#64748B"),
)

# Пункты, открывающие отдельные Qt-окна (уже перенесены раньше).
WINDOW_SECTIONS = {
    "skill_labeler": ("Редактор навыков", "app.skills.skills_editor_qt", "SkillsEditorQt"),
    "answers_editor": ("Редактор заданий", "app.editors.tasks_editor_qt", "TasksEditorQt"),
}

# Перенесённые страницы: раздел → (модуль, класс). Раздел появляется в
# меню, как только его страница добавлена в этот словарь и файл создан.
PAGE_MODULES = {
    "records": ("app.ui_qt.admin.records", "RecordsPage"),
    "students": ("app.ui_qt.admin.students", "StudentsPage"),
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
        self.setFixedSize(380, 200)
        self.setStyleSheet(f"QDialog {{ background-color: {Theme.BG_PANEL}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 14)

        header = QLabel("🔐  Панель администратора")
        header.setAlignment(Qt.AlignCenter)
        header.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(header)

        hint = QLabel("Введите пароль для доступа:")
        hint.setStyleSheet(f"font-size: 10px; color: {Theme.TEXT_SECONDARY};")
        layout.addSpacing(8)
        layout.addWidget(hint)

        self.password_entry = QLineEdit()
        self.password_entry.setEchoMode(QLineEdit.Password)
        self.password_entry.setStyleSheet(
            f"""
            QLineEdit {{
                font-size: 12px; padding: 7px 10px;
                border: 1px solid {Theme.BORDER}; border-radius: 8px;
                background-color: {Theme.BG_BASE}; color: {Theme.TEXT_PRIMARY};
            }}
            QLineEdit:focus {{ border-color: {Theme.PRIMARY}; }}
            """
        )
        self.password_entry.returnPressed.connect(self._check)
        layout.addWidget(self.password_entry)
        layout.addSpacing(10)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {Theme.BG_CARD}; color: {Theme.TEXT_PRIMARY};
                border: 1px solid {Theme.BORDER}; border-radius: 8px;
                padding: 7px 16px; font-size: 13px;
            }}
            QPushButton:hover {{ background-color: {Theme.BG_CARD}; }}
            """
        )
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        enter_btn = QPushButton("Войти")
        enter_btn.setCursor(Qt.PointingHandCursor)
        enter_btn.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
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

        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignCenter)
        try:
            icon_label.setPixmap(qta.icon(icon, color=color).pixmap(44, 44))
        except Exception:
            icon_label.setText("ℹ")

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setObjectName("StubTitle")
        title_label.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )

        text_label = QLabel(text)
        text_label.setAlignment(Qt.AlignCenter)
        text_label.setWordWrap(True)
        text_label.setMaximumWidth(560)
        text_label.setStyleSheet(f"font-size: 12px; color: {Theme.TEXT_TERTIARY};")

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
        super().__init__(title, description, "fa5s.edit", "#8B5CF6", parent)
        self._module = module
        self._class_name = class_name

        button = QPushButton("Открыть редактор")
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet(btn_style(Theme.PRIMARY, Theme.PRIMARY_HOVER))
        button.clicked.connect(self._open_editor)
        self.layout().addSpacing(6)
        self.layout().addWidget(button, 0, Qt.AlignCenter)

    def _open_editor(self) -> None:
        import importlib

        try:
            cls = getattr(importlib.import_module(self._module), self._class_name)
            window = cls()
            window.showMaximized()
            window.raise_()
            window.activateWindow()
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось открыть редактор:\n{exc}"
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


class AdminWindow(QMainWindow):
    """Отдельное frameless-окно администратора (порт Тк-админки)."""

    closed = Signal()
    # Пункт «Выход» — завершение всего приложения, как в Тк-админке.
    exit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Панель администратора")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setMinimumSize(1100, 700)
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

        title = QLabel("Администратор")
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
        sidebar.setObjectName("admin-sidebar")
        sidebar.setFixedWidth(260)
        sidebar.setStyleSheet(
            f"QFrame#admin-sidebar {{ background-color: {Theme.BG_PANEL};"
            f"border-right: 1px solid {Theme.BORDER}; }}"
            f"QFrame#admin-sidebar QLabel {{ background: transparent; }}"
        )
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 18, 16, 12)
        header_layout.setSpacing(10)

        badge = QLabel("A")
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
        name = QLabel("Администратор")
        name.setStyleSheet(
            f"font-size: 17px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        )
        caption = QLabel("Управление данными")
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

            section, title, icon, color = item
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
        exit_button.clicked.connect(self.exit_requested.emit)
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
            (item[1] for item in NAV_ITEMS if item[0] == section), "Администратор"
        )
        self.section_label.setText(title)

    def _ensure_page(self, section: str) -> QWidget | None:
        page = self._pages.get(section)
        if page is not None:
            return page

        if section in WINDOW_SECTIONS:
            name, module, class_name = WINDOW_SECTIONS[section]
            page = EditorLauncherPage(
                name,
                "Редактор уже работает на Qt — открывается отдельным окном "
                "(как и раньше, из этого раздела).",
                module,
                class_name,
            )
        elif section in STUB_TEXTS:
            title, text = STUB_TEXTS[section]
            page = StubPage(title, text, "fa5s.star", "#F59E0B")
        else:
            page = _try_import_page(section)
            if page is None:
                page = StubPage(
                    "Раздел переносится",
                    "Старая (Tk) версия остаётся доступной: env "
                    "OGE_TK_ADMIN=1, вкладка «Администратор» главного окна.",
                    "fa5s.hourglass-half",
                    "#94A3B8",
                )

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
            self.closed.emit()
        super().closeEvent(event)


def open_admin_window(parent: QWidget | None = None) -> AdminWindow | None:
    """Показывает пароль-диалог и возвращает окно или None при отмене."""
    dialog = PasswordDialog(parent)
    if dialog.exec() != QDialog.Accepted:
        return None
    return AdminWindow(parent)


__all__ = ["AdminWindow", "PasswordDialog", "open_admin_window"]
