"""CLI-скрипт ручной миграции ``fle/variant/statistic.txt`` → ``fle/database.db`` (таблица ``test_history``).

Зачем нужен отдельный скрипт:
    Авто-миграция при старте приложения работает идемпотентно (новые записи
    вливаются, дубликаты по ``id`` пропускаются), но иногда хочется выполнить
    миграцию вручную: на чистой базе, на копии, с подробным выводом, или
    когда приложение запускать не хочется.

Использование:
    python add_scripts/migrate_statistic_to_db.py
        # ищет fle/variant/statistic.txt и fle/database.db в корне проекта

    python add_scripts/migrate_statistic_to_db.py --txt путь/к/statistic.txt --db путь/к/database.db
        # явно указать пути

    python add_scripts/migrate_statistic_to_db.py --dry-run
        # только показать, сколько строк будет перенесено, без записи

    python add_scripts/migrate_statistic_to_db.py --reset
        # ОПАСНО: удалить все записи из test_history перед миграцией.
        # Используется только для повторной заливки на тестовой базе.

Скрипт ничего не удаляет из ``statistic.txt`` — файл остаётся как есть.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from typing import Iterable


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core import test_history_repo  # noqa: E402


DEFAULT_TXT = os.path.join(REPO_ROOT, "fle", "variant", "statistic.txt")
DEFAULT_DB = os.path.join(REPO_ROOT, "fle", "database.db")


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
        parsed = test_history_repo._parse_legacy_line(parts)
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


def _reset_test_history(db_path: str) -> None:
    """Полностью очищает таблицу test_history."""
    test_history_repo.ensure_schema(db_path)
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
        "--txt", default=DEFAULT_TXT,
        help=f"Путь к statistic.txt (по умолчанию {DEFAULT_TXT})",
    )
    parser.add_argument(
        "--db", default=DEFAULT_DB,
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

    test_history_repo.ensure_schema(args.db)
    inserted = test_history_repo.migrate_from_statistic_txt(args.db, args.txt)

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
