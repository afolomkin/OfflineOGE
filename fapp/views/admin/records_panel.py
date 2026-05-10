"""Панель «Записи» админ-окна — Flet-зеркало ``app/admin/panel.py``.

Логика и UX подогнаны под tk-версию (RecordEditor):

* плотный action-bar: «Сохранить (Ctrl+S)», «Удалить», «Подозрительная»,
  «Отмена» + подсказка с хоткеями;
* фильтр в одну строку: «Фамилия», «Имя», «Класс» + Применить/Сбросить;
* ``ft.DataTable`` со списком записей (новые сверху). Шрифт мелкий, строки
  плотные, фон строки красится в один из 12 пастельных оттенков по имени
  компьютера (``record[49]``); заблокированные записи (``#вариант``) серые;
* редактор всех 58 полей в 3-колоночной сетке. Поля файлов задания (8–17)
  с иконкой и двойным кликом → превью; если балл за это задание = 0,
  поле подсвечивается красным (как в tk);
* блок просмотра задания: слева кнопка «Отправить ученику», верный/
  ученический ответ, балл; справа само изображение или плейсхолдер;
* хоткеи: Ctrl+S — сохранить, Ctrl+F — фокус на фильтр фамилии,
  F5 — перечитать БД.

Сохранение: правки в полях редактора применяются к текущей записи,
пересчитывается ``record[37]`` (сумма) и ``record[48]`` (оценка) через
``calculate_grade``. Если поменялись баллы 27–36, ищем записи с тем же
``image+answer`` и предлагаем каскад через ``_show_cascade_dialog``.
Запись на диск — атомарно через ``test_history_repo.replace_all_from_legacy_lines``.
"""

from __future__ import annotations

import base64
import os
import sqlite3

import flet as ft

from app.core import test_history_repo
from app.core.messaging import MessageManager
from app.core.tasks_repository import list_tasks
from fapp import icons
from fapp.services.db import calculate_grade
from fapp.state import state
from fapp.theme import Theme
from fapp.views._dialogs import close_dialog, open_dialog, show_snackbar


_FIELD_DESCRIPTIONS = [
    "1. Номер варианта",
    "2. Время записи (ЧЧ:ММ)",
    "3. Дата записи (ГГГГ-ММ-ДД)",
    "4. Класс",
    "5. Фамилия",
    "6. Имя",
    "7. Отчество",
    "8. Файл задания 1",
    "9. Файл задания 2",
    "10. Файл задания 3",
    "11. Файл задания 4",
    "12. Файл задания 5",
    "13. Файл задания 6",
    "14. Файл задания 7",
    "15. Файл задания 8",
    "16. Файл задания 9",
    "17. Файл задания 10",
    "18. Ответ на задание 1",
    "19. Ответ на задание 2",
    "20. Ответ на задание 3",
    "21. Ответ на задание 4",
    "22. Ответ на задание 5",
    "23. Ответ на задание 6",
    "24. Ответ на задание 7",
    "25. Ответ на задание 8",
    "26. Ответ на задание 9",
    "27. Ответ на задание 10",
    "28. Балл за задание 1",
    "29. Балл за задание 2",
    "30. Балл за задание 3",
    "31. Балл за задание 4",
    "32. Балл за задание 5",
    "33. Балл за задание 6",
    "34. Балл за задание 7",
    "35. Балл за задание 8",
    "36. Балл за задание 9",
    "37. Балл за задание 10",
    "38. Всего баллов",
    "39. Время задания 1",
    "40. Время задания 2",
    "41. Время задания 3",
    "42. Время задания 4",
    "43. Время задания 5",
    "44. Время задания 6",
    "45. Время задания 7",
    "46. Время задания 8",
    "47. Время задания 9",
    "48. Время задания 10",
    "49. Оценка",
    "50. Имя компьютера",
    "51. Подсказки",
    "52. Пустое поле 3",
    "53. Пустое поле 4",
    "54. Пустое поле 5",
    "55. Пустое поле 6",
    "56. Пустое поле 7",
    "57. Пустое поле 8",
    "58. Пустое поле 9",
]

_DELIMITER = "|"
_TOTAL_FIELDS = 58
_IMAGE_FIELD_RANGE = range(7, 17)
_SCORE_FIELD_RANGE = range(27, 37)
_GRADE_INDEX = 48
_TOTAL_INDEX = 37
_COMPUTER_INDEX = 49

# Те же 12 пастельных оттенков, что в tk RecordEditor.computer_colors —
# с ними учителя привыкли отличать записи разных компьютеров.
_COMPUTER_COLORS = [
    "#FFE6E6",
    "#E6F3FF",
    "#E6FFE6",
    "#FFF9E6",
    "#F0E6FF",
    "#FFE6F5",
    "#E6FFFF",
    "#FFE6CC",
    "#F5F5DC",
    "#E6E6FA",
    "#FFE4E1",
    "#E0FFE0",
]
_BLOCKED_ROW_COLOR = "#E0E0E0"
_SELECTED_ROW_COLOR = "#CCE4F7"  # светло-синяя подсветка выбранной строки


def _safe_update(control: ft.Control) -> None:
    try:
        control.update()
    except Exception as exc:  # pragma: no cover — defensive
        print(f"[fapp.admin] update skipped: {exc}")


def _calc_total(record: list[str]) -> int:
    total = 0
    for i in _SCORE_FIELD_RANGE:
        if i < len(record):
            try:
                total += int(record[i])
            except (TypeError, ValueError):
                pass
    return total


def _recalculate_row(record: list[str]) -> None:
    """Пересчитывает ``record[37]`` (сумма) и ``record[48]`` (оценка)."""
    total = _calc_total(record)
    while len(record) <= _GRADE_INDEX:
        record.append("")
    record[_TOTAL_INDEX] = str(total)
    record[_GRADE_INDEX] = str(calculate_grade(total))


def _read_records(db_path: str) -> list[list[str]]:
    records: list[list[str]] = []
    try:
        for line in test_history_repo.iter_legacy_lines(db_path):
            parts = [p.strip() for p in line.strip().split(_DELIMITER)]
            if parts:
                records.append(parts)
    except Exception as exc:
        print(f"[fapp.admin] _read_records error: {exc}")
    return records


def _resolve_student_id(
    class_name: str, lname: str, fname: str, och: str
) -> int | None:
    """Ищет id ученика в таблице ``students`` по ФИО + классу."""
    db_lookup = os.path.join(state.filepath or "", "database.db")
    if not os.path.exists(db_lookup):
        return None
    try:
        conn = sqlite3.connect(db_lookup)
        try:
            row = conn.execute(
                "SELECT id FROM students "
                "WHERE COALESCE(klass, '') = ? AND lname = ? "
                "AND fname = ? AND COALESCE(och, '') = ? LIMIT 1",
                (class_name, lname, fname, och),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0]) if row else None
    except sqlite3.Error as exc:
        print(f"[fapp.admin] student lookup error: {exc}")
        return None


def _build_computer_color_map(records: list[list[str]]) -> dict[str, str]:
    """Имя компьютера → один из ``_COMPUTER_COLORS`` (стабильно по сортировке)."""
    names: set[str] = set()
    for r in records:
        if len(r) > _COMPUTER_INDEX:
            name = r[_COMPUTER_INDEX].strip()
            if name:
                names.add(name)
    return {
        name: _COMPUTER_COLORS[i % len(_COMPUTER_COLORS)]
        for i, name in enumerate(sorted(names))
    }


def build_records_panel(page: ft.Page) -> ft.Control:
    """Собирает Flet-панель «Записи»."""
    with open("/tmp/debug_records.txt", "w") as f:
        f.write(
            f"[DEBUG] build_records_panel called, state.filepath={state.filepath}\n"
        )
        f.flush()
    db_path = os.path.join(state.filepath or "", "database.db")

    initial_records = _read_records(db_path)
    with open("/tmp/debug_records.txt", "a") as f:
        f.write(f"[DEBUG] Loaded {len(initial_records)} records, db_path={db_path}\n")
        f.flush()
    state_holder: dict[str, object] = {
        "records": initial_records,
        "current_index": -1,
        "filtered_indices": None,  # None = без фильтра
        "display_records": [],  # list[(original_idx, record)] в порядке отображения
        "edited": False,
        "current_image_path": "",
        "current_task_number": 0,
        "computer_colors": _build_computer_color_map(initial_records),
        # ``mounted`` ставится в True после первого page.update() — чтобы
        # первый ``_refresh_table()`` (на этапе сборки) не звал .update()
        # на ещё не привязанных к page контролах. Иначе Flet печатает
        # "Control must be added to the page first" в консоль и иногда
        # игнорирует последующие изменения rows / value.
        "mounted": False,
    }

    # ---------------------------------------------------------------- top bar
    save_btn = ft.ElevatedButton(
        content=ft.Row(
            [
                ft.Icon(icons.SAVE, color=Theme.TEXT_ON_PRIMARY, size=16),
                ft.Text(
                    "Сохранить (Ctrl+S)",
                    color=Theme.TEXT_ON_PRIMARY,
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        style=ft.ButtonStyle(
            bgcolor=Theme.PRIMARY,
            color=Theme.TEXT_ON_PRIMARY,
        ),
        disabled=True,
    )
    delete_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.DELETE_OUTLINE, size=16),
                ft.Text("Удалить", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            ],
            spacing=6,
            tight=True,
        ),
        disabled=True,
    )
    block_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.WARNING_AMBER, size=16),
                ft.Text(
                    "Подозрительная",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        disabled=True,
    )
    cancel_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.REFRESH, size=16),
                ft.Text("Отмена", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            ],
            spacing=6,
            tight=True,
        ),
        disabled=True,
    )

    counter_label = ft.Text(
        "",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_SECONDARY,
        weight=ft.FontWeight.W_600,
    )
    hint_label = ft.Text(
        "Ctrl+S — сохранить · Ctrl+F — фильтр · F5 — обновить",
        size=Theme.SIZE_SMALL,
        color=Theme.TEXT_MUTED,
    )

    # ---------------------------------------------------------------- filter
    last_name_filter = ft.TextField(
        label="Фамилия",
        width=140,
        text_size=Theme.SIZE_NORMAL,
        dense=True,
        content_padding=ft.padding.symmetric(horizontal=10, vertical=6),
    )
    first_name_filter = ft.TextField(
        label="Имя",
        width=120,
        text_size=Theme.SIZE_NORMAL,
        dense=True,
        content_padding=ft.padding.symmetric(horizontal=10, vertical=6),
    )
    class_filter = ft.TextField(
        label="Класс",
        width=80,
        text_size=Theme.SIZE_NORMAL,
        dense=True,
        content_padding=ft.padding.symmetric(horizontal=10, vertical=6),
    )

    apply_filter_btn = ft.ElevatedButton(
        content=ft.Text(
            "Применить",
            color=Theme.TEXT_ON_PRIMARY,
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        style=ft.ButtonStyle(
            bgcolor=Theme.PRIMARY,
            color=Theme.TEXT_ON_PRIMARY,
        ),
        tooltip="Применить фильтр (Enter)",
    )
    clear_filter_btn = ft.OutlinedButton(
        content=ft.Text(
            "Сбросить",
            weight=ft.FontWeight.W_600,
            size=Theme.SIZE_NORMAL,
        ),
        tooltip="Очистить фильтр",
    )
    refresh_btn = ft.OutlinedButton(
        content=ft.Row(
            [
                ft.Icon(icons.REFRESH, size=16),
                ft.Text("F5", weight=ft.FontWeight.W_600, size=Theme.SIZE_NORMAL),
            ],
            spacing=4,
            tight=True,
        ),
        tooltip="Перечитать записи из БД",
    )

    # Одним рядом вместо двух (action_bar + filter_bar) — экономится
    # ~40 px вертикали для большей таблицы. wrap=True позволяет
    # детям переламываться на вторую строку на узком окне.
    toolbar = ft.Container(
        content=ft.Row(
            [
                save_btn,
                delete_btn,
                block_btn,
                cancel_btn,
                ft.VerticalDivider(width=12, color=Theme.BORDER),
                last_name_filter,
                first_name_filter,
                class_filter,
                apply_filter_btn,
                clear_filter_btn,
                ft.Container(expand=True),
                counter_label,
                ft.Container(width=8),
                refresh_btn,
            ],
            spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            wrap=True,
            run_spacing=4,
        ),
        bgcolor=Theme.BG_PANEL,
        padding=ft.padding.symmetric(horizontal=10, vertical=6),
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )
    hint_bar = ft.Container(
        content=hint_label,
        bgcolor=Theme.BG_PANEL,
        padding=ft.padding.only(left=10, right=10, top=0, bottom=4),
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    # ---------------------------------------------------------------- table
    # Виртуализированная таблица: header (Container) + body (ListView).
    # ft.DataTable выкатывает все строки сразу — на 1000+ записях
    # рендер захлёбывается и ничего не рисует. ft.ListView с
    # build_controls_on_demand=True (default) рендерит только
    # видимые элементы (~10–15 в окне 320 px). item_extent
    # фиксирует высоту строки — провайдер может быстро
    # вычислить viewport без измерения каждой.
    # Уникальные ширины и выравнивания колонок (тот же tk-эквивалент).
    # NB: используем константы ft.Alignment.* (uppercase, в Flet 0.85+
    # модуль ``flet.controls.alignment`` БОЛЬШЕ НЕ экспортирует
    # lowercase ``center``/``center_left``/``center_right``).
    _COL_DEFS: list[tuple[str, int, ft.TextAlign, ft.Alignment]] = [
        ("№", 40, ft.TextAlign.CENTER, ft.Alignment.CENTER),
        ("В", 50, ft.TextAlign.CENTER, ft.Alignment.CENTER),
        ("Время", 65, ft.TextAlign.CENTER, ft.Alignment.CENTER),
        ("Дата", 85, ft.TextAlign.CENTER, ft.Alignment.CENTER),
        ("Класс", 55, ft.TextAlign.CENTER, ft.Alignment.CENTER),
        ("Фамилия", 130, ft.TextAlign.LEFT, ft.Alignment.CENTER_LEFT),
        ("Имя", 110, ft.TextAlign.LEFT, ft.Alignment.CENTER_LEFT),
        ("Σ", 50, ft.TextAlign.RIGHT, ft.Alignment.CENTER_RIGHT),
        ("Оц.", 55, ft.TextAlign.CENTER, ft.Alignment.CENTER),
    ]
    _ROW_HEIGHT = 28
    _ZEBRA_BG = "#FAFAFA"  # лёгкая «зебра» для строк без цвета компьютера

    def _make_cell(
        text: str,
        width: int,
        align: ft.TextAlign,
        cell_align: ft.Alignment,
        color: str = Theme.TEXT_PRIMARY,
        weight: ft.FontWeight = ft.FontWeight.NORMAL,
    ) -> ft.Container:
        return ft.Container(
            content=ft.Text(
                text,
                size=Theme.SIZE_SMALL,
                color=color,
                weight=weight,
                text_align=align,
                no_wrap=True,
                overflow=ft.TextOverflow.ELLIPSIS,
            ),
            width=width,
            padding=ft.padding.symmetric(horizontal=4, vertical=2),
            alignment=cell_align,
        )

    header_row = ft.Container(
        content=ft.Row(
            [
                _make_cell(label, w, a, ca, weight=ft.FontWeight.BOLD)
                for (label, w, a, ca) in _COL_DEFS
            ],
            spacing=0,
            tight=True,
        ),
        bgcolor=Theme.BG_HOVER,
        height=_ROW_HEIGHT,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    body_list = ft.ListView(
        controls=[],
        expand=True,
        spacing=0,
        padding=0,
        item_extent=_ROW_HEIGHT,
    )

    # Единственный клик-хендлер для всех строк (orig_idx хранится
    # в ``Container.data``) — вместо 1000 замыканий по одному на ребёнка.
    def _on_row_click(e: ft.ControlEvent) -> None:
        idx = getattr(e.control, "data", None)
        if isinstance(idx, int):
            _select_record(idx)

    table_container = ft.Container(
        content=ft.Column(
            [header_row, body_list],
            spacing=0,
            expand=True,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=4,
    )

    # ---------------------------------------------------------------- editor
    field_entries: list[ft.TextField] = []

    def _editor_change(_e: ft.ControlEvent) -> None:
        save_btn.disabled = False
        cancel_btn.disabled = False
        _safe_update(save_btn)
        _safe_update(cancel_btn)

    for i in range(_TOTAL_FIELDS):
        ent = ft.TextField(
            label=_FIELD_DESCRIPTIONS[i],
            text_size=Theme.SIZE_NORMAL,
            dense=True,
            content_padding=ft.padding.symmetric(horizontal=10, vertical=6),
            label_style=ft.TextStyle(size=Theme.SIZE_SMALL, color=Theme.TEXT_SECONDARY),
            on_change=_editor_change,
        )
        if i in _IMAGE_FIELD_RANGE:
            ent.suffix_icon = icons.MENU_BOOK
            ent.tooltip = "Двойной клик — превью задания"
        field_entries.append(ent)

    def _show_image_for(field_index: int) -> None:
        """Открывает изображение задания в области просмотра."""
        if state_holder["current_index"] == -1:
            show_snackbar(page, "Сначала выберите запись", bgcolor=Theme.WARNING)
            return
        filename = (field_entries[field_index].value or "").strip()
        if not filename:
            show_snackbar(page, "Поле файла задания пустое", bgcolor=Theme.WARNING)
            return
        task_number = field_index - 6
        try:
            tasks = list_tasks(state.filepath or "")
        except Exception:
            tasks = []
        correct_answer = ""
        for task in tasks:
            if os.path.basename(str(task.get("image_path", ""))) == filename:
                correct_answer = str(task.get("answer", ""))
                break
        student_answer_idx = 16 + task_number
        student_score_idx = 26 + task_number
        student_answer = (
            field_entries[student_answer_idx].value
            if student_answer_idx < len(field_entries)
            else ""
        ) or ""
        student_score = (
            field_entries[student_score_idx].value
            if student_score_idx < len(field_entries)
            else ""
        ) or "-"
        correct_label.value = correct_answer or "-"
        student_answer_label.value = student_answer or "-"
        score_label.value = student_score or "-"
        image_path = os.path.join(state.filepath or "", str(task_number), filename)
        if not os.path.exists(image_path):
            preview_image.src_base64 = ""
            preview_image.src = ""
            preview_placeholder.value = f"Файл не найден:\n{image_path}"
            preview_placeholder.visible = True
            preview_image.visible = False
            send_image_btn.disabled = True
            for ctl in (
                correct_label,
                student_answer_label,
                score_label,
                preview_image,
                preview_placeholder,
                send_image_btn,
            ):
                _safe_update(ctl)
            return
        try:
            with open(image_path, "rb") as f:
                data = f.read()
            preview_image.src_base64 = base64.b64encode(data).decode("ascii")
            preview_image.src = ""
            preview_image.visible = True
            preview_placeholder.visible = False
        except Exception as exc:
            preview_image.src_base64 = ""
            preview_image.src = ""
            preview_image.visible = False
            preview_placeholder.value = f"Ошибка загрузки: {exc}"
            preview_placeholder.visible = True
        state_holder["current_image_path"] = image_path
        state_holder["current_task_number"] = task_number
        send_image_btn.disabled = False
        for ctl in (
            correct_label,
            student_answer_label,
            score_label,
            preview_image,
            preview_placeholder,
            send_image_btn,
        ):
            _safe_update(ctl)

    def _wrap_image_field(idx: int, entry: ft.TextField) -> ft.Control:
        # GestureDetector ловит двойной клик поверх TextField, не мешая
        # обычному вводу: одиночный клик уходит в TextField, двойной — нам.
        return ft.GestureDetector(
            content=entry,
            on_double_tap=lambda _e, i=idx: _show_image_for(i),
        )

    grid_columns: list[list[ft.Control]] = [[], [], []]
    for i, ent in enumerate(field_entries):
        wrapped: ft.Control = (
            _wrap_image_field(i, ent) if i in _IMAGE_FIELD_RANGE else ent
        )
        grid_columns[i % 3].append(wrapped)

    editor_grid = ft.Row(
        [
            ft.Column(grid_columns[0], spacing=4, expand=True),
            ft.Column(grid_columns[1], spacing=4, expand=True),
            ft.Column(grid_columns[2], spacing=4, expand=True),
        ],
        spacing=10,
        vertical_alignment=ft.CrossAxisAlignment.START,
    )
    editor_header = ft.Row(
        [
            ft.Text(
                "Редактирование записи (58 полей)",
                size=Theme.SIZE_NORMAL,
                weight=ft.FontWeight.BOLD,
                color=Theme.TEXT_PRIMARY,
            ),
            ft.Container(expand=True),
            ft.Text(
                "Двойной клик по полям 8–17 → превью задания",
                size=Theme.SIZE_SMALL,
                color=Theme.TEXT_MUTED,
            ),
        ],
        spacing=8,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )
    editor_container = ft.Container(
        content=ft.Column(
            [
                editor_header,
                ft.Container(
                    content=editor_grid,
                    padding=ft.padding.symmetric(horizontal=4, vertical=4),
                ),
            ],
            spacing=6,
            scroll=ft.ScrollMode.AUTO,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=4,
        padding=ft.padding.all(8),
        expand=True,
    )

    # -------------------------------------------------------------- preview
    # ``ft.Image`` в Flet 0.84+ требует обязательный src=, иначе конструктор
    # падает: держим пустую строку и прячем контрол через ``visible=False``.
    preview_image = ft.Image(
        src="",
        fit=ft.BoxFit.CONTAIN,
        expand=True,
        visible=False,
    )
    preview_placeholder = ft.Text(
        "Двойной клик на поле задания → просмотр изображения",
        size=Theme.SIZE_NORMAL,
        color=Theme.TEXT_TERTIARY,
        text_align=ft.TextAlign.CENTER,
    )
    correct_label = ft.Text(
        "-",
        size=Theme.SIZE_NORMAL,
        color=Theme.SUCCESS,
        selectable=True,
    )
    student_answer_label = ft.Text(
        "-",
        size=Theme.SIZE_NORMAL,
        color=Theme.PRIMARY,
        selectable=True,
    )
    score_label = ft.Text(
        "-",
        size=Theme.SIZE_LARGE,
        color="#673AB7",
        weight=ft.FontWeight.BOLD,
    )

    send_image_btn = ft.ElevatedButton(
        content=ft.Row(
            [
                ft.Icon(icons.CHAT_BUBBLE_OUTLINE, size=16),
                ft.Text(
                    "Отправить ученику",
                    weight=ft.FontWeight.W_600,
                    size=Theme.SIZE_NORMAL,
                ),
            ],
            spacing=6,
            tight=True,
        ),
        disabled=True,
    )

    info_panel = ft.Container(
        content=ft.Column(
            [
                send_image_btn,
                ft.Divider(height=8, color=Theme.DIVIDER),
                ft.Text(
                    "Верный ответ",
                    size=Theme.SIZE_SMALL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_SECONDARY,
                ),
                correct_label,
                ft.Container(height=4),
                ft.Text(
                    "Ответ ученика",
                    size=Theme.SIZE_SMALL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_SECONDARY,
                ),
                student_answer_label,
                ft.Container(height=4),
                ft.Text(
                    "Балл",
                    size=Theme.SIZE_SMALL,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_SECONDARY,
                ),
                score_label,
            ],
            spacing=2,
            tight=True,
        ),
        width=200,
        padding=ft.padding.all(10),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=4,
    )

    preview_box = ft.Container(
        content=ft.Stack(
            [
                ft.Container(
                    content=preview_placeholder,
                    alignment=ft.Alignment.CENTER,
                    expand=True,
                ),
                ft.Container(
                    content=preview_image,
                    alignment=ft.Alignment.CENTER,
                    padding=ft.padding.all(8),
                    expand=True,
                ),
            ],
            expand=True,
        ),
        bgcolor="#F5F5F5",
        border=ft.border.all(1, Theme.BORDER),
        border_radius=4,
        expand=True,
    )

    image_section = ft.Container(
        content=ft.Row(
            [info_panel, preview_box],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            expand=True,
        ),
        height=280,
        padding=ft.padding.symmetric(horizontal=8, vertical=4),
    )

    # ---------------------------------------------------------------- helpers
    # Row-кэш: orig_idx -> {"container": ft.Container, "texts": list[ft.Text],
    # "base_bg": str|None}. На фильтре/выборе мы НЕ пересоздаём контролы,
    # а лишь правим .value у Text и .bgcolor у Container — иначе на 1000+
    # записях каждый refresh заново аллоцировал бы 9000+ виджетов.
    _row_cache: dict[int, dict] = {}

    def _row_overlay_color(record: list[str], variant: str, n: int) -> str | None:
        """Цвет фона строки: блок=серый, иначе цвет компьютера, иначе зебра."""
        if variant.startswith("#"):
            return _BLOCKED_ROW_COLOR
        if len(record) > _COMPUTER_INDEX:
            comp = record[_COMPUTER_INDEX].strip()
            colors = state_holder["computer_colors"]
            if isinstance(colors, dict) and comp in colors:
                return str(colors[comp])
        # Зебра для строк без цвета компьютера — мягче воспринимается на
        # глаз при быстром скролле, чем сплошной белый.
        return _ZEBRA_BG if (n % 2) else None

    def _row_cells_data(record: list[str], n: int) -> list[str]:
        return [
            str(n + 1),
            record[0] if len(record) > 0 else "",
            record[1] if len(record) > 1 else "",
            record[2] if len(record) > 2 else "",
            record[3] if len(record) > 3 else "",
            record[4] if len(record) > 4 else "",
            record[5] if len(record) > 5 else "",
            str(_calc_total(record)),
            record[_GRADE_INDEX] if len(record) > _GRADE_INDEX else "",
        ]

    def _build_cached_row(orig_idx: int, record: list[str], n: int) -> dict:
        variant = record[0] if len(record) > 0 else ""
        is_blocked = variant.startswith("#")
        text_color = Theme.TEXT_MUTED if is_blocked else Theme.TEXT_PRIMARY
        cells_data = _row_cells_data(record, n)
        texts: list[ft.Text] = []
        cell_containers: list[ft.Container] = []
        for i, (_label, w, align, cell_align) in enumerate(_COL_DEFS):
            t = ft.Text(
                cells_data[i],
                size=Theme.SIZE_SMALL,
                color=text_color,
                weight=ft.FontWeight.NORMAL,
                text_align=align,
                no_wrap=True,
                overflow=ft.TextOverflow.ELLIPSIS,
            )
            texts.append(t)
            cell_containers.append(
                ft.Container(
                    content=t,
                    width=w,
                    padding=ft.padding.symmetric(horizontal=4, vertical=2),
                    alignment=cell_align,
                )
            )
        base_bg = _row_overlay_color(record, variant, n)
        container = ft.Container(
            content=ft.Row(cell_containers, spacing=0, tight=True),
            bgcolor=base_bg,
            data=orig_idx,
            on_click=_on_row_click,
            ink=True,
            border=ft.border.only(bottom=ft.BorderSide(0.5, Theme.BORDER)),
            height=_ROW_HEIGHT,
        )
        return {"container": container, "texts": texts, "base_bg": base_bg}

    def _update_cached_row(cached: dict, record: list[str], n: int) -> None:
        variant = record[0] if len(record) > 0 else ""
        is_blocked = variant.startswith("#")
        text_color = Theme.TEXT_MUTED if is_blocked else Theme.TEXT_PRIMARY
        cells_data = _row_cells_data(record, n)
        texts = cached["texts"]
        for i, val in enumerate(cells_data):
            t = texts[i]
            if t.value != val:
                t.value = val
            if t.color != text_color:
                t.color = text_color
        cached["base_bg"] = _row_overlay_color(record, variant, n)

    def _invalidate_row_cache() -> None:
        """Сброс кэша при изменении данных (save/delete/block/reload)."""
        _row_cache.clear()

    def _refresh_table() -> None:
        records = state_holder["records"]
        if not isinstance(records, list):
            records = []
        with open("/tmp/debug_records.txt", "a") as f:
            f.write(f"[DEBUG] _refresh_table: {len(records)} records\n")
            f.flush()
        filtered = state_holder["filtered_indices"]
        if isinstance(filtered, list):
            display = [(i, records[i]) for i in filtered]
        else:
            display = list(enumerate(records))
        # Reverse: новые сверху (как в tk).
        display = list(reversed(display))
        state_holder["display_records"] = display

        current = state_holder["current_index"]
        rows: list[ft.Container] = []
        for n, (orig_idx, record) in enumerate(display):
            cached = _row_cache.get(orig_idx)
            if cached is None:
                cached = _build_cached_row(orig_idx, record, n)
                _row_cache[orig_idx] = cached
            else:
                _update_cached_row(cached, record, n)
            container = cached["container"]
            is_selected = orig_idx == current
            container.bgcolor = (
                _SELECTED_ROW_COLOR if is_selected else cached["base_bg"]
            )
            # Жирный шрифт у выбранной строки — заметно даже при пастельной заливке.
            for t in cached["texts"]:
                t.weight = ft.FontWeight.W_600 if is_selected else ft.FontWeight.NORMAL
            rows.append(container)
        body_list.controls = rows
        with open("/tmp/debug_records.txt", "a") as f:
            f.write(f"[DEBUG] body_list now has {len(rows)} rows\n")
            f.flush()

        total_records = len(records)
        if isinstance(filtered, list):
            counter_label.value = f"Показано: {len(filtered)} / {total_records}"
        else:
            counter_label.value = f"Всего записей: {total_records}"

        # Перед первым page.update() контролы ещё не привязаны — Flet
        # печатает "Control must be added to the page first". Поэтому
        # точечные .update() делаем ТОЛЬКО когда панель уже в дереве.
        # Исключение: body_list — его нужно обновить, иначе строки не появятся.
        _safe_update(body_list)
        if state_holder.get("mounted"):
            _safe_update(counter_label)

    def _populate_editor(record: list[str]) -> None:
        for idx in range(_TOTAL_FIELDS):
            entry = field_entries[idx]
            entry.value = record[idx] if idx < len(record) else ""
            # Подсветка проблемных файлов задания (балл = 0) — как в tk.
            if idx in _IMAGE_FIELD_RANGE:
                task_num = idx - 7
                score_idx = 27 + task_num
                is_zero = False
                if score_idx < len(record):
                    try:
                        is_zero = int(record[score_idx]) == 0
                    except (TypeError, ValueError):
                        is_zero = False
                entry.color = Theme.DANGER if is_zero else Theme.TEXT_PRIMARY
                entry.label_style = ft.TextStyle(
                    size=Theme.SIZE_SMALL,
                    color=Theme.DANGER if is_zero else Theme.TEXT_SECONDARY,
                    weight=ft.FontWeight.BOLD if is_zero else ft.FontWeight.NORMAL,
                )
            if state_holder.get("mounted"):
                _safe_update(entry)

    def _select_record(orig_idx: int) -> None:
        records = state_holder["records"]
        if not isinstance(records, list) or orig_idx < 0 or orig_idx >= len(records):
            return
        state_holder["current_index"] = orig_idx
        _populate_editor(records[orig_idx])
        delete_btn.disabled = False
        block_btn.disabled = False
        save_btn.disabled = False
        cancel_btn.disabled = False
        _safe_update(delete_btn)
        _safe_update(block_btn)
        _safe_update(save_btn)
        _safe_update(cancel_btn)
        _refresh_table()

    # --------------------------------------------------------------- filters
    def _on_apply_filter(_e: ft.ControlEvent | None = None) -> None:
        last_name = (last_name_filter.value or "").strip().lower()
        first_name = (first_name_filter.value or "").strip().lower()
        class_name = (class_filter.value or "").strip().lower()
        records = state_holder["records"]
        if not isinstance(records, list):
            records = []
        matched: list[int] = []
        for idx, r in enumerate(records):
            if last_name and (len(r) <= 4 or last_name not in r[4].lower()):
                continue
            if first_name and (len(r) <= 5 or first_name not in r[5].lower()):
                continue
            if class_name and (len(r) <= 3 or class_name not in r[3].lower()):
                continue
            matched.append(idx)
        state_holder["filtered_indices"] = matched
        _refresh_table()
        if not matched:
            show_snackbar(page, "Записи не найдены", bgcolor=Theme.WARNING)

    def _on_clear_filter(_e: ft.ControlEvent | None = None) -> None:
        last_name_filter.value = ""
        first_name_filter.value = ""
        class_filter.value = ""
        state_holder["filtered_indices"] = None
        _safe_update(last_name_filter)
        _safe_update(first_name_filter)
        _safe_update(class_filter)
        _refresh_table()

    def _reload_from_db(_e: ft.ControlEvent | None = None) -> None:
        records = _read_records(db_path)
        state_holder["records"] = records
        state_holder["filtered_indices"] = None
        state_holder["current_index"] = -1
        state_holder["computer_colors"] = _build_computer_color_map(records)
        # Records полностью перечитаны — сбрасываем кэш, иначе останутся
        # старые ft.Container/Text с orig_idx под старые индексы records.
        _invalidate_row_cache()
        for ent in field_entries:
            ent.value = ""
            _safe_update(ent)
        for btn in (save_btn, delete_btn, block_btn, cancel_btn):
            btn.disabled = True
            _safe_update(btn)
        # Сброс превью.
        preview_image.src_base64 = ""
        preview_image.src = ""
        preview_image.visible = False
        preview_placeholder.value = (
            "Двойной клик на поле задания → просмотр изображения"
        )
        preview_placeholder.visible = True
        send_image_btn.disabled = True
        for ctl in (
            preview_image,
            preview_placeholder,
            send_image_btn,
            correct_label,
            student_answer_label,
            score_label,
        ):
            _safe_update(ctl)
        _refresh_table()
        show_snackbar(
            page,
            f"Перечитано записей: {len(records)}",
            bgcolor=Theme.SUCCESS,
        )

    apply_filter_btn.on_click = _on_apply_filter
    clear_filter_btn.on_click = _on_clear_filter
    refresh_btn.on_click = _reload_from_db
    last_name_filter.on_submit = _on_apply_filter
    first_name_filter.on_submit = _on_apply_filter
    class_filter.on_submit = _on_apply_filter

    # --------------------------------------------------------------- actions
    def _show_cascade_dialog(affected: list[dict]) -> None:
        """Asks: применить ли изменение баллов ко всем найденным записям."""

        def _close(apply_all: bool) -> None:
            close_dialog(page, dialog)
            if apply_all:
                for data in affected:
                    record = data["record"]
                    for ch in data["changes"]:
                        record[ch["idx"]] = ch["val"]
                    _recalculate_row(record)
                state_holder["edited"] = True
                show_snackbar(
                    page,
                    f"Каскад применён к {len(affected)} записи(ям)",
                    bgcolor=Theme.SUCCESS,
                )
                _persist_records()
            else:
                _persist_records()

        rows: list[ft.DataRow] = []
        for data in affected:
            ch_text = ", ".join(f"Зад.{c['num']}→{c['val']}" for c in data["changes"])
            rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(data["name"], size=Theme.SIZE_SMALL)),
                        ft.DataCell(ft.Text(data["class"], size=Theme.SIZE_SMALL)),
                        ft.DataCell(ft.Text(data["date"], size=Theme.SIZE_SMALL)),
                        ft.DataCell(ft.Text(ch_text, size=Theme.SIZE_SMALL)),
                    ]
                )
            )
        cascade_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Ученик", size=Theme.SIZE_SMALL)),
                ft.DataColumn(ft.Text("Класс", size=Theme.SIZE_SMALL)),
                ft.DataColumn(ft.Text("Дата", size=Theme.SIZE_SMALL)),
                ft.DataColumn(ft.Text("Изменения", size=Theme.SIZE_SMALL)),
            ],
            rows=rows,
            heading_row_height=30,
            data_row_min_height=28,
            data_row_max_height=42,
        )
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                f"Найдено {len(affected)} совпадений по ответам",
                size=Theme.SIZE_LARGE,
                weight=ft.FontWeight.BOLD,
            ),
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            "Применить изменение баллов ко всем найденным записям?",
                            size=Theme.SIZE_NORMAL,
                            color=Theme.TEXT_SECONDARY,
                        ),
                        ft.Container(
                            content=ft.Column(
                                [cascade_table],
                                scroll=ft.ScrollMode.AUTO,
                            ),
                            height=320,
                        ),
                    ],
                    spacing=10,
                    tight=True,
                ),
                width=720,
            ),
            actions=[
                ft.OutlinedButton(
                    content=ft.Text(
                        "Только текущая",
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    on_click=lambda _e: _close(False),
                ),
                ft.ElevatedButton(
                    content=ft.Text(
                        "Применить ко всем",
                        color=Theme.TEXT_ON_PRIMARY,
                        weight=ft.FontWeight.W_600,
                        size=Theme.SIZE_NORMAL,
                    ),
                    style=ft.ButtonStyle(
                        bgcolor=Theme.PRIMARY,
                        color=Theme.TEXT_ON_PRIMARY,
                    ),
                    on_click=lambda _e: _close(True),
                ),
            ],
        )
        open_dialog(page, dialog)

    def _persist_records() -> None:
        """Атомарно перезаписывает test_history из ``state_holder['records']``."""
        records = state_holder["records"]
        if not isinstance(records, list):
            return
        try:
            test_history_repo.replace_all_from_legacy_lines(db_path, records)
            state_holder["edited"] = False
            state_holder["computer_colors"] = _build_computer_color_map(records)
            show_snackbar(page, "Записи сохранены", bgcolor=Theme.SUCCESS)
        except Exception as exc:
            show_snackbar(
                page,
                f"Не удалось сохранить записи: {exc}",
                bgcolor=Theme.DANGER,
            )

    def _on_save(_e: ft.ControlEvent | None = None) -> None:
        idx = state_holder["current_index"]
        records = state_holder["records"]
        if not isinstance(idx, int) or idx < 0 or not isinstance(records, list):
            return
        record = records[idx]
        # Каскад: смотрим, поменялись ли баллы 27..36.
        cascade_changes: list[dict] = []
        for i in _SCORE_FIELD_RANGE:
            old_score = record[i] if i < len(record) else "0"
            new_score = field_entries[i].value or "0"
            if old_score != new_score:
                img_idx = i - 20
                ans_idx = i - 10
                cascade_changes.append(
                    {
                        "task_idx": i,
                        "task_num": i - 26,
                        "image": field_entries[img_idx].value or "",
                        "answer": field_entries[ans_idx].value or "",
                        "new_score": new_score,
                    }
                )
        # Применяем все 58 полей.
        for i in range(_TOTAL_FIELDS):
            value = field_entries[i].value or ""
            while len(record) <= i:
                record.append("")
            record[i] = value
        _recalculate_row(record)
        state_holder["edited"] = True

        # Ищем записи, у которых ``image+answer`` совпали — кандидаты на каскад.
        affected: list[dict] = []
        if cascade_changes:
            for r in records:
                if r is record:
                    continue
                changes_for_r: list[dict] = []
                for c in cascade_changes:
                    task_idx = c["task_idx"]
                    if (
                        len(r) > task_idx
                        and r[task_idx - 20] == c["image"]
                        and r[task_idx - 10] == c["answer"]
                        and r[task_idx] != c["new_score"]
                    ):
                        changes_for_r.append(
                            {
                                "idx": task_idx,
                                "val": c["new_score"],
                                "num": c["task_num"],
                            }
                        )
                if changes_for_r:
                    affected.append(
                        {
                            "record": r,
                            "name": (
                                f"{r[4] if len(r) > 4 else ''} "
                                f"{r[5] if len(r) > 5 else ''}"
                            ),
                            "class": r[3] if len(r) > 3 else "",
                            "date": r[2] if len(r) > 2 else "",
                            "changes": changes_for_r,
                        }
                    )
        # Save изменил или текущую запись, или (при каскаде) ещё несколько —
        # проще всего сбросить кэш целиком (выполняется редко — на клике Ктр+S).
        _invalidate_row_cache()
        _refresh_table()
        if affected:
            _show_cascade_dialog(affected)
        else:
            _persist_records()

    def _on_delete(_e: ft.ControlEvent | None = None) -> None:
        idx = state_holder["current_index"]
        records = state_holder["records"]
        if not isinstance(idx, int) or idx < 0 or not isinstance(records, list):
            return
        del records[idx]
        state_holder["current_index"] = -1
        state_holder["edited"] = True
        # Индексы после idx сдвинулись — кэш orig_idx потерял валидность.
        _invalidate_row_cache()
        for ent in field_entries:
            ent.value = ""
            _safe_update(ent)
        delete_btn.disabled = True
        block_btn.disabled = True
        save_btn.disabled = True
        cancel_btn.disabled = True
        _safe_update(delete_btn)
        _safe_update(block_btn)
        _safe_update(save_btn)
        _safe_update(cancel_btn)
        # Сохраняем удаление сразу, чтобы не потерять при выходе.
        _persist_records()
        _refresh_table()

    def _on_block(_e: ft.ControlEvent | None = None) -> None:
        idx = state_holder["current_index"]
        records = state_holder["records"]
        if not isinstance(idx, int) or idx < 0 or not isinstance(records, list):
            return
        record = records[idx]
        if not record:
            return
        if record[0].startswith("#"):
            record[0] = record[0].lstrip("#")
            show_snackbar(page, "Запись разблокирована", bgcolor=Theme.PRIMARY)
        else:
            record[0] = "#" + record[0]
            show_snackbar(
                page,
                "Запись помечена как подозрительная (исключена из статистики)",
                bgcolor=Theme.WARNING,
            )
        state_holder["edited"] = True
        # variant сменился, base_bg этой строки стал другим (блокировка)
        # — выбрасываем эту строку из кэша, _refresh_table() пересберёт.
        _row_cache.pop(idx, None)
        _populate_editor(record)
        _refresh_table()

    def _on_cancel(_e: ft.ControlEvent | None = None) -> None:
        idx = state_holder["current_index"]
        records = state_holder["records"]
        if not isinstance(idx, int) or idx < 0 or not isinstance(records, list):
            return
        _populate_editor(records[idx])
        save_btn.disabled = True
        cancel_btn.disabled = True
        _safe_update(save_btn)
        _safe_update(cancel_btn)

    save_btn.on_click = _on_save
    delete_btn.on_click = _on_delete
    block_btn.on_click = _on_block
    cancel_btn.on_click = _on_cancel

    # --------------------------------------------------------------- send img
    def _on_send_image(_e: ft.ControlEvent | None = None) -> None:
        idx = state_holder["current_index"]
        records = state_holder["records"]
        image_path = state_holder["current_image_path"]
        if (
            not isinstance(idx, int)
            or idx < 0
            or not isinstance(records, list)
            or not image_path
        ):
            return
        record = records[idx]
        if len(record) < 7:
            return
        class_name = record[3].strip()
        lname = record[4].strip()
        fname = record[5].strip()
        och = record[6].strip()
        student_id = _resolve_student_id(class_name, lname, fname, och)
        if student_id is None:
            show_snackbar(
                page,
                "Не удалось найти ученика в БД",
                bgcolor=Theme.DANGER,
            )
            return
        try:
            task_number = int(state_holder["current_task_number"])
        except (TypeError, ValueError):
            task_number = 0
        relative_path = f"{task_number}/{os.path.basename(str(image_path))}"
        try:
            mgr = MessageManager(db_path)
            mgr.send_message(
                student_id=student_id,
                sender_type="teacher",
                message_text=f"Задание {task_number}",
                task_image=relative_path,
            )
            mgr.send_message(
                student_id=student_id,
                sender_type="teacher",
                message_text=(
                    f"Здравствуй, {fname}. Перерешай это задание и "
                    "отправь мне письмо с новым ответом."
                ),
                task_image=None,
            )
            show_snackbar(
                page,
                f"Изображение отправлено ученику {lname} {fname}",
                bgcolor=Theme.SUCCESS,
            )
        except Exception as exc:
            show_snackbar(
                page,
                f"Ошибка отправки: {exc}",
                bgcolor=Theme.DANGER,
            )

    send_image_btn.on_click = _on_send_image

    # ---------------------------------------------------------------- hotkeys
    def _on_keyboard(e: ft.KeyboardEvent) -> None:
        try:
            key = (e.key or "").upper()
        except Exception:
            key = ""
        if e.ctrl and key == "S":
            if not save_btn.disabled:
                _on_save(None)
            return
        if e.ctrl and key == "F":
            try:
                last_name_filter.focus()
            except Exception:
                pass
            return
        if key == "F5":
            _reload_from_db(None)
            return

    # ``page.on_keyboard_event`` глобальный — ставим guard, чтобы хоткеи
    # НЕ срабатывали, когда пользователь ушёл с панели «Записи» в другой
    # раздел админки (там controls этой панели уже не на странице).
    def _on_keyboard_guarded(e: ft.KeyboardEvent) -> None:
        if not state_holder.get("mounted"):
            return
        _on_keyboard(e)

    page.on_keyboard_event = _on_keyboard_guarded

    # ---------------------------------------------------------------- layout
    # ВАЖНО: до PR #102 layout был ``Column[..., Container(expand=1),
    # Container(expand=1), image_section]`` обёрнутый ещё в Container
    # (expand=True). Когда такой Column оказывается внутри родительского
    # ``Container.content`` (как в admin_view.content_holder), Flet НЕ
    # пробрасывает constraints на expand=1 детей — они получают 0 px,
    # и пользователь видит только action+filter, а таблица/редактор/
    # превью невидимы. Поэтому используем ЯВНЫЕ высоты для секций
    # + ``scroll=AUTO`` на body — компоновка работает в любом окне,
    # даже если admin_view передал нам неограниченную высоту.

    table_section = ft.Container(
        content=table_container,
        height=380,
        padding=ft.padding.only(left=8, right=8, top=4, bottom=4),
    )
    editor_section = ft.Container(
        content=editor_container,
        height=440,
        padding=ft.padding.only(left=8, right=8, top=4, bottom=4),
    )

    body = ft.Column(
        [
            toolbar,
            hint_bar,
            table_section,
            editor_section,
            image_section,
        ],
        spacing=0,
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )

    container = ft.Container(content=body, expand=True, bgcolor=Theme.BG_BASE)

    # Первичный рендер таблицы и счётчика. ``mounted=False`` ещё, поэтому
    # _refresh_table() выставит data_table.rows / counter_label.value, но
    # НЕ позовёт .update() — на этом этапе controls в дерево ещё не
    # вставлены и Flet печатает "Control must be added to the page first".
    _refresh_table()

    # admin_view.select_item() сразу после возврата зовёт
    # content_holder.update(), и наши controls попадают в дерево. Все
    # последующие правки идут из обработчиков (on_click / on_change /
    # on_keyboard) — то есть уже после первого page.update(). Поэтому
    # безопасно поднимаем флаг сразу.
    state_holder["mounted"] = True

    return container
