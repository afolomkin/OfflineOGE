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

from qapp.skills.skills_editor_qt import CopyFromFileDialog, DiagnosticsDialog, StatsCalculationDialog

# Test CopyFromFileDialog
dlg1 = CopyFromFileDialog(task_type=1, current_file="1_1.jpg", image_base=_state.filepath, db_file="fle/database.db")
dlg1.resize(860, 580)
dlg1.show()
for _ in range(10):
    app.processEvents()
dlg1.grab().save("scratch/dialog_copy_file.png")

# Test StatsCalculationDialog
dlg2 = StatsCalculationDialog(db_file="fle/database.db", output_file="skill_stats.json")
dlg2.resize(500, 360)
dlg2.show()
for _ in range(10):
    app.processEvents()
dlg2.grab().save("scratch/dialog_stats.png")

# Test DiagnosticsDialog
dlg3 = DiagnosticsDialog(image_base=_state.filepath, db_file="fle/database.db")
dlg3.resize(740, 520)
dlg3.show()
for _ in range(10):
    app.processEvents()
dlg3.grab().save("scratch/dialog_diag.png")

print("Saved all dialog snapshots successfully")
sys.exit(0)
