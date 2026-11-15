"""Задание №9: подсчёт путей в ориентированном ациклическом графе."""

from __future__ import annotations

import random

TASK_NUM = 9

#: Буквы для названий городов: слева направо, как на бланке (без Ё и И).
LETTERS = ("А", "Б", "В", "Г", "Д", "Е", "Ж", "К", "Л", "М", "Н")
GRAPH_WIDTH = 800


def _build_graph(rng: random.Random) -> dict:
    """Собирает случайную схему: 3-5 слоёв, 1-3 вершины в слое."""
    for _ in range(600):
        layer_count = rng.choice([3, 4, 4, 5, 5, 6])
        inner = layer_count - 2
        sizes = [rng.choice([1, 1, 2, 2, 3]) for _ in range(inner)]
        node_total = 2 + sum(sizes)
        if not 5 <= node_total <= 10:
            continue

        layers: list[list[int]] = [[0]]
        number = 1
        for size in sizes:
            layers.append(list(range(number, number + size)))
            number += size
        target = number
        layers.append([target])

        edges: set[tuple[int, int]] = set()
        for level in range(1, len(layers)):
            parents = layers[level - 1]
            for node in layers[level]:
                take = min(len(parents), rng.choice([1, 1, 2, 2, 3]))
                for parent in rng.sample(parents, take):
                    edges.add((parent, node))
        for level in range(len(layers) - 1):
            for node in layers[level]:
                if not any(start == node for start, _ in edges):
                    edges.add((node, rng.choice(layers[level + 1])))

        # Добавляем дальние переходы через несколько слоёв: диаграммы получают
        # разные веера и диагонали, а не только одинаковые соседние «ряды».
        for level in range(len(layers) - 2):
            for node in layers[level]:
                for destination_level in range(level + 2, len(layers)):
                    if rng.random() < 0.18:
                        edges.add((node, rng.choice(layers[destination_level])))

        parents_of: dict[int, list[int]] = {
            node: [] for layer in layers for node in layer
        }
        children_of: dict[int, list[int]] = {
            node: [] for layer in layers for node in layer
        }
        for start, end in sorted(edges):
            parents_of[end].append(start)
            children_of[start].append(end)

        def center(node: int, place: dict[int, int],
                   relatives: list[int]) -> float:
            if not relatives:
                return 0.0
            return sum(place.get(item, 0) for item in relatives) / len(relatives)

        for _ in range(4):
            for level in range(1, len(layers)):
                place = {node: index for index, node in enumerate(layers[level - 1])}
                layers[level].sort(
                    key=lambda node: center(node, place, parents_of[node])
                )
            for level in range(len(layers) - 2, -1, -1):
                place = {node: index for index, node in enumerate(layers[level + 1])}
                layers[level].sort(
                    key=lambda node: center(node, place, children_of[node])
                )

        _untangle(layers, edges, rng)

        names = list(LETTERS[:node_total])
        name_of = {
            node: names[index]
            for index, node in enumerate(
                node for layer in layers for node in layer
            )
        }
        named_layers = [[name_of[node] for node in layer] for layer in layers]
        order = [node for layer in named_layers for node in layer]
        named_edges = [(name_of[start], name_of[end]) for start, end in sorted(edges)]
        position = {node: index for index, node in enumerate(order)}
        named_edges.sort(key=lambda edge: (position[edge[0]], position[edge[1]]))

        probe = {
            "order": order,
            "edges": named_edges,
            "source": "А",
            "target": names[-1],
            "through": [],
            "avoid": [],
        }
        total_paths = _count_paths(probe)
        if not 2 <= total_paths <= 30:
            continue
        # Высота под свободную раскладку: запас под случайные высоты и зазоры.
        widest = max(len(layer) for layer in named_layers)
        height = max(230, 62 * (widest - 1) + 160)
        return {
            "order": order,
            "edges": named_edges,
            "layers": named_layers,
            "source": "А",
            "target": names[-1],
            "height": height,
        }
    raise RuntimeError("не удалось собрать схему с подходящим числом путей")


def _crossings(layers: list[list[int]], edges: set[tuple[int, int]]) -> int:
    """Считает пересечения дорог при текущем порядке вершин в слоях."""
    place = {
        node: (level, index)
        for level, layer in enumerate(layers)
        for index, node in enumerate(layer)
    }
    segments = [(place[start], place[end]) for start, end in edges]
    total = 0
    for first in range(len(segments)):
        (level_a, index_a), (level_b, index_b) = segments[first]
        for second in range(first + 1, len(segments)):
            (level_c, index_c), (level_d, index_d) = segments[second]
            if level_a != level_c or level_b != level_d:
                continue
            if (index_a - index_c) * (index_b - index_d) < 0:
                total += 1
    return total


def _untangle(layers: list[list[int]], edges: set[tuple[int, int]],
              rng: random.Random) -> None:
    """Переставляет соседей в слоях, пока не останется лишних пересечений."""
    best = _crossings(layers, edges)
    for _ in range(60):
        if best == 0:
            return
        level = rng.randrange(1, len(layers) - 1)
        if len(layers[level]) < 2:
            continue
        index = rng.randrange(len(layers[level]) - 1)
        layers[level][index], layers[level][index + 1] = (
            layers[level][index + 1],
            layers[level][index],
        )
        current = _crossings(layers, edges)
        if current < best:
            best = current
        else:
            layers[level][index], layers[level][index + 1] = (
                layers[level][index + 1],
                layers[level][index],
            )


def _layout(layers: list[list[str]], edges: list[tuple[str, str]],
            rng: random.Random, height: int, radius: int) -> dict:
    """Раскладывает вершины свободно: слои слева направо, высоты вразнобой.

    Порядок вершин в слоях уже сглажен, поэтому вершины получают случайные
    высоты с соблюдением зазора, а затем подъём по пересечениям и наложениям
    доводит картинку до читаемой. Именно случайные высоты дают то разнообразие
    схем, которого не бывает при равномерной сетке.
    """
    aspect_step = (GRAPH_WIDTH - 110) / max(1, len(layers) - 1)
    top, bottom = 34 + radius, height - 34 - radius
    positions: dict[str, tuple[float, float]] = {}
    for level, layer in enumerate(layers):
        base_x = 55 + level * aspect_step
        if len(layer) == 1:
            heights = [rng.uniform(top, bottom)]
        else:
            # Сначала случайные вертикальные слоты, затем раздвижка до зазора:
            # рисунок неровный, но кружки никогда не слипаются.
            gap = 2 * radius + 14
            slots = [
                top + index * (bottom - top) / (len(layer) - 1)
                for index in range(len(layer))
            ]
            heights = sorted(value + rng.uniform(-22, 22) for value in slots)
            for index in range(1, len(heights)):
                heights[index] = max(heights[index], heights[index - 1] + gap)
            overflow = heights[-1] - bottom
            if overflow > 0:
                heights = [value - overflow for value in heights]
                for index in range(1, len(heights)):
                    heights[index] = max(
                        heights[index], heights[index - 1] + gap
                    )
            heights = [min(bottom, max(top, value)) for value in heights]
            rng.shuffle(heights)
        for node, node_y in zip(layer, heights):
            node_x = base_x + rng.uniform(-14, 14)
            if level == 0:
                node_x = 55
            elif level == len(layers) - 1:
                node_x = 55 + (len(layers) - 1) * aspect_step
            positions[node] = (node_x, node_y)

    _polish(positions, edges, layers, rng, top, bottom, radius)
    return {
        node: (int(round(x)), int(round(y)))
        for node, (x, y) in positions.items()
    }


def _score(positions: dict, edges, radius: int) -> float:
    """Штраф картинки: пересечения дорог, наложения и слишком тесные пары."""
    penalty = 0.0
    names = list(positions)
    for index, first in enumerate(names):
        ax, ay = positions[first]
        for second in names[index + 1:]:
            bx, by = positions[second]
            distance = ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5
            if distance < 2 * radius + 10:
                penalty += (2 * radius + 10 - distance) * 4
    for index, (start_a, end_a) in enumerate(edges):
        ax, ay = positions[start_a]
        bx, by = positions[end_a]
        for start_b, end_b in edges[index + 1:]:
            if start_a in (start_b, end_b) or end_a in (start_b, end_b):
                continue
            cx, cy = positions[start_b]
            dx, dy = positions[end_b]
            if _segments_cross(ax, ay, bx, by, cx, cy, dx, dy):
                penalty += 10
    for start, end in edges:
        ax, ay = positions[start]
        bx, by = positions[end]
        for node, (nx, ny) in positions.items():
            if node in (start, end):
                continue
            if _point_segment_distance(nx, ny, ax, ay, bx, by) < radius + 8:
                penalty += 12
    return penalty


def _segments_cross(ax, ay, bx, by, cx, cy, dx, dy) -> bool:
    """Пересекаются ли отрезки AB и CD (без учёта касаний в концах)."""
    def side(px, py, qx, qy, rx, ry):
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    first = side(ax, ay, bx, by, cx, cy)
    second = side(ax, ay, bx, by, dx, dy)
    third = side(cx, cy, dx, dy, ax, ay)
    fourth = side(cx, cy, dx, dy, bx, by)
    return first * second < 0 and third * fourth < 0


def _point_segment_distance(px, py, ax, ay, bx, by) -> float:
    """Расстояние от точки до отрезка AB."""
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = ((px - ax) * dx + (py - ay) * dy) / length_sq
    t = max(0.0, min(1.0, t))
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def _polish(positions: dict, edges, layers, rng: random.Random,
            top: float, bottom: float, radius: int) -> None:
    """Подъём по штрафу: меняет высоты местами, пока картинка не станет чистой."""
    best = _score(positions, edges, radius)
    gap = 2 * radius + 12
    for _ in range(500):
        if best == 0:
            return
        level = rng.randrange(len(layers))
        layer = layers[level]
        if len(layer) < 2:
            continue
        first, second = rng.sample(layer, 2)
        (ax, ay), (bx, by) = positions[first], positions[second]
        positions[first], positions[second] = (ax, by), (bx, ay)
        # Порядок внутри слоя не должен ломать зазоры — проверяем и откатываем.
        heights = sorted(positions[node][1] for node in layer)
        if not all(
            heights[index + 1] - heights[index] >= gap
            for index in range(len(heights) - 1)
        ):
            positions[first], positions[second] = (ax, ay), (bx, by)
            continue
        current = _score(positions, edges, radius)
        if current <= best:
            best = current
        else:
            positions[first], positions[second] = (ax, ay), (bx, by)


def _count_paths(data: dict) -> int:
    """Считает пути динамически, учитывая запретные и обязательные города."""
    order = list(data["order"])
    edges = data["edges"]
    source = data["source"]
    target = data["target"]
    through = frozenset(data.get("through") or [])
    avoid = set(data.get("avoid") or [])
    known = set(order)
    if not through <= known or not avoid <= known:
        raise ValueError("условие ссылается на неизвестную вершину")
    if source in avoid or target in avoid:
        return 0
    if source in through or target in through:
        raise ValueError("обязательный город не может быть началом или концом")

    positions = {node: index for index, node in enumerate(order)}
    states: dict[tuple[str, frozenset[str]], int] = {(source, frozenset()): 1}
    outgoing: dict[str, list[str]] = {node: [] for node in order}
    for start, end in edges:
        if start not in outgoing or end not in outgoing:
            raise ValueError("ребро ссылается на неизвестную вершину")
        if positions[start] >= positions[end]:
            raise ValueError("граф должен быть ациклическим по заданному порядку")
        outgoing[start].append(end)

    for node in order:
        if node in avoid:
            continue
        current = [(state, count) for state, count in states.items()
                   if state[0] == node]
        for (at, visited), count in current:
            for next_node in outgoing[at]:
                if next_node in avoid:
                    continue
                next_visited = visited | ({next_node} & through)
                key = (next_node, frozenset(next_visited))
                states[key] = states.get(key, 0) + count

    return sum(
        count for (node, visited), count in states.items()
        if node == target and through <= visited
    )


def _choose_condition(rng: random.Random, data: dict) -> dict:
    """Подбирает города условия так, чтобы ответ не оказался нулевым."""
    kind = data["kind"]
    if kind == "plain":
        return data
    middle = list(data["order"][1:-1])
    variants: list[tuple[int, list[str], list[str]]] = []
    loose: list[tuple[int, list[str], list[str]]] = []
    plain_count = _count_paths(dict(data, through=[], avoid=[]))
    if kind == "avoid":
        for node in middle:
            probe = dict(data, through=[], avoid=[node])
            count = _count_paths(probe)
            if count > 0:
                loose.append((count, [], [node]))
                if count < plain_count:
                    variants.append((count, [], [node]))
    elif kind == "through":
        for node in middle:
            probe = dict(data, through=[node], avoid=[])
            count = _count_paths(probe)
            if count > 0:
                loose.append((count, [node], []))
                if count < plain_count:
                    variants.append((count, [node], []))
    else:
        for through in middle:
            through_probe = dict(data, through=[through], avoid=[])
            through_count = _count_paths(through_probe)
            for avoid in middle:
                if through == avoid:
                    continue
                probe = dict(data, through=[through], avoid=[avoid])
                count = _count_paths(probe)
                if count > 0:
                    loose.append((count, [through], [avoid]))
                    if count < through_count:
                        variants.append((count, [through], [avoid]))
    if not variants:
        variants = loose
    if not variants:
        raise RuntimeError("не удалось подобрать условие с ненулевым ответом")
    variants.sort(key=lambda item: item[0], reverse=True)
    _, through, avoid = rng.choice(variants[:min(3, len(variants))])
    data["through"] = through
    data["avoid"] = avoid
    return data


def _skills(rng: random.Random, kind: str) -> list[tuple[int, float]]:
    """Выбирает навыки задания и веса в допустимом диапазоне."""
    primary = {"plain": 47, "avoid": 49, "through": 99, "mixed": 100}[kind]
    candidates = [primary, 51]
    if kind == "plain":
        candidates.append(101)
    rng.shuffle(candidates)
    selected = candidates[:rng.randint(1, len(candidates))]
    if primary not in selected:
        selected[-1] = primary
    return [
        (skill_id, round(rng.uniform(0.5, 0.9), 2))
        for skill_id in selected
    ]


def generate(rng: random.Random) -> dict:
    """Создаёт задание на подсчёт путей одного из четырёх типов."""
    for _ in range(200):
        kind = rng.choices(
            ["plain", "avoid", "through", "mixed"],
            weights=[0.25, 0.25, 0.25, 0.25],
            k=1,
        )[0]
        graph = _build_graph(rng)
        data = {
            "kind": kind,
            "order": graph["order"],
            "edges": graph["edges"],
            "source": graph["source"],
            "target": graph["target"],
            "through": [],
            "avoid": [],
        }
        try:
            data = _choose_condition(rng, data)
        except RuntimeError:
            continue
        answer = _count_paths(data)
        if answer <= 0:
            continue

        route = f"из города {data['source']} в город {data['target']}"
        if kind == "plain":
            question = f"Сколько существует различных путей {route}?"
        elif kind == "avoid":
            question = (f"Сколько существует различных путей {route}, "
                        f"не проходящих через город {data['avoid'][0]}?")
        elif kind == "through":
            question = (f"Сколько существует различных путей {route}, "
                        f"проходящих через город {data['through'][0]}?")
        else:
            question = (f"Сколько существует различных путей {route}, "
                        f"проходящих через город {data['through'][0]} и не "
                        f"проходящих через город {data['avoid'][0]}?")
        blocks = [
            ("text", "На рисунке — схема дорог, связывающих города. По каждой "
                     "дороге можно двигаться только в одном направлении, "
                     "указанном стрелкой."),
            ("graph", {
                "nodes": _layout(
                    graph["layers"], graph["edges"], rng,
                    graph["height"], radius=18,
                ),
                "edges": graph["edges"],
                "width": GRAPH_WIDTH,
                "height": graph["height"],
                "radius": 18,
                "directed": True,
            }),
            ("text", question),
        ]
        return {
            "family": f"paths_{kind}",
            "blocks": blocks,
            "answer": str(answer),
            "skills": _skills(rng, kind),
            "data": data,
            # Для банка важно, чтобы не повторялась сама схема, а не только
            # формулировка условия: ключ дедупликации — вершины и рёбра.
            "scheme": {"order": graph["order"], "edges": graph["edges"]},
        }
    raise RuntimeError("не удалось собрать задание №9")


def verify(data: dict) -> str:
    """Пересчитывает число путей по рёбрам и условиям из данных задания."""
    if data.get("kind") not in {"plain", "avoid", "through", "mixed"}:
        raise ValueError(f"неизвестный вариант задания №9: {data.get('kind')!r}")
    return str(_count_paths(data))
