import os
import sys
import threading
import time

sys.path.insert(0, os.path.abspath("."))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from app import _state
_state.filepath = os.path.abspath("fle")

from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

from qapp.ui_qt.bridge import app_bridge
from qapp.skills.skills_editor_qt import _setup_bridge, _open_skills_windows
_setup_bridge()

def simulate_tkinter_thread():
    time.sleep(0.5)
    print("Emitting open_skills_editor signal from background thread...")
    app_bridge.open_skills_editor.emit()

t = threading.Thread(target=simulate_tkinter_thread)
t.start()

# Run Qt loop briefly
start_time = time.time()
while time.time() - start_time < 2.0:
    app.processEvents()
    time.sleep(0.05)

t.join()
print(f"Open skills windows count: {len(_open_skills_windows)}")
assert len(_open_skills_windows) == 1, "Window was not opened via bridge!"
print("Test passed successfully!")
sys.exit(0)
