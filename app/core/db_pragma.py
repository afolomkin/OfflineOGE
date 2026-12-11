"""PRAGMA-настройки соединений SQLite: применяются один раз при открытии.

Соединение в пуле живёт долго, поэтому настройки файла и кэша выставляются
один раз — при создании, а не на каждый запрос. WAL здесь сознательно не
включается (обоснование — в :func:`apply_open_pragmas`); отдельно решается
обратная задача: база, приехавшая в WAL на сетевую папку, возвращается в
DELETE, где WAL не работает.

На сетевом пути выключается memory-mapped I/O: у каждого клиента свой кэш
SMB, единого буферного кэша между компьютерами нет, а SQLite прямо
предупреждает, что в такой конфигурации mmap может испортить базу
(https://sqlite.org/mmap.html). Это же убирает «неиспользуемые страницы»,
которые остаются после VACUUM: Windows не умеет усекать отображённый файл.
"""
from __future__ import annotations

from functools import lru_cache
import os
import re
import sqlite3

#: Кэш страниц соединения — 64 МБ. Отрицательное значение означает килобайты
#: (а не число страниц), поэтому размер не зависит от page_size базы.
CACHE_SIZE_KIB = -65536

#: Сколько ждать чужую блокировку при открытии соединения (мс). ``PRAGMA
#: optimize`` и возврат из WAL могут писать; открытие идёт под общим
#: мьютексом пула, поэтому ждать 15 секунд нельзя.
OPEN_PRAGMA_BUSY_MS = 300

#: mmap на 256 МБ: страницы читаются без системного read(). Только для
#: локального диска — на шаре он выключается, см. :data:`NETWORK_MMAP_SIZE_BYTES`.
MMAP_SIZE_BYTES = 268435456

#: mmap для базы на сетевой папке — выключен.
#:
#: SQLite предупреждает (https://sqlite.org/mmap.html), что memory-mapped I/O
#: требует единого буферного кэша у всех процессов, работающих с файлом. На
#: шаре кэш у каждого компьютера свой: страница, прочитанная одним клиентом
#: через устаревшее отображение, попадает в его транзакцию и затирает более
#: свежую версию, записанную другим клиентом. Внешне это выглядит как
#: «Rowid out of order» и старые страницы на новых местах — то же, что даёт
#: ``integrity_check`` после порчи базы при параллельной записи.
#: Дополнительно Windows не может усечь отображённый файл, поэтому после
#: VACUUM в конце базы остаются неиспользуемые страницы.
NETWORK_MMAP_SIZE_BYTES = 0

#: Сетевые типы ФС: блокировки и разделяемая память ведут себя по-разному на
#: разных клиентах. На таких путях WAL недопустим — по этой проверке база
#: возвращается в DELETE.
_NETWORK_FS_TYPES = frozenset(
    {
        "nfs",
        "nfs4",
        "cifs",
        "smb3",
        "smbfs",
        "smb2",
        "afs",
        "ncpfs",
        "9p",
        "ceph",
        "glusterfs",
        "gfs",
        "gfs2",
        "davfs",
        "sshfs",
    }
)

#: ``\\040`` и родственные октальные escape-последовательности в
#: ``/proc/self/mounts``: пробел и другие символы в точке монтирования.
_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


def _unescape_mount(field: str) -> str:
    """Раскодирует октальные escape-последовательности точки монтирования."""
    return _MOUNT_ESCAPE.sub(lambda m: chr(int(m.group(1), 8)), field)


def _linux_mount_fstype(path: str) -> str:
    """Тип ФС самого длинного монтирования, накрывающего ``path``.

    Пустая строка — если список монтирований недоступен или путь не найден:
    вызывающий код трактует это как «не знаю» и не рискует WAL.
    """
    best_mount = ""
    best_type = ""
    try:
        with open("/proc/self/mounts", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                fields = line.split()
                if len(fields) < 3:
                    continue
                mount_point = _unescape_mount(fields[1])
                prefix = mount_point if mount_point.endswith("/") else mount_point + "/"
                if path == mount_point or path.startswith(prefix):
                    # Длиннейшее совпадение — самое вложенное монтирование.
                    if len(mount_point) >= len(best_mount):
                        best_mount = mount_point
                        best_type = fields[2]
    except OSError:
        return ""
    return best_type


def _linux_path_is_remote(path: str) -> bool:
    """True, если путь лежит на сетевом или непонятном монтировании."""
    fstype = _linux_mount_fstype(path)
    if not fstype:
        # /proc/self/mounts недоступен — считаем удалённым (fail closed).
        return True
    # Любой fuse-мост (sshfs, smbnetfs, …) может ходить по сети, а ntfs-3g и
    # прочие локальные fuse-ФС выигрыша от WAL не стоят риска.
    return fstype in _NETWORK_FS_TYPES or fstype.startswith("fuse.")


def _windows_path_is_remote(path: str) -> bool:
    """True для UNC-путей и подключённых сетевых дисков (``Z:`` и т. п.)."""
    if path.startswith("\\\\"):
        return True
    drive = os.path.splitdrive(path)[0]
    if not drive:
        return False
    try:
        import ctypes

        # 4 == DRIVE_REMOTE: буква сопоставлена шара, хотя путь выглядит локально.
        drive_type = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
    except (AttributeError, OSError):
        # Не смогли определить тип диска — считаем его удалённым (fail closed).
        return True
    return drive_type == 4


@lru_cache(maxsize=64)
def _is_local_dir(directory: str) -> bool:
    """Кэшированная проверка локальности каталога (монтирования в рантайме не меняются)."""
    if os.name == "nt":
        return not _windows_path_is_remote(directory)
    return not _linux_path_is_remote(directory)


def is_local_path(filepath: str) -> bool:
    """Лежит ли база на локальном диске, а не на сетевой шаре.

    От этого зависит WAL: включённый на шаре, он рискует повреждением базы.
    При любом сомнении путь считается сетевым, и ``journal_mode`` не меняется.
    """
    if not filepath:
        return False
    if filepath.startswith("\\\\"):
        # UNC-путь (\\server\share\...) — шара, еще до приведения к абсолютному.
        return False
    path = os.path.abspath(filepath)
    directory = os.path.dirname(path) or path
    return _is_local_dir(directory)


def _apply_page_pragmas(
    connection: sqlite3.Connection,
    filepath: str,
    *,
    local: bool | None = None,
    read_only: bool = False,
) -> None:
    """Кэш, временные таблицы и mmap: применимо и к чтению, и к записи.

    ``filepath`` нужен, чтобы отличить локальную базу от сетевой. На шаре
    mmap выключается, а ``synchronous`` явно ставится в FULL: транзакция
    подтверждается только после того, как запись дошла до сервера, даже если
    настройка соединения когда-то была изменена.
    """
    remote = not (is_local_path(filepath) if local is None else local)
    mmap_size = NETWORK_MMAP_SIZE_BYTES if remote else MMAP_SIZE_BYTES
    statements = [
        f"PRAGMA cache_size = {CACHE_SIZE_KIB}",
        "PRAGMA temp_store = MEMORY",
        f"PRAGMA mmap_size = {mmap_size}",
    ]
    if remote and not read_only:
        # На сетевом пути подтверждение транзакции должно означать, что
        # данные уже на сервере: иначе следующий клиент увидит старую версию.
        statements.append("PRAGMA synchronous = FULL")
    for statement in statements:
        try:
            connection.execute(statement)
        except sqlite3.Error:
            pass
    # PRAGMA foreign_keys намеренно не включается: схема объявляет REFERENCES,
    # но нигде в приложении ссылочная целостность не поддерживается и старые
    # базы содержат висячие ссылки — включение начало бы отклонять их вставки.


def _current_journal_mode(connection: sqlite3.Connection) -> str:
    """Текущий режим журнала. Запрос только читает заголовок базы."""
    try:
        row = connection.execute("PRAGMA journal_mode").fetchone()
    except sqlite3.Error:
        return ""
    return str(row[0]).lower() if row else ""


def _normalize_journal_mode(
    connection: sqlite3.Connection,
    filepath: str,
    *,
    local: bool | None = None,
) -> None:
    """Возвращает базу в DELETE, если она оказалась в WAL на сетевой папке.

    WAL живёт в заголовке файла базы, поэтому папка, побывавшая на локальном
    диске, может приехать на шару уже в WAL — а там он не работает и база
    рискует не открыться. Проверка сначала читает режим (это не меняет файл),
    и запись происходит только если режим действительно WAL.
    """
    if is_local_path(filepath) if local is None else local:
        return
    if _current_journal_mode(connection) != "wal":
        return
    try:
        connection.execute("PRAGMA journal_mode = DELETE")
    except sqlite3.Error:
        # База занята другим читателем — режим оставляем как есть: испортить
        # его попыткой нельзя, а следующий запуск попробует снова.
        pass


def _run_optimize(connection: sqlite3.Connection) -> None:
    """Один ``PRAGMA optimize`` на соединение: дешёвая подсказка планировщику."""
    try:
        connection.execute("PRAGMA optimize")
    except sqlite3.Error:
        pass


def _with_short_busy(connection: sqlite3.Connection, action) -> None:
    """Выполняет ``action`` с коротким ``busy_timeout`` и возвращает прежний.

    ``PRAGMA optimize`` и смена режима журнала могут потребовать записи.
    Открытие соединения идёт под общим мьютексом пула, поэтому ждать
    чужую блокировку весь ``busy_timeout`` (15 с) нельзя: одна занятая
    база остановила бы открытие соединений во всех потоках. Лучше быстро
    отказаться — это лишь подсказка, а не данные.
    """
    try:
        row = connection.execute("PRAGMA busy_timeout").fetchone()
        previous = int(row[0]) if row else None
    except sqlite3.Error:
        previous = None
    try:
        if previous is not None:
            connection.execute(f"PRAGMA busy_timeout = {OPEN_PRAGMA_BUSY_MS}")
        action()
    finally:
        if previous is not None:
            try:
                connection.execute(f"PRAGMA busy_timeout = {previous}")
            except sqlite3.Error:
                pass


def apply_open_pragmas(connection: sqlite3.Connection, filepath: str) -> None:
    """Настройки соединения при открытии.

    ``journal_mode`` здесь не включается: замеренная выгода WAL — около 1,6 мс
    на сдачу одной работы (запись в базу раз в тест), а риск несопоставим:
    режим закрепляется в заголовке файла базы, а школьная папка данных лежит
    на сетевой шаре, где WAL не работает и база может не открыться.

    ``PRAGMA optimize`` выполняется только для локального файла. На шаре он
    может запустить ``ANALYZE``, то есть запись в базу в обход общего замка
    записи: соединение открывается в любом потоке, в том числе когда пишет
    другая копия программы. Лишние записи на SMB здесь дороже пользы от
    обновлённой статистики — база и так небольшая.
    """
    local = is_local_path(filepath)

    def _open_actions() -> None:
        _normalize_journal_mode(connection, filepath, local=local)
        if local:
            _run_optimize(connection)

    _apply_page_pragmas(connection, filepath, local=local, read_only=False)
    _with_short_busy(connection, _open_actions)


def apply_read_pragmas(connection: sqlite3.Connection, filepath: str = "") -> None:
    """Настройки для соединений ``mode=ro``: только кэш, mmap и temp_store.

    Режим журнала и ``optimize`` пропускаются: первое на чтение не влияет,
    второе требует записи в базу. ``filepath`` — путь к базе: на сетевой
    папке mmap выключается так же, как и для пишущих соединений.

    Пустой путь считается сетевым (fail closed): неизвестная ФС не повод
    включать отображение файла в память.
    """
    _apply_page_pragmas(connection, filepath, read_only=True)


__all__ = [
    "apply_open_pragmas",
    "apply_read_pragmas",
    "is_local_path",
]
