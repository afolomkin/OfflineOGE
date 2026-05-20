"""Мост для кросс-поточного создания Qt-окон из tkinter."""

from PySide6.QtCore import QObject, Signal


class _AppBridge(QObject):
    open_tasks_editor = Signal()

app_bridge = _AppBridge()
