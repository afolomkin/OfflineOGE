"""Пути запуска приложения: каталог программы и указатель ``set.txt``.

``set.txt`` хранит путь к папке данных (предмету). В dev-режиме файл
лежит в корне репозитория, в frozen-сборке — рядом с ``.exe``. Модуль
не создаёт папку данных сам: это делает мастер первого запуска.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

#: Папка с базой внутри папки школы: ``<школа>/base``. Рядом с ней лежат
#: ``start.exe``, ``_internal`` и ``set.txt``.
DATA_DIRNAME = "base"


def school_data_folder(school_folder: str) -> str:
    """Путь к папке данных внутри папки школы (``<школа>/base``)."""
    school = normalize_folder(school_folder)
    return os.path.join(school, DATA_DIRNAME) if school else ""


def atomic_write_text(path: str, text: str) -> str:
    """Атомарно записывает текст: временный файл рядом и ``os.replace``.

    Так ``set.txt`` не останется пустым или обрезанным, если запись
    прервётся (закрытие программы, сбой питания, занятый файл).
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=".tmp-", suffix=".txt", dir=folder
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            try:
                os.fsync(stream.fileno())
            except OSError:
                # На некоторых сетевых дисках fsync не поддерживается.
                pass
        for attempt in range(3):
            try:
                os.replace(temporary, path)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return path


def app_base_dir() -> str:
    """Каталог, рядом с которым лежит ``set.txt``."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.dirname(package_dir)


def resource_path(name: str) -> str:
    """Путь к служебному файлу программы (иконка и т.п.).

    В PyInstaller onedir ресурсы лежат не рядом с ``start.exe``, а внутри
    ``_internal`` — этот каталог приходит в ``sys._MEIPASS``. В dev-режиме
    файлы ищутся в корне репозитория.
    """
    base = getattr(sys, "_MEIPASS", "") or app_base_dir()
    return os.path.join(base, name)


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
        # Блокнот сохраняет UTF-8 с BOM: без этой очистки путь становится
        # относительным, и программа показывает мастер первого запуска.
        raw = raw.lstrip("\ufeff").strip()
        if not raw:
            continue
        if os.path.isabs(raw):
            return os.path.normpath(raw)
        return os.path.normpath(os.path.join(os.path.dirname(path), raw))
    return ""


def set_txt_value(program_folder: str, data_folder: str) -> str:
    """Что записать в ``set.txt``: ``base`` или полный путь к данным.

    Для раскладки школы (``<папка программы>/base``) достаточно имени
    подпапки: папку с программой можно перенести или скопировать на другой
    ПК, и ``start.exe`` всё равно найдёт базу рядом с собой. Такая запись
    ещё и короче полного пути. В остальных раскладках (данные на сервере
    или в отдельной папке) пишется полный путь.
    """
    program = normalize_folder(program_folder)
    data = normalize_folder(data_folder)
    if not data:
        return ""
    school_layout = (
        bool(program)
        and os.path.basename(data).lower() == DATA_DIRNAME
        and same_path(os.path.dirname(data), program)
    )
    return DATA_DIRNAME if school_layout else data


def write_set_txt(folder: str) -> str:
    """Записывает путь к папке данных и возвращает путь файла.

    Для раскладки ``<папка программы>/base`` пишется относительный путь
    ``base`` — папка школы остаётся переносимой.
    """
    value = set_txt_value(app_base_dir(), folder)
    if not value:
        raise ValueError("Папка данных не задана.")
    path = set_txt_path()
    atomic_write_text(path, value)
    return path


def normalize_folder(folder: str) -> str:
    """Приводит путь к абсолютному нормализованному виду."""
    value = str(folder or "").strip().strip('"').strip("'")
    if not value:
        return ""
    return os.path.normpath(os.path.abspath(os.path.expanduser(value)))


def same_path(first: str, second: str) -> bool:
    """Сравнивает пути без учёта регистра (важно для Windows)."""
    first = normalize_folder(first)
    second = normalize_folder(second)
    return bool(first and second) and os.path.normcase(first) == os.path.normcase(
        second
    )


def path_is_within(path: str, parent: str) -> bool:
    """``True``, если ``path`` находится внутри ``parent``."""
    path = normalize_folder(path)
    parent = normalize_folder(parent)
    if not path or not parent:
        return False
    try:
        common = os.path.commonpath([path, parent])
    except ValueError:
        return False
    return os.path.normcase(common) == os.path.normcase(parent)


def data_folder_conflict(folder: str) -> str:
    """Проверяет, что папка данных отделена от папки программы.

    Рядом с ``start.exe`` должны оставаться только ``start.exe``,
    ``set.txt``, ``_internal`` и папка ``base``. Поэтому база, задания,
    теория, картинки, backup и черновики не должны попадать в каталог
    программы напрямую — только внутрь ``base``.
    """
    data_folder = normalize_folder(folder)
    if not data_folder:
        return ""
    program_folder = normalize_folder(app_base_dir())
    if same_path(data_folder, program_folder):
        return (
            "Папка данных не может совпадать с папкой программы. "
            "Рядом с start.exe должны оставаться только start.exe, set.txt, "
            "_internal и папка base. Выберите отдельную папку данных."
        )
    if path_is_within(data_folder, program_folder):
        # Исключение — раскладка школы: <папка программы>/base. Рядом с
        # start.exe остаются только start.exe, set.txt, _internal и base.
        school_layout = same_path(
            os.path.dirname(data_folder), program_folder
        ) and os.path.basename(data_folder).lower() == DATA_DIRNAME
        if not school_layout:
            return (
                "Папка данных не может находиться внутри папки программы. "
                "Выберите отдельную папку — локальную или на сервере."
            )
    if path_is_within(program_folder, data_folder):
        return (
            "Папка программы не должна находиться внутри папки данных. "
            "Выберите отдельную папку данных."
        )
    return ""


def validate_data_folder(folder: str) -> str:
    """Возвращает нормализованный путь или выбрасывает ``ValueError``."""
    data_folder = normalize_folder(folder)
    if not data_folder:
        raise ValueError("Папка данных не задана.")
    conflict = data_folder_conflict(data_folder)
    if conflict:
        raise ValueError(conflict)
    return data_folder


def database_path(folder: str) -> str:
    return os.path.join(folder, "database.db")


def has_database(folder: str) -> bool:
    return bool(folder) and os.path.isfile(database_path(folder))
