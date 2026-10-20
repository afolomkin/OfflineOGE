"""Рендеринг 6 графиков главного экрана через matplotlib → PNG.

Каждая функция возвращает ``bytes`` (PNG), который Flet показывает
через ``ft.Image(src=...)`` — один лёгкий контроль вместо десятков
``flet_charts``-объектов.
"""
from __future__ import annotations

import io
from typing import Any

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from fapp.services.stats import (
    gather_class_averages,
    gather_class_skills,
    gather_class_test_counts,
    gather_class_theory_usage,
    gather_default_periods,
    gather_solutions_statistics,
    gather_testing_dynamics,
    gather_top_students_by_avg,
    gather_top_students_by_rating,
    _parse_date,
    StudentSnapshot,
)
from fapp.state import state
from fapp.theme import Theme as T


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

_FIGDPI = 90


def _fig(figsize: tuple[float, float]) -> tuple[Figure, FigureCanvasAgg]:
    fig = Figure(figsize=figsize, dpi=_FIGDPI)
    fig.patch.set_facecolor(T.BG_PANEL)
    return fig, FigureCanvasAgg(fig)


def _png(fig: Figure, canvas: FigureCanvasAgg) -> bytes:
    fig.tight_layout(pad=1.5)
    buf = io.BytesIO()
    canvas.print_png(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# ax1: Решаемость заданий
# ---------------------------------------------------------------------------

def render_solutions_png() -> bytes:
    if not state.filepath:
        return _empty_chart_png("Не задан рабочий каталог")
    _ensure_date_range()
    start_60, end_60, start_30, end_30 = gather_default_periods()
    tasks_left, percent_left = gather_solutions_statistics(state.filepath, start_60, end_60)
    _, percent_right = gather_solutions_statistics(state.filepath, start_30, end_30)
    if not any(percent_left) and not any(percent_right):
        return _empty_chart_png("Нет данных за 60 дней")

    fig, canvas = _fig((4.2, 3.8))
    ax = fig.add_subplot(111)
    ax.set_facecolor(T.BG_PANEL)

    label_left = f"{start_60.strftime('%d.%m')}–{end_60.strftime('%d.%m')}"
    label_right = f"{start_30.strftime('%d.%m')}–{end_30.strftime('%d.%m')}"

    x = list(range(1, 11))
    w = 0.35
    ax.bar([i - w / 2 for i in x], percent_left, w, color=T.CHART_PERIOD_LEFT,
           label=label_left, edgecolor="white", linewidth=0.5)
    ax.bar([i + w / 2 for i in x], percent_right, w, color=T.CHART_PERIOD_RIGHT,
           label=label_right, edgecolor="white", linewidth=0.5)

    ax.set_xticks(x)
    ax.set_xticklabels([str(i) for i in x], fontsize=7)
    ax.set_ylabel("Решаемость, %", fontsize=8, color=T.TEXT_SECONDARY)
    ax.set_ylim(0, 100)
    import matplotlib.ticker as mticker
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:.0f}%"))
    ax.grid(axis="y", alpha=0.2, dashes=(2, 2))
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    legend = ax.legend(fontsize=7, loc="upper right", framealpha=0.7,
                       facecolor=T.BG_PANEL, edgecolor=T.BORDER)
    if legend:
        legend.get_frame().set_linewidth(0.5)

    return _png(fig, canvas)


# ---------------------------------------------------------------------------
# ax2: Топ-5 (рейтинг)
# ---------------------------------------------------------------------------

def _ranking_png(
    snapshots: list[StudentSnapshot],
    *,
    value_key: str,
    max_y: float,
    top_label_fn,
    title: str,
) -> bytes:
    if not snapshots:
        return _empty_chart_png("Нет учеников в БД")
    fig, canvas = _fig((4.2, 3.8))
    ax = fig.add_subplot(111)
    ax.set_facecolor(T.BG_PANEL)
    ax.set_title(title, fontsize=10, color=T.TEXT_PRIMARY, pad=6)

    colors = ["#6366f1", "#22c55e", "#f59e0b", "#ef4444", "#a78bfa"]
    names: list[str] = []
    values: list[float] = []
    labels: list[str] = []
    for i, s in enumerate(snapshots):
        v = min(float(getattr(s, value_key)), max_y)
        values.append(v)
        klass = f" ({s.klass})" if s.klass else ""
        names.append(f"{s.name}{klass}")
        labels.append(top_label_fn(s))

    y_pos = list(range(len(snapshots)))
    bars = ax.barh(y_pos, values, height=0.55, color=colors[:len(snapshots)],
                   edgecolor="white", linewidth=0.5)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0, max_y * 1.15)
    ax.xaxis.set_visible(False)
    for s in ["top", "right", "left", "bottom"]:
        ax.spines[s].set_visible(False)
    ax.tick_params(left=False)

    for bar, lbl in zip(bars, labels):
        ax.text(bar.get_width() + max_y * 0.02, bar.get_y() + bar.get_height() / 2,
                lbl, va="center", fontsize=7, color=T.TEXT_SECONDARY)

    return _png(fig, canvas)


def render_top_rating_png() -> bytes:
    _ensure_date_range()
    snapshots = gather_top_students_by_rating(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    return _ranking_png(
        snapshots,
        value_key="score",
        max_y=1.1,
        top_label_fn=lambda s: f"Ур.{s.level} · {s.count} шт",
        title="Топ учеников (рейтинг)",
    )


# ---------------------------------------------------------------------------
# ax5: Топ-5 (средний балл)
# ---------------------------------------------------------------------------

def render_top_avg_png() -> bytes:
    _ensure_date_range()
    snapshots = gather_top_students_by_avg(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    return _ranking_png(
        snapshots,
        value_key="avg",
        max_y=5.5,
        top_label_fn=lambda s: f"{s.avg} · {s.count} шт",
        title="Топ учеников (средний балл)",
    )


# ---------------------------------------------------------------------------
# ax3: Средний балл / тесты по классам
# ---------------------------------------------------------------------------

def _draw_line(ax, points, *, color, y_title, min_y=None, max_y=None, show_x=True):
    if not points:
        return
    xs = list(range(len(points)))
    ys = [v for _, v in points]
    ax.plot(xs, ys, color=color, linewidth=1.8, marker="o", markersize=4)
    ax.fill_between(xs, ys, alpha=0.12, color=color)
    if show_x:
        ax.set_xticks(xs)
        ax.set_xticklabels([lbl for lbl, _ in points], fontsize=6, rotation=20)
    else:
        ax.set_xticks([])
    ax.set_ylabel(y_title, fontsize=7, color=T.TEXT_SECONDARY)
    if min_y is not None:
        ax.set_ylim(bottom=min_y)
    if max_y is not None:
        ax.set_ylim(top=max_y)
    ax.grid(axis="y", alpha=0.2, dashes=(2, 2))
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)


def render_class_averages_png() -> bytes:
    _ensure_date_range()
    avgs = gather_class_averages(state.filepath)
    counts = gather_class_test_counts(
        state.filepath,
        _parse_date(state.graph_start_date),
        _parse_date(state.graph_end_date),
    )
    if not avgs and not counts:
        return _empty_chart_png("Нет данных по классам")

    has1, has2 = bool(avgs), bool(counts)
    fig, canvas = _fig((4.2, 1.8 * (has1 + has2)))
    if has1:
        ax1 = fig.add_subplot(has1 + has2, 1, 1)
        ax1.set_facecolor(T.BG_PANEL)
        _draw_line(ax1, avgs, color=T.PRIMARY, y_title="Средний балл",
                   min_y=0, max_y=5.5, show_x=False)
    if has2:
        idx = 2 if has1 else 1
        ax2 = fig.add_subplot(has1 + has2, 1, idx)
        ax2.set_facecolor(T.BG_PANEL)
        _draw_line(ax2, counts, color=T.SUCCESS, y_title="Тестов",
                   min_y=0, show_x=True)

    return _png(fig, canvas)


# ---------------------------------------------------------------------------
# ax4: Навыки по классам
# ---------------------------------------------------------------------------

def render_class_skills_png() -> bytes:
    data = gather_class_skills(state.filepath)
    if not data:
        return _empty_chart_png("Нет данных о навыках")

    fig, canvas = _fig((4.2, 3.8))
    ax = fig.add_subplot(111)
    ax.set_facecolor(T.BG_PANEL)

    classes = [c for c, _ in data]
    values = [v for _, v in data]
    x = range(len(classes))
    ax.bar(x, values, width=0.55, color="#6366f1", edgecolor="white", linewidth=0.5)
    ax.set_xticks(x)
    ax.set_xticklabels(classes, fontsize=7)
    ax.set_ylabel("Прогресс, %", fontsize=8, color=T.TEXT_SECONDARY)
    ax.set_ylim(0, 100)
    ax.grid(axis="y", alpha=0.2, dashes=(2, 2))
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)

    return _png(fig, canvas)


# ---------------------------------------------------------------------------
# ax6: Динамика тестирования / теория
# ---------------------------------------------------------------------------

def render_dynamics_png() -> bytes:
    dyn = gather_testing_dynamics(state.filepath, days=30, step=3)
    theory = gather_class_theory_usage(state.filepath, days=30)
    has_dyn = any(v for _, v in dyn)
    has_theory = bool(theory)

    if not has_dyn and not has_theory:
        return _empty_chart_png("Нет данных за месяц")

    fig, canvas = _fig((4.2, 1.8 * (has_dyn + has_theory)))
    idx = 1
    if has_dyn:
        max_dyn = max(v for _, v in dyn) if dyn else 1
        ax = fig.add_subplot(has_dyn + has_theory, 1, idx)
        ax.set_facecolor(T.BG_PANEL)
        _draw_line(ax, dyn, color="#10b981", y_title="Тесты",
                   min_y=0, max_y=max(5, int(max_dyn * 1.25) + 1), show_x=False)
        idx += 1
    if has_theory:
        max_t = max(v for _, v in theory) if theory else 1
        ax = fig.add_subplot(has_dyn + has_theory, 1, idx)
        ax.set_facecolor(T.BG_PANEL)
        _draw_line(ax, theory, color="#3b82f6", y_title="Теория",
                   min_y=0, max_y=max(5, int(max_t * 1.25) + 1), show_x=True)

    return _png(fig, canvas)


# ---------------------------------------------------------------------------
# placeholder (пустой график)
# ---------------------------------------------------------------------------

def _empty_chart_png(message: str = "Нет данных") -> bytes:
    fig, canvas = _fig((4.2, 3.8))
    ax = fig.add_subplot(111)
    ax.set_facecolor(T.BG_PANEL)
    ax.text(0.5, 0.5, message, ha="center", va="center",
            fontsize=11, color=T.TEXT_MUTED, transform=ax.transAxes)
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ["top", "right", "left", "bottom"]:
        ax.spines[s].set_visible(False)
    return _png(fig, canvas)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _ensure_date_range() -> None:
    if state.graph_start_date or state.graph_end_date or not state.filepath:
        return
    try:
        from app.core import settings_repo
        start, end = settings_repo.get_date_range(
            state.filepath,
            default_start="2022-09-01",
            default_end="2026-12-31",
        )
        state.graph_start_date = start
        state.graph_end_date = end
    except Exception:
        state.graph_start_date = "2022-09-01"
        state.graph_end_date = "2026-12-31"


# ---------------------------------------------------------------------------
# дисковый кэш PNG
# ---------------------------------------------------------------------------

_CACHE: dict[str, bytes] = {}  # in-memory для повторных вызовов в сессии


def _cached_or(name: str, fn) -> bytes:
    """In-memory + disk cache для любого render_*_png."""
    if name in _CACHE:
        return _CACHE[name]

    # disk
    data = _disk_cache_get(name)
    if data is not None:
        _CACHE[name] = data
        return data

    data = fn()
    _CACHE[name] = data
    _disk_cache_set(name, data)
    return data


def invalidate_cache() -> None:
    """Сброс всех кэшей (in-memory + disk). Вызывается после изменения БД."""
    _CACHE.clear()
    cd = _cache_dir()
    if cd:
        try:
            import shutil
            shutil.rmtree(cd, ignore_errors=True)
        except Exception:
            pass
    from fapp.services import data_cache
    data_cache.invalidate()

# ---------------------------------------------------------------------------
# дисковый кэш PNG
# ---------------------------------------------------------------------------

import os as _os
import hashlib as _hashlib


def _cache_dir() -> str:
    base = state.filepath
    if not base:
        return ""
    d = _os.path.join(base, "cache", "charts")
    try:
        _os.makedirs(d, exist_ok=True)
    except Exception:
        return ""
    return d


def _cache_key(name: str) -> str:
    db_path = _os.path.join(state.filepath, "database.db") if state.filepath else ""
    if not db_path:
        return name
    try:
        mtime = _os.path.getmtime(db_path)
    except Exception:
        mtime = 0
    raw = f"{db_path}:{mtime}:{name}".encode()
    return _hashlib.md5(raw).hexdigest()[:16]


def _cached_or_render(name: str, render_fn) -> bytes:
    """Возвращает PNG из кэша (если актуален) или рендерит и кэширует."""
    cd = _cache_dir()
    if cd:
        key = _cache_key(name)
        path = _os.path.join(cd, f"{key}.png")
        db_path = _os.path.join(state.filepath, "database.db") if state.filepath else ""
        try:
            if _os.path.exists(path) and db_path:
                db_mtime = _os.path.getmtime(db_path)
                cache_mtime = _os.path.getmtime(path)
                if cache_mtime >= db_mtime:
                    with open(path, "rb") as f:
                        return f.read()
        except Exception:
            pass

    data = render_fn()
    if cd and data:
        key = _cache_key(name)
        try:
            with open(_os.path.join(cd, f"{key}.png"), "wb") as f:
                f.write(data)
        except Exception:
            pass
    return data


def _cache_dir() -> str:
    base = state.filepath
    if not base:
        return ""
    d = _os.path.join(base, "cache", "charts")
    try:
        _os.makedirs(d, exist_ok=True)
    except Exception:
        return ""
    return d


def _cache_key(name: str) -> str:
    db_path = _os.path.join(state.filepath, "database.db") if state.filepath else ""
    if not db_path:
        return name
    raw = f"{db_path}:{name}".encode()
    return _hashlib.md5(raw).hexdigest()[:16]


def _disk_cache_get(name: str) -> bytes | None:
    cd = _cache_dir()
    if not cd:
        return None
    key = _cache_key(name)
    path = _os.path.join(cd, f"{key}.png")
    if not _os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            return f.read()
    except Exception:
        return None


def _disk_cache_set(name: str, data: bytes) -> None:
    cd = _cache_dir()
    if not cd:
        return
    key = _cache_key(name)
    try:
        with open(_os.path.join(cd, f"{key}.png"), "wb") as f:
            f.write(data)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# cached public API (in-memory + disk)
# ---------------------------------------------------------------------------

def render_solutions_png_cached() -> bytes:
    return _cached_or("solutions", render_solutions_png)

def render_top_rating_png_cached() -> bytes:
    return _cached_or("rating", render_top_rating_png)

def render_class_averages_png_cached() -> bytes:
    return _cached_or("averages", render_class_averages_png)

def render_class_skills_png_cached() -> bytes:
    return _cached_or("skills", render_class_skills_png)

def render_top_avg_png_cached() -> bytes:
    return _cached_or("avg", render_top_avg_png)

def render_dynamics_png_cached() -> bytes:
    return _cached_or("dynamics", render_dynamics_png)

_ALL_RENDERERS = [
    ("solutions", render_solutions_png_cached),
    ("rating", render_top_rating_png_cached),
    ("averages", render_class_averages_png_cached),
    ("skills", render_class_skills_png_cached),
    ("avg", render_top_avg_png_cached),
    ("dynamics", render_dynamics_png_cached),
]


def render_all_charts() -> list[bytes]:
    return [fn() for _, fn in _ALL_RENDERERS]
