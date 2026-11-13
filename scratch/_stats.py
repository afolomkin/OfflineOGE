import sqlite3

c = sqlite3.connect("file:fle/database.db?mode=ro", uri=True)
print("levels", c.execute("select level, count(*) from tasks group by level").fetchall())
print("empty ans", c.execute("select count(*) from tasks where answer = ''").fetchone())
print("skills", c.execute("select count(*) from skills").fetchone(),
      "task_skills", c.execute("select count(*) from task_skills").fetchone())
print("per type", c.execute(
    "select substr(image_path,1,instr(image_path,'/')-1) t, count(*) from tasks "
    "group by t order by cast(t as integer)").fetchall())
print("ans sample", c.execute("select answer from tasks where answer <> '' limit 15").fetchall())