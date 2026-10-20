import os
import sys

sys.path.insert(0, os.path.abspath("."))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from app import _state
_state.filepath = os.path.abspath("fle")

from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

from qapp.ui_qt.theme import Theme
app.setStyleSheet(Theme.qss())

from qapp.skills.skills_editor_qt import AddSkillDialog, ManageSkillsDialog

# Test AddSkillDialog
dlg1 = AddSkillDialog(task_type=1, existing_ids={1, 2}, db_file="fle/database.db")
dlg1.resize(760, 560)
dlg1.show()
for _ in range(10):
    app.processEvents()
dlg1.grab().save("scratch/dialog_add_skill.png")

# Test ManageSkillsDialog
dlg2 = ManageSkillsDialog(current_task_type=1, db_file="fle/database.db")
dlg2.resize(880, 620)
dlg2.show()
for _ in range(10):
    app.processEvents()
dlg2.grab().save("scratch/dialog_manage_skills.png")

print("Saved dialog screenshots")
sys.exit(0)
