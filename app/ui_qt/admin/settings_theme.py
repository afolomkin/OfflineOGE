"""Вкладка «Оформление» (темы, эффекты, Новый год) страницы настроек."""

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
    eggs as egg_registry,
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
from app.ui_qt.eggs_ui import SnowmanJanitor
from app.ui_qt.design.widgets import (
    Card,
    PageHeader,
    apply_table_style,
    make_button,
    page_background,
)
from app.ui_qt.theme import Theme



from app.ui_qt.admin.settings_page_helpers import (
    _info_box,
    _section,
    _tab_page,
    caption_qss,
    note_qss,
)


class _SettingsThemeMixin:
    """Миксин раздела «Оформление» для :class:`SettingsPage`."""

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
            "Быстрая кнопка на главной меняет только светлую и тёмную тему. "
            "Зимнюю и розовую назначает администратор: только этому "
            "компьютеру, выбранному компьютеру или сразу всем, — и может "
            "запретить пользователям её менять."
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
        self.theme_winter = QRadioButton("Зимняя (вечерняя)")
        self.theme_pink = QRadioButton("Розовая")
        #: Пользователь сам выбирал тему в этом окне. Общая кнопка
        #: «Сохранить» пишет тему только после такого выбора: переключатели
        #: могут показывать назначение администратора, и тогда сохранение
        #: гирлянды молча меняло бы тему компьютера.
        self._theme_touched = False
        for button in (
            self.theme_light,
            self.theme_dark,
            self.theme_winter,
            self.theme_pink,
        ):
            self.theme_group.addButton(button)
            button.clicked.connect(self._mark_theme_touched)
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
        self.snowman_check = QCheckBox("Дед Мороз на главной странице")
        layout.addWidget(self.snowman_check)

        snowman_hint = QLabel(
            "Раз в двадцать пять секунд при эффекте «Мелкий снег» по главной "
            "странице проходит толстенький Дед Мороз с мешком и посохом: "
            "он собирает сугробы в мешок — мешок растёт, снежинки "
            "втягиваются в горловину, а снег за ним исчезает. Если его "
            "выключить, снег продолжит идти и копить сугробы, но Дед "
            "Мороз появляться не будет. Настройка общая для всех "
            "компьютеров сети."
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
            "Сохранить эффект главной, Деда Мороза и новогодние украшения"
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
            "достижения (при наведении видна награда), а звезда на макушке "
            "загорается, когда собраны все. Настройка общая для всех компьютеров сети."
        )
        tree_hint.setWordWrap(True)
        tree_hint.setMaximumWidth(720)
        tree_hint.setStyleSheet(note_qss())
        layout.addWidget(tree_hint)

        layout.addSpacing(10)
        self.ny_result_check = QCheckBox("Праздничный экран результата теста")
        layout.addWidget(self.ny_result_check)

        result_hint = QLabel(
            "После сдачи теста на «5» падает салют со звёздочками и снежинками "
            "и рядом с оценкой появляется Дед Мороз с подарком; на «4» — Дед Мороз "
            "с флажком; на «3» — снеговик с какао; на «2» — сочувствующий снеговик. "
            "Настройка общая для всех компьютеров сети."
        )
        result_hint.setWordWrap(True)
        result_hint.setMaximumWidth(720)
        result_hint.setStyleSheet(note_qss())
        layout.addWidget(result_hint)

        # Пасхалки: маленькие необязательные шалости. Каждая — отдельное
        # достижение ученика; название подсказывает, где искать. Снеговик
        # внизу — просто украшение этой вкладки для учителя.
        layout.addSpacing(16)
        eggs_card, eggs_body = _section("Пасхалки")
        layout.addWidget(eggs_card)
        egg_hint = QLabel(
            "Пасхалки не влияют на ответы, оценки и журнал: это только "
            "рисование и счётчик щелчков. За каждую найденную пасхалку "
            "ученик получает достижение с подсказкой, где её искать. "
            "Снеговик внизу — украшение для учителя, награды за него нет."
        )
        egg_hint.setWordWrap(True)
        egg_hint.setMaximumWidth(720)
        egg_hint.setStyleSheet(note_qss())
        eggs_body.addWidget(egg_hint)

        egg_row = QHBoxLayout()
        egg_row.setSpacing(14)
        egg_column = QVBoxLayout()
        egg_column.setSpacing(6)
        self.egg_checks: dict[str, QCheckBox] = {}
        for egg in egg_registry.EGGS:
            check = QCheckBox(egg.title)
            check.setToolTip(egg.hint)
            egg_column.addWidget(check)
            egg_hint_label = QLabel(egg.hint)
            egg_hint_label.setWordWrap(True)
            egg_hint_label.setMaximumWidth(620)
            egg_hint_label.setStyleSheet(caption_qss())
            egg_column.addWidget(egg_hint_label)
            self.egg_checks[egg.key] = check
        egg_row.addLayout(egg_column, 1)
        self.egg_snowman = SnowmanJanitor(
            page,
            enabled=egg_registry.load_enabled(
                getattr(self, "filepath", ""), "snowman"
            ),
        )
        egg_row.addWidget(self.egg_snowman, alignment=Qt.AlignBottom)
        eggs_body.addLayout(egg_row)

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

    def _mark_theme_touched(self) -> None:
        """Запоминает, что тему выбрал пользователь, а не показ назначения.

        Подключено к ``clicked``: программная ``setChecked`` при обновлении
        вкладки не считается выбором.
        """
        self._theme_touched = True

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
        ):
            widget = getattr(self, widget_name, None)
            if widget is None:
                continue
            value = loader(self.filepath) if self.filepath else default
            widget.setChecked(value)
        for key, check in getattr(self, "egg_checks", {}).items():
            check.setChecked(
                egg_registry.load_enabled(self.filepath, key)
                if self.filepath
                else True
            )
        snowman = getattr(self, "egg_snowman", None)
        if snowman is not None:
            snowman.set_enabled(
                egg_registry.load_enabled(self.filepath, "snowman")
                if self.filepath
                else True
            )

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
        # Применяем тему только после диалога: пересборка окна с открытым
        # модальным окном закрывала программу.
        self._apply_theme_to_main_window_if_needed(target)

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
        QMessageBox.information(
            self,
            "Оформление",
            "Назначение снято. Компьютер вернётся к своей локальной теме.",
        )
        # Тему применяем после диалога — см. комментарий в _apply_theme_settings.
        self._apply_theme_to_main_window_if_needed(target)

    def _apply_effect_setting(self) -> None:
        """Сохраняет эффект главной, прогулку Деда Мороза и режимы украшений."""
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
        snowman = (
            bool(self.snowman_check.isChecked())
            if hasattr(self, "snowman_check")
            else ui_effects.DEFAULT_SNOWMAN
        )
        eggs_state: dict[str, bool] = {}
        checks = getattr(self, "egg_checks", {})
        for key in egg_registry.EGG_KEYS:
            check = checks.get(key)
            if check is not None:
                eggs_state[key] = bool(check.isChecked())
            else:
                eggs_state[key] = egg_registry.load_enabled(self.filepath, key)

        def _action() -> str:
            with db_guard.long_operation("сохранение оформления"):
                ui_effects.save_effect(self.filepath, effect)
                ui_effects.save_snowman(self.filepath, snowman)
                ui_new_year.save_enabled(self.filepath, newyear)
                ui_new_year.save_santa(self.filepath, santa)
                ui_new_year.save_garland(self.filepath, garland)
                ui_new_year.save_tree(self.filepath, ny_tree)
                ui_new_year.save_result(self.filepath, ny_result)
                egg_registry.save_enabled_map(self.filepath, eggs_state)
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
            + "; Дед Мороз на главной — "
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
            + "; пасхалки — "
            + f"{sum(1 for flag in eggs_state.values() if flag)} из "
            + f"{len(eggs_state)}"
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
            "\n\nДед Мороз на главной: "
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
            "\n\nПасхалки: "
            + f"включено {sum(1 for flag in eggs_state.values() if flag)} "
            + f"из {len(eggs_state)}."
        )
        self._refresh_theme_page()
        QMessageBox.information(self, "Оформление", message)

    def _apply_theme_to_main_window_if_needed(self, target: str) -> None:
        """Применяет назначенную тему к этому компьютеру без перезапуска.

        Вызывать только после закрытия модальных диалогов: пересборка
        главного окна и окна админки под открытым диалогом ломает его цикл
        событий. Применение ещё раз откладывается на следующий цикл, потому
        что страницу настроек нельзя удалять из-под собственного обработчика.
        """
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

