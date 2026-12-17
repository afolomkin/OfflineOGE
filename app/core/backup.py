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

Хранение неодинаково для трёх баз. ``database.db`` — это данные, которые
нельзя нарисовать заново, поэтому держатся последние :data:`KEEP_BACKUPS`
копий. ``drafts.db`` — промежуточные черновики (рисунки и рукописные
решения текущей работы): полная копия каждого снимка бессмысленно раздувает
папку, поэтому хранятся последние :data:`KEEP_DRAFTS` копий, а база больше
:data:`DRAFTS_MAX_BACKUP_BYTES` не копируется целиком. ``logs.db`` — журнал
действий и ошибки учеников: он небольшой, но и не критичен, поэтому
хранятся последние :data:`KEEP_LOGS` копий.

Восстановление выбирается в «Админка → Здоровье базы»:
:func:`restore_from_backup` подменяет ``database.db`` (и ``drafts.db`` с
``logs.db``, если копии с тем же штампом есть) после ``quick_check``;
текущий файл остаётся рядом как ``.before-restore_<штамп>``, а провалившаяся
проверка возвращает прежний файл. После восстановления приложение нужно
перезапустить: помимо пула соединений существуют «сырые» ``sqlite3.connect``
в других модулях, закрыть которые эта функция не может.
"""

from __future__ import annotations

import os
import random
import shutil
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime

from app.core.db_pool import sqlite_uri

BACKUP_DIRNAME = "backup"
BACKUP_EXT = ".db"

#: Суффикс временного файла копии. В списки копий ``.part`` не попадает:
#: готовым считается только файл, проверенный и переименованный в ``.db``.
PART_SUFFIX = ".part"

#: Суффикс файла, в который откладывается текущая база перед подменой.
BEFORE_RESTORE_TAG = ".before-restore_"

#: Временный файл-блокировка, чтобы несколько компьютеров не делали
#: суточную копию одновременно на общей сетевой папке.
LOCK_FILENAME = ".backup.lock"
LOCK_STALE_SECONDS = 15 * 60

#: Сколько часов держать брошенный ``<target>.part`` от оборванного
#: копирования. Активная копия живёт секунды, поэтому такой возраст
#: означает, что процесс умер, не убрав за собой временный файл. Замок
#: покрывает больше: он обновляется копированием и живой замок старше
#: порога не бывает — по нему оборванная и активная копии различаются.
PART_STALE_SECONDS = 6 * 60 * 60

#: Сколько последних копий каждого файла хранить. Относится к ``database.db``.
KEEP_BACKUPS = 12

#: Сколько последних копий ``drafts.db`` хранить. Черновики — промежуточные
#: данные: нужна свежая работа, а не история снимков. Двух копий хватает,
#: чтобы пережить один испорченный снимок, не раздувая папку backup.
KEEP_DRAFTS = 2

#: Порог, выше которого ``drafts.db`` целиком в копию не кладём. Копия такой
#: базы (десятки-сотни МБ) на порядок раздувает папку backup, а черновики
#: восстановимы вручную. ``database.db`` порогом не ограничивается: его
#: данные заново не нарисовать.
DRAFTS_MAX_BACKUP_BYTES = 200 * 1024 * 1024

#: Не чаще одной автоматической копии в сутки (в часах).
MIN_INTERVAL_HOURS = 20.0

#: Сколько последних копий ``logs.db`` хранить. Журнал нужен для разбора
#: недавних сдач; глубокая история хранится в самой базе.
KEEP_LOGS = 4

#: Файлы, которые имеет смысл сохранять: основная база, черновики и журнал.
DATABASES = ("database.db", "drafts.db", "logs.db")

#: Свежая копия ``database.db`` годится как страховка перед миграцией:
#: содержимое базы за эти минуты не меняется настолько, чтобы копировать её
#: ещё раз. Так соседние компьютеры, стартующие одновременно, не снимают
#: одну и ту же копию по очереди.
MIGRATION_BACKUP_FRESH_SECONDS = 10 * 60.0


@dataclass(frozen=True)
class BackupResult:
    """Итог обслуживания: что создано, что удалено, что с целостностью."""

    created: tuple[str, ...] = ()
    skipped: str = ""
    skipped_files: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    integrity: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


@dataclass(frozen=True)
class RestoreResult:
    """Итог восстановления из копии.

    ``restored`` — имена подменённых баз (``database.db``, ``drafts.db``),
    ``saved`` — файлы ``.before-restore`` с прежним содержимым, ``rolled_back``
    — проверка не прошла и прежний файл возвращён на место.
    """

    ok: bool = False
    restored: tuple[str, ...] = ()
    saved: tuple[str, ...] = ()
    integrity: str = ""
    backup_path: str = ""
    rolled_back: bool = False
    error: str = ""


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
    conn = sqlite3.connect(sqlite_uri(path), uri=True, timeout=3)
    try:
        row = conn.execute("PRAGMA quick_check").fetchone()
    finally:
        conn.close()
    message = str(row[0]) if row else "нет ответа"
    if message.lower() != "ok":
        raise sqlite3.DatabaseError(f"quick_check: {message}")


def verify_backup(path: str) -> tuple[bool, str]:
    """Проверяет произвольную копию ``PRAGMA quick_check``, не трогая базу.

    Возвращает ``(True, "ok")`` или ``(False, сообщение)``. Нужна кнопке
    «Проверить»: выбранный файл может быть обрезан (оборванное копирование,
    повреждённый носитель), и это видно до подмены рабочей базы.
    """
    if not path or not os.path.isfile(path):
        return False, "файл не найден"
    try:
        _verify_copy(path)
    except (sqlite3.Error, OSError) as exc:
        return False, str(exc)
    return True, "ok"


def _copy_sqlite(
    source: str,
    target: str,
    *,
    pages: int = 100,
    sleep: float = 0.05,
) -> None:
    """Копирует базу через backup API, проверяет её и только потом публикует.

    Копия пишется в ``<target>.part``; после ``PRAGMA quick_check`` файл
    атомарно переименовывается в ``target``. При любой ошибке (включая
    прерывание) ``.part`` удаляется, поэтому оборванная копия не остаётся
    в папке ``backup`` и не считается валидной.

    ``pages``/``sleep`` — размер шага backup API. Для небольшой
    ``database.db`` перед миграцией копия снимается одним шагом
    (``pages=0``): исходная база остаётся занятой на чтение минимальное
    время. Большие базы по расписанию копируются порциями, чтобы не
    держать блокировку всё время передачи по сети.
    """
    os.makedirs(os.path.dirname(target), exist_ok=True)
    part = target + PART_SUFFIX
    try:
        os.remove(part)
    except OSError:
        pass
    try:
        from app.core.db_pool import open_read_connection

        src = open_read_connection(source, timeout=3)
        try:
            dst = sqlite3.connect(part)
            try:
                src.backup(dst, pages=pages, sleep=sleep)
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

    ``None`` — копию уже делает другой запуск или замок создать не удалось.
    На сетевой папке ``O_EXCL`` иногда отвечает не ``FileExistsError``, а
    общей ошибкой доступа; раньше в этом случае копия всё равно начиналась,
    и два компьютера одновременно писали по 87 МБ. Лучше пропустить
    автоматическую копию до следующего запуска, чем устроить гонку.
    """
    path = os.path.join(directory, LOCK_FILENAME)
    for _attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(path)
            except OSError:
                return None
            if age < LOCK_STALE_SECONDS:
                return None
            try:
                os.remove(path)
            except OSError:
                return None
            continue
        except OSError:
            return None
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


def _cleanup_stale_parts(directory: str) -> tuple[str, ...]:
    """Удаляет брошенные ``<target>.part`` старше ``PART_STALE_SECONDS``.

    Активное копирование не задевается дважды. Живой ``.backup.lock``
    означает, что суточная копия идёт прямо сейчас, и функция ничего не
    трогает; без замка (ручная копия через ``force``) обороняет порог по
    возрасту — пишущийся файл всегда свежий, поэтому старше порога быть не
    может. Удаляются только файлы, пережившие процесс, который их оставил.
    """
    if not os.path.isdir(directory):
        return ()
    lock_path = os.path.join(directory, LOCK_FILENAME)
    if os.path.exists(lock_path):
        try:
            if time.time() - os.path.getmtime(lock_path) < LOCK_STALE_SECONDS:
                # Копия выполняется прямо сейчас — её ``.part`` неприкосновенен.
                return ()
        except OSError:
            pass
    now = time.time()
    removed: list[str] = []
    try:
        names = os.listdir(directory)
    except OSError:
        return ()
    for name in names:
        if not name.endswith(PART_SUFFIX):
            continue
        path = os.path.join(directory, name)
        try:
            if now - os.path.getmtime(path) < PART_STALE_SECONDS:
                continue
            os.remove(path)
            removed.append(path)
        except OSError:
            continue
    return tuple(removed)


def _prune(directory: str, stem: str, keep: int) -> tuple[str, ...]:
    """Удаляет старые копии, оставляя ``keep`` самых свежих.

    Учитываются только завершённые копии: ``.part`` не в счёт и не мешает
    подсчёту. Заодно подчищается брошенный ``.part``: он лежит в той же
    папке и держать его вечно нельзя.
    """
    removed: list[str] = list(_cleanup_stale_parts(directory))
    if keep <= 0:
        return tuple(removed)
    items: list[tuple[float, str]] = []
    prefix = stem + "_"
    try:
        names = os.listdir(directory)
    except OSError:
        return tuple(removed)
    for name in names:
        if name.endswith(PART_SUFFIX):
            continue
        if name.startswith(prefix) and name.lower().endswith(BACKUP_EXT):
            path = os.path.join(directory, name)
            try:
                items.append((os.stat(path).st_mtime, path))
            except OSError:
                continue
    items.sort(reverse=True)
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
        conn = sqlite3.connect(sqlite_uri(path), uri=True, timeout=1.0)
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
    include_drafts: bool = True,
) -> BackupResult:
    """Создаёт копии баз, если с прошлой копии прошло достаточно времени.

    ``force=True`` — копировать всегда (кнопка «Создать копию сейчас»).
    ``include_drafts=False`` — не копировать ``drafts.db``: автоматическая
    стартовая копия на сетевой папке не должна тянуть десятки мегабайт
    одновременно с запуском нескольких компьютеров.
    """
    if not base_path:
        return BackupResult(skipped="папка данных не задана")
    if not os.path.isdir(base_path):
        return BackupResult(error=f"папка данных недоступна: {base_path}")

    database = _database_path(base_path)
    if not os.path.isfile(database):
        return BackupResult(skipped="база не найдена")

    # Брошенный ``.part`` подчищается в любом обслуживании — в том числе
    # когда копия по расписанию не нужна, иначе он лежал бы в папке вечно.
    directory = backup_dir(base_path)
    if os.path.isdir(directory):
        _cleanup_stale_parts(directory)

    if not force:
        previous = latest_backup(base_path)
        if previous is not None:
            age_hours = (datetime.now().timestamp() - previous.modified) / 3600
            if age_hours < min_interval_hours:
                return BackupResult(skipped="копия уже сделана сегодня")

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
    skipped_files: list[str] = []
    try:
        stamp = _stamp()
        for name in DATABASES:
            if name == "drafts.db" and not include_drafts:
                continue
            source = _database_path(base_path, name)
            if not os.path.isfile(source):
                continue
            stem = os.path.splitext(name)[0]
            if name == "drafts.db":
                # Политика черновиков: крупную базу не копируем вовсе, но
                # уже сделанные копии всё равно подрезаем до KEEP_DRAFTS.
                try:
                    oversized = os.path.getsize(source) > DRAFTS_MAX_BACKUP_BYTES
                except OSError:
                    oversized = False
                if oversized:
                    skipped_files.append(name)
                    removed.extend(_prune(directory, stem, KEEP_DRAFTS))
                    continue
            target = _unique_target(directory, stem, stamp)
            try:
                _copy_sqlite(source, target)
            except (sqlite3.Error, OSError) as exc:
                created_note = ", ".join(os.path.basename(p) for p in created)
                detail = f"не удалось скопировать {name}: {exc}"
                if created_note:
                    detail = f"{detail} (созданы: {created_note})"
                return BackupResult(
                    created=tuple(created),
                    removed=tuple(removed),
                    skipped_files=tuple(skipped_files),
                    error=detail,
                )
            created.append(target)
            if name == "drafts.db":
                file_keep = KEEP_DRAFTS
            elif name == "logs.db":
                file_keep = KEEP_LOGS
            else:
                file_keep = keep
            removed.extend(_prune(directory, stem, file_keep))

        if not created:
            return BackupResult(
                skipped="нет файлов для копирования",
                skipped_files=tuple(skipped_files),
            )
        return BackupResult(
            created=tuple(created),
            removed=tuple(removed),
            skipped_files=tuple(skipped_files),
        )
    finally:
        if lock_path:
            _release_lock(lock_path)


def create_migration_backup(
    base_path: str, *, keep: int = KEEP_BACKUPS
) -> BackupResult:
    """Страховочная копия только ``database.db`` перед сменой схемы.

    Миграция схемы меняет только основную базу. Копировать перед ней
    ``drafts.db`` и ``logs.db`` нельзя: черновики бывают в сотни мегабайт, и
    на сетевой папке их копирование с ``quick_check`` занимало минуты, всё
    это время удерживая базу и не показывая окна. Здесь снимается один файл,
    одним шагом backup API: исходная база занята только на чтение и только
    на время копирования.

    Свежая копия (моложе :data:`MIGRATION_BACKUP_FRESH_SECONDS`) не
    дублируется: если её только что сделал соседний компьютер, она уже
    защищает те же данные. Ошибка копии не отменяет миграцию — сама
    миграция выполняется одной транзакцией и откатывается при сбое; но
    ошибка возвращается в :class:`BackupResult`, чтобы её записали в журнал.
    """
    if not base_path:
        return BackupResult(skipped="папка данных не задана")
    if not os.path.isdir(base_path):
        return BackupResult(error=f"папка данных недоступна: {base_path}")
    source = _database_path(base_path)
    if not os.path.isfile(source):
        return BackupResult(skipped="база не найдена")

    directory = backup_dir(base_path)
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as exc:
        return BackupResult(error=f"не удалось создать папку backup: {exc}")
    _cleanup_stale_parts(directory)

    previous = latest_backup(base_path)
    if previous is not None:
        age = time.time() - previous.modified
        if 0 <= age < MIGRATION_BACKUP_FRESH_SECONDS:
            return BackupResult(skipped="свежая копия базы уже есть")

    lock_path = _acquire_lock(directory)
    if lock_path is None:
        return BackupResult(skipped="копия уже создаётся другим запуском")

    created: list[str] = []
    removed: list[str] = []
    try:
        target = _unique_target(directory, "database", _stamp())
        try:
            # Один шаг без пауз: копия основной базы (единицы мегабайт)
            # снимается быстро, и блокировка чтения не растягивается.
            _copy_sqlite(source, target, pages=0, sleep=0.0)
        except (sqlite3.Error, OSError) as exc:
            return BackupResult(
                error=f"не удалось скопировать database.db: {exc}"
            )
        created.append(target)
        removed.extend(_prune(directory, "database", keep))
        return BackupResult(created=tuple(created), removed=tuple(removed))
    finally:
        _release_lock(lock_path)


#: Разброс старта обслуживания (секунды): копии класса не лезут в базу разом.
STARTUP_JITTER_SECONDS = 8.0

#: Как часто на всю школу достаточно ``quick_check`` (секунды). Он читает весь
#: файл базы по сети; запуск 25 компьютеров подряд не должен делать это 25 раз.
INTEGRITY_INTERVAL_SECONDS = 6 * 3600.0

_INTEGRITY_STAMP = "integrity_ok.stamp"


def _integrity_stamp_path(base_path: str) -> str:
    return os.path.join(backup_dir(base_path), _INTEGRITY_STAMP)


def _integrity_checked_recently(base_path: str) -> bool:
    """True, если какая-то копия уже проверила базу недавно и нашла её целой."""
    try:
        age = time.time() - os.path.getmtime(_integrity_stamp_path(base_path))
    except OSError:
        return False
    return 0 <= age < INTEGRITY_INTERVAL_SECONDS


def _mark_integrity_checked(base_path: str) -> None:
    """Отмечает успешную проверку. Только при ``ok``: повреждение не прячется."""
    try:
        os.makedirs(backup_dir(base_path), exist_ok=True)
        with open(_integrity_stamp_path(base_path), "w", encoding="utf-8") as fh:
            fh.write(datetime.now().isoformat(timespec="seconds"))
    except OSError:
        pass


def run_startup_maintenance(
    base_path: str,
    *,
    keep: int = KEEP_BACKUPS,
    force: bool = False,
    include_drafts: bool = False,
) -> BackupResult:
    """Копия и проверка целостности при запуске.

    ``force=True`` — принудительная копия перед миграцией схемы, даже если
    суточная копия уже есть. В обычном запуске копия делается не чаще
    ``MIN_INTERVAL_HOURS``, поэтому параллельные запуски учеников её не
    создают. ``drafts.db`` по умолчанию не копируется: она крупная, а
    стартовая копия идёт одновременно на всех компьютерах. Ошибки не
    пробрасываются: приложение должно запускаться даже при занятом или
    недоступном файле.
    """
    try:
        if not force:
            # Разброс старта: все компьютеры класса запускаются в одну секунду,
            # и копия с проверкой иначе начинается у всех одновременно.
            time.sleep(random.uniform(0.0, STARTUP_JITTER_SECONDS))
        result = create_backup(
            base_path, keep=keep, force=force, include_drafts=include_drafts
        )
        if not base_path or not os.path.isdir(base_path):
            return result
        if not force and _integrity_checked_recently(base_path):
            return BackupResult(
                created=result.created,
                skipped=result.skipped,
                skipped_files=result.skipped_files,
                removed=result.removed,
                integrity="ok",
                error=result.error,
            )
        intact, message = check_integrity(base_path)
        if intact:
            _mark_integrity_checked(base_path)
    except Exception as exc:  # noqa: BLE001 — запуск важнее обслуживания
        return BackupResult(error=f"обслуживание не выполнено: {exc}")
    return BackupResult(
        created=result.created,
        skipped=result.skipped,
        skipped_files=result.skipped_files,
        removed=result.removed,
        integrity="ok" if intact else message,
        error=result.error,
    )


def cleanup_stale_parts(base_path: str) -> tuple[str, ...]:
    """Подчищает брошенные ``.part`` в папке копий.

    Отдельная точка входа для обслуживания при старте: ``create_backup``
    делает то же, но его можно пропустить (например, нет ``database.db``).
    """
    if not base_path:
        return ()
    return _cleanup_stale_parts(backup_dir(base_path))


def _remove_side_files(target: str) -> None:
    """Убирает ``-journal``/``-wal``/``-shm`` прежней базы перед подменой.

    Остатки журнала относятся к прежнему файлу; после подмены SQLite мог бы
    попытаться применить их к новому и повредить его.
    """
    for suffix in ("-journal", "-wal", "-shm"):
        try:
            os.remove(target + suffix)
        except OSError:
            pass


def _base_name_of_copy(path: str) -> str:
    """Имя базы, к которой относится копия: ``database.db`` или ``drafts.db``."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return f"{stem.partition('_')[0]}{BACKUP_EXT}"


def _stamp_of_copy(path: str) -> str:
    """Штамп из имени копии: ``database_20260101_120000.db`` → ``20260101_120000``."""
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.partition("_")[2]


def _close_and_invalidate(paths: list[str]) -> None:
    """Сбрасывает соединения пула и кэш справочников для подменённых баз.

    Импорт внутри функции: ``backup`` грузится рано (в том числе из
    ``workspace`` до настройки Qt), а ``db_pool``/``ref_cache`` — «тяжёлые»
    модули, и цикл импорта на старте не нужен.
    """
    try:
        from app.core import db_pool, ref_cache
    except Exception:
        return
    for path in paths:
        try:
            db_pool.close_connection(path)
        except Exception:
            pass
    for path in paths:
        try:
            ref_cache.invalidate(path)
        except Exception:
            pass


def restore_from_backup(
    base_path: str,
    backup_path: str,
    *,
    restore_drafts: bool = True,
) -> RestoreResult:
    """Восстанавливает рабочую базу из копии, сохраняя текущий файл.

    Копия берётся только из ``<папка данных>/backup`` и проверяется
    ``quick_check`` до любых изменений: битая копия оставляет рабочую базу
    нетронутой. Текущий файл откладывается рядом как
    ``<файл>.before-restore_<штамп>``; после подмены каждая база проверяется
    снова, и при провале прежний файл возвращается на место (``rolled_back``).

    К копии ``database.db`` подтягивается ``drafts.db`` с тем же штампом,
    если она есть: снимок одного момента восстанавливается целиком.

    Соединения пула и кэш справочников сбрасываются здесь, но «сырые»
    ``sqlite3.connect`` других модулей (фоновые потоки, открытые редакторы)
    эта функция закрыть не может — поэтому приложение после восстановления
    нужно перезапустить.
    """
    if not base_path or not os.path.isdir(base_path):
        return RestoreResult(
            error=f"папка данных недоступна: {base_path or 'не задана'}"
        )

    source = os.path.abspath(backup_path or "")
    directory = os.path.abspath(backup_dir(base_path))
    if not source or not os.path.isfile(source):
        return RestoreResult(error="копия не найдена")
    if os.path.dirname(source) != directory:
        return RestoreResult(error="копию можно взять только из папки backup")

    # Пары (файл копии, имя базы). Сначала проверяем всё, что будем менять:
    # битая копия не должна оставить базу в половинчатом состоянии.
    pairs: list[tuple[str, str]] = [(source, _base_name_of_copy(source))]
    if restore_drafts and pairs[0][1] == "database.db":
        stamp = _stamp_of_copy(source)
        draft_copy = os.path.join(directory, f"drafts_{stamp}{BACKUP_EXT}")
        if os.path.isfile(draft_copy):
            pairs.append((draft_copy, "drafts.db"))
        logs_copy = os.path.join(directory, f"logs_{stamp}{BACKUP_EXT}")
        if os.path.isfile(logs_copy):
            pairs.append((logs_copy, "logs.db"))

    for src, _name in pairs:
        ok, message = verify_backup(src)
        if not ok:
            return RestoreResult(
                error=f"копия повреждена: {os.path.basename(src)}: {message}",
                backup_path=source,
            )

    paths = [os.path.join(base_path, name) for _src, name in pairs]
    _close_and_invalidate(paths)

    replaced: list[tuple[str, str]] = []
    stamp = _stamp()
    try:
        for src, name in pairs:
            target = os.path.join(base_path, name)
            saved = f"{target}{BEFORE_RESTORE_TAG}{stamp}"
            tmp = target + ".restore-part"
            if os.path.isfile(target):
                shutil.copy2(target, saved)
            # Остатки журнала относятся к прежнему файлу — убираем до подмены.
            _remove_side_files(target)
            try:
                shutil.copy2(src, tmp)
                os.replace(tmp, target)
            finally:
                # Копия копии в ``tmp`` мешать не должна: подмена успешна —
                # файла уже нет, сорвалась — убираем за собой.
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            replaced.append((target, saved))

        for _src, name in pairs:
            target = os.path.join(base_path, name)
            if name == "database.db":
                good, message = check_integrity(base_path)
            else:
                good, message = verify_backup(target)
            if not good:
                raise sqlite3.DatabaseError(f"{name}: {message}")
    except Exception as exc:  # noqa: BLE001 — любая ошибка возвращает прежний файл
        if not replaced:
            # Ничего ещё не подменяли — база и так нетронута.
            _close_and_invalidate(paths)
            return RestoreResult(
                error=f"не удалось восстановить: {exc}",
                backup_path=source,
            )
        for target, saved in reversed(replaced):
            try:
                _remove_side_files(target)
                if os.path.isfile(saved):
                    os.replace(saved, target)
                else:
                    # Прежнего файла не было — убираем поставленный.
                    os.remove(target)
            except OSError:
                continue
        _close_and_invalidate(paths)
        return RestoreResult(
            error=f"проверка не прошла, прежняя база возвращена: {exc}",
            backup_path=source,
            rolled_back=True,
        )

    _close_and_invalidate(paths)
    return RestoreResult(
        ok=True,
        restored=tuple(name for _src, name in pairs),
        saved=tuple(saved for _target, saved in replaced),
        integrity="ok",
        backup_path=source,
    )


__all__ = [
    "BACKUP_DIRNAME",
    "BEFORE_RESTORE_TAG",
    "DATABASES",
    "DRAFTS_MAX_BACKUP_BYTES",
    "KEEP_BACKUPS",
    "KEEP_DRAFTS",
    "MIGRATION_BACKUP_FRESH_SECONDS",
    "MIN_INTERVAL_HOURS",
    "PART_STALE_SECONDS",
    "PART_SUFFIX",
    "BackupInfo",
    "BackupResult",
    "RestoreResult",
    "backup_dir",
    "check_integrity",
    "cleanup_stale_parts",
    "create_backup",
    "create_migration_backup",
    "latest_backup",
    "list_backups",
    "restore_from_backup",
    "run_startup_maintenance",
    "verify_backup",
]
