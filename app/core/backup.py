"""Резервные копии баз и проверка целостности SQLite.

Копии делаются штатным API ``sqlite3.Connection.backup``: он безопасен для
открытой базы (в отличие от копирования файла) и корректно переносит
страницы WAL. Хранятся рядом с данными, в ``<папка данных>/backup``.

Копия пишется в ``<target>.part``: готовая копия — только файл, прошедший
``PRAGMA quick_check`` и переименованный в ``target`` через ``os.replace``.
Оборванная копия удаляется и никогда не считается валидной.

Запуск приложения больше не обслуживает базу автоматически: суточная копия
и ``PRAGMA quick_check`` читали весь файл при каждом старте (на сетевой
папке — секунды у каждого компьютера). Копии создаются вручную из
«Админка → Здоровье базы» или автоматически перед миграцией схемы,
которая реально меняет базу. Ошибки никогда не пробрасываются наружу —
приложение должно запускаться даже при занятом или недоступном файле.
"""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime

BACKUP_DIRNAME = "backup"
BACKUP_EXT = ".db"

#: Суффикс временного файла копии. В списки копий ``.part`` не попадает:
#: готовым считается только файл, проверенный и переименованный в ``.db``.
PART_SUFFIX = ".part"

#: Временный файл-блокировка, чтобы несколько компьютеров не делали
#: суточную копию одновременно на общей сетевой папке.
LOCK_FILENAME = ".backup.lock"
LOCK_STALE_SECONDS = 15 * 60

#: Сколько последних копий каждого файла хранить.
KEEP_BACKUPS = 12

#: Не чаще одной автоматической копии в сутки (в часах).
MIN_INTERVAL_HOURS = 20.0

#: Файлы, которые имеет смысл сохранять: основная база и черновики.
DATABASES = ("database.db", "drafts.db")


@dataclass(frozen=True)
class BackupResult:
    """Итог обслуживания: что создано, что удалено, что с целостностью."""

    created: tuple[str, ...] = ()
    skipped: str = ""
    removed: tuple[str, ...] = ()
    integrity: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


@dataclass(frozen=True)
class BackupInfo:
    """Одна копия в папке ``backup``."""

    path: str
    size: int
    modified: float

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


def backup_dir(base_path: str) -> str:
    """Путь к папке резервных копий внутри папки данных."""
    return os.path.join(base_path, BACKUP_DIRNAME)


def _database_path(base_path: str, name: str = "database.db") -> str:
    return os.path.join(base_path, name)


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _unique_target(directory: str, stem: str, stamp: str) -> str:
    """Имя копии; при совпадении секунды добавляет ``_2``, ``_3`` и т. д."""
    target = os.path.join(directory, f"{stem}_{stamp}{BACKUP_EXT}")
    counter = 2
    while os.path.exists(target):
        target = os.path.join(directory, f"{stem}_{stamp}_{counter}{BACKUP_EXT}")
        counter += 1
    return target


def _verify_copy(path: str) -> None:
    """Проверяет копию ``PRAGMA quick_check``; при ошибке бросает исключение.

    Копия считается годной только при ответе ``ok``. Повреждённый или
    недописанный файл даёт другой ответ (или ``sqlite3.Error``) и не
    переименовывается в готовую копию.
    """
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
    finally:
        conn.close()
    message = str(row[0]) if row else "нет ответа"
    if message.lower() != "ok":
        raise sqlite3.DatabaseError(f"quick_check: {message}")


def _copy_sqlite(source: str, target: str) -> None:
    """Копирует базу через backup API, проверяет её и только потом публикует.

    Копия пишется в ``<target>.part``; после ``PRAGMA quick_check`` файл
    атомарно переименовывается в ``target``. При любой ошибке (включая
    прерывание) ``.part`` удаляется, поэтому оборванная копия не остаётся
    в папке ``backup`` и не считается валидной.
    """
    os.makedirs(os.path.dirname(target), exist_ok=True)
    part = target + PART_SUFFIX
    try:
        os.remove(part)
    except OSError:
        pass
    try:
        src = sqlite3.connect(source, timeout=3)
        try:
            dst = sqlite3.connect(part)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        _verify_copy(part)
        os.replace(part, target)
    finally:
        # После успешного os.replace файла .part уже нет; иначе он остался
        # от оборванной копии и его нужно убрать.
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass


def list_backups(base_path: str) -> list[BackupInfo]:
    """Копии в папке ``backup``, новые сверху.

    Незавершённые ``.part`` не попадают в список: это не копии.
    """
    directory = backup_dir(base_path)
    if not os.path.isdir(directory):
        return []
    result: list[BackupInfo] = []
    for name in os.listdir(directory):
        if name.endswith(PART_SUFFIX):
            continue
        if not name.lower().endswith(BACKUP_EXT):
            continue
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        try:
            stat = os.stat(path)
        except OSError:
            continue
        result.append(BackupInfo(path=path, size=stat.st_size, modified=stat.st_mtime))
    result.sort(key=lambda item: item.modified, reverse=True)
    return result


def latest_backup(base_path: str, name: str = "database.db") -> BackupInfo | None:
    """Самая свежая копия указанной базы (по префиксу имени).

    ``.part`` не рассматривается: оборванная копия не является копией.
    """
    stem = os.path.splitext(name)[0]
    for info in list_backups(base_path):
        if info.name.startswith(stem + "_"):
            return info
    return None


def _acquire_lock(directory: str) -> str | None:
    """Пытается взять блокировку копирования.

    ``None`` — копию уже делает другой запуск. Пустая строка — блокировку
    создать не удалось; копию всё равно делаем, но без защиты от дублей.
    """
    path = os.path.join(directory, LOCK_FILENAME)
    for _attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(path)
            except OSError:
                return ""
            if age < LOCK_STALE_SECONDS:
                return None
            try:
                os.remove(path)
            except OSError:
                return ""
            continue
        except OSError:
            return ""
        try:
            os.write(fd, str(os.getpid()).encode("ascii", "ignore"))
        finally:
            os.close(fd)
        return path
    return ""


def _release_lock(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _prune(directory: str, stem: str, keep: int) -> tuple[str, ...]:
    """Удаляет старые копии, оставляя ``keep`` самых свежих.

    Учитываются только завершённые копии: ``.part`` не в счёт и не мешает
    подсчёту.
    """
    if keep <= 0:
        return ()
    items: list[tuple[float, str]] = []
    prefix = stem + "_"
    for name in os.listdir(directory):
        if name.endswith(PART_SUFFIX):
            continue
        if name.startswith(prefix) and name.lower().endswith(BACKUP_EXT):
            path = os.path.join(directory, name)
            try:
                items.append((os.stat(path).st_mtime, path))
            except OSError:
                continue
    items.sort(reverse=True)
    removed: list[str] = []
    for _, path in items[keep:]:
        try:
            os.remove(path)
            removed.append(path)
        except OSError:
            continue
    return tuple(removed)


def check_integrity(base_path: str) -> tuple[bool, str]:
    """``PRAGMA quick_check`` основной базы.

    Возвращает ``(True, "ok")`` для здоровой базы и ``(False, сообщение)``
    для повреждённой или недоступной. Это быстрая проверка (единицы
    миллисекунд на базе в несколько мегабайт), а не полный ``integrity_check``.
    """
    path = _database_path(base_path)
    if not os.path.isfile(path):
        return False, "файл базы не найден"
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.0)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, str(exc)
    message = str(row[0]) if row else "нет ответа"
    return message.lower() == "ok", message


def create_backup(
    base_path: str,
    *,
    keep: int = KEEP_BACKUPS,
    force: bool = False,
    min_interval_hours: float = MIN_INTERVAL_HOURS,
) -> BackupResult:
    """Создаёт копии баз, если с прошлой копии прошло достаточно времени.

    ``force=True`` — копировать всегда (кнопка «Создать копию сейчас»).
    """
    if not base_path:
        return BackupResult(skipped="папка данных не задана")
    if not os.path.isdir(base_path):
        return BackupResult(error=f"папка данных недоступна: {base_path}")

    database = _database_path(base_path)
    if not os.path.isfile(database):
        return BackupResult(skipped="база не найдена")

    if not force:
        previous = latest_backup(base_path)
        if previous is not None:
            age_hours = (datetime.now().timestamp() - previous.modified) / 3600
            if age_hours < min_interval_hours:
                return BackupResult(skipped="копия уже сделана сегодня")

    directory = backup_dir(base_path)
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as exc:
        return BackupResult(error=f"не удалось создать папку backup: {exc}")

    lock_path = None
    if not force:
        lock_path = _acquire_lock(directory)
        if lock_path is None:
            # Другой компьютер уже делает суточную копию — не дублируем её.
            return BackupResult(skipped="копия уже создаётся другим запуском")

    created: list[str] = []
    removed: list[str] = []
    try:
        stamp = _stamp()
        for name in DATABASES:
            source = _database_path(base_path, name)
            if not os.path.isfile(source):
                continue
            stem = os.path.splitext(name)[0]
            target = _unique_target(directory, stem, stamp)
            try:
                _copy_sqlite(source, target)
            except (sqlite3.Error, OSError) as exc:
                created_note = ", ".join(os.path.basename(p) for p in created)
                detail = f"не удалось скопировать {name}: {exc}"
                if created_note:
                    detail = f"{detail} (созданы: {created_note})"
                return BackupResult(
                    created=tuple(created), removed=tuple(removed), error=detail
                )
            created.append(target)
            removed.extend(_prune(directory, stem, keep))

        if not created:
            return BackupResult(skipped="нет файлов для копирования")
        return BackupResult(created=tuple(created), removed=tuple(removed))
    finally:
        if lock_path:
            _release_lock(lock_path)


def run_startup_maintenance(
    base_path: str,
    *,
    keep: int = KEEP_BACKUPS,
    force: bool = False,
) -> BackupResult:
    """Копия и проверка целостности при запуске.

    ``force=True`` — принудительная копия перед миграцией схемы, даже если
    суточная копия уже есть. В обычном запуске копия делается не чаще
    ``MIN_INTERVAL_HOURS``, поэтому параллельные запуски учеников её не
    создают.
    """
    result = create_backup(base_path, keep=keep, force=force)
    if not base_path or not os.path.isdir(base_path):
        return result
    intact, message = check_integrity(base_path)
    if intact:
        return BackupResult(
            created=result.created,
            skipped=result.skipped,
            removed=result.removed,
            integrity="ok",
            error=result.error,
        )
    return BackupResult(
        created=result.created,
        skipped=result.skipped,
        removed=result.removed,
        integrity=message,
        error=result.error,
    )


__all__ = [
    "BACKUP_DIRNAME",
    "DATABASES",
    "KEEP_BACKUPS",
    "MIN_INTERVAL_HOURS",
    "PART_SUFFIX",
    "BackupInfo",
    "BackupResult",
    "backup_dir",
    "check_integrity",
    "create_backup",
    "latest_backup",
    "list_backups",
    "run_startup_maintenance",
]
