import os
import sys

sys.path.insert(0, os.path.abspath("."))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from app import _state
_state.filepath = os.path.abspath("fle13112026")

from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

from qapp.ui_qt.theme import Theme
app.setStyleSheet(Theme.qss())

from qapp.skills.skills_editor_qt import SkillsEditorQt
win = SkillsEditorQt(base_path=_state.filepath)
win.resize(1260, 840)
win.show()

for _ in range(15):
    app.processEvents()

pixmap = win.grab()
os.makedirs("scratch", exist_ok=True)
out_path = "scratch/skills_editor_screen.png"
pixmap.save(out_path)
print(f"Saved snapshot to {out_path}")
sys.exit(0)
