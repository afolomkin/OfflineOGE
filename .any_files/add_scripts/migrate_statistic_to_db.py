"""CLI-скрипт ручной миграции ``fle/variant/statistic.txt`` → ``fle/database.db`` (таблица ``test_history``).

Зачем нужен отдельный скрипт:
    Приложение принципиально не создаёт таблицу ``test_history`` само:
    схема и миграция данных из ``variant/statistic.txt`` выполняются
    только этим скриптом. Это позволяет удалить таблицу для
    диагностики/перезаливки и быть уверенным, что приложение её обратно
    не воссоздаст.

Скрипт намеренно ничего не импортирует из пакета ``app/`` — это
самостоятельный инструмент в ``.any_files/add_scripts/``.

Использование:
    python .any_files/add_scripts/migrate_statistic_to_db.py
        # ищет fle/variant/statistic.txt и fle/database.db в корне проекта

    python .any_files/add_scripts/migrate_statistic_to_db.py --txt путь/к/statistic.txt --db путь/к/database.db
        # явно указать пути

    python .any_files/add_scripts/migrate_statistic_to_db.py --dry-run
        # только показать, сколько строк будет перенесено, без записи

    python .any_files/add_scripts/migrate_statistic_to_db.py --reset
        # ОПАСНО: удалить все записи из test_history перед миграцией.
        # Используется только для повторной заливки на тестовой базе.

Скрипт ничего не удаляет из ``statistic.txt`` — файл остаётся как есть.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Iterable


REPO_ROOT = Path(__file__).resolve().parent.parent.parent / open(Path(__file__).resolve().parent.parent.parent / "set.txt").read().strip()
DEFAULT_TXT = REPO_ROOT / "variant/statistic.txt"
DEFAULT_DB = REPO_ROOT / "database.db"


TEST_HISTORY_CREATE_SQL = """
CREATE TABLE test_history (
    id            INTEGER PRIMARY KEY,
    student_id    INTEGER NOT NULL,
    test_date     TEXT NOT NULL,
    duration      TEXT,
    total_score   INTEGER DEFAULT 0,
    grade         INTEGER DEFAULT 0,
    theory_total  INTEGER DEFAULT 0,
    computer_name TEXT,
    tasks         TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (student_id) REFERENCES students(id)
)
"""

REQUIRED_COLUMNS = {
    "id",
    "student_id",
    "test_date",
    "duration",
    "total_score",
    "grade",
    "theory_total",
    "computer_name",
    "tasks",
}


def _table_exists(conn: sqlite3.Connection) -> bool:
    """Есть ли таблица test_history в БД."""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='test_history'"
    ).fetchone()
    return row is not None


def _create_table(conn: sqlite3.Connection) -> None:
    """Создаёт таблицу test_history и индексы."""
    conn.execute(TEST_HISTORY_CREATE_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_test_history_student "
        "ON test_history(student_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_test_history_date "
        "ON test_history(test_date)"
    )


def ensure_schema(db_path: str) -> None:
    """Создаёт ``test_history`` или пересоздаёт устаревшую версию таблицы.

    Старая схема имела поля ``class/lname/fname/och/variant_number/skills``
    и ``id INTEGER PRIMARY KEY AUTOINCREMENT`` — эти данные были
    экспериментальными и в новой схеме не нужны. Если такая таблица
    обнаружена, она пересоздаётся.
    """
    conn = sqlite3.connect(db_path)
    try:
        if not _table_exists(conn):
            _create_table(conn)
            conn.commit()
            return

        cols = {row[1] for row in conn.execute("PRAGMA table_info(test_history)")}
        if not REQUIRED_COLUMNS.issubset(cols):
            conn.execute("DROP TABLE test_history")
            _create_table(conn)
            conn.commit()
    finally:
        conn.close()


def _parse_legacy_line(parts: list) -> dict | None:
    """Парсит строку из старого ``statistic.txt`` (split по ``|``).

    Возвращает словарь с полями записи или ``None``, если строка не
    разбирается.
    """
    if len(parts) < 49:
        return None
    if parts[0].startswith("#"):
        return None
    try:
        variant_id = int(parts[0].strip())
    except (TypeError, ValueError):
        return None

    duration = parts[1].strip()
    test_date = parts[2].strip()
    klass = parts[3].strip()
    lname = parts[4].strip()
    fname = parts[5].strip()
    och = parts[6].strip()

    tasks: dict[str, dict] = {}
    for i in range(10):
        image = parts[7 + i].strip() if 7 + i < len(parts) else ""
        answer = parts[17 + i].strip() if 17 + i < len(parts) else ""
        try:
            is_solved = int(parts[27 + i].strip()) if 27 + i < len(parts) else 0
        except (TypeError, ValueError):
            is_solved = 0
        time_field = parts[38 + i].strip() if 38 + i < len(parts) else ""
        if "-" in time_field:
            time_value = time_field.split("-", 1)[1]
        else:
            time_value = time_field
        tasks[str(i + 1)] = {
            "image": image,
            "answer": answer,
            "is_solved": 1 if is_solved == 1 else 0,
            "time": time_value,
            "theory_used": 0,
        }

    try:
        total_score = int(parts[37].strip())
    except (TypeError, ValueError, IndexError):
        total_score = 0
    try:
        grade = int(parts[48].strip())
    except (TypeError, ValueError, IndexError):
        grade = 0
    computer_name = parts[49].strip() if len(parts) > 49 else ""
    try:
        theory_total = int(parts[50].strip())
    except (TypeError, ValueError, IndexError):
        theory_total = 0

    if len(parts) > 51:
        theory_field = parts[51].strip()
        if theory_field:
            for token in theory_field.replace(";", ",").replace(" ", ",").split(","):
                token = token.strip()
                if token.isdigit():
                    n = int(token)
                    if 1 <= n <= 10 and str(n) in tasks:
                        slot = tasks[str(n)]
                        try:
                            prev = int(slot.get("theory_used", 0) or 0)
                        except (TypeError, ValueError):
                            prev = 0
                        slot["theory_used"] = prev + 1

    return {
        "id": variant_id,
        "klass": klass,
        "lname": lname,
        "fname": fname,
        "och": och,
        "test_date": test_date,
        "duration": duration,
        "total_score": total_score,
        "grade": grade,
        "theory_total": theory_total,
        "computer_name": computer_name,
        "tasks": tasks,
    }


def _resolve_student_id(
    conn: sqlite3.Connection, klass: str, lname: str, fname: str, och: str
) -> int:
    """Возвращает id ученика по ФИО + классу или 0, если не найден."""
    row = conn.execute(
        "SELECT id FROM students "
        "WHERE COALESCE(klass,'')=? AND lname=? AND fname=? AND COALESCE(och,'')=?",
        (klass or "", lname or "", fname or "", och or ""),
    ).fetchone()
    return int(row[0]) if row else 0


def _read_lines(txt_path: str) -> list[str]:
    """Читает statistic.txt, перебирая возможные кодировки."""
    encodings = ("cp1251", "utf-8", "latin-1")
    for enc in encodings:
        try:
            with open(txt_path, "r", encoding=enc) as fh:
                return fh.readlines()
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError(
        "any", b"", 0, 1,
        f"Не удалось прочитать {txt_path} ни одной из кодировок {encodings}",
    )


def _count_valid_lines(lines: Iterable[str]) -> tuple[int, int, int]:
    """Возвращает (valid, dup_in_file, skipped) — статистика по сырому файлу."""
    seen_ids: set[int] = set()
    valid = 0
    dup_in_file = 0
    skipped = 0
    for raw in lines:
        line = raw.strip()
        if not line:
            skipped += 1
            continue
        parts = line.split("|")
        parsed = _parse_legacy_line(parts)
        if parsed is None:
            skipped += 1
            continue
        vid = parsed["id"]
        if vid in seen_ids:
            dup_in_file += 1
            continue
        seen_ids.add(vid)
        valid += 1
    return valid, dup_in_file, skipped


def migrate_from_statistic_txt(db_path: str, txt_path: str) -> int:
    """Переносит данные из ``statistic.txt`` в таблицу ``test_history``.

    Идемпотентно: записи с уже существующим ``id`` пропускаются. Если
    ученик из строки не найден в ``students``, запись вставляется с
    ``student_id = 0`` (чтобы не терять данные старых выпусков).

    Возвращает количество перенесённых строк.
    """
    if not os.path.exists(txt_path):
        return 0
    ensure_schema(db_path)

    raw_lines = _read_lines(txt_path)
    if not raw_lines:
        return 0

    conn = sqlite3.connect(db_path)
    inserted = 0
    try:
        existing_ids = {
            int(row[0])
            for row in conn.execute("SELECT id FROM test_history").fetchall()
        }

        for raw in raw_lines:
            line = raw.strip()
            if not line:
                continue
            parsed = _parse_legacy_line(line.split("|"))
            if parsed is None or parsed["id"] in existing_ids:
                continue
            student_id = _resolve_student_id(
                conn, parsed["klass"], parsed["lname"],
                parsed["fname"], parsed["och"],
            )
            try:
                conn.execute(
                    "INSERT INTO test_history (id, student_id, test_date, "
                    "duration, total_score, grade, theory_total, "
                    "computer_name, tasks) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        parsed["id"],
                        student_id,
                        parsed["test_date"],
                        parsed["duration"],
                        parsed["total_score"],
                        parsed["grade"],
                        parsed["theory_total"],
                        parsed["computer_name"],
                        json.dumps(parsed["tasks"], ensure_ascii=False),
                    ),
                )
                existing_ids.add(parsed["id"])
                inserted += 1
            except sqlite3.IntegrityError:
                continue
        conn.commit()
    finally:
        conn.close()
    return inserted


def _reset_test_history(db_path: str) -> None:
    """Полностью очищает таблицу test_history."""
    ensure_schema(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DELETE FROM test_history")
        conn.commit()
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    """Точка входа."""
    parser = argparse.ArgumentParser(
        description="Миграция variant/statistic.txt в test_history (database.db).",
    )
    parser.add_argument(
        "--txt", default=str(DEFAULT_TXT),
        help=f"Путь к statistic.txt (по умолчанию {DEFAULT_TXT})",
    )
    parser.add_argument(
        "--db", default=str(DEFAULT_DB),
        help=f"Путь к database.db (по умолчанию {DEFAULT_DB})",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Только показать, что будет сделано, без записи в БД.",
    )
    parser.add_argument(
        "--reset", action="store_true",
        help="ОПАСНО: очистить test_history перед миграцией.",
    )
    args = parser.parse_args(argv)

    if not os.path.exists(args.txt):
        print(f"[ERROR] Файл не найден: {args.txt}", file=sys.stderr)
        return 1

    print(f"Источник:    {args.txt}")
    print(f"База данных: {args.db}")

    lines = _read_lines(args.txt)
    valid, dup_in_file, skipped = _count_valid_lines(lines)
    print(
        f"В файле {len(lines)} строк: "
        f"валидных {valid}, дубли по id {dup_in_file}, пропущенных {skipped}.",
    )

    if args.dry_run:
        print("[dry-run] Запись в БД не выполняется.")
        return 0

    if args.reset:
        confirm = input(
            f"Очистить таблицу test_history в {args.db}? [yes/NO]: ",
        ).strip().lower()
        if confirm != "yes":
            print("Отмена.")
            return 1
        _reset_test_history(args.db)
        print("Таблица test_history очищена.")

    if args.reset:
        confirm = input(
            f"Очистить таблицу test_history в {args.db}? [yes/NO]: ",
        ).strip().lower()
        if confirm != "yes":
            print("Отмена.")
            return 1
        _reset_test_history(args.db)
        print("Таблица test_history очищена.")
    else:
        print("(используйте --reset для очистки и полного пересоздания)")

    ensure_schema(args.db)
    inserted = migrate_from_statistic_txt(args.db, args.txt)

    conn = sqlite3.connect(args.db)
    try:
        total = conn.execute("SELECT COUNT(*) FROM test_history").fetchone()[0]
    finally:
        conn.close()

    print(f"Перенесено новых записей: {inserted}.")
    print(f"Всего строк в test_history: {total}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
