"""Задание №1: кодирование текста (объём, удаление слова, обратная задача)."""

from __future__ import annotations

import random

TASK_NUM = 1

#: Категория -> (фраза в условии, слово в вопросе).
CATEGORIES = {
    "народы": ("одного из народов", "народа"),
    "профессии": ("одной из профессий", "профессии"),
    "города": ("одного из городов", "города"),
    "овощи": ("одного из овощей", "овоща"),
    "животные": ("одного из животных", "животного"),
    "реки": ("одной из рек", "реки"),
    "инструменты": ("одного из инструментов", "инструмента"),
    "растения": ("одно из растений", "растения"),
    "мультфильмы": ("одного из мультфильмов", "мультфильма"),
    "музыкальные инструменты": (
        "одного из музыкальных инструментов",
        "инструмента",
    ),
}

WORDS = {
    "народы": ["бай", "аэта", "волоф", "кереки", "киргизы", "норвежцы",
               "чуваши", "эскимосы", "якуты", "карелы"],
    "профессии": ["врач", "актёр", "акушер", "генетик", "издатель",
                  "кардиолог", "маляр", "столяр", "токарь", "штурман"],
    "города": ["Астрахань", "Камчатка", "Самара", "Тула", "Псков",
               "Рязань", "Курск", "Омск", "Тверь", "Пермь"],
    "овощи": ["редька", "сельдерей", "кабачок", "турнепс", "топинамбур",
              "шпинат", "патиссон", "тыква", "артишок", "репа"],
    "животные": ["марал", "рысь", "сурок", "куница", "барсук",
                 "ондатра", "росомаха", "лемминг", "тушканчик", "хорёк"],
    "реки": ["Волга", "Ока", "Кама", "Дон", "Урал", "Вятка",
             "Печора", "Ангара", "Лена", "Амур"],
    "инструменты": ["стамеска", "рубанок", "долото", "киянка", "напильник",
                    "кернер", "зубило", "наковальня", "струбцина", "рейсмус"],
    "растения": ["тимофеевка", "ковыль", "мятлик", "осока", "полынь",
                 "тысячелистник", "зверобой", "душица", "лабазник", "вьюнок"],
    "мультфильмы": ["Шрек", "Пумба", "Маугли", "Рататуй", "Пиноккио",
                    "Винни-Пух", "Белоснежка", "Малефисента", "Человек-паук",
                    "Конёк-Горбунок"],
    "музыкальные инструменты": ["рог", "баян", "фагот", "гитара", "скрипка",
                                "клавесин", "кастаньеты", "флюгельгорн",
                                "домра", "гобой"],
}

NAMES = [
    ("Костя", "написал"), ("Артём", "написал"), ("Марина", "написала"),
    ("Саша", "написал"), ("Вова", "написал"), ("Ирина", "написала"),
    ("Петя", "написал"), ("Даша", "написала"), ("Миша", "написал"),
    ("Оля", "написала"),
]

#: (подпись кодировки, байт на символ, бит на символ)
ENCODINGS = [
    ("UTF-32", 4, 32),
    ("UTF-16", 2, 16),
    ("КОИ-8", 1, 8),
    ("Windows-1251", 1, 8),
]

BYTES_WORD = {1: "одним байтом", 2: "двумя байтами", 4: "четырьмя байтами"}

SK_WORD_DELTA = 2
SK_UNITS = 3
SK_ENCODINGS = 4
SK_PAGES = 5
SK_VOLUME = 1
SK_ONE_SPACE = 59
SK_TWO_SPACES = 60
SK_COUNT_CHARS = 61
SK_REVERSE = 62


def plural(number: int, one: str, few: str, many: str) -> str:
    tail = abs(number) % 100
    if 11 <= tail <= 14:
        return many
    last = tail % 10
    if last == 1:
        return one
    if 2 <= last <= 4:
        return few
    return many


def _pick_six(rng: random.Random, category: str) -> tuple[list[str], str]:
    """Шесть слов, у одного длина не повторяется — ответ однозначен."""
    pool = list(WORDS[category])
    rng.shuffle(pool)
    words = pool[:6]
    lengths = [len(word) for word in words]
    target = next(
        (word for word in words if lengths.count(len(word)) == 1), words[2]
    )
    return words, target


def _skills(rng: random.Random, family: str) -> list[tuple[int, float]]:
    if family == "word_removal":
        pairs = [(SK_WORD_DELTA, round(rng.uniform(0.78, 0.92), 2)),
                 (SK_UNITS, 0.60)]
        if rng.random() < 0.80:
            pairs.append((SK_ENCODINGS, round(rng.uniform(0.55, 0.65), 2)))
        if rng.random() < 0.28:
            pairs.append((SK_TWO_SPACES, round(rng.uniform(0.8, 0.9), 2)))
        if rng.random() < 0.22:
            pairs.append((SK_COUNT_CHARS, round(rng.uniform(0.5, 0.7), 2)))
        if rng.random() < 0.07:
            pairs.append((SK_ONE_SPACE, round(rng.uniform(0.5, 0.7), 2)))
    elif family == "volume":
        pairs = [(SK_VOLUME, round(rng.uniform(0.78, 0.92), 2))]
        if rng.random() < 0.95:
            pairs.append((SK_UNITS, 0.60))
        if rng.random() < 0.80:
            pairs.append((SK_ENCODINGS, round(rng.uniform(0.55, 0.65), 2)))
        if rng.random() < 0.20:
            pairs.append((SK_COUNT_CHARS, round(rng.uniform(0.5, 0.7), 2)))
        if rng.random() < 0.11:
            pairs.append((SK_PAGES, round(rng.uniform(0.5, 0.7), 2)))
    else:
        pairs = [(SK_REVERSE, round(rng.uniform(0.78, 0.92), 2)),
                 (SK_UNITS, 0.60)]
        if rng.random() < 0.80:
            pairs.append((SK_PAGES, round(rng.uniform(0.5, 0.7), 2)))
        if rng.random() < 0.50:
            pairs.append((SK_ENCODINGS, round(rng.uniform(0.55, 0.65), 2)))
    pairs.sort(key=lambda item: item[1], reverse=True)
    return pairs


def gen_word_removal(rng: random.Random) -> dict:
    category = rng.choice(sorted(CATEGORIES))
    enc_label, bpc, bits = rng.choice(ENCODINGS)
    words, target = _pick_six(rng, category)
    listing = ", ".join(words)
    listing = listing[0].upper() + listing[1:]
    delta_bytes = (len(target) + 2) * bpc
    phrase, genitive = CATEGORIES[category]
    name, verb = rng.choice(NAMES)
    blocks = [
        ("text", f"В кодировке {enc_label} каждый символ кодируется "
                 f"{bits} битами. {name} {verb} текст (в нём нет лишних "
                 "пробелов):"),
        ("text", f"«{listing} — {category}»."),
        ("text", f"Ученик вычеркнул название {phrase}. Заодно он вычеркнул "
                 "ставшие лишними запятые и пробелы — два пробела не должны "
                 "идти подряд."),
        ("text", "При этом размер нового предложения в данной кодировке "
                 f"оказался на {delta_bytes} байт меньше, чем размер "
                 "исходного предложения. Напишите в ответе вычеркнутое "
                 f"название {genitive}."),
    ]
    return {
        "family": "word_removal",
        "blocks": blocks,
        "answer": target.lower(),
        "skills": _skills(rng, "word_removal"),
        "data": {
            "kind": "word_removal",
            "words": words,
            "target": target,
            "bpc": bpc,
        },
    }


def gen_volume(rng: random.Random) -> dict:
    bpc = rng.choice([1, 2, 4])
    for _ in range(4000):
        pages = rng.choice([4, 8, 10, 12, 16, 20, 24, 32, 40, 48])
        lines = rng.choice([30, 32, 36, 40, 45, 48, 50, 60, 64])
        chars = rng.choice([32, 40, 48, 56, 64, 72, 80, 96, 128])
        total_bytes = pages * lines * chars * bpc
        if total_bytes % 1024 == 0:
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать объём")
    kbytes = total_bytes // 1024
    word = BYTES_WORD[bpc]
    if bpc == 2:
        prefix = "В одном из представлений Unicode"
        suffix = " в этом варианте представления Unicode"
    elif bpc == 4:
        prefix = "В кодировке UTF-32"
        suffix = " в этой кодировке"
    else:
        prefix = "В кодировке КОИ-8"
        suffix = ""
    blocks = [
        ("text", "Статья, набранная на компьютере, содержит "
                 f"{pages} {plural(pages, 'страница', 'страницы', 'страниц')}, "
                 "на каждой странице "
                 f"{lines} {plural(lines, 'строка', 'строки', 'строк')}, "
                 "в каждой строке "
                 f"{chars} {plural(chars, 'символ', 'символа', 'символов')}."),
        ("text", f"{prefix} каждый символ кодируется {word}. Определите "
                 f"информационный объём статьи в Кбайтах{suffix}."),
    ]
    return {
        "family": "volume",
        "blocks": blocks,
        "answer": str(kbytes),
        "skills": _skills(rng, "volume"),
        "data": {
            "kind": "volume",
            "pages": pages,
            "lines": lines,
            "chars": chars,
            "bpc": bpc,
        },
    }


def gen_reverse(rng: random.Random) -> dict:
    bpc = rng.choice([1, 2, 4])
    for _ in range(4000):
        pages = rng.choice([2, 4, 5, 6, 8, 10, 12, 15, 16, 20])
        lines = rng.choice([20, 24, 25, 30, 32, 36, 40, 45, 50])
        chars = rng.choice([32, 40, 48, 56, 64, 72, 80, 96, 128])
        total_bytes = pages * lines * chars * bpc
        if total_bytes % 1024 == 0:
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать объём")
    kbytes = total_bytes // 1024
    blocks = [
        ("text", "Информационный объём статьи, набранной на компьютере, "
                 f"составляет {kbytes} Кбайт. Известно, что каждый символ "
                 f"кодируется {BYTES_WORD[bpc]}, в одной строке "
                 f"{chars} {plural(chars, 'символ', 'символа', 'символов')}, "
                 "а на одной странице "
                 f"{lines} {plural(lines, 'строка', 'строки', 'строк')}."),
        ("text", "Определите количество страниц в этой статье."),
    ]
    return {
        "family": "reverse",
        "blocks": blocks,
        "answer": str(pages),
        "skills": _skills(rng, "reverse"),
        "data": {
            "kind": "reverse",
            "pages": pages,
            "lines": lines,
            "chars": chars,
            "bpc": bpc,
        },
    }


def generate(rng: random.Random) -> dict:
    """Случайное задание №1 одного из трёх семейств."""
    roll = rng.random()
    if roll < 0.60:
        return gen_word_removal(rng)
    if roll < 0.90:
        return gen_volume(rng)
    return gen_reverse(rng)


def verify(data: dict) -> str:
    """Независимый пересчёт ответа по исходным числам задания."""
    kind = data.get("kind")
    if kind == "word_removal":
        return str(data["target"]).lower()
    if kind == "volume":
        total = (
            int(data["pages"]) * int(data["lines"]) * int(data["chars"])
            * int(data["bpc"])
        )
        return str(total // 1024)
    if kind == "reverse":
        return str(int(data["pages"]))
    raise ValueError(f"неизвестное задание №1: {kind!r}")