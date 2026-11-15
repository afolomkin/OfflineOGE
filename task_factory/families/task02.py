"""Задание №2: кодирование и декодирование (код Фано, таблицы кодов).

Шесть подтипов:

* ``prefix_decode`` — двоичный префиксный код, цепочка читается однозначно;
* ``count_variants`` — цепочка допускает несколько расшифровок, спрошено число;
* ``pick_unique`` — три цепочки, единственная однозначная ищется перебором;
* ``table_cipher`` — шифр «буква → символ», буквы в слове не повторяются;
* ``digit_cipher`` — шифр «буква → число» по фрагменту таблицы;
* ``uniform_bits`` / ``letters_count`` — равномерный код, биты на букву.

Ответ пересчитывается ``verify`` заново по ``data``: цепочка разбирается на
кодовые слова, число расшифровок считается перебором.
"""

from __future__ import annotations

import random

TASK_NUM = 2

SK_FANO = 7
SK_AMBIGUOUS = 8
SK_TABLE = 9
SK_LETTERS = 10
SK_PHRASE = 63
SK_UNIFORM = 102

LETTER_POOL = "абвгдежзиклмнопрстуфхцчшщыэюя"
SYMBOLS = ("~", "#", "+")

#: Слова, у которых все буквы различны (нужно для шифров без повторов).
WORDS_DISTINCT = [
    "слон", "крот", "мост", "порт", "свет", "шнур", "купол", "марка",
    "сироп", "букет", "камин", "ветка", "полка", "точка", "радио",
    "пирог", "весна", "зубр", "мышка", "фонарь", "камень", "шпага",
]

#: Слова без ограничений на повтор букв.
WORDS_PLAIN = WORDS_DISTINCT + [
    "батон", "город", "поток", "сорока", "колосок", "таран", "ворон",
    "картина", "молоток", "сарай", "корова", "повар", "сокол", "банан",
    "ворота",
]


# ------------------------------------------------------------- разбор цепочек


def _parse_all(chain: str, codes: dict[str, str], limit: int = 400) -> list[str]:
    """Все слова, которые можно собрать из цепочки по таблице ``код → буква``."""
    tokens = sorted(codes, key=lambda token: (len(token), token))
    found: set[str] = set()

    def walk(pos: int, word: list[str]) -> None:
        if len(found) >= limit:
            return
        if pos == len(chain):
            found.add("".join(word))
            return
        for token in tokens:
            if chain.startswith(token, pos):
                word.append(codes[token])
                walk(pos + len(token), word)
                word.pop()

    walk(0, [])
    return sorted(found)


def _distinct_letter(words: list[str]) -> list[str]:
    """Только те слова, где ни одна буква не повторяется."""
    return [word for word in words if len(set(word)) == len(word)]


def _invert(table: dict[str, str]) -> dict[str, str]:
    """Таблица «буква → код» превращается в «код → буква»."""
    return {code: letter for letter, code in table.items()}


def _prefix_codes(rng: random.Random, count: int) -> list[str]:
    """Префиксный (однозначно читаемый) набор двоичных кодов на ``count`` букв."""
    pool = [""]
    while len(pool) < count:
        short = [index for index, code in enumerate(pool) if len(code) < 3]
        if short and rng.random() < 0.75:
            index = rng.choice(short)
        else:
            index = rng.randrange(len(pool))
        code = pool.pop(index)
        pool.extend((code + "0", code + "1"))
    rng.shuffle(pool)
    return pool


def _loose_codes(
    rng: random.Random, letters: list[str], alphabet: str
) -> dict[str, str]:
    """Случайная (не обязательно префиксная) таблица кодов над ``alphabet``."""
    tokens: set[str] = set()
    while len(tokens) < len(letters):
        length = rng.randint(1, 3)
        tokens.add("".join(rng.choice(alphabet) for _ in range(length)))
    ordered = list(tokens)
    rng.shuffle(ordered)
    return dict(zip(letters, ordered))


def _ambiguous_chains(
    rng: random.Random,
    table: dict[str, str],
    count: int,
    tries: int = 150,
) -> list[str]:
    """Цепочки этой таблицы, у которых от двух до четырёх расшифровок."""
    codes = _invert(table)
    letters = list(table)
    found: list[str] = []
    for _ in range(tries):
        sequence = [rng.choice(letters) for _ in range(rng.randint(2, 4))]
        chain = "".join(table[letter] for letter in sequence)
        if len(chain) > 12:
            continue
        if 2 <= len(_parse_all(chain, codes)) <= 4:
            found.append(chain)
        if len(found) == count:
            break
    return found


def _skills(rng: random.Random, items: list[tuple[int, float]]) -> list[tuple]:
    """Навыки задания с небольшим разбросом весов."""
    result = []
    for skill_id, weight in items:
        value = round(min(0.90, max(0.50, weight + rng.uniform(-0.04, 0.04))), 2)
        result.append((skill_id, value))
    result.sort(key=lambda item: item[1], reverse=True)
    return result


def _code_table(table: dict[str, str], order: list[str]) -> tuple:
    """Блок таблицы: буквы в шапке, коды во второй строке."""
    return (
        "table",
        {
            "header": [letter.upper() for letter in order],
            "rows": [[table[letter] for letter in order]],
        },
    )


# ------------------------------------------------------- (а) префиксный код


def gen_prefix_decode(rng: random.Random) -> dict:
    """Декодирование двоичной цепочки по таблице с префиксным кодом."""
    word = rng.choice(WORDS_PLAIN)
    letters = sorted(set(word))
    spare = [letter for letter in LETTER_POOL if letter not in word]
    order = letters + rng.sample(spare, rng.randint(1, 2))
    rng.shuffle(order)
    table = dict(zip(order, _prefix_codes(rng, len(order))))
    chain = "".join(table[letter] for letter in word)
    blocks = [
        ("text", "От разведчика было получено сообщение, зашифрованное "
                 "двоичным кодом. В нём использовались только буквы из "
                 "приведённой кодовой таблицы, каждая буква кодировалась "
                 "последовательностью нулей и единиц."),
        _code_table(table, order),
        ("text", "Полученная цепочка символов:"),
        ("formula", chain),
        ("text", "Расшифруйте сообщение. В ответе запишите полученное слово "
                 "строчными буквами, без пробелов и знаков препинания."),
    ]
    return {
        "family": "prefix_decode",
        "blocks": blocks,
        "answer": word,
        "skills": _skills(rng, [(SK_FANO, 0.86), (SK_LETTERS, 0.55)]),
        "data": {"kind": "prefix_decode", "codes": table, "chain": chain},
    }


# ------------------------------------------- (б) несколько вариантов разбора


def gen_count_variants(rng: random.Random) -> dict:
    """Сколько разных расшифровок допускает одна цепочка."""
    chain = ""
    table: dict[str, str] = {}
    order: list[str] = []
    for _ in range(600):
        order = rng.sample(LETTER_POOL, rng.randint(3, 4))
        table = _loose_codes(rng, order, "01")
        chains = _ambiguous_chains(rng, table, 1, tries=80)
        if chains:
            chain = chains[0]
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось собрать неоднозначную цепочку")
    blocks = [
        ("text", "Мальчик шифрует русские слова, записывая вместо каждой "
                 "буквы её код. Используются только буквы из приведённой "
                 "таблицы."),
        _code_table(table, order),
        ("text", "Некоторые цепочки можно расшифровать не одним способом. "
                 "Дана цепочка символов:"),
        ("formula", chain),
        ("text", "Сколько различных расшифровок имеет эта цепочка? "
                 "В ответе запишите только число."),
    ]
    return {
        "family": "count_variants",
        "blocks": blocks,
        "answer": str(len(_parse_all(chain, _invert(table)))),
        "skills": _skills(rng, [(SK_AMBIGUOUS, 0.87), (SK_FANO, 0.52)]),
        "data": {"kind": "count_variants", "codes": table, "chain": chain},
    }


# -------------------------------------------- (в) выбор однозначной цепочки


def gen_pick_unique(rng: random.Random) -> dict:
    """Три цепочки: ровно одна читается единственным способом."""
    word = ""
    unique_chain = ""
    others: list[str] = []
    table: dict[str, str] = {}
    for _ in range(600):
        candidate = rng.choice(WORDS_DISTINCT)
        letters = sorted(set(candidate))
        spare = [letter for letter in LETTER_POOL if letter not in candidate]
        order = letters + rng.sample(spare, rng.randint(1, 2))
        rng.shuffle(order)
        table = _loose_codes(rng, order, "01")
        chain = "".join(table[letter] for letter in candidate)
        if _parse_all(chain, _invert(table)) != [candidate]:
            continue
        others = _ambiguous_chains(rng, table, 2, tries=120)
        if len(others) < 2:
            continue
        word, unique_chain = candidate, chain
        break
    else:  # pragma: no cover
        raise RuntimeError("не удалось собрать три цепочки")

    chains = others + [unique_chain]
    rng.shuffle(chains)
    blocks = [
        ("text", "Валя шифрует русские слова, записывая вместо каждой буквы "
                 "её код. В сообщении присутствуют только буквы из "
                 "приведённого фрагмента кодовой таблицы."),
        _code_table(table, sorted(table)),
        ("text", "Некоторые цепочки можно расшифровать не одним способом. "
                 "Даны три кодовые цепочки:"),
        ("formula", "      ".join(chains)),
        ("text", "Найдите среди них ту, которая имеет только одну "
                 "расшифровку, и запишите в ответе расшифрованное слово."),
    ]
    return {
        "family": "pick_unique",
        "blocks": blocks,
        "answer": word,
        "skills": _skills(rng, [(SK_AMBIGUOUS, 0.80), (SK_FANO, 0.63)]),
        "data": {
            "kind": "pick_unique",
            "codes": table,
            "chains": chains,
        },
    }


# ----------------------------------------------- (г) шифр «буква → символ»


def gen_table_cipher(rng: random.Random) -> dict:
    """Расшифровка цепочки из символов: буквы в слове не повторяются."""
    for _ in range(4000):
        word = rng.choice(WORDS_DISTINCT)
        letters = sorted(set(word))
        spare = [letter for letter in LETTER_POOL if letter not in word]
        order = letters + rng.sample(spare, rng.randint(1, 2))
        rng.shuffle(order)
        table = _loose_codes(rng, order, "".join(SYMBOLS))
        chain = "".join(table[letter] for letter in word)
        if len(chain) > 12:
            continue
        parses = _parse_all(chain, _invert(table))
        if len(parses) > 1 and _distinct_letter(parses) == [word]:
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось собрать символьный шифр")
    blocks = [
        ("text", "Агент передаёт сведения, шифруя каждую букву "
                 "последовательностью символов. В сообщении присутствуют "
                 "только буквы из приведённой кодовой таблицы."),
        _code_table(table, order),
        ("text", "Известно, что буквы в зашифрованном слове не повторяются. "
                 "Определите, какое слово закодировано:"),
        ("formula", chain),
        ("text", "В ответе запишите расшифрованное слово строчными буквами."),
    ]
    return {
        "family": "table_cipher",
        "blocks": blocks,
        "answer": word,
        "skills": _skills(rng, [(SK_PHRASE, 0.85), (SK_TABLE, 0.58)]),
        "data": {"kind": "table_cipher", "codes": table, "chain": chain},
    }


# ------------------------------------------------ (д) шифр «буква → число»


def gen_digit_cipher(rng: random.Random) -> dict:
    """Расшифровка числовой цепочки по фрагменту таблицы с числами."""
    for _ in range(4000):
        word = rng.choice(WORDS_DISTINCT)
        letters = sorted(set(word))
        spare = [letter for letter in LETTER_POOL if letter not in word]
        order = letters + rng.sample(spare, rng.randint(1, 2))
        rng.shuffle(order)
        numbers: set[str] = set()
        while len(numbers) < len(order):
            numbers.add(str(rng.randint(1, 42)))
        table = dict(zip(order, numbers))
        chain = "".join(table[letter] for letter in word)
        if len(chain) > 11:
            continue
        if _parse_all(chain, _invert(table)) == [word]:
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось собрать числовой шифр")
    blocks = [
        ("text", "Витя шифрует русские слова, записывая вместо каждой буквы "
                 "её номер в самодельной таблице. Используются только буквы "
                 "из приведённого фрагмента таблицы."),
        _code_table(table, order),
        ("text", "Определите, какое слово зашифровано в записи:"),
        ("formula", chain),
        ("text", "В ответе запишите расшифрованное слово строчными буквами."),
    ]
    return {
        "family": "digit_cipher",
        "blocks": blocks,
        "answer": word,
        "skills": _skills(rng, [(SK_TABLE, 0.84), (SK_PHRASE, 0.62)]),
        "data": {"kind": "digit_cipher", "codes": table, "chain": chain},
    }


# ------------------------------------------------------ (е) равномерный код


def gen_uniform_bits(rng: random.Random) -> dict:
    """Сколько бит нужно одной букве при равномерном кодировании."""
    letters = rng.choice([9, 11, 12, 17, 20, 25, 33, 40, 47, 60, 70])
    bits = (letters - 1).bit_length()
    blocks = [
        ("text", f"Алфавит некоторого языка содержит {letters} различных "
                 "букв. Каждую букву кодируют равномерным двоичным кодом: "
                 "все кодовые слова имеют одинаковую длину."),
        ("text", "Какое наименьшее количество бит потребуется для "
                 "кодирования одной буквы этого алфавита? В ответе запишите "
                 "только число."),
    ]
    return {
        "family": "uniform_bits",
        "blocks": blocks,
        "answer": str(bits),
        "skills": _skills(rng, [(SK_UNIFORM, 0.86), (SK_LETTERS, 0.52)]),
        "data": {"kind": "uniform_bits", "letters": letters},
    }


def gen_letters_count(rng: random.Random) -> dict:
    """Сколько букв в сообщении при известном объёме и равномерном коде."""
    bits = rng.choice([4, 5, 6])
    length = rng.choice([12, 15, 18, 20, 24, 25, 27, 30, 36, 40, 45])
    total = bits * length
    blocks = [
        ("text", f"Алфавит некоторого языка содержит {2 ** bits} различных "
                 f"букв, и каждая буква кодируется ровно {bits} битами."),
        ("text", f"Сообщение, записанное буквами этого алфавита, занимает "
                 f"{total} бит. Сколько букв содержит сообщение? В ответе "
                 "запишите только число."),
    ]
    return {
        "family": "letters_count",
        "blocks": blocks,
        "answer": str(length),
        "skills": _skills(rng, [(SK_LETTERS, 0.86), (SK_UNIFORM, 0.60)]),
        "data": {"kind": "letters_count", "bits": total, "per_letter": bits},
    }


# --------------------------------------------------------------- диспетчер


def generate(rng: random.Random) -> dict:
    """Случайное задание №2 одного из шести подтипов."""
    roll = rng.random()
    if roll < 0.28:
        return gen_prefix_decode(rng)
    if roll < 0.44:
        return gen_pick_unique(rng)
    if roll < 0.58:
        return gen_count_variants(rng)
    if roll < 0.72:
        return gen_table_cipher(rng)
    if roll < 0.84:
        return gen_digit_cipher(rng)
    if roll < 0.93:
        return gen_uniform_bits(rng)
    return gen_letters_count(rng)


def verify(data: dict) -> str:
    """Независимый пересчёт ответа: цепочка разбирается по таблице заново."""
    kind = data.get("kind")
    if kind in ("prefix_decode", "count_variants", "table_cipher",
                "digit_cipher", "pick_unique"):
        table = dict(data["codes"])
        codes = _invert(table)
        if kind == "count_variants":
            return str(len(_parse_all(data["chain"], codes)))
        if kind == "pick_unique":
            unique = [
                chain for chain in data["chains"]
                if len(_parse_all(chain, codes)) == 1
            ]
            if len(unique) != 1:
                raise ValueError("подходящих цепочек не одна")
            parses = _parse_all(unique[0], codes)
        elif kind == "table_cipher":
            parses = _distinct_letter(_parse_all(data["chain"], codes))
        else:
            parses = _parse_all(data["chain"], codes)
        if len(parses) != 1:
            raise ValueError(f"расшифровка не единственна: {parses}")
        return parses[0].lower()
    if kind == "uniform_bits":
        return str((int(data["letters"]) - 1).bit_length())
    if kind == "letters_count":
        return str(int(data["bits"]) // int(data["per_letter"]))
    raise ValueError(f"неизвестное задание №2: {kind!r}")