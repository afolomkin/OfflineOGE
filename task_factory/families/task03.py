"""Задание №3: логические высказывания о целых числах.

Условие записывается формулой с операциями И, ИЛИ, НЕ, сравнениями и
проверками кратности. Ответ — единственное целое число: наименьшее,
наибольшее или единственное подходящее из перечисленных.

Подтипы: два ограничения подряд, НЕ с чётностью, НЕ с кратностью, ИЛИ,
отрезок с ложным условием, одинаковые цифры, выбор из набора чисел,
пример единственного решения.
"""

from __future__ import annotations

import random

TASK_NUM = 3

#: Идентификаторы навыков задания №3 из снапшота.
SK_TRUE = 11
SK_FALSE = 12
SK_NOT = 13
SK_EXTREME = 14
SK_COMPLEX = 15
SK_FALSE_OR = 64
SK_FALSE_AND = 65
SK_TRUE_OR = 66
SK_TRUE_AND = 67
SK_SAME = 68
SK_SET = 69
SK_SEVERAL = 70

#: Область перебора для ответов без явного отрезка.
DOMAIN_LOW = -400
DOMAIN_HIGH = 5000

LEAD_MIN_TRUE = (
    "Напишите наименьшее целое число X, для которого истинно высказывание:"
)
LEAD_MAX_TRUE = (
    "Напишите наибольшее целое число X, для которого истинно высказывание:"
)
LEAD_MIN_FALSE = (
    "Напишите наименьшее целое число X, для которого ложно высказывание:"
)
LEAD_SEGMENT_MAX_FALSE = (
    "Среди целых чисел, принадлежащих отрезку [{a}; {b}], найдите наибольшее "
    "число X, для которого ложно высказывание:"
)
LEAD_SEGMENT_MAX_TRUE = (
    "Среди целых чисел, принадлежащих отрезку [{a}; {b}], найдите наибольшее "
    "число X, для которого истинно высказывание:"
)
LEAD_EXAMPLE = (
    "Приведите пример двузначного натурального числа X, для которого истинно "
    "высказывание:"
)
LEAD_FROM_SET = (
    "Среди чисел {numbers} найдите число X, для которого истинно высказывание:"
)
LEAD_ALL = (
    "Укажите все целые числа X от {a} до {b} включительно, для которых "
    "истинно высказывание:"
)


# ------------------------------------------------------------ примитивы


def ge(value: int) -> dict:
    """Условие X ≥ value."""
    return {"op": "ge", "value": int(value)}


def le(value: int) -> dict:
    """Условие X ≤ value."""
    return {"op": "le", "value": int(value)}


def gt(value: int) -> dict:
    """Условие X > value."""
    return {"op": "gt", "value": int(value)}


def lt(value: int) -> dict:
    """Условие X < value."""
    return {"op": "lt", "value": int(value)}


def mult(value: int) -> dict:
    """Условие «X кратно value»."""
    return {"op": "mult", "value": int(value)}


def odd() -> dict:
    """Условие «X нечётное»."""
    return {"op": "odd"}


def even() -> dict:
    """Условие «X чётное»."""
    return {"op": "even"}


def two_digit() -> dict:
    """Условие «X двузначное»."""
    return {"op": "two_digit"}


def same() -> dict:
    """Условие «в записи X только одинаковые цифры»."""
    return {"op": "same"}


def not_(item: dict) -> dict:
    """Отрицание условия."""
    return {"op": "not", "item": item}


def and_(*items: dict) -> dict:
    """Конъюнкция условий."""
    return {"op": "and", "items": list(items)}


def or_(*items: dict) -> dict:
    """Дизъюнкция условий."""
    return {"op": "or", "items": list(items)}


# --------------------------------------------------------- вычисление


def holds(cond: dict, x: int) -> bool:
    """Истинность высказывания cond на конкретном числе x."""
    op = cond["op"]
    if op == "and":
        return all(holds(item, x) for item in cond["items"])
    if op == "or":
        return any(holds(item, x) for item in cond["items"])
    if op == "not":
        return not holds(cond["item"], x)
    if op == "ge":
        return x >= cond["value"]
    if op == "le":
        return x <= cond["value"]
    if op == "gt":
        return x > cond["value"]
    if op == "lt":
        return x < cond["value"]
    if op == "mult":
        return x % cond["value"] == 0
    if op == "odd":
        return x % 2 == 1
    if op == "even":
        return x % 2 == 0
    if op == "two_digit":
        return 10 <= abs(x) <= 99
    if op == "same":
        return len(set(str(abs(x)))) == 1
    raise ValueError(f"неизвестная операция: {op!r}")


def _atom(cond: dict) -> str:
    """Текст простого условия в скобках."""
    op = cond["op"]
    value = cond.get("value")
    if op == "ge":
        return f"X ≥ {value}"
    if op == "le":
        return f"X ≤ {value}"
    if op == "gt":
        return f"X > {value}"
    if op == "lt":
        return f"X < {value}"
    if op == "mult":
        return f"X кратно {value}"
    if op == "odd":
        return "X нечётное"
    if op == "even":
        return "X чётное"
    if op == "two_digit":
        return "X двузначное"
    if op == "same":
        return "в записи числа X только одинаковые цифры"
    raise ValueError(f"неизвестное условие: {op!r}")


def render(cond: dict) -> str:
    """Формула высказывания по-русски, как её печатают в бланке."""
    op = cond["op"]
    if op == "and":
        return _join_and(cond["items"])
    if op == "or":
        return " ИЛИ ".join(render(item) for item in cond["items"])
    if op == "not":
        inner = cond["item"]
        text = render(inner)
        if inner["op"] in ("and", "or"):
            return f"НЕ ({text})"
        return f"НЕ {text}"
    return f"({_atom(cond)})"


def _join_and(items: list[dict]) -> str:
    """Склеивает конъюнкцию без лишних вложенных скобок.

    В бланке условия читаются одной строкой: «(X > 5) И (X < 9) И НЕ (X чётное)».
    Вложенная пара «(A И B) И C» выглядит нетипично, поэтому вложенные
    конъюнкции разворачиваются в плоский список.
    """
    flat: list[dict] = []
    for item in items:
        if item["op"] == "and":
            flat.extend(item["items"])
        else:
            flat.append(item)
    return " И ".join(render(item) for item in flat)


def _solve(data: dict) -> int:
    """Перебором находит ответ задания по одному только data."""
    want = bool(data["want"])
    cond = data["cond"]
    if data.get("candidates"):
        numbers = [int(value) for value in data["candidates"]]
        hits = [x for x in numbers if holds(cond, x) == want]
        if len(hits) != 1:
            raise ValueError(f"подходящих чисел {len(hits)}, а нужно одно")
        return int(hits[0])
    low, high = int(data["low"]), int(data["high"])
    hits = [x for x in range(low, high + 1) if holds(cond, x) == want]
    if not hits:
        raise ValueError("в области поиска нет решений")
    target = data["target"]
    if target == "min":
        return int(hits[0])
    if target == "max":
        return int(hits[-1])
    if target == "all":
        if len(hits) < 2:
            raise ValueError(f"подходящих чисел {len(hits)}, нужно не меньше двух")
        return " ".join(str(x) for x in hits)
    if len(hits) != 1:
        raise ValueError(f"решений {len(hits)}, а нужно ровно одно")
    return int(hits[0])


def _skills(pairs: list[tuple[int, float]]) -> list[tuple[int, float]]:
    """Навыки задания: тяжёлый первым, всего не больше трёх."""
    pairs = sorted(pairs, key=lambda item: item[1], reverse=True)[:3]
    return [(int(skill_id), round(float(weight), 2))
            for skill_id, weight in pairs]


def _finish(kind, cond, want, target, lead, pairs, *, low=None, high=None,
            candidates=None):
    """Собирает спецификацию бланка и сам считает ответ перебором."""
    data = {
        "kind": kind,
        "cond": cond,
        "want": bool(want),
        "target": target,
        "low": DOMAIN_LOW if low is None else int(low),
        "high": DOMAIN_HIGH if high is None else int(high),
    }
    if candidates:
        data["candidates"] = [int(value) for value in candidates]
    answer = _solve(data)
    if low is None and target == "min" and answer - data["low"] < 3:
        raise ValueError("ответ упёрся в нижнюю границу перебора")
    if high is None and target == "max" and data["high"] - answer < 3:
        raise ValueError("ответ упёрся в верхнюю границу перебора")
    blocks = [("text", lead), ("formula", render(cond))]
    return {
        "family": kind,
        "blocks": blocks,
        "answer": str(answer),
        "skills": _skills(pairs),
        "data": data,
    }


# ------------------------------------------------------------ подтипы


def gen_bounds_min(rng: random.Random) -> dict:
    """Два неравенства подряд: наименьшее истинное — нижняя граница."""
    a = rng.randint(24, 96)
    b = a + rng.randint(4, 28)
    cond = and_(ge(a), le(b))
    return _finish(
        "bounds_min", cond, True, "min", LEAD_MIN_TRUE,
        [(SK_EXTREME, 0.88), (SK_TRUE_AND, 0.62)],
    )


def gen_bounds_max(rng: random.Random) -> dict:
    """Кратность внутри отрезка: наибольшее истинное — последнее кратное."""
    step = rng.choice([2, 3, 4, 5, 7, 9])
    top = step * rng.randint(9, 38)
    b = top + rng.randint(0, step - 1)
    a = max(11, top - step * rng.randint(1, 4))
    cond = and_(ge(a), le(b), mult(step))
    return _finish(
        "bounds_max", cond, True, "max", LEAD_MAX_TRUE,
        [(SK_EXTREME, 0.86), (SK_COMPLEX, 0.68), (SK_TRUE_AND, 0.55)],
    )


def gen_false_or(rng: random.Random) -> dict:
    """Ложное ИЛИ: остаётся отрезок, наименьшее число — его начало."""
    a = rng.randint(18, 88)
    b = a + rng.randint(4, 24)
    cond = or_(lt(a), gt(b))
    return _finish(
        "false_or", cond, False, "min", LEAD_MIN_FALSE,
        [(SK_FALSE_OR, 0.88), (SK_FALSE, 0.60), (SK_COMPLEX, 0.50)],
    )


def gen_false_and(rng: random.Random) -> dict:
    """Ложное И на отрезке: наибольшее — правый конец, он не подходит."""
    a = rng.randint(20, 70)
    b = a + rng.randint(12, 34)
    c = a + rng.randint(1, 4)
    steps = [step for step in (3, 5, 7, 9, 11) if b % step]
    step = rng.choice(steps)
    cond = and_(gt(c), mult(step))
    lead = LEAD_SEGMENT_MAX_FALSE.format(a=a, b=b)
    return _finish(
        "false_and", cond, False, "max", lead,
        [(SK_FALSE_AND, 0.88), (SK_FALSE, 0.58)],
        low=a, high=b,
    )


def gen_not_parity(rng: random.Random) -> dict:
    """НЕ перед сравнением плюс чётность: наименьшее подходящее."""
    a = rng.randint(12, 80)
    cond = and_(not_(lt(a)), odd())
    return _finish(
        "not_parity", cond, True, "min", LEAD_MIN_TRUE,
        [(SK_NOT, 0.88), (SK_COMPLEX, 0.64), (SK_EXTREME, 0.52)],
    )


def gen_not_multiple(rng: random.Random) -> dict:
    """Два НЕ: не меньше границы и не кратно числу."""
    a = rng.randint(20, 90)
    step = rng.choice([3, 4, 6, 7, 9])
    cond = and_(not_(lt(a)), not_(mult(step)))
    return _finish(
        "not_multiple", cond, True, "min", LEAD_MIN_TRUE,
        [(SK_NOT, 0.86), (SK_EXTREME, 0.70), (SK_COMPLEX, 0.55)],
    )


def gen_same_digits(rng: random.Random) -> dict:
    """Одинаковые цифры в записи числа плюс НЕ перед сравнением."""
    a = rng.randint(120, 890)
    cond = and_(not_(lt(a)), same())
    return _finish(
        "same_digits", cond, True, "min", LEAD_MIN_TRUE,
        [(SK_SAME, 0.88), (SK_NOT, 0.62), (SK_EXTREME, 0.50)],
    )


def gen_from_set(rng: random.Random) -> dict:
    """Выбор из перечисленных чисел: подходит ровно одно."""
    c = rng.randint(20, 45)
    step = rng.choice([3, 4, 5, 7])
    target = step * (c // step + rng.randint(2, 4))
    others: list[int] = []
    for _ in range(400):
        if len(others) >= 4:
            break
        cand = rng.randint(c - 26, c + 40)
        if cand < 10 or cand == target or cand in others:
            continue
        if cand > c and cand % step == 0:
            continue
        others.append(cand)
    if len(others) < 4:
        raise ValueError("не набралось чисел для выбора")
    numbers = others + [target]
    rng.shuffle(numbers)
    cond = and_(gt(c), mult(step))
    listing = ", ".join(str(number) for number in numbers)
    lead = LEAD_FROM_SET.format(numbers=listing)
    return _finish(
        "from_set", cond, True, "only", lead,
        [(SK_SET, 0.88), (SK_TRUE, 0.70)],
        low=min(numbers), high=max(numbers), candidates=numbers,
    )


def gen_or_true(rng: random.Random) -> dict:
    """Истинное ИЛИ на отрезке: правый конец сам подходит."""
    a = rng.randint(30, 90)
    b = a + rng.randint(12, 32)
    step = rng.choice([3, 4, 5, 6, 7, 9])
    b -= b % step
    c = a + rng.randint(2, 8)
    cond = or_(lt(c), mult(step))
    lead = LEAD_SEGMENT_MAX_TRUE.format(a=a, b=b)
    return _finish(
        "or_true", cond, True, "max", lead,
        [(SK_TRUE_OR, 0.88), (SK_COMPLEX, 0.60)],
        low=a, high=b,
    )


def gen_example(rng: random.Random) -> dict:
    """Два условия и ограничение на запись двузначным числом."""
    step = rng.choice([9, 11, 12, 13, 17])
    target = (99 // step) * step
    a = rng.randint(target - step + 1, target - 1)
    cond = and_(gt(a), mult(step), two_digit())
    return _finish(
        "example", cond, True, "only", LEAD_EXAMPLE,
        [(SK_TRUE_AND, 0.86), (SK_COMPLEX, 0.60)],
        low=10, high=99,
    )


def gen_all_values(rng: random.Random) -> dict:
    """Все подходящие числа на коротком отрезке: ответ — через пробел."""
    step = rng.choice([3, 5, 7])
    first = step * rng.choice([3, 5, 7, 9, 11])
    last = first + 2 * step
    a = first - rng.randint(0, step - 1)
    b = last + rng.randint(0, step - 2)
    cond = and_(mult(step), odd())
    lead = LEAD_ALL.format(a=a, b=b)
    return _finish(
        "all_values", cond, True, "all", lead,
        [(SK_SEVERAL, 0.88), (SK_COMPLEX, 0.62)],
        low=a, high=b,
    )


#: Подтипы и их доли в потоке заданий.
SUBTYPES = (
    (0.14, gen_bounds_min),
    (0.13, gen_bounds_max),
    (0.12, gen_false_or),
    (0.12, gen_false_and),
    (0.11, gen_not_parity),
    (0.10, gen_not_multiple),
    (0.10, gen_same_digits),
    (0.06, gen_from_set),
    (0.05, gen_or_true),
    (0.04, gen_example),
    (0.03, gen_all_values),
)


def _pick(rng: random.Random):
    """Взвешенный выбор подтипа."""
    roll = rng.random() * sum(weight for weight, _ in SUBTYPES)
    for weight, builder in SUBTYPES:
        roll -= weight
        if roll <= 0:
            return builder
    return SUBTYPES[-1][1]


def generate(rng: random.Random) -> dict:
    """Случайное задание №3 одного из подтипов."""
    for _ in range(80):
        builder = _pick(rng)
        try:
            return builder(rng)
        except ValueError:
            continue
    raise RuntimeError("не удалось собрать задание №3")


def verify(data: dict) -> str:
    """Независимый пересчёт ответа по одному только data."""
    return str(_solve(data))