"""Публикация обновления в сетевую папку ``<данные>/update`` (старая схема).

.. note::
   Основной способ с 4.0.12 — ``tools/publish_program.py``: он кладёт всю
   программу в ``<данные>/update/program``, и клиенты синхронизируются по
   файлам. Этот инструмент нужен только для перехода: клиенты 4.0.9–4.0.11
   читают ``manifest.json`` и иначе не увидят новую версию.

Инструмент запускается учителем/администратором после сборки:

    python tools/make_update.py

Что делает:

1. Проверяет, что ``start.exe`` собран после последних правок Python
   (иначе легко опубликовать старую сборку).
2. Запускает ``start.exe --self-check`` и сверяет его сборку с
   ``app/version.py``.
3. Копирует exe в папку обновления под именем ``start-<сборка>.exe``.
4. Пишет ``manifest.json`` последним и атомарно: клиент либо видит целое
   обновление, либо никакого.

Сборку (``APP_BUILD``) нужно увеличивать в ``app/version.py`` перед каждой
публикацией: по ней клиенты понимают, что есть новая версия.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core.app_paths import atomic_write_text  # noqa: E402
from app.core.self_update import (  # noqa: E402
    DEFAULT_MAX_PARALLEL,
    KIND_EXE,
    MANIFEST_FORMAT,
    MANIFEST_NAME,
    MAX_PARALLEL_LIMIT,
    UPDATE_DIRNAME,
    sha256_file,
)
from app.version import APP_BUILD, APP_VERSION  # noqa: E402

DEFAULT_EXE = os.path.join(REPO_ROOT, "output", "start", "start.exe")
DEFAULT_TARGET = os.path.join(REPO_ROOT, "fle13112026", UPDATE_DIRNAME)

TRACKED_SOURCES = ("start.py",)
TRACKED_DIRS = ("app",)
SELF_CHECK_TIMEOUT = 120
CHUNK = 1024 * 1024


def _newest_source(root: str) -> tuple[str, float]:
    """Самый свежий исходник, который попадает в сборку exe."""
    newest_path = ""
    newest_mtime = 0.0

    def consider(path: str) -> None:
        nonlocal newest_path, newest_mtime
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return
        if mtime > newest_mtime:
            newest_path, newest_mtime = path, mtime

    for name in TRACKED_SOURCES:
        consider(os.path.join(root, name))
    for folder in TRACKED_DIRS:
        for dirpath, dirnames, filenames in os.walk(os.path.join(root, folder)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in filenames:
                if name.endswith(".py"):
                    consider(os.path.join(dirpath, name))
    return newest_path, newest_mtime


def _self_check(exe: str, expected_build: int) -> tuple[bool, str]:
    fd, output = tempfile.mkstemp(prefix="selfcheck-", suffix=".txt")
    os.close(fd)
    try:
        completed = subprocess.run(
            [exe, "--self-check", output],
            cwd=os.path.dirname(exe),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=SELF_CHECK_TIMEOUT,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or b"").decode("utf-8", "replace").strip()
            return False, f"код {completed.returncode}: {detail[-300:]}"
        try:
            with open(output, "r", encoding="utf-8") as stream:
                text = stream.read(200)
        except OSError:
            return False, "exe не записал результат проверки"
        found = 0
        for line in text.splitlines():
            if line.startswith("BUILD="):
                try:
                    found = int(line.split("=", 1)[1])
                except ValueError:
                    found = 0
        if found != expected_build:
            return False, (
                f"exe сообщает сборку {found}, а app/version.py — {expected_build}. "
                "Пересоберите start.exe."
            )
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "проверка не завершилась за отведённое время"
    except OSError as exc:
        return False, str(exc)
    finally:
        try:
            os.remove(output)
        except OSError:
            pass


def _copy_atomic(source: str, target: str) -> None:
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".publish-", suffix=".tmp", dir=folder)
    os.close(fd)
    try:
        with open(source, "rb") as src, open(temporary, "wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK)
            dst.flush()
            try:
                os.fsync(dst.fileno())
            except OSError:
                pass
        shutil.copystat(source, temporary)
        os.replace(temporary, target)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def _read_existing_manifest(target: str) -> dict | None:
    try:
        with open(os.path.join(target, MANIFEST_NAME), "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _fmt_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M:%S")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Публикует start.exe в <данные>/update для самообновления."
    )
    parser.add_argument("--exe", default=DEFAULT_EXE, help="путь к собранному start.exe")
    parser.add_argument(
        "--target",
        default=DEFAULT_TARGET,
        help="папка публикации (по умолчанию fle13112026/update)",
    )
    parser.add_argument("--tag", default="", help="короткая заметка к обновлению")
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=DEFAULT_MAX_PARALLEL,
        help=(
            "сколько компьютеров могут скачивать обновление одновременно "
            f"(1–{MAX_PARALLEL_LIMIT}, по умолчанию {DEFAULT_MAX_PARALLEL})"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="публиковать, даже если в папке уже такая же или более новая сборка",
    )
    parser.add_argument(
        "--allow-stale",
        action="store_true",
        help="не проверять, что exe новее исходников",
    )
    parser.add_argument(
        "--no-self-check",
        action="store_true",
        help="не запускать start.exe --self-check",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="только проверить и показать, ничего не записывая",
    )
    args = parser.parse_args(argv)

    exe = os.path.abspath(args.exe)
    target = os.path.abspath(args.target)
    max_parallel = max(1, min(args.max_parallel, MAX_PARALLEL_LIMIT))

    if not os.path.isfile(exe):
        print(f"ОШИБКА: нет файла {exe}")
        print("Сначала соберите программу (PyInstaller onedir).")
        return 2

    exe_mtime = os.path.getmtime(exe)
    source_path, source_mtime = _newest_source(REPO_ROOT)
    if source_path and exe_mtime < source_mtime and not args.allow_stale:
        print("ОШИБКА: start.exe старше исходников.")
        print(f"  exe:      {_fmt_time(exe_mtime)}")
        print(f"  исходник: {_fmt_time(source_mtime)}  {os.path.relpath(source_path, REPO_ROOT)}")
        print("Пересоберите start.exe или используйте --allow-stale осознанно.")
        return 2

    if not args.no_self_check:
        ok, detail = _self_check(exe, APP_BUILD)
        if not ok:
            print(f"ОШИБКА самопроверки: {detail}")
            return 2
        print(f"Самопроверка пройдена: сборка {APP_BUILD}, версия {APP_VERSION}")

    existing = _read_existing_manifest(target)
    if existing and not args.force:
        try:
            existing_build = int(existing.get("build", 0))
        except (TypeError, ValueError):
            existing_build = 0
        if existing_build > APP_BUILD:
            print(
                f"ОШИБКА: в {target} уже опубликована более новая сборка "
                f"{existing_build}. Увеличьте APP_BUILD."
            )
            return 2
        if existing_build == APP_BUILD:
            exe_info = existing.get("exe") or {}
            existing_sha = str(exe_info.get("sha256", "")).lower()
            if existing_sha == sha256_file(exe):
                print(f"Сборка {APP_BUILD} уже опубликована, файл совпадает — пропуск.")
                return 0
            print(
                f"ОШИБКА: сборка {APP_BUILD} уже опубликована с другим exe. "
                "Увеличьте APP_BUILD перед повторной публикацией."
            )
            return 2

    size = os.path.getsize(exe)
    digest = sha256_file(exe)
    if len(digest) != 64:
        print("ОШИБКА: не удалось прочитать start.exe для хеширования.")
        return 2

    published_name = f"start-{APP_BUILD}.exe"
    published_path = os.path.join(target, published_name)

    manifest = {
        "format": MANIFEST_FORMAT,
        "version": APP_VERSION,
        "build": APP_BUILD,
        "kind": KIND_EXE,
        "published": datetime.now().isoformat(timespec="seconds"),
        "tag": args.tag,
        "max_parallel": max_parallel,
        "exe": {
            "file": published_name,
            "size": size,
            "sha256": digest,
        },
    }

    print(f"Версия:      {APP_VERSION}")
    print(f"Сборка:      {APP_BUILD}")
    print(f"Одновременно: {max_parallel} ПК")
    print(f"Исходный exe: {exe} ({size:,} байт)".replace(",", " "))
    print(f"SHA-256:     {digest}")
    print(f"Публикация:  {published_path}")
    if args.dry_run:
        print("--dry-run: ничего не записано.")
        return 0

    try:
        _copy_atomic(exe, published_path)
        if sha256_file(published_path) != digest:
            print("ОШИБКА: скопированный exe не совпал по SHA-256.")
            return 2
        # Манифест — последним: клиент не увидит обновление без файла.
        atomic_write_text(
            os.path.join(target, MANIFEST_NAME),
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
        )
    except OSError as exc:
        print(f"ОШИБКА записи в {target}: {exc}")
        return 2

    print("Готово. Клиенты установят обновление при следующем запуске.")
    if args.tag:
        print(f"Заметка: {args.tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
