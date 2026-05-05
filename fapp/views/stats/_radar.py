"""Полярные («паутинка») диаграммы навыков ученика для Flet-варианта.

В легаси-tk `app/skills/student_panel.py::_show_graphs_view` для каждого
типа задания строилась отдельная radar-диаграмма (matplotlib + polar
projection): радиус — `percent` навыка, метки — название навыка, метки
с приоритетом «высокий» подсвечивались красным жирным.

Flet нативно polar-чарты не умеет, но архитектурная заметка в HISTORY.md
прямо разрешает рендерить «специфичные matplotlib-визуализации»
(heatmap, polar, plotly) в PNG и встраивать как `ft.Image`.

Этот модуль рендерит ровно ту же картинку, что и легаси, но возвращает
байты PNG (или base64-строку) — без зависимости от Tk.
"""
from __future__ import annotations

import base64
import io
import textwrap
from typing import Iterable

import numpy as np

# Принципиально используем backend Agg и Figure напрямую, чтобы:
# (1) не зависеть от Tk (его в Flet-варианте нет);
# (2) не дёргать глобальный `pyplot.figure()`, который держит фигуры в
#     памяти до `plt.close()` — у нас на одного ученика может быть до
#     10 диаграмм, и pyplot-stateful API утечёт.
import matplotlib

matplotlib.use("Agg")  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from fapp.theme import Theme


def render_skill_radar_png(
    *,
    task_type: int | str,
    skills: list[dict],
    figsize: tuple[float, float] = (7.0, 6.0),
    dpi: int = 90,
) -> bytes:
    """Возвращает PNG-байты с radar-диаграммой для одного типа задания.

    Параметры повторяют легаси: оранжево-голубая палитра отсутствует,
    линия и заливка — единый ``Theme.PRIMARY``. Метки навыков с
    приоритетом «высокий» — ``Theme.DANGER`` жирным, остальные — тёмным.

    ``skills`` — список словарей с ключами ``skill_name``, ``percent``,
    ``priority``. Перед вызовом скилы с ``percent == 0`` нужно отфильтровать
    (как в легаси), иначе паутинка получится «плоской» по краям.
    """
    if not skills:
        raise ValueError("skills must not be empty")

    labels = [textwrap.fill(str(s["skill_name"]), width=18) for s in skills]
    values = [float(s["percent"] or 0.0) for s in skills]
    num_vars = len(labels)
    angles = np.linspace(0.0, 2.0 * np.pi, num_vars, endpoint=False).tolist()

    # Замыкаем полигон — повторяем первое значение в конце.
    plot_values = values + values[:1]
    plot_angles = angles + angles[:1]

    fig = Figure(figsize=figsize, dpi=dpi)
    fig.patch.set_facecolor("#F1F5F9")
    ax = fig.add_subplot(111, projection="polar")

    ax.fill(plot_angles, plot_values, color=Theme.PRIMARY, alpha=0.3)
    ax.plot(plot_angles, plot_values, color=Theme.PRIMARY, linewidth=2)
    ax.set_xticks(angles)
    ax.set_xticklabels(labels, fontsize=9)

    # Ровно как в легаси: «высокий» приоритет — красный bold.
    for i, label_obj in enumerate(ax.get_xticklabels()):
        prio = str(skills[i].get("priority") or "").lower()
        if "высок" in prio:
            label_obj.set_color(Theme.DANGER)
            label_obj.set_fontweight("bold")
        else:
            label_obj.set_color("#1E293B")

    ax.set_ylim(0, 100)
    ax.set_yticks([25, 50, 75, 100])
    ax.set_yticklabels(["25%", "50%", "75%", "100%"], color="#94A3B8", size=8)
    ax.set_title(
        f"Задание {task_type}",
        size=14,
        color="#1E293B",
        fontweight="bold",
        pad=30,
    )

    buf = io.BytesIO()
    canvas = FigureCanvasAgg(fig)
    canvas.print_png(buf)
    return buf.getvalue()


def render_skill_radar_b64(**kwargs) -> str:
    """То же, что ``render_skill_radar_png``, но сразу base64.

    Раньше передавалось во Flet через ``ft.Image(src_base64=...)``, но
    в Flet 0.84+ такой kwarg удалён — теперь правильнее использовать
    ``render_skill_radar_png()`` и отдавать байты прямо в ``ft.Image(src=...)``.
    Хелпер оставлен на случай, если кому-то понадобится встраивать PNG
    в HTML/data-URL.
    """
    return base64.b64encode(render_skill_radar_png(**kwargs)).decode("ascii")


def group_skills_by_task_type(skills: Iterable[dict]) -> dict[int, list[dict]]:
    """Группирует словарь навыков по ``task_type`` и сортирует внутри
    каждой группы по ``skill_name``. Зеркало логики легаси."""
    tasks: dict[int, list[dict]] = {}
    for sk in skills:
        t = sk["task_type"]
        tasks.setdefault(t, []).append(sk)
    for t in tasks:
        tasks[t] = sorted(tasks[t], key=lambda x: str(x["skill_name"]))
    return tasks
