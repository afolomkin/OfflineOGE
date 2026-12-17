"""Создание и подключение папки данных предмета."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import time
from datetime import date, datetime

from app.core import db_guard, drafts_repo, log_repo, program_sync, settings_repo
from app.core.app_paths import app_base_dir, validate_data_folder
from app.core.backup import create_migration_backup
from app.core.db_pool import sqlite_uri
from app.core.schema import SCHEMA_VERSION, ensure_full_schema, schema_version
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

#: Оформление только что созданной базы: светлая тема и никаких новогодних
#: эффектов. Ключи те же, что читают ``app/ui_qt/effects.py``,
#: ``app/ui_qt/new_year.py`` и ``app/core/theme_state.py``. Пишутся только
#: при создании базы — существующие установки не трогаем: если ключа нет,
#: остаются их собственные значения по умолчанию.
NEW_WORKSPACE_UI_DEFAULTS: dict[str, str | int] = {
    "ui_theme": "light",
    "ui_effect": "none",
    "ui_snowman": 0,
    "ui_test_newyear": 0,
    "ui_test_santa": 0,
    "ui_ny_garland": 0,
    "ui_ny_tree": 0,
    "ui_ny_result": 0,
}


def _pictures_dir() -> str:
    """Каталог с базовыми картинками программы (dev и frozen-сборка)."""
    if getattr(sys, "frozen", False):
        root = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    else:
        root = app_base_dir()
    return os.path.join(root, ".any_files", "pictures")


def bundled_logo_source() -> str:
    """Логотип в поставке программы (dev-каталог или frozen-сборка)."""
    source_dir = _pictures_dir()
    for source_name, target_name in BUNDLED_ASSET_FILES:
        if target_name != "logo.png":
            continue
        source = os.path.join(source_dir, source_name)
        if os.path.isfile(source):
            return source
    return ""


def logo_path_for(base_path: str | None) -> str:
    """Логотип для окон: файл папки предмета, иначе логотип поставки.

    Если в папке предмета картинки нет, она копируется туда при первом
    показе. Так базы, созданные сборкой без логотипа, лечатся сами.
    """
    source = bundled_logo_source()
    if not base_path:
        return source
    target = os.path.join(base_path, "logo.png")
    if os.path.isfile(target):
        return target
    if not source:
        return ""
    try:
        shutil.copyfile(source, target)
    except OSError as exc:
        print(f"[workspace] не удалось скопировать логотип: {exc}")
        return source
    return target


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


def seed_workspace_defaults(
    base_path: str,
    profile: SubjectProfile,
    admin_password: str | None = None,
    *,
    clean_ui: bool = False,
) -> None:
    """Добавляет в папку базовые каталоги, картинку и пресеты настроек.

    Существующие значения не перезаписываются, поэтому функция безопасна
    и для только что созданной, и для уже работающей папки предмета.

    ``clean_ui=True`` — только для новой базы: вместе с обычными пресетами
    записываются светлая тема и выключенные новогодние оформления
    (:data:`NEW_WORKSPACE_UI_DEFAULTS`). При обычном открытии базы этот
    набор не пишется, чтобы не отключать оформление там, где его уже
    включали.
    """
    for name in BASE_DIRS:
        os.makedirs(os.path.join(base_path, name), exist_ok=True)
    _copy_bundled_assets(base_path)

    year = _current_academic_year()
    start, end = settings_repo.academic_year_to_date_range(year)
    defaults = {
        "current_academic_year": year,
        "graph_start_date": start,
        "graph_end_date": end,
        "current_school": "",
        "organization_name": "",
        "subject_name": profile.name,
        "oge_name": profile.name,
        "task_count": profile.task_count,
        "internet_control": 0,
        "theory_perm_level": 0,
        "voice_input": 0,
    }
    defaults.update(profile.grade_thresholds)
    if clean_ui:
        defaults.update(NEW_WORKSPACE_UI_DEFAULTS)

    # Одним SELECT проверяем все ключи: на сетевой папке это в разы быстрее
    # десятка отдельных соединений, а запись выполняется только для новых.
    existing = settings_repo.get_settings(base_path, defaults.keys())
    for key, value in defaults.items():
        if key not in existing:
            settings_repo.set_setting(base_path, key, value)

    if admin_password:
        settings_repo.set_admin_password(base_path, admin_password)


#: Таблицы, которые переносятся в новую базу: задания, уровни и микронавыки.
CONTENT_TABLES = ("skills", "tasks", "task_skills")

#: Таблицы, которые очищаются в импортированной (новой) базе: выполненные
#: тесты. Журнал теперь в отдельной ``logs.db`` и очищается там же, задания,
#: микронавыки, ученики и настройки не трогаются.
CLEARED_TABLES = ("test_history",)

#: Метка копии базы, откладываемой перед очисткой при импорте.
BEFORE_IMPORT_TAG = ".before-import_"


def _column_names(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(row[1]) for row in conn.execute(f'PRAGMA table_info("{table}")')]


def _copy_content_tables(source_db: str, target_db: str) -> dict[str, int]:
    """Копирует ``skills``, ``tasks`` и ``task_skills`` в пустую новую базу."""
    src = sqlite3.connect(sqlite_uri(source_db), uri=True, timeout=30)
    dst = sqlite3.connect(target_db, timeout=30)
    counts: dict[str, int] = {}
    try:
        for table in CONTENT_TABLES:
            if not _column_names(dst, table):
                raise ValueError(f"В новой базе нет таблицы {table}")
            occupied = dst.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            if occupied:
                raise ValueError(
                    f"В новой базе таблица {table} уже содержит {occupied} строк"
                )
        dst.execute("BEGIN IMMEDIATE")
        for table in CONTENT_TABLES:
            src_cols = _column_names(src, table)
            dst_cols = set(_column_names(dst, table))
            columns = [name for name in src_cols if name in dst_cols]
            if not columns:
                counts[table] = 0
                continue
            quoted = ", ".join(f'"{name}"' for name in columns)
            placeholders = ", ".join("?" for _ in columns)
            rows = src.execute(f'SELECT {quoted} FROM "{table}"').fetchall()
            if rows:
                dst.executemany(
                    f'INSERT INTO "{table}" ({quoted}) VALUES ({placeholders})',
                    rows,
                )
            counts[table] = len(rows)
        dst.commit()
    except Exception:
        dst.rollback()
        raise
    finally:
        src.close()
        dst.close()
    return counts


def _copy_theory_files(source_path: str, target_path: str) -> int:
    """Копирует картинки теории, не перенося устаревший ``perm.txt``."""
    source_root = os.path.join(source_path, "teoriya")
    if not os.path.isdir(source_root):
        return 0
    target_root = os.path.join(target_path, "teoriya")
    copied = 0
    for current, _dirs, files in os.walk(source_root):
        relative = os.path.relpath(current, source_root)
        destination = (
            target_root if relative == "." else os.path.join(target_root, relative)
        )
        os.makedirs(destination, exist_ok=True)
        for name in files:
            if name.lower() == "perm.txt":
                continue
            source_file = os.path.join(current, name)
            try:
                shutil.copy2(source_file, os.path.join(destination, name))
            except OSError as exc:
                print(f"[workspace] не удалось скопировать теорию {name}: {exc}")
                continue
            copied += 1
    return copied


def copy_subject_content(
    source_path: str,
    target_path: str,
    task_numbers=None,
) -> dict[str, int]:
    """Переносит задания, уровни, микронавыки и файлы в новую папку.

    Ученики, тесты, сообщения и настройки не копируются: новая школа
    начинается с пустого списка учеников.
    """
    source_path = os.path.abspath(source_path)
    target_path = os.path.abspath(target_path)
    source_db = os.path.join(source_path, "database.db")
    target_db = os.path.join(target_path, "database.db")
    if not os.path.isfile(source_db):
        raise FileNotFoundError(f"В источнике нет database.db: {source_path}")
    if os.path.normcase(source_path) == os.path.normcase(target_path):
        raise ValueError("Источник и новая база совпадают")

    counts = _copy_content_tables(source_db, target_db)

    source_storage = TaskStorage(source_path, task_numbers=[])
    numbers = set(source_storage.discover_task_numbers())
    if task_numbers:
        numbers |= {int(number) for number in task_numbers}
    target_storage = TaskStorage(
        target_path,
        layout=LAYOUT_TASKS,
        task_numbers=sorted(numbers),
    )
    files = 0
    for number in sorted(numbers):
        destination = target_storage.ensure_task_dir(number)
        for name, source_file in source_storage.task_files(number):
            try:
                shutil.copy2(source_file, os.path.join(destination, name))
            except OSError as exc:
                print(f"[workspace] не удалось скопировать {name}: {exc}")
                continue
            files += 1

    counts["files"] = files
    counts["theory"] = _copy_theory_files(source_path, target_path)
    return counts


def create_subject_workspace(
    base_path: str,
    profile: SubjectProfile,
    admin_password: str | None = None,
    copy_from: str = "",
    *,
    stage=None,
) -> str:
    """Создаёт новую папку предмета со схемой, профилем и ``tasks/1..N``.

    ``stage(text)`` — необязательный отчёт о текущем шаге для окна прогресса:
    на сетевом диске создание базы идёт минутами.
    """

    def report(text: str) -> None:
        if stage is not None:
            stage(text)

    report("Проверяем папку данных…")
    base_path = validate_data_folder(base_path)
    os.makedirs(base_path, exist_ok=True)

    report("Создаём таблицы базы…")
    ensure_full_schema(base_path)
    report("Готовим базы черновиков и журнала…")
    drafts_repo.init_drafts_db(base_path)
    log_repo.init_logs_db(base_path)

    report("Записываем настройки предмета…")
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
    numbers = list(profile.task_numbers())
    if numbers:
        report(f"Создаём папки заданий: {numbers[0]}–{numbers[-1]}…")
    for number in numbers:
        storage.ensure_task_dir(number)

    report("Заполняем базу начальными данными…")
    seed_workspace_defaults(
        base_path, profile, admin_password=admin_password, clean_ui=True
    )
    if copy_from:
        report("Копируем задания из выбранной папки…")
        copy_subject_content(
            copy_from,
            base_path,
            task_numbers=profile.task_numbers(),
        )
    # Папка обновления рядом с базой: памятка о том, что сюда класть сборку.
    report("Готовим папку обновления программы…")
    program_sync.prepare_source_folder(base_path)
    return base_path


def _maintain_before_migration(base_path: str) -> None:
    """Резервная копия основной базы только перед реальной миграцией схемы.

    При обычном запуске ничего не копируется и не проверяется: на сетевой
    папке суточная копия и ``quick_check`` читали всю базу (замер — 2,2 с)
    на каждом старте у каждого компьютера. Копию вручную можно сделать в
    «Админка → Здоровье базы»; обязательная страховка остаётся только перед
    сменой версии схемы, когда база действительно будет изменена.

    Копируется только ``database.db``: миграция не трогает ``drafts.db`` и
    ``logs.db``, а их копирование на сетевой папке занимало минуты и всё это
    время удерживало базу. Свежая копия не дублируется (см.
    :func:`app.core.backup.create_migration_backup`).
    """
    try:
        if schema_version(base_path) >= SCHEMA_VERSION:
            return
        started = time.monotonic()
        result = create_migration_backup(base_path)
        elapsed = time.monotonic() - started
    except Exception as exc:
        print(f"[workspace] копия перед миграцией: {exc}")
        return
    if result.created:
        names = ", ".join(os.path.basename(path) for path in result.created)
        print(f"[backup] копия перед миграцией за {elapsed:.1f} с: {names}")
    elif result.error:
        print(f"[backup] {result.error}")
    elif result.skipped:
        print(f"[backup] копия перед миграцией пропущена: {result.skipped}")



def open_existing_workspace(base_path: str) -> str:
    """Дополняет существующую папку недостающими таблицами и базовыми файлами."""
    base_path = os.path.abspath(base_path)
    # Копия обязательна до миграции схемы. Раньше обслуживание выполнялось
    # после открытия папки, когда ensure_full_schema уже могла изменить базу.
    _maintain_before_migration(base_path)
    ensure_full_schema(base_path)
    drafts_repo.init_drafts_db(base_path)
    log_repo.init_logs_db(base_path)
    try:
        profile = load_subject_profile(base_path)
    except Exception as exc:
        print(f"[workspace] не удалось прочитать профиль: {exc}")
    else:
        seed_workspace_defaults(base_path, profile)
    # Импорт и обычное открытие: папка обновления с памяткой должна быть
    # на месте сразу, в том числе в уже существующих установках.
    program_sync.prepare_source_folder(base_path)
    return base_path


def _save_before_import(db_path: str) -> str:
    """Копия базы перед очисткой импорта.

    Очистка необратима, а импортируемая папка может оказаться своей же
    рабочей базой: копия рядом — единственный способ вернуть результаты.
    """
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = f"{db_path}{BEFORE_IMPORT_TAG}{stamp}"
    try:
        shutil.copy2(db_path, target)
    except OSError as exc:
        print(f"[workspace] копия перед импортом не создана: {exc}")
        return ""
    return target


def _invalidate_after_import(base_path: str) -> None:
    """Сбрасывает соединения пула и кэш справочников после очистки баз."""
    try:
        from app.core import db_pool, ref_cache
    except Exception:
        return
    for name in ("database.db", "drafts.db", "logs.db"):
        path = os.path.join(base_path, name)
        try:
            db_pool.close_connection(path)
        except Exception:
            pass
        try:
            ref_cache.invalidate(path)
        except Exception:
            pass


def clear_imported_results(base_path: str) -> dict[str, int]:
    """Готовит импортированную базу к работе: убирает чужие результаты.

    Очищаются выполненные тесты (``test_history``), журнал и ошибки в
    ``logs.db`` и все черновики из ``drafts.db``. Производные от
    тестов поля учеников (``avg``, ``level``, ``skills``) обнуляются, иначе
    отчёты показывали бы баллы удалённых работ. Сами ученики, задания,
    микронавыки и настройки остаются: при импорте список класса для новой
    школы загружается заново.

    Перед очисткой рядом кладутся копии
    ``database.db.before-import_<штамп>`` (и ``logs.db``, если он есть).
    Возвращает число удалённых строк по таблицам плюс ``drafts``.
    """
    db_path = os.path.join(base_path, "database.db")
    if not os.path.isfile(db_path):
        raise FileNotFoundError(f"нет database.db: {base_path}")
    _save_before_import(db_path)
    logs_path = log_repo.get_logs_db_path(base_path)
    logs_existed = os.path.isfile(logs_path)

    counts: dict[str, int] = {}
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        # Массовая очистка может идти минутами: под long_operation сторож
        # не принимает её за зависание и не прерывает запись.
        with db_guard.long_operation("очистка импортированной базы"):
            conn.execute("BEGIN IMMEDIATE")
            for table in CLEARED_TABLES:
                if not _column_names(conn, table):
                    counts[table] = 0
                    continue
                counts[table] = int(
                    conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                )
                conn.execute(f'DELETE FROM "{table}"')
            # Старые базы держали журнал и ошибки в основной: при импорте
            # они тоже не нужны, иначе первый запуск перенесёт их в logs.db.
            for table in ("app_log", "task_mistakes"):
                if not _column_names(conn, table):
                    continue
                if not logs_existed:
                    # logs.db ещё нет — эти строки и есть весь журнал.
                    counts[table] = counts.get(table, 0) + int(
                        conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                    )
                conn.execute(f'DELETE FROM "{table}"')
            if _column_names(conn, "students"):
                rows = conn.execute(
                    "SELECT COUNT(*) FROM students "
                    "WHERE COALESCE(avg, 0) <> 0 OR COALESCE(level, 0) <> 0 "
                    "OR COALESCE(skills, '{}') NOT IN ('', '{}')"
                ).fetchone()[0]
                counts["students_reset"] = int(rows)
                conn.execute("UPDATE students SET avg = 0, level = 0, skills = '{}'")
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    counts["drafts"] = drafts_repo.clear_all_drafts(base_path)
    # Журнал и ошибки — в отдельной logs.db: чистим там, не трогая основную.
    try:
        if logs_existed:
            _save_before_import(logs_path)
        for key, value in log_repo.clear_all_logs(base_path).items():
            counts[key] = counts.get(key, 0) + value
    except Exception as exc:  # noqa: BLE001 — очистка журнала необязательна
        print(f"[workspace] журнал не очищен: {exc}")
    _invalidate_after_import(base_path)
    return counts
