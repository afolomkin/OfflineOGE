"""Flet-экран «Тестирование» (С максимальной оптимизацией производительности)."""

from __future__ import annotations

import asyncio
import base64
import os
import sys
import time
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
from math import hypot
from typing import Callable

import flet as ft
import flet.canvas as cv
from PIL import Image, ImageDraw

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

        self.students = services.list_students(state.filepath) if state.filepath else []
        self.grouped = services.group_students(self.students)
        self.sessions = services.get_sessions(state.filepath) if state.filepath else {}
        self._active_area: ActiveTestArea | None = None

    def build_view(self) -> ft.View:
        self.render_selector()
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
        SetupPanel(self).render()

    def start_test(self, *, restore: bool, test_date: date) -> None:
        student = self.state.selected_student
        if student is None:
            show_snackbar(
                self.page, "Выберите ученика полностью.", bgcolor=Theme.WARNING
            )
            return
        try:
            session = services.build_session(
                state.filepath, student, restore=restore, test_date=test_date
            )
        except Exception as exc:
            show_snackbar(
                self.page, f"Ошибка сборки варианта: {exc}", bgcolor=Theme.DANGER
            )
            return

        if len(session.images) < 10:
            show_snackbar(self.page, "В банке не хватает файлов.", bgcolor=Theme.DANGER)
            return

        self.state.current_session = session
        self._active_area = ActiveTestArea(self, session)
        self._active_area.render()

    def back_to_main(self) -> None:
        self._teardown_active_area()
        self._restore_window_close()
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
            "Продолжить черновик", lambda _e: self._start(restore=True)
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
        else:
            self.selected_caption.value = "Выберите ученика для запуска варианта"
            self.selected_caption.color = Theme.TEXT_SECONDARY

        if update_ui:
            self.page.update()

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
                                    icon=getattr(icons, "ARROW_BACK", None)
                                    or ft.icons.ARROW_BACK,
                                    icon_size=24,
                                    icon_color=Theme.PRIMARY,
                                    bgcolor=Theme.PRIMARY_LIGHT,
                                    on_click=self._nav_prev,
                                    tooltip="Предыдущее",
                                ),
                                self.active_answer_field,
                                ft.IconButton(
                                    icon=getattr(icons, "ARROW_FORWARD", None)
                                    or ft.icons.ARROW_FORWARD,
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
                    # Обновленные кнопки управления тестом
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
                sys.exit(0)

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
        open_dialog(self.page, _DraftDialog(self.page, image_src=image_src).build())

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
            show_snackbar(self.page, f"Ошибка сохранения: {exc}", bgcolor=Theme.DANGER)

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
# Оптимизированный Черновик (Pillow PNG + Stroke Eraser)
# ---------------------------------------------------------------------------


def _segment_distance_sq(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    """Квадрат расстояния от точки до отрезка (для ластика)."""
    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0.0:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))
    return (px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2


def _point_distance_sq(
    px: float, py: float, x: float, y: float
) -> float:
    return (px - x) ** 2 + (py - y) ** 2


def _extend_bounds(
    bounds: tuple[float, float, float, float],
    point: tuple[float, float],
) -> tuple[float, float, float, float]:
    return (
        min(bounds[0], point[0]),
        min(bounds[1], point[1]),
        max(bounds[2], point[0]),
        max(bounds[3], point[1]),
    )


@dataclass
class _DraftStroke:
    points: list[tuple[float, float]]
    bounds: tuple[float, float, float, float]


@dataclass
class _DraftTile:
    left: int
    top: int
    width: int
    height: int
    image: Image.Image
    image_control: ft.Image
    control: ft.Control


class _DraftDialog:
    _DIALOG_WIDTH, _DIALOG_HEIGHT = 1000, 700
    _PENCIL_WIDTH = 3
    _ERASER_RADIUS = 25
    _LIVE_UPDATE_INTERVAL = 0.03
    _ERASE_FLUSH_INTERVAL = 0.12
    _MIN_POINT_DISTANCE_SQ = 1.0
    _TILE_SIZE = 100
    _RENDER_SCALE = 3
    _SMOOTH_STEP = 2.0
    _PENCIL_COLOR = (220, 50, 50, 255)

    def __init__(self, page: ft.Page, *, image_src: str | None = None) -> None:
        self.page = page
        self.image_src = image_src
        self.strokes: list[_DraftStroke] = []
        self.current_stroke: list[tuple[float, float]] = []
        self.current_path = cv.Path(
            paint=ft.Paint(
                color=ft.Colors.with_opacity(1, Theme.DANGER),
                stroke_width=self._PENCIL_WIDTH,
                style=ft.PaintingStyle.STROKE,
                stroke_cap=ft.StrokeCap.ROUND,
                stroke_join=ft.StrokeJoin.ROUND,
            )
        )
        self.current_path.elements = []
        self.current_canvas = cv.Canvas(
            shapes=[self.current_path],
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
        )
        self._last_draw_update_at = 0.0
        self._last_erase_flush_at = 0.0
        self._pending_eraser_points: list[tuple[float, float]] = []
        self._empty_src = self._encode_image(
            Image.new("RGBA", (1, 1), (0, 0, 0, 0))
        )
        self._tiles = self._make_tiles()
        self._canvas_stack: ft.Stack | None = None
        self._background_controls: list[ft.Control] = []

    def _event_point(self, e: ft.ControlEvent) -> tuple[float, float] | None:
        pos = getattr(e, "local_position", None)
        return (float(pos.x), float(pos.y)) if pos else None

    @staticmethod
    def _bounds(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
        xs = [pt[0] for pt in points]
        ys = [pt[1] for pt in points]
        return min(xs), min(ys), max(xs), max(ys)

    @staticmethod
    def _intersects(
        a: tuple[float, float, float, float],
        b: tuple[float, float, float, float],
        padding: float = 0.0,
    ) -> bool:
        return not (
            a[2] + padding < b[0]
            or a[0] - padding > b[2]
            or a[3] + padding < b[1]
            or a[1] - padding > b[3]
        )

    @staticmethod
    def _new_tile_image(width: int, height: int) -> Image.Image:
        return Image.new("RGBA", (width, height), (0, 0, 0, 0))

    def _make_tiles(self) -> list[_DraftTile]:
        tiles: list[_DraftTile] = []
        for top in range(0, self._DIALOG_HEIGHT, self._TILE_SIZE):
            height = min(self._TILE_SIZE, self._DIALOG_HEIGHT - top)
            for left in range(0, self._DIALOG_WIDTH, self._TILE_SIZE):
                width = min(self._TILE_SIZE, self._DIALOG_WIDTH - left)
                image = self._new_tile_image(width, height)
                image_control = ft.Image(
                    src=self._empty_src,
                    width=width,
                    height=height,
                    fit=ft.BoxFit.FILL,
                )
                control = ft.Container(
                    left=left,
                    top=top,
                    width=width,
                    height=height,
                    content=image_control,
                )
                tiles.append(
                    _DraftTile(
                        left=left,
                        top=top,
                        width=width,
                        height=height,
                        image=image,
                        image_control=image_control,
                        control=control,
                    )
                )
        return tiles

    @staticmethod
    def _draw_stroke(
        draw: ImageDraw.ImageDraw,
        stroke: list[tuple[float, float]],
        *,
        color: tuple[int, int, int, int],
        width: int,
    ) -> None:
        if len(stroke) == 1:
            x, y = stroke[0]
            radius = width / 2
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
            return
        if len(stroke) > 1:
            draw.line(stroke, fill=color, width=width, joint="curve")
            radius = width / 2
            for x, y in (stroke[0], stroke[-1]):
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    def _smoothed_points(
        self, points: list[tuple[float, float]]
    ) -> list[tuple[float, float]]:
        if len(points) < 3:
            return points

        smoothed: list[tuple[float, float]] = [points[0]]
        step = self._SMOOTH_STEP
        for index in range(1, len(points) - 1):
            prev_x, prev_y = points[index - 1]
            curr_x, curr_y = points[index]
            next_x, next_y = points[index + 1]
            control_x = (prev_x + curr_x + next_x) / 3
            control_y = (prev_y + curr_y + next_y) / 3
            end_x = (curr_x + next_x) / 2
            end_y = (curr_y + next_y) / 2

            start_x, start_y = smoothed[-1]
            distance = max(1.0, hypot(end_x - start_x, end_y - start_y))
            segments = max(1, int(distance / step))
            for segment in range(1, segments + 1):
                t = segment / segments
                inv = 1.0 - t
                smoothed.append(
                    (
                        inv * inv * start_x
                        + 2 * inv * t * control_x
                        + t * t * end_x,
                        inv * inv * start_y
                        + 2 * inv * t * control_y
                        + t * t * end_y,
                    )
                )

        smoothed.append(points[-1])
        return smoothed

    def _draw_antialiased_stroke(
        self, image: Image.Image, stroke: list[tuple[float, float]]
    ) -> None:
        scale = self._RENDER_SCALE
        scaled = Image.new(
            "RGBA", (image.width * scale, image.height * scale), (0, 0, 0, 0)
        )
        points = [(x * scale, y * scale) for x, y in self._smoothed_points(stroke)]
        self._draw_stroke(
            ImageDraw.Draw(scaled),
            points,
            color=self._PENCIL_COLOR,
            width=self._PENCIL_WIDTH * scale,
        )
        resample = getattr(Image.Resampling, "LANCZOS", Image.LANCZOS)
        image.alpha_composite(scaled.resize(image.size, resample))

    @staticmethod
    def _encode_image(image: Image.Image) -> str:
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return "data:image/png;base64," + encoded

    def _draw_on_tile(
        self, tile: _DraftTile, points: list[tuple[float, float]]
    ) -> None:
        shifted = [(x - tile.left, y - tile.top) for x, y in points]
        self._draw_antialiased_stroke(tile.image, shifted)

    def _tile_bounds(self, tile: _DraftTile) -> tuple[float, float, float, float]:
        return (
            tile.left,
            tile.top,
            tile.left + tile.width,
            tile.top + tile.height,
        )

    def _tile_indices_for_bounds(
        self, bounds: tuple[float, float, float, float]
    ) -> list[int]:
        return [
            idx
            for idx, tile in enumerate(self._tiles)
            if self._intersects(bounds, self._tile_bounds(tile), self._PENCIL_WIDTH + 3)
        ]

    def _update_tile(self, tile: _DraftTile) -> None:
        tile.image_control.src = self._encode_image(tile.image)
        tile.image_control.update()

    def _reset_tile(self, tile: _DraftTile) -> None:
        tile.image = self._new_tile_image(tile.width, tile.height)
        tile.image_control.src = self._empty_src

    def _commit_stroke_to_tiles(
        self, points: list[tuple[float, float]], bounds: tuple[float, float, float, float]
    ) -> None:
        for idx in self._tile_indices_for_bounds(bounds):
            tile = self._tiles[idx]
            self._draw_on_tile(tile, points)
            self._update_tile(tile)

    def _rebuild_tiles(self, dirty_indices: set[int]) -> None:
        for idx in dirty_indices:
            self._reset_tile(self._tiles[idx])

        for stroke in self.strokes:
            for idx in dirty_indices:
                tile = self._tiles[idx]
                if self._intersects(
                    stroke.bounds, self._tile_bounds(tile), self._PENCIL_WIDTH + 3
                ):
                    self._draw_on_tile(tile, stroke.points)

        for idx in dirty_indices:
            self._update_tile(self._tiles[idx])

    def _erase_stroke_points(
        self, stroke: _DraftStroke, points: list[tuple[float, float]]
    ) -> list[_DraftStroke]:
        r2 = self._ERASER_RADIUS * self._ERASER_RADIUS
        pieces: list[_DraftStroke] = []
        piece: list[tuple[float, float]] = []
        prev_erased = False

        for index, (px, py) in enumerate(stroke.points):
            point_erased = any(
                _point_distance_sq(px, py, erase_x, erase_y) <= r2
                for erase_x, erase_y in points
            )
            if not point_erased and index > 0:
                prev_x, prev_y = stroke.points[index - 1]
                point_erased = any(
                    _segment_distance_sq(erase_x, erase_y, prev_x, prev_y, px, py)
                    <= r2
                    for erase_x, erase_y in points
                )
            if point_erased:
                if piece:
                    pieces.append(_DraftStroke(points=piece, bounds=self._bounds(piece)))
                    piece = []
                prev_erased = True
            else:
                if index > 0 and prev_erased:
                    prev_x, prev_y = stroke.points[index - 1]
                    if not any(
                        _point_distance_sq(prev_x, prev_y, erase_x, erase_y) <= r2
                        for erase_x, erase_y in points
                    ):
                        piece.append((prev_x, prev_y))
                piece.append((px, py))
                prev_erased = False

        if piece:
            pieces.append(_DraftStroke(points=piece, bounds=self._bounds(piece)))
        return pieces

    def _stroke_touches_eraser(
        self, stroke: _DraftStroke, eraser_points: list[tuple[float, float]]
    ) -> bool:
        r2 = self._ERASER_RADIUS * self._ERASER_RADIUS
        for px, py in stroke.points:
            if any(_point_distance_sq(px, py, x, y) <= r2 for x, y in eraser_points):
                return True

        for prev, current in zip(stroke.points, stroke.points[1:]):
            prev_x, prev_y = prev
            curr_x, curr_y = current
            if any(
                _segment_distance_sq(x, y, prev_x, prev_y, curr_x, curr_y) <= r2
                for x, y in eraser_points
            ):
                return True
        return False

    def _reset_current_path(self) -> None:
        self.current_path.elements = []

    # ----- ЛКМ: Быстрое рисование (1 штрих = список точек) -----
    def _pan_start(self, e: ft.DragStartEvent) -> None:
        pt = self._event_point(e)
        if not pt:
            return

        self.current_stroke = [pt]
        self.current_path.elements = [cv.Path.MoveTo(*pt)]
        self._last_draw_update_at = time.perf_counter()
        self.current_canvas.update()

    def _pan_update(self, e: ft.DragUpdateEvent) -> None:
        if not self.current_stroke:
            return
        pt = self._event_point(e)
        if not pt:
            return

        last_x, last_y = self.current_stroke[-1]
        if (pt[0] - last_x) ** 2 + (pt[1] - last_y) ** 2 < self._MIN_POINT_DISTANCE_SQ:
            return

        self.current_stroke.append(pt)
        self.current_path.elements.append(cv.Path.LineTo(*pt))
        now = time.perf_counter()
        if now - self._last_draw_update_at >= self._LIVE_UPDATE_INTERVAL:
            self._last_draw_update_at = now
            self.current_canvas.update()

    def _pan_end(self, _e: ft.DragEndEvent) -> None:
        if not self.current_stroke or self._canvas_stack is None:
            return

        points = self.current_stroke
        bounds = self._bounds(points)
        self.strokes.append(_DraftStroke(points=points.copy(), bounds=bounds))
        self.current_stroke = []
        self._reset_current_path()
        self._commit_stroke_to_tiles(points, bounds)
        self.current_canvas.update()

    def _erase_pending_points(self, *, force: bool = False) -> None:
        if not self._pending_eraser_points:
            return
        now = time.perf_counter()
        if (
            not force
            and now - self._last_erase_flush_at < self._ERASE_FLUSH_INTERVAL
        ):
            return

        eraser_points = self._pending_eraser_points
        self._pending_eraser_points = []
        self._last_erase_flush_at = now
        eraser_bounds = (
            eraser_points[0][0],
            eraser_points[0][1],
            eraser_points[0][0],
            eraser_points[0][1],
        )
        for point in eraser_points[1:]:
            eraser_bounds = _extend_bounds(eraser_bounds, point)

        survivors = []
        dirty_indices: set[int] = set()
        changed = False

        for stroke in self.strokes:
            if not self._intersects(stroke.bounds, eraser_bounds, self._ERASER_RADIUS):
                survivors.append(stroke)
                continue

            if not self._stroke_touches_eraser(stroke, eraser_points):
                survivors.append(stroke)
                continue

            pieces = self._erase_stroke_points(stroke, eraser_points)
            if len(pieces) != 1 or pieces[0].points != stroke.points:
                changed = True
                dirty_indices.update(self._tile_indices_for_bounds(stroke.bounds))
                for piece in pieces:
                    dirty_indices.update(self._tile_indices_for_bounds(piece.bounds))
                    survivors.append(piece)
            else:
                survivors.append(stroke)

        if changed and self._canvas_stack is not None:
            self.strokes[:] = survivors
            self._rebuild_tiles(dirty_indices)
            self._canvas_stack.update()

    # ----- ПКМ: Быстрый ластик для штрихов (Stroke Eraser) -----
    def _erase_at(self, x: float, y: float, *, force: bool = False) -> None:
        self._pending_eraser_points.append((x, y))
        self._erase_pending_points(force=force)

    def _finish_erase(self, e: ft.ControlEvent) -> None:
        pt = self._event_point(e)
        if pt:
            self._pending_eraser_points.append(pt)
        self._erase_pending_points(force=True)

    def _erase_now(self, x: float, y: float) -> None:
        self._erase_at(x, y, force=True)

    def _erase_drag(self, x: float, y: float) -> None:
        self._erase_at(x, y)

    def _on_secondary_tap_down(self, e: ft.TapEvent) -> None:
        pt = self._event_point(e)
        if pt:
            self._erase_now(*pt)

    def _on_right_pan_start(self, e: ft.PointerEvent) -> None:
        pt = self._event_point(e)
        if pt:
            self._erase_drag(*pt)

    def _on_right_pan_update(self, e: ft.PointerEvent) -> None:
        pt = self._event_point(e)
        if pt:
            self._erase_drag(*pt)

    def _on_right_pan_end(self, e: ft.PointerEvent) -> None:
        self._finish_erase(e)

    def _clear(self, _e: ft.ControlEvent) -> None:
        self.strokes.clear()
        self.current_stroke = []
        self._pending_eraser_points = []
        self._last_draw_update_at = 0.0
        self._last_erase_flush_at = 0.0
        self._reset_current_path()
        for tile in self._tiles:
            self._reset_tile(tile)
        if self._canvas_stack is not None:
            self._canvas_stack.update()
            for tile in self._tiles:
                tile.image_control.update()
            self.current_canvas.update()

    def build(self) -> ft.AlertDialog:
        self._background_controls = [
            ft.Container(
                width=self._DIALOG_WIDTH,
                height=self._DIALOG_HEIGHT,
                bgcolor=ft.Colors.WHITE,
            )
        ]
        if self.image_src:
            self._background_controls.append(
                ft.Image(
                    src=self.image_src,
                    fit=ft.BoxFit.CONTAIN,
                    width=self._DIALOG_WIDTH,
                    height=self._DIALOG_HEIGHT,
                )
            )
        self._canvas_stack = ft.Stack(
            controls=[
                *self._background_controls,
                *[tile.control for tile in self._tiles],
                self.current_canvas,
            ],
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
        )
        gesture = ft.GestureDetector(
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
            on_pan_start=self._pan_start,
            on_pan_update=self._pan_update,
            on_pan_end=self._pan_end,
            on_secondary_tap_down=self._on_secondary_tap_down,
            on_right_pan_start=self._on_right_pan_start,
            on_right_pan_update=self._on_right_pan_update,
            on_right_pan_end=self._on_right_pan_end,
            content=self._canvas_stack,
        )

        body = ft.Container(
            width=self._DIALOG_WIDTH,
            height=self._DIALOG_HEIGHT,
            bgcolor=Theme.BG_PANEL,
            border_radius=12,
            border=ft.border.all(1, Theme.BORDER),
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=gesture,
        )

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
                    "ЛКМ — рисовать · ПКМ — стереть штрих",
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
                ft.TextButton(
                    "Очистить",
                    on_click=self._clear,
                    style=ft.ButtonStyle(color=Theme.TEXT_PRIMARY),
                ),
                ft.FilledButton(
                    "Закрыть", on_click=lambda _e: close_dialog(self.page, dlg)
                ),
            ],
        )
        dlg.on_dismiss = lambda _e: close_dialog(self.page, dlg)
        return dlg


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
                                getattr(icons, "ARROW_BACK", None)
                                or ft.icons.ARROW_BACK,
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
