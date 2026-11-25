"""Сборка заданий №2–10 из распознанных JSON в базу и картинки.

    py -3.13 tasks_process/build_all.py            # собрать
    py -3.13 tasks_process/build_all.py --check    # только проверить

Читает ``tasks_process/source_json/out/batch_*.json``, рисует PNG в
``tasks_process/images/N/N_k.png`` и пишет записи в ``database.db``
(задания №1 не трогает).

Ответы пересчитываются независимо там, где это возможно:
* №4 — Дейкстра по матрице весов;
* №9 — обход в глубину по рёбрам.
Остальные сверяются с ответом из ``fle`` и с ответом, который записал агент.
"""

from __future__ import annotations

import argparse
import heapq
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "task_factory"))

import family_titles  # noqa: E402
import render  # noqa: E402

DB_PATH = HERE / "database.db"
IMAGES = HERE / "images"
OUT_DIR = HERE / "source_json" / "out"
FLE_DB = ROOT / "fle" / "database.db"
OVERRIDES = HERE / "overrides.json"

TITLES_EXTRA = {
    (7, "fragments_path"): "Адрес файла из фрагментов",
}

SKILLS: dict[str, list[tuple[int, float]]] = {
    # №2
    "prefix_decode": [(7, 0.85), (63, 0.6)],
    "count_variants": [(8, 0.8), (63, 0.6)],
    "pick_unique": [(10, 0.8), (8, 0.5)],
    "table_cipher": [(9, 0.8), (10, 0.5)],
    "digit_cipher": [(9, 0.8)],
    "uniform_bits": [(102, 0.8), (10, 0.5)],
    "letters_count": [(10, 0.8)],
    # №3
    "or_true": [(11, 0.8), (66, 0.6)],
    "false_or": [(12, 0.8), (64, 0.6)],
    "false_and": [(12, 0.8), (65, 0.6)],
    "from_set": [(69, 0.8), (13, 0.6)],
    "not_multiple": [(14, 0.8), (13, 0.6)],
    "not_parity": [(14, 0.8), (13, 0.6)],
    "same_digits": [(68, 0.8), (12, 0.6)],
    "bounds_min": [(14, 0.8), (15, 0.6)],
    "bounds_max": [(14, 0.8), (15, 0.6)],
    "all_values": [(15, 0.8)],
    "example": [(15, 0.8), (11, 0.6)],
    # №4
    "table_shortest": [(16, 0.85), (17, 0.6)],
    "table_via": [(16, 0.8), (18, 0.7)],
    "table_avoid": [(16, 0.8), (19, 0.7)],
    "table_mixed": [(16, 0.7), (20, 0.8)],
    "farthest": [(71, 0.8), (72, 0.7)],
    # №5
    "apply": [(23, 0.8)],
    "find_b": [(74, 0.85), (23, 0.6)],
    "min_commands": [(26, 0.85), (23, 0.6)],
    "reverse": [(24, 0.85)],
    "square": [(25, 0.8)],
    "limits": [(27, 0.8)],
    "zero_right": [(94, 0.8)],
    "double": [(93, 0.8)],
    # №6
    "runs": [(86, 0.7), (87, 0.7), (28, 0.6)],
    "parameter": [(31, 0.8), (32, 0.6)],
    "parameter_runs": [(31, 0.7), (86, 0.6)],
    # №7
    "fragments_url": [(37, 0.8), (34, 0.7)],
    "fragments_email": [(33, 0.85)],
    "fragments_ip": [(35, 0.85)],
    "fragments_path": [(36, 0.8), (34, 0.6)],
    # №8
    "disjoint": [(42, 0.8)],
    "pair_union": [(38, 0.85)],
    "recover_pair": [(44, 0.8)],
    "sort_queries": [(46, 0.8)],
    "triple_all": [(40, 0.8)],
    "triple_zero": [(41, 0.8)],
    "formula_four_lines": [(98, 0.8)],
    # №9
    "paths_plain": [(47, 0.85)],
    "paths_through": [(99, 0.85), (51, 0.6)],
    "paths_avoid": [(49, 0.85), (51, 0.6)],
    "paths_mixed": [(100, 0.85), (51, 0.6)],
    # №10
    "convert": [(52, 0.7), (53, 0.6)],
    "compare": [(57, 0.8)],
    "decimal_to_base": [(52, 0.7), (53, 0.6)],
    "digit_sum": [(58, 0.8)],
    "min_base": [(56, 0.8)],
    "octal_to_hex": [(85, 0.85)],
    "binary_ones": [(52, 0.8)],
}


def title_for(task_num: int, family: str) -> str:
    return TITLES_EXTRA.get((task_num, family)) or family_titles.title(task_num, family)


# ------------------------------------------------------- независимая проверка


def count_paths(data: dict) -> int:
    """№9: число путей start -> finish (through/avoid/either)."""
    edges = [tuple(edge[:2]) for edge in data.get("edges") or []]
    start = data.get("start")
    finish = data.get("finish")
    through = data.get("through")
    avoid = data.get("avoid")
    either = set(data.get("either") or [])
    adjacency: dict[str, list[str]] = defaultdict(list)
    for a, b in edges:
        adjacency[a].append(b)

    def walk(node: str, seen: frozenset[str]) -> int:
        if node == avoid:
            return 0
        if node == finish:
            if through is not None and through not in seen:
                return 0
            if either and not (either & seen):
                return 0
            return 1
        total = 0
        for nxt in adjacency[node]:
            if nxt in seen:
                continue
            total += walk(nxt, seen | {nxt})
        return total

    return walk(start, frozenset({start}))


def _best_paths(data: dict) -> tuple[int | None, list[list[int]]]:
    """Кратчайшие простые пути start -> finish (вершины не повторяются)."""
    nodes = list(data.get("nodes") or [])
    matrix = data.get("matrix") or []
    start = data.get("start")
    finish = data.get("finish")
    through = data.get("through")
    avoid = data.get("avoid")
    index = {name: i for i, name in enumerate(nodes)}
    if start not in index or finish not in index:
        return None, []
    best: list = [None, []]

    def walk(node: str, seen: set[str], cost: int, edges: list[int]) -> None:
        if node == finish:
            if through and through not in seen:
                return
            if best[0] is None or cost < best[0]:
                best[0] = cost
                best[1] = [list(edges)]
            elif cost == best[0]:
                best[1].append(list(edges))
            return
        for column, weight in enumerate(matrix[index[node]]):
            other = nodes[column]
            if other == avoid or other in seen or weight in (None, 0, ""):
                continue
            edges.append(int(weight))
            walk(other, seen | {other}, cost + int(weight), edges)
            edges.pop()

    walk(start, {start}, 0, [])
    return best[0], best[1]


def _graph(data: dict):
    nodes = list(data.get("nodes") or [])
    matrix = data.get("matrix") or []
    return nodes, matrix, {name: i for i, name in enumerate(nodes)}


def _dijkstra(data: dict, src: str, dst: str):
    """Кратчайший путь без ограничения на повторный проезд: (цена, рёбра)."""
    nodes, matrix, index = _graph(data)
    avoid = data.get("avoid")
    if src not in index or dst not in index:
        return None, []
    dist = {name: float("inf") for name in nodes}
    prev: dict[str, tuple[str, int]] = {}
    dist[src] = 0
    heap = [(0, src)]
    while heap:
        cost, node = heapq.heappop(heap)
        if cost > dist[node]:
            continue
        if node == dst:
            break
        for column, weight in enumerate(matrix[index[node]]):
            other = nodes[column]
            if other == avoid or weight in (None, 0, ""):
                continue
            new = cost + int(weight)
            if new < dist[other]:
                dist[other] = new
                prev[other] = (node, int(weight))
                heapq.heappush(heap, (new, other))
    if dist[dst] == float("inf"):
        return None, []
    edges: list[int] = []
    node = dst
    while node != src:
        node, weight = prev[node]
        edges.append(weight)
    return int(dist[dst]), edges[::-1]


def shortest_walk(data: dict) -> int | None:
    """№4: кратчайший путь, повторный проезд разрешён (если не сказано иначе)."""
    start = data.get("start")
    finish = data.get("finish")
    through = data.get("through")
    if through and through != data.get("avoid"):
        first, _ = _dijkstra(data, start, through)
        second, _ = _dijkstra(data, through, finish)
        if first is None or second is None:
            return None
        return first + second
    cost, _ = _dijkstra(data, start, finish)
    return cost


def _walk_edges(data: dict) -> list[int]:
    start = data.get("start")
    finish = data.get("finish")
    through = data.get("through")
    if through and through != data.get("avoid"):
        _, first = _dijkstra(data, start, through)
        _, second = _dijkstra(data, through, finish)
        return first + second
    _, edges = _dijkstra(data, start, finish)
    return edges


def shortest_simple(data: dict) -> int | None:
    """№4: кратчайший простой путь (когда каждый пункт можно посетить раз)."""
    cost, _ = _best_paths(data)
    return cost


def segment(data: dict, longest: bool) -> int | None:
    """№4: самый длинный/короткий участок кратчайшего пути."""
    edges = _walk_edges(data)
    if not edges:
        return None
    return max(edges) if longest else min(edges)


def expected_answer(record: dict) -> str | None:
    """Независимый ответ там, где есть решатель."""
    data = record.get("data") or {}
    try:
        if record["task_num"] == 9:
            return str(count_paths(data))
        if record["task_num"] == 4:
            text = statement_of(record)
            if "участка кратчайшего пути" in text:
                longest = "самого длинного" in text or "наибольшую" in text
                value = segment(data, longest)
            elif "только один раз" in text or "не более одного раза" in text:
                value = shortest_simple(data)
            else:
                value = shortest_walk(data)
            return None if value is None else str(value)
    except Exception:  # noqa: BLE001 — сломанные data ловит сборка
        return None
    return None


def statement_of(record: dict) -> str:
    parts = []
    for kind, payload in record.get("blocks") or []:
        if kind in ("text", "raw", "formula"):
            parts.append(str(payload))
        elif kind == "list":
            parts.append("\n".join(str(line) for line in payload or []))
        elif kind == "table":
            table = payload or {}
            header = table.get("header") or []
            if header:
                parts.append(" | ".join(str(cell) for cell in header))
            for row in table.get("rows") or []:
                parts.append(" | ".join(str(cell) for cell in row))
        elif kind == "code":
            parts.append("\n".join((payload or {}).get("lines") or []))
        elif kind == "code_columns":
            for column in (payload or {}).get("columns") or []:
                parts.append("\n".join(column.get("lines") or []))
        elif kind == "graph":
            parts.append("[схема дорог]")
    return "\n\n".join(part for part in parts if part)


# ------------------------------------------------------------------ сборка


def load_records() -> list[dict]:
    records: list[dict] = []
    for path in sorted(OUT_DIR.glob("batch_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for record in data:
            record["_batch"] = path.name
            records.append(record)
    return records


def fle_answers() -> dict[str, str]:
    """Ответы fle с учётом исправлений из overrides.json."""
    connection = sqlite3.connect(f"file:{FLE_DB}?mode=ro", uri=True)
    try:
        answers = {
            image: str(answer).strip()
            for image, answer in connection.execute(
                "SELECT image_path, answer FROM tasks WHERE active = 1"
            )
        }
    finally:
        connection.close()
    if OVERRIDES.exists():
        data = json.loads(OVERRIDES.read_text(encoding="utf-8"))
        for source, item in data.items():
            if "answer" in item:
                answers[source] = str(item["answer"]).strip()
    return answers


def build(check_only: bool = False) -> int:
    if not OUT_DIR.exists() or not any(OUT_DIR.glob("batch_*.json")):
        print("нет распознанных пачек в source_json/out")
        return 1

    records = load_records()
    fle = fle_answers()
    problems: list[str] = []
    by_number: dict[int, list[dict]] = defaultdict(list)
    seen: set[str] = set()

    for record in records:
        source = str(record.get("source") or "")
        tag = f"{record.get('_batch')} {source}"
        if source in seen:
            problems.append(f"{tag}: дубль")
        seen.add(source)
        answer = str(record.get("answer") or "").strip()
        if not answer:
            problems.append(f"{tag}: пустой ответ")
        if source in fle and answer.lower() != fle[source].lower():
            problems.append(f"{tag}: ответ {answer!r} != fle {fle[source]!r}")
        computed = expected_answer(record)
        if computed is not None and computed != answer:
            problems.append(f"{tag}: пересчёт {computed} != ответ {answer}")
        skills = SKILLS.get(str(record.get("family") or ""))
        if not skills:
            problems.append(f"{tag}: нет навыков для {record.get('family')!r}")
        by_number[int(record["task_num"])].append(record)

    if problems:
        print(f"проблем: {len(problems)}")
        for problem in problems[:60]:
            print("  -", problem)
        if len(problems) > 60:
            print(f"  ... и ещё {len(problems) - 60}")
        return 1

    if check_only:
        for number in sorted(by_number):
            print(f"№{number}: {len(by_number[number])}")
        print(f"проверка пройдена: {len(records)} заданий")
        return 0

    for number in sorted(by_number):
        folder = IMAGES / str(number)
        if folder.exists():
            for old in folder.glob(f"{number}_*.png"):
                old.unlink()

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    counters: dict[int, int] = defaultdict(int)
    try:
        ids = [
            row["image_path"]
            for row in connection.execute(
                "SELECT image_path FROM tasks WHERE task_num BETWEEN 2 AND 10"
            )
        ]
        if ids:
            placeholders = ",".join("?" * len(ids))
            connection.execute(
                f"DELETE FROM task_skills WHERE task_id IN ({placeholders})", ids
            )
        connection.execute("DELETE FROM tasks WHERE task_num BETWEEN 2 AND 10")

        for number in sorted(by_number):
            for record in by_number[number]:
                counters[number] += 1
                image_rel = f"{number}/{number}_{counters[number]}.png"
                render.render(record, IMAGES / image_rel, number=number)
                answer = str(record["answer"]).strip()
                family = str(record["family"])
                level = int(record["level"])
                statement = statement_of(record)
                payload = json.dumps(
                    {
                        "blocks": record.get("blocks") or [],
                        "data": record.get("data") or {},
                        "source": record.get("source"),
                    },
                    ensure_ascii=False,
                )
                connection.execute(
                    "INSERT INTO tasks (task_num, image_path, answer, level, "
                    "reference_level, active, family, family_title, statement, "
                    "payload) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                    (
                        number,
                        image_rel,
                        answer,
                        level,
                        level,
                        family,
                        title_for(number, family),
                        statement,
                        payload,
                    ),
                )
                for skill_id, weight in SKILLS[family]:
                    connection.execute(
                        "INSERT OR REPLACE INTO task_skills (task_id, skill_id, weight) "
                        "VALUES (?, ?, ?)",
                        (image_rel, skill_id, weight),
                    )
        connection.executemany(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [
                ("tasks", ",".join(str(n) for n in sorted(by_number))),
                ("count", str(len(records))),
            ],
        )
        connection.commit()
    finally:
        connection.close()

    for number in sorted(counters):
        print(f"  №{number}: {counters[number]} заданий")
    print(f"готово: {len(records)} заданий, база {DB_PATH.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сборка заданий №2–10")
    parser.add_argument("--check", action="store_true")
    return build(check_only=parser.parse_args(argv).check)


if __name__ == "__main__":
    sys.exit(main())