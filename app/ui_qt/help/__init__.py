"""Справочная система для учителя.

Текст справки живёт отдельно от интерфейса: темы лежат в ``topics``, окно
умеет только показать выбранную. Кнопка «?» рядом с формой открывает тему
по ``id`` — формулировки можно переписать, не задевая интерфейс.
"""

from app.ui_qt.help.links import help_button, open_help
from app.ui_qt.help.topics import TOPICS, HelpTopic, find_topics, topic_by_id

__all__ = [
    "TOPICS",
    "HelpTopic",
    "find_topics",
    "help_button",
    "open_help",
    "topic_by_id",
]
