"""Flet-экран «Тестирование»."""

from __future__ import annotations

import asyncio
import sys
import time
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
        self.active_task = 0
        self.start_time = time.perf_counter()
        self.task_started_at = self.start_time
        self.elapsed_times = dict(session.elapsed_times or {})
        self.theory_used_tasks = {}
        # Загружаем сохраненные ответы (если это черновик)
        self.answers = list(session.answers) + [""] * (10 - len(session.answers))
        self.finished = False


def build_testing_view(page: ft.Page) -> ft.View:
    students = services.list_students(state.filepath) if state.filepath else []
    grouped = services.group_students(students)
    sessions = services.get_sessions(state.filepath) if state.filepath else {}

    v_state = ViewState()
    content = ft.Container(expand=True)

    def render_selector() -> None:
        """Отрисовка красивого меню выбора ученика."""
        v_state.selected_student = None
        v_state.current_session = None
        try:
            page.window.prevent_close = False
            page.window.on_event = None
        except Exception:
            pass

        classes = sorted(grouped.keys())
        class_dd = styled_dropdown(
            label="Класс",
            options=styled_options(classes) if classes else [empty_option()],
            width=120,
        )
        surname_dd = styled_dropdown(
            label="Фамилия", options=[empty_option()], width=200
        )
        name_dd = styled_dropdown(label="Имя", options=[empty_option()], width=180)
        patronymic_dd = styled_dropdown(
            label="Отчество", options=[empty_option()], width=200
        )
        date_tf = styled_textfield(
            label="Дата теста",
            value=date.today().isoformat(),
            width=140,
            hint_text="YYYY-MM-DD",
        )

        draft_banner = ft.Container(visible=False)
        selected_caption = ft.Text(
            "Выберите ученика для запуска варианта",
            color=Theme.TEXT_SECONDARY,
            size=Theme.SIZE_NORMAL,
        )

        start_draft_btn = secondary_button(
            "Продолжить черновик", lambda _e: start_test(restore=True)
        )
        start_draft_btn.disabled = True

        def set_draft_button_enabled(enabled: bool) -> None:
            start_draft_btn.disabled = not enabled

        def _selected_candidates() -> list[Student]:
            return (
                grouped.get(class_dd.value or "", {})
                .get(surname_dd.value or "", {})
                .get(name_dd.value or "", [])
            )

        def update_surnames(_e: ft.ControlEvent | None = None) -> None:
            names_by_surname = grouped.get(class_dd.value or "", {})
            surnames = sorted(names_by_surname.keys())
            surname_dd.options = (
                styled_options(surnames) if surnames else [empty_option()]
            )
            surname_dd.value = surnames[0] if len(surnames) == 1 else None
            name_dd.value, patronymic_dd.value = None, None
            draft_banner.visible = False
            set_draft_button_enabled(False)
            if surname_dd.value:
                update_names(update_ui=False)
            page.update()

        def update_names(
            _e: ft.ControlEvent | None = None, update_ui: bool = True
        ) -> None:
            students_by_name = grouped.get(class_dd.value or "", {}).get(
                surname_dd.value or "", {}
            )
            names = sorted(students_by_name.keys())
            name_dd.options = styled_options(names) if names else [empty_option()]
            name_dd.value = names[0] if len(names) == 1 else None
            patronymic_dd.value = None
            draft_banner.visible = False
            set_draft_button_enabled(False)
            if name_dd.value:
                update_patronymics(update_ui=False)
            if update_ui:
                page.update()

        def update_patronymics(
            _e: ft.ControlEvent | None = None, update_ui: bool = True
        ) -> None:
            candidates = _selected_candidates()
            patronymics = sorted({candidate.och for candidate in candidates})
            patronymic_dd.options = (
                styled_options(patronymics) if patronymics else [empty_option()]
            )
            patronymic_dd.value = patronymics[0] if len(patronymics) == 1 else None
            draft_banner.visible = False
            set_draft_button_enabled(False)
            if patronymic_dd.value:
                update_selected(update_ui=False)
            if update_ui:
                page.update()

        def update_selected(
            _e: ft.ControlEvent | None = None, update_ui: bool = True
        ) -> None:
            candidates = [
                c
                for c in _selected_candidates()
                if c.och == (patronymic_dd.value or "")
            ]
            v_state.selected_student = candidates[0] if len(candidates) == 1 else None

            if v_state.selected_student and v_state.selected_student.key in sessions:
                draft_banner.content = _info_banner(
                    "Найден черновик",
                    "Можно продолжить его или начать заново.",
                    Theme.WARNING_LIGHT,
                    Theme.WARNING,
                )
                draft_banner.visible = True
                set_draft_button_enabled(True)
            else:
                draft_banner.visible = False
                set_draft_button_enabled(False)

            if v_state.selected_student:
                selected_caption.value = f"Готов к тесту: {v_state.selected_student.klass} · {v_state.selected_student.fio}"
                selected_caption.color = Theme.SUCCESS
            else:
                selected_caption.value = "Выберите ученика для запуска варианта"
                selected_caption.color = Theme.TEXT_SECONDARY

            if update_ui:
                page.update()

        class_dd.on_select = update_surnames
        surname_dd.on_select = update_names
        name_dd.on_select = update_patronymics
        patronymic_dd.on_select = update_selected

        def start_test(*, restore: bool) -> None:
            if not v_state.selected_student:
                show_snackbar(
                    page, "Выберите ученика полностью.", bgcolor=Theme.WARNING
                )
                return
            try:
                test_date = date.fromisoformat(date_tf.value.strip())
            except ValueError:
                show_snackbar(
                    page,
                    "Дата должна быть в формате YYYY-MM-DD.",
                    bgcolor=Theme.WARNING,
                )
                return
            try:
                v_state.current_session = services.build_session(
                    state.filepath,
                    v_state.selected_student,
                    restore=restore,
                    test_date=test_date,
                )
            except Exception as exc:
                show_snackbar(
                    page, f"Ошибка сборки варианта: {exc}", bgcolor=Theme.DANGER
                )
                return

            if len(v_state.current_session.images) < 10:
                show_snackbar(page, "В банке не хватает файлов.", bgcolor=Theme.DANGER)
                return
            render_test()

        # Layout селектора
        content.content = _shell(
            page,
            title="Тестирование",
            subtitle="Подготовка к запуску варианта ОГЭ",
            body=ft.Container(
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
                            selected_caption,
                            ft.Divider(height=20, color=Theme.BORDER),
                            ft.Row([class_dd, date_tf], spacing=15),
                            ft.Row([surname_dd, name_dd, patronymic_dd], spacing=15),
                            draft_banner,
                            ft.Divider(height=20, color=Theme.BORDER),
                            ft.Row(
                                [
                                    success_button(
                                        "Начать новый тест",
                                        lambda _e: start_test(restore=False),
                                    ),
                                    start_draft_btn,
                                ],
                                spacing=15,
                            ),
                        ],
                        spacing=10,
                    ),
                ),
            ),
        )
        page.update()

    def render_test() -> None:
        """Отрисовка экрана тестирования в 'Режиме Фокуса'."""
        if v_state.current_session is None:
            render_selector()
            return

        v_state.reset_for_test(v_state.current_session)

        # --- Предотвращение случайного закрытия ---
        def _on_window_event(e: ft.WindowEvent) -> None:
            if (
                e.type != ft.WindowEventType.CLOSE
                or v_state.finished
                or v_state.close_dialog_ref
            ):
                return

            def _yes(_e):
                sys.exit(0)

            def _no(_e):
                close_dialog(page, dlg)
                v_state.close_dialog_ref.clear()

            dlg = ft.AlertDialog(
                modal=True,
                title=ft.Text("Прервать тест?"),
                content=ft.Text("Несохраненные ответы будут потеряны."),
                actions=[
                    ft.FilledButton(
                        "Выйти",
                        on_click=_yes,
                        style=ft.ButtonStyle(bgcolor=Theme.DANGER),
                    ),
                    ft.OutlinedButton("Остаться", on_click=_no),
                ],
            )
            v_state.close_dialog_ref.append(dlg)
            open_dialog(page, dlg)

        try:
            page.window.prevent_close = True
            page.window.on_event = _on_window_event
        except Exception:
            pass

        # --- UI Элементы ---
        timer_text = ft.Text("00:00", size=Theme.SIZE_XLARGE, weight=ft.FontWeight.BOLD)
        task_title = ft.Text("", size=Theme.SIZE_XLARGE, weight=ft.FontWeight.BOLD)
        image_holder = ft.Image(
            src=v_state.current_session.images[0],
            fit=ft.BoxFit.CONTAIN,
            expand=True,
        )

        # Поле ответа ОДНО на весь экран
        active_answer_field = styled_textfield(label="Ваш ответ", width=300)

        # Кнопки навигации заданий в сайдбаре
        task_buttons: list[ft.Container] = []

        def total_seconds() -> float:
            return (
                v_state.current_session.total_spent_before
                + time.perf_counter()
                - v_state.start_time
            )

        def tick() -> None:
            if v_state.finished:
                return
            secs = int(total_seconds())
            timer_text.value = f"{secs // 60:02d}:{secs % 60:02d}"
            timer_text.color = (
                Theme.DANGER
                if secs >= 3000
                else Theme.WARNING
                if secs >= 1800
                else Theme.TEXT_PRIMARY
            )
            timer_text.update()

        async def _timer_loop() -> None:
            while not v_state.finished:
                tick()
                await asyncio.sleep(1)

        def commit_active_time() -> None:
            now = time.perf_counter()
            v_state.elapsed_times[v_state.active_task] = v_state.elapsed_times.get(
                v_state.active_task, 0.0
            ) + max(0.0, now - v_state.task_started_at)
            v_state.task_started_at = now

        def switch_task(index: int) -> None:
            commit_active_time()
            v_state.active_task = index
            v_state.task_started_at = time.perf_counter()

            task_title.value = f"Задание № {index + 1}"
            image_holder.src = v_state.current_session.images[index]
            active_answer_field.value = v_state.answers[index]

            refresh_task_grid(update_ui=False)
            page.update()

        def refresh_task_grid(*, update_ui: bool = True) -> None:
            for idx, btn in enumerate(task_buttons):
                has_ans = bool(v_state.answers[idx].strip())
                btn.bgcolor = (
                    Theme.PRIMARY
                    if idx == v_state.active_task
                    else Theme.SUCCESS_LIGHT
                    if has_ans
                    else Theme.BG_PANEL
                )
                btn.border = ft.border.all(
                    2 if idx == v_state.active_task else 1,
                    Theme.PRIMARY if idx == v_state.active_task else Theme.BORDER,
                )
                if update_ui:
                    btn.update()

        def on_answer_change(e: ft.ControlEvent) -> None:
            v_state.answers[v_state.active_task] = e.control.value
            refresh_task_grid()  # Обновляем ТОЛЬКО сетку, без page.update() чтобы не лагало

        active_answer_field.on_change = on_answer_change

        def nav_prev(_e):
            if v_state.active_task > 0:
                switch_task(v_state.active_task - 1)

        def nav_next(_e):
            if v_state.active_task < 9:
                switch_task(v_state.active_task + 1)

        # --- Сайдбар с заданиями ---
        for idx in range(10):
            btn = ft.Container(
                content=ft.Text(
                    str(idx + 1),
                    weight=ft.FontWeight.BOLD,
                    text_align=ft.TextAlign.CENTER,
                ),
                width=45,
                height=45,
                alignment=ft.Alignment.CENTER,
                border_radius=12,
                ink=True,
                on_click=lambda _e, i=idx: switch_task(i),
            )
            task_buttons.append(btn)

        # --- Тулбар и Диалоги ---
        def save_later(_e) -> None:
            commit_active_time()
            services.save_for_later(
                state.filepath,
                v_state.current_session,
                v_state.answers,
                v_state.elapsed_times,
                time.perf_counter() - v_state.start_time,
            )
            show_snackbar(page, "Черновик сохранён.", bgcolor=Theme.SUCCESS)
            v_state.finished = True
            render_selector()

        def finish(_e) -> None:
            commit_active_time()
            v_state.finished = True
            try:
                res = services.finish_session(
                    state.filepath,
                    v_state.current_session,
                    v_state.answers,
                    v_state.elapsed_times,
                    total_seconds(),
                    v_state.theory_used_tasks,
                )
                _show_result(res)
            except Exception as exc:
                v_state.finished = False
                show_snackbar(page, f"Ошибка сохранения: {exc}", bgcolor=Theme.DANGER)

        def _show_result(result: FinishResult) -> None:
            dlg = ft.AlertDialog(
                modal=True,
                title=ft.Text(
                    f"Оценка: {result.grade}",
                    size=Theme.SIZE_XXLARGE,
                    color=Theme.SUCCESS if result.grade >= 4 else Theme.DANGER,
                ),
                content=ft.Text(
                    f"Правильно: {result.total_score} из 10\nВремя: {result.duration}",
                    size=Theme.SIZE_LARGE,
                ),
                actions=[
                    ft.FilledButton(
                        "В меню",
                        on_click=lambda e: (close_dialog(page, dlg), render_selector()),
                    )
                ],
            )
            open_dialog(page, dlg)

        # --- Сборка интерфейса тестирования ---
        sidebar = ft.Container(
            width=320,
            padding=ft.padding.all(20),
            bgcolor=Theme.BG_SUBTLE,
            border=ft.border.only(left=ft.BorderSide(1, Theme.BORDER)),
            content=ft.Column(
                [
                    # Инфо карточка
                    ft.Container(
                        padding=15,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            [
                                ft.CircleAvatar(
                                    content=ft.Text(
                                        v_state.current_session.student.fio[:1].upper()
                                    ),
                                    bgcolor=Theme.PRIMARY,
                                    color=Theme.TEXT_ON_PRIMARY,
                                ),
                                ft.Column(
                                    [
                                        ft.Text(
                                            v_state.current_session.student.fio,
                                            weight=ft.FontWeight.BOLD,
                                            max_lines=1,
                                        ),
                                        ft.Text(
                                            f"Вариант {v_state.current_session.variant}",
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
                    # Таймер
                    ft.Container(
                        padding=15,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            [ft.Icon(icons.TIMER, color=Theme.PRIMARY), timer_text],
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                    ),
                    # Навигация
                    ft.Text("Навигация по заданиям:", color=Theme.TEXT_SECONDARY),
                    ft.Container(
                        padding=15,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            task_buttons,
                            wrap=True,
                            spacing=8,
                            run_spacing=8,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                    ),
                    ft.Container(expand=True),
                    # Кнопки действий
                    secondary_button("Отложить на потом", save_later),
                    success_button("Завершить и сдать", finish),
                ],
                spacing=15,
            ),
        )

        main_area = ft.Container(
            padding=ft.padding.all(20),
            expand=True,
            content=ft.Column(
                [
                    # Верхняя панель (Тулбар)
                    ft.Row(
                        [
                            task_title,
                            ft.Container(expand=True),
                            _toolbar_button(
                                icons.DRAW,
                                "Черновик",
                                lambda e: open_dialog(page, _build_draft_dialog(page)),
                                Theme.WARNING,
                            ),
                        ],
                        alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Divider(height=20, color=Theme.BORDER),
                    # Картинка задания
                    ft.Container(
                        content=image_holder,
                        expand=True,
                        padding=10,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=12,
                        border=ft.border.all(1, Theme.BORDER),
                    ),
                    # Подвал ответа (Фокус режим)
                    ft.Container(
                        padding=20,
                        bgcolor=Theme.BG_PANEL,
                        border_radius=16,
                        border=ft.border.all(1, Theme.BORDER),
                        content=ft.Row(
                            [
                                ft.IconButton(
                                    icons.ARROW_BACK,
                                    on_click=nav_prev,
                                    tooltip="Предыдущее",
                                ),
                                active_answer_field,
                                ft.IconButton(
                                    icons.PLAY_ARROW,
                                    on_click=nav_next,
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

        content.content = ft.Row([main_area, sidebar], spacing=0, expand=True)
        switch_task(0)
        page.run_task(_timer_loop)

    render_selector()
    return ft.View(
        route="/testing", controls=[content], padding=0, bgcolor=Theme.BG_BASE
    )


def _shell(page: ft.Page, *, title: str, subtitle: str, body: ft.Control) -> ft.Control:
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
                                icons.ARROW_BACK, on_click=lambda e: page.go("/")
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
    icon: object, text: str, on_click: Callable, color: str
) -> ft.Control:
    return ft.FilledButton(
        content=ft.Row([ft.Icon(icon, size=18), ft.Text(text)], spacing=6),
        on_click=on_click,
        style=ft.ButtonStyle(bgcolor=color),
    )


def _build_draft_dialog(page: ft.Page) -> ft.AlertDialog:
    """Оптимизированный черновик: использует cv.Path вместо тысяч линий."""
    current_path: cv.Path | None = None
    shapes: list[cv.Shape] = []

    canvas = cv.Canvas(shapes=shapes, expand=True)

    paint = ft.Paint(
        color=Theme.DANGER,
        stroke_width=3,
        stroke_cap=ft.StrokeCap.ROUND,
        style=ft.PaintingStyle.STROKE,
    )

    def event_point(e: ft.DragStartEvent | ft.DragUpdateEvent) -> tuple[float, float]:
        return float(e.local_position.x), float(e.local_position.y)

    def pan_start(e: ft.DragStartEvent):
        nonlocal current_path
        x, y = event_point(e)
        current_path = cv.Path([cv.Path.MoveTo(x, y)], paint=paint)
        shapes.append(current_path)
        canvas.update()

    def pan_update(e: ft.DragUpdateEvent):
        if current_path:
            x, y = event_point(e)
            current_path.elements.append(cv.Path.LineTo(x, y))
            canvas.update()

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("Черновик"),
        content=ft.Container(
            width=900,
            height=600,
            bgcolor=Theme.BG_PANEL,
            border_radius=12,
            border=ft.border.all(1, Theme.BORDER),
            content=ft.GestureDetector(
                on_pan_start=pan_start, on_pan_update=pan_update, content=canvas
            ),
        ),
        actions=[
            ft.TextButton(
                "Очистить", on_click=lambda e: (shapes.clear(), canvas.update())
            ),
            ft.FilledButton("Закрыть", on_click=lambda e: close_dialog(page, dlg)),
        ],
    )
    return dlg
