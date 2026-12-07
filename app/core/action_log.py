"""Короткие записи в журнал действий (``app_log``).

Общий помощник для разделов, которые меняют данные. Запись выполняется в
фоновом потоке и одной транзакцией на пачку: на сетевой базе отдельный
``INSERT`` с ``commit`` занимает десятки миллисекунд, а при занятой базе —
секунды, и кнопки интерфейса не должны из-за этого замирать. Сбой журнала
не должен влиять на работу программы, поэтому все ошибки глушатся.
"""

from __future__ import annotations

import atexit
import threading
import time

from app import _state

#: Как часто накопленные строки уходят в базу.
FLUSH_INTERVAL_SECONDS = 2.0

_pending: list[str] = []
_lock = threading.Lock()
_writer: threading.Thread | None = None


def log_action(action: str) -> None:
    """Ставит одну строку в очередь журнала действий."""
    text = str(action or "").strip()
    if not text:
        return
    global _writer
    with _lock:
        _pending.append(text)
        if _writer is None or not _writer.is_alive():
            _writer = threading.Thread(
                target=_flush_loop, name="action-log", daemon=True
            )
            _writer.start()


def flush() -> None:
    """Немедленно записывает накопленные строки (например, при выходе)."""
    with _lock:
        batch = _pending[:]
        _pending.clear()
        global _writer
        _writer = None
    if batch:
        _write(batch)


def _flush_loop() -> None:
    try:
        while True:
            time.sleep(FLUSH_INTERVAL_SECONDS)
            with _lock:
                if not _pending:
                    return
                batch = _pending[:]
                _pending.clear()
            if batch:
                _write(batch)
    finally:
        try:
            from app.core.db_pool import close_thread_resources

            close_thread_resources()
        except Exception:
            pass


def _write(batch: list[str]) -> None:
    conn = None
    try:
        filepath = getattr(_state, "filepath", "")
        if not filepath:
            return
        from app.core import log_repo
        from app.core.db_pool import get_connection
        from app.core.utils import Utils

        utils = getattr(_state, "utils", None) or Utils(filepath)
        db_path = log_repo.get_logs_db_path(filepath)
        conn = get_connection(db_path)
        for text in batch:
            utils.filelog(text, connection=conn)
        conn.commit()
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass


atexit.register(flush)

__all__ = ["log_action", "flush"]
