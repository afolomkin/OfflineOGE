from __future__ import annotations

import os
from datetime import date, datetime, timedelta

import flet as ft

from app.core import test_history_repo
from app.core.tasks_repository import list_tasks, update_task_level
from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar

_DATE_FORMAT = "%Y-%m-%d"


def _process_statistics(start_date_str: str, end_date_str: str) -> str | None:
    start_date = datetime.strptime(start_date_str, _DATE_FORMAT)
    end_date = datetime.strptime(end_date_str, _DATE_FORMAT)
    db_path = os.path.join(state.filepath, "database.db")
    tasks_results: dict[str, list[int]] = {}
    for line in test_history_repo.iter_legacy_lines(db_path):
        parts = line.strip().split("|")
        if len(parts) < 38:
            continue
        try:
            test_date = datetime.strptime(parts[2], _DATE_FORMAT)
        except ValueError:
            continue
        if not (start_date <= test_date <= end_date):
            continue
        for i in range(7, 17):
            task = parts[i]
            if not task:
                continue
            try:
                response = int(float(parts[i + 20]))
            except (ValueError, TypeError, IndexError):
                response = 0
            if response in (0, 1):
                tasks_results.setdefault(task, [0, 0])[response] += 1
    if not tasks_results:
        return None
    return ";".join(
        f"{task}: 0 - {results[0]}, 1 - {results[1]}"
        for task, results in tasks_results.items()
    )


def _section_header(text: str) -> ft.Control:
    return ft.Text(
        text,
        size=Theme.SIZE_XLARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )


def _section_subtitle(text: str) -> ft.Control:
    return ft.Text(text, size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY)


def _stat_row(label: str, value: str, color: str) -> ft.Control:
    return ft.Container(
        content=ft.Row(
            [
                ft.Text(label, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY, expand=True),
                ft.Text(value, size=Theme.SIZE_NORMAL, weight=ft.FontWeight.BOLD, color=color),
            ],
            spacing=8,
        ),
        padding=ft.padding.symmetric(vertical=6, horizontal=12),
        bgcolor=ft.Colors.with_opacity(0.04, Theme.TEXT_PRIMARY),
        border_radius=8,
    )


def build_level_recalc_panel(page: ft.Page) -> ft.Control:
    start_field = ft.TextField(
        value=(date.today() - timedelta(days=30)).strftime(_DATE_FORMAT),
        label="Начальная дата",
        hint_text="ГГГГ-ММ-ДД",
        width=240,
        text_size=Theme.SIZE_NORMAL,
    )
    end_field = ft.TextField(
        value=date.today().strftime(_DATE_FORMAT),
        label="Конечная дата",
        hint_text="ГГГГ-ММ-ДД",
        width=240,
        text_size=Theme.SIZE_NORMAL,
    )

    result_container = ft.Column(spacing=8, visible=False)
    progress_bar = ft.ProgressBar(width=400, visible=False)

    calc_btn = ft.FilledButton(
        content=ft.Row(
            [
                ft.Icon(icons.AUTO_FIX_NORMAL, size=18),
                ft.Text("Пересчитать сложность", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=8),
        ),
    )

    def _recalculate(_e: ft.ControlEvent) -> None:
        start_str = start_field.value.strip()
        end_str = end_field.value.strip()

        try:
            datetime.strptime(start_str, _DATE_FORMAT)
            datetime.strptime(end_str, _DATE_FORMAT)
        except ValueError:
            show_snackbar(page, "Даты должны быть в формате ГГГГ-ММ-ДД", bgcolor=Theme.DANGER)
            return

        calc_btn.disabled = True
        progress_bar.visible = True
        result_container.visible = False
        try:
            calc_btn.update()
        except Exception:
            pass
        try:
            progress_bar.update()
        except Exception:
            pass

        try:
            statistic_results = _process_statistics(start_str, end_str)
        except Exception as exc:
            show_snackbar(page, f"Ошибка получения статистики: {exc}", bgcolor=Theme.DANGER)
            calc_btn.disabled = False
            progress_bar.visible = False
            try:
                calc_btn.update()
            except Exception:
                pass
            try:
                progress_bar.update()
            except Exception:
                pass
            return

        if not statistic_results:
            show_snackbar(page, "Нет данных за выбранный период", bgcolor=Theme.WARNING)
            calc_btn.disabled = False
            progress_bar.visible = False
            try:
                calc_btn.update()
            except Exception:
                pass
            try:
                progress_bar.update()
            except Exception:
                pass
            return

        filtered_parts = [p for p in statistic_results.split(";") if "0 - 0" not in p]

        list_bad = []
        list_good = []
        list_other = []

        for result in filtered_parts:
            try:
                parts = result.split(": ")
                if len(parts) < 2:
                    continue
                image_name = parts[0]
                counts = parts[1].split(", ")
                count_0 = int(counts[0].split(" - ")[1])
                count_1 = int(counts[1].split(" - ")[1])
                total = count_0 + count_1

                if total > 0:
                    if count_0 > 0 and (count_0 / total) > 0.85:
                        list_bad.append(image_name)
                    elif count_1 > 0 and (count_1 / total) > 0.85:
                        list_good.append(image_name)
                    else:
                        list_other.append(image_name)
            except Exception:
                continue

        try:
            tasks = list_tasks(state.filepath)
            if not tasks:
                show_snackbar(page, "Не удалось прочитать задания из database.db", bgcolor=Theme.DANGER)
                calc_btn.disabled = False
                progress_bar.visible = False
                try:
                    calc_btn.update()
                except Exception:
                    pass
                try:
                    progress_bar.update()
                except Exception:
                    pass
                return

            for task in tasks:
                task_name = os.path.basename(task["image_path"])
                level = int(task["level"])

                if task_name in list_bad and level > 0:
                    level -= 1
                elif task_name in list_good and level < 2:
                    level += 1

                update_task_level(state.filepath, task["image_path"], level)

            from fapp.views.testing.services import invalidate_task_cache
            invalidate_task_cache(state.filepath)

            lowered = len(list_bad)
            raised = len(list_good)
            unchanged = len(list_other)

            lowered_color = Theme.DANGER if lowered > 0 else Theme.TEXT_SECONDARY
            raised_color = Theme.SUCCESS if raised > 0 else Theme.TEXT_SECONDARY

            result_container.controls = [
                ft.Text(
                    "Результаты пересчёта:",
                    size=Theme.SIZE_LARGE,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                ),
                _stat_row("Понижено (уровень -1)", str(lowered), lowered_color),
                _stat_row("Повышено (уровень +1)", str(raised), raised_color),
                _stat_row("Не изменилось", str(unchanged), Theme.TEXT_SECONDARY),
            ]
            result_container.visible = True

            show_snackbar(
                page,
                f"Готово: {lowered} понижено, {raised} повышено, {unchanged} без изменений",
                bgcolor=Theme.SUCCESS,
            )

        except Exception as exc:
            show_snackbar(page, f"Ошибка при обновлении: {exc}", bgcolor=Theme.DANGER)

        calc_btn.disabled = False
        progress_bar.visible = False
        try:
            calc_btn.update()
        except Exception:
            pass
        try:
            progress_bar.update()
        except Exception:
            pass
        try:
            result_container.update()
        except Exception:
            pass

    calc_btn.on_click = _recalculate

    date_row = ft.Row(
        [start_field, end_field],
        spacing=16,
        vertical_alignment=ft.CrossAxisAlignment.END,
    )

    return ft.Container(
        content=ft.Column(
            [
                _section_header("Пересчёт уровня заданий"),
                _section_subtitle(
                    "Анализ статистики решений за период и автоматическая корректировка "
                    "уровня сложности заданий."
                ),
                ft.Container(height=16),
                date_row,
                ft.Container(height=8),
                progress_bar,
                ft.Container(height=8),
                calc_btn,
                ft.Container(height=16),
                result_container,
            ],
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=ft.padding.all(24),
        bgcolor=Theme.BG_PANEL,
        border_radius=12,
        expand=True,
    )
