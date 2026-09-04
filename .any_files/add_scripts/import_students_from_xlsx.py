"""Импорт учеников из xlsx-таблицы в таблицу students базы данных.

Читает new_students.xlsx из корня проекта, пропускает класс 8шм,
проверяет дубликаты по ФИО и добавляет новых учеников в fle/database.db.

Использование::

    python .any_files/add_scripts/import_students_from_xlsx.py
    python .any_files/add_scripts/import_students_from_xlsx.py --dry-run
    python .any_files/add_scripts/import_students_from_xlsx.py --xlsx PATH
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

try:
    import openpyxl
except ImportError:
    sys.exit(
        "Модуль openpyxl не установлен. Установите:\n"
        "  pip install openpyxl"
    )


REPO_ROOT = Path(__file__).resolve().parents[2]
SET_TXT = REPO_ROOT / "set.txt"

SCHOOL = "ГБОУ СОШ с. Ягодное"
ACADEMIC_YEAR = "2026-2027"
SKIP_CLASSES = {"8шм"}


def resolve_db_path() -> Path:
    """Определяет путь к database.db через set.txt."""
    base = SET_TXT.read_text(encoding="utf-8").strip()
    return (REPO_ROOT / base / "database.db").resolve()


def read_xlsx(path: Path) -> list[dict]:
    """Читает xlsx и возвращает список учеников.

    Формат строки: класс, фамилия, имя, отчество (без заголовка).
    """
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    ws = wb.active

    students = []
    for row in ws.iter_rows(values_only=True):
        if not row or not row[0]:
            continue
        klass = str(row[0]).strip()
        lname = str(row[1]).strip() if len(row) > 1 and row[1] else ""
        fname = str(row[2]).strip() if len(row) > 2 and row[2] else ""
        och = str(row[3]).strip() if len(row) > 3 and row[3] else ""

        if not lname or not fname:
            continue
        students.append({
            "klass": klass,
            "lname": lname,
            "fname": fname,
            "och": och,
        })

    wb.close()
    return students


def get_existing_fios(db_path: Path) -> set[tuple[str, str, str]]:
    """Возвращает множество ФИО (lname, fname, och) из БД."""
    conn = sqlite3.connect(str(db_path))
    c = conn.cursor()
    c.execute("SELECT lname, fname, COALESCE(och, '') FROM students")
    fios = {(row[0], row[1], row[2]) for row in c.fetchall()}
    conn.close()
    return fios


def import_students(
    students: list[dict],
    db_path: Path,
    existing_fios: set[tuple[str, str, str]],
    dry_run: bool = False,
) -> dict:
    """Добавляет новых учеников в БД. Возвращает статистику."""
    stats = {"added": 0, "skipped_class": 0, "skipped_duplicate": 0}

    conn = sqlite3.connect(str(db_path))
    c = conn.cursor()

    for s in students:
        if s["klass"] in SKIP_CLASSES:
            stats["skipped_class"] += 1
            continue

        fio = (s["lname"], s["fname"], s["och"])
        if fio in existing_fios:
            stats["skipped_duplicate"] += 1
            continue

        if not dry_run:
            c.execute(
                "INSERT INTO students "
                "(klass, lname, fname, och, avg, level, skills, "
                "academic_year, school, plant_stage) "
                "VALUES (?, ?, ?, ?, 0.0, 0, '{}', ?, ?, 0)",
                (s["klass"], s["lname"], s["fname"], s["och"],
                 ACADEMIC_YEAR, SCHOOL),
            )
            existing_fios.add(fio)

        stats["added"] += 1

    if not dry_run:
        conn.commit()
    conn.close()

    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--xlsx",
        help="Путь к xlsx-файлу. По умолчанию new_students.xlsx в корне проекта.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Ничего не записывать, только показать план.",
    )
    args = parser.parse_args(argv)

    xlsx_path = Path(args.xlsx) if args.xlsx else REPO_ROOT / "new_students.xlsx"
    if not xlsx_path.exists():
        sys.exit(f"Файл не найден: {xlsx_path}")

    db_path = resolve_db_path()
    if not db_path.exists():
        sys.exit(f"База данных не найдена: {db_path}")

    print(f"XLSX:  {xlsx_path}")
    print(f"DB:    {db_path}")
    if args.dry_run:
        print("Режим: dry-run (запись отключена)")

    # Читаем xlsx
    students = read_xlsx(xlsx_path)
    print(f"\nВсего строк в xlsx: {len(students)}")

    # Загружаем существующие ФИО
    existing_fios = get_existing_fios(db_path)
    print(f"Учеников в БД:     {len(existing_fios)}")

    # Импорт
    stats = import_students(students, db_path, existing_fios, dry_run=args.dry_run)

    # Итог
    print(f"\n=== Результат ===")
    print(f"Добавлено:            {stats['added']}")
    print(f"Пропущено (класс):    {stats['skipped_class']} ({', '.join(SKIP_CLASSES)})")
    print(f"Пропущено (дубликат): {stats['skipped_duplicate']}")

    if not args.dry_run:
        conn = sqlite3.connect(str(db_path))
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM students")
        total = c.fetchone()[0]
        c.execute("SELECT DISTINCT klass FROM students ORDER BY klass")
        classes = [r[0] for r in c.fetchall()]
        conn.close()
        print(f"\nВсего учеников в БД: {total}")
        print(f"Классы: {', '.join(classes)}")
    print("\nГотово!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
