"""Qt-статистика OfflineOGE.

Окно статистики импортируется лениво: пакет часто нужен ради
``app.ui_qt.stats.common``, и он не должен подтягивать matplotlib.
"""

from __future__ import annotations

import importlib

__all__ = ["StatisticsWindow"]


def __getattr__(name: str):
    if name == "StatisticsWindow":
        value = importlib.import_module("app.ui_qt.stats.window").StatisticsWindow
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
