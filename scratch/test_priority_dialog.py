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

from qapp.skills.skills_editor_qt import ChangePriorityDialog, SkillsEditorQt

# Test ChangePriorityDialog snapshot
dlg = ChangePriorityDialog(skill_name="Вычисление информационного объёма текста по формуле I = K * i", current_priority="средний")
dlg.show()
for _ in range(10):
    app.processEvents()
dlg.grab().save("scratch/dialog_change_prio.png")
print("Saved scratch/dialog_change_prio.png")

# Test SkillsEditorQt row selection
win = SkillsEditorQt()
win.show()
for _ in range(10):
    app.processEvents()

# Select row 0
win.skills_table.selectRow(0)
for _ in range(5):
    app.processEvents()

# Verify that priority didn't change on selection!
prio_text = win.skills_table.item(0, 2).text()
print(f"Row 0 priority after select: {prio_text}")
assert prio_text in ["Средний", "Высокий", "Низкий"]
assert win.unsaved_changes is False, "Unsaved changes should be False after simple selection!"

print("All tests passed successfully!")
sys.exit(0)
