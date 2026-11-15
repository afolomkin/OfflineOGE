"""Задание №8: поисковые запросы и формула включений-исключений."""

from __future__ import annotations

import random

TASK_NUM = 8

SK_TWO = 38
SK_THREE = 40
SK_THREE_ZERO = 41
SK_DISJOINT = 42
SK_RECOVER = 44
SK_DIAGRAM = 45
SK_SORT = 46
SK_EULER = 78
SK_INCLUSION = 97
SK_FOUR_LINES = 98

WORDS = [
    "слон", "муха", "кит", "дельфин", "берёза", "клён", "Пушкин",
    "Лермонтов", "шахматы", "теннис", "чай", "кофе", "Сербия",
    "Хорватия", "робот", "планета", "рыбак", "рыбка", "лиса", "волк",
]


def _skills(rng: random.Random, *skill_ids: int) -> list[tuple[int, float]]:
    """Назначает 1–3 навыка с весами из рабочего диапазона."""
    chosen = list(dict.fromkeys(skill_ids))[:3]
    return [(skill_id, round(rng.uniform(0.5, 0.9), 2))
            for skill_id in chosen]


def _names(rng: random.Random, count: int) -> list[str]:
    """Выбирает разные слова для поисковых запросов."""
    picked = rng.sample(WORDS, count)
    return [word[0].upper() + word[1:] for word in picked]


def _table(rows: list[list[str]]) -> tuple[str, dict]:
    return "table", {"header": ["Запрос", "Страниц"], "rows": rows}


def _pair_counts(rng: random.Random) -> tuple[int, int, int]:
    """Возвращает согласованные мощности A, B и их пересечения."""
    only_a = rng.randint(35, 180)
    only_b = rng.randint(35, 180)
    both = rng.randint(15, 90)
    return only_a + both, only_b + both, both


def _triple_counts(
    rng: random.Random, *, triple: bool = True, disjoint: bool = False
) -> dict[str, int]:
    """Формирует мощности трёх множеств из непересекающихся областей."""
    if disjoint:
        atoms = [rng.randint(35, 150) for _ in range(3)] + [0, 0, 0, 0]
    else:
        atoms = [rng.randint(25, 130) for _ in range(7)]
        if not triple:
            atoms[6] = 0
    a, b, c, ab, ac, bc, abc = atoms
    return {
        "a": a + ab + ac + abc,
        "b": b + ab + bc + abc,
        "c": c + ac + bc + abc,
        "ab": ab + abc,
        "ac": ac + abc,
        "bc": bc + abc,
        "abc": abc,
    }


def _triple_rows(names: list[str], counts: dict[str, int]) -> list[list[str]]:
    """Строит таблицу мощностей множеств и их пересечений."""
    a, b, c = names
    return [
        [a, str(counts["a"])],
        [b, str(counts["b"])],
        [c, str(counts["c"])],
        [f"{a} & {b}", str(counts["ab"])],
        [f"{a} & {c}", str(counts["ac"])],
        [f"{b} & {c}", str(counts["bc"])],
        [f"{a} & {b} & {c}", str(counts["abc"])],
    ]


def _triple_union(counts: dict[str, int]) -> int:
    """Считает объединение трёх множеств включениями-исключениями."""
    return (counts["a"] + counts["b"] + counts["c"]
            - counts["ab"] - counts["ac"] - counts["bc"]
            + counts["abc"])


def _generate_pair(rng: random.Random, recover: bool = False) -> dict:
    """Создаёт задачу по двум запросам: объединение или пересечение."""
    name_a, name_b = _names(rng, 2)
    pages_a, pages_b, overlap = _pair_counts(rng)
    union = pages_a + pages_b - overlap
    if recover:
        rows = [
            [f"{name_a}", str(pages_a)],
            [f"{name_b}", str(pages_b)],
            [f"{name_a} | {name_b}", str(union)],
        ]
        prompt = (f"Сколько страниц найдено по запросу {name_a} & {name_b}?")
        kind = "recover_pair"
        answer = overlap
        skills = _skills(rng, SK_RECOVER, SK_TWO, SK_INCLUSION)
    else:
        rows = [
            [f"{name_a}", str(pages_a)],
            [f"{name_b}", str(pages_b)],
            [f"{name_a} & {name_b}", str(overlap)],
        ]
        prompt = f"Сколько страниц найдено по запросу {name_a} | {name_b}?"
        kind = "pair_union"
        answer = union
        skills = _skills(rng, SK_TWO, SK_INCLUSION)
    blocks = [
        ("text", "Все запросы выполнялись одновременно; состав страниц не менялся."),
        _table(rows),
        ("text", prompt),
    ]
    return {
        "family": kind,
        "blocks": blocks,
        "answer": str(answer),
        "skills": skills,
        "data": {
            "kind": kind,
            "a": pages_a,
            "b": pages_b,
            "ab": overlap,
            "union": union,
        },
    }


def _generate_triple(rng: random.Random, variant: str) -> dict:
    """Создаёт задачу на объединение трёх множеств."""
    names = _names(rng, 3)
    counts = _triple_counts(
        rng,
        triple=variant == "triple_all",
        disjoint=variant == "disjoint",
    )
    union = _triple_union(counts)
    rows = _triple_rows(names, counts)
    if variant == "triple_all":
        prompt = "Сколько страниц найдено хотя бы по одному из трёх запросов?"
        skills = _skills(rng, SK_THREE, SK_INCLUSION, SK_EULER)
    elif variant == "triple_zero":
        prompt = "Сколько страниц найдено хотя бы по одному из трёх запросов?"
        skills = _skills(rng, SK_THREE_ZERO, SK_INCLUSION, SK_EULER)
    else:
        prompt = "Сколько страниц найдено хотя бы по одному из трёх запросов?"
        skills = _skills(rng, SK_DISJOINT, SK_EULER)
    blocks = [
        ("text", "Даны количества страниц для запросов и их пересечений."),
        _table(rows),
        ("text", prompt),
    ]
    return {
        "family": variant,
        "blocks": blocks,
        "answer": str(union),
        "skills": skills,
        "data": {"kind": variant, **counts},
    }


def _generate_formula(rng: random.Random) -> dict:
    """Создаёт задачу на запрос вида (A | B) & C."""
    names = _names(rng, 3)
    counts = _triple_counts(rng, triple=True)
    a, b, c = names
    answer = counts["ac"] + counts["bc"] - counts["abc"]
    blocks = [
        ("text", "В таблице указаны количества страниц для запросов."),
        _table(_triple_rows(names, counts)),
        ("formula", f"({a} | {b}) & {c}"),
        ("text", "Сколько страниц найдено по этому запросу?"),
    ]
    return {
        "family": "formula_four_lines",
        "blocks": blocks,
        "answer": str(answer),
        "skills": _skills(rng, SK_FOUR_LINES, SK_INCLUSION, SK_EULER),
        "data": {"kind": "formula_intersection", **counts},
    }


def _generate_sort(rng: random.Random) -> dict:
    """Создаёт задачу на сортировку четырёх запросов по числу страниц."""
    names = _names(rng, 2)
    for _ in range(100):
        a, b, ab = _pair_counts(rng)
        values = [a, b, a + b - ab, ab]
        if len(set(values)) == len(values):
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать разные количества страниц")
    queries = [names[0], names[1], f"{names[0]} | {names[1]}",
               f"{names[0]} & {names[1]}"]
    order = sorted(range(4), key=lambda index: values[index])
    rows = [[f"{index + 1}. {query}", str(values[index])]
            for index, query in enumerate(queries)]
    blocks = [
        ("text", "Запросы пронумерованы. Расположите их по возрастанию "
                  "количества найденных страниц."),
        _table(rows),
        ("text", "Запишите в ответе последовательность номеров запросов."),
    ]
    return {
        "family": "sort_queries",
        "blocks": blocks,
        "answer": "".join(str(index + 1) for index in order),
        "skills": _skills(rng, SK_SORT, SK_TWO),
        "data": {
            "kind": "sort_queries",
            "a": a,
            "b": b,
            "ab": ab,
            "order": order,
        },
    }


def generate(rng: random.Random) -> dict:
    """Генерирует один из вариантов задания №8."""
    choice = rng.random()
    if choice < 0.22:
        return _generate_pair(rng)
    if choice < 0.38:
        return _generate_pair(rng, recover=True)
    if choice < 0.56:
        return _generate_triple(rng, "triple_all")
    if choice < 0.68:
        return _generate_triple(rng, "triple_zero")
    if choice < 0.77:
        return _generate_triple(rng, "disjoint")
    if choice < 0.89:
        return _generate_formula(rng)
    return _generate_sort(rng)


def verify(data: dict) -> str:
    """Пересчитывает ответ по мощностям множеств включениями-исключениями."""
    kind = data.get("kind")
    if kind == "pair_union":
        return str(int(data["a"]) + int(data["b"]) - int(data["ab"]))
    if kind == "recover_pair":
        overlap = int(data["a"]) + int(data["b"]) - int(data["union"])
        return str(overlap)
    if kind in {"triple_all", "triple_zero", "disjoint"}:
        return str(_triple_union({key: int(data[key]) for key in
                                  ("a", "b", "c", "ab", "ac", "bc", "abc")}))
    if kind == "formula_intersection":
        result = int(data["ac"]) + int(data["bc"]) - int(data["abc"])
        return str(result)
    if kind == "sort_queries":
        values = [int(data["a"]), int(data["b"]),
                  int(data["a"]) + int(data["b"]) - int(data["ab"]),
                  int(data["ab"])]
        order = sorted(range(4), key=lambda index: values[index])
        return "".join(str(index + 1) for index in order)
    raise ValueError(f"неизвестное задание №8: {kind!r}")
