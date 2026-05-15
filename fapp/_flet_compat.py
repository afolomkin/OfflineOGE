"""Backstop для msgpack-кодера Flet, чтобы Python `set` не валил `page.update()`.

Часть Flet-контролов (как минимум `ft.SegmentedButton.selected` в Flet 0.84+)
кладёт в собственное поле Python-`set[str]`. Стандартный кодер
`flet.messaging.protocol.encode_object_for_msgpack` про `set` ничего не знает
и пробрасывает объект дальше в msgpack — тот в свою очередь валится с
``TypeError: can not serialize 'set' object``. Это приводит к
повторяющемуся варнингу ``[fapp] page update skipped: …`` (см.
:func:`fapp.views._dialogs._safe_page_update`) и к тому, что диалоги
визуально не открываются.

Здесь — однократный мёнки-патч фабрики кодера: оборачиваем `inner(obj)` так,
чтобы любой `set`/`frozenset` сначала преобразовывался в отсортированный
`list` (или просто `list(...)` если элементы несравнимы). При первом
встреченном `set` дополнительно печатаем содержимое и короткий стек —
этого достаточно, чтобы найти источник, если кто-то снова положит `set`
в Flet-контрол.

Импортируется из :mod:`fapp` ровно один раз; повторный импорт безопасен.
"""
from __future__ import annotations

import sys
import traceback

import flet as ft
import flet.messaging.protocol as _protocol


_PATCH_FLAG = "_fapp_set_patch_applied"
_diagnostic_emitted = False


def _patched_factory(control_cls):  # type: ignore[no-untyped-def]
    """Оборачивает оригинальный кодер: `set` → `sorted(list)` + diagnostic."""
    inner = _ORIGINAL_FACTORY(control_cls)

    def encode_object_for_msgpack(obj):  # type: ignore[no-untyped-def]
        if isinstance(obj, (set, frozenset)):
            global _diagnostic_emitted
            if not _diagnostic_emitted:
                _diagnostic_emitted = True
                try:
                    sample = sorted(obj)
                except TypeError:
                    sample = list(obj)
                print(
                    f"[fapp._flet_compat] coerced set→list at first encounter: "
                    f"{sample!r}",
                    file=sys.stderr,
                )
                # Короткий хвост стека — последние 6 кадров без самого
                # encode_object_for_msgpack, чтобы найти источник `set`.
                stack = traceback.format_stack(limit=10)[:-1]
                print(
                    "[fapp._flet_compat] stack (most recent calls last):\n"
                    + "".join(stack[-6:]),
                    file=sys.stderr,
                )
            try:
                return sorted(obj)
            except TypeError:
                return list(obj)
        return inner(obj)

    return encode_object_for_msgpack


# Применяем патч строго один раз. Повторные `import fapp._flet_compat`
# (например, из тестов) не должны накладывать обёртку поверх обёртки.
_ORIGINAL_FACTORY = getattr(
    _protocol, "configure_encode_object_for_msgpack", None
)
if _ORIGINAL_FACTORY is not None and not getattr(_protocol, _PATCH_FLAG, False):
    _protocol.configure_encode_object_for_msgpack = _patched_factory
    setattr(_protocol, _PATCH_FLAG, True)


def _patch_value_modules() -> None:
    """Restore short factory helpers removed from top-level Flet modules."""
    helpers = (
        (ft.padding, ft.Padding, ("all", "symmetric", "only", "zero")),
        (ft.margin, ft.Margin, ("all", "symmetric", "only")),
        (
            ft.border_radius,
            ft.BorderRadius,
            ("all", "horizontal", "vertical", "only", "zero"),
        ),
        (ft.border, ft.Border, ("all", "symmetric", "only")),
    )
    for module, value_cls, names in helpers:
        for name in names:
            if not hasattr(module, name) and hasattr(value_cls, name):
                setattr(module, name, getattr(value_cls, name))


_patch_value_modules()
