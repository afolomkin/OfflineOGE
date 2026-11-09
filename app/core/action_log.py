"""Короткие записи в журнал действий (``app_log``).

Общий помощник для разделов, которые меняют данные. Запись пишется только
после успешного изменения; сбой журнала не должен влиять на работу
программы, поэтому все ошибки глушатся.
"""

from __future__ import annotations

from app import _state


def log_action(action: str) -> None:
    """Дописывает одну строку в журнал действий."""
    text = str(action or "").strip()
    if not text:
        return
    try:
        utils = getattr(_state, "utils", None)
        if utils is None:
            from app.core.utils import Utils

            filepath = getattr(_state, "filepath", "")
            if not filepath:
                return
            utils = Utils(filepath)
        utils.filelog(text)
    except Exception:
        pass


__all__ = ["log_action"]
