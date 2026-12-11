"""Хранилище черновиков учеников в отдельной базе данных drafts.db.

Изолирует хранение рисунков и рукописных решений от основной database.db,
чтобы не увеличивать размер и не замедлять запросы статистики.

``strokes_json``/``erased_strokes_json`` пишутся сжатыми zlib (BLOB) и с
координатами, округлёнными до 0.1; старые записи лежат обычным JSON (TEXT) с
полной точностью и читаются без изменений — формат различается по типу
значения, а не по дате. Переписать старые записи в текущий вид —
:func:`compress_stored_drafts` (``tools/compress_drafts.py``). Устаревшие
черновики убираются вручную - :func:`purge_old_drafts`, место на диске
возвращает :func:`compact_drafts_db`.
"""

from __future__ import annotations

import json
import os
import sqlite3
import zlib
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.core import schema_probe


def get_drafts_db_path(filepath: str) -> str:
    """Возвращает путь к файлу drafts.db в рабочей папке."""
    return os.path.join(filepath, "drafts.db")


#: Уровень zlib для штрихов. 9-й на реальных данных выигрывает 0.3 % при
#: +58 % ко времени (3.7 с против 5.9 с на 482 записях), а сжатие идёт на
#: каждой сдаче теста — поэтому 6-й.
_ZLIB_LEVEL = 6

#: Сколько дней черновики хранятся по умолчанию. Учебный год — 180 дней:
#: кнопка очистки в админке подставляет это число, дальше решает учитель.
DEFAULT_PURGE_DAYS = 180


#: Знаков после запятой у координат штрихов. Полная точность float (16–17
#: знаков) раздувала черновик до ~150 КБ: на диск пишется 16 байт на число
#: вместо 5, а холст всё равно масштабируется под экран, где шаг — пиксель.
_STROKE_DIGITS = 1


def _round_coords(value: Any) -> Any:
    """Округляет числа в штрихах, сохраняя структуру списков."""
    if isinstance(value, list):
        return [_round_coords(item) for item in value]
    if isinstance(value, float):
        return round(value, _STROKE_DIGITS)
    return value


def _strokes_text(strokes: Any) -> str:
    """JSON штрихов в компактном виде: координаты округлены, без пробелов."""
    return json.dumps(
        _round_coords(strokes or []),
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _pack_strokes(text: str) -> bytes:
    """Сжимает JSON штрихов. В базе лежит BLOB, старые записи — обычный TEXT."""
    # BLOB, а не base64-строка: sqlite3 отдаёт bytes без преобразований, поток
    # короче base64-обёртки на треть, а признак формата — сам тип значения.
    return zlib.compress(text.encode("utf-8"), _ZLIB_LEVEL)


def _unpack_strokes(value: Any) -> str:
    """Возвращает исходный JSON штрихов из записи любого формата.

    ``bytes`` — сжатые новые записи, ``str``/``None`` — старый несжатый JSON.
    Битое значение отдаём пустой строкой: ``json.loads`` на ней даст ``[]``.
    """
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            return zlib.decompress(bytes(value)).decode("utf-8")
        except (zlib.error, UnicodeDecodeError):
            return ""
    return value if isinstance(value, str) else ""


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
    cur.execute("CREATE INDEX IF NOT EXISTS idx_drafts_variant ON test_drafts(variant_num)")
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


def _connect_drafts(
    db_path: str, timeout: float = 15.0, *, immediate: bool = True
) -> sqlite3.Connection:
    """Открывает drafts.db с безопасными PRAGMA (mmap=0, synchronous=FULL на SMB)."""
    from app.core.db_pragma import apply_open_pragmas

    conn = sqlite3.connect(
        db_path,
        timeout=timeout,
        isolation_level="IMMEDIATE" if immediate else None,
    )
    try:
        conn.execute("PRAGMA busy_timeout = 100")
        apply_open_pragmas(conn, db_path)
    finally:
        try:
            conn.execute(f"PRAGMA busy_timeout = {int(max(0.0, timeout) * 1000)}")
        except sqlite3.Error:
            pass
    return conn


def init_drafts_db(filepath: str) -> str:
    """Инициализирует базу данных drafts.db и создаёт необходимые таблицы и индексы."""
    db_path = get_drafts_db_path(filepath)
    conn = _connect_drafts(db_path, timeout=15)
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
    conn = _connect_drafts(db_path, timeout=15)
    try:
        _ensure_drafts_schema(conn, db_path)
        cur = conn.cursor()

        # Один executemany вместо INSERT на каждое задание: черновики
        # сдаются пачкой (до 10+ заданий), а на сетевой папке каждый
        # отдельный вызов — лишний поход в базу.
        rows = []
        for task_idx, tdata in valid_tasks.items():
            strokes_json = _pack_strokes(_strokes_text(tdata.get("strokes")))
            erased_json = _pack_strokes(_strokes_text(tdata.get("erased_strokes")))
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

    conn = None
    try:
        conn = _connect_drafts(db_path, timeout=15)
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
        return deleted
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error deleting drafts for test {test_id}: {e}")
        return 0
    finally:
        # close() откатывает незавершённую транзакцию: без него ошибка
        # оставила бы drafts.db заблокированной до конца работы программы.
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def delete_drafts_for_tests(filepath: str, test_ids: Any) -> int:
    """Удаляет черновики для множества/списка вариантов."""
    if not test_ids:
        return 0

    db_path = get_drafts_db_path(filepath)
    if not os.path.exists(db_path):
        return 0

    conn = None
    try:
        conn = _connect_drafts(db_path, timeout=15)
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
        return total_deleted
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error deleting drafts for tests: {e}")
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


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

    main_conn = None
    drafts_conn = None
    try:
        from app.core.db_pool import read_connection

        with read_connection(main_db_path, timeout=15) as main_conn:
            main_cur = main_conn.cursor()
            main_cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='test_history'"
            )
            if not main_cur.fetchone():
                return 0

            main_cur.execute("SELECT id FROM test_history WHERE id IS NOT NULL")
            existing_ids = {int(row[0]) for row in main_cur.fetchall()}

        drafts_conn = _connect_drafts(drafts_path, timeout=15)
        drafts_cur = drafts_conn.cursor()
        drafts_cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='test_drafts'"
        )
        if not drafts_cur.fetchone():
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

        return deleted_count
    except Exception as e:
        _forget_schema(drafts_path)
        print(f"[drafts_repo] Error in cleanup_orphan_drafts: {e}")
        return 0
    finally:
        # Оба соединения закрываются при любом исходе: на ошибке close()
        # откатывает транзакцию и снимает блокировку.
        for conn in (main_conn, drafts_conn):
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def drafts_db_size(base_path: str) -> int:
    """Размер файла drafts.db в байтах (0, если файла нет)."""
    try:
        return os.path.getsize(get_drafts_db_path(base_path))
    except OSError:
        return 0


def _pending_session_pairs(base_path: str) -> Optional[set[tuple[str, str]]]:
    """Пары ``(вариант, дата)`` незакрытых сессий учеников.

    ``None`` означает «прочитать не удалось»: вызывающий обязан ничего не
    удалять, иначе черновики незавершённого теста пропадут.
    """
    try:
        from app.core import pending_sessions

        pairs = set()
        for session in pending_sessions.load_all(base_path).values():
            if not isinstance(session, dict):
                continue
            variant = str(session.get("variant") or "")
            date = str(session.get("date") or "")[:10]
            if variant or date:
                pairs.add((variant, date))
        return pairs
    except Exception as e:  # noqa: BLE001 — сохранность важнее причины сбоя
        print(f"[drafts_repo] Error reading pending sessions: {e}")
        return None


def purge_old_drafts(base_path: str, older_than_days: int) -> int:
    """Удаляет черновики старше N дней. Возвращает число удалённых записей.

    Возраст считается по ``test_date`` — той же дате, что показывает админка.
    Записи без даты не трогаем: возраст неизвестен. Черновики вариантов, по
    которым у ученика ещё висит незакрытая сессия (совпали вариант и дата),
    остаются: их рисунки понадобятся, когда тест продолжат.
    """
    try:
        days = int(older_than_days)
    except (TypeError, ValueError):
        return 0
    if days < 0:
        return 0

    db_path = get_drafts_db_path(base_path)
    if not os.path.exists(db_path):
        return 0

    protected = _pending_session_pairs(base_path)
    if protected is None:
        return 0

    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        conn = _connect_drafts(db_path, timeout=15)
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, variant_num, test_date FROM test_drafts")
            row_ids = []
            for row_id, variant, date in cur.fetchall():
                date = str(date or "")[:10]
                if not date or date >= cutoff:
                    continue
                if (str(variant or ""), date) in protected:
                    continue
                row_ids.append(row_id)

            deleted = 0
            for i in range(0, len(row_ids), 500):
                batch = row_ids[i : i + 500]
                placeholders = ",".join("?" for _ in batch)
                cur.execute(
                    f"DELETE FROM test_drafts WHERE id IN ({placeholders})", batch
                )
                deleted += cur.rowcount
            conn.commit()
            return deleted
        finally:
            conn.close()
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error purging old drafts: {e}")
        return 0


def clear_all_drafts(base_path: str) -> int:
    """Удаляет все черновики. Возвращает число удалённых записей.

    Нужна при импорте базы: рисунки и рукописные решения относятся к записям
    прежней школы и после очистки ``test_history`` всё равно стали бы
    сиротами. Файл пересобирается ``VACUUM``, поэтому ``drafts.db`` после
    очистки снова занимает килобайты. Ошибки не пробрасываются: импорт не
    должен срываться из-за занятого файла.
    """
    db_path = get_drafts_db_path(base_path)
    if not os.path.exists(db_path):
        return 0
    removed = 0
    try:
        conn = _connect_drafts(db_path, timeout=30)
        try:
            if _ensure_drafts_schema(conn, db_path):
                conn.commit()
            removed = int(
                conn.execute("SELECT COUNT(*) FROM test_drafts").fetchone()[0]
            )
            if removed:
                conn.execute("DELETE FROM test_drafts")
                try:
                    # Нумерация новых черновиков снова начнётся с 1.
                    conn.execute(
                        "DELETE FROM sqlite_sequence WHERE name = 'test_drafts'"
                    )
                except sqlite3.Error:
                    pass
                conn.commit()
        finally:
            conn.close()
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error clearing drafts: {e}")
        return 0
    if removed:
        _forget_schema(db_path)
        compact_drafts_db(base_path)
    return removed


def compact_drafts_db(base_path: str) -> tuple[int, int]:
    """Пересобирает файл drafts.db (``VACUUM``). Возвращает ``(до, после)``.

    Обычный ``VACUUM``, а не ``incremental_vacuum``: ``auto_vacuum`` в базе
    выключен, а включать его — это смена заголовка файла на сетевой папке ради
    выигрыша, которого при ~одной записи на сдачу теста нет. ``VACUUM`` требует
    свободного места не меньше файла; на школьной папке оно есть, и запускается
    это вручную (кнопка/CLI), а не на каждой сдаче.
    """
    db_path = get_drafts_db_path(base_path)
    if not os.path.exists(db_path):
        return (0, 0)
    before = os.path.getsize(db_path)
    try:
        conn = _connect_drafts(db_path, timeout=60, immediate=False)
        try:
            conn.execute("VACUUM")
        finally:
            conn.close()
    except Exception as e:
        _forget_schema(db_path)
        print(f"[drafts_repo] Error compacting drafts db: {e}")
        return (before, before)
    return (before, os.path.getsize(db_path))


def _repack_strokes(value: Any) -> Any:
    """Приводит значение любой записи к текущему формату (округление + zlib).

    Если разобрать не удалось (битые данные, неожиданный тип) — возвращает
    значение как есть, чтобы перепаковка никогда не теряла черновик.
    """
    text = _unpack_strokes(value)
    if not text:
        return value
    try:
        data = json.loads(text)
    except ValueError:
        return value
    return _pack_strokes(_strokes_text(data))


def compress_stored_drafts(db_path: str) -> tuple[int, int]:
    """Переписывает уже сохранённые записи в компактный формат.

    Возвращает ``(просмотрено, переписано)``. Нужно один раз при переходе на
    сжатый с округлением формат: чтение записи любого вида понимает и так, но
    место старые занимают как раньше. Повторный запуск безопасен: записи,
    которые уже в текущем виде, не трогаются (сравниваются байты).
    """
    if not os.path.exists(db_path):
        return (0, 0)
    conn = _connect_drafts(db_path, timeout=60)
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, strokes_json, erased_strokes_json FROM test_drafts")
        rows = cur.fetchall()
        updates = []
        for row_id, strokes, erased in rows:
            new_strokes = _repack_strokes(strokes)
            new_erased = _repack_strokes(erased)
            if new_strokes != strokes or new_erased != erased:
                updates.append((new_strokes, new_erased, row_id))
        if updates:
            cur.executemany(
                "UPDATE test_drafts SET strokes_json = ?, erased_strokes_json = ? "
                "WHERE id = ?",
                updates,
            )
            conn.commit()
        return (len(rows), len(updates))
    finally:
        conn.close()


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
        conn = _connect_drafts(db_path, timeout=15)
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
        conn = _connect_drafts(db_path, timeout=15)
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
            # d["strokes_json"] наружу отдаём как раньше — исходным JSON-текстом
            # (не BLOB): на нём держатся проверки длины и отладка.
            d["strokes_json"] = _unpack_strokes(d.get("strokes_json"))
            try:
                d["strokes"] = json.loads(d["strokes_json"])
            except Exception:
                d["strokes"] = []
            d["erased_strokes_json"] = _unpack_strokes(
                d.get("erased_strokes_json")
            ) or "[]"
            try:
                d["erased_strokes"] = json.loads(d["erased_strokes_json"])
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
