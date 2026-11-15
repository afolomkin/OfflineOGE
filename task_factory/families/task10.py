"""Задание №10: перевод и сравнение чисел в разных системах счисления."""

from __future__ import annotations

import random

TASK_NUM = 10

SK_BINARY = 52
SK_OCTAL = 53
SK_HEX = 54
SK_NONSTANDARD = 55
SK_MIN_BASE = 56
SK_COMPARE = 57
SK_DIGIT_SUM = 58
SK_MULTI_COMPARE = 81
SK_DECIMAL_OCTAL = 82
SK_DECIMAL_BINARY = 83
SK_UNUSUAL = 84
SK_OCTAL_HEX = 85

DIGITS = "0123456789ABCDEF"


def _to_base(number: int, base: int) -> str:
    """Записывает неотрицательное число в системе с основанием base."""
    if number == 0:
        return "0"
    result = ""
    while number:
        number, remainder = divmod(number, base)
        result = DIGITS[remainder] + result
    return result


#: Подстрочные цифры — так основание пишут на бланках: 1011₂, 31₈, 1A₁₆.
SUBSCRIPT = dict(zip("0123456789", "₀₁₂₃₄₅₆₇₈₉"))


def _notation(numeral: str, base: int) -> str:
    """Запись числа с подстрочным основанием: ``220₆``."""
    tail = "".join(SUBSCRIPT[digit] for digit in str(base))
    return f"{numeral}{tail}"


def _least_base(value: int, digits_count: int) -> int:
    """Наименьшее основание, в котором запись value имеет ровно N цифр."""
    for base in range(2, 37):
        if base ** (digits_count - 1) <= value < base ** digits_count:
            return base
    raise ValueError(f"нет основания для {value} с {digits_count} цифрами")


def _from_base(number: str, base: int) -> int:
    """Переводит запись числа из основания base в десятичное значение."""
    return int(number, base)


def _skills(
    rng: random.Random, primary: int, secondary: tuple[int, ...] = ()
) -> list[tuple[int, float]]:
    """Возвращает главный навык и до двух дополнительных."""
    pairs = [(primary, round(rng.uniform(0.78, 0.90), 2))]
    pairs.extend((skill, round(rng.uniform(0.50, 0.65), 2))
                 for skill in secondary[:2])
    pairs.sort(key=lambda pair: pair[1], reverse=True)
    return pairs


def _pack(family: str, blocks: list, answer: str, rng: random.Random,
          primary: int, secondary: tuple[int, ...], data: dict) -> dict:
    """Собирает общую спецификацию задания."""
    return {
        "family": family,
        "blocks": blocks,
        "answer": str(answer),
        "skills": _skills(rng, primary, secondary),
        "data": {"kind": family, **data},
    }


def _gen_convert(rng: random.Random) -> dict:
    """Подтип (а): переводит запись числа из заданного основания."""
    base = rng.choice([2, 8, 16, 3, 4, 5, 6, 7, 9])
    digits_count = rng.randint(2, 4)
    alphabet = DIGITS[:base]
    numeral = rng.choice(alphabet[1:]) + "".join(
        rng.choice(alphabet) for _ in range(digits_count - 1)
    )
    value = _from_base(numeral, base)
    if base == 2:
        skill = SK_BINARY
    elif base == 8:
        skill = SK_OCTAL
    elif base == 16:
        skill = SK_HEX
    else:
        skill = SK_NONSTANDARD
    blocks = [
        ("text", f"Переведите число {_notation(numeral, base)} в десятичную "
                  "систему счисления. В ответе запишите только число."),
    ]
    return _pack("convert", blocks, str(value), rng, skill, (), {
        "number": numeral, "base": base,
    })


def _gen_compare(rng: random.Random) -> dict:
    """Подтип (б): сравнивает десятичные значения нескольких записей."""
    bases = [2, 8, 16]
    values = rng.sample(range(12, 250), 3)
    numbers = [(_to_base(value, base), base) for value, base in zip(values, bases)]
    target = max(values) if rng.random() < 0.65 else min(values)
    operation = "наибольшее" if target == max(values) else "наименьшее"
    rendered = "\n".join(
        f"{index}) {_notation(number, base)}"
        for index, (number, base) in enumerate(numbers, start=1)
    )
    blocks = [
        ("text", "Среди приведённых ниже чисел, записанных в разных "
                  "системах счисления, найдите " + operation + " и запишите "
                  "его в ответе в десятичной системе счисления:"),
        ("formula", rendered),
        ("text", "В ответе запишите только число."),
    ]
    return _pack("compare", blocks, str(target), rng, SK_MULTI_COMPARE,
                 (SK_COMPARE,), {"numbers": numbers, "operation": operation})


def _gen_min_base(rng: random.Random) -> dict:
    """Подтип (в): ищет наименьшее основание по числу цифр в записи."""
    for _ in range(500):
        digits_count = rng.choice([2, 3])
        if digits_count == 2:
            value = rng.randint(4, 140)
        else:
            value = rng.randint(9, 700)
        base = _least_base(value, digits_count)
        if 3 <= base <= 12:
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать основание")
    word = "двузначной" if digits_count == 2 else "трёхзначной"
    blocks = [
        ("text", f"Запись числа {value} в системе счисления с основанием p "
                  f"является {word}. Найдите наименьшее возможное значение p."),
        ("text", "В ответе укажите только основание системы счисления."),
    ]
    return _pack("min_base", blocks, str(base), rng, SK_MIN_BASE, (), {
        "value": value, "digits": digits_count,
    })


def _gen_digit_sum(rng: random.Random) -> dict:
    """Подтип (г): находит сумму цифр числа в заданной системе."""
    base = rng.choice([2, 8, 10, 16])
    length = rng.randint(3, 5)
    numeral = rng.choice(DIGITS[1:base]) + "".join(
        rng.choice(DIGITS[:base]) for _ in range(length - 1)
    )
    answer = sum(DIGITS.index(digit) for digit in numeral)
    blocks = [
        ("text", f"Найдите сумму цифр числа {_notation(numeral, base)}."),
        ("text", "В ответе запишите только число."),
    ]
    return _pack("digit_sum", blocks, str(answer), rng, SK_DIGIT_SUM, (), {
        "number": numeral, "base": base,
    })


def _gen_decimal_to_base(rng: random.Random, base: int) -> dict:
    """Подтип (д): переводит десятичное число в двоичную или восьмеричную."""
    value = rng.randint(18, 240)
    label = "двоичную" if base == 2 else "восьмеричную"
    skill = SK_DECIMAL_BINARY if base == 2 else SK_DECIMAL_OCTAL
    blocks = [
        ("text", f"Переведите число {value} из десятичной системы счисления "
                  f"в {label}. В ответе запишите полученную запись числа."),
    ]
    return _pack("decimal_to_base", blocks, _to_base(value, base), rng,
                 skill, (), {"value": value, "base": base})


def _gen_binary_ones(rng: random.Random) -> dict:
    """Подтип (д): считает единицы в двоичной записи десятичного числа."""
    value = rng.randint(20, 250)
    blocks = [
        ("text", f"Найдите количество единиц в двоичной записи числа {value}, "
                  "записанного в десятичной системе счисления."),
        ("text", "В ответе запишите только число."),
    ]
    return _pack("binary_ones", blocks, str(value.bit_count()), rng,
                 SK_UNUSUAL, (SK_DECIMAL_BINARY,), {"value": value})


def _gen_octal_to_hex(rng: random.Random) -> dict:
    """Переводит восьмеричное число в шестнадцатеричную систему."""
    value = rng.randint(40, 500)
    numeral = _to_base(value, 8)
    blocks = [
        ("text", f"Переведите число {_notation(numeral, 8)} в "
                  "шестнадцатеричную систему счисления. Запишите в ответе "
                  "только полученную запись числа."),
    ]
    return _pack("octal_to_hex", blocks, _to_base(value, 16), rng,
                 SK_OCTAL_HEX, (SK_OCTAL, SK_HEX), {"number": numeral})


def generate(rng: random.Random) -> dict:
    """Генерирует задание №10 одного из основных подтипов."""
    roll = rng.random()
    if roll < 0.36:
        return _gen_convert(rng)
    if roll < 0.58:
        return _gen_compare(rng)
    if roll < 0.68:
        return _gen_min_base(rng)
    if roll < 0.78:
        return _gen_digit_sum(rng)
    if roll < 0.86:
        return _gen_decimal_to_base(rng, 2)
    if roll < 0.92:
        return _gen_decimal_to_base(rng, 8)
    if roll < 0.97:
        return _gen_binary_ones(rng)
    return _gen_octal_to_hex(rng)


def verify(data: dict) -> str:
    """Независимо пересчитывает ответ по исходным числам и основаниям."""
    kind = data.get("kind")
    if kind == "convert":
        return str(_from_base(str(data["number"]), int(data["base"])))
    if kind == "compare":
        values = [_from_base(str(number), int(base))
                  for number, base in data["numbers"]]
        return str(max(values) if data["operation"] == "наибольшее"
                   else min(values))
    if kind == "min_base":
        return str(_least_base(int(data["value"]), int(data["digits"])))
    if kind == "digit_sum":
        return str(sum(DIGITS.index(digit)
                       for digit in str(data["number"])))
    if kind == "decimal_to_base":
        return _to_base(int(data["value"]), int(data["base"]))
    if kind == "binary_ones":
        return str(int(data["value"]).bit_count())
    if kind == "octal_to_hex":
        return _to_base(_from_base(str(data["number"]), 8), 16)
    raise ValueError(f"неизвестное задание №10: {kind!r}")
