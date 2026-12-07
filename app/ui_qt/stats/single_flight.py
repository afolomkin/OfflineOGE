"""Однопоточная single-flight загрузка данных для страниц статистики."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from app.core import db_pool


_ResultT = TypeVar("_ResultT")


@dataclass(frozen=True)
class _LoadRequest(Generic[_ResultT]):
    key: object
    loader: Callable[[], _ResultT]
    on_success: Callable[[_ResultT], None]
    on_error: Callable[[Exception], None]


class _WorkerSignals(QObject):
    succeeded = Signal(int, object)
    failed = Signal(int, object)


class _LoadWorker(QRunnable):
    """Выполняет только переданную загрузку; Qt-виджетов здесь нет."""

    def __init__(
        self,
        loader: Callable[[], object],
        generation: int,
        signals: _WorkerSignals,
    ) -> None:
        super().__init__()
        self._loader = loader
        self._generation = generation
        self._signals = signals

    def run(self) -> None:
        try:
            try:
                result = self._loader()
            except Exception as exc:  # noqa: BLE001 — ошибку покажет страница в GUI
                self._signals.failed.emit(self._generation, exc)
            else:
                self._signals.succeeded.emit(self._generation, result)
        finally:
            db_pool.close_thread_resources()


class SingleFlightLoader(QObject):
    """Держит не больше одного активного и одного ожидающего запроса.

    Каждый ``submit`` получает новое поколение. Промежуточные ожидающие
    запросы заменяются последним, а результаты неактуальных поколений
    отбрасываются. ``close`` не ждёт SQLite: текущий QRunnable завершится в
    фоне, но его сигналы уже отключены от страницы.
    """

    def __init__(self, owner: QObject) -> None:
        super().__init__(owner)
        self._generation = 0
        self._active: _LoadRequest | None = None
        self._active_generation = 0
        self._active_signals: _WorkerSignals | None = None
        self._pending: _LoadRequest | None = None
        self._latest_key: object | None = None
        self._closed = False
        owner.destroyed.connect(self.close)

    @property
    def is_busy(self) -> bool:
        return self._active is not None

    def submit(
        self,
        key: object,
        loader: Callable[[], _ResultT],
        on_success: Callable[[_ResultT], None],
        on_error: Callable[[Exception], None],
    ) -> bool:
        """Ставит последнюю версию запроса; возвращает False после close."""
        if self._closed:
            return False
        if (
            self._active is not None
            and self._active.key == key
            and self._pending is None
            and self._active_generation == self._generation
            and self._latest_key == key
        ):
            # Повторный submit того же актуального фильтра (двойной клик,
            # showEvent поверх уже идущего запроса) не должен выбрасывать
            # готовый результат и запускать второй полный SQL-проход.
            return True
        self._generation += 1
        self._latest_key = key
        request = _LoadRequest(key, loader, on_success, on_error)
        if self._active is not None:
            self._pending = request
        else:
            self._start(request)
        return True

    def invalidate(self) -> None:
        """Делает активный результат устаревшим и снимает ожидающий запрос."""
        if self._closed:
            return
        self._generation += 1
        self._latest_key = None
        self._pending = None

    def _start(self, request: _LoadRequest) -> None:
        signals = _WorkerSignals()
        signals.succeeded.connect(self._on_succeeded)
        signals.failed.connect(self._on_failed)
        self._active = request
        self._active_generation = self._generation
        self._active_signals = signals
        QThreadPool.globalInstance().start(
            _LoadWorker(request.loader, self._active_generation, signals)
        )

    def _finish_active(self) -> tuple[_LoadRequest | None, bool]:
        request = self._active
        current = (
            request is not None
            and self._active_generation == self._generation
            and request.key == self._latest_key
            and not self._closed
        )
        self._active = None
        self._active_signals = None
        pending = self._pending
        self._pending = None
        if pending is not None and not self._closed:
            self._start(pending)
        return request, current

    @Slot(int, object)
    def _on_succeeded(self, generation: int, result: object) -> None:
        if (
            self._closed
            or self._active is None
            or generation != self._active_generation
        ):
            return
        request, current = self._finish_active()
        if current and request is not None:
            request.on_success(result)

    @Slot(int, object)
    def _on_failed(self, generation: int, error: Exception) -> None:
        if (
            self._closed
            or self._active is None
            or generation != self._active_generation
        ):
            return
        request, current = self._finish_active()
        if current and request is not None:
            request.on_error(error)

    @Slot()
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._generation += 1
        self._latest_key = None
        self._pending = None
        self._active = None
        signals = self._active_signals
        self._active_signals = None
        if signals is not None:
            try:
                signals.succeeded.disconnect(self._on_succeeded)
                signals.failed.disconnect(self._on_failed)
            except (RuntimeError, TypeError):
                pass


__all__ = ["SingleFlightLoader"]
