"""Подробный разбор результатов «Переноса навыков» для учителя.

Модуль превращает машинный результат расчёта в понятный текст с примерами,
пояснениями терминов и встроенными диаграммами. Возвращает HTML для
``QTextBrowser`` и PNG-изображения (их страница добавляет как ресурсы
документа). Все числа и примеры берутся из текущего результата, поэтому
текст автоматически меняется при смене учебного года.
"""

from __future__ import annotations

import html
import io
import math
import textwrap
from collections import Counter
from typing import Any

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from app.ui_qt.theme import Theme


# ---------------------------------------------------------------------------
# Форматирование
# ---------------------------------------------------------------------------


def _fmt(value, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    text = f"{number:+.{digits}f}" if signed else f"{number:.{digits}f}"
    return text.replace(".", ",").replace("-", "−")


def _fmt_p(value) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    if number < 0.001:
        return "&lt;0,001"
    return f"{number:.3f}".replace(".", ",")


def _fmt_pct(value, digits: int = 1) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number * 100:.{digits}f}".replace(".", ",") + "%"


def _esc(value: Any) -> str:
    return html.escape(str(value or ""))


def _short(text: str, limit: int = 42) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _skill_label(skill_id: Any, name: Any, limit: int | None = None) -> str:
    name_text = _esc(name)
    if limit is not None:
        name_text = _esc(_short(name, limit))
    return f"<b>{_esc(skill_id)}</b> · {name_text}"


# ---------------------------------------------------------------------------
# Диаграммы (matplotlib Agg -> PNG)
# ---------------------------------------------------------------------------


def _new_figure(width: float, height: float) -> tuple[Figure, FigureCanvasAgg]:
    fig = Figure(
        figsize=(width, height),
        dpi=110,
        facecolor=Theme.BG_PANEL,
    )
    canvas = FigureCanvasAgg(fig)
    return fig, canvas


def _to_png(fig: Figure, canvas: FigureCanvasAgg) -> bytes:
    canvas.draw()
    buffer = io.BytesIO()
    fig.savefig(
        buffer,
        format="png",
        dpi=110,
        facecolor=fig.get_facecolor(),
        edgecolor="none",
    )
    return buffer.getvalue()


def _wrap(text: str, width: int) -> str:
    return "\n".join(textwrap.wrap(str(text), width=width)) or ""


def _box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    *,
    face: str | None = None,
    edge: str | None = None,
    title_color: str | None = None,
    title_size: float = 9.0,
    subtitle_size: float = 7.4,
) -> None:
    radius = max(0.5, min(w, h) * 0.16)
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle=f"round,pad=0,rounding_size={radius}",
            linewidth=1.1,
            edgecolor=edge or Theme.BORDER,
            facecolor=face or Theme.BG_PANEL_SOFT,
            zorder=2,
        )
    )
    if subtitle:
        ax.text(
            x + w / 2,
            y + h * 0.64,
            title,
            ha="center",
            va="center",
            fontsize=title_size,
            fontweight="bold",
            color=title_color or Theme.TEXT_PRIMARY,
            zorder=3,
        )
        ax.text(
            x + w / 2,
            y + h * 0.30,
            subtitle,
            ha="center",
            va="center",
            fontsize=subtitle_size,
            color=Theme.TEXT_SECONDARY,
            linespacing=1.25,
            zorder=3,
        )
    else:
        ax.text(
            x + w / 2,
            y + h / 2,
            title,
            ha="center",
            va="center",
            fontsize=title_size,
            fontweight="bold",
            color=title_color or Theme.TEXT_PRIMARY,
            zorder=3,
        )


def _arrow(
    ax,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    color: str | None = None,
    rad: float = 0.0,
    width: float = 1.2,
) -> None:
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle="-|>",
            mutation_scale=11,
            linewidth=width,
            color=color or Theme.PRIMARY,
            connectionstyle=f"arc3,rad={rad}",
            zorder=1,
        )
    )


def _chart_pipeline(result: dict[str, Any]) -> bytes:
    data = result["data"]
    cross = result["cross"]
    stats = cross["stats"]
    longitudinal = result["longitudinal"]
    tests = sum(data.tests_count.values())
    students = len(data.timeline)
    valid = [row for row in longitudinal if row.get("p_a") is not None]
    nominal = [row for row in valid if row["p_a"] < 0.05]
    fdr = [
        row
        for row in valid
        if row.get("q_a") is not None and row["q_a"] < 0.10
    ]
    candidates = len(result["candidates"])
    if len(valid) < len(longitudinal):
        stage4_first = f"{len(valid)} из {len(longitudinal)} направлений"
    else:
        stage4_first = f"{len(valid)} направлений"

    stages = [
        (
            "1. Данные года",
            f"{tests} тестов · {students} учеников",
            f"{stats['included_skills']} навыков в анализе",
        ),
        (
            "2. Все пары навыков",
            f"{stats['pairs']} пар",
            "сырая и частичная r",
        ),
        (
            "3. Без общих заданий",
            f"{stats['novel_pairs']} пар",
            f"→ {candidates} пар-кандидатов",
        ),
        (
            "4. Проверка во времени",
            stage4_first,
            f"p<0,05: {len(nominal)} · q<0,10: {len(fdr)}",
        ),
    ]

    fig, canvas = _new_figure(9.4, 1.9)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 20)
    ax.axis("off")
    n = len(stages)
    left, right, gap = 1.8, 1.8, 2.4
    box_w = (100 - left - right - gap * (n - 1)) / n
    for index, (title, first, second) in enumerate(stages):
        x = left + index * (box_w + gap)
        _box(
            ax,
            x,
            2.6,
            box_w,
            14.8,
            title,
            f"{first}\n{second}",
            edge=Theme.BORDER,
            title_color=Theme.PRIMARY,
            title_size=9.4,
            subtitle_size=7.6,
        )
        if index < n - 1:
            _arrow(
                ax,
                (x + box_w + 0.35, 10.0),
                (x + box_w + gap - 0.35, 10.0),
                color=Theme.TEXT_MUTED,
            )
    return _to_png(fig, canvas)


def _chart_mechanisms() -> bytes:
    fig, canvas = _new_figure(9.4, 2.35)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 30)
    ax.axis("off")

    # Левая панель: механическая связь через общее задание.
    ax.add_patch(
        FancyBboxPatch(
            (1.5, 1.5),
            46.0,
            27.0,
            boxstyle="round,pad=0,rounding_size=2.0",
            linewidth=1.0,
            edgecolor=Theme.BORDER,
            facecolor=Theme.BG_PANEL,
            zorder=0,
        )
    )
    ax.text(
        24.5,
        25.9,
        "Механическая связь: общее задание",
        ha="center",
        va="center",
        fontsize=9.3,
        fontweight="bold",
        color=Theme.WARNING,
    )
    _box(
        ax,
        0 + 15.5,
        16.5,
        18.0,
        6.0,
        "Одно задание",
        face=Theme.WARNING_LIGHT,
        edge=Theme.WARNING,
        title_color=Theme.TEXT_PRIMARY,
        title_size=8.8,
    )
    _box(
        ax,
        6.0,
        7.0,
        17.0,
        5.6,
        "Навык A",
        face=Theme.BG_PANEL_SOFT,
        title_size=8.5,
    )
    _box(
        ax,
        26.0,
        7.0,
        17.0,
        5.6,
        "Навык B",
        face=Theme.BG_PANEL_SOFT,
        title_size=8.5,
    )
    _arrow(ax, (21.0, 16.3), (14.5, 12.8), color=Theme.WARNING)
    _arrow(ax, (28.0, 16.3), (34.5, 12.8), color=Theme.WARNING)
    ax.text(
        24.5,
        3.6,
        "Решил задание → +0,2 к обоим навыкам сразу",
        ha="center",
        va="center",
        fontsize=7.7,
        color=Theme.TEXT_SECONDARY,
    )

    # Правая панель: общая подготовленность.
    ax.add_patch(
        FancyBboxPatch(
            (52.5, 1.5),
            46.0,
            27.0,
            boxstyle="round,pad=0,rounding_size=2.0",
            linewidth=1.0,
            edgecolor=Theme.BORDER,
            facecolor=Theme.BG_PANEL,
            zorder=0,
        )
    )
    ax.text(
        75.5,
        25.9,
        "Общая подготовленность ученика",
        ha="center",
        va="center",
        fontsize=9.3,
        fontweight="bold",
        color=Theme.PRIMARY,
    )
    _box(
        ax,
        66.5,
        16.5,
        18.0,
        6.0,
        "Сильный ученик",
        face=Theme.PRIMARY_LIGHT,
        edge=Theme.PRIMARY,
        title_color=Theme.TEXT_PRIMARY,
        title_size=8.5,
    )
    _box(
        ax,
        57.0,
        7.0,
        17.0,
        5.6,
        "Навык A",
        face=Theme.BG_PANEL_SOFT,
        title_size=8.5,
    )
    _box(
        ax,
        77.0,
        7.0,
        17.0,
        5.6,
        "Навык B",
        face=Theme.BG_PANEL_SOFT,
        title_size=8.5,
    )
    _arrow(ax, (72.0, 16.3), (65.5, 12.8), color=Theme.PRIMARY)
    _arrow(ax, (79.0, 16.3), (85.5, 12.8), color=Theme.PRIMARY)
    ax.text(
        75.5,
        3.6,
        "Решает больше везде — навыки растут вместе",
        ha="center",
        va="center",
        fontsize=7.7,
        color=Theme.TEXT_SECONDARY,
    )
    return _to_png(fig, canvas)


def _chart_correlation_shift(result: dict[str, Any]) -> bytes:
    rows = [
        row
        for row in result["cross"]["pair_rows"]
        if row.get("raw_r") is not None and row.get("partial_r") is not None
    ]
    fig, canvas = _new_figure(9.4, 2.75)
    ax = fig.add_subplot(111)
    if rows:
        raw = np.array([float(row["raw_r"]) for row in rows], dtype=float)
        partial = np.array(
            [float(row["partial_r"]) for row in rows], dtype=float
        )
        bins = np.linspace(-1.0, 1.0, 41)
        ax.hist(
            raw,
            bins=bins,
            color=Theme.TEXT_MUTED,
            alpha=0.55,
            edgecolor="none",
            label=f"Сырая r · среднее {_fmt(raw.mean(), 2, True)}",
        )
        ax.hist(
            partial,
            bins=bins,
            color=Theme.PRIMARY,
            alpha=0.55,
            edgecolor="none",
            label=f"Частичная r · среднее {_fmt(partial.mean(), 2, True)}",
        )
        ax.axvline(
            raw.mean(),
            color=Theme.TEXT_SECONDARY,
            linestyle="--",
            linewidth=1.0,
        )
        ax.axvline(
            partial.mean(),
            color=Theme.PRIMARY,
            linestyle="--",
            linewidth=1.0,
        )
        legend = ax.legend(
            loc="upper left",
            frameon=False,
            fontsize=8,
            handlelength=1.4,
        )
        for text in legend.get_texts():
            text.set_color(Theme.TEXT_SECONDARY)
    else:
        ax.text(
            0.5,
            0.5,
            "Нет пар для построения распределения",
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=9,
            color=Theme.TEXT_TERTIARY,
        )
    ax.set_xlabel("Коэффициент корреляции r", fontsize=8.5)
    ax.set_ylabel("Число пар", fontsize=8.5)
    ax.set_xlim(-1.0, 1.0)
    ax.grid(True, axis="y", alpha=0.6, linewidth=0.7, color=Theme.DIVIDER)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=7.8, length=0, pad=5)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(Theme.TEXT_MUTED)
    fig.subplots_adjust(left=0.09, right=0.98, top=0.95, bottom=0.18)
    return _to_png(fig, canvas)


def _chart_funnel(result: dict[str, Any]) -> bytes:
    stats = result["cross"]["stats"]
    longitudinal = result["longitudinal"]
    valid = [row for row in longitudinal if row.get("p_a") is not None]
    nominal = [row for row in valid if row["p_a"] < 0.05]
    fdr = [
        row
        for row in valid
        if row.get("q_a") is not None and row["q_a"] < 0.10
    ]
    candidates = len(result["candidates"])
    stages = [
        ("Все пары навыков", int(stats["pairs"]), Theme.PRIMARY),
        ("Пары без общих заданий", int(stats["novel_pairs"]), Theme.INFO),
        ("Пары-кандидаты", candidates, Theme.WARNING),
        ("Оценено направлений", len(valid), Theme.TEXT_SECONDARY),
        ("p < 0,05 (номинально)", len(nominal), Theme.WARNING),
        ("q < 0,10 (после FDR)", len(fdr), Theme.SUCCESS),
    ]
    counts = [count for _label, count, _color in stages]
    max_count = max(counts) or 1

    fig, canvas = _new_figure(9.4, 2.85)
    ax = fig.add_subplot(111)
    y_positions = np.arange(len(stages), dtype=float)
    for index, (label, count, color) in enumerate(stages):
        width = (
            max(0.04, 0.78 * math.sqrt(count / max_count))
            if count > 0
            else 0.012
        )
        ax.barh(
            y_positions[index],
            width,
            height=0.56,
            color=color,
            alpha=0.82 if count > 0 else 0.35,
            zorder=2,
        )
        ax.text(
            width + 0.025,
            y_positions[index],
            str(count),
            ha="left",
            va="center",
            fontsize=9.5,
            fontweight="bold",
            color=Theme.TEXT_PRIMARY,
            zorder=3,
        )
    ax.set_yticks(y_positions)
    ax.set_yticklabels([label for label, _count, _color in stages], fontsize=8.2)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.0)
    ax.set_xticks([])
    for spine in ("top", "right", "bottom", "left"):
        ax.spines[spine].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=6)
    ax.set_axisbelow(True)
    ax.grid(True, axis="x", alpha=0.4, linewidth=0.7, color=Theme.DIVIDER)
    fig.subplots_adjust(left=0.31, right=0.97, top=0.97, bottom=0.04)
    return _to_png(fig, canvas)


# ---------------------------------------------------------------------------
# HTML-помощники
# ---------------------------------------------------------------------------


def _h2(text: str) -> str:
    return (
        f"<p style='margin:20px 0 6px 0; font-size:16px; font-weight:700;"
        f" color:{Theme.TEXT_PRIMARY};'>{text}</p>"
    )


def _h3(text: str) -> str:
    return (
        f"<p style='margin:12px 0 4px 0; font-size:13.5px; font-weight:700;"
        f" color:{Theme.PRIMARY};'>{text}</p>"
    )


def _p(text: str) -> str:
    return (
        f"<p style='margin:4px 0 6px 0; font-size:13px;"
        f" color:{Theme.TEXT_PRIMARY}; line-height:1.35;'>{text}</p>"
    )


def _small(text: str) -> str:
    return (
        f"<p style='margin:2px 0 8px 0; font-size:11px;"
        f" color:{Theme.TEXT_TERTIARY};'>{text}</p>"
    )


def _ul(items: list[str]) -> str:
    body = "".join(
        f"<li style='margin-bottom:4px; font-size:13px;"
        f" color:{Theme.TEXT_PRIMARY};'>{item}</li>"
        for item in items
    )
    return f"<ul style='margin:4px 0 8px 0; -qt-list-indent:1;'>{body}</ul>"


def _callout(
    title: str,
    body: str,
    *,
    accent: str | None = None,
    bg: str | None = None,
) -> str:
    accent = accent or Theme.PRIMARY
    bg = bg or Theme.BG_PANEL_SOFT
    return (
        f"<table width='100%' cellpadding='9' cellspacing='0' border='0'"
        f" bgcolor='{bg}' style='margin:8px 0 10px 0;'>"
        f"<tr><td style='font-size:13px; color:{Theme.TEXT_PRIMARY};'>"
        f"<p style='margin:0 0 3px 0;'><b style='color:{accent};'>"
        f"{title}</b></p>{body}</td></tr></table>"
    )


def _img(name: str, caption: str, width: int = 860) -> str:
    return (
        f"<p align='center' style='margin:8px 0 2px 0;'>"
        f"<img src='{name}' width='{width}'></p>"
        f"<p align='center' style='margin:0 0 10px 0; font-size:11px;"
        f" color:{Theme.TEXT_TERTIARY};'>{caption}</p>"
    )


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head_cells = "".join(
        f"<td bgcolor='{Theme.BG_PANEL_SOFT}' style='padding:5px 7px;"
        f" color:{Theme.TEXT_SECONDARY}; font-size:11.5px;'>"
        f"<b>{cell}</b></td>"
        for cell in headers
    )
    body_rows: list[str] = []
    for index, row in enumerate(rows):
        bg = Theme.BG_PANEL if index % 2 == 0 else Theme.BG_CARD
        cells = "".join(
            f"<td bgcolor='{bg}' style='padding:5px 7px;"
            f" color:{Theme.TEXT_PRIMARY}; font-size:12px;'>{cell}</td>"
            for cell in row
        )
        body_rows.append(f"<tr>{cells}</tr>")
    return (
        "<table width='100%' cellpadding='0' cellspacing='0' border='0'"
        " style='margin:6px 0 10px 0;'>"
        f"<tr>{head_cells}</tr>{''.join(body_rows)}</table>"
    )


def _direction_cell(row: dict[str, Any] | None) -> str:
    if not row or row.get("p_a") is None:
        return "—"
    beta = row.get("beta_a")
    beta_text = (
        f"{_fmt(float(beta) * 100.0, 2, True)} п.п."
        if beta is not None
        else "—"
    )
    p_text = _fmt_p(row.get("p_a"))
    q_text = _fmt_p(row.get("q_a"))
    return (
        f"β = {beta_text}<br/>p = {p_text}; q = {q_text}"
    )


def _pair_verdict(
    left_row: dict[str, Any] | None, right_row: dict[str, Any] | None
) -> str:
    rows = [row for row in (left_row, right_row) if row and row.get("p_a") is not None]
    if not rows:
        return "не оценено"
    if any(
        row.get("q_a") is not None and row["q_a"] < 0.10 for row in rows
    ):
        return "есть сигнал после FDR"
    if any(row["p_a"] < 0.05 for row in rows):
        return "номинально p&lt;0,05, после FDR — нет"
    return "не подтверждено"


# ---------------------------------------------------------------------------
# Сборка текста
# ---------------------------------------------------------------------------


def build_teacher_report(
    result: dict[str, Any],
    *,
    image_width: int = 860,
) -> tuple[str, dict[str, bytes]]:
    """Возвращает ``(html, images)`` для подробного разбора результатов."""
    data = result["data"]
    cross = result["cross"]
    stats = cross["stats"]
    reconstruction = result["reconstruction"]
    pair_rows = list(cross["pair_rows"])
    candidates = list(result["candidates"])
    longitudinal = list(result["longitudinal"])
    year = _esc(result["year"])

    tests = sum(data.tests_count.values())
    attempts = sum(data.attempts_total.values())
    solved = sum(data.solved_total.values())
    solved_rate = solved / attempts if attempts else 0.0
    students_total = len(data.timeline)
    active_students = stats["active_students"]
    included_skills = stats["included_skills"]
    skills_total = len(data.skills)
    pairs = stats["pairs"]
    novel_pairs = stats["novel_pairs"]
    shared_pairs = max(0, pairs - novel_pairs)
    mechanical_rows = [
        row
        for row in pair_rows
        if row.get("cooc_tasks", 0) > 0
        and row.get("cooc_overlap", 0.0) >= 0.8
    ]
    mechanical_count = len(mechanical_rows)
    valid_rows = [row for row in longitudinal if row.get("p_a") is not None]
    skipped_rows = [row for row in longitudinal if row.get("p_a") is None]
    skipped_by_status = Counter(
        str(row.get("status") or "не оценено") for row in skipped_rows
    )
    skipped_summary = ", ".join(
        f"{status} — {count}"
        for status, count in skipped_by_status.most_common()
    )
    evaluated_label = (
        f"{len(valid_rows)} из {len(longitudinal)}"
        if skipped_rows
        else str(len(valid_rows))
    )
    nominal_rows = [row for row in valid_rows if row["p_a"] < 0.05]
    fdr_rows = [
        row
        for row in valid_rows
        if row.get("q_a") is not None and row["q_a"] < 0.10
    ]
    raw_mean = stats.get("raw_mean")
    partial_mean = stats.get("partial_mean")
    expected_false = 0.05 * len(valid_rows)

    # Примеры из данных.
    top_candidates = sorted(
        [row for row in candidates if row.get("partial_r") is not None],
        key=lambda row: abs(row.get("partial_r") or 0.0),
        reverse=True,
    )
    top_candidate = top_candidates[0] if top_candidates else None
    mechanical_example = (
        max(
            mechanical_rows,
            key=lambda row: (
                row.get("cooc_overlap", 0.0),
                row.get("cooc_tasks", 0),
                row.get("raw_r") or 0.0,
            ),
        )
        if mechanical_rows
        else None
    )
    raw_example = max(
        [row for row in pair_rows if row.get("raw_r") is not None],
        key=lambda row: row.get("raw_r") or -9.0,
        default=None,
    )
    best_nominal = (
        min(nominal_rows, key=lambda row: row["p_a"]) if nominal_rows else None
    )
    best_fdr = (
        min(fdr_rows, key=lambda row: row["q_a"]) if fdr_rows else None
    )
    by_direction = {
        (row["skill_a"], row["skill_b"]): row for row in longitudinal
    }
    leader_pairs = top_candidates[:5]

    images: dict[str, bytes] = {
        "st_pipeline": _chart_pipeline(result),
        "st_mechanisms": _chart_mechanisms(),
        "st_hist": _chart_correlation_shift(result),
        "st_funnel": _chart_funnel(result),
    }

    parts: list[str] = []

    # ------------------------------------------------------------------ Шапка
    parts.append(
        f"<p style='margin:0 0 2px 0; font-size:19px; font-weight:700;"
        f" color:{Theme.TEXT_PRIMARY};'>Подробный разбор результатов</p>"
        f"<p style='margin:0 0 10px 0; font-size:12px;"
        f" color:{Theme.TEXT_TERTIARY};'>Учебный год {year} · текст "
        "объясняет цифры простым языком и обновляется вместе с расчётом. "
        "База только читается.</p>"
    )

    # --------------------------------------------------------- Коротко главное
    if fdr_rows:
        longitudinal_headline = (
            "<b>Продольная проверка: есть направления, прошедшие "
            f"поправку FDR.</b> Оценено направлений: {evaluated_label}; "
            f"номинально p&lt;0,05 — {len(nominal_rows)}; после поправки "
            f"q&lt;0,10 — {len(fdr_rows)}. Это кандидаты для наблюдения, "
            "но один учебный год и адаптивный подбор заданий требуют "
            "осторожности."
        )
    else:
        longitudinal_headline = (
            "<b>Продольная проверка пока не подтверждает перенос.</b> "
            f"Оценено направлений: {evaluated_label}; номинально "
            f"p&lt;0,05 — {len(nominal_rows)}; после поправки на множественные "
            f"сравнения q&lt;0,10 — {len(fdr_rows)}. При "
            f"{len(valid_rows)} проверках около {_fmt(expected_false, 1)} "
            "случайных срабатываний на уровне p&lt;0,05 ожидаются и без "
            "реального переноса."
        )
    headline_items = [
        (
            "<b>Навыки растут вместе, но это в основном общий рост.</b> "
            f"Сырая корреляция в среднем r = {_fmt(raw_mean, 2, True)}: "
            "ученик, который лучше справляется с одним разделом, обычно "
            "сильнее и во многих других. Само по себе это не доказывает "
            "перенос навыков."
        ),
        (
            "<b>Часть связей — чисто механическая.</b> "
            f"У {shared_pairs} пар навыков есть общие задания в банке, "
            f"у {mechanical_count} пар совпадение заданий ≥80%. Одно решённое "
            "задание сразу добавляет баллы обоим навыкам."
        ),
        (
            "<b>После поправки на общую успеваемость связи слабее, но "
            "остаются.</b> Средняя частичная r = "
            f"{_fmt(partial_mean, 2, True)}. Самые сильные пары-кандидаты "
            "без общих заданий — это гипотезы, которые мы проверяем на "
            "истории тестов."
        ),
        longitudinal_headline,
    ]
    if best_nominal is not None:
        beta = best_nominal.get("beta_a")
        beta_text = (
            f"{_fmt(float(beta) * 100.0, 2, True)} п.п."
            if beta is not None
            else "—"
        )
        headline_items.append(
            "<b>Самое заметное номинальное направление:</b> "
            f"{_skill_label(best_nominal['skill_a'], best_nominal['name_a'])} "
            f"→ {_skill_label(best_nominal['skill_b'], best_nominal['name_b'])}: "
            f"β (бета) = {beta_text}, p = {_fmt_p(best_nominal.get('p_a'))}, "
            f"q = {_fmt_p(best_nominal.get('q_a'))}. "
            + (
                "После поправки на число проверок результат не значим."
                if (best_nominal.get("q_a") or 1.0) >= 0.10
                else "Направление прошло поправку на множественные сравнения — "
                "это повод присмотреться, но не доказательство."
            )
        )
    parts.append(
        _callout("Если коротко — главное", _ul(headline_items))
    )

    # ------------------------------------------------------------- Что за числа
    parts.append(_h2("1. Что такое микронавык и откуда взялись числа"))
    parts.append(
        _p(
            f"В справочнике {skills_total} микронавыков — это мелкие умения "
            "внутри типов заданий ОГЭ (например, «пересчёт единиц "
            "информации» или «поиск параметра b»). В анализ попали "
            f"{included_skills} навыков: у каждого есть ненулевое значение "
            f"минимум у 20 учеников, а ученик считается активным, если у "
            f"него не меньше 5 попыток заданий. Всего за год: "
            f"{tests} тестов, {students_total} учеников с тестами "
            f"({active_students} активных), {attempts} попыток заданий, "
            f"из них решено {_fmt_pct(solved_rate)}."
        )
    )
    parts.append(
        _ul(
            [
                "За каждое <b>решённое</b> задание навык, который проверяет "
                "это задание, увеличивается на <b>+0,2</b> (на <b>+0,15</b>, "
                "если задача связана с теорией), но не выше <b>1,0</b>. "
                "Ошибка значение навыка не уменьшает.",
                "Поэтому число навыка — это не оценка «по пятибалльной», "
                "а <b>накопленный счётчик решённых заданий</b> по этому "
                "умению. Значение 0,4 означает «набралось примерно на два "
                "решённых задания».",
                "Если у ученика много решённых заданий, растут почти все "
                "навыки сразу — это и создаёт общий положительный фон "
                "корреляций.",
                (
                    f"<b>Потолок 1,0:</b> "
                    f"{_fmt_pct(stats.get('ceiling_share'))} ненулевых "
                    "значений навыков уже упёрлись в 1,0. Выше расти некуда, "
                    "поэтому различия между сильными учениками по такому "
                    "навыку сглаживаются."
                ),
            ]
        )
    )
    if reconstruction.get("compared_students"):
        parts.append(
            _p(
                "Траектория каждого навыка восстановлена по истории тестов "
                "(кто какое задание решил и когда). Сверка с сохранёнными "
                f"значениями <i>students.skills</i>: точно совпало "
                f"{_fmt_pct(reconstruction.get('exact_share'))}, "
                f"в пределах 0,05 — {_fmt_pct(reconstruction.get('close_share'))} "
                f"(сравнено учеников: {reconstruction.get('compared_students')}, "
                f"среднее расхождение {_fmt(reconstruction.get('mean_abs_diff'), 3)}). "
                "Небольшие расхождения обычно связаны с правками или "
                "удалением старых записей — поэтому в исследовании "
                "используется именно восстановленная история."
            )
        )
    parts.append(
        _img(
            "st_pipeline",
            "Рис. 1. Путь исследования: от истории тестов к проверке "
            "переноса во времени.",
            width=image_width,
        )
    )

    # ---------------------------------------------------------- Как считали
    parts.append(_h2("2. Три шага: от «навыки связаны» к «навык помогает навыку»"))
    parts.append(
        _p(
            "Связь двух навыков можно обнаружить по-разному. Мы "
            "последовательно отсеиваем самые простые объяснения, чтобы "
            "не принять общий рост за настоящее влияние."
        )
    )

    parts.append(_h3("Шаг 1. Сырая корреляция: «ходят вместе?»"))
    parts.append(
        _p(
            "Берём итоговые значения двух навыков у всех активных учеников "
            "и считаем корреляцию r. Она бывает от −1 до +1: чем ближе к +1, "
            "тем чаще высокие значения одного навыка идут вместе с высокими "
            "значениями другого. Сама по себе корреляция не говорит, что "
            "одно <i>вызывает</i> другое: у неё может быть общая причина."
        )
    )
    if raw_example is not None:
        parts.append(
            _p(
                "Пример из данных: "
                f"{_skill_label(raw_example['skill_a'], raw_example['name_a'], 46)} "
                "и "
                f"{_skill_label(raw_example['skill_b'], raw_example['name_b'], 46)} — "
                f"сырая r = {_fmt(raw_example.get('raw_r'), 2, True)}. "
                "Но прежде чем делать выводы, посмотрим, нет ли у пары "
                "общих заданий."
            )
        )
    parts.append(
        _p(
            f"В этом году сырая r в среднем {_fmt(raw_mean, 2, True)} "
            f"(медиана {_fmt(stats.get('raw_median'), 2, True)}); "
            f"сильных пар |r|&gt;0,5 — {stats.get('raw_gt_05', 0)} из {pairs}. "
            "Почти все они положительные — это ожидаемый фон общего роста."
        )
    )

    parts.append(_h3("Шаг 2. Общие задания: механическая связь"))
    parts.append(
        _p(
            "Один и тот же навык может встречаться в разных заданиях, а "
            "одно задание может проверять несколько навыков. Если умение A "
            "и умение B входят в одно задание, то решённое задание "
            "автоматически прибавляет +0,2 обоим. Такая связь называется "
            "<b>механической</b>: она возникает из-за конструкции заданий, "
            "а не потому что один навык «помогает» другому."
        )
    )
    if mechanical_example is not None:
        parts.append(
            _p(
                "Наглядный пример: "
                f"{_skill_label(mechanical_example['skill_a'], mechanical_example['name_a'], 46)} "
                "и "
                f"{_skill_label(mechanical_example['skill_b'], mechanical_example['name_b'], 46)}. "
                f"Общих заданий в банке у пары: "
                f"{mechanical_example.get('cooc_tasks', 0)}, совпадение — "
                f"{_fmt_pct(mechanical_example.get('cooc_overlap'), 0)} заданий "
                f"более мелкого набора, а r = "
                f"{_fmt(mechanical_example.get('raw_r'), 2, True)}. "
                "Это не перенос: просто одно упражнение тренирует сразу "
                "оба навыка."
            )
        )
    parts.append(
        _p(
            f"Всего пар с хотя бы одним общим заданием — {shared_pairs}; "
            f"из них {mechanical_count} пар с совпадением ≥80% (в таблице "
            "они помечены как «механич.»). Пары без общих заданий "
            f"({novel_pairs}) — самые интересные: их связь нельзя объяснить "
            "одним и тем же заданием."
        )
    )

    parts.append(_h3("Шаг 3. Частичная корреляция: убираем общую успеваемость"))
    parts.append(
        _p(
            "Даже если общих заданий нет, два навыка могут расти вместе "
            "просто потому, что один ученик вообще решает больше заданий, "
            "чем другой. Чтобы приглушить этот эффект, мы считаем "
            "<b>частичную корреляцию</b>: из значений навыков мысленно "
            "вычитается общая доля решённых заданий ученика за год. Если "
            "после этого связь сохраняется — это уже более интересный "
            "кандидат для проверки."
        )
    )
    if top_candidate is not None:
        parts.append(
            _p(
                "Лидер кросс-секции: "
                f"{_skill_label(top_candidate['skill_a'], top_candidate['name_a'], 46)} "
                "и "
                f"{_skill_label(top_candidate['skill_b'], top_candidate['name_b'], 46)}. "
                f"Сырая r = {_fmt(top_candidate.get('raw_r'), 2, True)}, "
                f"частичная r = {_fmt(top_candidate.get('partial_r'), 2, True)} "
                f"(проверка по средней успеваемости ученика даёт "
                f"{_fmt(top_candidate.get('partial_r_avg'), 2, True)}). "
                "Связь осталась сильной — значит, пара попадёт в "
                "продольную проверку."
            )
        )
    parts.append(
        _p(
            f"По всем парам поправка сдвигает среднюю связь с "
            f"{_fmt(raw_mean, 2, True)} до {_fmt(partial_mean, 2, True)}; "
            f"пар с |частичной r|&gt;0,5 — {stats.get('partial_gt_05', 0)} "
            f"из {pairs}. Часть связи ушла вместе с общим уровнем "
            "подготовленности, но далеко не вся."
        )
    )
    parts.append(
        _p(
            "На графике видно, как меняется распределение корреляций по "
            "всем парам навыков после этой поправки: серые столбцы — "
            "сырые r, синие — частичные r, пунктирные линии — средние "
            "значения."
        )
    )
    parts.append(
        _img(
            "st_hist",
            "Рис. 2. Распределение сырых и частичных корреляций по всем "
            "парам навыков.",
            width=image_width,
        )
    )
    parts.append(
        _p(
            "Полезно помнить, что у корреляции две разные причины. "
            "Слева — механическая: одно задание требует сразу двух "
            "навыков. Справа — общая подготовленность: сильный ученик "
            "решает больше заданий и подтягивает все навыки. Настоящий "
            "перенос — это третья ситуация: тренировка A улучшает B в "
            "будущем, и её нельзя увидеть в один момент времени."
        )
    )
    parts.append(
        _img(
            "st_mechanisms",
            "Рис. 3. Почему два навыка могут быть связаны, даже если "
            "один не влияет на другой.",
            width=image_width,
        )
    )

    # ------------------------------------------------------- Продольная проверка
    parts.append(
        _h2("3. Продольная проверка: учитываем, что было раньше, а что потом")
    )
    parts.append(
        _p(
            "Кросс-секция смотрит на итоговые значения в конце года — по "
            "ним нельзя понять, что было причиной, а что следствием. "
            "Поэтому для "
            f"{len(candidates)} пар-кандидатов (топ по частичной r) мы "
            "проверяем оба направления: A → B и B → A. Для каждой пары "
            "смотрим на каждую попытку задания B (которое не содержит A): "
            "решал ли ученик раньше задания на навык A?"
        )
    )
    if skipped_rows:
        parts.append(
            _p(
                f"В этом году из {len(longitudinal)} возможных направлений "
                f"модель удалось оценить для {len(valid_rows)}. Остальные "
                f"{len(skipped_rows)} пропущены ({_esc(skipped_summary)}). "
                "Обычно это значит, что в данных года слишком мало "
                "наблюдений: параметров (отдельные ученики, задания и "
                "контроли) больше, чем попыток, и вклад навыка невозможно "
                "надёжно отделить от них. Такие направления не участвуют "
                "в подсчёте p и q — иначе программа выдала бы красивые, "
                "но недостоверные числа."
            )
        )
    parts.append(
        _ul(
            [
                "<b>Модель.</b> Вероятность решить задание B зависит от "
                "числа ранее решённых заданий на A (без B) плюс учитываются "
                "фиксированные различия учеников и заданий, а также общий "
                "объём попыток и решённых заданий ученика.",
                "<b>β (бета, в процентных пунктах — п.п.).</b> На сколько "
                "процентных пунктов меняется вероятность решить B за одно "
                "ранее решённое задание A. Например, β (бета) = +5 п.п. означает: "
                "«на 5 п.п. выше шанс решить B». Это не «пять процентов», "
                "а именно прирост вероятности.",
                "<b>p.</b> Вероятность получить такую связь случайно, если "
                "на самом деле её нет. Ориентир p&lt;0,05 — «необычно "
                "сильная связь», но при множестве проверок случайности "
                "случаются.",
                "<b>q (после поправки FDR).</b> Мы проверяем десятки "
                "направлений одновременно, поэтому часть p&lt;0,05 "
                "появляется просто по везению. Поправка Benjamini–Hochberg "
                "пересчитывает порог: q&lt;0,10 означает, что среди "
                "отобранных результатов доля ложных, скорее всего, не "
                "превысит 10%.",
            ]
        )
    )

    if leader_pairs:
        parts.append(
            _h3("Как закончились лидеры кросс-секции")
        )
        parts.append(
            _p(
                "В таблице — топ-5 пар по частичной корреляции. Для "
                "каждой пары показаны оба направления: β, p и q. Если "
                "перенос реальный и сильный, хотя бы одно направление "
                "должно быть заметным и устойчивым к поправке."
            )
        )
        leader_table_rows: list[list[str]] = []
        for pair in leader_pairs:
            left, right = pair["skill_a"], pair["skill_b"]
            left_row = by_direction.get((left, right))
            right_row = by_direction.get((right, left))
            leader_table_rows.append(
                [
                    f"<b>{_esc(left)} ↔ {_esc(right)}</b><br/>"
                    f"{_esc(_short(pair['name_a'], 30))} ↔ "
                    f"{_esc(_short(pair['name_b'], 30))}",
                    _fmt(pair.get("raw_r"), 2, True),
                    _fmt(pair.get("partial_r"), 2, True),
                    _direction_cell(left_row),
                    _direction_cell(right_row),
                    _pair_verdict(left_row, right_row),
                ]
            )
        parts.append(
            _table(
                [
                    "Пара навыков",
                    "Сырая r",
                    "Частичная r",
                    "A → B",
                    "B → A",
                    "Вывод",
                ],
                leader_table_rows,
            )
        )
        leader_fdr_signal = any(
            row is not None
            and row.get("q_a") is not None
            and row["q_a"] < 0.10
            for pair in leader_pairs
            for row in (
                by_direction.get((pair["skill_a"], pair["skill_b"])),
                by_direction.get((pair["skill_b"], pair["skill_a"])),
            )
        )
        leader_signal = any(
            row is not None
            and row.get("p_a") is not None
            and row["p_a"] < 0.05
            for pair in leader_pairs
            for row in (
                by_direction.get((pair["skill_a"], pair["skill_b"])),
                by_direction.get((pair["skill_b"], pair["skill_a"])),
            )
        )
        if leader_fdr_signal:
            leader_note = (
                "У части лидеров кросс-секции в продольной модели есть "
                "направления, прошедшие поправку FDR (q&lt;0,10) — это "
                "кандидаты, которым стоит уделить внимание. Но один "
                "учебный год и небольшой объём данных пока не позволяют "
                "считать перенос доказанным: проверьте эти пары на новых "
                "учениках и заданиях."
            )
        elif leader_signal:
            leader_note = (
                "У части лидеров кросс-секции в продольной модели есть "
                "номинально значимые направления (p&lt;0,05), но ни одно "
                "из них не прошло поправку на множественные сравнения "
                "(q&lt;0,10). Значит, высокая связь «в моменте» может "
                "частично объясняться общей подготовкой, а сигнал переноса "
                "пока неустойчив."
            )
        else:
            leader_note = (
                "Обратите внимание: у лидеров кросс-секции частичная "
                "корреляция очень высокая, но в продольной модели β (бета) "
                "невелики по сравнению с ошибкой, а p и q далеки от порогов. "
                "Значит, высокая связь «в моменте» во многом объясняется "
                "тем, что сильные ученики лучше справляются с обоими "
                "навыками, а не тем, что тренировка одного автоматически "
                "улучшает другой."
            )
        parts.append(_p(leader_note))

    parts.append(_h3("Что показали все направления"))
    if nominal_rows:
        if skipped_rows:
            nominal_intro = (
                f"Из {len(longitudinal)} возможных направлений удалось "
                f"оценить {len(valid_rows)}; номинального уровня "
                f"p&lt;0,05 достигло {len(nominal_rows)}. Для сравнения: "
                "если бы переноса не было вовсе, при "
                f"{len(valid_rows)} проверках мы ожидали бы около "
                f"{_fmt(expected_false, 1)} таких случайных совпадений "
                "только за счёт везения."
            )
        else:
            nominal_intro = (
                f"Из {len(valid_rows)} оценённых направлений номинального "
                f"уровня p&lt;0,05 достигло {len(nominal_rows)}. Для "
                "сравнения: если бы переноса не было вовсе, при "
                f"{len(valid_rows)} проверках мы ожидали бы около "
                f"{_fmt(expected_false, 1)} таких случайных совпадений "
                "только за счёт везения."
            )
        parts.append(_p(nominal_intro))
        if best_nominal is not None:
            beta = best_nominal.get("beta_a")
            beta_value = (
                float(beta) * 100.0 if beta is not None else None
            )
            if beta_value is not None and beta_value > 0:
                direction_text = (
                    "больше решённых заданий на A связано с более высокой "
                    "вероятностью решить B"
                )
            elif beta_value is not None:
                direction_text = (
                    "больше решённых заданий на A связано с более низкой "
                    "вероятностью решить B — то есть знак обратный ожидаемому"
                )
            else:
                direction_text = "знак эффекта не определён"
            parts.append(
                _p(
                    "Самое низкое p у направления "
                    f"{_skill_label(best_nominal['skill_a'], best_nominal['name_a'])} "
                    f"→ {_skill_label(best_nominal['skill_b'], best_nominal['name_b'])}: "
                    f"β (бета) = {_fmt(beta_value, 2, True)} п.п. "
                    f"(SE = {_fmt((best_nominal.get('se_a') or 0.0) * 100.0, 2)}), "
                    f"p = {_fmt_p(best_nominal.get('p_a'))}, "
                    f"q = {_fmt_p(best_nominal.get('q_a'))}. "
                    f"Смысл: {direction_text}. "
                    + (
                        "После поправки на множественные сравнения этот "
                        "результат не значим — скорее всего, это случайная "
                        f"флуктуация среди {len(valid_rows)} проверок."
                        if (best_nominal.get("q_a") or 1.0) >= 0.10
                        else "Это направление выдержало поправку — его стоит "
                        "проверить на новых данных."
                    )
                )
            )
        if best_fdr is not None:
            parts.append(
                _callout(
                    "Направление, прошедшее FDR",
                    _p(
                        f"{_skill_label(best_fdr['skill_a'], best_fdr['name_a'])} "
                        f"→ {_skill_label(best_fdr['skill_b'], best_fdr['name_b'])}: "
                        f"β (бета) = {_fmt((best_fdr.get('beta_a') or 0.0) * 100.0, 2, True)} п.п., "
                        f"q = {_fmt_p(best_fdr.get('q_a'))}. Это самый сильный "
                        "кандидат по итогам года, но даже он требует "
                        "подтверждения на других данных."
                    ),
                    accent=Theme.SUCCESS,
                    bg=Theme.SUCCESS_LIGHT,
                )
            )
        else:
            parts.append(
                _callout(
                    "Итог продольной проверки",
                    _p(
                        "Ни одно из направлений не прошло поправку на "
                        "множественные сравнения (q&lt;0,10). Иными словами, "
                        "в данных этого года нет надёжного статистического "
                        "подтверждения того, что тренировка одного навыка "
                        "сама по себе повышает успешность другого. Это не "
                        "доказательство отсутствия переноса — скорее сигнал, "
                        "что его эффект мал по сравнению с общим уровнем "
                        "подготовки и шумом измерения."
                    ),
                    accent=Theme.WARNING,
                    bg=Theme.WARNING_LIGHT,
                )
            )
    else:
        no_eval_text = (
            "Ни одно направление не удалось оценить: не хватило "
            "наблюдений или вариации навыков. Попробуйте выбрать другой "
            "учебный год или накопить больше данных."
        )
        if skipped_rows:
            no_eval_text += (
                f" Причины пропуска: {_esc(skipped_summary)}."
            )
        parts.append(_p(no_eval_text))
    parts.append(
        _p(
            "Посмотрите на «воронку» ниже: из тысяч пар навыков остаются "
            "десятки кандидатов, а после проверки во времени и поправки на "
            "множественные сравнения — единицы или ноль. Это нормальный "
            "результат честного разведочного исследования."
        )
    )
    parts.append(
        _img(
            "st_funnel",
            "Рис. 4. Сколько пар и направлений остаётся на каждом шаге "
            "отбора (подписи — точные количества).",
            width=image_width,
        )
    )

    # ------------------------------------------------------- Закономерности года
    parts.append(_h2("4. Какие закономерности видны в этом году"))
    patterns: list[str] = []
    if raw_mean is not None and partial_mean is not None:
        patterns.append(
            "<b>Общий положительный фон.</b> Почти все навыки связаны "
            f"положительно: средняя сырая r = {_fmt(raw_mean, 2, True)}, "
            f"после поправки на общую долю решённых — "
            f"{_fmt(partial_mean, 2, True)}. Корреляция доли решённых "
            f"заданий с <i>students.avg</i> равна "
            f"{_fmt(stats.get('rate_avg_corr'), 2, True)} — это ещё раз "
            "показывает, что общая успеваемость сильно влияет на все "
            "навыки."
        )
    if mechanical_count:
        patterns.append(
            f"<b>Механические пары.</b> {mechanical_count} пар имеют "
            "≥80% общих заданий; у них корреляция близка к +1, но это "
            "следствие того, что задания общие. Такие пары полезно знать "
            "для планирования комплексных упражнений, но не стоит "
            "интерпретировать как перенос."
        )
    if top_candidates:
        leaders_text = "; ".join(
            f"{row['skill_a']}–{row['skill_b']} "
            f"({_esc(_short(row['name_a'], 24))} ↔ "
            f"{_esc(_short(row['name_b'], 24))}; "
            f"частичная r = {_fmt(row.get('partial_r'), 2, True)})"
            for row in top_candidates[:3]
        )
        common_note = ""
        top_for_common = top_candidates[:5]
        if len(top_for_common) >= 2:
            counts: dict[int, int] = {}
            names: dict[int, str] = {}
            for row in top_for_common:
                for side in ("a", "b"):
                    skill_id = row[f"skill_{side}"]
                    counts[skill_id] = counts.get(skill_id, 0) + 1
                    names[skill_id] = row[f"name_{side}"]
            common_skill, common_count = max(
                counts.items(), key=lambda item: item[1]
            )
            if common_count >= 2:
                common_note = (
                    f" Чаще других в топ-5 пар встречается навык "
                    f"{common_skill} «{_esc(_short(names[common_skill], 42))}» "
                    f"({common_count} из {len(top_for_common)} пар) — вокруг "
                    "него стоит внимательнее посмотреть задания и объяснение."
                )
        top_leaders_fdr = any(
            row is not None
            and row.get("q_a") is not None
            and row["q_a"] < 0.10
            for pair in top_for_common
            for row in (
                by_direction.get((pair["skill_a"], pair["skill_b"])),
                by_direction.get((pair["skill_b"], pair["skill_a"])),
            )
        )
        top_leaders_signal = any(
            row is not None
            and row.get("p_a") is not None
            and row["p_a"] < 0.05
            for pair in top_for_common
            for row in (
                by_direction.get((pair["skill_a"], pair["skill_b"])),
                by_direction.get((pair["skill_b"], pair["skill_a"])),
            )
        )
        if top_leaders_fdr:
            leader_verdict_text = (
                "В продольной модели часть этих пар прошла поправку FDR — "
                "это самые интересные кандидаты года, но их стоит "
                "перепроверить на новых данных."
            )
        elif top_leaders_signal:
            leader_verdict_text = (
                "В продольной модели у части этих пар есть номинальные "
                "p&lt;0,05, но после поправки на множественные сравнения "
                "надёжного подтверждения нет (см. таблицу выше)."
            )
        else:
            leader_verdict_text = (
                "В продольной модели эти пары не подтвердились "
                "(см. таблицу выше)."
            )
        patterns.append(
            "<b>Лидеры кросс-секции.</b> Самые сильные пары без общих "
            f"заданий: {leaders_text}.{common_note} {leader_verdict_text}"
        )
    if nominal_rows:
        if len(nominal_rows) == 1:
            if fdr_rows:
                nominal_note = (
                    "Одно направление прошло и поправку FDR — это самый "
                    "интересный кандидат года, но его стоит проверить на "
                    "новых данных."
                )
            else:
                nominal_note = (
                    "Ближе к значимости подошло только одно направление, "
                    "но после поправки на множественные сравнения оно не "
                    f"сохраняется. Это ожидаемо при {len(valid_rows)} "
                    "проверках и не должно восприниматься как установленный "
                    "факт."
                )
            patterns.append(f"<b>Одно номинальное срабатывание.</b> {nominal_note}")
        else:
            if fdr_rows:
                fdr_note = (
                    "Интерпретировать стоит в первую очередь те, что прошли "
                    "FDR, и всё равно как гипотезы: при небольшом объёме "
                    "данных часть совпадений может быть нестабильной."
                )
            else:
                fdr_note = (
                    "После поправки q&lt;0,10 не осталось ни одного — "
                    "интерпретировать такие находки как перенос нельзя."
                )
            patterns.append(
                f"<b>Номинальные срабатывания.</b> На уровне p&lt;0,05 "
                f"оказалось {len(nominal_rows)} направлений, после "
                f"поправки q&lt;0,10 — {len(fdr_rows)}. {fdr_note}"
            )
    else:
        patterns.append(
            "<b>Продольные сигналы отсутствуют.</b> Ни одно направление "
            "не достигло даже номинального p&lt;0,05 — перенос если и "
            "есть, то слабее, чем позволяет уверенно заметить текущий "
            "объём данных."
        )
    if best_nominal is not None and (best_nominal.get("beta_a") or 0.0) < 0:
        patterns.append(
            "<b>Обратный знак у лучшего номинального направления.</b> "
            "У самого «заметного» направления β (бета) отрицательный: "
            "больше решённых заданий на A связано с чуть меньшей "
            "вероятностью решить B. Чаще всего это признак случайности "
            "или смещения отбора заданий, а не реального «вреда» одного "
            "навыка другому."
        )
    parts.append(_ul(patterns))

    # ------------------------------------------------------- Что делать учителю
    parts.append(_h2("5. Что это значит для учителя и что делать"))
    parts.append(
        _ul(
            [
                "<b>Используйте механические пары для уроков.</b> Если "
                "навыки встречаются в одних заданиях, их удобно тренировать "
                "вместе: одно упражнение развивает сразу несколько умений. "
                "В таблице «Кросс-секция» такие пары помечены как "
                "«механич.» или «общие задания».",
                "<b>Пары-кандидаты рассматривайте как гипотезы.</b> "
                "Их высокая частичная корреляция — повод понаблюдать, но "
                "не повод перестраивать программу под «перенос». Давайте "
                "задания на оба навыка и проверяйте результат по "
                "самостоятельным работам, а не только по накопленному "
                "счётчику.",
                "<b>Смотрите на потолок 1,0.</b> Если навык уже достиг "
                "1,0, он больше не растёт, и корреляции с ним становятся "
                "менее информативными. Для диагностики выбирайте учеников "
                "и задания, где навык ещё ниже 1,0.",
                "<b>Копите данные и проверяйте на следующем году.</b> "
                "Зафиксируйте заранее 2–3 интересные пары и посмотрите, "
                "повторится ли результат через год. Если совпадёт — "
                "это будет гораздо более сильный аргумент, чем один год.",
                "<b>Не делайте выводов по одному p&lt;0,05.</b> При "
                "десятках проверок случайные срабатывания неизбежны. "
                "Ориентируйтесь на q и на воспроизводимость.",
            ]
        )
    )
    parts.append(_h3("Как читать таблицы на соседних вкладках"))
    parts.append(
        _table(
            ["Столбец", "Что означает простыми словами"],
            [
                [
                    "Навык A / Навык B",
                    "Номера и названия пары микронавыков.",
                ],
                [
                    "Типы",
                    "Типы заданий ОГЭ (T1–T10), к которым относятся навыки.",
                ],
                [
                    "Общих задач",
                    "Сколько заданий в банке проверяют оба навыка. 0 — "
                    "общих заданий нет.",
                ],
                [
                    "Совместность",
                    "Доля заданий более мелкого набора, которые встречаются "
                    "и у второго навыка. ≥80% — почти полное совпадение.",
                ],
                [
                    "Сырая r",
                    "Корреляция итоговых навыков учеников без поправок.",
                ],
                [
                    "Частичная r",
                    "Корреляция после поправки на общую долю решённых "
                    "заданий ученика за год.",
                ],
                [
                    "r по avg",
                    "Та же поправка, но на средний балл ученика "
                    "<i>students.avg</i> — проверка устойчивости.",
                ],
                [
                    "Статус пары",
                    "«кандидат» — общих заданий нет; «механич.» — "
                    "совместность ≥80%; «общие задания» — остальные пары "
                    "с пересечением.",
                ],
                [
                    "β (бета), п.п.",
                    "В продольной таблице: прирост вероятности решить B "
                    "в процентных пунктах за одно ранее решённое задание A.",
                ],
                [
                    "SE",
                    "Стандартная ошибка оценки β (бета): чем она больше, тем "
                    "менее уверенно мы знаем эффект.",
                ],
                [
                    "n / Учеников",
                    "Число наблюдений «ученик × задание» в модели и число "
                    "учеников, попавших в неё.",
                ],
                [
                    "p / q",
                    "p — «сырая» вероятность случайности; q — после "
                    "поправки на множество проверок.",
                ],
            ],
        )
    )

    # ---------------------------------------------------------- Ограничения
    parts.append(_h2("6. Ограничения — что важно помнить"))
    parts.append(
        _ul(
            [
                "<b>Навык — это счётчик, а не независимое измерение.</b> "
                "Разные навыки растут из одних и тех же решённых заданий и "
                "общего опыта, поэтому положительные корреляции возникают "
                "почти автоматически.",
                "<b>Адаптивный подбор заданий.</b> Система подбирает "
                "следующее задание с учётом текущих навыков ученика. "
                "Поэтому путь обучения у всех разный, и продольная модель "
                "(с фиксированными эффектами ученика и задания) сглаживает, "
                "но не полностью убирает этот отбор.",
                "<b>Потолок 1,0.</b> "
                f"{_fmt_pct(stats.get('ceiling_share'))} ненулевых значений "
                "в этом году уже на максимуме; у таких навыков рост "
                "останавливается и корреляция может искажаться.",
                "<b>Много проверок.</b> Чем больше пар и направлений мы "
                "перебираем, тем выше шанс случайной находки. Поэтому p — "
                "только ориентир, а основной вывод делается по q и "
                "повторяемости.",
                "<b>Один учебный год.</b> Результаты зависят от набора "
                "учеников, заданий и объёма практики. Это разведочный "
                "анализ для выдвижения гипотез, а не педагогический "
                "эксперимент с контрольной группой.",
            ]
        )
    )

    # --------------------------------------------------------------- Словарь
    parts.append(_h2("7. Мини-словарь"))
    parts.append(
        _table(
            ["Термин", "Простыми словами"],
            [
                [
                    "<b>Микронавык</b>",
                    "Мелкое умение внутри типа заданий, например «пересчёт "
                    "единиц информации». Значение от 0 до 1 — накопленный "
                    "счётчик решённых заданий.",
                ],
                [
                    "<b>Корреляция r</b>",
                    "Число от −1 до +1: показывают, насколько два "
                    "показателя меняются вместе. Не доказывает причину.",
                ],
                [
                    "<b>Сырая r</b>",
                    "Корреляция без поправок — включает и общий рост, и "
                    "общие задания, и общую подготовленность.",
                ],
                [
                    "<b>Частичная r</b>",
                    "Корреляция после мысленного вычитания общей доли "
                    "решённых заданий ученика.",
                ],
                [
                    "<b>Совместная встречаемость</b>",
                    "Насколько задания, проверяющие навык A, совпадают с "
                    "заданиями навыка B. Если задания общие, связь "
                    "механическая.",
                ],
                [
                    "<b>Фиксированные эффекты</b>",
                    "Способ сравнить «при прочих равных»: ученик "
                    "сравнивается сам с собой, а задание — с таким же по "
                    "сложности.",
                ],
                [
                    "<b>β (бета), п.п.</b>",
                    "На сколько процентных пунктов меняется вероятность "
                    "решить задание B за одно решённое задание A.",
                ],
                [
                    "<b>p-value</b>",
                    "Насколько необычен результат, если связи на самом деле "
                    "нет. Чем меньше, тем «громче» сигнал, но при десятках "
                    "одновременных проверок случайности неизбежны.",
                ],
                [
                    "<b>q-value (FDR)</b>",
                    "Поправка p на число одновременных проверок. q&lt;0,10 — "
                    "результат прошёл поправку и заслуживает внимания.",
                ],
                [
                    "<b>95% ДИ</b>",
                    "Диапазон, в котором с 95% вероятностью находится "
                    "истинный β (бета). Если он включает 0, эффект может "
                    "быть нулевым.",
                ],
            ],
        )
    )
    # --------------------------------------------------------------- Вывод
    parts.append(_h2("8. Вывод — что запомнить по итогам года"))
    best_nominal_text = ""
    if best_nominal is not None:
        best_beta = best_nominal.get("beta_a")
        best_beta_text = (
            f"{_fmt(float(best_beta) * 100.0, 2, True)} п.п."
            if best_beta is not None
            else "—"
        )
        best_nominal_text = (
            f"{_skill_label(best_nominal['skill_a'], best_nominal['name_a'], 34)} "
            f"→ {_skill_label(best_nominal['skill_b'], best_nominal['name_b'], 34)} "
            f"(β = {best_beta_text}, p = {_fmt_p(best_nominal.get('p_a'))}, "
            f"q = {_fmt_p(best_nominal.get('q_a'))})"
        )
    best_fdr_text = ""
    if best_fdr is not None:
        best_fdr_beta = best_fdr.get("beta_a")
        best_fdr_beta_text = (
            f"{_fmt(float(best_fdr_beta) * 100.0, 2, True)} п.п."
            if best_fdr_beta is not None
            else "—"
        )
        best_fdr_text = (
            f"{_skill_label(best_fdr['skill_a'], best_fdr['name_a'], 34)} "
            f"→ {_skill_label(best_fdr['skill_b'], best_fdr['name_b'], 34)} "
            f"(β = {best_fdr_beta_text}, q = {_fmt_p(best_fdr.get('q_a'))})"
        )

    if fdr_rows:
        verdict_sentence = (
            "<b>Есть отдельные направления, прошедшие поправку на "
            "множественные сравнения, — это кандидаты года, но перенос "
            "ещё нельзя считать доказанным.</b>"
        )
        verdict_accent = Theme.SUCCESS
        verdict_bg = Theme.SUCCESS_LIGHT
    elif skipped_rows and len(valid_rows) < len(longitudinal) * 0.5:
        verdict_sentence = (
            "<b>Данных этого года недостаточно для уверенного вывода о "
            f"переносе: надёжно оценено {len(valid_rows)} направлений из "
            f"{len(longitudinal)}.</b>"
        )
        verdict_accent = Theme.WARNING
        verdict_bg = Theme.WARNING_LIGHT
    elif nominal_rows:
        verdict_sentence = (
            "<b>Надёжных доказательств переноса микронавыков в этом году "
            "не найдено: сильные связи объясняются общим ростом и общими "
            "заданиями, а номинальные срабатывания не прошли поправку "
            "FDR.</b>"
        )
        verdict_accent = Theme.WARNING
        verdict_bg = Theme.WARNING_LIGHT
    elif valid_rows:
        verdict_sentence = (
            "<b>Надёжных доказательств переноса микронавыков в этом году "
            "не найдено.</b>"
        )
        verdict_accent = Theme.WARNING
        verdict_bg = Theme.WARNING_LIGHT
    else:
        verdict_sentence = (
            "<b>Продольную проверку в этом году провести не удалось — "
            "вывод о переносе сделать нельзя.</b>"
        )
        verdict_accent = Theme.WARNING
        verdict_bg = Theme.WARNING_LIGHT

    verdict_items: list[str] = []
    if raw_mean is not None and partial_mean is not None:
        verdict_items.append(
            "<b>Связи между навыками есть, но в основном это общий рост.</b> "
            f"Средняя сырая связь r = {_fmt(raw_mean, 2, True)}, а после "
            f"поправки на общую успеваемость — {_fmt(partial_mean, 2, True)}. "
            "Ученик, который решает больше заданий, подтягивает почти все "
            "навыки сразу, поэтому высокая корреляция сама по себе не "
            "означает, что один навык развивает другой."
        )
    if mechanical_count:
        verdict_items.append(
            "<b>Часть пар — механические.</b> "
            f"У {shared_pairs} пар есть общие задания, у {mechanical_count} "
            "из них совпадение заданий ≥80%. Их удобно тренировать вместе "
            "на уроке, но связь между ними возникает из-за общего задания, "
            "а не из-за переноса."
        )
    if top_candidates:
        first = top_candidates[0]
        verdict_items.append(
            "<b>Самые сильные пары без общих заданий — это гипотезы.</b> "
            f"Например, {first['skill_a']}–{first['skill_b']} "
            f"({_esc(_short(first['name_a'], 30))} ↔ "
            f"{_esc(_short(first['name_b'], 30))}): сырая r = "
            f"{_fmt(first.get('raw_r'), 2, True)}, частичная r = "
            f"{_fmt(first.get('partial_r'), 2, True)}. Высокая связь "
            "«в моменте» ещё не доказывает, что тренировка одного навыка "
            "улучшает другой в будущем."
        )
    if not valid_rows:
        verdict_items.append(
            "<b>Продольная проверка не оценена.</b> В данных не хватило "
            "наблюдений или вариации навыков, чтобы отделить эффект "
            "навыка от различий учеников и заданий."
        )
    elif fdr_rows:
        verdict_items.append(
            "<b>Продольная проверка нашла направления после FDR.</b> "
            f"Оценено направлений: {evaluated_label}; номинально "
            f"p&lt;0,05 — {len(nominal_rows)}, после поправки q&lt;0,10 — "
            f"{len(fdr_rows)}. Лучший результат: {best_fdr_text}. "
            "Это повод присмотреться к паре, но один учебный год и "
            "адаптивный подбор заданий не заменяют независимой проверки."
        )
    elif nominal_rows:
        false_note = (
            f" При {len(valid_rows)} проверках около "
            f"{_fmt(expected_false, 1)} случайных срабатываний на уровне "
            "p&lt;0,05 ожидаются и без реального переноса."
        )
        verdict_items.append(
            "<b>Продольная проверка не подтвердила перенос.</b> "
            f"Оценено направлений: {evaluated_label}; номинально "
            f"p&lt;0,05 — {len(nominal_rows)}, после поправки q&lt;0,10 — "
            f"{len(fdr_rows)}.{false_note} "
            + (
                f"Самое заметное направление — {best_nominal_text}, и оно "
                "не прошло поправку на множественные сравнения. "
                if best_nominal is not None
                else ""
            )
            + "Это не доказательство отсутствия переноса: скорее всего, "
            "его эффект (если он есть) мал по сравнению с общим уровнем "
            "подготовки и шумом измерения."
        )
    else:
        verdict_items.append(
            "<b>Продольная проверка не подтвердила перенос.</b> "
            f"Оценено направлений: {evaluated_label}; ни одно не достигло "
            "даже номинального p&lt;0,05. Это не доказательство отсутствия "
            "переноса: скорее всего, его эффект (если он есть) слабее, чем "
            "позволяет уверенно заметить текущий объём данных."
        )
    if skipped_rows:
        skipped_note = (
            f" ({_esc(skipped_summary)})"
        )
        verdict_items.append(
            "<b>Выводы осторожные: данных мало.</b> "
            f"Из {len(longitudinal)} направлений модель удалось оценить "
            f"только для {len(valid_rows)}; остальные пропущены"
            f"{skipped_note}. Поэтому отсутствие сигнала здесь означает "
            "скорее «данных не хватает», чем «переноса точно нет»."
        )
    verdict_items.append(
        "<b>Что делать дальше.</b> Тренируйте вместе механические пары "
        "(это эффективно на уроке), пары-кандидаты проверяйте по "
        "самостоятельным работам, а не только по накопленному счётчику. "
        "Зафиксируйте заранее 2–3 интересные пары и посмотрите, "
        "повторится ли результат на следующем учебном году. Главный "
        "ориентир — не отдельный p&lt;0,05, а устойчивость результата: "
        "q и повторение на новых данных."
    )
    parts.append(
        _callout(
            "Главный вывод",
            _p(verdict_sentence) + _ul(verdict_items),
            accent=verdict_accent,
            bg=verdict_bg,
        )
    )
    parts.append(
        _small(
            "Текст сформирован автоматически по текущему расчёту. При "
            "смене учебного года числа и примеры обновляются. Чтобы "
            "сохранить разбор, скопируйте его кнопкой сверху или "
            "выделите мышью."
        )
    )
    return "".join(parts), images


__all__ = ["build_teacher_report"]
