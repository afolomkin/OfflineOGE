"""Мост для кросс-поточного создания Qt-окон: сигналы из фонового потока."""

from PySide6.QtCore import QObject, Signal


class _AppBridge(QObject):
    open_tasks_editor = Signal()
    tasks_editor_saved = Signal()
    open_skills_editor = Signal()
    skills_editor_saved = Signal()
    charts_refresh = Signal()
    # Администратор сменил эффект на главной — перерисовать слой без перезапуска.
    effects_changed = Signal()
    # (test_info, initial_task_idx) — открыть Qt-окно черновиков из Tk-админки
    open_draft_review = Signal(dict, int)

app_bridge = _AppBridge()
