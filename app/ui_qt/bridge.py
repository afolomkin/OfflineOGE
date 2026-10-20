"""Мост для кросс-поточного создания Qt-окон из tkinter."""

from PySide6.QtCore import QObject, Signal


class _AppBridge(QObject):
    open_tasks_editor = Signal()
    tasks_editor_saved = Signal()
    open_skills_editor = Signal()
    skills_editor_saved = Signal()
    charts_refresh = Signal()

app_bridge = _AppBridge()
