"""Карточка ученика для учителя.

Показывает тот же прогресс, что и кабинет «Мой прогресс», но открывается
из админки и добавляет учительские действия: письмо ученику, ручные достижения
и общую цель класса. Все данные профиля считаются на чтении; настройки
кабинета сохраняются в таблицу ``settings`` (ключ ``cabinet_prefs``).
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import cabinet_rewards
from app.core.messaging import MessageManager
from app.core.student_profile_repo import (
    StudentProfile,
    load_profile,
)
from app.ui_qt.design.widgets import (
    Card,
    build_header,
    make_button,
    remove_window_close_button,
    summary_chip,
)
from app.ui_qt.stats.common import combo_style
from app.ui_qt.student.cabinet import (
    StudentProfilePage,
    _body,
    _caption,
    _card_heading,
    _fmt_date,
    _grade_color,
    _progress,
    _skill_tooltip,
    _title,
    build_growth_card,
)
from app.ui_qt.theme import Theme


class ManualBadgesDialog(QDialog):
    """Выбор ручных достижений ученика."""

    def __init__(self, selected, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Достижения ученика")
        remove_window_close_button(self)
        self.resize(520, 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        layout.addWidget(_title("Что отметить?", 17))
        layout.addWidget(
            _caption(
                "Эти достижения не выдаются автоматически — их отмечает учитель."
            )
        )

        self.checks: dict[str, QCheckBox] = {}
        selected = set(selected or ())
        for badge in cabinet_rewards.MANUAL_BADGES:
            check = QCheckBox(f"{badge.title} — {badge.description}")
            check.setChecked(badge.key in selected)
            check.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_BODY}px; color: {Theme.TEXT_PRIMARY};"
                "background: transparent; padding: 3px 0;"
            )
            self.checks[badge.key] = check
            layout.addWidget(check)

        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = make_button("Отмена", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = make_button("Сохранить", "primary", "fa5s.check")
        save.clicked.connect(self.accept)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def selected_keys(self) -> list[str]:
        return [key for key, check in self.checks.items() if check.isChecked()]


class ClassGoalDialog(QDialog):
    """Общая цель класса на неделю."""

    def __init__(
        self,
        klass: str,
        goal: dict | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Цель класса {klass}")
        remove_window_close_button(self)
        self.resize(480, 300)
        self.removed = False
        goal = goal or {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        layout.addWidget(_title(f"Общая цель класса {klass}", 17))
        layout.addWidget(
            _caption(
                "Цель видят все ученики класса в кабинете. Считается за текущую "
                "неделю, с понедельника."
            )
        )

        layout.addWidget(_caption("Что считаем"))
        self.metric_combo = QComboBox()
        self.metric_combo.setStyleSheet(combo_style())
        self.metric_combo.addItem("Решённые задания", "solved")
        self.metric_combo.addItem("Пройденные тесты", "tests")
        metric = str(goal.get("metric") or "solved")
        self.metric_combo.setCurrentIndex(
            max(0, self.metric_combo.findData(metric))
        )
        layout.addWidget(self.metric_combo)

        layout.addWidget(_caption("Сколько за неделю"))
        self.target_spin = QSpinBox()
        self.target_spin.setRange(1, 999)
        try:
            self.target_spin.setValue(int(goal.get("target") or 20))
        except (TypeError, ValueError):
            self.target_spin.setValue(20)
        layout.addWidget(self.target_spin)

        layout.addWidget(_caption("Подпись (необязательно)"))
        self.title_edit = QLineEdit(str(goal.get("title") or ""))
        self.title_edit.setPlaceholderText("Например: Решить 100 заданий всем классом")
        self.title_edit.setMaxLength(80)
        layout.addWidget(self.title_edit)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        remove = make_button("Убрать цель", "danger", "fa5s.trash-alt")
        remove.clicked.connect(self._remove)
        buttons.addWidget(remove)
        buttons.addStretch()
        cancel = make_button("Отмена", "secondary")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = make_button("Сохранить", "primary", "fa5s.check")
        save.clicked.connect(self.accept)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _remove(self) -> None:
        self.removed = True
        self.accept()

    def values(self) -> tuple[str, int, str]:
        return (
            str(self.metric_combo.currentData() or "solved"),
            int(self.target_spin.value()),
            self.title_edit.text().strip(),
        )


class StudentCardDialog(QDialog):
    """Прогресс ученика и учительские действия в одном окне."""

    def __init__(
        self,
        student_id: int,
        parent: QWidget | None = None,
        filepath: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.student_id = int(student_id)
        self.filepath = filepath or _state.filepath
        self.db_path = os.path.join(self.filepath, "database.db")
        self.profile: StudentProfile | None = None

        self.setWindowTitle("Карточка ученика")
        remove_window_close_button(self)
        self.resize(1240, 850)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        self.setStyleSheet(f"QDialog {{ background-color: {Theme.BG_BASE}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        self.scroll.viewport().setStyleSheet("background: transparent;")
        root.addWidget(self.scroll)
        self.refresh()

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        profile = load_profile(self.student_id, self.filepath)
        if profile is None:
            QMessageBox.warning(
                self,
                "Ученик не найден",
                "Не удалось загрузить профиль: ученика нет в базе.",
            )
            self.reject()
            return
        self.profile = profile
        self._render(profile)

    def _render(self, profile: StudentProfile) -> None:
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 20)
        layout.setSpacing(14)

        layout.addWidget(self._build_header(profile))

        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(14)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(14)
        left.addWidget(self._build_level(profile))
        left.addWidget(build_growth_card(profile, for_teacher=True))
        left.addWidget(self._build_plant(profile))
        left.addWidget(self._build_goals(profile))
        left.addStretch(1)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(14)
        right.addWidget(self._build_skills(profile))
        right.addWidget(self._build_badges(profile))
        right.addWidget(self._build_recent(profile))
        right.addStretch(1)

        columns.addLayout(left, 5)
        columns.addLayout(right, 6)
        layout.addLayout(columns)
        layout.addStretch(1)

        old = self.scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.scroll.setWidget(content)

    # ---------------------------------------------------------------- blocks
    def _build_header(self, profile: StudentProfile) -> QWidget:
        header = build_header(
            profile.fio or "Ученик",
            f"{profile.klass} класс · {profile.xp_title}, уровень {profile.xp_level}",
            "fa5s.user-graduate",
        )
        xp_frame, _ = summary_chip("XP", str(profile.xp), Theme.PRIMARY)
        tests_frame, _ = summary_chip(
            "Тестов", str(profile.tests_total), Theme.SUCCESS
        )
        solved_frame, _ = summary_chip(
            "Заданий", str(profile.solved_total), Theme.WARNING
        )
        header.layout().addWidget(xp_frame)
        header.layout().addWidget(tests_frame)
        header.layout().addWidget(solved_frame)

        mail = make_button("Письмо", "secondary", "fa5s.envelope")
        mail.clicked.connect(self._send_message)
        header.layout().addWidget(mail)

        badges = make_button("Достижения", "secondary", "fa5s.medal")
        badges.clicked.connect(self._edit_badges)
        header.layout().addWidget(badges)

        goal = make_button("Цель класса", "secondary", "fa5s.bullseye")
        goal.setToolTip("Задать общую цель для всего класса на неделю")
        goal.clicked.connect(self._edit_class_goal)
        header.layout().addWidget(goal)

        refresh = make_button("", "ghost", "fa5s.sync-alt")
        refresh.setToolTip("Обновить данные")
        refresh.clicked.connect(self.refresh)
        header.layout().addWidget(refresh)

        close = make_button("Закрыть", "ghost")
        close.clicked.connect(self.accept)
        header.layout().addWidget(close)
        return header

    def _build_level(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(18, 14, 18, 14), spacing=10)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)

        badge = QLabel(str(profile.xp_level))
        badge.setFixedSize(52, 52)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY};"
            "border-radius: 16px; font-size: 24px; font-weight: bold;"
        )
        row.addWidget(badge)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        text.addWidget(
            _body(
                f"Уровень {profile.xp_level} · {profile.xp_title}",
                Theme.TEXT_PRIMARY,
                bold=True,
            )
        )
        text.addWidget(
            _progress(profile.xp_into, profile.xp_need, Theme.PRIMARY, 10)
        )
        text.addWidget(
            _caption(
                f"{profile.xp_into} / {profile.xp_need} XP до уровня "
                f"{profile.xp_level + 1} · всего {profile.xp} XP"
            )
        )
        row.addLayout(text, 1)

        mastered = summary_chip(
            "Навыков освоено",
            f"{profile.mastered_count}/{profile.skills_total}",
            Theme.INFO,
        )[0]
        row.addWidget(mastered)
        card.body.addLayout(row)
        return card

    def _build_plant(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=8)
        card.body.addWidget(
            _card_heading("Растение", "fa5s.seedling", "Мотивация ученика")
        )
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        image = QLabel()
        image.setFixedSize(90, 116)
        image.setAlignment(Qt.AlignCenter)
        image.setStyleSheet("background: transparent;")
        try:
            from app.ui.plant_images import generate
            from app.ui_qt.testing.common import pil_to_pixmap

            pixmap = pil_to_pixmap(generate(profile.plant_stage))
            if not pixmap.isNull():
                image.setPixmap(
                    pixmap.scaled(
                        90, 116, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                )
        except Exception:
            image.setText("🌱")
        row.addWidget(image)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        text.addWidget(
            _body(profile.plant_name or "Безымянное растение", bold=True)
        )
        stage_name = "Семечко"
        try:
            from app.ui.plant_images import get_stage_name

            stage_name = get_stage_name(max(0, min(7, profile.plant_stage)))
        except Exception:
            pass
        pot = cabinet_rewards.POT_BY_KEY.get(
            profile.plant_pot,
            cabinet_rewards.POT_BY_KEY[cabinet_rewards.DEFAULT_POT],
        )
        text.addWidget(
            _caption(f"{stage_name} · стадия {profile.plant_stage} из 7 · {pot.title}")
        )
        text.addStretch(1)
        row.addLayout(text, 1)
        card.body.addLayout(row)
        return card

    def _build_goals(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=10)
        card.body.addWidget(
            _card_heading("Цели недели", "fa5s.bullseye", "С понедельника по сегодня")
        )
        if not profile.goals:
            card.body.addWidget(_caption("Целей пока нет."))
            return card
        for goal in profile.goals:
            block = QWidget()
            block.setStyleSheet("background: transparent;")
            layout = QVBoxLayout(block)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(4)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(_body(goal.title, Theme.TEXT_PRIMARY), 1)
            row.addWidget(
                _caption(
                    f"{goal.done} / {goal.target}",
                    Theme.SUCCESS if goal.complete else Theme.TEXT_TERTIARY,
                ),
                alignment=Qt.AlignRight,
            )
            layout.addLayout(row)
            color = Theme.SUCCESS if goal.complete else Theme.PRIMARY
            layout.addWidget(_progress(goal.done, goal.target, color))
            if goal.hint:
                layout.addWidget(_caption(goal.hint))
            card.body.addWidget(block)
        return card

    def _build_skills(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=9)
        card.body.addWidget(
            _card_heading(
                "Карта навыков",
                "fa5s.brain",
                "Средняя освоенность всех микронавыков по номеру задания",
            )
        )
        if not profile.skills or not profile.raw_skills:
            card.body.addWidget(_caption("Навыки ещё не сформированы."))
            return card

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        for row, skill in enumerate(profile.skills):
            tooltip = _skill_tooltip(skill)
            name = QLabel(f"Задание {skill.task_type}")
            name.setFixedWidth(112)
            name.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: "
                f"{Theme.TEXT_SECONDARY}; background: transparent;"
            )
            color = Theme.SUCCESS if skill.mastered else Theme.PRIMARY
            bar = _progress(skill.percent, 100, color)
            value = QLabel(f"{skill.percent}%")
            value.setFixedWidth(76)
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            value.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
                f"color: {color}; background: transparent;"
            )
            count = QLabel(f"{skill.mastered_count} из {skill.skill_count}")
            count.setFixedWidth(84)
            count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            count.setStyleSheet(
                f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: "
                f"{Theme.TEXT_TERTIARY}; background: transparent;"
            )
            grid.addWidget(name, row, 0)
            grid.addWidget(bar, row, 1)
            grid.addWidget(value, row, 2)
            grid.addWidget(count, row, 3)
            for widget in (name, bar, value, count):
                widget.setToolTip(tooltip)
        card.body.addLayout(grid)
        card.body.addWidget(
            _caption(
                "Процент — средняя освоенность всех микронавыков номера. "
                "«4 из 9» — сколько освоено (85% и выше). "
                "Зелёное — все микронавыки освоены; наведи на строку, "
                "чтобы увидеть список и приоритеты."
            )
        )
        return card

    def _build_badges(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=8)
        earned = sum(1 for badge in profile.badges if badge.earned)
        card.body.addWidget(
            _card_heading(
                "Достижения",
                "fa5s.medal",
                f"Получено {earned} из {len(profile.badges)}",
            )
        )
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        columns = 3
        for index, badge in enumerate(profile.badges):
            grid.addWidget(
                StudentProfilePage._badge_chip(badge),
                index // columns,
                index % columns,
            )
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        card.body.addWidget(holder)
        return card

    def _build_recent(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=8)
        card.body.addWidget(
            _card_heading("Последние тесты", "fa5s.history", "Дата, результат и оценка")
        )
        if not profile.recent_tests:
            card.body.addWidget(_caption("Пока нет пройденных тестов."))
            return card
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        for column, title in enumerate(("Дата", "Результат", "Оценка", "Время")):
            label = _caption(title)
            label.setAlignment(
                Qt.AlignLeft if column == 0 else Qt.AlignRight | Qt.AlignVCenter
            )
            grid.addWidget(label, 0, column)
        for row, test in enumerate(profile.recent_tests, start=1):
            cells = (
                _body(_fmt_date(test.date), Theme.TEXT_PRIMARY),
                _body(f"{test.score} / {test.total}", Theme.TEXT_PRIMARY, bold=True),
                _body(str(test.grade or "—"), _grade_color(test.grade), bold=True),
                _body(test.duration or "—", Theme.TEXT_TERTIARY),
            )
            for column, cell in enumerate(cells):
                cell.setAlignment(
                    Qt.AlignLeft if column == 0 else Qt.AlignRight | Qt.AlignVCenter
                )
                grid.addWidget(cell, row, column)
        card.body.addLayout(grid)
        return card

    # --------------------------------------------------------------- actions
    def _send_message(self) -> None:
        profile = self.profile
        if profile is None:
            return
        text, ok = QInputDialog.getMultiLineText(
            self,
            "Письмо ученику",
            f"Сообщение для {profile.fio} ({profile.klass}):",
        )
        if not ok or not text.strip():
            return
        try:
            MessageManager(self.db_path).send_message(
                student_id=self.student_id,
                sender_type="teacher",
                message_text=text.strip(),
                sender_id=None,
            )
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось отправить письмо:\n{ex}"
            )
            return
        QMessageBox.information(
            self,
            "Отправлено",
            "Письмо отправлено. Ученик увидит его в кабинете «Мой прогресс».",
        )

    def _edit_badges(self) -> None:
        profile = self.profile
        if profile is None:
            return
        prefs = cabinet_rewards.load_prefs(self.filepath)
        current = cabinet_rewards.student_prefs(prefs, self.student_id)
        dialog = ManualBadgesDialog(current["manual_badges"], self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            cabinet_rewards.set_manual_badges(
                self.filepath, self.student_id, dialog.selected_keys()
            )
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить достижения:\n{ex}"
            )
            return
        self.refresh()

    def _edit_class_goal(self) -> None:
        profile = self.profile
        if profile is None or not profile.klass:
            return
        goal = cabinet_rewards.class_goal(self.filepath, profile.klass)
        dialog = ClassGoalDialog(profile.klass, goal, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            if dialog.removed:
                cabinet_rewards.set_class_goal(
                    self.filepath, profile.klass, metric="solved", target=0
                )
            else:
                metric, target, title = dialog.values()
                cabinet_rewards.set_class_goal(
                    self.filepath,
                    profile.klass,
                    metric=metric,
                    target=target,
                    title=title,
                )
        except Exception as ex:  # noqa: BLE001
            QMessageBox.critical(
                self, "Ошибка", f"Не удалось сохранить цель класса:\n{ex}"
            )
            return
        self.refresh()


__all__ = ["StudentCardDialog"]
