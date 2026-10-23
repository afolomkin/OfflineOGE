"""Единый стиль раздела «Статистика» — палитра раздела «Администратор».

Все панели статистики используют эти константы и помощники, чтобы
выглядеть так же, как рабочая область админ-панели: светло-сиреневый фон,
белые карточки с тонкой рамкой, синие акценты и мягкая подсветка строк.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

from app.ui.theme import Theme
from app.ui import icons as ui_icons


# --- Палитра (совпадает с app/admin/panel.py) -------------------------
PAGE_BG = "#EEF2FF"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F8FAFC"
BORDER = "#E2E8F0"
TEXT = "#0F172A"
TEXT_SECONDARY = "#334155"
MUTED = "#64748B"
PRIMARY = "#2563EB"
PRIMARY_HOVER = "#1D4ED8"
PRIMARY_SOFT = "#DBEAFE"
PRIMARY_PALE = "#EFF6FF"
HOVER = "#F1F5F9"
DANGER = "#E11D48"
DANGER_SOFT = "#FEF2F2"
WARNING = "#F97316"
WARNING_SOFT = "#FFF7ED"
SUCCESS = "#10B981"
SUCCESS_SOFT = "#ECFDF5"
INFO = "#0EA5E9"
VIOLET = "#8B5CF6"

CHART_COLORS = (
    "#2563EB", "#0EA5E9", "#10B981", "#F59E0B", "#8B5CF6",
    "#F97316", "#E11D48", "#64748B", "#14B8A6", "#6366F1",
)

FONT = Theme.FONT_FAMILY_UI


# --- Помощники --------------------------------------------------------
def card(parent, **kwargs):
    """Белая карточка с тонкой рамкой, как в админ-панели."""
    options = dict(
        bg=SURFACE,
        highlightbackground=BORDER,
        highlightthickness=1,
        bd=0,
    )
    options.update(kwargs)
    return tk.Frame(parent, **options)


def page_header(parent, icon_fn, title, subtitle, badge_color=PRIMARY_SOFT,
                icon_color=PRIMARY):
    """Шапка раздела: значок в плашке, заголовок и подпись."""
    holder = card(parent)
    holder.pack(fill="x", padx=12, pady=(12, 8))

    inner = tk.Frame(holder, bg=SURFACE)
    inner.pack(fill="x", padx=16, pady=12)

    badge = ctk.CTkFrame(
        inner,
        width=44,
        height=44,
        corner_radius=12,
        fg_color=badge_color,
    )
    badge.pack(side="left", padx=(0, 12))
    badge.pack_propagate(False)

    icon = icon_fn(color=icon_color) if callable(icon_fn) else icon_fn
    icon_label = ctk.CTkLabel(badge, text="", fg_color=badge_color)
    if icon is not None:
        icon_label.configure(image=icon)
        holder._icon_ref = icon  # защита от сборщика мусора
    icon_label.pack(expand=True)

    text_col = tk.Frame(inner, bg=SURFACE)
    text_col.pack(side="left", fill="y")

    tk.Label(
        text_col,
        text=title,
        bg=SURFACE,
        fg=TEXT,
        font=(FONT, 17, "bold"),
        anchor="w",
    ).pack(anchor="w")
    tk.Label(
        text_col,
        text=subtitle,
        bg=SURFACE,
        fg=MUTED,
        font=(FONT, 9),
        anchor="w",
    ).pack(anchor="w", pady=(2, 0))

    return holder


def toolbar(parent, pady=(0, 8)):
    """Белая карточка для панели фильтров."""
    frame = card(parent)
    frame.pack(fill="x", padx=12, pady=pady)
    inner = tk.Frame(frame, bg=SURFACE)
    inner.pack(fill="x", padx=12, pady=9)
    return inner


def field_label(parent, text, font_size=9, bold=True, fg=MUTED):
    """Подпись фильтра."""
    return tk.Label(
        parent,
        text=text,
        bg=SURFACE,
        fg=fg,
        font=(FONT, font_size, "bold") if bold else (FONT, font_size),
    )


def section_label(parent, text):
    """Заголовок группы, как у секций в меню админки."""
    return tk.Label(
        parent,
        text=text.upper(),
        bg=PAGE_BG,
        fg=MUTED,
        font=(FONT, 9, "bold"),
        anchor="w",
    )


def primary_button(parent, text, command, compact=False):
    """Основная синяя кнопка."""
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=PRIMARY,
        fg="white",
        activebackground=PRIMARY_HOVER,
        activeforeground="white",
        disabledforeground="#BFDBFE",
        relief="flat",
        bd=0,
        cursor="hand2",
        padx=10 if compact else 14,
        pady=4 if compact else 6,
        font=(FONT, 9 if compact else 10, "bold"),
    )


def secondary_button(parent, text, command, compact=False):
    """Второстепенная кнопка: белая поверхность, синий текст."""
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=SURFACE,
        fg=TEXT,
        activebackground=PRIMARY_PALE,
        activeforeground=PRIMARY_HOVER,
        disabledforeground="#94A3B8",
        relief="flat",
        bd=0,
        cursor="hand2",
        highlightbackground=BORDER,
        highlightthickness=1,
        padx=9 if compact else 13,
        pady=3 if compact else 5,
        font=(FONT, 9 if compact else 10),
    )


def danger_button(parent, text, command, compact=False):
    """Кнопка удаления/опасного действия."""
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=SURFACE,
        fg=DANGER,
        activebackground=DANGER_SOFT,
        activeforeground=DANGER,
        relief="flat",
        bd=0,
        cursor="hand2",
        highlightbackground=BORDER,
        highlightthickness=1,
        padx=9 if compact else 13,
        pady=3 if compact else 5,
        font=(FONT, 9 if compact else 10),
    )


# --- CTk-варианты (для панелей, построенных на customtkinter) ----------
def card_ctk(parent, **kwargs):
    """Белая карточка для CTk-панелей."""
    options = dict(
        fg_color=SURFACE,
        border_width=1,
        border_color=BORDER,
        corner_radius=10,
    )
    options.update(kwargs)
    return ctk.CTkFrame(parent, **options)


def combobox(parent, values=(), **kwargs):
    """Выпадающий список в стиле админки."""
    options = dict(
        values=values,
        fg_color=SURFACE,
        border_color=BORDER,
        button_color=PRIMARY,
        button_hover_color=PRIMARY_HOVER,
        dropdown_fg_color=SURFACE,
        dropdown_hover_color=PRIMARY_PALE,
        dropdown_text_color=TEXT,
        text_color=TEXT,
        font=(FONT, 11),
    )
    options.update(kwargs)
    return ctk.CTkComboBox(parent, **options)


def entry(parent, **kwargs):
    """Поле ввода в стиле админки."""
    options = dict(
        fg_color=SURFACE,
        border_color=BORDER,
        text_color=TEXT,
        font=(FONT, 11),
    )
    options.update(kwargs)
    return ctk.CTkEntry(parent, **options)


def primary_button_ctk(parent, text, command, **kwargs):
    """Основная синяя кнопка (CTk)."""
    options = dict(
        text=text,
        command=command,
        fg_color=PRIMARY,
        hover_color=PRIMARY_HOVER,
        text_color="white",
        corner_radius=8,
        height=32,
        font=(FONT, 10, "bold"),
    )
    options.update(kwargs)
    return ctk.CTkButton(parent, **options)


def secondary_button_ctk(parent, text, command, **kwargs):
    """Второстепенная кнопка (CTk)."""
    options = dict(
        text=text,
        command=command,
        fg_color=SURFACE,
        hover_color=PRIMARY_PALE,
        text_color=TEXT,
        border_width=1,
        border_color=BORDER,
        corner_radius=8,
        height=32,
        font=(FONT, 10),
    )
    options.update(kwargs)
    return ctk.CTkButton(parent, **options)


def setup_tree(style=None, name="Stats.Treeview", rowheight=34):
    """Стиль таблицы: белые строки, синяя шапка, мягкое выделение."""
    style = style or ttk.Style()
    try:
        # Windows-тема «vista» игнорирует цвета шапки Treeview, поэтому
        # таблицы статистики всегда рисуем на настраиваемой теме clam.
        if style.theme_use() != "clam":
            style.theme_use("clam")
    except Exception:
        pass
    try:
        style.configure(
            name,
            background=SURFACE,
            fieldbackground=SURFACE,
            foreground=TEXT,
            rowheight=rowheight,
            font=(FONT, 11),
            borderwidth=0,
        )
        style.map(
            name,
            background=[("selected", PRIMARY_SOFT)],
            foreground=[("selected", PRIMARY_HOVER)],
        )
        style.configure(
            f"{name}.Heading",
            background=PRIMARY,
            foreground="white",
            font=(FONT, 11, "bold"),
            relief="flat",
            borderwidth=0,
            padding=(5, 6),
        )
        style.map(
            f"{name}.Heading",
            background=[("active", PRIMARY_HOVER)],
        )
        style.configure(
            "Stats.TNotebook",
            background=SURFACE,
            borderwidth=0,
        )
        style.configure(
            "Stats.TNotebook.Tab",
            font=(FONT, 10, "bold"),
            padding=(16, 7),
            background=HOVER,
            foreground=MUTED,
        )
        style.map(
            "Stats.TNotebook.Tab",
            background=[("selected", SURFACE)],
            foreground=[("selected", PRIMARY)],
        )
    except Exception:
        pass
    return style


def tag_rows(tree):
    """Раскраска чётных строк и «проблемных» записей."""
    try:
        tree.tag_configure("oddrow", background=SURFACE)
        tree.tag_configure("evenrow", background=SURFACE_ALT)
        tree.tag_configure("has_zero", background=DANGER_SOFT)
        tree.tag_configure("growth", foreground="#047857")
        tree.tag_configure("decline", foreground="#BE123C")
        tree.tag_configure("stable", foreground=MUTED)
    except Exception:
        pass


def style_axes(ax, grid=True):
    """Оформление осей графика в стиле админки."""
    ax.set_facecolor(SURFACE)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(BORDER)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    if grid:
        ax.grid(True, axis="y", color=BORDER, linestyle="--", alpha=0.8)
        ax.set_axisbelow(True)


def style_figure(fig):
    """Белый фон графика."""
    try:
        fig.patch.set_facecolor(SURFACE)
    except Exception:
        pass
