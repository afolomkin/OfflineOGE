"""Панель «Настройка» админ-окна (зеркало ``_open_settings`` из tk-версии).

Раскладывается во вкладки (``ft.Tabs``):

1. Название организации — текстовое поле, читается/пишется в
   ``settings.organization_name`` (см. ``app.core.settings_repo``).
2. Настройка пути к данным — ``ft.TextField`` + кнопка «Обзор…», но
   фактическая смена ``state.filepath`` требует перезапуска
   приложения, поэтому сохраняется в БД ``settings.data_path``.
3. Интервал вывода данных — два ``ft.DatePicker`` (start/end). Хранится
   в ``settings.graph_*`` через ``settings_repo.set_date_range``.
4. Настройка вывода теории — ``ft.Slider`` от -1 до 2 (синхронный
   аналог tk Scale), значение пишется в ``settings.theory_perm_level``.
5. Контроль интернета — ``ft.RadioGroup`` 0/1, в
   ``settings.internet_control``.

Кнопка «Сохранить» внизу окна валидирует данные и пишет всё одной
транзакцией; ошибки показываются как ``show_snackbar(...,
bgcolor=Theme.DANGER)``.
"""
from __future__ import annotations

import os
from datetime import date, datetime

import flet as ft

from app.core import settings_repo
from fapp import icons
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import show_snackbar


_DEFAULT_DATE_START = "2023-09-01"
_DEFAULT_DATE_END = "2026-12-31"
_DATE_FORMAT = "%Y-%m-%d"


def _ensure_settings_table() -> None:
    """Создаёт таблицу ``settings`` в БД (best-effort)."""
    try:
        db = os.path.join(state.filepath, "database.db")
        settings_repo.ensure_settings_table(db)
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin] ensure_settings_table: {exc}")


def _load_int(key: str, default: int) -> int:
    try:
        return settings_repo.get_int_setting(state.filepath, key, default)
    except Exception:
        return default


def _load_str(key: str, default: str = "") -> str:
    try:
        return settings_repo.get_setting(state.filepath, key, default) or default
    except Exception:
        return default


def _load_date_interval() -> tuple[date, date]:
    try:
        s, e = settings_repo.get_date_range(
            state.filepath,
            default_start=_DEFAULT_DATE_START,
            default_end=_DEFAULT_DATE_END,
        )
        return (
            datetime.strptime(s, _DATE_FORMAT).date(),
            datetime.strptime(e, _DATE_FORMAT).date(),
        )
    except Exception:
        return (
            datetime.strptime(_DEFAULT_DATE_START, _DATE_FORMAT).date(),
            datetime.strptime(_DEFAULT_DATE_END, _DATE_FORMAT).date(),
        )


def _level_description(level: int) -> str:
    table = {
        -1: "Теория отключена для всех студентов",
        0: "Доступ только для уровня 0 (средний балл ≤ 4.0)",
        1: "Доступ для уровней 0–1 (средний балл ≤ 4.5)",
        2: "Доступ для всех уровней (все студенты)",
    }
    return table.get(int(level), "Неизвестный уровень")


def _section_header(text: str) -> ft.Control:
    return ft.Text(
        text,
        size=Theme.SIZE_XLARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.TEXT_PRIMARY,
    )


def _section_subtitle(text: str) -> ft.Control:
    return ft.Text(text, size=Theme.SIZE_NORMAL, color=Theme.TEXT_TERTIARY)


def _tab_container(controls: list[ft.Control]) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            controls,
            spacing=12,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        ),
        padding=ft.padding.all(24),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


def build_settings_panel(page: ft.Page) -> ft.Control:
    """Собирает панель «Настройка»."""
    _ensure_settings_table()

    # ------------------------------------------------------------ tab 1: организация
    org_field = ft.TextField(
        value=_load_str("organization_name", ""),
        label="Название организации",
        width=560,
        text_size=Theme.SIZE_NORMAL,
    )

    tab_org = _tab_container([
        _section_header("Название организации"),
        _section_subtitle("Введите название вашей организации:"),
        org_field,
    ])

    # ------------------------------------------------------------ tab 2: путь
    path_field = ft.TextField(
        value=_load_str("data_path", state.filepath or ""),
        label="Путь к рабочей директории",
        width=560,
        text_size=Theme.SIZE_NORMAL,
    )

    def _open_picker(_e: ft.ControlEvent) -> None:
        import threading
        def _pick() -> None:
            try:
                import tkinter as tk
                from tkinter import filedialog
                root = tk.Tk()
                root.withdraw()
                folder = filedialog.askdirectory(title="Выберите рабочую директорию")
                root.destroy()
                if folder:
                    path_field.value = folder
                    try:
                        path_field.update()
                    except Exception:
                        pass
            except Exception as exc:
                show_snackbar(page, f"Не удалось открыть выбор папки: {exc}", bgcolor=Theme.DANGER)
        threading.Thread(target=_pick, daemon=True).start()

    browse_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.MENU_BOOK, size=18),
                ft.Text("Обзор…", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            ],
            spacing=6,
            tight=True,
        ),
        on_click=_open_picker,
    )

    tab_path = _tab_container([
        _section_header("Настройка пути к данным"),
        _section_subtitle("Путь к рабочей директории:"),
        ft.Row([path_field, browse_btn], spacing=10),
        ft.Container(
            content=ft.Text(
                "Внимание: смена пути вступит в силу после перезапуска "
                "приложения.",
                size=Theme.SIZE_SMALL,
                color=Theme.TEXT_MUTED,
            ),
            padding=ft.padding.only(top=8),
        ),
    ])

    # ------------------------------------------------------------ tab 3: даты
    start_date, end_date = _load_date_interval()
    start_field = ft.TextField(
        value=start_date.strftime(_DATE_FORMAT),
        label="Дата начала (ГГГГ-ММ-ДД)",
        width=240,
        text_size=Theme.SIZE_NORMAL,
    )
    end_field = ft.TextField(
        value=end_date.strftime(_DATE_FORMAT),
        label="Дата окончания (ГГГГ-ММ-ДД)",
        width=240,
        text_size=Theme.SIZE_NORMAL,
    )

    def _make_date_picker(target: ft.TextField, fallback: date) -> ft.DatePicker:
        try:
            current = datetime.strptime(target.value or "", _DATE_FORMAT).date()
        except Exception:
            current = fallback
        picker = ft.DatePicker(
            first_date=date(2000, 1, 1),
            last_date=date(2099, 12, 31),
            value=datetime(current.year, current.month, current.day),
        )

        def _on_change(_e: ft.ControlEvent) -> None:
            picked = picker.value
            if picked is None:
                return
            target.value = picked.strftime(_DATE_FORMAT)
            try:
                target.update()
            except Exception:
                pass

        picker.on_change = _on_change
        return picker

    start_picker = _make_date_picker(start_field, start_date)
    end_picker = _make_date_picker(end_field, end_date)
    if start_picker not in page.overlay:
        page.overlay.append(start_picker)
    if end_picker not in page.overlay:
        page.overlay.append(end_picker)

    def _open_start(_e: ft.ControlEvent) -> None:
        try:
            start_picker.open = True
            page.update()
        except Exception:
            pass

    def _open_end(_e: ft.ControlEvent) -> None:
        try:
            end_picker.open = True
            page.update()
        except Exception:
            pass

    tab_dates = _tab_container([
        _section_header("Интервал вывода данных"),
        _section_subtitle("Выберите период для отображения статистики:"),
        ft.Row(
            [
                start_field,
                ft.IconButton(
                    icon=icons.CALENDAR_MONTH,
                    tooltip="Выбрать дату начала",
                    on_click=_open_start,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        ft.Row(
            [
                end_field,
                ft.IconButton(
                    icon=icons.CALENDAR_MONTH,
                    tooltip="Выбрать дату окончания",
                    on_click=_open_end,
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        ft.Container(
            content=ft.Text(
                "Эти даты используются для фильтрации данных в статистике "
                "и отчётах. Формат: ГГГГ-ММ-ДД.",
                size=Theme.SIZE_SMALL,
                color=Theme.TEXT_MUTED,
            ),
            padding=ft.padding.only(top=8),
        ),
    ])

    # ------------------------------------------------------------ tab 4: теория
    theory_level = _load_int("theory_perm_level", 1)
    if theory_level < -1 or theory_level > 2:
        theory_level = 1

    current_level_label = ft.Text(
        f"Текущий уровень: {theory_level}",
        size=Theme.SIZE_XXLARGE,
        weight=ft.FontWeight.BOLD,
        color=Theme.PRIMARY,
    )
    description_label = ft.Text(
        _level_description(theory_level),
        size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_PRIMARY,
        text_align=ft.TextAlign.CENTER,
    )

    theory_state = {"value": theory_level}

    def _on_slider_change(e: ft.ControlEvent) -> None:
        try:
            value = int(round(float(e.control.value)))
        except (TypeError, ValueError):
            value = 1
        theory_state["value"] = value
        current_level_label.value = f"Текущий уровень: {value}"
        description_label.value = _level_description(value)
        try:
            current_level_label.update()
            description_label.update()
        except Exception:
            pass

    theory_slider = ft.Slider(
        min=-1,
        max=2,
        divisions=3,
        value=theory_level,
        label="{value}",
        on_change=_on_slider_change,
        width=560,
    )

    tab_theory = _tab_container([
        _section_header("Настройки уровня доступа к теории"),
        ft.Container(content=current_level_label, alignment=ft.Alignment.CENTER),
        ft.Container(content=theory_slider, alignment=ft.Alignment.CENTER),
        ft.Row(
            [
                ft.Text("Отключено", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                ft.Text("Уровень 0", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                ft.Text("Уровень 1", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
                ft.Text("Уровень 2", size=Theme.SIZE_SMALL, color=Theme.TEXT_TERTIARY),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            width=560,
        ),
        ft.Container(
            content=description_label,
            bgcolor=Theme.BG_SUBTLE,
            border=ft.border.all(1, Theme.BORDER),
            border_radius=8,
            padding=ft.padding.all(14),
        ),
    ])

    # ------------------------------------------------------------ tab 5: интернет
    internet_value = _load_int("internet_control", 0)
    internet_radio = ft.RadioGroup(
        value=str(internet_value),
        content=ft.Column(
            [
                ft.Radio(
                    value="0",
                    label="Контроль отключён (интернет разрешён) — значение 0",
                ),
                ft.Radio(
                    value="1",
                    label="Контроль включён (интернет запрещён) — значение 1",
                ),
            ],
            spacing=8,
        ),
    )

    info_box = ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "ℹ Информация",
                    size=Theme.SIZE_NORMAL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.PRIMARY,
                ),
                ft.Text(
                    "Когда контроль включён, программа отслеживает наличие "
                    "интернет-соединения. При обнаружении подключения "
                    "пользователь получит предупреждение и тестирование "
                    "будет приостановлено до отключения интернета.",
                    size=Theme.SIZE_SMALL,
                    color=Theme.TEXT_PRIMARY,
                ),
            ],
            spacing=4,
            tight=True,
        ),
        bgcolor=Theme.PRIMARY_LIGHT,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=8,
        padding=ft.padding.all(14),
    )

    current_status_text = (
        "1 (Контроль включён)" if internet_value == 1 else "0 (Контроль отключён)"
    )
    current_status_box = ft.Container(
        content=ft.Text(
            f"📁 Текущее значение в БД: {current_status_text}",
            size=Theme.SIZE_NORMAL,
            weight=ft.FontWeight.BOLD,
            color=Theme.WARNING_HOVER,
        ),
        bgcolor=Theme.WARNING_LIGHT,
        border=ft.border.all(1, Theme.WARNING),

        border_radius=8,
        padding=ft.padding.all(14),
    )

    tab_internet = _tab_container([
        _section_header("Контроль подключения к интернету"),
        _section_subtitle(
            "Управление проверкой наличия интернет-соединения "
            "во время тестирования:"
        ),
        info_box,
        current_status_box,
        internet_radio,
    ])

    # ------------------------------------------------------------ кнопка сохранения
    def _on_save(_e: ft.ControlEvent) -> None:
        # Валидация дат.
        try:
            datetime.strptime(start_field.value or "", _DATE_FORMAT)
            datetime.strptime(end_field.value or "", _DATE_FORMAT)
        except ValueError:
            show_snackbar(
                page,
                "Неверный формат даты. Используйте ГГГГ-ММ-ДД.",
                bgcolor=Theme.DANGER,
            )
            return

        try:
            settings_repo.set_setting(
                state.filepath, "organization_name", (org_field.value or "").strip()
            )
            settings_repo.set_setting(
                state.filepath, "data_path", (path_field.value or "").strip()
            )
            settings_repo.set_date_range(
                state.filepath, start_field.value or "", end_field.value or ""
            )
            settings_repo.set_setting(
                state.filepath, "theory_perm_level", int(theory_state["value"])
            )
            try:
                ic_value = int(internet_radio.value or "0")
            except (TypeError, ValueError):
                ic_value = 0
            settings_repo.set_setting(state.filepath, "internet_control", ic_value)
        except Exception as exc:
            show_snackbar(
                page,
                f"Не удалось сохранить настройки: {exc}",
                bgcolor=Theme.DANGER,
            )
            return

        show_snackbar(page, "Настройки сохранены", bgcolor=Theme.SUCCESS)

    save_btn = ft.ElevatedButton(
        content=ft.Row(
            [
                ft.Icon(icons.SAVE, color=Theme.TEXT_ON_PRIMARY, size=18),
                ft.Text(
                    "Сохранить",
                    color=Theme.TEXT_ON_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            bgcolor=Theme.SUCCESS,
            color=Theme.TEXT_ON_PRIMARY,
        ),
        on_click=_on_save,
        height=44,
    )

    panels = [
        ("Название организации", tab_org),
        ("Путь к данным", tab_path),
        ("Интервал данных", tab_dates),
        ("Уровень теории", tab_theory),
        ("Контроль интернета", tab_internet),
    ]
    tab_holder = ft.Container(content=panels[0][1], expand=True)
    tab_buttons: list[ft.Container] = []
    tab_state = {"i": 0}

    def _select_tab(i: int) -> None:
        tab_state["i"] = i
        for idx, btn in enumerate(tab_buttons):
            active = idx == i
            btn.bgcolor = Theme.PRIMARY if active else Theme.BG_PANEL
            try:
                btn.update()
            except Exception:
                pass
        tab_holder.content = panels[i][1]
        try:
            tab_holder.update()
        except Exception:
            pass

    for i, (label, _panel) in enumerate(panels):
        is_first = i == 0
        btn = ft.Container(
            content=ft.Text(
                label,
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.W_600,
                color=Theme.TEXT_ON_PRIMARY if is_first else Theme.TEXT_PRIMARY,
                text_align=ft.TextAlign.CENTER,
            ),
            bgcolor=Theme.PRIMARY if is_first else Theme.BG_PANEL,
            border=ft.border.all(1, Theme.PRIMARY),
            padding=ft.padding.symmetric(horizontal=18, vertical=10),
            on_click=lambda _e, ix=i: _select_tab(ix),
            ink=True,
        )
        tab_buttons.append(btn)

    tab_bar = ft.Container(
        content=ft.Row(tab_buttons, spacing=0, wrap=False),
        padding=ft.padding.symmetric(horizontal=12, vertical=10),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    tabs = ft.Column([tab_bar, tab_holder], spacing=0, expand=True)

    bottom_bar = ft.Container(
        content=ft.Row(
            [
                ft.Container(expand=True),
                save_btn,
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=20, vertical=12),
        bgcolor=Theme.BG_HOVER,
        border=ft.border.only(top=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Text(
                        "Настройки программы",
                        size=Theme.SIZE_XLARGE,
                        weight=ft.FontWeight.BOLD,
                        color=Theme.TEXT_ON_PRIMARY,
                    ),
                    bgcolor=Theme.PRIMARY,
                    padding=ft.padding.symmetric(horizontal=20, vertical=14),
                ),
                ft.Container(content=tabs, expand=True),
                bottom_bar,
            ],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )
