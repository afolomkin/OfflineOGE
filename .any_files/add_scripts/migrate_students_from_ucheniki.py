"""Миграция учеников из ucheniki.txt в таблицу students.

Обновляет klass, avg, level на основе данных из ucheniki.txt,
сохраняя существующие skills из БД.

Использование:
    python .any_files/add_scripts/migrate_students_from_ucheniki.py
"""
import os
import sqlite3
import json
from pathlib import Path


def read_ucheniki_file(file_path):
    """Читает ucheniki.txt с автоопределением кодировки."""
    encodings = ("cp1251", "utf-8", "utf-8-sig")
    for enc in encodings:
        try:
            with open(file_path, "r", encoding=enc) as f:
                lines = f.readlines()
            # Проверяем, что есть данные
            if lines and len(lines[0].split("\t")) >= 2:
                print(f"Успешно прочитано с кодировкой: {enc}")
                return lines
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise UnicodeDecodeError(f"Не удалось прочитать {file_path}")


def parse_ucheniki_line(line):
    """Парсит строку ucheniki.txt.
    
    Формат: класс\tфамилия\tимя\tотчество\tсредний_бал\tуровень\tid
    """
    parts = line.strip().split("\t")
    if len(parts) < 7:
        return None
    
    klass = parts[0].strip()  # класс (например "9А" или "9?")
    lname = parts[1].strip()
    fname = parts[2].strip()
    och = parts[3].strip()
    
    try:
        avg = float(parts[4])
    except (ValueError, IndexError):
        avg = 0.0
    
    try:
        level = int(parts[5])
    except (ValueError, IndexError):
        level = 0
    
    try:
        uid = int(parts[6])
    except (ValueError, IndexError):
        uid = None
    
    return {
        "klass": klass,
        "lname": lname,
        "fname": fname,
        "och": och,
        "avg": avg,
        "level": level,
        "uid": uid,  # id из ucheniki.txt (для сопоставления)
    }


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SET_TXT = REPO_ROOT / "set.txt"

if __name__ == "__main__":
    base_path = SET_TXT.read_text(encoding="utf-8").strip()
    db_path = os.path.join(base_path, "database.db")
    ucheniki_path = os.path.join(base_path, "ucheniki.txt")
    
    print(f"DB: {db_path}")
    print(f"ucheniki.txt: {ucheniki_path}")
    print(f"DB exists: {os.path.exists(db_path)}")
    print(f"ucheniki exists: {os.path.exists(ucheniki_path)}")
    
    if not os.path.exists(ucheniki_path):
        print("ERROR: ucheniki.txt not found!")
        exit(1)
    
    # Читаем ucheniki
    lines = read_ucheniki_file(ucheniki_path)
    print(f"Прочитано строк из ucheniki.txt: {len(lines)}")
    
    ucheniki_students = []
    for line in lines:
        parsed = parse_ucheniki_line(line)
        if parsed:
            ucheniki_students.append(parsed)
    
    print(f"Распознано учеников: {len(ucheniki_students)}")
    
    # Показываем первые 5 для отладки
    print("\nПервые 5 из ucheniki:")
    for s in ucheniki_students[:5]:
        print(f"  klass='{s['klass']}' {s['lname']} {s['fname']} avg={s['avg']} level={s['level']}")
    
    # Читаем текущих учеников из БД
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    
    c.execute("SELECT id, lname, fname, och, klass, avg, level, skills FROM students")
    db_students = c.fetchall()
    print(f"\nУчеников в БД: {len(db_students)}")
    
    # Показываем первые 5 из БД
    print("\nПервые 5 из БД:")
    for row in db_students[:5]:
        print(f"  id={row[0]} klass='{row[4]}' {row[1]} {row[2]} avg={row[5]} level={row[6]}")
    
    # Сопоставляем по ФИО (lname + fname + och)
    # Создаём словарь для быстрого поиска
    ucheniki_by_fio = {}
    for s in ucheniki_students:
        key = f"{s['lname']}|{s['fname']}|{s['och']}"
        ucheniki_by_fio[key] = s
    
    # Обновляем БД
    updated = 0
    not_found = 0
    
    for row in db_students:
        db_id, lname, fname, och, _, _, _, _ = row
        key = f"{lname}|{fname}|{och}"
        
        if key in ucheniki_by_fio:
            u = ucheniki_by_fio[key]
            c.execute(
                "UPDATE students SET klass = ?, avg = ?, level = ? WHERE id = ?",
                (u["klass"], u["avg"], u["level"], db_id)
            )
            updated += 1
        else:
            not_found += 1
    
    conn.commit()
    
    # Результат
    print(f"\n=== Результат ===")
    print(f"Обновлено: {updated}")
    print(f"Не найдено в ucheniki: {not_found}")
    
    # Проверим результат
    c.execute("SELECT id, lname, fname, och, klass, avg, level FROM students LIMIT 5")
    print("\nПосле обновления (первые 5):")
    for row in c.fetchall():
        print(f"  id={row[0]} klass='{row[4]}' {row[1]} {row[2]} avg={row[5]} level={row[6]}")
    
    # Проверим уникальные классы
    c.execute("SELECT DISTINCT klass FROM students WHERE klass IS NOT NULL AND TRIM(klass) != '' ORDER BY klass")
    klasses = [r[0] for r in c.fetchall()]
    print(f"\nКлассы в БД: {klasses}")
    
    conn.close()
    print("\nГотово!")