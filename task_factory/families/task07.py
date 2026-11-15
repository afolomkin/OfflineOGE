"""Задание №7: адреса в Интернете и файловая структура."""

from __future__ import annotations

import itertools
import random

TASK_NUM = 7
LETTERS = "АБВГДЕЖ"

DOMAINS = ["school.ru", "obrazovanie.ru", "library.ru", "museum.ru"]


def _skills(rng: random.Random, skill_ids: list[int]) -> list[tuple[int, float]]:
    """Возвращает от одного до трёх навыков с допустимыми весами."""
    chosen = skill_ids[:3]
    return [(skill, round(rng.uniform(0.5, 0.9), 2)) for skill in chosen]


def _fragment_task(rng: random.Random, kind: str) -> dict:
    """Создаёт задачу на сборку адреса из однозначных фрагментов."""
    if kind == "email":
        name = rng.choice(["anna", "ivan", "olga", "petr"])
        domain = rng.choice(["school.ru", "mail.ru", "class.edu.ru"])
        target = f"{name}@{domain}"
        pieces = [name, "@", domain]
        skill_ids = [33]
        prompt = (f"Адрес электронной почты {target} записан фрагментами "
                  "в произвольном порядке. Запишите последовательность букв, "
                  "которая кодирует этот адрес. Буквы идут без пробелов.")
    elif kind == "ip":
        octets = rng.sample(range(11, 224), 4)
        target = ".".join(str(part) for part in octets)
        pieces = [f"{part}." for part in octets[:-1]] + [str(octets[-1])]
        skill_ids = [35]
        prompt = (f"IP-адрес {target} записан фрагментами в произвольном "
                  "порядке. Запишите последовательность букв, которая кодирует "
                  "этот адрес. Буквы идут без пробелов.")
    else:
        domain = rng.choice(DOMAINS)
        protocol = rng.choice(["http", "https"])
        directory = rng.choice(["/books", "/news", "/class"])
        filename = rng.choice(["index.html", "about.htm", "page.html"])
        target = f"{protocol}://www.{domain}{directory}/{filename}"
        pieces = [protocol, "://", "www.", domain, directory, "/", filename]
        skill_ids = [37]
        prompt = (f"Доступ к файлу {filename}, находящемуся на сервере "
                  f"www.{domain}, выполняется по протоколу {protocol}. "
                  "Адрес файла записан фрагментами в произвольном порядке. "
                  "Запишите последовательность букв, которая кодирует этот "
                  "адрес. Буквы идут без пробелов.")

    indexed = list(zip(LETTERS, pieces))
    rng.shuffle(indexed)
    labels = [letter for letter, _ in indexed]
    answer = "".join(labels[[piece for _, piece in indexed].index(piece)]
                     for piece in pieces)
    blocks = [
        ("text", prompt),
        ("table", {
            "header": labels,
            "rows": [[piece for _, piece in indexed]],
        }),
    ]
    return {
        "family": f"fragments_{kind}",
        "blocks": blocks,
        "answer": answer,
        "skills": _skills(rng, skill_ids),
        "data": {
            "kind": "fragments",
            "fragments": dict(indexed),
            "target": target,
        },
    }


def _file_address(rng: random.Random) -> dict:
    """Составляет полный URL файла по протоколу, серверу и каталогу."""
    protocol = rng.choice(["http", "https"])
    host = f"www.{rng.choice(DOMAINS)}"
    directory = rng.choice(["/materials", "/archive/2024", "/students"])
    filename = rng.choice(["report.pdf", "schedule.html", "rules.doc"])
    address = f"{protocol}://{host}{directory}/{filename}"
    blocks = [
        ("text", f"Файл {filename} находится на сервере {host}."),
        ("text", f"Доступ выполняется по протоколу {protocol}. "
                 f"Файл хранится в каталоге {directory}."),
        ("text", "Запишите полный адрес файла в Интернете."),
    ]
    return {
        "family": "file_address",
        "blocks": blocks,
        "answer": address,
        "skills": _skills(rng, [36, 76, 37]),
        "data": {
            "kind": "file_address",
            "protocol": protocol,
            "host": host,
            "directory": directory,
            "filename": filename,
        },
    }


def _url_structure(rng: random.Random) -> dict:
    """Проверяет умение выделить доменное имя из URL."""
    protocol = rng.choice(["http", "https"])
    domain = rng.choice(DOMAINS)
    directory = rng.choice(["/catalog/books", "/news", "/lesson/oge"])
    filename = rng.choice(["index.html", "task.pdf", "article.htm"])
    url = f"{protocol}://www.{domain}{directory}/{filename}"
    blocks = [
        ("text", f"Дан адрес: {url}"),
        ("text", "Укажите доменное имя сервера, не включая протокол и www."),
    ]
    return {
        "family": "url_structure",
        "blocks": blocks,
        "answer": domain,
        "skills": _skills(rng, [34]),
        "data": {"kind": "url_structure", "url": url, "domain": domain},
    }


def _page_count(rng: random.Random) -> dict:
    """Подсчитывает страницы заданного каталога по списку адресов."""
    domain = rng.choice(DOMAINS)
    catalog = rng.choice(["/catalog", "/news", "/lessons"])
    pool = ["one.html", "two.html", "three.html", "four.html",
            "five.htm", "index.html"]
    rng.shuffle(pool)
    pages = pool[:rng.randint(3, 5)]
    urls = [f"https://www.{domain}{catalog}/{name}" for name in pages]
    urls.extend([
        f"https://www.{domain}/index.html",
        f"https://www.{domain}{catalog}/logo.png",
        f"https://www.{domain}{catalog}/manual.pdf",
        f"https://www.{domain}{catalog}/archive/old.html",
    ])
    rng.shuffle(urls)
    blocks = [
        ("text", "На сервере размещены страницы и файлы:"),
        ("code", {"lines": urls}),
        ("text", f"Сколько страниц находится непосредственно в каталоге "
                 f"{catalog}?"),
    ]
    return {
        "family": "page_count",
        "blocks": blocks,
        "answer": str(len(pages)),
        "skills": _skills(rng, [79]),
        "data": {"kind": "page_count", "urls": urls, "catalog": catalog},
    }


def _file_tree(rng: random.Random) -> dict:
    """Подсчитывает файлы заданного типа в каталоге и его подкаталогах."""
    root = rng.choice(["school", "library", "museum"])
    has_report = rng.random() < 0.5
    has_schedule = rng.random() < 0.7
    html_paths = []
    documents = ["rules.pdf"]
    if has_schedule:
        documents.append("schedule.html")
        html_paths.append("documents/schedule.html")
    if has_report:
        html_paths.append("documents/archive/report.html")
    archive = ["report.html"] if has_report else ["photos.zip"]
    lines = [
        f"{root}/",
        "├── index.html",
        "├── images/",
        "│   └── logo.png",
        "├── documents/",
    ]
    items = documents + ["archive/"]
    for index, name in enumerate(items):
        last = index == len(items) - 1
        lines.append(f"│   {'└──' if last else '├──'} {name}")
        if name == "archive/":
            for inner_index, inner in enumerate(archive):
                inner_last = inner_index == len(archive) - 1
                lines.append(f"│       {'└──' if inner_last else '├──'} {inner}")
    lines.extend([
        "└── news/",
        "    ├── latest.html",
        "    └── photo.jpg",
    ])
    blocks = [
        ("text", "Дана файловая структура корневого каталога сервера:"),
        ("code", {"lines": lines}),
        ("text", "Сколько файлов с расширением .html находится в "
                 "каталоге documents и его подкаталогах?"),
    ]
    return {
        "family": "file_tree",
        "blocks": blocks,
        "answer": str(len(html_paths)),
        "skills": _skills(rng, [80]),
        "data": {"kind": "file_tree", "lines": lines},
    }


def generate(rng: random.Random) -> dict:
    """Создаёт случайное задание №7 одного из пяти подтипов."""
    kind = rng.choice(["email", "ip", "url", "file", "structure", "pages", "tree"])
    if kind in {"email", "ip", "url"}:
        return _fragment_task(rng, kind)
    if kind == "file":
        return _file_address(rng)
    if kind == "structure":
        return _url_structure(rng)
    if kind == "pages":
        return _page_count(rng)
    return _file_tree(rng)


def verify(data: dict) -> str:
    """Независимо пересчитывает ответ, проверяя единственность сборки."""
    kind = data.get("kind")
    if kind == "fragments":
        fragments = data["fragments"]
        target = str(data["target"])
        solutions = []
        for order in itertools.permutations(fragments):
            if "".join(str(fragments[label]) for label in order) == target:
                solutions.append("".join(order))
        if len(solutions) != 1:
            raise ValueError(
                f"сборка должна быть единственной, найдено: {len(solutions)}"
            )
        return solutions[0]
    if kind == "file_address":
        return (f"{data['protocol']}://{data['host']}{data['directory']}/"
                f"{data['filename']}")
    if kind == "url_structure":
        host = str(data["url"]).split("://", 1)[-1].split("/", 1)[0]
        return host[4:] if host.startswith("www.") else host
    if kind == "page_count":
        catalog = str(data["catalog"]).strip("/")
        total = 0
        for url in data["urls"]:
            path = str(url).split("://", 1)[-1].split("/", 1)[-1]
            if not path.startswith(catalog + "/"):
                continue
            rest = path[len(catalog) + 1:]
            if "/" in rest:
                continue
            if rest.endswith((".html", ".htm")):
                total += 1
        return str(total)
    if kind == "file_tree":
        stack: list[str] = []
        total = 0
        for line in data["lines"]:
            text = str(line)
            if "── " not in text:
                stack = [text.strip().rstrip("/")]
                continue
            prefix, name = text.split("── ", 1)
            depth = len(prefix) // 4
            stack = stack[:depth] + [name.strip()]
            path = "/".join(stack)
            if path.startswith("documents/") and path.endswith(".html"):
                total += 1
        return str(total)
    raise ValueError(f"неизвестный подтип задания №7: {kind!r}")
