# -*- coding: utf-8 -*-
"""Общая обвязка для съёмки скриншотов приложения (демо-данные)."""
from __future__ import annotations

import ctypes
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(REPO, "scratch", "demo_data")
OUT = os.path.join(REPO, "scratch", "shots")
os.makedirs(OUT, exist_ok=True)

# Физические пиксели везде: и Tk, и ImageGrab.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

sys.path.insert(0, REPO)

import app.main_qt as mq_q  # noqa: E402

mq_q._read_set_txt = lambda: DEMO

from app import _state  # noqa: E402

mq_q._bootstrap_state()

import customtkinter as ctk  # noqa: E402
from PIL import ImageGrab  # noqa: E402

root = None


def make_root():
    global root
    root = ctk.CTk()
    root.withdraw()
    _state.nachalo = root
    silence_dialogs()
    return root


def silence_dialogs():
    """Модальные окна не должны блокировать автоматическую съёмку."""
    from tkinter import messagebox, simpledialog

    def _no(title="", message="", *a, **k):
        print(f"DIALOG [{title}] {message}", flush=True)
        return True

    for name in (
        "showinfo",
        "showwarning",
        "showerror",
        "askyesno",
        "askokcancel",
        "askquestion",
        "askyesnocancel",
    ):
        setattr(messagebox, name, _no)
    simpledialog.askstring = lambda *a, **k: None
    simpledialog.askinteger = lambda *a, **k: None


def pump(seconds=1.0):
    end = time.time() + seconds
    while time.time() < end:
        try:
            root.update()
        except Exception:
            pass
        time.sleep(0.02)


def _bring_to_front(win):
    try:
        win.deiconify()
    except Exception:
        pass
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass
    try:
        win.lift()
        win.focus_force()
    except Exception:
        pass
    try:
        win.update_idletasks()
    except Exception:
        pass


def auto_passwords(password, on_dialog=None):
    """Автоматически вводит пароль в модальных окнах входа (PasswordDialog)."""
    import tkinter as tk
    from tkinter import ttk

    def walk(w):
        yield w
        try:
            children = w.winfo_children()
        except Exception:
            return
        for c in children:
            yield from walk(c)

    original = tk.Misc.wait_window

    def patched(self, window=None):
        try:
            try:
                window.attributes("-alpha", 1.0)
            except Exception:
                pass
            window.update_idletasks()
            window.update()
            if on_dialog is not None:
                try:
                    on_dialog(window)
                except Exception as exc:
                    print("dialog hook failed:", repr(exc), flush=True)
            entry = None
            for w in walk(window):
                if isinstance(w, (ttk.Entry, tk.Entry)):
                    entry = w
                    break
            if entry is not None:
                entry.delete(0, tk.END)
                entry.insert(0, password)
            for w in walk(window):
                try:
                    label = str(w.cget("text")).strip()
                except Exception:
                    continue
                if label.lower() in ("войти", "вход", "ok"):
                    w.invoke()
                    break
            try:
                window.update()
            except Exception:
                pass
            print("auto-password: submitted", flush=True)
        except Exception as exc:
            print("auto-password failed:", repr(exc), flush=True)
        return None

    tk.Misc.wait_window = patched
    return original


def walk(widget):
    yield widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    for child in children:
        yield from walk(child)


def click_button(widget, *texts):
    """Нажимает первую найденную кнопку, в тексте которой есть одна из подстрок."""
    wanted = [t.lower() for t in texts]
    for w in walk(widget):
        try:
            label = str(w.cget("text") or "")
        except Exception:
            continue
        low = label.lower()
        if low and any(t in low for t in wanted):
            try:
                w.invoke()
                print(f"  clicked: {label!r}", flush=True)
                return True
            except Exception:
                continue
    print(f"  button not found: {texts}", flush=True)
    return False


def grab_tk(win, name, settle=2.5, crop_top=0):
    _bring_to_front(win)
    pump(settle)
    win.update_idletasks()
    x, y = win.winfo_rootx(), win.winfo_rooty()
    w, h = win.winfo_width(), win.winfo_height()
    y += crop_top
    h -= crop_top
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    path = os.path.join(OUT, name + ".png")
    img.save(path)
    print(f"saved {name}.png {img.size} at ({x},{y})", flush=True)
    return path


def grab_qt(widget, name, settle=1.5):
    from PySide6.QtWidgets import QApplication

    end = time.time() + settle
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    dpr = widget.devicePixelRatioF() or 1.0
    g = widget.frameGeometry()
    img = ImageGrab.grab(
        bbox=(
            int(g.x() * dpr),
            int(g.y() * dpr),
            int((g.x() + g.width()) * dpr),
            int((g.y() + g.height()) * dpr),
        )
    )
    path = os.path.join(OUT, name + ".png")
    img.save(path)
    print(f"saved {name}.png {img.size} dpr={dpr}", flush=True)
    return path
