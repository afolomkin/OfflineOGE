"""Сборка адаптированного банка заданий №1 в tasks_process/.

Читает извлечённые из fle13112026 данные (source_json/batch*_output.json),
пересобирает каждое задание под Самарский регион и 2027 год, рисует бланк
средствами task_factory/core.py и пишет свою database.db по схеме task_factory.

Запуск:
    python tasks_process/build.py            # собрать всё
    python tasks_process/build.py --check    # только проверить базу
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
sys.path.insert(0, str(REPO / "task_factory"))

import core  # noqa: E402

DB_PATH = ROOT / "database.db"
IMAGES_DIR = ROOT / "images"
SOURCE_DIR = ROOT / "source_json"
TASK_NUM = 1
YEAR = 2027

# ---------------------------------------------------------------- словари


CATEGORIES: dict[str, dict] = {
    "города": {
        "listing": "города",
        "one_of": "одного из городов",
        "genitive": "города",
        "words": ["Самара", "Тольятти", "Сызрань", "Чапаевск", "Жигулёвск",
                  "Кинель", "Отрадный", "Нефтегорск", "Похвистнево",
                  "Новокуйбышевск", "Безенчук", "Сергиевск", "Шентала",
                  "Хворостянка", "Пестравка", "Клявлино"],
    },
    "реки": {
        "listing": "реки",
        "one_of": "одной из рек",
        "genitive": "реки",
        "words": ["Волга", "Самара", "Сок", "Чапаевка", "Кинель", "Уса",
                  "Сызрань", "Кондурча", "Безенчук", "Иржа", "Тергала",
                  "Татьянка", "Большой Кинель", "Малый Кинель"],
    },
    "животные": {
        "listing": "животные",
        "one_of": "одного из животных",
        "genitive": "животного",
        "words": ["сурок", "лось", "косуля", "барсук", "выхухоль", "бобр",
                  "лисица", "куница", "ондатра", "горностай", "заяц", "кабан",
                  "рысь", "орлан", "сом", "судак", "щука", "лещ"],
    },
    "растения": {
        "listing": "растения",
        "one_of": "одного из растений",
        "genitive": "растения",
        "words": ["ковыль", "полынь", "зверобой", "душица", "лабазник",
                  "вьюнок", "тимофеевка", "осока", "мятлик", "тысячелистник",
                  "ромашка", "василёк", "пижма", "солодка", "кувшинка"],
    },
    "профессии": {
        "listing": "профессии",
        "one_of": "одной из профессий",
        "genitive": "профессии",
        "words": ["врач", "токарь", "столяр", "маляр", "штурман", "геодезист",
                  "крановщик", "агроном", "сварщик", "слесарь", "пекарь",
                  "учитель", "механик", "водитель", "инженер"],
    },
    "народы": {
        "listing": "народы",
        "one_of": "одного из народов",
        "genitive": "народа",
        "words": ["чуваши", "мордва", "татары", "башкиры", "марийцы",
                  "удмурты", "калмыки", "казахи", "немцы", "эрзяне",
                  "русские", "корейцы", "армяне", "грузины"],
    },
    "языки программирования": {
        "listing": "языки программирования",
        "one_of": "одного из языков программирования",
        "genitive": "языка программирования",
        "words": ["Python", "Java", "Pascal", "Kotlin", "Swift", "Rust",
                  "Ruby", "Haskell", "Ada", "C++", "Delphi", "Scratch",
                  "Fortran", "Lisp"],
    },
    "озёра": {
        "listing": "озёра",
        "one_of": "одного из озёр",
        "genitive": "озера",
        "words": ["Банное", "Голубое", "Лебяжье", "Круглое", "Долгое",
                  "Тёмное", "Щучье", "Безымянное", "Солёное", "Красивое"],
    },
    "страны": {
        "listing": "страны",
        "one_of": "одной из стран",
        "genitive": "страны",
        "words": ["Россия", "Казахстан", "Беларусь", "Армения", "Киргизия",
                  "Узбекистан", "Азербайджан", "Грузия", "Турция", "Китай"],
    },
    "овощи": {
        "listing": "овощи",
        "one_of": "одного из овощей",
        "genitive": "овоща",
        "words": ["редька", "сельдерей", "кабачок", "турнепс", "топинамбур",
                  "шпинат", "патиссон", "тыква", "артишок", "репа", "морковь",
                  "свёкла", "картофель", "помидор", "огурец"],
    },
    "фрукты": {
        "listing": "фрукты",
        "one_of": "одного из фруктов",
        "genitive": "фрукта",
        "words": ["яблоко", "груша", "слива", "вишня", "абрикос", "персик",
                  "виноград", "арбуз", "дыня", "смородина", "крыжовник",
                  "малина", "земляника", "облепиха"],
    },
    "инструменты": {
        "listing": "инструменты",
        "one_of": "одного из инструментов",
        "genitive": "инструмента",
        "words": ["стамеска", "рубанок", "долото", "киянка", "напильник",
                  "кернер", "зубило", "наковальня", "струбцина", "рейсмус",
                  "молоток", "отвёртка", "пассатижи", "пила"],
    },
    "музыкальные инструменты": {
        "listing": "музыкальные инструменты",
        "one_of": "одного из музыкальных инструментов",
        "genitive": "инструмента",
        "words": ["рог", "баян", "фагот", "гитара", "скрипка", "клавесин",
                  "кастаньеты", "флюгельгорн", "домра", "гобой", "балалайка",
                  "гармонь"],
    },
    "мультфильмы": {
        "listing": "мультфильмы",
        "one_of": "одного из мультфильмов",
        "genitive": "мультфильма",
        "words": ["Шрек", "Пумба", "Маугли", "Рататуй", "Пиноккио",
                  "Белоснежка", "Малефисента", "Чебурашка", "Конёк-Горбунок",
                  "Карлсон"],
    },
    "науки": {
        "listing": "науки",
        "one_of": "одной из наук",
        "genitive": "науки",
        "words": ["физика", "химия", "биология", "география", "история",
                  "астрономия", "математика", "информатика", "экология",
                  "геометрия"],
    },
    "моря": {
        "listing": "моря",
        "one_of": "одного из морей",
        "genitive": "моря",
        "words": ["Каспийское", "Азовское", "Чёрное", "Балтийское",
                  "Аральское", "Белое", "Охотское", "Японское"],
    },
    "рыбы": {
        "listing": "рыбы",
        "one_of": "одной из рыб",
        "genitive": "рыбы",
        "words": ["ёрш", "щука", "бычок", "карась", "судак", "сом", "лещ",
                  "окунь", "жерех", "голавль", "стерлядь", "толстолобик"],
    },
    "млекопитающие": {
        "listing": "млекопитающие",
        "one_of": "одного из млекопитающих",
        "genitive": "млекопитающего",
        "words": ["сурок", "лось", "косуля", "барсук", "выхухоль", "бобр",
                  "лисица", "куница", "ондатра", "горностай", "заяц", "кабан"],
    },
    "птицы": {
        "listing": "птицы",
        "one_of": "одной из птиц",
        "genitive": "птицы",
        "words": ["орлан", "цапля", "чайка", "утка", "гусь", "лебедь",
                  "сова", "дятел", "синица", "скворец", "журавль", "тетерев"],
    },
    "деревья": {
        "listing": "деревья",
        "one_of": "одного из деревьев",
        "genitive": "дерева",
        "words": ["дуб", "клён", "липа", "осина", "берёза", "сосна", "ель",
                  "вяз", "ольха", "тополь", "ясень", "ива"],
    },
    "цветы": {
        "listing": "цветы",
        "one_of": "одного из цветов",
        "genitive": "цветка",
        "words": ["ромашка", "василёк", "пижма", "лютик", "клевер", "мак",
                  "ирис", "тюльпан", "нарцисс", "фиалка"],
    },
    "ягоды": {
        "listing": "ягоды",
        "one_of": "одной из ягод",
        "genitive": "ягоды",
        "words": ["малина", "земляника", "смородина", "крыжовник",
                  "облепиха", "вишня", "брусника", "клюква", "черника",
                  "ежевика"],
    },
    "грибы": {
        "listing": "грибы",
        "one_of": "одного из грибов",
        "genitive": "гриба",
        "words": ["боровик", "подберёзовик", "лисичка", "опёнок",
                  "сыроежка", "груздь", "маслёнок", "подосиновик", "рыжик",
                  "шампиньон"],
    },
    "достопримечательности": {
        "listing": "достопримечательности",
        "one_of": "одной из достопримечательностей",
        "genitive": "достопримечательности",
        "words": ["Самарская Лука", "Жигулёвские горы", "Волжский проспект",
                  "набережная", "Куйбышевская площадь", "Дом со слонами",
                  "площадь Славы", "Монумент Славы", "Самарский метрополитен",
                  "Пушкинский сквер"],
    },
}

#: Синонимы категорий из исходных заданий.
CATEGORY_ALIASES = {
    "города россии": "города",
    "города": "города",
    "реки": "реки",
    "реки россии": "реки",
    "животные": "животные",
    "животных": "животные",
    "растения": "растения",
    "профессии": "профессии",
    "народы": "народы",
    "народности": "народы",
    "языки программирования": "языки программирования",
    "языки": "языки программирования",
    "озёра": "озёра",
    "озера": "озёра",
    "страны": "страны",
    "овощи": "овощи",
    "фрукты": "фрукты",
    "инструменты": "инструменты",
    "музыкальные инструменты": "музыкальные инструменты",
    "мультфильмы": "мультфильмы",
    "науки": "науки",
    "моря": "моря",
    "рыбы": "рыбы",
    "млекопитающие": "млекопитающие",
    "дикие животные": "животные",
    "домашние животные": "животные",
    "животные": "животные",
    "птицы": "птицы",
    "деревья": "деревья",
    "хвойные растения": "деревья",
    "цветы": "цветы",
    "ягоды": "ягоды",
    "плоды растений": "фрукты",
    "грибы": "грибы",
    "достопримечательности": "достопримечательности",
}

NAMES = [
    ("Вова", "написал"), ("Миша", "написал"), ("Саша", "написал"),
    ("Костя", "написал"), ("Артём", "написал"), ("Егор", "написал"),
    ("Данил", "написал"), ("Марина", "написала"), ("Ирина", "написала"),
    ("Даша", "написала"), ("Оля", "написала"), ("Настя", "написала"),
    ("Вика", "написала"), ("Софья", "написала"),
]

ENCODING_LABEL = {
    8: "КОИ-8",
    16: "UTF-16",
    32: "UTF-32",
}

SENTENCES = [
    "Самара стоит на левом берегу Волги при впадении в неё реки Самары.",
    "В 2027 году Самара готовится отметить свой очередной славный юбилей.",
    "Жигулёвские горы на правом берегу Волги называют Самарской Лукой.",
    "В Самарской области работают крупные заводы и научные центры.",
    "Тольятти — второй по величине город Самарской области.",
    "Волга — самая длинная река Европы, и она протекает через наш край.",
    "Жигулёвский заповедник охраняет редкие растения и животных.",
    "На Самарской Луке обитают сурки, косули и орланы-белохвосты.",
    "Через Волгу в Самаре перекинуты мосты, по которым идёт поток машин.",
    "Сызрань, Чапаевск и Новокуйбышевск — города нашего региона.",
    "Осенью в самарских школах начинается новый учебный год.",
    "Ученики готовятся к экзаменам и повторяют пройденный материал.",
    "Информация — это сведения об окружающем мире, которые уменьшают неопределённость знания.",
    "Количество информации измеряют в битах, байтах и более крупных единицах.",
    "Компьютер хранит и обрабатывает данные в двоичной системе счисления.",
    "Один байт состоит из восьми бит и может принимать двести пятьдесят шесть значений.",
    "В кодировке Unicode каждому символу сопоставляется уникальный номер.",
    "Текстовый файл занимает тем больше места, чем больше в нём символов.",
    "Скорость передачи данных принято измерять в битах за секунду.",
    "Оперативная память хранит программы и данные во время работы компьютера.",
    "Процессор выполняет команды программы одну за другой с огромной скоростью.",
    "Долговременная память сохраняет информацию после выключения питания.",
    "Растровое изображение состоит из множества маленьких точек — пикселей.",
    "Глубина цвета показывает, сколько бит отводится на один пиксель.",
    "Алгоритм — это точное описание последовательности действий исполнителя.",
    "Условный оператор позволяет выбрать одно из двух действий по проверке условия.",
    "Цикл повторяет одни и те же команды заданное число раз.",
    "Файловая система организует хранение файлов в папках и каталогах.",
    "Адрес сайта в Интернете начинается с названия протокола передачи данных.",
    "Поисковая система находит страницы, содержащие заданные ключевые слова.",
    "Логическое высказывание может быть истинным или ложным, но не тем и другим сразу.",
    "Двоичное число можно перевести в десятичное, сложив степени двойки.",
    "Шестнадцатеричная система счисления использует цифры от нуля до пятнадцати.",
    "Электронная почта позволяет обмениваться сообщениями через компьютерные сети.",
    "Браузер отображает веб-страницы и переходит по ссылкам.",
    "Для защиты данных применяют пароли и шифрование.",
    "Резервное копирование помогает восстановить файлы после сбоя оборудования.",
    "Монитор выводит изображение, а клавиатура служит для ввода текста.",
    "Программа — это записанный на языке программирования алгоритм.",
    "В 2027 году в Самаре пройдут городские олимпиады по информатике.",
]

ARTICLE_CONTEXTS = [
    "Отчёт о строительстве новой линии самарского метро",
    "Статья о подготовке Самары к празднованию в 2027 году",
    "Доклад о природе Жигулёвского заповедника",
    "Рассказ о Волге и её притоках",
    "Инструкция для участников олимпиады «Самара — 2027»",
    "Материал о достопримечательностях Самарской области",
    "Заметка о жизни городов Самарской области",
    "Справочник юного краеведа Самарского края",
]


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


def resolve_category(raw: str | None) -> str:
    key = (raw or "").strip().lower()
    if key in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[key]
    for alias, name in CATEGORY_ALIASES.items():
        if alias in key or key in alias:
            return name
    return "города"


def pick_six(rng: random.Random, category: str):
    """Шесть слов, у одного длина не повторяется — ответ однозначен."""
    pool = list(CATEGORIES[category]["words"])
    rng.shuffle(pool)
    words = pool[:6]
    lengths = [len(word) for word in words]
    target = next(
        (word for word in words if lengths.count(len(word)) == 1), words[2]
    )
    return words, target


def pick_added(rng: random.Random, category: str):
    """Список из шести слов и добавленное слово (его длина — ответ)."""
    pool = list(CATEGORIES[category]["words"])
    rng.shuffle(pool)
    added = pool[0]
    rest = [word for word in pool[1:] if len(word) != len(added)][:6]
    while len(rest) < 6:
        rest.append(pool[len(rest) + 1])
    return rest, added


def pick_name(rng: random.Random) -> tuple[str, str]:
    return rng.choice(NAMES)


def pronoun(verb: str) -> tuple[str, str]:
    """Местоимение и глагол прошедшего времени по роду."""
    if verb.endswith("а"):
        return "она", "добавила"
    return "он", "добавил"


def year_prefix(rng: random.Random) -> str:
    """Иногда добавляет контекст олимпиады «Самара — 2027»."""
    if rng.random() < 0.35:
        return "При подготовке к олимпиаде «Самара — 2027» "
    return ""


def delta_text(bits: int, removed: int, unit: str) -> tuple[int, str]:
    """Величина изменения и её единица (согласованы с числом символов)."""
    if unit == "bytes" and (removed * bits) % 8 == 0:
        return removed * bits // 8, "bytes"
    return removed * bits, "bits"


def delta_phrase(value: int, unit: str) -> str:
    if unit == "bytes":
        return f"{value} {plural(value, 'байт', 'байта', 'байт')}"
    return f"{value} {plural(value, 'бит', 'бита', 'бит')}"


def encoding_phrase(bits: int, label: str | None) -> str:
    low = (label or "").strip().lower()
    if "windows" in low or "1251" in low:
        return ("В кодировке Windows-1251 каждый символ кодируется "
                f"{bits} битами.")
    if "кои" in low or "koi" in low:
        return f"В кодировке КОИ-8 каждый символ кодируется {bits} битами."
    if "utf-32" in low:
        return "В кодировке UTF-32 каждый символ кодируется 32 битами."
    if "utf-16" in low:
        return "В кодировке UTF-16 каждый символ кодируется 16 битами."
    return (f"В одной из кодировок Unicode каждый символ кодируется "
            f"{bits} битами.")


def skills_for(kind: str, rng: random.Random) -> list[tuple[int, float]]:
    if kind in ("word_removal", "insertion", "text_word_removal",
                "duplication"):
        primary = [(2, round(rng.uniform(0.78, 0.92), 2)), (3, 0.60)]
        extra = [(4, round(rng.uniform(0.55, 0.65), 2))]
        if rng.random() < 0.35:
            extra.append((61, round(rng.uniform(0.50, 0.70), 2)))
        primary.extend(sorted(extra, key=lambda item: item[1], reverse=True)[:1])
        return primary
    if kind in ("text_volume", "char_count", "unit_conversion"):
        return [
            (1, round(rng.uniform(0.78, 0.92), 2)),
            (3, 0.60),
            (4, round(rng.uniform(0.55, 0.65), 2)),
        ]
    return [
        (1, round(rng.uniform(0.78, 0.92), 2)),
        (3, 0.60),
        (5, round(rng.uniform(0.50, 0.70), 2)),
    ]


def statement_text(blocks: list) -> str:
    parts = []
    for kind, payload in blocks:
        if kind in ("text", "raw", "formula"):
            parts.append(str(payload))
        elif kind == "list":
            parts.append("\n".join(str(line) for line in payload or []))
        elif kind == "table":
            header = payload.get("header") or []
            if header:
                parts.append(" | ".join(header))
            for row in payload.get("rows") or []:
                parts.append(" | ".join(str(cell) for cell in row))
    return "\n\n".join(parts)


# --------------------------------------------------- сборка одного задания


def build_word_removal(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    unit = src.get("delta_unit") or ("bytes" if bits % 8 == 0 else "bits")
    category = resolve_category(src.get("category"))
    meta = CATEGORIES[category]
    words, target = pick_six(rng, category)
    removed = len(target) + 2  # слово, запятая и пробел
    delta, unit = delta_text(bits, removed, unit)
    listing = ", ".join(words)
    listing = listing[0].upper() + listing[1:]
    name, verb = pick_name(rng)
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    blocks = [
        ("text", encoding_phrase(bits, label)),
        ("text", f"{year_prefix(rng)}{name} {verb} текст (в нём нет лишних "
                 "пробелов):"),
        ("text", f"«{listing} — {meta['listing']}»."),
        ("text", "Ученик вычеркнул из списка название "
                 f"{meta['one_of']}. Заодно он вычеркнул ставшие лишними "
                 "запятые и пробелы — два пробела не должны идти подряд."),
        ("text", "При этом размер нового предложения в данной кодировке "
                 f"оказался на {delta_phrase(delta, unit)} меньше, чем размер "
                 "исходного предложения. Напишите в ответе вычеркнутое "
                 f"название {meta['genitive']}."),
    ]
    return {
        "family": "word_removal",
        "kind": "word_removal",
        "blocks": blocks,
        "answer": target.lower(),
        "data": {
            "kind": "word_removal",
            "subtype": "bytes_bits" if unit == "bytes" else "bits_bytes",
            "category": category,
            "words": words,
            "target": target,
            "bits_per_char": bits,
            "delta": delta,
            "unit": unit,
            "encoding": label,
        },
    }


def build_insertion(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    unit = src.get("delta_unit") or ("bytes" if bits % 8 == 0 else "bits")
    category = resolve_category(src.get("category"))
    meta = CATEGORIES[category]
    words, added = pick_added(rng, category)
    text = str(src.get("statement") or "")
    if "длину добавленного" in text:
        mode = "length"
    elif "на сколько" in text or "количество байт" in text:
        mode = "delta"
    else:
        mode = "word"
    listing = ", ".join(words)
    listing = listing[0].upper() + listing[1:]
    name, verb = pick_name(rng)
    they, added_verb = pronoun(verb)
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    blocks = [
        ("text", encoding_phrase(bits, label)),
        ("text", f"{year_prefix(rng)}{name} {verb} текст (в нём нет лишних "
                 "пробелов):"),
        ("text", f"«{listing} — {meta['listing']}»."),
        ("text", f"Затем {they} {added_verb} в список ещё одно название "
                 f"{meta['genitive']}. Заодно {they} "
                 f"{added_verb} необходимые запятые и пробелы."),
    ]
    data = {
        "kind": "insertion",
        "subtype": "insert_" + mode,
        "mode": mode,
        "category": category,
        "words": words,
        "added": added,
        "bits_per_char": bits,
        "unit": unit,
        "encoding": label,
    }
    if mode == "delta":
        delta_bits = (len(added) + 2) * bits
        if delta_bits % 8 == 0:
            answer = str(delta_bits // 8)
            data["answer_unit"] = "bytes"
            phrase = delta_phrase(delta_bits // 8, "bytes")
        else:
            answer = str(delta_bits)
            data["answer_unit"] = "bits"
            phrase = delta_phrase(delta_bits, "bits")
        blocks.append(("text", "При этом размер нового предложения в данной "
                               f"кодировке увеличился на {phrase}. Напишите в "
                               "ответе величину увеличения."))
    elif mode == "length":
        delta, unit = delta_text(bits, len(added) + 2, unit)
        data["delta"] = delta
        blocks.append(("text", "При этом размер нового предложения в данной "
                               f"кодировке оказался на {delta_phrase(delta, unit)}"
                               " больше, чем размер исходного предложения. "
                               "Напишите в ответе длину добавленного названия в "
                               "символах."))
        answer = str(len(added))
    else:
        delta, unit = delta_text(bits, len(added) + 2, unit)
        data["delta"] = delta
        blocks.append(("text", "При этом размер нового предложения в данной "
                               f"кодировке оказался на {delta_phrase(delta, unit)}"
                               " больше, чем размер исходного предложения. "
                               f"Напишите в ответе добавленное название "
                               f"{meta['genitive']}."))
        answer = added.lower()
    return {
        "family": "insertion",
        "kind": "insertion",
        "blocks": blocks,
        "answer": answer,
        "data": data,
    }


def build_text_word_removal(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    unit = src.get("delta_unit") or ("bytes" if bits % 8 == 0 else "bits")
    sentence = rng.choice(SENTENCES)
    words = [w.strip(".,—!?«»").lower() for w in sentence.split()]
    words = [w for w in words if w and w.isalpha()]
    target = rng.choice(words)
    delta, unit = delta_text(bits, len(target) + 1, unit)
    name, verb = pick_name(rng)
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    blocks = [
        ("text", encoding_phrase(bits, label)),
        ("text", f"{year_prefix(rng)}{name} {verb} фрагмент текста (в нём нет "
                 "лишних пробелов):"),
        ("text", f"«{sentence}»"),
        ("text", "Ученик вычеркнул из текста одно слово. Заодно он вычеркнул "
                 "ставший лишним пробел — два пробела не должны идти подряд."),
        ("text", "При этом размер нового предложения в данной кодировке "
                 f"оказался на {delta_phrase(delta, unit)} меньше, чем размер "
                 "исходного предложения. Напишите в ответе вычеркнутое слово."),
    ]
    return {
        "family": "word_removal",
        "kind": "text_word_removal",
        "blocks": blocks,
        "answer": target,
        "data": {
            "kind": "text_word_removal",
            "subtype": "text_word",
            "sentence": sentence,
            "target": target,
            "bits_per_char": bits,
            "delta": delta,
            "unit": unit,
            "encoding": label,
        },
    }


def build_duplication(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    sentence = rng.choice(SENTENCES)
    words = [w.strip(".,—!?«»") for w in sentence.split()]
    words = [w for w in words if w and w.isalpha()]
    target = rng.choice(words)
    delta, unit = delta_text(bits, len(target) + 1, "bytes")
    name, verb = pick_name(rng)
    wanted = "хотела" if verb.endswith("а") else "хотел"
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    blocks = [
        ("text", encoding_phrase(bits, label)),
        ("text", f"{year_prefix(rng)}{name} {wanted} написать текст (в нём нет "
                 "лишних пробелов):"),
        ("text", f"«{sentence}»"),
        ("text", "Одно из слов ученик написал два раза подряд, поставив между "
                 "одинаковыми словами один пробел. При этом размер написанного "
                 "предложения в данной кодировке оказался на "
                 f"{delta_phrase(delta, unit)} больше, чем размер нужного "
                 "предложения. Напишите в ответе лишнее слово."),
    ]
    return {
        "family": "duplication",
        "kind": "duplication",
        "blocks": blocks,
        "answer": target.lower(),
        "data": {
            "kind": "duplication",
            "subtype": "duplicate_word",
            "sentence": sentence,
            "target": target,
            "bits_per_char": bits,
            "delta": delta,
            "unit": unit,
            "encoding": label,
        },
    }


def build_char_count(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    answer = int(src.get("db_answer") or 0)
    volume_bits = answer * bits
    volume_bytes = volume_bits // 8
    if volume_bytes >= 1024 and volume_bytes % 1024 == 0:
        value, unit = volume_bytes // 1024, "Кбайт"
        phrase = f"{value} {plural(value, 'Кбайт', 'Кбайта', 'Кбайт')}"
    else:
        value, unit = volume_bytes, "байт"
        phrase = f"{value} {plural(value, 'байт', 'байта', 'байт')}"
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    place = rng.choice(("о строительстве Жигулёвской ГЭС",
                        "о музее «Самара Космическая»",
                        "о реке Волге", "о Самарской Луке",
                        "о набережной Самары"))
    blocks = [
        ("text", encoding_phrase(bits, label)),
        ("text", f"Информационный объём статьи {place} составляет {phrase}. "
                 "Сколько символов содержит статья?"),
    ]
    return {
        "family": "char_count",
        "kind": "char_count",
        "blocks": blocks,
        "answer": str(answer),
        "data": {
            "kind": "char_count",
            "subtype": "char_count",
            "volume_bytes": volume_bytes,
            "bits_per_char": bits,
        },
    }


def build_unit_conversion(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    answer = int(src.get("db_answer") or 0)
    text = str(src.get("statement") or "").lower()
    place = rng.choice(("Архивный документ о реке Волге",
                        "Сообщение о музее «Самара Космическая»",
                        "Текст о Жигулёвском заповеднике",
                        "Заметка о Самарской набережной"))
    if "в битах" in text:
        source_bytes = answer // 8 or 1
        blocks = [
            ("text", f"{place} занимает {source_bytes} "
                     f"{plural(source_bytes, 'байт', 'байта', 'байт')}. Каков "
                     "информационный объём документа в битах?"),
        ]
        data = {"kind": "unit_conversion", "subtype": "bytes_to_bits",
                "source_bytes": source_bytes, "bits_per_char": bits}
    else:
        source_bits = answer * 8
        blocks = [
            ("text", f"{place} имеет информационный объём {source_bits} "
                     f"{plural(source_bits, 'бит', 'бита', 'бит')}. Сколько "
                     "байт занимает это сообщение?"),
        ]
        data = {"kind": "unit_conversion", "subtype": "bits_to_bytes",
                "source_bits": source_bits, "bits_per_char": bits}
    return {
        "family": "unit_conversion",
        "kind": "unit_conversion",
        "blocks": blocks,
        "answer": str(answer),
        "data": data,
    }


def build_article_missing(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    pages = int(src.get("pages") or 1)
    lines = src.get("lines")
    chars = src.get("chars")
    missing = "lines" if lines is None else "chars"
    value = int(src.get("db_answer") or 0)
    if missing == "lines":
        lines = value
    else:
        chars = value
    lines, chars = int(lines), int(chars)
    volume_bytes = pages * lines * chars * bits // 8
    if volume_bytes >= 1024 and volume_bytes % 1024 == 0:
        volume, unit = volume_bytes // 1024, "Кбайт"
    else:
        volume, unit = volume_bytes, "байт"
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    if missing == "lines":
        ask = "Сколько строк на каждой странице?"
    else:
        ask = "Сколько символов в каждой строке?"
    blocks = [
        ("text", f"Документ о Самарской области набран в кодировке {label} "
                 f"({bits} бит на символ). Информационный объём равен "
                 f"{volume} {unit}. Он содержит {pages} "
                 f"{plural(pages, 'страница', 'страницы', 'страниц')}, "
                 + (f"в каждой строке {chars} "
                    f"{plural(chars, 'символ', 'символа', 'символов')}. {ask}"
                    if missing == "lines" else
                    f"на каждой странице {lines} "
                    f"{plural(lines, 'строка', 'строки', 'строк')}. {ask}")),
    ]
    return {
        "family": "volume",
        "kind": "article_missing",
        "blocks": blocks,
        "answer": str(value),
        "data": {
            "kind": "article_missing",
            "subtype": "missing_" + missing,
            "pages": pages,
            "lines": lines,
            "chars": chars,
            "bits_per_char": bits,
            "answer_unit": "bytes",
            "encoding": label,
        },
    }


def build_sentence(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    answer_unit = src.get("answer_unit") or "bytes"
    sentence = rng.choice(SENTENCES)
    total_bits = len(sentence) * bits
    if answer_unit == "bits":
        answer = str(total_bits)
        question = ("Определите размер в битах следующего предложения в данной "
                    f"кодировке: «{sentence}»")
        unit = "bits"
    else:
        answer = str(total_bits // 8)
        question = ("Определите размер в байтах следующего предложения в данной "
                    f"кодировке: «{sentence}»")
        unit = "bytes"
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    blocks = [
        ("text", encoding_phrase(bits, label)),
        ("text", question),
    ]
    return {
        "family": "text_volume",
        "kind": "text_volume",
        "blocks": blocks,
        "answer": answer,
        "data": {
            "kind": "text_volume",
            "subtype": "sentence_bits" if unit == "bits" else "sentence_bytes",
            "sentence": sentence,
            "encoding": label,
            "bits_per_char": bits,
            "unit": unit,
        },
    }


def build_article(src: dict, rng: random.Random) -> dict:
    bits = int(src.get("bits_per_char") or 16)
    pages = int(src.get("pages") or 10)
    lines = int(src.get("lines") or 40)
    chars = int(src.get("chars") or 48)
    answer_unit = (src.get("answer_unit") or "KB").upper()
    if answer_unit in ("KB", "КБ", "КБАЙТ"):
        answer_unit = "KB"
    total_bits = pages * lines * chars * bits
    total_bytes = total_bits // 8
    if answer_unit == "BYTES":
        answer = str(total_bytes)
        question = ("Определите информационный объём текста в байтах в этой "
                    "кодировке.")
    elif answer_unit == "BITS":
        answer = str(total_bits)
        question = ("Определите информационный объём текста в битах в этой "
                    "кодировке.")
    else:
        answer = str(total_bytes // 1024)
        question = ("Определите информационный объём текста в Кбайтах в этой "
                    "кодировке.")
    context = rng.choice(ARTICLE_CONTEXTS)
    label = src.get("encoding") or ENCODING_LABEL.get(bits, "")
    blocks = [
        ("text", f"{context} содержит {pages} "
                 f"{plural(pages, 'страница', 'страницы', 'страниц')}, "
                 f"на каждой странице {lines} "
                 f"{plural(lines, 'строка', 'строки', 'строк')}, в каждой "
                 f"строке {chars} "
                 f"{plural(chars, 'символ', 'символа', 'символов')}."),
        ("text", encoding_phrase(bits, label)),
        ("text", question),
    ]
    return {
        "family": "volume",
        "kind": "volume",
        "blocks": blocks,
        "answer": answer,
        "data": {
            "kind": "volume",
            "subtype": "article_" + answer_unit.lower(),
            "pages": pages,
            "lines": lines,
            "chars": chars,
            "bits_per_char": bits,
            "bytes_per_char": bits // 8 if bits % 8 == 0 else 0,
            "answer_unit": answer_unit,
            "encoding": label,
        },
    }


BUILDERS = {
    "word_removal": build_word_removal,
    "insertion": build_insertion,
    "sentence_volume": build_sentence,
    "article_volume": build_article,
}


def builder_for(src: dict):
    kind = str(src.get("kind") or "")
    statement = str(src.get("statement") or "").lower()
    if kind == "word_removal":
        if "из текста" in statement or "фрагмент стихотворения" in statement:
            return build_text_word_removal
        return build_word_removal
    if kind == "article_volume":
        if any(src.get(field) is None for field in ("pages", "lines", "chars")):
            return build_article_missing
        return build_article
    if kind == "other":
        if "два раза" in statement:
            return build_duplication
        if "сколько символов" in statement:
            return build_char_count
        return build_unit_conversion
    return BUILDERS.get(kind)


def verify(data: dict) -> str:
    kind = data.get("kind")
    if kind == "insertion":
        mode = data.get("mode") or "length"
        if mode == "length":
            return str(len(str(data["added"])))
        if mode == "word":
            return str(data["added"]).lower()
        delta_bits = (len(str(data["added"])) + 2) * int(data["bits_per_char"])
        if data.get("answer_unit") == "bytes":
            return str(delta_bits // 8)
        return str(delta_bits)
    if kind in ("word_removal", "text_word_removal", "duplication"):
        return str(data["target"]).lower()
    if kind == "text_volume":
        total_bits = len(str(data["sentence"])) * int(data["bits_per_char"])
        return str(total_bits if data.get("unit") == "bits" else total_bits // 8)
    if kind == "char_count":
        return str(int(data["volume_bytes"]) * 8 // int(data["bits_per_char"]))
    if kind == "unit_conversion":
        if data.get("subtype") == "bytes_to_bits":
            return str(int(data["source_bytes"]) * 8)
        return str(int(data["source_bits"]) // 8)
    if kind == "article_missing":
        return str(data["lines"] if data.get("subtype") == "missing_lines"
                   else data["chars"])
    if kind == "volume":
        total_bits = (
            int(data["pages"]) * int(data["lines"])
            * int(data["chars"]) * int(data["bits_per_char"])
        )
        unit = str(data.get("answer_unit") or "KB").upper()
        if unit == "BITS":
            return str(total_bits)
        if unit == "BYTES":
            return str(total_bits // 8)
        return str(total_bits // 8 // 1024)
    raise ValueError(f"неизвестный kind: {kind!r}")


# ------------------------------------------------------------------ база


SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_num INTEGER NOT NULL,
    image_path TEXT NOT NULL UNIQUE,
    answer TEXT NOT NULL,
    level INTEGER NOT NULL DEFAULT 0,
    reference_level INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    family TEXT NOT NULL DEFAULT '',
    statement TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}',
    family_title TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS skills (
    skill_id INTEGER PRIMARY KEY,
    task_type INTEGER NOT NULL,
    skill_name TEXT UNIQUE NOT NULL
);
CREATE TABLE IF NOT EXISTS task_skills (
    task_id TEXT NOT NULL,
    skill_id INTEGER NOT NULL,
    weight REAL NOT NULL,
    PRIMARY KEY (task_id, skill_id)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

FAMILY_TITLES = {
    "word_removal": "Вычеркнуть слово",
    "insertion": "Вставить слово",
    "text_volume": "Объём предложения",
    "volume": "Объём статьи",
    "duplication": "Дублирование слова",
    "char_count": "Количество символов",
    "unit_conversion": "Перевод единиц",
}


def load_sources() -> list[dict]:
    items: list[dict] = []
    for path in sorted(SOURCE_DIR.glob("batch*_output.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise SystemExit(f"{path.name}: ожидался JSON-массив")
        items.extend(data)
    if not items:
        raise SystemExit("нет source_json/batch*_output.json")
    return items


def load_skills() -> list[dict]:
    data = json.loads(
        (REPO / "task_factory" / "skills_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    return [
        {
            "skill_id": int(item["skill_id"]),
            "task_type": int(item["task_type"]),
            "skill_name": str(item["skill_name"]),
        }
        for item in data
    ]


def build() -> int:
    sources = load_sources()
    skills = load_skills()
    valid_skills = {s["skill_id"] for s in skills if s["task_type"] == TASK_NUM}
    rng = random.Random(f"{YEAR}-tasks-process")
    records: list[dict] = []
    skipped: list[str] = []

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    for old in (IMAGES_DIR / str(TASK_NUM)).glob("*.png"):
        old.unlink()

    for index, src in enumerate(sources, start=1):
        kind = str(src.get("kind") or "")
        builder = builder_for(src)
        if builder is None:
            skipped.append(f"{src.get('image')} ({kind}): "
                           f"{str(src.get('statement'))[:80]}")
            continue
        spec = builder(src, rng)
        answer = str(spec["answer"]).strip()
        expected = verify(spec["data"]).strip()
        if answer != expected:
            raise SystemExit(
                f"{src.get('image')}: ответ {answer!r} != пересчёт {expected!r}"
            )
        pairs = skills_for(spec["kind"], rng)
        for skill_id, weight in pairs:
            if skill_id not in valid_skills:
                raise SystemExit(f"навык {skill_id} не для задания №1")
            if not 0.4 <= weight <= 0.95:
                raise SystemExit(f"вес навыка {weight} вне 0.4-0.95")
        task_skills = []
        used = set()
        for skill_id, weight in pairs:
            if skill_id in used:
                continue
            used.add(skill_id)
            task_skills.append((skill_id, weight))

        image_rel = f"{TASK_NUM}/{TASK_NUM}_{index}.png"
        core.render(spec, IMAGES_DIR / image_rel, number=TASK_NUM)
        records.append(
            {
                "task_num": TASK_NUM,
                "image_path": image_rel,
                "answer": answer,
                "level": int(src.get("level") or 0),
                "family": spec["family"],
                "family_title": FAMILY_TITLES[spec["family"]],
                "statement": statement_text(spec["blocks"]),
                "data": spec["data"],
                "skills": task_skills,
                "source": src.get("image"),
            }
        )

    if skipped:
        print(f"пропущено (нет генератора): {len(skipped)}")
        for line in skipped:
            print("  -", line)
        return 2

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    connection = sqlite3.connect(DB_PATH)
    try:
        connection.executescript(SCHEMA)
        connection.executemany(
            "INSERT OR REPLACE INTO skills (skill_id, task_type, skill_name) "
            "VALUES (?, ?, ?)",
            [(s["skill_id"], s["task_type"], s["skill_name"]) for s in skills],
        )
        for record in records:
            connection.execute(
                "INSERT INTO tasks (task_num, image_path, answer, level, "
                "reference_level, active, family, family_title, statement, "
                "payload) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    record["task_num"], record["image_path"], record["answer"],
                    record["level"], record["level"], record["family"],
                    record["family_title"], record["statement"],
                    json.dumps(record["data"], ensure_ascii=False),
                ),
            )
            for skill_id, weight in record["skills"]:
                connection.execute(
                    "INSERT OR REPLACE INTO task_skills "
                    "(task_id, skill_id, weight) VALUES (?, ?, ?)",
                    (record["image_path"], skill_id, weight),
                )
        connection.executemany(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [
                ("seed", str(YEAR)),
                ("tasks", str(TASK_NUM)),
                ("count", str(len(records))),
                ("region", "Самарская область"),
                ("year", str(YEAR)),
                (
                    "created_at",
                    datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%S+00:00"
                    ),
                ),
                ("generator_version", "tasks_process-1.0.0"),
                ("source", "fle13112026/database.db, задание №1"),
            ],
        )
        connection.commit()
    finally:
        connection.close()
    print(f"готово: {len(records)} заданий, база {DB_PATH.name}")
    return 0


def check() -> int:
    if not DB_PATH.exists():
        print(f"база не найдена: {DB_PATH}")
        return 1
    from PIL import Image

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    problems: list[str] = []
    try:
        rows = connection.execute(
            "SELECT task_num, image_path, answer, level, reference_level, "
            "active, family, family_title, statement, payload FROM tasks "
            "WHERE task_num = 1 ORDER BY id"
        ).fetchall()
        skills = {
            row["skill_id"]: row
            for row in connection.execute(
                "SELECT * FROM skills WHERE task_type = 1"
            )
        }
        links: dict[str, list] = {}
        for row in connection.execute(
            "SELECT * FROM task_skills"
        ):
            links.setdefault(row["task_id"], []).append(row)
    finally:
        connection.close()

    for row in rows:
        task_id = row["image_path"]
        if not row["answer"].strip():
            problems.append(f"{task_id}: пустой ответ")
        if row["level"] != row["reference_level"]:
            problems.append(f"{task_id}: reference_level != level")
        if row["active"] != 1:
            problems.append(f"{task_id}: active != 1")
        if not row["family_title"].strip():
            problems.append(f"{task_id}: нет названия семейства")
        data = json.loads(row["payload"] or "{}")
        try:
            expected = verify(data).strip()
        except Exception as error:  # noqa: BLE001
            problems.append(f"{task_id}: пересчёт не удался ({error})")
        else:
            if expected != row["answer"].strip():
                problems.append(
                    f"{task_id}: ответ {row['answer']!r} != {expected!r}"
                )
        task_links = links.get(task_id) or []
        if not 1 <= len(task_links) <= 6:
            problems.append(f"{task_id}: навыков {len(task_links)}")
        for link in task_links:
            if link["skill_id"] not in skills:
                problems.append(f"{task_id}: навык {link['skill_id']} чужой")
            if not 0.4 <= link["weight"] <= 0.95:
                problems.append(f"{task_id}: вес {link['weight']} вне 0.4-0.95")
        path = IMAGES_DIR / task_id
        if not path.is_file():
            problems.append(f"{task_id}: нет картинки")
        else:
            try:
                with Image.open(path) as image:
                    image.verify()
            except Exception as error:  # noqa: BLE001
                problems.append(f"{task_id}: PNG не читается ({error})")

    if problems:
        print(f"найдено проблем: {len(problems)}")
        for problem in problems[:60]:
            print("  -", problem)
        return 1
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["family"]] = counts.get(row["family"], 0) + 1
    summary = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    print(f"проверка пройдена: {len(rows)} заданий ({summary})")
    print("задания №2–10 проверяются: py -3.13 tasks_process/build_all.py --check")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Банк заданий №1 (Самара, 2027)")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    return check() if args.check else build()


if __name__ == "__main__":
    sys.exit(main())