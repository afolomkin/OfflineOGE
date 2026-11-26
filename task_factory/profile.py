"""Профиль эталонной базы и сверка с тем, что сгенерировала фабрика.

Отвечает на вопрос «каких подтипов не хватает, а каких слишком много»
без ручной выверки: считает гистограмму по подтипам и уровням в боевой
базе и в базе фабрики, показывает расхождение в процентных пунктах.

Боевая база открывается ТОЛЬКО на чтение (``mode=ro``), ничего не пишет.

Запуск::

    python task_factory/profile.py --task 1
    python task_factory/profile.py                 # все номера
    python task_factory/profile.py --task 1 --reference ../fle/database.db
"""

from __future__ import annotations

import argparse
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
REFERENCE_DB = PROJECT / "fle" / "database.db"
GENERATED_DB = ROOT / "tasks_generated.db"

#: Подтипы задания №1 -> навыки-маркеры из справочника ``skills``.
#: Навыки 3, 4, 59, 60, 61 — вспомогательные, подтип не определяют.
MARKERS: dict[int, dict[str, set[int]]] = {
    1: {
        "вычеркнуть слово": {2},
        "объём статьи": {1, 5},
        "обратная задача": {62},
    },
}

#: Русские подписи семейств фабрики для №1.
FAMILY_LABELS = {
    "word_removal": "вычеркнуть слово",
    "volume": "объём статьи",
    "reverse": "обратная задача",
}


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def load_reference(task_num: int, db_path: Path) -> list[dict]:
    """Задания-эталоны: ``active=0``, вместе с навыками и их весами."""
    connection = _connect(db_path)
    try:
        rows = connection.execute(
            "SELECT image_path, answer, level FROM tasks "
            "WHERE active = 0 AND image_path LIKE ?",
            (f"{task_num}/%",),
        ).fetchall()
        skills: dict[str, list[tuple[int, float]]] = defaultdict(list)
        names: dict[int, str] = {}
        for row in connection.execute(
            "SELECT ts.task_id, ts.skill_id, ts.weight, s.skill_name "
            "FROM task_skills ts JOIN skills s ON s.skill_id = ts.skill_id"
        ):
            skills[row["task_id"]].append((row["skill_id"], row["weight"]))
            names[row["skill_id"]] = row["skill_name"]
    finally:
        connection.close()

    result = []
    for row in rows:
        pairs = sorted(skills.get(row["image_path"], []), key=lambda p: -p[1])
        result.append(
            {
                "task_id": row["image_path"],
                "level": int(row["level"]),
                "skills": pairs,
                "names": names,
            }
        )
    return result


def load_generated(task_num: int, db_path: Path) -> list[dict]:
    """Задания фабрики: семейство и уровень."""
    connection = _connect(db_path)
    try:
        rows = connection.execute(
            "SELECT image_path, family, level FROM tasks WHERE task_num = ?",
            (task_num,),
        ).fetchall()
    finally:
        connection.close()
    return [
        {
            "task_id": row["image_path"],
            "level": int(row["level"]),
            "family": row["family"],
        }
        for row in rows
    ]


def subtype_of(task_num: int, task: dict) -> str:
    """Подтип задания по навыкам-маркерам, иначе по навыку с макс. весом."""
    markers = MARKERS.get(task_num)
    ids = {skill_id for skill_id, _ in task.get("skills") or []}
    if markers:
        for label, marker_ids in markers.items():
            if ids & marker_ids:
                return label
        return "прочее"
    if task.get("family"):
        return FAMILY_LABELS.get(task["family"], task["family"])
    pairs = task.get("skills") or []
    if not pairs:
        return "без навыков"
    skill_id = pairs[0][0]
    return f"{skill_id} {task['names'].get(skill_id, '?')[:40]}"


def share(counter: Counter, total: int) -> str:
    if not total:
        return "—"
    return f"{counter} ({100 * counter / total:.1f}%)"


def delta(reference: int, generated: int, total_ref: int, total_gen: int) -> str:
    if not total_ref or not total_gen:
        return "—"
    diff = 100 * generated / total_gen - 100 * reference / total_ref
    sign = "+" if diff >= 0 else "−"
    return f"{sign}{abs(diff):.1f} п.п."


def report(task_num: int, reference: list[dict], generated: list[dict]) -> bool:
    """Печатает таблицу расхождений. Возвращает True, если всё сошлось."""
    total_ref, total_gen = len(reference), len(generated)
    print(f"\n=== Задание №{task_num} ===")
    print(f"эталон: {total_ref} заданий (active=0) | фабрика: {total_gen}")

    ref_by: dict[str, Counter] = defaultdict(Counter)
    gen_by: dict[str, Counter] = defaultdict(Counter)
    for task in reference:
        ref_by[subtype_of(task_num, task)][task["level"]] += 1
    for task in generated:
        gen_by[subtype_of(task_num, task)][task["level"]] += 1

    labels = sorted(
        set(ref_by) | set(gen_by),
        key=lambda name: -(sum(ref_by[name].values()) + sum(gen_by[name].values())),
    )
    print("\nподтип")
    print(f"  {'':<22}{'эталон':>16}{'фабрика':>16}{'дельта':>12}")
    ok = True
    for label in labels:
        ref_n = sum(ref_by[label].values())
        gen_n = sum(gen_by[label].values())
        mark = "" if abs(ref_n / total_ref - gen_n / max(total_gen, 1)) < 0.02 else "  <--"
        ok = ok and not mark
        print(
            f"  {label[:22]:<22}{share(ref_n, total_ref):>16}"
            f"{share(gen_n, total_gen):>16}{delta(ref_n, gen_n, total_ref, total_gen):>12}{mark}"
        )

    print("\nуровень")
    for level in sorted({t["level"] for t in reference} | {t["level"] for t in generated}):
        ref_n = sum(c[level] for c in ref_by.values())
        gen_n = sum(c[level] for c in gen_by.values())
        print(
            f"  L{level:<21}{share(ref_n, total_ref):>16}"
            f"{share(gen_n, total_gen):>16}{delta(ref_n, gen_n, total_ref, total_gen):>12}"
        )

    print("\nподтип × уровень (эталон -> фабрика)")
    for label in labels:
        pairs = []
        for level in sorted(set(ref_by[label]) | set(gen_by[label])):
            pairs.append(f"L{level}: {ref_by[label][level]} -> {gen_by[label][level]}")
        print(f"  {label[:22]:<22}{', '.join(pairs)}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Профиль эталонной базы")
    parser.add_argument("--task", type=int, action="append", help="номер задания")
    parser.add_argument("--reference", type=Path, default=REFERENCE_DB)
    parser.add_argument("--generated", type=Path, default=GENERATED_DB)
    args = parser.parse_args(argv)

    for path in (args.reference, args.generated):
        if not path.is_file():
            print(f"нет базы: {path}")
            return 2

    tasks = args.task or [1]
    all_ok = True
    for task_num in tasks:
        all_ok &= report(
            task_num,
            load_reference(task_num, args.reference),
            load_generated(task_num, args.generated),
        )
    print("\nрасхождений нет" if all_ok else "\nесть расхождения (отмечены <--)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
