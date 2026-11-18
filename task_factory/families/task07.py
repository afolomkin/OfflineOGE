"""Задание №7: сборка адреса в Интернете из фрагментов (ОГЭ)."""

from __future__ import annotations

import itertools
import random

TASK_NUM = 7
LETTERS = "АБВГДЕЖ"

PROTOCOLS = ("http", "https", "ftp")
SERVERS = ("org.net", "school.ru", "class.edu.ru", "museum.ru", "library.org")
FOLDERS = ("docs", "files", "materials", "books")
FILES = (
    "sotr.pdf", "otchet.doc", "index.html", "page.htm",
    "arhiv.zip", "lesson.html", "rules.pdf", "photo.zip",
)

EMAIL_LOCALS = ("anna.belova", "ivan.petrov", "olga.smirnova", "petr.orlov")
EMAIL_NAMES = ("anna", "ivan", "olga", "petr", "student")
EMAIL_DOMAINS = ("school.ru", "mail.ru", "class.edu.ru", "org.net")

URL_SKILLS = [36, 37, 34, 76]


def _skills(rng: random.Random, skill_ids: list[int]) -> list[tuple[int, float]]:
    """Возвращает от одного до трёх навыков с допустимыми весами."""
    chosen = rng.sample(skill_ids, k=min(len(skill_ids), rng.randint(1, 3)))
    return [(skill, round(rng.uniform(0.5, 0.9), 2)) for skill in chosen]


def _last_letter(count: int) -> str:
    """Буква, которой заканчивается нумерация фрагментов."""
    return LETTERS[count - 1]


def _unique(pieces: list[str], target: str) -> bool:
    """Проверяет, что целевой адрес собирается ровно одним порядком."""
    found = 0
    for order in itertools.permutations(pieces):
        if "".join(order) == target:
            found += 1
            if found > 1:
                return False
    return found == 1


def _pack(rng: random.Random, target: str, pieces: list[str]) -> tuple[dict, str]:
    """Раскладывает фрагменты по буквам; порядок букв перемешан."""
    display = list(pieces)
    answer = ""
    for _ in range(50):
        rng.shuffle(display)
        fragments = dict(zip(LETTERS, display))
        by_piece = {piece: letter for letter, piece in fragments.items()}
        answer = "".join(by_piece[piece] for piece in pieces)
        if answer != LETTERS[:len(pieces)]:
            break
    if "".join(fragments[label] for label in answer) != target:
        raise ValueError("не удалось разложить фрагменты по буквам")
    return fragments, answer


# ---------------------------------------------------------------- URL


def _url_fragments(rng: random.Random) -> tuple[dict, list[str]]:
    """Фрагменты адреса файла: протокол, сервер, каталог, имя файла."""
    protocol = rng.choice(PROTOCOLS)
    server = rng.choice(SERVERS)
    filename = rng.choice(FILES)
    list_name, extension = filename.rsplit(".", 1)
    first_label, other_labels = server.split(".", 1)
    other_labels = "." + other_labels
    folder = rng.choice(FOLDERS) if rng.random() < 0.3 else None
    if folder:
        # семь фрагментов: имя папки склеено со слэшем
        pieces = [
            protocol, "://", first_label, other_labels, "/",
            f"{folder}/", filename,
        ]
    else:
        roll = rng.random()
        if roll < 0.8:
            pieces = [
                protocol, "://", first_label, other_labels, "/",
                list_name, "." + extension,
            ]
        elif roll < 0.92:
            pieces = [protocol, "://", first_label, other_labels, "/", filename]
        else:
            pieces = [protocol, "://", server, "/", filename]
    parts = {
        "protocol": protocol,
        "server": server,
        "filename": filename,
        "folder": folder,
    }
    return parts, pieces


def _url_task(rng: random.Random) -> dict:
    """Задание на адрес файла на сервере — основной вид задания №7."""
    while True:
        parts, pieces = _url_fragments(rng)
        target = "".join(pieces)
        if len(set(pieces)) == len(pieces) and _unique(pieces, target):
            break
    filename = parts["filename"]
    server = parts["server"]
    folder = parts["folder"]
    prompt = (
        f"Доступ к файлу {filename}, находящемуся на сервере {server}, "
        f"осуществляется по протоколу {parts['protocol']}."
    )
    if folder:
        prompt += f" Файл расположен в папке {folder}."
    prompt += (
        f" Фрагменты адреса файла закодированы буквами от А до "
        f"{_last_letter(len(pieces))}. Запишите последовательность этих букв, "
        "кодирующую адрес указанного файла в сети Интернет."
    )
    fragments, answer = _pack(rng, target, pieces)
    return _spec("fragments_url", prompt, fragments, target, answer,
                 _skills(rng, URL_SKILLS))


# -------------------------------------------------------------- e-mail


def _email_fragments(rng: random.Random) -> tuple[str, list[str], str, str]:
    """Фрагменты адреса почты: имя, «@», метки домена."""
    while True:
        dotted = rng.random() < 0.5
        local = rng.choice(EMAIL_LOCALS if dotted else EMAIL_NAMES)
        domain = rng.choice(EMAIL_DOMAINS)
        head, tail = local.split(".", 1) if "." in local else (local, "")
        pieces = [head] + ([f".{tail}"] if tail else [])
        labels = domain.split(".", 1)
        pieces.append("@")
        pieces.extend([labels[0], "." + labels[1]])
        if not 5 <= len(pieces) <= 6:
            continue
        if len(set(pieces)) != len(pieces):
            continue
        target = "".join(pieces)
        if _unique(pieces, target):
            return target, pieces, local, domain


def _email_task(rng: random.Random) -> dict:
    """Задание на адрес электронной почты из фрагментов."""
    target, pieces, local, domain = _email_fragments(rng)
    prompt = (
        f"Пользователь {local} имеет почтовый ящик на сервере {domain}. "
        f"Фрагменты адреса электронной почты закодированы буквами от А до "
        f"{_last_letter(len(pieces))}. Запишите последовательность этих букв, "
        "кодирующую адрес указанного почтового ящика в сети Интернет."
    )
    fragments, answer = _pack(rng, target, pieces)
    return _spec("fragments_email", prompt, fragments, target, answer,
                 _skills(rng, [33]))


# ----------------------------------------------------------------- IP


def _ip_fragments(rng: random.Random) -> tuple[str, list[str]]:
    """Фрагменты IP-адреса: октеты с точками, часть октетов разделена."""
    while True:
        octets = rng.sample(range(11, 224), 4)
        pieces = [
            str(octets[0]), f".{octets[1]}",
            f".{octets[2]}", f".{octets[3]}",
        ]
        wanted = rng.choice((5, 5, 6))
        while len(pieces) < wanted:
            index = rng.randrange(len(pieces))
            token = pieces[index]
            prefix = "." if token.startswith(".") else ""
            digits = token[len(prefix):]
            if len(digits) < 2:
                continue
            cut = rng.randint(1, len(digits) - 1)
            pieces[index:index + 1] = [prefix + digits[:cut], digits[cut:]]
        if len(set(pieces)) != len(pieces):
            continue
        target = "".join(pieces)
        if _unique(pieces, target):
            return target, pieces


def _ip_task(rng: random.Random) -> dict:
    """Задание на IP-адрес из фрагментов."""
    target, pieces = _ip_fragments(rng)
    octets = target.split(".")
    prompt = (
        "Узел сети имеет IP-адрес, состоящий из четырёх чисел: "
        f"{', '.join(octets)}. Фрагменты адреса закодированы буквами от А до "
        f"{_last_letter(len(pieces))}. Запишите последовательность этих букв, "
        "кодирующую адрес указанного узла в сети Интернет."
    )
    fragments, answer = _pack(rng, target, pieces)
    return _spec("fragments_ip", prompt, fragments, target, answer,
                 _skills(rng, [35]))


# --------------------------------------------------------------- сборка


def _spec(family: str, prompt: str, fragments: dict, target: str,
          answer: str, skills: list[tuple[int, float]]) -> dict:
    """Спецификация бланка: абзац условия и список фрагментов."""
    lines = [f"{letter}) {piece}" for letter, piece in fragments.items()]
    return {
        "family": family,
        "blocks": [("text", prompt), ("list", lines)],
        "answer": answer,
        "skills": skills,
        "data": {
            "kind": "fragments",
            "fragments": fragments,
            "target": target,
        },
    }


#: Взвешенная «колода» подтипов: 17 URL, 2 e-mail и 1 IP на каждые 20 заданий.
DECK = ["url"] * 17 + ["email"] * 2 + ["ip"]
_deck: list[str] = []
_deck_rng: random.Random | None = None


def _next_kind(rng: random.Random) -> str:
    """Выдаёт подтип из перемешанной колоды: доли 85/10/5 без сильного разброса."""
    global _deck, _deck_rng
    if _deck_rng is not rng or not _deck:
        _deck = list(DECK)
        rng.shuffle(_deck)
        _deck_rng = rng
    return _deck.pop()


def generate(rng: random.Random) -> dict:
    """Создаёт задание №7: чаще всего адрес файла, реже почта и IP."""
    kind = _next_kind(rng)
    if kind == "email":
        return _email_task(rng)
    if kind == "ip":
        return _ip_task(rng)
    return _url_task(rng)


def verify(data: dict) -> str:
    """Независимо пересчитывает ответ, проверяя единственность сборки."""
    if data.get("kind") != "fragments":
        raise ValueError(f"неизвестный подтип задания №7: {data.get('kind')!r}")
    fragments = {str(letter): str(piece) for letter, piece in
                 (data.get("fragments") or {}).items()}
    target = str(data.get("target") or "")
    if not fragments or not target:
        raise ValueError("нет фрагментов или целевого адреса")
    solutions = []
    for order in itertools.permutations(fragments):
        if "".join(fragments[letter] for letter in order) == target:
            solutions.append("".join(order))
    if len(solutions) != 1:
        raise ValueError(
            f"сборка должна быть единственной, найдено: {len(solutions)}"
        )
    return solutions[0]