"""Кабинет ученика: выбор ученика, профиль и достижения.

Реэкспорт ленивый, чтобы импорт подмодулей не тянул лишние зависимости.
"""

from __future__ import annotations

import importlib

__all__ = ["StudentSelector"]


def __getattr__(name: str):
    if name == "StudentSelector":
        value = importlib.import_module("app.ui_qt.student.selector").StudentSelector
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
