from __future__ import annotations

import os

import flet as ft

from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar

try:
    from app.core.log_repo import count_mistakes_per_task, delete_mistakes_by_path, delete_all_mistakes
except Exception:
    count_mistakes_per_task = None
    delete_mistakes_by_path = None
    delete_all_mistakes = None

try:
    from app.core.tasks_repository import upsert_task, get_answer_map
except Exception:
    upsert_task = None
    get_answer_map = None

try:
    from app.core import test_history_repo
except Exception:
    test_history_repo = None

try:
    from app.core.utils import Utils
except Exception:
    Utils = None

ROW_HEIGHT = 44


def _safe_update(control: ft.Control) -> None:
    try:
        control.page
    except Exception:
        return
    try:
        control.update()
    except Exception as exc:
        print(f"[fapp.admin.task_errors] update skipped: {exc}")


def _extract_task_num(task_path: str) -> str:
    parts = task_path.strip("/").split("/")
    return parts[0] if parts else "?"


def _task_image_abspath(task_path: str) -> str:
    return os.path.join(state.filepath, task_path.lstrip("/"))


def _open_drawing_dialog(page: ft.Page, image_path: str) -> None:
    try:
        from fapp.views.testing_view import _DraftDialog
    except Exception as exc:
        show_snackbar(page, f"Рисовалка недоступна: {exc}", bgcolor=Theme.DANGER)
        return
    if not os.path.isfile(image_path):
        show_snackbar(page, f"Файл не найден: {image_path}", bgcolor=Theme.DANGER)
        return
    try:
        dlg = _DraftDialog(page, image_src=image_path).build()
    except Exception as exc:
        show_snackbar(page, f"Не удалось открыть рисовалку: {exc}", bgcolor=Theme.DANGER)
        return
    open_dialog(page, dlg)


def _cascade_recalc(task_path: str, new_answer: str) -> dict:
    """Находит учеников с тем же файлом задания и подсчитывает изменения.

    Возвращает {affected_update: [...], affected_no_update: [...]}.
    """
    result: dict = {"affected_update": [], "affected_no_update": []}
    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path) or test_history_repo is None:
        return result

    base_name = os.path.basename(task_path)
    calculate_grade = getattr(Utils, "calculate_grade", None) if Utils else None
    if calculate_grade is None:
        def calculate_grade(total): return 2

    for line in test_history_repo.iter_legacy_lines(db_path):
        parts = line.strip().split("|")
        if len(parts) < 50 or parts[0].startswith("#"):
            continue

        found_idx = -1
        for i in range(7, 17):
            if i < len(parts) and os.path.basename(parts[i].strip()) == base_name:
                found_idx = i - 7
                break
        if found_idx == -1:
            continue

        student_answer = parts[17 + found_idx].strip() if 17 + found_idx < len(parts) else ""
        current_ball = parts[27 + found_idx] if 27 + found_idx < len(parts) else "0"
        current_total = int(parts[37]) if 37 < len(parts) and parts[37].lstrip("-").isdigit() else 0
        current_grade = parts[48] if 48 < len(parts) else "2"

        entry = {
            "date": parts[2] if len(parts) > 2 else "",
            "klass": parts[3] if len(parts) > 3 else "",
            "fio": f"{parts[4]} {parts[5]} {parts[6]}".strip() if len(parts) > 6 else "",
            "variant": parts[0] if len(parts) > 0 else "",
            "task_num": found_idx + 1,
            "student_answer": student_answer,
            "old_ball": current_ball,
            "old_total": str(current_total),
            "old_grade": current_grade,
            "line": line,
        }

        if student_answer.lower() == new_answer.lower() and current_ball == "0":
            new_total = current_total + 1
            entry.update({
                "new_ball": "1",
                "new_total": str(new_total),
                "new_grade": str(calculate_grade(new_total) if not isinstance(calculate_grade(0), int) or True else max(2, min(5, new_total // 2 + 1))),
                "will_update": True,
            })
            result["affected_update"].append(entry)
        else:
            entry["will_update"] = False
            result["affected_no_update"].append(entry)

    if hasattr(Utils, 'calculate_grade') and Utils is not None:
        cg = Utils.calculate_grade
        for entry in result["affected_update"]:
            entry["new_grade"] = str(cg(int(entry["new_total"])))

    return result


def _apply_cascade(affected_update: list[dict], task_path: str, new_answer: str) -> bool:
    """Применяет каскадные изменения к test_history."""
    db_path = os.path.join(state.filepath, "database.db")
    if not affected_update or not os.path.exists(db_path):
        return True
    try:
        lines = test_history_repo.read_legacy_lines(db_path)
        new_lines = []
        for line in lines:
            modified = False
            for item in affected_update:
                if line.strip() == item["line"].strip():
                    parts = line.strip().split("|")
                    base_name = os.path.basename(task_path)
                    for i in range(7, 17):
                        if i < len(parts) and os.path.basename(parts[i].strip()) == base_name:
                            ball_idx = 27 + (i - 7)
                            total_idx = 37
                            grade_idx = 48
                            if ball_idx < len(parts):
                                parts[ball_idx] = "1"
                            if total_idx < len(parts):
                                parts[total_idx] = str(int(parts[total_idx]) + 1) if parts[total_idx].lstrip("-").isdigit() else "1"
                            if grade_idx < len(parts) and total_idx < len(parts):
                                new_total = int(parts[total_idx]) if parts[total_idx].lstrip("-").isdigit() else 0
                                cg = getattr(Utils, "calculate_grade", None) if Utils else None
                                parts[grade_idx] = str(cg(new_total) if cg else (2 if new_total < 4 else 3 if new_total < 6 else 4 if new_total < 9 else 5))
                            new_lines.append("|".join(parts))
                            modified = True
                            break
            if not modified:
                new_lines.append(line)
        test_history_repo.replace_all_from_legacy_lines(db_path, new_lines)
        return True
    except Exception:
        return False


def _build_cascade_entry_card(entry: dict) -> ft.Container:
    will = entry.get("will_update", False)
    bg = Theme.SUCCESS_LIGHT if will else Theme.BG_PANEL
    return ft.Container(
        content=ft.Row(
            [
                ft.Text(f"{entry['fio']} ({entry['klass']})", size=Theme.SIZE_SMALL, color=Theme.TEXT_PRIMARY, expand=True, weight=ft.FontWeight.W_500),
                ft.Text(f"Зад.{entry['task_num']}: {entry['student_answer']}→{entry.get('new_ball', '—')}" if will else f"Зад.{entry['task_num']}: {entry['student_answer']} (без изменений)",
                        size=Theme.SIZE_SMALL, color=Theme.SUCCESS if will else Theme.TEXT_MUTED),
            ],
            spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=12, vertical=4),
        bgcolor=bg,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
    )


def build_task_errors(page: ft.Page) -> ft.Control:
    if not state.filepath:
        return ft.Container(
            content=ft.Column(
                [
                    ft.Icon(icons.WARNING_AMBER, size=48, color=Theme.TEXT_MUTED),
                    ft.Text("Ошибки", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                    ft.Text("Сначала выберите рабочий каталог.", size=Theme.SIZE_NORMAL, color=Theme.TEXT_MUTED),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, expand=True,
            ),
            expand=True, bgcolor=Theme.BG_PANEL,
        )

    if count_mistakes_per_task is None or upsert_task is None:
        return ft.Container(
            content=ft.Column(
                [
                    ft.Icon(icons.WARNING_AMBER, size=48, color=Theme.DANGER),
                    ft.Text("Зависимости не загружены", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                    ft.Text("Не удалось импортировать log_repo / tasks_repository.", size=Theme.SIZE_NORMAL, color=Theme.TEXT_MUTED),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, expand=True,
            ),
            expand=True, bgcolor=Theme.BG_PANEL,
        )

    title = ft.Text("Ошибки", size=28, weight=ft.FontWeight.W_700, color=Theme.TEXT_PRIMARY)
    counter = ft.Text("", size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY)
    mistakes_raw = []
    answers = {}

    list_view = ft.ListView(controls=[], expand=True, spacing=0, padding=0, item_extent=ROW_HEIGHT)
    empty_state = ft.Container(
        content=ft.Column(
            [
                ft.Icon(icons.CHECK_CIRCLE, size=48, color=Theme.SUCCESS),
                ft.Text("Ошибок нет", size=Theme.SIZE_LARGE, weight=ft.FontWeight.W_600, color=Theme.TEXT_SECONDARY),
                ft.Text("Все задания решены без ошибок.", size=Theme.SIZE_NORMAL, color=Theme.TEXT_MUTED, text_align=ft.TextAlign.CENTER),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8, tight=True,
        ),
        alignment=ft.Alignment.CENTER, expand=True, visible=False, padding=ft.padding.all(40),
    )

    def _cell(text: str, width: int, *, color: str = Theme.TEXT_PRIMARY, weight: ft.FontWeight | None = None) -> ft.Container:
        return ft.Container(
            content=ft.Text(text, size=Theme.SIZE_NORMAL, color=color, weight=weight,
                          no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
            width=width, padding=ft.padding.symmetric(horizontal=10, vertical=6),
            alignment=ft.Alignment.CENTER_LEFT,
        )

    def _header(label: str, width: int) -> ft.Container:
        return ft.Container(
            content=ft.Text(label.upper(), size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY,
                          weight=ft.FontWeight.BOLD, no_wrap=True),
            width=width, padding=ft.padding.symmetric(horizontal=10, vertical=8),
            alignment=ft.Alignment.CENTER_LEFT,
        )

    header_row = ft.Container(
        content=ft.Row(
            [_header("№", 40), _header("Имя файла", 340), _header("Верный ответ", 180), _header("Ошибок", 100)],
            spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    search_query = ""

    search_field = ft.TextField(
        prefix_icon=icons.SEARCH,
        hint_text="Поиск по имени файла…",
        hint_style=ft.TextStyle(color=Theme.TEXT_MUTED, size=Theme.SIZE_NORMAL),
        text_size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        bgcolor=Theme.BG_SUBTLE,
        fill_color=Theme.BG_SUBTLE,
        filled=True,
        border_color="transparent",
        focused_border_color=Theme.PRIMARY,
        border_width=1,
        focused_border_width=2,
        border_radius=10,
        content_padding=ft.padding.symmetric(horizontal=12, vertical=10),
        expand=True,
    )

    def _load_data() -> None:
        nonlocal mistakes_raw, answers
        try:
            mistakes_raw = count_mistakes_per_task(state.filepath)
        except Exception as exc:
            show_snackbar(page, f"Не удалось загрузить ошибки: {exc}", bgcolor=Theme.DANGER)
            return
        try:
            answers = get_answer_map(state.filepath)
        except Exception as exc:
            show_snackbar(page, f"Не удалось загрузить ответы: {exc}", bgcolor=Theme.DANGER)
            answers = {}

    def _refresh() -> None:
        _load_data()
        _render_rows(update=True)

    def _render_rows(*, update: bool) -> None:
        q = search_query.strip().lower()
        mistakes = [(tp, c) for tp, c in mistakes_raw if not q or q in os.path.basename(tp).lower()] if q else list(mistakes_raw)
        rows: list[ft.Control] = []
        for task_path, count in mistakes:
            task_num = _extract_task_num(task_path)
            filename = os.path.basename(task_path)
            norm_path = task_path.lstrip("/")
            correct_answer = answers.get(norm_path) or answers.get(filename, "—")
            row = ft.Container(
                content=ft.Row(
                    [_cell(task_num, 40, color=Theme.TEXT_TERTIARY),
                     _cell(filename, 340, weight=ft.FontWeight.W_500),
                     _cell(correct_answer, 180, color=Theme.PRIMARY, weight=ft.FontWeight.W_500),
                     _cell(str(count), 100, color=Theme.DANGER, weight=ft.FontWeight.BOLD)],
                    spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                height=ROW_HEIGHT, bgcolor=Theme.BG_PANEL,
                border=ft.border.only(bottom=ft.BorderSide(1, Theme.DIVIDER)),
                on_click=lambda _e, tp=task_path, ca=correct_answer: _show_detail(tp, ca),
                ink=True,
            )
            row.on_hover = lambda e, c=row: _hover_row(e, c)
            rows.append(row)
        list_view.controls = rows
        total = len(mistakes)
        counter.value = f"Заданий с ошибками: {total}"
        empty_state.visible = total == 0
        list_view.visible = total > 0
        if update:
            _safe_update(counter)
            _safe_update(list_view)
            _safe_update(empty_state)

    def _hover_row(e: ft.ControlEvent, c: ft.Container) -> None:
        hovering = isinstance(e.data, str) and e.data.strip().lower() == "true" if isinstance(e.data, str) else bool(e.data)
        c.bgcolor = Theme.BG_HOVER if hovering else Theme.BG_PANEL
        _safe_update(c)

    def _on_search(e: ft.ControlEvent) -> None:
        nonlocal search_query
        search_query = e.control.value or ""
        _render_rows(update=True)

    search_field.on_change = _on_search

    def _on_remove_all(_e: ft.ControlEvent) -> None:
        confirm = ft.AlertDialog(
            modal=True, shape=ft.RoundedRectangleBorder(radius=14), bgcolor=Theme.BG_PANEL,
            title=ft.Row(
                [ft.Icon(icons.WARNING_AMBER, size=22, color=Theme.DANGER),
                 ft.Text("Удалить все ошибки?", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)],
                spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                content=ft.Text("Все записи об ошибках будут удалены из отчёта. Действие нельзя отменить.",
                                size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY),
                width=420,
            ),
            actions=[
                ft.TextButton(content=ft.Text("Отмена", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY),
                              on_click=lambda _ev: close_dialog(page, confirm)),
                ft.FilledButton(content=ft.Text("Удалить всё", color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                                style=ft.ButtonStyle(bgcolor=Theme.DANGER, overlay_color=Theme.DANGER_HOVER, shape=ft.RoundedRectangleBorder(radius=8)),
                                on_click=lambda _ev: _do_remove_all()),
            ],
        )
        confirm.on_dismiss = lambda _ev: close_dialog(page, confirm)
        open_dialog(page, confirm)

    def _do_remove_all() -> None:
        try:
            delete_all_mistakes(state.filepath)
        except Exception as exc:
            show_snackbar(page, f"Не удалось очистить: {exc}", bgcolor=Theme.DANGER)
            return
        _render_list()
        show_snackbar(page, "Все ошибки удалены", bgcolor=Theme.SUCCESS)

    remove_all_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(icons.DELETE_OUTLINE, size=18, color=Theme.DANGER),
                        ft.Text("Убрать все ошибки", color=Theme.DANGER, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL)], spacing=6, tight=True),
        style=ft.ButtonStyle(side=ft.BorderSide(1, Theme.DANGER), overlay_color=Theme.DANGER_LIGHT, shape=ft.RoundedRectangleBorder(radius=10)),
        on_click=_on_remove_all,
    )
    refresh_btn = ft.OutlinedButton(
        content=ft.Row([ft.Icon(icons.REFRESH, size=18), ft.Text("Обновить", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL)], spacing=6, tight=True),
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10), side=ft.BorderSide(1, Theme.BORDER_STRONG), color=Theme.TEXT_SECONDARY, overlay_color=Theme.BG_HOVER),
        on_click=lambda _e: _refresh(),
    )

    table_card = ft.Container(
        content=ft.Column([header_row, list_view, empty_state], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
        border_radius=14,
        clip_behavior=ft.ClipBehavior.HARD_EDGE,
        expand=True,
    )

    content_area = ft.Container(expand=True)

    def _render_list() -> None:
        content_area.content = ft.Container(
            content=table_card, padding=ft.padding.symmetric(horizontal=22), expand=True,
        )
        _safe_update(content_area)
        _refresh()

    def _show_detail(task_path: str, current_answer: str) -> None:
        norm_path = task_path.lstrip("/")
        img_path = _task_image_abspath(task_path)

        answer_field = ft.TextField(
            label="Ответ",
            value=current_answer if current_answer != "—" else "",
            width=400,
            text_size=Theme.SIZE_NORMAL, color=Theme.TEXT_PRIMARY,
            bgcolor=Theme.BG_PANEL, fill_color=Theme.BG_PANEL, filled=True,
            border_color=Theme.BORDER, focused_border_color=Theme.PRIMARY,
            border_width=1, focused_border_width=2, border_radius=10,
            label_style=ft.TextStyle(color=Theme.TEXT_TERTIARY, size=Theme.SIZE_SMALL),
        )

        preview_content: ft.Control
        if os.path.isfile(img_path):
            preview_content = ft.Image(src=img_path, fit=ft.BoxFit.CONTAIN, height=280)
        else:
            preview_content = ft.Column(
                [ft.Container(expand=True),
                 ft.Text("Файл не найден", color=Theme.DANGER, size=Theme.SIZE_NORMAL, text_align=ft.TextAlign.CENTER),
                 ft.Container(expand=True)],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER, expand=True,
            )

        def _do_save_answer(do_cascade: bool = False) -> None:
            new_answer = (answer_field.value or "").strip()
            if not new_answer:
                show_snackbar(page, "Введите ответ.", bgcolor=Theme.WARNING)
                return
            from app.core.tasks_repository import list_tasks as _lt
            try:
                tasks = _lt(state.filepath)
            except Exception as exc:
                show_snackbar(page, f"Не удалось загрузить задания: {exc}", bgcolor=Theme.DANGER)
                return
            existing = next(
                (t for t in tasks if t["image_path"] == norm_path or os.path.basename(t["image_path"]) == os.path.basename(norm_path)),
                None,
            )
            if existing:
                try:
                    upsert_task(state.filepath, existing["image_path"], new_answer, existing["level"], existing["reference_level"])
                except Exception as exc:
                    show_snackbar(page, f"Не удалось сохранить: {exc}", bgcolor=Theme.DANGER)
                    return
            else:
                try:
                    upsert_task(state.filepath, norm_path, new_answer, 0)
                except Exception as exc:
                    show_snackbar(page, f"Не удалось сохранить: {exc}", bgcolor=Theme.DANGER)
                    return

            from fapp.views.testing.services import invalidate_task_cache
            invalidate_task_cache(state.filepath)

            if do_cascade and test_history_repo is not None:
                preview = _cascade_recalc(task_path, new_answer)
                updates = preview.get("affected_update", [])
                no_updates = preview.get("affected_no_update", [])
                _show_cascade_preview(new_answer, updates, no_updates)
                return
            else:
                show_snackbar(page, "Ответ сохранён", bgcolor=Theme.SUCCESS)
            _render_list()

        def _save_answer_cascade(_e=None) -> None:
            _do_save_answer(do_cascade=True)

        def _save_answer_only(_e=None) -> None:
            _do_save_answer(do_cascade=False)

        def _remove_single(_e=None) -> None:
            try:
                delete_mistakes_by_path(state.filepath, task_path)
            except Exception as exc:
                show_snackbar(page, f"Не удалось удалить: {exc}", bgcolor=Theme.DANGER)
                return
            _render_list()
            show_snackbar(page, "Запись удалена из отчёта", bgcolor=Theme.SUCCESS)

        def _show_cascade_preview(new_answer, updates, no_updates):
            update_count = len(updates)
            no_update_count = len(no_updates)
            controls: list[ft.Control] = []
            if not updates and not no_updates:
                controls.append(ft.Text("Нет учеников с этим заданием в test_history.",
                                        size=Theme.SIZE_NORMAL, color=Theme.TEXT_MUTED,
                                        text_align=ft.TextAlign.CENTER))
            else:
                if updates:
                    controls.append(ft.Text(f"Будут обновлены: {update_count} учеников", size=Theme.SIZE_NORMAL, weight=ft.FontWeight.BOLD, color=Theme.SUCCESS))
                    for entry in updates:
                        controls.append(_build_cascade_entry_card(entry))
                if no_updates:
                    controls.append(ft.Container(height=8))
                    controls.append(ft.Text(f"Без изменений: {no_update_count} учеников", size=Theme.SIZE_NORMAL, weight=ft.FontWeight.BOLD, color=Theme.TEXT_MUTED))
                    for entry in no_updates:
                        controls.append(_build_cascade_entry_card(entry))

            apply_label = "Всё равно выполнить" if not updates else "Применить"
            preview_dlg = ft.AlertDialog(
                modal=True, shape=ft.RoundedRectangleBorder(radius=14), bgcolor=Theme.BG_PANEL,
                title=ft.Row(
                    [ft.Icon(icons.INSIGHTS, size=22, color=Theme.PRIMARY),
                     ft.Text("Каскадный пересчёт", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY)],
                    spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                content=ft.Container(
                    content=ft.Column(controls, spacing=4, tight=True, scroll=ft.ScrollMode.AUTO),
                    width=520, height=360, padding=ft.padding.only(top=4),
                ),
                actions=[
                    ft.OutlinedButton(
                        content=ft.Text("Отмена", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY),
                        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8), side=ft.BorderSide(1, Theme.BORDER_STRONG)),
                        on_click=lambda _e: close_dialog(page, preview_dlg),
                    ),
                    ft.FilledButton(
                        content=ft.Text(apply_label, color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                        style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, shape=ft.RoundedRectangleBorder(radius=8)),
                        on_click=lambda _e: _do_apply_cascade(),
                    ),
                ],
            )
            preview_dlg.on_dismiss = lambda _e: close_dialog(page, preview_dlg)
            open_dialog(page, preview_dlg)

            def _do_apply_cascade():
                ok = _apply_cascade(updates, task_path, new_answer) if updates else True
                preview_dlg.open = False
                try:
                    page.update()
                except Exception:
                    pass
                _render_list()
                if ok:
                    msg = f"Каскад применён: {update_count} учеников обновлено." if updates else "Каскад выполнен (нет записей для обновления)."
                    show_snackbar(page, msg, bgcolor=Theme.SUCCESS)
                else:
                    show_snackbar(page, "Ошибка при применении каскада.", bgcolor=Theme.DANGER)

        detail_view = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Row(
                            [ft.TextButton(
                                content=ft.Row([ft.Icon(icons.ARROW_BACK, size=18), ft.Text("Назад к списку", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL)],
                                              spacing=4, tight=True),
                                on_click=lambda _e: _render_list(),
                            )],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.padding.only(bottom=8),
                    ),
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Container(content=preview_content, bgcolor=Theme.BG_CARD, border_radius=8, height=300),
                                ft.Row(
                                    [ft.IconButton(icon=icons.DRAW, icon_size=18, tooltip="Открыть рисовалку",
                                                  icon_color=Theme.PRIMARY,
                                                  on_click=lambda _e: _open_drawing_dialog(page, img_path)),
                                     ft.Text("Рисовалка (красный / ПКМ стереть)", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY)],
                                    spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                ft.Row(
                                    [ft.Text("Путь:", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                                     ft.Text(norm_path, size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY, expand=True)],
                                    spacing=4,
                                ),
                                answer_field,
                                ft.Container(height=8),
                                ft.Row(
                                    [
                                        ft.OutlinedButton(
                                            content=ft.Text("Убрать из отчёта", color=Theme.WARNING, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                                            style=ft.ButtonStyle(side=ft.BorderSide(1, Theme.WARNING), overlay_color=Theme.WARNING_LIGHT, shape=ft.RoundedRectangleBorder(radius=8)),
                                            on_click=lambda _e: _remove_single(),
                                        ),
                                        ft.OutlinedButton(
                                            content=ft.Text("Сохранить ответ", color=Theme.PRIMARY, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                                            style=ft.ButtonStyle(side=ft.BorderSide(1, Theme.PRIMARY), overlay_color=Theme.PRIMARY_LIGHT, shape=ft.RoundedRectangleBorder(radius=8)),
                                            on_click=lambda _e: _save_answer_only(),
                                        ),
                                        ft.FilledButton(
                                            content=ft.Text("Каскадный пересчёт", color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
                                            style=ft.ButtonStyle(bgcolor=Theme.PRIMARY, shape=ft.RoundedRectangleBorder(radius=8)),
                                            on_click=lambda _e: _save_answer_cascade(),
                                        ),
                                    ],
                                    spacing=8, wrap=True,
                                ),
                            ],
                            spacing=8, tight=True, scroll=ft.ScrollMode.AUTO,
                        ),
                        bgcolor=Theme.BG_PANEL,
                        border=ft.border.all(1, ft.Colors.with_opacity(0.75, Theme.BORDER)),
                        border_radius=14,
                        padding=ft.padding.all(18),
                    ),
                ],
                spacing=0, tight=True, scroll=ft.ScrollMode.AUTO,
            ),
            padding=ft.padding.symmetric(horizontal=22),
            expand=True,
        )
        content_area.content = detail_view
        _safe_update(content_area)

    body = ft.Column(
        [
            ft.Container(
                content=ft.Row(
                    [ft.Column([title, counter], tight=True, expand=True), remove_all_btn, refresh_btn],
                    spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.padding.only(left=24, right=24, top=24, bottom=18),
            ),
            ft.Container(content=search_field, padding=ft.padding.only(left=22, right=22, bottom=14)),
            content_area,
            ft.Container(height=22),
        ],
        spacing=0, expand=True,
    )

    _load_data()
    _render_rows(update=False)
    content_area.content = ft.Container(
        content=table_card, padding=ft.padding.symmetric(horizontal=22), expand=True,
    )
    return ft.Container(content=body, expand=True, bgcolor=Theme.BG_BASE)
