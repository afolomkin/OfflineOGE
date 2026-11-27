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
* откат — повторная публикация прежней сборки тем же способом;
* по умолчанию папка публикации **зеркалируется**: файлы внутри
  ``_internal``, которых нет в текущей сборке, удаляются. Иначе PyInstaller
  оставляет в сети мусор от прошлых версий (например, файлы времён Tkinter),
  и он годами лежит на шаре. Отключить: ``--no-mirror``;
* ``--dry-run`` показывает и копирование, и удаление, ничего не записывая.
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

#: Файлы в корне публикации, которые принадлежат не сборке, а папке данных:
#: памятка, служебные настройки клиента, журналы. Их не удаляем.
ROOT_KEEP_SUFFIXES = (".txt", ".json", ".ini", ".key", ".cfg", ".log", ".db")

#: Меньше этого числа файлов в сборке — почти наверняка сборка неполная.
#: Удалять по ней файлы из сети опасно, поэтому нужно явное разрешение.
MIRROR_MIN_FILES = 500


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


def _keep_root_file(name: str) -> bool:
    """Файл в корне публикации, который не является частью сборки."""
    lower = name.lower()
    if lower.startswith(".") or name.startswith("start.exe."):
        return True
    return lower.endswith(ROOT_KEEP_SUFFIXES)


def _mirror(
    target: str,
    source_files: dict[str, program_sync.Entry],
    *,
    apply: bool,
) -> tuple[list[str], int]:
    """Убирает из публикации то, чего нет в текущей сборке.

    Возвращает список удалённых (или предназначенных к удалению) файлов и
    их суммарный размер. ``_internal`` — единственное место, куда пишет
    PyInstaller; в корне трогаем только явно лишние файлы.
    """
    keep = {rel.lower() for rel in source_files}
    removed: list[str] = []
    removed_bytes = 0

    internal = os.path.join(target, program_sync.INTERNAL_DIR)
    if os.path.isdir(internal):
        for dirpath, _dirnames, filenames in os.walk(internal, topdown=False):
            for name in filenames:
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, target)
                if rel.lower() in keep:
                    continue
                try:
                    size = os.path.getsize(path)
                    if apply:
                        os.remove(path)
                except OSError:
                    continue
                removed.append(rel)
                removed_bytes += size
            if dirpath != internal and apply:
                try:
                    os.rmdir(dirpath)
                except OSError:
                    pass

    if os.path.isdir(target):
        for name in os.listdir(target):
            path = os.path.join(target, name)
            if os.path.isdir(path) or name.lower() in keep or _keep_root_file(name):
                continue
            try:
                size = os.path.getsize(path)
                if apply:
                    os.remove(path)
            except OSError:
                continue
            removed.append(name)
            removed_bytes += size

    removed.sort()
    return removed, removed_bytes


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
    parser.add_argument(
        "--no-mirror",
        dest="mirror",
        action="store_false",
        help="не удалять из публикации файлы, которых нет в текущей сборке",
    )
    parser.add_argument(
        "--allow-small-mirror",
        action="store_true",
        help=f"зеркалировать, даже если в сборке меньше {MIRROR_MIN_FILES} файлов",
    )
    parser.set_defaults(mirror=True)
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
        print("Файлы программы уже совпадают по размеру и времени.")
    else:
        for entry in plan.entries[:10]:
            print(f"  {entry.rel} ({program_sync.human_size(entry.size)})")
        if len(plan.entries) > 10:
            print(f"  … и ещё {len(plan.entries) - 10}")

    if args.dry_run:
        print("--dry-run: ничего не записано.")

    copied = 0
    if not plan.empty and not args.dry_run:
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

    if args.mirror:
        if len(source_files) < MIRROR_MIN_FILES and not args.allow_small_mirror:
            print(
                f"Зеркалирование пропущено: в сборке только {len(source_files)} файлов "
                f"(меньше {MIRROR_MIN_FILES}). Похоже, сборка неполная. "
                "Если это не так, добавьте --allow-small-mirror."
            )
        else:
            removed, removed_bytes = _mirror(target, source_files, apply=not args.dry_run)
            if removed:
                verb = "будет удалено" if args.dry_run else "удалено"
                print(
                    f"Лишних файлов {verb}: {len(removed)}, "
                    f"{program_sync.human_size(removed_bytes)}"
                )
                for rel in removed[:10]:
                    print(f"  - {rel}")
                if len(removed) > 10:
                    print(f"  … и ещё {len(removed) - 10}")
            else:
                print("Лишних файлов в публикации нет.")

    if args.dry_run:
        return 0

    if plan.empty:
        print("Публикация не изменилась.")
        return 0

    print(
        f"Готово за {time.perf_counter() - started:.1f} с. "
        "Клиенты обновятся при следующем запуске."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())