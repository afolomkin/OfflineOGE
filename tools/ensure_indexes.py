"""Создать недостающие индексы в указанной ``database.db``.

Нужен, когда база уже работает, а ``ensure_full_schema`` по каким-то причинам
не запускалась (например, базу принесли с другого компьютера), и когда надо
проверить индексы без запуска программы:

    python tools/ensure_indexes.py fle/database.db
    python tools/ensure_indexes.py "Y:\\vs\\output\\start\\_internal\\fle\\database.db"

Скрипт ничего не удаляет: только ``CREATE INDEX IF NOT EXISTS`` из
``app.core.schema``. В конце печатает ``PRAGMA quick_check`` и размер файла
до/после.

Код возврата: 0 — индексы на месте, 1 — не удалось создать, 2 — ошибка запуска.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core.schema import ensure_indexes  # noqa: E402

#: Сколько ждать освобождения базы: её может держать запущенная программа.
DEFAULT_TIMEOUT = 15.0


def _size(path: str) -> int:
    total = os.path.getsize(path)
    for suffix in ("-wal", "-journal"):
        side = path + suffix
        if os.path.exists(side):
            total += os.path.getsize(side)
    return total


def _human(size: int) -> str:
    value = float(size)
    for unit in ("Б", "КиБ", "МиБ"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} ГиБ"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Создать недостающие индексы в database.db"
    )
    parser.add_argument("db_path", help="путь к файлу database.db")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"сколько секунд ждать блокировку (по умолчанию {DEFAULT_TIMEOUT:g})",
    )
    args = parser.parse_args(argv)

    db_path = os.path.abspath(args.db_path)
    if not os.path.isfile(db_path):
        print(f"Файл не найден: {db_path}", file=sys.stderr)
        return 2

    size_before = _size(db_path)
    print(f"База: {db_path}")
    print(f"Размер до: {size_before} Б ({_human(size_before)})")

    started = time.perf_counter()
    try:
        conn = sqlite3.connect(db_path, timeout=args.timeout)
    except sqlite3.Error as exc:
        print(f"Не удалось открыть базу: {exc}", file=sys.stderr)
        return 2
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        try:
            created, present = ensure_indexes(conn)
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            print(f"Ошибка создания индексов: {exc}", file=sys.stderr)
            return 1
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        size_after = _size(db_path)

        print(f"Версия схемы (user_version): {version}")
        print(f"Создано индексов: {len(created)}")
        for name in created:
            print(f"  + {name}")
        if not created:
            print("  (все индексы уже были)")
        print(f"Уже было: {len(present)}")
        for name in present:
            print(f"  = {name}")
        print(f"Время работы: {elapsed_ms:.1f} мс")
        print(f"Размер после: {size_after} Б ({_human(size_after)}), "
              f"прирост {size_after - size_before} Б")

        print("PRAGMA quick_check:", end=" ")
        try:
            check = conn.execute("PRAGMA quick_check").fetchone()[0]
        except sqlite3.Error as exc:
            print(f"не выполнен ({exc})")
            return 1
        print(check)
        return 0 if str(check) == "ok" else 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())