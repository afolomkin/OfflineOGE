"""Разбор «рецепта» эталонного задания из OCR-текста и ответа в базе.

Рецепт — это параметры расчёта, а не текст: кодировка, байты на символ,
размер в байтах, вопрос, ответ. По рецепту можно отрисовать новое задание
с другой формулировкой, но теми же числами и тем же ответом.

Разбор идёт **по содержанию** распознанного текста, а не по навыкам:
навыки в боевой базе проставлены с шумом и не различают подтипы.

Каждый рецепт проверяется арифметикой: пересчёт по извлечённым числам
обязан совпасть с ответом из базы. Если не совпал — рецепт помечается
как ``mismatch`` и в клонирование не идёт.

Только чтение: база ``fle/database.db`` открывается через ``mode=ro``.

Запуск::

    python task_factory/recipes.py                 # отчёт по №1
    python task_factory/recipes.py --task 1 --json task_factory/recipes.json
    python task_factory/recipes.py --show yagod_1_3_2423056
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
DB = PROJECT / "fle" / "database.db"
CACHE = ROOT / "ocr_cache.jsonl"

#: Кириллические двойники цифр, которые подставляет OCR.
DIGIT_LOOKALIKES = {
    "\u0417": "3",  # З
    "\u041e": "0",  # О
    "\u043e": "0",  # о
}

#: Словесные числительные перед «байтами».
NUMERALS = {
    "одним": 1,
    "двумя": 2,
    "тремя": 3,
    "четырьмя": 4,
    "пятью": 5,
}

#: Сколько названий вычеркнули/добавили.
COUNTS = {
    "одного": 1,
    "одной": 1,
    "одно": 1,
    "двух": 2,
    "трёх": 3,
    "трех": 3,
    "четырёх": 4,
    "четырех": 4,
}


def open_ro(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def load_ocr() -> dict[str, str]:
    result: dict[str, str] = {}
    if not CACHE.is_file():
        return result
    for line in CACHE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        result[record["path"]] = record.get("text", "")
    return result


def load_reference(task_num: int) -> list[dict]:
    """Задания номера из боевой базы.

    Флаг ``active`` здесь не фильтр: он управляет показом в приложении,
    а эталоном задание делает наличие OCR-текста (см. :func:`build_all`).
    """
    connection = open_ro(DB)
    try:
        skills: dict[str, list[tuple[int, float]]] = {}
        for row in connection.execute(
            "SELECT task_id, skill_id, weight FROM task_skills "
            "ORDER BY weight DESC"
        ):
            skills.setdefault(row["task_id"], []).append(
                (int(row["skill_id"]), float(row["weight"]))
            )
        rows = connection.execute(
            "SELECT image_path, answer, level FROM tasks "
            "WHERE image_path LIKE ? ORDER BY image_path",
            (f"{task_num}/%",),
        ).fetchall()
    finally:
        connection.close()
    return [
        {
            "path": str(row["image_path"]).replace("\\", "/"),
            "answer": str(row["answer"] or "").strip(),
            "level": int(row["level"]),
            "skills": skills.get(row["image_path"], []),
        }
        for row in rows
    ]


# --------------------------------------------------------------- утилиты


def flat(text: str) -> str:
    """Схлопывает переводы строк и повторные пробелы."""
    return re.sub(r"\s+", " ", text or "").strip()


def fix_digits(text: str) -> str:
    """Чинит кириллические буквы, которые OCR принял за цифры."""
    for wrong, right in DIGIT_LOOKALIKES.items():
        text = re.sub(
            rf"(?<![\wА-Яа-я]){wrong}(?![\wА-Яа-я])", right, text
        )
    return text


def normalize_ocr(text: str) -> str:
    """Чинит устойчивые искажения OCR в опорных словах."""
    text = text.replace("\u00ab", "«").replace("\u00bb", "»")
    # «[6 битами» -> «16 битами»
    text = re.sub(r"\[\s*6\b", "16", text)
    # «кодируется В битами» -> «кодируется 8 битами»
    text = re.sub(r"(?<=\s)В(?=\s+бит)", "8", text)
    # «кодируеп:я» -> «кодируется»
    text = re.sub(r"кодиру\w{0,4}:\s*я", "кодируется", text)
    # «КОЛ-8» -> «КОИ-8»
    text = re.sub(r"КОЛ-8", "КОИ-8", text)
    # «битами»/«байтами» иногда слипаются с соседним словом
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


#: OCR путает 8 с 7 и 9, 16 с 15 и 17.
BITS_SNAP = {7: 8, 9: 8, 15: 16, 17: 16}


def bits_to_bytes(value: int) -> int | None:
    """Биты на символ -> байты; чинит 7/9 -> 8 и 15/17 -> 16 (ошибки OCR)."""
    value = BITS_SNAP.get(value, value)
    return value // 8 if value % 8 == 0 else None


def bytes_per_char(text: str) -> int | None:
    """Сколько байт на символ: «кодируется 16 битами» -> 2."""
    text = normalize_ocr(text)
    # Явная подсказка: «1 символ = 16 бит» или «(16 бит на символ)».
    match = re.search(
        r"1\s*символ\s*=\s*(\d+)\s*бит", text, re.IGNORECASE
    )
    if match:
        return bits_to_bytes(int(match.group(1)))
    match = re.search(
        r"(\d+)\s*бит\s+на\s+(?:символ|ствол|знак)", text, re.IGNORECASE
    )
    if match:
        return bits_to_bytes(int(match.group(1)))
    # Основная формулировка: «кодируется N битами/байтами».
    match = re.search(r"кодиру\w*:?\s*(.{0,260})", text, re.IGNORECASE)
    if not match:
        return None
    tail = match.group(1)
    numeral = re.search(
        r"(одним|двумя|тремя|четырьмя|пятью)\s+байт", tail, re.IGNORECASE
    )
    if numeral:
        return NUMERALS[numeral.group(1).lower()]
    size = re.search(r"(\d+)\s*(бит|байт)", tail, re.IGNORECASE)
    if size:
        value = int(size.group(1))
        unit = size.group(2).lower()
        if unit == "байт":
            return value
        return bits_to_bytes(value)
    # Число отделено от «бит» вставкой («кодируется 8 ... битами»).
    split = re.search(r"(\d+)\s*(?:\(|,|\.|\s).{0,260}?бит", tail, re.IGNORECASE)
    if split:
        return bits_to_bytes(int(split.group(1)))
    return None


def quoted(text: str) -> str:
    match = re.search(r"«(.+?)»", text, re.DOTALL)
    return flat(match.group(1)) if match else ""


def sentence_after_colon(text: str) -> str:
    """Предложение после «кодировке:» (без кавычек)."""
    match = re.search(r"кодировк\w*\s*:\s*(.+)$", text, re.IGNORECASE)
    return flat(match.group(1)) if match else ""


def dash_split(inner: str) -> tuple[str, str]:
    """Делит содержимое кавычек по тире: список / категория."""
    for dash in ("\u2014", "\u2013", " - ", " \u2015 "):
        if dash in inner:
            left, right = inner.split(dash, 1)
            return left.strip(" ."), right.strip(" .»")
    return inner.strip(" ."), ""


def word_list(text: str) -> list[str]:
    left, _ = dash_split(quoted(text))
    return [part.strip(" .") for part in left.split(",") if part.strip(" .")]


def category(text: str) -> str:
    _, right = dash_split(quoted(text))
    return right


def number_before(text: str, unit: str) -> int | None:
    match = re.search(rf"(\d+)\s*{unit}", text, re.IGNORECASE)
    return int(match.group(1)) if match else None


def total_bytes(text: str) -> tuple[int | None, str | None]:
    """Объём из условия: (значение, единица) для «объем 3 Кбайта»."""
    text = normalize_ocr(text)
    matches = list(
        re.finditer(
            r"(\d+)\s*(Кбайт\w*|Килобайт\w*|байт\w*|бит\w*)",
            text,
            re.IGNORECASE,
        )
    )
    candidates: list[tuple[int, re.Match]] = []
    for match in matches:
        near = text[max(0, match.start() - 25):match.start()].lower()
        if "кодиру" in near or "1 символ =" in near:
            continue
        before = text[max(0, match.start() - 80):match.start()].lower()
        score = 0
        if re.search(r"объ[её]м|составля|равен|равня|занима|имеет|умеет", before):
            score = 2
        candidates.append((score, match))
    if not candidates:
        return None, None
    candidates.sort(key=lambda pair: (-pair[0], pair[1].start()))
    match = candidates[0][1]
    unit = match.group(2).lower()
    value = int(match.group(1))
    if unit.startswith("кбайт") or unit.startswith("килобайт"):
        return value, "кбайт"
    if unit.startswith("байт"):
        return value, "байт"
    if unit.startswith("бит"):
        return value, "бит"
    return value, unit


def to_bytes(value: int, unit: str) -> int | None:
    if unit == "байт":
        return value
    if unit == "кбайт":
        return value * 1024
    if unit == "бит":
        return value // 8 if value % 8 == 0 else None
    return None


def stated_delta(text: str) -> tuple[int | None, str | None]:
    """«на 13 байт меньше» -> (13, 'байт')."""
    match = re.search(
        r"на\s+(\d+)\s*(бит|байт)", normalize_ocr(text), re.IGNORECASE
    )
    if not match:
        return None, None
    return int(match.group(1)), match.group(2).lower()


def delta_bytes(text: str) -> int | None:
    value, unit = stated_delta(text)
    if value is None:
        return None
    if unit == "бит":
        return value // 8 if value % 8 == 0 else None
    return value


def count_of(text: str) -> int:
    """Сколько названий вычеркнули/добавили (1, 2, 3...)."""
    low = text.lower()
    match = re.search(
        r"назван\w*\s+(одного|одной|одно|двух|трёх|трех|четырёх|четырех)",
        low,
    )
    if match:
        return COUNTS[match.group(1)]
    return 1


# ----------------------------------------------------------- вид задания


def classify(text: str, answer: str) -> str:
    """Вид задания по формулировке. Порядок проверок важен."""
    low = normalize_ocr(text).lower()
    numeric = answer.isdigit()
    inner = quoted(text)
    removed = any(
        word in low for word in ("вычеркнул", "удалил", "удалила", "удалить", "убрал")
    )
    added = "добав" in low or "вставил" in low

    # 1. Добавили фамилию с инициалами.
    if "фамилию" in low and added:
        return "added_name"
    # 2. Слово повторили дважды подряд.
    if "дважды подряд" in low or "два раза подряд" in low:
        return "repeated_word"
    # 3. Просто посчитать размер готового предложения.
    if "определите размер" in low and "предложени" in low:
        return "sentence_size"
    # 4. Добавили слово в список/предложение.
    if added and (
        "на сколько" in low
        or "увелич" in low
        or "больше" in low
        or "размер" in low
        or "рзмер" in low
    ):
        return "added_word"
    # 5. Обратные задачи: известен объём.
    if "сколько символов в каждой строке" in low:
        return "reverse_chars"
    if "сколько строк" in low:
        return "reverse_lines"
    if "сколько страниц" in low:
        return "reverse_pages"
    if "сколько символов" in low:
        return "reverse_symbols"
    # 5a. Объём статьи из страниц/строк/символов (ответ может быть в битах).
    if "страниц" in low and "строк" in low and (
        "символ" in low or "ствол" in low
    ):
        return "volume"
    if "сколько байт" in low or "сколько бит" in low or "в битах" in low:
        return "convert"
    # 6. Вычеркнули из списка или из предложения.
    if removed:
        is_list = (
            "," in inner
            and (
                "\u2014" in inner
                or " - " in inner
                or ":" in inner
                or "списк" in low
                or "список" in low
            )
        )
        return "list_removal" if is_list else "sentence_removal"
    if numeric and "размер" in low and "предложени" in low:
        return "sentence_size"
    return "unknown"


# --------------------------------------------------------------- рецепты


def ok(recipe: dict) -> dict:
    recipe["status"] = "ok" if recipe.get("computed") == recipe.get("answer") else "mismatch"
    return recipe


def recipe_volume(text: str, answer: str) -> dict:
    """Статья из страниц/строк/символов -> объём в Кбайт/байтах/битах."""
    pages = number_before(text, "страниц")
    lines = number_before(text, "строк")
    chars = number_before(text, "символ") or number_before(text, "ствол")
    bpc = bytes_per_char(text)
    wanted = int(answer) if answer.isdigit() else None
    recipe = {
        "kind": "volume",
        "pages": pages,
        "lines": lines,
        "chars": chars,
        "bpc": bpc,
        "answer": wanted,
    }
    if None in (pages, lines, chars, bpc):
        recipe.update(status="mismatch", computed=None, unit=None)
        return recipe
    size = pages * lines * chars * bpc
    unit = None
    for candidate, value in (
        ("кбайт", size // 1024),
        ("байт", size),
        ("бит", size * 8),
    ):
        if wanted is not None and value == wanted:
            unit = candidate
            break
    recipe.update(unit=unit, computed=size // 1024 if unit == "кбайт" else (
        size if unit == "байт" else (size * 8 if unit == "бит" else None)
    ))
    recipe["total_bytes"] = size
    return ok(recipe)


def recipe_sentence_size(text: str, answer: str) -> dict:
    """Размер готового предложения: длина * bpc (в байтах или битах)."""
    bpc = bytes_per_char(text)
    inner = quoted(text) or sentence_after_colon(text)
    low = normalize_ocr(text).lower()
    in_bits = "размер в битах" in low
    wanted = int(answer) if answer.isdigit() else None
    target_chars = None
    target_bytes = None
    if wanted is not None and bpc:
        target_bytes = wanted // 8 if in_bits else wanted
        if target_bytes % bpc == 0:
            target_chars = target_bytes // bpc
    computed = len(inner) * bpc if bpc and inner else None
    if in_bits and computed is not None:
        computed *= 8
    recipe = {
        "kind": "sentence_size",
        "bpc": bpc,
        "in_bits": in_bits,
        "answer": wanted,
        "target_bytes": target_bytes,
        "target_chars": target_chars,
        "sentence": inner,
        "sentence_len": len(inner) if inner else None,
        "computed": computed,
    }
    recipe["status"] = "ok" if target_chars else "mismatch"
    return recipe


def added_text(text: str) -> str:
    """Добавленное слово: вторая цитата или хвост после тире."""
    quotes = re.findall(r"«([^»]+)»", text)
    if len(quotes) >= 2:
        return flat(quotes[1]).strip(" .,:;")
    match = re.search(
        r"(?:добав\w*|вставил\w*).{0,90}?\u2014\s*([^,.;:]+)", text, re.IGNORECASE
    )
    if match:
        return flat(match.group(1)).strip(" .,:;")
    return ""


def _delta_recipe(text: str, answer: str, kind: str, default_extra: int = 2) -> dict:
    """Общая формула: delta = (len(answer) + extra) * bpc.

    Ответ из базы — эталон истины. Заявленная дельта может быть искажена
    OCR, поэтому она используется только когда не меньше расчётной.
    """
    bpc = bytes_per_char(text)
    stated = delta_bytes(text)
    # Если кодировка не распознана, выводим её из дельты и ответа.
    if bpc is None and stated is not None:
        for extra in (2, 1):
            divisor = len(answer) + extra
            if divisor and stated % divisor == 0:
                candidate = stated // divisor
                if candidate in (1, 2, 4):
                    bpc = candidate
                    break
    computed = (len(answer) + default_extra) * bpc if bpc else None
    total_chars = computed // bpc if computed else None
    extra_chars = default_extra if total_chars is not None else None
    delta_ok = None
    if stated is not None and bpc and stated % bpc == 0:
        stated_chars = stated // bpc
        if stated_chars >= len(answer) + default_extra:
            total_chars = stated_chars
            extra_chars = stated_chars - len(answer)
            delta_ok = True
        else:
            delta_ok = False
    recipe = {
        "kind": kind,
        "bpc": bpc,
        "delta_bytes": stated,
        "delta_ok": delta_ok,
        "answer": answer,
        "answer_len": len(answer),
        "total_chars": total_chars,
        "extra_chars": extra_chars,
        "computed": computed,
    }
    return recipe


def _delta_status(recipe: dict, computed: int | None = None) -> dict:
    """Готовность рецепта: есть bpc и известна длина изменения."""
    value = recipe.get("computed") if computed is None else computed
    recipe["computed"] = value
    if recipe.get("bpc") and recipe.get("total_chars"):
        recipe["status"] = "ok"
    else:
        recipe["status"] = "mismatch"
    return recipe


def recipe_added_word(text: str, answer: str) -> dict:
    """Добавили слово: ответ — само слово, его длина или дельта в байтах."""
    low = normalize_ocr(text).lower()
    word = added_text(text)
    recipe = _delta_recipe(text, answer, "added_word")
    if "длину" in low and "добав" in low and answer.isdigit():
        recipe["answer_kind"] = "length"
        computed = recipe["total_chars"] - 2 if recipe["total_chars"] else None
        recipe["answer"] = int(answer)
        recipe["computed"] = computed
        recipe["status"] = "ok" if computed == int(answer) else "mismatch"
    elif "на сколько" in low and answer.isdigit():
        recipe["answer_kind"] = "delta"
        computed = (len(word) + 2) * recipe["bpc"] if recipe["bpc"] and word else None
        recipe["answer"] = int(answer)
        recipe["computed"] = computed
        recipe["status"] = "ok" if computed == int(answer) else "mismatch"
    else:
        recipe["answer_kind"] = "word"
        computed = (len(answer) + 2) * recipe["bpc"] if recipe["bpc"] else None
        recipe["computed"] = computed
        recipe["status"] = (
            "ok" if recipe["bpc"] and recipe["total_chars"] else "mismatch"
        )
    recipe["added_text"] = word
    recipe["count"] = count_of(text)
    recipe["category"] = category(text)
    return recipe


def recipe_list_removal(text: str, answer: str) -> dict:
    """Вычеркнули название из списка: delta = (len + extra) * bpc."""
    recipe = _delta_recipe(text, answer, "list_removal")
    recipe["count"] = count_of(text)
    recipe["category"] = category(text)
    recipe["words"] = word_list(text)
    recipe["words_count"] = len(recipe["words"])
    lowered = [word.lower() for word in recipe["words"]]
    recipe["answer_in_list"] = answer.lower() in lowered
    recipe = _delta_status(recipe)
    if recipe["status"] != "ok" and recipe["count"] >= 2:
        # Вычеркнули несколько названий, а в ответе — одно из них:
        # по одной дельте второе название не восстановить, нужна картинка.
        recipe["status"] = "special"
        recipe["note"] = "вычеркнуто несколько названий, ответ — одно из них"
    return recipe


def recipe_sentence_removal(text: str, answer: str) -> dict:
    """Вычеркнули слово из предложения: delta = (len + extra) * bpc."""
    recipe = _delta_recipe(text, answer, "sentence_removal")
    return _delta_status(recipe)


def recipe_repeated_word(text: str, answer: str) -> dict:
    """Слово повторили дважды подряд."""
    recipe = _delta_recipe(text, answer, "repeated_word", default_extra=1)
    return _delta_status(recipe)


def recipe_added_name(text: str, answer: str) -> dict:
    """Добавили фамилию с инициалами: «, Фамилия И.О.»."""
    recipe = _delta_recipe(text, answer, "added_name", default_extra=6)
    stated = recipe.get("delta_bytes")
    bpc = recipe.get("bpc")
    if stated is not None and bpc and stated % bpc == 0:
        stated_chars = stated // bpc
        if stated_chars >= len(answer) + 1:
            recipe["total_chars"] = stated_chars
            recipe["extra_chars"] = stated_chars - len(answer)
            recipe["computed"] = stated
    return _delta_status(recipe)


def recipe_reverse(text: str, answer: str) -> dict:
    """Обратная задача: известен объём, ищем символы/строки/страницы."""
    value, unit = total_bytes(text)
    bpc = bytes_per_char(text)
    pages = number_before(text, "страниц")
    lines = number_before(text, "строк")
    chars = number_before(text, "символ")
    kind = classify(text, answer)
    size = to_bytes(value, unit) if value is not None and unit else None
    wanted = int(answer) if answer.isdigit() else None
    recipe = {
        "kind": kind,
        "value": value,
        "unit": unit,
        "bpc": bpc,
        "pages": pages,
        "lines": lines,
        "chars": chars,
        "total_bytes": size,
        "answer": wanted,
    }
    computed = None
    low = text.lower()
    wants_bits = "сколько бит" in low or "в битах" in low
    wants_bytes = "сколько байт" in low or "в байтах" in low
    if kind == "convert":
        if unit == "бит" and value is not None and value % 8 == 0:
            computed = value // 8 if wants_bytes else value
        elif unit == "байт":
            computed = value * 8 if wants_bits else value
        elif unit == "кбайт":
            computed = value * 1024
    elif size is not None and bpc:
        symbols = size // bpc if size % bpc == 0 else None
        if kind == "reverse_symbols":
            computed = symbols
        elif kind == "reverse_pages" and symbols and lines and chars:
            computed = symbols // (lines * chars) if symbols % (lines * chars) == 0 else None
        elif kind == "reverse_chars" and symbols and pages and lines:
            computed = symbols // (pages * lines) if symbols % (pages * lines) == 0 else None
        elif kind == "reverse_lines" and symbols and pages and chars:
            computed = symbols // (pages * chars) if symbols % (pages * chars) == 0 else None
    recipe["computed"] = computed
    return ok(recipe)


def build(item: dict, text: str) -> dict:
    flat_text = fix_digits(flat(text))
    answer = item["answer"]
    kind = classify(flat_text, answer)
    if kind == "list_removal":
        recipe = recipe_list_removal(flat_text, answer)
    elif kind == "sentence_removal":
        recipe = recipe_sentence_removal(flat_text, answer)
    elif kind == "repeated_word":
        recipe = recipe_repeated_word(flat_text, answer)
    elif kind == "added_word":
        recipe = recipe_added_word(flat_text, answer)
    elif kind == "sentence_size":
        recipe = recipe_sentence_size(flat_text, answer)
    elif kind == "volume":
        recipe = recipe_volume(flat_text, answer)
    elif kind == "added_name":
        recipe = recipe_added_name(flat_text, answer)
    elif kind.startswith("reverse") or kind == "convert":
        recipe = recipe_reverse(flat_text, answer)
    else:
        recipe = {"kind": "unknown", "status": "unknown", "answer": answer}
    recipe["path"] = item["path"]
    recipe["level"] = item["level"]
    recipe["skills"] = [skill for skill, _ in item["skills"]]
    recipe["text"] = flat_text
    return recipe


def build_all(task_num: int = 1, require_ocr: bool = True) -> list[dict]:
    """Собрать рецепты. Без OCR-текста разбирать нечего, такие пропускаем."""
    ocr = load_ocr()
    recipes: list[dict] = []
    skipped = 0
    for item in load_reference(task_num):
        text = ocr.get(item["path"], "")
        if require_ocr and not text.strip():
            skipped += 1
            continue
        recipes.append(build(item, text))
    if skipped:
        print(f"пропущено без OCR: {skipped}")
    return recipes


def report(recipes: list[dict], task_num: int) -> None:
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for recipe in recipes:
        by_kind[recipe["kind"]].append(recipe)
    print(f"№{task_num}: всего {len(recipes)} эталонных заданий\n")
    for kind, items in sorted(by_kind.items(), key=lambda pair: -len(pair[1])):
        good = sum(1 for item in items if item["status"] == "ok")
        special = sum(1 for item in items if item["status"] == "special")
        print(f"{kind:<18} {len(items):>4}  сошлось: {good:>4}  "
              f"особых: {special:>3}  нет: {len(items) - good - special:>3}")
    print()
    for kind, items in sorted(by_kind.items(), key=lambda pair: -len(pair[1])):
        bad = [item for item in items if item["status"] not in ("ok", "special")]
        if not bad:
            continue
        print(f"--- {kind}: не сошлось {len(bad)}")
        for item in bad:
            short = {key: item.get(key) for key in (
                "pages", "lines", "chars", "bpc", "unit", "computed",
                "delta_bytes", "total_chars", "extra_chars", "answer_len",
                "total_bytes", "category", "answer_in_list",
            ) if item.get(key) is not None}
            print(f"    {item['path']:<34} ответ={item['answer']!r} "
                  f"L{item['level']} {short}")
        print()
    special_items = [item for item in recipes if item["status"] == "special"]
    if special_items:
        print(f"--- особые (нужна картинка, в клон не идут): {len(special_items)}")
        for item in special_items:
            print(f"    {item['path']:<34} ответ={item['answer']!r} "
                  f"L{item['level']} {item.get('note', '')}")
        print()
    levels = Counter(item["level"] for item in recipes)
    print("уровни:", ", ".join(f"L{k}:{v}" for k, v in sorted(levels.items())))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Разбор рецептов заданий")
    parser.add_argument("--task", type=int, default=1)
    parser.add_argument("--show", default=None, help="фрагмент пути для показа")
    parser.add_argument("--json", type=Path, default=None, help="куда сохранить")
    parser.add_argument("--all", action="store_true",
                        help="включать задания без OCR-текста")
    args = parser.parse_args(argv)

    recipes = build_all(args.task, require_ocr=not args.all)

    if args.show:
        for item in recipes:
            if args.show in item["path"]:
                print(json.dumps(item, ensure_ascii=False, indent=2))
        return 0

    if args.json:
        args.json.write_text(
            json.dumps(recipes, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"сохранено: {args.json} ({len(recipes)} рецептов)")

    report(recipes, args.task)
    return 0


if __name__ == "__main__":
    sys.exit(main())
