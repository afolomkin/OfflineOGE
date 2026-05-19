"""Flet-экран «Тестирование» (С максимальной оптимизацией производительности)."""

from __future__ import annotations

import asyncio
import os
import random
import time
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

import flet as ft

from fapp import icons
from fapp.services import data_cache
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar
from fapp.views._loading import loading_panel
from fapp.views._components import (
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
        self.active_task = 0
        self.start_time = time.perf_counter()
        self.task_started_at = self.start_time
        self.elapsed_times = dict(session.elapsed_times or {})
        self.theory_used_tasks = {}
        self.answers = list(session.answers) + [""] * (10 - len(session.answers))
        self.finished = False


# ---------------------------------------------------------------------------
# Контроллер
# ---------------------------------------------------------------------------


class TestingController:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = ViewState()
        self.content = ft.Container(expand=True)
        self.students: list[Student] = []
        self.grouped: dict[str, dict[str, dict[str, list[Student]]]] = {}
        self.sessions: dict = {}
        self._active_area: ActiveTestArea | None = None
        self._data_loaded = False
        self._data_loading = False
        self._setup_panel: SetupPanel | None = None
        self._prefetch_key: tuple[int, str, bool] | None = None
        self._prefetch_task: asyncio.Task | None = None

        self._apply_cached_data()

    def _apply_cached_data(self) -> None:
        cached_students = data_cache.get_cached_students_if_loaded() if state.filepath else []
        if cached_students is None:
            cached_students = []
        self.students = [
            Student(
                id=s.id, klass=s.klass, lname=s.lname, fname=s.fname,
                och=s.och, avg=s.avg, level=s.level,
            )
            for s in cached_students
        ]
        self.grouped = services.group_students(self.students)
        if state.filepath and (
            state.extra.get("testing_sessions_path") == state.filepath
            and "testing_sessions" in state.extra
        ):
            self.sessions = state.extra["testing_sessions"]
        else:
            self.sessions = {}
        self._data_loaded = bool(self.students or not state.filepath)

    def build_view(self) -> ft.View:
        self.render_selector()
        if not self._data_loaded:
            self._schedule_load_data()
        return ft.View(
            route="/testing",
            controls=[self.content],
            padding=0,
            bgcolor=Theme.BG_BASE,
        )

    def render_selector(self) -> None:
        self._teardown_active_area()
        self.state.selected_student = None
        self.state.current_session = None
        self._restore_window_close()
        try:
            self.page.window.full_screen = False
        except Exception:
            pass
        self._setup_panel = SetupPanel(self)
        self._setup_panel.render()

    def _schedule_load_data(self) -> None:
        if self._data_loading:
            return
        self._data_loading = True
        try:
            self.page.run_task(self._load_data)
        except Exception:
            try:
                asyncio.create_task(self._load_data())
            except RuntimeError:
                self._data_loading = False

    async def _load_data(self) -> None:
        try:
            cached_students = await asyncio.to_thread(
                data_cache.get_students, state.filepath
            ) if state.filepath else []
            students = [
                Student(
                    id=s.id, klass=s.klass, lname=s.lname, fname=s.fname,
                    och=s.och, avg=s.avg, level=s.level,
                )
                for s in cached_students
            ]
            sessions = await asyncio.to_thread(
                services.get_cached_sessions, state.filepath
            ) if state.filepath else {}
        except Exception as exc:
            show_snackbar(
                self.page, f"Ошибка загрузки данных: {exc}", bgcolor=Theme.DANGER
            )
            return
        finally:
            self._data_loading = False
        self.students = students
        self.grouped = services.group_students(self.students)
        self.sessions = sessions
        self._data_loaded = True
        if self._setup_panel is not None:
            self._setup_panel.refresh_data()

    async def start_test(self, *, restore: bool, test_date: date) -> None:
        student = self.state.selected_student
        if student is None:
            show_snackbar(
                self.page, "Выберите ученика полностью.", bgcolor=Theme.WARNING
            )
            return
        self.content.content = _shell(
            self.page,
            title="Тестирование",
            subtitle="Сборка варианта ОГЭ",
            body=loading_panel(
                "Собираем вариант...",
                "Загружаем задания, ответы и изображения.",
            ),
            on_back=lambda _e: self.render_selector(),
        )
        self.page.update()
        try:
            session = await self._get_or_build_session(
                student, restore=restore, test_date=test_date
            )
        except Exception as exc:
            self.render_selector()
            show_snackbar(
                self.page, f"Ошибка сборки варианта: {exc}", bgcolor=Theme.DANGER
            )
            return

        if len(session.images) < 10:
            self.render_selector()
            show_snackbar(self.page, "В банке не хватает файлов.", bgcolor=Theme.DANGER)
            return

        self.state.current_session = session
        self._active_area = ActiveTestArea(self, session)
        self._active_area.render()

    def prefetch_session(
        self, student: Student, *, restore: bool, test_date: date
    ) -> None:
        key = (student.id, test_date.isoformat(), restore)
        if self._prefetch_key == key and self._prefetch_task is not None:
            return
        if self._prefetch_task is not None and not self._prefetch_task.done():
            self._prefetch_task.cancel()
        self._prefetch_key = key
        self._prefetch_task = asyncio.create_task(
            asyncio.to_thread(
                services.build_session,
                state.filepath,
                student,
                restore,
                test_date,
            )
        )

    async def _get_or_build_session(
        self, student: Student, *, restore: bool, test_date: date
    ) -> TestingSession:
        key = (student.id, test_date.isoformat(), restore)
        if self._prefetch_key == key and self._prefetch_task is not None:
            return await asyncio.shield(self._prefetch_task)
        return await asyncio.to_thread(
            services.build_session,
            state.filepath,
            student,
            restore,
            test_date,
        )

    def back_to_main(self) -> None:
        self._teardown_active_area()
        self._restore_window_close()
        try:
            self.page.window.full_screen = False
        except Exception:
            pass
        try:
            while len(self.page.views) > 1:
                self.page.views.pop()
        except Exception:
            pass
        self.page.go("/")

    def _teardown_active_area(self) -> None:
        if self._active_area is not None:
            self._active_area.cleanup()
            self._active_area = None

    def _restore_window_close(self) -> None:
        try:
            self.page.window.prevent_close = False
            self.page.window.on_event = None
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Панель выбора ученика
# ---------------------------------------------------------------------------


class SetupPanel:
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
        self.name_dd = styled_dropdown(label="Имя", options=[empty_option()], width=180)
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
            "Продолжить черновик",
            lambda _e: self._start_clicked(restore=True),
        )
        self.start_draft_btn.disabled = True

        self.class_dd.on_select = self._update_surnames
        self.surname_dd.on_select = self._update_names
        self.name_dd.on_select = self._update_patronymics
        self.patronymic_dd.on_select = self._update_selected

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
                                ft.Icon(icons.PERSON, color=Theme.PRIMARY, size=32),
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
                                    lambda _e: self._start_clicked(restore=False),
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

    def refresh_data(self) -> None:
        classes = sorted(self.controller.grouped.keys())
        self.class_dd.options = styled_options(classes) if classes else [empty_option()]
        self.class_dd.value = classes[0] if len(classes) == 1 else None
        self.surname_dd.options = [empty_option()]
        self.surname_dd.value = None
        self.name_dd.options = [empty_option()]
        self.name_dd.value = None
        self.patronymic_dd.options = [empty_option()]
        self.patronymic_dd.value = None
        self.state.selected_student = None
        self.draft_banner.visible = False
        self.start_draft_btn.disabled = True
        self.selected_caption.value = (
            "Выберите ученика для запуска варианта"
            if classes else "Ученики не найдены"
        )
        self.selected_caption.color = Theme.TEXT_SECONDARY
        if self.class_dd.value:
            self._update_surnames(None)
        else:
            self.page.update()

    def _candidates(self) -> list[Student]:
        return (
            self.controller.grouped.get(self.class_dd.value or "", {})
            .get(self.surname_dd.value or "", {})
            .get(self.name_dd.value or "", [])
        )

    def _update_surnames(self, _e: ft.ControlEvent | None = None) -> None:
        surnames = sorted(
            self.controller.grouped.get(self.class_dd.value or "", {}).keys()
        )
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
        names = sorted(
            self.controller.grouped.get(self.class_dd.value or "", {})
            .get(self.surname_dd.value or "", {})
            .keys()
        )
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
        patronymics = sorted({c.och for c in self._candidates()})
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
        self.state.selected_student = candidates[0] if len(candidates) == 1 else None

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
            try:
                test_date = date.fromisoformat((self.date_tf.value or "").strip())
            except ValueError:
                test_date = date.today()
            self.controller.prefetch_session(
                student, restore=False, test_date=test_date
            )
            if student.key in self.controller.sessions:
                self.controller.prefetch_session(
                    student, restore=True, test_date=test_date
                )
        else:
            self.selected_caption.value = "Выберите ученика для запуска варианта"
            self.selected_caption.color = Theme.TEXT_SECONDARY

        if update_ui:
            self.page.update()

    def _start_clicked(self, *, restore: bool) -> None:
        try:
            self.page.run_task(self._start, restore=restore)
        except Exception:
            asyncio.create_task(self._start(restore=restore))

    async def _start(self, *, restore: bool) -> None:
        try:
            test_date = date.fromisoformat((self.date_tf.value or "").strip())
        except ValueError:
            show_snackbar(
                self.page,
                "Дата должна быть в формате YYYY-MM-DD.",
                bgcolor=Theme.WARNING,
            )
            return
        await self.controller.start_test(restore=restore, test_date=test_date)


# ---------------------------------------------------------------------------
# Сайдбар: строка задания с ответом
# ---------------------------------------------------------------------------


class _TaskAnswerRow:
    def __init__(
        self,
        idx: int,
        on_click: Callable[[int], None],
        on_change: Callable[[int, str], None],
        on_submit: Callable[[int], None],
    ) -> None:
        self.idx = idx
        self.text = ft.Text(
            str(idx + 1),
            weight=ft.FontWeight.BOLD,
            text_align=ft.TextAlign.CENTER,
            color=Theme.TEXT_PRIMARY,
        )
        self.number = ft.Container(
            width=45,
            height=45,
            border_radius=12,
            ink=True,
            on_click=lambda _e, i=idx: on_click(i),
            alignment=ft.Alignment.CENTER,
            content=self.text,
        )
        self.answer_field = ft.TextField(
            value="",
            hint_text="Ответ",
            height=40,
            expand=True,
            text_size=Theme.SIZE_NORMAL,
            color=Theme.TEXT_PRIMARY,
            bgcolor=Theme.BG_PANEL,
            fill_color=Theme.BG_PANEL,
            filled=True,
            border_color=Theme.BORDER_STRONG,
            focused_border_color=Theme.PRIMARY,
            border_width=1,
            focused_border_width=2,
            content_padding=ft.padding.symmetric(horizontal=10, vertical=6),
            text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
            hint_style=ft.TextStyle(color=Theme.TEXT_MUTED, size=Theme.SIZE_SMALL),
            on_change=lambda e, i=idx: on_change(i, e.control.value or ""),
            on_submit=lambda _e, i=idx: on_submit(i),
        )
        self.container = ft.Row(
            [self.number, self.answer_field],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def render(self, *, active: bool, answered: bool) -> None:
        if active:
            bg, border_color, border_w, text_color = (
                Theme.PRIMARY,
                Theme.PRIMARY_PRESSED,
                2,
                Theme.TEXT_ON_PRIMARY,
            )
        elif answered:
            bg, border_color, border_w, text_color = (
                Theme.SUCCESS_LIGHT,
                Theme.SUCCESS,
                1,
                Theme.TEXT_PRIMARY,
            )
        else:
            bg, border_color, border_w, text_color = (
                Theme.BG_PANEL,
                Theme.BORDER,
                1,
                Theme.TEXT_PRIMARY,
            )

        self.number.bgcolor = bg
        self.number.border = ft.border.all(border_w, border_color)
        self.text.color = text_color

    def set_answer(self, value: str) -> None:
        if self.answer_field.value != value:
            self.answer_field.value = value


# ---------------------------------------------------------------------------
# Активная область теста
# ---------------------------------------------------------------------------


class ActiveTestArea:
    def __init__(self, controller: TestingController, session: TestingSession) -> None:
        self.controller = controller
        self.page = controller.page
        self.state = controller.state
        self.session = session
        self.state.reset_for_test(session)

        self._animating = False
        self._theory_enabled = services.can_show_theory(state.filepath, session.student)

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
        self.image_holder = ft.Image(
            src=session.images[0], fit=ft.BoxFit.CONTAIN, expand=True
        )

        self.active_answer_field = styled_textfield(label="Ваш ответ", width=300)
        self.active_answer_field.text_style = ft.TextStyle(
            color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL
        )
        self.active_answer_field.on_change = self._on_answer_change
        self.active_answer_field.on_submit = self._on_answer_submit

        self.task_rows: list[_TaskAnswerRow] = [
            _TaskAnswerRow(
                idx,
                self.switch_task,
                self._on_sidebar_answer_change,
                self._on_sidebar_answer_submit,
            )
            for idx in range(10)
        ]
        self._task_list_container = ft.Container(
            expand=True,
            padding=15,
            bgcolor=Theme.BG_PANEL,
            border_radius=16,
            border=ft.border.all(1, Theme.BORDER),
            content=ft.Column(
                [row.container for row in self.task_rows],
                spacing=10,
                scroll=ft.ScrollMode.AUTO,
            ),
        )
        self._timer_future: Future | None = None

    def render(self) -> None:
        self.page.window.full_screen = True
        self._install_window_close_handler()

        toolbar_controls = [self.task_title, ft.Container(expand=True)]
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

        self._mail_badge_text = ft.Text("", size=Theme.SIZE_SMALL, weight=ft.FontWeight.W_600)
        self._mail_btn = _toolbar_button(
            icons.CHAT_BUBBLE_OUTLINE,
            "Почта",
            self._open_mail,
            bgcolor=Theme.BG_ACTIVE,
            text_color=Theme.TEXT_PRIMARY,
        )
        toolbar_controls.append(self._mail_btn)
        self._update_mail_badge()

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
                    ft.Text("Навигация по заданиям:", color=Theme.TEXT_SECONDARY),
                    self._task_list_container,
                    ft.OutlinedButton(
                        content=ft.Text(
                            "Отложить на потом", weight=ft.FontWeight.W_600
                        ),
                        on_click=self._save_later,
                        width=280,
                        height=45,
                        style=ft.ButtonStyle(
                            color=Theme.TEXT_PRIMARY,
                            side=ft.BorderSide(1, Theme.BORDER_STRONG),
                        ),
                    ),
                    ft.FilledButton(
                        content=ft.Text(
                            "Завершить и сдать", weight=ft.FontWeight.W_600
                        ),
                        on_click=self._finish,
                        width=280,
                        height=45,
                        style=ft.ButtonStyle(
                            bgcolor=Theme.SUCCESS, color=Theme.TEXT_ON_PRIMARY
                        ),
                    ),
                ],
                spacing=15,
            ),
        )

        self.controller.content.content = ft.Row(
            [main_area, sidebar], spacing=0, expand=True
        )
        self.switch_task(0, _initial=True)
        self.page.update()
        self._timer_future = self.page.run_task(self._timer_loop)

    def cleanup(self) -> None:
        self.state.finished = True
        if self._timer_future is not None and not self._timer_future.done():
            try:
                self._timer_future.cancel()
            except Exception:
                pass
        self._timer_future = None
        for dlg in list(self.state.close_dialog_ref):
            try:
                close_dialog(self.page, dlg)
            except Exception:
                pass
        self.state.close_dialog_ref.clear()

    def _total_seconds(self) -> float:
        return (
            self.session.total_spent_before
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
        self.timer_text.update()

    async def _timer_loop(self) -> None:
        try:
            while not self.state.finished:
                self._tick()
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            return

    def _commit_active_time(self) -> None:
        now = time.perf_counter()
        self.state.elapsed_times[self.state.active_task] = self.state.elapsed_times.get(
            self.state.active_task, 0.0
        ) + max(0.0, now - self.state.task_started_at)
        self.state.task_started_at = now

    def switch_task(self, index: int, *, _initial: bool = False) -> None:
        self._commit_active_time()
        self.state.active_task = index
        self.state.task_started_at = time.perf_counter()

        self.task_title.value = f"Задание № {index + 1}"
        self.image_holder.src = self.session.images[index]
        self.active_answer_field.value = self.state.answers[index]

        self.refresh_task_list(update_ui=not _initial)
        if not _initial:
            self.page.update()
            self.active_answer_field.focus()

    def refresh_task_list(self, *, update_ui: bool = True) -> None:
        for idx, row in enumerate(self.task_rows):
            row.set_answer(self.state.answers[idx])
            row.render(
                active=idx == self.state.active_task,
                answered=bool(self.state.answers[idx].strip()),
            )
        if update_ui:
            self._task_list_container.update()

    def _on_answer_change(self, e: ft.ControlEvent) -> None:
        idx = self.state.active_task
        self.state.answers[idx] = e.control.value or ""
        self.task_rows[idx].set_answer(self.state.answers[idx])
        self.refresh_task_list()

    def _on_answer_submit(self, _e: ft.ControlEvent) -> None:
        if self.state.active_task < 9:
            self.switch_task(self.state.active_task + 1)
        else:
            show_snackbar(self.page, "Ответ сохранён", bgcolor=Theme.SUCCESS)

    def _on_sidebar_answer_change(self, idx: int, value: str) -> None:
        self.state.answers[idx] = value
        if idx == self.state.active_task:
            self.active_answer_field.value = value
            self.active_answer_field.update()
        self.refresh_task_list()

    def _on_sidebar_answer_submit(self, idx: int) -> None:
        if idx < 9:
            self.switch_task(idx + 1)
        else:
            show_snackbar(self.page, "Ответ сохранён", bgcolor=Theme.SUCCESS)

    def _nav_prev(self, _e: ft.ControlEvent) -> None:
        if self.state.active_task > 0:
            self.switch_task(self.state.active_task - 1)

    def _nav_next(self, _e: ft.ControlEvent) -> None:
        if self.state.active_task < 9:
            self.switch_task(self.state.active_task + 1)

    def _install_window_close_handler(self) -> None:
        def on_window_event(e: ft.WindowEvent) -> None:
            if (
                e.type != ft.WindowEventType.CLOSE
                or self.state.finished
                or self.state.close_dialog_ref
            ):
                return

            def yes(_e):
                close_dialog(self.page, dlg)
                self.state.close_dialog_ref.clear()
                self.state.finished = True
                self.controller.back_to_main()

            def no(_e):
                close_dialog(self.page, dlg)
                self.state.close_dialog_ref.clear()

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
                    "Несохраненные ответы будут потеряны.", color=Theme.TEXT_PRIMARY
                ),
                actions=[
                    ft.FilledButton(
                        "Выйти",
                        on_click=yes,
                        style=ft.ButtonStyle(
                            bgcolor=Theme.DANGER, color=Theme.TEXT_ON_PRIMARY
                        ),
                    ),
                    ft.OutlinedButton(
                        "Остаться",
                        on_click=no,
                        style=ft.ButtonStyle(color=Theme.TEXT_PRIMARY),
                    ),
                ],
                on_dismiss=no,
            )
            self.state.close_dialog_ref.append(dlg)
            open_dialog(self.page, dlg)

        try:
            self.page.window.prevent_close = True
            self.page.window.on_event = on_window_event
        except Exception:
            pass

    def _open_theory(self, _e: ft.ControlEvent) -> None:
        task_num = self.state.active_task + 1
        path = services.theory_path(state.filepath, task_num)
        if not os.path.exists(path):
            show_snackbar(
                self.page,
                f"Теория для задания № {task_num} не найдена.",
                bgcolor=Theme.WARNING,
            )
            return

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
                content=ft.Image(src=path, fit=ft.BoxFit.CONTAIN, expand=True),
            ),
            actions=[
                ft.FilledButton(
                    "Закрыть", on_click=lambda _evt: close_dialog(self.page, dlg)
                )
            ],
        )
        dlg.on_dismiss = lambda _evt: close_dialog(self.page, dlg)
        open_dialog(self.page, dlg)

    def _open_draft(self, _e: ft.ControlEvent) -> None:
        image_src = self.session.images[self.state.active_task]
        _open_draft_tkinter(image_src)

    # ---- Mail (student chat) -------------------------------------------------

    def _get_msg_manager(self):
        from fapp.views.admin.messages_panel import _MessageManager as MessageManager
        db_path = os.path.join(state.filepath, "database.db")
        return MessageManager(db_path)

    def _update_mail_badge(self) -> None:
        try:
            mgr = self._get_msg_manager()
            count = mgr.get_unread_count(self.session.student.id, for_student=True)
            btn = self._mail_btn
            label = f"Почта ({count})" if count > 0 else "Почта"
            if isinstance(btn, ft.FilledTonalButton) and isinstance(btn.content, ft.Row):
                for c in btn.content.controls:
                    if isinstance(c, ft.Text):
                        c.value = label
                        break
        except Exception:
            pass

    def _open_mail(self, _e: ft.ControlEvent) -> None:
        mgr = self._get_msg_manager()
        sid = self.session.student.id
        filepath = state.filepath or ""
        mgr.mark_all_as_read(sid, reader_type="student")
        self._update_mail_badge()

        loaded_ids: set[int] = set()
        reply_to: dict[str, Any] = {"msg": None}
        selected_images: list[str] = []
        messages_col = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=4)
        input_tf = ft.TextField(
            hint_text="Введите сообщение…",
            text_size=Theme.SIZE_NORMAL,
            border_radius=10,
            border_color=Theme.BORDER,
            focused_border_color=Theme.PRIMARY,
            multiline=True, min_lines=1, max_lines=3,
            expand=True,
            on_submit=lambda _e2: _send(),
        )
        reply_preview = ft.Container(visible=False)
        attach_preview = ft.Container(visible=False)

        def _bubble(msg: dict[str, Any]) -> ft.Control:
            is_teacher = msg["sender_type"] == "teacher"
            bubble_bg = Theme.BG_PANEL if is_teacher else Theme.PRIMARY
            text_color = Theme.TEXT_PRIMARY if is_teacher else Theme.TEXT_ON_PRIMARY
            align = ft.MainAxisAlignment.START if is_teacher else ft.MainAxisAlignment.END

            items: list[ft.Control] = []
            if msg.get("reply_to_message_id") and msg.get("reply_to_text"):
                sender = "Учитель" if msg.get("reply_to_sender_type") == "teacher" else "Вы"
                rt = msg["reply_to_text"][:100] + "…" if len(msg.get("reply_to_text", "")) > 100 else msg.get("reply_to_text", "")
                items.append(ft.Container(
                    content=ft.Column([
                        ft.Text(sender, size=Theme.SIZE_SMALL, weight=ft.FontWeight.BOLD, color=Theme.TEXT_TERTIARY),
                        ft.Text(rt, size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                    ], spacing=2, tight=True),
                    bgcolor=Theme.BG_HOVER,
                    border=ft.border.only(left=ft.BorderSide(3, Theme.PRIMARY)),
                    border_radius=6,
                    padding=ft.padding.symmetric(horizontal=10, vertical=6),
                    margin=ft.margin.only(bottom=4),
                ))

            if msg.get("task_images"):
                try:
                    from fapp.views.admin.messages_panel import _image_to_b64, _open_image_viewer
                    for ti in msg["task_images"]:
                        b64 = _image_to_b64(filepath, ti, max_w=300)
                        if b64:
                            items.append(ft.GestureDetector(
                                content=ft.Image(
                                    src="data:image/png;base64," + b64, fit=ft.BoxFit.CONTAIN,
                                    width=300, border_radius=ft.border_radius.all(8),
                                ),
                                on_tap=lambda _e2, img=ti: _open_image_viewer(self.page, filepath, img),
                            ))
                except Exception:
                    pass

            if msg["message_text"]:
                items.append(ft.Text(msg["message_text"], color=text_color, size=Theme.SIZE_NORMAL, selectable=True))

            from fapp.views.admin.messages_panel import _time_str
            time_row: list[ft.Control] = [
                ft.Text(_time_str(msg["timestamp"]), size=9, color=text_color if not is_teacher else Theme.TEXT_MUTED),
            ]
            if is_teacher:
                time_row.append(ft.TextButton(
                    "Ответить", style=ft.ButtonStyle(color=Theme.SUCCESS, padding=ft.padding.all(0)),
                    on_click=lambda _e2, m=msg: _set_reply(m),
                ))
            items.append(ft.Row(time_row, spacing=4, alignment=ft.MainAxisAlignment.END))

            border_style = ft.border.all(1, Theme.PRIMARY if not is_teacher else Theme.BORDER)

            return ft.Row([ft.Container(
                content=ft.Column(items, spacing=4, tight=True),
                bgcolor=bubble_bg, border=border_style, border_radius=15,
                padding=ft.padding.symmetric(horizontal=14, vertical=10),
                width=420,
            )], alignment=align)

        def _load() -> None:
            messages_col.controls.clear()
            loaded_ids.clear()
            msgs = mgr.get_messages(sid)
            if not msgs:
                messages_col.controls.append(ft.Container(
                    content=ft.Text("Пока нет сообщений\nНапишите первое сообщение учителю!", color=Theme.TEXT_MUTED),
                    padding=60, alignment=ft.Alignment.CENTER,
                ))
            else:
                first_unread = None
                for i, m in enumerate(msgs):
                    if m["sender_type"] == "teacher" and m["is_read"] == 0:
                        first_unread = i
                        break
                for i, m in enumerate(msgs):
                    if first_unread is not None and i == first_unread:
                        messages_col.controls.append(ft.Container(
                            content=ft.Text("— Новые сообщения —", color=Theme.DANGER, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER),
                            padding=ft.padding.symmetric(vertical=8),
                        ))
                    messages_col.controls.append(_bubble(m))
                    loaded_ids.add(m["message_id"])
            self.page.update()

        def _send() -> None:
            text = (input_tf.value or "").strip()
            task_imgs = selected_images.copy() if selected_images else None
            if not text and not task_imgs:
                return
            reply_id = reply_to["msg"].get("message_id") if reply_to["msg"] else None
            try:
                mgr.send_message(
                    student_id=sid, sender_type="student",
                    message_text=text, sender_id=sid,
                    task_images=task_imgs, reply_to_message_id=reply_id,
                )
                input_tf.value = ""
                selected_images.clear()
                attach_preview.visible = False
                reply_to["msg"] = None
                reply_preview.visible = False
                _load()
            except Exception as exc:
                show_snackbar(self.page, f"Ошибка отправки: {exc}", bgcolor=Theme.DANGER)

        def _set_reply(m: dict[str, Any]) -> None:
            reply_to["msg"] = m
            rt = m.get("message_text", "")[:80]
            reply_preview.content = ft.Row([
                ft.Icon(icons.REPLY, size=14, color=Theme.PRIMARY),
                ft.Text(f"↩ {rt}", size=Theme.SIZE_SMALL, color=Theme.TEXT_PRIMARY, expand=True),
                ft.IconButton(icon=icons.CLOSE, icon_size=14, icon_color=Theme.DANGER,
                              on_click=lambda _e2: _cancel_reply(), width=24, height=24),
            ], spacing=4)
            reply_preview.visible = True
            self.page.update()

        def _cancel_reply() -> None:
            reply_to["msg"] = None
            reply_preview.visible = False
            self.page.update()

        def _on_attach(_e2: Any = None) -> None:
            from fapp.views.admin.messages_panel import _open_image_selector
            _open_image_selector(self.page, filepath, sid, _on_img)

        def _update_attach_preview() -> None:
            if not selected_images:
                attach_preview.visible = False
                self.page.update()
                return
            items: list[ft.Control] = []
            for img_path in selected_images:
                from fapp.views.admin.messages_panel import _image_to_b64
                thumb_b64 = _image_to_b64(filepath, img_path, max_w=120)
                row_items: list[ft.Control] = []
                if thumb_b64:
                    row_items.append(
                        ft.Image(src="data:image/png;base64," + thumb_b64, width=60, height=45, fit=ft.BoxFit.CONTAIN),
                    )
                row_items.append(ft.Text(os.path.basename(img_path), size=Theme.SIZE_SMALL, color=Theme.TEXT_PRIMARY, expand=True))
                row_items.append(ft.IconButton(
                    icon=icons.CLOSE, icon_size=14, icon_color=Theme.DANGER,
                    on_click=lambda _e2, p=img_path: _rm_attach(p), width=24, height=24,
                ))
                items.append(
                    ft.Container(
                        content=ft.Row(row_items, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        border=ft.border.all(1, Theme.BORDER),
                        border_radius=8, padding=4,
                    )
                )
            attach_preview.content = ft.Row(items, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, scroll=ft.ScrollMode.AUTO)
            attach_preview.visible = True
            self.page.update()

        def _on_img(rel: str) -> None:
            if rel not in selected_images:
                selected_images.append(rel)
            _update_attach_preview()

        def _rm_attach(img_path: str | None = None) -> None:
            if img_path:
                selected_images.remove(img_path)
            else:
                selected_images.clear()
            _update_attach_preview()

        _load()
        student_info = self.session.student
        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=12),
            title=ft.Text("Чат с учителем", color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
            content=ft.Container(
                width=700, height=550,
                content=ft.Column([
                    messages_col,
                    reply_preview,
                    attach_preview,
                    ft.Row([
                        ft.FilledTonalButton(
                            content=ft.Text("📎 Прикрепить"),
                            on_click=_on_attach,
                        ),
                        input_tf,
                        ft.FilledButton(
                            content=ft.Text("Отправить", color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600),
                            on_click=lambda _e2: _send(),
                            style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, shape=ft.RoundedRectangleBorder(radius=10)),
                        ),
                    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ], spacing=4, expand=True),
            ),
            actions=[ft.TextButton("Закрыть", on_click=lambda _e2: close_dialog(self.page, dlg))],
        )
        dlg.on_dismiss = lambda _e2: close_dialog(self.page, dlg)
        open_dialog(self.page, dlg)

    def _save_later(self, _e: ft.ControlEvent) -> None:
        self._commit_active_time()
        services.save_for_later(
            state.filepath,
            self.session,
            self.state.answers,
            self.state.elapsed_times,
            time.perf_counter() - self.state.start_time,
        )
        self.controller.sessions = (
            services.refresh_cached_sessions(state.filepath) if state.filepath else {}
        )
        show_snackbar(self.page, "Черновик сохранён.", bgcolor=Theme.SUCCESS)
        self.state.finished = True
        self.controller.back_to_main()

    def _finish(self, _e: ft.ControlEvent) -> None:
        self._commit_active_time()
        self.state.finished = True

        self._loading_status = ft.Text("Проверка работы",
                                        size=Theme.SIZE_XXLARGE,
                                        color=Theme.TEXT_PRIMARY,
                                        weight=ft.FontWeight.W_600)

        RAIN_COLS = 15
        RAIN_ROWS = 12
        self._rain_refs: list[list[ft.Text]] = []
        cols = []
        for col in range(RAIN_COLS):
            row_texts = []
            for row in range(RAIN_ROWS):
                t = ft.Text(
                    random.choice(["0", "1"]),
                    size=12,
                    color="#2563EB",
                    font_family="Consolas",
                    weight=ft.FontWeight.W_600,
                    opacity=0.04,
                )
                row_texts.append(t)
            self._rain_refs.append(row_texts)
            cols.append(ft.Column(row_texts, spacing=1,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER))

        self._rain_col_states = [
            {"head": random.randint(-6, 0), "speed": random.uniform(0.12, 0.35)}
            for _ in range(RAIN_COLS)
        ]
        self._rain_frame = 0

        self.controller.content.content = ft.Stack([
            ft.Container(
                expand=True,
                content=ft.Row(cols, spacing=2,
                               alignment=ft.MainAxisAlignment.SPACE_EVENLY),
            ),
            ft.Container(
                expand=True,
                content=ft.Column([
                    ft.Container(expand=True),
                    ft.Column([
                        ft.ProgressRing(width=64, height=64,
                                        stroke_width=6, color=Theme.PRIMARY),
                        ft.Container(height=28),
                        self._loading_status,
                        ft.Text("Пожалуйста, подождите",
                                size=Theme.SIZE_LARGE, color=Theme.TEXT_TERTIARY),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                       spacing=0),
                    ft.Container(expand=True),
                ], spacing=0),
            ),
        ], expand=True)
        self.page.update()

        self._animating = True
        self.page.run_task(self._animate_loading)
        self.page.run_task(self._finish_async)

    async def _animate_loading(self) -> None:
        refs = self._rain_refs
        states = self._rain_col_states
        rows = len(refs[0])
        cols = len(refs)
        frame = 0
        while self._animating and self._loading_status.page is not None:
            frame += 1
            any_moved = False
            for c in range(cols):
                st = states[c]
                if frame % max(1, int(1 / st["speed"])) != 0:
                    continue
                st["head"] += 1
                if st["head"] > rows + 4:
                    st["head"] = -4 - random.randint(0, 3)
                    st["speed"] = random.uniform(0.12, 0.35)
                any_moved = True
                for r in range(rows):
                    dist = st["head"] - r
                    if 0 <= dist <= 3:
                        refs[c][r].opacity = [0.85, 0.40, 0.15, 0.06][dist]
                    else:
                        refs[c][r].opacity = 0.03
            if any_moved:
                try:
                    await self.page.update_async()
                except Exception:
                    break
            await asyncio.sleep(0.050)

    async def _finish_async(self) -> None:
        try:
            duration = self._total_seconds()
            res = await asyncio.to_thread(
                services.finish_session,
                state.filepath,
                self.session,
                self.state.answers,
                self.state.elapsed_times,
                duration,
                self.state.theory_used_tasks,
            )
            self.controller.sessions = (
                services.refresh_cached_sessions(state.filepath) if state.filepath else {}
            )
            self._show_result(res)
        except Exception as exc:
            self.state.finished = False
            show_snackbar(self.page, f"Ошибка сохранения: {exc}", bgcolor=Theme.DANGER)

    # ------------------------------------------------------------------
    # Гистограмма + retry в окне результата
    # ------------------------------------------------------------------

    def _show_result(self, result: FinishResult) -> None:
        answer_map = services.get_answer_map(state.filepath)

        task_data = []
        for idx in range(10):
            image_path = self.session.images[idx] if idx < len(self.session.images) else ""
            image_name = os.path.basename(image_path)
            student_ans = self.state.answers[idx].strip() if idx < len(self.state.answers) else ""
            correct_ans = answer_map.get(image_name, answer_map.get(image_path, "—"))
            task_data.append({
                "num": idx + 1,
                "image": image_path,
                "student_answer": student_ans or "—",
                "correct_answer": str(correct_ans),
                "is_correct": bool(result.task_marks[idx]),
            })

        self._animating = False
        grade_color = Theme.SUCCESS if result.grade >= 4 else Theme.DANGER
        chart = self._build_result_chart(task_data, scale=1.0)

        result_view = ft.Container(
            expand=True,
            bgcolor=Theme.BG_BASE,
            content=ft.Row([
                ft.Container(expand=True),
                ft.Column([
                    ft.Text("Результат теста", size=Theme.SIZE_XXLARGE,
                            color=Theme.TEXT_TERTIARY),
                    ft.Text(f"Оценка: {result.grade}",
                            size=36, color=grade_color,
                            weight=ft.FontWeight.BOLD),
                    ft.Text(
                        f"Правильно: {result.total_score} из 10  •  {result.duration}",
                        size=Theme.SIZE_LARGE, color=Theme.TEXT_PRIMARY),
                    ft.Container(height=12),
                    chart,
                    ft.Container(height=8),
                    ft.Text("Нажмите на красный столбец, чтобы посмотреть ошибку",
                            size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY,
                            text_align=ft.TextAlign.CENTER),
                    ft.Container(height=20),
                    ft.FilledButton(
                        "В меню",
                        on_click=lambda _e: self.controller.back_to_main(),
                        width=300, height=50,
                        style=ft.ButtonStyle(text_style=ft.TextStyle(size=16)),
                    ),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                   alignment=ft.MainAxisAlignment.CENTER,
                   spacing=0),
                ft.Container(expand=True),
            ], alignment=ft.MainAxisAlignment.CENTER),
        )

        self.controller.content.content = result_view
        self.page.update()

    def _build_result_chart(self, task_data, scale: float = 1.0) -> ft.Control:
        BAR_W = int(44 * scale)
        BAR_MAX_H = int(300 * scale)
        BAR_GAP = 8
        FONT_SZ = 13
        SPACING = 5

        def _on_bar_click(td):
            if not td["is_correct"]:
                self._open_retry_dialog(td)

        bars = []
        for td in task_data:
            color = Theme.SUCCESS if td["is_correct"] else Theme.DANGER
            bar = ft.Container(
                width=BAR_W,
                height=BAR_MAX_H,
                bgcolor=color,
                border_radius=ft.border_radius.only(top_left=6, top_right=6),
                on_click=lambda _e, td=td: _on_bar_click(td),
                ink=True,
            )
            col = ft.Column([
                ft.Text("✓" if td["is_correct"] else "✗",
                        size=FONT_SZ,
                        color=color,
                        weight=ft.FontWeight.W_600,
                        text_align=ft.TextAlign.CENTER),
                bar,
                ft.Text(str(td["num"]), size=FONT_SZ, color=Theme.TEXT_SECONDARY,
                        text_align=ft.TextAlign.CENTER),
            ], spacing=SPACING, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
            bars.append(col)

        return ft.Container(
            content=ft.Row(bars, alignment=ft.MainAxisAlignment.SPACE_EVENLY,
                           spacing=BAR_GAP),
            padding=ft.padding.symmetric(vertical=12),
            bgcolor=Theme.BG_CARD,
            border_radius=12,
        )

    def _open_retry_dialog(self, td) -> None:
        image_path = td["image"]

        def _open_draft(_e):
            _open_draft_tkinter(image_path)

        def _close(_e):
            close_dialog(self.page, dlg)

        dlg = ft.AlertDialog(
            modal=True,
            bgcolor=Theme.BG_PANEL,
            shape=ft.RoundedRectangleBorder(radius=12),
            title_padding=10,
            content_padding=ft.padding.all(16),
            title=ft.Text(
                f"Задание №{td['num']}",
                size=Theme.SIZE_XLARGE,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
                text_align=ft.TextAlign.CENTER,
            ),
            content=ft.Container(
                width=500,
                content=ft.Column([
                    ft.Image(src=image_path, fit=ft.BoxFit.CONTAIN, height=240,
                             border_radius=8),
                    ft.Divider(height=1, color=Theme.DIVIDER),
                    ft.Row([
                        ft.Column([
                            ft.Text("Ваш ответ:", size=11, color=Theme.TEXT_SECONDARY),
                            ft.Text(td["student_answer"], size=Theme.SIZE_NORMAL,
                                    color=Theme.DANGER, selectable=True,
                                    weight=ft.FontWeight.W_500),
                        ], spacing=2),
                        ft.Column([
                            ft.Text("Правильный ответ:", size=11, color=Theme.TEXT_SECONDARY),
                            ft.Text(td["correct_answer"], size=Theme.SIZE_NORMAL,
                                    color=Theme.SUCCESS, selectable=True,
                                    weight=ft.FontWeight.W_500),
                        ], spacing=2),
                    ], spacing=24, alignment=ft.MainAxisAlignment.START),
                ], spacing=8, horizontal_alignment=ft.CrossAxisAlignment.START,
                   scroll=ft.ScrollMode.AUTO),
            ),
            actions=[
                ft.OutlinedButton("Черновик", on_click=_open_draft,
                                  icon=icons.EDIT),
                ft.FilledButton("Закрыть", on_click=_close),
            ],
        )
        open_dialog(self.page, dlg)


# ---------------------------------------------------------------------------
# Черновик (tkinter — полностью локальное рисование, без websocket)
# ---------------------------------------------------------------------------


def _open_draft_tkinter(image_src: str | None = None) -> None:
    """Открыть черновик в отдельном окне tkinter.

    tkinter Canvas работает локально — рисование моментальное, без
    сериализации и передачи данных через websocket (в отличие от Flet).

    ЛКМ — рисование (линии).
    ПКМ — ластик (удаляет элементы рядом с курсором).
    """
    import threading

    def _run() -> None:
        import tkinter as tk
        from PIL import Image as PILImage, ImageTk

        _W, _H = 1200, 800
        _PENCIL_W = 3
        _ERASE_R = 15
        _COLOR = "#DC3232"

        root = tk.Tk()
        root.title("Черновик — ЛКМ рисовать · ПКМ стереть")
        root.resizable(False, False)
        root.attributes("-topmost", True)

        canvas = tk.Canvas(root, width=_W, height=_H, bg="white",
                           highlightthickness=0, cursor="crosshair")
        canvas.pack()

        # Фоновое изображение — масштабируем в верхнюю часть (~55%),
        # ниже — свободное место для рисования (как в tk-версии app/).
        _bg_ref: list[ImageTk.PhotoImage] = []
        if image_src:
            try:
                pil_img = PILImage.open(image_src)
                img_w, img_h = pil_img.size
                img_ratio = img_w / img_h
                max_img_height = int(_H * 0.55)
                max_img_width = _W - 100
                if max_img_width / img_ratio <= max_img_height:
                    new_w = max_img_width
                    new_h = int(new_w / img_ratio)
                else:
                    new_h = max_img_height
                    new_w = int(new_h * img_ratio)
                resized = pil_img.resize((new_w, new_h), PILImage.LANCZOS)
                tk_img = ImageTk.PhotoImage(resized)
                _bg_ref.append(tk_img)
                x_pos = (_W - new_w) // 2
                y_pos = 30
                canvas.create_image(x_pos, y_pos, anchor="nw", image=tk_img)
                line_y = y_pos + new_h + 20
                canvas.create_line(
                    50, line_y, _W - 50, line_y,
                    fill="#CCCCCC", width=2, dash=(5, 5),
                )
                canvas.create_text(
                    _W // 2, line_y + 15,
                    text="↓ Место для записей ↓",
                    fill="#999999", font=("Arial", 12),
                )
            except Exception:
                pass

        last_xy: list[float | None] = [None, None]

        def _draw_start(event: tk.Event) -> None:
            last_xy[0] = event.x
            last_xy[1] = event.y

        def _draw_move(event: tk.Event) -> None:
            if last_xy[0] is None:
                return
            canvas.create_line(
                last_xy[0], last_xy[1], event.x, event.y,
                fill=_COLOR, width=_PENCIL_W, capstyle=tk.ROUND,
                tags="stroke",
            )
            last_xy[0] = event.x
            last_xy[1] = event.y

        def _draw_end(_event: tk.Event) -> None:
            last_xy[0] = None
            last_xy[1] = None

        def _erase(event: tk.Event) -> None:
            x, y = event.x, event.y
            items = canvas.find_overlapping(
                x - _ERASE_R, y - _ERASE_R, x + _ERASE_R, y + _ERASE_R,
            )
            for item_id in items:
                if "stroke" in canvas.gettags(item_id):
                    canvas.delete(item_id)

        def _clear() -> None:
            canvas.delete("stroke")

        canvas.bind("<ButtonPress-1>", _draw_start)
        canvas.bind("<B1-Motion>", _draw_move)
        canvas.bind("<ButtonRelease-1>", _draw_end)
        canvas.bind("<ButtonPress-3>", _erase)
        canvas.bind("<B3-Motion>", _erase)

        btn_frame = tk.Frame(root)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)
        tk.Button(btn_frame, text="Очистить", command=_clear).pack(side=tk.LEFT)
        tk.Button(btn_frame, text="Закрыть", command=root.destroy).pack(
            side=tk.RIGHT,
        )

        root.mainloop()

    threading.Thread(target=_run, daemon=True).start()


# ---------------------------------------------------------------------------
# Хелперы оформления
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
    icon: object, text: str, on_click: Callable, *, bgcolor: str, text_color: str
) -> ft.Control:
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


def build_testing_view(page: ft.Page) -> ft.View:
    return TestingController(page).build_view()
