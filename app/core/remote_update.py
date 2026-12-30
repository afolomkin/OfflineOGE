"""Скачивание обновления программы с Яндекс Диска.

Публичная папка Яндекс Диска — это обычный HTTPS-ресурс, но файлы в ней
нельзя забрать прямыми ссылками: их выдаёт API. Модуль:

* проверяет, что ссылка ведёт на Яндекс Диск и использует https;
* читает ``update-manifest.json`` из папки (версия, сборка, имя архива,
  SHA-256 и размер);
* скачивает архив, сверяет хеш и распаковывает его во временную папку
  рядом с ``<данные>/update``, чтобы замена была на том же диске;
* подменяет ``<данные>/update/program`` целиком, сохраняя памятку.

Дальше работает старый механизм :mod:`app.core.update_flow`: при
следующем запуске программа сравнит файлы и обновит себя. Ученики,
которые смотрят в ту же общую папку, получат сборку оттуда же.

Модуль не зависит от Qt и SQLite: его можно вызывать и из окна
настроек, и до загрузки интерфейса.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
import zipfile
from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from app.core import program_sync

#: Имя манифеста в публичной папке.
MANIFEST_NAME = "update-manifest.json"

#: Имя архива по умолчанию, если манифест не задал другое.
DEFAULT_ARCHIVE_NAME = "OfflineOGE-update.zip"

#: Публичные ссылки принимаем только с этих хостов.
PUBLIC_HOSTS = ("disk.yandex.ru", "disk.yandex.com", "yadi.sk")

#: API и хосты, с которых разрешено скачивание выданных ссылок.
API_ROOT = "https://cloud-api.yandex.net/v1/disk/public/resources"
API_HOST = "cloud-api.yandex.net"
DOWNLOAD_HOSTS = ("yandex.ru", "yandex.net", "yandex.com")

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_UNPACKED_BYTES = 1536 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
HTTP_TIMEOUT = 30
DOWNLOAD_DEADLINE_SECONDS = 15 * 60
CHUNK = 1024 * 1024

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_INCOMING_PREFIX = ".incoming-"
_INCOMING_STALE_SECONDS = 24 * 60 * 60


class RemoteUpdateError(Exception):
    """Понятная человеку ошибка скачивания или проверки обновления."""


@dataclass(frozen=True)
class RemoteUpdate:
    """Итог успешного скачивания."""

    version: str
    build: int
    files: int
    bytes: int
    target: str


def is_public_url(value: object) -> bool:
    """Ссылка похожа на публичную ссылку Яндекс Диска."""
    text = str(value or "").strip()
    if not text:
        return False
    parts = urlsplit(text)
    if parts.scheme.lower() != "https":
        return False
    host = (parts.hostname or "").lower()
    return any(host == item or host.endswith("." + item) for item in PUBLIC_HOSTS)


def _host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    host = (host or "").lower()
    return any(host == item or host.endswith("." + item) for item in allowed)


def _checked_url(url: str, allowed: tuple[str, ...], what: str) -> str:
    parts = urlsplit(str(url or "").strip())
    if parts.scheme.lower() != "https" or not _host_allowed(
        parts.hostname or "", allowed
    ):
        raise RemoteUpdateError(
            f"{what}: ссылка должна быть https и вести на Яндекс Диск."
        )
    return parts.geturl()


def _read_limited(response, limit: int) -> bytes:
    """Читает не больше ``limit`` байт, чтобы чужой ответ не съел память."""
    data = response.read(limit + 1)
    if len(data) > limit:
        raise RemoteUpdateError("Ответ сервера слишком большой.")
    return data


def _get_json(url: str, params: dict | None = None, *, limit: int = MAX_MANIFEST_BYTES):
    if params:
        url = f"{url}?{urlencode(params)}"
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "OfflineOGE-update",
        },
    )
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT) as response:
            raw = _read_limited(response, limit)
    except HTTPError as exc:
        if exc.code == 404:
            raise RemoteUpdateError(
                "Публичная папка не найдена или ссылка больше не действует."
            ) from exc
        if exc.code in (401, 403):
            raise RemoteUpdateError(
                "Яндекс Диск закрыл доступ к папке. Проверьте, что ссылка "
                "публичная."
            ) from exc
        raise RemoteUpdateError(
            f"Яндекс Диск ответил ошибкой {exc.code}."
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RemoteUpdateError(
            "Не удалось связаться с Яндекс Диском. Проверьте интернет."
        ) from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RemoteUpdateError("Яндекс Диск вернул некорректный ответ.") from exc


def _public_folder_items(url: str) -> list[dict]:
    """Все файлы корня публичной папки (с постраничной выдачей)."""
    public_key = str(url or "").strip()
    items: list[dict] = []
    offset = 0
    while True:
        data = _get_json(
            API_ROOT,
            {
                "public_key": public_key,
                "limit": 200,
                "offset": offset,
            },
        )
        if not isinstance(data, dict):
            raise RemoteUpdateError("Яндекс Диск вернул некорректные данные.")
        kind = str(data.get("type") or "")
        if kind == "file":
            raise RemoteUpdateError(
                "Ссылка ведёт на файл. Нужна ссылка на папку, в которой "
                f"лежат {MANIFEST_NAME} и архив обновления."
            )
        embedded = data.get("_embedded")
        if not isinstance(embedded, dict):
            raise RemoteUpdateError("В публичной папке нет файлов.")
        page = embedded.get("items")
        if isinstance(page, list):
            items.extend(item for item in page if isinstance(item, dict))
        try:
            total = int(embedded.get("total") or 0)
        except (TypeError, ValueError):
            total = 0
        offset += len(page) if isinstance(page, list) else 0
        if not page or not total or offset >= total:
            break
    return items


def _download_href(public_key: str, path: str) -> str:
    data = _get_json(
        API_ROOT + "/download",
        {"public_key": public_key, "path": path},
    )
    href = str(data.get("href") or "") if isinstance(data, dict) else ""
    if not href:
        raise RemoteUpdateError("Яндекс Диск не выдал ссылку на скачивание.")
    return _checked_url(href, DOWNLOAD_HOSTS, "Скачивание")


def _parse_manifest(raw: bytes) -> dict:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RemoteUpdateError(
            f"Файл {MANIFEST_NAME} повреждён: это не JSON."
        ) from exc
    if not isinstance(data, dict):
        raise RemoteUpdateError(f"Файл {MANIFEST_NAME} заполнен неверно.")
    version = str(data.get("version") or "").strip()
    file_name = os.path.basename(str(data.get("file") or "").strip())
    sha = str(data.get("sha256") or "").strip().lower()
    try:
        build = int(data.get("build") or 0)
        size = int(data.get("size") or 0)
        files = int(data.get("files") or 0)
    except (TypeError, ValueError) as exc:
        raise RemoteUpdateError(f"Файл {MANIFEST_NAME} заполнен неверно.") from exc
    if not version or build <= 0:
        raise RemoteUpdateError(
            f"В файле {MANIFEST_NAME} не указаны версия и сборка."
        )
    if not file_name:
        raise RemoteUpdateError(f"В файле {MANIFEST_NAME} не указан архив.")
    if not _SHA_RE.match(sha):
        raise RemoteUpdateError(f"В файле {MANIFEST_NAME} нет корректного SHA-256.")
    if size <= 0 or size > MAX_ARCHIVE_BYTES:
        raise RemoteUpdateError(f"В файле {MANIFEST_NAME} неверный размер архива.")
    return {
        "version": version,
        "build": build,
        "file": file_name,
        "sha256": sha,
        "size": size,
        "files": max(0, files),
    }


def _download_archive(
    href: str,
    path: str,
    *,
    expected_size: int,
    expected_sha: str,
    progress: Callable[[int, int], None] | None = None,
) -> tuple[int, str]:
    """Скачивает архив во временный файл и проверяет размер и SHA-256."""
    request = Request(
        href, headers={"User-Agent": "OfflineOGE-update"}
    )
    digest = hashlib.sha256()
    total = 0
    deadline = time.monotonic() + DOWNLOAD_DEADLINE_SECONDS
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT) as response, open(
            path, "wb"
        ) as stream:
            while True:
                if time.monotonic() > deadline:
                    raise RemoteUpdateError(
                        "Скачивание обновления заняло слишком много времени."
                    )
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARCHIVE_BYTES:
                    raise RemoteUpdateError("Архив обновления слишком большой.")
                stream.write(chunk)
                digest.update(chunk)
                if progress is not None:
                    progress(total, expected_size)
    except HTTPError as exc:
        raise RemoteUpdateError(
            f"Не удалось скачать архив обновления (ошибка {exc.code})."
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RemoteUpdateError(
            "Скачивание прервалось. Проверьте интернет и повторите."
        ) from exc
    if total != expected_size:
        raise RemoteUpdateError(
            f"Размер архива не совпал: получено {total} байт, "
            f"ожидалось {expected_size}."
        )
    actual = digest.hexdigest()
    if actual != expected_sha:
        raise RemoteUpdateError(
            "SHA-256 архива не совпал. Файл повреждён или заменён — "
            "скачивание отменено."
        )
    return total, actual


def _safe_extract(archive: str, destination: str) -> list[str]:
    """Распаковывает архив, не выпуская пути за пределы папки."""
    written: list[str] = []
    total = 0
    try:
        zf = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile) as exc:
        raise RemoteUpdateError("Архив обновления повреждён.") from exc
    with zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("/"):
                continue
            parts = [part for part in name.split("/") if part not in ("", ".")]
            if (
                not parts
                or name.startswith("/")
                or ".." in parts
                or ":" in parts[0]
            ):
                raise RemoteUpdateError("В архиве есть недопустимый путь.")
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise RemoteUpdateError("В архиве есть символическая ссылка.")
            total += info.file_size
            if total > MAX_UNPACKED_BYTES:
                raise RemoteUpdateError("Распакованное обновление слишком велико.")
            target = os.path.join(destination, *parts)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            try:
                with zf.open(info) as source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out, CHUNK)
            except (OSError, zipfile.BadZipFile) as exc:
                raise RemoteUpdateError(
                    "Не удалось распаковать архив обновления."
                ) from exc
            try:
                stamp = time.mktime(info.date_time + (0, 0, -1))
                os.utime(target, (stamp, stamp))
            except (OSError, OverflowError, ValueError):
                pass
            written.append("/".join(parts))
    return written


def _merge_tree(source: str, target: str) -> None:
    """Запасной путь, если папку не удалось переименовать (файлы заняты)."""
    wanted: set[str] = set()
    for root, _dirs, files in os.walk(source):
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, source).replace("\\", "/")
            wanted.add(rel)
    if os.path.isdir(target):
        for root, dirs, files in os.walk(target, topdown=False):
            for name in files:
                full = os.path.join(root, name)
                rel = os.path.relpath(full, target).replace("\\", "/")
                if rel == program_sync.README_NAME or rel in wanted:
                    continue
                try:
                    os.remove(full)
                except OSError:
                    pass
            for name in dirs:
                full = os.path.join(root, name)
                try:
                    os.rmdir(full)
                except OSError:
                    pass
    for rel in sorted(wanted):
        src = os.path.join(source, *rel.split("/"))
        dst = os.path.join(target, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def _install_tree(staging: str, data_dir: str) -> str:
    """Подменяет ``<данные>/update/program`` распакованной сборкой."""
    target = program_sync.source_program_dir(data_dir)
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    if not os.path.isfile(os.path.join(staging, program_sync.PROGRAM_EXE)):
        raise RemoteUpdateError(
            f"В архиве нет {program_sync.PROGRAM_EXE} — это не обновление "
            "OfflineOGE."
        )
    old_readme = os.path.join(target, program_sync.README_NAME)
    if os.path.isfile(old_readme):
        try:
            shutil.copy2(old_readme, os.path.join(staging, program_sync.README_NAME))
        except OSError:
            pass

    backup = os.path.join(
        parent, f".program.old-{os.getpid()}-{int(time.time())}"
    )
    moved = False
    if os.path.isdir(target):
        try:
            os.replace(target, backup)
            moved = True
        except OSError:
            moved = False
    if moved:
        try:
            os.replace(staging, target)
        except OSError:
            try:
                os.replace(backup, target)
            except OSError:
                pass
            raise RemoteUpdateError(
                "Не удалось заменить папку обновления: возможно, она занята."
            )
        shutil.rmtree(backup, ignore_errors=True)
    else:
        # Сетевой диск мог не разрешить переименование папки. Тогда
        # аккуратно приводим содержимое к архиву.
        try:
            _merge_tree(staging, target)
        except OSError as exc:
            raise RemoteUpdateError(
                "Не удалось записать обновление в общую папку."
            ) from exc
    program_sync.prepare_source_folder(data_dir)
    return target


def _cleanup_old_incoming(update_root: str) -> None:
    try:
        names = os.listdir(update_root)
    except OSError:
        return
    now = time.time()
    for name in names:
        if not name.startswith(_INCOMING_PREFIX):
            continue
        path = os.path.join(update_root, name)
        try:
            if now - os.path.getmtime(path) < _INCOMING_STALE_SECONDS:
                continue
            shutil.rmtree(path, ignore_errors=True)
        except OSError:
            continue


def download_update(
    public_url: str,
    data_dir: str,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> RemoteUpdate:
    """Скачивает и раскладывает обновление в общую папку данных."""
    url = str(public_url or "").strip()
    if not is_public_url(url):
        raise RemoteUpdateError(
            "Нужна публичная ссылка на папку Яндекс Диска "
            "(https://disk.yandex.ru/d/…)."
        )
    data_root = os.path.abspath(str(data_dir or ""))
    if not data_root or not os.path.isdir(data_root):
        raise RemoteUpdateError("Папка данных не найдена.")

    items = _public_folder_items(url)
    by_name = {
        str(item.get("name") or "").casefold(): item
        for item in items
        if item.get("type") != "dir"
    }
    manifest_item = by_name.get(MANIFEST_NAME.casefold())
    if manifest_item is None:
        raise RemoteUpdateError(
            f"В публичной папке нет {MANIFEST_NAME}. Загрузите его вместе "
            "с архивом обновления."
        )
    manifest_path = str(manifest_item.get("path") or "")
    if not manifest_path:
        raise RemoteUpdateError(f"Не удалось открыть {MANIFEST_NAME}.")
    href = _download_href(url, manifest_path)
    try:
        with urlopen(
            Request(href, headers={"User-Agent": "OfflineOGE-update"}),
            timeout=HTTP_TIMEOUT,
        ) as response:
            manifest_raw = _read_limited(response, MAX_MANIFEST_BYTES)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise RemoteUpdateError(
            f"Не удалось прочитать {MANIFEST_NAME}."
        ) from exc
    manifest = _parse_manifest(manifest_raw)

    archive_item = by_name.get(str(manifest["file"]).casefold())
    if archive_item is None:
        raise RemoteUpdateError(
            f"В публичной папке нет архива {manifest['file']}."
        )
    archive_size = archive_item.get("size")
    try:
        archive_size = int(archive_size or 0)
    except (TypeError, ValueError):
        archive_size = 0
    if archive_size and archive_size != manifest["size"]:
        raise RemoteUpdateError(
            "Размер архива в папке не совпал с манифестом."
        )
    archive_path = str(archive_item.get("path") or "")
    if not archive_path:
        raise RemoteUpdateError("Не удалось открыть архив обновления.")
    archive_href = _download_href(url, archive_path)

    update_root = os.path.dirname(program_sync.source_program_dir(data_root))
    try:
        os.makedirs(update_root, exist_ok=True)
    except OSError as exc:
        raise RemoteUpdateError(
            "Папка данных недоступна для записи."
        ) from exc
    _cleanup_old_incoming(update_root)
    staging = tempfile.mkdtemp(prefix=_INCOMING_PREFIX, dir=update_root)
    try:
        archive = os.path.join(staging, "update.zip")
        _download_archive(
            archive_href,
            archive,
            expected_size=manifest["size"],
            expected_sha=manifest["sha256"],
            progress=progress,
        )
        unpacked = os.path.join(staging, "unpacked")
        os.makedirs(unpacked, exist_ok=True)
        written = _safe_extract(archive, unpacked)
        target = _install_tree(unpacked, data_root)
        return RemoteUpdate(
            version=manifest["version"],
            build=manifest["build"],
            files=len(written),
            bytes=manifest["size"],
            target=target,
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)


__all__ = [
    "DEFAULT_ARCHIVE_NAME",
    "MANIFEST_NAME",
    "MAX_ARCHIVE_BYTES",
    "RemoteUpdate",
    "RemoteUpdateError",
    "download_update",
    "is_public_url",
]
