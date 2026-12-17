"""Сборка программы (PyInstaller onedir) в ``output/start``.

    python tools/build_program.py

Скрипт держит в одном месте список файлов поставки: иконку окна и логотип,
который копируется в новые папки предмета. Если собрать программу вручную
командой PyInstaller без ``--add-data``, логотипа в поставке не будет —
в окнах вместо картинки появится надпись «ОГЭ».

Ещё скрипт сохраняет время сборки у файлов, содержимое которых не изменилось.
Клиенты сравнивают поставку с локальной копией по размеру и времени файла,
поэтому без этого каждая пересборка (даже правка одной строки) заставляла
все компьютеры заново копировать все ~320 МБ через 100-Мбитную школьную сеть.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: (файл или папка в репозитории, каталог внутри поставки).
BUNDLED_DATA = (
    ("chart.ico", "."),
    (os.path.join(".any_files", "pictures", "logo-app.png"),
     os.path.join(".any_files", "pictures")),
    # Скриншоты-образцы справки: темы ссылаются на них по имени, а
    # программа докладывает их в папку справки при первом показе.
    (os.path.join("app", "ui_qt", "help", "seed_images"),
     os.path.join("app", "ui_qt", "help", "seed_images")),
)


def _digest(path: str) -> str:
    """SHA-256 файла: по нему видно, изменилось ли содержимое."""
    hasher = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _snapshot(root: str) -> dict[str, int]:
    """Снимок ``sha256 -> время файла`` до пересборки."""
    if not os.path.isdir(root):
        return {}
    result: dict[str, int] = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            path = os.path.join(dirpath, name)
            try:
                modified = os.stat(path).st_mtime_ns
                result.setdefault(_digest(path), modified)
            except OSError:
                continue
    return result


def _restore_mtimes(root: str, snapshot: dict[str, int]) -> int:
    """Возвращает старое время файлам, содержимое которых не поменялось."""
    if not snapshot or not os.path.isdir(root):
        return 0
    restored = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            path = os.path.join(dirpath, name)
            try:
                stat = os.stat(path)
                modified = snapshot.get(_digest(path))
                if modified is None or modified == stat.st_mtime_ns:
                    continue
                os.utime(path, ns=(stat.st_atime_ns, modified))
                restored += 1
            except OSError:
                continue
    return restored


def build(clean: bool = False, keep_mtimes: bool = True) -> int:
    python = sys.executable
    output = os.path.join(REPO_ROOT, "output", "start")
    snapshot = _snapshot(output) if keep_mtimes else {}

    temp_root = os.path.join(tempfile.gettempdir(), "opencode")
    args = [
        python,
        "-m",
        "PyInstaller",
        os.path.join(REPO_ROOT, "start.py"),
        "--name",
        "start",
        "--onedir",
        "--noconsole",
        "--noconfirm",
        "--icon",
        os.path.join(REPO_ROOT, "chart.ico"),
        "--distpath",
        os.path.join(REPO_ROOT, "output"),
        "--workpath",
        os.path.join(temp_root, "build"),
        "--specpath",
        os.path.join(temp_root, "spec"),
    ]
    if clean:
        args.append("--clean")
    for source, target in BUNDLED_DATA:
        source_path = os.path.join(REPO_ROOT, source)
        if not os.path.exists(source_path):
            raise SystemExit(f"нет файла поставки: {source_path}")
        args += ["--add-data", f"{source_path};{target}"]

    print("Сборка:", " ".join(args), flush=True)
    completed = subprocess.run(args, cwd=REPO_ROOT)
    if completed.returncode != 0:
        return completed.returncode

    exe = os.path.join(REPO_ROOT, "output", "start", "start.exe")
    if not os.path.isfile(exe):
        print("PyInstaller завершился без ошибки, но start.exe не найден", file=sys.stderr)
        return 1
    if snapshot:
        restored = _restore_mtimes(output, snapshot)
        print(
            f"Время сборки сохранено у {restored} файлов с прежним содержимым — "
            "клиенты скачают только реально изменённое",
            flush=True,
        )
    print("Готово:", exe, flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Сборка OfflineOGE в output/start")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="удалить кэш PyInstaller перед сборкой (дольше, но надёжнее)",
    )
    parser.add_argument(
        "--no-keep-mtimes",
        dest="keep_mtimes",
        action="store_false",
        help="не сохранять время неизменившихся файлов (обычно не нужно)",
    )
    args = parser.parse_args()
    return build(clean=args.clean, keep_mtimes=args.keep_mtimes)


if __name__ == "__main__":
    sys.exit(main())
