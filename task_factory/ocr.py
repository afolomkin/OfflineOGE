"""Распознавание текста с картинок заданий через OCR Windows.

Внешних зависимостей нет: используется встроенный движок Windows.Media.Ocr
(русский язык установлен в системе). Результат кэшируется в
``task_factory/ocr_cache.jsonl``, чтобы не распознавать одно и то же дважды.

Запуск::

    python task_factory/ocr.py --task 1          # распознать эталоны №1
    python task_factory/ocr.py --task 1 --force  # заново, без кэша
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
DB = PROJECT / "fle" / "database.db"
CACHE = ROOT / "ocr_cache.jsonl"
PS1 = ROOT / "ocr_batch.ps1"
TMP = Path(r"C:\Users\Admin\AppData\Local\Temp\opencode")


def open_ro(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def reference_paths(task_num: int | None) -> list[str]:
    """Пути эталонных заданий (active=0) в виде ``1/1_1.jpg``."""
    connection = open_ro(DB)
    try:
        if task_num is None:
            rows = connection.execute(
                "SELECT image_path FROM tasks WHERE active = 0 ORDER BY image_path"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT image_path FROM tasks WHERE active = 0 "
                "AND image_path LIKE ? ORDER BY image_path",
                (f"{task_num}/%",),
            ).fetchall()
    finally:
        connection.close()
    return [str(row["image_path"]).replace("\\", "/") for row in rows]


def load_cache() -> dict[str, str]:
    if not CACHE.is_file():
        return {}
    cache: dict[str, str] = {}
    for line in CACHE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "path" in record and "text" in record:
            cache[record["path"]] = record["text"]
    return cache


def save_cache(cache: dict[str, str]) -> None:
    with CACHE.open("w", encoding="utf-8", newline="\n") as handle:
        for path, text in sorted(cache.items()):
            handle.write(
                json.dumps({"path": path, "text": text}, ensure_ascii=False) + "\n"
            )


def ocr_batch(paths: list[str]) -> dict[str, str]:
    """Распознаёт список файлов одним запуском PowerShell."""
    list_file = TMP / "ocr_list.txt"
    out_file = TMP / "ocr_out.jsonl"
    list_file.write_text("\n".join(paths), encoding="utf-8")
    if out_file.exists():
        out_file.unlink()
    subprocess.run(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(PS1), "-ListPath", str(list_file),
            "-OutPath", str(out_file),
        ],
        check=True,
    )
    result: dict[str, str] = {}
    for line in out_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        result[record["path"]] = record.get("text", "")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OCR заданий через Windows")
    parser.add_argument("--task", type=int, default=None, help="номер задания")
    parser.add_argument("--force", action="store_true", help="игнорировать кэш")
    args = parser.parse_args(argv)

    cache = load_cache()
    wanted = reference_paths(args.task)
    missing = [
        path for path in wanted
        if args.force or path not in cache
    ]
    print(f"эталонных заданий: {len(wanted)}, в кэше: {len(wanted) - len(missing)}")

    if missing:
        absolute = [str(PROJECT / "fle" / path) for path in missing]
        print(f"распознаю {len(absolute)} файлов...")
        fresh = ocr_batch(absolute)
        for path, text in fresh.items():
            relative = Path(path).relative_to(PROJECT / "fle").as_posix()
            cache[relative] = text
        save_cache(cache)
        print(f"кэш обновлён: {CACHE}")

    empty = [path for path in wanted if not cache.get(path)]
    print(f"распознано пусто: {len(empty)}")
    for path in empty[:10]:
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
