"""Лепестковые («радар») диаграммы освоения микронавыков.

Один и тот же вид нужен в двух местах: в отчёте «Навыки ученика» (кнопка
«Графики») и в кабинете ученика (кнопка «Лепестковые диаграммы»). Чтобы
рисование не разъезжалось, оно живёт здесь.

На вход приходят пары «название навыка — процент — приоритет», поэтому
модуль не зависит от того, откуда взяты данные: из отчёта статистики или
из профиля кабинета.
"""

from __future__ import annotations

import textwrap

import numpy as np

from PySide6.QtWidgets import QVBoxLayout, QWidget

from app.ui_qt.design.charts import ChartCard, make_figure
from app.ui_qt.stats.common import empty_state
from app.ui_qt.theme import Theme

#: Одна запись диаграммы: (название, процент 0–100, приоритет).
RadarEntry = tuple[str, int, str]


def _clean_entries(entries) -> list[tuple[str, int, str]]:
    """Сортирует навыки и убирает нулевые: без прогресса луч не нужен."""
    prepared: list[tuple[str, int, str]] = []
    for name, percent, priority in entries:
        try:
            value = int(percent)
        except (TypeError, ValueError):
            value = 0
        if value <= 0:
            continue
        prepared.append((str(name or ""), max(0, min(100, value)), str(priority or "")))
    prepared.sort(key=lambda item: item[0])
    return prepared


def build_radar_card(
    task_type: int,
    entries,
    *,
    canvas_height: int = 480,
) -> ChartCard | None:
    """Строит карточку с радаром по одному номеру задания.

    ``None`` — если у номера нет ни одного навыка с ненулевым прогрессом:
    пустой радар только сбивает с толку.
    """
    items = _clean_entries(entries)
    if not items:
        return None

    labels = [textwrap.fill(name, width=18) for name, _percent, _prio in items]
    values = [percent for _name, percent, _prio in items]
    num_vars = len(labels)
    angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
    plot_values = values + values[:1]
    plot_angles = angles + angles[:1]

    fig, canvas = make_figure()
    fig.set_size_inches(7, 4.8)
    ax = fig.add_subplot(111, polar=True)
    ax.fill(plot_angles, plot_values, color=Theme.PRIMARY, alpha=0.25)
    ax.plot(plot_angles, plot_values, color=Theme.PRIMARY, linewidth=2)
    ax.set_xticks(angles)
    ax.set_xticklabels(labels, fontsize=9)
    for index, label_obj in enumerate(ax.get_xticklabels()):
        priority = items[index][2].lower()
        if "высок" in priority:
            label_obj.set_color(Theme.DANGER)
            label_obj.set_fontweight("bold")
        else:
            label_obj.set_color(Theme.TEXT_SECONDARY)
    ax.set_ylim(0, 100)
    ax.set_yticks([25, 50, 75, 100])
    ax.set_yticklabels(["25%", "50%", "75%", "100%"], fontsize=8)
    ax.tick_params(pad=14)
    ax.grid(True, alpha=0.6, linewidth=0.8)
    fig.subplots_adjust(left=0.16, right=0.84, top=0.86, bottom=0.14)

    card = ChartCard(
        f"Задание {task_type}",
        "fa5s.chart-pie",
        f"{len(items)} навыков",
    )
    card.addWidget(canvas)
    canvas.setFixedHeight(canvas_height)
    return card


def fill_radar_layout(layout: QVBoxLayout, groups, *, canvas_height: int = 480) -> int:
    """Заполняет layout карточками радаров.

    ``groups`` — последовательность ``(номер задания, записи)``. Возвращает
    число добавленных карточек; если их нет, показывает пояснение.
    """
    added = 0
    for task_type, entries in groups:
        card = build_radar_card(
            int(task_type), entries, canvas_height=canvas_height
        )
        if card is None:
            continue
        layout.addWidget(card)
        added += 1
    if not added:
        layout.addWidget(
            empty_state("Нет навыков с ненулевым прогрессом")
        )
    layout.addStretch(1)
    return added


__all__ = ["RadarEntry", "build_radar_card", "fill_radar_layout"]
