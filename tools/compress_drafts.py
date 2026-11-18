"""Перепаковать сохранённые черновики в ``drafts.db`` в компактный формат.

Нужен один раз при переходе на формат «округление координат + zlib»: приложение
пишет новые черновики так, а старые записи остаются обычным JSON с полной
точностью и занимают прежнее место. Скрипт переписывает такие записи и, при
``--vacuum``, возвращает освободившееся место файлу. Повторный запуск
безопасен: записи, уже лежащие в текущем виде, не переписываются.

    python tools/compress_drafts.py fle/drafts.db
    python tools/compress_drafts.py fle/drafts.db --vacuum

Печатает размер файла и размер таблицы (число страниц и overflow-страниц, если
доступен ``dbstat``) до и после, число обработанных записей и ``PRAGMA
quick_check``. Код возврата: 0 — успех, 1 — проверка целостности не прошла,
2 — ошибка запуска.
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

from app.core.drafts_repo import compress_stored_drafts  # noqa: E402

#: Перед VACUUM может держаться запущенной программой: ждём освобождения.
DEFAULT_TIMEOUT = 60.0

#: Имя таблицы с черновиками. Совпадает со схемой ``drafts_repo``.
TABLE = "test_drafts"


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


def _table_stats(conn: sqlite3.Connection) -> tuple[int, int] | None:
    """``(страниц таблицы, overflow-страниц)`` или ``None`` без ``dbstat``."""
    try:
        row = conn.execute(
            "SELECT COUNT(*), "
            "SUM(CASE WHEN pagetype = 'overflow' THEN 1 ELSE 0 END) "
            "FROM dbstat WHERE name = ?",
            (TABLE,),
        ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return int(row[0] or 0), int(row[1] or 0)


def _print_stats(label: str, conn: sqlite3.Connection, path: str) -> None:
    print(f"{label}: файл {_size(path)} Б ({_human(_size(path))})")
    stats = _table_stats(conn)
    if stats is not None:
        print(f"  таблица {TABLE}: {stats[0]} страниц, overflow {stats[1]}")
    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    free = conn.execute("PRAGMA freelist_count").fetchone()[0]
    print(f"  страница {page_size} Б, свободных страниц {free}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сжать черновики в drafts.db")
    parser.add_argument("db_path", help="путь к файлу drafts.db")
    parser.add_argument(
        "--vacuum",
        action="store_true",
        help="после сжатия выполнить VACUUM (вернуть место файлу)",
    )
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
    started = time.perf_counter()
    try:
        conn = sqlite3.connect(db_path, timeout=args.timeout)
    except sqlite3.Error as exc:
        print(f"Не удалось открыть базу: {exc}", file=sys.stderr)
        return 2

    try:
        print(f"База: {db_path}")
        _print_stats("До", conn, db_path)

        try:
            seen, packed = compress_stored_drafts(db_path)
        except sqlite3.Error as exc:
            print(f"Ошибка сжатия: {exc}", file=sys.stderr)
            return 2
        compress_ms = (time.perf_counter() - started) * 1000.0
        print(f"Просмотрено записей: {seen}, переписано: {packed}")
        print(f"Время сжатия: {compress_ms:.1f} мс")

        if args.vacuum:
            vacuum_started = time.perf_counter()
            try:
                conn.execute("VACUUM")
            except sqlite3.Error as exc:
                print(f"Ошибка VACUUM: {exc}", file=sys.stderr)
                return 2
            print(f"VACUUM: {(time.perf_counter() - vacuum_started) * 1000.0:.1f} мс")

        _print_stats("После", conn, db_path)
        size_after = _size(db_path)
        print(
            f"Итог: {size_before} Б -> {size_after} Б "
            f"({_human(size_before)} -> {_human(size_after)})"
        )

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
