"""Работа с банком заданий в таблице ``tasks`` SQLite-базы."""
from __future__ import annotations

import os
import sqlite3

from app.core import log_repo, ref_cache, schema_probe
from app.core.db_pool import (
    DEFAULT_TIMEOUT,
    SCREEN_TIMEOUT,
    close_connection,
    get_connection,
    read_connection,
)
from app.core.subject_profile import current_profile
from app.core.task_storage import TaskStorage, normalize_task_rel_path


TASKS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    image_path TEXT NOT NULL UNIQUE,
    answer TEXT NOT NULL DEFAULT '',
    level INTEGER NOT NULL DEFAULT 0,
    reference_level INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
)
"""


def get_database_path(base_path):
    """Возвращает путь к database.db."""
    return os.path.join(base_path, "database.db")


def _drop_mistakes(base_path, paths) -> None:
    """Убирает ошибки удалённых заданий из ``logs.db`` (необязательный шаг)."""
    try:
        log_repo.delete_mistakes_by_paths(base_path, [str(p) for p in paths])
    except Exception as exc:  # noqa: BLE001 — журнал не должен мешать удалению
        print(f"[tasks] ошибки удалённых заданий не убраны: {exc}")


_TASK_COLUMNS = {
    "image_path": "TEXT NOT NULL DEFAULT ''",
    "answer": "TEXT NOT NULL DEFAULT ''",
    "level": "INTEGER NOT NULL DEFAULT 0",
    "reference_level": "INTEGER NOT NULL DEFAULT 0",
    "active": "INTEGER NOT NULL DEFAULT 1",
}


#: Базы, в которых схема ``tasks`` уже проверена в этом процессе.
#: Проверка — три запроса (``sqlite_master``, ``PRAGMA table_info``, индекс) —
#: выполнялась перед каждым чтением таблицы: на старте приложения это 4 пробы
#: подряд, а на сетевой папке каждая проба стоит сетевого обхода. Поэтому
#: положительный результат держим в кэше. Ключ — отпечаток файла
#: (:mod:`app.core.schema_probe`): если поверх базы положили копию со старой
#: схемой, отпечаток не совпадёт и колонки до-мигрируются заново. Рабочую
#: папку можно переключить на другую базу — её отпечаток другой, и схема
#: проверяется заново.
_schema_ready = schema_probe.SchemaCache()


def _reset_connection(db_path) -> None:
    """Закрывает соединение и снимает отметку о проверенной схеме.

    Разовый сбой запроса (блокировка, подмена файла) не должен оставлять
    модуль с ложным «схема проверена» до перезапуска приложения: следующая
    попытка проверит схему заново.
    """
    _schema_ready.forget(db_path)
    close_connection(db_path)


def _tasks_schema_ready(
    conn: sqlite3.Connection, db_path: str | None = None
) -> bool:
    if db_path and _schema_ready.is_fresh(db_path):
        return True
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tasks'"
    ).fetchone()
    if row is None:
        return False
    columns = {item[1] for item in conn.execute("PRAGMA table_info(tasks)").fetchall()}
    if not all(name in columns for name in _TASK_COLUMNS):
        return False
    index = conn.execute(
        "SELECT 1 FROM sqlite_master "
        "WHERE type = 'index' AND name = 'idx_tasks_image_path'"
    ).fetchone()
    if index is None:
        return False
    if db_path:
        _schema_ready.remember(db_path)
    return True


def ensure_tasks_table(db_path, *, timeout=DEFAULT_TIMEOUT):
    """Создаёт таблицу tasks, если её ещё нет.

    На сетевой папке важен каждый commit, поэтому при готовой схеме функция
    ничего не пишет в базу — только читает метаданные.
    """
    try:
        conn = get_connection(db_path, timeout=timeout)
        if _tasks_schema_ready(conn, db_path):
            return
        conn.execute(TASKS_TABLE_SQL)
        existing_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
        }
        for column_name, column_type in _TASK_COLUMNS.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {column_name} {column_type}")
        try:
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_image_path ON tasks(image_path)"
            )
        except sqlite3.IntegrityError:
            pass
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_active ON tasks(active)"
        )
        conn.commit()
        # Схема доведена до нужной — дальше проверки не нужны.
        _schema_ready.remember(db_path)
    except sqlite3.Error:
        # Запись/ALTER могли упасть на середине: доверять кэшу для этой базы
        # больше нельзя, следующая попытка должна проверить схему заново.
        _reset_connection(db_path)
        raise


def normalize_image_path(image_path):
    """Нормализует путь картинки для хранения в БД."""
    return normalize_task_rel_path(image_path)


def find_image_path(base_path, image_name, task_numbers=None):
    """Находит относительный путь картинки по имени файла."""
    image_name = normalize_image_path(image_name)
    if "/" in image_name:
        return image_name
    storage = TaskStorage(base_path, task_numbers=task_numbers)
    return storage.resolve_rel(image_name) or image_name


def _task_file_key(image_path):
    """Ключ файла задания для быстрого поиска в индексе."""
    return os.path.normcase(normalize_image_path(image_path).replace("/", os.sep))


def scan_task_files(base_path):
    """Строит индекс файлов заданий: ``ключ -> время изменения``.

    Читает корень и папки заданий обеих раскладок (``tasks/1..N`` и
    ``1..N``) по одному разу. Это важно для сетевых папок и защищает
    «удаление без файлов» от ложных срабатываний после смены раскладки.
    """
    files = {}
    if not base_path:
        return files

    storage = TaskStorage(base_path)
    for logical, physical, mtime in storage.scan_entries_with_stat():
        if mtime is None:
            try:
                mtime = os.stat(physical).st_mtime
            except OSError:
                continue
        files[_task_file_key(logical)] = mtime
    return files


def resolve_task_path_from_files(image_path, files, task_numbers=None):
    """Находит путь задания в готовом индексе файлов."""
    image_name = normalize_image_path(image_path)
    if not image_name:
        return None

    if _task_file_key(image_name) in files:
        return image_name

    if "/" in image_name:
        return None

    if task_numbers is None:
        task_numbers = current_profile().task_numbers()
    for task_number in task_numbers:
        candidate = f"{task_number}/{image_name}"
        if _task_file_key(candidate) in files:
            return candidate
    return None


def get_task_file_mtime(files, image_path, task_numbers=None):
    """Возвращает mtime задания из индекса или ``None``."""
    task_path = resolve_task_path_from_files(image_path, files, task_numbers)
    if not task_path:
        return None
    return files.get(_task_file_key(task_path))


def resolve_existing_task_path(base_path, image_path):
    """Возвращает логический путь к существующему файлу задания или ``None``.

    Учитывает обе раскладки: ``tasks/<n>/<файл>`` и ``<n>/<файл>``.
    """
    image_name = normalize_image_path(image_path)
    if not image_name:
        return None
    return TaskStorage(base_path).resolve_rel(image_name)


def list_tasks_without_files(base_path):
    """Возвращает задания, для которых в папке данных нет файла."""
    files = scan_task_files(base_path)
    task_numbers = TaskStorage(base_path).discover_task_numbers()
    return [
        task
        for task in list_tasks(base_path)
        if resolve_task_path_from_files(
            task["image_path"], files, task_numbers
        ) is None
    ]


def delete_tasks_without_files(base_path):
    """Удаляет задания без файлов и связанные с ними навыки/ошибки.

    Возвращает список путей удалённых заданий.
    """
    missing = list_tasks_without_files(base_path)
    if not missing:
        return []

    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)

    ids = [int(task["id"]) for task in missing]
    paths = [task["image_path"] for task in missing]
    path_variants = set()
    for path in paths:
        clean_path = normalize_image_path(path)
        if clean_path:
            path_variants.add(clean_path)
            path_variants.add("/" + clean_path)

    try:
        conn = get_connection(db_path)
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "task_skills" in tables:
            conn.executemany(
                "DELETE FROM task_skills WHERE task_id = ?",
                [(path,) for path in path_variants],
            )
        conn.executemany(
            "DELETE FROM tasks WHERE id = ?",
            [(task_id,) for task_id in ids],
        )
        conn.commit()
        # Навыки и ошибки удалённых заданий убраны — кэш справочника устарел.
        ref_cache.invalidate(db_path)
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    # Ошибки учеников теперь в logs.db: их удаление в основную транзакцию
    # не входит, чтобы сбой журнала не отменял удаление заданий.
    _drop_mistakes(base_path, path_variants)
    return paths


def upsert_task(
    base_path,
    image_path,
    answer,
    level,
    reference_level=None,
    active=None,
):
    """Добавляет или обновляет задание в таблице tasks.

    ``active=None`` — флаг активности не трогается: сохранение уровня или
    ответа не должно включать выключенное задание обратно.
    """
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    normalized_path = normalize_image_path(image_path)
    task_level = int(level)
    task_reference_level = int(reference_level if reference_level is not None else level)

    try:
        conn = get_connection(db_path)
        current_id = conn.execute(
            "SELECT id FROM tasks WHERE image_path = ? ORDER BY id LIMIT 1",
            (normalized_path,),
        ).fetchone()
        if current_id:
            if active is None:
                conn.execute(
                    """
                    UPDATE tasks
                    SET answer = ?, level = ?, reference_level = ?
                    WHERE id = ?
                    """,
                    (str(answer), task_level, task_reference_level, current_id[0]),
                )
            else:
                conn.execute(
                    """
                    UPDATE tasks
                    SET answer = ?, level = ?, reference_level = ?, active = ?
                    WHERE id = ?
                    """,
                    (
                        str(answer),
                        task_level,
                        task_reference_level,
                        1 if active else 0,
                        current_id[0],
                    ),
                )
        else:
            conn.execute(
                """
                INSERT INTO tasks (image_path, answer, level, reference_level, active)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    normalized_path,
                    str(answer),
                    task_level,
                    task_reference_level,
                    1 if active is None else (1 if active else 0),
                ),
            )
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def set_task_active(base_path, task_id, active):
    """Включает или выключает задание в выдаче вариантов.

    ``task_id`` — id строки ``tasks``. Возвращает ``True``, если строка
    изменилась. Выключенное задание остаётся в базе и в истории, но не
    попадает ни в один новый вариант.
    """
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        cursor = conn.execute(
            "UPDATE tasks SET active = ? WHERE id = ?",
            (1 if active else 0, int(task_id)),
        )
        conn.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


#: Максимум id в одном ``IN (...)``: старые сборки SQLite держат лимит
#: 999 переменных, чанк с запасом не упирается в него даже на школьных ПК.
_ID_CHUNK = 400


def _id_chunks(task_ids):
    ids = sorted({int(task_id) for task_id in task_ids})
    for start in range(0, len(ids), _ID_CHUNK):
        yield ids[start:start + _ID_CHUNK]


def set_tasks_active(base_path, task_ids, active):
    """Массово включает/выключает задания одним коммитом.

    В отличие от :func:`set_task_active` в цикле, на сетевой базе это один
    обмен вместо N. Возвращает число фактически изменённых строк.
    """
    ids = sorted({int(task_id) for task_id in task_ids})
    if not ids:
        return 0
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    flag = 1 if active else 0
    changed = 0
    try:
        conn = get_connection(db_path)
        for chunk in _id_chunks(ids):
            placeholders = ",".join("?" for _ in chunk)
            cursor = conn.execute(
                f"UPDATE tasks SET active = ? WHERE active != ? AND id IN ({placeholders})",
                (flag, flag, *chunk),
            )
            changed += cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return int(changed)


def set_tasks_level(base_path, task_ids, level, reference_level=None):
    """Массово меняет уровень заданий одним коммитом.

    ``reference_level=None`` — эталон не трогается. Возвращает число
    изменённых строк.
    """
    ids = sorted({int(task_id) for task_id in task_ids})
    if not ids:
        return 0
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    task_level = int(level)
    changed = 0
    try:
        conn = get_connection(db_path)
        for chunk in _id_chunks(ids):
            placeholders = ",".join("?" for _ in chunk)
            if reference_level is None:
                cursor = conn.execute(
                    f"UPDATE tasks SET level = ? WHERE level != ? AND id IN ({placeholders})",
                    (task_level, task_level, *chunk),
                )
            else:
                ref = int(reference_level)
                cursor = conn.execute(
                    f"UPDATE tasks SET level = ?, reference_level = ? "
                    f"WHERE (level != ? OR reference_level != ?) AND id IN ({placeholders})",
                    (task_level, ref, task_level, ref, *chunk),
                )
            changed += cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return int(changed)


def reset_tasks_levels_to_reference(base_path, task_ids):
    """Сбрасывает уровень выбранных заданий к эталонному одним коммитом."""
    ids = sorted({int(task_id) for task_id in task_ids})
    if not ids:
        return 0
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    changed = 0
    try:
        conn = get_connection(db_path)
        for chunk in _id_chunks(ids):
            placeholders = ",".join("?" for _ in chunk)
            cursor = conn.execute(
                f"UPDATE tasks SET level = reference_level "
                f"WHERE level != reference_level AND id IN ({placeholders})",
                tuple(chunk),
            )
            changed += cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return int(changed)


def delete_tasks_by_ids(base_path, task_ids):
    """Удаляет задания по id вместе со связями навыков и ошибками.

    Файлы на диске не трогаются. Возвращает список путей удалённых заданий.
    """
    ids = sorted({int(task_id) for task_id in task_ids})
    if not ids:
        return []
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        paths = []
        for chunk in _id_chunks(ids):
            placeholders = ",".join("?" for _ in chunk)
            paths.extend(
                row[0]
                for row in conn.execute(
                    f"SELECT image_path FROM tasks WHERE id IN ({placeholders})",
                    tuple(chunk),
                ).fetchall()
            )
        if not paths:
            return []
        path_variants = set()
        for path in paths:
            clean_path = normalize_image_path(path)
            if clean_path:
                path_variants.add(clean_path)
                path_variants.add("/" + clean_path)
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "task_skills" in tables:
            conn.executemany(
                "DELETE FROM task_skills WHERE task_id = ?",
                [(path,) for path in sorted(path_variants)],
            )
        conn.executemany(
            "DELETE FROM tasks WHERE id = ?",
            [(task_id,) for task_id in ids],
        )
        conn.commit()
        # Навыки и ошибки удалённых заданий убраны — кэш справочника устарел.
        ref_cache.invalidate(db_path)
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    # Ошибки учеников живут в logs.db — отдельной транзакцией.
    _drop_mistakes(base_path, path_variants)
    return paths


def active_task_filenames(base_path, *, connection=None):
    """Имена файлов активных заданий.

    Нужна там, где задание выбирается прямо из папки, минуя БД: такие
    запасные пути не должны брать выключенное задание.

    Возвращает ``None``, если список активных определить нельзя (таблица
    ``tasks`` пуста или недоступна): тогда фильтр не применяется и выбор
    из папки работает по-старому. Пустое множество означало бы «запрещено
    всё» и оставило бы тест без заданий.
    """
    if connection is not None:
        rows = connection.execute(
            "SELECT image_path, COALESCE(active, 1) FROM tasks"
        ).fetchall()
        if not rows:
            return None
        return {
            os.path.basename(normalize_image_path(image_path))
            for image_path, active in rows
            if int(active or 0)
        }
    tasks = list_tasks(base_path)
    if not tasks:
        return None
    return {
        os.path.basename(task["image_path"])
        for task in tasks
        if task.get("active", 1)
    }


def update_task_level(base_path, image_path, level):
    """Обновляет изменяемый уровень задания."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        conn.execute(
            "UPDATE tasks SET level = ? WHERE image_path = ?",
            (int(level), normalize_image_path(image_path)),
        )
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise


def update_task_levels_batch(base_path, updates):
    """Обновляет уровни нескольких заданий одной транзакцией."""
    rows = [
        (int(level), normalize_image_path(image_path))
        for image_path, level in (updates or ())
    ]
    if not rows:
        return 0
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        conn.executemany(
            "UPDATE tasks SET level = ? WHERE image_path = ?",
            rows,
        )
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return len(rows)


def list_tasks_with_level_diff(base_path):
    """Возвращает задания, у которых текущий уровень отличается от эталонного.

    Каждый элемент содержит ``image_path``, ``answer``, ``level`` и
    ``reference_level``. Используется окном сброса уровней, чтобы показать
    пользователю предварительный список изменений до их применения.
    """
    return [
        task
        for task in list_tasks(base_path)
        if int(task["level"]) != int(task["reference_level"])
    ]


def reset_all_levels_to_reference(base_path):
    """Сбрасывает уровень всех заданий обратно к эталонному.

    Возвращает количество фактически изменённых строк (то есть тех заданий,
    у которых ``level`` действительно отличался от ``reference_level``).
    """
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        cursor = conn.execute(
            "UPDATE tasks SET level = reference_level WHERE level != reference_level"
        )
        changed = cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return int(changed)


def list_tasks(base_path):
    """Возвращает все задания из таблицы tasks."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    with read_connection(db_path, timeout=DEFAULT_TIMEOUT) as conn:
        rows = conn.execute(
            """
            SELECT id, image_path, answer, level, reference_level, active
            FROM tasks
            ORDER BY id
            """
        ).fetchall()
    return [
        {
            "id": int(task_id),
            "image_path": normalize_image_path(image_path),
            "answer": answer,
            "level": int(level),
            "reference_level": int(reference_level),
            "active": 1 if active is None or int(active) else 0,
        }
        for task_id, image_path, answer, level, reference_level, active in rows
    ]


def count_tasks(base_path, *, timeout=SCREEN_TIMEOUT, active_only=False):
    """Считает задания в таблице tasks (при ``active_only`` — только активные)."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path, timeout=timeout)
    sql = "SELECT COUNT(*) FROM tasks"
    if active_only:
        sql += " WHERE active = 1"
    with read_connection(db_path, timeout=timeout) as conn:
        return int(conn.execute(sql).fetchone()[0])


def get_answer_map(base_path):
    """Возвращает ответы по полному пути и имени файла."""
    answers = {}
    for task in list_tasks(base_path):
        image_path = task["image_path"]
        answer = str(task["answer"]).lower()
        answers[image_path] = answer
        answers[os.path.basename(image_path)] = answer
    return answers


def list_skill_catalog(base_path):
    """Справочник микронавыков: ``[(skill_id, название, номер задания), ...]``.

    В старых базах таблицы ``skills`` может не быть — тогда список пуст.
    """
    db_path = get_database_path(base_path)
    try:
        with read_connection(db_path, timeout=DEFAULT_TIMEOUT) as conn:
            rows = conn.execute(
                "SELECT skill_id, skill_name, task_type FROM skills "
                "ORDER BY task_type, skill_name COLLATE NOCASE"
            ).fetchall()
    except sqlite3.Error:
        return []
    return [
        (int(skill_id), str(skill_name), int(task_type))
        for skill_id, skill_name, task_type in rows
    ]


def get_task_skill_map(base_path):
    """Связи заданий с микронавыками: ``image_path -> {skill_id, ...}``."""
    db_path = get_database_path(base_path)
    result: dict[str, set[int]] = {}
    try:
        with read_connection(db_path, timeout=DEFAULT_TIMEOUT) as conn:
            rows = conn.execute(
                "SELECT task_id, skill_id FROM task_skills"
            ).fetchall()
    except sqlite3.Error:
        return result
    for task_id, skill_id in rows:
        path = normalize_image_path(task_id)
        if path:
            result.setdefault(path, set()).add(int(skill_id))
    return result


def list_task_skills(base_path, task_id):
    """Микронавыки одного задания: ``[(skill_id, название, weight), ...]``."""
    db_path = get_database_path(base_path)
    path = normalize_image_path(task_id)
    with read_connection(db_path, timeout=DEFAULT_TIMEOUT) as conn:
        rows = conn.execute(
            """
            SELECT ts.skill_id, s.skill_name, ts.weight
            FROM task_skills ts
            JOIN skills s ON s.skill_id = ts.skill_id
            WHERE ts.task_id = ?
            ORDER BY s.skill_name COLLATE NOCASE
            """,
            (path,),
        ).fetchall()
    return [
        (int(skill_id), str(skill_name), float(weight))
        for skill_id, skill_name, weight in rows
    ]


def save_task_skills(base_path, task_id, skills):
    """Заменяет набор микронавыков задания.

    ``skills`` — последовательность пар ``(skill_id, weight)``. Возвращает
    количество записанных связей.
    """
    db_path = get_database_path(base_path)
    path = normalize_image_path(task_id)
    rows = [(path, int(skill_id), float(weight)) for skill_id, weight in skills]
    try:
        conn = get_connection(db_path, timeout=DEFAULT_TIMEOUT)
        conn.execute("DELETE FROM task_skills WHERE task_id = ?", (path,))
        conn.executemany(
            "INSERT INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
            rows,
        )
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    # Набор связей изменился — снимок для расчёта навыков устарел.
    ref_cache.invalidate(db_path)
    return len(rows)


def add_skill_to_tasks(base_path, task_ids, skill_id, weight=0.6):
    """Добавляет один микронавык нескольким заданиям, не трогая остальные.

    Если навык уже был, обновляется только его вес. Возвращает число
    заданий, которым назначен навык.
    """
    db_path = get_database_path(base_path)
    paths = []
    seen = set()
    for task_id in task_ids:
        path = normalize_image_path(task_id)
        if path and path not in seen:
            seen.add(path)
            paths.append(path)
    if not paths:
        return 0

    rows = [(path, int(skill_id), float(weight)) for path in paths]
    try:
        conn = get_connection(db_path, timeout=DEFAULT_TIMEOUT)
        conn.executemany(
            "INSERT INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?) "
            "ON CONFLICT(task_id, skill_id) DO UPDATE SET weight = excluded.weight",
            rows,
        )
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    # Набор связей изменился — снимок для расчёта навыков устарел.
    ref_cache.invalidate(db_path)
    return len(rows)


def _level_group_key(image_path: str) -> tuple[int, str] | None:
    """Номер позиции и имя файла из пути вида ``4/4_12.jpg``."""
    number_text, _sep, name = image_path.partition("/")
    if not name or not number_text.isdigit():
        return None
    return int(number_text), os.path.basename(name)


def get_task_filenames_by_level(base_path, level, *, connection=None):
    """Имена файлов по номерам заданий для одного уровня.

    Один запрос к таблице ``tasks`` на весь вариант вместо отдельного
    запроса на каждый номер задания — на сетевой базе это заметная
    экономия времени при старте теста. Уровень и активность отсекаются в
    SQL: остальные строки таблицы для варианта не нужны.

    ``connection`` — готовое соединение вызывающего (только чтение): тогда
    второе подключение к файлу базы не открывается. Без него используется
    общий путь через :func:`list_tasks`.
    """
    task_level = int(level)
    grouped: dict[int, list[str]] = {}
    if connection is not None:
        rows = connection.execute(
            "SELECT image_path FROM tasks "
            "WHERE COALESCE(active, 1) = 1 AND COALESCE(level, 0) = ?",
            (task_level,),
        ).fetchall()
        paths = (normalize_image_path(row[0]) for row in rows)
    else:
        paths = (
            task["image_path"]
            for task in list_tasks(base_path)
            if task.get("active", 1) and int(task["level"]) == task_level
        )
    for image_path in paths:
        entry = _level_group_key(image_path)
        if entry is None:
            continue
        grouped.setdefault(entry[0], []).append(entry[1])
    return grouped


def get_task_filenames_by_levels_and_active(base_path, levels, *, connection=None):
    """Задания нескольких уровней и активные имена из одного чтения ``tasks``.

    Нужна сборке варианта: кроме своего уровня ей могут понадобиться задания
    ниже — для несформированных микронавыков. Один проход по таблице дешевле
    отдельного запроса на каждый уровень, особенно на сетевой папке.

    Возвращает ``(grouped, active_names)``. ``grouped`` — словарь
    ``уровень -> {номер задания: [имена файлов]}``; ключ есть для каждого
    запрошенного уровня, даже если заданий этого уровня нет. ``active_names``
    — как у :func:`get_task_filenames_by_level_and_active`.

    ``connection`` — готовое соединение вызывающего (только чтение): тогда
    второе подключение к файлу базы не открывается.
    """
    wanted = {int(value) for value in levels}
    grouped: dict[int, dict[int, list[str]]] = {value: {} for value in wanted}
    active_names: set[str] = set()
    has_rows = False
    if connection is not None:
        rows = connection.execute(
            "SELECT image_path, COALESCE(level, 0), COALESCE(active, 1) FROM tasks"
        ).fetchall()
        entries = (
            (normalize_image_path(image_path), int(level_value), int(active_value))
            for image_path, level_value, active_value in rows
        )
    else:
        entries = (
            (task["image_path"], int(task["level"]), int(task.get("active", 1)))
            for task in list_tasks(base_path)
        )
    for image_path, level_value, active_value in entries:
        has_rows = True
        if not active_value:
            continue
        active_names.add(os.path.basename(image_path))
        if level_value not in wanted:
            continue
        entry = _level_group_key(image_path)
        if entry is None:
            continue
        grouped[level_value].setdefault(entry[0], []).append(entry[1])
    return grouped, (active_names if has_rows else None)


def get_task_filenames_by_level_and_active(base_path, level, *, connection=None):
    """Задания одного уровня и активные имена из одного чтения ``tasks``.

    Сборке варианта нужны обе выборки: задания по уровню для отбора и полный
    набор активных имён для резервного выбора прямо из папки. Раньше это были
    два чтения одной таблицы, каждое со своей пробой схемы — здесь оба
    результата строятся в одном проходе по одному результату запроса.

    Возвращает ``(grouped, active_names)``: ``grouped`` — как у
    :func:`get_task_filenames_by_level`, ``active_names`` — как у
    :func:`active_task_filenames` (``None``, если таблица пуста или
    недоступна: тогда фильтр по активности не применяется, иначе пустое
    множество запретило бы все задания).
    """
    grouped, active_names = get_task_filenames_by_levels_and_active(
        base_path, (level,), connection=connection
    )
    return grouped.get(int(level), {}), active_names


def get_task_filenames_by_level_and_task_number(base_path, level, task_number):
    """Возвращает имена файлов заданий заданного номера и уровня."""
    return list(get_task_filenames_by_level(base_path, level).get(int(task_number), ()))


def format_tasks_text(base_path):
    """Формирует текстовое представление таблицы tasks для редактора."""
    lines = [
        f"{task['image_path']} {task['answer']} {task['level']} {task['reference_level']}"
        for task in list_tasks(base_path)
    ]
    return "\n".join(lines)


def parse_task_line(line):
    """Разбирает строку задания с ответом, который может содержать пробелы."""
    parts = line.strip().split()
    if len(parts) < 3:
        return None

    image_path = normalize_image_path(parts[0])
    if len(parts) >= 4:
        try:
            level = int(parts[-2])
            reference_level = int(parts[-1])
            answer = " ".join(parts[1:-2])
            return image_path, answer, level, reference_level
        except ValueError:
            pass

    try:
        level = int(parts[-1])
    except ValueError:
        return None

    answer = " ".join(parts[1:-1])
    return image_path, answer, level, level


def replace_tasks_from_text(base_path, tasks_text, baseline=None):
    """Перезаписывает таблицу tasks из строк редактора.

    ``baseline`` — снимок текста на момент открытия вкладки: словарь
    ``путь -> строка``. Если строка в присланном тексте не изменилась с
    момента снимка, берутся текущие значения из базы. Так массовое
    сохранение не откатывает уровни и ответы, изменённые в других вкладках
    уже после загрузки текста.

    Строки, для которых нет файла задания, пропускаются. Возвращает
    ``(пропущено, подставлено из базы)``.
    """
    parsed_rows = []
    skipped = 0
    files = scan_task_files(base_path)
    task_numbers = TaskStorage(base_path).discover_task_numbers()
    for line in tasks_text.splitlines():
        parsed = parse_task_line(line)
        if not parsed:
            continue
        image_path, answer, level, reference_level = parsed
        task_path = resolve_task_path_from_files(image_path, files, task_numbers)
        if not task_path:
            skipped += 1
            continue
        parsed_rows.append(
            (line.strip(), image_path, task_path, answer, level, reference_level)
        )

    if tasks_text.strip() and not parsed_rows:
        raise ValueError(
            "Не найдено ни одного задания с существующим файлом. "
            "Таблица tasks не изменена."
        )
    # Пустой (или пробельный) текст не должен вырезать всю таблицу: это
    # выглядит как «нет заданий», а не как осознанная очистка банка.
    if not parsed_rows:
        raise ValueError("Список заданий пуст — таблица tasks не изменена.")

    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        # Перезапись без потери флагов: выключенные задания, которые остались
        # в тексте, должны остаться выключенными.
        active_by_path = {
            row[0]: int(row[1] or 0)
            for row in conn.execute("SELECT image_path, active FROM tasks")
        }
        # Актуальные значения базы: по ним восстанавливаются строки текста,
        # которые пользователь не редактировал.
        current_by_path = {
            row[0]: (row[1], row[2], row[3])
            for row in conn.execute(
                "SELECT image_path, answer, level, reference_level FROM tasks"
            )
        }
        baseline = baseline or {}
        rows = []
        merged = 0
        for raw_line, image_path, task_path, answer, level, reference_level in parsed_rows:
            if (
                baseline.get(image_path) == raw_line
                and task_path in current_by_path
            ):
                current = current_by_path[task_path]
                if current != (answer, level, reference_level):
                    merged += 1
                answer, level, reference_level = current
            rows.append((task_path, answer, level, reference_level))

        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'tasks'")
        conn.executemany(
            """
            INSERT OR REPLACE INTO tasks
                (image_path, answer, level, reference_level, active)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (*row, active_by_path.get(row[0], 1))
                for row in rows
            ],
        )
        conn.commit()
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return skipped, merged


def migrate_lines_to_tasks(base_path, lines):
    """Переносит строки старого формата Otvet.txt в таблицу tasks."""
    rows_by_image_path = {}
    files = scan_task_files(base_path)
    task_numbers = TaskStorage(base_path).discover_task_numbers()
    for line in lines:
        parsed = parse_task_line(line)
        if not parsed:
            continue

        image_path, answer, level, _ = parsed
        task_path = resolve_task_path_from_files(image_path, files, task_numbers)
        if not task_path:
            continue
        rows_by_image_path[task_path] = (task_path, answer, level, level)
    rows = list(rows_by_image_path.values())

    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        active_by_path = {
            row[0]: int(row[1] or 0)
            for row in conn.execute("SELECT image_path, active FROM tasks")
        }
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'tasks'")
        conn.executemany(
            """
            INSERT OR REPLACE INTO tasks
                (image_path, answer, level, reference_level, active)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (*row, active_by_path.get(row[0], 1))
                for row in rows
            ],
        )
        conn.commit()
        migrated_count = int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
    except sqlite3.Error:
        _reset_connection(db_path)
        raise
    return migrated_count
