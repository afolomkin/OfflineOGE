"""Пути запуска приложения: каталог программы и указатель ``set.txt``.

``set.txt`` хранит путь к папке данных (предмету). В dev-режиме файл
лежит в корне репозитория, в frozen-сборке — рядом с ``.exe``. Модуль
не создаёт папку данных сам: это делает мастер первого запуска.
"""

from __future__ import annotations

import os
import sys


def app_base_dir() -> str:
    """Каталог, рядом с которым лежит ``set.txt``."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.dirname(package_dir)


def set_txt_path() -> str:
    """Основной путь к ``set.txt``."""
    return os.path.join(app_base_dir(), "set.txt")


def _legacy_set_txt_paths() -> list[str]:
    package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [os.path.join(package_dir, "set.txt")]


def read_set_txt() -> str:
    """Читает путь к данным из ``set.txt``; пустая строка, если файла нет."""
    candidates = [set_txt_path(), *_legacy_set_txt_paths()]
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = f.read().strip()
        except OSError:
            continue
        if not raw:
            continue
        if os.path.isabs(raw):
            return os.path.normpath(raw)
        return os.path.normpath(os.path.join(os.path.dirname(path), raw))
    return ""


def write_set_txt(folder: str) -> str:
    """Записывает абсолютный путь к папке данных и возвращает путь файла."""
    folder = os.path.abspath(folder)
    path = set_txt_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(folder)
    return path


def database_path(folder: str) -> str:
    return os.path.join(folder, "database.db")


def has_database(folder: str) -> bool:
    return bool(folder) and os.path.isfile(database_path(folder))
