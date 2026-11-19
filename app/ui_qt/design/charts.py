"""Единый вид графиков matplotlib: canvas, карточка, оси и пустые состояния."""

from __future__ import annotations

import matplotlib
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui_qt.theme import Theme

#: Запасная палитра, если тема ещё не инициализирована. Рабочие цвета берутся
#: из ``Theme.CHART_PALETTE``: в тёмной теме они насыщеннее.
CHART_COLORS = (
    "#2563EB",
    "#0EA5E9",
    "#10B981",
    "#F59E0B",
    "#8B5CF6",
    "#F97316",
    "#E11D48",
    "#64748B",
    "#14B8A6",
    "#6366F1",
)


def configure_matplotlib() -> None:
    matplotlib.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
            "font.size": 9,
            "axes.edgecolor": Theme.TEXT_MUTED,
            "axes.labelcolor": Theme.TEXT_SECONDARY,
            "xtick.color": Theme.TEXT_SECONDARY,
            "ytick.color": Theme.TEXT_SECONDARY,
            "grid.color": Theme.DIVIDER,
            "grid.linewidth": 0.8,
            "figure.facecolor": Theme.BG_PANEL,
            "axes.facecolor": Theme.BG_PANEL,
            "text.color": Theme.TEXT_PRIMARY,
        }
    )


def chart_color(index: int) -> str:
    """Цвет палитры активной темы: в тёмной теме оттенки насыщеннее."""
    palette = Theme.CHART_PALETTE or CHART_COLORS
    return palette[index % len(palette)]


def gradient_barh(
    ax,
    positions,
    widths,
    *,
    height: float = 0.66,
    colors=(),
    darken: float = 0.3,
    alpha: float = 1.0,
    zorder: float = 2.0,
):
    """Горизонтальные столбики с градиентом «тёмный край → базовый цвет».

    Палитра остаётся прежней, но у каждого столбика появляется объём и
    контраст. Возвращает прямоугольники — у них те же ``get_width`` /
    ``get_y`` / ``get_height``, что и у ``ax.barh``, поэтому подписи
    значений ставятся без изменений.
    """
    bars = []
    for y, width, color in zip(positions, widths, colors):
        width = float(width)
        if width <= 0:
            continue
        rect = Rectangle(
            (0.0, float(y) - height / 2.0),
            width,
            height,
            facecolor="none",
            edgecolor="none",
            zorder=zorder,
        )
        ax.add_patch(rect)

        base = np.array(to_rgb(color))
        start = base * max(0.0, 1.0 - darken)
        cmap = LinearSegmentedColormap.from_list("barGradient", [start, base])
        gradient = np.linspace(0.0, 1.0, 256).reshape(1, -1)
        image = ax.imshow(
            gradient,
            extent=(0.0, width, y - height / 2.0, y + height / 2.0),
            origin="lower",
            aspect="auto",
            cmap=cmap,
            interpolation="bilinear",
            alpha=alpha,
            zorder=zorder,
        )
        image.set_clip_path(rect)
        bars.append(rect)
    return bars


class ChartCanvas(FigureCanvasQTAgg):
    """Canvas для встраивания в Qt без Tk-бэкенда."""

    def __init__(self, fig: Figure, expanding: bool = False) -> None:
        super().__init__(fig)
        policy = QSizePolicy.Expanding
        vertical = QSizePolicy.Expanding if expanding else QSizePolicy.Fixed
        self.setSizePolicy(policy, vertical)
        self.setStyleSheet("background: transparent;")

    def wheelEvent(self, event) -> None:  # noqa: N802
        """Прокручивает родительскую область вместо перехвата колеса.

        Matplotlib принимает wheel-события на canvas, из-за чего графики
        внутри QScrollArea перестают листаться. Передаём событие viewport
        ближайшей прокручиваемой области.
        """
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QAbstractScrollArea):
            parent = parent.parentWidget()
        if parent is None:
            event.ignore()
            return
        QApplication.sendEvent(parent.viewport(), event)


def make_figure(
    dpi: int = 100, expanding: bool = False
) -> tuple[Figure, ChartCanvas]:
    fig = Figure(dpi=dpi, facecolor=Theme.BG_PANEL)
    return fig, ChartCanvas(fig, expanding=expanding)


#: Потолок ширины заголовка в шапке карточки: дальше текст переносится.
_HEADER_TEXT_CAP = 240


def _fit_header_label(label: QLabel, text: str, cap: int = _HEADER_TEXT_CAP) -> None:
    """Не даёт короткому заголовку переноситься из-за узкого sizeHint.

    ``QLabel`` с ``wordWrap`` сообщает заниженную ширину, поэтому текст в
    шапке графика ломался на две строки даже при свободном месте.
    Минимальная ширина по фактической строке (с потолком) убирает это,
    но не мешает переносу длинных названий на узких карточках.
    """
    label.ensurePolished()
    width = label.fontMetrics().horizontalAdvance(text)
    label.setMinimumWidth(min(width + 4, cap))


class ChartCard(QFrame):
    """Карточка графика: мягкая тень, полупрозрачный canvas и шапка."""

    def __init__(
        self,
        title: str,
        icon: str | None = None,
        subtitle: str = "",
        parent: QWidget | None = None,
        *,
        elevated: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("chartCard")
        self.setStyleSheet(
            f"""
            QFrame#chartCard {{
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 1,
                    stop: 0 {Theme.BG_PANEL},
                    stop: 0.58 {Theme.BG_PANEL},
                    stop: 1 {Theme.BG_PANEL_SOFT}
                );
                border: 1px solid {Theme.BORDER};
                border-radius: {Theme.RADIUS_LG + 2}px;
            }}
            """
        )
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        if elevated:
            self.enable_shadow()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(0)

        header = QFrame()
        # Минимум, а не фикс: длинный заголовок переносится на вторую строку,
        # и при жёстких 44 px нижняя строка («…теория по классам») обрезалась.
        header.setMinimumHeight(44)
        header.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        header.setStyleSheet(
            "background: transparent; border: none;"
            f"border-bottom: 1px solid {Theme.BORDER};"
        )
        head = QHBoxLayout(header)
        head.setContentsMargins(14, 0, 14, 0)
        head.setSpacing(8)
        if icon:
            icon_box = QLabel()
            icon_box.setFixedSize(26, 26)
            icon_box.setAlignment(Qt.AlignCenter)
            icon_box.setStyleSheet(
                f"background-color: {Theme.PRIMARY_LIGHT};"
                "border: none; border-radius: 8px;"
            )
            try:
                import qtawesome as qta

                icon_box.setPixmap(
                    qta.icon(icon, color=Theme.PRIMARY).pixmap(13, 13)
                )
            except Exception:
                pass
            head.addWidget(icon_box)
        title_label = QLabel(title)
        # Заголовок не должен задавать минимальную ширину карточки: на
        # узких экранах длинные названия переносятся, а не режут сетку.
        title_label.setWordWrap(True)
        title_label.setMinimumWidth(0)
        title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        title_label.setStyleSheet(
            f"color: {Theme.TEXT_PRIMARY}; font-size: 13px; font-weight: 600;"
            "background: transparent;"
        )
        _fit_header_label(title_label, title)
        # Длинный заголовок переносится на вторую строку: держим под неё
        # место в шапке, иначе последняя строка («…по классам») обрезалась.
        # Проверяем не длиной строки, а реальной высотой при предельной
        # ширине: у разных шрифтов и масштабов экрана она разная.
        one_line = title_label.fontMetrics().height()
        wrapped = title_label.heightForWidth(max(1, title_label.minimumWidth()))
        if wrapped > one_line:
            header.setMinimumHeight(max(44, wrapped + 10))
        # Метка забирает свободную ширину шапки: при 519 px название
        # «Динамика: тесты по дням, теория по классам» встаёт в одну строку,
        # а переносится только на действительно узких карточках.
        head.addWidget(title_label, 1)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setWordWrap(True)
            subtitle_label.setMinimumWidth(0)
            subtitle_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            subtitle_label.setStyleSheet(
                f"color: {Theme.TEXT_MUTED}; font-size: 11px; background: transparent;"
            )
            _fit_header_label(subtitle_label, subtitle)
            head.addWidget(subtitle_label)
        head.addStretch()
        layout.addWidget(header)
        self._layout = layout

    def enable_shadow(
        self, blur: int = 24, offset_y: int = 5, alpha: int = 28
    ) -> None:
        """Мягкая статичная тень: один эффект на карточку, без анимации."""
        effect = QGraphicsDropShadowEffect(self)
        effect.setBlurRadius(blur)
        effect.setOffset(0, offset_y)
        effect.setColor(QColor(15, 23, 42, alpha))
        self.setGraphicsEffect(effect)

    def addWidget(self, widget: QWidget, stretch: int = 1) -> None:  # noqa: N802
        self._layout.addWidget(widget, stretch)

    def addLayout(self, layout, stretch: int = 0) -> None:  # noqa: N802
        self._layout.addLayout(layout, stretch)

    def set_empty(self, text: str = "Нет данных за выбранный период") -> None:
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet(
            f"color: {Theme.TEXT_TERTIARY}; font-size: 13px;"
            "background: transparent; padding: 20px;"
        )
        self._layout.addWidget(label, 1)


def polish_axes(
    ax,
    *,
    grid_axis: str = "y",
    labelsize: int = 9,
    left_spine: bool = False,
) -> None:
    ax.set_axisbelow(True)
    if grid_axis in ("x", "y", "both"):
        ax.grid(True, axis=grid_axis, alpha=0.7, linewidth=0.8, color=Theme.DIVIDER)
    else:
        ax.grid(False)
    ax.tick_params(labelsize=labelsize, length=0, pad=6)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_visible(left_spine)
    if left_spine:
        ax.spines["left"].set_color(Theme.BORDER)
    ax.spines["bottom"].set_color(Theme.TEXT_MUTED)
    ax.spines["bottom"].set_linewidth(1.0)


def truncate_label(text: str, limit: int = 22) -> str:
    text = str(text)
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "…"


def show_empty(ax, text: str = "Нет данных") -> None:
    ax.clear()
    ax.set_facecolor("none")
    ax.set_axis_off()
    ax.text(
        0.5,
        0.5,
        text,
        ha="center",
        va="center",
        transform=ax.transAxes,
        color=Theme.TEXT_TERTIARY,
        fontsize=11,
    )


def horizontal_bars(
    ax,
    labels: list[str],
    values: list[float],
    *,
    color: str = Theme.PRIMARY,
    value_format: str = "{:.0f}",
    max_labels: int = 12,
    label_limit: int = 26,
) -> None:
    pairs = list(zip(labels, values))[:max_labels]
    if not pairs:
        show_empty(ax)
        return
    labels = [truncate_label(label, label_limit) for label, _ in pairs]
    values = [float(value) for _, value in pairs]
    positions = range(len(pairs))
    bars = ax.barh(positions, values, color=color, height=0.6)
    ax.set_yticks(list(positions))
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    top = max(values) if values else 0
    ax.set_xlim(0, top * 1.18 if top else 1)
    for bar, value in zip(bars, values):
        ax.text(
            bar.get_width() + (top * 0.015 if top else 0.01),
            bar.get_y() + bar.get_height() / 2,
            value_format.format(value),
            va="center",
            fontsize=9,
            color=Theme.TEXT_SECONDARY,
        )
    polish_axes(ax, grid_axis="x")
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="x", labelbottom=False)


configure_matplotlib()


__all__ = [
    "CHART_COLORS",
    "ChartCanvas",
    "ChartCard",
    "chart_color",
    "configure_matplotlib",
    "horizontal_bars",
    "make_figure",
    "polish_axes",
    "show_empty",
    "truncate_label",
]
