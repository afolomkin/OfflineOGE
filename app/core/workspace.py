"""Создание и подключение папки данных предмета."""

from __future__ import annotations

import os
import shutil
import sys
from datetime import date

from app.core import drafts_repo, settings_repo
from app.core.app_paths import app_base_dir
from app.core.schema import ensure_full_schema
from app.core.subject_profile import (
    SubjectProfile,
    load_subject_profile,
    save_subject_profile,
)
from app.core.task_storage import LAYOUT_TASKS, TaskStorage


BASE_DIRS = ("teoriya", "Картинки")
# (имя в поставке, имя в папке предмета). Первый найденный источник выигрывает.
BUNDLED_ASSET_FILES = (
    ("logo-app.png", "logo.png"),
    ("logo.png", "logo.png"),
)


def _pictures_dir() -> str:
    """Каталог с базовыми картинками программы (dev и frozen-сборка)."""
    if getattr(sys, "frozen", False):
        root = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    else:
        root = app_base_dir()
    return os.path.join(root, ".any_files", "pictures")


def _copy_bundled_assets(base_path: str) -> None:
    source_dir = _pictures_dir()
    for source_name, target_name in BUNDLED_ASSET_FILES:
        target = os.path.join(base_path, target_name)
        if os.path.exists(target):
            continue
        source = os.path.join(source_dir, source_name)
        if not os.path.isfile(source):
            continue
        try:
            shutil.copyfile(source, target)
        except OSError as exc:
            print(f"[workspace] не удалось скопировать {source_name}: {exc}")


def _current_academic_year() -> str:
    today = date.today()
    start = today.year if today.month >= 9 else today.year - 1
    return f"{start}-{start + 1}"


def _set_default_if_missing(base_path: str, key: str, value) -> None:
    if settings_repo.get_setting(base_path, key, None) is None:
        settings_repo.set_setting(base_path, key, value)


def seed_workspace_defaults(
    base_path: str,
    profile: SubjectProfile,
    admin_password: str | None = None,
) -> None:
    """Добавляет в папку базовые каталоги, картинку и пресеты настроек.

    Существующие значения не перезаписываются, поэтому функция безопасна
    и для только что созданной, и для уже работающей папки предмета.
    """
    for name in BASE_DIRS:
        os.makedirs(os.path.join(base_path, name), exist_ok=True)
    _copy_bundled_assets(base_path)

    year = _current_academic_year()
    start, end = settings_repo.academic_year_to_date_range(year)
    _set_default_if_missing(base_path, "current_academic_year", year)
    _set_default_if_missing(base_path, "graph_start_date", start)
    _set_default_if_missing(base_path, "graph_end_date", end)
    _set_default_if_missing(base_path, "current_school", "")
    _set_default_if_missing(base_path, "organization_name", "")
    _set_default_if_missing(base_path, "subject_name", profile.name)
    _set_default_if_missing(base_path, "oge_name", profile.name)
    _set_default_if_missing(base_path, "task_count", profile.task_count)
    for key, value in profile.grade_thresholds.items():
        _set_default_if_missing(base_path, key, value)
    _set_default_if_missing(base_path, "internet_control", 0)
    _set_default_if_missing(base_path, "theory_perm_level", 0)
    _set_default_if_missing(base_path, "voice_input", 0)

    if admin_password:
        settings_repo.set_admin_password(base_path, admin_password)


def create_subject_workspace(
    base_path: str,
    profile: SubjectProfile,
    admin_password: str | None = None,
) -> str:
    """Создаёт новую папку предмета со схемой, профилем и ``tasks/1..N``."""
    base_path = os.path.abspath(base_path)
    os.makedirs(base_path, exist_ok=True)

    ensure_full_schema(base_path)
    drafts_repo.init_drafts_db(base_path)

    settings_repo.set_subject_name(base_path, profile.name)
    settings_repo.set_task_count(base_path, profile.task_count)
    thresholds = profile.grade_thresholds
    settings_repo.set_grade_thresholds(
        base_path,
        thresholds.get("grade_3_min", 4),
        thresholds.get("grade_4_min", 6),
        thresholds.get("grade_5_min", 9),
        thresholds.get("grade_2_min", 0),
    )

    profile = profile.updated(layout=LAYOUT_TASKS)
    save_subject_profile(base_path, profile)

    storage = TaskStorage(
        base_path,
        layout=LAYOUT_TASKS,
        task_numbers=profile.task_numbers(),
    )
    for number in profile.task_numbers():
        storage.ensure_task_dir(number)

    seed_workspace_defaults(base_path, profile, admin_password=admin_password)
    return base_path


def open_existing_workspace(base_path: str) -> str:
    """Дополняет существующую папку недостающими таблицами и базовыми файлами."""
    base_path = os.path.abspath(base_path)
    ensure_full_schema(base_path)
    drafts_repo.init_drafts_db(base_path)
    try:
        profile = load_subject_profile(base_path)
    except Exception as exc:
        print(f"[workspace] не удалось прочитать профиль: {exc}")
    else:
        seed_workspace_defaults(base_path, profile)
    return base_path
