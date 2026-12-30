"""Страница «Мой прогресс»: уровень, цели, навыки, растение и почта.

Кабинет не является защищённым аккаунтом: это открытый профиль, который
ученик открывает по классу и ФИО. Всё содержимое считается из базы на чтении.
"""

from __future__ import annotations

from datetime import date

import qtawesome as qta

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QPropertyAnimation,
    Qt,
    Signal,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import _state
from app.core import cabinet_rewards, eggs as egg_registry, plant_progress, teacher_tests_repo
from app.core.skill_priority import priority_coefficient
from app.core.student_profile_repo import (
    SkillGroup,
    StudentProfile,
    load_profile,
)
from app.testing.adaptive_variant import FOCUS_SKILL_MIN
from app.ui_qt import plant_images
from app.ui_qt.design.widgets import (
    Card,
    build_header,
    make_button,
    page_background,
    summary_chip,
)
from app.ui_qt.eggs_ui import ClickEgg, EggSparkle, EggToast
from app.ui_qt.help.links import help_button
from app.ui_qt.stats.common import combo_style
from app.ui_qt.student.plant_garden import build_garden, tests_left_text
from app.ui_qt.theme import Theme
from app.ui_qt import new_year as ui_new_year
from app.ui_qt.new_year_tree import ORNAMENT_SPOTS, NewYearTreeWidget


def _caption(text: str, color: str | None = None) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    # Цвет по умолчанию берём на вызове, а не в сигнатуре: иначе он
    # запоминается при импорте модуля и не меняется вместе с темой.
    color = color or Theme.TEXT_TERTIARY
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_CAPTION}px; color: {color};"
        "background: transparent;"
    )
    return label


def _body(text: str, color: str | None = None, bold: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    weight = "600" if bold else "400"
    color = color or Theme.TEXT_SECONDARY
    label.setStyleSheet(
        f"font-size: {Theme.FONT_SIZE_BODY}px; color: {color}; font-weight: {weight};"
        "background: transparent;"
    )
    return label


def _title(text: str, size: int = 15) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: {size}px; font-weight: bold; color: {Theme.TEXT_PRIMARY};"
        "background: transparent;"
    )
    return label


def _progress(value: int, maximum: int, color: str, height: int = 8) -> QProgressBar:
    bar = QProgressBar()
    bar.setRange(0, max(1, int(maximum)))
    bar.setValue(max(0, min(int(maximum), int(value))))
    bar.setTextVisible(False)
    bar.setFixedHeight(height)
    bar.setStyleSheet(
        "QProgressBar {"
        f" background-color: {Theme.BORDER}; border: none; border-radius: {height // 2}px;"
        "}"
        "QProgressBar::chunk {"
        f" background-color: {color}; border-radius: {height // 2}px;"
        "}"
    )
    return bar


def _animate_value(bar: QProgressBar, value: int, duration: int = 650) -> None:
    """Плавно заполняет прогресс-бар от нуля до значения."""
    target = max(0, min(bar.maximum(), int(value)))
    if target <= 0:
        bar.setValue(target)
        return
    bar.setValue(0)
    animation = QPropertyAnimation(bar, b"value", bar)
    animation.setDuration(duration)
    animation.setStartValue(0)
    animation.setEndValue(target)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.start(QAbstractAnimation.DeleteWhenStopped)


def _skill_tooltip(skill: SkillGroup) -> str:
    """Подсказка по всем микронавыкам номера задания."""
    lines = [
        f"Задание №{skill.task_type} · освоено "
        f"{skill.mastered_count} из {skill.skill_count}"
    ]
    if skill.items:
        lines.append("")
        for item in sorted(skill.items, key=lambda entry: (entry.value, entry.name)):
            name = item.name or f"Навык {item.skill_id}"
            priority = f" · {item.priority}" if item.priority else ""
            lines.append(f"{item.marker} {name} — {item.percent}%{priority}")
        lines.append("")
        lines.append("✓ освоен · • в процессе · ○ не начат")
    return "\n".join(lines)


def _card_heading(
    text: str, icon: str, hint: str = "", action: QWidget | None = None
) -> QWidget:
    block = QWidget()
    block.setStyleSheet("background: transparent;")
    layout = QVBoxLayout(block)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    badge = QLabel()
    badge.setFixedSize(26, 26)
    badge.setAlignment(Qt.AlignCenter)
    badge.setStyleSheet(
        f"background-color: {Theme.PRIMARY_LIGHT}; border-radius: 8px;"
    )
    try:
        badge.setPixmap(qta.icon(icon, color=Theme.PRIMARY).pixmap(14, 14))
    except Exception:
        pass
    row.addWidget(badge)
    row.addWidget(_title(text))
    row.addStretch()
    if action is not None:
        row.addWidget(action)
    layout.addLayout(row)
    if hint:
        layout.addWidget(_caption(hint))
    return block


def _fmt_date(raw: str) -> str:
    try:
        return date.fromisoformat(str(raw)[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return str(raw or "—")


def _grade_color(grade: int) -> str:
    if grade >= 5:
        return Theme.SUCCESS
    if grade == 4:
        return Theme.PRIMARY
    if grade == 3:
        return Theme.WARNING
    return Theme.DANGER


def build_growth_card(
    profile: StudentProfile, *, for_teacher: bool = False
) -> QWidget:
    """Карточка прироста: место в классе и изменение точности."""
    card = Card(margins=(18, 14, 18, 14), spacing=8)
    card.body.addWidget(
        _card_heading(
            "Прирост ученика" if for_teacher else "Твой прирост",
            "fa5s.chart-line",
            "Сравниваем последние тесты с предыдущими — частота тестов не важна",
        )
    )

    growth = profile.growth
    if growth is None or not growth.has_place:
        if for_teacher:
            text = "Пока не с чем сравнивать: нужно минимум два теста."
        elif growth is not None and growth.total_tests == 0:
            text = "Пройди первый тест — и здесь появится твой прирост."
        elif growth is not None and growth.total_tests == 1:
            text = "Первый тест уже есть. Второй — и можно считать прирост."
        else:
            text = "Пройди ещё пару тестов, чтобы сравнить результаты."
        card.body.addWidget(_body(text, Theme.TEXT_PRIMARY, bold=True))
        card.body.addWidget(
            _caption(
                "Прирост — это не общий балл. Он показывает, насколько "
                "лучше ученик решает задания по сравнению с прошлыми тестами."
                if for_teacher
                else "Прирост — это не общий балл. Он показывает, насколько "
                "лучше ты решаешь задания по сравнению с прошлыми тестами."
            )
        )
        return card

    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(14)

    if growth.score > 0:
        color = Theme.SUCCESS
    elif growth.score < 0:
        color = Theme.WARNING
    else:
        color = Theme.TEXT_SECONDARY
    score = QLabel(growth.score_text)
    score.setStyleSheet(
        f"font-size: 32px; font-weight: bold; color: {color};"
        "background: transparent;"
    )
    row.addWidget(score)

    text = QVBoxLayout()
    text.setContentsMargins(0, 0, 0, 0)
    text.setSpacing(2)
    klass_name = f" {profile.klass}" if profile.klass else ""
    if growth.rated >= 2:
        place = (
            f"{growth.place} место из {growth.rated} "
            f"в рейтинге{klass_name}"
        )
    else:
        place = "Первый результат в классе"
    text.addWidget(_body(place, Theme.TEXT_PRIMARY, bold=True))
    if growth.reliable:
        period = ""
        if growth.first_date and growth.last_date:
            period = (
                f" · {_fmt_date(growth.first_date)} — "
                f"{_fmt_date(growth.last_date)}"
            )
        text.addWidget(_caption(f"По последним {growth.tests} тестам{period}"))
    else:
        text.addWidget(
            _caption("Предварительно: для точной картины нужно ещё пару тестов")
        )
    row.addLayout(text, 1)

    if growth.class_size and growth.rated < growth.class_size:
        waiting = growth.class_size - growth.rated
        row.addWidget(
            _caption(
                f"ещё {waiting} без двух тестов",
                Theme.TEXT_TERTIARY,
            ),
            alignment=Qt.AlignRight,
        )
    card.body.addLayout(row)
    card.body.addWidget(
        _caption(
            "Считаем прирост доли решённых заданий, а не общий балл. "
            "Один-два теста в неделю — нормальный темп."
        )
    )
    return card


class StudentProfilePage(QWidget):
    """Кабинет одного ученика. Пересобирается при смене профиля."""

    logout_requested = Signal()
    login_requested = Signal()
    start_test_requested = Signal()
    #: Личный вариант учителя: словарь варианта из teacher_tests.json.
    teacher_test_requested = Signal(dict)
    #: 0 — разминка из нескольких слабых заданий, >0 — тренировка номера задания.
    practice_requested = Signal(int)
    #: Целевая тренировка одного микронавыка: пять заданий на его закрепление.
    skill_practice_requested = Signal(int)
    practice_mistakes_requested = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        page_background(self)
        self._profile: StudentProfile | None = None
        self._chat_window = None
        #: Открытое окно «Разбор теста»: держим ссылку, иначе немодальное
        #: окно сразу уничтожается сборщиком мусора и не появляется.
        self._review_window: QWidget | None = None
        self._content: QWidget | None = None
        #: Карточка достижений и её колонка: находка пасхалки обновляет
        #: только их, не пересобирая всю страницу.
        self._badges_card: QWidget | None = None
        self._right_column: QVBoxLayout | None = None
        #: Горшок растения: над ним вспыхивает салют пасхалки.
        self._pot_holder: QWidget | None = None
        self._pot_sparkle: EggSparkle | None = None
        #: Плашка о находке пасхалки.
        self._egg_toast: EggToast | None = None

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)

        # Шапка с ФИО и кнопками не должна уезжать при прокрутке: держим
        # её над областью прокрутки, а не внутри неё.
        self._header_host = QWidget()
        self._header_host.setStyleSheet("background: transparent;")
        self._header_layout = QVBoxLayout(self._header_host)
        self._header_layout.setContentsMargins(20, 18, 20, 0)
        self._header_layout.setSpacing(0)
        self._header: QWidget | None = None
        self._root.addWidget(self._header_host)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._root.addWidget(self._scroll)

        try:
            from app.ui_qt.bridge import app_bridge

            app_bridge.effects_changed.connect(self._on_effects_changed)
        except Exception:  # noqa: BLE001 — украшение не важнее кабинета
            pass

        self._render_empty()

    # ------------------------------------------------------------- украшения
    def _on_effects_changed(self) -> None:
        """Администратор сменил оформление — собираем кабинет заново."""
        if self._profile is not None:
            self._render()

    def _on_egg_found(self, key: str) -> None:
        """Запоминает найденную пасхалку и обновляет достижения.

        Страницу целиком не пересобираем: у звезды в этот момент играет
        сияние, у горшка — салют, а полная перерисовка оборвала бы их и
        отбросила прокрутку наверх. Меняется только карточка достижений.
        """
        profile = self._profile
        egg = egg_registry.EGG_BY_KEY.get(key)
        if profile is None or egg is None:
            return
        if not egg_registry.mark_found(_state.filepath, profile.student_id, key):
            return
        self._show_egg_toast(
            f"Пасхалка найдена: «{egg.title}»",
            "Достижение уже в кабинете «Мой прогресс».",
        )
        if key == "pot":
            self._play_pot_sparkle()
        self.refresh_achievements()

    def _show_egg_toast(self, title: str, subtitle: str) -> None:
        """Показывает плашку о находке поверх кабинета."""
        toast = self._egg_toast
        if toast is None:
            toast = EggToast(self)
            self._egg_toast = toast
        toast.show_message(title, subtitle)
        toast.raise_()

    def _play_pot_sparkle(self) -> None:
        """Салют над горшком: у растения нет собственной анимации."""
        holder = self._pot_holder
        if holder is None:
            return
        sparkle = self._pot_sparkle
        if sparkle is None or sparkle.parent() is not holder:
            sparkle = EggSparkle(holder, color=Theme.SUCCESS)
            self._pot_sparkle = sparkle
        sparkle.setGeometry(holder.rect())
        sparkle.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        toast = self._egg_toast
        if toast is not None and toast.isVisible():
            toast.reposition()
            toast.raise_()

    def refresh_achievements(self) -> None:
        """Перечитывает профиль и обновляет только карточку достижений."""
        profile = self._profile
        if profile is None:
            return
        fresh = load_profile(profile.student_id, _state.filepath)
        if fresh is None:
            return
        old = self._badges_card
        column = self._right_column
        if old is None or column is None:
            return
        self._profile = fresh
        card = self._build_badges(fresh)
        column.replaceWidget(old, card)
        old.setParent(None)
        old.deleteLater()

    # ---------------------------------------------------------------- profile
    @property
    def profile(self) -> StudentProfile | None:
        return self._profile

    def set_profile(self, profile: StudentProfile) -> None:
        self._profile = profile
        self._render()

    def clear_profile(self) -> None:
        self._close_chat()
        self._close_review()
        self._profile = None
        self._render_empty()

    def refresh(self) -> None:
        if self._profile is None:
            return
        profile = load_profile(self._profile.student_id, _state.filepath)
        if profile is not None:
            self.set_profile(profile)

    def has_open_dialog(self) -> bool:
        return (
            self._chat_window is not None
            and self._chat_window.isVisible()
        ) or (
            self._review_window is not None
            and self._review_window.isVisible()
        )

    def _close_review(self) -> None:
        window = self._review_window
        self._review_window = None
        if window is not None:
            try:
                window.close()
            except RuntimeError:
                # Окно уже уничтожено вместе с родителем.
                pass

    # ----------------------------------------------------------------- render
    def _render_empty(self) -> None:
        self._set_header(
            build_header(
                "Мой прогресс",
                "Уровень, навыки и цели — по классу и ФИО, без пароля",
                "fa5s.user-graduate",
            )
        )
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 14, 20, 18)
        layout.setSpacing(14)

        card = Card(margins=(24, 22, 24, 22), spacing=12)
        card.body.addWidget(_title("Кабинет не открыт", 18))
        card.body.addWidget(
            _body(
                "Выбери себя в списке — и увидишь свой уровень, карту навыков "
                "и письма учителя."
            )
        )
        login = make_button(
            "Выбрать ученика", "primary", "fa5s.user-graduate",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        login.clicked.connect(lambda _checked=False: self.login_requested.emit())
        card.body.addWidget(login, alignment=Qt.AlignLeft)
        layout.addWidget(card)
        layout.addStretch(1)
        self._set_content(content)

    def _render(self) -> None:
        profile = self._profile
        if profile is None:
            self._render_empty()
            return

        # Старые ссылки указывают на виджеты, которые сейчас будут удалены.
        self._badges_card = None
        self._right_column = None
        self._pot_holder = None
        self._pot_sparkle = None

        self._set_header(self._build_header(profile))

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 14, 20, 20)
        layout.setSpacing(14)

        layout.addWidget(self._build_level(profile))
        layout.addWidget(self._build_growth(profile))
        layout.addWidget(self._build_today(profile))
        teacher_card = self._build_teacher_variants(profile)
        if teacher_card is not None:
            layout.addWidget(teacher_card)
        layout.addWidget(self._build_cta(profile))

        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(14)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(14)
        tree = self._build_ny_tree(profile)
        if tree is not None:
            left.addWidget(tree)
        left.addWidget(self._build_plant(profile))
        left.addWidget(self._build_goals(profile))
        left.addStretch(1)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(14)
        self._right_column = right
        focus = self._build_focus(profile)
        if focus is not None:
            right.addWidget(focus)
        right.addWidget(self._build_skills(profile))
        right.addWidget(self._build_badges(profile))
        right.addWidget(self._build_recent(profile))
        right.addStretch(1)

        columns.addLayout(left, 5)
        columns.addLayout(right, 6)
        layout.addLayout(columns)
        layout.addStretch(1)

        self._set_content(content)

    def _set_header(self, header: QWidget) -> None:
        """Заменяет фиксированную шапку над областью прокрутки."""
        old = self._header
        if old is not None:
            self._header_layout.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        self._header = header
        self._header_layout.addWidget(header)

    def _set_content(self, content: QWidget) -> None:
        old = self._scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self._content = content
        self._scroll.setWidget(content)

    # ----------------------------------------------------------------- blocks
    def _build_header(self, profile: StudentProfile) -> QWidget:
        subtitle = (
            f"{profile.klass} класс · {profile.xp_title}, уровень {profile.xp_level}"
            if profile.klass
            else f"{profile.xp_title}, уровень {profile.xp_level}"
        )
        header = build_header(profile.fio or "Ученик", subtitle, "fa5s.user-graduate")

        xp_frame, _ = summary_chip("XP всего", str(profile.xp), Theme.PRIMARY)
        tests_frame, _ = summary_chip("Тестов", str(profile.tests_total), Theme.SUCCESS)
        practice_frame, _ = summary_chip(
            "Тренировок", str(profile.practice_total), Theme.INFO
        )
        solved_frame, _ = summary_chip(
            "Заданий", str(profile.solved_total), Theme.WARNING
        )
        header.layout().addWidget(xp_frame)
        header.layout().addWidget(tests_frame)
        header.layout().addWidget(practice_frame)
        header.layout().addWidget(solved_frame)

        header.layout().addWidget(
            help_button(
                "cabinet",
                "Справка: как читать «Мой прогресс»",
                parent=self,
            )
        )

        refresh = make_button("Обновить", "ghost", "fa5s.sync-alt")
        refresh.clicked.connect(self.refresh)
        header.layout().addWidget(refresh)

        logout = make_button("Выйти", "secondary", "fa5s.sign-out-alt")
        logout.clicked.connect(lambda _checked=False: self.logout_requested.emit())
        header.layout().addWidget(logout)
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
        xp_bar = _progress(profile.xp_into, profile.xp_need, Theme.PRIMARY, 10)
        _animate_value(xp_bar, profile.xp_into)
        text.addWidget(xp_bar)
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

    def _build_growth(self, profile: StudentProfile) -> QWidget:
        return build_growth_card(profile)

    def _build_today(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(18, 14, 18, 14), spacing=8)
        card.body.addWidget(
            _card_heading(
                "План на сегодня",
                "fa5s.bolt",
                "Короткие шаги, которые дадут больше всего",
            )
        )
        actions = self._today_actions(profile)
        if not actions:
            card.body.addWidget(
                _body(
                    "Все цели недели выполнены — отличная работа!",
                    Theme.SUCCESS,
                    bold=True,
                )
            )
            rest = make_button("Пройти тест", "secondary", "fa5s.play", height=30)
            rest.clicked.connect(lambda: self.start_test_requested.emit())
            card.body.addWidget(rest, alignment=Qt.AlignLeft)
            return card

        for index, (icon, text, button_text, callback, hint) in enumerate(
            actions, start=1
        ):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            mark = QLabel(str(index))
            mark.setFixedSize(24, 24)
            mark.setAlignment(Qt.AlignCenter)
            mark.setStyleSheet(
                f"background-color: {Theme.PRIMARY_LIGHT}; color: {Theme.PRIMARY};"
                "border-radius: 12px; font-size: 12px; font-weight: bold;"
            )
            row.addWidget(mark)
            icon_label = QLabel()
            icon_label.setFixedSize(16, 16)
            try:
                icon_label.setPixmap(
                    qta.icon(icon, color=Theme.PRIMARY).pixmap(13, 13)
                )
            except Exception:
                pass
            row.addWidget(icon_label)
            # Подпись под названием объясняет, что именно произойдёт по
            # кнопке: сколько заданий и попадёт ли результат в журнал.
            label_box = QVBoxLayout()
            label_box.setContentsMargins(0, 0, 0, 0)
            label_box.setSpacing(2)
            label_box.addWidget(_body(text, Theme.TEXT_PRIMARY))
            if hint:
                label_box.addWidget(_caption(hint))
            row.addLayout(label_box, 1)
            button = make_button(button_text, "ghost", height=30)
            button.clicked.connect(
                lambda _checked=False, cb=callback: cb()
            )
            row.addWidget(button)
            card.body.addLayout(row)
        return card

    def _today_actions(self, profile: StudentProfile) -> list[tuple]:
        """До трёх действий: почта, слабое задание, ближайшая цель.

        Элемент кортежа — ``(иконка, заголовок, кнопка, обработчик,
        подпись)``. Подпись коротко объясняет ученику, что произойдёт по
        кнопке: сколько заданий и попадёт ли результат в журнал.
        """
        actions: list[tuple] = []
        if profile.unread_messages:
            actions.append(
                (
                    "fa5s.envelope",
                    f"Ответить на письмо учителя ({profile.unread_messages})",
                    "Открыть почту",
                    self._open_mail,
                    "Непрочитанные сообщения от учителя",
                )
            )

        weak = (
            max(profile.skills, key=lambda item: (item.urgency, -item.value))
            if profile.skills
            else None
        )
        if weak is not None and not weak.mastered:
            actions.append(
                (
                    "fa5s.dumbbell",
                    f"Подтянуть задание №{weak.task_type}: {weak.percent}% · "
                    f"освоено {weak.mastered_count} из {weak.skill_count}",
                    "Потренировать",
                    lambda task_type=weak.task_type: (
                        self.practice_requested.emit(task_type)
                    ),
                    f"3 задания №{weak.task_type} — без оценки, "
                    "навыки и XP растут",
                )
            )

        incomplete = next(
            (goal for goal in profile.goals if not goal.complete), None
        )
        if incomplete is not None:
            left = max(0, incomplete.target - incomplete.done)
            test_hint = "Полный тест 1–10 — с оценкой в журнал"
            due_count = len(getattr(profile, "due_skills", None) or ())
            practice_hint = (
                "3 задания по самым важным номерам — без оценки, "
                "навыки и XP растут"
            )
            if due_count:
                practice_hint = (
                    f"Сначала повторение по расписанию ({due_count}) и добор "
                    "по слабым номерам — без оценки, навыки и XP растут"
                )
            if incomplete.kind == "tests" or incomplete.key == "week_tests":
                callback = lambda: self.start_test_requested.emit()
                button_text = "Пройти тест"
                hint = test_hint
            elif incomplete.kind == "practices" or incomplete.key == "week_practices":
                callback = lambda: self.practice_requested.emit(0)
                button_text = "Разминка"
                hint = practice_hint
            elif incomplete.kind == "solved" or incomplete.key in (
                "week_tasks",
                "weak",
            ):
                callback = lambda: self.practice_requested.emit(0)
                button_text = "Разминка"
                hint = practice_hint
            else:
                callback = lambda: self.start_test_requested.emit()
                button_text = "К цели"
                hint = test_hint
            actions.append(
                (
                    "fa5s.bullseye",
                    f"{incomplete.title} — осталось {left}",
                    button_text,
                    callback,
                    hint,
                )
            )

        if profile.tests_total == 0:
            actions.insert(
                0,
                (
                    "fa5s.play",
                    "Первый тест подберёт задания под твой уровень",
                    "Пройти тест",
                    lambda: self.start_test_requested.emit(),
                    "Полный тест 1–10 — с оценкой в журнал",
                ),
            )

        if profile.xp_left <= 100 and len(actions) < 3:
            actions.append(
                (
                    "fa5s.arrow-up",
                    f"До уровня {profile.xp_level + 1} — {profile.xp_left} XP",
                    "Пройти тест",
                    lambda: self.start_test_requested.emit(),
                    "Полный тест 1–10 — с оценкой в журнал",
                )
            )

        unique: list[tuple] = []
        seen: set[str] = set()
        for action in actions:
            if action[1] in seen:
                continue
            seen.add(action[1])
            unique.append(action)
        return unique[:3]

    def _build_teacher_variants(self, profile: StudentProfile) -> QWidget | None:
        """Личные варианты учителя: ученик решает их как обычный тест."""
        try:
            tests = teacher_tests_repo.list_student_teacher_tests(
                getattr(_state, "filepath", ""), profile.student_id
            )
        except Exception:  # noqa: BLE001 — файл вариантов не важнее кабинета
            tests = []
        if not tests:
            return None
        # Активные варианты выше: отложенные уходят вниз, но остаются видны.
        tests.sort(key=lambda test: bool(test.get("postponed")))

        card = Card(margins=(18, 14, 18, 14), spacing=10)
        card.body.addWidget(
            _card_heading(
                "Варианты от учителя",
                "fa5s.clipboard-list",
                "Личные задания: оценка и микронавыки сохранятся как в обычном тесте",
            )
        )
        for test in tests:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)

            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(3)
            text.addWidget(
                _body(
                    str(test.get("title") or "Вариант учителя"),
                    Theme.TEXT_PRIMARY,
                    bold=True,
                )
            )

            count = len(test.get("images") or test.get("tasks") or [])
            completion = teacher_tests_repo.student_completion(
                test, profile.student_id
            )
            if completion:
                score = int(completion.get("score") or 0)
                total = int(completion.get("total") or 0)
                grade = completion.get("grade") or "—"
                details = f"Пройден {_fmt_date(completion.get('date'))} · "
                details += f"оценка {grade}"
                if total:
                    details += f" · {score} из {total}"
                text.addWidget(_caption(details, Theme.SUCCESS))
            else:
                created = str(test.get("created_at") or "")[:10]
                text.addWidget(
                    _caption(
                        f"{count} заданий"
                        + (f" · от {_fmt_date(created)}" if created else "")
                    )
                )
                if bool(test.get("postponed")):
                    text.addWidget(
                        _caption("Отложено — можно пройти позже", Theme.WARNING)
                    )
            row.addLayout(text, 1)

            if completion:
                done = QLabel("✓ Пройден")
                done.setStyleSheet(
                    f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
                    f"color: {Theme.SUCCESS}; background: transparent;"
                )
                row.addWidget(done, alignment=Qt.AlignRight | Qt.AlignVCenter)
            else:
                postponed = bool(test.get("postponed"))
                postpone_btn = make_button(
                    "Вернуть" if postponed else "Отложить",
                    "ghost",
                    "fa5s.undo" if postponed else "fa5s.clock",
                    height=32,
                )
                postpone_btn.setToolTip(
                    "Вернуть вариант в работу"
                    if postponed
                    else "Отложить прохождение на потом"
                )
                postpone_btn.clicked.connect(
                    lambda _checked=False, item=dict(test), flag=not postponed: (
                        self._toggle_teacher_test_postponed(item, flag)
                    )
                )
                row.addWidget(postpone_btn)

                run_btn = make_button(
                    "Пройти", "primary", "fa5s.play", height=32
                )
                run_btn.setMinimumWidth(120)
                run_btn.setToolTip(
                    "Открыть вариант учителя. После сдачи оценка и "
                    "микронавыки сохранятся как у обычного теста."
                )
                run_btn.clicked.connect(
                    lambda _checked=False, item=dict(test): (
                        self.teacher_test_requested.emit(item)
                    )
                )
                row.addWidget(run_btn)

            card.body.addLayout(row)
        card.body.addWidget(
            _caption(
                "Этот вариант выдал учитель. Его задания не подбираются "
                "автоматически, а результат попадает в журнал."
            )
        )
        return card

    def _toggle_teacher_test_postponed(
        self, test: dict, postponed: bool
    ) -> None:
        """Откладывает прохождение личного варианта или возвращает его."""
        try:
            teacher_tests_repo.set_teacher_test_postponed(
                getattr(_state, "filepath", ""),
                str(test.get("id", "")),
                postponed,
            )
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Не удалось изменить вариант",
                f"Файл вариантов не изменён:\n{exc}",
            )
            return
        self.refresh()

    def _build_cta(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(20, 16, 20, 16), spacing=10)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        text.addWidget(_title("Быстрые действия"))
        text.addWidget(_body(self._next_step_text(profile)))
        text.addStretch(1)
        row.addLayout(text, 1)

        actions = QVBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        test_btn = make_button(
            "Пройти тест", "primary", "fa5s.play",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        test_btn.setMinimumWidth(180)
        test_btn.clicked.connect(lambda _checked=False: self.start_test_requested.emit())
        actions.addWidget(test_btn)

        due_count = len(getattr(profile, "due_skills", None) or ())
        warmup_text = "Разминка · 3 задания"
        if due_count:
            warmup_text = f"Разминка · 3 задания · повторение: {min(due_count, 3)}"
        warmup_btn = make_button(
            warmup_text, "secondary", "fa5s.dumbbell",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        warmup_btn.setMinimumWidth(180)
        if due_count:
            warmup_btn.setToolTip(
                f"Пора повторить: {due_count}. Задания на повторение по "
                "расписанию уже включены в разминку. В журнал не записывается, "
                "но навыки и растение растут."
            )
        else:
            warmup_btn.setToolTip(
                "Короткая тренировка по слабым заданиям. В журнал не записывается, "
                "но навыки и растение растут."
            )
        warmup_btn.clicked.connect(
            lambda _checked=False: self.practice_requested.emit(0)
        )
        actions.addWidget(warmup_btn)

        mail_text = "Почта"
        if profile.unread_messages:
            mail_text = f"Почта · {profile.unread_messages} новых"
        mail_btn = make_button(
            mail_text, "secondary", "fa5s.envelope",
            height=Theme.CONTROL_HEIGHT_LG,
        )
        mail_btn.setMinimumWidth(180)
        mail_btn.setToolTip(
            "Переписка с учителем видна тому, кто открыл кабинет на этом компьютере."
        )
        mail_btn.clicked.connect(self._open_mail)
        actions.addWidget(mail_btn)
        row.addLayout(actions)

        card.body.addLayout(row)
        card.body.addWidget(
            _caption(
                "Кабинет открыт без пароля. Переписку с учителем видит тот, "
                "кто открыл профиль."
            )
        )
        return card

    def _next_step_text(self, profile: StudentProfile) -> str:
        parts: list[str] = []
        if profile.tests_total == 0:
            parts.append("Начни с первого теста — задания подберутся под твой уровень.")
        else:
            parts.append(
                f"До уровня {profile.xp_level + 1} — {profile.xp_left} XP."
            )
        due_count = len(getattr(profile, "due_skills", None) or ())
        if due_count:
            parts.append(
                f"Пора повторить: {due_count} — задания на повторение уже в разминке."
            )
        weak = (
            max(profile.skills, key=lambda item: (item.urgency, -item.value))
            if profile.skills
            else None
        )
        if weak is not None:
            if weak.mastered:
                parts.append("Все микронавыки освоены — можно закреплять результат.")
            elif due_count:
                parts.append(
                    f"Дальше в разминке — задание №{weak.task_type} "
                    f"({weak.percent}%, освоено {weak.mastered_count} из "
                    f"{weak.skill_count})."
                )
            else:
                parts.append(
                    f"В первую очередь — задание №{weak.task_type} "
                    f"({weak.percent}%, освоено {weak.mastered_count} из "
                    f"{weak.skill_count})."
                )
        return " ".join(parts)

    def _build_ny_tree(self, profile: StudentProfile) -> QWidget | None:
        """Ёлка достижений: шарики — полученные награды."""
        if not ui_new_year.load_tree(getattr(_state, "filepath", "")):
            return None

        earned = sum(1 for badge in profile.badges if badge.earned)
        total = len(profile.badges)
        card = Card(margins=(16, 14, 16, 14), spacing=8)
        card.body.addWidget(
            _card_heading(
                "Ёлка достижений",
                "fa5s.star",
                "Шарики на ветках — ваши награды",
            )
        )
        tree = NewYearTreeWidget(
            earned,
            total,
            badges=profile.badges,
            egg_enabled=egg_registry.load_enabled(_state.filepath, "tree_star"),
            star_found=any(
                badge.key == "egg_tree_star" and badge.earned
                for badge in profile.badges
            ),
        )
        tree.egg_found.connect(lambda: self._on_egg_found("tree_star"))
        card.body.addWidget(tree, alignment=Qt.AlignHCenter)

        spots = len(ORNAMENT_SPOTS)
        if total <= 0:
            text = "Пройдите первый тест — на ёлке зажгутся огни."
        elif earned >= total:
            text = (
                f"Все достижения собраны ({earned} из {total}) — "
                "звезда на макушке горит!"
            )
        elif earned > spots:
            text = (
                f"Достижений {earned} из {total}: все {spots} шариков "
                "на ёлке зажглись. Наведи на шарик, чтобы увидеть награду."
            )
        else:
            text = (
                f"Шариков на ёлке: {earned} из {total}. "
                "Наведи на шарик или силуэт, чтобы узнать, какая это награда."
            )
        card.body.addWidget(_caption(text))
        return card

    def _build_plant(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=8)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        top.addWidget(
            _card_heading(
                "Сад растений",
                "fa5s.seedling",
                "4 растения · 28 тестов",
            ),
            1,
        )
        pot = cabinet_rewards.POT_BY_KEY.get(
            profile.plant_pot,
            cabinet_rewards.POT_BY_KEY[cabinet_rewards.DEFAULT_POT],
        )
        pot_combo = QComboBox()
        for style in cabinet_rewards.POTS:
            pot_combo.addItem(style.title, style.key)
        pot_combo.setCurrentIndex(max(0, pot_combo.findData(pot.key)))
        pot_combo.setFixedWidth(118)
        pot_combo.setStyleSheet(combo_style())
        pot_combo.setToolTip("Выбери оформление горшка")
        top.addWidget(pot_combo)
        card.body.addLayout(top)

        total = plant_progress.normalize_stage(profile.plant_stage)
        grown = plant_progress.grown_count(total)
        active = plant_progress.active_index(total)
        stage = plant_progress.current_stage(total)
        species = plant_images.species_for(active) if active is not None else None
        stage_name = (
            plant_images.get_stage_name(stage, active)
            if active is not None
            else ""
        )

        def caption_for(name: str) -> str:
            label = name or "Безымянное растение"
            if active is None:
                return (
                    f"{label} · сад собран: "
                    f"{plant_progress.PLANTS_TOTAL} из "
                    f"{plant_progress.PLANTS_TOTAL}"
                )
            return (
                f"{label} · {species.title} · {stage_name} · "
                f"растение {grown + 1} из {plant_progress.PLANTS_TOTAL} "
                f"({stage}/{plant_progress.STAGES_PER_PLANT})"
            )

        holder = QFrame()
        holder.setObjectName("plantPot")
        # Без WA_StyledBackground Qt при прокрутке иногда перерисовывает
        # QFrame без фона: горшок «исчезает» до смены стиля. Атрибут
        # заставляет фон из QSS рисоваться всегда.
        holder.setAttribute(Qt.WA_StyledBackground, True)
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(10, 8, 10, 8)
        holder_layout.addWidget(build_garden(total))
        card.body.addWidget(holder)
        self._pot_holder = holder
        if egg_registry.load_enabled(_state.filepath, "pot"):
            pot_egg = ClickEgg(holder, clicks=10, parent=holder)
            pot_egg.found.connect(lambda: self._on_egg_found("pot"))

        def apply_pot(key: str) -> None:
            style = cabinet_rewards.POT_BY_KEY.get(
                str(key or ""),
                cabinet_rewards.POT_BY_KEY[cabinet_rewards.DEFAULT_POT],
            )
            holder.setStyleSheet(
                "QFrame#plantPot {"
                f" background-color: {style.background};"
                f" border: 1px solid {style.accent}; border-radius: 14px;"
                "}"
            )
            profile.plant_pot = style.key

        apply_pot(pot.key)

        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(6)
        name_edit = QLineEdit(profile.plant_name)
        name_edit.setPlaceholderText("Дай имя саду")
        name_edit.setMaxLength(cabinet_rewards.PLANT_NAME_MAX)
        name_edit.setFixedHeight(30)
        name_row.addWidget(name_edit, 1)
        save_btn = make_button("", "ghost", "fa5s.check", height=30)
        save_btn.setFixedWidth(34)
        save_btn.setToolTip("Сохранить имя")
        name_row.addWidget(save_btn)
        card.body.addLayout(name_row)

        caption = _body(
            caption_for(profile.plant_name),
            Theme.TEXT_PRIMARY,
            bold=True,
        )
        card.body.addWidget(caption)
        if active is None:
            hint = "Все четыре растения выращены."
        else:
            hint = (
                f"{tests_left_text(total).capitalize()}. "
                "Новая стадия — когда решена хотя бы половина заданий теста."
            )
        card.body.addWidget(_caption(hint))

        def save_name() -> None:
            text = " ".join(name_edit.text().split())[
                : cabinet_rewards.PLANT_NAME_MAX
            ]
            if text == (profile.plant_name or ""):
                name_edit.setText(text)
                return
            try:
                cabinet_rewards.set_plant(
                    _state.filepath, profile.student_id, name=text
                )
            except Exception as ex:  # noqa: BLE001
                QMessageBox.warning(
                    self, "Не удалось сохранить", f"Имя не сохранено:\n{ex}"
                )
                return
            profile.plant_name = text
            name_edit.setText(text)
            caption.setText(caption_for(text))

        def change_pot(_index: int) -> None:
            key = str(pot_combo.currentData() or "")
            if key == profile.plant_pot:
                return
            previous = profile.plant_pot
            apply_pot(key)
            try:
                cabinet_rewards.set_plant(
                    _state.filepath, profile.student_id, pot=key
                )
            except Exception:
                apply_pot(previous)

        save_btn.clicked.connect(save_name)
        name_edit.returnPressed.connect(save_name)
        pot_combo.currentIndexChanged.connect(change_pot)
        return card

    def _build_goals(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=12)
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

    def _build_focus(self, profile: StudentProfile) -> QWidget | None:
        """Навыки на подходе к порогу: короткий путь до «освоен».

        Карточка появляется только когда есть что закреплять: сначала идут
        навыки с высоким приоритетом, внутри приоритета — ближайшие к 85%.
        """
        items: list[tuple[int, object]] = []
        for group in profile.skills:
            for item in group.items:
                if not item.mastered and item.value >= FOCUS_SKILL_MIN:
                    items.append((group.task_type, item))
        if not items:
            return None
        # Сначала высокий приоритет, внутри него — ближе к порогу.
        items.sort(
            key=lambda pair: (
                -priority_coefficient(pair[1].priority),
                -pair[1].value,
            )
        )
        items = items[:3]

        card = Card(margins=(16, 14, 16, 14), spacing=9)
        card.body.addWidget(
            _card_heading(
                "Ближе всего к освоению",
                "fa5s.bullseye",
                "Пять заданий на навык — и он станет освоенным",
            )
        )
        for task_type, item in items:
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)

            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(4)
            name = item.name or f"микронавык {item.skill_id}"
            left = max(1, 85 - item.percent)
            text.addWidget(
                _body(f"№{task_type} · {name}", Theme.TEXT_PRIMARY, bold=True)
            )
            text.addWidget(
                _caption(f"{item.percent}% · ещё {left}% до освоения")
            )
            text.addWidget(_progress(item.percent, 85, Theme.SUCCESS))
            layout.addLayout(text, 1)

            button = make_button(
                "Закрепить · 5", "secondary", "fa5s.dumbbell", height=30
            )
            button.setToolTip(
                f"Пять заданий на навык «{name}». В журнал не записывается, "
                "но освоенность и XP растут."
            )
            button.clicked.connect(
                lambda _checked=False, skill_id=item.skill_id: (
                    self.skill_practice_requested.emit(int(skill_id))
                )
            )
            layout.addWidget(button)
            card.body.addWidget(row)
        card.body.addWidget(
            _caption(
                "Навык считается освоенным с 85%. Тренировка не заменяет тест: "
                "оценка и журнал остаются за тестами."
            )
        )
        return card

    def _build_skills(self, profile: StudentProfile) -> QWidget:
        card = Card(margins=(16, 14, 16, 14), spacing=9)
        radar_btn = make_button(
            "Диаграммы", "secondary", "fa5s.chart-pie", height=30
        )
        radar_btn.setToolTip(
            "Лепестковые диаграммы по формированию микронавыков"
        )
        radar_btn.clicked.connect(self._open_skill_radar)
        card.body.addWidget(
            _card_heading(
                "Карта навыков",
                "fa5s.brain",
                "Средняя освоенность всех микронавыков по номеру задания",
                action=radar_btn,
            )
        )
        if not profile.skills or not profile.raw_skills:
            card.body.addWidget(
                _caption("Навыки появятся после первых решённых заданий.")
            )
            return card

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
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
            urgent = (
                max(skill.items, key=lambda item: (item.urgency, -item.value))
                if skill.items
                else None
            )
            train_btn = make_button("", "ghost", "fa5s.dumbbell", height=24)
            train_btn.setFixedWidth(30)
            if urgent is not None:
                train_btn.setToolTip(
                    f"Закрепить микронавык «"
                    f"{urgent.name or urgent.skill_id}»: пять заданий, "
                    "без записи в журнал"
                )
                train_btn.clicked.connect(
                    lambda _checked=False, skill_id=urgent.skill_id: (
                        self.skill_practice_requested.emit(int(skill_id))
                    )
                )
            else:
                train_btn.setToolTip(
                    f"Потренировать задание №{skill.task_type}: три задания, "
                    "без записи в журнал"
                )
                train_btn.clicked.connect(
                    lambda _checked=False, task_type=skill.task_type: (
                        self.practice_requested.emit(task_type)
                    )
                )
            grid.addWidget(name, row, 0)
            grid.addWidget(bar, row, 1)
            grid.addWidget(value, row, 2)
            grid.addWidget(count, row, 3)
            grid.addWidget(train_btn, row, 4)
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
        columns = 4
        for index, badge in enumerate(profile.badges):
            grid.addWidget(self._badge_chip(badge), index // columns, index % columns)
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        card.body.addWidget(holder)
        card.body.addWidget(
            _caption(
                "Наведи на достижение, чтобы узнать, за что оно выдано."
            )
        )
        self._badges_card = card
        return card

    @staticmethod
    def _badge_chip(badge) -> QWidget:
        chip = QFrame()
        chip.setObjectName("badgeChip")
        if badge.earned:
            background = Theme.PRIMARY_LIGHT
            border = Theme.PRIMARY
            text_color = Theme.PRIMARY
            icon_color = Theme.PRIMARY
        else:
            background = Theme.BG_CARD
            border = Theme.BORDER
            text_color = Theme.TEXT_MUTED
            icon_color = Theme.TEXT_MUTED
        chip.setStyleSheet(
            "QFrame#badgeChip {"
            f" background-color: {background}; border: 1px solid {border};"
            " border-radius: 9px;"
            "}"
        )
        chip.setToolTip(badge.description)
        layout = QHBoxLayout(chip)
        layout.setContentsMargins(8, 5, 10, 5)
        layout.setSpacing(6)
        icon = QLabel()
        icon.setFixedSize(18, 18)
        icon.setAlignment(Qt.AlignCenter)
        try:
            icon.setPixmap(qta.icon(badge.icon, color=icon_color).pixmap(14, 14))
        except Exception:
            pass
        layout.addWidget(icon)
        label = QLabel(badge.title)
        label.setStyleSheet(
            f"font-size: {Theme.FONT_SIZE_CAPTION}px; font-weight: 600;"
            f"color: {text_color}; background: transparent;"
        )
        layout.addWidget(label)
        return chip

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
        grid.addWidget(_caption(""), 0, 4)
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
            review = make_button("Разбор", "ghost", "fa5s.search", 26)
            review.setToolTip("Показать задания этого теста, ошибки и теорию")
            review.clicked.connect(
                lambda _checked=False, test_id=test.test_id: self._open_test_review(
                    test_id
                )
            )
            grid.addWidget(review, row, 4)
        card.body.addLayout(grid)
        return card

    # --------------------------------------------------------------- графики
    def _open_skill_radar(self) -> None:
        """Отдельное окно с лепестковыми диаграммами микронавыков."""
        profile = self._profile
        if profile is None:
            return
        from app.ui_qt.student.skill_radar import SkillRadarDialog

        dialog = SkillRadarDialog(profile, self.window())
        dialog.exec()

    # ------------------------------------------------------------ разбор и почта
    def _open_test_review(self, test_id: int) -> None:
        """Открывает разбор конкретного теста из списка «Последние тесты»."""
        profile = self._profile
        if profile is None:
            return
        if self._review_window is not None:
            # Разбор уже открыт: показываем разбор того теста, который нажали.
            self._close_review()
        from app.core.error_log import log_ui_error
        from app.ui_qt.student.test_review import TestReviewDialog

        try:
            dialog = TestReviewDialog(
                profile.student_id,
                int(test_id),
                _state.filepath,
                self.window(),
            )
        except Exception as exc:  # noqa: BLE001 — без окна ошибку не увидит никто
            message = log_ui_error("Не удалось открыть разбор теста", exc, show=True)
            QMessageBox.warning(
                self,
                "Разбор теста",
                message or "Не удалось открыть разбор теста.",
            )
            return
        dialog.practice_requested.connect(self.practice_requested.emit)
        dialog.practice_mistakes_requested.connect(
            self.practice_mistakes_requested.emit
        )
        # Немодальное окно и явный показ: модальный exec() при сбое отрисовки
        # мог оставить учителя без окна и с заблокированным кабинетом.
        self._review_window = dialog
        dialog.finished.connect(self._on_review_closed)
        dialog.destroyed.connect(self._on_review_destroyed)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _on_review_closed(self, _result: int = 0) -> None:
        self._review_window = None

    def _on_review_destroyed(self, *_args) -> None:
        self._review_window = None

    def _open_mail(self) -> None:
        profile = self._profile
        if profile is None:
            return
        if self._chat_window is not None and self._chat_window.isVisible():
            self._chat_window.raise_()
            self._chat_window.activateWindow()
            return
        from app.ui_qt.testing.chat_window import StudentChatWindow

        window = StudentChatWindow(
            profile.student_id,
            [profile.klass, profile.lname, profile.fname, profile.och],
            _state.filepath,
            self.window(),
        )
        window.closed.connect(self._on_chat_closed)
        self._chat_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _on_chat_closed(self) -> None:
        self._chat_window = None
        self.refresh()

    def _close_chat(self) -> None:
        window = self._chat_window
        self._chat_window = None
        if window is not None:
            try:
                window.close()
            except Exception:
                pass


__all__ = ["StudentProfilePage"]
