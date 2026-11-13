import sqlite3, sys

for path in sys.argv[1:]:
    print("=" * 20, path)
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    for (n, s) in c.execute("select name, sql from sqlite_master where type='table' order by name"):
        print("###", n)
        print(s)
    c.close()