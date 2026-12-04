"""Тепловые карты статистики в стиле «Карта проблем».

Один помощник на все страницы: матрица «доля ошибок» (0 — всё верно,
1 — всё неверно) превращается в сглаженную карту ``YlOrRd`` с цветовой
шкалой. Стиль совпадает с картой ошибок на странице «Статистика по
заданиям», поэтому новые карты не выбиваются из интерфейса.
"""

from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter

from matplotlib import colormaps

from app.ui_qt.design.charts import make_figure, polish_axes
from app.ui_qt.theme import Theme


def heatmap_canvas(
    matrix,
    *,
    xticklabels: list[str],
    yticklabels: list[str],
    colorbar_label: str = "Концентрация ошибок",
    smooth: bool = True,
    annotate: bool = False,
    fig_width: float = 11.0,
    row_height: float = 0.27,
    min_height: float = 3.6,
    sigma: tuple[float, float] = (0.8, 0.5),
):
    """Рисует матрицу ошибок и возвращает ``(figure, canvas, height_px)``.

    ``matrix`` — двумерный массив долей ошибок от 0 до 1; ``NaN`` означает
    «нет данных» и закрашивается фоном карточки. При ``smooth=True`` матрица
    размывается гауссом, как в «Карте проблем»; ``sigma`` задаёт силу
    размытия по строкам и столбцам. ``annotate`` подписывает клетки
    процентами — полезно, когда строк и столбцов немного.
    """
    raw = np.asarray(matrix, dtype=float)
    if raw.ndim != 2:
        raise ValueError("heatmap matrix must be two-dimensional")

    rows, cols = raw.shape
    missing = np.isnan(raw)
    data = raw.copy()
    if smooth and rows and cols:
        if missing.any():
            # Пропуски заполняем средним по столбцу, иначе гаусс размазал бы
            # дырки в тёмные пятна. После сглаживания маска вернётся.
            column_means = np.nanmean(data, axis=0)
            column_means = np.where(np.isnan(column_means), 0.5, column_means)
            row_idx, col_idx = np.where(missing)
            data[row_idx, col_idx] = column_means[col_idx]
        data = gaussian_filter(data, sigma=sigma, mode="nearest")

    shown = np.ma.array(data, mask=missing) if missing.any() else data

    fig, canvas = make_figure()
    height = max(min_height, rows * row_height + 1.4)
    fig.set_size_inches(fig_width, height)
    ax = fig.add_subplot(111)

    cmap = colormaps["YlOrRd"].copy()
    cmap.set_bad(Theme.BG_CARD)
    image = ax.imshow(
        shown,
        aspect="auto",
        cmap=cmap,
        vmin=0.0,
        vmax=1.0,
        interpolation="bicubic" if smooth else "nearest",
    )

    ax.set_xticks(range(len(xticklabels)))
    ax.set_xticklabels(xticklabels, fontsize=8)
    ax.set_yticks(range(len(yticklabels)))
    ax.set_yticklabels(yticklabels, fontsize=8)

    if annotate and rows * cols <= 400:
        for row in range(rows):
            for col in range(cols):
                value = raw[row, col]
                if np.isnan(value):
                    continue
                ax.text(
                    col,
                    row,
                    f"{value * 100:.0f}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if value >= 0.55 else Theme.TEXT_PRIMARY,
                )

    if not smooth:
        # Тонкая сетка отделяет клетки: без неё соседние проценты сливаются.
        ax.set_xticks(np.arange(-0.5, cols, 1), minor=True)
        ax.set_yticks(np.arange(-0.5, rows, 1), minor=True)
        ax.grid(which="minor", color=Theme.BG_PANEL, linewidth=1.2)
        ax.tick_params(which="minor", bottom=False, left=False)

    polish_axes(ax, grid_axis="")
    colorbar = fig.colorbar(image, ax=ax, label=colorbar_label, pad=0.02)
    colorbar.outline.set_edgecolor(Theme.BORDER)

    max_label = max((len(label) for label in yticklabels), default=4)
    left = min(0.30, 0.04 + max_label * 0.007)
    fig.subplots_adjust(left=left, right=0.90, top=0.97, bottom=0.10)

    return fig, canvas, int(height * 100) + 40


def short_fio(fio: str) -> str:
    """«Иванов Иван Иванович» → «Иванов И.И.» для подписи строки."""
    parts = [part for part in str(fio or "").split() if part]
    if not parts:
        return "—"
    if len(parts) == 1:
        return parts[0]
    initials = "".join(f"{part[0]}." for part in parts[1:3])
    return f"{parts[0]} {initials}"


__all__ = ["heatmap_canvas", "short_fio"]
