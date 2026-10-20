import os
import sys

sys.path.insert(0, os.path.abspath("."))
from app import _state
_state.filepath = os.path.abspath("fle")

from PySide6.QtWidgets import QApplication
from qapp.editors.tasks_editor_qt import TasksEditorQt

app = QApplication(sys.argv)
win = TasksEditorQt()
win.resize(1300, 850)
win.show()

# 1. Проверяем, что по умолчанию включена сортировка по дате (убывание)
assert win.sort_mode == "date_desc", f"Expected date_desc, got {win.sort_mode}"
print(f"Total tasks loaded: {len(win.tasks)}")
assert len(win.tasks) > 900, f"Expected >900 tasks, got {len(win.tasks)}"

# Проверяем, что сверху самые последние задания
top_task = win.tasks[0]
print(f"Top task: {top_task['image_path']}, date: {top_task['date_str']}, mtime: {top_task['mtime']}")
assert top_task["mtime"] >= win.tasks[-1]["mtime"], "Top task should have mtime >= bottom task"
print("Sort by date_desc verified!")

# Снимок вкладки Текст
app.processEvents()
for _ in range(5):
    app.processEvents()
pixmap1 = win.grab()
pixmap1.save("scratch/tasks_editor_full_text.png")
print("Saved scratch/tasks_editor_full_text.png")

# Переключаем на вкладку Просмотр
win.tabs.setCurrentIndex(1)
app.processEvents()
for _ in range(5):
    app.processEvents()
pixmap2 = win.grab()
pixmap2.save("scratch/tasks_editor_full_preview.png")
print("Saved scratch/tasks_editor_full_preview.png")

# Проверяем поиск
win.search_input.setText("3013")
app.processEvents()
print(f"Filtered by search '3013': {len(win.tasks)} tasks")
assert len(win.tasks) >= 1, "Should find 3013"

# Сбрасываем поиск и проверяем фильтр
win.search_input.clear()
win._set_filter("5")
app.processEvents()
print(f"Filtered by task 5: {len(win.tasks)} tasks")
assert all(t["image_path"].startswith("5/") for t in win.tasks), "All tasks should start with 5/"

print("ALL TESTS PASSED SUCCESSFULLY!")
sys.exit(0)
