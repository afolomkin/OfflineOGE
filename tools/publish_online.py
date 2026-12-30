"""Готовит обновление для публикации в интернете (Яндекс Диск).

    python tools/publish_online.py

Собирает из ``output/start`` один архив и манифест:

* ``OfflineOGE-update.zip`` — ``start.exe`` и папка ``_internal``;
* ``update-manifest.json`` — версия, сборка, имя архива, его размер,
  число файлов и SHA-256.

Оба файла нужно загрузить в **публичную папку** Яндекс Диска, а ссылку на
неё вставить в «Настройки → Обновление». Программа сама прочитает
манифест, скачает архив, сверит SHA-256 и разложит сборку в общую папку
``update/program`` — откуда её заберут ученические компьютеры.

Зачем архив, а не папка: скачать один файл быстрее и надёжнее, а
SHA-256 проверяет, что он дошёл целиком.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from app.core import remote_update  # noqa: E402

DEFAULT_SOURCE = os.path.join(REPO_ROOT, "output", "start")
DEFAULT_TARGET = os.path.join(REPO_ROOT, "output", "online")

#: Меньше этого числа файлов в сборке — почти наверняка она неполная.
MIN_FILES = 500

#: Сжатие exe и dll даёт мало, но колесо всё же экономнее несжатого архива.
COMPRESS_LEVEL = 6


def _version() -> tuple[str, int]:
    from app.version import APP_BUILD, APP_VERSION

    return APP_VERSION, APP_BUILD


def _iter_files(source: str) -> list[str]:
    """Все файлы поставки относительно её корня (в порядке записи)."""
    result: list[str] = []
    for root, _dirs, files in os.walk(source):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, source).replace("\\", "/")
            result.append(rel)
    result.sort(key=lambda rel: (rel.lower() == "start.exe", rel.lower()))
    return result


def build_archive(
    source: str, archive: str, files: list[str]
) -> tuple[int, str]:
    """Пишет zip и возвращает его размер и SHA-256."""
    digest = hashlib.sha256()
    with zipfile.ZipFile(
        archive, "w", zipfile.ZIP_DEFLATED, compresslevel=COMPRESS_LEVEL
    ) as zf:
        for rel in files:
            full = os.path.join(source, *rel.split("/"))
            zf.write(full, rel)
    try:
        with open(archive, "rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise SystemExit(f"Не удалось прочитать архив: {exc}")
    return os.path.getsize(archive), digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Собирает архив и манифест для обновления через интернет."
    )
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--target", default=DEFAULT_TARGET)
    parser.add_argument(
        "--name", default=remote_update.DEFAULT_ARCHIVE_NAME,
        help="имя архива (латиницей, без пробелов)",
    )
    parser.add_argument(
        "--allow-small", action="store_true",
        help="разрешить публикацию неполной сборки (меньше 500 файлов)",
    )
    args = parser.parse_args(argv)

    source = os.path.abspath(args.source)
    target = os.path.abspath(args.target)
    if not os.path.isfile(os.path.join(source, "start.exe")):
        raise SystemExit(
            f"В {source} нет start.exe. Сначала соберите программу: "
            "py -3.13 tools/build_program.py"
        )
    files = _iter_files(source)
    if len(files) < MIN_FILES and not args.allow_small:
        raise SystemExit(
            f"В сборке всего {len(files)} файлов — похоже, она неполная. "
            "Проверьте output/start или добавьте --allow-small."
        )

    version, build = _version()
    os.makedirs(target, exist_ok=True)
    archive_path = os.path.join(target, args.name)
    started = time.monotonic()
    size, sha = build_archive(source, archive_path, files)

    manifest = {
        "format": 1,
        "version": version,
        "build": build,
        "file": args.name,
        "size": size,
        "files": len(files),
        "sha256": sha,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    manifest_path = os.path.join(target, remote_update.MANIFEST_NAME)
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
        stream.write("\n")

    elapsed = time.monotonic() - started
    print(f"Версия {version}, сборка {build}")
    print(f"Файлов: {len(files)}")
    print(f"Архив:  {archive_path}")
    print(f"Размер: {size / (1024 * 1024):.1f} МБ, SHA-256 {sha}")
    print(f"Время:  {elapsed:.1f} с")
    print(f"Манифест: {manifest_path}")
    print()
    print("Загрузите оба файла в публичную папку Яндекс Диска.")
    print("Ссылку на папку вставьте в «Настройки → Обновление».")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
