"""Раздел «Настройка» Qt-админки.

Порт Tk-настроек из `app/admin/panel.py` (_open_settings): разделы
Организация, Данные и импорт, Теория, Интернет, Год и школа (уч. год,
школа, период дат, импорт учеников), Предмет, Оценки (шкала перевода),
Пароль администратора. Сохранение — одна кнопка на все разделы, как в Тк.
"""

from __future__ import annotations

import datetime
import os

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import (
    computer_names,
    db_guard,
    db_write,
    presence,
    ref_cache,
    settings_repo,
    theme_state,
)
from app.core.action_log import log_action
from app.core.app_paths import (
    has_database,
    normalize_folder,
    read_set_txt,
    same_path,
    school_data_folder,
    validate_data_folder,
    write_set_txt,
)
from app.core.subject_profile import (
    current_profile,
    default_grade_thresholds,
    load_subject_profile,
    save_subject_profile,
)
from app.core.task_storage import TaskStorage, detect_layout
from app.ui_qt import effects as ui_effects
from app.ui_qt import new_year as ui_new_year
from app.ui_qt.db_write_progress import run_db_write
from app.ui_qt.design.shell import NavItem
from app.ui_qt.design.widgets import (
    Card,
    PageHeader,
    apply_table_style,
    make_button,
    page_background,
)
from app.ui_qt.theme import Theme


def caption_qss() -> str:
    """Стиль подписи под полем — цвета берутся под текущую тему."""
    return (
        f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_TERTIARY};"
        "background: transparent;"
    )


def note_qss() -> str:
    """Стиль пояснения — цвета берутся под текущую тему."""
    return (
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
        "background: transparent;"
    )


def _section(title: str) -> tuple[Card, QVBoxLayout]:
    card = Card(margins=(24, 20, 24, 20), spacing=8)
    header = QLabel(title)
    header.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
        f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
    )
    card.body.addWidget(header)
    return card, card.body


def _tab_page(title: str) -> tuple[QWidget, QVBoxLayout]:
    """Содержимое вкладки: прозрачный фон, заголовок и отступы.

    Вкладки уже стоят в рамке ``QTabWidget``, поэтому карточку вокруг не
    делаем — иначе получился бы «карточка в карточке».
    """
    page = QWidget()
    page.setStyleSheet("background: transparent;")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(8)
    header = QLabel(title)
    header.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
        f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
    )
    layout.addWidget(header)
    return page, layout


def _info_box(text: str, bg: str | None = None, border: str | None = None,
              color: str | None = None) -> QFrame:
    # Цвета по умолчанию — на момент вызова: в сигнатуре они запомнили бы
    # светлую тему ещё при импорте модуля.
    bg = bg or Theme.PRIMARY_LIGHT
    border = border or Theme.PRIMARY
    color = color or Theme.TEXT_SECONDARY
    frame = QFrame()
    frame.setStyleSheet(
        f"QFrame {{ background-color: {bg}; border: 1px solid {border};"
        f" border-radius: {Theme.RADIUS_SM}px; }}"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 10, 16, 10)
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {color}; border: none;"
        "background: transparent;"
    )
    layout.addWidget(label)
    return frame


class SettingsPage(QWidget):
    """Настройки программы: меню подразделов слева, содержимое справа."""

    SECTIONS = (
        ("org", "Организация", "fa5s.building"),
        ("theme", "Оформление", "fa5s.palette"),
        ("path", "Данные и импорт", "fa5s.folder-open"),
        ("theory", "Теория", "fa5s.book"),
        ("internet", "Интернет", "fa5s.globe"),
        ("year", "Год и школа", "fa5s.graduation-cap"),
        ("subject", "Предмет", "fa5s.book-open"),
        ("grades", "Оценки", "fa5s.star"),
        ("password", "Пароль", "fa5s.lock"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self.filepath = _state.filepath
        self._pending_data_path: str | None = None
        #: База, созданная или подключённая в этом окне: в неё пишут
        #: «Импорт пользователей» и «+ Ученик», даже если текущая установка
        #: продолжает смотреть в старую папку.
        self._import_target: str | None = None
        self._build_ui()
        self._select("org")

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        header = PageHeader(
            "Настройки программы", "Параметры, оценивание и данные", "fa5s.cog"
        )
        save_btn = make_button(
            "Сохранить", "primary", icon="fa5s.save", height=34
        )
        save_btn.clicked.connect(self._save)
        header.layout().addWidget(save_btn)
        root.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(12)

        menu = Card(margins=(8, 12, 8, 12), spacing=2)
        menu.setFixedWidth(220)
        cap = QLabel("РАЗДЕЛЫ")
        cap.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            f"color: {Theme.TEXT_MUTED}; padding: 0 10px 6px 10px;"
            "background: transparent;"
        )
        menu.body.addWidget(cap)
        self._buttons = {}
        self._button_group = QButtonGroup(self)
        for key, title, icon in self.SECTIONS:
            button = NavItem(title, icon, height=38)
            button.clicked.connect(lambda checked=False, k=key: self._select(k))
            self._button_group.addButton(button)
            self._buttons[key] = button
            menu.body.addWidget(button)
        menu.body.addStretch()
        note = QLabel("Изменения применяются\nпосле сохранения")
        note.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_MUTED};"
            "padding: 8px 10px; background: transparent;"
        )
        menu.body.addWidget(note)
        body.addWidget(menu)

        self.stack = QStackedWidget()
        # Страницы настроек строятся при первом открытии раздела: обычно
        # меняют один-два параметра, а не все восемь сразу.
        self._page_builders = {
            "org": self._build_org_page,
            "theme": self._build_theme_page,
            "path": self._build_path_page,
            "theory": self._build_theory_page,
            "internet": self._build_internet_page,
            "year": self._build_year_page,
            "subject": self._build_subject_page,
            "grades": self._build_grades_page,
            "password": self._build_password_page,
        }
        self._page_index = {
            key: index for index, (key, _t, _icon) in enumerate(self.SECTIONS)
        }
        self._pages: dict[str, QWidget] = {}
        self._placeholders: dict[str, QWidget] = {}
        for key, _title, _icon in self.SECTIONS:
            placeholder = QWidget()
            self._placeholders[key] = placeholder
            self.stack.addWidget(placeholder)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

    def _ensure_page(self, key: str) -> None:
        if key in self._pages:
            return
        page = self._page_builders[key]()
        self._pages[key] = page
        placeholder = self._placeholders.pop(key, None)
        if placeholder is not None:
            index = self.stack.indexOf(placeholder)
            self.stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self.stack.insertWidget(index, page)
        else:
            self.stack.addWidget(page)

    def _ensure_all_pages(self) -> None:
        for key, _title, _icon in self.SECTIONS:
            self._ensure_page(key)

    # ---------------------------------------------------------- страницы
    def _page_scroll(self, inner: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.setWidget(inner)
        return scroll

    def _build_org_page(self) -> QWidget:
        page, layout = _section("Организация")
        caption = QLabel("Введите название вашей организации:")
        caption.setStyleSheet(caption_qss())
        layout.addWidget(caption)
        self.org_entry = QLineEdit()
        self.org_entry.setMaximumWidth(480)
        self.org_entry.setText(self._load_setting("organization_name", ""))
        layout.addWidget(self.org_entry)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_theme_page(self) -> QWidget:
        """«Оформление» из трёх вкладок: темы, эффекты и Новый год."""
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.addTab(self._page_scroll(self._build_theme_tab()), "Темы")
        tabs.addTab(self._page_scroll(self._build_effects_tab()), "Эффекты")
        tabs.addTab(self._page_scroll(self._build_newyear_tab()), "Новогоднее")
        self.theme_tabs = tabs
        return tabs

    def _build_theme_tab(self) -> QWidget:
        page, layout = _tab_page("Тема оформления")

        caption = QLabel("Тема оформления программы:")
        caption.setStyleSheet(caption_qss())
        layout.addWidget(caption)

        layout.addWidget(_info_box(
            "Тема хранится отдельно на каждом компьютере: переключение на "
            "главной странице больше не меняет оформление у всех в сети. "
            "Администратор может назначить тему только этому компьютеру, "
            "выбранному компьютеру или сразу всем, а также запретить "
            "пользователям её менять."
        ))

        state = (
            theme_state.effective(self.filepath)
            if self.filepath
            else theme_state.EffectiveTheme()
        )
        self.theme_status = QLabel()
        self.theme_status.setWordWrap(True)
        self.theme_status.setMaximumWidth(720)
        layout.addWidget(self.theme_status)

        self.theme_group = QButtonGroup(self)
        self.theme_light = QRadioButton("Светлая")
        self.theme_dark = QRadioButton("Тёмная")
        self.theme_winter = QRadioButton("Зимняя (морозная)")
        self.theme_pink = QRadioButton("Розовая")
        for button in (
            self.theme_light,
            self.theme_dark,
            self.theme_winter,
            self.theme_pink,
        ):
            self.theme_group.addButton(button)
            layout.addWidget(button, 0, Qt.AlignLeft)
        self._set_theme_radio(state.mode)

        target_caption = QLabel("Куда назначить тему:")
        target_caption.setStyleSheet(caption_qss())
        layout.addSpacing(6)
        layout.addWidget(target_caption)
        self.theme_target = QComboBox()
        self.theme_target.setMinimumWidth(360)
        self.theme_target.currentIndexChanged.connect(
            lambda _index: self._on_theme_target_changed()
        )
        layout.addWidget(self.theme_target)

        self.theme_lock = QCheckBox(
            "Запретить пользователям менять тему на выбранном компьютере"
        )
        layout.addWidget(self.theme_lock)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        apply_btn = make_button(
            "Применить", "primary", icon="fa5s.check", height=34
        )
        apply_btn.clicked.connect(self._apply_theme_settings)
        buttons.addWidget(apply_btn)
        clear_btn = make_button(
            "Убрать ограничение", "secondary", icon="fa5s.undo", height=34
        )
        clear_btn.clicked.connect(self._clear_theme_override)
        buttons.addWidget(clear_btn)
        refresh_btn = make_button(
            "Обновить список", "secondary", icon="fa5s.sync-alt", height=34
        )
        refresh_btn.clicked.connect(self._refresh_theme_page)
        buttons.addWidget(refresh_btn)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.theme_table = QTableWidget(0, 4)
        self.theme_table.setHorizontalHeaderLabels(
            ["Компьютер", "Тема", "Запрет", "Назначено"]
        )
        self.theme_table.setMinimumHeight(150)
        self.theme_table.setMaximumHeight(260)
        self.theme_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.theme_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.theme_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.theme_table.cellClicked.connect(self._on_theme_table_clicked)
        apply_table_style(self.theme_table)
        layout.addWidget(self.theme_table)

        note = QLabel(
            "Кнопка «Сохранить» вверху меняет тему только этого компьютера. "
            "Для других компьютеров выберите их в списке и нажмите "
            "«Применить». «Убрать ограничение» удаляет назначение — "
            "компьютер вернётся к своей локальной теме."
        )
        note.setWordWrap(True)
        note.setStyleSheet(note_qss())
        note.setMaximumWidth(620)
        layout.addWidget(note)

        layout.addSpacing(14)
        layout.addStretch()
        return page

    def _build_effects_tab(self) -> QWidget:
        page, layout = _tab_page("Эффект на главной странице")

        effect_caption = QLabel("Эффект на главной странице:")
        effect_caption.setStyleSheet(caption_qss())
        layout.addWidget(effect_caption)

        effect_hint = QLabel(
            "Лёгкая анимация поверх карточек: снег, бабочки, солнышко или "
            "«барби». Настройка общая для всех компьютеров сети. Пункт "
            "«Нет» полностью отключает эффект."
        )
        effect_hint.setWordWrap(True)
        effect_hint.setMaximumWidth(720)
        effect_hint.setStyleSheet(note_qss())
        layout.addWidget(effect_hint)

        self.effect_combo = QComboBox()
        self.effect_combo.setMinimumWidth(360)
        for key, label in ui_effects.EFFECT_LABELS.items():
            self.effect_combo.addItem(label, key)
        layout.addWidget(self.effect_combo)

        layout.addSpacing(10)
        self.snowman_check = QCheckBox("Снеговик на главной странице")
        layout.addWidget(self.snowman_check)

        snowman_hint = QLabel(
            "Снеговик выходит раз в сорок секунд при эффекте «Мелкий снег» и "
            "сгребает сугробы. Если его выключить, снег продолжит идти и "
            "копить сугробы, но снеговик появляться не будет. Настройка "
            "общая для всех компьютеров сети."
        )
        snowman_hint.setWordWrap(True)
        snowman_hint.setMaximumWidth(720)
        snowman_hint.setStyleSheet(note_qss())
        layout.addWidget(snowman_hint)

        effect_buttons = QHBoxLayout()
        effect_buttons.setSpacing(8)
        effect_apply = make_button(
            "Сохранить оформление", "primary", icon="fa5s.check", height=34
        )
        effect_apply.setToolTip(
            "Сохранить эффект главной, снеговика и новогодние украшения"
        )
        effect_apply.clicked.connect(self._apply_effect_setting)
        effect_buttons.addWidget(effect_apply)
        effect_buttons.addStretch()
        layout.addLayout(effect_buttons)

        layout.addStretch()
        return page

    def _build_newyear_tab(self) -> QWidget:
        page, layout = _tab_page("Новогоднее оформление")

        layout.addWidget(_info_box(
            "Все украшения рисуются поверх интерфейса и прозрачны для мыши: "
            "они не мешают нажимать кнопки и печатать. Каждый пункт можно "
            "выключить отдельно — настройка общая для всех компьютеров сети."
        ))

        layout.addSpacing(10)
        self.newyear_check = QCheckBox(
            "Дед Мороз в окне тестирования (новогоднее настроение)"
        )
        layout.addWidget(self.newyear_check)

        newyear_hint = QLabel(
            "По низу окна тестирования ходит, ползёт и ставит лестницу "
            "маленький Дед Мороз. Он не мешает отвечать: слой прозрачен для "
            "мыши. Настройка общая для всех компьютеров сети."
        )
        newyear_hint.setWordWrap(True)
        newyear_hint.setMaximumWidth(720)
        newyear_hint.setStyleSheet(note_qss())
        layout.addWidget(newyear_hint)

        layout.addSpacing(10)
        self.santa_check = QCheckBox(
            "Дед Мороз на углу страницы «Тестирование»"
        )
        layout.addWidget(self.santa_check)

        santa_hint = QLabel(
            "На верхнем правом углу карточки «Данные ученика» сидит Дед Мороз "
            "и свесил ноги. Картинка не мешает выбирать класс и ФИО: слой "
            "прозрачен для мыши. Настройка общая для всех компьютеров сети."
        )
        santa_hint.setWordWrap(True)
        santa_hint.setMaximumWidth(720)
        santa_hint.setStyleSheet(note_qss())
        layout.addWidget(santa_hint)

        layout.addSpacing(10)
        self.garland_check = QCheckBox("Гирлянда по краю главного окна")
        layout.addWidget(self.garland_check)

        garland_hint = QLabel(
            "По верхнему краю окна висит гирлянда из мигающих лампочек. "
            "Она не мешает нажимать кнопки: слой прозрачен для мыши. "
            "Настройка общая для всех компьютеров сети."
        )
        garland_hint.setWordWrap(True)
        garland_hint.setMaximumWidth(720)
        garland_hint.setStyleSheet(note_qss())
        layout.addWidget(garland_hint)

        layout.addSpacing(10)
        self.ny_tree_check = QCheckBox("Ёлка достижений в «Мой прогресс»")
        layout.addWidget(self.ny_tree_check)

        tree_hint = QLabel(
            "В кабинете ученика появляется ёлка: шарики на ветках — полученные "
            "достижения, а звезда на макушке загорается, когда собраны все. "
            "Настройка общая для всех компьютеров сети."
        )
        tree_hint.setWordWrap(True)
        tree_hint.setMaximumWidth(720)
        tree_hint.setStyleSheet(note_qss())
        layout.addWidget(tree_hint)

        layout.addSpacing(10)
        self.ny_result_check = QCheckBox("Праздничный экран результата теста")
        layout.addWidget(self.ny_result_check)

        result_hint = QLabel(
            "После сдачи теста на «5» падает конфетти и рядом с оценкой "
            "появляется Дед Мороз с подарком; на «2» — сочувствующий снеговик. "
            "Настройка общая для всех компьютеров сети."
        )
        result_hint.setWordWrap(True)
        result_hint.setMaximumWidth(720)
        result_hint.setStyleSheet(note_qss())
        layout.addWidget(result_hint)

        layout.addSpacing(10)
        self.ny_cursor_check = QCheckBox("Ёлочный шар у курсора")
        layout.addWidget(self.ny_cursor_check)

        cursor_hint = QLabel(
            "К указателю подвешен ёлочный шар на нитке: при движении он "
            "покачивается. Слой прозрачен для мыши, поэтому не мешает "
            "печатать и нажимать. Настройка общая для всех компьютеров сети."
        )
        cursor_hint.setWordWrap(True)
        cursor_hint.setMaximumWidth(720)
        cursor_hint.setStyleSheet(note_qss())
        layout.addWidget(cursor_hint)

        ny_buttons = QHBoxLayout()
        ny_buttons.setSpacing(8)
        ny_apply = make_button(
            "Сохранить новогоднее оформление",
            "primary",
            icon="fa5s.check",
            height=34,
        )
        ny_apply.clicked.connect(self._apply_effect_setting)
        ny_buttons.addWidget(ny_apply)
        ny_buttons.addStretch()
        layout.addLayout(ny_buttons)

        self._refresh_theme_page()
        layout.addStretch()
        return page

    def _set_theme_radio(self, mode: str) -> None:
        mode = theme_state.normalize_mode(mode)
        {
            "dark": self.theme_dark,
            "pink": self.theme_pink,
            "winter": self.theme_winter,
        }.get(mode, self.theme_light).setChecked(True)

    def _theme_value(self) -> str:
        if getattr(self, "theme_pink", None) is not None and self.theme_pink.isChecked():
            return "pink"
        if (
            getattr(self, "theme_winter", None) is not None
            and self.theme_winter.isChecked()
        ):
            return "winter"
        if getattr(self, "theme_dark", None) is not None and self.theme_dark.isChecked():
            return "dark"
        return "light"

    @staticmethod
    def _theme_target_key(target) -> str:
        value = str(target or "")
        if value == "__local__":
            return theme_state.current_computer()
        return value

    def _theme_display_target(self, target: str) -> str:
        if target == theme_state.ALL_TARGET:
            return "Все компьютеры сети"
        if target and target == theme_state.current_computer():
            return "Этот компьютер"
        names = computer_names.cached_names(self.filepath) if self.filepath else {}
        shown = computer_names.lookup(names, target)
        return shown or target or "—"

    def _fill_theme_targets(self) -> None:
        if not hasattr(self, "theme_target"):
            return
        combo = self.theme_target
        previous = combo.currentData()
        names = computer_names.cached_names(self.filepath) if self.filepath else {}
        current = theme_state.current_computer()
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("Только этот компьютер", "__local__")
            combo.addItem("Все компьютеры сети", theme_state.ALL_TARGET)
            for raw in theme_state.known_computers(self.filepath):
                if raw.casefold() == current.casefold():
                    continue
                shown = computer_names.lookup(names, raw) or raw
                label = shown if shown == raw else f"{shown} ({raw})"
                combo.addItem(label, raw)
            index = combo.findData(previous)
            if index >= 0:
                combo.setCurrentIndex(index)
        finally:
            combo.blockSignals(False)

    def _on_theme_target_changed(self) -> None:
        if not self.filepath or not hasattr(self, "theme_target"):
            return
        target = self._theme_target_key(self.theme_target.currentData())
        if not target:
            return
        override = theme_state.load_override(self.filepath, target)
        if override is not None:
            self._set_theme_radio(override["mode"])
            self.theme_lock.setChecked(bool(override["locked"]))
            return
        self.theme_lock.setChecked(False)
        if target == theme_state.current_computer():
            self._set_theme_radio(theme_state.effective(self.filepath).mode)

    def _fill_theme_table(self) -> None:
        if not hasattr(self, "theme_table"):
            return
        overrides = (
            theme_state.list_overrides(self.filepath) if self.filepath else {}
        )
        table = self.theme_table
        table.setRowCount(0)
        for target in sorted(
            overrides,
            key=lambda key: (key != theme_state.ALL_TARGET, key.casefold()),
        ):
            data = overrides[target]
            row = table.rowCount()
            table.insertRow(row)
            values = (
                self._theme_display_target(target),
                theme_state.mode_label(data["mode"]),
                "Да" if data["locked"] else "Нет",
                str(data["updated_at"] or "").replace("T", " ")[:19],
            )
            for column, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                if column == 0:
                    item.setData(Qt.UserRole, target)
                table.setItem(row, column, item)
        table.resizeColumnsToContents()
        header = table.horizontalHeader()
        for column in range(table.columnCount()):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        if table.columnCount():
            header.setSectionResizeMode(0, QHeaderView.Stretch)

    def _on_theme_table_clicked(self, row: int, _column: int) -> None:
        if not hasattr(self, "theme_target"):
            return
        item = self.theme_table.item(row, 0)
        if item is None:
            return
        target = str(item.data(Qt.UserRole) or "")
        if not target:
            return
        value = (
            "__local__"
            if target == theme_state.current_computer()
            else target
        )
        index = self.theme_target.findData(value)
        if index >= 0:
            self.theme_target.setCurrentIndex(index)

    def _refresh_theme_page(self) -> None:
        if not hasattr(self, "theme_status"):
            return
        self._fill_theme_targets()
        state = (
            theme_state.effective(self.filepath)
            if self.filepath
            else theme_state.EffectiveTheme()
        )
        text = (
            "Сейчас на этом компьютере: "
            f"{theme_state.mode_label(state.mode)}"
        )
        if state.locked:
            text += " — смена запрещена администратором"
        elif state.source == "admin":
            text += " — назначено администратором"
        self.theme_status.setText(text)
        if state.locked:
            self.theme_status.setStyleSheet(
                f"background-color: {Theme.DANGER_LIGHT};"
                f" border: 1px solid {Theme.DANGER};"
                f"border-radius: {Theme.RADIUS_SM}px; padding: 10px;"
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
                f" color: {Theme.TEXT_SECONDARY};"
            )
        else:
            self.theme_status.setStyleSheet(
                f"background-color: {Theme.PRIMARY_LIGHT};"
                f" border: 1px solid {Theme.PRIMARY};"
                f"border-radius: {Theme.RADIUS_SM}px; padding: 10px;"
                f"font-size: {Theme.FONT_SIZE_CAPTION}px;"
                f" color: {Theme.TEXT_SECONDARY};"
            )
        self._fill_theme_table()
        self._on_theme_target_changed()
        if hasattr(self, "effect_combo"):
            current_effect = (
                ui_effects.load_effect(self.filepath)
                if self.filepath
                else ui_effects.DEFAULT_EFFECT
            )
            index = self.effect_combo.findData(current_effect)
            if index >= 0:
                self.effect_combo.setCurrentIndex(index)
        if hasattr(self, "snowman_check"):
            self.snowman_check.setChecked(
                ui_effects.load_snowman(self.filepath)
                if self.filepath
                else ui_effects.DEFAULT_SNOWMAN
            )
        if hasattr(self, "newyear_check"):
            enabled = (
                ui_new_year.load_enabled(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_ENABLED
            )
            self.newyear_check.setChecked(enabled)
        if hasattr(self, "santa_check"):
            enabled = (
                ui_new_year.load_santa(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_SANTA
            )
            self.santa_check.setChecked(enabled)
        for widget_name, loader, default in (
            ("garland_check", ui_new_year.load_garland, ui_new_year.DEFAULT_GARLAND),
            ("ny_tree_check", ui_new_year.load_tree, ui_new_year.DEFAULT_TREE),
            ("ny_result_check", ui_new_year.load_result, ui_new_year.DEFAULT_RESULT),
            ("ny_cursor_check", ui_new_year.load_cursor, ui_new_year.DEFAULT_CURSOR),
        ):
            widget = getattr(self, widget_name, None)
            if widget is None:
                continue
            value = loader(self.filepath) if self.filepath else default
            widget.setChecked(value)

    def _apply_theme_settings(self) -> None:
        if not self.filepath:
            QMessageBox.warning(
                self,
                "Оформление",
                "Папка данных не задана — назначить тему некуда.",
            )
            return
        target = self._theme_target_key(self.theme_target.currentData())
        if not target:
            QMessageBox.warning(
                self,
                "Оформление",
                "Не удалось определить компьютер для назначения темы.",
            )
            return
        mode = self._theme_value()
        locked = self.theme_lock.isChecked()

        def _action() -> str:
            with db_guard.long_operation("сохранение темы"):
                return theme_state.set_override(
                    self.filepath, target, mode, locked
                )

        ok, result = run_db_write(
            self,
            "Сохранение темы…",
            _action,
            base_path=self.filepath,
            title="Оформление",
        )
        if not ok:
            QMessageBox.critical(
                self,
                "Оформление",
                "Не удалось сохранить тему:\n"
                f"{db_write.explain(result, self.filepath)}",
            )
            return

        where = (
            "всем компьютерам сети"
            if target == theme_state.ALL_TARGET
            else "этому компьютеру"
            if target == theme_state.current_computer()
            else f"компьютеру «{self._theme_display_target(target)}»"
        )
        log_action(
            f"Назначена тема {theme_state.mode_label(mode).lower()} {where}"
            + (" (смена запрещена)" if locked else "")
        )
        self._refresh_theme_page()
        self._apply_theme_to_main_window_if_needed(target)
        QMessageBox.information(
            self,
            "Оформление",
            f"Тема «{theme_state.mode_label(mode)}» назначена {where}."
            + (
                "\nПользователи не смогут её изменить."
                if locked
                else ""
            ),
        )

    def _clear_theme_override(self) -> None:
        if not self.filepath:
            QMessageBox.warning(
                self,
                "Оформление",
                "Папка данных не задана — снимать назначение неоткуда.",
            )
            return
        target = self._theme_target_key(self.theme_target.currentData())
        if not target:
            return

        def _action() -> bool:
            with db_guard.long_operation("снятие назначения темы"):
                return theme_state.clear_override(self.filepath, target)

        ok, result = run_db_write(
            self,
            "Снятие назначения темы…",
            _action,
            base_path=self.filepath,
            title="Оформление",
        )
        if not ok:
            QMessageBox.critical(
                self,
                "Оформление",
                "Не удалось снять назначение темы:\n"
                f"{db_write.explain(result, self.filepath)}",
            )
            return
        log_action(
            "Снято назначение темы для "
            + (
                "всех компьютеров сети"
                if target == theme_state.ALL_TARGET
                else "этого компьютера"
                if target == theme_state.current_computer()
                else f"компьютера «{self._theme_display_target(target)}»"
            )
        )
        self._refresh_theme_page()
        self._apply_theme_to_main_window_if_needed(target)
        QMessageBox.information(
            self,
            "Оформление",
            "Назначение снято. Компьютер вернётся к своей локальной теме.",
        )

    def _apply_effect_setting(self) -> None:
        """Сохраняет эффект главной, снеговика и режимы Деда Мороза."""
        if not self.filepath:
            QMessageBox.warning(
                self,
                "Оформление",
                "Папка данных не задана — сохранить оформление некуда.",
            )
            return
        effect = ui_effects.normalize_effect(
            self.effect_combo.currentData()
            if hasattr(self, "effect_combo")
            else None
        )
        newyear = (
            bool(self.newyear_check.isChecked())
            if hasattr(self, "newyear_check")
            else ui_new_year.DEFAULT_ENABLED
        )
        santa = (
            bool(self.santa_check.isChecked())
            if hasattr(self, "santa_check")
            else ui_new_year.DEFAULT_SANTA
        )
        garland = (
            bool(self.garland_check.isChecked())
            if hasattr(self, "garland_check")
            else ui_new_year.DEFAULT_GARLAND
        )
        ny_tree = (
            bool(self.ny_tree_check.isChecked())
            if hasattr(self, "ny_tree_check")
            else ui_new_year.DEFAULT_TREE
        )
        ny_result = (
            bool(self.ny_result_check.isChecked())
            if hasattr(self, "ny_result_check")
            else ui_new_year.DEFAULT_RESULT
        )
        ny_cursor = (
            bool(self.ny_cursor_check.isChecked())
            if hasattr(self, "ny_cursor_check")
            else ui_new_year.DEFAULT_CURSOR
        )
        snowman = (
            bool(self.snowman_check.isChecked())
            if hasattr(self, "snowman_check")
            else ui_effects.DEFAULT_SNOWMAN
        )

        def _action() -> str:
            with db_guard.long_operation("сохранение оформления"):
                ui_effects.save_effect(self.filepath, effect)
                ui_effects.save_snowman(self.filepath, snowman)
                ui_new_year.save_enabled(self.filepath, newyear)
                ui_new_year.save_santa(self.filepath, santa)
                ui_new_year.save_garland(self.filepath, garland)
                ui_new_year.save_tree(self.filepath, ny_tree)
                ui_new_year.save_result(self.filepath, ny_result)
                ui_new_year.save_cursor(self.filepath, ny_cursor)
                return effect

        ok, result = run_db_write(
            self,
            "Сохранение оформления…",
            _action,
            base_path=self.filepath,
            title="Оформление",
        )
        if not ok:
            QMessageBox.critical(
                self,
                "Оформление",
                "Не удалось сохранить оформление:\n"
                f"{db_write.explain(result, self.filepath)}",
            )
            return
        log_action(
            "Оформление: эффект главной — "
            + ui_effects.effect_label(effect).lower()
            + "; снеговик — "
            + ("включён" if snowman else "выключен")
            + "; Дед Мороз в тестировании — "
            + ("включён" if newyear else "выключен")
            + "; Дед Мороз на углу — "
            + ("включён" if santa else "выключен")
            + "; гирлянда — "
            + ("включена" if garland else "выключена")
            + "; ёлка достижений — "
            + ("включена" if ny_tree else "выключена")
            + "; праздничный результат — "
            + ("включён" if ny_result else "выключен")
            + "; шар у курсора — "
            + ("включён" if ny_cursor else "выключен")
        )
        try:
            from app.ui_qt.bridge import app_bridge

            app_bridge.effects_changed.emit()
        except Exception:  # noqa: BLE001 — сигнал не важнее сохранения
            pass
        if effect == ui_effects.EFFECT_NONE:
            message = "Анимация на главной странице отключена для всех компьютеров."
        else:
            message = (
                f"Эффект «{ui_effects.effect_label(effect)}» включён "
                "для всех компьютеров сети."
            )
        message += (
            "\n\nСнеговик на главной: "
            + ("включён." if snowman else "выключен.")
        )
        message += (
            "\n\nДед Мороз в окне тестирования: "
            + ("включён." if newyear else "выключен.")
        )
        message += (
            "\n\nДед Мороз на углу страницы «Тестирование»: "
            + ("включён." if santa else "выключен.")
        )
        message += (
            "\n\nГирлянда по краю окна: "
            + ("включена." if garland else "выключена.")
        )
        message += (
            "\n\nЁлка достижений в «Мой прогресс»: "
            + ("включена." if ny_tree else "выключена.")
        )
        message += (
            "\n\nПраздничный экран результата: "
            + ("включён." if ny_result else "выключен.")
        )
        message += (
            "\n\nЁлочный шар у курсора: "
            + ("включён." if ny_cursor else "выключен.")
        )
        QMessageBox.information(self, "Оформление", message)

    def _apply_theme_to_main_window_if_needed(self, target: str) -> None:
        if target not in (
            theme_state.ALL_TARGET,
            theme_state.current_computer(),
        ):
            return
        try:
            mode = theme_state.effective(self.filepath).mode
        except Exception:  # noqa: BLE001 — окно не важнее сохранения
            return
        main_window = self.window().parentWidget()
        if main_window is not None and hasattr(
            main_window, "_apply_theme_now"
        ):
            QTimer.singleShot(
                0,
                main_window,
                lambda: main_window._apply_theme_now(mode),
            )

    def _build_path_page(self) -> QWidget:
        page, layout = _section("Данные и импорт")
        caption = QLabel("Путь к рабочей директории:")
        caption.setStyleSheet(caption_qss())
        layout.addWidget(caption)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.path_entry = QLineEdit()
        self.path_entry.setMinimumWidth(420)
        self.path_entry.setText(self._load_data_path())
        row.addWidget(self.path_entry)
        browse = make_button("Обзор...", "secondary", icon="fa5s.folder-open")
        browse.clicked.connect(self._browse_folder)
        row.addWidget(browse)
        row.addStretch()
        layout.addLayout(row)
        note = QLabel(
            "Путь к папке, в которой находится database.db (обычно base). "
            "Можно указать папку школы — подпапка base подставится сама. "
            "После изменения сохраните настройки и перезапустите программу."
        )
        note.setWordWrap(True)
        note.setStyleSheet(note_qss())
        note.setMaximumWidth(560)
        layout.addWidget(note)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {Theme.BORDER}; border: none;")
        layout.addWidget(line)
        new_caption = QLabel("Новая школа")
        new_caption.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        layout.addWidget(new_caption)
        new_note = QLabel(
            "Выберите папку школы: внутри появится base с базой, а рядом — "
            "start.exe, _internal и set.txt. Можно сразу скопировать задания, "
            "уровни и микронавыки из текущей базы — ученики и результаты "
            "тестов не переносятся."
        )
        new_note.setWordWrap(True)
        new_note.setStyleSheet(note_qss())
        new_note.setMaximumWidth(560)
        layout.addWidget(new_note)
        create_row = QHBoxLayout()
        create_row.setSpacing(8)
        create_btn = make_button(
            "Создать новую базу…", "primary", icon="fa5s.plus"
        )
        create_btn.clicked.connect(self._create_new_database)
        create_row.addWidget(create_btn)
        create_row.addStretch()
        layout.addLayout(create_row)

        prep_line = QFrame()
        prep_line.setFixedHeight(1)
        prep_line.setStyleSheet(
            f"background-color: {Theme.BORDER}; border: none;"
        )
        layout.addWidget(prep_line)
        prep_caption = QLabel("Подготовка базы")
        prep_caption.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_LARGE}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY}; background: transparent;"
        )
        layout.addWidget(prep_caption)
        prep_note = QLabel(
            "Подключите готовую базу, загрузите список из файла или введите "
            "ученика вручную кнопкой «+ Ученик». База, задания и backup "
            "хранятся в папке base рядом с start.exe — в set.txt записан "
            "путь к ней."
        )
        prep_note.setWordWrap(True)
        prep_note.setStyleSheet(note_qss())
        prep_note.setMaximumWidth(620)
        layout.addWidget(prep_note)

        prep_row = QHBoxLayout()
        prep_row.setSpacing(8)
        db_import_btn = make_button(
            "Импорт базы данных…", "secondary", icon="fa5s.database"
        )
        db_import_btn.clicked.connect(self._import_database)
        prep_row.addWidget(db_import_btn)
        users_import_btn = make_button(
            "Импорт пользователей", "secondary", icon="fa5s.users"
        )
        users_import_btn.clicked.connect(self._import_users)
        prep_row.addWidget(users_import_btn)
        quick_user_btn = make_button(
            "+ Ученик", "secondary", icon="fa5s.user-plus"
        )
        quick_user_btn.setToolTip(
            "Ввести класс и ФИО вручную: ученик сразу попадёт в выбранную базу"
        )
        quick_user_btn.clicked.connect(self._add_quick_user)
        prep_row.addWidget(quick_user_btn)
        prep_row.addStretch()
        layout.addLayout(prep_row)
        layout.addStretch()
        return self._page_scroll(page)

    def _create_new_database(self) -> None:
        from PySide6.QtWidgets import QDialog

        from app.ui_qt.first_run import (
            FirstRunWizard,
            apply_setup_config_with_progress,
        )

        profile = None
        source = self.filepath or getattr(_state, "filepath", "") or ""
        if source:
            try:
                profile = load_subject_profile(source)
            except Exception as exc:
                print(f"[settings] не удалось прочитать профиль: {exc}")
        dialog = FirstRunWizard(
            initial_folder="",
            parent=self,
            defaults=profile,
            source_folder=source,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        config = dialog.config()
        write_current = not config.deploy_program
        try:
            imported = apply_setup_config_with_progress(
                config, self, write_current_pointer=write_current
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Новая база",
                f"Не удалось создать папку данных:\n{exc}",
            )
            return
        # Дальше «+ Ученик» и «Импорт пользователей» пишут именно в новую базу,
        # даже когда текущая установка осталась на старой папке.
        self._import_target = normalize_folder(config.folder)
        if write_current:
            self.path_entry.setText(os.path.normpath(config.folder))
            message = "Папка новой школы создана, путь сохранён в set.txt.\n"
        else:
            self.path_entry.setText(os.path.normpath(self.filepath))
            message = (
                "Папка новой школы создана. Текущая установка не изменена.\n"
            )
        if config.deploy_program:
            message += (
                "Программа и set.txt скопированы в папку "
                f"«{config.program_folder}»: там start.exe, _internal, set.txt "
                "и подпапка base с данными.\n"
                "Запустите start.exe из этой папки.\n"
            )
        if config.students_file or config.manual_students:
            message += f"Ученики добавлены в новую базу: {imported}.\n"
        if write_current:
            message += (
                "Перезапустите программу, чтобы начать работу с новой базой."
            )
        if not (config.students_file or config.manual_students):
            message += (
                "\n\nУченика можно добавить кнопкой «+ Ученик» в разделе "
                "«Подготовка базы» или загрузить список из файла."
            )
        QMessageBox.information(self, "Новая база", message)

    def _import_database(self) -> None:
        """Подключает готовую базу из отдельной папки и пишет путь в set.txt."""
        start = self._load_data_path() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(
            self, "Папка с database.db", start
        )
        if not folder:
            return
        # Можно указать папку школы: база в ней лежит в подпапке base.
        nested = school_data_folder(folder)
        if not has_database(folder) and has_database(nested):
            folder = nested
        try:
            folder = validate_data_folder(folder)
        except ValueError as exc:
            QMessageBox.warning(self, "Импорт базы данных", str(exc))
            return
        if not has_database(folder):
            QMessageBox.warning(
                self,
                "Импорт базы данных",
                f"В выбранной папке нет database.db:\n{folder}",
            )
            return
        current = normalize_folder(self.filepath)
        if same_path(folder, current):
            QMessageBox.information(
                self, "Импорт базы данных",
                "Эта база уже открыта в программе.",
            )
            return
        reply = QMessageBox.question(
            self,
            "Импорт базы данных",
            "Подключить базу из папки:\n"
            f"{folder}\n\n"
            "Путь будет сохранён в set.txt. База, задания и backup останутся "
            "в этой папке, а рядом с start.exe не появятся новые файлы.\n\n"
            "Продолжить?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            from app.core.workspace import (
                clear_imported_results,
                open_existing_workspace,
            )

            open_existing_workspace(folder)
            # Новая база должна начинаться без чужих результатов: чистим
            # тесты, журналы и черновики. Задания, микронавыки и ученики
            # остаются — список класса для новой школы загружается отдельно.
            # Схема и очистка идут в фоне: на сетевой папке это долго, а окно
            # не должно замирать.
            def _prepare_import() -> dict[str, int]:
                open_existing_workspace(folder)
                return clear_imported_results(folder)

            ok, result = run_db_write(
                self,
                "Подготовка импортированной базы…",
                _prepare_import,
                base_path=folder,
                title="Импорт базы данных",
            )
            if not ok:
                raise result
            cleared = result
            write_set_txt(folder)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Импорт базы данных",
                "Не удалось подключить базу:\n"
                f"{db_write.explain(exc, folder)}",
            )
            return
        self._pending_data_path = folder
        self._import_target = folder
        self.path_entry.setText(folder)
        log_action(f"Подключена база данных: {folder}")
        details = ""
        if any(cleared.values()):
            details = (
                "\n\nВ новой базе очищено: тестов — "
                f"{cleared.get('test_history', 0)}, записей журнала — "
                f"{cleared.get('app_log', 0)}, ошибок по заданиям — "
                f"{cleared.get('task_mistakes', 0)}, черновиков — "
                f"{cleared.get('drafts', 0)}."
            )
        QMessageBox.information(
            self,
            "Импорт базы данных",
            "База подключена, путь сохранён в set.txt.\n\n"
            "Перезапустите программу, чтобы начать работу с ней." + details,
        )

    def _users_target_folder(self) -> str:
        """Папка базы для «Импорт пользователей» и «+ Ученик».

        Порядок: база, созданная или подключённая в этом окне, затем путь
        из поля «Рабочая директория», затем текущая база программы. Путь
        без ``database.db`` пропускается — иначе ученик уйдёт не туда.
        """
        candidates: list[str] = []
        if self._import_target:
            candidates.append(self._import_target)
        if self._pending_data_path:
            candidates.append(self._pending_data_path)
        if hasattr(self, "path_entry"):
            candidates.append(self.path_entry.text().strip())
        candidates.append(self.filepath or "")
        for candidate in candidates:
            folder = normalize_folder(candidate) if candidate else ""
            if folder and has_database(folder):
                return folder
        return ""

    def _import_users(self) -> None:
        """Импортирует пользователей в текущую или только что созданную базу."""
        from app.ui_qt.admin.students import AddStudentsDialog

        target = self._users_target_folder()
        if not target:
            QMessageBox.warning(
                self,
                "Импорт пользователей",
                "Сначала создайте или подключите базу данных.",
            )
            return
        db_path = os.path.join(target, "database.db")
        try:
            year = settings_repo.get_current_academic_year(target)
            school = settings_repo.get_current_school(target)
        except Exception:
            year = str(getattr(_state, "current_academic_year", "") or "")
            school = str(getattr(_state, "current_school", "") or "")
        dialog = AddStudentsDialog(
            self,
            db_path=db_path,
            default_year=year,
            default_school=school,
        )
        if dialog.exec() != QDialog.Accepted or not dialog.inserted:
            return
        log_action(f"Импортированы пользователи: {dialog.inserted}")
        QMessageBox.information(
            self,
            "Импорт пользователей",
            f"Импортировано и сохранено: {dialog.inserted} пользователей.\n"
            f"База: {target}",
        )

    def _add_quick_user(self) -> None:
        """Добавляет ученика, введённого вручную, сразу в выбранную базу."""
        from app.core.data_manager import read_students_from_db
        from app.editors.student_import import (
            ImportStudent,
            bulk_insert,
            validate_students,
        )
        from app.ui_qt.admin.students import QuickStudentsDialog

        target = self._users_target_folder()
        if not target:
            QMessageBox.warning(
                self,
                "Новый ученик",
                "Сначала создайте или подключите базу данных.",
            )
            return
        database = os.path.join(target, "database.db")
        try:
            classes = sorted(
                {
                    str(student.get("klass", "")).strip()
                    for student in read_students_from_db(database)
                    if str(student.get("klass", "")).strip()
                }
            )
        except Exception:
            classes = []
        dialog = QuickStudentsDialog(
            self, classes=classes, title="Новый ученик"
        )
        if dialog.exec() != QDialog.Accepted or not dialog.records:
            return

        try:
            year = settings_repo.get_current_academic_year(target)
            school = settings_repo.get_current_school(target)
        except Exception:
            year = str(getattr(_state, "current_academic_year", "") or "")
            school = str(getattr(_state, "current_school", "") or "")
        students = [
            ImportStudent(
                klass=record["klass"],
                lname=record["lname"],
                fname=record["fname"],
                och=record["och"],
                academic_year=year,
                school=school,
            )
            for record in dialog.records
        ]
        try:
            # Уже существующих в базе не дублируем: validate_students
            # помечает их статусом «duplicate».
            validate_students(students, database)
            valid = [student for student in students if student.status == "ok"]
            inserted = bulk_insert(
                database, valid, academic_year=year, school=school
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Новый ученик",
                f"Не удалось сохранить ученика в базу:\n{exc}",
            )
            return
        skipped = len(students) - inserted
        log_action(f"Добавлены ученики вручную: {inserted} ({target})")
        message = f"Добавлено учеников: {inserted}.\nБаза: {target}"
        if skipped:
            message += (
                f"\nПропущено: {skipped} — уже есть в базе или повтор в списке."
            )
        QMessageBox.information(self, "Новый ученик", message)

    def _build_theory_page(self) -> QWidget:
        page, layout = _section("Теория")
        title = QLabel("Настройки уровня доступа к теории")
        title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
        )
        layout.addWidget(title, 0, Qt.AlignHCenter)

        current = self._read_theory_level()
        self.theory_label = QLabel(f"Текущий уровень: {current}")
        self.theory_label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_TITLE}px; font-weight: bold;"
            f"color: {Theme.PRIMARY};"
        )
        layout.addWidget(self.theory_label, 0, Qt.AlignHCenter)

        self.theory_slider = QSlider(Qt.Horizontal)
        self.theory_slider.setRange(-1, 2)
        self.theory_slider.setValue(current)
        self.theory_slider.setTickPosition(QSlider.TicksBelow)
        self.theory_slider.setTickInterval(1)
        self.theory_slider.setFixedWidth(420)
        self.theory_slider.setStyleSheet(
            f"""
            QSlider::groove:horizontal {{
                height: 10px; border-radius: 5px; background: {Theme.PRIMARY_LIGHT};
            }}
            QSlider::handle:horizontal {{
                width: 28px; margin: -9px 0; border-radius: 14px;
                background: {Theme.PRIMARY};
            }}
            QSlider::sub-page:horizontal {{ background: {Theme.PRIMARY}; border-radius: 5px; }}
            """
        )
        self.theory_slider.valueChanged.connect(self._on_theory_changed)
        layout.addWidget(self.theory_slider, 0, Qt.AlignHCenter)

        labels = QHBoxLayout()
        for text in ("Отключено", "Уровень 0", "Уровень 1", "Уровень 2"):
            label = QLabel(text)
            label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
                f"color: {Theme.TEXT_TERTIARY};"
            )
            labels.addWidget(label, 1, Qt.AlignHCenter)
        wrapper = QWidget()
        wrapper.setFixedWidth(420)
        wrapper.setLayout(labels)
        layout.addWidget(wrapper, 0, Qt.AlignHCenter)

        self.theory_desc = QLabel(self._level_description(current))
        self.theory_desc.setWordWrap(True)
        self.theory_desc.setAlignment(Qt.AlignCenter)
        self.theory_desc.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid #BFDBFE;"
            f"border-radius: {Theme.RADIUS_SM}px; padding: 14px;"
            f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(self.theory_desc)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_internet_page(self) -> QWidget:
        page, layout = _section("Интернет")
        caption = QLabel(
            "Управление проверкой наличия интернет-соединения во время тестирования:"
        )
        caption.setWordWrap(True)
        caption.setStyleSheet(caption_qss())
        layout.addWidget(caption)

        layout.addWidget(_info_box(
            "Когда контроль включён, программа отслеживает наличие интернет-соединения. "
            "При обнаружении подключения выдаётся предупреждение, и работа продолжается "
            "только после отключения интернета."
        ))

        internet_control = self._load_int_setting("internet_control", 0)
        self.current_internet_label = QLabel(
            "Текущее значение в файле: "
            f"{'1 (Контроль включён)' if internet_control == 1 else '0 (Контроль отключён)'}"
        )
        self.current_internet_label.setStyleSheet(
            f"background-color: {Theme.WARNING_LIGHT};"
            f" border: 1px solid {Theme.WARNING};"
            f"border-radius: {Theme.RADIUS_SM}px; padding: 10px;"
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: bold;"
            f" color: {Theme.TEXT_SECONDARY};"
        )
        layout.addWidget(self.current_internet_label)

        self.internet_group = QButtonGroup(self)
        self.internet_off = QRadioButton(
            "Контроль отключён (интернет разрешён) — значение 0"
        )
        self.internet_on = QRadioButton(
            "Контроль включён (интернет запрещён) — значение 1"
        )
        for b in (self.internet_off, self.internet_on):
            self.internet_group.addButton(b)
            layout.addWidget(b, 0, Qt.AlignLeft)
        (self.internet_on if internet_control == 1 else self.internet_off).setChecked(True)

        layout.addStretch()
        return self._page_scroll(page)

    def _build_year_page(self) -> QWidget:
        page, layout = _section("Год и школа")

        cap = QLabel("Текущий учебный год:")
        cap.setStyleSheet(caption_qss())
        layout.addWidget(cap)
        self.year_combo = QComboBox()
        self.year_combo.setEditable(True)
        now = datetime.date.today().year
        first_year = min(2024, now - 1)
        options = [f"{y}-{y + 1}" for y in range(first_year, now + 30)]
        self.year_combo.addItems(options)
        current_year = self._load_setting("current_academic_year", "") or \
            str(getattr(_state, "current_academic_year", "") or "")
        self.year_combo.setCurrentText(current_year if current_year else options[0])
        self.year_combo.setMaximumWidth(260)
        layout.addWidget(self.year_combo)

        cap = QLabel("Школа:")
        cap.setStyleSheet(caption_qss())
        layout.addSpacing(6)
        layout.addWidget(cap)
        self.school_entry = QLineEdit()
        self.school_entry.setMaximumWidth(480)
        self.school_entry.setText(self._load_setting("current_school", "") or
                                  str(getattr(_state, "current_school", "") or ""))
        layout.addWidget(self.school_entry)

        note = QLabel("Год и школа проставляются новым ученикам при импорте.")
        note.setStyleSheet(note_qss())
        layout.addWidget(note)

        period_title = QLabel("Период вывода данных")
        period_title.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_BODY}px; font-weight: bold;"
            f"color: {Theme.TEXT_PRIMARY};"
        )
        layout.addSpacing(8)
        layout.addWidget(period_title)
        period_note = QLabel("За этот период показываются статистика и отчёты.")
        period_note.setStyleSheet(note_qss())
        layout.addWidget(period_note)

        start_str, end_str = settings_repo.get_date_range(
            self.filepath, default_start="2023-09-01", default_end="2026-12-31"
        )
        self.start_date = QDateEdit()
        self.end_date = QDateEdit()
        for widget, value in ((self.start_date, start_str), (self.end_date, end_str)):
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("yyyy-MM-dd")
            widget.setDate(QDate.fromString(value, "yyyy-MM-dd"))
        date_row = QHBoxLayout()
        for label_text, widget in (("Дата начала:", self.start_date),
                                   ("Дата окончания:", self.end_date)):
            cap = QLabel(label_text)
            cap.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_SECONDARY};"
            )
            date_row.addWidget(cap)
            date_row.addWidget(widget)
        date_row.addStretch()
        layout.addLayout(date_row)

        dates_note = QLabel(
            "При выборе учебного года даты автоматически выставляются "
            "с 01.09 по 31.08. Формат даты: ГГГГ-ММ-ДД. На дашборде вне "
            "периода показывается только общее число пройденных тестов."
        )
        dates_note.setWordWrap(True)
        dates_note.setStyleSheet(note_qss())
        layout.addWidget(dates_note)

        self.year_combo.currentTextChanged.connect(self._on_year_selected)
        self._sync_dates_to_year(self.year_combo.currentText())

        import_btn = make_button(
            "Импорт учеников из файла", "primary", icon="fa5s.download"
        )
        import_btn.clicked.connect(self._import_students)
        layout.addSpacing(6)
        layout.addWidget(import_btn, 0, Qt.AlignLeft)
        import_note = QLabel("(TXT/TSV/CSV: класс, фамилия, имя, отчество [, балл, уровень])")
        import_note.setStyleSheet(note_qss())
        layout.addWidget(import_note)
        layout.addStretch()
        return self._page_scroll(page)

    @staticmethod
    def _academic_year_bounds(value: str) -> tuple[str, str] | None:
        """Границы учебного года: 01.09 стартового года — 31.08 следующего.

        Понимает ``2026-2027``, ``26-27``, ``2026/2027`` и просто ``2026``.
        """
        text = (
            str(value or "")
            .strip()
            .replace("–", "-")
            .replace("—", "-")
            .replace("/", "-")
        )
        parts = [part.strip() for part in text.split("-") if part.strip()]
        if not parts:
            return None
        try:
            start_year = int(parts[0])
        except ValueError:
            return None
        if start_year < 100:
            start_year += 2000
        if not 1900 <= start_year <= 2200:
            return None
        return f"{start_year:04d}-09-01", f"{start_year + 1:04d}-08-31"

    def _sync_dates_to_year(self, value: str) -> None:
        """Подставляет даты периода при выборе учебного года."""
        if not hasattr(self, "start_date") or not hasattr(self, "end_date"):
            return
        bounds = self._academic_year_bounds(value)
        if bounds is None:
            return
        start_text, end_text = bounds
        start_date = QDate.fromString(start_text, "yyyy-MM-dd")
        end_date = QDate.fromString(end_text, "yyyy-MM-dd")
        if not start_date.isValid() or not end_date.isValid():
            return
        self.start_date.setDate(start_date)
        self.end_date.setDate(end_date)

    @staticmethod
    def _is_full_academic_year(value: str) -> bool:
        parts = str(value or "").strip().replace("/", "-").split("-")
        return len(parts) == 2 and all(
            part.strip().isdigit() and len(part.strip()) == 4 for part in parts
        )

    def _on_year_selected(self, value: str) -> None:
        """Применяет учебный год сразу, не дожидаясь кнопки «Сохранить»."""
        self._sync_dates_to_year(value)
        if not self._is_full_academic_year(value):
            return
        self._apply_year_selection(value)

    def _apply_year_selection(self, value: str) -> None:
        if not self.filepath or not hasattr(self, "start_date"):
            return
        bounds = self._academic_year_bounds(value)
        if bounds is None:
            return
        start_year = bounds[0][:4]
        academic_year = f"{start_year}-{int(start_year) + 1}"
        start_date = self.start_date.date().toString("yyyy-MM-dd")
        end_date = self.end_date.date().toString("yyyy-MM-dd")
        try:
            old_year = settings_repo.get_current_academic_year(self.filepath)
            old_start, old_end = settings_repo.get_date_range(
                self.filepath, start_date, end_date
            )
            settings_repo.set_current_academic_year(self.filepath, academic_year)
            settings_repo.set_date_range(self.filepath, start_date, end_date)
            _state.current_academic_year = academic_year
            _state.GRAPH_START_DATE = start_date
            _state.GRAPH_END_DATE = end_date
            if (old_year, old_start, old_end) != (
                academic_year,
                start_date,
                end_date,
            ):
                log_action(
                    f"Изменён учебный год: {old_year or '—'} → {academic_year}; "
                    f"период {old_start} — {old_end} → {start_date} — {end_date}"
                )
        except Exception as exc:
            print(f"[settings] не удалось применить учебный год: {exc}")
            return
        try:
            from app.ui_qt.bridge import app_bridge

            app_bridge.charts_refresh.emit()
        except Exception:
            pass

    def _build_subject_page(self) -> QWidget:
        page, layout = _section("Предмет")
        cap = QLabel("Название предмета:")
        cap.setStyleSheet(caption_qss())
        layout.addWidget(cap)
        self.subject_entry = QLineEdit()
        self.subject_entry.setMaximumWidth(480)
        self.subject_entry.setText(settings_repo.get_subject_name(self.filepath))
        layout.addWidget(self.subject_entry)
        note = QLabel(
            "Например: Информатике, Физике. В программе будет отображаться «ОГЭ по …»."
        )
        note.setStyleSheet(note_qss())
        layout.addWidget(note)

        cap = QLabel("Количество вопросов в предмете:")
        cap.setStyleSheet(caption_qss())
        layout.addSpacing(8)
        layout.addWidget(cap)
        self.task_count_spin = QSpinBox()
        self.task_count_spin.setRange(4, 100)
        self.task_count_spin.setValue(current_profile().task_count)
        self.task_count_spin.setFixedWidth(110)
        layout.addWidget(self.task_count_spin)
        note = QLabel(
            "Количество вопросов — сколько заданий формируется в одном варианте (4–100)."
        )
        note.setStyleSheet(note_qss())
        layout.addWidget(note)

        cap = QLabel("Длительность варианта:")
        cap.setStyleSheet(caption_qss())
        layout.addSpacing(8)
        layout.addWidget(cap)
        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(15, 600)
        self.duration_spin.setValue(current_profile().duration_minutes)
        self.duration_spin.setSuffix(" мин")
        self.duration_spin.setFixedWidth(110)
        layout.addWidget(self.duration_spin)
        note = QLabel(
            "Используется для цветовых порогов таймера и оценки темпа."
        )
        note.setStyleSheet(note_qss())
        layout.addWidget(note)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_grades_page(self) -> QWidget:
        page, layout = _section("Оценки")
        caption = QLabel(
            "Укажите минимальное количество первичных баллов для каждой оценки.\n"
            "Шкала используется при завершении тестирования и отображении успеваемости."
        )
        caption.setStyleSheet(caption_qss())
        layout.addWidget(caption)

        thresholds = self._load_thresholds()
        self.grade_spins = {}
        rows = (
            ("5", Theme.SUCCESS, "Оценка «5» (отлично) — от скольких баллов:",
             "grade_5_min", 1),
            ("4", Theme.PRIMARY, "Оценка «4» (хорошо) — от скольких баллов:",
             "grade_4_min", 1),
            ("3", "#F59E0B", "Оценка «3» (удовлетворительно) — от скольких баллов:",
             "grade_3_min", 1),
            ("2", Theme.DANGER, "Оценка «2» (неудовлетворительно) — минимальный балл (обычно 0):",
             "grade_2_min", 0),
        )
        for grade, color, text, key, minimum in rows:
            row = QHBoxLayout()
            badge = QLabel(grade)
            badge.setFixedSize(30, 30)
            badge.setAlignment(Qt.AlignCenter)
            badge.setStyleSheet(
                f"background-color: {color}; color: white; border-radius: 8px;"
                "font-weight: bold; font-size: 13px;"
            )
            row.addWidget(badge)
            label = QLabel(text)
            label.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
            )
            row.addWidget(label, 1)
            spin = QSpinBox()
            spin.setRange(minimum, 100)
            spin.setValue(int(thresholds.get(key, 0)))
            spin.setFixedWidth(90)
            spin.valueChanged.connect(self._update_scale_preview)
            self.grade_spins[key] = spin
            row.addWidget(spin)
            layout.addLayout(row)

        layout.addSpacing(6)
        self.scale_preview = QLabel("")
        self.scale_preview.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; border: 1px solid #BFDBFE;"
            f"border-radius: {Theme.RADIUS_SM}px; padding: 10px;"
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {Theme.TEXT_PRIMARY};"
        )
        layout.addWidget(self.scale_preview)
        self._update_scale_preview()

        reset_btn = make_button(
            "Сбросить шкалу по числу заданий", "secondary", icon="fa5s.undo"
        )
        reset_btn.clicked.connect(self._reset_grades)
        layout.addWidget(reset_btn, 0, Qt.AlignLeft)
        layout.addStretch()
        return self._page_scroll(page)

    def _build_password_page(self) -> QWidget:
        page, layout = _section("Пароль")
        caption = QLabel(
            "Пароль нужен для входа в режимы администратора и для пересчёта уровней заданий."
        )
        caption.setWordWrap(True)
        caption.setStyleSheet(caption_qss())
        layout.addWidget(caption)

        self.password_current = QLineEdit()
        self.password_new = QLineEdit()
        self.password_confirm = QLineEdit()
        for widget in (self.password_current, self.password_new, self.password_confirm):
            widget.setEchoMode(QLineEdit.Password)
            widget.setMaximumWidth(360)
        for text, widget in (
            ("Текущий пароль:", self.password_current),
            ("Новый пароль:", self.password_new),
            ("Повторите новый пароль:", self.password_confirm),
        ):
            row = QHBoxLayout()
            cap = QLabel(text)
            cap.setFixedWidth(200)
            cap.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
            )
            row.addWidget(cap)
            row.addWidget(widget, 1)
            row.addStretch(2)
            layout.addLayout(row)

        note = QLabel(
            "Оставьте все три поля пустыми, если не хотите менять пароль.\n"
            f"Новый пароль должен содержать не менее "
            f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов."
        )
        note.setStyleSheet(note_qss())
        layout.addSpacing(4)
        layout.addWidget(note)
        layout.addWidget(_info_box(
            "Пароль хранится в базе данных и применяется сразу после сохранения."
        ))
        layout.addStretch()
        return self._page_scroll(page)

    # ------------------------------------------------------------ данные
    def _load_setting(self, key: str, default: str = "") -> str:
        try:
            return settings_repo.get_setting(self.filepath, key, default) or default
        except Exception:
            return default

    def _load_int_setting(self, key: str, default: int) -> int:
        try:
            return settings_repo.get_int_setting(self.filepath, key, default)
        except Exception:
            return default

    def _read_theory_level(self) -> int:
        return self._load_int_setting("theory_perm_level", 1)

    def _level_description(self, level: int) -> str:
        descriptions = {
            -1: "Теория отключена для всех студентов",
            0: "Доступ только для уровня 0 (средний балл ≤ 4.0)",
            1: "Доступ для уровней 0-1 (средний балл ≤ 4.5)",
            2: "Доступ для всех уровней (все студенты)",
        }
        return descriptions.get(int(level), "Неизвестный уровень")

    def _on_theory_changed(self, value: int) -> None:
        self.theory_label.setText(f"Текущий уровень: {value}")
        self.theory_desc.setText(self._level_description(value))

    def _load_thresholds(self) -> dict:
        try:
            return settings_repo.get_grade_thresholds(self.filepath)
        except Exception:
            return default_grade_thresholds(current_profile().task_count)

    def _load_data_path(self) -> str:
        if self._pending_data_path:
            return self._pending_data_path
        current = getattr(_state, "filepath", "") or ""
        if current:
            return os.path.normpath(current)
        try:
            return read_set_txt()
        except Exception as exc:
            print(f"Ошибка чтения set.txt: {exc}")
        return ""

    # ------------------------------------------------------------ методы
    def _select(self, key: str) -> None:
        self._ensure_page(key)
        if key == "theme":
            self._refresh_theme_page()
        self.stack.setCurrentIndex(self._page_index[key])
        button = self._buttons[key]
        if not button.isChecked():
            button.setChecked(True)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку")
        if folder:
            self.path_entry.setText(folder)

    def _update_scale_preview(self) -> None:
        try:
            g2 = self.grade_spins["grade_2_min"].value()
            g3 = self.grade_spins["grade_3_min"].value()
            g4 = self.grade_spins["grade_4_min"].value()
            g5 = self.grade_spins["grade_5_min"].value()
            text = (
                f"• Оценка «2»: от {g2} до {g3 - 1} баллов\n"
                f"• Оценка «3»: от {g3} до {g4 - 1} баллов\n"
                f"• Оценка «4»: от {g4} до {g5 - 1} баллов\n"
                f"• Оценка «5»: от {g5} баллов и выше"
            )
            if not (g2 <= g3 - 1 and g3 < g4 and g4 < g5):
                text += "\nВнимание: пороги баллов должны строго возрастать (2 < 3 < 4 < 5)!"
            self.scale_preview.setText(text)
        except Exception:
            self.scale_preview.setText("Введите корректные числовые значения баллов.")

    def _reset_grades(self) -> None:
        values = default_grade_thresholds(self.task_count_spin.value())
        for key, spin in self.grade_spins.items():
            spin.setValue(values[key])

    # -------------------------------------------------------- сохранение
    def _save(self) -> None:
        try:
            # Виджеты неоткрытых разделов нужны для чтения настроек.
            self._ensure_all_pages()
            old_org = settings_repo.get_setting(self.filepath, "organization_name", "")
            old_start, old_end = settings_repo.get_date_range(
                self.filepath, "", ""
            )
            old_theory = settings_repo.get_int_setting(
                self.filepath, "theory_perm_level", 0
            )
            old_internet = settings_repo.get_int_setting(
                self.filepath, "internet_control", 0
            )
            old_year = settings_repo.get_current_academic_year(self.filepath)
            old_school = settings_repo.get_current_school(self.filepath)
            old_subject = settings_repo.get_subject_name(self.filepath)
            old_task_count = settings_repo.get_task_count(self.filepath)
            old_thresholds = settings_repo.get_grade_thresholds(self.filepath)
            old_profile = load_subject_profile(self.filepath)
            old_theme = theme_state.local_mode(self.filepath)
            old_effect = (
                ui_effects.load_effect(self.filepath)
                if self.filepath
                else ui_effects.DEFAULT_EFFECT
            )
            old_snowman = (
                ui_effects.load_snowman(self.filepath)
                if self.filepath
                else ui_effects.DEFAULT_SNOWMAN
            )
            old_newyear = (
                ui_new_year.load_enabled(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_ENABLED
            )
            old_santa = (
                ui_new_year.load_santa(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_SANTA
            )
            old_garland = (
                ui_new_year.load_garland(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_GARLAND
            )
            old_ny_tree = (
                ui_new_year.load_tree(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_TREE
            )
            old_ny_result = (
                ui_new_year.load_result(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_RESULT
            )
            old_ny_cursor = (
                ui_new_year.load_cursor(self.filepath)
                if self.filepath
                else ui_new_year.DEFAULT_CURSOR
            )
            org_name = self.org_entry.text()
            path = self.path_entry.text().strip().strip('"').strip("'").strip()
            start_date = self.start_date.date().toString("yyyy-MM-dd")
            end_date = self.end_date.date().toString("yyyy-MM-dd")
            theory_level = self.theory_slider.value()
            internet_control = 1 if self.internet_on.isChecked() else 0
            theme = (
                "pink" if self.theme_pink.isChecked()
                else "winter" if self.theme_winter.isChecked()
                else "dark" if self.theme_dark.isChecked()
                else "light"
            )
            effect = ui_effects.normalize_effect(
                self.effect_combo.currentData()
                if hasattr(self, "effect_combo")
                else ui_effects.DEFAULT_EFFECT
            )
            newyear = (
                bool(self.newyear_check.isChecked())
                if hasattr(self, "newyear_check")
                else old_newyear
            )
            santa = (
                bool(self.santa_check.isChecked())
                if hasattr(self, "santa_check")
                else old_santa
            )
            garland = (
                bool(self.garland_check.isChecked())
                if hasattr(self, "garland_check")
                else old_garland
            )
            ny_tree = (
                bool(self.ny_tree_check.isChecked())
                if hasattr(self, "ny_tree_check")
                else old_ny_tree
            )
            ny_result = (
                bool(self.ny_result_check.isChecked())
                if hasattr(self, "ny_result_check")
                else old_ny_result
            )
            ny_cursor = (
                bool(self.ny_cursor_check.isChecked())
                if hasattr(self, "ny_cursor_check")
                else old_ny_cursor
            )
            snowman = (
                bool(self.snowman_check.isChecked())
                if hasattr(self, "snowman_check")
                else old_snowman
            )

            if not path:
                raise Exception("Путь к данным не может быть пустым!")

            normalized_data_path = normalize_folder(path)
            # Можно указать папку школы: база в ней лежит в подпапке base.
            nested = school_data_folder(normalized_data_path)
            if not has_database(normalized_data_path) and has_database(nested):
                normalized_data_path = nested
            current_data_path = self._pending_data_path or (
                os.path.normpath(os.path.abspath(self.filepath)) if self.filepath else ""
            )
            data_path_changed = (
                os.path.normcase(normalized_data_path)
                != os.path.normcase(current_data_path)
            )

            # Пароль проверяем до записи остальных настроек.
            new_admin_password = None
            current_password = self.password_current.text().strip()
            new_password = self.password_new.text().strip()
            confirm_password = self.password_confirm.text().strip()
            if current_password or new_password or confirm_password:
                if not current_password:
                    raise Exception("Введите текущий пароль администратора!")
                if current_password != settings_repo.get_admin_password(self.filepath):
                    raise Exception("Текущий пароль администратора указан неверно!")
                if not new_password:
                    raise Exception("Новый пароль не может быть пустым!")
                if len(new_password) < settings_repo.MIN_ADMIN_PASSWORD_LENGTH:
                    raise Exception(
                        "Новый пароль должен содержать не менее "
                        f"{settings_repo.MIN_ADMIN_PASSWORD_LENGTH} символов!"
                    )
                if new_password != confirm_password:
                    raise Exception("Новый пароль и его подтверждение не совпадают!")
                new_admin_password = new_password

            # Сначала проверяем и собираем все значения, затем пишем их
            # одной транзакцией в фоне. Раньше каждый ключ сохранялся
            # отдельным соединением: сбой посередине оставлял настройки
            # применёнными частично, а окно ждало сетевую папку до 15 с
            # на каждый ключ.
            ay = self.year_combo.currentText().strip()
            school = self.school_entry.text().strip()
            subject_name = (
                self.subject_entry.text().strip()
                or settings_repo.DEFAULT_SUBJECT_NAME
            )
            task_count = self.task_count_spin.value()
            if task_count < 4 or task_count > 100:
                raise Exception("Количество вопросов должно быть от 4 до 100!")

            g2 = self.grade_spins["grade_2_min"].value()
            g3 = self.grade_spins["grade_3_min"].value()
            g4 = self.grade_spins["grade_4_min"].value()
            g5 = self.grade_spins["grade_5_min"].value()
            if g3 <= g2 or g4 <= g3 or g5 <= g4:
                raise Exception(
                    "Пороги баллов должны строго возрастать (2 < 3 < 4 < 5)!"
                )
            if g5 > task_count:
                raise Exception(
                    f"Порог для оценки «5» не может превышать число заданий ({task_count})!"
                )
            thresholds = {
                "grade_2_min": g2, "grade_3_min": g3,
                "grade_4_min": g4, "grade_5_min": g5,
            }

            batch: dict[str, object] = {
                "organization_name": org_name,
                "graph_start_date": start_date,
                "graph_end_date": end_date,
                "theory_perm_level": theory_level,
                "internet_control": internet_control,
                "current_academic_year": ay,
                "current_school": school,
                "subject_name": subject_name,
                "task_count": task_count,
                "ui_effect": effect,
                "ui_snowman": "1" if snowman else "0",
                "ui_test_newyear": "1" if newyear else "0",
                "ui_test_santa": "1" if santa else "0",
                "ui_ny_garland": "1" if garland else "0",
                "ui_ny_tree": "1" if ny_tree else "0",
                "ui_ny_result": "1" if ny_result else "0",
                "ui_ny_cursor": "1" if ny_cursor else "0",
                **thresholds,
            }
            if new_admin_password is not None:
                batch["admin_password"] = new_admin_password

            def _write_settings() -> None:
                with db_guard.long_operation("сохранение настроек"):
                    settings_repo.set_settings(self.filepath, batch)

            ok, result = run_db_write(
                self,
                "Сохранение настроек…",
                _write_settings,
                base_path=self.filepath,
                title="Сохранение настроек",
            )
            if not ok:
                raise result

            # В память переносим только то, что действительно записалось.
            _state.GRAPH_START_DATE = start_date
            _state.GRAPH_END_DATE = end_date
            _state.current_academic_year = ay
            _state.current_school = school
            _state.subject_name = subject_name
            _state.oge_title = f"ОГЭ по {subject_name}"
            _state.max_tasks = task_count
            _state.grade_thresholds = thresholds

            layout = detect_layout(self.filepath)
            profile = load_subject_profile(self.filepath).updated(
                name=subject_name,
                task_count=task_count,
                grade_thresholds=thresholds,
                duration_minutes=self.duration_spin.value(),
                layout=layout,
            )
            save_subject_profile(self.filepath, profile)
            _state.subject_profile = profile

            storage = TaskStorage(
                self.filepath,
                layout=layout,
                task_numbers=range(1, task_count + 1),
            )
            for number in profile.task_numbers():
                storage.ensure_task_dir(number)

            if new_admin_password is not None:
                _state.admin_password = new_admin_password
                self.password_current.clear()
                self.password_new.clear()
                self.password_confirm.clear()

            data_path_message = ""
            if data_path_changed:
                normalized_data_path = self._save_data_path(normalized_data_path)
                self._pending_data_path = normalized_data_path
                self.path_entry.setText(normalized_data_path)
                data_path_message = (
                    "\n\nНовый путь к данным сохранён в set.txt:\n"
                    f"{normalized_data_path}\n\n"
                    "Он начнёт использоваться после перезапуска программы."
                )

            effect_changed = effect != old_effect
            snowman_changed = snowman != old_snowman
            newyear_changed = newyear != old_newyear
            santa_changed = santa != old_santa
            garland_changed = garland != old_garland
            ny_tree_changed = ny_tree != old_ny_tree
            ny_result_changed = ny_result != old_ny_result
            ny_cursor_changed = ny_cursor != old_ny_cursor
            try:
                from app.ui_qt.bridge import app_bridge
                app_bridge.charts_refresh.emit()
                if (
                    effect_changed
                    or snowman_changed
                    or newyear_changed
                    or santa_changed
                    or garland_changed
                    or ny_tree_changed
                    or ny_result_changed
                    or ny_cursor_changed
                ):
                    app_bridge.effects_changed.emit()
            except Exception:
                pass

            changes: list[str] = []
            theme_changed = False
            theme_blocked = False
            if self.filepath and theme != old_theme:
                state = theme_state.effective(self.filepath)
                if state.locked:
                    # Пока тема заблокирована, локальный выбор не трогаем:
                    # иначе после снятия ограничения компьютер получил бы
                    # тему, которую пользователь не выбирал.
                    theme_blocked = theme != state.mode
                else:
                    # Незаблокированное назначение администратора считаем
                    # увиденным: локальный выбор должен остаться в силе.
                    ack = state.updated_at or ""
                    theme_changed = theme_state.set_local_mode(theme, ack=ack)
            if org_name != old_org:
                changes.append(f"организация «{org_name}»")
            if (start_date, end_date) != (old_start, old_end):
                changes.append(f"период {old_start} — {old_end} → {start_date} — {end_date}")
            if theory_level != old_theory:
                changes.append(f"уровень доступа к теории {old_theory} → {theory_level}")
            if internet_control != old_internet:
                changes.append(
                    "контроль интернета "
                    + ("включён" if internet_control else "выключен")
                )
            if theme_changed:
                changes.append(
                    "тема " + theme_state.mode_label(theme).lower()
                )
            elif theme_blocked:
                changes.append(
                    "тема не изменена: смена запрещена администратором"
                )
            if effect_changed:
                changes.append(
                    "эффект главной: "
                    + ui_effects.effect_label(effect).lower()
                )
            if snowman_changed:
                changes.append(
                    "снеговик на главной "
                    + ("включён" if snowman else "выключен")
                )
            if newyear_changed:
                changes.append(
                    "Дед Мороз в тестировании "
                    + ("включён" if newyear else "выключен")
                )
            if santa_changed:
                changes.append(
                    "Дед Мороз на углу страницы «Тестирование» "
                    + ("включён" if santa else "выключен")
                )
            if garland_changed:
                changes.append(
                    "гирлянда по краю окна "
                    + ("включена" if garland else "выключена")
                )
            if ny_tree_changed:
                changes.append(
                    "ёлка достижений в «Мой прогресс» "
                    + ("включена" if ny_tree else "выключена")
                )
            if ny_result_changed:
                changes.append(
                    "праздничный экран результата "
                    + ("включён" if ny_result else "выключен")
                )
            if ny_cursor_changed:
                changes.append(
                    "ёлочный шар у курсора "
                    + ("включён" if ny_cursor else "выключен")
                )
            if ay and ay != old_year:
                changes.append(f"учебный год {old_year or '—'} → {ay}")
            if school != old_school:
                changes.append(f"школа «{school}»")
            if subject_name != old_subject:
                changes.append(f"предмет «{old_subject}» → «{subject_name}»")
            if task_count != old_task_count:
                changes.append(f"вопросов в варианте {old_task_count} → {task_count}")
            if thresholds != old_thresholds:
                changes.append(
                    "пороги оценок "
                    + ", ".join(
                        f"{key}={value}" for key, value in thresholds.items()
                    )
                )
            if self.duration_spin.value() != old_profile.duration_minutes:
                changes.append(
                    f"длительность варианта {old_profile.duration_minutes} → "
                    f"{self.duration_spin.value()} мин"
                )
            if new_admin_password is not None:
                changes.append("пароль администратора изменён")
            if data_path_changed:
                changes.append(f"путь к данным «{normalized_data_path}»")
            if changes:
                log_action("Изменены настройки: " + "; ".join(changes))

            QMessageBox.information(
                self, "Сохранено", "Настройки успешно сохранены!" + data_path_message
            )
            if theme_changed:
                # Пересборку главного окна откладываем: удалять окно
                # настроек из-под собственного обработчика нельзя.
                main_window = self.window().parentWidget()
                if main_window is not None and hasattr(
                    main_window, "_apply_theme_now"
                ):
                    QTimer.singleShot(
                        0,
                        main_window,
                        lambda: main_window._apply_theme_now(theme),
                    )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Ошибка сохранения",
                "Не удалось сохранить настройки:\n"
                f"{db_write.explain(exc, self.filepath)}",
            )

    def _save_data_path(self, path: str) -> str:
        value = str(path or "").strip().strip('"').strip("'")
        if not value:
            raise Exception("Путь к данным не может быть пустым!")
        value = normalize_folder(value)
        try:
            write_set_txt(value)
        except Exception as exc:
            raise Exception(f"Не удалось сохранить путь в set.txt: {exc}")
        # Пользователь явно выбрал рабочую папку — импорт идёт по ней,
        # а не в базу, созданную ранее в этом же окне.
        self._import_target = None
        return value

    # ------------------------------------------------------- импорт из TSV
    def _import_students(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Выберите файл с учениками", "",
            "Текстовые файлы (*.txt *.tsv *.csv);;Все файлы (*.*)",
        )
        if not file_path:
            return
        ay = self.year_combo.currentText().strip()
        school = self.school_entry.text().strip()
        try:
            encodings = ("cp1251", "utf-8", "utf-8-sig")
            lines = None
            for enc in encodings:
                try:
                    with open(file_path, "r", encoding=enc) as f:
                        lines = f.readlines()
                    if lines:
                        break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if not lines:
                raise Exception("Не удалось прочитать файл")

            students = []
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                # CSV с запятыми тоже поддерживаем (как в Тк — по табам;
                # запятая — запасной разделитель).
                parts = line.split("\t") if "\t" in line else line.split(",")
                if len(parts) < 4:
                    continue
                klass, lname, fname, och = (p.strip() for p in parts[:4])
                try:
                    avg = float(parts[4]) if len(parts) > 4 else 0.0
                except ValueError:
                    avg = 0.0
                try:
                    level = int(parts[5]) if len(parts) > 5 else 0
                except ValueError:
                    level = 0
                students.append(
                    {"klass": klass, "lname": lname, "fname": fname,
                     "och": och, "avg": avg, "level": level}
                )

            if not students:
                raise Exception("Нет данных для импорта")

            db_path = os.path.join(self.filepath, "database.db")
            data_dir = db_write.data_dir_of(db_path)

            def _action() -> int:
                imported = 0
                with db_write.transaction(db_path) as conn:
                    for s in students:
                        cur = conn.execute(
                            "SELECT id FROM students WHERE lname=? AND fname=?"
                            " AND COALESCE(och,'')=?",
                            (s["lname"], s["fname"], s["och"]),
                        )
                        row = cur.fetchone()
                        if row:
                            conn.execute(
                                "UPDATE students SET klass=?, avg=?, level=?,"
                                " academic_year=?, school=? WHERE id=?",
                                (s["klass"], s["avg"], s["level"], ay, school, row[0]),
                            )
                        else:
                            conn.execute(
                                "INSERT INTO students (klass, lname, fname, och, avg, level,"
                                " academic_year, school, skills) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}')",
                                (s["klass"], s["lname"], s["fname"], s["och"],
                                 s["avg"], s["level"], ay, school),
                            )
                        imported += 1
                return imported

            ok, result = run_db_write(
                self,
                "Импорт учеников…",
                _action,
                base_path=data_dir,
                title="Импорт учеников",
            )
            if not ok:
                QMessageBox.critical(
                    self,
                    "Ошибка импорта",
                    "Не удалось импортировать учеников:\n"
                    f"{db_write.explain(result, data_dir)}",
                )
                return
            imported = int(result or 0)
            # Свой запрос не виден кэшу до чужой фиксации — сбрасываем сразу.
            ref_cache.invalidate(db_path)
            QMessageBox.information(
                self, "Импорт завершён",
                f"Импортировано/обновлено: {imported}\n"
                f"Учебный год: {ay}\nШкола: {school}",
            )
        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка импорта", f"Не удалось импортировать учеников:\n{exc}"
            )
