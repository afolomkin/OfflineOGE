"""Проверка распознанной пачки перед сборкой.

    py -3.13 tasks_process/spec_check.py tasks_process/source_json/out/batch_01.json

Проверяет схему, соответствие исходникам и ответам из fle, структуру блоков
и пробную отрисовку. Возвращает 0, если всё в порядке.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "task_factory"))

import render  # noqa: E402

FAMILIES: dict[int, set[str]] = {
    2: {"prefix_decode", "count_variants", "pick_unique", "table_cipher",
        "digit_cipher", "uniform_bits", "letters_count"},
    3: {"or_true", "false_or", "false_and", "from_set", "not_multiple",
        "not_parity", "same_digits", "bounds_min", "bounds_max", "all_values",
        "example"},
    4: {"table_shortest", "table_via", "table_avoid", "table_mixed", "farthest"},
    5: {"apply", "find_b", "min_commands", "reverse", "square", "limits",
        "zero_right", "double"},
    6: {"runs", "parameter", "parameter_runs"},
    7: {"fragments_url", "fragments_email", "fragments_ip", "fragments_path"},
    8: {"disjoint", "pair_union", "recover_pair", "sort_queries", "triple_all",
        "triple_zero", "formula_four_lines"},
    9: {"paths_plain", "paths_through", "paths_avoid", "paths_mixed"},
    10: {"convert", "compare", "decimal_to_base", "digit_sum", "min_base",
         "octal_to_hex", "binary_ones"},
}

BLOCKS = {"text", "raw", "formula", "table", "list", "code", "code_columns", "graph"}

OVERRIDES_PATH = HERE / "overrides.json"


def load_overrides() -> dict[str, dict]:
    """Правки к fle: верный ответ и/или настоящий номер задания."""
    if not OVERRIDES_PATH.exists():
        return {}
    data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    return {source: dict(item) for source, item in data.items()}


def override_value(overrides: dict[str, dict], source: str, key: str, default=None):
    item = overrides.get(source) or {}
    value = item.get(key, default)
    if key == "answer" and value is not None:
        return str(value).strip()
    return value


def norm(value: str) -> str:
    text = " ".join(str(value or "").split()).strip().lower().replace("ё", "е")
    return text


def check_blocks(record: dict, problems: list[str], tag: str) -> None:
    blocks = record.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        problems.append(f"{tag}: blocks пуст")
        return
    for index, block in enumerate(blocks):
        if not (isinstance(block, list) and len(block) == 2):
            problems.append(f"{tag}: блок {index} не [kind, payload]")
            continue
        kind, payload = block
        if kind not in BLOCKS:
            problems.append(f"{tag}: неизвестный блок {kind!r}")
            continue
        if kind in ("text", "raw", "formula"):
            if not str(payload or "").strip():
                problems.append(f"{tag}: пустой блок {kind}")
        elif kind == "list":
            if not isinstance(payload, list) or not payload:
                problems.append(f"{tag}: list пуст")
        elif kind == "table":
            if not isinstance(payload, dict) or not payload.get("rows"):
                problems.append(f"{tag}: в таблице нет rows")
        elif kind == "code":
            if not isinstance(payload, dict) or not payload.get("lines"):
                problems.append(f"{tag}: в code нет lines")
        elif kind == "code_columns":
            columns = (payload or {}).get("columns") or []
            if len(columns) < 2:
                problems.append(f"{tag}: в code_columns меньше двух колонок")
            for column in columns:
                if not column.get("lines"):
                    problems.append(f"{tag}: пустая колонка кода")
        elif kind == "graph":
            graph = payload or {}
            nodes = graph.get("nodes") or {}
            edges = graph.get("edges") or []
            if len(nodes) < 2:
                problems.append(f"{tag}: в графе меньше двух вершин")
            if not edges:
                problems.append(f"{tag}: в графе нет рёбер")
            coords = {}
            for name, point in nodes.items():
                if not (isinstance(point, (list, tuple)) and len(point) == 2):
                    problems.append(f"{tag}: координаты {name!r} не пара чисел")
                    continue
                x, y = point
                if not (0 <= float(x) <= 640 and 0 <= float(y) <= 320):
                    problems.append(f"{tag}: координаты {name!r} вне области")
                coords[name] = point
            for edge in edges:
                if len(edge) < 2:
                    problems.append(f"{tag}: ребро без второй вершины")
                    continue
                if edge[0] not in coords or edge[1] not in coords:
                    problems.append(f"{tag}: ребро {edge[0]}->{edge[1]} без вершины")
                if edge[0] == edge[1]:
                    problems.append(f"{tag}: петля {edge[0]}")


def check_file(path: Path) -> list[str]:
    problems: list[str] = []
    overrides = load_overrides()
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        return [f"{path.name}: не JSON ({error})"]
    if not isinstance(records, list):
        return [f"{path.name}: ожидался массив"]

    input_path = path.parent.parent / "in" / path.name
    expected = {}
    if input_path.exists():
        for item in json.loads(input_path.read_text(encoding="utf-8")):
            expected[item["image"]] = item

    seen = set()
    out_dir = Path(tempfile.mkdtemp(prefix="speccheck_"))
    for index, record in enumerate(records):
        tag = f"{path.name}[{index}] {record.get('source', '?')}"
        source = str(record.get("source") or "")
        task_num = record.get("task_num")
        if not source:
            problems.append(f"{tag}: нет source")
        if source in seen:
            problems.append(f"{tag}: повтор source")
        seen.add(source)
        if not isinstance(task_num, int) or not 2 <= task_num <= 10:
            problems.append(f"{tag}: task_num должен быть 2..10")
        else:
            if not source.startswith(f"{task_num}/") and override_value(overrides, source, "task_num") != task_num:
                problems.append(f"{tag}: task_num не совпадает с папкой")
        want = FAMILIES.get(task_num)
        if want is not None and record.get("family") not in want:
            problems.append(f"{tag}: семейство {record.get('family')!r} не для №{task_num}")
        if not isinstance(record.get("level"), int) or not 0 <= record["level"] <= 2:
            problems.append(f"{tag}: level должен быть 0..2")
        answer = str(record.get("answer") or "").strip()
        if not answer:
            problems.append(f"{tag}: пустой answer")
        if source in expected:
            want_answer = override_value(overrides, source, "answer", expected[source]["answer"])
            if norm(answer) != norm(want_answer):
                problems.append(
                    f"{tag}: ответ {answer!r} != {want_answer!r}"
                )
        check_blocks(record, problems, tag)
        try:
            render.render(record, out_dir / f"{index}.png", number=int(task_num or 1))
        except Exception as error:  # noqa: BLE001 — падение отрисовки это проблема
            problems.append(f"{tag}: не рисуется ({error})")

    if expected and seen != set(expected):
        missing = sorted(set(expected) - seen)
        extra = sorted(seen - set(expected))
        if missing:
            problems.append(f"{path.name}: не хватает {len(missing)} заданий: {missing[:5]}")
        if extra:
            problems.append(f"{path.name}: лишние source: {extra[:5]}")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if not args:
        print("укажите JSON-файлы пачек")
        return 2
    total = 0
    for arg in args:
        path = Path(arg)
        problems = check_file(path)
        total += len(problems)
        if problems:
            print(f"{path.name}: проблем {len(problems)}")
            for problem in problems[:40]:
                print("  -", problem)
            if len(problems) > 40:
                print(f"  ... и ещё {len(problems) - 40}")
        else:
            print(f"{path.name}: OK")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())