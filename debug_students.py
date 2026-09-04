import os, sys
sys.path.insert(0, os.getcwd())

open("set.txt")  # проверка что set.txt читается
_state_filepath = open("set.txt").read().strip()
print("filepath из set.txt:", repr(_state_filepath))

db = os.path.join(_state_filepath, "database.db")
print("путь к БД:", repr(db))
print("БД существует:", os.path.exists(db))

import sqlite3
conn = sqlite3.connect(db)
c = conn.cursor()

print("--- Студенты ---")
try:
    c.execute("SELECT COUNT(*), COALESCE(klass,''), lname, fname FROM students GROUP BY klass ORDER BY klass")
    rows = c.fetchall()
    print(f"всего учеников: {sum(r[0] for r in rows)}")
    for r in rows:
        print(f"  класс={r[1]}: {r[0]} учеников, пример: {r[2]} {r[3]}")
except Exception as e:
    print("ОШИБКА students:", e)

print("--- test_history ---")
try:
    c.execute("SELECT COUNT(*) FROM test_history")
    print(f"всего записей: {c.fetchone()[0]}")
except Exception as e:
    print("ОШИБКА test_history:", e)

conn.close()
