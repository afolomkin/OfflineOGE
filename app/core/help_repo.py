"""Справка учителя: темы в отдельной базе ``help.db``.

Справка не должна зависеть от ``database.db``: база школы бывает занята
другой копией программы, тяжёлые запросы к ней долгие, а подсказку нужно
показать сразу. Поэтому темы лежат в своей маленькой базе рядом с данными
(``help.db``), а картинки — в папке ``help_images``.

Читаются все темы одним запросом и кэшируются по времени изменения файла:
кнопки «?» спрашивают «есть ли тема для окна» на каждом построении формы,
и повторные запросы к диску не нужны.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime

#: Имя базы справки в папке данных.
FILENAME = "help.db"
#: Папка с картинками, вставленными в тексты тем.
IMAGES_FOLDER = "help_images"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS help_topics (
    id         TEXT PRIMARY KEY,
    window_key TEXT NOT NULL DEFAULT '',
    title      TEXT NOT NULL,
    summary    TEXT NOT NULL DEFAULT '',
    keywords   TEXT NOT NULL DEFAULT '',
    body_html  TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS help_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""


@dataclass(frozen=True)
class HelpTopic:
    """Одна тема справки.

    ``window_key`` — окно, к которому тема привязана: по нему кнопка «?»
    находит подсказку. Пустая строка — тема видна только в списке справки.
    ``body_html`` — фрагмент HTML с форматированием и картинками.
    """

    id: str
    title: str
    window_key: str = ""
    summary: str = ""
    keywords: str = ""
    body_html: str = ""
    updated_at: str = ""

    @property
    def search_text(self) -> str:
        """Строка для поиска: заголовок, описание, слова и текст без HTML."""
        import re

        plain = re.sub(r"<[^>]+>", " ", self.body_html or "")
        return " ".join(
            (self.title, self.summary, self.keywords, plain)
        ).lower()


def help_db_path(base_path: str) -> str:
    """Путь к базе справки для папки данных ``base_path``."""
    return os.path.join(str(base_path or ""), FILENAME)


def images_dir(base_path: str) -> str:
    """Папка с картинками справки (создаётся при первой вставке)."""
    return os.path.join(str(base_path or ""), IMAGES_FOLDER)


def _connect(base_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(help_db_path(base_path), timeout=3.0)
    conn.row_factory = sqlite3.Row
    return conn


def database_exists(base_path: str) -> bool:
    return os.path.isfile(help_db_path(base_path))


def _ensure_schema(conn: sqlite3.Connection) -> None:
    # Схема состоит из нескольких CREATE: ``execute`` принимает только один
    # запрос, а ``executescript`` молча пропускает уже созданные таблицы.
    conn.executescript(_SCHEMA)


def ensure_database(
    base_path: str,
    seed: tuple[HelpTopic, ...] = (),
    *,
    seed_version: int = 0,
) -> bool:
    """Создаёт ``help.db`` и дополняет её темами-образцами.

    Возвращает ``True``, когда база была создана этим вызовом.

    При первом создании в базу кладутся все темы-образцы. У существующей
    базы набор пополняется только при смене ``seed_version`` — и только
    недостающими темами: правки учителя не перезаписываются. Без версии
    новые образцы никогда бы не дошли до уже открытой справки.

    Если папка данных недоступна для записи, возвращает ``False`` —
    справка тогда работает по темам-образцам из памяти.
    """
    path = help_db_path(base_path)
    if not str(base_path or "").strip():
        return False
    created = not os.path.isfile(path)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with _connect(base_path) as conn:
            _ensure_schema(conn)
            current_version = _seed_version(conn)
            if created or int(seed_version) > current_version:
                _apply_seed(conn, seed, int(seed_version))
        _invalidate_cache(base_path)
        return created
    except (OSError, sqlite3.Error):
        return False


def _seed_version(conn: sqlite3.Connection) -> int:
    """Версия уже применённого набора тем-образцов."""
    try:
        row = conn.execute(
            "SELECT value FROM help_meta WHERE key = 'seed_version'"
        ).fetchone()
    except sqlite3.Error:
        return 0
    if row is None:
        return 0
    try:
        return int(row["value"])
    except (TypeError, ValueError):
        return 0


def _apply_seed(
    conn: sqlite3.Connection, seed: tuple[HelpTopic, ...], version: int
) -> None:
    """Добавляет недостающие темы-образцы и запоминает версию набора."""
    existing = {
        str(row["id"]) for row in conn.execute("SELECT id FROM help_topics")
    }
    for topic in seed:
        if topic.id in existing:
            continue
        _insert(conn, topic)
    conn.execute(
        "INSERT OR REPLACE INTO help_meta (key, value) VALUES "
        "('seed_version', ?)",
        (str(version),),
    )


# ------------------------------------------------------------------ чтение
_cache: dict[str, tuple[float, list[HelpTopic]]] = {}


def _invalidate_cache(base_path: str) -> None:
    _cache.pop(str(base_path or ""), None)


def _mtime(base_path: str) -> float:
    try:
        return os.path.getmtime(help_db_path(base_path))
    except OSError:
        return 0.0


def list_topics(base_path: str) -> list[HelpTopic]:
    """Все темы справки; повторные чтения — из кэша по mtime файла."""
    key = str(base_path or "")
    stamp = _mtime(key)
    cached = _cache.get(key)
    if cached is not None and cached[0] == stamp:
        return list(cached[1])
    topics: list[HelpTopic] = []
    if stamp:
        try:
            with _connect(key) as conn:
                _ensure_schema(conn)
                rows = conn.execute(
                    "SELECT id, window_key, title, summary, keywords, "
                    "body_html, updated_at FROM help_topics"
                ).fetchall()
        except sqlite3.Error:
            rows = []
        topics = [
            HelpTopic(
                id=str(row["id"]),
                window_key=str(row["window_key"] or ""),
                title=str(row["title"] or ""),
                summary=str(row["summary"] or ""),
                keywords=str(row["keywords"] or ""),
                body_html=str(row["body_html"] or ""),
                updated_at=str(row["updated_at"] or ""),
            )
            for row in rows
        ]
    _cache[key] = (stamp, topics)
    return list(topics)


def topic_for_window(base_path: str, window_key: str) -> HelpTopic | None:
    """Тема, привязанная к окну ``window_key``, или ``None``."""
    key = str(window_key or "").strip()
    if not key:
        return None
    for topic in list_topics(base_path):
        if topic.window_key == key:
            return topic
    return None


def has_topic_for_window(base_path: str, window_key: str) -> bool:
    return topic_for_window(base_path, window_key) is not None


def get_topic(base_path: str, topic_id: str) -> HelpTopic | None:
    wanted = str(topic_id or "")
    for topic in list_topics(base_path):
        if topic.id == wanted:
            return topic
    return None


# ------------------------------------------------------------------ запись
def _insert(conn: sqlite3.Connection, topic: HelpTopic) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO help_topics "
        "(id, window_key, title, summary, keywords, body_html, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            topic.id,
            topic.window_key,
            topic.title,
            topic.summary,
            topic.keywords,
            topic.body_html,
            topic.updated_at or _now(),
        ),
    )


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def save_topic(
    base_path: str,
    *,
    title: str,
    body_html: str,
    window_key: str = "",
    summary: str = "",
    keywords: str = "",
    topic_id: str = "",
) -> HelpTopic:
    """Сохраняет тему (новую или существующую) и возвращает запись.

    Окно держит одну тему: если к ``window_key`` уже привязана другая,
    прежняя остаётся в списке справки, но без окна.
    """
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("У темы нет заголовка")
    key = str(window_key or "").strip()
    topic = HelpTopic(
        id=str(topic_id or "").strip() or uuid.uuid4().hex[:12],
        window_key=key,
        title=clean_title,
        summary=str(summary or "").strip(),
        keywords=str(keywords or "").strip(),
        body_html=str(body_html or ""),
        updated_at=_now(),
    )
    with _connect(base_path) as conn:
        _ensure_schema(conn)
        if key:
            conn.execute(
                "UPDATE help_topics SET window_key = '' "
                "WHERE window_key = ? AND id <> ?",
                (key, topic.id),
            )
        _insert(conn, topic)
    _invalidate_cache(base_path)
    return topic


def delete_topic(base_path: str, topic_id: str) -> bool:
    """Удаляет тему. ``False`` — такой темы нет."""
    with _connect(base_path) as conn:
        _ensure_schema(conn)
        cursor = conn.execute(
            "DELETE FROM help_topics WHERE id = ?", (str(topic_id or ""),)
        )
        removed = cursor.rowcount > 0
    _invalidate_cache(base_path)
    return removed


# --------------------------------------------------------------- картинки
def save_image_bytes(
    base_path: str, data: bytes, extension: str = ".png"
) -> str:
    """Сохраняет картинку из буфера обмена и возвращает имя файла.

    Скриншот из буфера приходит уже готовыми байтами: файл на диске
    не нужен, поэтому пишем его сразу в папку справки.
    """
    payload = bytes(data or b"")
    if not payload:
        raise ValueError("Пустая картинка")
    suffix = str(extension or ".png").lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}:
        suffix = ".png"
    folder = images_dir(base_path)
    os.makedirs(folder, exist_ok=True)
    name = f"help_{uuid.uuid4().hex[:10]}{suffix}"
    with open(os.path.join(folder, name), "wb") as stream:
        stream.write(payload)
    return name


def save_image(base_path: str, source_path: str) -> str:
    """Копирует картинку в папку справки и возвращает имя файла.

    В тексте темы картинка ссылается на это имя: при показе справки
    ``QTextBrowser`` ищет файлы в :func:`images_dir`.
    """
    source = str(source_path or "")
    if not os.path.isfile(source):
        raise FileNotFoundError(source)
    folder = images_dir(base_path)
    os.makedirs(folder, exist_ok=True)
    extension = os.path.splitext(source)[1].lower() or ".png"
    name = f"help_{uuid.uuid4().hex[:10]}{extension}"
    shutil.copy2(source, os.path.join(folder, name))
    return name


def copy_images(base_path: str, source_dir: str) -> int:
    """Докладывает картинки-образцы в папку справки.

    Файлы с теми же именами не перезаписываются: учитель мог заменить
    скриншот своим. Возвращает число добавленных файлов.
    """
    source_root = str(source_dir or "")
    if not source_root or not os.path.isdir(source_root):
        return 0
    folder = images_dir(base_path)
    copied = 0
    try:
        os.makedirs(folder, exist_ok=True)
        for name in sorted(os.listdir(source_root)):
            source = os.path.join(source_root, name)
            target = os.path.join(folder, name)
            if not os.path.isfile(source) or os.path.exists(target):
                continue
            shutil.copy2(source, target)
            copied += 1
    except OSError:
        return copied
    return copied


__all__ = [
    "HelpTopic",
    "copy_images",
    "delete_topic",
    "database_exists",
    "ensure_database",
    "get_topic",
    "has_topic_for_window",
    "help_db_path",
    "images_dir",
    "list_topics",
    "save_image",
    "save_image_bytes",
    "save_topic",
    "topic_for_window",
]
