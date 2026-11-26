"""Покрытие банка заданий: эталонная база против выхода фабрики.

Показывает по каждому номеру задания, каких навыков (подтипов) и уровней
в новой базе больше, а каких меньше. Только чтение, ничего не пишет.

Запуск::

    python tools/coverage_report.py                       # fle/database.db
    python tools/coverage_report.py --db fle13112026/database.db
    python tools/coverage_report.py --task 1 --task 2
"""

from __future__ import annotations

import argparse
import collections
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "fle" / "database.db"


def load(db_path: Path):
    uri = "file:" + str(db_path).replace("\\", "/") + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tasks = connection.execute(
            "SELECT id, image_path, answer, level, reference_level, active "
            "FROM tasks"
        ).fetchall()
        skills = {
            row["skill_id"]: row
            for row in connection.execute(
                "SELECT skill_id, task_type, skill_name FROM skills"
            )
        }
        links: dict[str, list[tuple[int, float]]] = collections.defaultdict(list)
        for row in connection.execute(
            "SELECT task_id, skill_id, weight FROM task_skills"
        ):
            links[row["task_id"]].append((row["skill_id"], row["weight"]))
    finally:
        connection.close()
    return tasks, skills, links


def task_number(image_path: str) -> str:
    return (image_path or "").replace("\\", "/").split("/")[0]


def pct(part: int, total: int) -> str:
    return f"{100 * part / total:4.0f}%" if total else "   -"


def report(tasks, skills, links, numbers: list[str]) -> None:
    groups: dict[str, dict[int, list]] = collections.defaultdict(
        lambda: {0: [], 1: []}
    )
    for row in tasks:
        number = task_number(row["image_path"])
        if number in numbers:
            groups[number][int(row["active"])].append(row)

    for number in numbers:
        ref = groups[number][0]
        new = groups[number][1]
        if not ref and not new:
            continue
        print(f"\n=== №{number}: эталон {len(ref)} / фабрика {len(new)} ===")

        for label, bucket in (("эталон", ref), ("фабрика", new)):
            counter = collections.Counter()
            for row in bucket:
                for skill_id, _weight in links.get(row["image_path"], []):
                    counter[skill_id] += 1
            if label == "эталон":
                ref_counter = counter
            else:
                new_counter = counter

        total_ref = max(len(ref), 1)
        total_new = max(len(new), 1)
        rows = []
        for skill_id in set(ref_counter) | set(new_counter):
            a = ref_counter.get(skill_id, 0)
            b = new_counter.get(skill_id, 0)
            rows.append((b / total_new - a / total_ref, skill_id, a, b))
        rows.sort(reverse=True)
        for _delta, skill_id, a, b in rows:
            name = skills.get(skill_id)
            title = name["skill_name"] if name else "?"
            if len(title) > 56:
                title = title[:55] + "…"
            mark = "  " if abs(a / total_ref - b / total_new) < 0.05 else "!!"
            print(
                f"{mark} {skill_id:>3} {title:<56} "
                f"{a:>4} ({pct(a, total_ref)}) {b:>4} ({pct(b, total_new)})"
            )

        for label, bucket in (("эталон", ref), ("фабрика", new)):
            levels = collections.Counter(
                int(row["reference_level"]) for row in bucket
            )
            total = max(len(bucket), 1)
            parts = " ".join(
                f"L{level}={levels.get(level, 0)} ({pct(levels.get(level, 0), total).strip()})"
                for level in (0, 1, 2)
            )
            print(f"   уровни {label:<8} {parts}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Покрытие банка заданий")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--task", type=int, action="append")
    args = parser.parse_args(argv)

    if not args.db.is_file():
        print(f"база не найдена: {args.db}")
        return 1
    tasks, skills, links = load(args.db)
    numbers = [str(n) for n in (args.task or range(1, 11))]
    print(f"база: {args.db}  (заданий всего: {len(tasks)})")
    report(tasks, skills, links, numbers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
