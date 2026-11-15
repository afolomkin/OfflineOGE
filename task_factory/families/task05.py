"""Задание №5: исполнитель, команды с номерами и программы из них.

Семейства: поиск неизвестного b, прямой расчёт по программе, обратная
задача, минимальное число команд, исполнитель «возведи в квадрат /
вычти 1», исполнитель с делением (только натуральные числа), двойной
исполнитель и команда «обнули справа».
"""

from __future__ import annotations

import random
from typing import Callable, Sequence

TASK_NUM = 5

EXECUTORS = ("Омега", "Альфа", "Дельта", "Сигма", "Гамма", "Вега", "Лямбда")

SK_PROGRAM = 23      # программа из номеров команд
SK_REVERSE = 24      # обратное выполнение программы
SK_SQUARE = 25       # команды «возведи в квадрат» и «вычти 1»
SK_MIN = 26          # минимальное количество команд
SK_LIMITS = 27       # ограничение «только натуральные числа»
SK_QUADRATIC = 73    # сведение к квадратному уравнению
SK_PARAM_B = 74      # поиск неизвестного параметра b
SK_ASSIGN = 92       # приписываем значение
SK_DOUBLE = 93       # двойной исполнитель
SK_ZERO = 94         # команда «обнули справа»

#: Команды квадратора: возведение в квадрат и вычитание единицы.
SQUARE_OPS: tuple[Callable[[int], int], ...] = (
    lambda value: value * value,
    lambda value: value - 1,
)

#: Запас состояний сверх цели: перелёт на несколько единиц бывает выгоден.
SQUARE_MARGIN = 4


# --------------------------------------------------------------- механика


def _program(rng: random.Random, length: int, twos: int) -> str:
    """Строка номеров команд: ``twos`` двоек, остальные — единицы."""
    digits = ["1"] * length
    for spot in rng.sample(range(length), twos):
        digits[spot] = "2"
    return "".join(digits)


def _apply(start: int, program: str, add: int, mul: int) -> int:
    """Выполняет программу: 1 — прибавить, 2 — умножить."""
    value = start
    for digit in program:
        value = value + add if digit == "1" else value * mul
    return value


def _b_values(add: int, program: str, start: int, finish: int) -> list[int]:
    """Все возможные b: больше finish быть не может из-за умножения."""
    return [
        b
        for b in range(2, finish + 1)
        if _apply(start, program, add, b) == finish
    ]


def _starts(
    program: str, add: int, mul: int, finish: int, limit: int = 4000
) -> list[int]:
    """Все начальные числа, дающие finish: перебор вместо обратного хода."""
    return [
        start
        for start in range(1, limit + 1)
        if _apply(start, program, add, mul) == finish
    ]


def _bfs(
    start: int,
    target: int,
    ops: Sequence[Callable[[int], int]],
    cap: int,
) -> int | None:
    """Наименьшее число команд из start в target в границах ``cap``."""
    if start == target:
        return 0
    seen = {start}
    frontier = [start]
    steps = 0
    while frontier:
        steps += 1
        following: list[int] = []
        for value in frontier:
            for op in ops:
                nxt = op(value)
                if nxt == target:
                    return steps
                if 1 <= nxt <= cap and nxt not in seen:
                    seen.add(nxt)
                    following.append(nxt)
        frontier = following
    return None


def _skills(
    rng: random.Random,
    primary: int,
    secondary: Sequence[int] = (),
) -> list[tuple[int, float]]:
    """Навыки задания: главный и до двух дополнительных, по убыванию веса."""
    pairs = [(primary, round(rng.uniform(0.78, 0.90), 2))]
    for skill in list(secondary)[:2]:
        pairs.append((skill, round(rng.uniform(0.50, 0.65), 2)))
    pairs.sort(key=lambda item: item[1], reverse=True)
    return pairs


def _head(name: str, first: str, second: str) -> list[tuple[str, str]]:
    """Первые абзацы бланка: имя исполнителя и список команд."""
    return [
        ("text", f"У исполнителя {name} две команды, которым присвоены "
                 "номера:"),
        ("text", f"1. {first};"),
        ("text", f"2. {second}"),
    ]


def _pack(family: str, blocks: list, answer, rng, skills, data) -> dict:
    """Собирает спецификацию бланка в едином виде."""
    return {
        "family": family,
        "blocks": blocks,
        "answer": str(answer),
        "skills": skills,
        "data": dict(data, kind=family),
    }


# ------------------------------------------------------- (а) поиск числа b


def gen_find_b(rng: random.Random) -> dict:
    """Подтип (а): программа и два числа, найти неизвестное b."""
    for _ in range(4000):
        add = rng.choice([1, 2, 3, 4, 5])
        b = rng.randint(2, 6)
        start = rng.randint(3, 20)
        length = rng.choice([4, 5, 5, 6])
        twos = 1 if length == 4 else rng.choice([1, 2, 2])
        program = _program(rng, length, twos)
        finish = _apply(start, program, add, b)
        if not 10 <= finish <= 3000:
            continue
        if len(_b_values(add, program, start, finish)) != 1:
            continue
        break
    else:  # pragma: no cover — подбор всегда находит вариант
        raise RuntimeError("не удалось подобрать b")

    name = rng.choice(EXECUTORS)
    blocks = _head(name, f"прибавь {add}", "умножь на b")
    blocks.append(("text", "(b — неизвестное натуральное число; b ≥ 2)."))
    blocks.append((
        "text",
        f"Выполняя первую из них, {name} увеличивает число на экране "
        f"на {add}, а выполняя вторую, умножает это число на b. Программа "
        f"для исполнителя {name} — это последовательность номеров команд.",
    ))
    blocks.append((
        "text",
        f"Известно, что программа {program} переводит число {start} "
        f"в число {finish}. Определите значение b.",
    ))

    secondary = [SK_PROGRAM] if rng.random() < 0.55 else []
    if twos >= 2:
        secondary.insert(0, SK_QUADRATIC)
    return _pack(
        "find_b", blocks, b, rng, _skills(rng, SK_PARAM_B, secondary),
        {"add": add, "program": program, "start": start, "finish": finish},
    )


# -------------------------------------------------- (в) прямой расчёт


def gen_apply(rng: random.Random) -> dict:
    """Подтип (в): какое число получится после выполнения программы."""
    add = rng.choice([1, 2, 3, 4])
    mul = rng.choice([2, 3, 4])
    start = rng.randint(2, 12)
    length = rng.choice([3, 4, 5])
    program = _program(rng, length, rng.choice([1, 2]))
    finish = _apply(start, program, add, mul)

    name = rng.choice(EXECUTORS)
    blocks = _head(name, f"прибавь {add}", f"умножь на {mul}")
    blocks.append((
        "text",
        f"Выполняя первую из них, {name} увеличивает число на экране "
        f"на {add}, а выполняя вторую, умножает это число на {mul}.",
    ))
    blocks.append((
        "text",
        f"Исполнитель {name} выполнил программу {program}, начиная "
        f"с числа {start}. Какое число оказалось на экране?",
    ))
    return _pack(
        "apply", blocks, finish, rng, _skills(rng, SK_PROGRAM, [SK_ASSIGN]),
        {"add": add, "mul": mul, "program": program, "start": start},
    )


# ------------------------------------------------ (д) обратная задача


def gen_reverse(rng: random.Random) -> dict:
    """Подтип (д): дано конечное число и программа, найти начальное."""
    for _ in range(2000):
        add = rng.choice([1, 2, 3, 4, 5])
        mul = rng.choice([2, 3])
        start = rng.randint(3, 15)
        length = rng.choice([3, 4, 5])
        program = _program(rng, length, rng.choice([1, 1, 2]))
        finish = _apply(start, program, add, mul)
        if finish > 5000:
            continue
        if _starts(program, add, mul, finish) != [start]:
            continue
        break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать обратную задачу")

    name = rng.choice(EXECUTORS)
    blocks = _head(name, f"прибавь {add}", f"умножь на {mul}")
    blocks.append((
        "text",
        f"Выполняя первую из них, {name} увеличивает число на экране "
        f"на {add}, а выполняя вторую, умножает это число на {mul}.",
    ))
    blocks.append((
        "text",
        f"Известно, что программа {program} переводит число X в число "
        f"{finish}. Найдите число X.",
    ))
    return _pack(
        "reverse", blocks, start, rng,
        _skills(rng, SK_REVERSE, [SK_PROGRAM, SK_ASSIGN]),
        {"add": add, "mul": mul, "program": program, "finish": finish},
    )


# ------------------------------------------- (г) минимальное число команд


def gen_min_commands(rng: random.Random) -> dict:
    """Подтип (г): за какое наименьшее число команд достижима цель."""
    for _ in range(4000):
        add = rng.choice([1, 2, 3])
        mul = rng.choice([2, 3])
        start = rng.randint(2, 6)
        length = rng.choice([4, 5, 6])
        program = _program(rng, length, rng.choice([1, 2]))
        target = _apply(start, program, add, mul)
        if target > 600:
            continue
        steps = _bfs(
            start, target,
            (lambda value: value + add, lambda value: value * mul),
            target,
        )
        if steps is None or steps < 3:
            continue
        break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать минимальную программу")

    name = rng.choice(EXECUTORS)
    blocks = _head(name, f"прибавь {add}", f"умножь на {mul}")
    blocks.append((
        "text",
        f"Выполняя первую из них, {name} увеличивает число на экране "
        f"на {add}, а выполняя вторую, умножает это число на {mul}.",
    ))
    blocks.append((
        "text",
        f"За какое наименьшее число команд можно получить из числа "
        f"{start} число {target}?",
    ))
    return _pack(
        "min_commands", blocks, steps, rng,
        _skills(rng, SK_MIN, [SK_PROGRAM, SK_PARAM_B]),
        {"add": add, "mul": mul, "start": start, "target": target},
    )


# ------------------------------ (б) «возведи в квадрат» и «вычти 1»


def gen_square(rng: random.Random) -> dict:
    """Подтип (б): из 2 в N командами «квадрат» и «вычти 1»."""
    for _ in range(4000):
        target = rng.randint(12, 140)
        steps = _bfs(2, target, SQUARE_OPS,
                     SQUARE_MARGIN * target + 8)
        if steps is None or steps < 3:
            continue
        break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать цель квадратора")

    name = rng.choice(("Квадратор", "Возводитель", "Вычислитель"))
    blocks = [
        ("text", f"У исполнителя {name} две команды, которым присвоены "
                 "номера:"),
        ("text", "1. возведи в квадрат;"),
        ("text", "2. вычти 1."),
    ]
    blocks.append((
        "text",
        f"Первая из них возводит число на экране в квадрат, вторая "
        f"уменьшает его на 1. Программа для исполнителя {name} — это "
        "последовательность номеров команд.",
    ))
    blocks.append((
        "text",
        "Все промежуточные результаты должны быть натуральными числами.",
    ))
    blocks.append((
        "text",
        f"За какое наименьшее число команд можно получить из числа 2 "
        f"число {target}?",
    ))
    return _pack(
        "square", blocks, steps, rng,
        _skills(rng, SK_SQUARE, [SK_MIN, SK_LIMITS]),
        {"start": 2, "target": target},
    )


# --------------------------- исполнитель с делением и натуральными числами


def gen_limits(rng: random.Random) -> dict:
    """Исполнитель с делением: только натуральные промежуточные числа."""
    for _ in range(2000):
        b = rng.choice([2, 3])
        finish = rng.randint(2, 12)
        length = rng.choice([4, 5])
        program = _program(rng, length, rng.choice([1, 2]))
        start = finish
        for digit in reversed(program):
            start = start + 1 if digit == "1" else start * b
        if not 10 <= start <= 400:
            continue
        if _starts_limited(program, b, finish) != [start]:
            continue
        break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать деление")

    name = rng.choice(EXECUTORS)
    blocks = [
        ("text", f"У исполнителя {name} две команды, которым присвоены "
                 "номера:"),
        ("text", "1. вычти 1;"),
        ("text", f"2. раздели на {b}."),
    ]
    blocks.append((
        "text",
        f"Первая из них уменьшает число на экране на 1, вторая делит его "
        f"на {b}; вторая команда выполнима, только если число делится "
        f"на {b} нацело.",
    ))
    blocks.append((
        "text",
        "Все промежуточные результаты должны быть натуральными числами.",
    ))
    blocks.append((
        "text",
        f"Известно, что программа {program} переводит число X в число "
        f"{finish}. Найдите число X.",
    ))
    return _pack(
        "limits", blocks, start, rng,
        _skills(rng, SK_LIMITS, [SK_REVERSE, SK_PROGRAM]),
        {"b": b, "program": program, "finish": finish},
    )


def _apply_limited(start: int, program: str, b: int) -> int | None:
    """Выполняет программу с делением; None, если команда невозможна."""
    value = start
    for digit in program:
        if digit == "1":
            value -= 1
        else:
            if value % b:
                return None
            value //= b
        if value < 1:
            return None
    return value


def _starts_limited(
    program: str, b: int, finish: int, limit: int = 4000
) -> list[int]:
    """Перебор начальных чисел для исполнителя с делением."""
    return [
        start
        for start in range(1, limit + 1)
        if _apply_limited(start, program, b) == finish
    ]


# ------------------------------------------------- двойной исполнитель


def gen_double(rng: random.Random) -> dict:
    """Два исполнителя подряд: сначала программа Альфы, потом Беты."""
    while True:
        add_a = rng.choice([2, 3, 4])
        mul_a = rng.choice([2, 3])
        add_b = rng.choice([1, 2, 3])
        mul_b = rng.choice([2, 3])
        if (add_a, mul_a) != (add_b, mul_b):
            break

    name_a, name_b = rng.sample(EXECUTORS, 2)
    start = rng.randint(3, 10)
    program_a = _program(rng, rng.choice([2, 3]), rng.choice([1, 2]))
    program_b = _program(rng, rng.choice([2, 3]), rng.choice([1, 2]))
    middle = _apply(start, program_a, add_a, mul_a)
    finish = _apply(middle, program_b, add_b, mul_b)

    blocks = [
        ("text", "В таблице приведены команды двух исполнителей."),
        ("table", {
            "header": ["Исполнитель", "Команда 1", "Команда 2"],
            "rows": [
                [name_a, f"прибавь {add_a}", f"умножь на {mul_a}"],
                [name_b, f"прибавь {add_b}", f"умножь на {mul_b}"],
            ],
        }),
        ("text",
         "Программа — это последовательность номеров команд исполнителя."),
        ("text",
         f"Сначала к числу {start} применили программу {program_a} "
         f"исполнителя {name_a}, а затем к полученному числу — программу "
         f"{program_b} исполнителя {name_b}."),
        ("text", "Какое число получилось в результате?"),
    ]
    return _pack(
        "double", blocks, finish, rng,
        _skills(rng, SK_DOUBLE, [SK_PROGRAM, SK_ASSIGN]),
        {"add_a": add_a, "mul_a": mul_a, "add_b": add_b, "mul_b": mul_b,
         "program_a": program_a, "program_b": program_b, "start": start},
    )


# -------------------------------------------------- «обнули справа»


def gen_zero_right(rng: random.Random) -> dict:
    """Команда «обнули справа»: последняя цифра заменяется нулём."""
    add = rng.choice([2, 3, 4, 5])
    start = rng.randint(12, 99)
    program = _program(rng, rng.choice([3, 4]), rng.choice([1, 2]))
    value = start
    for digit in program:
        value = value + add if digit == "1" else value // 10 * 10

    name = rng.choice(EXECUTORS)
    blocks = _head(name, f"прибавь {add}", "обнули справа")
    blocks.append((
        "text",
        f"Первая команда увеличивает число на экране на {add}, вторая "
        "заменяет его последнюю цифру нулём: например, из числа 137 "
        "получается 130.",
    ))
    blocks.append((
        "text",
        f"Исполнитель {name} выполнил программу {program}, начиная "
        f"с числа {start}. Какое число оказалось на экране?",
    ))
    return _pack(
        "zero_right", blocks, value, rng,
        _skills(rng, SK_ZERO, [SK_PROGRAM]),
        {"add": add, "program": program, "start": start},
    )


# --------------------------------------------------------------- сборка


def generate(rng: random.Random) -> dict:
    """Случайное задание №5 одного из восьми семейств."""
    roll = rng.random()
    if roll < 0.22:
        return gen_find_b(rng)
    if roll < 0.38:
        return gen_apply(rng)
    if roll < 0.52:
        return gen_reverse(rng)
    if roll < 0.66:
        return gen_min_commands(rng)
    if roll < 0.80:
        return gen_square(rng)
    if roll < 0.88:
        return gen_limits(rng)
    if roll < 0.94:
        return gen_double(rng)
    return gen_zero_right(rng)


def verify(data: dict) -> str:
    """Независимый пересчёт ответа по числам и программе из ``payload``."""
    kind = data.get("kind")

    if kind == "find_b":
        program = str(data["program"])
        add = int(data["add"])
        start = int(data["start"])
        finish = int(data["finish"])
        found = _b_values(add, program, start, finish)
        if len(found) != 1:
            raise ValueError(f"b не единственно: {found}")
        return str(found[0])

    if kind == "apply":
        return str(
            _apply(int(data["start"]), str(data["program"]),
                   int(data["add"]), int(data["mul"]))
        )

    if kind == "reverse":
        program = str(data["program"])
        add = int(data["add"])
        mul = int(data["mul"])
        found = _starts(program, add, mul, int(data["finish"]))
        if len(found) != 1:
            raise ValueError(f"начальное число не единственно: {found}")
        return str(found[0])

    if kind == "min_commands":
        add = int(data["add"])
        mul = int(data["mul"])
        start = int(data["start"])
        target = int(data["target"])
        steps = _bfs(
            start, target,
            (lambda value: value + add, lambda value: value * mul),
            target,
        )
        if steps is None:
            raise ValueError("цель недостижима")
        return str(steps)

    if kind == "square":
        target = int(data["target"])
        steps = _bfs(2, target, SQUARE_OPS, SQUARE_MARGIN * target + 8)
        if steps is None:
            raise ValueError("цель недостижима для квадратора")
        return str(steps)

    if kind == "limits":
        program = str(data["program"])
        b = int(data["b"])
        found = _starts_limited(program, b, int(data["finish"]))
        if len(found) != 1:
            raise ValueError(f"начальное число не единственно: {found}")
        return str(found[0])

    if kind == "double":
        middle = _apply(
            int(data["start"]), str(data["program_a"]),
            int(data["add_a"]), int(data["mul_a"]),
        )
        return str(
            _apply(middle, str(data["program_b"]),
                   int(data["add_b"]), int(data["mul_b"]))
        )

    if kind == "zero_right":
        value = int(data["start"])
        add = int(data["add"])
        for digit in str(data["program"]):
            value = value + add if digit == "1" else value // 10 * 10
        return str(value)

    raise ValueError(f"неизвестное задание №5: {kind!r}")