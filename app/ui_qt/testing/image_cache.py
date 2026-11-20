"""Фоновое чтение изображений заданий и bounded-кэш decoded RGBA."""

from __future__ import annotations

import queue
import threading
from collections import OrderedDict

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from app.ui_qt.testing.image_disk_cache import load_task_image


MAX_CACHE_BYTES = 32 * 1024 * 1024


def _decode_image(path: str) -> QImage:
    """Читает файл вне GUI-потока и возвращает независимый RGBA-буфер."""
    image = load_task_image(path)
    if image.isNull():
        return QImage()
    return image.convertToFormat(QImage.Format_RGBA8888)


class TaskImageCache(QObject):
    """Один decoder-worker, coalescing запросов и LRU до 32 МиБ.

    Все публичные методы, кроме работы внутреннего потока, вызываются из GUI.
    ``QPixmap`` здесь намеренно не создаётся: это делает владелец после
    проверки актуальности результата.
    """

    decoded = Signal(int, str, object)  # request_id, path, QImage
    _worker_finished = Signal(str, object)  # path, QImage

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._cache_bytes = 0
        self._failed: set[str] = set()
        self._pending: set[str] = set()
        self._waiter: tuple[str, int] | None = None
        self._next_request_id = 0
        self._closed = False
        self._jobs: queue.Queue[str | None] = queue.Queue()
        self._worker_finished.connect(self._finish_decode)
        self._worker = threading.Thread(
            target=self._run,
            name="test-image-decoder",
            daemon=True,
        )
        self._worker.start()

    def request(self, path: str) -> tuple[int, QImage | None]:
        """Возвращает request_id и cached RGBA либо ``None`` до decode."""
        self._next_request_id += 1
        request_id = self._next_request_id
        if self._closed:
            return request_id, None

        cached = self._cache.get(path)
        if cached is not None:
            self._cache.move_to_end(path)
            self._waiter = None
            return request_id, cached
        if path in self._failed:
            self._waiter = None
            return request_id, QImage()

        # Текущий показ всегда один; старые результаты нужны только для LRU.
        self._waiter = (path, request_id)
        self._enqueue(path)
        return request_id, None

    def prefetch(self, path: str) -> None:
        """Ставит соседнее изображение в очередь без waiter и сигналов."""
        if self._closed or path in self._cache or path in self._failed:
            return
        self._enqueue(path)

    def _enqueue(self, path: str) -> None:
        if path not in self._pending:
            self._pending.add(path)
            self._jobs.put(path)

    def _run(self) -> None:
        while True:
            path = self._jobs.get()
            try:
                if path is None:
                    return
                try:
                    image = _decode_image(path)
                except Exception:  # noqa: BLE001 — одна картинка не должна убить worker
                    image = QImage()
                try:
                    self._worker_finished.emit(path, image)
                except RuntimeError:
                    # QObject уже уничтожен вместе с закрытым окном.
                    return
            finally:
                self._jobs.task_done()

    def _finish_decode(self, path: str, image: QImage) -> None:
        self._pending.discard(path)
        if self._closed:
            return
        if not image.isNull():
            self._store(path, image)
        else:
            self._failed.add(path)

        waiter = self._waiter
        if waiter is None or waiter[0] != path:
            return
        self._waiter = None
        self.decoded.emit(waiter[1], path, image)

    def _store(self, path: str, image: QImage) -> None:
        size = image.sizeInBytes()
        if size <= 0 or size > MAX_CACHE_BYTES:
            return
        previous = self._cache.pop(path, None)
        if previous is not None:
            self._cache_bytes -= previous.sizeInBytes()
        self._cache[path] = image
        self._cache_bytes += size
        self._cache.move_to_end(path)
        while self._cache_bytes > MAX_CACHE_BYTES and self._cache:
            _, evicted = self._cache.popitem(last=False)
            self._cache_bytes -= evicted.sizeInBytes()

    def close(self) -> None:
        """Прекращает новую работу, не ожидая зависшее сетевое чтение."""
        if self._closed:
            return
        self._closed = True
        self._waiter = None
        while True:
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                break
            else:
                self._jobs.task_done()
        self._pending.clear()
        self._failed.clear()
        self._cache.clear()
        self._cache_bytes = 0
        self._jobs.put(None)
