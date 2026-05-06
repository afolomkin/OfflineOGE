"""Flet-экран «Тестирование»."""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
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


@dataclass
class _RuntimeState:
    active_task: int = 0
    start_time: float = 0.0
    task_started_at: float = 0.0
    elapsed_times: dict[int, float] | None = None
    theory_used_tasks: dict[int, int] | None = None
    finished: bool = False


def build_testing_view(page: ft.Page) -> ft.View:
    students = services.list_students(state.filepath) if state.filepath else []
    grouped = services.group_students(students)
    sessions = services.get_sessions(state.filepath) if state.filepath else {}

    selected_student: Student | None = None
    current_session: TestingSession | None = None
    runtime = _RuntimeState(elapsed_times={}, theory_used_tasks={})

    content = ft.Container(expand=True)

    def render_selector() -> None:
        nonlocal selected_student
        try:
            page.window.prevent_close = False
        except Exception:
            pass
        classes = sorted(grouped.keys())
        class_dd = styled_dropdown(
            label="Класс",
            options=styled_options(classes) if classes else [empty_option()],
            width=120,
        )
        surname_dd = styled_dropdown(label="Фамилия", options=[empty_option()], width=190)
        name_dd = styled_dropdown(label="Имя", options=[empty_option()], width=150)
        patronymic_dd = styled_dropdown(label="Отчество", options=[empty_option()], width=170)
        date_tf = styled_textfield(
            label="Дата теста",
            value=date.today().isoformat(),
            width=135,
            hint_text="YYYY-MM-DD",
        )
        draft_banner = ft.Container(visible=False)
        selected_caption = ft.Text(
            "Выберите ученика для запуска варианта.",
            color=Theme.TEXT_SECONDARY,
            size=Theme.SIZE_NORMAL,
        )
        start_draft_btn = secondary_button(
            "Продолжить черновик",
            lambda _e: start_test(restore=True),
        )
        start_draft_btn.disabled = True
        start_draft_btn.content.color = Theme.TEXT_DISABLED

        def set_draft_button_enabled(enabled: bool) -> None:
            start_draft_btn.disabled = not enabled
            start_draft_btn.content.color = (
                Theme.PRIMARY if enabled else Theme.TEXT_DISABLED
            )

        def update_surnames(_e: ft.ControlEvent | None = None) -> None:
            nonlocal selected_student
            selected_student = None
            names_by_surname = grouped.get(class_dd.value or "", {})
            surnames = sorted(names_by_surname.keys())
            surname_dd.options = styled_options(surnames) if surnames else [empty_option()]
            surname_dd.value = surnames[0] if len(surnames) == 1 else None
            name_dd.options = [empty_option()]
            name_dd.value = None
            patronymic_dd.options = [empty_option()]
            patronymic_dd.value = None
            draft_banner.visible = False
            set_draft_button_enabled(False)
            if surname_dd.value:
                update_names()
            page.update()

        def update_names(_e: ft.ControlEvent | None = None) -> None:
            nonlocal selected_student
            selected_student = None
            names_by_surname = grouped.get(class_dd.value or "", {})
            students_by_name = names_by_surname.get(surname_dd.value or "", {})
            names = sorted(students_by_name.keys())
            name_dd.options = styled_options(names) if names else [empty_option()]
            name_dd.value = names[0] if len(names) == 1 else None
            patronymic_dd.options = [empty_option()]
            patronymic_dd.value = None
            draft_banner.visible = False
            set_draft_button_enabled(False)
            if name_dd.value:
                update_patronymics()
            page.update()

        def update_patronymics(_e: ft.ControlEvent | None = None) -> None:
            nonlocal selected_student
            selected_student = None
            candidates = _selected_candidates()
            patronymics = sorted({candidate.och for candidate in candidates})
            patronymic_dd.options = (
                styled_options(patronymics) if patronymics else [empty_option()]
            )
            patronymic_dd.value = patronymics[0] if len(patronymics) == 1 else None
            draft_banner.visible = False
            set_draft_button_enabled(False)
            if patronymic_dd.value:
                update_selected()
            page.update()

        def update_selected(_e: ft.ControlEvent | None = None) -> None:
            nonlocal selected_student
            candidates = [
                candidate
                for candidate in _selected_candidates()
                if candidate.och == (patronymic_dd.value or "")
            ]
            selected_student = candidates[0] if len(candidates) == 1 else None
            if selected_student and selected_student.key in sessions:
                draft_banner.content = _info_banner(
                    "Найден черновик",
                    "Для этого ученика есть незавершённый тест. Можно продолжить его "
                    "или начать новый вариант.",
                    Theme.WARNING_LIGHT,
                    Theme.WARNING,
                )
                draft_banner.visible = True
                set_draft_button_enabled(True)
            else:
                draft_banner.visible = False
                set_draft_button_enabled(False)
            if selected_student:
                selected_caption.value = f"{selected_student.klass} · {selected_student.fio}"
                selected_caption.color = Theme.TEXT_PRIMARY
            else:
                selected_caption.value = "Выберите ученика для запуска варианта."
                selected_caption.color = Theme.TEXT_SECONDARY
            page.update()

        def _selected_candidates() -> list[Student]:
            return grouped.get(class_dd.value or "", {}).get(
                surname_dd.value or "", {}
            ).get(name_dd.value or "", [])

        def start_test(*, restore: bool) -> None:
            nonlocal current_session
            if not selected_student:
                show_snackbar(page, "Выберите ученика полностью.", bgcolor=Theme.WARNING)
                return
            try:
                test_date = date.fromisoformat(date_tf.value.strip())
            except ValueError:
                show_snackbar(page, "Дата должна быть в формате YYYY-MM-DD.", bgcolor=Theme.WARNING)
                return
            try:
                current_session = services.build_session(
                    state.filepath,
                    selected_student,
                    restore=restore,
                    test_date=test_date,
                )
            except Exception as exc:
                show_snackbar(page, f"Не удалось сформировать вариант: {exc}", bgcolor=Theme.DANGER)
                return
            if len(current_session.images) < 10:
                show_snackbar(
                    page,
                    "В банке заданий не хватает файлов для полного варианта.",
                    bgcolor=Theme.DANGER,
                )
                return
            render_test()

        class_dd.on_select = update_surnames
        surname_dd.on_select = update_names
        name_dd.on_select = update_patronymics
        patronymic_dd.on_select = update_selected

        content.content = _shell(
            page,
            title="Тестирование",
            subtitle="Выберите ученика и запустите персональный вариант ОГЭ.",
            body=ft.Container(
                alignment=ft.Alignment.CENTER,
                content=ft.Container(
                    width=760,
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Container(
                                        content=ft.Icon(
                                            icons.ASSIGNMENT,
                                            color=Theme.TEXT_ON_PRIMARY,
                                            size=26,
                                        ),
                                        width=46,
                                        height=46,
                                        border_radius=14,
                                        bgcolor=Theme.PRIMARY,
                                        alignment=ft.Alignment.CENTER,
                                    ),
                                    ft.Column(
                                        [
                                            ft.Text(
                                                "Новый вариант",
                                                size=Theme.SIZE_XLARGE,
                                                weight=ft.FontWeight.BOLD,
                                                color=Theme.TEXT_PRIMARY,
                                            ),
                                            selected_caption,
                                        ],
                                        spacing=2,
                                        expand=True,
                                    ),
                                ],
                                spacing=12,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Row(
                                [class_dd, date_tf],
                                spacing=10,
                                wrap=True,
                            ),
                            ft.Row(
                                [surname_dd, name_dd, patronymic_dd],
                                spacing=10,
                                wrap=True,
                            ),
                            draft_banner,
                            ft.Row(
                                [
                                    success_button(
                                        "Начать тест",
                                        lambda _e: start_test(restore=False),
                                    ),
                                    start_draft_btn,
                                ],
                                spacing=10,
                                wrap=True,
                            ),
                        ],
                        spacing=14,
                        tight=True,
                    ),
                    padding=ft.padding.all(18),
                    bgcolor=Theme.BG_PANEL,
                    border_radius=18,
                    border=ft.border.all(1, Theme.BORDER),
                    shadow=ft.BoxShadow(
                        blur_radius=20,
                        spread_radius=0,
                        color="#14000000",
                        offset=ft.Offset(0, 8),
                    ),
                ),
            ),
        )
        page.update()

    def render_test() -> None:
        if current_session is None:
            render_selector()
            return

        runtime.active_task = 0
        runtime.start_time = time.perf_counter()
        runtime.task_started_at = runtime.start_time
        runtime.elapsed_times = dict(current_session.elapsed_times or {})
        runtime.theory_used_tasks = {}
        runtime.finished = False
        # -- intercept window close during test --
        _close_dialog_ref: list[ft.AlertDialog] = []

        def _on_window_event(e: object) -> None:
            data = getattr(e, "data", None) or getattr(e, "type", None) or ""
            if str(data).lower() == "close" and not runtime.finished:
                if _close_dialog_ref:
                    return
                dlg: ft.AlertDialog

                def _yes(_e: ft.ControlEvent) -> None:
                    close_dialog(page, dlg)
                    _close_dialog_ref.clear()
                    sys.exit(0)

                def _no(_e: ft.ControlEvent) -> None:
                    close_dialog(page, dlg)
                    _close_dialog_ref.clear()

                dlg = ft.AlertDialog(
                    modal=True,
                    title=ft.Text(
                        "Не сохранять тест?",
                        color=Theme.TEXT_PRIMARY,
                        weight=ft.FontWeight.BOLD,
                    ),
                    content=ft.Text(
                        "Ответы не будут сохранены. Вы уверены?",
                        color=Theme.TEXT_SECONDARY,
                    ),
                    actions=[
                        ft.FilledButton(
                            content=ft.Text("Да, закрыть", color=Theme.TEXT_ON_PRIMARY),
                            on_click=_yes,
                            style=ft.ButtonStyle(bgcolor=Theme.DANGER),
                        ),
                        ft.OutlinedButton(
                            content=ft.Text("Нет, вернуться", color=Theme.PRIMARY),
                            on_click=_no,
                            style=ft.ButtonStyle(
                                side=ft.BorderSide(1, Theme.PRIMARY),
                            ),
                        ),
                    ],
                    actions_alignment=ft.MainAxisAlignment.END,
                )
                _close_dialog_ref.append(dlg)
                open_dialog(page, dlg)

        try:
            page.window.prevent_close = True
            page.window.on_event = _on_window_event
        except Exception:
            pass

        timer_text = ft.Text("00:00", size=Theme.SIZE_XLARGE, weight=ft.FontWeight.BOLD)
        task_title = ft.Text("", size=Theme.SIZE_XLARGE, weight=ft.FontWeight.BOLD)
        image_holder = ft.Container(expand=True)
        answer_fields: list[ft.TextField] = []
        task_buttons: list[ft.Container] = []

        def total_seconds() -> float:
            return (
                current_session.total_spent_before
                + time.perf_counter()
                - runtime.start_time
            )

        def tick() -> None:
            if runtime.finished:
                return
            seconds = int(total_seconds())
            timer_text.value = f"{seconds // 60:02d}:{seconds % 60:02d}"
            timer_text.color = (
                Theme.DANGER if seconds >= 3000
                else Theme.WARNING if seconds >= 1800
                else Theme.TEXT_PRIMARY
            )
            page.update()

        def schedule_tick() -> None:
            tick()
            if not runtime.finished:
                page.run_task(_sleep_then_tick)

        async def _sleep_then_tick() -> None:
            import asyncio

            await asyncio.sleep(1)
            schedule_tick()

        def commit_active_time() -> None:
            if runtime.elapsed_times is None:
                runtime.elapsed_times = {}
            now = time.perf_counter()
            elapsed = max(0.0, now - runtime.task_started_at)
            runtime.elapsed_times[runtime.active_task] = (
                runtime.elapsed_times.get(runtime.active_task, 0.0) + elapsed
            )
            runtime.task_started_at = now

        def switch_task(index: int) -> None:
            commit_active_time()
            runtime.active_task = index
            runtime.task_started_at = time.perf_counter()
            task_title.value = f"Задание № {index + 1}"
            image_path = current_session.images[index]
            image_holder.content = ft.Image(
                src=image_path,
                fit=ft.BoxFit.CONTAIN,
                expand=True,
                error_content=ft.Text(
                    f"Не удалось открыть файл: {image_path}",
                    color=Theme.DANGER,
                ),
            )
            refresh_task_buttons()
            page.update()

        def refresh_task_buttons() -> None:
            for idx, button in enumerate(task_buttons):
                has_answer = bool(answer_fields[idx].value.strip())
                if idx == runtime.active_task:
                    button.bgcolor = Theme.PRIMARY
                elif has_answer:
                    button.bgcolor = Theme.SUCCESS_LIGHT
                else:
                    button.bgcolor = Theme.BG_PANEL
                button.border = ft.border.all(
                    2 if idx == runtime.active_task else 1,
                    Theme.PRIMARY if idx == runtime.active_task else Theme.BORDER,
                )

        def show_theory(_e: ft.ControlEvent) -> None:
            task_number = runtime.active_task + 1
            path = services.theory_path(state.filepath, task_number)
            if runtime.theory_used_tasks is not None:
                runtime.theory_used_tasks[task_number] = (
                    runtime.theory_used_tasks.get(task_number, 0) + 1
                )
            current_session.theory_total += 1
            if not services.can_show_theory(state.filepath, current_session.student):
                show_snackbar(page, "Теория недоступна для уровня ученика.", bgcolor=Theme.WARNING)
                return
            if not path or not __import__("os").path.exists(path):
                show_snackbar(
                    page,
                    f"Теория для задания №{task_number} не найдена.",
                    bgcolor=Theme.WARNING,
                )
                return

            dialog: ft.AlertDialog

            def close(_e: ft.ControlEvent) -> None:
                close_dialog(page, dialog)

            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text(
                    f"Теория к заданию №{task_number}",
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.BOLD,
                ),
                content=ft.Container(
                    content=ft.Image(src=path, fit=ft.BoxFit.CONTAIN, expand=True),
                    width=980,
                    height=680,
                    bgcolor=Theme.BG_PANEL,
                ),
                actions=[ft.TextButton(content=ft.Text("Закрыть"), on_click=close)],
                bgcolor=Theme.BG_PANEL,
            )
            open_dialog(page, dialog)

        def show_chat_stub(_e: ft.ControlEvent) -> None:
            show_snackbar(
                page,
                "Почта недоступна во время выполнения теста.",
                bgcolor=Theme.PRIMARY,
            )

        def show_draft(_e: ft.ControlEvent) -> None:
            open_dialog(page, _build_draft_dialog(page))

        def save_later(_e: ft.ControlEvent) -> None:
            commit_active_time()
            services.save_for_later(
                state.filepath,
                current_session,
                [field.value for field in answer_fields],
                runtime.elapsed_times or {},
                time.perf_counter() - runtime.start_time,
            )
            show_snackbar(page, "Черновик теста сохранён.", bgcolor=Theme.SUCCESS)
            render_selector()

        def finish(_e: ft.ControlEvent) -> None:
            if runtime.finished:
                return
            commit_active_time()
            runtime.finished = True
            for field in answer_fields:
                field.disabled = True
            try:
                result = services.finish_session(
                    state.filepath,
                    current_session,
                    [field.value for field in answer_fields],
                    runtime.elapsed_times or {},
                    total_seconds(),
                    runtime.theory_used_tasks or {},
                )
            except Exception as exc:
                runtime.finished = False
                for field in answer_fields:
                    field.disabled = False
                show_snackbar(page, f"Не удалось сохранить результат: {exc}", bgcolor=Theme.DANGER)
                return
            show_result(result)

        def show_result(result: FinishResult) -> None:
            dialog: ft.AlertDialog

            def close_result(_e: ft.ControlEvent) -> None:
                close_dialog(page, dialog)
                render_selector()

            rows = [
                ft.Container(
                    content=ft.Text(
                        f"{idx + 1}",
                        color=Theme.TEXT_ON_PRIMARY,
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    width=46,
                    height=46,
                    alignment=ft.Alignment.CENTER,
                    bgcolor=Theme.SUCCESS if mark else Theme.DANGER,
                    border_radius=12,
                )
                for idx, mark in enumerate(result.task_marks)
            ]
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text(
                    f"Оценка: {result.grade}",
                    color=Theme.SUCCESS if result.grade >= 4 else Theme.DANGER,
                    weight=ft.FontWeight.BOLD,
                    size=Theme.SIZE_XXLARGE,
                ),
                content=ft.Container(
                    width=620,
                    content=ft.Column(
                        [
                            ft.Text(
                                f"Правильных ответов: {result.total_score} из 10",
                                color=Theme.TEXT_PRIMARY,
                                size=Theme.SIZE_LARGE,
                            ),
                            ft.Text(
                                f"Время: {result.duration}",
                                color=Theme.TEXT_SECONDARY,
                                size=Theme.SIZE_NORMAL,
                            ),
                            ft.Row(rows, wrap=True, spacing=8, run_spacing=8),
                        ],
                        spacing=14,
                        tight=True,
                    ),
                ),
                actions=[
                    ft.FilledButton(
                        content=ft.Text("Вернуться в меню"),
                        on_click=close_result,
                    )
                ],
                bgcolor=Theme.BG_PANEL,
            )
            open_dialog(page, dialog)

        for idx in range(10):
            field = styled_textfield(
                label=f"Ответ {idx + 1}",
                value=current_session.answers[idx] if idx < len(current_session.answers) else "",
                width=155,
            )
            field.on_change = lambda _e: (refresh_task_buttons(), page.update())
            answer_fields.append(field)
            button: ft.Container
            button = ft.Container(
                content=ft.Text(
                    str(idx + 1),
                    color=Theme.TEXT_PRIMARY,
                    weight=ft.FontWeight.BOLD,
                    text_align=ft.TextAlign.CENTER,
                ),
                width=42,
                height=42,
                alignment=ft.Alignment.CENTER,
                border_radius=12,
                bgcolor=Theme.BG_PANEL,
                border=ft.border.all(1, Theme.BORDER),
                ink=True,
                on_click=lambda _e, i=idx: switch_task(i),
            )
            task_buttons.append(button)

        sidebar = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Container(
                                    content=ft.Text(
                                        current_session.student.fio[:1].upper() or "У",
                                        color=Theme.TEXT_ON_PRIMARY,
                                        weight=ft.FontWeight.BOLD,
                                        size=Theme.SIZE_LARGE,
                                        text_align=ft.TextAlign.CENTER,
                                    ),
                                    width=42,
                                    height=42,
                                    border_radius=14,
                                    bgcolor=Theme.PRIMARY,
                                    alignment=ft.Alignment.CENTER,
                                ),
                                ft.Column(
                                    [
                                        ft.Text(
                                            current_session.student.fio,
                                            size=Theme.SIZE_LARGE,
                                            weight=ft.FontWeight.BOLD,
                                            color=Theme.TEXT_PRIMARY,
                                            max_lines=1,
                                            overflow=ft.TextOverflow.ELLIPSIS,
                                        ),
                                        ft.Text(
                                            f"{current_session.student.klass} класс · "
                                            f"Вариант {current_session.variant}",
                                            size=Theme.SIZE_NORMAL,
                                            color=Theme.TEXT_SECONDARY,
                                            max_lines=1,
                                            overflow=ft.TextOverflow.ELLIPSIS,
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                            ],
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.all(14),
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                    ),
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(icons.TIMER, color=Theme.PRIMARY, size=20),
                                timer_text,
                            ],
                            spacing=8,
                            alignment=ft.MainAxisAlignment.CENTER,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.symmetric(horizontal=12, vertical=10),
                        bgcolor=Theme.PRIMARY_LIGHT,
                        border_radius=14,
                        border=ft.border.all(1, Theme.PRIMARY),
                    ),
                    ft.Container(
                        content=ft.Row(task_buttons, wrap=True, spacing=7, run_spacing=7),
                        padding=ft.padding.all(10),
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                    ),
                    ft.Container(
                        content=ft.Column(
                            answer_fields,
                            spacing=8,
                            scroll=ft.ScrollMode.AUTO,
                            expand=True,
                        ),
                        padding=ft.padding.all(10),
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        expand=True,
                    ),
                    secondary_button("Отложить", save_later),
                    success_button("Сдать работу", finish),
                    ft.Text(
                        "Ответы сохраняются при нажатии «Отложить».",
                        color=Theme.TEXT_MUTED,
                        size=Theme.SIZE_SMALL,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                spacing=10,
                expand=True,
            ),
            width=310,
            padding=ft.padding.all(12),
            bgcolor=Theme.BG_SUBTLE,
            border=ft.border.only(left=ft.BorderSide(1, Theme.BORDER)),
        )

        _toolbar_items: list[ft.Control] = [
            ft.Container(expand=True),
            _toolbar_button(icons.DRAW, "Черновик", show_draft, Theme.DANGER),
        ]
        if services.can_show_theory(state.filepath, current_session.student):
            _toolbar_items.append(
                _toolbar_button(icons.MENU_BOOK, "Теория", show_theory, Theme.PRIMARY),
            )
        _toolbar_items.append(
            _toolbar_button(
                icons.CHAT_BUBBLE_OUTLINE,
                "Почта",
                show_chat_stub,
                Theme.PRIMARY,
            ),
        )

        content.content = ft.Row(
            [
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Container(
                                content=ft.Row(
                                    [
                                        ft.Column(
                                            [
                                                task_title,
                                                ft.Text(
                                                    "Введите ответ справа и переходите между заданиями.",
                                                    color=Theme.TEXT_SECONDARY,
                                                    size=Theme.SIZE_NORMAL,
                                                ),
                                            ],
                                            spacing=2,
                                            expand=True,
                                        ),
                                        *_toolbar_items,
                                    ],
                                    spacing=10,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                padding=ft.padding.symmetric(horizontal=16, vertical=12),
                                bgcolor=Theme.BG_PANEL,
                                border_radius=16,
                                border=ft.border.all(1, Theme.BORDER),
                            ),
                            ft.Container(
                                content=image_holder,
                                padding=ft.padding.all(12),
                                bgcolor=Theme.BG_PANEL,
                                border_radius=16,
                                border=ft.border.all(1, Theme.BORDER),
                                expand=True,
                            ),
                        ],
                        spacing=12,
                        expand=True,
                    ),
                    padding=ft.padding.all(16),
                    expand=True,
                ),
                sidebar,
            ],
            spacing=0,
            expand=True,
        )
        switch_task(0)
        schedule_tick()

    render_selector()
    return ft.View(
        route="/testing",
        controls=[content],
        padding=ft.padding.all(0),
        bgcolor=Theme.BG_BASE,
    )


def _shell(page: ft.Page, *, title: str, subtitle: str, body: ft.Control) -> ft.Control:
    def back(_e: ft.ControlEvent) -> None:
        page.go("/")

    return ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            ft.IconButton(
                                icon=icons.ARROW_BACK,
                                icon_color=Theme.TEXT_PRIMARY,
                                hover_color=Theme.BG_ACTIVE,
                                on_click=back,
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        title,
                                        size=Theme.SIZE_XXLARGE,
                                        weight=ft.FontWeight.BOLD,
                                        color=Theme.TEXT_PRIMARY,
                                    ),
                                    ft.Text(
                                        subtitle,
                                        size=Theme.SIZE_NORMAL,
                                        color=Theme.TEXT_SECONDARY,
                                    ),
                                ],
                                spacing=2,
                            ),
                        ],
                        spacing=10,
                    ),
                    padding=ft.padding.symmetric(horizontal=18, vertical=14),
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
                ),
                ft.Container(content=body, padding=ft.padding.all(20), expand=True),
            ],
            spacing=0,
            expand=True,
        ),
        expand=True,
    )


def _info_banner(title: str, text: str, bgcolor: str, icon_color: str) -> ft.Control:
    return ft.Container(
        content=ft.Row(
            [
                ft.Icon(icons.INFO_OUTLINE, color=icon_color, size=24),
                ft.Column(
                    [
                        ft.Text(title, color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
                        ft.Text(text, color=Theme.TEXT_SECONDARY, size=Theme.SIZE_NORMAL),
                    ],
                    spacing=2,
                    expand=True,
                ),
            ],
            spacing=12,
        ),
        padding=ft.padding.all(14),
        bgcolor=bgcolor,
        border_radius=14,
        border=ft.border.all(1, icon_color),
    )


def _check_row(text: str) -> ft.Control:
    return ft.Row(
        [
            ft.Icon(icons.CHECK_CIRCLE, color=Theme.SUCCESS, size=18),
            ft.Text(text, color=Theme.TEXT_SECONDARY, size=Theme.SIZE_NORMAL),
        ],
        spacing=8,
    )


def _toolbar_button(
    icon: object,
    text: str,
    on_click: Callable[[ft.ControlEvent], None],
    color: str,
) -> ft.Control:
    return ft.FilledButton(
        content=ft.Row(
            [
                ft.Icon(icon, color=Theme.TEXT_ON_PRIMARY, size=18),
                ft.Text(text, color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600),
            ],
            spacing=6,
            tight=True,
        ),
        on_click=on_click,
        style=ft.ButtonStyle(
            bgcolor=color,
            color=Theme.TEXT_ON_PRIMARY,
        ),
    )


def _build_draft_dialog(page: ft.Page) -> ft.AlertDialog:
    shapes: list[cv.Shape] = [
        cv.Text(
            250,
            250,
            "Место для черновика",
            style=ft.TextStyle(color=Theme.TEXT_MUTED, size=20),
            alignment=ft.Alignment.CENTER,
        )
    ]
    canvas = cv.Canvas(
        shapes=shapes,
        width=900,
        height=560,
    )
    last_point: tuple[float, float] | None = None
    paint = ft.Paint(
        color=Theme.DANGER,
        stroke_width=3,
        stroke_cap=ft.StrokeCap.ROUND,
        style=ft.PaintingStyle.STROKE,
    )

    def point(event: object) -> tuple[float, float] | None:
        pos = getattr(event, "local_position", None)
        if pos is None:
            return None
        return float(pos.x), float(pos.y)

    def start(event: object) -> None:
        nonlocal last_point
        last_point = point(event)

    def update(event: object) -> None:
        nonlocal last_point
        current = point(event)
        if current is None:
            return
        if last_point is not None:
            shapes.append(
                cv.Line(last_point[0], last_point[1], current[0], current[1], paint)
            )
        last_point = current
        canvas.update()

    def clear(_e: ft.ControlEvent) -> None:
        shapes[:] = shapes[:1]
        canvas.update()

    dialog: ft.AlertDialog

    def close(_e: ft.ControlEvent) -> None:
        close_dialog(page, dialog)

    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Черновик", color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
        content=ft.Container(
            content=ft.GestureDetector(
                content=ft.Container(
                    content=canvas,
                    width=900,
                    height=560,
                    bgcolor=Theme.BG_PANEL,
                    border=ft.border.all(1, Theme.BORDER),
                    border_radius=12,
                    clip_behavior=ft.ClipBehavior.HARD_EDGE,
                ),
                on_pan_start=start,
                on_pan_update=update,
            ),
            width=920,
            height=580,
        ),
        actions=[
            ft.TextButton(content=ft.Text("Очистить"), on_click=clear),
            ft.FilledButton(content=ft.Text("Закрыть"), on_click=close),
        ],
        bgcolor=Theme.BG_PANEL,
    )
    return dialog
