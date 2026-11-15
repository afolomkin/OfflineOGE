"""Сборка архива для передачи: папка с программой + zip.

Берёт исходники из ``task_factory``, копирует готовую базу и картинки,
пережимает PNG в палитру из 8 цветов (в 3-4 раза меньше при том же виде —
бланки чёрно-белые) и пакует всё в zip.

Запуск::

    python build_release.py                     # dist/OfflineOGE_tasks_v1.zip
    python build_release.py --out /tmp/pkg      # только папка, без архива
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from PIL import Image

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
PACKAGE = "OfflineOGE_tasks"
FILES = (
    "run.py",
    "viewer.py",
    "viewer_tk.py",
    "viewer_html.py",
    "generate.py",
    "core.py",
    "family_titles.py",
    "skills_snapshot.json",
    "requirements.txt",
    "tasks_generated.db",
)
COLORS = 8


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Сборка архива с заданиями")
    parser.add_argument(
        "--out", default="/tmp/opencode/release",
        help="куда положить папку пакета",
    )
    parser.add_argument(
        "--zip", default=str(ROOT / "dist" / f"{PACKAGE}_v1.zip"),
        help="путь к zip (пустая строка — не архивировать)",
    )
    parser.add_argument(
        "--colors", type=int, default=COLORS,
        help="число цветов палитры для картинок (0 — не пережимать)",
    )
    return parser.parse_args(argv)


def shrink(source: Path, target: Path, colors: int) -> None:
    """Пережимает бланк в палитровый PNG: вид тот же, файл в разы меньше."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        if colors <= 0:
            image.convert("RGB").save(target, format="PNG", optimize=True)
            return
        palette = image.convert("L").quantize(colors=colors)
        palette.save(target, format="PNG", optimize=True)


def build(out_root: Path, colors: int) -> Path:
    """Собирает папку пакета и возвращает её путь."""
    package = out_root / PACKAGE
    if package.exists():
        shutil.rmtree(package)
    package.mkdir(parents=True)

    for name in FILES:
        shutil.copy2(BASE / name, package / name)
    shutil.copy2(BASE / "README_release.md", package / "README.md")
    shutil.copytree(
        BASE / "families", package / "families",
        ignore=shutil.ignore_patterns("__pycache__"),
    )

    images = sorted((BASE / "images").rglob("*.png"))
    if not images:
        raise SystemExit("нет картинок: сначала запусти generate.py")
    for source in images:
        shrink(source, package / "images" / source.relative_to(BASE / "images"),
               colors)
    return package


def archive(package: Path, zip_path: Path) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()
    return Path(
        shutil.make_archive(
            str(zip_path.with_suffix("")), "zip", root_dir=package.parent,
            base_dir=package.name,
        )
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    package = build(Path(args.out), args.colors)
    size = sum(path.stat().st_size for path in package.rglob("*") if path.is_file())
    print(f"папка: {package} ({size / 1048576:.1f} МБ)")
    if args.zip:
        target = archive(package, Path(args.zip))
        weight = target.stat().st_size / 1048576
        print(f"архив: {target} ({weight:.1f} МБ)")
    return 0


if __name__ == "__main__":
    sys.exit(main())