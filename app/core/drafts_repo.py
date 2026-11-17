"""Хранилище черновиков учеников в отдельной базе данных drafts.db.

Изолирует хранение рисунков и рукописных решений от основной database.db,
чтобы не увеличивать размер и не замедлять запросы статистики.
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

from app.core import schema_probe


def get_drafts_db_path(filepath: str) -> str:
    """Возвращает путь к файлу drafts.db в рабочей папке."""
    return os.path.join(filepath, "drafts.db")


#: Базы, в которых схема ``test_drafts`` уже проверена. Проверка — три
#: запроса (таблица, колонки, индексы) перед каждым сохранением черновиков;
#: поэтому положительный результат кэшируется. Ключ — отпечаток файла
#: (:mod:`app.core.schema_probe`): если поверх drafts.db положили копию со
#: старой схемой, отпечаток не совпадёт и колонки до-мигрируются заново.
_schema_checked = schema_probe.SchemaCache()


def _forget_schema(db_path: str) -> None:
    """Снимает отметку о проверенной схеме.

    Разовый сбой запроса (блокировка, подмена файла) не должен оставлять
    модуль с ложным «схема проверена» до перезапуска приложения: следующая
    попытка проверит схему заново и до-мигрирует.
    """
    _schema_checked.forget(db_path)


def _drafts_schema_ready(conn: sqlite3.Connection) -> bool:
    table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'test_drafts'"
    ).fetchone()
    if table is None:
        return False
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(test_drafts)").fetchall()
    }
    required = {
        "id", "test_id", "student_id", "student_name", "klass", "variant_num",
        "test_date", "task_idx", "image_path", "student_answer", "is_solved",
        "canvas_width", "canvas_height", "strokes_json", "erased_strokes_json",
        "was_erased",
    }
    if not required.issubset(columns):
        return False
    indexes = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'test_drafts'"
        )
    }
    return {"idx_drafts_test_id", "idx_drafts_student"}.issubset(indexes)


def _ensure_drafts_schema(conn: sqlite3.Connection, db_path: str = "") -> bool:
    """Создаёт/дополняет схему. Возвращает True, если что-то изменилось."""
    if db_path and _schema_checked.is_fresh(db_path):
        return False
    if _drafts_schema_ready(conn):
        if db_path:
            _schema_checked.remember(db_path)
        return False
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS test_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_id INTEGER,
            student_id INTEGER,
            student_name TEXT,
            klass TEXT,
            variant_num TEXT,
            test_date TEXT,
            task_idx INTEGER,
            image_path TEXT,
            student_answer TEXT,
            is_solved INTEGER DEFAULT 0,
            canvas_width INTEGER DEFAULT 0,
            canvas_height INTEGER DEFAULT 0,
            strokes_json TEXT,
            erased_strokes_json TEXT,
            was_erased INTEGER DEFAULT 0
        )
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_drafts_test_id ON test_drafts(test_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_drafts_student ON test_drafts(student_id, test_date)")
    columns = {
        row[1] for row in cur.execute("PRAGMA table_info(test_drafts)").fetchall()
    }
    if "was_erased" not in columns:
        cur.execute("ALTER TABLE test_drafts ADD COLUMN was_erased INTEGER DEFAULT 0")
    if "erased_strokes_json" not in columns:
        cur.execute("ALTER TABLE test_drafts ADD COLUMN erased_strokes_json TEXT")
    if db_path:
        _schema_checked.remember(db_path)
    return True


def init_drafts_db(filepath: str) -> str:
    """Инициализирует базу данных drafts.db и создаёт необходимые таблицы и индексы."""
    db_path = get_drafts_db_path(filepath)
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        if _ensure_drafts_schema(conn, db_path):
            conn.commit()
    except Exception:
        _forget_schema(db_path)
        raise
    finally:
        conn.close()
    return db_path


def save_test_drafts(
    filepath: str,
    test_id: Optional[int],
    student_id: int,
    student_name: str,
    klass: str,
    variant_num: str,
    test_date: str,
    drafts_by_task: Dict[int, Dict[str, Any]],
) -> int:
    """
    Сохраняет черновики для завершённого теста.
    Сохраняются ТОЛЬКО те задания, где есть непустые штрихи (strokes).
    Возвращает количество сохранённых черновиков.
    """
    if not drafts_by_task:
        return 0

    valid_tasks = {
        task_idx: data
        for task_idx, data in drafts_by_task.items()
        if data.get("strokes") or data.get("erased_strokes")
    }

    if not valid_tasks:
        return 0

    db_path = get_drafts_db_path(filepath)
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        _ensure_drafts_schema(conn, db_path)
        cur = conn.cursor()

        # Один executemany вместо INSERT на каждое задание: черновики
        # сдаются пачкой (до 10+ заданий), а на сетевой папке каждый
        # отдельный вызов — лишний поход в базу.
        rows = []
        for task_idx, tdata in valid_tasks.items():
            strokes_json = json.dumps(tdata.get("strokes") or [], ensure_ascii=False)
            erased_json = json.dumps(
                tdata.get("erased_strokes") or [], ensure_ascii=False
            )
            was_erased = int(
                tdata.get("was_erased_by_student", 0)
                or tdata.get("was_erased", 0)
                or 0
            )
            rows.append(
                (
                    test_id,
                    int(student_id or 0),
                    student_name or "",
                    klass or "",
                    str(variant_num or ""),
                    test_date or "",
                    int(task_idx),
                    tdata.get("image_path", ""),
                    str(tdata.get("student_answer", "")),
                    int(tdata.get("is_solved", 0)),
                    int(tdata.get("canvas_width", 0)),
                    int(tdata.get("canvas_height", 0)),
                    strokes_json,
                    erased_json,
                    was_erased,
                )
            )

        cur.executemany(
            """
            INSERT INTO test_drafts (
                test_id, student_id, student_name, klass, variant_num,
                test_date, task_idx, image_path, student_answer, is_solved,
                canvas_width, canvas_height, strokes_json, erased_strokes_json,
                was_erased
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        saved_count = len(rows)

        conn.commit()
    except Exception:
        _forget_schema(db_path)
        raise
    finally:
        conn.close()
    return saved_count


def delete_drafts_for_test(filepath: str, test_id: int | str) -> int:
    """Удаляет все сохранённые черновики для указанного варианта/теста (по test_id или variant_num)."""
    db_path = get_drafts_db_path(filepath)
    if not os.path.exists(db_path):
        return 0

    try:
        conn = sqlite3.connect(db_path, timeout=15)
        cur = conn.cursor()
        test_id_int = None
        try:
            test_id_int = int(test_id)
        except (ValueError, TypeError):
            pass

        if test_id_int is not None:
            cur.execute(
                "DELETE FROM test_drafts WHERE test_id = ? OR variant_num = ?",
                (test_id_int, str(test_id)),
            )
        else:
            cur.execute("DELETE FROM test_drafts WHERE variant_num = ?", (str(test_id),))

        deleted = cur.rowcount
        conn.commit()
        conn.close()
        return deleted
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error deleting drafts for test {test_id}: {e}")
        return 0


def delete_drafts_for_tests(filepath: str, test_ids: Any) -> int:
    """Удаляет черновики для множества/списка вариантов."""
    if not test_ids:
        return 0

    db_path = get_drafts_db_path(filepath)
    if not os.path.exists(db_path):
        return 0

    try:
        conn = sqlite3.connect(db_path, timeout=15)
        cur = conn.cursor()
        test_ids_set = set(test_ids)
        int_ids = []
        str_ids = []
        for tid in test_ids_set:
            str_ids.append(str(tid))
            try:
                int_ids.append(int(tid))
            except (ValueError, TypeError):
                pass

        total_deleted = 0
        if int_ids:
            placeholders = ",".join("?" for _ in int_ids)
            cur.execute(
                f"DELETE FROM test_drafts WHERE test_id IN ({placeholders})",
                int_ids,
            )
            total_deleted += cur.rowcount

        if str_ids:
            placeholders = ",".join("?" for _ in str_ids)
            cur.execute(
                f"DELETE FROM test_drafts WHERE variant_num IN ({placeholders})",
                str_ids,
            )
            total_deleted += cur.rowcount

        conn.commit()
        conn.close()
        return total_deleted
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error deleting drafts for tests: {e}")
        return 0


def cleanup_orphan_drafts(filepath: str) -> int:
    """
    Удаляет из drafts.db черновики тех вариантов, которых нет в главной базе test_history (database.db).
    Гарантирует, что при удалении варианта из записей его черновики не остаются в базе черновиков.
    """
    drafts_path = get_drafts_db_path(filepath)
    if not os.path.exists(drafts_path):
        return 0

    main_db_path = os.path.join(filepath, "database.db")
    if not os.path.exists(main_db_path):
        return 0

    try:
        main_conn = sqlite3.connect(main_db_path, timeout=15)
        main_cur = main_conn.cursor()
        main_cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='test_history'"
        )
        if not main_cur.fetchone():
            main_conn.close()
            return 0

        main_cur.execute("SELECT id FROM test_history WHERE id IS NOT NULL")
        existing_ids = {int(row[0]) for row in main_cur.fetchall()}
        main_conn.close()

        drafts_conn = sqlite3.connect(drafts_path, timeout=15)
        drafts_cur = drafts_conn.cursor()
        drafts_cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='test_drafts'"
        )
        if not drafts_cur.fetchone():
            drafts_conn.close()
            return 0

        drafts_cur.execute("SELECT id, test_id, variant_num FROM test_drafts")
        draft_rows = drafts_cur.fetchall()

        orphan_row_ids = []
        for row_id, t_id, v_num in draft_rows:
            is_valid = False
            if t_id is not None:
                try:
                    if int(t_id) in existing_ids:
                        is_valid = True
                except (ValueError, TypeError):
                    pass

            if not is_valid and v_num:
                try:
                    if int(v_num) in existing_ids:
                        is_valid = True
                except (ValueError, TypeError):
                    pass

            if not is_valid:
                orphan_row_ids.append(row_id)

        deleted_count = 0
        if orphan_row_ids:
            for i in range(0, len(orphan_row_ids), 500):
                batch = orphan_row_ids[i : i + 500]
                placeholders = ",".join("?" for _ in batch)
                drafts_cur.execute(
                    f"DELETE FROM test_drafts WHERE id IN ({placeholders})",
                    batch,
                )
                deleted_count += drafts_cur.rowcount
            drafts_conn.commit()

        drafts_conn.close()
        return deleted_count
    except Exception as e:
        _forget_schema(drafts_path)
        print(f"[drafts_repo] Error in cleanup_orphan_drafts: {e}")
        return 0


def get_all_test_sessions_with_drafts(filepath: str) -> List[Dict[str, Any]]:
    """
    Возвращает список тестов (группировка по test_id / дате / ученику),
    в которых есть хотя бы один сохранённый черновик.
    Перед выборкой автоматически очищает черновики вариантов, удалённых из главной базы.
    """
    # Удаляем варианты, которых больше нет в test_history
    cleanup_orphan_drafts(filepath)

    db_path = get_drafts_db_path(filepath)
    if not os.path.exists(db_path):
        return []

    try:
        conn = sqlite3.connect(db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            """
            SELECT 
                test_id,
                student_id,
                student_name,
                klass,
                variant_num,
                test_date,
                COUNT(id) as drafts_count
            FROM test_drafts
            GROUP BY COALESCE(test_id, 0), student_id, test_date, variant_num
            ORDER BY test_date DESC, id DESC
            """
        )
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error loading draft sessions: {e}")
        return []


def get_drafts_for_test(
    filepath: str,
    test_id: Optional[int] = None,
    student_id: Optional[int] = None,
    test_date: Optional[str] = None,
    variant_num: Optional[str] = None,
) -> Dict[int, Dict[str, Any]]:
    """
    Возвращает словарь {task_idx: draft_data} для указанного теста.
    """
    db_path = get_drafts_db_path(filepath)
    if not os.path.exists(db_path):
        return {}

    try:
        conn = sqlite3.connect(db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        rows = []
        if test_id:
            cur.execute(
                """
                SELECT * FROM test_drafts
                WHERE test_id = ? OR variant_num = ?
                ORDER BY task_idx ASC
                """,
                (test_id, str(variant_num or test_id)),
            )
            rows = cur.fetchall()

        if not rows and variant_num:
            if student_id and test_date:
                cur.execute(
                    """
                    SELECT * FROM test_drafts
                    WHERE student_id = ? AND test_date = ? AND variant_num = ?
                    ORDER BY task_idx ASC
                    """,
                    (student_id, test_date, str(variant_num)),
                )
                rows = cur.fetchall()
            if not rows:
                cur.execute(
                    """
                    SELECT * FROM test_drafts
                    WHERE variant_num = ?
                    ORDER BY task_idx ASC
                    """,
                    (str(variant_num),),
                )
                rows = cur.fetchall()

        result: Dict[int, Dict[str, Any]] = {}
        for row in rows:
            d = dict(row)
            try:
                d["strokes"] = json.loads(d["strokes_json"])
            except Exception:
                d["strokes"] = []
            try:
                d["erased_strokes"] = json.loads(
                    d.get("erased_strokes_json") or "[]"
                )
            except Exception:
                d["erased_strokes"] = []
            d["was_erased_by_student"] = int(d.get("was_erased", 0) or 0)
            result[d["task_idx"]] = d

        conn.close()
        return result
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error loading test drafts: {e}")
        return {}
