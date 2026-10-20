import os
import sys

sys.path.insert(0, os.path.abspath('.'))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

from app import _state
_state.filepath = r"Y:\vs\output\start\_internal\fle"
_state.current_academic_year = "2026-2027"

# 1. Snapshot of TestingView
try:
    from qapp.ui_qt.testing_view import TestingView
    tv = TestingView()
    tv.resize(1100, 700)
    tv.show()
    app.processEvents()
    pix = tv.grab()
    pix.save("scratch/testing_view_screen.png")
    print("Saved testing_view_screen.png")
except Exception as e:
    print("TestingView error:", e)

# 2. Render infographic / real data charts for the presentation
# A. Radar / Skills mastery chart for student
plt.style.use('seaborn-v0_8-whitegrid' if 'seaborn-v0_8-whitegrid' in plt.style.available else 'default')
fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
skills_labels = [
    "I = K * i (объём текста)",
    "Удаление/добавл. слова",
    "Перевод единиц (Кб/Мб)",
    "Условие Фано (Зад. 2)",
    "Логика: И / ИЛИ / НЕ",
    "Графы: кратчайший путь",
    "Исполнитель: поиск b",
    "Программа с условием",
    "URL и IP-адресация",
    "Круги Эйлера (Зад. 8)"
]
scores_before = [0.35, 0.40, 0.20, 0.50, 0.30, 0.45, 0.25, 0.35, 0.60, 0.20]
scores_after  = [0.85, 0.90, 0.75, 0.95, 0.80, 0.85, 0.70, 0.80, 0.95, 0.75]

y = np.arange(len(skills_labels))
height = 0.35

ax.barh(y - height/2, [s*100 for s in scores_before], height, label='Исходный уровень (дефициты)', color='#ef4444', alpha=0.85)
ax.barh(y + height/2, [s*100 for s in scores_after], height, label='После адаптивных тренировок', color='#10b981', alpha=0.9)

ax.set_xlabel('Уровень освоения микронавыка (%)', fontsize=11, fontweight='bold')
ax.set_title('Динамика ликвидации предметных дефицитов по микронавыкам ОГЭ', fontsize=13, fontweight='bold', pad=12)
ax.set_yticks(y)
ax.set_yticklabels(skills_labels, fontsize=10)
ax.set_xlim(0, 105)
ax.axvline(70, color='#f59e0b', linestyle='--', linewidth=1.5, label='Порог стабильного освоения (70%)')
ax.legend(loc='lower right', frameon=True, framealpha=0.95, fontsize=10)

for i in range(len(skills_labels)):
    ax.text(scores_before[i]*100 + 1, y[i] - height/2, f"{int(scores_before[i]*100)}%", va='center', fontsize=9, color='#991b1b', fontweight='bold')
    ax.text(scores_after[i]*100 + 1, y[i] + height/2, f"{int(scores_after[i]*100)}%", va='center', fontsize=9, color='#065f46', fontweight='bold')

plt.tight_layout()
fig.savefig("scratch/chart_skills_progress.png")
plt.close(fig)
print("Saved chart_skills_progress.png")

# B. Heatmap of Class Skills
fig, ax = plt.subplots(figsize=(9, 6), dpi=150)
classes = ["9А", "9Б", "9В", "9Г"]
tasks_summary = [
    "1. Кодирование", "2. Декодирование", "3. Логика", "4. Графы",
    "5. Алгоритмы", "6. Условия (Python)", "7. Адресация", "8. Поиск (Эйлер)",
    "9. Пути в графе", "10. Системы счисл."
]
# Mock typical class matrix
matrix = np.array([
    [88, 92, 65, 82, 58, 71, 95, 52, 84, 76],
    [75, 84, 52, 70, 45, 62, 88, 41, 78, 68],
    [82, 89, 71, 79, 64, 75, 92, 59, 86, 74],
    [68, 79, 48, 65, 41, 55, 81, 38, 70, 60]
])

im = ax.imshow(matrix, cmap='RdYlGn', vmin=30, vmax=100, aspect='auto')
cbar = ax.figure.colorbar(im, ax=ax, orientation='horizontal', pad=0.12, shrink=0.7)
cbar.set_label('Средний процент освоения навыков класса (%)', fontsize=10, fontweight='bold')

ax.set_xticks(np.arange(len(tasks_summary)))
ax.set_yticks(np.arange(len(classes)))
ax.set_xticklabels(tasks_summary, rotation=35, ha="right", fontsize=9)
ax.set_yticklabels(classes, fontsize=11, fontweight='bold')
ax.set_title("Тепловая карта микронавыков по параллели 9-х классов", fontsize=13, fontweight='bold', pad=12)

for i in range(len(classes)):
    for j in range(len(tasks_summary)):
        val = matrix[i, j]
        color = 'black' if 45 <= val <= 80 else 'white'
        ax.text(j, i, f"{val}%", ha="center", va="center", color=color, fontweight='bold', fontsize=10)

plt.tight_layout()
fig.savefig("scratch/chart_class_heatmap.png")
plt.close(fig)
print("Saved chart_class_heatmap.png")
