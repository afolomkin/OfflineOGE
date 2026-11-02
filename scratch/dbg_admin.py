# -*- coding: utf-8 -*-
"""Скриншоты админ-панели (вход по паролю обходится автоматически)."""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()
from app.core import settings_repo

PASSWORD = settings_repo.get_admin_password() or "1234"
L.auto_passwords(PASSWORD)

from app.admin.panel import AdminPanelWindow

AdminPanelWindow()
L.pump(2.5)

tops = [w for w in L.root.winfo_children() if isinstance(w, tk.Toplevel)]
tops = [t for t in tops if t.winfo_width() > 400]
print("windows:", [(t.title(), t.winfo_geometry()) for t in tops], flush=True)
win = max(tops, key=lambda t: t.winfo_width() * t.winfo_height())

texts = []
for w in L.walk(win):
    try:
        t = str(w.cget("text")).strip()
        if t:
            texts.append(t)
    except Exception:
        pass
print("buttons:", texts[:40], flush=True)
L.grab_tk(win, "debug_admin")
L.root.destroy()
