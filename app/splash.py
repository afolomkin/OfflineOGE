"""Splash window shown while heavy libraries import.

Mirrors the splash screen that start.py creates at module-import time.
``app/main.py`` calls :func:`show` before importing the heavy dependencies
and then calls :func:`update_progress` between each import group. Once
the main Tk root is about to be created the splash is removed with
:func:`destroy`.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import Tk, Label, Canvas


_splash: "tk.Tk | None" = None
_progress_canvas: "tk.Canvas | None" = None
_progress_bar = None
_percent_label: "tk.Label | None" = None
_loading_label: "tk.Label | None" = None


def show(vers: str) -> None:
    """Create and display the splash window.

    Identical geometry / colours to the inline splash in start.py so the
    user sees the exact same thing as before the refactor.
    """
    global _splash, _progress_canvas, _progress_bar, _percent_label, _loading_label

    _splash = Tk()
    _splash.overrideredirect(True)
    splash_width = 450
    splash_height = 230
    screen_width = _splash.winfo_screenwidth()
    screen_height = _splash.winfo_screenheight()
    x = (screen_width - splash_width) // 2
    y = (screen_height - splash_height) // 2
    _splash.geometry(f"{splash_width}x{splash_height}+{x}+{y}")
    _splash.configure(bg="#0078D4")

    Label(
        _splash,
        text="Оффлайн ОГЭ",
        font=("Segoe UI", 24, "bold"),
        bg="#0078D4",
        fg="white",
    ).pack(pady=(20, 5))

    Label(
        _splash,
        text=vers,
        font=("Segoe UI", 10),
        bg="#0078D4",
        fg="#E0E0E0",
    ).pack(pady=(0, 10))

    _loading_label = Label(
        _splash,
        text="Загрузка библиотек...",
        font=("Segoe UI", 11),
        bg="#0078D4",
        fg="white",
    )
    _loading_label.pack(pady=(0, 15))

    _progress_canvas = Canvas(
        _splash,
        width=350,
        height=25,
        bg="#0078D4",
        highlightthickness=0,
    )
    _progress_canvas.pack(pady=(0, 10))
    _progress_canvas.create_rectangle(0, 0, 350, 25, fill="#005A9E", outline="")
    _progress_bar = _progress_canvas.create_rectangle(0, 0, 0, 25, fill="white", outline="")

    _percent_label = Label(
        _splash,
        text="0%",
        font=("Segoe UI", 10),
        bg="#0078D4",
        fg="white",
    )
    _percent_label.pack()

    _splash.update()


def update_progress(value: float, text: str = "Загрузка библиотек...") -> None:
    """Advance the splash progress bar and swap its status text."""
    if _splash is None or _progress_canvas is None or _progress_bar is None:
        return
    _progress_canvas.coords(_progress_bar, 0, 0, int(350 * value / 100), 25)
    if _percent_label is not None:
        _percent_label.config(text=f"{int(value)}%")
    if _loading_label is not None:
        _loading_label.config(text=text)
    _splash.update()


def destroy() -> None:
    """Cancel pending after-callbacks and destroy the splash window.

    Mirrors the defensive cleanup in start.py that prevents customtkinter's
    DPI/Appearance tracker warnings when the splash is torn down before
    those after() callbacks fire.
    """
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
