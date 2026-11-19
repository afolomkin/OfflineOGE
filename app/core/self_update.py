"""Старый канал самообновления (манифест + один exe).

.. note::
   Начиная с 4.0.12 запуск использует :mod:`app.core.update_flow`: он
   синхронизирует всю папку программы с ``<данные>/update/program`` и не
   читает манифест. Этот модуль оставлен ради ``tools/make_update.py`` и
   клиентов 4.0.9–4.0.11, которые ещё умеют только схему с манифестом.

Обновление публикуется в ``<папка данных>/update``: рядом лежат
``manifest.json`` и новый ``start.exe``. При запуске программа сравнивает
сборку, проверяет SHA-256, копирует новый exe рядом с текущим, сохраняет
старый и перезапускается. Следующий запуск работает уже на новой версии.

Модуль намеренно использует только стандартную библиотеку: он вызывается
из ``start.py`` до импорта PySide6, поэтому не должен тянуть за собой Qt и
репозитории базы.

Схема безопасного отката:

* перед подменой пишется маркер ``.update_pending.json``;
* новый exe при успешном показе главного окна вызывает
  :func:`mark_started_ok` и удаляет маркер;
* если новый exe упал до этого момента, следующий запуск увидит маркер с
  ``attempts >= 1``, вернёт ``.start.old.<build>.exe`` на место и запишет
  сборку в ``.update_rejected.json``, чтобы не пытаться ставить её снова.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass

from app.core.app_paths import atomic_write_text, read_set_txt
from app.version import APP_BUILD

UPDATE_DIRNAME = "update"
MANIFEST_NAME = "manifest.json"
MANIFEST_FORMAT = 1

STAGING_PREFIX = ".start.new."
OLD_PREFIX = ".start.old."
FAILED_PREFIX = ".start.failed."
PENDING_NAME = ".update_pending.json"
REJECTED_NAME = ".update_rejected.json"
LOCK_NAME = ".update.lock"
SLOT_DIRNAME = ".update-slots"

LOCK_STALE_SECONDS = 10 * 60
SLOT_STALE_SECONDS = 30 * 60
DEFAULT_MAX_PARALLEL = 3
MAX_PARALLEL_LIMIT = 8
SELF_CHECK_TIMEOUT = 60
COPY_ATTEMPTS = 3
HASH_CHUNK = 1024 * 1024
LOG_MAX_BYTES = 2 * 1024 * 1024

KIND_EXE = "exe"
KIND_FULL = "full"

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Manifest:
    """Проверенные данные опубликованного обновления."""

    version: str
    build: int
    kind: str
    exe_name: str
    exe_sha256: str
    exe_size: int | None
    max_parallel: int = DEFAULT_MAX_PARALLEL


@dataclass(frozen=True)
class UpdateResult:
    """Итог проверки/установки обновления."""

    status: str
    message: str = ""
    version: str = ""
    build: int = 0
    restarted: bool = False
    rolled_back: bool = False

    @property
    def applied(self) -> bool:
        return self.status in ("applied", "restarted")


def sha256_file(path: str) -> str:
    """SHA-256 файла; при ошибке чтения возвращает пустую строку."""
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as stream:
            while True:
                chunk = stream.read(HASH_CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def _read_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: str, data: dict) -> None:
    atomic_write_text(
        path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
    )


def _log_paths() -> list[str]:
    candidates: list[str] = []
    local = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if local:
        candidates.append(os.path.join(local, "OfflineOGE", "update.log"))
    candidates.append(os.path.join(tempfile.gettempdir(), "OfflineOGE", "update.log"))
    return candidates


def _log(message: str) -> None:
    """Пишет строку в журнал обновления. Ошибки журнала не пробрасываются."""
    line = (
        f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
        f"[{os.environ.get('COMPUTERNAME', '')}] {message}\n"
    )
    for path in _log_paths():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            try:
                if os.path.getsize(path) > LOG_MAX_BYTES:
                    os.replace(path, path + ".1")
            except OSError:
                pass
            with open(path, "a", encoding="utf-8") as stream:
                stream.write(line)
            return
        except OSError:
            continue


def _program_dir(program_dir: str | None = None) -> str:
    if program_dir:
        return os.path.abspath(program_dir)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    # dev-режим: рядом с корнем репозитория
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _current_exe(program_dir: str, current_exe: str | None = None) -> str:
    if current_exe:
        return os.path.abspath(current_exe)
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return os.path.join(program_dir, "start.exe")


def read_manifest(update_dir: str) -> Manifest | None:
    """Читает и проверяет ``manifest.json``. ``None`` — обновления нет."""
    data = _read_json(os.path.join(update_dir, MANIFEST_NAME))
    if not data:
        return None
    if data.get("format") != MANIFEST_FORMAT:
        _log(f"манифест: неизвестный формат {data.get('format')!r}")
        return None
    try:
        build = int(data.get("build", 0))
    except (TypeError, ValueError):
        return None
    version = str(data.get("version", "")).strip()
    kind = str(data.get("kind", KIND_EXE)).strip().lower()
    exe = data.get("exe")
    if not isinstance(exe, dict):
        return None
    name = str(exe.get("file", "")).strip()
    sha = str(exe.get("sha256", "")).strip().lower()
    if build <= 0 or not version or len(version) > 40:
        return None
    if kind not in (KIND_EXE, KIND_FULL):
        return None
    # Имя файла — только имя, без каталогов: защита от выхода из update/.
    if not name or os.path.basename(name) != name or name in (".", ".."):
        return None
    if not _SHA256_RE.match(sha):
        return None
    size: int | None
    try:
        size = int(exe["size"]) if "size" in exe else None
    except (TypeError, ValueError):
        size = None
    try:
        max_parallel = int(data.get("max_parallel", DEFAULT_MAX_PARALLEL))
    except (TypeError, ValueError):
        max_parallel = DEFAULT_MAX_PARALLEL
    max_parallel = max(1, min(max_parallel, MAX_PARALLEL_LIMIT))
    return Manifest(version, build, kind, name, sha, size, max_parallel)


# --------------------------------------------------------------- маркеры
def _load_pending(program_dir: str) -> dict | None:
    return _read_json(os.path.join(program_dir, PENDING_NAME))


def _save_pending(program_dir: str, data: dict) -> None:
    _write_json(os.path.join(program_dir, PENDING_NAME), data)


def _clear_pending(program_dir: str) -> None:
    try:
        os.remove(os.path.join(program_dir, PENDING_NAME))
    except OSError:
        pass


def _load_rejected(program_dir: str) -> dict | None:
    return _read_json(os.path.join(program_dir, REJECTED_NAME))


def _write_rejected(program_dir: str, build: int, version: str) -> None:
    _write_json(
        os.path.join(program_dir, REJECTED_NAME),
        {"build": build, "version": version, "time": time.time()},
    )


# --------------------------------------------------------------- блокировка
def _acquire_lock(program_dir: str) -> str | None:
    path = os.path.join(program_dir, LOCK_NAME)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = time.time() - os.path.getmtime(path)
        except OSError:
            return None
        if age < LOCK_STALE_SECONDS:
            return None
        try:
            os.remove(path)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            return None
    except OSError:
        return None
    try:
        os.write(fd, str(os.getpid()).encode("ascii", "ignore"))
    finally:
        os.close(fd)
    return path


def _release_lock(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


# --------------------------------------------------------------- слоты сети
def _try_slot(path: str) -> bool | None:
    """Пытается занять слот. ``None`` — общий диск недоступен."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = time.time() - os.path.getmtime(path)
        except OSError:
            return False
        if age < SLOT_STALE_SECONDS:
            return False
        try:
            os.remove(path)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            return False
    except OSError:
        return None
    try:
        owner = f"{os.environ.get('COMPUTERNAME', '')} {os.getpid()} {int(time.time())}"
        os.write(fd, owner.encode("utf-8", "ignore"))
    except OSError:
        pass
    finally:
        os.close(fd)
    return True


def _acquire_slot(data_dir: str, limit: int) -> str | None:
    """Занимает один из общих слотов скачивания.

    Возвращает путь слота, ``None`` — все слоты заняты (обновление лучше
    отложить), пустую строку — координация недоступна (качаем без
    ограничения, чтобы не блокировать обновление на read-only папке).
    """
    folder = os.path.join(data_dir, SLOT_DIRNAME)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        _log(f"слоты обновления недоступны ({exc}); качаю без ограничения")
        return ""
    unavailable = False
    for index in range(max(1, min(limit, MAX_PARALLEL_LIMIT))):
        path = os.path.join(folder, f"slot-{index}.lock")
        state = _try_slot(path)
        if state is True:
            return path
        if state is None:
            unavailable = True
    if unavailable:
        _log("слоты обновления недоступны; качаю без ограничения")
        return ""
    return None


def _release_slot(path: str | None) -> None:
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


# --------------------------------------------------------------- установка
def _copy_and_hash(source: str, target: str) -> str:
    """Копирует файл и считает SHA-256 за одно чтение.

    Чтение с сетевого диска — самая дорогая операция, поэтому не читаем
    файл дважды (отдельно хеш и отдельно копия). При обрыве сети неполный
    файл удаляется и попытка повторяется.
    """
    last_error: OSError | None = None
    for attempt in range(COPY_ATTEMPTS):
        digest = hashlib.sha256()
        try:
            with open(source, "rb") as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(HASH_CHUNK)
                    if not chunk:
                        break
                    digest.update(chunk)
                    dst.write(chunk)
                dst.flush()
                try:
                    os.fsync(dst.fileno())
                except OSError:
                    pass
            return digest.hexdigest()
        except OSError as exc:
            last_error = exc
            try:
                os.remove(target)
            except OSError:
                pass
            if attempt < COPY_ATTEMPTS - 1:
                time.sleep(0.3)
    raise last_error if last_error is not None else OSError("копирование не удалось")


def _self_check(staging: str, expected_build: int, program_dir: str) -> tuple[bool, str]:
    """Запускает новый exe с ``--self-check`` и читает его сборку.

    Проверка ловит несовместимый ``_internal`` и битую сборку до подмены
    рабочего ``start.exe``.
    """
    fd, output = tempfile.mkstemp(prefix=".selfcheck-", suffix=".txt", dir=program_dir)
    os.close(fd)
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            [staging, "--self-check", output],
            cwd=program_dir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=SELF_CHECK_TIMEOUT,
            creationflags=creationflags,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or b"").decode("utf-8", "replace").strip()
            return False, f"код {completed.returncode}: {detail[-300:]}"
        try:
            with open(output, "r", encoding="utf-8") as stream:
                text = stream.read(200)
        except OSError:
            return False, "проверка не создала файл результата"
        match = re.search(r"BUILD=(\d+)", text)
        if not match:
            return False, "в результате проверки нет BUILD="
        found = int(match.group(1))
        if found != expected_build:
            return False, f"exe сообщает сборку {found}, в манифесте {expected_build}"
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "проверка не завершилась за отведённое время"
    except OSError as exc:
        return False, str(exc)
    finally:
        try:
            os.remove(output)
        except OSError:
            pass


def _launch(exe: str) -> bool:
    """Запускает программу заново и возвращает признак успеха."""
    try:
        subprocess.Popen(
            [exe, *sys.argv[1:]],
            cwd=os.getcwd(),
            stdin=subprocess.DEVNULL,
            close_fds=True,
            env={**os.environ, "OFFLINEOGE_UPDATE_RESTART": "1"},
        )
        return True
    except OSError as exc:
        _log(f"не удалось перезапустить программу: {exc}")
        return False


def relaunch() -> bool:
    """Перезапускает программу тем же способом, что и после обновления.

    Нужен для смены темы оформления: палитра применяется только на старте.
    Новая копия поднимается с ``OFFLINEOGE_UPDATE_RESTART=1`` — так
    :mod:`app.core.single_instance` ждёт завершения текущего процесса, а не
    показывает диалог «программа уже запущена».
    """
    if getattr(sys, "frozen", False):
        command = [sys.executable, *sys.argv[1:]]
    else:
        # Запуск из исходников: ``python start.py`` — скрипт в sys.argv[0].
        command = [sys.executable, *sys.argv]
    try:
        subprocess.Popen(
            command,
            cwd=os.getcwd(),
            stdin=subprocess.DEVNULL,
            close_fds=True,
            env={**os.environ, "OFFLINEOGE_UPDATE_RESTART": "1"},
        )
        return True
    except OSError as exc:
        _log(f"не удалось перезапустить программу: {exc}")
        return False


def _cleanup_files(program_dir: str) -> None:
    """Убирает остатки прошлых обновлений. Занятые файлы пропускает."""
    try:
        names = os.listdir(program_dir)
    except OSError:
        return
    for name in names:
        if not (
            name.startswith(STAGING_PREFIX)
            or name.startswith(OLD_PREFIX)
            or name.startswith(FAILED_PREFIX)
            or name.startswith(".selfcheck-")
        ):
            continue
        try:
            os.remove(os.path.join(program_dir, name))
        except OSError:
            continue


def _handle_pending(
    program_dir: str,
    current_exe: str,
    build: int,
    pending: dict,
    relaunch: bool,
) -> UpdateResult | None:
    """Обрабатывает маркер незавершённого обновления.

    ``None`` — можно продолжать обычный запуск. Иначе — результат, после
    которого ``start.py`` должен завершиться (если был перезапуск).
    """
    try:
        pending_build = int(pending.get("build", 0))
    except (TypeError, ValueError):
        _clear_pending(program_dir)
        return None
    if pending_build != build:
        # Запущен другой exe: маркер от прошлой попытки больше не актуален.
        _log(f"маркер обновления {pending_build} не совпал с текущей сборкой {build}")
        _clear_pending(program_dir)
        return None

    attempts = int(pending.get("attempts", 0) or 0)
    if attempts <= 0:
        pending["attempts"] = 1
        _save_pending(program_dir, pending)
        return None

    old_name = os.path.basename(str(pending.get("old_exe", "")))
    old_path = os.path.join(program_dir, old_name) if old_name else ""
    if not old_name or not os.path.isfile(old_path):
        _log(f"откат сборки {pending_build} невозможен: старый exe не найден")
        _clear_pending(program_dir)
        return None

    failed_path = os.path.join(program_dir, f"{FAILED_PREFIX}{build}.exe")
    try:
        os.replace(current_exe, failed_path)
    except OSError:
        # Не смогли убрать новый exe — оставляем всё как есть и больше
        # не пытаемся откатывать, чтобы не зациклиться.
        _log(f"откат сборки {pending_build}: не удалось отложить новый exe")
        _clear_pending(program_dir)
        return None
    try:
        os.replace(old_path, current_exe)
    except OSError as exc:
        # Возвращаем новый exe назад, чтобы программа осталась запускаемой.
        try:
            os.replace(failed_path, current_exe)
        except OSError:
            pass
        _log(f"откат сборки {pending_build} не удался: {exc}")
        _clear_pending(program_dir)
        return None

    _write_rejected(program_dir, pending_build, str(pending.get("version", "")))
    _clear_pending(program_dir)
    _log(f"обновление {pending_build} отменено, восстановлена предыдущая версия")
    restarted = _launch(current_exe) if relaunch else False
    return UpdateResult(
        "rolled_back",
        "обновление отменено, восстановлена предыдущая версия",
        version=str(pending.get("version", "")),
        build=pending_build,
        restarted=restarted,
        rolled_back=True,
    )


def run_startup_update(
    *,
    data_dir: str | None = None,
    program_dir: str | None = None,
    current_build: int | None = None,
    current_exe: str | None = None,
    relaunch: bool = True,
    verify_candidate: bool = True,
) -> UpdateResult:
    """Проверяет ``<данные>/update`` и при необходимости ставит обновление.

    Никогда не пробрасывает исключения: сбой обновления не должен мешать
    запуску программы.
    """
    frozen = getattr(sys, "frozen", False)
    if not frozen and program_dir is None and current_exe is None:
        return UpdateResult("not_frozen", "обновление доступно только в собранной версии")

    prog = _program_dir(program_dir)
    exe = _current_exe(prog, current_exe)
    build = int(current_build if current_build is not None else APP_BUILD)

    try:
        pending = _load_pending(prog)
        if pending is not None:
            handled = _handle_pending(prog, exe, build, pending, relaunch)
            if handled is not None:
                return handled

        data = data_dir if data_dir is not None else read_set_txt()
        if not data:
            return UpdateResult("no_update", "папка данных не задана")
        data_root = os.path.abspath(data)
        update_dir = os.path.join(data_root, UPDATE_DIRNAME)
        manifest = read_manifest(update_dir)
        if manifest is None:
            return UpdateResult("no_update", "нет обновления")

        if manifest.kind == KIND_FULL:
            _log(
                f"опубликовано полное обновление {manifest.version} "
                f"({manifest.build}); автоматически ставится только exe"
            )
            return UpdateResult(
                "manual_full",
                "требуется полное обновление",
                version=manifest.version,
                build=manifest.build,
            )

        if manifest.build <= build:
            return UpdateResult(
                "up_to_date", "установлена актуальная версия", version=manifest.version
            )

        rejected = _load_rejected(prog)
        if rejected is not None:
            try:
                rejected_build = int(rejected.get("build", 0))
            except (TypeError, ValueError):
                rejected_build = 0
            if manifest.build <= rejected_build:
                _log(
                    f"сборка {manifest.build} ранее отменена; ждём более новую"
                )
                return UpdateResult(
                    "rejected",
                    "эта сборка ранее отменена",
                    version=manifest.version,
                    build=manifest.build,
                )

        candidate = os.path.join(update_dir, manifest.exe_name)
        if not os.path.isfile(candidate):
            _log(f"в обновлении нет файла {manifest.exe_name}")
            return UpdateResult("invalid", "нет файла обновления", build=manifest.build)
        if manifest.exe_size is not None:
            try:
                actual_size = os.path.getsize(candidate)
            except OSError:
                actual_size = -1
            if actual_size != manifest.exe_size:
                _log(
                    f"размер {manifest.exe_name} {actual_size} не совпал "
                    f"с манифестом {manifest.exe_size}"
                )
                return UpdateResult("invalid", "размер файла не совпал", build=manifest.build)

        try:
            free = shutil.disk_usage(prog).free
        except OSError:
            free = None
        needed = (manifest.exe_size or 0) + 16 * 1024 * 1024
        if free is not None and free < needed:
            _log(f"мало места для обновления: нужно {needed} байт, свободно {free}")
            return UpdateResult("error", "недостаточно места на диске", build=manifest.build)

        lock = _acquire_lock(prog)
        if lock is None:
            _log("обновление пропущено: занято другим запуском или нет прав")
            return UpdateResult("busy", "обновление уже выполняется", build=manifest.build)

        # Не даём всем компьютерам одновременно тянуть 28 МБ с общего диска.
        # Занятые слоты означают, что обновление качают другие ПК: спокойно
        # работаем на текущей версии и попробуем при следующем запуске.
        slot = _acquire_slot(data_root, manifest.max_parallel)
        if slot is None:
            _release_lock(lock)
            _log(
                "обновление отложено: другие компьютеры уже скачивают "
                f"(не более {manifest.max_parallel} одновременно)"
            )
            return UpdateResult(
                "deferred",
                "обновление уже скачивают другие компьютеры",
                version=manifest.version,
                build=manifest.build,
            )

        staging = os.path.join(prog, f"{STAGING_PREFIX}{os.getpid()}.exe")
        try:
            try:
                staged_hash = _copy_and_hash(candidate, staging)
            except OSError as exc:
                _log(f"не удалось скопировать обновление: {exc}")
                return UpdateResult("error", f"копирование: {exc}", build=manifest.build)
            if staged_hash != manifest.exe_sha256:
                _log("скопированный exe не совпал по SHA-256")
                return UpdateResult(
                    "invalid", "копия повреждена", build=manifest.build
                )

            if verify_candidate:
                ok, detail = _self_check(staging, manifest.build, prog)
                if not ok:
                    _log(f"новая сборка не прошла самопроверку: {detail}")
                    return UpdateResult(
                        "self_check_failed", detail, build=manifest.build
                    )

            old_path = os.path.join(prog, f"{OLD_PREFIX}{build}.exe")
            if os.path.exists(old_path):
                try:
                    os.remove(old_path)
                except OSError:
                    old_path = os.path.join(
                        prog, f"{OLD_PREFIX}{build}.{int(time.time())}.exe"
                    )

            pending_data = {
                "build": manifest.build,
                "version": manifest.version,
                "sha256": manifest.exe_sha256,
                "attempts": 0,
                "created": time.time(),
                "old_exe": os.path.basename(old_path),
            }
            _save_pending(prog, pending_data)

            try:
                os.replace(exe, old_path)
            except OSError as exc:
                _clear_pending(prog)
                _log(f"не удалось отложить текущий exe: {exc}")
                return UpdateResult("error", f"нет прав на замену exe: {exc}")

            try:
                os.replace(staging, exe)
            except OSError as exc:
                try:
                    os.replace(old_path, exe)
                except OSError:
                    _log("КРИТИЧНО: не удалось вернуть старый exe на место")
                _clear_pending(prog)
                _log(f"не удалось поставить новый exe: {exc}")
                return UpdateResult("error", f"замена exe: {exc}")

            _log(f"обновление установлено: {manifest.version} ({manifest.build})")
            if relaunch and _launch(exe):
                return UpdateResult(
                    "restarted",
                    "программа перезапущена на новой версии",
                    version=manifest.version,
                    build=manifest.build,
                    restarted=True,
                )
            return UpdateResult(
                "applied",
                "обновление установится при следующем запуске",
                version=manifest.version,
                build=manifest.build,
            )
        finally:
            try:
                if os.path.exists(staging):
                    os.remove(staging)
            except OSError:
                pass
            _release_slot(slot)
            _release_lock(lock)
    except Exception as exc:  # noqa: BLE001 — обновление не должно ломать запуск
        _log(f"ошибка обновления: {exc}")
        return UpdateResult("error", str(exc))


def mark_started_ok(*, program_dir: str | None = None) -> str:
    """Подтверждает успешный запуск после обновления.

    Возвращает версию, которая была установлена, либо пустую строку.
    Вызывается после показа главного окна: если программа упала раньше,
    маркер останется и следующий запуск откатит обновление.
    """
    if not getattr(sys, "frozen", False) and program_dir is None:
        return ""
    prog = _program_dir(program_dir)
    pending = _load_pending(prog)
    if pending is None:
        _cleanup_files(prog)
        return ""

    if os.environ.get("OFFLINEOGE_UPDATE_UNCONFIRMED"):
        _log("маркер не подтверждён: обновление не перезапустилось")
        return ""

    # Подтверждать обновление может только сам новый exe. Если текущий
    # файл не совпал с маркером (например, перезапуск не удался и работает
    # старый процесс), маркер не снимаем — следующий запуск откатит сборку.
    expected = str(pending.get("sha256", "")).lower()
    current = _current_exe(prog)
    if expected and os.path.isfile(current):
        if sha256_file(current) != expected:
            _log("маркер обновления не подтверждён: текущий exe не совпал")
            return ""

    version = str(pending.get("version", ""))
    _clear_pending(prog)
    _cleanup_files(prog)
    try:
        rejected = _load_rejected(prog)
        if rejected is not None:
            rejected_build = int(rejected.get("build", 0) or 0)
            if int(pending.get("build", 0) or 0) > rejected_build:
                os.remove(os.path.join(prog, REJECTED_NAME))
    except (OSError, TypeError, ValueError):
        pass
    return version


# Публичные имена для нового потока обновления (app/core/update_flow.py):
# координация скачивания и журнал уже отлажены здесь, дублировать их незачем.
acquire_download_slot = _acquire_slot
release_download_slot = _release_slot
log_update = _log


__all__ = [
    "KIND_EXE",
    "KIND_FULL",
    "MANIFEST_NAME",
    "UPDATE_DIRNAME",
    "Manifest",
    "UpdateResult",
    "acquire_download_slot",
    "log_update",
    "mark_started_ok",
    "read_manifest",
    "relaunch",
    "release_download_slot",
    "run_startup_update",
    "sha256_file",
]
