"""Splash window shown while heavy libraries import.

Стартовая заставка в стиле Windows 11: акцентный синий фон с белой
прогресс-полосой и центрированным заголовком приложения. ``app/main.py``
вызывает :func:`show` до импорта тяжёлых зависимостей и :func:`update_progress`
между группами импортов.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import Tk, Label, Canvas


# --- цвета и шрифты дублируются здесь, потому что `app.ui.theme` ещё не
# импортирован к моменту показа splash (heavy deps ещё не загружены).
_PRIMARY = "#0078D4"
_PRIMARY_PRESSED = "#005A9E"
_TROUGH = "#005A9E"
_FONT_FAMILY = "Segoe UI"


_splash: "tk.Tk | None" = None
_progress_canvas: "tk.Canvas | None" = None
_progress_bar = None
_percent_label: "tk.Label | None" = None
_loading_label: "tk.Label | None" = None


def show(vers: str) -> None:
    """Создаёт и показывает заставку."""
    global _splash, _progress_canvas, _progress_bar, _percent_label, _loading_label

    _splash = Tk()
    _splash.overrideredirect(True)
    splash_width = 460
    splash_height = 240
    screen_width = _splash.winfo_screenwidth()
    screen_height = _splash.winfo_screenheight()
    x = (screen_width - splash_width) // 2
    y = (screen_height - splash_height) // 2
    _splash.geometry(f"{splash_width}x{splash_height}+{x}+{y}")
    _splash.configure(bg=_PRIMARY)

    Label(
        _splash,
        text="Оффлайн ОГЭ",
        font=(_FONT_FAMILY, 24, "bold"),
        bg=_PRIMARY,
        fg="white",
    ).pack(pady=(28, 4))

    Label(
        _splash,
        text=vers,
        font=(_FONT_FAMILY, 10),
        bg=_PRIMARY,
        fg="#E0E6F0",
    ).pack(pady=(0, 14))

    _loading_label = Label(
        _splash,
        text="Загрузка библиотек...",
        font=(_FONT_FAMILY, 11),
        bg=_PRIMARY,
        fg="white",
    )
    _loading_label.pack(pady=(0, 14))

    _progress_canvas = Canvas(
        _splash,
        width=360,
        height=8,
        bg=_PRIMARY,
        highlightthickness=0,
    )
    _progress_canvas.pack(pady=(0, 8))
    _progress_canvas.create_rectangle(0, 0, 360, 8, fill=_TROUGH, outline="")
    _progress_bar = _progress_canvas.create_rectangle(0, 0, 0, 8, fill="white", outline="")

    _percent_label = Label(
        _splash,
        text="0%",
        font=(_FONT_FAMILY, 10, "bold"),
        bg=_PRIMARY,
        fg="white",
    )
    _percent_label.pack()

    _splash.update()


def update_progress(value: float, text: str = "Загрузка библиотек...") -> None:
    """Сдвинуть прогресс-полосу и обновить текст состояния."""
    if _splash is None or _progress_canvas is None or _progress_bar is None:
        return
    _progress_canvas.coords(_progress_bar, 0, 0, int(360 * value / 100), 8)
    if _percent_label is not None:
        _percent_label.config(text=f"{int(value)}%")
    if _loading_label is not None:
        _loading_label.config(text=text)
    _splash.update()


def destroy() -> None:
    """Отменить отложенные after-callback'и и удалить заставку."""
    global _splash
    if _splash is None:
        return
    try:
        for _after_id in _splash.tk.eval("after info").split():
            try:
                _splash.after_cancel(_after_id)
            except Exception:
                pass
    except Exception:
        pass
    _splash.destroy()
    _splash = None
