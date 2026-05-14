"""Навыки ученика — Flet-порт ``app.skills.student_panel.StudentSkillsPanel``.

Порядок работы:

1. Пользователь выбирает класс → фамилию → имя → отчество (4 каскадных
   Dropdown'а) — данные читаются через ``app.skills.reports.SkillReports``
   (тот же источник, что и старый UI, поэтому отчёты идентичны).
2. Кнопка «Показать отчёт» загружает данные навыков ученика и рисует
   таблицу: «Задание | Навык | Приоритет | Прогресс | Статус».
3. Над таблицей — два фильтра (по заданию и по статусу), внизу —
   сводка «Освоено / В процессе / Не начато».
"""
from __future__ import annotations

import os
from typing import Optional

import flet as ft

from fapp import icons
from fapp.theme import Theme
from fapp.state import state
from fapp.views._loading import loading_panel
from fapp.views.stats._form import primary_button, styled_dropdown, styled_option
from fapp.views.stats._radar import (
    group_skills_by_task_type,
    render_skill_radar_png,
)

try:
    from app.skills.reports import SkillReports  # type: ignore[import-untyped]
except Exception:  # pragma: no cover — defensive
    SkillReports = None  # type: ignore[assignment]


_STATUS_COLORS = {
    "Освоен": ("#D1FAE5", "#065F46"),
    "В процессе": ("#FEF3C7", "#92400E"),
    "Не начат": ("#FEE2E2", "#991B1B"),
}
_STATUS_OPTIONS = ["Все", "Освоен", "В процессе", "Не начат"]


def build_student_skills_panel(page: ft.Page) -> ft.Control:
    """Собирает и возвращает контейнер со всей панелью."""

    if SkillReports is None or not state.filepath:
        return _placeholder("Не задан рабочий каталог (set.txt) или недоступен модуль skills.")

    db_path = os.path.join(state.filepath, "database.db")
    if not os.path.exists(db_path):
        return _placeholder(f"Файл БД не найден: {db_path}")

    manager = SkillReports(state.filepath)
    all_classes = manager._read_classes(db_path) or {}

    if not all_classes:
        return _placeholder("В таблице students нет учеников.")

    # ---- состояние локального view ----------------------------------------
    state_holder: dict[str, object] = {
        "report_data": None,
        "task_filter": "Все",
        "status_filter": "Все",
    }

    # ---- 4 каскадных Dropdown ----------------------------------------------
    class_dropdown = styled_dropdown(
        label="Класс",
        value=sorted(all_classes.keys())[0],
        options=[styled_option(k) for k in sorted(all_classes.keys())],
        width=120,
    )
    surname_dropdown = styled_dropdown(
        label="Фамилия",
        options=[],
        width=180,
    )
    name_dropdown = styled_dropdown(
        label="Имя",
        options=[],
        width=160,
    )
    patr_dropdown = styled_dropdown(
        label="Отчество",
        options=[],
        width=180,
    )

    def update_surnames(_e: Optional[ft.ControlEvent] = None) -> None:
        """Перестраивает список фамилий под выбранный класс + сразу
        подставляет первый вариант в surname/name/patr (чтобы экран не
        ломался на пустых дропдаунах)."""
        kl = class_dropdown.value or ""
        surnames = sorted(all_classes.get(kl, {}).keys())
        surname_dropdown.options = [styled_option(s) for s in surnames]
        surname_dropdown.value = surnames[0] if surnames else None
        on_surname_selected(None)

    def on_surname_selected(_e: Optional[ft.ControlEvent] = None) -> None:
        """Подставляет имя и отчество автоматически после выбора фамилии.

        Если у фамилии однозначные ИО — сразу подставляем единственные
        варианты. Если однофамильцы — всё равно ставим первый вариант
        как value (чтобы dropdown'ы были сразу заполнены), оставляя
        возможность переключиться на другого ученика.
        """
        kl = class_dropdown.value or ""
        ln = surname_dropdown.value or ""
        entries = all_classes.get(kl, {}).get(ln, [])
        names = sorted({entry[0] for entry in entries})
        name_dropdown.options = [styled_option(n) for n in names]
        # Автоподстановка: всегда выбираем первое имя из отсортированных.
        name_dropdown.value = names[0] if names else None
        # И подставляем отчество для этого имени.
        on_name_selected(None)

    def on_name_selected(_e: Optional[ft.ControlEvent] = None) -> None:
        kl = class_dropdown.value or ""
        ln = surname_dropdown.value or ""
        fn = name_dropdown.value or ""
        entries = all_classes.get(kl, {}).get(ln, [])
        patrs = sorted({entry[1] for entry in entries if entry[0] == fn})
        patr_dropdown.options = [styled_option(p) for p in patrs]
        # Автоподстановка: всегда берём первое отчество (даже если их несколько).
        patr_dropdown.value = patrs[0] if patrs else None
        page.update()

    # В Flet 0.84+ Dropdown.on_change не существует — присваивание раньше
    # было мертвым кодом (отсюда и претензия «нельзя выбрать имя и отчество
    # после выбора фамилии» — каскад обновления не работал).
    class_dropdown.on_select = update_surnames
    surname_dropdown.on_select = on_surname_selected
    name_dropdown.on_select = on_name_selected

    # ---- область отчёта ----------------------------------------------------
    report_area = ft.Column(
        [_placeholder("Выберите ученика и нажмите «Показать отчёт».")],
        expand=True,
        spacing=8,
        scroll=ft.ScrollMode.AUTO,
    )

    def show_report(_e: ft.ControlEvent) -> None:
        kl = class_dropdown.value or ""
        ln = surname_dropdown.value or ""
        fn = name_dropdown.value or ""
        oc = patr_dropdown.value or ""
        if not all([kl, ln, fn, oc]):
            _set_report(report_area, _placeholder("Выберите ученика полностью."))
            return

        entries = all_classes.get(kl, {}).get(ln, [])
        student_id = next(
            (eid for efn, eoc, eid in entries if efn == fn and eoc == oc), None
        )
        if student_id is None:
            _set_report(report_area, _placeholder("Ученик не найден в БД."))
            return

        _set_report(report_area, loading_panel("Загружаем отчёт...", "Собираем навыки ученика."))
        data = manager._get_report_data(student_id, db_path)
        if not data:
            _set_report(report_area, _placeholder("Данные навыков не найдены."))
            return

        state_holder["report_data"] = data
        state_holder["task_filter"] = "Все"
        state_holder["status_filter"] = "Все"
        _render_report(report_area, data, state_holder, page)

    show_btn = primary_button("Показать отчёт", show_report)

    update_surnames()  # инициализируем фамилии для класса по умолчанию

    filter_bar = ft.Container(
        content=ft.Row(
            [class_dropdown, surname_dropdown, name_dropdown, patr_dropdown, show_btn],
            spacing=12,
            wrap=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.all(12),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
    )

    return ft.Container(
        content=ft.Column([filter_bar, report_area], spacing=0, expand=True),
        bgcolor=Theme.BG_PANEL,
        expand=True,
    )


def _placeholder(text: str) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            [
                ft.Text("Пока нечего показать", size=Theme.SIZE_LARGE, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY, text_align=ft.TextAlign.CENTER),
                ft.Text(text, size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY, text_align=ft.TextAlign.CENTER),
            ],
            spacing=6,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_SUBTLE,
        border=ft.border.all(1, Theme.BORDER),
        border_radius=10,
        alignment=ft.Alignment.CENTER,
        padding=ft.padding.all(40),
    )


def _set_report(holder: ft.Column, *controls: ft.Control) -> None:
    holder.controls = list(controls)
    holder.update()


def _render_report(
    holder: ft.Column,
    data: dict,
    state_holder: dict,
    page: ft.Page,
) -> None:
    """Рисует шапку, фильтры, таблицу и сводку отчёта."""

    skills_dict: dict = data.get("skills", {})
    task_types = sorted({str(v["task_type"]) for v in skills_dict.values()})

    task_filter = styled_dropdown(
        label="Задание",
        value=state_holder["task_filter"],
        options=[styled_option("Все")] + [styled_option(t) for t in task_types],
        width=120,
    )
    status_filter = styled_dropdown(
        label="Статус",
        value=state_holder["status_filter"],
        options=[styled_option(s) for s in _STATUS_OPTIONS],
        width=160,
    )

    table_holder = ft.Container(expand=True)
    summary_text = ft.Text("", size=Theme.SIZE_NORMAL, color=Theme.TEXT_SECONDARY)

    # Состояние сортировки таблицы навыков ученика.
    sort_state: dict[str, object] = {"col": 0, "asc": True}

    # Логический порядок текстовых колонок (приоритет/статус): чем выше
    # значение в словаре — тем «выше» элемент при сортировке по убыванию.
    # Неизвестные значения уезжают в самый конец.
    _PRIORITY_RANK = {"высокий": 3, "средний": 2, "низкий": 1}
    _STATUS_RANK = {"Освоен": 3, "В процессе": 2, "Не начат": 1}

    def _task_type_key(sk: dict) -> tuple:
        """Задание — как правило целое число (1..10). Сначала пробуем
        отсортировать как число, при неудаче — как строку."""
        raw = sk.get("task_type", "")
        try:
            return (0, int(raw))
        except (TypeError, ValueError):
            return (1, str(raw).lower())

    # Ключ-функции для каждой колонки. priority — словесный («высокий»/
    # «средний»/«низкий»), сортируем по рангу, не пытаясь привести к int —
    # иначе ловим «invalid literal for int(): 'высокий'».
    _SORT_KEYS = [
        _task_type_key,
        lambda sk: str(sk["skill_name"]).lower(),
        lambda sk: _PRIORITY_RANK.get(str(sk.get("priority") or "").lower(), 0),
        lambda sk: float(sk.get("percent") or 0.0),
        lambda sk: _STATUS_RANK.get(str(sk.get("status") or ""), 0),
    ]

    def repopulate(_e: Optional[ft.ControlEvent] = None) -> None:
        state_holder["task_filter"] = task_filter.value or "Все"
        state_holder["status_filter"] = status_filter.value or "Все"

        col_idx = int(sort_state["col"])
        asc = bool(sort_state["asc"])

        # Сначала фильтруем, потом сортируем по выбранной колонке.
        filtered = [
            sk for sk in skills_dict.values()
            if (state_holder["task_filter"] == "Все" or str(sk["task_type"]) == state_holder["task_filter"])
            and (state_holder["status_filter"] == "Все" or sk["status"] == state_holder["status_filter"])
        ]
        filtered.sort(key=_SORT_KEYS[col_idx], reverse=not asc)

        rows: list[ft.DataRow] = []
        for sk in filtered:
            bg, fg = _STATUS_COLORS.get(sk["status"], ("#FFFFFF", Theme.TEXT_PRIMARY))
            rows.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(content=ft.Text(str(sk["task_type"]), color=fg)),
                        ft.DataCell(content=ft.Text(str(sk["skill_name"]), color=fg)),
                        ft.DataCell(content=ft.Text(str(sk["priority"]), color=fg)),
                        ft.DataCell(content=ft.Text(f"{sk['percent']:.0f}%", color=fg)),
                        ft.DataCell(content=ft.Text(str(sk["status"]), color=fg)),
                    ],
                    color=bg,
                )
            )

        def on_sort(e: ft.DataColumnSortEvent) -> None:
            sort_state["col"] = e.column_index
            sort_state["asc"] = e.ascending
            repopulate()

        column_titles = ("Задание", "Навык", "Приоритет", "Прогресс", "Статус")
        columns = [
            ft.DataColumn(
                label=ft.Text(title, weight=ft.FontWeight.BOLD, color=Theme.TEXT_PRIMARY),
                on_sort=on_sort,
                # Числовая колонка только «Прогресс» (idx=3). «Приоритет»
                # (idx=2) визуально текстовый — «высокий»/«средний»/«низкий»;
                # сортируется по рангу, но выравнивание оставляем по левому
                # краю.
                numeric=(i == 3),
            )
            for i, title in enumerate(column_titles)
        ]
        table = ft.DataTable(
            columns=columns,
            rows=rows,
            heading_row_color=Theme.BG_SUBTLE,
            heading_text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD),
            data_text_style=ft.TextStyle(color=Theme.TEXT_PRIMARY, size=Theme.SIZE_NORMAL),
            data_row_max_height=44,
            horizontal_lines=ft.BorderSide(1, Theme.DIVIDER),
            sort_column_index=col_idx,
            sort_ascending=asc,
        )
        table_holder.content = ft.Column(
            [table],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        total = len(skills_dict)
        mastered = sum(1 for s in skills_dict.values() if s["status"] == "Освоен")
        inprog = sum(1 for s in skills_dict.values() if s["status"] == "В процессе")
        summary_text.value = (
            f"Показано: {len(rows)} из {total}  ·  "
            f"Освоено: {mastered}  ·  В процессе: {inprog}  ·  "
            f"Не начато: {total - mastered - inprog}"
        )
        page.update()

    task_filter.on_select = repopulate
    status_filter.on_select = repopulate

    # ---- режим отображения: «table» или «graphs» -------------------------
    # В легаси была кнопка «Графики» / «К таблице» в шапке отчёта (см.
    # ``app/skills/student_panel.py::_show_graphs_view`` /
    # ``_show_table_view``). Воспроизводим этот UX 1:1.
    view_mode: dict[str, str] = {"mode": "table"}

    toggle_button = ft.FilledTonalButton(
        content=ft.Text("Графики", color=Theme.TEXT_ON_PRIMARY,
                        weight=ft.FontWeight.W_600),
        icon=icons.SHOW_CHART,
        icon_color=Theme.TEXT_ON_PRIMARY,
        style=ft.ButtonStyle(
            bgcolor={
                ft.ControlState.DEFAULT: Theme.PRIMARY,
                ft.ControlState.HOVERED: Theme.PRIMARY_HOVER,
            },
        ),
    )

    header = ft.Container(
        content=ft.Row(
            [
                ft.Text(
                    f"{data['lname']} {data['fname']} {data['och']}",
                    size=Theme.SIZE_LARGE,
                    weight=ft.FontWeight.BOLD,
                    color=Theme.TEXT_PRIMARY,
                    expand=True,
                ),
                toggle_button,
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        bgcolor=Theme.BG_PANEL,
        border=ft.border.only(bottom=ft.BorderSide(1, Theme.BORDER)),
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
    )
    filter_row = ft.Container(
        content=ft.Row(
            [task_filter, status_filter],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
        bgcolor=Theme.BG_CARD,
    )
    summary_box = ft.Container(
        content=summary_text,
        padding=ft.padding.symmetric(horizontal=12, vertical=8),
    )

    # Контейнер «графики» собирается лениво — при первом переключении.
    graphs_holder = ft.Container(visible=False)

    def _build_graphs_view() -> ft.Control:
        """Список полярных диаграмм навыков по каждому типу задания.

        В легаси: для каждого ``task_type`` строится своя radar; навыки
        с ``percent == 0`` исключаются (иначе паутинка «вырождается»).
        """
        tasks = group_skills_by_task_type(skills_dict.values())

        cards: list[ft.Control] = []
        for t_type in sorted(tasks.keys(), key=lambda x: (0, int(x)) if str(x).isdigit() else (1, str(x))):
            skills_list = [s for s in tasks[t_type] if (s.get("percent") or 0) != 0]
            if not skills_list:
                continue
            try:
                png = render_skill_radar_png(task_type=t_type, skills=skills_list)
            except Exception as exc:  # pragma: no cover — defensive
                cards.append(ft.Text(
                    f"Не удалось построить диаграмму для задания {t_type}: {exc}",
                    color=Theme.DANGER,
                ))
                continue
            cards.append(
                ft.Container(
                    # В Flet 0.84+ у ``ft.Image`` параметра ``src_base64`` нет —
                    # ``src`` объявлен как ``Union[str, bytes]``, и бинарные
                    # PNG-байты передаются напрямую.
                    content=ft.Image(src=png, fit=ft.BoxFit.CONTAIN),
                    padding=ft.padding.all(8),
                    alignment=ft.Alignment.CENTER,
                )
            )

        if not cards:
            return ft.Container(
                content=ft.Text(
                    "Нет данных для построения диаграмм "
                    "(все навыки с прогрессом 0%).",
                    color=Theme.TEXT_MUTED,
                    size=Theme.SIZE_NORMAL,
                ),
                alignment=ft.Alignment.CENTER,
                padding=ft.padding.all(40),
            )
        # Не ListView и не Column(scroll=AUTO) — внешний ``report_area``
        # уже сам ``Column(scroll=AUTO)``, нам только разложить картинки
        # вертикально. Двойной scroll=AUTO в unbounded-контексте Flet
        # ломает layout (та же грабля, что в time_check.py).
        return ft.Column(controls=cards, spacing=12)

    def _set_button_label(text: str, icon) -> None:
        toggle_button.content = ft.Text(
            text, color=Theme.TEXT_ON_PRIMARY, weight=ft.FontWeight.W_600,
        )
        toggle_button.icon = icon

    def set_mode(mode: str) -> None:
        view_mode["mode"] = mode
        if mode == "graphs":
            # Лениво строим — это рендер 1..10 PNG-полярников.
            graphs_holder.content = loading_panel("Строим графики...", "Рендерим radar-диаграммы навыков.")
            graphs_holder.visible = True
            filter_row.visible = False
            table_holder.visible = False
            summary_box.visible = False
            page.update()
            graphs_holder.content = _build_graphs_view()
            _set_button_label("К таблице", icons.TABLE_CHART)
        else:
            graphs_holder.visible = False
            filter_row.visible = True
            table_holder.visible = True
            summary_box.visible = True
            _set_button_label("Графики", icons.SHOW_CHART)
        page.update()

    def on_toggle(_e: ft.ControlEvent) -> None:
        set_mode("graphs" if view_mode["mode"] == "table" else "table")

    toggle_button.on_click = on_toggle

    holder.controls = [
        header,
        filter_row,
        table_holder,
        summary_box,
        graphs_holder,
    ]
    repopulate()
