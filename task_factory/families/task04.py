"""Задание №4: формальные описания объектов — графы дорог и таблица весов.

Семейства (подтипы):

* ``table_shortest`` — таблица весов, кратчайший путь A → последний пункт;
* ``table_via``      — путь с обязательным заездом в промежуточный пункт;
* ``table_avoid``    — путь без заезда в указанный пункт;
* ``table_mixed``    — таблица весов, через один пункт и в обход другого;
* ``farthest``       — наиболее удалённые пункты (пара или расстояние).

Все подтипы — только таблица весов: схемы дорог с весами в этом номере
не встречаются.

Граф всегда связный, ответ пересчитывается по рёбрам и весам, а не по тексту.
Минимум длины пути подбирается единственным, иначе набор весов
перегенерируется.
"""

from __future__ import annotations

import heapq
import math
import random

TASK_NUM = 4

#: Навыки задания №4 (см. skills_snapshot.json).
SK_TABLE = 16
SK_VIA = 18
SK_AVOID = 19
SK_MIXED = 20
SK_FARTHEST = 71
SK_FAR_DIST = 72

LETTERS = "ABCDEFG"
MIN_WEIGHT = 2
MAX_WEIGHT = 22
PATH_LIMIT = 60000

# ------------------------------------------------------------------ граф


def _key(a: str, b: str) -> tuple[str, str]:
    """Ключ неориентированного ребра: порядок концов не важен."""
    return (a, b) if a <= b else (b, a)


def _adjacency(edges, directed: bool = False) -> dict:
    """Списки смежности по рёбрам ``(a, b, вес)``."""
    adj: dict = {}
    for edge in edges:
        a, b = edge[0], edge[1]
        weight = edge[2] if len(edge) > 2 else 1
        adj.setdefault(a, []).append((b, weight))
        adj.setdefault(b, [])
        if not directed:
            adj[b].append((a, weight))
    return adj


def _dijkstra(adj: dict, start: str) -> dict:
    """Кратчайшие расстояния от ``start`` до всех пунктов."""
    dist = {node: math.inf for node in adj}
    if start not in dist:
        return dist
    dist[start] = 0
    heap = [(0, start)]
    while heap:
        current, node = heapq.heappop(heap)
        if current > dist[node]:
            continue
        for neighbour, weight in adj[node]:
            candidate = current + weight
            if candidate < dist[neighbour]:
                dist[neighbour] = candidate
                heapq.heappush(heap, (candidate, neighbour))
    return dist


def _simple_paths(adj: dict, start: str, finish: str) -> list | None:
    """Все простые пути (без повторов пунктов); ``None`` — если их слишком много."""
    if start not in adj or finish not in adj:
        return None
    found: list = []
    stack = [(start, (start,), 0)]
    while stack:
        node, path, length = stack.pop()
        if node == finish:
            found.append((path, length))
            if len(found) > PATH_LIMIT:
                return None
            continue
        for neighbour, weight in adj[node]:
            if neighbour in path:
                continue
            stack.append((neighbour, path + (neighbour,), length + weight))
    if len(found) > PATH_LIMIT:
        return None
    return found


def _best_route(adj, start, finish, via=None, avoid=()):
    """Путь минимальной длины с условиями; ``None`` — если минимум не один."""
    routes = _simple_paths(adj, start, finish)
    if not routes:
        return None
    best_length = None
    best_path = None
    ties = 0
    for path, length in routes:
        if via is not None and via not in path:
            continue
        if any(node in path for node in avoid):
            continue
        if best_length is None or length < best_length:
            best_length = length
            best_path = path
            ties = 1
        elif length == best_length:
            ties += 1
    if best_length is None or ties != 1:
        return None
    return best_path, best_length


def _farthest_pair(adj, nodes):
    """Пара пунктов с максимальным кратчайшим расстоянием (единственная)."""
    best = None
    best_pair = None
    ties = 0
    for index, source in enumerate(nodes):
        dist = _dijkstra(adj, source)
        for target in nodes[index + 1:]:
            if target not in dist or math.isinf(dist[target]):
                return None
            if best is None or dist[target] > best:
                best = dist[target]
                best_pair = (source, target)
                ties = 1
            elif dist[target] == best:
                ties += 1
    if best is None or ties != 1:
        return None
    return best_pair, best


# --------------------------------------------------------- генерация графа


def _build_undirected(rng: random.Random, count: int, extra: int):
    """Связный взвешенный граф: остовное дерево плюс несколько хорд."""
    nodes = list(LETTERS[:count])
    edges: dict = {}
    for index in range(1, count):
        parent = nodes[rng.randrange(index)]
        edges[_key(parent, nodes[index])] = rng.randint(MIN_WEIGHT, 18)
    attempts = 0
    while len(edges) < count + extra and attempts < 200:
        attempts += 1
        a, b = rng.sample(nodes, 2)
        if _key(a, b) in edges:
            continue
        edges[_key(a, b)] = rng.randint(MIN_WEIGHT, MAX_WEIGHT)
    return nodes, [[a, b, w] for (a, b), w in edges.items()]


# ------------------------------------------------------------- блоки бланка


def _table_block(nodes, edges):
    """Симметричная таблица весов: диагональ пустая."""
    grid = {a: {b: "" for b in nodes} for a in nodes}
    for edge in edges:
        a, b = edge[0], edge[1]
        weight = edge[2] if len(edge) > 2 else 1
        grid[a][b] = str(weight)
        grid[b][a] = str(weight)
    rows = [[a] + [grid[a][b] for b in nodes] for a in nodes]
    # Диагональ (пункт сам с собой) и левый верхний угол — серые, как на бланке.
    shade = [[index, index + 1] for index in range(len(nodes))]
    return ("table", {
        "header": [""] + list(nodes),
        "rows": rows,
        "shade": shade,
        "shade_corner": True,
    })


TABLE_TAIL = ("Передвигаться можно только по дорогам, протяжённость которых "
              "указана в таблице.")


def _skills(pairs) -> list:
    """Навыки: отсортированы по весу, ведущий первым, веса в 0.50-0.90."""
    ordered = sorted(pairs, key=lambda item: item[1], reverse=True)
    return [(int(skill), round(min(0.90, max(0.50, float(weight))), 2))
            for skill, weight in ordered]


# ------------------------------------------------------------------ семьи


def gen_table_shortest(rng: random.Random) -> dict:
    """Таблица весов: длина кратчайшего пути между крайними пунктами."""
    for _ in range(500):
        count = rng.choice([5, 5, 6, 6, 7])
        nodes, edges = _build_undirected(rng, count, rng.choice([1, 2, 2, 3]))
        adj = _adjacency(edges)
        start, finish = nodes[0], nodes[-1]
        route = _best_route(adj, start, finish)
        if route is None or len(route[0]) < 3:
            continue
        _route, length = route
        blocks = [
            ("text", f"Между населёнными пунктами {', '.join(nodes[:-1])} и "
                     f"{nodes[-1]} построены дороги, протяжённость которых "
                     "(в километрах) приведена в таблице."),
            _table_block(nodes, edges),
            ("text", f"Определите длину кратчайшего пути между пунктами "
                     f"{start} и {finish}. {TABLE_TAIL}"),
        ]
        return {
            "family": "table_shortest",
            "blocks": blocks,
            "answer": str(length),
            "skills": _skills([(SK_TABLE, 0.90)]),
            "data": {
                "kind": "table_shortest",
                "nodes": nodes,
                "edges": edges,
                "start": start,
                "finish": finish,
                "directed": False,
            },
        }
    raise RuntimeError("не удалось построить таблицу с единственным путём")


def gen_table_via(rng: random.Random) -> dict:
    """Таблица весов: путь обязан пройти через промежуточный пункт."""
    for _ in range(500):
        count = rng.choice([5, 6, 6, 7])
        nodes, edges = _build_undirected(rng, count, rng.choice([1, 2, 2]))
        adj = _adjacency(edges)
        start, finish = nodes[0], nodes[-1]
        middle = [node for node in nodes[1:-1]]
        via = rng.choice(middle)
        route = _best_route(adj, start, finish, via=via)
        if route is None or len(route[0]) < 4:
            continue
        _route, length = route
        plain = _best_route(adj, start, finish)
        if plain is None or via in plain[0]:
            continue
        first = _dijkstra(adj, start).get(via)
        second = _dijkstra(adj, via).get(finish)
        if first is None or second is None or first + second != length:
            continue
        blocks = [
            ("text", f"Между населёнными пунктами {', '.join(nodes[:-1])} и "
                     f"{nodes[-1]} построены дороги, протяжённость которых "
                     "(в километрах) приведена в таблице."),
            _table_block(nodes, edges),
            ("text", f"Определите длину кратчайшего пути между пунктами "
                     f"{start} и {finish}, проходящего через пункт {via}. "
                     "Каждый пункт можно посетить только один раз. "
                     f"{TABLE_TAIL}"),
        ]
        return {
            "family": "table_via",
            "blocks": blocks,
            "answer": str(length),
            "skills": _skills([(SK_TABLE, rng.uniform(0.82, 0.90)),
                               (SK_VIA, rng.uniform(0.62, 0.78))]),
            "data": {
                "kind": "table_via",
                "nodes": nodes,
                "edges": edges,
                "start": start,
                "finish": finish,
                "via": via,
                "directed": False,
            },
        }
    raise RuntimeError("не удалось построить путь через пункт")


def gen_table_avoid(rng: random.Random) -> dict:
    """Таблица весов: путь не должен заезжать в указанный пункт."""
    for _ in range(500):
        count = rng.choice([5, 6, 6, 7])
        nodes, edges = _build_undirected(rng, count, rng.choice([1, 2, 2]))
        adj = _adjacency(edges)
        start, finish = nodes[0], nodes[-1]
        avoid = rng.choice(nodes[1:-1])
        route = _best_route(adj, start, finish, avoid=(avoid,))
        if route is None or len(route[0]) < 3:
            continue
        _route, length = route
        plain = _best_route(adj, start, finish)
        if plain is None or avoid not in plain[0]:
            continue
        blocks = [
            ("text", f"Между населёнными пунктами {', '.join(nodes[:-1])} и "
                     f"{nodes[-1]} построены дороги, протяжённость которых "
                     "(в километрах) приведена в таблице."),
            _table_block(nodes, edges),
            ("text", f"Определите длину кратчайшего пути между пунктами "
                     f"{start} и {finish}, не проходящего через пункт {avoid}. "
                     f"{TABLE_TAIL}"),
        ]
        return {
            "family": "table_avoid",
            "blocks": blocks,
            "answer": str(length),
            "skills": _skills([(SK_TABLE, rng.uniform(0.82, 0.90)),
                               (SK_AVOID, rng.uniform(0.60, 0.76))]),
            "data": {
                "kind": "table_avoid",
                "nodes": nodes,
                "edges": edges,
                "start": start,
                "finish": finish,
                "avoid": [avoid],
                "directed": False,
            },
        }
    raise RuntimeError("не удалось построить путь в обход пункта")


def gen_table_mixed(rng: random.Random) -> dict:
    """Таблица весов: путь через один пункт и в обход другого."""
    for _ in range(600):
        count = rng.choice([6, 6, 7, 7])
        nodes, edges = _build_undirected(rng, count, rng.choice([2, 2, 3]))
        adj = _adjacency(edges)
        start, finish = nodes[0], nodes[-1]
        middle = nodes[1:-1]
        if len(middle) < 3:
            continue
        via, avoid = rng.sample(middle, 2)
        route = _best_route(adj, start, finish, via=via, avoid=(avoid,))
        if route is None or len(route[0]) < 4:
            continue
        _route, length = route
        plain = _best_route(adj, start, finish)
        if plain is None or via in plain[0]:
            continue
        first = _dijkstra(adj, start).get(via)
        second = _dijkstra(adj, via).get(finish)
        if first is None or second is None:
            continue
        blocks = [
            ("text", f"Между населёнными пунктами {', '.join(nodes[:-1])} и "
                     f"{nodes[-1]} построены дороги, протяжённость которых "
                     "(в километрах) приведена в таблице."),
            _table_block(nodes, edges),
            ("text", f"Определите длину кратчайшего пути между пунктами "
                     f"{start} и {finish}, проходящего через пункт {via} и не "
                     f"проходящего через пункт {avoid}. Каждый пункт можно "
                     f"посетить только один раз. {TABLE_TAIL}"),
        ]
        return {
            "family": "table_mixed",
            "blocks": blocks,
            "answer": str(length),
            "skills": _skills([(SK_MIXED, rng.uniform(0.82, 0.90)),
                               (SK_VIA, rng.uniform(0.60, 0.74)),
                               (SK_TABLE, rng.uniform(0.55, 0.68))]),
            "data": {
                "kind": "table_mixed",
                "nodes": nodes,
                "edges": edges,
                "start": start,
                "finish": finish,
                "via": via,
                "avoid": [avoid],
                "directed": False,
            },
        }
    raise RuntimeError("не удалось построить путь со смешанным условием")


def gen_farthest(rng: random.Random) -> dict:
    """Наиболее удалённые пункты: пара пунктов или расстояние между ними."""
    for _ in range(500):
        count = rng.choice([5, 5, 6])
        nodes, edges = _build_undirected(rng, count, rng.choice([0, 1, 1, 2]))
        adj = _adjacency(edges)
        found = _farthest_pair(adj, nodes)
        if found is None:
            continue
        (first, second), distance = found
        distance_task = rng.random() < 0.5
        if distance_task:
            question = ("Определите, каково наименьшее расстояние между "
                        "двумя наиболее удалёнными друг от друга пунктами. "
                        "Ответ дайте в километрах.")
            answer = str(distance)
            pairs = [(SK_FAR_DIST, rng.uniform(0.84, 0.90)),
                     (SK_FARTHEST, rng.uniform(0.58, 0.70))]
            kind = "farthest_distance"
        else:
            question = ("Определите, какие два пункта наиболее удалены друг "
                        "от друга. В ответе запишите две буквы без пробелов "
                        "и запятых.")
            answer = f"{first}{second}"
            pairs = [(SK_FARTHEST, rng.uniform(0.84, 0.90)),
                     (SK_FAR_DIST, rng.uniform(0.58, 0.70))]
            kind = "farthest_pair"
        blocks = [
            ("text", f"Между населёнными пунктами {', '.join(nodes[:-1])} и "
                     f"{nodes[-1]} построены дороги, протяжённость которых "
                     "(в километрах) приведена в таблице."),
            _table_block(nodes, edges),
            ("text", f"{question} {TABLE_TAIL}"),
        ]
        return {
            "family": "farthest",
            "blocks": blocks,
            "answer": answer,
            "skills": _skills(pairs),
            "data": {
                "kind": kind,
                "nodes": nodes,
                "edges": edges,
                "directed": False,
            },
        }
    raise RuntimeError("не удалось найти единственную удалённую пару")


# ------------------------------------------------------------- точка входа


def generate(rng: random.Random) -> dict:
    """Случайное задание №4: всегда таблица весов, как на бланке."""
    roll = rng.random()
    if roll < 0.32:
        return gen_table_shortest(rng)
    if roll < 0.52:
        return gen_table_via(rng)
    if roll < 0.70:
        return gen_table_avoid(rng)
    if roll < 0.82:
        return gen_table_mixed(rng)
    return gen_farthest(rng)


def verify(data: dict) -> str:
    """Пересчёт ответа по рёбрам и весам — текст условия не читается."""
    kind = data.get("kind")
    directed = bool(data.get("directed"))
    adj = _adjacency(data.get("edges") or [], directed=directed)
    nodes = list(data.get("nodes") or [])
    start = data.get("start")
    finish = data.get("finish")
    avoid = tuple(data.get("avoid") or ())
    via = data.get("via")

    if kind in ("table_shortest", "farthest_route"):
        route = _best_route(adj, start, finish)
        if route is None:
            raise ValueError("кратчайший путь не определён однозначно")
        return str(route[1])

    if kind in ("table_via",):
        route = _best_route(adj, start, finish, via=via)
        if route is None:
            raise ValueError("путь через пункт не определён")
        return str(route[1])

    if kind == "table_avoid":
        route = _best_route(adj, start, finish, avoid=avoid)
        if route is None:
            raise ValueError("путь в обход пункта не определён")
        return str(route[1])

    if kind == "table_mixed":
        route = _best_route(adj, start, finish, via=via, avoid=avoid)
        if route is None:
            raise ValueError("путь со смешанным условием не определён")
        return str(route[1])

    if kind == "farthest_pair":
        found = _farthest_pair(adj, nodes)
        if found is None:
            raise ValueError("удалённая пара не единственная")
        (first, second), _ = found
        return f"{first}{second}"

    if kind == "farthest_distance":
        found = _farthest_pair(adj, nodes)
        if found is None:
            raise ValueError("удалённая пара не единственная")
        return str(found[1])

    raise ValueError(f"неизвестное задание №4: {kind!r}")
