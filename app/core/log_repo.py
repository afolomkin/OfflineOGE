"""Хранилище логов и ошибок ученика в отдельной базе ``logs.db``.

Раньше журнал и ошибки лежали в основной ``database.db``. Каждая сдача
теста и каждое действие учителя дописывали туда строку, и на общей сетевой
базе один зависший ``INSERT INTO app_log`` блокировал запись результатов
всему классу. Теперь журнал живёт отдельно, по образцу ``drafts.db``:
основная база не растёт от служебных записей, а сбой журнала не мешает
сохранению теста.

Таблицы:

* ``app_log`` — append-only журнал действий, который раньше писал
  ``Utils.filelog``;
* ``task_mistakes`` — накопитель неправильно решённых заданий, к которому
  обращается редактор ответов.

Обе таблицы создаются автоматически при первом обращении
(``CREATE TABLE IF NOT EXISTS``). При первом создании ``logs.db`` старые
строки из ``database.db`` копируются туда один раз; основная база при этом
не изменяется. Скрипт первичного переноса данных из старых .txt —
``.any_files/add_scripts/migrate_txt_to_db.py``.

Структуры таблиц::

    app_log (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at    TEXT NOT NULL,        -- ISO datetime
        action        TEXT NOT NULL,
        computer_name TEXT,
        hostname      TEXT,
        ip_address    TEXT,
        username      TEXT
    )

    task_mistakes (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at  TEXT NOT NULL,          -- ISO datetime
        task_path   TEXT NOT NULL           -- "/N/img_name.jpg" — формат, как раньше в oshibki.txt
    )
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core import computer_names, db_pool, schema_probe


APP_LOG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS app_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    action        TEXT NOT NULL,
    computer_name TEXT,
    hostname      TEXT,
    ip_address    TEXT,
    username      TEXT
)
"""

TASK_MISTAKES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS task_mistakes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    task_path  TEXT NOT NULL
)
"""

#: Служебная таблица самой logs.db: отметка о переносе старых строк.
LOGS_META_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS logs_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
)
"""

#: Ключ отметки «старые app_log/task_mistakes уже перенесены».
LEGACY_MIGRATED_KEY = "legacy_migrated"

#: Имя файла журнала рядом с основной базой.
LOGS_FILENAME = "logs.db"


def get_logs_db_path(base_path: str) -> str:
    """Возвращает путь к ``logs.db`` в каталоге ``base_path``."""
    return os.path.join(base_path, LOGS_FILENAME)


def get_database_path(base_path: str) -> str:
    """Старое имя помощника: журнал теперь лежит в ``logs.db``."""
    return get_logs_db_path(base_path)


def _app_log_ready(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'app_log'"
    ).fetchone() is not None


def _task_mistakes_ready(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'task_mistakes'"
    ).fetchone() is not None


#: Базы, в которых наличие таблиц журнала уже проверено. Проверка — это
#: минимум два системных запроса (``sqlite_master`` плюс поиск индекса) на
#: каждую запись журнала и каждую ошибку ученика; поэтому положительный
#: результат кэшируется. Ключ — отпечаток файла
#: (:mod:`app.core.schema_probe`): если поверх базы положили копию без этих
#: таблиц, отпечаток не совпадёт и они создадутся заново.
_app_log_checked = schema_probe.SchemaCache()
_task_mistakes_checked = schema_probe.SchemaCache()


def _forget_schema(db_path: str) -> None:
    """Снимает отметки о проверенных таблицах журнала.

    Разовый сбой запроса (блокировка, подмена файла) не должен оставлять
    модуль с ложным «таблицы проверены» до перезапуска приложения: следующая
    попытка проверит их заново и создаст, если они пропали.
    """
    _app_log_checked.forget(db_path)
    _task_mistakes_checked.forget(db_path)


def _ensure_app_log_table(conn: sqlite3.Connection, db_path: str = "") -> None:
    if db_path and _app_log_checked.is_fresh(db_path):
        return
    if not _app_log_ready(conn):
        conn.execute(APP_LOG_TABLE_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_app_log_created_at "
        "ON app_log(created_at)"
    )
    if db_path:
        _app_log_checked.remember(db_path)


def _ensure_task_mistakes_table(conn: sqlite3.Connection, db_path: str = "") -> None:
    if db_path and _task_mistakes_checked.is_fresh(db_path):
        return
    if not _task_mistakes_ready(conn):
        conn.execute(TASK_MISTAKES_TABLE_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_task_mistakes_task_path "
        "ON task_mistakes(task_path)"
    )
    if db_path:
        _task_mistakes_checked.remember(db_path)


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    """Колонки таблицы или пустой список, если таблицы нет."""
    try:
        return [
            str(row[1])
            for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        ]
    except sqlite3.Error:
        return []


def _meta_value(conn: sqlite3.Connection, key: str) -> str | None:
    try:
        row = conn.execute(
            "SELECT value FROM logs_meta WHERE key = ?", (key,)
        ).fetchone()
    except sqlite3.Error:
        return None
    return str(row[0]) if row else None


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO logs_meta (key, value) VALUES (?, ?)",
        (key, value),
    )


def _migrate_legacy_logs(
    conn: sqlite3.Connection, db_path: str, base_path: str
) -> None:
    """Один раз копирует старые ``app_log``/``task_mistakes`` из database.db.

    Копирование идёт с сохранением ``id``: порядок записей и ссылки на
    варианты остаются прежними. ``INSERT OR IGNORE`` делает повторный запуск
    безопасным, если прошлая попытка оборвалась на середине. Основная база
    только читается — старые таблицы в ней остаются нетронутыми.
    """
    conn.execute(LOGS_META_TABLE_SQL)
    if _meta_value(conn, LEGACY_MIGRATED_KEY) is not None:
        return

    source = os.path.join(base_path, "database.db") if base_path else ""
    if not source or not os.path.isfile(source):
        _set_meta(conn, LEGACY_MIGRATED_KEY, "no source")
        return

    from app.core.db_pool import sqlite_uri

    try:
        src = sqlite3.connect(sqlite_uri(source, mode="ro"), uri=True, timeout=5.0)
    except sqlite3.Error:
        # База занята: отметку не ставим, перенос повторится при следующем
        # запуске.
        return
    try:
        for table in ("app_log", "task_mistakes"):
            src_cols = _table_columns(src, table)
            if not src_cols:
                continue
            dst_cols = set(_table_columns(conn, table))
            columns = [name for name in src_cols if name in dst_cols]
            if not columns:
                continue
            quoted = ", ".join(f'"{name}"' for name in columns)
            placeholders = ", ".join("?" for _ in columns)
            try:
                rows = src.execute(
                    f'SELECT {quoted} FROM "{table}"'
                ).fetchall()
            except sqlite3.Error:
                return
            if rows:
                conn.executemany(
                    f'INSERT OR IGNORE INTO "{table}" ({quoted}) '
                    f"VALUES ({placeholders})",
                    rows,
                )
    except sqlite3.Error:
        return
    finally:
        src.close()
    _set_meta(
        conn,
        LEGACY_MIGRATED_KEY,
        datetime.now().isoformat(timespec="seconds"),
    )


def finished_at_stamps(base_path: str, *, timeout: float = 3.0) -> dict[int, str]:
    """Время сдачи по журналу: ``id варианта → created_at``.

    Читает ``logs.db`` и старую ``database.db`` (до переноса журнал лежал
    там); строки ``logs.db`` имеют приоритет. Базы только читаются.
    """
    from app.core.db_pool import sqlite_uri

    paths = [get_logs_db_path(base_path), os.path.join(base_path, "database.db")]
    stamps: dict[int, str] = {}
    for path in paths:
        if not os.path.isfile(path):
            continue
        try:
            conn = sqlite3.connect(
                sqlite_uri(path, mode="ro"), uri=True, timeout=timeout
            )
        except sqlite3.Error:
            continue
        try:
            table = conn.execute(
                "SELECT 1 FROM sqlite_master "
                "WHERE type = 'table' AND name = 'app_log'"
            ).fetchone()
            if table is None:
                continue
            rows = conn.execute(
                "SELECT created_at, action FROM app_log "
                "WHERE action LIKE 'Тест завершён%' ORDER BY created_at"
            ).fetchall()
        except sqlite3.Error:
            continue
        finally:
            conn.close()
        for created_at, action in rows:
            match = re.search(r"вариант\s*№\s*(\d+)", action or "")
            if not match or not created_at:
                continue
            stamps.setdefault(int(match.group(1)), str(created_at))
    return stamps


def init_logs_db(filepath: str) -> str:
    """Создаёт ``logs.db``, таблицы и один раз переносит старые строки."""
    db_path = get_logs_db_path(filepath)
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        _ensure_app_log_table(conn, db_path)
        _ensure_task_mistakes_table(conn, db_path)
        _migrate_legacy_logs(conn, db_path, filepath)
        conn.commit()
    except Exception:
        _forget_schema(db_path)
        raise
    finally:
        conn.close()
    return db_path


def _rollback(conn: sqlite3.Connection) -> None:
    """Откатывает незавершённую запись.

    Соединение теперь живёт в пуле, поэтому после перехваченной ошибки его
    никто не закроет за нас: без отката следующий ``get_connection`` сделает
    его принудительно и потеряет чужую работу в той же транзакции.
    """
    try:
        if conn.in_transaction:
            conn.rollback()
    except sqlite3.Error:
        pass


def ensure_log_tables(db_path: str) -> None:
    """Создаёт обе таблицы (``app_log`` и ``task_mistakes``), если их нет."""
    conn = db_pool.get_connection(db_path)
    _ensure_app_log_table(conn, db_path)
    _ensure_task_mistakes_table(conn, db_path)
    conn.commit()


def append_log(
    base_path: str,
    action: str,
    *,
    computer_name: str = "",
    hostname: str = "",
    ip_address: str = "",
    username: str = "",
    connection: sqlite3.Connection | None = None,
) -> None:
    """Дописывает запись в таблицу ``app_log``.

    Сбой БД глушится — журналирование не должно валить приложение.
    ``connection`` позволяет войти в общую транзакцию вызывающего (сдача
    теста): тогда отдельного commit нет, а ошибка пробрасывается наверх.
    """
    db_path = get_logs_db_path(base_path)
    owns_connection = connection is None
    conn = connection if connection is not None else db_pool.get_connection(db_path)
    try:
        _ensure_app_log_table(conn, db_path)
        conn.execute(
            "INSERT INTO app_log "
            "(created_at, action, computer_name, hostname, ip_address, username) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                datetime.now().isoformat(timespec="seconds"),
                action,
                computer_name,
                hostname,
                ip_address,
                username,
            ),
        )
        if owns_connection:
            conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        if not owns_connection:
            raise
        _rollback(conn)


def append_mistake(base_path: str, task_path: str) -> None:
    """Регистрирует одну ошибку ученика — одна строка в ``task_mistakes``.

    ``task_path`` сохраняется в том же виде, в котором он попадал в
    ``oshibki.txt``: например ``"/3/3019_3.jpg"``.
    """
    db_path = get_logs_db_path(base_path)
    conn = db_pool.get_connection(db_path)
    try:
        _ensure_task_mistakes_table(conn, db_path)
        conn.execute(
            "INSERT INTO task_mistakes (created_at, task_path) VALUES (?, ?)",
            (datetime.now().isoformat(timespec="seconds"), task_path),
        )
        conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        _rollback(conn)
        raise


def append_mistakes(
    base_path: str,
    task_paths,
    *,
    connection: sqlite3.Connection | None = None,
) -> None:
    """Записывает несколько ошибок одной транзакцией.

    На сетевой папке это заметно быстрее, чем отдельный commit на каждую
    ошибку: при сдаче работы их может быть до десяти. ``connection``
    позволяет записать ошибки в общую транзакцию сдачи теста.
    """
    paths = [str(path) for path in task_paths if path]
    if not paths:
        return
    db_path = get_logs_db_path(base_path)
    owns_connection = connection is None
    conn = connection if connection is not None else db_pool.get_connection(db_path)
    try:
        _ensure_task_mistakes_table(conn, db_path)
        now = datetime.now().isoformat(timespec="seconds")
        conn.executemany(
            "INSERT INTO task_mistakes (created_at, task_path) VALUES (?, ?)",
            [(now, path) for path in paths],
        )
        if owns_connection:
            conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        if owns_connection:
            _rollback(conn)
        raise


def count_mistakes_per_task(base_path: str) -> list[tuple[str, int]]:
    """Возвращает список ``(task_path, count)`` по всем зарегистрированным ошибкам.

    Сортировка — по убыванию количества (как в исходном дереве редактора
    ответов). Если таблицы нет — возвращается пустой список.
    """
    db_path = get_logs_db_path(base_path)
    if not os.path.exists(db_path):
        return []
    conn = db_pool.get_connection(db_path)
    try:
        _ensure_task_mistakes_table(conn, db_path)
        rows = conn.execute(
            "SELECT task_path, COUNT(*) AS cnt "
            "FROM task_mistakes "
            "GROUP BY task_path "
            "ORDER BY cnt DESC, task_path ASC"
        ).fetchall()
    except sqlite3.Error:
        _forget_schema(db_path)
        raise
    return [(str(row[0]), int(row[1])) for row in rows]


def delete_mistakes_by_path(base_path: str, task_path: str) -> int:
    """Удаляет все записи об ошибках конкретного задания. Возвращает число удалённых строк."""
    db_path = get_logs_db_path(base_path)
    if not os.path.exists(db_path):
        return 0
    conn = db_pool.get_connection(db_path)
    try:
        _ensure_task_mistakes_table(conn, db_path)
        cur = conn.execute(
            "DELETE FROM task_mistakes WHERE task_path = ?", (task_path,)
        )
        conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        raise
    return cur.rowcount or 0


def delete_mistakes_by_paths(base_path: str, task_paths) -> int:
    """Удаляет ошибки сразу по нескольким путям заданий.

    Нужна редактору заданий: удалённое задание не должно оставаться в
    накопителе ошибок. Одна транзакция вместо отдельного удаления на путь.
    """
    paths = [str(path) for path in task_paths if str(path)]
    if not paths:
        return 0
    db_path = get_logs_db_path(base_path)
    if not os.path.exists(db_path):
        return 0
    conn = db_pool.get_connection(db_path)
    try:
        _ensure_task_mistakes_table(conn, db_path)
        cur = conn.executemany(
            "DELETE FROM task_mistakes WHERE task_path = ?",
            [(path,) for path in paths],
        )
        conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        raise
    return cur.rowcount or 0


def delete_all_mistakes(base_path: str) -> int:
    """Очищает таблицу ``task_mistakes``. Возвращает число удалённых строк."""
    db_path = get_logs_db_path(base_path)
    if not os.path.exists(db_path):
        return 0
    conn = db_pool.get_connection(db_path)
    try:
        _ensure_task_mistakes_table(conn, db_path)
        cur = conn.execute("DELETE FROM task_mistakes")
        conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        raise
    return cur.rowcount or 0


def clear_all_logs(base_path: str) -> dict[str, int]:
    """Очищает ``app_log`` и ``task_mistakes`` в ``logs.db``.

    Возвращает число удалённых строк по таблицам. Если файла ещё нет,
    ничего не создаётся: очистка импортированной базы не должна плодить
    пустые базы.
    """
    counts = {"app_log": 0, "task_mistakes": 0}
    db_path = get_logs_db_path(base_path)
    if not os.path.exists(db_path):
        return counts
    conn = db_pool.get_connection(db_path)
    try:
        _ensure_app_log_table(conn, db_path)
        _ensure_task_mistakes_table(conn, db_path)
        for table in counts:
            try:
                row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
                counts[table] = int(row[0]) if row else 0
                conn.execute(f"DELETE FROM {table}")
            except sqlite3.Error:
                counts[table] = 0
        conn.commit()
    except sqlite3.Error:
        _forget_schema(db_path)
        raise
    return counts

# ---------------------------------------------------------------------- #
# Чтение журнала для страницы «Журнал действий»
# ---------------------------------------------------------------------- #

#: Ожидание блокировки для чтений журнала. Раньше это были отдельные
#: read-only соединения с таймаутом 10 с; пул по умолчанию ждёт 15 с, а
#: страница журнала должна сообщать о занятости базы быстрее.
LOG_READ_TIMEOUT = 10.0


@dataclass(frozen=True)
class LogEntry:
    """Одна запись ``app_log``."""

    created_at: str
    action: str
    computer_name: str = ""
    hostname: str = ""
    ip_address: str = ""
    username: str = ""


def _log_where(
    *,
    days: int | None,
    search: str,
    computer: str,
    names: dict[str, str] | None = None,
) -> tuple[str, list[str]]:
    names = names or {}
    where: list[str] = []
    params: list[str] = []
    if days:
        threshold = (
            datetime.now() - timedelta(days=int(days))
        ).isoformat(timespec="seconds")
        where.append("created_at >= ?")
        params.append(threshold)
    if computer:
        # В журнале хранится настоящее имя (WIN-...), а фильтр показывает
        # виртуальное. Переводим выбранное отображаемое имя обратно.
        raws = [
            raw
            for raw, shown in names.items()
            if computer_names.normalize_name(shown)
            == computer_names.normalize_name(computer)
        ]
        if not raws:
            raws = [computer]
        placeholders = ", ".join("?" for _ in raws)
        where.append(f"COALESCE(computer_name, '') IN ({placeholders})")
        params.extend(raws)
    if search:
        needle = f"%{search.strip()}%"
        clause = (
            "(action LIKE ? OR COALESCE(username, '') LIKE ? "
            "OR COALESCE(computer_name, '') LIKE ?"
        )
        params.extend([needle, needle, needle])
        # Поиск по виртуальному имени тоже должен находить записи, хотя в
        # базе лежит исходное WIN-....
        needles = search.strip().casefold()
        matches = [
            raw
            for raw, shown in names.items()
            if needles and needles in shown.casefold()
        ]
        if matches:
            placeholders = ", ".join("?" for _ in matches)
            clause += f" OR COALESCE(computer_name, '') IN ({placeholders})"
            params.extend(matches)
        clause += ")"
        where.append(clause)
    return (" WHERE " + " AND ".join(where)) if where else "", params


def fetch_log(
    base_path: str,
    *,
    days: int | None = None,
    search: str = "",
    computer: str = "",
    limit: int = 2000,
) -> list[LogEntry]:
    """Записи журнала, новые сверху. Больше ``limit`` строк не читается."""
    db_path = get_logs_db_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return []
    try:
        conn = db_pool.get_connection(db_path, timeout=LOG_READ_TIMEOUT)
    except sqlite3.Error:
        return []
    try:
        if not _app_log_ready(conn):
            return []
        names = computer_names.load_names(base_path)
        where, params = _log_where(
            days=days, search=search, computer=computer, names=names
        )
        rows = conn.execute(
            "SELECT created_at, action, COALESCE(computer_name, ''), "
            "COALESCE(hostname, ''), COALESCE(ip_address, ''), "
            "COALESCE(username, '') "
            f"FROM app_log{where} ORDER BY id DESC LIMIT ?",
            [*params, int(limit)],
        ).fetchall()
    except sqlite3.Error:
        _forget_schema(db_path)
        return []
    return [
        LogEntry(
            created_at=str(row[0]),
            action=str(row[1]),
            computer_name=computer_names.lookup(names, str(row[2])),
            hostname=str(row[3]),
            ip_address=str(row[4]),
            username=str(row[5]),
        )
        for row in rows
    ]


def log_count(base_path: str, *, days: int | None = None) -> int:
    """Количество записей в журнале (по фильтру, если задан)."""
    db_path = get_logs_db_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return 0
    try:
        conn = db_pool.get_connection(db_path, timeout=LOG_READ_TIMEOUT)
    except sqlite3.Error:
        return 0
    try:
        if not _app_log_ready(conn):
            return 0
        where, params = _log_where(days=days, search="", computer="")
        row = conn.execute(f"SELECT COUNT(*) FROM app_log{where}", params).fetchone()
    except sqlite3.Error:
        _forget_schema(db_path)
        return 0
    return int(row[0]) if row else 0


def log_computers(base_path: str) -> list[str]:
    """Список компьютеров, встречающихся в журнале."""
    db_path = get_logs_db_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return []
    try:
        conn = db_pool.get_connection(db_path, timeout=LOG_READ_TIMEOUT)
    except sqlite3.Error:
        return []
    try:
        if not _app_log_ready(conn):
            return []
        rows = conn.execute(
            "SELECT DISTINCT computer_name FROM app_log "
            "WHERE COALESCE(computer_name, '') <> '' ORDER BY computer_name"
        ).fetchall()
    except sqlite3.Error:
        _forget_schema(db_path)
        return []
    names = computer_names.load_names(base_path)
    return sorted({computer_names.lookup(names, str(row[0])) for row in rows})


def log_span(base_path: str) -> tuple[str, str] | None:
    """Начало и конец периода в журнале."""
    db_path = get_logs_db_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return None
    try:
        conn = db_pool.get_connection(db_path, timeout=LOG_READ_TIMEOUT)
    except sqlite3.Error:
        return None
    try:
        if not _app_log_ready(conn):
            return None
        row = conn.execute(
            "SELECT MIN(created_at), MAX(created_at) FROM app_log"
        ).fetchone()
    except sqlite3.Error:
        _forget_schema(db_path)
        return None
    if not row or not row[0]:
        return None
    return str(row[0]), str(row[1])
