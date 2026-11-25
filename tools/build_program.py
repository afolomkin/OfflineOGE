"""Сборка программы (PyInstaller onedir) в ``output/start``.

    python tools/build_program.py

Скрипт держит в одном месте список файлов поставки: иконку окна и логотип,
который копируется в новые папки предмета. Если собрать программу вручную
командой PyInstaller без ``--add-data``, логотипа в поставке не будет —
в окнах вместо картинки появится надпись «ОГЭ».
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: (файл в репозитории, каталог внутри поставки).
BUNDLED_DATA = (
    ("chart.ico", "."),
    (os.path.join(".any_files", "pictures", "logo-app.png"),
     os.path.join(".any_files", "pictures")),
)


def build(clean: bool = False) -> int:
    python = sys.executable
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
        if not os.path.isfile(source_path):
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
    print("Готово:", exe, flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Сборка OfflineOGE в output/start")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="удалить кэш PyInstaller перед сборкой (дольше, но надёжнее)",
    )
    args = parser.parse_args()
    return build(clean=args.clean)


if __name__ == "__main__":
    sys.exit(main())
