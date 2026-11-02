import sys, ctypes
from PIL import ImageGrab
import tkinter as tk
sys.stdout.reconfigure(encoding="utf-8")

u = ctypes.windll.user32
u.SetProcessDPIAware()
print("physical primary:", u.GetSystemMetrics(0), u.GetSystemMetrics(1))
print("virtual screen:", u.GetSystemMetrics(78), u.GetSystemMetrics(79))
print("PIL default:", ImageGrab.grab().size)
print("PIL all_screens:", ImageGrab.grab(all_screens=True).size)

r = tk.Tk()
r.withdraw()
print("tk screen:", r.winfo_screenwidth(), r.winfo_screenheight(), "tk scaling:", r.tk.call("tk", "scaling"))
r.destroy()

from PySide6.QtWidgets import QApplication
app = QApplication([])
for s in app.screens():
    print("QScreen:", s.name(), s.geometry(), "dpr", s.devicePixelRatio())
