"""Доступ интерфейса к темам справки.

Тексты живут в ``help.db`` (см. :mod:`app.core.help_repo`). Здесь — то, что
нужно окнам: список тем, поиск и привязка к окну по ключу. Если базу
справки создать нельзя, работают темы-образцы из :mod:`seed`.
"""

from __future__ import annotations

from app import _state
from app.core import help_repo
from app.core.help_repo import HelpTopic
from app.ui_qt.help.seed import SEED_TOPICS, SEED_VERSION


def base_path() -> str:
    """Папка данных, в которой лежит ``help.db``."""
    return str(getattr(_state, "filepath", "") or "")


def topics() -> list[HelpTopic]:
    """Все темы справки, сначала свежие."""
    base = base_path()
    if not base:
        return list(SEED_TOPICS)
    try:
        help_repo.ensure_database(base, SEED_TOPICS, seed_version=SEED_VERSION)
    except Exception:  # noqa: BLE001 — справка нужнее, чем ошибка диска
        pass
    if not help_repo.database_exists(base):
        return list(SEED_TOPICS)
    try:
        items = help_repo.list_topics(base)
    except Exception:  # noqa: BLE001 — занятая/битая база не должна ломать окно
        return list(SEED_TOPICS)
    return sorted(
        items,
        key=lambda topic: (not bool(topic.window_key), topic.title.lower()),
    )


def topic_by_id(topic_id: str) -> HelpTopic | None:
    for topic in topics():
        if topic.id == str(topic_id or ""):
            return topic
    return None


def topic_for_window(window_key: str) -> HelpTopic | None:
    key = str(window_key or "").strip()
    if not key:
        return None
    for topic in topics():
        if topic.window_key == key:
            return topic
    return None


def has_topic_for_window(window_key: str) -> bool:
    return topic_for_window(window_key) is not None


def search_topics(query: str) -> list[HelpTopic]:
    """Темы, в которых встречается запрос (заголовок, слова, текст)."""
    needle = str(query or "").strip().lower()
    if not needle:
        return topics()
    return [topic for topic in topics() if needle in topic.search_text]


def save_topic(
    *,
    title: str,
    body_html: str,
    window_key: str = "",
    summary: str = "",
    keywords: str = "",
    topic_id: str = "",
) -> HelpTopic:
    return help_repo.save_topic(
        base_path(),
        title=title,
        body_html=body_html,
        window_key=window_key,
        summary=summary,
        keywords=keywords,
        topic_id=topic_id,
    )


def delete_topic(topic_id: str) -> bool:
    return help_repo.delete_topic(base_path(), topic_id)


def save_image(source_path: str) -> str:
    return help_repo.save_image(base_path(), source_path)


def save_image_bytes(data: bytes, extension: str = ".png") -> str:
    return help_repo.save_image_bytes(base_path(), data, extension)


def images_dir() -> str:
    return help_repo.images_dir(base_path())


__all__ = [
    "HelpTopic",
    "base_path",
    "delete_topic",
    "has_topic_for_window",
    "images_dir",
    "save_image",
    "save_image_bytes",
    "save_topic",
    "search_topics",
    "topic_by_id",
    "topic_for_window",
    "topics",
]
