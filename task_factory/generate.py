"""Генерация банка заданий: семейства, картинки, отдельная база, проверка.

Запуск::

    python task_factory/generate.py --count 150            # все задания
    python task_factory/generate.py --task 4 --count 5     # только №4
    python task_factory/generate.py --check --task 4       # проверка ответов

Каждое семейство — модуль ``task_factory/families/taskNN.py`` с функциями
``generate(rng)`` (спецификация бланка) и ``verify(data)`` (независимый
пересчёт ответа). Подробности формата — в ``task_factory/core.py``.

Если у семейства есть ``plan(count, rng)``, он вызывается один раз и задаёт
точный состав банка: пункт плана ``{"family", "subtype", "level"}``
передаётся вторым аргументом в ``generate(rng, item)``, а уровень берётся из
пункта. Без ``plan`` всё работает по-прежнему — случайный выбор и
``level_for(index, count)``.
"""

from __future__ import annotations

import argparse
import importlib
import json
import random
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core  # noqa: E402
import family_titles  # noqa: E402

DB_PATH = ROOT / "tasks_generated.db"
IMAGES_DIR = ROOT / "images"
SKILLS_PATH = ROOT / "skills_snapshot.json"

#: Номера заданий, для которых есть семейство.
TASK_NUMBERS = tuple(range(1, 11))

#: Фразы, которые могут стоять только в своём номере задания.
#: Ловят утечку одного типа в другой (например, подсчёт путей в №4).
TYPE_GUARDS: dict[str, set[int]] = {
    "Сколько существует различных путей": {9},
    "кратчайшего пути": {4},
    "Было проведено 9 запусков": {6},
    "истинно высказывание": {3},
    "ложно высказывание": {3},
    "кодовой таблиц": {2},
    "системе счисления с основанием": {10},
    "У исполнителя": {5},
}

#: Распределение уровней внутри пачки: 40% / 40% / 20%.
LEVEL_LAYOUT = (0, 1, 0, 2, 1, 0, 1, 0, 1, 2)


# ------------------------------------------------------------ семейства


def load_family(task_num: int):
    """Импортирует модуль семейства задания."""
    name = f"families.task{task_num:02d}"
    return importlib.import_module(name)


def available_tasks() -> list[int]:
    """Номера, для которых модуль семейства уже написан."""
    found = []
    for task_num in TASK_NUMBERS:
        try:
            load_family(task_num)
        except ModuleNotFoundError as exc:
            if f"task{task_num:02d}" in str(exc):
                continue
            raise
        found.append(task_num)
    return found


# ------------------------------------------------------------------ база


SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_num INTEGER NOT NULL,
    image_path TEXT NOT NULL UNIQUE,
    answer TEXT NOT NULL,
    level INTEGER NOT NULL DEFAULT 0,
    reference_level INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    family TEXT NOT NULL DEFAULT '',
    family_title TEXT NOT NULL DEFAULT '',
    statement TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS skills (
    skill_id INTEGER PRIMARY KEY,
    task_type INTEGER NOT NULL,
    skill_name TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS task_skills (
    task_id TEXT NOT NULL,
    skill_id INTEGER NOT NULL,
    weight REAL NOT NULL,
    PRIMARY KEY (task_id, skill_id)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def reset_report(tasks: list[int]) -> None:
    """Чистит только выбранные номера: остальные задания остаются в базе."""
    for task_num in tasks:
        folder = IMAGES_DIR / str(task_num)
        if folder.exists():
            shutil.rmtree(folder)
    if not DB_PATH.exists():
        return
    try:
        connection = sqlite3.connect(DB_PATH)
        try:
            has_table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'"
            ).fetchone()
            if not has_table:
                return
            placeholders = ",".join("?" * len(tasks))
            connection.execute(
                f"DELETE FROM task_skills WHERE task_id IN "
                f"(SELECT image_path FROM tasks WHERE task_num IN ({placeholders}))",
                tasks,
            )
            connection.execute(
                f"DELETE FROM tasks WHERE task_num IN ({placeholders})", tasks
            )
            connection.commit()
        finally:
            connection.close()
    except sqlite3.Error as error:
        print(f"[generate] не удалось очистить старые записи: {error}")


def _ensure_columns(connection: sqlite3.Connection) -> None:
    """Дописывает новые колонки в базу, созданную прошлой версией."""
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(tasks)")
    }
    if "family_title" not in columns:
        connection.execute(
            "ALTER TABLE tasks ADD COLUMN family_title TEXT NOT NULL DEFAULT ''"
        )
    if "task_num" not in columns:
        connection.execute(
            "ALTER TABLE tasks ADD COLUMN task_num INTEGER NOT NULL DEFAULT 1"
        )
    if "payload" not in columns:
        connection.execute(
            "ALTER TABLE tasks ADD COLUMN payload TEXT NOT NULL DEFAULT '{}'"
        )


def write_db(records: list[dict], skills: list[dict], seed: int) -> None:
    connection = sqlite3.connect(DB_PATH)
    try:
        connection.executescript(SCHEMA)
        _ensure_columns(connection)
        connection.executemany(
            "INSERT OR REPLACE INTO skills (skill_id, task_type, skill_name) "
            "VALUES (:skill_id, :task_type, :skill_name)",
            skills,
        )
        for record in records:
            cursor = connection.execute(
                "INSERT INTO tasks (task_num, image_path, answer, level, "
                "reference_level, active, family, family_title, statement, "
                "payload) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    record["task_num"],
                    record["image_path"],
                    record["answer"],
                    record["level"],
                    record["level"],
                    record["family"],
                    record["family_title"],
                    record["statement"],
                    json.dumps(record["data"], ensure_ascii=False),
                ),
            )
            task_id = record["image_path"]
            for skill_id, weight in record["skills"]:
                connection.execute(
                    "INSERT OR REPLACE INTO task_skills "
                    "(task_id, skill_id, weight) VALUES (?, ?, ?)",
                    (task_id, skill_id, weight),
                )
        connection.executemany(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [
                ("seed", str(seed)),
                ("tasks", ",".join(str(n) for n in sorted(
                    {record["task_num"] for record in records}
                ))),
                ("count", str(len(records))),
                (
                    "created_at",
                    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                ),
                ("generator_version", "2.0.0"),
            ],
        )
        connection.commit()
    finally:
        connection.close()


def load_skills() -> list[dict]:
    data = json.loads(SKILLS_PATH.read_text(encoding="utf-8"))
    return [
        {
            "skill_id": int(item["skill_id"]),
            "task_type": int(item["task_type"]),
            "skill_name": str(item["skill_name"]),
        }
        for item in data
    ]


# -------------------------------------------------------------- генерация


def level_for(index: int, count: int) -> int:
    """Уровень по кругу 0/1/2 с долями 40/40/20."""
    return LEVEL_LAYOUT[index % len(LEVEL_LAYOUT)]


def statement_text(spec: dict) -> str:
    """Текст задания для просмотрщика: только текстовые блоки."""
    parts = []
    for kind, payload in spec.get("blocks") or []:
        if kind in ("text", "raw", "formula"):
            parts.append(str(payload))
        elif kind == "list":
            parts.append("\n".join(str(line) for line in payload or []))
        elif kind == "table":
            rows = payload.get("rows") or []
            header = payload.get("header") or []
            if header:
                parts.append(" | ".join(header))
            for row in rows:
                parts.append(" | ".join(str(cell) for cell in row))
    return "\n\n".join(parts)


def generate(tasks: list[int], count: int, seed: int) -> int:
    """Создаёт картинки и базу для выбранных номеров заданий."""
    reset_report(tasks)
    skills = load_skills()
    records: list[dict] = []
    for task_num in tasks:
        module = load_family(task_num)
        valid_skills = {s["skill_id"] for s in skills if s["task_type"] == task_num}
        rng = random.Random(f"{seed}-{task_num}")
        plan_fn = getattr(module, "plan", None)
        plan_items = list(plan_fn(count, rng)) if callable(plan_fn) else None
        if plan_items is not None and len(plan_items) != count:
            raise SystemExit(
                f"№{task_num}: plan() вернул {len(plan_items)} пунктов "
                f"вместо {count}"
            )
        seen: set[str] = set()
        duplicates = 0
        for index in range(count):
            item = plan_items[index] if plan_items is not None else None
            spec = None
            for _ in range(120):
                if plan_items is not None:
                    candidate = module.generate(rng, item)
                else:
                    candidate = module.generate(rng)
                key = json.dumps(
                    candidate.get("scheme") or candidate.get("data") or {},
                    sort_keys=True,
                    ensure_ascii=False,
                )
                if key in seen:
                    continue
                spec = candidate
                seen.add(key)
                break
            if spec is None:
                duplicates += 1
                if plan_items is not None:
                    spec = module.generate(rng, item)
                else:
                    spec = module.generate(rng)
            answer = str(spec["answer"]).strip()
            expected = str(module.verify(spec["data"])).strip()
            if answer != expected:
                raise SystemExit(
                    f"№{task_num}: ответ {answer!r} не совпал с пересчётом "
                    f"{expected!r}"
                )
            for skill_id, weight in spec.get("skills") or []:
                if skill_id not in valid_skills:
                    raise SystemExit(
                        f"№{task_num}: навык {skill_id} не относится к этому типу"
                    )
                if not 0.4 <= float(weight) <= 0.95:
                    raise SystemExit(
                        f"№{task_num}: вес навыка {weight} вне диапазона 0.4-0.95"
                    )
            if plan_items is not None:
                level = int(item["level"])
                if level not in (0, 1, 2):
                    raise SystemExit(
                        f"№{task_num}: в плане недопустимый уровень {level!r}"
                    )
            else:
                level = level_for(index, count)
            family = str(spec.get("family") or f"task{task_num}")
            family_title = family_titles.title(task_num, family)
            if family_title == family:
                raise SystemExit(
                    f"№{task_num}: нет русского названия для {family!r} "
                    "(task_factory/family_titles.py)"
                )
            image_rel = f"{task_num}/{task_num}_{index + 1}.png"
            image_path = IMAGES_DIR / image_rel
            core.render(spec, image_path, number=task_num)
            records.append(
                {
                    "task_num": task_num,
                    "image_path": image_rel,
                    "answer": answer,
                    "level": level,
                    "family": family,
                    "family_title": family_title,
                    "statement": statement_text(spec),
                    "data": spec.get("data") or {},
                    "skills": spec.get("skills") or [],
                }
            )
        note = f" (повторов не избежать: {duplicates})" if duplicates else ""
        print(f"  №{task_num}: {count} заданий{note}")
    write_db(records, skills, seed)
    print(f"готово: {len(records)} заданий, база {DB_PATH.name}")
    return 0


# ---------------------------------------------------------- самопроверка


def check(tasks: list[int] | None = None) -> int:
    """Пересчитывает ответы и проверяет навыки/картинки."""
    problems: list[str] = []
    if not DB_PATH.exists():
        print(f"база не найдена: {DB_PATH}")
        return 1
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        query = (
            "SELECT task_num, image_path, answer, level, reference_level, "
            "active, payload, statement, family, family_title FROM tasks"
        )
        params: list = []
        if tasks:
            query += " WHERE task_num IN (" + ",".join("?" * len(tasks)) + ")"
            params = list(tasks)
        rows = connection.execute(query + " ORDER BY task_num, id", params).fetchall()
        skill_rows = connection.execute(
            "SELECT ts.task_id, ts.skill_id, ts.weight, s.task_type "
            "FROM task_skills ts LEFT JOIN skills s ON s.skill_id = ts.skill_id"
        ).fetchall()
        skills_by_task = {row["image_path"]: [] for row in rows}
        for row in skill_rows:
            if row["task_id"] in skills_by_task:
                skills_by_task[row["task_id"]].append(row)
    finally:
        connection.close()

    counters: dict[int, int] = {}
    for row in rows:
        task_num = int(row["task_num"])
        counters[task_num] = counters.get(task_num, 0) + 1
        task_id = row["image_path"]
        if not row["answer"].strip():
            problems.append(f"{task_id}: пустой ответ")
        if row["level"] != row["reference_level"]:
            problems.append(f"{task_id}: reference_level != level")
        if row["active"] != 1:
            problems.append(f"{task_id}: active != 1")
        if not str(row["family_title"] or "").strip():
            problems.append(f"{task_id}: нет русского названия семейства")
        elif family_titles.title(task_num, row["family"]) != row["family_title"]:
            problems.append(
                f"{task_id}: название семейства устарело "
                f"({row['family_title']!r})"
            )
        try:
            data = json.loads(row["payload"] or "{}")
        except ValueError:
            data = {}
            problems.append(f"{task_id}: payload не JSON")
        module = load_family(task_num)
        try:
            expected = str(module.verify(data)).strip()
        except Exception as error:  # noqa: BLE001 — любой сбой семейства
            problems.append(f"{task_id}: пересчёт не удался ({error})")
        else:
            if expected != row["answer"].strip():
                problems.append(
                    f"{task_id}: ответ {row['answer']!r}, "
                    f"пересчёт {expected!r}"
                )
        text_check = getattr(module, "text_check", None)
        if callable(text_check):
            try:
                text_check(data)
            except Exception as error:  # noqa: BLE001 — сбой проверки текста
                problems.append(f"{task_id}: текст задания ({error})")
        statement = str(row["statement"] or "")
        for phrase, allowed in TYPE_GUARDS.items():
            if phrase in statement and task_num not in allowed:
                problems.append(
                    f"{task_id}: фраза «{phrase}» не для №{task_num}"
                )
        task_skills = skills_by_task.get(task_id) or []
        if not task_skills:
            problems.append(f"{task_id}: нет навыков")
        for skill in task_skills:
            if skill["task_type"] != task_num:
                problems.append(
                    f"{task_id}: навык {skill['skill_id']} другого типа"
                )
            if not skill["skill_id"]:
                problems.append(f"{task_id}: навык без записи в справочнике")
            if not 0.4 <= float(skill["weight"]) <= 0.95:
                problems.append(
                    f"{task_id}: вес навыка {skill['weight']} вне 0.4-0.95"
                )
        path = IMAGES_DIR / task_id
        if not path.is_file():
            problems.append(f"{task_id}: файл картинки отсутствует")
        else:
            try:
                with Image.open(path) as image:
                    image.verify()
            except Exception as error:  # noqa: BLE001
                problems.append(f"{task_id}: PNG не читается ({error})")

    if problems:
        print(f"найдено проблем: {len(problems)}")
        for problem in problems[:40]:
            print(f"  - {problem}")
        if len(problems) > 40:
            print(f"  ... и ещё {len(problems) - 40}")
        return 1
    summary = ", ".join(f"№{num}: {total}" for num, total in sorted(counters.items()))
    print(f"проверка пройдена: {len(rows)} заданий ({summary})")
    print(f"картинок: {sum(counters.values())}")
    return 0


def main(argv: list[str] | None = None) -> int:
    global DB_PATH, IMAGES_DIR
    parser = argparse.ArgumentParser(description="Генерация банка заданий")
    parser.add_argument("--count", type=int, default=150)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--task", type=int, action="append",
                        help="номер задания (можно несколько раз)")
    parser.add_argument("--check", action="store_true", help="только проверка")
    parser.add_argument("--db", type=Path, default=DB_PATH,
                        help="своя база (для проверки семейства)")
    parser.add_argument("--images", type=Path, default=IMAGES_DIR,
                        help="своя папка картинок")
    args = parser.parse_args(argv)

    DB_PATH = args.db
    IMAGES_DIR = args.images

    known = available_tasks()
    tasks = args.task or known
    unknown = [num for num in tasks if num not in known]
    if unknown:
        print(f"нет семейства для заданий: {unknown}")
        return 2
    if args.check:
        return check(tasks)
    return generate(tasks, max(1, args.count), args.seed)


if __name__ == "__main__":
    sys.exit(main())