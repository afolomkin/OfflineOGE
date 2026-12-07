"""Генерация интерактивных HTML-графиков статистики навыков (Plotly).

Модуль чистый: ни GUI-библиотек, ни ``app.ui``, ни ``app._deps``.
Данные, подписи, цвета и порядок построения перенесены из удалённого
редактора навыков без изменений — изменился только способ доставки
результата: функция возвращает путь к файлу, а решение об открытии браузера
принимает UI.

Публичный фасад:

* :func:`build_chart` — построить график и вернуть путь к HTML.
* :func:`available_chart_types` — коды поддерживаемых визуализаций.

Ошибки входа (нет ``skill_stats.json``, пустой список заданий, неизвестный
тип графика) поднимают :class:`ChartError` с русским текстом — вызывающий
код показывает его своим диалогом.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import webbrowser

import plotly.graph_objects as go
from plotly.offline import plot
from plotly.subplots import make_subplots


class ChartError(RuntimeError):
    """Ожидаемая ошибка построения графика (показывается пользователю)."""


# ---------------------------------------------------------------------------
# Пути
# ---------------------------------------------------------------------------

def chart_output_dir() -> str:
    """Каталог для HTML-графиков редактора навыков.

    Файл пишется не относительным путём (он зависел от рабочего каталога
    процесса), а в пользовательский каталог приложения рядом с кэшем графиков.
    """
    base = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("APPDATA")
        or tempfile.gettempdir()
    )
    return os.path.join(base, "OfflineOGE", "charts")


def chart_output_path(filename: str) -> str:
    """Абсолютный путь для HTML-файла графика."""
    return os.path.join(chart_output_dir(), os.path.basename(filename))


def skill_stats_path() -> str:
    """Единый путь к ``skill_stats.json`` (общий с Qt-редактором).

    Dev: рядом с исходниками пакета (``app/skill_stats.json``).
    Frozen: рядом с ``.exe`` — ``__file__`` внутри PyInstaller указывает во
    временный каталог распаковки, который удаляется при выходе.
    """
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, "skill_stats.json")


# ---------------------------------------------------------------------------
# Палитра (снятые значения удалённой легаси-темы; импортировать её нельзя —
# она тянула GUI-стек)
# ---------------------------------------------------------------------------

FONT_FAMILY_UI = "Segoe UI"

COLORS = {
    "solved": "#107C10",
    "not_solved": "#D13438",
    "partial": "#f59e0b",
    "primary": "#0078D4",
    "secondary": "#8b5cf6",
    "accent": "#f59e0b",
    "success": "#107C10",
    "danger": "#D13438",
    "warning": "#f59e0b",
    "info": "#0078D4",
    "task_colors": [
        "#0078D4",
        "#8b5cf6",
        "#ec4899",
        "#f59e0b",
        "#107C10",
        "#06b6d4",
        "#6366f1",
        "#f97316",
        "#84cc16",
        "#14b8a6",
    ],
    "success_gradient": ["#fef3c7", "#fde68a", "#fbbf24", "#f59e0b"],
    "fail_gradient": ["#fee2e2", "#fca5a5", "#f87171", "#D13438"],
}

PRIMARY = COLORS["primary"]
SUCCESS = COLORS["success"]
DANGER = COLORS["danger"]


# ---------------------------------------------------------------------------
# SQLite: схема и справочник навыков
# ---------------------------------------------------------------------------

def init_db(db_path: str) -> sqlite3.Connection:
    """Открыть базу и создать/дополнить схему навыков."""
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS skills (
            skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_type INTEGER NOT NULL,
            skill_name TEXT UNIQUE NOT NULL,
            priority TEXT DEFAULT 'средний'
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS task_skills (
            task_id TEXT NOT NULL,
            skill_id INTEGER NOT NULL,
            weight REAL NOT NULL,
            PRIMARY KEY (task_id, skill_id),
            FOREIGN KEY (skill_id) REFERENCES skills(skill_id)
        )
    """)
    conn.commit()
    ensure_reference_priority(conn)
    return conn


def ensure_reference_priority(conn: sqlite3.Connection) -> None:
    """Гарантирует колонку ``reference_priority`` у микронавыков.

    Колонки нет — добавляем и заполняем из текущего ``priority``: у каждого
    навыка всегда есть «эталонный» приоритет, даже если база создавалась
    старой версией приложения.
    """
    cur = conn.cursor()
    existing = {row[1] for row in cur.execute("PRAGMA table_info(skills)").fetchall()}
    if "reference_priority" not in existing:
        cur.execute(
            "ALTER TABLE skills ADD COLUMN reference_priority TEXT DEFAULT 'средний'"
        )
        cur.execute(
            "UPDATE skills SET reference_priority = priority "
            "WHERE reference_priority IS NULL"
        )
        conn.commit()


def get_skill_name_by_id(conn: sqlite3.Connection, skill_id) -> str:
    """Название навыка по ID (пустая строка, если навыка нет)."""
    row = conn.execute(
        "SELECT skill_name FROM skills WHERE skill_id = ?", (skill_id,)
    ).fetchone()
    return row[0] if row else ""


def get_skill_task_type(conn: sqlite3.Connection, skill_id):
    """``task_type`` навыка (0, если навыка нет)."""
    row = conn.execute(
        "SELECT task_type FROM skills WHERE skill_id = ?", (skill_id,)
    ).fetchone()
    return row[0] if row else 0


def has_image_association(conn: sqlite3.Connection, skill_id) -> bool:
    """Есть ли у навыка привязка к заданию."""
    task_type = get_skill_task_type(conn, skill_id)
    return task_type is not None and task_type != 0


# ---------------------------------------------------------------------------
# Подготовка данных
# ---------------------------------------------------------------------------

def load_statistics(stats_path: str) -> dict:
    """Прочитать ``skill_stats.json``.

    Формат: ``{"<task_type>": {"<skill_id>": [решано, не решано]}}``.
    """
    if not os.path.isfile(stats_path):
        raise ChartError(
            "Файл статистики не найден:\n"
            f"{stats_path}\n\n"
            "Сначала выполните расчёт статистики навыков."
        )
    try:
        with open(stats_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        raise ChartError(f"Не удалось загрузить статистику: {exc}") from exc


def normalize_task_types(task_types) -> list[int]:
    """Привести выбранные задания к int и отсортировать по номеру.

    Порядок нужен стабильный: его используют все графики, а ``multi_donut``
    и ``summary_dashboard`` берут «первые N» из списка.
    """
    numbers: list[int] = []
    for value in task_types or ():
        try:
            numbers.append(int(str(value).strip()))
        except (TypeError, ValueError) as exc:
            raise ChartError(f"Некорректный номер задания: {value!r}") from exc
    # Старый Tk-диалог отдавал номера по возрастанию; Qt-диалог — в порядке
    # профиля. Сортировка делает результат независимым от порядка чекбоксов.
    return sorted(set(numbers))


def _collect_skills(data: dict, task_types: list[int], db_path: str):
    """Навыки, у которых есть привязка к заданию, и их названия."""
    all_skills: set[str] = set()
    for task_type in task_types:
        if str(task_type) in data:
            all_skills.update(data[str(task_type)].keys())

    try:
        if os.path.isfile(db_path):
            from app.core.db_pool import read_connection

            with read_connection(db_path, timeout=5.0) as conn:
                # Только SELECT: база справочника может быть эталонной копией.
                rows = conn.execute(
                    "SELECT skill_id, skill_name FROM skills "
                    "WHERE task_type IS NOT NULL AND task_type != 0"
                ).fetchall()
            skill_names = {}
            for sid, name in rows:
                key = str(sid)
                if key in all_skills:
                    skill_names[key] = name if name else f"Навык {key}"
        else:
            # Нет справочника — не фильтруем и не падаем: график строится по
            # идентификаторам из статистики.
            skill_names = {s: f"Навык {s}" for s in sorted(all_skills)}
    except sqlite3.Error:
        skill_names = {s: f"Навык {s}" for s in sorted(all_skills)}

    return sorted(skill_names), skill_names


# ---------------------------------------------------------------------------
# Графики
# ---------------------------------------------------------------------------

def _create_sunburst_hierarchy(
    data, task_types, skills, skill_names, show_percent=True
):
    """Sunburst: иерархия заданий и навыков."""
    labels = ["Все задания"]
    parents = [""]
    values = []
    colors = []

    total_all = 0

    for task_type in sorted(task_types):
        if str(task_type) not in data:
            continue

        task_total = sum(v[0] + v[1] for v in data[str(task_type)].values())
        if task_total == 0:
            continue

        labels.append(f"Задание {task_type}")
        parents.append("Все задания")
        values.append(task_total)
        colors.append(
            COLORS["task_colors"][(task_type - 1) % len(COLORS["task_colors"])]
        )
        total_all += task_total

        for skill_id in sorted(data[str(task_type)].keys()):
            skill_data = data[str(task_type)][skill_id]
            skill_total = skill_data[0] + skill_data[1]
            if skill_total == 0:
                continue

            skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
            labels.append(f"{skill_name}")
            parents.append(f"Задание {task_type}")
            values.append(skill_total)

            success_rate = skill_data[0] / skill_total if skill_total > 0 else 0
            if success_rate >= 0.75:
                colors.append(SUCCESS)
            elif success_rate >= 0.5:
                colors.append("#f59e0b")
            else:
                colors.append(DANGER)

    values.insert(0, total_all)
    colors.insert(0, PRIMARY)

    fig = go.Figure(
        go.Sunburst(
            labels=labels,
            parents=parents,
            values=values,
            marker=dict(colors=colors),
            branchvalues="total",
            insidetextorientation="radial",
            textfont=dict(size=11, color="white"),
            hovertemplate="<b>%{label}</b><br>Всего: %{value}<br>Процент от родителя: %{percentParent}<extra></extra>",
        )
    )

    fig.update_layout(
        title=dict(
            text="ИЕРАРХИЯ: Задания -> Навыки<br><sup>Цвет навыка = успешность (Зелёный >75% Жёлтый 50-75% Красный <50%)</sup>",
            x=0.5,
            font=dict(size=18, family=FONT_FAMILY_UI),
        ),
        margin=dict(t=80, l=0, r=0, b=0),
        paper_bgcolor="white",
        plot_bgcolor="white",
    )

    return fig


def _create_sunburst_success(data, task_types, skills, skill_names, show_percent=True):
    """Sunburst: структура решено/не решено."""
    labels = ["Все данные"]
    parents = [""]
    values = []
    colors = []

    total_solved = 0
    total_not_solved = 0

    for task_type in sorted(task_types):
        if str(task_type) not in data:
            continue

        task_solved = sum(v[0] for v in data[str(task_type)].values())
        task_not_solved = sum(v[1] for v in data[str(task_type)].values())

        if task_solved + task_not_solved == 0:
            continue

        labels.append(f"Задание {task_type}")
        parents.append("Все данные")
        values.append(task_solved + task_not_solved)
        colors.append(
            COLORS["task_colors"][(task_type - 1) % len(COLORS["task_colors"])]
        )

        total_solved += task_solved
        total_not_solved += task_not_solved

        if task_solved > 0:
            labels.append(f"Решено")
            parents.append(f"Задание {task_type}")
            values.append(task_solved)
            colors.append(SUCCESS)

            for skill_id in sorted(data[str(task_type)].keys()):
                skill_solved = data[str(task_type)][skill_id][0]
                if skill_solved > 0:
                    skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                    labels.append(f"{skill_name}")
                    parents.append(f"Решено")
                    values.append(skill_solved)
                    colors.append("#34d399")

        if task_not_solved > 0:
            labels.append(f"Не решено")
            parents.append(f"Задание {task_type}")
            values.append(task_not_solved)
            colors.append(DANGER)

            for skill_id in sorted(data[str(task_type)].keys()):
                skill_not_solved = data[str(task_type)][skill_id][1]
                if skill_not_solved > 0:
                    skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
                    labels.append(f"{skill_name}")
                    parents.append(f"Не решено")
                    values.append(skill_not_solved)
                    colors.append("#f87171")

    values.insert(0, total_solved + total_not_solved)
    colors.insert(0, "#60a5fa")

    fig = go.Figure(
        go.Sunburst(
            labels=labels,
            parents=parents,
            values=values,
            marker=dict(colors=colors),
            branchvalues="total",
            insidetextorientation="radial",
            textfont=dict(size=11, color="white"),
            hovertemplate="<b>%{label}</b><br>Количество: %{value}<extra></extra>",
        )
    )

    fig.update_layout(
        title=dict(
            text="СТРУКТУРА: Решено vs Не решено<br><sup>Зелёный = решено, Красный = не решено</sup>",
            x=0.5,
            font=dict(size=18, family=FONT_FAMILY_UI),
        ),
        margin=dict(t=80, l=0, r=0, b=0),
        paper_bgcolor="white",
        plot_bgcolor="white",
    )

    return fig


def _create_multi_donut(data, task_types, skills, skill_names, show_percent=True):
    """Multi-Donut: многоуровневые кольца навыков."""
    fig = make_subplots(
        rows=2,
        cols=2,
        specs=[
            [{"type": "domain"}, {"type": "domain"}],
            [{"type": "domain"}, {"type": "domain"}],
        ],
        subplot_titles=[f"Задание {t}" for t in task_types[:4]],
    )

    positions = [(1, 1), (1, 2), (2, 1), (2, 2)]

    for idx, task_type in enumerate(task_types[:4]):
        if str(task_type) not in data:
            continue

        row, col = positions[idx]
        labels = []
        values = []
        colors_list = []

        for skill_id in sorted(data[str(task_type)].keys()):
            skill_data = data[str(task_type)][skill_id]
            total = skill_data[0] + skill_data[1]
            if total == 0:
                continue

            skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")[:20]
            success_rate = skill_data[0] / total if total > 0 else 0

            labels.append(f"{skill_name}")
            values.append(total)

            if success_rate >= 0.75:
                colors_list.append(SUCCESS)
            elif success_rate >= 0.5:
                colors_list.append("#f59e0b")
            else:
                colors_list.append(DANGER)

        if labels:
            fig.add_trace(
                go.Pie(
                    labels=labels,
                    values=values,
                    marker=dict(colors=colors_list),
                    hole=0.6,
                    textinfo="percent",
                    insidetextorientation="radial",
                    hovertemplate="<b>%{label}</b><br>Всего: %{value}<extra></extra>",
                ),
                row=row,
                col=col,
            )

    fig.update_layout(
        title=dict(
            text="МНОГОУРОВНЕВЫЕ КОЛЬЦА: Навыки по заданиям<br><sup>Зелёный >75% Жёлтый 50-75% Красный <50%</sup>",
            x=0.5,
            font=dict(size=18),
        ),
        height=700,
        showlegend=False,
        paper_bgcolor="white",
        plot_bgcolor="white",
    )

    return fig


def _create_skills_heatmap(data, task_types, skills, skill_names, show_percent=True):
    """Тепловая карта навыков по заданиям."""
    z_values = []
    y_labels = []

    for skill in skills:
        row = []
        skill_name = skill_names.get(str(skill), f"Навык {skill}")

        for task_type in sorted(task_types):
            if str(task_type) in data and str(skill) in data[str(task_type)]:
                skill_data = data[str(task_type)][str(skill)]
                total = skill_data[0] + skill_data[1]

                if show_percent and total > 0:
                    percent = (skill_data[0] / total) * 100
                    row.append(round(percent, 1))
                else:
                    row.append(skill_data[0])
            else:
                row.append(0)

        y_labels.append(skill_name[:30])
        z_values.append(row)

    x_labels = [f"З{t}" for t in sorted(task_types)]

    fig = go.Figure(
        data=go.Heatmap(
            z=z_values,
            x=x_labels,
            y=y_labels,
            colorscale="RdYlGn",
            zmin=0,
            zmax=100 if show_percent else None,
            showscale=True,
            text=z_values,
            texttemplate="%{text:.0f}%" if show_percent else "%{text}",
            textfont={"size": 10, "color": "black"},
            hovertemplate="<b>%{y}</b><br>%{x}<br>Значение: %{z:.1f}"
            + ("%" if show_percent else "")
            + "<extra></extra>",
        )
    )

    fig.update_layout(
        title=dict(
            text="ТЕПЛОВАЯ КАРТА: Успешность навыков по заданиям<br><sup>Зелёный = высокая успешность, Красный = низкая</sup>",
            x=0.5,
            font=dict(size=16),
        ),
        xaxis_title="Задания",
        yaxis_title="Навыки",
        height=500 + len(skills) * 25,
        template="plotly_white",
        margin=dict(l=200, r=60, t=80, b=60),
    )

    return fig


def _create_progress_bars(data, task_types, skills, skill_names, show_percent=True):
    """Progress bars: успешность навыков по заданиям."""
    rows = len(task_types)
    # plotly требует vertical_spacing <= 1/(rows-1): при 8+ заданиях
    # фиксированные 0.15 роняли построение ValueError.
    spacing = 0.15 if rows < 2 else min(0.15, 0.999 / (rows - 1))
    fig = make_subplots(
        rows=rows,
        cols=1,
        subplot_titles=[f"Задание {t}" for t in task_types],
        vertical_spacing=spacing,
    )

    for idx, task_type in enumerate(task_types, 1):
        if str(task_type) not in data:
            continue

        y_labels = []
        x_values = []
        colors_list = []

        for skill_id in sorted(data[str(task_type)].keys()):
            skill_data = data[str(task_type)][skill_id]
            total = skill_data[0] + skill_data[1]
            if total == 0:
                continue

            skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")[:40]
            success_rate = (skill_data[0] / total * 100) if total > 0 else 0

            y_labels.append(skill_name)
            x_values.append(round(success_rate, 1))

            if success_rate >= 75:
                colors_list.append(SUCCESS)
            elif success_rate >= 50:
                colors_list.append("#f59e0b")
            else:
                colors_list.append(DANGER)

        if y_labels:
            fig.add_trace(
                go.Bar(
                    x=x_values,
                    y=y_labels,
                    marker=dict(color=colors_list),
                    orientation="h",
                    text=[f"{v}%" for v in x_values],
                    textposition="outside",
                    hovertemplate="<b>%{y}</b><br>Успешность: %{x:.1f}%<extra></extra>",
                    name=f"Задание {task_type}",
                ),
                row=idx,
                col=1,
            )

    fig.update_layout(
        title=dict(
            text="ПРОГРЕСС: Успешность навыков по заданиям<br><sup>Зелёный >75% Жёлтый 50-75% Красный <50%</sup>",
            x=0.5,
            font=dict(size=16),
        ),
        showlegend=False,
        height=400 + len(task_types) * 200,
        template="plotly_white",
        paper_bgcolor="white",
        plot_bgcolor="white",
        xaxis=dict(range=[0, 100], tickformat=".0f%"),
        margin=dict(l=200, r=60, t=80, b=60),
    )

    for i in range(1, len(task_types) + 1):
        fig.update_xaxes(title_text="Успешность, %", row=i, col=1, range=[0, 100])

    return fig


def _create_radar_success(data, task_types, skills, skill_names, show_percent=True):
    """Radar chart: успешность по навыкам."""
    fig = go.Figure()

    skill_labels = [skill_names.get(str(s), f"Навык {s}")[:20] for s in skills]

    for task_type in task_types:
        if str(task_type) not in data:
            continue

        values = []
        for skill in skills:
            if str(skill) in data[str(task_type)]:
                skill_data = data[str(task_type)][str(skill)]
                total = skill_data[0] + skill_data[1]
                percent = (skill_data[0] / total * 100) if total > 0 else 0
                values.append(percent)
            else:
                values.append(0)

        values.append(values[0])
        skill_labels_closed = skill_labels + [skill_labels[0]]

        fig.add_trace(
            go.Scatterpolar(
                r=values,
                theta=skill_labels_closed,
                fill="toself",
                name=f"Задание {task_type}",
                line=dict(
                    color=COLORS["task_colors"][
                        (task_type - 1) % len(COLORS["task_colors"])
                    ],
                    width=2,
                ),
                opacity=0.7,
            )
        )

    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 100], tickformat=".0f%")),
        showlegend=True,
        title=dict(text="RADAR: Успешность по навыкам", x=0.5, font=dict(size=16)),
        height=600,
        template="plotly_white",
    )

    return fig


def _create_treemap_skills(data, task_types, skills, skill_names, show_percent=True):
    """Treemap: иерархия заданий и навыков."""
    labels = []
    parents = []
    values = []
    colors = []

    labels.append("Все задания")
    parents.append("")
    values.append(0)
    colors.append("#f1f5f9")

    for task_type in sorted(task_types):
        if str(task_type) not in data:
            continue

        task_total = sum(v[0] + v[1] for v in data[str(task_type)].values())
        if task_total == 0:
            continue

        labels.append(f"Задание {task_type}")
        parents.append("Все задания")
        values.append(task_total)
        colors.append(
            COLORS["task_colors"][(task_type - 1) % len(COLORS["task_colors"])]
        )

        for skill_id in sorted(data[str(task_type)].keys()):
            skill_data = data[str(task_type)][skill_id]
            total = skill_data[0] + skill_data[1]
            if total == 0:
                continue

            skill_name = skill_names.get(str(skill_id), f"Навык {skill_id}")
            success_rate = skill_data[0] / total if total > 0 else 0

            labels.append(f"{skill_name}")
            parents.append(f"Задание {task_type}")
            values.append(total)

            if success_rate >= 0.75:
                colors.append(SUCCESS)
            elif success_rate >= 0.5:
                colors.append("#f59e0b")
            else:
                colors.append(DANGER)

    fig = go.Figure(
        go.Treemap(
            labels=labels,
            parents=parents,
            values=values,
            marker=dict(colors=colors),
            textinfo="label+value+percent parent",
            hovertemplate="<b>%{label}</b><br>Всего: %{value}<br>Процент: %{percentParent}<extra></extra>",
        )
    )

    fig.update_layout(
        title=dict(
            text="📦 TREEMAP: Иерархия заданий и навыков<br><sup>Размер = количество, Цвет = успешность</sup>",
            x=0.5,
            font=dict(size=16),
        ),
        margin=dict(t=60, l=0, r=0, b=0),
    )

    return fig


def _create_summary_dashboard_new(
    data, task_types, skills, skill_names, show_percent=True
):
    """Сводная панель с несколькими визуализациями."""
    fig = make_subplots(
        rows=2,
        cols=2,
        specs=[
            [{"type": "sunburst"}, {"type": "bar"}],
            [{"type": "heatmap"}, {"type": "indicator"}],
        ],
        subplot_titles=(
            "Sunburst иерархия",
            "Топ навыков",
            "Тепловая карта",
            "Общая успешность",
        ),
    )

    sb_labels = ["Все"]
    sb_parents = [""]
    sb_values = []
    sb_colors = [PRIMARY]
    total_all = 0

    for task_type in task_types[:3]:
        if str(task_type) not in data:
            continue

        task_total = sum(v[0] + v[1] for v in data[str(task_type)].values())
        if task_total == 0:
            continue

        sb_labels.append(f"З{task_type}")
        sb_parents.append("Все")
        sb_values.append(task_total)
        sb_colors.append(
            COLORS["task_colors"][(task_type - 1) % len(COLORS["task_colors"])]
        )
        total_all += task_total

    sb_values.insert(0, total_all)

    fig.add_trace(
        go.Sunburst(
            labels=sb_labels,
            parents=sb_parents,
            values=sb_values,
            marker=dict(colors=sb_colors),
            branchvalues="total",
            insidetextorientation="radial",
            textfont=dict(size=9),
            hoverinfo="label+value+percent parent",
        ),
        row=1,
        col=1,
    )

    skill_success = {}
    for skill in skills:
        total_solved = 0
        total_all = 0
        for task_type in task_types:
            if str(task_type) in data and str(skill) in data[str(task_type)]:
                total_solved += data[str(task_type)][str(skill)][0]
                total_all += (
                    data[str(task_type)][str(skill)][0]
                    + data[str(task_type)][str(skill)][1]
                )

        if total_all > 0:
            skill_success[skill] = (total_solved / total_all) * 100

    sorted_skills = sorted(skill_success.items(), key=lambda x: x[1], reverse=True)[:5]
    skill_labels = [skill_names.get(str(k), f"Навык {k}")[:20] for k, v in sorted_skills]
    skill_values = [v for k, v in sorted_skills]
    skill_colors = [
        SUCCESS if v >= 75 else "#f59e0b" if v >= 50 else DANGER for v in skill_values
    ]

    fig.add_trace(
        go.Bar(
            x=skill_labels,
            y=skill_values,
            marker=dict(color=skill_colors),
            text=[f"{v:.1f}%" for v in skill_values],
            textposition="outside",
            hovertemplate="<b>%{x}</b><br>Успешность: %{y:.1f}%<extra></extra>",
        ),
        row=1,
        col=2,
    )

    if skills and task_types:
        heatmap_data = []
        y_labels = []
        for skill in skills[:5]:
            row = []
            for task_type in task_types[:4]:
                if str(task_type) in data and str(skill) in data[str(task_type)]:
                    skill_data = data[str(task_type)][str(skill)]
                    total = skill_data[0] + skill_data[1]
                    percent = (skill_data[0] / total * 100) if total > 0 else 0
                    row.append(round(percent, 1))
                else:
                    row.append(0)
            heatmap_data.append(row)
            y_labels.append(skill_names.get(str(skill), f"Навык {skill}")[:20])

        x_labels = [f"З{t}" for t in task_types[:4]]

        fig.add_trace(
            go.Heatmap(
                z=heatmap_data,
                x=x_labels,
                y=y_labels,
                colorscale="RdYlGn",
                zmin=0,
                zmax=100,
                showscale=False,
                text=heatmap_data,
                texttemplate="%{text:.0f}%",
                textfont={"size": 9},
                hoverinfo="x+y+z",
            ),
            row=2,
            col=1,
        )

    total_solved_all = 0
    total_all_all = 0
    for task_type in task_types:
        if str(task_type) in data:
            for skill_data in data[str(task_type)].values():
                total_solved_all += skill_data[0]
                total_all_all += skill_data[0] + skill_data[1]

    overall_percent = (
        (total_solved_all / total_all_all * 100) if total_all_all > 0 else 0
    )

    fig.add_trace(
        go.Indicator(
            mode="gauge+number",
            value=overall_percent,
            title={"text": "Успешность<br>всех заданий"},
            gauge={
                "axis": {"range": [None, 100]},
                "bar": {
                    "color": SUCCESS
                    if overall_percent >= 75
                    else "#f59e0b"
                    if overall_percent >= 50
                    else DANGER
                },
                "steps": [
                    {"range": [0, 50], "color": "#fee2e2"},
                    {"range": [50, 75], "color": "#fef3c7"},
                    {"range": [75, 100], "color": "#d1fae5"},
                ],
                "threshold": {
                    "line": {"color": DANGER, "width": 4},
                    "thickness": 0.75,
                    "value": 50,
                },
            },
        ),
        row=2,
        col=2,
    )

    fig.update_layout(
        title=dict(
            text="СВОДНАЯ ПАНЕЛЬ АНАЛИЗА НАВЫКОВ",
            x=0.5,
            font=dict(size=20, family=FONT_FAMILY_UI),
        ),
        height=800,
        showlegend=False,
        template="plotly_white",
        paper_bgcolor="white",
        plot_bgcolor="white",
        margin=dict(t=100, l=40, r=40, b=40),
    )

    fig.update_xaxes(title_text="Навыки", row=1, col=2)
    fig.update_yaxes(title_text="Успешность, %", row=1, col=2, range=[0, 100])

    return fig


#: код визуализации -> (построитель, имя HTML-файла)
CHART_BUILDERS = {
    "sunburst_hierarchy": (_create_sunburst_hierarchy, "sunburst_hierarchy.html"),
    "sunburst_success": (_create_sunburst_success, "sunburst_success.html"),
    "multi_donut": (_create_multi_donut, "multi_donut.html"),
    "skills_heatmap": (_create_skills_heatmap, "skills_heatmap.html"),
    "progress_bars": (_create_progress_bars, "progress_bars.html"),
    "radar_success": (_create_radar_success, "radar_success.html"),
    "treemap_skills": (_create_treemap_skills, "treemap_skills.html"),
    "summary_dashboard": (_create_summary_dashboard_new, "summary_dashboard_new.html"),
}


def available_chart_types() -> tuple[str, ...]:
    """Коды визуализаций, которые умеет строить этот модуль."""
    return tuple(CHART_BUILDERS)


# ---------------------------------------------------------------------------
# Фасад
# ---------------------------------------------------------------------------

def build_figure(
    base_path: str,
    task_types,
    viz_type: str,
    show_percent: bool = True,
    stats_path: str | None = None,
):
    """Собрать ``plotly``-фигуру без записи на диск.

    ``base_path`` — каталог с ``database.db`` (справочник навыков).
    ``stats_path`` — путь к ``skill_stats.json``; по умолчанию общий
    :func:`skill_stats_path`.
    """
    numbers = normalize_task_types(task_types)
    if not numbers:
        raise ChartError("Выберите хотя бы одно задание для построения графика")
    if viz_type not in CHART_BUILDERS:
        raise ChartError(f"Неизвестный тип графика: {viz_type!r}")

    data = load_statistics(stats_path or skill_stats_path())
    db_path = os.path.join(base_path or "", "database.db")
    skills, skill_names = _collect_skills(data, numbers, db_path)

    if not skills or not any(str(t) in data for t in numbers):
        raise ChartError(
            "По выбранным заданиям нет данных в статистике.\n"
            "Пересчитайте статистику навыков и попробуйте снова."
        )

    builder, _filename = CHART_BUILDERS[viz_type]
    return builder(data, numbers, skills, skill_names, show_percent)


def save_html(fig, filename: str, open_in_browser: bool = False) -> str:
    """Записать фигуру в HTML и вернуть абсолютный путь."""
    path = chart_output_path(filename)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        plot(fig, filename=path, auto_open=False, include_plotlyjs="cdn")
    except Exception as exc:
        raise ChartError(f"Не удалось создать график: {exc}") from exc
    if open_in_browser:
        webbrowser.open(path)
    return path


def build_chart(
    base_path: str,
    task_types,
    viz_type: str,
    show_percent: bool = True,
    stats_path: str | None = None,
) -> str:
    """Построить график выбранного типа и вернуть путь к HTML-файлу.

    :param base_path: каталог с ``database.db`` (справочник навыков).
    :param task_types: номера заданий (int или str).
    :param viz_type: код из :func:`available_chart_types`.
    :param show_percent: проценты вместо абсолютных чисел (heatmap).
    :param stats_path: переопределение пути к ``skill_stats.json``.
    :raises ChartError: нет статистики, пустой список заданий, неизвестный тип.
    """
    fig = build_figure(
        base_path, task_types, viz_type, show_percent, stats_path=stats_path
    )
    _builder, filename = CHART_BUILDERS[viz_type]
    return save_html(fig, filename)


def visualize_statistics(
    base_path: str,
    task_types,
    viz_type: str,
    show_percent: bool = True,
    stats_path: str | None = None,
) -> str:
    """Совместимое имя диспетчера, оставленное для старых вызовов (== :func:`build_chart`)."""
    return build_chart(base_path, task_types, viz_type, show_percent, stats_path)
