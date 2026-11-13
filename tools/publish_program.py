"""Публикация сборки в сетевую папку обновления (схема без манифеста).

Кладёт ``start.exe`` и ``_internal`` в ``<папка данных>/update/program``.
Клиенты считают эту папку эталоном: чего нет у них или что отличается по
размеру/времени — догружают при следующем запуске.

    python tools/publish_program.py --target "Y:\\vs\\output\\start\\_internal\\fle\\update\\program"

Полезно знать:

* публиковать лучше вне уроков: клиент, заставший публикацию середины,
  догрузит остаток при следующем запуске, но лишний трафик по сети будет;
* ``start.exe`` копируется последним — пока он старый, программа у клиента
  остаётся рабочей;
* откат — повторная публикация прежней сборки тем же способом.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core import program_sync  # noqa: E402

DEFAULT_SOURCE = os.path.join(REPO_ROOT, "output", "start")


def _copy_entry(source_root: str, target_root: str, entry: program_sync.Entry) -> None:
    source = os.path.join(source_root, entry.rel)
    target = os.path.join(target_root, entry.rel)
    folder = os.path.dirname(target)
    if folder:
        os.makedirs(folder, exist_ok=True)
    shutil.copyfile(source, target)
    try:
        os.utime(target, ns=(entry.mtime_ns, entry.mtime_ns))
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Публикует сборку программы в <данные>/update/program."
    )
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="папка собранной программы")
    parser.add_argument(
        "--target",
        required=True,
        help="папка публикации, обычно <данные>/update/program",
    )
    parser.add_argument("--dry-run", action="store_true", help="только показать")
    args = parser.parse_args(argv)

    source = os.path.abspath(args.source)
    target = os.path.abspath(args.target)

    exe = os.path.join(source, program_sync.PROGRAM_EXE)
    if not os.path.isfile(exe):
        print(f"ОШИБКА: нет файла {exe}")
        print("Сначала соберите программу (PyInstaller onedir).")
        return 2
    if not os.path.isdir(os.path.join(source, program_sync.INTERNAL_DIR)):
        print(f"ОШИБКА: нет папки {os.path.join(source, program_sync.INTERNAL_DIR)}")
        return 2

    source_files = program_sync.scan(source)
    if not source_files:
        print(f"ОШИБКА: в {source} не найдено файлов программы")
        return 2

    started = time.perf_counter()
    plan = program_sync.plan_update(source, target)
    print(f"Источник:    {source}")
    print(f"Публикация:  {target}")
    print(f"Файлов всего: {len(source_files)}")
    print(f"К обновлению: {len(plan.entries)} файлов, {program_sync.human_size(plan.total_bytes)}")
    if plan.empty:
        print("Уже опубликовано: файлы совпадают по размеру и времени.")
        return 0
    for entry in plan.entries[:10]:
        print(f"  {entry.rel} ({program_sync.human_size(entry.size)})")
    if len(plan.entries) > 10:
        print(f"  … и ещё {len(plan.entries) - 10}")

    if args.dry_run:
        print("--dry-run: ничего не записано.")
        return 0

    copied = 0
    try:
        for index, entry in enumerate(plan.entries, 1):
            _copy_entry(source, target, entry)
            copied += 1
            if index % 25 == 0 or index == len(plan.entries):
                print(
                    f"  {index}/{len(plan.entries)} "
                    f"({program_sync.human_size(plan.total_bytes * index // len(plan.entries))})"
                )
    except OSError as exc:
        print(f"ОШИБКА записи в {target}: {exc}")
        print(f"Скопировано файлов: {copied}")
        return 2

    print(
        f"Готово за {time.perf_counter() - started:.1f} с. "
        "Клиенты обновятся при следующем запуске."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())