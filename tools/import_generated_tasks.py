#!/usr/bin/env python3
"""Перенос сгенерированных заданий ``task_factory`` в рабочую базу ``fle/``.

Источник: ``task_factory/tasks_generated.db`` (таблицы ``tasks``,
``task_skills``, ``skills``) и файлы ``task_factory/images/<N>/<N>_<k>.png``.
Цель: ``fle/database.db`` и папки ``fle/<N>/``.

Что делает импорт:

* запоминает границу старых заданий (``max(id)`` до первой вставки) и
  выключает их (``active = 0``), содержимое строк не трогает;
* копирует картинки в ``fle/<N>/``; если файл с таким именем уже есть в
  папке, копия получает имя ``auto_<N>_<k>.png`` (режим ``--rename-mode
  basename`` дополнительно переименовывает и при совпадении базового имени с
  другим расширением, например ``1_1.jpg``); имя отражается в ``image_path``;
* добавляет новые строки в ``tasks`` и связи в ``task_skills``;
* всё в одной транзакции, повторный запуск не создаёт дублей.

Запуск::

    python tools/import_generated_tasks.py --dry-run
    python tools/import_generated_tasks.py
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from dataclasses import dataclass, field

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SOURCE_DB = os.path.join(REPO_ROOT, "task_factory", "tasks_generated.db")
DEFAULT_IMAGES = os.path.join(REPO_ROOT, "task_factory", "images")
DEFAULT_TARGET_DB = os.path.join(REPO_ROOT, "fle", "database.db")
DEFAULT_TARGET_IMAGES = os.path.join(REPO_ROOT, "fle")

REQUIRED_TARGET_TABLES = ("tasks", "task_skills", "skills")


class ImportError_(RuntimeError):
    """Ошибка импорта с человекочитаемым сообщением."""


@dataclass
class ImportReport:
    boundary: int = -1
    deactivated: int = 0
    source_tasks: int = 0
    source_missing_files: list[str] = field(default_factory=list)
    already_present: int = 0
    inserted: int = 0
    images_copied: int = 0
    images_present: int = 0
    images_renamed: int = 0
    renamed_examples: list[tuple[str, str]] = field(default_factory=list)
    skills_added: int = 0
    skills_updated: int = 0
    skills_skipped: int = 0
    skipped_pairs: list[tuple[str, int]] = field(default_factory=list)
    source_skill_rows: int = 0
    dry_run: bool = False

    def render(self) -> str:
        lines = ["--- import report ---"]
        if self.dry_run:
            lines.append("mode: DRY RUN (изменения не записаны)")
        lines.append(f"boundary (max id до вставки): {self.boundary}")
        lines.append(f"deactivated (active=0): {self.deactivated}")
        lines.append(f"source tasks: {self.source_tasks}")
        lines.append(f"source images missing: {len(self.source_missing_files)}")
        lines.append(f"already present (skip): {self.already_present}")
        lines.append(f"inserted tasks: {self.inserted}")
        lines.append(f"images copied: {self.images_copied}")
        lines.append(f"images already on disk: {self.images_present}")
        lines.append(f"images renamed (basename conflict): {self.images_renamed}")
        if self.renamed_examples:
            preview = ", ".join(f"{src} -> {dst}" for src, dst in self.renamed_examples[:5])
            lines.append(f"  examples: {preview}")
        lines.append(f"source skill rows: {self.source_skill_rows}")
        lines.append(f"task_skills added: {self.skills_added}")
        lines.append(f"task_skills updated: {self.skills_updated}")
        lines.append(f"task_skills skipped (unknown skill): {self.skills_skipped}")
        if self.skipped_pairs:
            preview = ", ".join(f"{task}#{skill}" for task, skill in self.skipped_pairs[:10])
            lines.append(f"  examples: {preview}")
            if len(self.skipped_pairs) > 10:
                lines.append(f"  ... ещё {len(self.skipped_pairs) - 10}")
        lines.append("---------------------")
        return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Импорт сгенерированных заданий task_factory в рабочую базу fle/."
    )
    parser.add_argument("--source-db", default=DEFAULT_SOURCE_DB,
                        help="база источника (по умолчанию task_factory/tasks_generated.db)")
    parser.add_argument("--images", default=DEFAULT_IMAGES,
                        help="каталог картинок источника (по умолчанию task_factory/images)")
    parser.add_argument("--target-db", default=DEFAULT_TARGET_DB,
                        help="целевая база (по умолчанию fle/database.db)")
    parser.add_argument("--target-images", default=DEFAULT_TARGET_IMAGES,
                        help="каталог данных, куда копируются папки N (по умолчанию fle)")
    parser.add_argument("--dry-run", action="store_true",
                        help="посчитать и показать план, ничего не записывая")
    parser.add_argument(
        "--rename-mode",
        choices=("exact", "basename"),
        default="exact",
        help=(
            "когда переименовывать файл в auto_<N>_<k>.png: "
            "exact — только если файл с таким именем уже лежит в папке "
            "(по умолчанию); basename — ещё и при совпадении базового имени "
            "с другим расширением (например 1_1.jpg рядом с 1_1.png)"
        ),
    )
    return parser.parse_args(argv)


def open_readonly(path: str) -> sqlite3.Connection:
    if not os.path.isfile(path):
        raise ImportError_(f"нет файла базы: {path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def open_target(path: str) -> sqlite3.Connection:
    if not os.path.isfile(path):
        raise ImportError_(f"нет файла целевой базы: {path}")
    conn = sqlite3.connect(path, timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    present = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    missing = [name for name in REQUIRED_TARGET_TABLES if name not in present]
    if missing:
        conn.close()
        raise ImportError_(f"в целевой базе нет таблиц: {', '.join(missing)}")
    return conn


def load_source_tasks(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT image_path, answer, level, reference_level FROM tasks ORDER BY image_path"
    ).fetchall()
    return [
        {
            "image_path": normalize_rel(row["image_path"]),
            "answer": row["answer"] if row["answer"] is not None else "",
            "level": int(row["level"] or 0),
        }
        for row in rows
    ]


def load_source_skills(conn: sqlite3.Connection) -> dict[str, list[tuple[int, float]]]:
    result: dict[str, list[tuple[int, float]]] = {}
    for row in conn.execute(
        "SELECT task_id, skill_id, weight FROM task_skills ORDER BY task_id, skill_id"
    ):
        result.setdefault(normalize_rel(row["task_id"]), []).append(
            (int(row["skill_id"]), float(row["weight"]))
        )
    return result


def normalize_rel(path) -> str:
    return str(path).strip().replace("\\", "/").lstrip("/")


def split_rel(rel_path: str) -> tuple[str, str]:
    folder, _, filename = rel_path.partition("/")
    return folder, filename


def scan_folder_basenames(target_images: str, folder: str) -> set[str]:
    """Базовые имена файлов папки в нижнем регистре (все расширения)."""
    directory = os.path.join(target_images, folder)
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        return set()
    return {os.path.splitext(name)[0].lower() for name in names}


def choose_image_path(
    target_images: str,
    folder: str,
    filename: str,
    db_paths: set[str],
    reserved: set[str],
    rename_mode: str = "exact",
) -> tuple[str, bool]:
    """Куда положить файл и было ли имя переименовано.

    ``db_paths`` — пути, уже присутствующие в ``tasks`` (или занятые в этом
    прогоне): совпадение означает «задание уже импортировано», такой путь
    переиспользуется. ``reserved`` — базовые имена файлов, лежащих в папке
    (нужны для ``rename_mode="basename"``).

    ``rename_mode="exact"`` — переименовываем только когда файл с таким
    именем реально существует (перезапись была бы настоящей).
    ``rename_mode="basename"`` — переименовываем и при совпадении базового
    имени с другим расширением (``1_1.jpg`` рядом с ``1_1.png``).
    """
    stem = os.path.splitext(filename)[0]
    plain_name = f"{stem}.png"
    plain = f"{folder}/{plain_name}"
    auto_name = f"auto_{stem}.png"
    auto = f"{folder}/{auto_name}"

    # Идемпотентность: строку уже вставлял этот же скрипт раньше.
    if plain in db_paths:
        return plain, False
    if auto in db_paths:
        return auto, True

    plain_abs = os.path.join(target_images, folder, plain_name)
    conflict = os.path.exists(plain_abs) or plain in db_paths
    if rename_mode == "basename" and stem.lower() in reserved:
        conflict = True
    if not conflict:
        return plain, False

    auto_abs = os.path.join(target_images, folder, auto_name)
    if not os.path.exists(auto_abs) and auto not in db_paths:
        return auto, True

    suffix = 2
    while True:
        name = f"auto_{stem}_{suffix}.png"
        candidate = f"{folder}/{name}"
        if not os.path.exists(os.path.join(target_images, folder, name)) and candidate not in db_paths:
            return candidate, True
        suffix += 1


def import_tasks(args: argparse.Namespace) -> ImportReport:
    report = ImportReport(dry_run=bool(args.dry_run))
    source = open_readonly(args.source_db)
    target = open_target(args.target_db)
    try:
        source_tasks = load_source_tasks(source)
        source_skills = load_source_skills(source)
        report.source_tasks = len(source_tasks)
        report.source_skill_rows = sum(len(v) for v in source_skills.values())
        valid_skill_ids = {
            int(row["skill_id"]) for row in target.execute("SELECT skill_id FROM skills")
        }
        db_paths = {
            normalize_rel(row["image_path"]) for row in target.execute("SELECT image_path FROM tasks")
        }
        existing_rows = [
            (int(row["id"]), normalize_rel(row["image_path"]))
            for row in target.execute("SELECT id, image_path FROM tasks")
        ]

        # --- планирование путей и копий -------------------------------
        plan: list[tuple[dict, str, bool]] = []
        reserved_by_folder: dict[str, set[str]] = {}
        for task in source_tasks:
            folder, filename = split_rel(task["image_path"])
            physical = os.path.join(args.images, folder, filename)
            if not os.path.isfile(physical):
                report.source_missing_files.append(task["image_path"])
                continue
            if folder not in reserved_by_folder:
                reserved_by_folder[folder] = scan_folder_basenames(args.target_images, folder)
            dest_rel, renamed = choose_image_path(
                args.target_images,
                folder,
                filename,
                db_paths,
                reserved_by_folder[folder],
                args.rename_mode,
            )
            if renamed:
                report.images_renamed += 1
                if len(report.renamed_examples) < 5:
                    report.renamed_examples.append((task["image_path"], dest_rel))
            plan.append((task, dest_rel, renamed))
            db_paths.add(dest_rel)
            reserved_by_folder[folder].add(os.path.splitext(dest_rel.partition("/")[2])[0].lower())

        # Граница старых заданий: максимальный id среди строк, которые этот
        # импорт не приносит. На первом прогоне это все существующие строки,
        # на повторном — те же самые (id новых всегда больше: AUTOINCREMENT).
        if not plan:
            raise ImportError_(
                "нечего импортировать: в источнике нет заданий с картинками на диске"
            )
        import_paths = {dest_rel for _task, dest_rel, _renamed in plan}
        boundary = max(
            (row_id for row_id, path in existing_rows if path not in import_paths),
            default=-1,
        )
        report.boundary = boundary

        # --- файлы ----------------------------------------------------
        for task, dest_rel, _renamed in plan:
            dest_abs = os.path.join(args.target_images, *dest_rel.split("/"))
            if os.path.exists(dest_abs):
                report.images_present += 1
                continue
            if args.dry_run:
                report.images_copied += 1
                continue
            os.makedirs(os.path.dirname(dest_abs), exist_ok=True)
            src_abs = os.path.join(args.images, *task["image_path"].split("/"))
            shutil.copy2(src_abs, dest_abs)
            report.images_copied += 1

        # --- база -----------------------------------------------------
        target.execute("BEGIN IMMEDIATE")
        try:
            deactivated = target.execute(
                "UPDATE tasks SET active = 0 WHERE id <= ? AND COALESCE(active, 1) <> 0",
                (boundary,),
            ).rowcount
            report.deactivated = max(0, deactivated)

            for task, dest_rel, _renamed in plan:
                exists = target.execute(
                    "SELECT id FROM tasks WHERE image_path = ?", (dest_rel,)
                ).fetchone()
                if exists is not None:
                    report.already_present += 1
                    continue
                target.execute(
                    "INSERT INTO tasks (image_path, answer, level, reference_level, active) "
                    "VALUES (?, ?, ?, ?, 1)",
                    (dest_rel, task["answer"], task["level"], task["level"]),
                )
                report.inserted += 1

            # навыки: и для новых, и для уже импортированных строк (догоняем
            # пропущенное повторным прогоном)
            for task, dest_rel, _renamed in plan:
                pairs = source_skills.get(task["image_path"], [])
                for skill_id, weight in pairs:
                    if skill_id not in valid_skill_ids:
                        report.skills_skipped += 1
                        if len(report.skipped_pairs) < 10:
                            report.skipped_pairs.append((dest_rel, skill_id))
                        continue
                    before = target.execute(
                        "SELECT weight FROM task_skills WHERE task_id = ? AND skill_id = ?",
                        (dest_rel, skill_id),
                    ).fetchone()
                    if before is None:
                        target.execute(
                            "INSERT INTO task_skills (task_id, skill_id, weight) VALUES (?, ?, ?)",
                            (dest_rel, skill_id, weight),
                        )
                        report.skills_added += 1
                    elif abs(float(before["weight"]) - weight) > 1e-9:
                        target.execute(
                            "UPDATE task_skills SET weight = ? WHERE task_id = ? AND skill_id = ?",
                            (weight, dest_rel, skill_id),
                        )
                        report.skills_updated += 1

            if args.dry_run:
                target.execute("ROLLBACK")
            else:
                target.execute("COMMIT")
        except Exception:
            target.execute("ROLLBACK")
            raise
    finally:
        source.close()
        target.close()
    return report


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = import_tasks(args)
    except ImportError_ as exc:
        print(f"ошибка: {exc}", file=sys.stderr)
        return 2
    except sqlite3.Error as exc:
        print(f"ошибка SQLite, транзакция откатана: {exc}", file=sys.stderr)
        return 3
    print(report.render())
    return 0


if __name__ == "__main__":
    sys.exit(main())