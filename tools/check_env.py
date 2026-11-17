#!/usr/bin/env python3
"""Проверка окружения OfflineOGE.

Сверяет требования из ``requirements.txt`` (и ``requirements-dev.txt``, если он
есть) с тем, что реально установлено в текущем интерпретаторе, а список
сторонних пакетов берёт НЕ из головы, а из AST-разбора импортов в ``app/``,
``tools/`` и ``start.py``. Так расхождение вида «в requirements.txt нет
openpyxl, хотя код его импортирует» ловится кодом, а не глазами.

Что печатает:
  * таблицу «пакет : требуется / установлено / статус»;
  * строки импортов, которых нет ни в одном requirements-файле;
  * строки requirements, которые нигде не импортируются (информационно).

Соглашение об аннотации: если в комментарии к строке requirements стоит слово
``frozen-only``, пакет проверяется только в замороженной сборке
(``sys.frozen``). В dev-запуске его отсутствие — не ошибка.

Запуск:
    python tools/check_env.py             # проверить текущий интерпретатор
    .venv/bin/python tools/check_env.py   # проверить конкретное окружение

Код возврата: 0 — всё сходится, 1 — есть расхождение.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from importlib import metadata, util
from pathlib import Path

# Имя top-level импорта -> имя дистрибутива, когда они расходятся.
DIST_ALIASES: dict[str, str] = {
    "pil": "pillow",
    "cv2": "opencv-python",
    "serial": "pyserial",
    "yaml": "pyyaml",
    "dateutil": "python-dateutil",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
}

# Каталоги-приложения: их модули не являются сторонними пакетами.
LOCAL_MODULES: set[str] = {"app", "tools", "task_factory"}

FROZEN_ONLY_MARKER = "frozen-only"

OK = "ок"
MISSING = "НЕ УСТАНОВЛЕН"
BAD_VERSION = "ВЕРСИЯ"
SKIPPED = "пропуск: frozen-only"
FAIL_STATUSES = {MISSING, BAD_VERSION}


def normalize(name: str) -> str:
    """PEP 503: имя пакета к нижнему регистру, разделители -> ``-``."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def dist_name_for(import_name: str) -> str:
    """Имя дистрибутива для top-level модуля (учёт DIST_ALIASES)."""
    return DIST_ALIASES.get(import_name.lower(), import_name)


# --------------------------------------------------------------------------- #
# Разбор requirements
# --------------------------------------------------------------------------- #

_REQ_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"\s*(?:\[(?P<extras>[^\]]*)\])?"
    r"\s*(?P<spec>[<>=!~]=?.*)?$"
)


@dataclass
class Requirement:
    """Одна строка requirements-файла."""

    name: str
    specifier: str
    frozen_only: bool
    source: Path
    line: int

    @property
    def key(self) -> str:
        return normalize(self.name)


def _parse_requirements_file(path: Path, seen: set[Path]) -> list[Requirement]:
    if path in seen or not path.is_file():
        return []
    seen.add(path)

    found: list[Requirement] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("-r ", "--requirement")):
            included = line.split(maxsplit=1)[1].strip()
            found += _parse_requirements_file((path.parent / included).resolve(), seen)
            continue
        if line.startswith("-"):  # -e, --index-url, --hash и прочее — не наша забота
            continue

        comment = ""
        if "#" in line:
            line, comment = line.split("#", 1)
        line = line.split(";", 1)[0].strip()  # env-маркеры не раскрываем
        if not line:
            continue

        match = _REQ_RE.match(line)
        if not match:
            print(f"  ! {path.name}:{lineno}: строка не разобрана: {raw.strip()!r}")
            continue
        found.append(
            Requirement(
                name=match.group("name"),
                specifier=(match.group("spec") or "").replace(" ", ""),
                frozen_only=FROZEN_ONLY_MARKER in comment.lower(),
                source=path,
                line=lineno,
            )
        )
    return found


def load_requirements(root: Path) -> list[Requirement]:
    requirements: list[Requirement] = []
    seen: set[Path] = set()
    for name in ("requirements.txt", "requirements-dev.txt"):
        requirements += _parse_requirements_file(root / name, seen)
    return requirements


# --------------------------------------------------------------------------- #
# Разбор импортов
# --------------------------------------------------------------------------- #

def local_module_names(root: Path) -> set[str]:
    """Пакеты/модули самого репозитория, которые не считаем сторонними."""
    names = set(LOCAL_MODULES)
    for entry in root.iterdir():
        if entry.is_dir() and (entry / "__init__.py").is_file():
            names.add(entry.name)
        elif entry.is_file() and entry.suffix == ".py":
            names.add(entry.stem)
    return names


def scan_imports(root: Path) -> tuple[set[str], list[str]]:
    """Сторонние top-level импорты в app/, tools/ и start.py.

    Возвращает (множество имён модулей, список неразобранных файлов).
    """
    targets: list[Path] = []
    start = root / "start.py"
    if start.is_file():
        targets.append(start)
    for sub in ("app", "tools"):
        directory = root / sub
        if directory.is_dir():
            targets += sorted(directory.rglob("*.py"))

    modules: set[str] = set()
    broken: list[str] = []
    for path in targets:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            broken.append(f"{path.relative_to(root)}: {exc}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    modules.add(node.module.split(".")[0])

    third_party = modules - set(sys.stdlib_module_names) - local_module_names(root)
    return third_party, broken


# --------------------------------------------------------------------------- #
# Сверка версий
# --------------------------------------------------------------------------- #

def _version_key(version: str) -> tuple[int, int, int, int]:
    """Числовой ключ версии (4 компонента, добитые нулями).

    Этого хватает для версий вида ``6.12.0`` / ``2026.10.23``; суффиксы
    вроде ``rc1``/``dev`` игнорируются.
    """
    numbers = [int(part) for part in re.findall(r"\d+", version)[:4]]
    numbers += [0] * (4 - len(numbers))
    return tuple(numbers)  # type: ignore[return-value]


def satisfies(installed: str, specifier: str) -> bool:
    """Проверка specifier без зависимости от ``packaging``.

    Поддерживает ``==``, ``!=``, ``>=``, ``<=``, ``>``, ``<`` и ``~=``
    (совместимый релиз), разделённые запятыми.
    """
    if not specifier:
        return True

    actual = _version_key(installed)
    for clause in specifier.split(","):
        clause = clause.strip()
        match = re.match(r"^(~=|==|!=|>=|<=|>|<)\s*(.+)$", clause)
        if not match:
            return False
        operator, target_text = match.group(1), match.group(2).strip()
        target = _version_key(target_text)

        if operator == "==" and actual != target:
            return False
        if operator == "!=" and actual == target:
            return False
        if operator == ">=" and actual < target:
            return False
        if operator == "<=" and actual > target:
            return False
        if operator == ">" and actual <= target:
            return False
        if operator == "<" and actual >= target:
            return False
        if operator == "~=":
            # ~=6.12.0 -> >=6.12.0, ==6.12.*
            if len(target) < 2:
                return False
            ceiling = list(target[:-1])
            ceiling[-1] += 1
            ceiling = tuple(ceiling) + (0,) * (4 - len(ceiling))
            if not (actual >= target and actual < ceiling):
                return False
    return True


# --------------------------------------------------------------------------- #
# Проверки окружения
# --------------------------------------------------------------------------- #

def installed_version(dist_name: str) -> str | None:
    try:
        return metadata.version(dist_name)
    except metadata.PackageNotFoundError:
        return None


def importable(import_name: str) -> bool:
    """Модуль находится без выполнения кода (find_spec не импортирует тело)."""
    try:
        return util.find_spec(import_name) is not None
    except (ImportError, ValueError):
        return False


# --------------------------------------------------------------------------- #
# Отчёт
# --------------------------------------------------------------------------- #

def report(
    root: Path,
    requirements: list[Requirement],
    third_party: set[str],
    broken: list[str],
) -> int:
    frozen = bool(getattr(sys, "frozen", False))
    failures: list[str] = []

    print(f"Ревизия:       {root}")
    print(f"Интерпретатор: {sys.executable}")
    print(f"Python:        {sys.version.split()[0]}   frozen={frozen}")

    print("\nТребования:")
    header = f"  {'пакет':<16}{'требуется':<14}{'установлено':<14}статус"
    print(header)
    print("  " + "-" * (len(header) - 2))

    provided: set[str] = set()
    for req in requirements:
        provided.add(req.key)
        version = installed_version(req.name)
        shown = version or "-"

        if version is None:
            status = SKIPPED if (req.frozen_only and not frozen) else MISSING
        elif satisfies(version, req.specifier):
            status = OK
        else:
            status = BAD_VERSION

        line = f"  {req.name:<16}{req.specifier or '-':<14}{shown:<14}{status}"
        if status != OK:
            line += f"   [{req.source.name}:{req.line}]"
        print(line)

        if status in FAIL_STATUSES:
            failures.append(f"{req.name} {req.specifier}: {status.lower()} (установлено: {shown})")

    # 1. Код импортирует пакет, которого нет в requirements.
    uncovered = sorted(m for m in third_party if normalize(dist_name_for(m)) not in provided)
    print("\nИмпорты без записи в requirements:")
    if not uncovered:
        print("  (нет)")
    else:
        for module in uncovered:
            dist = dist_name_for(module)
            print(f"  {module:<16}-> {dist:<18}установлено: {installed_version(dist) or '-'}")
            failures.append(f"{module}: импортируется, но отсутствует в requirements")

    # 2. Пакет в requirements есть, а импортируется ли он реально. Пакеты с
    # пометкой frozen-only вне сборки не в счёт: их импорт и так под sys.frozen.
    optional = {r.key for r in requirements if r.frozen_only} if not frozen else set()
    unresolvable = sorted(
        m for m in third_party
        if not importable(m) and normalize(dist_name_for(m)) not in optional
    )
    if unresolvable:
        print("\nИмпорт не разрешается в этом окружении:")
        for module in unresolvable:
            print(f"  {module}")
            failures.append(f"{module}: импортируется кодом, но не найден в окружении")

    # 3. Информационно: запись есть, импорта в коде нет.
    imported_dists = {normalize(dist_name_for(m)) for m in third_party}
    unused = [r.name for r in requirements if r.key not in imported_dists]
    if unused:
        print("\nВ requirements есть, но в коде не импортируется (легаси?):")
        for name in unused:
            print(f"  {name}")

    # 4. Неразобранные файлы делают проверку импортов неполной.
    if broken:
        print("\nФайлы, которые не удалось разобрать:")
        for item in broken:
            print(f"  {item}")
        failures.append("часть файлов не разобрана — проверка импортов неполная")

    print("\nИтог:", "всё сходится" if not failures else f"расхождений: {len(failures)}")
    for failure in failures:
        print(f"  - {failure}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сверка окружения с requirements.txt")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="корень репозитория (по умолчанию — родитель каталога tools/)",
    )
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()

    requirements = load_requirements(root)
    if not requirements:
        print(f"Не найдено ни одного requirements-файла в {root}", file=sys.stderr)
        return 1

    third_party, broken = scan_imports(root)
    return report(root, requirements, third_party, broken)


if __name__ == "__main__":
    sys.exit(main())
