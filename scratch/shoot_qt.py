# -*- coding: utf-8 -*-
"""Скриншоты Qt-части: главное окно, раздел тестирования, окно «О программе»."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shootlib as L

L.make_root()

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from app.ui_qt.theme import Theme
from app.ui_qt.main_window import MainWindow, _AboutDialog

app = QApplication.instance() or QApplication(sys.argv)
app.setStyleSheet(Theme.qss())
font = QFont()
font.setFamilies([Theme.FONT_FAMILY])
font.setPointSize(Theme.FONT_SIZE_NORMAL)
app.setFont(font)


def pump_qt(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


win = MainWindow()
win.showMaximized()
pump_qt(4.0)
L.grab_qt(win, "main_01_dashboard", settle=1.0)

# раздел «Тестирование»
win.btns[0].click()
pump_qt(1.5)

tv = win.testing_panel
tv._load_students()
pump_qt(0.6)
tv.class_combo.combo.setCurrentText("9а")
pump_qt(0.6)
surnames = [s for s in (tv.surname_combo.combo.itemText(i) for i in range(tv.surname_combo.combo.count())) if s.strip()]
tv.surname_combo.combo.setCurrentText(surnames[0].rstrip(" *"))
pump_qt(0.6)
names = [s for s in (tv.name_combo.combo.itemText(i) for i in range(tv.name_combo.combo.count())) if s.strip()]
tv.name_combo.combo.setCurrentText(names[0])
pump_qt(0.6)
pats = [s for s in (tv.patronymic_combo.combo.itemText(i) for i in range(tv.patronymic_combo.combo.count())) if s.strip()]
if pats:
    tv.patronymic_combo.combo.setCurrentText(pats[0])
pump_qt(1.0)
L.grab_qt(win, "main_02_testing", settle=1.0)

# окно «О программе»
dlg = _AboutDialog(win)
dlg.show()
pump_qt(2.0)
L.grab_qt(dlg, "main_03_about", settle=0.5)
dlg.close()

pump_qt(0.5)
win.close()
