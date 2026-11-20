"""Локальный кэш изображений заданий для удалённых папок данных.

Кэшируется только содержимое картинок. База данных и записи остаются на
общем ресурсе: подмена БД локальным снимком сделала бы чтение и запись
несогласованными между компьютерами.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import time

from PySide6.QtGui import QImage

from app.core.db_pragma import is_local_path

DISK_CACHE_BYTES = 128 * 1024 * 1024
MAX_SOURCE_BYTES = 16 * 1024 * 1024
CACHE_TTL_SECONDS = 7 * 24 * 60 * 60

_state_lock = threading.RLock()
_cache_enabled: bool | None = None
_cache_root = ""
_cache_bytes = 0
_cache_initialized = False
_remote_dirs: dict[str, bool] = {}


def _enabled() -> bool:
    global _cache_enabled
    if _cache_enabled is None:
        raw = os.environ.get("OFFLINEOGE_TASK_IMAGE_DISK_CACHE", "1")
        _cache_enabled = raw.strip().lower() not in {"0", "false", "no", "off"}
    return _cache_enabled


def _default_root() -> str:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        return os.path.join(base, "OfflineOGE", "task-images")
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "offlineoge", "task-images")


def _root() -> str:
    global _cache_root
    with _state_lock:
        if _cache_root:
            return _cache_root
        configured = os.environ.get("OFFLINEOGE_TASK_IMAGE_CACHE_DIR", "").strip()
        if configured:
            configured = os.path.abspath(os.path.expanduser(configured))
            if not is_local_path(configured):
                print(
                    "[task-image-cache] сетевой каталог кэша отклонён: "
                    f"{configured}"
                )
                configured = ""
        _cache_root = configured or _default_root()
        return _cache_root


def _is_remote(path: str) -> bool:
    folder = os.path.dirname(path)
    with _state_lock:
        known = _remote_dirs.get(folder)
    if known is None:
        known = not is_local_path(path)
        with _state_lock:
            _remote_dirs.setdefault(folder, known)
    return known


def _cache_key(path: str, stat: os.stat_result) -> str:
    source = (
        f"{os.path.normcase(os.path.realpath(path))}\0"
        f"{stat.st_mtime_ns}\0{stat.st_size}"
    )
    return hashlib.sha256(source.encode("utf-8", "surrogatepass")).hexdigest()


def _read_bytes(path: str) -> bytes | None:
    try:
        with open(path, "rb") as stream:
            return stream.read(MAX_SOURCE_BYTES + 1)
    except OSError:
        return None


def _scan_cache_locked() -> None:
    global _cache_bytes, _cache_initialized
    total = 0
    try:
        with os.scandir(_root()) as entries:
            for entry in entries:
                try:
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    except OSError:
        total = 0
    _cache_bytes = total
    _cache_initialized = True


def _prune(force: bool = False) -> None:
    global _cache_bytes
    with _state_lock:
        if _cache_bytes <= DISK_CACHE_BYTES:
            return
        try:
            entries = []
            with os.scandir(_root()) as items:
                for entry in items:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            entries.append((stat.st_mtime_ns, stat.st_size, entry.path))
                    except OSError:
                        continue
            entries.sort()
            for _mtime, size, path in entries:
                if _cache_bytes <= DISK_CACHE_BYTES:
                    break
                try:
                    os.remove(path)
                    _cache_bytes = max(0, _cache_bytes - size)
                except OSError:
                    continue
        except OSError:
            pass


def _store(key: str, data: bytes) -> None:
    global _cache_bytes
    root = _root()
    try:
        os.makedirs(root, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".tmp-", suffix=".img", dir=root)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.replace(temporary, os.path.join(root, f"{key}.img"))
        except Exception:
            try:
                os.remove(temporary)
            except OSError:
                pass
            raise
    except Exception:
        # Кэш не важнее показа задания: при ошибке просто читаем источник
        # повторно в следующий раз.
        return
    with _state_lock:
        _cache_bytes += len(data)
        _prune()


def load_task_image(path: str) -> QImage:
    """Читает QImage, используя локальный кэш только для сетевого пути."""
    if not _enabled() or not _is_remote(path):
        return QImage(path)
    try:
        source_stat = os.stat(path)
    except OSError:
        return QImage()
    if source_stat.st_size > MAX_SOURCE_BYTES:
        return QImage()

    key = _cache_key(path, source_stat)
    cache_path = os.path.join(_root(), f"{key}.img")
    local_data = _read_bytes(cache_path)
    if local_data is not None:
        image = QImage.fromData(local_data)
        if not image.isNull():
            try:
                age = time.time() - os.stat(cache_path).st_mtime
            except OSError:
                age = CACHE_TTL_SECONDS + 1
            if age <= CACHE_TTL_SECONDS:
                return image
        else:
            try:
                os.remove(cache_path)
            except OSError:
                pass
            with _state_lock:
                _scan_cache_locked()

    remote_data = _read_bytes(path)
    if remote_data is None or len(remote_data) > MAX_SOURCE_BYTES:
        return QImage()
    image = QImage.fromData(remote_data)
    if image.isNull():
        return image

    # Файл могли заменить между stat и чтением. В этом случае картинку
    # показываем, но под старым ключом не кэшируем.
    try:
        after = os.stat(path)
    except OSError:
        after = None
    if (
        after is not None
        and after.st_mtime_ns == source_stat.st_mtime_ns
        and after.st_size == source_stat.st_size
    ):
        with _state_lock:
            if not _cache_initialized:
                _scan_cache_locked()
        _store(key, remote_data)
    return image


__all__ = ["load_task_image"]