"""Копирование программы в отдельную папку установки.

В раскладке школы рядом с ``start.exe`` лежат ``_internal``, ``set.txt``
и папка ``base`` с базой. ``set.txt`` указывает на ``base``; база, задания,
теория, картинки, черновики и backup в папку программы напрямую не попадают.

Источник программы:

* в собранной версии — сам запущенный ``.exe`` и его ``_internal``;
* при запуске из исходников — ``output/start`` в корне проекта.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from collections.abc import Callable

from app.core.app_paths import (
    DATA_DIRNAME,
    app_base_dir,
    atomic_write_text,
    normalize_folder,
    path_is_within,
    same_path,
    set_txt_value,
    validate_data_folder,
)

ProgressCallback = Callable[[int, int, str], None]

INTERNAL_DIRNAME = "_internal"
SET_TXT_FILENAME = "set.txt"


def _find_exe(folder: str) -> str:
    preferred = os.path.join(folder, "start.exe")
    if os.path.isfile(preferred):
        return preferred
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return ""
    for name in names:
        if name.lower().endswith(".exe"):
            return os.path.join(folder, name)
    return ""


def program_source() -> tuple[str, str] | None:
    """Возвращает ``(путь_к_exe, путь_к__internal)`` или ``None``."""
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        folder = os.path.dirname(exe)
    else:
        folder = os.path.join(app_base_dir(), "output", "start")
        exe = _find_exe(folder)

    internal = os.path.join(folder, INTERNAL_DIRNAME)
    if exe and os.path.isfile(exe) and os.path.isdir(internal):
        return exe, internal
    return None


def validate_program_folder(program_dir: str, data_dir: str) -> str:
    """Проверяет, что папка программы отделена от папки данных."""
    program = normalize_folder(program_dir)
    data = validate_data_folder(data_dir)
    if not program:
        raise ValueError("Папка программы не задана.")
    if same_path(program, data):
        raise ValueError(
            "Папка программы не может совпадать с папкой данных. "
            "start.exe, _internal и set.txt должны лежать отдельно."
        )
    if path_is_within(program, data):
        raise ValueError(
            "Папка программы и папка данных не должны находиться одна внутри "
            "другой. Выберите отдельные каталоги."
        )
    if path_is_within(data, program):
        # Допустимое исключение — раскладка школы: ``<школа>/base`` с базой
        # и ``start.exe``, ``_internal``, ``set.txt`` рядом с ``base``.
        nested_ok = same_path(os.path.dirname(data), program) and (
            os.path.basename(data).lower() == DATA_DIRNAME
        )
        if not nested_ok:
            raise ValueError(
                "Папка программы и папка данных не должны находиться одна "
                "внутри другой. Выберите отдельные каталоги."
            )
    return program


def _check_target(target_dir: str, source_exe: str, data_dir: str) -> None:
    source_dir = os.path.dirname(source_exe)
    validate_program_folder(target_dir, data_dir)
    if same_path(target_dir, source_dir):
        raise ValueError(
            "Нельзя копировать программу в текущую папку программы: "
            "она уже запущена из неё."
        )
    if path_is_within(target_dir, source_dir) or path_is_within(
        source_dir, target_dir
    ):
        raise ValueError(
            "Новая папка программы не должна находиться внутри текущей "
            "папки программы или содержать её."
        )


def write_workspace_pointer(target_dir: str, data_dir: str) -> str:
    """Пишет ``set.txt`` в папке программы с путём к папке данных.

    Раскладка школы (``<папка>/base``) записывается относительным ``base``:
    папку с программой можно скопировать на другой ПК или перенести.
    """
    folder = normalize_folder(target_dir)
    data_folder = normalize_folder(data_dir)
    if not folder:
        raise ValueError("Папка программы не задана.")
    if not data_folder:
        raise ValueError("Папка данных не задана.")
    path = os.path.join(folder, SET_TXT_FILENAME)
    atomic_write_text(path, set_txt_value(folder, data_folder))
    return path


def _copy_files(
    source_exe: str,
    source_internal: str,
    target_dir: str,
    progress: ProgressCallback | None,
) -> int:
    target_exe = os.path.join(target_dir, os.path.basename(source_exe))
    target_internal = os.path.join(target_dir, INTERNAL_DIRNAME)

    files: list[tuple[str, str]] = [(source_exe, target_exe)]

    def _walk_error(error: OSError) -> None:
        raise error

    for current, _dirs, names in os.walk(source_internal, onerror=_walk_error):
        relative = os.path.relpath(current, source_internal)
        destination_dir = (
            target_internal
            if relative == "."
            else os.path.join(target_internal, relative)
        )
        for name in names:
            files.append((os.path.join(current, name), os.path.join(destination_dir, name)))

    total = len(files)
    needed = 0
    for source_file, _target_file in files:
        try:
            needed += os.path.getsize(source_file)
        except OSError:
            pass
    try:
        free = shutil.disk_usage(target_dir).free
    except OSError:
        free = None
    if free is not None and free < needed:
        raise OSError(
            "Недостаточно места на диске: нужно "
            f"{needed / (1024 * 1024):.1f} МБ, свободно "
            f"{free / (1024 * 1024):.1f} МБ."
        )

    copied = 0
    for source_file, target_file in files:
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        if not same_path(source_file, target_file):
            for attempt in range(3):
                try:
                    shutil.copy2(source_file, target_file)
                    break
                except OSError:
                    # Антивирус или индексатор может кратко удерживать файл.
                    if attempt == 2:
                        raise
                    time.sleep(0.1)
        copied += 1
        if progress is not None:
            progress(copied, total, os.path.basename(target_file))
    return copied


def deploy_program(
    target_dir: str,
    *,
    data_folder: str,
    progress: ProgressCallback | None = None,
) -> dict[str, int | str]:
    """Копирует exe и ``_internal`` в отдельную папку программы.

    ``set.txt`` в этой папке указывает на ``data_folder``. Данные в папку
    программы не копируются. Если собранная программа не найдена,
    выбрасывает ``FileNotFoundError``.
    """
    folder = normalize_folder(target_dir)
    data = validate_data_folder(data_folder)
    source = program_source()
    if source is None:
        raise FileNotFoundError(
            "Не найдена собранная программа: нужны start.exe и папка _internal."
        )
    source_exe, source_internal = source
    _check_target(folder, source_exe, data)

    os.makedirs(folder, exist_ok=True)
    copied = _copy_files(source_exe, source_internal, folder, progress)
    pointer = write_workspace_pointer(folder, data)
    return {
        "files": copied,
        "folder": folder,
        "data_folder": data,
        "set_txt": pointer,
    }


__all__ = [
    "INTERNAL_DIRNAME",
    "ProgressCallback",
    "SET_TXT_FILENAME",
    "deploy_program",
    "program_source",
    "validate_program_folder",
    "write_workspace_pointer",
]
