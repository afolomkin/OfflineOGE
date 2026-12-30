"""Qt-окно «Панель администратора».

Оболочка общая с остальным приложением: нативная рамка ОС, светлый
сайдбар с прокруткой, стек страниц. «Редактор заданий» и «Редактор
навыков» открываются сразу отдельными окнами при выборе пункта меню.
"""

from __future__ import annotations

import importlib
import traceback

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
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
from app.ui_qt.design.widgets import make_button, remove_window_close_button
from app.ui_qt.theme import Theme


DEFAULT_SECTION = "records"

# Группы и пункты меню Qt-админки.
NAV_ITEMS = (
    ("group", "Данные"),
    ("records", "Записи", "fa5s.table"),
    ("deferred", "Отложенные", "fa5s.hourglass-half"),
    ("students", "Пользователи", "fa5s.users"),
    ("drafts", "Черновики решений", "fa5s.edit"),
    ("group", "Навыки"),
    ("priority_skills", "Приоритеты навыков", "fa5s.sort-amount-down"),
    ("skill_transfer", "Перенос навыков", "fa5s.project-diagram"),
    ("skill_labeler", "Редактор навыков", "fa5s.edit"),
    ("answers_editor", "Редактор заданий", "fa5s.book"),
    ("group", "Обслуживание"),
    ("presence", "Кто онлайн", "fa5s.desktop"),
    ("queue", "Очередь сдачи", "fa5s.paper-plane"),
    ("health", "Здоровье базы", "fa5s.database"),
    ("logs", "Журнал действий", "fa5s.history"),
    ("group", "Прочее"),
    ("messages", "Переписка", "fa5s.envelope"),
    ("level_recalc", "Корректировка уровней", "fa5s.sliders-h"),
    ("level_reset", "Сброс к эталону", "fa5s.undo"),
    ("help", "Справка", "fa5s.question-circle"),
    ("settings", "Настройка", "fa5s.cog"),
)

# Пункты, открывающие отдельные Qt-окна (уже перенесены раньше).
WINDOW_SECTIONS = {
    "skill_labeler": ("Редактор навыков", "app.ui_qt.editors.skills_editor", "SkillsEditorQt"),
    "answers_editor": ("Редактор заданий", "app.ui_qt.editors.tasks_editor", "TasksEditorQt"),
}

# Перенесённые страницы: раздел → (модуль, класс). Здесь остаются только
# разделы, которые меняют данные; статистика живёт в «Центре статистики».
PAGE_MODULES = {
    "records": ("app.ui_qt.admin.records", "RecordsPage"),
    "deferred": ("app.ui_qt.admin.deferred", "DeferredPage"),
    "students": ("app.ui_qt.admin.students", "StudentsPage"),
    "drafts": ("app.ui_qt.admin.drafts", "DraftsPage"),
    "priority_skills": ("app.ui_qt.admin.priority", "PriorityPage"),
    "skill_transfer": ("app.ui_qt.admin.skill_transfer", "SkillTransferPage"),
    "presence": ("app.ui_qt.admin.presence", "PresencePage"),
    "queue": ("app.ui_qt.admin.queue", "QueuePage"),
    "health": ("app.ui_qt.admin.health", "HealthPage"),
    "logs": ("app.ui_qt.admin.logs", "LogsPage"),
    "messages": ("app.ui_qt.admin.messages", "MessagesPage"),
    "level_recalc": ("app.ui_qt.admin.level_recalc", "LevelRecalcPage"),
    "level_reset": ("app.ui_qt.admin.level_reset", "LevelResetPage"),
    "help": ("app.ui_qt.admin.help_page", "HelpPage"),
    "settings": ("app.ui_qt.admin.settings_page", "SettingsPage"),
}

# Явные импорты для PyInstaller: вызовы importlib.import_module() со
# строковыми именами статический анализатор не видит, поэтому в exe эти
# модули не попадали и каждый раздел открывался заглушкой. Список должен
# совпадать с PAGE_MODULES и WINDOW_SECTIONS.
#
# Импорты нарочно спрятаны в функцию: на уровне модуля они выполнялись
# при первом открытии админки, и окно ввода пароля ждало загрузку всех
# страниц (openpyxl, qtawesome, полтора десятка модулей) — на медленном
# диске это несколько секунд. PyInstaller видит импорты и внутри функции,
# поэтому в сборку страницы по-прежнему попадают.
def _preload_pages_for_build() -> None:
    """Статические импорты страниц админки (нужны только упаковщику)."""
    import app.ui_qt.editors.tasks_editor  # noqa: F401
    import app.ui_qt.editors.skills_editor  # noqa: F401
    import app.ui_qt.admin.deferred  # noqa: F401
    import app.ui_qt.admin.drafts  # noqa: F401
    import app.ui_qt.admin.health  # noqa: F401
    import app.ui_qt.admin.help_page  # noqa: F401
    import app.ui_qt.admin.lan_monitor_view  # noqa: F401
    import app.ui_qt.admin.level_recalc  # noqa: F401
    import app.ui_qt.admin.level_reset  # noqa: F401
    import app.ui_qt.admin.logs  # noqa: F401
    import app.ui_qt.admin.messages  # noqa: F401
    import app.ui_qt.admin.priority  # noqa: F401
    import app.ui_qt.admin.presence  # noqa: F401
    import app.ui_qt.admin.queue  # noqa: F401
    import app.ui_qt.admin.remote_view  # noqa: F401
    import app.ui_qt.admin.records  # noqa: F401
    import app.ui_qt.admin.settings_page  # noqa: F401
    import app.ui_qt.admin.skill_transfer  # noqa: F401
    import app.ui_qt.admin.students  # noqa: F401


def _try_import_page(section: str) -> QWidget | None:
    """Импортирует страницу раздела, если она уже перенесена."""
    entry = PAGE_MODULES.get(section)
    if entry is None:
        return None
    module, class_name = entry
    try:
        cls = getattr(importlib.import_module(module), class_name)
    except ModuleNotFoundError as exc:
        # Либо страница ещё не перенесена, либо сборка не положила модуль
        # в exe — причину печатаем, иначе не отличить одно от другого.
        print(f"[admin] раздел «{section}»: модуль {module} не найден ({exc})")
        return None
    except Exception as exc:
        traceback.print_exc()
        return StubPage(
            "Ошибка раздела",
            f"Не удалось открыть «{section}»: {exc}",
            "fa5s.triangle-exclamation",
            Theme.DANGER,
        )
    return cls()


class PasswordDialog(QDialog):
    """Пароль администратора (из settings.admin_password), как в Тк-админке."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        window_title: str = "Панель администратора",
        header_text: str = "🔐  Панель администратора",
        hint_text: str = "Введите пароль для доступа:",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(window_title)
        remove_window_close_button(self)
        self.setModal(True)
        self.setFixedSize(400, 214)
        self.setStyleSheet(f"QDialog {{ background-color: {Theme.BG_PANEL}; }}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 16)
        layout.setSpacing(0)

        header = QLabel(header_text)
        header.setAlignment(Qt.AlignCenter)
        header.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(header)

        hint = QLabel(hint_text)
        hint.setWordWrap(True)
        hint.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
        )
        layout.addSpacing(10)
        layout.addWidget(hint)

        # Пароль читается один раз при открытии окна: на занятой базе это
        # короткая попытка (доли секунды), а не заморозка на каждое нажатие
        # «Войти». Если база недоступна, используется локальная копия.
        self._expected = ""
        try:
            self._expected = settings_repo.get_admin_password(_state.filepath or "")
        except Exception:  # noqa: BLE001 — без базы вход в админку нужнее
            self._expected = settings_repo.DEFAULT_ADMIN_PASSWORD
        if getattr(_state, "db_busy", False):
            note = QLabel(
                "База занята: пароль проверяется по локальной копии. "
                "Диагностика доступна в разделе «Здоровье базы»."
            )
            note.setWordWrap(True)
            note.setStyleSheet(
                f"font-size: 11px; color: {Theme.WARNING};"
                "background: transparent;"
            )
            layout.addSpacing(4)
            layout.addWidget(note)
            self.setFixedSize(400, 278)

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
        expected = self._expected or settings_repo.DEFAULT_ADMIN_PASSWORD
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
        import qtawesome as qta  # noqa: PLC0415 — нужен только заглушке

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


class AdminWindow(ShellWindow):
    """Окно администратора на общей оболочке с нативной рамкой."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            "Панель администратора",
            min_size=(1180, 680),
            parent=parent,
            fullscreen=True,
        )
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._closed_emitted = False
        # На занятой базе сразу открываем диагностику: «Записи» всё равно
        # не прочитаются, а учителю нужно увидеть, кто держит базу.
        initial_section = (
            "health" if getattr(_state, "db_busy", False) else DEFAULT_SECTION
        )
        self._last_section = initial_section
        self._editor_windows: dict[str, QWidget] = {}

        self._build_shell()

        self.navigate(initial_section)

    def _build_shell(self) -> None:
        """Создаёт сайдбар и регистрирует страницы разделов."""
        from app.core import workspace  # noqa: PLC0415 — только для логотипа

        logo_path = workspace.logo_path_for(_state.filepath)
        sidebar = Sidebar(
            NAV_ITEMS,
            title="Администратор",
            subtitle="Управление данными",
            logo_path=logo_path,
            on_exit=self.close,
            width=260,
            searchable=True,
        )
        self.setup_shell(sidebar)

        for item in NAV_ITEMS:
            if item[0] != "group":
                self.add_page(
                    item[0], lambda section=item[0]: self._create_page(section)
                )

    def rebuild_ui(self) -> None:
        """Пересобирает содержимое под новую тему, не закрывая окно.

        Закрывать админку при смене темы нельзя: окно может быть родителем
        модального диалога настроек, и закрытие из-под него роняет программу.
        Поэтому страницы и сайдбар пересоздаются на месте, а раздел
        остаётся тем же.
        """
        section = self._last_section
        self.reset_shell()
        self._build_shell()
        self.navigate(section)

    # ------------------------------------------------------------- sections
    def on_sidebar_selected(self, section: str) -> None:
        """Клик в меню проходит через navigate: редакторы — отдельные окна."""
        self.navigate(section)

    def navigate(self, section: str) -> None:
        if section in WINDOW_SECTIONS:
            # Редакторы живут отдельными окнами: открываем сразу, раздел
            # в стеке не создаём, а подсветку меню возвращаем на прежний.
            self._open_window_section(section)
            self.sidebar.set_current(self._last_section)
            return
        # Первое открытие раздела импортирует его модули (на сетевой папке
        # это заметно). Курсор ожидания показывает, что клик принят.
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            page = self.select(section)
        finally:
            QApplication.restoreOverrideCursor()
        if page is None:
            return
        self._last_section = section
        title = next(
            (item[1] for item in NAV_ITEMS if item[0] == section), "Администратор"
        )
        self.setWindowTitle(f"Администратор — {title}")

    def _open_window_section(self, section: str) -> None:
        name, module, class_name = WINDOW_SECTIONS[section]
        window = self._editor_windows.get(section)
        if window is not None:
            try:
                window.showMaximized()
                window.raise_()
                window.activateWindow()
                return
            except RuntimeError:
                self._editor_windows.pop(section, None)
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                cls = getattr(importlib.import_module(module), class_name)
                window = cls()
            finally:
                QApplication.restoreOverrideCursor()
            window.setAttribute(Qt.WA_DeleteOnClose, True)
            window.destroyed.connect(
                lambda *_args, key=section: self._editor_windows.pop(key, None)
            )
            self._editor_windows[section] = window
            window.showMaximized()
            window.raise_()
            window.activateWindow()
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось открыть «{name}»:\n{exc}"
            )

    def _create_page(self, section: str) -> QWidget:
        page = _try_import_page(section)
        if page is not None:
            return page
        module = PAGE_MODULES.get(section, ("", ""))[0] or section
        return StubPage(
            "Раздел недоступен",
            f"Не удалось загрузить раздел «{section}»: модуль {module} "
            "отсутствует. Проверьте установку программы — возможно, сборка "
            "не включила файлы программы или они повреждены. Подробности "
            "ошибки печатаются в консоли запуска.",
            "fa5s.file-circle-exclamation",
            Theme.TEXT_MUTED,
        )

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
    # Страницы разделов грузятся лениво, при первом открытии пункта меню:
    # так окно админки появляется сразу, а не после импорта всех модулей.
    return AdminWindow(parent)


__all__ = ["AdminWindow", "PasswordDialog", "open_admin_window"]
