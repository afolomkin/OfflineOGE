"""Единая точка входа: просмотр заданий, проверка ответов, экспорт в HTML.

Запуск::

    python run.py            # окно просмотра (PySide6 → Tkinter → HTML)
    python run.py --tk       # принудительно Tkinter
    python run.py --html     # собрать html/index.html и открыть браузер
    python run.py --check    # пересчитать все ответы и сверить с базой

Сторонние библиотеки нужны только для красивого окна (PySide6). Проверка
ответов и HTML-версия работают на голом Python 3.10+.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))


def has_module(name: str) -> bool:
    """Установлен ли модуль (без его импорта)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def run_check() -> int:
    """Пересчитывает ответы всех заданий по исходным данным."""
    import generate

    return generate.main(["--check"])


def run_html() -> int:
    """Собирает статичную HTML-страницу с заданиями."""
    import viewer_html

    return viewer_html.main(["--open"])


def run_gui(force_tk: bool) -> int:
    """Открывает окно просмотра подходящим бэкендом."""
    if not force_tk and has_module("PySide6"):
        import viewer

        print("Окно: PySide6")
        return viewer.main([])
    if has_module("tkinter"):
        import viewer_tk

        print("Окно: Tkinter (PySide6 не найден)")
        return viewer_tk.main([])
    print("Графических библиотек нет — собираю HTML-версию.")
    return run_html()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--check" in args:
        return run_check()
    if "--html" in args:
        return run_html()
    return run_gui(force_tk="--tk" in args)


if __name__ == "__main__":
    sys.exit(main())