"""Фоновая подготовка варианта без обращений к Qt из рабочего потока."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from app.core import db_pool, ref_cache


class TestPrepWorker(QObject):
    """Один запуск подготовки; все сигналы доставляются в GUI очередью."""

    completed = Signal(object, object)
    draftRequested = Signal(object, dict, int)
    draftProblem = Signal(object, object)

    def __init__(self, prepare) -> None:
        super().__init__()
        self._prepare = prepare
        self._cancelled = threading.Event()
        self._draft_answered = threading.Event()
        self._draft_answer = False
        self._thread: threading.Thread | None = None

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run,
            name="test-preparation",
            daemon=True,
        )
        self._thread.start()

    def cancel(self) -> None:
        self._cancelled.set()
        self._draft_answered.set()

    def ask_draft(self, saved: dict, answered_count: int) -> bool:
        if self.cancelled:
            return False
        self.draftRequested.emit(self, saved, answered_count)
        self._draft_answered.wait()
        return not self.cancelled and self._draft_answer

    def answer_draft(self, resume: bool) -> None:
        self._draft_answer = bool(resume)
        self._draft_answered.set()

    def report_draft_problem(self, error: Exception) -> None:
        self.draftProblem.emit(self, error)

    def _run(self) -> None:
        try:
            try:
                data = None if self.cancelled else self._prepare(self)
                result = {"data": data, "error": None}
            except Exception as exc:  # noqa: BLE001 — тип ошибки разбирает GUI
                result = {"data": None, "error": exc}
            finally:
                # Пул SQLite и ref_cache ключуются по ident потока. Поток
                # одноразовый, поэтому закрываем его соединения сами, не
                # оставляя сетевые handles до переиспользования ident.
                try:
                    ref_cache.close_thread_probes()
                finally:
                    db_pool.close_thread_connection()
            try:
                self.completed.emit(self, result)
            except RuntimeError:
                # QObject уже уничтожен при выходе приложения.
                pass
        finally:
            self._thread = None
