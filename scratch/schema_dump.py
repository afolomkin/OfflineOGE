import sqlite3
import sys

db = sys.argv[1] if len(sys.argv) > 1 else "database.db"
con = sqlite3.connect(db)
tables = con.execute(
    "select name, sql from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
).fetchall()
for name, sql in tables:
    print("=" * 60)
    print(name)
    print(sql)
print("=" * 60)
print("TABLES:", ", ".join(n for n, _ in tables))
