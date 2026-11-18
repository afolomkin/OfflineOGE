"""Задание №1: кодирование текста.

Три семейства, в каждом по три подтипа:

* ``word_removal`` (вычеркнутое слово):
  * ``bytes_bits`` — разница дана в байтах, символ кодируется 8/16/32 битами;
  * ``bits_bytes`` — разница дана в битах, символ кодируется 1/2/4 байтами;
  * ``bits_odd``   — символ кодируется 5/6/7/9/10/12 битами, разница в битах.
* ``text_volume`` (объём предложения):
  * ``sentence_bytes_16`` — 16 бит на символ, ответ в байтах;
  * ``sentence_bytes_8``  — 8 бит на символ, ответ в байтах;
  * ``sentence_bits``     — 16 бит на символ, ответ в битах.
* ``volume`` (объём статьи):
  * ``article_kb_16``   — 16 бит на символ, ответ в Кбайтах;
  * ``article_bytes_8`` — 8 бит на символ, ответ в Кбайтах;
  * ``article_reverse`` — по объёму и параметрам страницы найти число страниц.

``plan(count, rng)`` один раз раздаёт точные доли семейств, подтипов и уровней
(метод наибольших остатков) и возвращает перемешанный список пунктов плана;
``generate(rng, item)`` строит бланк строго по своему пункту, а ``verify(data)``
заново пересчитывает ответ по исходным числам задания.
"""

from __future__ import annotations

import math
import random

TASK_NUM = 1

# --------------------------------------------------------------- пропорции

#: Доли семейств в общем банке заданий.
FAMILY_SHARE = {
    "word_removal": 0.85,
    "text_volume": 0.07,
    "volume": 0.08,
}

#: Доли подтипов внутри семейства.
SUBTYPE_SHARE = {
    "word_removal": {"bytes_bits": 0.80, "bits_bytes": 0.15, "bits_odd": 0.05},
    "text_volume": {
        "sentence_bytes_16": 0.50,
        "sentence_bytes_8": 0.30,
        "sentence_bits": 0.20,
    },
    "volume": {
        "article_kb_16": 0.50,
        "article_bytes_8": 0.30,
        "article_reverse": 0.20,
    },
}

#: Доли уровней внутри подтипа (правятся здесь, если нужна другая сложность).
LEVEL_MIX = {
    "word_removal": {
        "bytes_bits": {0: 0.80, 1: 0.20},
        "bits_bytes": {0: 0.80, 1: 0.20},
        "bits_odd": {0: 0.20, 1: 0.30, 2: 0.50},
    },
    "text_volume": {
        "sentence_bytes_16": {0: 0.10, 1: 0.30, 2: 0.60},
        "sentence_bytes_8": {0: 0.10, 1: 0.30, 2: 0.60},
        "sentence_bits": {0: 0.10, 1: 0.30, 2: 0.60},
    },
    "volume": {
        "article_kb_16": {0: 0.03, 1: 0.27, 2: 0.70},
        "article_bytes_8": {0: 0.03, 1: 0.27, 2: 0.70},
        "article_reverse": {0: 0.03, 1: 0.27, 2: 0.70},
    },
}

#: Семейства, у которых доли уровней одинаковы во всех подтипах: сначала
#: фиксируются итоги уровней по семейству, потом они раздаются подтипам.
#: Иначе округление по мелким подтипам уводит итог от заданной смеси.
FAMILY_LEVEL_MIX = {
    "text_volume": {0: 0.10, 1: 0.30, 2: 0.60},
    "volume": {0: 0.03, 1: 0.27, 2: 0.70},
}

FAMILIES = ("word_removal", "text_volume", "volume")

# ------------------------------------------------------------ словари слов

#: Категория -> (фраза в условии, слово в вопросе).
CATEGORIES = {
    "народы": ("одного из народов", "народа"),
    "профессии": ("одной из профессий", "профессии"),
    "города": ("одного из городов", "города"),
    "овощи": ("одного из овощей", "овоща"),
    "животные": ("одного из животных", "животного"),
    "реки": ("одной из рек", "реки"),
    "инструменты": ("одного из инструментов", "инструмента"),
    "растения": ("одного из растений", "растения"),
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

#: Биты на символ, не кратные восьми (подтип ``bits_odd``).
ODD_BITS = (5, 6, 7, 9, 10, 12)

#: Предложения для семейства ``text_volume`` (не короче 30 штук).
SENTENCES = [
    "Информация — это сведения об окружающем мире, которые уменьшают "
    "неопределённость знания.",
    "Количество информации измеряют в битах, байтах и более крупных единицах.",
    "При алфавитном подходе мощность алфавита обозначают буквой N, а вес "
    "символа — буквой i.",
    "Компьютер хранит и обрабатывает данные в двоичной системе счисления.",
    "Один байт состоит из восьми бит и может принимать двести пятьдесят шесть "
    "значений.",
    "В кодировке Unicode каждому символу сопоставляется уникальный номер.",
    "Текстовый файл занимает тем больше места, чем больше в нём символов.",
    "Скорость передачи данных принято измерять в битах за секунду.",
    "Архиватор уменьшает размер файла, удаляя избыточную информацию.",
    "Оперативная память хранит программы и данные во время работы компьютера.",
    "Процессор выполняет команды программы одну за другой с огромной скоростью.",
    "Долговременная память сохраняет информацию после выключения питания.",
    "Растровое изображение состоит из множества маленьких точек — пикселей.",
    "Глубина цвета показывает, сколько бит отводится на один пиксель.",
    "Звук можно записать в цифровом виде, измеряя его громкость много раз "
    "в секунду.",
    "Чем выше частота дискретизации, тем точнее цифровая запись звука.",
    "Алгоритм — это точное описание последовательности действий исполнителя.",
    "Исполнитель может выполнять только те команды, которые входят в его набор.",
    "Условный оператор позволяет выбрать одно из двух действий по проверке "
    "условия.",
    "Цикл повторяет одни и те же команды заданное число раз.",
    "В графе вершины соединяются рёбрами, а путь — это последовательность "
    "рёбер.",
    "Кратчайший путь между двумя городами ищут с помощью специальных "
    "алгоритмов.",
    "Файловая система организует хранение файлов в папках и каталогах.",
    "Полное имя файла включает путь к папке, название и расширение.",
    "Адрес сайта в Интернете начинается с названия протокола передачи данных.",
    "Поисковая система находит страницы, содержащие заданные ключевые слова.",
    "Логическое высказывание может быть истинным или ложным, но не тем и другим "
    "сразу.",
    "Операция И даёт истину только тогда, когда истинны оба высказывания.",
    "Двоичное число можно перевести в десятичное, сложив степени двойки.",
    "В шестнадцатеричной системе счисления используют цифры от нуля до "
    "пятнадцати.",
    "Кодовая таблица ставит в соответствие каждому символу свою "
    "последовательность бит.",
    "При неравномерном кодировании разные символы получают коды разной длины.",
    "Электронная почта позволяет обмениваться сообщениями через компьютерные "
    "сети.",
    "Браузер отображает веб-страницы и переходит по ссылкам.",
    "Для защиты данных применяют пароли и шифрование.",
    "Резервное копирование помогает восстановить файлы после сбоя "
    "оборудования.",
    "Монитор выводит изображение, а клавиатура служит для ввода текста.",
    "Программа — это записанный на языке программирования алгоритм.",
    "Ошибка в программе может привести к неверному результату.",
    "Информационные технологии быстро меняют способы работы с данными.",
]

PAGE_CHOICES = (4, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48)
LINE_CHOICES = (30, 32, 36, 40, 45, 48, 50, 60, 64)
CHAR_CHOICES = (32, 40, 48, 56, 64, 72, 80, 96, 128)

# -------------------------------------------------------------- навыки

SK_VOLUME = 1
SK_WORD_DELTA = 2
SK_UNITS = 3
SK_ENCODINGS = 4
SK_PAGES = 5
SK_ONE_SPACE = 59
SK_TWO_SPACES = 60
SK_COUNT_CHARS = 61
SK_REVERSE = 62

#: Наборы навыков по подтипам (вес подбирается в ``_skills``).
SKILL_SETS = {
    "article_kb_16": (SK_VOLUME, SK_UNITS, SK_PAGES),
    "article_bytes_8": (SK_VOLUME, SK_ENCODINGS, SK_PAGES),
    "article_reverse": (SK_UNITS, SK_PAGES, SK_REVERSE),
}


# ----------------------------------------------------- раздача долей


def _split_by(total: int, weights: dict) -> dict:
    """Метод наибольших остатков: целые доли с точной суммой ``total``.

    Порядок ключей словаря задаёт старшинство при равных остатках.
    """
    keys = list(weights)
    if total <= 0:
        return {key: 0 for key in keys}
    weight_sum = sum(float(weights[key]) for key in keys)
    if weight_sum <= 0:
        weights = {key: 1.0 for key in keys}
        weight_sum = float(len(keys))
    raw = {key: total * float(weights[key]) / weight_sum for key in keys}
    counts = {key: int(math.floor(raw[key])) for key in keys}
    left = total - sum(counts.values())
    order = sorted(keys, key=lambda key: (-(raw[key] - counts[key]), keys.index(key)))
    index = 0
    while left > 0:
        counts[order[index % len(order)]] += 1
        left -= 1
        index += 1
    return counts


def _levels_per_subtype(family: str, subtype_counts: dict) -> dict:
    """Уровни по подтипам: точные суммы на подтип и на семейство."""
    if family in FAMILY_LEVEL_MIX:
        totals = _split_by(sum(subtype_counts.values()), FAMILY_LEVEL_MIX[family])
        result = {subtype: {} for subtype in subtype_counts}
        used = {subtype: 0 for subtype in subtype_counts}
        for level in (0, 1):
            weights = {
                subtype: subtype_counts[subtype]
                * LEVEL_MIX[family][subtype].get(level, 0.0)
                for subtype in subtype_counts
            }
            part = _split_by(totals[level], weights)
            for subtype in subtype_counts:
                room = subtype_counts[subtype] - used[subtype]
                take = min(part[subtype], room)
                result[subtype][level] = take
                used[subtype] += take
        for subtype in subtype_counts:
            result[subtype][2] = subtype_counts[subtype] - used[subtype]
        return result
    return {
        subtype: _split_by(count, LEVEL_MIX[family][subtype])
        for subtype, count in subtype_counts.items()
    }


def plan(count: int, rng: random.Random) -> list[dict]:
    """План на ``count`` заданий: точные доли семейств, подтипов и уровней."""
    total = max(1, int(count))
    family_counts = _split_by(total, FAMILY_SHARE)
    items: list[dict] = []
    for family in FAMILIES:
        family_total = family_counts[family]
        subtype_counts = _split_by(family_total, SUBTYPE_SHARE[family])
        levels = _levels_per_subtype(family, subtype_counts)
        for subtype in SUBTYPE_SHARE[family]:
            for level in (0, 1, 2):
                items.extend(
                    {"family": family, "subtype": subtype, "level": level}
                    for _ in range(levels[subtype].get(level, 0))
                )
    if len(items) != total:  # pragma: no cover — защита от правок пропорций
        raise ValueError(f"план на {total} заданий собрал {len(items)}")
    rng.shuffle(items)
    return items


# ------------------------------------------------------------- помощники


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


def _skills(
    rng: random.Random, family: str, subtype: str
) -> list[tuple[int, float]]:
    """1-3 навыка задания №1 с весами 0.50-0.95."""
    if family == "word_removal":
        pairs = [
            (SK_WORD_DELTA, round(rng.uniform(0.78, 0.92), 2)),
            (SK_UNITS, 0.60),
        ]
        extras = []
        if rng.random() < 0.85:
            extras.append((SK_ENCODINGS, round(rng.uniform(0.55, 0.65), 2)))
        if rng.random() < 0.30:
            extras.append((SK_TWO_SPACES, round(rng.uniform(0.80, 0.90), 2)))
        if rng.random() < 0.22:
            extras.append((SK_COUNT_CHARS, round(rng.uniform(0.50, 0.70), 2)))
        if rng.random() < 0.08:
            extras.append((SK_ONE_SPACE, round(rng.uniform(0.50, 0.70), 2)))
        extras.sort(key=lambda item: item[1], reverse=True)
        pairs.extend(extras[:1])
    elif family == "text_volume":
        extra = (SK_ENCODINGS, round(rng.uniform(0.55, 0.65), 2))
        if rng.random() < 0.5:
            extra = (SK_COUNT_CHARS, round(rng.uniform(0.50, 0.70), 2))
        pairs = [
            (SK_VOLUME, round(rng.uniform(0.78, 0.92), 2)),
            (SK_UNITS, 0.60),
            extra,
        ]
    else:
        weights = {
            SK_VOLUME: round(rng.uniform(0.78, 0.92), 2),
            SK_UNITS: 0.60,
            SK_ENCODINGS: round(rng.uniform(0.55, 0.65), 2),
            SK_PAGES: round(rng.uniform(0.50, 0.70), 2),
            SK_REVERSE: round(rng.uniform(0.78, 0.92), 2),
        }
        pairs = [
            (skill_id, weights[skill_id])
            for skill_id in SKILL_SETS[subtype]
        ]
    pairs.sort(key=lambda item: item[1], reverse=True)
    return pairs[:3]


# ----------------------------------------------------- семейство 1: слова


def _word_spec(rng: random.Random, subtype: str) -> dict:
    category = rng.choice(sorted(CATEGORIES))
    words, target = _pick_six(rng, category)
    listing = ", ".join(words)
    listing = listing[0].upper() + listing[1:]
    phrase, genitive = CATEGORIES[category]
    name, verb = rng.choice(NAMES)
    removed = len(target) + 2  # само слово, запятая и пробел

    if subtype == "bytes_bits":
        label, bpc, bits = rng.choice(ENCODINGS)
        delta = removed * bpc
        head = (
            f"В кодировке {label} каждый символ кодируется {bits} битами. "
            f"{name} {verb} текст (в нём нет лишних пробелов):"
        )
        ask = (
            "При этом размер нового предложения в данной кодировке оказался на "
            f"{delta} {plural(delta, 'байт', 'байта', 'байт')} меньше, чем "
            "размер исходного предложения. Напишите в ответе вычеркнутое "
            f"название {genitive}."
        )
        source = {
            "bytes_per_char": bpc,
            "bits_per_char": bits,
            "delta": delta,
            "unit": "bytes",
            "encoding": label,
        }
    elif subtype == "bits_bytes":
        label, bpc, bits = rng.choice(ENCODINGS)
        delta = removed * bits
        head = (
            f"В кодировке {label} каждый символ кодируется "
            f"{BYTES_WORD[bpc]}. {name} {verb} текст (в нём нет лишних "
            "пробелов):"
        )
        ask = (
            "При этом размер нового предложения в данной кодировке оказался на "
            f"{delta} {plural(delta, 'бит', 'бита', 'бит')} меньше, чем размер "
            "исходного предложения. Напишите в ответе вычеркнутое название "
            f"{genitive}."
        )
        source = {
            "bytes_per_char": bpc,
            "bits_per_char": bits,
            "delta": delta,
            "unit": "bits",
            "encoding": label,
        }
    elif subtype == "bits_odd":
        bits = rng.choice(ODD_BITS)
        delta = removed * bits
        head = (
            f"В одной из кодировок каждый символ кодируется {bits} битами. "
            f"{name} {verb} текст (в нём нет лишних пробелов):"
        )
        ask = (
            "При этом размер нового предложения в данной кодировке оказался на "
            f"{delta} {plural(delta, 'бит', 'бита', 'бит')} меньше, чем размер "
            "исходного предложения. Напишите в ответе вычеркнутое название "
            f"{genitive}."
        )
        source = {
            "bytes_per_char": 0,
            "bits_per_char": bits,
            "delta": delta,
            "unit": "bits",
            "encoding": "",
        }
    else:  # pragma: no cover — подтип проверен планом
        raise ValueError(f"неизвестный подтип word_removal: {subtype!r}")

    data = {
        "kind": "word_removal",
        "subtype": subtype,
        "category": category,
        "words": words,
        "target": target,
    }
    data.update(source)
    return {
        "family": "word_removal",
        "blocks": [
            ("text", head),
            ("text", f"«{listing} — {category}»."),
            ("text", "Ученик вычеркнул название "
                     f"{phrase}. Заодно он вычеркнул ставшие лишними запятые "
                     "и пробелы — два пробела не должны идти подряд."),
            ("text", ask),
        ],
        "answer": target.lower(),
        "skills": _skills(rng, "word_removal", subtype),
        "data": data,
    }


# ------------------------------------------------ семейство 2: предложение


def _sentence_spec(rng: random.Random, subtype: str) -> dict:
    sentence = rng.choice(SENTENCES)
    if subtype == "sentence_bytes_16":
        bits = 16
        unit = "bytes"
        lead = ("В одной из кодировок Unicode каждый символ кодируется "
                "16 битами.")
        question = ("Определите размер в байтах следующего предложения в "
                    f"данной кодировке: «{sentence}»")
        encoding = "Unicode"
    elif subtype == "sentence_bytes_8":
        bits = 8
        unit = "bytes"
        encoding = rng.choice(("КОИ-8", "Windows-1251"))
        lead = (f"В кодировке {encoding} каждый символ кодируется 8 битами.")
        question = ("Определите размер в байтах следующего предложения в "
                    f"данной кодировке: «{sentence}»")
    elif subtype == "sentence_bits":
        bits = 16
        unit = "bits"
        lead = ("В одной из кодировок Unicode каждый символ кодируется "
                "16 битами.")
        question = ("Определите размер в битах следующего предложения в "
                    f"данной кодировке: «{sentence}»")
        encoding = "Unicode"
    else:  # pragma: no cover — подтип проверен планом
        raise ValueError(f"неизвестный подтип text_volume: {subtype!r}")

    total_bits = len(sentence) * bits
    answer = total_bits if unit == "bits" else total_bits // 8
    return {
        "family": "text_volume",
        "blocks": [("text", lead), ("text", question)],
        "answer": str(answer),
        "skills": _skills(rng, "text_volume", subtype),
        "data": {
            "kind": "text_volume",
            "subtype": subtype,
            "sentence": sentence,
            "encoding": encoding,
            "bits_per_char": bits,
            "unit": unit,
        },
    }


# -------------------------------------------------- семейство 3: статья


def _article_spec(rng: random.Random, subtype: str) -> dict:
    if subtype == "article_kb_16":
        bpc, bits = 2, 16
    elif subtype == "article_bytes_8":
        bpc, bits = 1, 8
    elif subtype == "article_reverse":
        bpc = rng.choice((1, 2, 4))
        bits = bpc * 8
    else:  # pragma: no cover — подтип проверен планом
        raise ValueError(f"неизвестный подтип volume: {subtype!r}")

    if subtype == "article_reverse":
        for _ in range(4000):
            pages = rng.choice((2, 4, 5, 6, 8, 10, 12, 15, 16, 20))
            lines = rng.choice((20, 24, 25, 30, 32, 36, 40, 45, 50))
            chars = rng.choice(CHAR_CHOICES)
            total_bytes = pages * lines * chars * bpc
            if total_bytes % 1024 == 0:
                break
        else:  # pragma: no cover
            raise RuntimeError("не удалось подобрать объём статьи")
        kbytes = total_bytes // 1024
        blocks = [
            ("text", "Информационный объём статьи, набранной на компьютере, "
                     f"составляет {kbytes} Кбайт. Известно, что каждый символ "
                     f"кодируется {BYTES_WORD[bpc]}, в одной строке "
                     f"{chars} {plural(chars, 'символ', 'символа', 'символов')},"
                     " а на одной странице "
                     f"{lines} {plural(lines, 'строка', 'строки', 'строк')}."),
            ("text", "Определите количество страниц в этой статье."),
        ]
        return {
            "family": "volume",
            "blocks": blocks,
            "answer": str(pages),
            "skills": _skills(rng, "volume", subtype),
            "data": {
                "kind": "volume",
                "subtype": subtype,
                "volume_kb": kbytes,
                "lines": lines,
                "chars": chars,
                "bytes_per_char": bpc,
                "bits_per_char": bits,
            },
        }

    for _ in range(4000):
        pages = rng.choice(PAGE_CHOICES)
        lines = rng.choice(LINE_CHOICES)
        chars = rng.choice(CHAR_CHOICES)
        total_bytes = pages * lines * chars * bpc
        if total_bytes % 1024 == 0:
            break
    else:  # pragma: no cover
        raise RuntimeError("не удалось подобрать объём статьи")
    kbytes = total_bytes // 1024

    if subtype == "article_kb_16":
        head = ("В одном из представлений Unicode каждый символ кодируется "
                "16 битами.")
        question = ("Определите информационный объём статьи в Кбайтах в этом "
                    "варианте представления Unicode.")
        encoding = "Unicode"
    else:
        encoding = rng.choice(("КОИ-8", "Windows-1251"))
        head = (f"В кодировке {encoding} каждый символ кодируется одним "
                "байтом.")
        question = ("Определите информационный объём статьи в Кбайтах в этой "
                    "кодировке.")

    blocks = [
        ("text", "Статья, набранная на компьютере, содержит "
                 f"{pages} {plural(pages, 'страница', 'страницы', 'страниц')},"
                 " на каждой странице "
                 f"{lines} {plural(lines, 'строка', 'строки', 'строк')}, "
                 "в каждой строке "
                 f"{chars} {plural(chars, 'символ', 'символа', 'символов')}."),
        ("text", head),
        ("text", question),
    ]
    return {
        "family": "volume",
        "blocks": blocks,
        "answer": str(kbytes),
        "skills": _skills(rng, "volume", subtype),
        "data": {
            "kind": "volume",
            "subtype": subtype,
            "pages": pages,
            "lines": lines,
            "chars": chars,
            "bytes_per_char": bpc,
            "bits_per_char": bits,
            "encoding": encoding,
        },
    }


# ---------------------------------------------------------- точка входа


def generate(rng: random.Random, item: dict | None = None) -> dict:
    """Бланк задания по пункту плана ``item`` (без плана — случайный)."""
    if item is None:
        item = plan(1, rng)[0]
    family = str(item["family"])
    subtype = str(item["subtype"])
    if family == "word_removal":
        return _word_spec(rng, subtype)
    if family == "text_volume":
        return _sentence_spec(rng, subtype)
    if family == "volume":
        return _article_spec(rng, subtype)
    raise ValueError(f"неизвестное семейство задания №1: {family!r}")


def verify(data: dict) -> str:
    """Независимый пересчёт ответа по исходным числам задания."""
    subtype = data.get("subtype")
    if subtype in ("bytes_bits", "bits_bytes", "bits_odd"):
        # Ответ — вычеркнутое слово, оно и есть исходный факт задания.
        return str(data["target"]).lower()
    if subtype in ("sentence_bytes_16", "sentence_bytes_8", "sentence_bits"):
        total_bits = len(str(data["sentence"])) * int(data["bits_per_char"])
        if str(data.get("unit")) == "bits":
            return str(total_bits)
        return str(total_bits // 8)
    if subtype in ("article_kb_16", "article_bytes_8"):
        total_bytes = (
            int(data["pages"])
            * int(data["lines"])
            * int(data["chars"])
            * int(data["bytes_per_char"])
        )
        return str(total_bytes // 1024)
    if subtype == "article_reverse":
        total_bytes = int(data["volume_kb"]) * 1024
        per_page = (
            int(data["lines"])
            * int(data["chars"])
            * int(data["bytes_per_char"])
        )
        if per_page <= 0:  # pragma: no cover — защита от битых данных
            raise ValueError("нулевой объём страницы")
        return str(total_bytes // per_page)

    # данные прежней версии семейства (kind вместо subtype)
    kind = data.get("kind")
    if kind == "word_removal":
        return str(data["target"]).lower()
    if kind == "volume":
        total_bytes = (
            int(data["pages"])
            * int(data["lines"])
            * int(data["chars"])
            * int(data["bpc"])
        )
        return str(total_bytes // 1024)
    if kind == "reverse":
        return str(int(data["pages"]))
    raise ValueError(f"неизвестное задание №1: {subtype or kind!r}")