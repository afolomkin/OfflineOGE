"""Пилот: пересборка одного задания №9 (схема дорог) из fle/9/3001_9.jpg.

Запуск:
    py -3.13 tasks_process/pilot/task09.py

Делает три вещи:
1. собирает бланк в стиле task_factory (text + graph);
2. независимо считает ответ (число путей A -> K через Г) обходом в глубину;
3. рисует PNG и прогоняет самопроверку структуры графа.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FACTORY = ROOT.parent / "task_factory"
sys.path.insert(0, str(FACTORY))
sys.path.insert(0, str(ROOT))

import core  # noqa: E402
import graphx  # noqa: E402

core.draw_graph = graphx.draw_graph

TASK_NUM = 9
OUT_IMAGE = ROOT / "images" / str(TASK_NUM) / f"{TASK_NUM}_1.png"
OUT_SPEC = HERE / "task09_spec.json"

#: Рёбра, прочитанные с картинки fle/9/3001_9.jpg (стрелка = направление).
EDGES = [
    ("A", "Б"),
    ("A", "В"),
    ("A", "Г"),
    ("A", "Д"),
    ("Б", "Е"),
    ("Б", "В"),
    ("В", "Г"),
    ("В", "К"),
    ("Г", "К"),
    ("Г", "Ж"),
    ("Д", "Г"),
    ("Д", "Ж"),
    ("Е", "К"),
    ("Ж", "К"),
]

#: Координаты внутри области графа (подобраны под исходную картинку).
NODES = {
    "A": (55, 120),
    "Б": (165, 32),
    "В": (205, 72),
    "Г": (215, 122),
    "Д": (145, 200),
    "Е": (440, 32),
    "Ж": (365, 200),
    "К": (555, 122),
}

TEXT = (
    "На рисунке — схема дорог, связывающих населённые пункты Самарской области "
    "А, Б, В, Г, Д, Е, Ж и К. По каждой дороге можно двигаться только в одном "
    "направлении, указанном стрелкой.\n"
    "Сколько существует различных путей из пункта А в пункт К, проходящих "
    "через пункт Г?"
)


def graph_payload() -> dict:
    return {
        "nodes": NODES,
        "edges": [[a, b, ""] for a, b in EDGES],
        "width": 600,
        "height": 240,
        "directed": True,
        "label_offsets": {"Д": [0, 15], "Ж": [0, 15]},
    }


def spec() -> dict:
    return {
        "blocks": [
            ("text", TEXT),
            ("graph", graph_payload()),
        ],
        "answer": "",
    }


def build_adjacency() -> dict[str, list[str]]:
    adjacency: dict[str, list[str]] = {name: [] for name in NODES}
    for a, b in EDGES:
        adjacency[a].append(b)
    return adjacency


def count_paths(start: str, finish: str, through: str | None = None) -> int:
    """Число простых путей start -> finish (и, если задан, проходящих через through)."""
    adjacency = build_adjacency()

    def walk(node: str, visited: tuple[str, ...]) -> int:
        if node == finish:
            return 1 if (through is None or through in visited) else 0
        total = 0
        for nxt in adjacency[node]:
            if nxt in visited:
                raise ValueError(f"цикл в графе: {' -> '.join(visited + (nxt,))}")
            total += walk(nxt, visited + (nxt,))
        return total

    return walk(start, (start,))


def check() -> None:
    """Структурные проверки: все концы рёбер существуют, граф ацикличен."""
    names = set(NODES)
    for a, b in EDGES:
        assert a in names and b in names, f"ребро {a}->{b} ссылается на неизвестную вершину"
    assert len(set(map(tuple, EDGES))) == len(EDGES), "есть повторяющиеся рёбра"
    assert not any(a == b for a, b in EDGES), "есть петля"
    count_paths("A", "К", "Г")  # заодно проверяет отсутствие циклов
    # достижимость: из А должен быть путь в К
    assert count_paths("A", "К") > 0, "из А нет пути в К"


def main() -> int:
    check()
    answer_through = count_paths("A", "К", "Г")
    answer_all = count_paths("A", "К")
    assert answer_through == 8, f"ожидалось 8, пересчёт дал {answer_through}"

    task = spec()
    task["answer"] = str(answer_through)
    task["data"] = {
        "nodes": list(NODES),
        "edges": [list(edge) for edge in EDGES],
        "start": "A",
        "finish": "К",
        "through": "Г",
    }

    core.render(task, OUT_IMAGE, number=TASK_NUM)
    OUT_SPEC.write_text(
        json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"вершин: {len(NODES)}, рёбер: {len(EDGES)}")
    print(f"всего путей А -> К: {answer_all}")
    print(f"путей через Г: {answer_through} (ответ)")
    print(f"картинка: {OUT_IMAGE.relative_to(ROOT)}")
    print(f"спека:    {OUT_SPEC.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())