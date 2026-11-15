"""Задание №6: анализ программы с условным оператором."""

from __future__ import annotations

import operator
import random

TASK_NUM = 6

_COMPARE = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}


def _value(node: dict, values: dict[str, int]) -> int:
    """Вычисляет арифметическое выражение по дереву данных."""
    kind = node["kind"]
    if kind == "var":
        return int(values[node["name"]])
    if kind == "const":
        return int(node["value"])
    if kind == "abs":
        return abs(_value(node["left"], values) - _value(node["right"], values))
    left = _value(node["left"], values)
    right = _value(node["right"], values)
    op = node.get("op", kind)
    if op == "%":
        return left % right
    if op == "//":
        return left // right
    if op == "+":
        return left + right
    if op == "-":
        return left - right
    raise ValueError(f"неизвестная операция: {op!r}")


def _condition(node: dict, values: dict[str, int]) -> bool:
    """Эмулирует логическое условие, не обращаясь к тексту программы."""
    kind = node["kind"]
    if kind == "compare":
        left = _value(node["left"], values)
        right = _value(node["right"], values)
        return bool(_COMPARE[node["op"]](left, right))
    if kind == "and":
        return _condition(node["left"], values) and _condition(node["right"], values)
    if kind == "or":
        return _condition(node["left"], values) or _condition(node["right"], values)
    if kind == "not":
        return not _condition(node["arg"], values)
    raise ValueError(f"неизвестное условие: {kind!r}")


def _value_text(node: dict) -> str:
    kind = node["kind"]
    if kind == "var":
        return node["name"]
    if kind == "const":
        return str(node["value"])
    if kind == "abs":
        return (f"abs({_value_text(node['left'])} - "
                f"{_value_text(node['right'])})")
    left = _value_text(node["left"])
    right = _value_text(node["right"])
    return f"({left} {node.get('op', kind)} {right})"


def _part(node: dict) -> str:
    """Слагаемое условия: сравнение — как есть, связка — в скобках."""
    text = _condition_text(node)
    return text if node["kind"] == "compare" else f"({text})"


def _condition_text(node: dict) -> str:
    kind = node["kind"]
    if kind == "compare":
        return (f"{_value_text(node['left'])} {node['op']} "
                f"{_value_text(node['right'])}")
    if kind in ("and", "or"):
        return f"{_part(node['left'])} {kind} {_part(node['right'])}"
    if kind == "not":
        # скобки обязательны: без них `not` привяжется только к первому сравнению
        return f"not ({_condition_text(node['arg'])})"
    raise ValueError(f"неизвестное условие: {kind!r}")


def _var(name: str) -> dict:
    return {"kind": "var", "name": name}


def _const(value: int) -> dict:
    return {"kind": "const", "value": value}


def _cmp(left: dict, op: str, right: dict) -> dict:
    return {"kind": "compare", "left": left, "op": op, "right": right}


def _skill_pairs(rng: random.Random, candidates: list[int]) -> list[tuple[int, float]]:
    """Выбирает не более трёх навыков с весами из требуемого диапазона."""
    unique = list(dict.fromkeys(candidates))
    rng.shuffle(unique)
    selected = unique[:3]
    if not selected:
        selected = [31]
    return [(skill, round(rng.uniform(0.5, 0.9), 2)) for skill in selected]


def _program(condition: dict, variables: list[str]) -> list[str]:
    lines = [f"{name} = int(input())" for name in variables]
    lines.extend([
        f"if {_condition_text(condition)}:",
        '    print("ДА")',
        "else:",
        '    print("НЕТ")',
    ])
    if any(len(line) > 88 for line in lines):
        raise ValueError("строка программы длиннее 88 символов")
    return lines


def _condition_skills(condition: dict) -> list[int]:
    found: set[int] = set()

    def visit_value(node: dict) -> None:
        kind = node["kind"]
        if kind in ("var", "const"):
            return
        if kind == "abs":
            found.add(89)
            visit_value(node["left"])
            visit_value(node["right"])
            return
        op = node.get("op", kind)
        if op == "%":
            found.add(90)
        elif op == "//":
            found.add(88)
        found.add(91)
        visit_value(node["left"])
        visit_value(node["right"])

    def visit(node: dict) -> None:
        kind = node["kind"]
        if kind == "compare":
            visit_value(node["left"])
            visit_value(node["right"])
        elif kind in ("and", "or"):
            found.add(28 if kind == "and" else 29)
            visit(node["left"])
            visit(node["right"])
        elif kind == "not":
            found.add(30)
            visit(node["arg"])

    visit(condition)
    return sorted(found)


def _names_text(order: list[str]) -> str:
    """«s и t» или «x, y и z» для формулировки условия."""
    if len(order) == 1:
        return order[0]
    return ", ".join(order[:-1]) + " и " + order[-1]


def _pairs_text(runs: list[dict[str, int]], order: list[str]) -> str:
    """Пары (трои) значений в порядке ввода: ``(1; 2), (-3; 10), …``."""
    chunks = []
    for values in runs:
        row = "; ".join(str(values[name]) for name in order)
        chunks.append(f"({row})")
    return ", ".join(chunks)


def _swap_operands(rng: random.Random, condition: dict) -> dict:
    """Меняет местами части условия — порядок в записи не важен, но путает."""
    if condition.get("kind") in ("and", "or") and rng.random() < 0.5:
        condition["left"], condition["right"] = (
            condition["right"],
            condition["left"],
        )
    return condition


def _runs_task(rng: random.Random) -> dict:
    """Создаёт вопрос о числе запусков с заданным результатом."""
    three = rng.random() < 0.32
    if three:
        variables = ["x", "y", "z"]
        condition = {
            "kind": "and",
            "left": _cmp(_var("z"), ">", _var("x")),
            "right": _cmp(
                {"kind": "%", "left": _var("y"), "right": _const(2)},
                "==",
                _const(0),
            ),
        }
    else:
        variables = ["s", "t"]
        mode = rng.choice(["and", "or", "not", "math"])
        if mode == "and":
            condition = {
                "kind": "and",
                "left": _cmp(_var("s"), ">", _const(rng.randint(-4, 3))),
                "right": _cmp(_var("t"), "<=", _const(rng.randint(3, 10))),
            }
        elif mode == "or":
            condition = {
                "kind": "or",
                "left": _cmp(_var("s"), "<", _const(rng.randint(-5, 2))),
                "right": _cmp(_var("t"), ">", _const(rng.randint(3, 10))),
            }
        elif mode == "not":
            threshold = rng.randint(-6, 2)
            limit = rng.randint(2, 9)
            condition = {
                "kind": "not",
                "arg": {
                    "kind": "or",
                    "left": _cmp(_var("s"), ">", _const(threshold)),
                    "right": _cmp(_var("t"), ">", _const(limit)),
                },
            }
        else:
            op = rng.choice(["%", "//", "abs"])
            if op == "abs":
                left = {
                    "kind": "abs",
                    "left": _var("s"),
                    "right": _var("t"),
                }
                condition = _cmp(left, rng.choice(["<", ">="]), _const(
                    rng.randint(2, 8)
                ))
            elif op == "%":
                condition = {
                    "kind": "and",
                    "left": _cmp(
                        {
                            "kind": "%",
                            "left": _var("s"),
                            "right": _const(rng.randint(2, 5)),
                        },
                        "==",
                        _const(0),
                    ),
                    "right": _cmp(_var("t"), ">", _const(rng.randint(-5, 2))),
                }
            else:
                condition = _cmp(
                    {"kind": "//", "left": _var("s"), "right": _const(
                        rng.randint(2, 5)
                    )},
                    rng.choice(["<", ">="]),
                    _var("t"),
                )

    condition = _swap_operands(rng, condition)
    input_order = list(variables)
    if rng.random() < 0.5:
        input_order = list(reversed(variables))
    if three and rng.random() < 0.5:
        input_order = ["z", "x", "y"]
    target = rng.choice(["ДА", "НЕТ"])
    runs: list[dict[str, int]] = []
    for _ in range(9):
        values = {name: rng.randint(-12, 15) for name in variables}
        runs.append(values)
    answer = sum(
        _condition(condition, values) == (target == "ДА") for values in runs
    )
    for _ in range(40):
        if 1 < answer < 8:
            break
        runs = [{name: rng.randint(-12, 15) for name in variables}
                for _ in range(9)]
        answer = sum(
            _condition(condition, values) == (target == "ДА")
            for values in runs
        )

    blocks = [
        ("text", "Дана программа на языке Python."),
        ("code", {"caption": "Python", "lines": _program(condition, input_order)}),
        ("text", "Было проведено 9 запусков программы, при которых в качестве "
                 f"значений переменных {_names_text(input_order)} вводились "
                 f"следующие {'пары' if len(input_order) == 2 else 'наборы'} "
                 "чисел:"),
        ("raw", _pairs_text(runs, input_order)),
        ("text", f"Сколько запусков программа напечатала «{target}»?"),
    ]
    candidates = _condition_skills(condition)
    candidates.append(86 if target == "ДА" else 87)
    if three:
        candidates.append(95)
        if input_order != variables:
            candidates.append(96)
    data = {
        "kind": "runs",
        "condition": condition,
        "variables": variables,
        "input_order": input_order,
        "runs": runs,
        "target": target,
    }
    return {
        "family": "runs",
        "blocks": blocks,
        "answer": str(answer),
        "skills": _skill_pairs(rng, candidates),
        "data": data,
    }


def _parameter_runs(rng: random.Random) -> dict:
    """Наименьшее целое A, при котором нужное число запусков дало «НЕТ»."""
    limit = rng.randint(4, 14)
    target = rng.choice(["ДА", "НЕТ"])
    for _ in range(60):
        pairs = [(rng.randint(-12, 15), rng.randint(-12, 15)) for _ in range(9)]
        if rng.random() < 0.5:
            condition = {
                "kind": "or",
                "left": _cmp(_var("s"), ">", _var("A")),
                "right": _cmp(_var("t"), ">", _const(limit)),
            }
        else:
            condition = {
                "kind": "and",
                "left": _cmp(_var("s"), "<", _var("A")),
                "right": _cmp(_var("t"), "<", _const(limit)),
            }
        counts: dict[int, list[int]] = {}
        for candidate in range(-40, 41):
            total = sum(
                _condition(condition, {"s": s, "t": t, "A": candidate})
                == (target == "ДА")
                for s, t in pairs
            )
            counts.setdefault(total, []).append(candidate)
        options = [total for total in sorted(counts) if 1 < total < 8]
        if not options:
            continue
        wanted = rng.choice(options)
        answer = min(counts[wanted])
        if -38 < answer < 38:
            break
    runs = [{"s": s, "t": t} for s, t in pairs]
    order = ["s", "t"] if rng.random() < 0.5 else ["t", "s"]
    condition = _swap_operands(rng, condition)
    lines = [f"{name} = int(input())" for name in order] + [
        "A = int(input())",
        f"if {_condition_text(condition)}:",
        '    print("ДА")',
        "else:",
        '    print("НЕТ")',
    ]
    blocks = [
        ("text", "Дана программа на языке Python."),
        ("code", {"caption": "Python", "lines": lines}),
        ("text", "Было проведено 9 запусков программы, при которых в качестве "
                 f"значений переменных {_names_text(order)} вводились "
                 "следующие пары чисел:"),
        ("raw", _pairs_text(runs, order)),
        ("text", f"Известно, что при некотором целом A программа напечатала "
                 f"«{target}» ровно {wanted} раз. Укажите наименьшее такое "
                 "значение параметра A."),
    ]
    data = {
        "kind": "parameter_runs",
        "condition": condition,
        "variables": ["s", "t", "A"],
        "input_order": order,
        "runs": runs,
        "target": target,
        "count": wanted,
    }
    return {
        "family": "parameter_runs",
        "blocks": blocks,
        "answer": str(answer),
        "skills": _skill_pairs(rng, [31, 32, 29, 28, 91]),
        "data": data,
    }


def _parameter_task(rng: random.Random) -> dict:
    """Создаёт поиск наименьшего положительного значения параметра."""
    if rng.random() < 0.34:
        return _parameter_runs(rng)
    name = rng.choice(["a", "b"])
    if rng.random() < 0.5:
        threshold = rng.randint(2, 18)
        condition = _cmp(_var(name), ">=", _const(threshold))
        candidates = [31]
    else:
        modulus = rng.randint(3, 8)
        remainder = rng.randrange(modulus)
        lower = rng.randint(1, 16)
        condition = {
            "kind": "and",
            "left": _cmp(
                {"kind": "%", "left": _var(name), "right": _const(modulus)},
                "==",
                _const(remainder),
            ),
            "right": _cmp(_var(name), ">=", _const(lower)),
        }
        candidates = [31, 32, 90]

    answer = next(
        value for value in range(1, 10000)
        if _condition(condition, {name: value})
    )
    code = _program(condition, [name])
    blocks = [
        ("text", f"Дана программа на языке Python. Переменная {name} — "
                 "положительное целое число."),
        ("code", {"caption": "Python", "lines": code}),
        ("text", f"Какое наименьшее значение {name} нужно ввести, чтобы "
                 "программа напечатала «ДА»?"),
    ]
    data = {
        "kind": "parameter",
        "condition": condition,
        "variables": [name],
    }
    return {
        "family": "parameter",
        "blocks": blocks,
        "answer": str(answer),
        "skills": _skill_pairs(rng, candidates),
        "data": data,
    }


def generate(rng: random.Random) -> dict:
    """Генерирует один вариант задания №6."""
    if rng.random() < 0.72:
        return _runs_task(rng)
    return _parameter_task(rng)


def text_check(data: dict) -> None:
    """Сверяет запись условия на бланке с деревом условия.

    Строка ``if ...:`` должна означать ровно то же, что и дерево: лишние или
    потерянные скобки вокруг ``and``/``or``/``not`` меняют смысл задания.
    """
    text = _condition_text(data["condition"])
    names = list(data.get("variables") or [])
    probes: list[dict[str, int]] = []
    if data.get("runs"):
        probes = [dict(values) for values in data["runs"]]
    else:
        base = {name: 0 for name in names}
        probes = [{**base, "A": value} for value in range(-15, 16)]
    for values in probes:
        scope = {
            name: int(values.get(name, 0))
            for name in names
            if name != "A"
        }
        if "A" in names:
            scope["A"] = int(values.get("A", 0))
        by_text = bool(eval(text, {"abs": abs}, dict(scope)))  # noqa: S307
        by_tree = _condition(data["condition"], scope)
        if by_text != by_tree:
            raise ValueError(f"условие на бланке расходится с деревом: {text}")


def verify(data: dict) -> str:
    """Пересчитывает ответ эмуляцией условия по сохранённым значениям."""
    kind = data.get("kind")
    condition = data["condition"]
    if kind == "runs":
        target = data["target"] == "ДА"
        total = sum(
            _condition(condition, values) == target
            for values in data["runs"]
        )
        return str(total)
    if kind == "parameter":
        name = data["variables"][0]
        for value in range(1, 10000):
            if _condition(condition, {name: value}):
                return str(value)
        raise ValueError("положительное значение параметра не найдено")
    if kind == "parameter_runs":
        target = data["target"] == "ДА"
        wanted = int(data["count"])
        for value in range(-40, 41):
            total = sum(
                _condition(condition, {**values, "A": value}) == target
                for values in data["runs"]
            )
            if total == wanted:
                return str(value)
        raise ValueError("значение параметра A не найдено")
    raise ValueError(f"неизвестное задание №6: {kind!r}")
