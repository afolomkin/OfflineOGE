"""Нарезка активных заданий №2–10 из fle на пачки для распознавания.

    py -3.13 tasks_process/make_batches.py [--size 30]

Создаёт:
    tasks_process/source_json/in/batch_01.json  — {"image", "answer", "level"}
    tasks_process/source_json/out/              — сюда агенты кладут результат
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FLE_DB = ROOT / "fle" / "database.db"
IN_DIR = HERE / "source_json" / "in"
OUT_DIR = HERE / "source_json" / "out"


def load_rows() -> list[dict]:
    connection = sqlite3.connect(f"file:{FLE_DB}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT image_path, answer, level FROM tasks "
            "WHERE active = 1 AND image_path NOT LIKE '1/%' AND image_path NOT LIKE '1\\%' "
            "ORDER BY image_path"
        ).fetchall()
    finally:
        connection.close()
    items = []
    for image_path, answer, level in rows:
        task_num = int(str(image_path).replace("\\", "/").split("/")[0])
        if 2 <= task_num <= 10:
            items.append(
                {"image": image_path, "answer": str(answer).strip(), "level": int(level)}
            )
    items.sort(key=lambda item: (int(item["image"].split("/")[0]), item["image"]))
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Пачки для распознавания")
    parser.add_argument("--size", type=int, default=32)
    args = parser.parse_args(argv)

    items = load_rows()
    IN_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in IN_DIR.glob("batch_*.json"):
        old.unlink()

    by_number: dict[int, list[dict]] = {}
    for item in items:
        number = int(item["image"].split("/")[0])
        by_number.setdefault(number, []).append(item)

    batches: list[list[dict]] = []
    for number in sorted(by_number):
        group = by_number[number]
        count = len(group)
        parts = max(1, -(-count // args.size))
        base, extra = divmod(count, parts)
        start = 0
        for index in range(parts):
            size = base + (1 if index < extra else 0)
            batches.append(group[start:start + size])
            start += size

    for index, batch in enumerate(batches, start=1):
        path = IN_DIR / f"batch_{index:02d}.json"
        path.write_text(
            json.dumps(batch, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        counts: dict[int, int] = {}
        for item in batch:
            number = int(item["image"].split("/")[0])
            counts[number] = counts.get(number, 0) + 1
        summary = ", ".join(f"№{num}: {count}" for num, count in sorted(counts.items()))
        print(f"{path.name}: {len(batch)} ({summary})")

    print(f"всего: {len(items)} заданий, пачек: {len(batches)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())