"""Flet-экран «Тестирование» (ООП-рефакторинг этапа 1.9.12).

Бывший монолит `build_testing_view` (~400 строк, всё на nonlocal-замыканиях)
разбит на классы:

* :class:`ViewState` — DTO с состоянием экрана (ученик, сессия, ответы,
  тайминги, счётчик использования теории и т.д.).
* :class:`TestingController` — владелец `ViewState`, корневого `Container` и
  `page`; координирует переходы между панелью выбора и активным тестом.
* :class:`SetupPanel` — UI выбора ученика и запуска варианта.
* :class:`ActiveTestArea` — UI активного тестирования (тулбар, картинка,
  поле ответа, сайдбар с навигацией, таймер, диалоги «Теория» и
  «Черновик», результат).
* :class:`_DraftDialog` — отдельный класс для оптимизированного черновика
  с throttling-batching рисования (см. требование № 2 ТЗ).

Ключи в `ViewState.elapsed_times` / `ViewState.theory_used_tasks` остались
прежними, потому что их потребляют ``services.save_for_later`` и
``services.finish_session`` (см. их сигнатуры — менять контракт нельзя).
Аналогично, метод `services.can_show_theory` и `services.theory_path`
используются как раньше.

Архитектурные правила (см. HISTORY.md):

* Импорты только из `fapp.*` (никаких `app/`).
* Flet 0.84+: `Dropdown.on_select`, `ft.Image(src=...)`, `ft.BoxFit`.
* Цвета — только `Theme.*`, иконки — только `fapp.icons`.
* Диалоги/снекбары — только через `open_dialog` / `close_dialog` /
  `show_snackbar` из `fapp.views._dialogs`.
* Обработчик закрытия окна — точное сравнение
  `e.type == ft.WindowEventType.CLOSE` (Этап 1.9.7).
* `.update()` у контрола вызывается ТОЛЬКО когда он уже добавлен на
  страницу (Этап 1.9.10).
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

import flet as ft
import flet.canvas as cv

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views.stats._form import (
    empty_option,
    secondary_button,
    styled_dropdown,
    styled_options,
    styled_textfield,
    success_button,
)
from fapp.views.testing import services
from fapp.views.testing.services import FinishResult, Student, TestingSession


# ---------------------------------------------------------------------------
# Состояние экрана
# ---------------------------------------------------------------------------


@dataclass
class ViewState:
    """Единое состояние экрана (избавляет от хаоса с nonlocal)."""

    selected_student: Student | None = None
    current_session: TestingSession | None = None
    active_task: int = 0
    start_time: float = 0.0
    task_started_at: float = 0.0
    elapsed_times: dict[int, float] = field(default_factory=dict)
    theory_used_tasks: dict[int, int] = field(default_factory=dict)
    answers: list[str] = field(default_factory=lambda: [""] * 10)
    finished: bool = False
    close_dialog_ref: list[ft.AlertDialog] = field(default_factory=list)

    def reset_for_test(self, session: TestingSession) -> None:
        """Сброс состояния перед началом / восстановлением теста."""
        self.active_task = 0
        self.start_time = time.perf_counter()
        self.task_started_at = self.start_time
        self.elapsed_times = dict(session.elapsed_times or {})
        self.theory_used_tasks = {}
        # Загружаем сохраненные ответы (если это черновик).
        self.answers = list(session.answers) + [""] * (10 - len(session.answers))
        self.finished = False


# ---------------------------------------------------------------------------
# Контроллер
# ---------------------------------------------------------------------------


class TestingController:
    """Владелец `ViewState`, координатор панели выбора и активного теста."""

    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = ViewState()
        self.content = ft.Container(expand=True)

        # Данные из БД грузим один раз — они не меняются за время сессии.
        self.students = (
            services.list_students(state.filepath) if state.filepath else []
        )
        self.grouped = services.group_students(self.students)
        self.sessions = (
            services.get_sessions(state.filepath) if state.filepath else {}
        )

        # Активная панель — нужна, чтобы корректно завершить таймер при
        # выходе с экрана теста (см. требование № 5 ТЗ).
        self._active_area: ActiveTestArea | None = None

    # ------------------------------------------------------------------ API
    def build_view(self) -> ft.View:
        """Точка входа: рисует селектор и оборачивает всё в `ft.View`."""
        self.render_selector()
        return ft.View(
            route="/testing",
            controls=[self.content],
            padding=0,
            bgcolor=Theme.BG_BASE,
        )

    def render_selector(self) -> None:
        """Перерисовать панель выбора ученика."""
        self._teardown_active_area()
        self.state.selected_student = None
        self.state.current_session = None
        self._restore_window_close()
        SetupPanel(self).render()

    def start_test(self, *, restore: bool, test_date: date) -> None:
        """Собрать сессию и переключиться на ActiveTestArea."""
        student = self.state.selected_student
        if student is None:
            show_snackbar(
                self.page, "Выберите ученика полностью.", bgcolor=Theme.WARNING
            )
            return
        try:
            session = services.build_session(
                state.filepath,
                student,
                restore=restore,
                test_date=test_date,
            )
        except Exception as exc:
            show_snackbar(
                self.page,
                f"Ошибка сборки варианта: {exc}",
                bgcolor=Theme.DANGER,
            )
            return

        if len(session.images) < 10:
            show_snackbar(
                self.page, "В банке не хватает файлов.", bgcolor=Theme.DANGER
            )
            return

        self.state.current_session = session
        self._active_area = ActiveTestArea(self, session)
        self._active_area.render()

    def back_to_main(self) -> None:
        """Безопасный выход на главное меню — гасит таймер и обработчик окна."""
        self._teardown_active_area()
        self._restore_window_close()
        self.page.go("/")

    # ------------------------------------------------------------------ misc
    def _teardown_active_area(self) -> None:
        if self._active_area is not None:
            self._active_area.cleanup()
            self._active_area = None

    def _restore_window_close(self) -> None:
        """Снимает `prevent_close` (Этап 1.9.7) — на старых сборках Flet
        атрибутов может не быть, поэтому ловим ошибки молча."""
        try:
            self.page.window.prevent_close = False
            self.page.window.on_event = None
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Панель выбора ученика
# ---------------------------------------------------------------------------


class SetupPanel:
    """Селектор ученика + кнопки «Начать новый тест» / «Продолжить черновик»."""

    def __init__(self, controller: TestingController) -> None:
        self.controller = controller
        self.page = controller.page
        self.state = controller.state

        classes = sorted(controller.grouped.keys())
        self.class_dd = styled_dropdown(
            label="Класс",
            options=styled_options(classes) if classes else [empty_option()],
            width=120,
        )
        self.surname_dd = styled_dropdown(
            label="Фамилия", options=[empty_option()], width=200
        )
        self.name_dd = styled_dropdown(
            label="Имя", options=[empty_option()], width=180
        )
        self.patronymic_dd = styled_dropdown(
            label="Отчество", options=[empty_option()], width=200
        )
        self.date_tf = styled_textfield(
            label="Дата теста",
            value=date.today().isoformat(),
            width=140,
            hint_text="YYYY-MM-DD",
        )

        self.draft_banner = ft.Container(visible=False)
        self.selected_caption = ft.Text(
            "Выберите ученика для запуска варианта",
            color=Theme.TEXT_SECONDARY,
            size=Theme.SIZE_NORMAL,
        )
        self.start_draft_btn = secondary_button(
            "Продолжить черновик", lambda _e: self._start(restore=True)
        )
        self.start_draft_btn.disabled = True

        # Каскадные обновления — в Flet 0.84+ Dropdown использует on_select.
        self.class_dd.on_select = self._update_surnames
        self.surname_dd.on_select = self._update_names
        self.name_dd.on_select = self._update_patronymics
        self.patronymic_dd.on_select = self._update_selected

    # ------------------------------------------------------------------ API
    def render(self) -> None:
        body = ft.Container(
            alignment=ft.Alignment.CENTER,
            content=ft.Container(
                width=800,
                padding=ft.padding.all(30),
                bgcolor=Theme.BG_PANEL,
                border_radius=20,
                border=ft.border.all(1, Theme.BORDER),
                shadow=ft.BoxShadow(
                    blur_radius=30, color="#10000000", offset=ft.Offset(0, 10)
                ),
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Icon(
                                    icons.PERSON,
                                    color=Theme.PRIMARY,
                                    size=32,
                                ),
                                ft.Text(
                                    "Настройка варианта",
                                    size=Theme.SIZE_XXLARGE,
                                    weight=ft.FontWeight.BOLD,
                                    color=Theme.TEXT_PRIMARY,
                                ),
                            ],
                            spacing=15,
                        ),
                        self.selected_caption,
                        ft.Divider(height=20, color=Theme.BORDER),
                        ft.Row([self.class_dd, self.date_tf], spacing=15),
                        ft.Row(
                            [self.surname_dd, self.name_dd, self.patronymic_dd],
                            spacing=15,
                        ),
                        self.draft_banner,
                        ft.Divider(height=20, color=Theme.BORDER),
                        ft.Row(
                            [
                                success_button(
                                    "Начать новый тест",
                                    lambda _e: self._start(restore=False),
                                ),
                                self.start_draft_btn,
                            ],
                            spacing=15,
                        ),
                    ],
                    spacing=10,
                ),
            ),
        )
        self.controller.content.content = _shell(
            self.page,
            title="Тестирование",
            subtitle="Подготовка к запуску варианта ОГЭ",
            body=body,
            on_back=lambda _e: self.controller.back_to_main(),
        )
        self.page.update()

    # --------------------------------------------------------------- caches
    def _candidates(self) -> list[Student]:
        return (
            self.controller.grouped.get(self.class_dd.value or "", {})
            .get(self.surname_dd.value or "", {})
            .get(self.name_dd.value or "", [])
        )

    # ------------------------------------------------------------ cascades
    def _update_surnames(self, _e: ft.ControlEvent | None = None) -> None:
        names_by_surname = self.controller.grouped.get(self.class_dd.value or "", {})
        surnames = sorted(names_by_surname.keys())
        self.surname_dd.options = (
            styled_options(surnames) if surnames else [empty_option()]
        )
        self.surname_dd.value = surnames[0] if len(surnames) == 1 else None
        self.name_dd.value, self.patronymic_dd.value = None, None
        self.draft_banner.visible = False
        self.start_draft_btn.disabled = True
        if self.surname_dd.value:
            self._update_names(update_ui=False)
        self.page.update()

    def _update_names(
        self, _e: ft.ControlEvent | None = None, update_ui: bool = True
    ) -> None:
        students_by_name = self.controller.grouped.get(
            self.class_dd.value or "", {}
        ).get(self.surname_dd.value or "", {})
        names = sorted(students_by_name.keys())
        self.name_dd.options = styled_options(names) if names else [empty_option()]
        self.name_dd.value = names[0] if len(names) == 1 else None
        self.patronymic_dd.value = None
        self.draft_banner.visible = False
        self.start_draft_btn.disabled = True
        if self.name_dd.value:
            self._update_patronymics(update_ui=False)
        if update_ui:
            self.page.update()

    def _update_patronymics(
        self, _e: ft.ControlEvent | None = None, update_ui: bool = True
    ) -> None:
        candidates = self._candidates()
        patronymics = sorted({c.och for c in candidates})
        self.patronymic_dd.options = (
            styled_options(patronymics) if patronymics else [empty_option()]
        )
        self.patronymic_dd.value = patronymics[0] if len(patronymics) == 1 else None
        self.draft_banner.visible = False
        self.start_draft_btn.disabled = True
        if self.patronymic_dd.value:
            self._update_selected(update_ui=False)
        if update_ui:
            self.page.update()

    def _update_selected(
        self, _e: ft.ControlEvent | None = None, update_ui: bool = True
    ) -> None:
        candidates = [
            c for c in self._candidates() if c.och == (self.patronymic_dd.value or "")
        ]
        self.state.selected_student = (
            candidates[0] if len(candidates) == 1 else None
        )

        student = self.state.selected_student
        if student and student.key in self.controller.sessions:
            self.draft_banner.content = _info_banner(
                "Найден черновик",
                "Можно продолжить его или начать заново.",
                Theme.WARNING_LIGHT,
                Theme.WARNING,
            )
            self.draft_banner.visible = True
            self.start_draft_btn.disabled = False
        else:
            self.draft_banner.visible = False
            self.start_draft_btn.disabled = True

        if student:
            self.selected_caption.value = (
                f"Готов к тесту: {student.klass} · {student.fio}"
            )
            self.selected_caption.color = Theme.SUCCESS
        else:
            self.selected_caption.value = "Выберите ученика для запуска варианта"
            self.selected_caption.color = Theme.TEXT_SECONDARY

        if update_ui:
            self.page.update()

    # ----------------------------------------------------------- start test
    def _start(self, *, restore: bool) -> None:
        try:
            test_date = date.fromisoformat((self.date_tf.value or "").strip())
        except ValueError:
            show_snackbar(
                self.page,
                "Дата должна быть в формате YYYY-MM-DD.",
                bgcolor=Theme.WARNING,
            )
            return
        self.controller.start_test(restore=restore, test_date=test_date)


# ---------------------------------------------------------------------------
# Сайдбар: одна кнопка-задание
# ---------------------------------------------------------------------------


class _TaskButton:
    """Простая аккуратная кнопка задания (1..10) с тремя визуальными состояниями.

    Без Stack/иконок: цифра строго по центру, состояние различается фоном,
    рамкой и цветом текста (требование UX-фикса № 1).
    """

    def __init__(self, idx: int, on_click: Callable[[int], None]) -> None:
        self.idx = idx
        self.text = ft.Text(
            str(idx + 1),
            weight=ft.FontWeight.BOLD,
            text_align=ft.TextAlign.CENTER,
            color=Theme.TEXT_PRIMARY,
        )
        self.container = ft.Container(
            width=45,
            height=45,
            border_radius=12,
            ink=True,
            on_click=lambda _e, i=idx: on_click(i),
            alignment=ft.Alignment.CENTER,
            content=self.text,
        )

    def render(self, *, active: bool, answered: bool) -> None:
        """Только меняет свойства — без `.update()`. Обновится через
        родительский контейнер (см. `ActiveTestArea.refresh_task_grid`).

        Палитра состояний:
        * default: фон `BG_PANEL`, рамка 1px `BORDER`, текст `TEXT_PRIMARY`.
        * answered: фон `SUCCESS_LIGHT`, рамка 1px `SUCCESS`, текст `TEXT_PRIMARY`.
        * active: фон `PRIMARY`, рамка 2px `PRIMARY_PRESSED`, текст `TEXT_ON_PRIMARY`.
        Активное состояние всегда «перебивает» answered.
        """
        if active:
            bg = Theme.PRIMARY
            border_color, border_w = Theme.PRIMARY_PRESSED, 2
            text_color = Theme.TEXT_ON_PRIMARY
        elif answered:
            bg = Theme.SUCCESS_LIGHT
            border_color, border_w = Theme.SUCCESS, 1
            text_color = Theme.TEXT_PRIMARY
        else:
            bg = Theme.BG_PANEL
            border_color, border_w = Theme.BORDER, 1
            text_color = Theme.TEXT_PRIMARY
        self.container.bgcolor = bg
        self.container.border = ft.border.all(border_w, border_color)
        self.text.color = text_color


# ---------------------------------------------------------------------------
# Активная область теста
# ---------------------------------------------------------------------------


class ActiveTestArea:
    """UI активного тестирования: тулбар, картинка, поле ввода, сайдбар, таймер."""

    def __init__(self, controller: TestingController, session: TestingSession) -> None:
        self.controller = controller
        self.page = controller.page
        self.state = controller.state
        self.session = session

        # Сначала — сброс состояния под текущую сессию (учитывает черновик).
        self.state.reset_for_test(session)

        # Возможность показывать «Теорию» зависит от настроек школы и
        # уровня ученика. Считаем один раз (см. требование № 3 ТЗ).
        self._theory_enabled = services.can_show_theory(
            state.filepath, session.student
        )

        # ---------------- UI: верхняя часть -------------------------------
        # Явный `color` нужен потому, что Flet иначе подсвечивает Text
        # дефолтным светлым акцентом темы → плохо читается на белом
        # (UX-фикс № 4).
        self.timer_text = ft.Text(
            "00:00",
            size=Theme.SIZE_XLARGE,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        )
        self.task_title = ft.Text(
            "",
            size=Theme.SIZE_XLARGE,
            weight=ft.FontWeight.BOLD,
            color=Theme.TEXT_PRIMARY,
        )
        # Этап 1.9.9: Image обязан иметь src сразу при создании.
        self.image_holder = ft.Image(
            src=session.images[0],
            fit=ft.BoxFit.CONTAIN,
            expand=True,
        )

        # Поле ответа — одно на весь экран (Режим Фокуса).
        # `styled_textfield` уже задаёт контрастный `text_style`, но дублируем
        # ещё раз явно — на всякий случай (UX-фикс № 4): если кто-то в будущем
        # переопределит default-тему страницы, поле останется читаемым.
        self.active_answer_field = styled_textfield(label="Ваш ответ", width=300)
        self.active_answer_field.text_style = ft.TextStyle(
            color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL
        )
        self.active_answer_field.on_change = self._on_answer_change
        self.active_answer_field.on_submit = self._on_answer_submit

        # ---------------- UI: сайдбар (сетка заданий) ----------------------
        self.task_buttons: list[_TaskButton] = [
            _TaskButton(idx, self.switch_task) for idx in range(10)
        ]
        # Контейнер-«родитель» сетки — один на всех. Обновляем только его
        # (требование № 5 ТЗ + Этап 1.9.10).
        # Жёсткая сетка 5×2: каждая кнопка _TaskButton жестко 45×45;
        # `width=270` у Row равно 5×45 + 4×8 spacing = 257 + запас → ровно пять
        # кнопок в строке, шестая переносится. Без этого Row wrap пытается
        # растянуться на всю ширину сайдбара и ломает ритм сетки (UX-фикс № 1).
        self._task_grid_container = ft.Container(
            padding=15,
            bgcolor=Theme.BG_PANEL,
            border_radius=16,
            border=ft.border.all(1, Theme.BORDER),
            alignment=ft.Alignment.CENTER,
            content=ft.Row(
                [tb.container for tb in self.task_buttons],
                wrap=True,
                width=270,
                spacing=8,
                run_spacing=8,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
        )

        # ---------------- timer state -------------------------------------
        self._timer_future: Future | None = None

    # ------------------------------------------------------------------ API
    def render(self) -> None:
        """Собирает контент активного теста и публикует его на странице."""
        self._install_window_close_handler()

        # ----- основная область -------------------------------------------
        toolbar_controls: list[ft.Control] = [
            self.task_title,
            ft.Container(expand=True),
        ]
        # Тулбар-кнопки приведены к единому мягкому стилю (UX-фикс № 3):
        # «Теория» — в брендовых тонах (PRIMARY_LIGHT/PRIMARY_PRESSED),
        # «Черновик» — нейтральный (BG_ACTIVE/TEXT_PRIMARY). Никакого
        # синего на синем и ярко-оранжевого Theme.WARNING больше нет.
        if self._theory_enabled:
            toolbar_controls.append(
                _toolbar_button(
                    icons.MENU_BOOK,
                    "Теория",
                    self._open_theory,
                    bgcolor=Theme.PRIMARY_LIGHT,
                    text_color=Theme.PRIMARY_PRESSED,
                )
            )
        toolbar_controls.append(
            _toolbar_button(
                icons.DRAW,
                "Черновик",
                self._open_draft,
                bgcolor=Theme.BG_ACTIVE,
                text_color=Theme.TEXT_PRIMARY,
            )
        )

        main_area = ft.Container(
            padding=ft.padding.all(20),
            expand=True,
            content=ft.Column(
                [
                    ft.Row(
                        toolbar_controls,
                        alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                    ),
                    ft.Divider(height=20, color=Theme.BORDER),
                    ft.Container(
                        content=self.image_holder,
                        expand=True,
                        padding=10,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=12,
                        border=ft.border.all(1, Theme.BORDER),
                    ),
                    ft.Container(
                        padding=20,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            [
                                # Контрастные стрелки навигации (UX-фикс № 2):
                                # из блеклых прозрачных иконок → в светло-синие
                                # «пилюли» с бренд-иконкой внутри.
                                ft.IconButton(
                                    icon=icons.ARROW_BACK,
                                    icon_size=24,
                                    icon_color=Theme.PRIMARY,
                                    bgcolor=Theme.PRIMARY_LIGHT,
                                    on_click=self._nav_prev,
                                    tooltip="Предыдущее",
                                ),
                                self.active_answer_field,
                                ft.IconButton(
                                    icon=icons.ARROW_FORWARD,
                                    icon_size=24,
                                    icon_color=Theme.PRIMARY,
                                    bgcolor=Theme.PRIMARY_LIGHT,
                                    on_click=self._nav_next,
                                    tooltip="Следующее",
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=20,
                        ),
                    ),
                ]
            ),
        )

        # ----- сайдбар -----------------------------------------------------
        sidebar = ft.Container(
            width=320,
            padding=ft.padding.all(20),
            bgcolor=Theme.BG_SUBTLE,
            border=ft.border.only(left=ft.BorderSide(1, Theme.BORDER)),
            content=ft.Column(
                [
                    ft.Container(
                        padding=15,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            [
                                ft.CircleAvatar(
                                    content=ft.Text(
                                        self.session.student.fio[:1].upper(),
                                        color=Theme.TEXT_ON_PRIMARY,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    bgcolor=Theme.PRIMARY,
                                    color=Theme.TEXT_ON_PRIMARY,
                                ),
                                ft.Column(
                                    [
                                        ft.Text(
                                            self.session.student.fio,
                                            weight=ft.FontWeight.BOLD,
                                            max_lines=1,
                                            color=Theme.TEXT_PRIMARY,
                                        ),
                                        ft.Text(
                                            f"Вариант {self.session.variant}",
                                            color=Theme.TEXT_SECONDARY,
                                            size=Theme.SIZE_SMALL,
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                            ]
                        ),
                    ),
                    ft.Container(
                        padding=15,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            [
                                ft.Icon(icons.TIMER, color=Theme.PRIMARY),
                                self.timer_text,
                            ],
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                    ),
                    ft.Text(
                        "Навигация по заданиям:", color=Theme.TEXT_SECONDARY
                    ),
                    self._task_grid_container,
                    ft.Container(expand=True),
                    # Массивные кнопки сайдбара (UX-фикс № 4): высота 45 плюс
                    # фиксированная ширина 280 равна внутренней ширине сайдбара
                    # (320 − 2×20 padding). «Отложить» — нейтральная светло-серая,
                    # «Завершить» — яркая зелёная-success.
                    ft.FilledButton(
                        content=ft.Text(
                            "Отложить на потом",
                            color=Theme.TEXT_PRIMARY,
                            weight=ft.FontWeight.W_600,
                            size=Theme.SIZE_NORMAL,
                        ),
                        on_click=self._save_later,
                        width=280,
                        height=45,
                        style=ft.ButtonStyle(
                            bgcolor=Theme.BG_ACTIVE,
                            color=Theme.TEXT_PRIMARY,
                            overlay_color=Theme.BG_HOVER,
                        ),
                    ),
                    ft.FilledButton(
                        content=ft.Text(
                            "Завершить и сдать",
                            color=Theme.TEXT_ON_PRIMARY,
                            weight=ft.FontWeight.W_600,
                            size=Theme.SIZE_NORMAL,
                        ),
                        on_click=self._finish,
                        width=280,
                        height=45,
                        style=ft.ButtonStyle(
                            bgcolor=Theme.SUCCESS,
                            color=Theme.TEXT_ON_PRIMARY,
                            overlay_color=Theme.SUCCESS_HOVER,
                        ),
                    ),
                ],
                spacing=15,
            ),
        )

        self.controller.content.content = ft.Row(
            [main_area, sidebar], spacing=0, expand=True
        )

        # Первичный рендер — без точечных .update(), всё уйдёт на page.update().
        self.switch_task(0, _initial=True)
        self.page.update()
        self._timer_future = self.page.run_task(self._timer_loop)

    def cleanup(self) -> None:
        """Останавливает таймер и закрывает диалог-предупреждение, если он был."""
        self.state.finished = True
        if self._timer_future is not None and not self._timer_future.done():
            try:
                self._timer_future.cancel()
            except Exception:
                pass
        self._timer_future = None
        # Пользователь мог уйти с экрана при открытом диалоге «Прервать тест?»
        # — закроем его, чтобы не остался висеть на overlay.
        for dlg in list(self.state.close_dialog_ref):
            try:
                close_dialog(self.page, dlg)
            except Exception:
                pass
        self.state.close_dialog_ref.clear()

    # -------------------------------------------------- timer & navigation
    def _total_seconds(self) -> float:
        session = self.session
        return (
            session.total_spent_before
            + time.perf_counter()
            - self.state.start_time
        )

    def _tick(self) -> None:
        if self.state.finished:
            return
        secs = int(self._total_seconds())
        self.timer_text.value = f"{secs // 60:02d}:{secs % 60:02d}"
        self.timer_text.color = (
            Theme.DANGER
            if secs >= 3000
            else Theme.WARNING
            if secs >= 1800
            else Theme.TEXT_PRIMARY
        )
        # Безопасно: к этому моменту контрол уже на странице
        # (timer_loop стартует после первичного page.update()).
        self.timer_text.update()

    async def _timer_loop(self) -> None:
        # try/except CancelledError — требование № 5 ТЗ: даём корутине
        # корректно завершиться при уходе с роута /testing.
        try:
            while not self.state.finished:
                self._tick()
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            return

    def _commit_active_time(self) -> None:
        now = time.perf_counter()
        prev = self.state.elapsed_times.get(self.state.active_task, 0.0)
        self.state.elapsed_times[self.state.active_task] = prev + max(
            0.0, now - self.state.task_started_at
        )
        self.state.task_started_at = now

    def switch_task(self, index: int, *, _initial: bool = False) -> None:
        """Переключение на задание `index` (0..9). При `_initial=True`
        вызывается до публикации UI на странице — ни один контрол ещё не
        обновляется точечно (см. Этап 1.9.10)."""
        self._commit_active_time()
        self.state.active_task = index
        self.state.task_started_at = time.perf_counter()

        self.task_title.value = f"Задание № {index + 1}"
        self.image_holder.src = self.session.images[index]
        self.active_answer_field.value = self.state.answers[index]

        self.refresh_task_grid(update_ui=not _initial)
        if not _initial:
            self.page.update()

    def refresh_task_grid(self, *, update_ui: bool = True) -> None:
        """Перерисовка сетки заданий.

        Не вызываем `.update()` для каждой кнопки в цикле — обновляем
        родителя один раз (требование № 5 ТЗ). Дополнительно соблюдаем
        правило Этапа 1.9.10: пока контрол не на странице — не дёргаем
        `.update()` на нём вовсе (флаг `update_ui=False`).
        """
        active = self.state.active_task
        for idx, btn in enumerate(self.task_buttons):
            answered = bool(self.state.answers[idx].strip())
            btn.render(active=idx == active, answered=answered)
        if update_ui:
            self._task_grid_container.update()

    # -------------------------------------------------- answer field events
    def _on_answer_change(self, e: ft.ControlEvent) -> None:
        self.state.answers[self.state.active_task] = e.control.value or ""
        # Только сетка — без page.update(), чтобы не лагало при наборе.
        self.refresh_task_grid()

    def _on_answer_submit(self, _e: ft.ControlEvent) -> None:
        """Enter в поле ответа: 1–9 → автопереход; 10 → snackbar (требование № 4)."""
        # Ответ уже сохранён через on_change. Здесь только навигация.
        if self.state.active_task < 9:
            self.switch_task(self.state.active_task + 1)
        else:
            show_snackbar(
                self.page, "Ответ сохранён", bgcolor=Theme.SUCCESS
            )

    def _nav_prev(self, _e: ft.ControlEvent) -> None:
        if self.state.active_task > 0:
            self.switch_task(self.state.active_task - 1)

    def _nav_next(self, _e: ft.ControlEvent) -> None:
        if self.state.active_task < 9:
            self.switch_task(self.state.active_task + 1)

    # ------------------------------------------------------ window close
    def _install_window_close_handler(self) -> None:
        """Этап 1.9.7: точное сравнение `WindowEventType.CLOSE`."""

        def on_window_event(e: ft.WindowEvent) -> None:
            if (
                e.type != ft.WindowEventType.CLOSE
                or self.state.finished
                or self.state.close_dialog_ref
            ):
                return

            def yes(_e: ft.ControlEvent) -> None:
                sys.exit(0)

            def no(_e: ft.ControlEvent) -> None:
                close_dialog(self.page, dlg)
                self.state.close_dialog_ref.clear()

            # Светлая тема для всех AlertDialog (UX-фикс № 6):
            # bgcolor=BG_PANEL + RoundedRectangleBorder(12), явные TEXT_PRIMARY
            # в title/content. Без этого Flet подхватывает темный surface и
            # диалог выпадает из общего светлого фона.
            dlg = ft.AlertDialog(
                modal=True,
                bgcolor=Theme.BG_PANEL,
                shape=ft.RoundedRectangleBorder(radius=12),
                title=ft.Text(
                    "Прервать тест?",
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.BOLD,
                ),
                content=ft.Text(
                    "Несохраненные ответы будут потеряны.",
                    color=Theme.TEXT_PRIMARY,
                ),
                actions=[
                    ft.FilledButton(
                        "Выйти",
                        on_click=yes,
                        style=ft.ButtonStyle(
                            bgcolor=Theme.DANGER,
                            color=Theme.TEXT_ON_PRIMARY,
                        ),
                    ),
                    ft.OutlinedButton("Остаться", on_click=no),
                ],
            )
            self.state.close_dialog_ref.append(dlg)
            open_dialog(self.page, dlg)

        try:
            self.page.window.prevent_close = True
            self.page.window.on_event = on_window_event
        except Exception:
            pass

    # -------------------------------------------------- toolbar actions
    def _open_theory(self, _e: ft.ControlEvent) -> None:
        """Открытие справочной картинки по текущему заданию (требование № 3 ТЗ)."""
        task_num = self.state.active_task + 1
        path = services.theory_path(state.filepath, task_num)
        if not os.path.exists(path):
            show_snackbar(
                self.page,
                f"Теория для задания № {task_num} не найдена.",
                bgcolor=Theme.WARNING,
            )
            return

        # Инкрементируем счётчик ТОЛЬКО при успешном открытии. Ключ —
        # «номер задания» (1..10), как ожидает services.finish_session.
        self.state.theory_used_tasks[task_num] = (
            self.state.theory_used_tasks.get(task_num, 0) + 1
        )

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=12),
            title=ft.Text(
                f"Теория · Задание № {task_num}",
                color=Theme.TEXT_PRIMARY,
                weight=ft.FontWeight.BOLD,
            ),
            content=ft.Container(
                width=900,
                height=600,
                bgcolor=Theme.BG_PANEL,
                border_radius=12,
                border=ft.border.all(1, Theme.BORDER),
                padding=10,
                content=ft.Image(
                    src=path,
                    fit=ft.BoxFit.CONTAIN,
                    expand=True,
                ),
            ),
            actions=[
                ft.FilledButton(
                    "Закрыть",
                    on_click=lambda _evt: close_dialog(self.page, dlg),
                ),
            ],
        )
        open_dialog(self.page, dlg)

    def _open_draft(self, _e: ft.ControlEvent) -> None:
        # UX-фикс № 3: рисуем поверх изображения текущего задания, как в
        # legacy Tk-варианте. Картинку берём из активной сессии — это тот же
        # путь, что лежит в `image_holder.src`.
        image_src = self.session.images[self.state.active_task]
        open_dialog(
            self.page, _DraftDialog(self.page, image_src=image_src).build()
        )

    # -------------------------------------------------- finish / save
    def _save_later(self, _e: ft.ControlEvent) -> None:
        self._commit_active_time()
        services.save_for_later(
            state.filepath,
            self.session,
            self.state.answers,
            self.state.elapsed_times,
            time.perf_counter() - self.state.start_time,
        )
        show_snackbar(self.page, "Черновик сохранён.", bgcolor=Theme.SUCCESS)
        self.state.finished = True
        self.controller.render_selector()

    def _finish(self, _e: ft.ControlEvent) -> None:
        self._commit_active_time()
        self.state.finished = True
        try:
            res = services.finish_session(
                state.filepath,
                self.session,
                self.state.answers,
                self.state.elapsed_times,
                self._total_seconds(),
                self.state.theory_used_tasks,
            )
            self._show_result(res)
        except Exception as exc:
            self.state.finished = False
            show_snackbar(
                self.page, f"Ошибка сохранения: {exc}", bgcolor=Theme.DANGER
            )

    def _show_result(self, result: FinishResult) -> None:
        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=12),
            title=ft.Text(
                f"Оценка: {result.grade}",
                size=Theme.SIZE_XXLARGE,
                color=Theme.SUCCESS if result.grade >= 4 else Theme.DANGER,
                weight=ft.FontWeight.BOLD,
            ),
            content=ft.Text(
                f"Правильно: {result.total_score} из 10\nВремя: {result.duration}",
                size=Theme.SIZE_LARGE,
                color=Theme.TEXT_PRIMARY,
            ),
            actions=[
                ft.FilledButton(
                    "В меню",
                    on_click=lambda _evt: (
                        close_dialog(self.page, dlg),
                        self.controller.render_selector(),
                    ),
                )
            ],
        )
        open_dialog(self.page, dlg)


# ---------------------------------------------------------------------------
# Диалог черновика: per-segment cv.Path; ЛКМ — карандаш, ПКМ — ластик-маска
# ---------------------------------------------------------------------------


def _segment_distance_sq(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    """Квадрат расстояния от точки `(px, py)` до отрезка `[A=(ax,ay), B=(bx,by)]`.

    Возвращаем именно квадрат — для сравнения с радиусом ластика этого
    достаточно, а sqrt не нужен (экономим в горячем `_erase_at`-цикле).
    Дегенеративный случай (нулевая длина отрезка) обрабатываем как
    расстояние «точка-точка».
    """
    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0.0:
        return (px - ax) ** 2 + (py - ay) ** 2
    # Параметрическая проекция (px,py) на бесконечную прямую AB.
    t = ((px - ax) * dx + (py - ay) * dy) / seg_len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    qx, qy = ax + t * dx, ay + t * dy
    return (px - qx) ** 2 + (py - qy) ** 2


class _DraftDialog:
    """Холст для рисования поверх картинки задания.

    UX-фикс № 5: лаги старого варианта (точки внутри одного гигантского
    `cv.Path`, который Flet каждый раз сериализовал целиком) сняты тем,
    что **на каждый шаг мыши** мы кладём отдельный маленький `cv.Path`-
    сегмент из двух точек: предыдущая → текущая. Flet шлёт по WS только
    *новый* объект (диффом к списку shapes), а не весь существующий путь —
    нагрузка на канал перестаёт зависеть от длины штриха.

    Управление инструментами — кнопками мыши, без переключателя в
    заголовке (по запросу пользователя):

    * **ЛКМ** (`on_pan_*`): рисование красным карандашом — каждое
      движение добавляет в `self.shapes` отдельный микро-`cv.Path`.
    * **ПКМ** (`on_right_pan_*` + `on_secondary_tap_down`):
      ластик. Реализован *удалением* пользовательских сегментов из
      `self.shapes`, а **не** замазкой поверх. Это критично, потому
      что подложкой Stack-а лежит картинка задания: любая «замазка»
      цветом фона уничтожала бы и её. Алгоритм: при каждом ПКМ-эвенте
      вызываем :func:`_erase_at`, которая обходит `self.shapes` и
      выкидывает все `cv.Path`, чьи сегменты ближе чем
      :attr:`_ERASER_RADIUS` к точке курсора. Картинка задания —
      отдельный `ft.Image` в Stack, его этот цикл не трогает.

    Непрерывное движение ПКМ ловим через семейство
    `on_right_pan_start` / `on_right_pan_update` / `on_right_pan_end`
    — это прямой аналог `on_pan_*` для secondary-кнопки в Flet 0.84,
    без long-press-таймаута. Предыдущая реализация на
    `on_secondary_long_press_*` требовала удержания ПКМ ~0.5 с до
    распознавания жеста — это выглядело в живую как «ластик не
    работает при зажатии». Дополнительно подписаны на
    `on_secondary_tap_down`: одиночный правый клик без движения
    стирает точечно (Flet не всегда выдаёт right-pan_start без хотя
    бы одного движения курсора).

    UX-фикс № 3 (картинка задания подложкой) и UX-фикс № 6 (светлая
    тема диалога) сохранены.
    """

    _DIALOG_WIDTH = 1000
    _DIALOG_HEIGHT = 700
    _PENCIL_WIDTH = 3
    # Радиус «головки» ластика в px: всё в этом круге будет удалено
    # из shapes при первом же ПКМ-эвенте. Подобрано опытно: меньше —
    # ластик ощущается «дырявым», больше — стирает соседние штрихи.
    _ERASER_RADIUS = 22

    def __init__(self, page: ft.Page, *, image_src: str | None = None) -> None:
        self.page = page
        self.image_src = image_src
        self.shapes: list[cv.Shape] = []
        # Координаты предыдущей точки штриха. None ⇒ штрих ещё не начат.
        self.last_x: float | None = None
        self.last_y: float | None = None

        self.canvas = cv.Canvas(
            shapes=self.shapes,
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
        )

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _event_point(e: ft.ControlEvent) -> tuple[float, float] | None:
        """Координаты pointer-эвента в локальной системе холста.

        Унифицирует `DragStart/DragUpdate/PointerEvent/TapEvent` — у всех
        есть `local_position` с полями `.x` / `.y` (см. Этап 1.9.11).
        У `TapEvent` оно `Optional[Offset]` — поэтому возвращаем
        `None`, если backend не прислал координат.
        """
        pos = getattr(e, "local_position", None)
        if pos is None:
            return None
        return float(pos.x), float(pos.y)

    def _make_pencil_paint(self) -> ft.Paint:
        """Свежий `Paint` карандаша — единственного оставшегося инструмента
        рисования. Ластик не «рисует», а удаляет shapes (см. `_erase_at`).
        """
        return ft.Paint(
            color=Theme.DANGER,
            stroke_width=self._PENCIL_WIDTH,
            stroke_cap=ft.StrokeCap.ROUND,
            style=ft.PaintingStyle.STROKE,
        )

    # --------------------------------------------------------------- handlers
    # ----- ЛКМ: рисование --------------------------------------------------
    def _pan_start(self, e: ft.DragStartEvent) -> None:
        # На старте только запоминаем точку — линия появится при первом
        # движении (см. _pan_update). `canvas.update()` тут не нужен.
        pt = self._event_point(e)
        if pt is None:
            return
        self.last_x, self.last_y = pt

    def _pan_update(self, e: ft.DragUpdateEvent) -> None:
        if self.last_x is None or self.last_y is None:
            return
        pt = self._event_point(e)
        if pt is None:
            return
        x, y = pt
        # Каждый сегмент — собственный `cv.Path`: Flet шлёт по WS только
        # этот *новый* объект (~два LineTo), не пересылая весь штрих
        # заново. Это и есть фикс лагов на длинных линиях (UX-фикс № 5).
        segment = cv.Path(
            elements=[
                cv.Path.MoveTo(self.last_x, self.last_y),
                cv.Path.LineTo(x, y),
            ],
            paint=self._make_pencil_paint(),
        )
        self.shapes.append(segment)
        self.last_x, self.last_y = x, y
        self.canvas.update()

    def _pan_end(self, _e: ft.DragEndEvent) -> None:
        self.last_x, self.last_y = None, None

    # ----- ПКМ: ластик -----------------------------------------------------
    def _erase_at(self, x: float, y: float) -> None:
        """Удаляет из `self.shapes` все пользовательские штрихи, чьи
        сегменты пересекают круг радиуса `_ERASER_RADIUS` вокруг `(x, y)`.

        Картинку задания не трогаем: она лежит отдельным `ft.Image` в
        `ft.Stack`, не в `self.shapes`. После цикла, если что-то
        действительно удалилось, делаем один `canvas.update()` —
        иначе UI не перерисуется.
        """
        r2 = self._ERASER_RADIUS * self._ERASER_RADIUS
        survivors: list[cv.Shape] = []
        removed = False
        for shape in self.shapes:
            els = getattr(shape, "elements", None)
            hit = False
            if isinstance(shape, cv.Path) and els:
                # Идём по парам соседних точек MoveTo/LineTo — у нас
                # все шейпы делаются ровно по этой схеме, но защищаемся
                # на случай чужих элементов (CubicTo и пр.).
                prev: tuple[float, float] | None = None
                for el in els:
                    ex = getattr(el, "x", None)
                    ey = getattr(el, "y", None)
                    if ex is None or ey is None:
                        prev = None
                        continue
                    if prev is not None:
                        if (
                            _segment_distance_sq(
                                x, y, prev[0], prev[1], float(ex), float(ey)
                            )
                            <= r2
                        ):
                            hit = True
                            break
                    prev = (float(ex), float(ey))
            if hit:
                removed = True
                continue
            survivors.append(shape)
        if removed:
            self.shapes[:] = survivors
            self.canvas.update()

    def _on_secondary_tap_down(self, e: ft.TapEvent) -> None:
        """Одиночный правый клик (без движения) — стираем то, что под
        курсором. `on_right_pan_*` не всегда фаярит start при клике без
        хотя бы одного движения курсора, а этот hook сработает всегда.
        """
        pt = self._event_point(e)
        if pt is None:
            return
        self._erase_at(*pt)

    def _on_right_pan_start(self, e: ft.PointerEvent) -> None:
        """Начало «перетаскивания» ПКМ — стираем в точке касания.

        Прямой аналог `on_pan_start`, но для secondary-кнопки и без
        long-press-таймаута. Эвент — `PointerEvent`, у него
        обязательный `local_position`.
        """
        pt = self._event_point(e)
        if pt is None:
            return
        self._erase_at(*pt)

    def _on_right_pan_update(self, e: ft.PointerEvent) -> None:
        """Непрерывное стирание при удержании ПКМ и движении курсора."""
        pt = self._event_point(e)
        if pt is None:
            return
        self._erase_at(*pt)

    # ----- общая команда «Очистить» (кнопка в actions) ---------------------
    def _clear(self, _e: ft.ControlEvent) -> None:
        self.shapes.clear()
        self.last_x, self.last_y = None, None
        self.canvas.update()

    # -------------------------------------------------------------------- API
    def build(self) -> ft.AlertDialog:
        # Прозрачный «сенсор» рисования. Размеры явные — внутри ft.Stack
        # это самый надёжный способ заставить дочерний контрол накрывать
        # всю площадь окна.
        gesture = ft.GestureDetector(
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
            on_pan_start=self._pan_start,
            on_pan_update=self._pan_update,
            on_pan_end=self._pan_end,
            on_secondary_tap_down=self._on_secondary_tap_down,
            on_right_pan_start=self._on_right_pan_start,
            on_right_pan_update=self._on_right_pan_update,
            content=self.canvas,
        )

        # Подложка-картинка идёт ПЕРВОЙ → она внизу. GestureDetector с
        # холстом — последним → перехватывает события и рисует поверх.
        layers: list[ft.Control] = []
        if self.image_src:
            layers.append(
                ft.Image(
                    src=self.image_src,
                    fit=ft.BoxFit.CONTAIN,
                    width=self._DIALOG_WIDTH,
                    height=self._DIALOG_HEIGHT,
                )
            )
        layers.append(gesture)

        body = ft.Container(
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
            bgcolor=Theme.BG_PANEL,
            border_radius=12,
            border=ft.border.all(1, Theme.BORDER),
            content=ft.Stack(
                controls=layers,
                width=self._DIALOG_WIDTH,
                height=self._DIALOG_HEIGHT,
            ),
        )

        # Заголовок: название слева + лаконичная подсказка справа.
        # Toggle-кнопки удалены — управление инструментами полностью
        # привязано к кнопкам мыши.
        title_row = ft.Row(
            [
                ft.Text(
                    "Черновик",
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.BOLD,
                    size=Theme.SIZE_LARGE,
                ),
                ft.Container(expand=True),
                ft.Text(
                    "ЛКМ — карандаш · ПКМ — ластик",
                    color=Theme.TEXT_SECONDARY,
                    size=Theme.SIZE_SMALL,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=12),
            title=title_row,
            content=body,
            actions=[
                ft.TextButton("Очистить", on_click=self._clear),
                ft.FilledButton(
                    "Закрыть",
                    on_click=lambda _e: close_dialog(self.page, dlg),
                ),
            ],
        )
        return dlg


# ---------------------------------------------------------------------------
# Хелперы оформления (одни и те же для обеих панелей)
# ---------------------------------------------------------------------------


def _shell(
    page: ft.Page,
    *,
    title: str,
    subtitle: str,
    body: ft.Control,
    on_back: Callable[[ft.ControlEvent], None] | None = None,
) -> ft.Control:
    return ft.Container(
        expand=True,
        content=ft.Column(
            [
                ft.Container(
                    padding=ft.padding.symmetric(horizontal=20, vertical=15),
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
                    content=ft.Row(
                        [
                            ft.IconButton(
                                icons.ARROW_BACK,
                                on_click=on_back or (lambda _e: page.go("/")),
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        title,
                                        size=Theme.SIZE_XXLARGE,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(subtitle, color=Theme.TEXT_SECONDARY),
                                ],
                                spacing=2,
                            ),
                        ]
                    ),
                ),
                ft.Container(content=body, expand=True),
            ],
            spacing=0,
        ),
    )


def _info_banner(title: str, text: str, bgcolor: str, icon_color: str) -> ft.Control:
    return ft.Container(
        padding=15,
        bgcolor=bgcolor,
        border_radius=12,
        border=ft.border.all(1, icon_color),
        content=ft.Row(
            [
                ft.Icon(icons.INFO_OUTLINE, color=icon_color, size=30),
                ft.Column(
                    [
                        ft.Text(title, weight=ft.FontWeight.BOLD),
                        ft.Text(text, size=Theme.SIZE_SMALL),
                    ],
                    spacing=2,
                    expand=True,
                ),
            ]
        ),
    )


def _toolbar_button(
    icon: object,
    text: str,
    on_click: Callable,
    *,
    bgcolor: str,
    text_color: str,
) -> ft.Control:
    """Единый стиль кнопки верхнего тулбара теста.

    `FilledTonalButton` — Material 3-вариант «мягкой заливкой»,
    который хорошо сочетается с светлой темой экрана. Цвет и иконы,
    и текста пробрасываем явно — Flet иначе берёт дефолтный onSurface
    из ColorScheme и иконка может «исчезать» (UX-фикс № 3).
    """
    return ft.FilledTonalButton(
        content=ft.Row(
            [
                ft.Icon(icon, size=18, color=text_color),
                ft.Text(
                    text,
                    color=text_color,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
        ),
        on_click=on_click,
        style=ft.ButtonStyle(bgcolor=bgcolor, color=text_color),
    )


# ---------------------------------------------------------------------------
# Точка входа модуля (контракт сохранён)
# ---------------------------------------------------------------------------


def build_testing_view(page: ft.Page) -> ft.View:
    """Точка входа из роутера: создаёт контроллер и возвращает корневой View."""
    return TestingController(page).build_view()
