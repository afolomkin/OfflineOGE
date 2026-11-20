"""Мини-база для пилота №9: один граф, чтобы открыть его в просмотрщике.

    py -3.13 tasks_process/pilot/make_db.py
    py -3.13 tasks_process/viewer.py --db tasks_process/pilot/pilot.db
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MAIN_DB = ROOT / "database.db"
PILOT_DB = HERE / "pilot.db"
SPEC = HERE / "task09_spec.json"

if not SPEC.exists():
    sys.exit("сначала запустите tasks_process/pilot/task09.py")

spec = json.loads(SPEC.read_text(encoding="utf-8"))

if PILOT_DB.exists():
    PILOT_DB.unlink()

# Схема и справочник навыков — из основной базы, чтобы формат совпадал.
main = sqlite3.connect(f"file:{MAIN_DB}?mode=ro", uri=True)
pilot = sqlite3.connect(PILOT_DB)
try:
    for (sql,) in main.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL "
        "AND name NOT LIKE 'sqlite_%'"
    ):
        pilot.execute(sql)
    pilot.executemany(
        "INSERT INTO skills (skill_id, task_type, skill_name) VALUES (?, ?, ?)",
        main.execute("SELECT skill_id, task_type, skill_name FROM skills"),
    )
finally:
    main.close()

statement = "\n\n".join(
    str(payload) if kind != "graph" else "[схема дорог]"
    for kind, payload in spec["blocks"]
)

pilot.execute(
    "INSERT INTO tasks (task_num, image_path, answer, level, reference_level, "
    "active, family, family_title, statement, payload) "
    "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
    (
        9,
        "9/9_1.png",
        spec["answer"],
        1,
        1,
        "paths_through",
        "Пути в графе: через заданный пункт",
        statement,
        json.dumps(spec["data"], ensure_ascii=False),
    ),
)
skill_rows = pilot.execute(
    "SELECT skill_id FROM skills WHERE task_type = 9 ORDER BY skill_id LIMIT 2"
).fetchall()
for skill_id, weight in zip((row[0] for row in skill_rows), (0.85, 0.6)):
    pilot.execute(
        "INSERT INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
        ("9/9_1.png", skill_id, weight),
    )
pilot.commit()
pilot.close()

print(f"готово: {PILOT_DB.relative_to(ROOT)} (1 задание, №9, ответ {spec['answer']})")