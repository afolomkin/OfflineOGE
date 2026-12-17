"""Справочная система для учителя.

Тексты живут в отдельной базе ``help.db`` (см. ``app.core.help_repo``):
правятся в «Администратор» → «Справка», а окна только спрашивают тему по
ключу окна. Кнопка «?» появляется сама, когда для окна есть тема.
"""

from app.ui_qt.help.links import help_button, open_help, refresh_help
from app.ui_qt.help.service import topic_by_id, topic_for_window, topics
from app.ui_qt.help.targets import TARGETS, HelpTarget

__all__ = [
    "TARGETS",
    "HelpTarget",
    "help_button",
    "open_help",
    "refresh_help",
    "topic_by_id",
    "topic_for_window",
    "topics",
]
